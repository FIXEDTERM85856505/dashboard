---
id: P2-02
phase: 2
status: verified
depends_on: [P1-05]
---

# Excel 导入导出

## 目标与用户故事

HR 管理员能够预览并确认 `position overview`、`position detail` 导入，冲突不会静默覆盖；也能够导出当前筛选结果用于受控离线处理。

## 范围

- 实现上传校验、标准化、预览、提交、批次记录和结果导出。
- 支持空格、大小写、Y/N、Excel 日期、弯引号、全角符号及多岗位单元格质量检查。
- 岗位按 `position_code` 匹配；人才优先按脱敏内部唯一标识匹配，仅姓名匹配进入人工冲突。
- 保存原始文件 SHA-256、批次号和行级来源，不长期保存未获授权的原文件。

## 接口与数据流

- `POST /api/v1/import/excel/preview` 返回新增、更新、冲突、错误和规范化预览及短期 preview token。
- `POST /api/v1/import/excel/commit` 只接受未过期、文件哈希一致的 preview token，并在单一事务提交。
- `GET /api/v1/export/excel` 沿用 Dashboard 筛选和岗位级授权。
- 上传只接受 `.xlsx`，限制文件大小、工作表名、行数和单元格长度。

## 工作簿契约

- `position overview` 必需列为 `position_code`、`division`；可选列为 `position_name`、`function_name`、`location`、`vacancy_risk`、`vacancy_triggers`、`incumbent_employee_ref`、`incumbent_name`。
- `position detail` 必需列为 `position_code`、`readiness`；人才库提名使用 `talent_employee_ref`，新增人才同时提供 `talent_name`，手工提名使用 `source_type=MANUAL`、`manual_input` 和 `nomination_note`。
- Detail 可选列为 `talent_division`、`talent_function`、`talent_location`、`current_position_since`、`cross_gb` 和 `nomination_note`。
- `readiness` 规范化为 `READY_NOW`、`READY_2_3_YEARS`、`READY_3_PLUS_YEARS`；布尔值接受大小写不敏感的 Y/N、Yes/No、True/False、1/0。
- 默认限制为文件 5 MiB、每工作表 5000 个非空数据行、单元格 2000 字符、预览 token 15 分钟；均由 `EXCEL_*` 环境变量配置。
- 在 P3-01 企业授权落地前，导入导出沿用阶段 1 的本地开发环境访问边界，不伪装为生产级 HR 管理员授权。

## 异常、安全与一致性

- 任一提交错误整体回滚；重复提交同一批次保持幂等。
- 公式不执行，外部链接和宏文件拒绝；错误信息不回显不必要的敏感单元格。
- 导出记录操作人、筛选条件、行数和时间，不在普通日志记录数据内容。

## 测试场景

- 合法工作簿、缺少工作表、错误日期、混合 Y/N、重名、冲突和超限文件。
- 预览后文件变化、token 过期、重复提交和事务回滚。
- 导出字段、筛选、权限和 Excel 打开兼容性。

## 完成定义

使用脱敏样本完成预览—提交—导出闭环，数据库与审计记录可追踪且失败不产生半导入数据。
