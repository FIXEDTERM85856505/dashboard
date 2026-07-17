# Talent Card Design QA

## Evidence

- source visual truth path: `/home/aah5sgh/dashboard/review/2.png`
- implementation screenshot path: `/tmp/talent-card-final.png`
- full-view comparison evidence: `/tmp/talent-card-final-comparison.jpg`
- focused region comparison evidence: `/tmp/talent-card-focus-top.jpg`, `/tmp/talent-card-focus-result.jpg`, `/tmp/talent-card-final-bottom.png`
- viewport: desktop `1672 × 941`; responsive check `390 × 844`
- state: 本地开发认证；从 Position Dashboard 点击一个具备内部 Talent UUID 的 Incumbent；2027 年只读 Talent Card

## Findings

- 无待处理的 P0、P1 或 P2 问题。
- 字体与排版：最终详情小字下限为 12px，标题、区块标题和正文层级清楚；长岗位上下文可以换行，移动端无截断。
- 间距与布局：人员、评估、检查项、Career Elements 和会议结果顺序与参考图一致；桌面内容由主区域滚动，移动端无横向溢出。
- 颜色与视觉 token：使用项目现有 Bosch 深蓝、亮蓝、状态色和边框 token；状态含义与参考图一致。
- 图片质量与素材：使用已有 Bosch Logo 资产。后端没有员工照片字段，因此采用不冒充真人照片的纯色姓名首字母回退；没有用 CSS 渐变或伪造人物图像。
- 文案与内容：保留参考图中的 Talent Calibration Record、Assessment、Career Elements、Checks 和 Calibration Meeting Result 业务结构；未补造数据库不存在的字段。
- 交互与可访问性：Incumbent 是键盘可达链接；点击后路由和标题正确；8 个文本区全部只读；不存在 Save Draft/Submit；DOM 不含 `employee_ref`；最终浏览器检查无 console error/warning。

## Intentional Differences

- 参考图以右侧抽屉呈现；用户本次要求“跳转”，实现采用独立页面路由并使用左上角返回键。信息层级与视觉语言保持一致，这属于预期产品适配。
- 参考图显示完整 Local ID、年龄和人物插画；当前最小数据契约不返回这些敏感字段，也没有员工照片，因此有意省略，不为视觉一致性泄露或伪造数据。
- 为满足此前的可读性要求，会议结果位于同一页面的下方滚动区域，而不是压缩到一个桌面首屏；已验证滚动到底部可完整查看。

## Comparison History

### Pass 1

- [P2] 多个详情标签低于 12px，缩放后影响扫描；头像使用 CSS 渐变作为视觉替代。
- Fix: 将详情标签、说明和状态文字提高到 12–14px；头像改为纯色首字母安全回退。
- Post-fix evidence: `/tmp/talent-card-final.png`、`/tmp/talent-card-final-comparison.jpg`；Chrome 计算出的详情最小字号为 12px。

### Pass 2

- 同视口全图及评估/检查项、Career Elements/会议结果聚焦复核完成。
- 无可执行的 P0、P1、P2 问题；桌面和移动端均无横向溢出，最终浏览器日志无错误或警告。

## Implementation Checklist

- [x] Dashboard 返回内部 `incumbent_talent_id`，不暴露 `employee_ref`
- [x] Incumbent 链接到独立只读 Talent Card 路由
- [x] 后端按岗位与当前 incumbent 关系授权并返回统一 404
- [x] 保持原 calibration 读取、保存和提交规则不变
- [x] 完成只读、返回、滚动、响应式和浏览器错误检查
- [x] 完成后端、前端自动化回归与生产构建

## Follow-up Polish

- 无阻塞性后续项。若将来后端提供合规头像资源，可在相同固定尺寸下替换首字母回退。

final result: passed
