"""Email verification, revocable browser sessions and private favorites."""

import hashlib
import hmac
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuthRate, EmailChallenge, Favorite, Paper, Reader, ReaderSession
from app.reader_mail import send_code

COOKIE = "lis_session"
SESSION_SECONDS = 30 * 86400
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))


def check_origin(request: Request):
    if request.method == "GET":
        return
    settings = get_settings()
    allowed = {settings.public_site_url.rstrip("/")}
    if settings.app_env != "production":
        allowed.update({"http://localhost:3000", "http://127.0.0.1:3000"})
    if request.headers.get("origin") not in allowed:
        raise HTTPException(403, "origin")


router = APIRouter(prefix="/api/v1", dependencies=[Depends(check_origin)])


class Address(BaseModel):
    email: EmailStr

    @property
    def key(self) -> str:
        return str(self.email).casefold()


class CodeRequest(Address):
    purpose: Literal["register", "reset"]
    locale: Literal["zh", "en"] = "zh"


class Verification(CodeRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


class Credentials(Address):
    password: str = Field(min_length=1, max_length=256)


class Completion(Credentials):
    password: str = Field(min_length=8, max_length=256)
    grant: str = Field(min_length=32, max_length=128)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def code_digest(email: str, purpose: str, code: str) -> str:
    key = get_settings().auth_code_secret
    if len(key) < 32:
        raise HTTPException(503, "mail_unavailable")
    return hmac.new(key.encode(), f"{purpose}:{email}:{code}".encode(), "sha256").hexdigest()


def insert_for(db: Session, model):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    return insert(model)


def rate(db: Session, name: str, identity: str, window: int, maximum: int):
    now = int(time.time())
    boundary = now // window
    key = f"{name}:{digest(identity)}:{boundary}"
    db.execute(delete(AuthRate).where(AuthRate.expires <= now))
    statement = insert_for(db, AuthRate).values(
        bucket=key, expires=(boundary + 1) * window, count=1
    )
    result = db.execute(
        statement.on_conflict_do_update(
            index_elements=[AuthRate.bucket],
            set_={"count": AuthRate.count + 1},
            where=AuthRate.count < maximum,
        )
    )
    if not result.rowcount:
        raise HTTPException(429, "rate_limit")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/auth/code", status_code=202)
def request_code(body: CodeRequest, request: Request, db: Session = Depends(get_db)):
    now = int(time.time())
    rate(db, "mail-ip", client_ip(request), 3600, 24)
    existing = db.scalar(select(Reader.id).where(Reader.email == body.key))
    if (existing is not None) != (body.purpose == "reset"):
        db.commit()
        return
    code = f"{secrets.randbelow(1000000):06d}"
    hashed = code_digest(body.key, body.purpose, code)
    values = dict(digest=hashed, sent=now, expires=now + 600, attempts=5, grant_hash=None)
    db.execute(delete(EmailChallenge).where(EmailChallenge.expires <= now))
    statement = insert_for(db, EmailChallenge).values(
        email=body.key, purpose=body.purpose, **values
    )
    issued = db.execute(
        statement.on_conflict_do_update(
            index_elements=[EmailChallenge.email, EmailChallenge.purpose],
            set_=values,
            where=EmailChallenge.sent <= now - 60,
        )
    )
    if not issued.rowcount:
        # Identical public response whether the address exists or recently received a code.
        db.commit()
        return
    rate(db, "mail-day", "shared", 86400, get_settings().mail_daily_limit)
    db.commit()
    try:
        send_code(str(body.email), body.purpose, code, body.locale)
    except OSError as exc:
        db.execute(
            delete(EmailChallenge).where(
                EmailChallenge.email == body.key,
                EmailChallenge.purpose == body.purpose,
                EmailChallenge.digest == hashed,
                EmailChallenge.sent == now,
            )
        )
        db.commit()
        raise HTTPException(503, "mail_unavailable") from exc


@router.post("/auth/verify")
def verify(body: Verification, db: Session = Depends(get_db)):
    identity = (
        EmailChallenge.email == body.key,
        EmailChallenge.purpose == body.purpose,
    )
    attempted = db.execute(
        update(EmailChallenge)
        .where(
            *identity,
            EmailChallenge.expires > int(time.time()),
            EmailChallenge.attempts > 0,
            EmailChallenge.grant_hash.is_(None),
        )
        .values(attempts=EmailChallenge.attempts - 1)
    )
    # The UPDATE reserves the attempt and holds the write lock until commit.
    expected = (
        db.scalar(select(EmailChallenge.digest).where(*identity))
        if attempted.rowcount == 1
        else None
    )
    if expected is None or not hmac.compare_digest(
        expected, code_digest(body.key, body.purpose, body.code)
    ):
        db.commit()
        raise HTTPException(400, "invalid_code")
    grant = secrets.token_urlsafe(32)
    db.execute(
        update(EmailChallenge)
        .where(*identity)
        .values(grant_hash=digest(grant), expires=int(time.time()) + 600)
    )
    db.commit()
    return {"grant": grant}


def consume(db: Session, body: Completion, purpose: str):
    result = db.execute(
        delete(EmailChallenge).where(
            EmailChallenge.email == body.key,
            EmailChallenge.purpose == purpose,
            EmailChallenge.grant_hash == digest(body.grant),
            EmailChallenge.expires > int(time.time()),
        )
    )
    if not result.rowcount:
        raise HTTPException(400, "invalid_code")


def start_session(reader: Reader, request: Request, response: Response, db: Session):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    old = request.cookies.get(COOKIE, "")
    db.execute(
        delete(ReaderSession).where(
            (ReaderSession.expires <= now) | (ReaderSession.digest == digest(old))
        )
    )
    db.add(ReaderSession(digest=digest(token), reader_id=reader.id, expires=now + SESSION_SECONDS))
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=get_settings().public_site_url.startswith("https://"),
        samesite="lax",
        path="/api/",
    )
    return {"email": reader.email}


