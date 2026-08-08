"""周报任务包的窗口、范围、格式、安全上限与缓存契约测试。"""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import briefing_api
from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import IngestionRun, Journal, Paper


def _paper(
    fingerprint: str,
    title: str,
    published: date,
    tier: str,
    journal: Journal,
    *,
    abstract: str = "",
    abstract_zh: str = "",
    title_zh: str = "",
    search_text: str = "",
    method_tags: list[str] | None = None,
) -> Paper:
    """创建字段完整但规模最小的周报测试文献。"""

    now = datetime(2026, 8, 8, 1, 0, tzinfo=UTC)
    return Paper(
        fingerprint=fingerprint * 64,
        title=title,
        title_zh=title_zh,
        abstract=abstract,
        abstract_zh=abstract_zh,
        authors=["测试作者"],
        journal_id=journal.id,
        journal_name=journal.name,
        publication_date=published,
        year=published.year,
        paper_type="journal-article",
        pool=journal.pool,
        tier=tier,
        relevance_reasons=[f"{tier}:test"],
        method_tags=method_tags or [],
        method_tag_status="confirmed" if method_tags else "not-applicable",
        method_tag_confidence=0.95 if method_tags else 1.0,
        method_tag_reasons=["测试方法证据"] if method_tags else [],
        keywords=["AI literacy", "bibliometrics"],
        source_names=["crossref", "openalex"],
        search_text=search_text or f"{title} {title_zh}",
        discovered_at=now,
        updated_at=now,
    )


