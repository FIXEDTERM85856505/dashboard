---
id: P1-02
phase: 1
status: verified
depends_on: [P1-01]
---

# 核心领域模型

## 目标与用户故事

建立 Position、Talent、Nomination、TalentAssessment 和 CalibrationResult 的 PostgreSQL 模型，使后续页面共享稳定标识和关系语义。

## 范围

- 使用 UUID 主键、UTC 时间戳和 Alembic 创建领域表、外键、唯一约束与必要索引。
- 定义 `READY_NOW`、`READY_2_3_YEARS`、`READY_3_PLUS_YEARS` 以及 `DROPDOWN`、`MANUAL` 枚举。
- 提供仓储和事务边界，不实现 Dashboard 聚合、规则提醒或审计表。
- 建立明显虚构的最小开发种子数据命令，默认不自动运行。

## 模型契约

- Position 以 `position_code` 唯一，保存事业部、职能、地点、现任人员引用和空缺风险字段。
- Talent 优先以脱敏 `employee_ref` 唯一，不使用姓名作为唯一键。
- Nomination 必须关联 Position；下拉来源必须有 `talent_id`，手工来源必须有非空 `manual_input`。
- CalibrationResult 由 `position_id + talent_id + calibration_year` 唯一定位，并包含 `version`。
- TalentAssessment 与 Talent 一对一；删除 Talent 时必须由服务层阻止仍有关联的破坏性删除。

## 异常、安全与一致性

- 所有写操作在单个事务中完成，数据库约束失败映射为稳定业务错误码。
- API Schema 不直接暴露 ORM 对象或完整员工引用。
- 迁移必须支持从空库升级和完整降级；不得在迁移中写入真实数据。

## 测试场景

- 空库升级、降级、再次升级成功。
- 唯一约束、外键和 Nomination 来源检查约束生效。
- 同一校准年度的重复关系被拒绝，不同岗位互不覆盖。
- 事务失败后不残留半写入数据。

## 完成定义

模型、Schema、仓储、迁移和数据库集成测试全部通过；P1-03 解锁为 `ready`。
