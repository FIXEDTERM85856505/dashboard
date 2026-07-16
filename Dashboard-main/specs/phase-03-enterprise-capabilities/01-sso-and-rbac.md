---
id: P3-01
phase: 3
status: in_progress
depends_on: [P2-03]
---

# SSO 与 RBAC

## 目标与用户故事

内部用户通过公司批准的 OIDC/SSO 登录，只能查看和编辑被授权岗位；系统管理员默认不能读取业务敏感内容。

## 范围

- 接入经 IT 确认的 OIDC 提供方，验证 issuer、audience、签名、有效期和必要声明。
- 建立 Viewer、Calibration Editor、HR Admin、System Admin 角色及岗位授权映射。
- 后端逐请求授权；前端权限只控制体验，不作为安全边界。
- 本地开发身份仅在显式 development 环境启用，production 启动时必须拒绝绕过配置。

## 接口与行为

- 提供当前用户最小资料及权限端点，不返回原始令牌。
- 列表、详情、搜索、写入、导入、导出和审计接口均应用岗位级过滤。
- 未认证返回 401，无权限返回 403，不用 404/403 差异泄露敏感实体是否存在。

### 已实现接口与配置契约

- `GET /api/v1/auth/me` 返回显示名称、邮箱、角色、岗位授权 ID 和全岗位标记，不返回 OIDC subject、Access Token 或 ID Token。
- API 接受 `Authorization: Bearer <token>`，固定验证 RS256 签名、`kid`、`iss`、`aud`、`exp`、`iat` 和 `sub`；签名密钥从受配置控制的 HTTPS JWKS URL 获取，未知 `kid` 的强制刷新受限频保护。
- 后端配置：`ALLOW_DEVELOPMENT_AUTH`、`OIDC_ISSUER`、`OIDC_AUDIENCE`、`OIDC_JWKS_URL`。
- 前端使用 Authorization Code + PKCE，配置：`VITE_APP_ENV`、`VITE_ALLOW_DEVELOPMENT_AUTH`、`VITE_OIDC_AUTHORITY`、`VITE_OIDC_CLIENT_ID`、`VITE_OIDC_REDIRECT_URI`、`VITE_OIDC_SCOPE`。
- `APP_ENV=production` 时必须关闭本地开发身份并提供三项后端 OIDC 配置，否则应用拒绝启动；`X-Local-Role` 不能绕过 Bearer 认证。

### 授权矩阵

| 角色 | 已授权岗位读取 | 已授权岗位校准与提名 | 导入/导出/审计 | 业务敏感数据 |
|---|---|---|---|---|
| Viewer | 允许 | 拒绝 | 拒绝 | 仅岗位授权范围 |
| Calibration Editor | 允许 | 允许 | 拒绝 | 仅岗位授权范围 |
| HR Admin | 全部岗位 | 允许 | 允许 | 允许 |
| System Admin | 拒绝 | 拒绝 | 拒绝 | 默认不可读取 |

非 HR Admin 对无授权岗位和不存在岗位均收到 403，避免通过响应差异探测业务实体。

## 测试场景

- 有效、过期、错误 audience、错误 issuer 和篡改令牌。
- 四角色的允许与拒绝矩阵，以及跨岗位越权和批量接口过滤。
- production 禁止开发身份绕过。

## 完成定义

身份配置通过内部评审，授权矩阵自动化测试全部通过，前后端不存在仅靠隐藏按钮的授权路径。

## 当前验证记录

2026-07-15 已完成本地自动化验证：

- Python 3.12.13 + PostgreSQL 16 下 62 项后端测试通过，覆盖 OIDC 密码学验证、JWKS 缓存/限频/故障熔断、四角色逐端点矩阵、岗位级过滤、共享评估授权、实体防探测和 production 禁止开发绕过。
- 前端 OIDC PKCE 接入完成；lint、TypeScript、22 项 Vitest 和生产构建通过。本地身份仅在显式开发环境与显式开关同时启用，缺失或部分 OIDC 配置会关闭访问。
- Alembic `20260715_0005` 已建立 SSO 用户、角色和岗位授权映射，迁移与模型漂移检查通过。
- Compose 的 PostgreSQL、API、前端均可重建启动；健康检查、当前开发身份、Dashboard 和校准详情直达路径通过本地运行验证。

保持 `in_progress`：当前环境尚未提供经 IT 确认的 issuer、audience、JWKS URL、前端 client ID/scope 和回调地址，无法完成真实企业 IdP 登录联调与内部配置评审。该外部门禁通过前不得将 P3-01 标记为 `verified`，也不得推进 P3-02。