def test_briefing_context_markdown_json_focus_and_paper(tmp_path, monkeypatch) -> None:
    """验证一行提示词入口与正式接口共享相同证据，不暴露 other 论文正文。"""

    engine = create_engine(
        f"sqlite:///{tmp_path / 'briefings.db'}",
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        journal = Journal(
            name="Journal of Documentation",
            issn="0022-0418",
            family="LIS",
            pool="info-methods-datamining",
        )
        session.add(journal)
        session.flush()
        session.add(
            IngestionRun(
                started_at=datetime(2026, 8, 7, 22, 30, tzinfo=UTC),
                finished_at=datetime(2026, 8, 7, 22, 31, tzinfo=UTC),
                status="success",
                run_kind="scheduled",
                from_date=date(2026, 7, 25),
                to_date=date(2026, 8, 8),
                journals_total=46,
                journals_succeeded=46,
            )
        )
        papers = [
            _paper(
                "a",
                "Explainable AI literacy",
                date(2026, 8, 8),
                "core",
                journal,
                abstract="A conceptual framework for explainable AI literacy.",
                abstract_zh="提出可解释人工智能素养框架。",
                title_zh="可解释人工智能素养",
                search_text="explainable ai literacy 可解释人工智能素养",
            ),
            _paper(
                "b",
                "Collaboration network study",
                date(2026, 8, 7),
                "proxy",
                journal,
                title_zh="合作网络研究",
                method_tags=["social-network-analysis"],
            ),
            _paper(
                "c",
                "Knowledge organization methods",
                date(2026, 8, 6),
                "eco",
                journal,
                abstract="A mixed-method comparison.",
            ),
            _paper(
                "d",
                "Unrelated materials science record",
                date(2026, 8, 5),
                "other",
                journal,
                abstract="This record must not enter current_papers.",
            ),
            _paper(
                "e",
                "Previous bibliometric paper",
                date(2026, 7, 31),
                "core",
                journal,
                abstract="Previous-window evidence.",
            ),
        ]
        session.add_all(papers)
        session.commit()
        core_id = papers[0].id

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/briefings/weekly",
                params={"as_of": "2026-08-08", "format": "json"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["window"] == {
                "timezone": "Asia/Shanghai",
                "current_from": "2026-08-02",
                "current_to": "2026-08-08",
                "previous_from": "2026-07-26",
                "previous_to": "2026-08-01",
            }
            assert payload["statistics"]["all_papers"] == 4
            assert payload["statistics"]["relevant_papers"] == 3
            assert payload["statistics"]["other_papers"] == 1
            assert payload["statistics"]["abstracts_available"] == 2
            assert payload["statistics"]["translations_available"] == 2
            assert [paper["tier"] for paper in payload["evidence"]["current_papers"]] == [
                "core",
                "proxy",
                "eco",
            ]
            assert len({paper["id"] for paper in payload["evidence"]["current_papers"]}) == 3
            assert payload["evidence"]["current_papers"][0]["primary_source"] == "crossref"
            assert payload["evidence"]["current_papers"][0]["updated_at"].endswith("Z")
            assert all(
                paper["title"] != "Unrelated materials science record"
                for paper in payload["evidence"]["current_papers"]
            )
            assert payload["evidence"]["previous_summary"]["relevant_papers"] == 1
            assert "数据概况" in payload["task"]["required_sections"]
            assert "不得补入接口外论文" in payload["task"]["instructions"]
            assert response.headers["etag"]
            cached = client.get(
                "/api/v1/briefings/weekly",
                params={"as_of": "2026-08-08", "format": "json"},
                headers={"If-None-Match": response.headers["etag"]},
            )
            assert cached.status_code == 304

            # 网页 Chat 的裸请求默认使用 JSON，并与正式版本化接口返回完全相同的证据。
            alias_json = client.get("/api/weekly", params={"as_of": "2026-08-08"})
            assert alias_json.status_code == 200
            assert alias_json.headers["content-type"].startswith("application/json")
            assert alias_json.json() == payload
            assert alias_json.headers["etag"] == response.headers["etag"]
            alias_cached = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08"},
                headers={"If-None-Match": alias_json.headers["etag"]},
            )
            assert alias_cached.status_code == 304
            weak_cached = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08"},
                headers={
                    "If-None-Match": f'"obsolete", W/{alias_json.headers["etag"]}'
                },
            )
            assert weak_cached.status_code == 304

            # 旧客户端可通过查询参数或 Accept 显式取得原 Markdown，且共享独立 ETag。
            markdown = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08", "format": "markdown"},
            )
            assert markdown.status_code == 200
            assert markdown.headers["content-type"].startswith("text/markdown")
            assert "# LIS Frontier 周报生成任务包" in markdown.text
            assert "Explainable AI literacy" in markdown.text
            assert "Unrelated materials science record" not in markdown.text
            assert markdown.headers["etag"] != alias_json.headers["etag"]
            accept_markdown = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08"},
                headers={"Accept": "text/markdown"},
            )
            assert accept_markdown.text == markdown.text
            assert accept_markdown.headers["etag"] == markdown.headers["etag"]
            markdown_cached = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08", "format": "markdown"},
                headers={"If-None-Match": markdown.headers["etag"]},
            )
            assert markdown_cached.status_code == 304
            explicit_json = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08", "format": "json"},
                headers={"Accept": "text/markdown"},
            )
            assert explicit_json.headers["content-type"].startswith("application/json")
            assert explicit_json.json() == payload
            rejected_markdown = client.get(
                "/api/weekly",
                params={"as_of": "2026-08-08"},
                headers={"Accept": "text/markdown;q=0, application/json"},
            )
            assert rejected_markdown.headers["content-type"].startswith("application/json")
            assert client.get(
                "/api/weekly", params={"format": "html"}
            ).status_code == 422

            focused = client.get(
                "/api/v1/briefings/weekly",
                params={"as_of": "2026-08-08", "focus": "AI literacy"},
            )
            assert focused.status_code == 200
            assert focused.json()["statistics"]["relevant_papers"] == 1
            assert focused.json()["focus"] == "AI literacy"

            unicode_focus = client.get(
                "/api/v1/briefings/weekly",
                params={"as_of": "2026-08-08", "focus": "可解释人工智能素养"},
            )
            assert unicode_focus.status_code == 200
            assert unicode_focus.json()["statistics"]["relevant_papers"] == 1

            empty = client.get(
                "/api/v1/briefings/weekly",
                params={"as_of": "2026-08-08", "focus": "没有匹配的研究方向"},
            )
            assert empty.status_code == 200
            assert empty.json()["statistics"]["relevant_papers"] == 0
            assert empty.json()["evidence"]["current_papers"] == []

            monthly = client.get(
                "/api/v1/briefings/monthly",
                params={"as_of": "2026-08-08"},
            )
            assert monthly.status_code == 200
            assert monthly.json()["window"]["current_from"] == "2026-07-10"
            assert monthly.json()["statistics"]["relevant_papers"] == 4

            paper = client.get(
                f"/api/v1/briefings/papers/{core_id}", params={"format": "markdown"}
            )
            assert paper.status_code == 200
            assert "# LIS Frontier 单篇速读任务包" in paper.text
            assert "核心问题" in paper.text
            assert client.get("/api/v1/briefings/papers/not-found").status_code == 404
            assert client.get(
                "/api/v1/briefings/weekly", params={"as_of": "not-a-date"}
            ).status_code == 422
            assert client.get(
                "/api/v1/briefings/weekly", params={"format": "html"}
            ).status_code == 422

            # 安全上限必须明确返回 413，不能只切掉列表尾部。
            settings = get_settings().model_copy(update={"briefing_max_papers": 2})
            monkeypatch.setattr(briefing_api, "get_settings", lambda: settings)
            oversized = client.get(
                "/api/v1/briefings/weekly", params={"as_of": "2026-08-08"}
            )
            assert oversized.status_code == 413
            assert oversized.json()["detail"]["matching_papers"] == 3
            assert oversized.json()["detail"]["pagination_url"].endswith(
                "/api/v1/papers?page=1&page_size=100"
            )
    finally:
        app.dependency_overrides.clear()
