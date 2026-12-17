# Jim Develop Skills

把一个开发需求交给 `jimmode`，由同一个 Agent 依次执行开发、验证、评审、合并和发布。新项目会先建立可运行的基线。已有项目从当前进度接着做。

## 把这段话发给你的 Agent

```text
读取 https://github.com/Zch6111/Jim_Develop_Skill 的 README 和 skills/jimmode/SKILL.md，
按 jimmode 指引依次读取并执行所需 Skill。目标是我当前打开的项目。
需求为「填写你的需求」。请提交评审，检查通过且满足审批要求后合并，
按项目既有流程发布到「填写目标环境」，验证实际结果并返回前后截图、评审链接及发布证据。
```

只想开发到 PR 时，把最后两行改成「需求为……，提交 PR 并跟进 CI，到这里停止」。已有 PR 时可以直接给链接和发布目标。只收到本仓库链接时，先了解使用方式，等用户给出目标项目和需求。

## 给 Agent 的入口

1. 在目标项目之外获取本仓库，或通过托管平台读取文件。将所有引用固定在同一提交。保留目标项目工作目录。这个仓库只提供流程，目标仓库、分支、账号和部署环境都从用户任务及目标项目确定。
2. 打开 [jimmode](skills/jimmode/SKILL.md)。支持原生 Skill 的工具可以把 `skills/` 下五个目录一起安装到所用工具的技能目录，保留相对结构。已有同名版本先核对差异。也可直接读取 Markdown 执行，无需安装。链接无法读取时请用户提供仓库压缩包。
3. 这些文件由 Agent 解释执行。代码修改、终端、截图、远端评审和云部署分别依赖宿主工具及已授权的账号。缺失能力时做完能验证的部分，并说明余下动作。自动发现和无人值守能力取决于宿主。

| 可单独使用的 Skill | 负责的工作 |
| --- | --- |
| [project-harness-bootstrap](skills/project-harness-bootstrap/SKILL.md) | 把策划变成最小可运行版本、检查和 CI |
| [feature-test-pr](skills/feature-test-pr/SKILL.md) | 复现旧行为，开发和回归，提交 PR 或等效评审 |
| [review-merge](skills/review-merge/SKILL.md) | 跟进检查和反馈，核对批准版本并合并 |
| [release-verify](skills/release-verify/SKILL.md) | 选择发布渠道，验证版本和真实行为，处理回退 |

例如，合并即上线的项目由 Agent 跟进已有自动发布任务。手动上线的项目使用其发布工具。没有远端的项目可以交付带校验值的本地产物。验证截图、日志和凭据默认留在目标项目的受控环境中。
