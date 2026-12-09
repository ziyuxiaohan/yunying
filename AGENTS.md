# Repository Guidelines

一期唯一实施与编码规范为 `需求文档/第一阶段-实施与编码规范.md`；后续业务变更维护该文档，历史归档仅用于追溯。客户工作簿与图片保持原样；示例和自动化测试只使用合成数据。不得输出 `.env.local`、`.secrets/`、数据库密码或聚水潭凭证。

## Structure

- `backend/app/`：FastAPI API、领域服务、PostgreSQL ORM、只读聚水潭集成与 worker。
- `backend/migrations/`：Alembic；已发布的 schema_v1 快照不可随现有模型变更。
- `backend/tests/`：领域规则与 RDS 隔离集成测试。
- `frontend/src/`：Vue 3、Vite、TypeScript、Element Plus；`frontend/tests/` 与 `frontend/e2e/` 为单元及浏览器测试。
- `deploy/`：容器与反向代理；`scripts/` 和根 `tests/` 保留只读联调工具。

## Commands

安装和配置见 README。后端：`.venv/bin/ruff check backend/app backend/tests backend/migrations`；`cd backend && ../.venv/bin/pytest -q`。RDS 集成：`RUN_DB_TESTS=1 ../.venv/bin/pytest -q`（在 backend 内），只建立/删除随机 `linlin_test_*`，不得清空开发/生产 schema。前端（frontend 内）：`npm ci`、`npm run typecheck`、`npm test`、`npm run build`、`npm run test:e2e`。工具：`python3 -m unittest discover -s tests -v`、`python3 scripts/verify_phase1_samples.py`。

迁移：在 backend 内运行 `../.venv/bin/alembic upgrade head`。本地后端：`APP_COOKIE_SECURE=false ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`；前端 `npm run dev`。同步与导出分别运行 `python -m app.jobs.worker --mode sync` / `--mode exports`，真实同步默认关闭。不得改动 RDS 非本项目对象。

## Review

钱数使用 Decimal/NUMERIC/JSON 字符串；入库金额不舍入，记账最多两位。价格键含供应商、款式编号及颜色规格，补价只影响本月。测试业务计算、权限、导入边界和异常重试；不以合成测试替代真实月度验收。文档需区分确认规则、设计默认与待验证。简短提交主题，说明背景、范围、假设和验证结果。
