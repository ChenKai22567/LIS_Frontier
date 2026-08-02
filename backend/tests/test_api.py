from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Journal, Paper


def test_read_only_search_and_filters(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        journal = Journal(name="Scientometrics", issn="0138-9130", family="LIS", pool="bibliometrics-evaluation")
        methods_journal = Journal(name="Information Processing & Management", issn="0306-4573", family="LIS", pool="info-methods-datamining")
        session.add_all([journal, methods_journal])
        session.flush()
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
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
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
            assert client.get("/api/v1/papers", params={"sort": "unsupported"}).status_code == 422
            assert client.post("/api/v1/papers").status_code == 405
            assert client.get("/api/v1/health").json()["status"] == "ok"
    finally:
        app.dependency_overrides.clear()
