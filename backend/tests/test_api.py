"""只读 API 的组合筛选、排序、自动批次时间与时区契约测试。"""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import IngestionRun, Journal, Paper


def test_read_only_search_and_filters(tmp_path) -> None:
    """构造最小多池数据集，验证多选逻辑和最新自动更新时间不受人工任务影响。"""
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        journal = Journal(name="Scientometrics", issn="0138-9130", family="LIS", pool="bibliometrics-evaluation")
        methods_journal = Journal(name="Information Processing & Management", issn="0306-4573", family="LIS", pool="info-methods-datamining")
        session.add_all([journal, methods_journal])
        session.flush()
        # SQLite 会丢弃时区偏移；响应 Schema 必须把这些 UTC 裸时间恢复成带 Z 的值。
        scheduled_at = datetime(2026, 8, 2, 22, 30, tzinfo=UTC)
        session.add_all(
            [
                IngestionRun(
                    started_at=scheduled_at,
                    finished_at=datetime(2026, 8, 2, 22, 31, tzinfo=UTC),
                    status="success",
                    run_kind="scheduled",
                    from_date=date(2026, 7, 20),
                    to_date=date(2026, 8, 3),
                    journals_total=2,
                    journals_succeeded=2,
                ),
                # 最近一次自动尝试即使失败也应出现在运行报告，但不能推进“最近更新”。
                IngestionRun(
                    started_at=datetime(2026, 8, 2, 22, 45, tzinfo=UTC),
                    finished_at=datetime(2026, 8, 2, 22, 46, tzinfo=UTC),
                    status="failed",
                    run_kind="scheduled",
                    from_date=date(2026, 7, 20),
                    to_date=date(2026, 8, 3),
                    journals_total=2,
                    journals_failed=2,
                ),
                # 更晚的人工任务不能覆盖首页“最近自动更新”。
                IngestionRun(
                    started_at=datetime(2026, 8, 2, 23, 30, tzinfo=UTC),
                    finished_at=datetime(2026, 8, 2, 23, 31, tzinfo=UTC),
                    status="success",
                    run_kind="manual",
                    from_date=date(2026, 8, 1),
                    to_date=date(2026, 8, 3),
                    journals_total=2,
                    journals_succeeded=2,
                ),
            ]
        )
        session.add(
            Paper(
                fingerprint="a" * 64,
                doi="10.1000/example",
                title="Bibliometric collaboration networks",
                title_zh="文献计量合作网络",
                authors=["Kaiyi Chen"],
                journal_id=journal.id,
                journal_name=journal.name,
                publication_date=date(2026, 8, 1),
                year=2026,
                pool=journal.pool,
                tier="core",
                method_tags=["social-network-analysis"],
                method_tag_status="confirmed",
                method_tag_confidence=0.96,
                method_tag_reasons=["Analyzes a collaboration network"],
                method_tag_source="deepseek",
                method_tag_model="test-model",
                search_text="bibliometric collaboration networks 文献计量合作网络 kaiyi chen scientometrics",
                discovered_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        session.add(
            Paper(
                fingerprint="c" * 64,
                doi="10.1000/methods",
                title="Complex network structure in information systems",
                authors=["Methods Author"],
                journal_id=methods_journal.id,
                journal_name=methods_journal.name,
                publication_date=date(2026, 7, 15),
                year=2026,
                pool=methods_journal.pool,
                tier="proxy",
                method_tags=["complex-network-analysis"],
                method_tag_status="confirmed",
                method_tag_confidence=0.94,
                search_text="complex network structure information systems",
                discovered_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        session.add(
            Paper(
                fingerprint="b" * 64,
                doi="10.1000/older",
                title="Earlier information study",
                authors=["Test Author"],
                journal_id=journal.id,
                journal_name=journal.name,
                publication_date=date(2026, 7, 1),
                year=2026,
                pool=journal.pool,
                tier="other",
                search_text="earlier information study test author scientometrics",
                discovered_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        session.commit()

    def override_db():
        """让 TestClient 与测试专用 SQLite 引擎共享同一会话工厂。"""
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            # 搜索、同维度多选与网络方法枚举均在数据库端执行。
            response = client.get("/api/v1/papers", params={"q": "文献计量", "tier": "core"})
            assert response.status_code == 200
            assert response.json()["total"] == 1
            assert response.json()["items"][0]["bibtex"].startswith("@article")
            network_response = client.get(
                "/api/v1/papers", params={"network_method": "social-network-analysis"}
            )
            assert network_response.status_code == 200
            assert network_response.json()["total"] == 1
            assert network_response.json()["facets"]["network_methods"][0]["count"] == 1
            multi_network = client.get(
                "/api/v1/papers",
                params={"network_method": "social-network-analysis,complex-network-analysis"},
            )
            assert multi_network.status_code == 200
            assert multi_network.json()["total"] == 2
            assert client.get(
                "/api/v1/papers", params={"network_method": "neural-network"}
            ).status_code == 422
            multi_tier = client.get("/api/v1/papers", params={"tier": "core,proxy", "sort": "tier"})
            assert multi_tier.status_code == 200
            assert [item["tier"] for item in multi_tier.json()["items"]] == ["core", "proxy"]
            multi_journal = client.get(
                "/api/v1/papers",
                params={"journal": "Scientometrics,Information Processing & Management"},
            )
            assert multi_journal.status_code == 200
            assert multi_journal.json()["total"] == 3
            overlap = client.get(
                "/api/v1/papers",
                params={
                    "journal": "Scientometrics",
                    "pool": "bibliometrics-evaluation,info-methods-datamining",
                },
            )
            assert overlap.status_code == 200
            assert overlap.json()["total"] == 2
            disjoint = client.get(
                "/api/v1/papers",
                params={"journal": "Scientometrics", "pool": "info-methods-datamining"},
            )
            assert disjoint.status_code == 200
            assert disjoint.json()["total"] == 3
            journal_groups = {
                item["value"]: item["group"]
                for item in multi_journal.json()["facets"]["journals"]
            }
            assert journal_groups == {
                "Scientometrics": "bibliometrics-evaluation",
                "Information Processing & Management": "info-methods-datamining",
            }
            assert multi_journal.json()["facets"]["years"] == [
                {"value": "2026", "count": 3, "group": ""}
            ]
            ascending = client.get("/api/v1/papers", params={"sort": "published_asc"})
            assert ascending.status_code == 200
            assert ascending.json()["items"][0]["doi"] == "10.1000/older"
            by_tier = client.get("/api/v1/papers", params={"sort": "tier"})
            assert by_tier.status_code == 200
            assert by_tier.json()["items"][0]["tier"] == "core"
            stats_response = client.get("/api/v1/stats")
            assert stats_response.status_code == 200
            assert stats_response.json()["last_updated_at"] == "2026-08-02T22:30:00Z"
            # 文献列表沿用同一自动批次语义，且人工任务不会成为“最新运行报告”。
            assert by_tier.json()["last_updated_at"] == "2026-08-02T22:30:00Z"
            latest_run = client.get("/api/v1/runs/latest")
            assert latest_run.status_code == 200
            assert latest_run.json()["run_kind"] == "scheduled"
            assert latest_run.json()["status"] == "failed"
            assert latest_run.json()["started_at"] == "2026-08-02T22:45:00Z"
            assert client.get("/api/v1/papers", params={"sort": "unsupported"}).status_code == 422
            # 公开接口必须保持只读，健康检查只验证数据库链路。
            assert client.post("/api/v1/papers").status_code == 405
            assert client.get("/api/v1/health").json()["status"] == "ok"
    finally:
        # 防止依赖覆盖泄漏到同一 pytest 进程中的其他模块。
        app.dependency_overrides.clear()


def test_stats_falls_back_to_legacy_run_after_migration(tmp_path) -> None:
    """升级当天尚无 scheduled 新记录时，历史成功批次仍应提供一次过渡时间。"""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'legacy.db'}",
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        session.add(
            IngestionRun(
                started_at=datetime(2026, 8, 2, 22, 30, tzinfo=UTC),
                finished_at=datetime(2026, 8, 2, 22, 31, tzinfo=UTC),
                status="success",
                run_kind="legacy",
                from_date=date(2026, 7, 20),
                to_date=date(2026, 8, 3),
            )
        )
        session.commit()

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/stats").json()["last_updated_at"] == "2026-08-02T22:30:00Z"
            assert client.get("/api/v1/runs/latest").json()["run_kind"] == "legacy"
    finally:
        app.dependency_overrides.clear()
