# 采集、补全与去重

## 基线采集

1. 从 `journals.json` 读取启用期刊。
2. 按 ISSN 调用 Crossref `/journals/{issn}/works`，使用游标完整分页。
3. 请求携带 `mailto` 和标识性 User-Agent，429 时遵循 `Retry-After` 或指数退避。
4. 清理 JATS/HTML，解析日期，拒绝未来日期与非研究性条目。
5. 规范 DOI 并生成后备指纹，合并已有文献。
6. 每 500 条提交，结束时写入 `ingestion_runs`。

`MAX_RESULTS_PER_JOURNAL` 是单期刊安全上限，不是日常截断目标。达到上限时 `truncated=true`，运维人员应分割时间窗重跑。

## 异步补全

Enricher 按发表日期从新到旧选取 `pending/processing` 文献。每个有界批次执行：

1. 按 DOI 批量查询 OpenAlex，重建摘要、合并 topics、引用量和 ID。
2. 如配置 Semantic Scholar Key，仅为仍缺摘要的 DOI 补全。
3. 用补全后的标题/摘要重算相关性。
4. 候选召回 + DeepSeek 结构化判定网络方法。
5. 对非 `other` 文献查询翻译缓存并补充中文。
6. 重建 `search_text`，设为 `complete`，每 10 条提交。

## 字段溯源

`papers` 保存当前规范值，`paper_sources` 保存原始响应。摘要字段同时记录 `abstract_source`，整体记录 `primary_source/source_names`。这使 API 适合日常搜索，同时仍可对个别记录审计。

## 重跑策略

- 相同窗口重跑：用于验证幂等，第二次新增应为 0。
- 个别期刊失败：修复网络后重跑同一窗口，已成功期刊只会计入重复/更新。
- Enricher 中断：直接重启 `enricher`，`processing` 会重新入队。
- 达到安全上限：把大窗口拆成多个月或季度窗口。
