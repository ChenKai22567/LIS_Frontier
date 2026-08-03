# 系统架构

## 组件

| 服务 | 职责 | 持久化 |
| --- | --- | --- |
| Caddy | HTTPS、Basic Auth、静态文件、API 反向代理、安全响应头 | `caddy_data` |
| Frontend | Next.js 静态导出，React 客户端查询 | 构建产物只读 |
| API | FastAPI 只读接口、参数校验、分页和分面 | PostgreSQL |
| Worker | Crossref 采集、规范化、去重、基线入库、日调度 | PostgreSQL |
| Enricher | OpenAlex/S2 补全、分类、DeepSeek 方法判定、翻译 | PostgreSQL |
| PostgreSQL | 规范文献、来源证据、翻译缓存、采集批次 | `lis_frontier_postgres_data` |
| Backup | 日/周 `pg_dump`、加密导出、恢复校验 | `./backups` 绑定目录 |

## 请求路径

```mermaid
flowchart LR
    U["团队浏览器"] -->|"HTTPS + Basic Auth"| C["Caddy"]
    C -->|"/api/*"| A["FastAPI"]
    C -->|"其他路径"| F["Next.js 静态文件"]
    A --> P[("PostgreSQL")]
    W["Worker"] --> P
    E["Enricher"] --> P
    B["Backup"] --> P
```

## 核心实体

- `journals`：46 种期刊的名称、ISSN、家族、期刊池和启用状态。
- `papers`：规范元数据、双语文本、相关性、网络方法标签与富化状态。
- `paper_sources`：每个数据源的外部 ID、原始 JSON 与抓取时间。
- `translations`：字段级翻译缓存。
- `ingestion_runs`：运行类型、时间窗、成功/失败期刊、新增/更新/重复、限流、截断与错误。运行类型确保人工回溯不会覆盖首页自动更新时间。

## 并发与故障语义

Worker 和 Enricher 使用不同 PostgreSQL advisory lock，可以并行工作，但同类任务不会重复执行。Worker 以 500 条为基线提交点；Enricher 先把有界批次设为 `processing`，然后每 10 条提交。容器在任何阶段重启后，唯一键与 `pending/processing` 重领保证可继续处理。

## 前端架构

Next.js 使用 `output: export`，生成 `/` 和 `/paper?id=<UUID>` 静态入口。浏览器从同源 `/api/v1` 读取数据。页面状态写入 URL，便于分享和刷新恢复。视觉 token、内容宽度、语言/主题切换与论文卡片延续个人博客。
