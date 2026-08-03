# 采集、补全与去重

## 基线采集

1. 从 `journals.json` 读取启用期刊。
2. 按 ISSN 调用 Crossref `/journals/{issn}/works`，使用游标完整分页。
3. 请求携带 `mailto` 和标识性 User-Agent，429 时遵循 `Retry-After` 或指数退避。
4. 清理 JATS/HTML，解析日期，拒绝未来日期与非研究性条目。
5. 规范 DOI 并生成后备指纹，合并已有文献。
6. 每 500 条提交。
7. 扫描截至本次 `to_date` 的最近 `ENRICHMENT_REQUEUE_DAYS`（默认 180）天，把可重试的缺失项重新设为 `pending`。
8. 写入 `ingestion_runs`，其中 `run_kind` 区分定时、手工、回溯与首次自动回填，`requeued_for_enrichment` 记录本次重排队数量。

`MAX_RESULTS_PER_JOURNAL` 是单期刊安全上限，不是日常截断目标。达到上限时 `truncated=true`，运维人员应分割时间窗重跑。

## 异步补全

Enricher 按发表日期从新到旧选取 `pending/processing` 文献。每个有界批次执行：

1. 按 DOI 批量查询 OpenAlex，重建摘要、合并 topics、引用量和 ID。
2. 如配置 Semantic Scholar Key，仅为仍缺摘要的 DOI 补全。
3. 用补全后的标题/摘要重算相关性。
4. 候选召回 + DeepSeek 结构化判定网络方法。
5. 对非 `other` 文献查询翻译缓存并补充中文。
6. 重建 `search_text`，设为 `complete`，每 10 条提交。

## 每日缺失项重试

每天 06:30 的 Crossref 增量合并完成后，还会扫描最近 180 天。以下已完成记录会重新进入 Enricher：

- 所有等级中英文摘要为空的文献；
- `core / proxy / eco` 中中文标题为空的文献；
- `core / proxy / eco` 中已有英文摘要但中文摘要为空的文献。

`other` 不属于既定翻译范围，因此仅缺中文字段不会造成无意义的永久重试。已经是 `pending/processing` 的记录不会重复计数；180 天以前的记录不会被每日扫描。Enricher 完成一次尝试后仍设为 `complete`，缺失项会在下一次日更再次入队，从而吸收 OpenAlex/Semantic Scholar 的迟到摘要与外部模型的暂时性失败。

## 字段溯源

`papers` 保存当前规范值，`paper_sources` 保存原始响应。摘要字段同时记录 `abstract_source`，整体记录 `primary_source/source_names`。这使 API 适合日常搜索，同时仍可对个别记录审计。

## 重跑策略

- 相同窗口重跑：用于验证幂等，第二次新增应为 0。
- 首页自动更新时间：只取最近一次成功的 `scheduled/bootstrap` 批次；人工 `--once` 与 `--backfill` 不改变该时间。
- 每日缺失项重试：由采集任务自动执行，不需要另设定时器；窗口可通过 `ENRICHMENT_REQUEUE_DAYS` 调整。
- 个别期刊失败：修复网络后重跑同一窗口，已成功期刊只会计入重复/更新。
- Enricher 中断：直接重启 `enricher`，`processing` 会重新入队。
- 达到安全上限：把大窗口拆成多个月或季度窗口。
