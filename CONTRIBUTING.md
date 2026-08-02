# Contributing

## 开发约定

1. 从 `main` 创建短期分支，提交应只包含一个可解释的变更范围。
2. 不提交 `.env`、数据库、备份、认证文件、截图中的密钥或生产日志。
3. 数据模型变更必须新增 Alembic 迁移，不能修改已经发布的迁移文件。
4. 相关性词表修改时同步更新 `backend/app/config/profile.json`、测试和分类文档；网络方法规则还需更新 `backend/app/config/network_methods.json`。
5. 外部来源失败必须可降级，不能让 Crossref 主数据事务回滚。
6. 新的元数据字段必须说明来源优先级、合并规则、清洗规则与前端纯文本渲染方式。

## 提交前检查

```powershell
cd backend
.\.venv\Scripts\python -m ruff check app tests
.\.venv\Scripts\python -m pytest
cd ..\frontend
npm run lint
npm run typecheck
npm run build
```

前端改动还需在 390、1024、1440 像素下做浏览器回归。采集逻辑改动需用同一时间窗口连续执行两次，并证明第二次 `inserted=0`；日期逻辑必须证明没有晚于查询结束日的记录。

## 提交信息

使用简短动词开头，例如 `add enrichment queue`、`fix mobile pagination`。Pull Request 说明应包含动机、数据或界面影响、测试证据、迁移/回滚方式以及是否涉及密钥与外部 API 配额。
