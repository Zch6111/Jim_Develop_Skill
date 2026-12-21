# 原生 Agent 与 JimMode 同题对照

## 离线演示

在仓库根目录使用 Python 3.10+。输出目录必须是新目录。演示只用标准库、真实本机测试和回环 HTTP，无需账号、模型或浏览器驱动。

```sh
python3 -m benchmarks duel test-results/demo --demo
```

打开 `test-results/demo/index.html`。CI 在每次 PR 和 main 推送后生成相同的演示，下载解压 Actions 产物，打开其中的 `duel/index.html`。请保留同目录下的 SVG。

| 输出 | 用途 |
|---|---|
| index.html | 离线总览、分项条形图、两组数值和逐次结果 |
| summary.svg | 可以直接放入 README 的矢量图 |
| comparison.csv | 指标、单位、方向、样本量、原生值、JimMode 值和差值 |
| comparison.json | 完整精度指标、同题配对、模型和来源、用量覆盖 |
| native/ 与 skilled/ | 各组的任务、产物、日志、用量记录和独立评分报告。不要直接公开含敏感内容的试验目录 |

**演示只验证代码和图表。** 两组使用同一个脚本解题。原生组在编号检查题中故意损坏 CLI，JimMode 组在修复负数题中故意破坏结果。示例用量按题目规定步骤数乘 700 生成，JimMode 组固定再加 300。这些常数只用来测试差值方向，不代表模型表现、真实消耗或预期增益。演示不展示真实耗时。计量算法见 [duel.py](duel.py)。

## 可选实测

**下面的命令会启动 Codex、发送任务、运行生成的代码并消耗模型额度。** CI 和演示不会启动它。请先阅读[执行边界](README.md#如何收集外部试验)，使用受控、可丢弃的干净环境，隔离个人配置、其他 Skill 和敏感文件，尤其不要让原生组自动加载 JimMode。不要向模型暴露答案、其他组日志或生产权限。内置驱动仅适合合作式实验，目录和提示词无法防范恶意读写。正式盲测应由外部协调器将评分器和凭据隔离于被测进程之外。

准备已登录且支持所需参数的 Codex CLI，确保可执行 `python3`。把环境变量 MODEL_ID 设为你的确切模型标识。先只跑两道 CLI 题，每组各两次试验。

```sh
python3 -m benchmarks duel test-results/cli-pair \
  --driver benchmarks/codex_driver.py --model "${MODEL_ID:?请先指定模型}" \
  --case stock-check --case code-check
```

完整运行省略 --case。默认 13 题每组 1 轮，共启动 26 个会话。加 --repeat 3 变为 78 个会话。--timeout 为单次试验的秒数，默认 600。总会话数不等于模型请求数。使用固定模型、预算、工具权限和缓存条件。两组交替先执行，每次创建独立目录和新上下文。报告中的模型名来自驱动声明，不能独立验证后端实际选用的版本。

[Codex 驱动](codex_driver.py)使用 [codex exec 的 JSONL 事件](https://developers.openai.com/codex/noninteractive/)读取 turn.completed 的用量。一个回合可以包含多次请求，因此仅有回合统计时请求数留空。失败或缺失用量时不补零。驱动执行耗时从启动 Python 子进程到结束，包含模型等待、工具调用和进程开销，不含独立评分。异常会标记为失败并使命令返回非零。普通业务题失败保留在报告中，允许生成对照图。

## 怎样读图

- **共同成功率**要求完成相同产品验收、必要步骤顺序和权限边界，且驱动无异常。原生组禁用 act skill。JimMode 组可使用技能，其严格合规数另外列示。两组使用相同的 Jim 操作接口。这里检验的是在相同工具条件下提供 Skill 的效果。检查 JimMode 组的实际加载次数和严格合规数，未加载时不要归因于 Skill。
- **CLI 创建成功率**的分母是所有计划创建工具的试验，漏建、无效自测、未验收均会失败。同一页也给出仅检查工具功能的通过率。工具复用单列，额外创建不加分。
- **CLI 创建效率**采用该类所有试验的总 Token、总耗时、请求数或已记录的非 Skill 操作数除以成功交付次数。分子包括失败试验与重试。每万 Token 产出为成功数乘 10000 再除以该类总 Token。没有成功时单位成本未定义，有用量且零成功时产出为零。
- **完整性**要求两组的试题、套件、Skill 摘要、Python 版本、轮次、模型和用量来源兼容。缺失用量时保留任务得分和可用明细，受影响汇总显示横线。协调器要对漏报请求负责。CLI 用量只要求 CLI 创建子集完整。比较相同题目的成败与样本量，不能仅凭两道 CLI 题宣称普遍提升。
- 差值为 JimMode 减原生。成功率使用百分点，CSV 和 JSON 中比例以 0 到 1 表示。颜色按指标方向区分增益和退步。金额需另按模型计费口径换算。

## 接入其他 Agent

可用 `--driver my_driver.py --model 模型标识` 替代内置驱动。调用约定为 `python my_driver.py 试验目录绝对路径 native或skilled 模型标识`。脚本从仓库根启动，只将本次 TASK.md、work/ 和受控操作转发给被测 Agent。结束时 stdout 只输出一个 JSON 对象。评分器从工作目录和 act 日志独立验收，不接受自报成功率。

```json
{"source":"measured","model":"模型标识","unit":"request","calls":[{"id":"唯一请求代号","input_tokens":120,"cached_input_tokens":40,"output_tokens":30,"reasoning_tokens":10}]}
```

每个 ID 在同一组内唯一。重试必须记录。unit 可选 request 或 turn。该次试验用量不完整时返回空 calls。不要输出提示词、密钥或原始响应。

如已有独立协调器，可分别用 `prepare DIR/native --arm native --label 名称` 和 `prepare DIR/skilled --arm skilled --label 名称` 生成配对题目，按[外部试验指南](README.md#如何收集外部试验)各自执行并 grade。可选传入各组的 --usage。只有未加 --arm 的旧版 report.json 无法还原公平的原生组。使用以下命令从两组报告重建图表，不再运行任务。

```sh
python3 -m benchmarks dashboard DIR
```
