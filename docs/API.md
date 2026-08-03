# API 参考

v1 API 只允许读取，统一前缀为 `/api/v1`。生产环境由 Caddy 对 API 与静态站点执行同一套 Basic Auth；API 不单独暴露公网端口。

## 文献列表

`GET /api/v1/papers`

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `q` | string | 搜索中英文标题、作者、期刊、关键词和摘要，最长 300 字符 |
| `date_from` / `date_to` | `YYYY-MM-DD` | 发表日期闭区间 |
| `journal` | string | 期刊名；多个值以逗号分隔，同字段内取并集 |
| `pool` | string | 期刊池；多个值以逗号分隔，同字段内取并集 |
| `tier` | string | `core,proxy,eco,other` 中的一个或多个 |
| `paper_type` | string | Crossref 文献类型 |
| `source` | string | 主来源，当前通常为 `crossref` |
| `network_method` | string | `social-network-analysis` 或 `complex-network-analysis` |
| `has_abstract` | boolean | 是否有英文摘要 |
| `has_translation` | boolean | 是否已有标题或摘要译文 |
| `sort` | string | `published_desc`、`published_asc`、`tier`、`discovered_desc`、`relevance` |
| `page` | integer | 从 1 开始 |
| `page_size` | integer | 1–100，默认 25 |

期刊和期刊池同时存在时采用条件组合：二者在当前数据中存在重合记录时取交集；完全不重合时取并集。仅传期刊或仅传期刊池时，另一个字段不参与筛选。这样既能精确限定某一池内的期刊，也能保留跨池组合检索。

响应包含 `items`、`total`、`page`、`page_size`、全部筛选分面以及 `last_updated_at`。`last_updated_at` 表示最近一次成功自动采集的启动时间，不会因异步补全或手工回溯改变；时间戳统一带 UTC 时区。期刊分面额外返回所属池 `group`，年份分面返回真实有文献的年份及数量，供前端联动和年份状态展示。筛选条件与页码由前端同步到 URL，可以复制链接复现结果。

本地 Agent 可使用 [LIS-Frontier-Skill](https://github.com/ChenKai22567/LIS-Frontier-Skill) 顺序读取这些接口。生产环境凭据必须通过 Agent 进程的 `LIS_FRONTIER_USERNAME`、`LIS_FRONTIER_PASSWORD` 环境变量提供，禁止放入 URL 或周报文件。

示例：

```text
GET /api/v1/papers?q=bibliometric&tier=core,proxy&sort=tier&page=1&page_size=25
```

## 文献详情

`GET /api/v1/papers/{id}`

返回规范化文献、双语内容、相关性判定理由、网络方法判定、OpenAlex/Semantic Scholar 标识符、来源记录和生成的 BibTeX。不存在时返回 `404`。

## 状态接口

- `GET /api/v1/stats`：总文献、启用期刊数、四种相关性数量和最近一次成功自动采集的启动时间。
- `GET /api/v1/runs/latest`：最近一次自动采集尝试的窗口、`run_kind`、成功/失败期刊、抓取/新增/更新/重复/重新补全/限流数量和错误摘要；失败尝试也会返回，重新补全数位于 `requeued_for_enrichment`。
- `GET /api/v1/health`：API 与数据库连通性；正常时为 `200` 与 `{"status":"ok","database":"ok"}`。

## 参数错误

FastAPI 对非法日期、页码、页大小和排序值返回 `422`。不支持的网络方法也返回 `422`。外部元数据只作为纯文本返回；服务端已经去除 JATS/HTML 标签。

## 性能说明

PostgreSQL 部署会启用迁移中定义的索引；常用日期、等级、期刊池与状态字段均有索引。v1 的模糊检索面向 5 万条以内数据。若规模继续增长，应把搜索条件迁移到 PostgreSQL `tsvector` 与 `pg_trgm` 的专用查询，而不是增加前端缓存。
