# SPL Dashboard

SPL Dashboard 是面向岗位继任与校准会议的内部 Web 应用。阶段 1、阶段 2 已通过验收，`P3-01` 企业 SSO 与 RBAC 正在实施；业务功能必须按 `specs/README.md` 的依赖顺序推进。

## 运行环境

- Node.js 22 或更高版本、npm；
- Python 3.12、pip；
- Docker 与 Docker Compose；
- PostgreSQL 16（使用 Compose 时无需单独安装）。

## 使用 Docker Compose 启动

1. 将 `.env.example` 复制为 `.env`，仅用于本地开发并修改本地密码。
2. 运行 `docker compose up --build`。
3. 打开 `http://localhost:5173`；健康检查位于 `http://localhost:8000/api/v1/health`。

`.env.example` 中的密码只是公开的本地占位值，不得用于共享或生产环境。

企业 OIDC 在 P3-01 中通过环境变量配置。staging 和 production 必须设置 `ALLOW_DEVELOPMENT_AUTH=false`、HTTPS 的 `OIDC_ISSUER`/`OIDC_JWKS_URL`、`OIDC_AUDIENCE` 及完整的 `VITE_OIDC_*` 前端参数（包括回调地址）；仓库不保存真实 IdP Secret 或令牌。本地身份仅在 Vite 开发模式、`VITE_APP_ENV=development` 且 `VITE_ALLOW_DEVELOPMENT_AUTH=true` 同时满足时启用，缺失或部分 OIDC 配置不会静默降级。

## 本地开发

前端：

```powershell
Set-Location frontend
npm install
npm run dev
```

后端需要 Python 3.12 和可访问的 PostgreSQL：

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload
```

## 验证

```powershell
Set-Location frontend
npm run lint
npm run typecheck
npm test -- --run
npm run build

Set-Location ..\backend
pytest
alembic upgrade head

Set-Location ..
docker compose --env-file .env.example config
```

## 按 Spec 推进

代理和开发者必须先阅读 `AGENTS.md`，再从 `specs/README.md` 选择依赖已满足的 `ready` Spec。项目 Skill 位于 `.agents/skills/build-spl-dashboard/`，可通过 `$build-spl-dashboard` 调用。

## 开发种子数据

P1-02 提供了不会自动执行的幂等开发种子命令。仅在 `APP_ENV=development` 且数据库迁移到最新版本后运行：

```powershell
Set-Location backend
python -m app.commands.seed_development
```

该命令只创建带 `DEV-` 前缀的虚构岗位、人才和提名，不得在生产环境启用。
