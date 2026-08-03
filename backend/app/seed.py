"""把版本化的期刊池配置幂等同步到数据库。"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import Journal


def seed_journals(session: Session) -> int:
    """新增缺失期刊并刷新已有期刊的可变配置，返回处理条目数。"""

    settings = get_settings()
    entries = json.loads(settings.journals_path.read_text(encoding="utf-8"))
    # 先一次性读取并按 ISSN 建索引，避免每个配置项各发一条 SELECT；ISSN 是跨来源稳定的
    # 期刊标识，因此比名称更适合作为同步键。
    existing = {journal.issn: journal for journal in session.scalars(select(Journal)).all()}
    changed = 0
    for entry in entries:
        journal = existing.get(entry["issn"])
        if journal is None:
            journal = Journal(issn=entry["issn"], name=entry["journal"], pool=entry["pool"])
            session.add(journal)
        # 即使期刊已存在也覆盖配置字段，使 Git 中审核过的 JSON 成为业务规则的事实来源；
        # 文献数据不在这里删除，停用期刊只影响后续采集。
        journal.name = entry["journal"]
        journal.family = entry.get("family", "")
        journal.pool = entry["pool"]
        journal.scope_note = entry.get("scope_note", "")
        journal.active = entry.get("active", True)
        changed += 1
    # 整份配置在一个事务中提交，避免进程中断后只更新一部分期刊池。
    session.commit()
    return changed


def main() -> None:
    """提供可独立运行的建表与期刊同步命令。"""

    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        count = seed_journals(session)
    print(f"Seeded {count} journals")


if __name__ == "__main__":
    main()
