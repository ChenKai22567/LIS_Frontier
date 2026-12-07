from datetime import date
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, update
from sqlalchemy.orm import Session

from app import accounts, reader_mail
from app.database import Base, get_db
from app.main import app
from app.models import (
    EmailChallenge,
    Journal,
    JournalJcrRank,
    JournalJcrSnapshot,
    JournalScuRank,
    Paper,
)


@pytest.fixture
def readers(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'readers.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                Paper(
                    id="older",
                    fingerprint="a",
                    title="Earlier LIS",
                    journal_name="Research",
                    publication_date=date(2020, 1, 1),
                    search_text="earlier lis",
                ),
                Paper(
                    id="newer",
                    fingerprint="b",
                    title="Recent LIS",
                    journal_name="Research",
                    publication_date=date(2026, 12, 1),
                    search_text="recent lis",
                ),
            ]
        )
        db.commit()

    @event.listens_for(engine, "before_cursor_execute")
    def require_sqlite_326(_connection, _cursor, statement, *_context):
        # Production SQLite predates RETURNING, even when the test runtime supports it.
        assert " RETURNING " not in " ".join(statement.upper().split())

    def get_session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    mail = {}
    monkeypatch.setattr(accounts.get_settings(), "auth_code_secret", "a" * 40)
    monkeypatch.setattr(accounts.get_settings(), "public_site_url", "http://testserver")
    monkeypatch.setattr(
        accounts,
        "send_code",
        lambda email, purpose, code, locale: mail.update({(email, purpose): code}),
    )
    app.dependency_overrides[get_db] = get_session
    try:
        with (
            TestClient(app, headers={"Origin": "http://testserver"}) as alice,
            TestClient(app, headers={"Origin": "http://testserver"}) as bob,
        ):
            yield alice, bob, mail, engine
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def verify(client, mail, email, purpose):
    body = {"email": email, "purpose": purpose}
    assert client.post("/api/v1/auth/code", json=body).status_code == 202
    data = {**body, "code": mail[email, purpose]}
    response = client.post("/api/v1/auth/verify", json=data)
    assert response.status_code == 200
    assert client.post("/api/v1/auth/verify", json=data).status_code == 400
    return {"email": email, "grant": response.json()["grant"], "password": "test-password-123"}


def test_verification_mail_respects_daily_limit(readers, monkeypatch):
    alice, _, mail, _ = readers
    monkeypatch.setattr(accounts.get_settings(), "mail_daily_limit", 1)
    for email, status in (("first@example.com", 202), ("second@example.com", 429)):
        response = alice.post("/api/v1/auth/code", json={"email": email, "purpose": "register"})
        assert response.status_code == status
    assert set(mail) == {("first@example.com", "register")}


def test_resend_smtp_uses_starttls_and_a_unique_idempotency_key(monkeypatch):
    settings = reader_mail.get_settings()
    for field, value in {
        "smtp_host": "smtp.resend.com",
        "smtp_port": 587,
        "smtp_starttls": True,
        "smtp_user": "resend",
        "smtp_password": "test-password",
        "mail_from": "LIS Frontier <verify@example.com>",
    }.items():
        monkeypatch.setattr(settings, field, value)
    smtp = MagicMock()
    connection = smtp.return_value.__enter__.return_value
    monkeypatch.setattr(reader_mail.smtplib, "SMTP", smtp)

    reader_mail.send_code("reader@example.com", "register", "000123", "zh")
    reader_mail.send_code("reader@example.com", "reset", "000456", "en")

    smtp.assert_called_with("smtp.resend.com", 587, timeout=10)
    connection.login.assert_called_with("resend", "test-password")
    assert connection.starttls.call_count == 2
    assert [call[0] for call in connection.method_calls] == ["starttls", "login", "send_message"] * 2
    registration, reset = [call.args[0] for call in connection.send_message.call_args_list]
    assert registration["Resend-Idempotency-Key"].startswith("lis-verification/")
    assert registration["Resend-Idempotency-Key"] != reset["Resend-Idempotency-Key"]
    assert "000123" in registration.get_content()
    assert "000456" in reset.get_content()


