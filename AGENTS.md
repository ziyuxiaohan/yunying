# Repository Guidelines

一期唯一实施与编码规范为 [`docs/第一阶段-实施与编码规范.md`](docs/第一阶段-实施与编码规范.md)，覆盖业务规则、架构、数据结构、集成、界面、部署和验收；后续业务变更直接维护该文件，不新增平行的一期规范。README 只记录实际操作命令。文档目录已由 `需求文档/` 移至 `docs/`，README 与归档文档里的旧相对链接（`需求文档/…`、`历史归档/…`）可能失效，以磁盘实际路径为准；其余 `docs/第一阶段-*` 文件顶部带"历史归档"横幅，仅供追溯，不作为当前规则。

## 规范与文档

- 规范内用四类标记区分依据：**客户确认 / 设计默认 / 接口实测 / 待验证**；不得把未确认事项写成已确认要求。变更需求时同步规范并记录版本、日期、影响章节，旧文档与工作簿公式不独立决定一期行为。
- 引用客户工作簿行为时注明工作簿、工作表及单元格或公式；试验用副本。客户原始工作簿、图片保持原样，不重命名。
- 二期需求（费用分摊报表等）独立维护，不纳入一期编码。
- 不得输出 `.env.local`、`.secrets/`、数据库密码或聚水潭凭证；真实客户数据和 API 快照只存 `.secrets/`，`tests/fixtures/` 只放合成数据。

## Structure

- `backend/app/`：FastAPI API（`api/v1`）、领域服务（`domains/`）、ORM（`db/`）、`core/`（config/security）、只读聚水潭集成（`integrations/jushuitan`）、`jobs/`（worker、maintenance）。
- `backend/migrations/`：Alembic。env 导入 `app.core.config`，目标 schema 取根 `.env.local` 的 `APP_DB_SCHEMA`，只接受 `linlin_*` 或 `yunying_uat`，否则进程直接报错；`env.py` 拒绝迁移非空且未版本管理的 schema。`schema_v1.py` 是迁移 0001 的冻结模型快照，不可随现有模型修改。
- `frontend/src/`：Vue 3 + Vite + TypeScript + Element Plus（组件经 `unplugin-vue-components` 自动按需引入，无需手动 import）；`frontend/tests/` 为 vitest 单测，`frontend/e2e/` 为 Playwright。
- `scripts/`：聚水潭只读联调工具，仅用标准库、不写业务数据库，证据目录在 `.secrets/`（权限 0600）。
- 容器：根 `compose.yaml` 为 ECS 生产（用 `.env.local` 里 `API_IMAGE`/`WEB_IMAGE` 的 ACR 镜像）；`deploy/compose.yaml` 为本地构建校验（用根目录 `Dockerfile_backend`/`Dockerfile_frontend`）。

## Commands

仓库根 `.venv` 被后端与前端 e2e 共用：Playwright webServer 用 `../.venv/bin/uvicorn` 启动 8011 端口后端。安装：`python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.lock && .venv/bin/pip install --no-deps -e ./backend`。

- 后端检查：在仓库根运行 `.venv/bin/ruff check backend/app`（ruff 配置在 `backend/pyproject.toml`，py312、行宽 120）；测试在 `backend/` 内运行 `../.venv/bin/pytest -q`（单个文件如 `../.venv/bin/pytest -q tests/test_pricing.py`）。
- RDS 集成测试：在 `backend/` 内 `RUN_DB_TESTS=1 ../.venv/bin/pytest -q`，需 `.env.local` 可连阿里云 RDS（TLS `verify-full`，CA 在 `.secrets/rds/ApsaraDB-CA-Chain.pem`）；只建删随机 `linlin_test_*` schema，不得清空开发/生产 schema 或改动非本项目对象。
- 前端（在 `frontend/` 内）：`npm ci`、`npm run typecheck`、`npm test`（单测如 `npx vitest run tests/api.test.ts`）、`npm run build`、`npm run test:e2e`（要求根 `.venv`、8011/5176 端口空闲、`npx playwright install chromium` 或设 `PLAYWRIGHT_CHROMIUM_EXECUTABLE`；只登录查询，不创建真实业务资料）。
- 根目录工具：`python3 -m unittest discover -s tests -v`；`python3 scripts/verify_phase1_samples.py`（`--drill` 做合成样例库的备份恢复演练）。合成参考计算器不证明业务应用已实现对应规则，也不能替代真实月度验收。
- 迁移：在 `backend/` 内 `../.venv/bin/alembic upgrade head`。首个主管账号用 `../.venv/bin/python -m app.bootstrap` 初始化，密码只写入 `.secrets/application/initial-admin.json`，已有用户时不会重置。
- 本地运行：`APP_COOKIE_SECURE=false ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`（生产 HTTPS 必须保持 secure）；前端 `npm run dev`（`/api` 代理到 127.0.0.1:8000，可用 `VITE_API_TARGET` 改）。
- Worker 是两个独立进程：`../.venv/bin/python -m app.jobs.worker --mode sync` / `--mode exports`。真实同步默认关闭（`JST_SYNC_ENABLED=false`），启用前按规范确认系统启用日、供应商/价格资料和回补窗口。

## Review

- 钱数：PostgreSQL NUMERIC、Python Decimal、JSON 字符串；聚水潭 JSON 小数直接解为 Decimal，不得先过 float。入库计价金额按原值保存与导出，不舍入不截断；记账/期初金额最多两位小数，入库前校验并由 DB CHECK 约束。前端不用 `Number`/`toFixed` 参与业务计算。
- 价格匹配键＝供应商＋款式编号＋颜色及规格；各供应商分开维护价格，不得跨供应商借用。价格表补价只重匹配当前自然月，历史月（含上月待确认）不得重算。
- 测试需覆盖业务计算、权限、导入边界、异常重试；离线工具还需覆盖签名、令牌续期窗口、请求/响应处理、私有文件权限、错误脱敏、状态与日期窗口、有限分页、断点续跑及样例隔离恢复。
- 文档用简洁 Markdown、描述性标题、短段落，仅在便于比较时用表格；保持来源引用、日期和未决问题一致。
- 提交主题用简短祈使式（中文即可）；提交或 PR 说明背景、范围、假设、未决问题和验证结果。
