from datetime import date

import httpx
import respx

from app.config import Settings
from app.services.sources import CrossrefClient, OpenAlexClient


@respx.mock
def test_crossref_filters_future_records_and_paginates() -> None:
    route = respx.get("https://api.crossref.org/journals/0138-9130/works").mock(
        return_value=httpx.Response(
            200,
            json={
                "message": {
                    "items": [
                        {
                            "DOI": "10.1000/valid",
                            "title": ["Valid bibliometric paper"],
                            "author": [{"given": "Kaiyi", "family": "Chen"}],
                            "container-title": ["Scientometrics"],
                            "published-online": {"date-parts": [[2026, 8, 2]]},
                            "type": "journal-article",
                        },
                        {
                            "DOI": "10.1000/future",
                            "title": ["Future paper"],
                            "published-online": {"date-parts": [[2026, 8, 3]]},
                        },
                        {
                            "DOI": "10.1000/issue",
                            "title": ["Issue Information"],
                            "published-online": {"date-parts": [[2026, 8, 2]]},
                        },
                        {
                            "DOI": "10.1000/concern",
                            "title": ["Expression of concern: A prior article"],
                            "published-online": {"date-parts": [[2026, 8, 2]]},
                        },
                        {
                            "DOI": "10.1000/corrigendum",
                            "title": ["Corrigendum to a prior article"],
                            "published-online": {"date-parts": [[2026, 8, 2]]},
                        },
                    ],
                    "next-cursor": "next",
                }
            },
        )
    )
    settings = Settings(crossref_page_size=100, max_results_per_journal=100)
    client = CrossrefClient(settings)
    try:
        records = client.fetch_journal(
            {"journal": "Scientometrics", "issn": "0138-9130", "pool": "bibliometrics-evaluation"},
            date(2026, 8, 1),
            date(2026, 8, 2),
        )
    finally:
        client.close()
    assert route.called
    assert route.calls.last.request.url.params["sort"] == "published"
    assert route.calls.last.request.url.params["order"] == "desc"
    assert [record["doi"] for record in records] == ["10.1000/valid"]


def test_openalex_abstract_reconstruction() -> None:
    index = {"Science": [0], "moves": [1], "forward": [2]}
    assert OpenAlexClient.reconstruct_abstract(index) == "Science moves forward"
