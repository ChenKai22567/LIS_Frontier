"""面向 Agent 与网页 Chat 的周报任务包只读接口。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.services.briefings import (
    BriefingContextBuilder,
    render_markdown,
    render_paper_markdown,
)

router = APIRouter(prefix="/api/v1/briefings", tags=["briefings"])
public_router = APIRouter(tags=["briefings"])
CACHE_CONTROL = "public, max-age=300"


def _etag_for_format(etag: str, response_format: str) -> str:
    """让 JSON 与 Markdown 拥有不同实体标签，避免跨格式错误返回 304。"""

    return etag.replace("-json\"", f"-{response_format}\"")


def _etag_matches(if_none_match: str | None, current_etag: str) -> bool:
    """按 GET 请求的弱比较语义匹配单个或多个实体标签。

    Nginx 压缩 JSON 后会把应用生成的强 ETag 改写为 ``W/`` 弱 ETag。浏览器把该值
    原样发回时，去掉弱标记后仍代表同一响应实体；同时兼容逗号分隔列表与 ``*``。
    """

    if not if_none_match:
        return False

    def normalize(value: str) -> str:
        candidate = value.strip()
        return candidate[2:].lstrip() if candidate.casefold().startswith("w/") else candidate

    normalized_current = normalize(current_etag)
    return any(
        candidate.strip() == "*" or normalize(candidate) == normalized_current
        for candidate in if_none_match.split(",")
    )


def _alias_format(
    response_format: Literal["json", "markdown"] | None,
    accept: str | None,
) -> Literal["json", "markdown"]:
    """确定极简入口的响应格式，显式查询参数始终拥有最高优先级。

    裸请求默认使用兼容性更好的 JSON。只有调用者明确声明接受 ``text/markdown``
    且没有传入 ``format`` 时才返回 Markdown；质量因子为 0 表示调用者拒绝该格式。
    """

    if response_format is not None:
        return response_format
    for media_range in (accept or "").split(","):
        segments = [segment.strip() for segment in media_range.split(";")]
        if not segments or segments[0].casefold() != "text/markdown":
            continue
        quality = 1.0
        for parameter in segments[1:]:
            key, separator, value = parameter.partition("=")
            if separator and key.strip().casefold() == "q":
                try:
                    quality = float(value.strip())
                except ValueError:
                    quality = 0.0
        if quality > 0:
            return "markdown"
    return "json"


def _response(
    report_kind: Literal["weekly", "monthly"],
    response_format: Literal["json", "markdown"],
    as_of: date | None,
    focus: str,
    if_none_match: str | None,
    session: Session,
) -> Response:
    """构造任务包并统一处理 ETag、缓存头和两种媒体类型。"""

    context, base_etag = BriefingContextBuilder(session, get_settings()).build(
        report_kind,
        as_of=as_of,
        focus=focus,
    )
    etag = _etag_for_format(base_etag, response_format)
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL, "Vary": "Accept"}
    if _etag_matches(if_none_match, etag):
        return Response(status_code=304, headers=headers)
    if response_format == "markdown":
        return Response(
            content=render_markdown(context),
            media_type="text/markdown",
            headers=headers,
        )
    return JSONResponse(content=jsonable_encoder(context), headers=headers)


@public_router.get("/api/weekly")
def weekly_prompt_alias(
    response_format: Literal["json", "markdown"] | None = Query(
        default=None, alias="format"
    ),
    as_of: date | None = None,
    focus: str = Query(default="", max_length=100),
    accept: str | None = Header(default=None),
    if_none_match: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> Response:
    """返回网页 Chat 使用的稳定入口；默认 JSON，按显式请求兼容 Markdown。"""

    selected_format = _alias_format(response_format, accept)
    return _response("weekly", selected_format, as_of, focus, if_none_match, session)


@router.get("/weekly")
def weekly_briefing(
    response_format: Literal["json", "markdown"] = Query(default="json", alias="format"),
    as_of: date | None = None,
    focus: str = Query(default="", max_length=100),
    if_none_match: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> Response:
    """返回最近 7 天与前 7 天的任务说明和完整相关文献证据。"""

    return _response("weekly", response_format, as_of, focus, if_none_match, session)


@router.get("/monthly")
def monthly_briefing(
    response_format: Literal["json", "markdown"] = Query(default="json", alias="format"),
    as_of: date | None = None,
    focus: str = Query(default="", max_length=100),
    if_none_match: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> Response:
    """返回最近 30 天与前 30 天的月报任务包。"""

    return _response("monthly", response_format, as_of, focus, if_none_match, session)


@router.get("/papers/{paper_id}")
def paper_briefing(
    paper_id: str,
    response_format: Literal["json", "markdown"] = Query(default="json", alias="format"),
    if_none_match: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> Response:
    """返回单篇速读任务和净化后的论文证据。"""

    context, base_etag = BriefingContextBuilder(session, get_settings()).build_paper(paper_id)
    etag = _etag_for_format(base_etag, response_format)
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL, "Vary": "Accept"}
    if _etag_matches(if_none_match, etag):
        return Response(status_code=304, headers=headers)
    if response_format == "markdown":
        return Response(
            content=render_paper_markdown(context),
            media_type="text/markdown",
            headers=headers,
        )
    return JSONResponse(content=jsonable_encoder(context), headers=headers)
