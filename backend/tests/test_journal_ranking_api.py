"""期刊分区对列表、分页、分面和详情的影响。"""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Journal, JournalJcrRank, JournalJcrSnapshot, JournalScuRank, Paper


def test_journal_rankings_in_list_detail_and_facets(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'rankings.db'}")
    factory = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)

    def paper(title: str, journal: Journal | None, day: int) -> Paper:
        return Paper(
            fingerprint=title,
            title=title,
            journal=journal,
            journal_name=journal.name if journal else "Unknown journal",
            publication_date=date(2026, 6, day),
            search_text=title.lower(),
        )

    with factory() as session:
        official = Journal(name="Official A", issn="0138-9130", pool="test")
        fallback_b = Journal(name="Fallback B", issn="1751-1577", pool="test")
        fallback_c = Journal(name="Fallback C", issn="2330-1635", pool="test")
        csv_only = Journal(name="CSV only", issn="1468-4527", pool="test")
        no_rank = Journal(name="Unranked", issn="0028-0836", pool="test")
        session.add_all([official, fallback_b, fallback_c, csv_only, no_rank])
        session.flush()
        session.add_all(
            [
                JournalJcrRank(journal_id=official.id, category="First category", quartile=3),
                JournalJcrRank(journal_id=official.id, category="Second category", quartile=2),
                JournalJcrRank(journal_id=official.id, category="Third category", quartile=3),
                JournalJcrRank(journal_id=fallback_b.id, category="Field A", quartile=4),
                JournalJcrRank(journal_id=fallback_b.id, category="Field B", quartile=1),
                JournalJcrRank(journal_id=fallback_c.id, category="Field B", quartile=4),
                JournalJcrRank(journal_id=fallback_c.id, category="Field C", quartile=3),
                JournalScuRank(journal_id=official.id, tier="A"),
                JournalScuRank(journal_id=csv_only.id, tier="B"),
                JournalJcrSnapshot(
                    data_year=2025,
                    edition_year=2026,
                    release_month=6,
                    source_url="https://example.com/rankings.pdf",
                    sha256="1" * 64,
                ),
            ]
        )
        papers = [
            paper("Needle official", official, 22),
            paper("Needle earlier", official, 3),
            paper("Needle fallback B", fallback_b, 21),
            paper("Needle fallback C", fallback_c, 20),
            paper("CSV only", csv_only, 2),
            paper("Unknown rank", no_rank, 1),
            paper("Unknown journal", None, 1),
        ]
        session.add_all(papers)
        session.flush()
        first_id = papers[0].id
        csv_only_id = papers[4].id
        unknown_id = papers[6].id
        session.commit()

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            result = client.get("/api/v1/papers", params={"jcr_quartile": "Q1,Q3", "page_size": 2})
            assert result.status_code == 200
            data = result.json()
            assert data["total"] == 4
            assert data["items"][0]["id"] == first_id
            assert data["items"][0]["jcr_quartiles"] == ["Q2", "Q3"]
            assert data["items"][0]["scu_social_tier"] == "A"
            assert data["items"][1]["scu_social_tier"] == "B"
            assert "jcr_ranks" not in data["items"][0]
            assert {item["value"]: item["count"] for item in data["facets"]["jcr_quartiles"]} == {
                "Q1": 1, "Q2": 2, "Q3": 3, "Q4": 2,
            }
            assert {item["value"]: item["count"] for item in data["facets"]["scu_social_tiers"]} == {
                "A": 2, "B": 2, "C": 1,
            }
            next_page = client.get("/api/v1/papers", params={"jcr_quartile": "Q1,Q3", "page_size": 2, "page": 2}).json()
            assert len(next_page["items"]) == 2
            assert next_page["items"][0]["scu_social_tier"] == "C"
            assert {item["id"] for item in data["items"]}.isdisjoint(item["id"] for item in next_page["items"])

            combined = client.get(
                "/api/v1/papers",
                params={"jcr_quartile": "Q3", "scu_social_tier": "A,B", "q": "needle", "date_from": "2026-06-21"},
            ).json()
            assert combined["total"] == 1
            assert combined["items"][0]["id"] == first_id
            for bad_params in ({"jcr_quartile": "Q0"}, {"scu_social_tier": "D"}):
                assert client.get("/api/v1/papers", params=bad_params).status_code == 422

            detail = client.get(f"/api/v1/papers/{first_id}").json()
            assert detail["jcr_ranks"] == [
                {"category": "First category", "quartile": "Q3"},
                {"category": "Second category", "quartile": "Q2"},
                {"category": "Third category", "quartile": "Q3"},
            ]
            assert detail["jcr_version"] == {"data_year": 2025, "edition_year": 2026, "release_month": 6}
            for paper_id, tier in ((csv_only_id, "B"), (unknown_id, None)):
                no_jcr = client.get(f"/api/v1/papers/{paper_id}").json()
                assert no_jcr["jcr_quartiles"] == []
                assert no_jcr["jcr_ranks"] == []
                assert no_jcr["jcr_version"] is None
                assert no_jcr["scu_social_tier"] == tier
    finally:
        app.dependency_overrides.pop(get_db)
