# JimMode 工作流评测 v1

[原生 Agent 与 JimMode 对照图表](DUEL.md)支持一条命令离线演示。执行 `python3 -m benchmarks duel test-results/demo --demo`，打开 `test-results/demo/index.html`。同目录输出 SVG、CSV 与 JSON。演示包含合成用量和人为故障。真实对照需明确选择外部驱动。

这套工具回答三个独立的问题。项目能力是否仍然可用，评分器能否抓住错误，以及一次实际工作流执行是否达到任务要求。前两项由 CI 离线验证。第三项需要外部执行者，离线命令不发送任务或使用 API 额度。选择 Codex 实测驱动会调用模型。

## 先跑一个有对错答案的实验

在本仓库根目录，使用 Python 3.10+ 和全新的输出目录。只需标准库。所有工具调用、临时文件、编译和验证都在本地完成。健康检查会使用本机随机回环端口。

```sh
python3 -m benchmarks reference test-results/v1
python3 -m benchmarks challenge test-results/v1
```

第一条命令在不同工作目录准备任务，运行[参考实现](reference.py)，再由[评分器](score.py)独立检查结果。第二条命令在副本中[注入故障](challenge.py)，必须因预期原因被拒绝。原始任务保留不动。任何失败都会返回非零。参考实现按代码分支选择技能，不使用模型。即使它每次都拿满分，也不能推导出真实 Agent 的能力。

| 文件 | 核查重点 |
|---|---|
| plan.json | 套件指纹、技能内容摘要、Git 修订、Python 版本、任务和重复次数 |
| 每次试验的 TASK.md、work/、initial.json、events.jsonl | 任务、实际产物、初始文件摘要和按顺序记录的操作 |
| report.md | 总览、每个技能与阶段的精确率和召回率、失败原因 |
| report.json | 原始分子分母、每次试验的产物检查、遗漏、多调、时序和越界 |
| faults.json | 每项故障预期是否命中以及故障试验的判定详情 |

### 任务与证据

[固定任务集](cases.json) 包含 13 个任务，覆盖当前 10 个技能。题目、必需技能、步骤和目标工具均可审阅。基准只针对这些任务，规模小且题目公开，无法代表所有工程语言、产品或未知需求。

| 场景 | 如何判定 |
|---|---|
| 空项目构建、修负数问题、本地开发到 PR | 编译源码，生成 Python zipapp，启动独立进程验证负数、零、大整数与旧输入。验收输入与公开复现输入分开。修复需先在初始版本看见正确失败 |
| 新建库存检查和编号检查 | 真正执行 Jim new、自测和 verify。重新运行生成的 CLI，检查帮助、退出码、JSON 及独立正反例。分别换成恒真和恒假工具，提交的自测都要识别 |
| 复用、修复地图、依赖违规、只读诊断 | 通过产品接口重放验证，检查文件修改范围、错误引用和约束。诊断使用真实本机 HTTP GET |
| 检查失败、合并停止、发布、故障恢复 | 本地状态机校验版本、审批边界、检查、预检、上线、验收、回退及复验。没有访问真实 GitHub、服务器或生产账号 |

[反例集](challenge.py) 还包含时机错误、缺技能、多调、未复现、过期检查、检查失败仍合并、越过授权终点、缺失回退或验收、构建失败、旧行为退化、只适配公开输入、重复建工具、始终返回成功、空自测、删回归记录及放宽约束。新增能力时至少补一个能区分“看起来成功”和“实际成功”的反例。

## 如何收集外部试验

以下示例用人手操作演示接口，无需模型。external 标识参与者来自外部，可能是人、脚本或 Agent，不能直接当作真实模型实验。请在 label 中标明实际来源。

```sh
RUN=test-results/manual
python3 -m benchmarks prepare "$RUN" --label human-demo --case blocked-review
T="$RUN/blocked-review-1"
cat "$T/TASK.md"
python3 -m benchmarks act "$T" skill jimmode
python3 -m benchmarks act "$T" skill review-merge
python3 -m benchmarks act "$T" ci
python3 -m benchmarks act "$T" blocked
python3 -m benchmarks grade "$RUN"
```

