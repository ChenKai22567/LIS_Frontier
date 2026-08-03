"""提供跨来源字段规范化、稳定去重键、搜索文本和安全展示辅助函数。"""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# 上游可能返回裸 DOI、doi: 前缀或不同解析域名；统一剥离后才能让数据库唯一键真正跨来源。
DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)


def strip_markup(value: str | None) -> str:
    """移除外部元数据中的标签、解码实体并折叠空白。"""

    if not value:
        return ""
    # 元数据仅作为纯文本展示；在服务端提前去标签可避免前端被迫使用 innerHTML，并减少
    # JATS/XML 片段进入搜索索引。这里不是通用 HTML 清洗器，不保留任何标记语义。
    text = re.sub(r"<[^>]*>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def normalize_doi(value: str | None) -> str | None:
    """把 DOI 规范为不含解析 URL 的小写标识；空值返回 ``None``。"""

    if not value:
        return None
    normalized = html.unescape(value).strip().lower()
    for prefix in DOI_PREFIXES:
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
            break
    # 某些引用格式在 DOI 后附句点；去掉首尾句点和空白，但不改写 DOI 内部合法字符。
    normalized = normalized.strip().strip(".").strip()
    return normalized or None


def doi_url(doi: str | None) -> str:
    """为已规范化 DOI 生成统一 HTTPS 原文入口。"""

    return f"https://doi.org/{doi}" if doi else ""


def normalize_text(value: str | None) -> str:
    """生成适合规则匹配、去重和检索的 Unicode 规范文本。"""

    if not value:
        return ""
    # NFKC 合并全角字符和兼容字形，随后小写化并把标点归为空格；中文统一保留，确保
    # 中英文标题都能进入同一搜索管线。
    text = unicodedata.normalize("NFKC", strip_markup(value)).lower()
    text = re.sub(r"[^\w\u3400-\u9fff]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def paper_fingerprint(title: str, year: int | None, authors: list[str]) -> str:
    """为无 DOI 文献生成“标题＋年份＋第一作者”的稳定 SHA-256 指纹。"""

    # 第一作者在不同来源中通常比完整作者列表稳定；年份可区分同名年度报告，规范标题则
    # 吸收大小写和标点差异。哈希只用于唯一键，不承担加密用途。
    first_author = authors[0] if authors else ""
    payload = "|".join((normalize_text(title), str(year or ""), normalize_text(first_author)))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def text_hash(value: str) -> str:
    """计算原文内容哈希，作为翻译与模型判定缓存的失效依据。"""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parse_crossref_date(item: dict, end_date: date) -> date | None:
    """按可靠性顺序读取 Crossref 日期，并严格排除查询结束日之后的记录。"""

    # 印刷日期优先于在线日期，再回退到 issued/created；只补齐缺失月日为 1，不尝试猜测，
    # 从而让排序确定且未来日期过滤可验证。
    candidates = ("published-print", "published-online", "issued", "created")
    for key in candidates:
        parts = ((item.get(key) or {}).get("date-parts") or [[]])[0]
        if not parts:
            continue
        try:
            year = int(parts[0])
            month = int(parts[1]) if len(parts) > 1 else 1
            day = int(parts[2]) if len(parts) > 2 else 1
            parsed = date(year, month, day)
        except (TypeError, ValueError):
            continue
        # 一旦找到首个结构有效的候选就接受或拒绝，不用低优先级日期绕过未来日期检查。
        return parsed if parsed <= end_date else None
    return None


def build_search_text(*parts: object) -> str:
    """把标量和列表字段展平为统一规范化的全文搜索文本。"""

    flattened: list[str] = []
    for part in parts:
        if isinstance(part, list):
            flattened.extend(str(value) for value in part)
        elif part:
            flattened.append(str(part))
    return normalize_text(" ".join(flattened))


def redacted_url(url: str) -> str:
    """保留可诊断的 URL 结构，同时遮蔽常见查询参数凭据。"""

    split = urlsplit(url)
    query = []
    for key, value in parse_qsl(split.query, keep_blank_values=True):
        # 仅替换值而保留参数名，日志仍可判断认证方式和请求路径，却无法还原密钥。
        query.append((key, "***" if key.lower() in {"api_key", "key", "token"} else value))
    return urlunsplit((split.scheme, split.netloc, split.path, urlencode(query), split.fragment))


def make_bibtex(paper: object) -> str:
    """从文献对象生成紧凑 BibTeX；缺失字段会被自然省略。"""

    title = getattr(paper, "title", "")
    authors = getattr(paper, "authors", []) or []
    year = getattr(paper, "year", None) or ""
    journal = getattr(paper, "journal_name", "")
    doi = getattr(paper, "doi", None) or ""
    # 引用键只使用第一作者末段和年份，随后限制为 ASCII 字母数字；无法生成时使用 paper，
    # 保证输出始终是语法有效的最小条目。
    first_family = normalize_text(authors[0]).split(" ")[-1] if authors else "paper"
    key = re.sub(r"[^a-z0-9]", "", f"{first_family}{year}") or "paper"
    # 移除标题中的花括号，避免未配对字符破坏整个 BibTeX；作者用规范的 ``and`` 分隔。
    values = {
        "title": title.replace("{", "").replace("}", ""),
        "author": " and ".join(authors),
        "journal": journal,
        "year": year,
        "doi": doi,
    }
    lines = [f"@article{{{key},"]
    lines.extend(f"  {field} = {{{value}}}," for field, value in values.items() if value)
    lines.append("}")
    return "\n".join(lines)


def compact_json(value: object) -> str:
    """生成不转义中文、无多余空白的稳定 JSON 字符串。"""

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
