---
name: feature-map
description: 从用户视角定位与维护功能入口、跨功能流程和验收预期，发现未映射的界面控件、API、改动与失效检查。适用于排查截图反馈和增量回归。
---

# 功能地图

先找仓库已有产品说明、测试和用户反馈。读与任务相关的地图和历史失败，确定角色、入口、前置状态、操作与结果。没有地图时从真实应用验证受影响的路径。已有等效地图优先复用。无需为一次小改动补齐整个旧项目。

采用 JimMode 格式时，每个功能一个 `.jim/features/<id>.json`，跨功能场景同样建独立文件。地图描述可观察行为，不重复代码实现。以下字段名与 CLI 一致，示例路径需替换为实际文件。

```json
{
  "title": "查询公开目录",
  "entry": "/catalog",
  "preconditions": ["访客，测试数据包含一条记录"],
  "steps": ["打开目录", "点击名为查询的按钮", "等待结果区停止加载"],
  "expect": ["命中时显示记录", "未命中时显示空状态"],
  "files": ["ui/catalog.html", "ui/catalog.js", "api/catalog.py"],
  "surfaces": ["ui/catalog.html::page", "ui/catalog.html::button:lookup", "api/catalog.py::GET /catalog"],
  "checks": ["catalog-flow"]
}
```

优先用角色和可访问名称、标签、稳定的 data 属性。避免屏幕坐标和固定等待。流式界面注明完成信号及中断状态。权限、并发、动画、异常和跨页状态按风险记录。行为发生冲突时对照用户授权和旧测试，明确此处是在修复回归还是变更规格，再同步验收。

## 从发现到验证

在项目根运行 [Jim CLI](../cli-builder/scripts/jim.py)。下文的 JIM 为该文件的绝对路径。

- `python3 "$JIM" discover` 只读扫描静态 HTML 页面、常见控件及 Python 函数上带字面路径的 HTTP 装饰器。将确认的候选字符串原样填入 surfaces。行号生成的标识不稳定，优先补稳定标识。模板、动态路由、前缀、运行后生成的界面和业务语义可能误报或漏报。用[应用控制](../control-app/SKILL.md)观察实际状态，补充 steps、expect 和可执行检查。
- `coverage` 检查地图、文件、候选入口、工具、自测文件和历史教训之间的引用。`title`、`entry` 为非空字符串，`steps`、`expect`、`files`、`checks` 为非空字符串数组。files 是显式的项目相对文件路径，包含共享依赖，不能填 glob。surfaces 可省略。全量检查对未映射候选返回非零。部分接入可用 `coverage --feature catalog`，标明只验证该项，不声称全量覆盖。
- `verify --feature catalog` 检查映射、可选架构规则、工具自测，再执行对应命令。先核对[执行边界](../cli-builder/SKILL.md)。无参数 `verify` 对全项目执行，重复命令只执行一次。空选择或无有效结果都不会通过。
- Git 项目可给 discover、coverage、verify 添加 `--base origin/main`。从仓库根运行，确保目标引用和共同祖先可用。范围包含共同祖先以来的已提交、本地改动及未忽略的新文件。按触及的源文件、地图、教训和工具选择检查，扫描被触及文件内的全部候选。删除地图需显式复核。复查 unassigned_changes，特别是动态页面、配置和共享模块，必要时扩大到全量及原生回归。未知文件不自动推断业务归属。coverage 和 verify 在 --base 模式可加 --strict，任何未归属文件都会阻止通过。
- 分开报告已发现、已映射、已执行、已通过、阻塞和未覆盖。candidates 和 mapped 只统计扫描范围内的静态标识，coverage 仅证明声明关系有效。不能用静态条目数推算全部业务覆盖率。
