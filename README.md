# JimMode 2.0

把开发、验证、PR、合并和发布交给同一个 Agent。你指定目标项目、需求和停止位置。Agent 先使用项目已有能力，遇到可重复验证的缺口，就在该项目中编写、测试并保存专属命令。后续 Agent 可以从 Git 继承工具、功能地图和失败经验。

## 直接交给 Agent

> 读取本地 Jim_Develop_Skill 的 README.md 和 skills/jimmode/SKILL.md，按需读取同一版本的子技能。目标项目是「项目路径」，本次需求是「用户可观察的结果」。先查项目地图和已有工具，缺少可复用能力时在项目内实现 CLI 和自测。给出前后证据、实际运行的检查与未覆盖项。提交 PR 并跟进 CI，到这里停止。

按需把末句换成「仅在本地实现并验证」，或「满足评审与授权要求后合并，部署至指定环境并验收」。也可从已有 PR 接手。自动化依赖宿主的执行工具和授权，仓库不会自行启动后台 Agent。

已有本地原版时，在原仓库切换到已审查的 2.0 修订即可。保持整个 skills 目录的相对路径。可直接由 Agent 读文件，或按宿主机制安装。若存在同名旧技能，明确指定这份入口及同一提交下的相对路径，避免混用。无需把业务代码迁入本仓库。

## 一分钟试跑

在本仓库根目录，用 Python 3.10+ 运行。下面的示例检查目录编号，不需要 API、账号、浏览器或第三方包。

```sh
JIM="$PWD/skills/cli-builder/scripts/jim.py"
python3 "$JIM" --project examples/catalog doctor
python3 "$JIM" --project examples/catalog list
python3 "$JIM" --project examples/catalog run unique-id --help
python3 "$JIM" --project examples/catalog coverage
python3 "$JIM" --project examples/catalog verify --feature catalog
```

[示例项目](examples/catalog/.jim/) 包含命令、自测、功能地图和一条回归经验。把示例复制到临时目录，令两条数据编号相同，再次 verify 应当失败，而自测仍然通过。这能区分工具自身是否可信和产品是否符合要求。

## 在你的项目中增加一个命令

保持 JIM 为上面的绝对路径，ROOT 指向业务仓库。先只读检查，再按实际需要创建。命令名完全由目标项目决定。

```sh
python3 "$JIM" --project "$ROOT" discover
python3 "$JIM" --project "$ROOT" list
python3 "$JIM" --project "$ROOT" init
python3 "$JIM" --project "$ROOT" new check-export --description "验证导出结果"
python3 "$JIM" --project "$ROOT" test check-export
```

最后一步在刚创建时应失败。Agent 要补上真实检查及正反例，关联地图，重跑并提交业务仓库。创建工具只需新增局部文件。更换项目后使用各自的命令目录，全局分发器保持不变。

| 能力 | 入口 |
|---|---|
| 按任务范围串联各阶段 | [jimmode](skills/jimmode/SKILL.md) |
| 可运行基线、隔离与 CI | [project-harness-bootstrap](skills/project-harness-bootstrap/SKILL.md) |
| 开发、取证、提交评审 | [feature-test-pr](skills/feature-test-pr/SKILL.md) |
| 评审、合并与版本核对 | [review-merge](skills/review-merge/SKILL.md) |
| 部署验证及恢复 | [release-verify](skills/release-verify/SKILL.md) |
| 生成项目 CLI，自动发现并运行自测 | [cli-builder](skills/cli-builder/SKILL.md) |
| 浏览器、CDP 性能指标和本地 HTTP 检查 | [control-app](skills/control-app/SKILL.md) |
| 入口、用户路径、改动影响和检查引用 | [feature-map](skills/feature-map/SKILL.md) |
| 从失败样例沉淀可复现的检查 | [failure-learning](skills/failure-learning/SKILL.md) |
| 模块边界与可执行约束 | [architecture-guard](skills/architecture-guard/SKILL.md) |

## 覆盖与 CI

在受信任的隔离测试环境中固定技能版本。使用项目解释器和原生测试，按接入范围增加以下步骤。Git 增量模式从项目根执行，需要可用的共同祖先和目标引用。

```sh
python3 "$JIM" coverage --base origin/main
python3 "$JIM" verify --base origin/main
python3 "$JIM" verify
```

全量检查适合已完成映射的项目。逐步接入可用 `--feature ID`。静态发现目前支持 HTML 和部分 Python HTTP 路由。动态状态和权限等业务规则要通过人工确认及可执行场景补充。coverage 查声明与缺口，verify 才执行自测和业务检查。空选择不会算通过。未归属文件需要人工审阅。增量模式加 `--strict` 可让未归属改动直接导致检查失败。

项目工具可运行任意项目代码。审阅来源后再执行，使用无生产凭据的隔离环境。只在测试实例重放写操作。不要把私有数据、截图和 Trace 提交到技能仓库。

本仓库的 [CI](.github/workflows/jimmode.yml) 检验技能链接、示例、CLI 和浏览器驱动，不会自动修改其他项目的 CI。运行 `python3 -m unittest discover -s tests -v` 可做本地回归。缺少 Playwright 时跳过浏览器测试。完整验证可在独立虚拟环境安装 `tests/requirements.txt`，再运行 `python3 -m playwright install chromium` 或设置 `JIM_BROWSER=chrome` 使用已安装的 Chrome。

## 工作流基准与回归门禁

[原生 Agent 与 JimMode 对照图表](benchmarks/DUEL.md)支持一条命令离线演示。执行 `python3 -m benchmarks duel test-results/demo --demo`，打开 `test-results/demo/index.html`。同目录输出 SVG、CSV 与 JSON。演示包含合成用量和人为故障。真实对照需明确选择外部驱动。

[评测指南](benchmarks/README.md) · [任务集](benchmarks/cases.json) · [必跑测试](tests/required.txt)

在仓库根用 Python 3.10+ 执行。输出路径需为空闲的新目录。以下两步使用标准库和本机回环服务，不调用模型。

```sh
python3 -m benchmarks reference test-results/baseline
python3 -m benchmarks challenge test-results/baseline
```

打开 `test-results/baseline/report.md` 查看结果。第一步在 13 项任务中校准参考流程，第二步验证 17 个错误样例都会被正确拒绝。真实 Agent 需要另用 prepare、act、grade 收集执行记录。两类结果不能混算。

[Token 消耗](benchmarks/README.md#token-消耗)支持通过 grade --usage 导入每次请求的计数，统计包含失败和重试的每次成功用量。可选的 footprint 命令只度量 Skill 正文长度。

在安装测试依赖和浏览器后运行 `python3 tests/run_ci.py`，使用系统 Chrome 时设置 `JIM_BROWSER=chrome`。CI 会核对必跑测试的身份，缺失、跳过或失败均无法通过。每次 PR 和 main 推送生成摘要，并保留 14 天的评测报告。修改技能路由、必跑清单、题目或评分规则时，应在 PR 中单独说明影响和必要性。
