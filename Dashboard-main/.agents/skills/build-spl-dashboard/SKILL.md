---
name: build-spl-dashboard
description: 按仓库中的阶段 Spec 实施、测试和审查 SPL Dashboard。用于开始下一项功能、继续某项 Spec、验证阶段门禁、修复当前 Spec 缺陷，或检查实现是否满足验收标准；必须遵守根目录 AGENTS.md，且一次只推进一个满足依赖条件的 Spec。
---

# 构建 SPL Dashboard

## 执行流程

1. 定位仓库根目录，完整读取根目录 `AGENTS.md` 和 `specs/README.md`。
2. 使用用户指定的 Spec；若用户未指定，只选择状态为 `ready` 且所有 `depends_on` 均为 `verified` 的第一项。
3. 完整读取当前 Spec。仅当需要补充背景时，再读取 `交互式网页技术方案.md`。
4. 检查与当前功能有关的现有实现、测试和工作区差异。修改函数前先理解并保留原有逻辑。
5. 将当前 Spec 标记为 `in_progress`，只实现该 Spec 明确列出的范围；不得顺带重构其他功能。
6. 按 Spec 覆盖正常流程、失败流程、权限、数据一致性和自动化测试。中文注释和文档统一使用 UTF-8。
7. 运行 Spec 中规定的验证，并检查中文乱码、敏感数据、意外文件和无关改动。
8. 仅当全部完成条件均有验证证据时，将 Spec 和 `specs/README.md` 中的状态改为 `verified`，并将下一项已解锁的 Spec 改为 `ready`。
9. 汇报完成内容、验证命令、遗留风险和下一项可执行 Spec；验证失败时保持 `in_progress`，不得宣称完成。

## 边界

- 以当前 Spec 为功能验收来源，以 `AGENTS.md` 为全局工程约束。
- 不复制业务规范到本 Skill；接口、模型和规则以 `specs/` 为准。
- 不修改已验证功能，除非当前 Spec 明确要求且相应回归测试同步更新。
- 不在日志、URL、测试快照或示例数据中写入真实 HR 敏感信息。
