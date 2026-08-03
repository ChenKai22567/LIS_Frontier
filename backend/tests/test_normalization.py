# 元数据归一化测试：覆盖 DOI/指纹稳定性、查询结束日截断、JATS/HTML 纯文本化，
# 以及外部请求 URL 的 API Key 脱敏，防止重复入库、未来记录和日志泄密回归。
from datetime import date

from app.services.normalization import (
    normalize_doi,
    paper_fingerprint,
    parse_crossref_date,
    redacted_url,
    strip_markup,
)


def test_normalize_doi_and_fingerprint_are_stable() -> None:
    # 前置条件：同一 DOI 带解析器前缀与混合大小写；同一论文标题、作者含大小写和空白差异。
    # 动作与预期：DOI 归一为小写裸标识，语义相同的元数据生成完全一致的无 DOI 指纹。
    assert normalize_doi("https://doi.org/10.1000/ABC.1") == "10.1000/abc.1"
    first = paper_fingerprint("A Study of Science", 2026, ["Kaiyi Chen"])
    second = paper_fingerprint("  A study of science ", 2026, ["KAIYI CHEN"])
    assert first == second


def test_future_crossref_dates_are_rejected() -> None:
    # 前置条件：Crossref 在线发布日期比查询结束日恰好晚一天。
    item = {"published-online": {"date-parts": [[2026, 8, 3]]}}
    # 动作与预期：解析器以查询结束日为硬上界，并用 None 表示该未来日期不可入库。
    assert parse_crossref_date(item, date(2026, 8, 2)) is None


def test_markup_is_plain_text_and_keys_are_redacted() -> None:
    # 前置条件：摘要含 JATS 标签与 HTML 实体；URL 含明文 api_key 及普通分页参数。
    # 动作与预期：展示文本移除标签并解码实体，不执行外部标记；日志 URL 仅掩盖密钥值。
    assert strip_markup("<jats:p>Hello &amp; world</jats:p>") == "Hello & world"
    rendered = redacted_url("https://api.openalex.org/works?api_key=secret&per-page=10")
    assert "secret" not in rendered
    assert "api_key=%2A%2A%2A" in rendered