def test_accounts_sessions_and_favorites(readers):
    alice, bob, mail, _ = readers
    filtered = "/api/v1/papers?favorites_only=true"
    favorite = "/api/v1/me/favorites/older"
    assert alice.get(filtered).status_code == 401
    assert alice.get("/api/v1/papers/older").json()["is_favorite"] is False
    registration = verify(alice, mail, "alice@example.com", "register")
    response = alice.post("/api/v1/auth/register", json=registration)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert alice.post("/api/v1/auth/register", json=registration).status_code == 400
    assert alice.put(favorite).status_code == alice.put(favorite).status_code == 204
    assert alice.get(filtered).json()["total"] == 1
    assert alice.get(filtered + "&date_from=2021-01-01").json()["total"] == 0
    assert alice.get("/api/v1/papers/older").json()["is_favorite"] is True
    assert (
        bob.post(
            "/api/v1/auth/register", json=verify(bob, mail, "bob@example.com", "register")
        ).status_code
        == 200
    )
    assert bob.get(filtered).json()["total"] == 0
    assert bob.delete(favorite).status_code == 204
    assert alice.get(filtered).json()["total"] == 1
    assert bob.post("/api/v1/auth/logout").status_code == 204
    password = {key: registration[key] for key in ("email", "password")}
    assert bob.post("/api/v1/auth/login", json=password).status_code == 200
    assert bob.get(filtered + "&q=earlier&page_size=1").json()["items"][0]["id"] == "older"
    reset = verify(bob, mail, password["email"], "reset")
    reset["password"] = "replacement password"
    assert bob.post("/api/v1/auth/reset", json=reset).status_code == 204
    assert alice.get(filtered).status_code == bob.get(filtered).status_code == 401
    assert bob.post("/api/v1/auth/login", json=password).status_code == 401
    assert (
        bob.post("/api/v1/auth/login", json={**password, "password": reset["password"]}).status_code
        == 200
    )
    assert bob.get(filtered).json()["total"] == 1
    assert bob.delete(favorite).status_code == bob.delete(favorite).status_code == 204
    assert bob.get(filtered).json()["total"] == 0


def test_favorites_intersect_journal_rankings(readers):
    alice, _, mail, engine = readers
    with Session(engine) as db:
        journal = Journal(name="Research", issn="0138-9130", pool="test")
        db.add(journal)
        db.flush()
        db.execute(update(Paper).values(journal_id=journal.id))
        db.add_all(
            [
                JournalJcrRank(journal_id=journal.id, category="Field 1", quartile=1),
                JournalJcrRank(journal_id=journal.id, category="Field 2", quartile=3),
                JournalScuRank(journal_id=journal.id, tier="A"),
                JournalJcrSnapshot(
                    data_year=2025,
                    edition_year=2026,
                    release_month=6,
                    source_url="https://example.com/rankings.pdf",
                    sha256="1" * 64,
                ),
            ]
        )
        db.commit()

    registration = verify(alice, mail, "alice@example.com", "register")
    assert alice.post("/api/v1/auth/register", json=registration).status_code == 200
    assert alice.put("/api/v1/me/favorites/older").status_code == 204

    params = {"jcr_quartile": "Q1,Q3", "scu_social_tier": "A"}
    assert alice.get("/api/v1/papers", params=params).json()["total"] == 2
    params.update(favorites_only="true")
    combined = alice.get("/api/v1/papers", params=params)
    assert combined.status_code == 200
    data = combined.json()
    assert data["total"] == 1
    assert [paper["id"] for paper in data["items"]] == ["older"]
    assert data["items"][0]["is_favorite"] is True
    for excluded in ({"jcr_quartile": "Q2"}, {"scu_social_tier": "B"}):
        result = alice.get("/api/v1/papers", params={**params, **excluded})
        assert result.status_code == 200
        assert result.json()["total"] == 0


def test_verification_lifetime_and_attempt_limit(readers):
    alice, _, mail, engine = readers
    body = {"email": "reader@example.com", "purpose": "register"}
    assert (
        alice.post(
            "/api/v1/auth/code", json=body, headers={"Origin": "http://other.local"}
        ).status_code
        == 403
    )
    assert not mail
    assert alice.post("/api/v1/auth/code", json=body).status_code == 202
    first = mail.pop((body["email"], "register"))
    assert alice.post("/api/v1/auth/code", json=body).status_code == 202
    assert not mail
    wrong = str((int(first) + 1) % 1000000).zfill(6)
    for _ in range(5):
        assert alice.post("/api/v1/auth/verify", json={**body, "code": wrong}).status_code == 400
    assert alice.post("/api/v1/auth/verify", json={**body, "code": first}).status_code == 400
    with Session(engine) as db:
        assert db.scalar(select(EmailChallenge.attempts)) == 0
        db.execute(update(EmailChallenge).values(attempts=5, expires=1))
        db.commit()
    assert alice.post("/api/v1/auth/verify", json={**body, "code": first}).status_code == 400


def test_verification_can_succeed_on_last_attempt(readers):
    alice, _, mail, _ = readers
    body = {"email": "reader@example.com", "purpose": "register"}
    assert alice.post("/api/v1/auth/code", json=body).status_code == 202
    code = mail[body["email"], "register"]
    wrong = str((int(code) + 1) % 1000000).zfill(6)
    for _ in range(4):
        assert alice.post("/api/v1/auth/verify", json={**body, "code": wrong}).status_code == 400
    assert alice.post("/api/v1/auth/verify", json={**body, "code": code}).status_code == 200
