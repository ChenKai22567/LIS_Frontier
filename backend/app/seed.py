from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import Journal


def seed_journals(session: Session) -> int:
    settings = get_settings()
    entries = json.loads(settings.journals_path.read_text(encoding="utf-8"))
    existing = {journal.issn: journal for journal in session.scalars(select(Journal)).all()}
    changed = 0
    for entry in entries:
        journal = existing.get(entry["issn"])
        if journal is None:
            journal = Journal(issn=entry["issn"], name=entry["journal"], pool=entry["pool"])
            session.add(journal)
        journal.name = entry["journal"]
        journal.family = entry.get("family", "")
        journal.pool = entry["pool"]
        journal.scope_note = entry.get("scope_note", "")
        journal.active = entry.get("active", True)
        changed += 1
    session.commit()
    return changed


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        count = seed_journals(session)
    print(f"Seeded {count} journals")


if __name__ == "__main__":
    main()