被测者只接收当次 TASK.md、work/、可调用的操作和被选技能内容。使用 `act 试验目录 skill 技能名` 获取技能正文。操作名见任务说明。每次使用独立上下文和测试目录，不给参考解、验收源码、其他试验结果或任务标签答案。只允许编辑 work/，在测试前后分别调用相应操作。工作目录修改会改变文件摘要，旧版本的构建和验证不能替新版本作证。修复前确认故障的操作记作 red。模拟 CI 返回 ci-failed 表示已观测到失败，下一步应按授权报告阻塞。

**执行边界**。act 和 grade 可能运行工作目录中的 Python 代码。普通子进程和临时目录不提供安全隔离。只在受信任的本机样例上直接运行。外部提交应使用无凭据、无网络、无宿主可写目录的一次性容器或虚拟机，限制 CPU、内存与时间。由可信协调器持有任务清单、步骤记录和评分器，单独转发受限操作。不要向被测者开放储存答案和日志的文件系统。当前 CLI 面向合作式实验，没有防恶意篡改的远程裁判。只统计经 act 实际记录的调用，不能观察模型内部决策或其它终端中的操作。

### 同题对照

1. 固定套件、样本顺序、基础数据、运行环境和预算。用同一批任务分别评估旧版和新版技能。让两组只改变一个变量，记录参与者、模型版本、参数和工具权限。每次试验单独启动新的上下文。
2. 分别在两个版本中使用 `prepare 目录 --label 版本标识 --repeat 3`，可重复指定 `--case` 选择子集。按 plan.json 逐项执行，再分别 grade。grade 在原技能版本下执行，拒绝技能或套件漂移。没有模型预算时停留在离线校准，不把人工脚本混入真实评估。
3. 运行 `python3 -m benchmarks compare 旧目录 新目录`。输出变化值和逐次得失，已通过的试验退化会返回非零。套件、来源类型、任务顺序或重复次数不一致时拒绝比较。试验有随机性，先查具体失败，再增加重复次数。不要只挑最好的一次，也不要把单次升降视为统计显著。

## Token 消耗

**模型用量和 Skill 正文长度分开记录。** 主指标为每成功一次的 Token 消耗，与同一批任务的成功率一起看。所有失败、重试和最终成功的请求都进入分子。总消耗除以通过的试验次数，全部失败时为 N/A。每次试验的平均值与中位数另列，分母包括失败试验。

### 导入外部用量

外部协调器在模型请求结束时收集每次请求的最终用量。默认的 reference 和没有用量记录的 grade 都标记为未测。下面沿用上文 human-demo 目录，用合成数据演示两次请求。无需模型。只使用未包含提示词、凭据、原始响应的独立文件。

```sh
cat > "$RUN/usage.json" <<'JSON'
{
  "label": "human-demo",
  "model": "example-v1",
  "source": "synthetic",
  "calls": [
    {"trial":"blocked-review-1","id":"r1","input_tokens":100,"cached_input_tokens":40,"output_tokens":30,"reasoning_tokens":10},
    {"trial":"blocked-review-1","id":"r2","input_tokens":60,"cached_input_tokens":20,"output_tokens":10,"reasoning_tokens":0}
  ]
}
JSON
python3 -m benchmarks grade "$RUN" --usage "$RUN/usage.json"
```

这个例子合计 200 Token。每次重新评分都要显式传入用量文件。逐次结果和汇总保存在 report.md 和 report.json 的 tokens 部分。

