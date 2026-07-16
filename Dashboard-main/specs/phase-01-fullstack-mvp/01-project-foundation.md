---
id: P1-01
phase: 1
status: verified
depends_on: []
---

# 项目全栈工程基线

## 目标与用户故事

建立 React、FastAPI 与 PostgreSQL 可启动、可测试的工程基线。开发者能够通过一条 Compose 命令启动系统，并从浏览器确认前端路由和数据库健康状态。

## 范围

- 创建前端、后端、Alembic、Compose、环境变量示例和自动化测试基础设施。
- 建立 Dashboard、校准详情和 404 占位路由，不实现岗位、人才或提名业务。
- 提供 `GET /api/v1/health`，验证应用存活和数据库连接。
- 创建不含领域表的 Alembic 基线版本。

不包含领域模型、业务 API、认证、Nginx、HTTPS、真实数据或生产 Secret。

## 接口与数据流

`GET /api/v1/health` 返回：

```json
{"status":"ok","application":"ok","database":"ok"}
```

数据库不可用时返回 HTTP 503，`status` 为 `degraded`、`database` 为 `unavailable`，不得返回连接串或底层异常。

前端路由：

- `/`：Dashboard 工程占位页；
- `/positions/:positionId/talents/:talentId/calibration?year=YYYY`：校准详情占位页；
- 其他地址：404 页面。

## 异常、安全与一致性

- 配置缺失时启动失败信息必须指出配置项，但不得输出密码。
- API 校验错误和未处理错误使用统一错误信封；生产响应不暴露堆栈。
- `.env` 被 Git 忽略，`.env.example` 只包含本地公开占位值。
- 健康检查只执行只读 `SELECT 1`，不创建或修改数据。

## 测试场景

- 健康检查在数据库正常时返回 200，在数据库异常时返回 503。
- Dashboard、校准详情和 404 路由按地址渲染。
- 前端 lint、类型检查、单元测试、生产构建通过。
- 后端 Pytest、Alembic 基线升级和 Compose 配置解析通过。
- Skill 校验和 UTF-8 严格读取通过。

## 完成定义

- 三个 Compose 服务可启动，PostgreSQL 使用健康检查和持久化卷。
- 本地文档包含启动、测试和 Spec 推进方法。
- 仓库不包含真实 HR 数据或 Secret。
- 全部测试通过后，本 Spec 与索引改为 `verified`，P1-02 保持 `ready`。
