# 运营分析系统

一期业务应用已进入实现阶段：FastAPI 后端、隔离 PostgreSQL schema、Vue 3 管理端、登录与权限、基础资料/记账/采购查询 API 已建立。已实现串行同步 worker、记账录入与余额、导入预览确认和异步导出；完整月度回补及生产环境验收仍待完成；现有只读联调脚本继续作为接口证据工具。

一期唯一开发规范：[第一阶段实施与编码规范](需求文档/第一阶段-实施与编码规范.md)。业务规则、技术栈、目录、界面、接口及验收统一维护在该文件；原六份一期文档已归档，不再分别维护。本文仅提供当前工具的实际操作命令。

## 本地 RDS TLS 配置

连接参数保存在 `.env.local`，CA 证书链在 `.secrets/rds/ApsaraDB-CA-Chain.pem`。已配置 `PGSSLMODE=verify-full` 和指向该文件的绝对路径 `PGSSLROOTCERT`；TLS 连接及隔离 schema 迁移已验证。换开发机或部署容器时，需将 CA 放入实际可读路径并更新配置。账号密码和 `.secrets/` 均不提交。连接及权限证据以唯一规范第 13.1 节为准。

## 本地开发

要求 Python 3.12+、Node.js LTS 和可访问的阿里云 PostgreSQL 18 RDS。数据库配置位于根目录 `.env.local`，schema 默认 `linlin_dev`；ECS 客户测试可使用独立 schema `yunying_uat`。应用只接受隔离命名空间，迁移会拒绝将非空且未版本管理的 schema 当作本项目数据库。请勿把数据库账号密码或 `.secrets/` 提交到代码库。

安装并迁移后端：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
.venv/bin/python -m pip install --no-deps -e ./backend
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/python -m app.bootstrap
APP_COOKIE_SECURE=false ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

主管初始密码只写入 `.secrets/application/initial-admin.json`（私有权限），不会打印到终端；已有用户时初始化脚本不会重置密码。本地开发 API 文档：`http://127.0.0.1:8000/api/docs`。

另开终端运行前端：

```bash
cd frontend
npm ci
npm run dev
```

Vite 默认将 `/api` 转发到本地后端；本地 HTTP 使用 `APP_COOKIE_SECURE=false`，生产 HTTPS 必须保持 `true`。可用 `VITE_API_TARGET` 指定开发 API 地址。生产构建和检查：

```bash
npm run typecheck
npm run test
npm run build
```

后端检查及当前既有离线工具测试：

```bash
.venv/bin/ruff check backend/app
.venv/bin/python -m compileall -q backend/app
python3 -m unittest discover -s tests -v
python3 scripts/verify_phase1_samples.py
```

## 获取聚水潭 access_token

运行环境：Python 3.9 或以上，仅使用标准库，无额外依赖。

1. 将 `.env.example` 复制为 `.env.local`，填写 `JST_APP_KEY` 和 `JST_APP_SECRET`；也可通过同名环境变量配置，环境变量优先。不支持 shell 展开或多行值。
2. 执行：

   ```bash
   python3 scripts/jushuitan_token.py
   ```

3. 成功后，access_token、refresh_token、有效期保存在 `.secrets/jushuitan-token.json`。终端只输出保存位置及到期时间。令牌文件权限为 `0600`；新建的 `.secrets` 目录权限为 `0700`。`.env.local`、`.secrets/` 已加入 Git 忽略清单。

指定其他配置文件：`python3 scripts/jushuitan_token.py --env-file /path/to/credentials.env`。脚本不会输出凭证、签名原文或平台响应正文；失败不自动重试，避免重复获取令牌。

## 工具运行边界

已配置聚水潭采购入库及普通商品查询权限和开发出口白名单；未来阿里云出口需要单独配置。授权契约、字段/状态、有限实测结果和生产同步要求统一见唯一规范第 9—10 节；当前脚本仅只读联调，不写业务数据库，不承担生产调度或完整防漏保证。

刷新：`python3 scripts/jushuitan_token.py --refresh`。仅在到期前 24 小时内且尚未过期时发起请求；窗口外跳过，失败/过期停止。尚未部署生产定时续期，实际刷新验证待完成。

## 采购入库只读联调

```bash
python3 scripts/jushuitan_purchasein.py --begin 2026-12-01 --end 2026-12-07 --date-type 2 --max-requests 100
```

日期参数为不带时区的北京时间；`--date-type 2` 按入库时间，`0` 按修改时间。单次运行最多覆盖 31 天，自动拆为不超过 6 天的窗口，显式请求全部文档状态；默认串行请求并在请求间隔 1 秒，不进行并发压力探测。默认每次运行在 `.secrets/purchasein/` 下新建证据目录，文件权限 `0600`，终端只输出计数及已脱敏的错误摘要。

已有批次因请求上限中止时，可增加上限并使用 `--resume .secrets/purchasein/批次目录名` 续跑；起止日期、状态、page_size 和 date_type 必须一致。成功缓存页复用，失败页重新请求。max-requests 为缓存和新页总上限；已有页只用于证据复核，不证明生产数据库幂等。已兼容实际返回的 `datas=null, has_next=false` 空末页。

补充供应商款号的有限查询（最多 20 个已见 SKU）：

```bash
python3 scripts/jushuitan_sku.py --purchase-run .secrets/purchasein/20261208T001032686969Z
```

本应用的 `/open/sku/query` 查询权限已开通；在其他应用运行前需确认对应权限。工具不使用上传/更新接口。