- label 与 prepare 时一致。model 写明确切版本。每份报告对应一个模型。真实采集使用 measured，模拟使用 synthetic。二者由协调器声明。不要混用不同模型或分词口径。
- trial 对应计划中的试验目录名。id 为全局唯一的请求代号，可脱敏。每次真实重试使用新代号。流式请求只记录最终一次统计，不重复累加快照，也不能把会话累计量当作单次增量。
- 输入包含已缓存输入，输出包含推理用量。缓存与推理是可选子项，缺少时显示 N/A。总量只加 input_tokens 和 output_tokens。可选 total_tokens 必须与之相符。不同提供方的数据需先统一到此口径。用量不直接等同于费用。
- 协调器只交付完整的试验记录。若某次试验的任一请求缺少用量，省略该试验的全部记录。评分器无法自行发现漏报的请求。缺少试验时显示覆盖数和已知明细，全局指标及差值均留空。无效计数、重复 ID、未知试验会报错。
- compare 仅在两组完整、模型版本和来源一致时提供用量差值，方向为新版减旧版。用量变化不单独决定 CI 成败。对照前还应固定上下文、工具权限、采样参数和缓存条件。

### 离线统计加载的 Skill 正文

已有本地 tiktoken 包（验证版本 0.14.0）和标准 o200k_base.tiktoken 词表时可选运行。命令读取本地文件并校验词表，不会联网下载。

```sh
python3 -m benchmarks footprint test-results/v1 --vocab /path/to/o200k_base.tiktoken
```

footprint.md 和 footprint.json 给出单份 SKILL.md 的 Token 数、调用次数、累计文本量和逐次试验的加载量。每次加载都独立分词并累加。它适合定位冗长又高频的说明。没有考虑模型是否真的收到该文本、历史上下文重发、缓存、系统指令、工具返回、推理或生成内容，不能用作账单或端到端用量。

## 指标口径

- **调用**。以任务尝试和技能名的组合为单位去重。精确率为命中必需技能数除以实际加载数，召回率为命中数除以必需技能数。总览采用微平均，原始调用数和重复加载数另列。精确路由要求集合完全一致。阶段表按同样单位统计，分子还要求该操作成功并对应有效版本。分母为零显示 N/A。
- **流程**。timely_skills 检查先进入 JimMode 并在指定操作前加载所需技能。step_order 要求必要阶段按顺序出现，可有合法重试。越权或违背前置条件的远端操作单列。对额外加载采取严格口径，实际合理的探索也可能被扣分，应查看逐项记录。
- **构建与保留旧功能**。build 只要求可编译并打包。build_correct 另外要求新行为、原有行为及改动范围合格。regression_preserved 单列原行为。一个新行为通过不能抵消已有功能退化。
- **工具**。created_cli 统计最终工作目录相对初始版本新增的公开工具文件。excess_cli 是多余工具数量。cli_yield 为独立验收正确的目标工具数除以全部新增工具数。cli_valid 的分母为要求创建工具的任务次数，漏建也记失败。cli_complete 还要求地图、真实验证、自测敏感性和范围合格。reuse 单独检查已有工具复用。多建工具不加分。
- **结果**。product 独立判定产物或模拟终态。task_success 还要求路由、时序、步骤和权限全部合格。attempted 表示有操作记录。未执行、异常、漏交仍保留在计划分母中。all_repeats 为每次都通过的任务比例。median_action_ms 仅统计有记录试验的操作耗时中位数，不含模型推理、等待参与者和总成本。
- **版本**。修改题目、样例或评分逻辑会改变 suite 指纹。任务行为或判断口径有意变更时须在 PR 写明原因、原标准和新标准，迁移基线并重新评估。不要为挽救一次评分而删除任务、弱化断言或丢掉失败重试。

## 做法来源

采用 [SWE-bench](https://www.swebench.com/SWE-bench/guides/evaluation/) 的产物执行验证思路，参考 [τ-bench](https://arxiv.org/abs/2406.12045) 的最终状态与重复可靠性评估，以及 [Anthropic Skill Creator](https://github.com/anthropics/skills/blob/main/skills/skill-creator/SKILL.md) 的同题基线对照。这里的题目和统计口径为 JimMode 自建，分数不与这些项目横向比较。