@router.post("/auth/register")
def register(body: Completion, request: Request, response: Response, db: Session = Depends(get_db)):
    consume(db, body, "register")
    reader = Reader(email=body.key, password_hash=passwords.hash(body.password))
    db.add(reader)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "account_exists") from exc
    return start_session(reader, request, response, db)


@router.post("/auth/reset", status_code=204)
def reset(body: Completion, db: Session = Depends(get_db)):
    consume(db, body, "reset")
    db.execute(
        update(Reader)
        .where(Reader.email == body.key)
        .values(password_hash=passwords.hash(body.password))
    )
    reader_id = db.scalar(select(Reader.id).where(Reader.email == body.key))
    db.execute(delete(ReaderSession).where(ReaderSession.reader_id == reader_id))
    db.commit()


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    rate(db, "login-ip", client_ip(request), 900, 60)
    rate(db, "login-email", body.key, 900, 15)
    db.commit()
    reader = db.scalar(select(Reader).where(Reader.email == body.key))
    if (
        not passwords.verify(body.password, reader.password_hash if reader else dummy_hash)
        or reader is None
    ):
        raise HTTPException(401, "credentials")
    # Serialize session creation with a simultaneous password reset.
    lock = db.execute(
        update(Reader)
        .where(Reader.id == reader.id, Reader.password_hash == reader.password_hash)
        .values(password_hash=reader.password_hash)
    )
    if not lock.rowcount:
        raise HTTPException(401, "credentials")
    return start_session(reader, request, response, db)


def current_reader(request: Request, db: Session = Depends(get_db)) -> Reader | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.scalar(
        select(Reader)
        .join(ReaderSession)
        .where(ReaderSession.digest == digest(token), ReaderSession.expires > int(time.time()))
    )


@router.get("/auth/me")
def whoami(reader: Reader | None = Depends(current_reader)):
    return {"email": reader.email if reader else None}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    db.execute(
        delete(ReaderSession).where(ReaderSession.digest == digest(request.cookies.get(COOKIE, "")))
    )
    db.commit()
    response.delete_cookie(COOKIE, path="/api/")


@router.put("/me/favorites/{paper_id}", status_code=204)
@router.delete("/me/favorites/{paper_id}", status_code=204)
def favorite(
    paper_id: str,
    request: Request,
    reader: Reader | None = Depends(current_reader),
    db: Session = Depends(get_db),
):
    if reader is None:
        raise HTTPException(401, "unauthorized")
    if request.method == "PUT":
        if db.get(Paper, paper_id) is None:
            raise HTTPException(404, "paper_missing")
        db.execute(
            insert_for(db, Favorite)
            .values(reader_id=reader.id, paper_id=paper_id)
            .on_conflict_do_nothing(index_elements=[Favorite.reader_id, Favorite.paper_id])
        )
    else:
        db.execute(
            delete(Favorite).where(Favorite.reader_id == reader.id, Favorite.paper_id == paper_id)
        )
    db.commit()