此工具仅用于联调留证，不向业务数据库写入，不是生产同步任务。未完成分页或请求上限触发时标为不完整；`start_ts` 已观察到含边界行为，大规模并发分页语义仍待验证。真实客户数据不得复制到公开验收样例。

## 一期验收与恢复样例

```bash
python3 scripts/verify_phase1_samples.py
python3 scripts/verify_phase1_samples.py --drill
```

28 个合成案例位于 `tests/fixtures/phase1-acceptance.json`，覆盖价格、日期、余额、来源状态和跨月重算限制；校验器是验收参考计算器，不代表业务应用已实现。`--drill` 仅对新建的合成 SQLite 样例库进行一致性备份、隔离恢复及结果复核，结果保存在 `.secrets/acceptance-drill/`；不读取或恢复生产数据库。

## 验证

运行离线测试：

```bash
python3 -m unittest discover -s tests -v
```

最新结果：17 项测试通过；28 个离线验收参考案例通过，合成样例库隔离恢复通过。测试覆盖官方签名、令牌续期窗口、请求/响应处理、文件权限、错误脱敏、全状态/分窗/分页防护、断点续跑、空末页、有限商品查询及验收参考计算。已在不含凭证和客户工作簿的干净临时目录验证。业务后端、前端的检查命令见上文。采购入库已完成六天窗口和参考样本只读对账；完整月度回补、自然源更正、目标容量、阿里云部署和正式业务验收尚未完成。

## 后端与浏览器验证

```bash
cd backend
../.venv/bin/pytest -q
# 可选：真实 RDS 事务、导入与同步故障恢复测试；自动建立并清理随机 linlin_test_* schema。
RUN_DB_TESTS=1 ../.venv/bin/pytest -q
```

浏览器测试使用已初始化的开发主管账号（读取私有凭证文件，不打印密码），只登录、查询和打开表单，不创建真实业务资料：

```bash
cd frontend
npx playwright install chromium
npm run test:e2e
```

若机器已有兼容 Chromium，可设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指向实际可执行文件。测试自动启动 8011/5176 端口，请保证端口空闲。

## Worker 与容器运行

开发环境同步默认关闭。先确定系统启用日、供应商/价格资料和回补窗口，再在配置中设置 `JST_SYNC_ENABLED=true`；worker 每次查询均为聚水潭只读接口。不要在首次月度回补尚未核对时把它当作正式上线数据。导出 worker 独立运行，因此长时间同步不会阻塞导出：

```bash
cd backend
../.venv/bin/python -m app.jobs.worker --mode exports
# 另一终端运行同步 worker
../.venv/bin/python -m app.jobs.worker --mode sync
```

容器构建与本地校验：

```bash
docker compose -f deploy/compose.yaml config --quiet
docker compose -f deploy/compose.yaml build api web
docker compose -f deploy/compose.yaml run --rm migrate
docker compose -f deploy/compose.yaml run --rm bootstrap
# 在完成 HTTPS 反向代理、生产白名单和运行账号配置后启动
docker compose -f deploy/compose.yaml up -d api export-worker sync-worker web
```

首版部署前先将 ECS 的 `.env.local` 配为独立测试 schema `yunying_uat`（不能使用 `linlin_dev`）、`APP_COOKIE_SECURE=true`、含 HTTPS 测试域名的 `APP_ORIGINS`，并保持 `JST_SYNC_ENABLED=false`；CA 放在 `.secrets/rds/ApsaraDB-CA-Chain.pem`。首次发布后只在全新测试 schema 初始化一次主管账号。配置好私有 Git remote 并推送审核通过的提交后，ECS 克隆仓库，再按提交号发布：

```bash
git clone <private-repository-url> /opt/yunying
cd /opt/yunying
# 在服务器安全配置 .env.local 和 .secrets，不要从 Git 或本机复制开发凭证
bash deploy/scripts/deploy-commit.sh <commit-sha-or-tag>
```

`deploy-commit.sh` 要求服务器工作区干净、RDS CA 存在，并校验测试环境不会误用 `linlin_dev` 或启动聚水潭同步；随后检出指定 Git 版本、构建镜像、运行 Alembic 迁移并启动 API/导出 worker/Web，最后检查本机健康端点。它不会启动 `sync-worker` 或执行 bootstrap。测试环境要回滚时，先核对 Alembic 兼容性及 RDS 备份，再用同一脚本部署旧提交。

Web 仅绑定 ECS 本机 `127.0.0.1:8088`，由 HTTPS 网关转发；`APP_ORIGINS` 要改为实际访问源。容器 CA 固定挂载 `/app/.secrets/rds/ApsaraDB-CA-Chain.pem`；`.secrets` bind mount 的属主 UID/GID 必须与 `LINLIN_UID`/`LINLIN_GID` 一致（当前默认 1000），不要放宽秘密文件权限。迁移使用 PGUSER，业务服务可通过 APP_DB_USER/APP_DB_PASSWORD 使用独立 DML 账号。生产账号隔离、域名、证书和云备份由实际 ECS/RDS 环境落实，不把本地构建等同于已部署。

受限维护任务（按半年清理审计和作废/删除原内容、清理过期导出和登录事件），由维护账号按日调度：

```bash
docker compose -f deploy/compose.yaml run --rm maintenance
```

生产 RDS 自动备份、OSS 备份与隔离恢复实测仍按唯一规范第 13 节落实。当前不会自动更改 RDS 实例的备份策略。

本次验证：Python 3.12 容器后端 16 项、既有工具 17 项、合成参考 28 项、前端单元 3 项、浏览器流程 2 条通过；前端类型检查/构建及 Docker 镜像构建通过。供应商页可访问性扫描和 390px 溢出检查通过；其余正式验收边界见唯一规范。
