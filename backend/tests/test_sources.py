# 外部数据源适配器测试：通过 HTTP mock 验证 Crossref 分页参数约束、日期上界与非论文过滤，
# 并单独验证 OpenAlex 倒排索引摘要可以按词位无损重建。
from datetime import date

import httpx
import respx

from app.config import Settings
from app.services.sources import CrossrefClient, OpenAlexClient


@respx.mock
def test_crossref_filters_future_records_and_paginates() -> None:
    # 前置条件：同一模拟响应混合一篇有效论文、未来论文、卷期说明、关注声明与勘误。
    # next-cursor 同时模拟游标响应结构，确保客户端按生产协议读取分页元数据。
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
        # 动作：抓取 2026-08-01 至 2026-08-02 的目标期刊记录。
        records = client.fetch_journal(
            {"journal": "Scientometrics", "issn": "0138-9130", "pool": "bibliometrics-evaluation"},
            date(2026, 8, 1),
            date(2026, 8, 2),
        )
    finally:
        # 无论断言前是否异常都关闭 HTTP 客户端，避免连接资源泄漏影响其他测试。
        client.close()
    # 预期：请求不携带 sort/order（Crossref 禁止日期排序与 cursor 深分页组合，违例整页 400）。
    assert route.called
    assert "sort" not in route.calls.last.request.url.params
    assert "order" not in route.calls.last.request.url.params
    # 预期：未来日期及三类非研究论文条目全部排除，仅保留有效 DOI。
    assert [record["doi"] for record in records] == ["10.1000/valid"]


def test_openalex_abstract_reconstruction() -> None:
    # 前置条件：OpenAlex 以“词 -> 位置列表”而非连续字符串提供摘要。
    index = {"Science": [0], "moves": [1], "forward": [2]}
    # 动作与预期：按位置升序还原原句，词序和空格均保持可读。
    assert OpenAlexClient.reconstruct_abstract(index) == "Science moves forward"
