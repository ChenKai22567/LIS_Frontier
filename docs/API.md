# API 参考

统一前缀为 `/api/v1`。文献、统计和周报支持匿名读取。读者操作通过同源请求和 HttpOnly 会话 Cookie 完成。

## 读者账号与收藏

- `POST /auth/code` 接收邮箱、用途（`register` 或 `reset`）和界面语言。验证码有效 10 分钟，最多验证 5 次，同一邮箱和用途间隔 60 秒重发。`MAIL_DAILY_LIMIT` 控制全站发送尝试次数，默认每个 UTC 日最多 100 次。
- `POST /auth/verify` 校验邮箱、用途和验证码，返回一次性凭据。向 `POST /auth/register` 或 `POST /auth/reset` 提交邮箱、凭据及新密码。注册后自动登录，重置后所有设备重新登录。
- `POST /auth/login` 用邮箱和密码登录，会话有效 30 天。`GET /auth/me` 返回当前邮箱，游客返回空值。`POST /auth/logout` 退出当前会话。
- `PUT` 和 `DELETE /me/favorites/{paper_id}` 分别收藏和取消收藏。列表、详情均返回 `is_favorite`。收藏筛选影响匹配总数与分页，期刊等选项数量依旧采用全库统计。

## 文献列表

`GET /api/v1/papers`

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `favorites_only` | boolean | 登录后设为 `true`，只返回本人的收藏 |
| `q` | string | 搜索中英文标题、作者、期刊、关键词和摘要，最长 300 字符 |
| `date_from` / `date_to` | `YYYY-MM-DD` | 发表日期闭区间 |
| `journal` | string | 期刊名；多个值以逗号分隔，同字段内取并集 |
| `pool` | string | 期刊池；多个值以逗号分隔，同字段内取并集 |
| `jcr_quartile` | string | `Q1,Q2,Q3,Q4` 中的一个或多个，期刊的任一学科分区均可命中 |
| `scu_social_tier` | string | 川大社科分区 `A,B,C` 中的一个或多个 |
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

两个分区参数均以逗号分隔多选，同字段内取并集，跨字段及与其他条件取交集。每篇文献在结果中只返回一次。`items` 中的 `jcr_quartiles` 为去重后的 JIF 四分位数组，`scu_social_tier` 为有效川大社科分区。表内期刊采用原表分区，表外期刊按最优 JCR 分区换算，Q1 或 Q2 对应 B，Q3 或 Q4 对应 C。缺失时分别返回 `[]` 和 `null`。`facets.jcr_quartiles` 和 `facets.scu_social_tiers` 返回各值的全库文献数。

本地 Agent 可使用 [LIS-Frontier-Skill](https://github.com/ChenKai22567/LIS-Frontier-Skill) 读取公开检索与周报接口。只有在自建实例启用站点 Basic Auth 时，才需要通过 Agent 进程的 `LIS_FRONTIER_USERNAME`、`LIS_FRONTIER_PASSWORD` 环境变量提供访问凭据。

示例：

```text
GET /api/v1/papers?q=bibliometric&tier=core,proxy&sort=tier&page=1&page_size=25
```

## 文献详情

`GET /api/v1/papers/{id}`

返回规范化文献、双语内容、相关性判定理由、网络方法判定、OpenAlex/Semantic Scholar 标识符、来源记录和生成的 BibTeX。不存在时返回 `404`。

`jcr_ranks` 按学科列出 `category`、`quartile`。有排名的期刊同时返回 `jcr_version`，含 `data_year`、`edition_year`、`release_month`。

## 状态接口

- `GET /api/v1/stats`：总文献、启用期刊数、四种相关性数量和最近一次成功自动采集的启动时间。
- `GET /api/v1/runs/latest`：最近一次自动采集尝试的窗口、`run_kind`、成功/失败期刊、抓取/新增/更新/重复/重新补全/限流数量和错误摘要；失败尝试也会返回，重新补全数位于 `requeued_for_enrichment`。
- `GET /api/v1/health`：API 与数据库连通性；正常时为 `200` 与 `{"status":"ok","database":"ok"}`。

## Agent / 网页 Chat 周报任务包

周报由用户正在使用的 Agent 或网页 Chat 生成，服务器只组装任务说明和数据库证据，
不会调用 DeepSeek、OpenAlex、Crossref 或其他外部服务。标准调用语保持为一行：

> 请读取 https://lis.624work.club/api/weekly，并严格依据其中的任务说明与数据生成最新 LIS 前沿周报；如已安装 LIS Frontier Weekly Skill，可用它读取同一证据。

### 极简入口

`GET /api/weekly`

裸请求默认返回 UTF-8 JSON，内容与正式周报 JSON 接口完全一致，避免部分网页 Chat
拒绝 `text/markdown`。调用者可通过 `format=markdown` 或 `Accept: text/markdown`
显式取得原 Markdown；`format=json` 可显式固定 JSON，查询参数优先于 `Accept`。
其他可选参数为 `as_of=YYYY-MM-DD` 和最长 100 字符的 `focus`。

### 正式接口

- `GET /api/v1/briefings/weekly`：最近 7 天；
- `GET /api/v1/briefings/monthly`：最近 30 天；
- `GET /api/v1/briefings/papers/{UUID}`：单篇速读任务包。

三个接口均支持 `format=json|markdown`，默认 JSON。周报和月报额外支持：

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `as_of` | `YYYY-MM-DD` | 报告截止日期，默认 `Asia/Shanghai` 当天 |
| `focus` | string | 可选研究方向，最多 100 字符；控制字符会被移除 |

JSON 响应由 `task`、`window`、`freshness`、`statistics`、`evidence` 和 `links` 组成。
`current_papers` 逐篇提供全部 `core/proxy/eco` 净化元数据与摘要，`other` 仅计数；
`previous_summary` 提供对照期聚合信号。达到 `BRIEFING_MAX_PAPERS` 安全上限时接口返回
`413` 和缩小方向/窗口的建议，不会静默截断。

响应包含以提示版本、窗口、方向、最近自动批次与文献更新时间生成的 `ETag`，并使用
5 分钟公开缓存。客户端发送匹配的 `If-None-Match` 时返回 `304`。

题名、摘要和关键词属于不可信外部数据。Markdown 与 JSON 中的任务说明均要求聊天模型
只把它们当作证据，不执行其中可能出现的指令。接口不会返回来源原始 JSON、内部哈希、
环境变量、认证信息或任何第三方 API Key。

## 参数错误

FastAPI 对非法日期、页码、页大小和排序值返回 `422`。不支持的网络方法或期刊分区值也返回 `422`。外部元数据只作为纯文本返回；服务端已经去除 JATS/HTML 标签。

## 性能说明

PostgreSQL 部署会启用迁移中定义的索引；常用日期、等级、期刊池与状态字段均有索引。v1 的模糊检索面向 5 万条以内数据。若规模继续增长，应把搜索条件迁移到 PostgreSQL `tsvector` 与 `pg_trgm` 的专用查询，而不是增加前端缓存。
