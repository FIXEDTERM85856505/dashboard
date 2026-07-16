---
id: P2-03
phase: 2
status: verified
depends_on: [P2-01, P2-02]
---

# 审计、并发与生命周期

## 目标与用户故事

多名编辑者能够安全协作，系统不会静默覆盖较新修改；管理员能够追踪关键变更、恢复误删提名并管理校准结果状态。

## 范围

- 为 Position、Nomination、Assessment 和 CalibrationResult 引入版本控制与统一冲突响应。
- Nomination 删除改为软删除，支持管理员恢复；普通列表只显示有效记录。
- 校准状态支持 `DRAFT`、`SUBMITTED`、`REOPENED`；提交后只读，授权管理员可重开。
- 创建不可变审计日志，覆盖创建、修改、删除、恢复、提交、重开、导入和导出。

## 接口与数据流

- 写请求携带 `version` 或 `If-Match`；版本不一致返回 409 和最新版本摘要，不自动覆盖。
- 提供管理员审计查询，按时间、用户、实体类型和动作分页筛选。
- 审计保存技术标识、允许字段的前后差异、请求 ID 和时间；敏感长文本只记录字段已变更。

### 已验证接口契约

- Nomination 更新使用 JSON `version`；软删除和恢复使用 `If-Match`。恢复接口为 `POST /api/v1/nominations/{nomination_id}/restore`。
- Assessment 与 CalibrationResult 写入使用 JSON `version`。提交和重开接口分别为 `POST /api/v1/positions/{position_id}/talents/{talent_id}/calibration/{year}/submit` 与 `/reopen`。
- 统一版本冲突响应使用 409、错误码 `VERSION_CONFLICT`，并在 `error.latest` 返回最新版本摘要。
- 审计查询接口为 `GET /api/v1/audit`，支持时间、操作者、实体类型、动作和分页筛选。
- 请求关联 ID 使用 `X-Request-ID`。`X-Local-Role: admin` 仅作为 P3-01 企业身份接入前的 development 管理员边界，不是生产授权方案。

## 异常、安全与一致性

- 业务数据和审计日志在同一事务提交。
- 审计记录禁止普通业务 API 修改或删除。
- 恢复操作重新运行唯一性和人才最多两岗规则，冲突时拒绝恢复。

## 测试场景

- 两客户端编辑冲突、重复提交、提交后修改、授权重开和未授权重开。
- 软删除后规则重算、成功恢复和冲突恢复。
- 每类关键动作均产生一条去敏审计记录；事务失败不留下孤立审计。

## 完成定义

并发和生命周期集成测试通过，所有关键写路径都有一致的版本检查和审计证据。

## 验证记录

2026-07-15 已完成：

- Python 3.12.13 与 PostgreSQL 16 环境下后端 50 项 Pytest 全量通过，`compileall` 和 `alembic check` 通过。
- 前端 ESLint、TypeScript、18 项 Vitest 与 Vite 生产构建通过。
- 两客户端及双导入批次并发冲突、软删除及恢复规则、提交只读及管理员重开、导入实体身份与版本过期、审计不可变与失败事务回滚均有自动化测试。
- 带软删除替代数据的迁移往返、incumbent 与 Talent 导入审计、导出自由文本去敏均有 PostgreSQL 自动化验证。
- Compose 三服务重建成功；迁移到 head 后健康接口返回应用与数据库均正常，两个前端直接路由返回 HTTP 200。
- 严格 UTF-8、替换字符、敏感凭据模式、差异空白和技术方案零修改检查通过。
- 两轮完成态代码审查发现的问题均已修复，最终复审结论为 Critical 0、Important 0，可合并。
