---
id: P1-03
phase: 1
status: verified
depends_on: [P1-02]
---

# Dashboard

## 目标与用户故事

校准会议参与者能够分页查看岗位及其提名概况，并按事业部、职能、地点、风险和关键词筛选，而无需一次下载全部 HR 数据。

## 范围

- 实现指标卡、筛选区和岗位表格的响应式页面。
- 实现 `GET /api/v1/dashboard/summary`、`GET /api/v1/positions` 和 `GET /api/v1/positions/{id}`。
- 表格展示 Division、Function、Position、Location、Incumbent、Risk Position、三个成熟度列及 Reminder 占位。
- 本 Spec 只读展示已有提名；编辑行为由 P1-04 实现，业务规则提醒由 P2-01 实现。

## 接口与数据流

- 岗位列表支持 `page`、`page_size`、`q`、`division`、`function_name`、`location`、`vacancy_risk`。
- 默认每页 25 条，最大 100 条；稳定按 `position_code` 排序。
- 响应返回总数、页码、岗位最小展示字段和按成熟度分组的提名摘要。
- Summary 与列表使用相同筛选语义；空结果显示清晰空状态而不是错误。

## 交互与异常

- 筛选变化取消过期请求并保留上一次有效数据，失败时提供重试。
- 表格支持键盘浏览、可见焦点和窄屏横向滚动。
- Incumbent 仅展示姓名，员工引用不得进入 URL 或页面源数据。
- 未找到岗位返回 404；非法分页参数返回统一 422 错误。

## 测试场景

- 分页、组合筛选、空结果、无效参数和岗位不存在。
- Summary 与筛选后的岗位集合一致。
- 前端加载、错误、重试和键盘访问路径。
- API 查询数量受控，避免逐行 N+1 查询。

## 完成定义

Dashboard 能从 PostgreSQL 端到端展示虚构测试数据，接口与可访问性测试通过；P1-04 解锁为 `ready`。
