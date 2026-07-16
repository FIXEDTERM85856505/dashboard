# SPL Dashboard 功能 Spec 索引

## 使用规则

- 状态仅允许 `planned`、`ready`、`in_progress`、`verified`。
- 开始前必须确认所有 `depends_on` 均为 `verified`。
- 一个阶段所有 Spec 验证完成后，才允许开始下一阶段。
- 每次只实施一份 Spec，并同时维护本表和该 Spec 的状态。

## 状态与依赖

| ID | 功能 | 状态 | 依赖 |
|---|---|---|---|
| P1-01 | 项目全栈工程基线 | verified | 无 |
| P1-02 | 核心领域模型 | verified | P1-01 |
| P1-03 | Dashboard | verified | P1-02 |
| P1-04 | 人才搜索与提名 | verified | P1-02、P1-03 |
| P1-05 | 岗位人才校准详情 | verified | P1-02、P1-04 |
| P2-01 | 规则引擎与提醒 | verified | P1-05 |
| P2-02 | Excel 导入导出 | verified | P1-05 |
| P2-03 | 审计、并发与生命周期 | verified | P2-01、P2-02 |
| P3-01 | SSO 与 RBAC | in_progress | P2-03 |
| P3-02 | 数据安全与隐私 | planned | P3-01 |
| P3-03 | 备份、可观测性与恢复 | planned | P3-02 |
| P4-01 | 内部部署 | planned | P3-03 |
| P4-02 | UAT 与生产验收 | planned | P4-01 |
| P4-03 | 运维与交接 | planned | P4-02 |

## 阶段门禁

### 阶段 1：全栈 MVP

真实 PostgreSQL 持久化路径可用，完成岗位 Dashboard、人才搜索与提名、刷新恢复以及岗位—人才校准详情和草稿保存。

### 阶段 2：数据与规则

业务规则、Reminder、Excel 事务导入导出、审计、软删除和乐观锁全部通过集成测试。

### 阶段 3：企业能力

企业 SSO、岗位级授权、HR 数据保护、备份恢复和结构化日志达到内部测试准入条件。

### 阶段 4：上线交付

内部环境部署、脱敏数据迁移、UAT、生产验收、操作说明和运维交接全部完成。

## 状态推进

```text
planned --依赖全部 verified--> ready --开始实现--> in_progress --全部验收通过--> verified
```

若验收失败，状态保持 `in_progress`；不得因时间或部分测试通过而提前标记完成。
