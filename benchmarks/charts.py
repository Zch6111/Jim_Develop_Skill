"""Self-contained, dependency-free charts for the paired benchmark."""
from html import escape
from textwrap import shorten

from .lab import write


def number(value):
    return "—" if value is None else f"{value:,.2f}".rstrip("0").rstrip(".")


def value(m, arm):
    v, sample = m[arm], m[arm + "_sample"]
    if v is None:
        return "—"
    if sample:
        return f"{v:.1%} ({sample[0]}/{sample[1]})"
    return number(v)


def change(m):
    delta = m["delta"]
    if delta is None:
        return "—", "flat"
    style = "flat"
    if m["better"] and delta:
        style = "gain" if (delta > 0) == (m["better"] == "up") else "loss"
    if m["unit"] == "%":
        return f"{delta * 100:+.1f} pp" if delta else "0 pp", style
    return ("+" if delta > 0 else "") + number(delta), style


def width(m, arm):
    maximum = 1 if m["unit"] == "%" else max(m["native"] or 0, m["skilled"] or 0, 1e-9)
    return (m[arm] or 0) / maximum


def source(d):
    if d["source"] == "synthetic":
        return "演示数据 · 合成用量，不代表真实模型表现"
    if d["source"] == "unmeasured":
        return "外部试验 · 模型用量未测"
    return "外部实测 · " + d["model"]


def summary(d):
    # Same scales and labels as the detailed table. SVG works as an image in a README.
    ink, muted, gold = "#202428", "#565e62", "#f3bf22"
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 886" width="1080" height="886" role="img">',
             '<title>原生 Agent 与 JimMode 对照 · ' + escape(source(d)) + '</title>',
             '<style>text{font-family:Inter,Arial,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}</style>']

    def box(x, y, w, h, fill):
        lines.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" fill="{fill}"/>')

    def text(x, y, label, size=18, fill=ink, align="start", weight=500):
        lines.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{fill}" text-anchor="{align}">{escape(str(label))}</text>')

    box(0, 0, 1080, 886, "#fafaf7")
    box(0, 0, 1080, 150, ink)
    box(40, 28, 13, 16, gold)
    text(65, 42, "JIMMODE    /    BENCHMARK", 16, gold, weight=700)
    text(38, 95, "原生 Agent   vs   JimMode", 38, "#ffffff", weight=700)
    text(40, 129, f'{len(d["cases"])} 项任务   ×   {d["repeat"]} 轮   ·   每组 {len(d["trials"])} 次试验', 17, "#d0d6d6")
    text(1040, 46, shorten(source(d), 36, placeholder="…")[:29], 19, gold, "end", 700)
    text(1040, 127, "差值 = JimMode − 原生 Agent", 17, "#d0d6d6", "end")
    text(40, 196, "验收与效率", 18, muted)
    for x, label, fill in [(716, "原生 Agent", ink), (891, "JimMode", gold)]:
        box(x-114, 181, 13, 13, fill)
        text(x, 195, label, 17, ink, "end", 700)
    text(1040, 195, "差值", 17, muted, "end")
    keys = ["task_success", "cli_success", "build", "total_tokens", "per_success",
            "cli_tokens", "cli_per_10k", "cli_ms", "cli_actions"]
    for i, key in enumerate(keys):
        m = d["metrics"][key]
        y = 210 + i * 65
        box(40, y, 1000, 1, "#d9ddda")
        label = {"cli_tokens": "Token / 成功创建 CLI", "cli_ms": "耗时 / 成功创建 CLI (ms)",
                 "cli_actions": "操作数 / 成功创建 CLI"}.get(key, m["label"])
        text(40, y + 40, label, 19, ink, weight=600)
        for arm, dy, col, x in [("native", 20, ink, 716), ("skilled", 35, gold, 891)]:
            if m[arm] is not None:
                box(301, y + dy, 247, 10, "#e8ebe8")
                box(301, y + dy, 247 * width(m, arm), 10, col)
            display = value(m, arm)
            text(x, y + 40, display, min(18, 224 // len(display)), ink, "end", 600)
        delta, style = change(m)
        text(1040, y + 40, delta, min(18, 194 // len(delta)), {"gain": "#087454", "loss": "#b13528", "flat": muted}[style], "end", 700)
    box(40, 798, 1000, 2, ink)
    text(40, 832, "同一行共用刻度。pp 为百分点。每次成功的成本含失败和重试。缺失或无适用样本显示为 —。", 16, muted)
    note = ("脚本演示含人为故障和合成 Token，未运行模型，未测耗时。" if d["demo"]
            else f'用量记录覆盖次数   原生 {d["coverage"][0]}/{len(d["trials"])}   ·   JimMode {d["coverage"][1]}/{len(d["trials"])}')
    text(40, 863, note, 16, ink)
    text(1040, 863, d["suite"], 15, muted, "end")
    return "\n".join(lines + ["</svg>"])


CSS = """
*{box-sizing:border-box}body{margin:0;color:#202428;background:#fafaf7;font:15px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1120px;margin:auto;padding:20px}img{width:100%;height:auto;display:block}
h2{margin:32px 0 8px;font-size:21px}p{color:#50595e;margin:10px 0}
.meta{padding:12px 16px;background:#eceee9;overflow-wrap:anywhere}
table{width:100%;border-collapse:collapse;table-layout:fixed}th,td{text-align:right;padding:10px 6px;border-bottom:1px solid #d7dbd9;overflow-wrap:anywhere}
th:first-child,td:first-child{text-align:left;width:31%}th{font-weight:600;background:#eceee9}
.gain{color:#087454}.loss{color:#b13528}.flat{color:#50595e}
.bar{height:6px;display:block;background:#e8ebe8;margin-top:5px}.bar i{display:block;height:100%;background:#202428}.bar .skilled{background:#f3bf22}
summary{cursor:pointer;font-size:19px;font-weight:650;padding:16px 0}
.mobile{display:none}details{margin-top:18px}a{color:#14565a}small{display:block;font-size:13px;color:#585f62}
@media(max-width:700px){main{padding:12px}img{display:none}.mobile{display:block}h1{font-size:24px}
th,td{font-size:12px;padding:9px 3px}small{font-size:11px}th:first-child,td:first-child{width:28%}}
@media print{main{padding:0}tr,img{break-inside:avoid}h2{break-after:avoid}}
"""


def render(root, data):
    write(root / "summary.svg", summary(data))
    n = len(data["trials"])
    badge = escape(source(data))
    lines = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             f'<title>JimMode 对照评测 · {badge}</title><style>{CSS}</style><main>',
             '<img src="summary.svg" alt="原生 Agent 与 JimMode 对照，详细数值见下表">',
             f'<h1 class="mobile">原生 Agent 与 JimMode</h1><div class="meta"><b>{badge}</b>　每组 {n} 次试验 · '
             f'用量覆盖 {data["coverage"][0]}/{n} 与 {data["coverage"][1]}/{n}　·　{escape(data["suite"])}</div>']
    if data["demo"]:
        lines.append("<p>内置演示在原生组的编号检查和 JimMode 组的负数修复中分别注入故障。只运行所选任务。请求量和 Token 为示例值。</p>")
    if not data["skill_loads"]:
        lines.append("<p><b>注意，JimMode 组没有记录到任何 Skill 加载，不能据此判断使用效果。</b></p>")
    lines.append('<p>差值为 JimMode 减原生。pp 表示百分点。每行独立刻度，同一行两组可直接比较。'
                 '没有用量、没有适用样本或没有成功分母时显示 —。每次成功成本包含该类任务的失败和重试。</p>')
    groups = {"task_success": "核心结果", "cli_ms": "CLI 创建与复用",
              "total_tokens": "模型用量", "build": "工程质量与流程"}
    for key, m in data["metrics"].items():
        if key in groups:
            if key != "task_success":
                lines.append('</tbody></table>')
            group = groups[key]
            lines.append(f'<h2>{group}</h2>')
            if key == "total_tokens":
                lines.append("<p>缓存输入和推理用量分别包含在输入和输出中，合计时只加输入与输出。</p>")
            lines.append('<table><thead><tr><th>指标</th><th>原生 Agent</th><th>JimMode</th><th>差值</th></tr></thead><tbody>')
        delta, style = change(m)
        label = m["label"] + (" (ms)" if m["unit"] == "ms" else "")
        lines.append(f'<tr><td>{label}</td>')
        for arm in ("native", "skilled"):
            bar = (f'<span class="bar"><i class="{arm}" style="width:{100*width(m, arm):.4f}%"></i></span>'
                   if m[arm] is not None else "")
            lines.append(f'<td>{value(m, arm)}{bar}</td>')
        lines.append(f'<td class="{style}">{delta}</td></tr>')
    lines.append(f'</tbody></table><p>JimMode 组共加载 {data["skill_loads"]} 次 Skill，'
                 f'同时满足 Skill 规范及任务验收的试验为 {data["strict_passed"]}/{n}。两组共同得分只考核相同的任务要求。</p>')
    lines.append('<details open><summary>逐次试验</summary><table><thead><tr><th>任务</th>'
                 '<th>原生 Agent</th><th>JimMode</th><th>Token 差值</th></tr></thead><tbody>')
    for trial in data["trials"]:
        lines.append(f'<tr><td>{escape(trial["trial"])}</td>')
        for r in (trial["native"], trial["skilled"]):
            word = "异常" if r["error"] else ("通过" if r["passed"] else "失败")
            lines.append(f'<td>{word}<small>{number(r["tokens"])} Token · {number(r["elapsed_ms"])} ms</small></td>')
        a, b = trial["native"]["tokens"], trial["skilled"]["tokens"]
        lines.append(f'<td>{number(b-a) if None not in (a,b) else "—"}</td></tr>')
    lines.append('</tbody></table></details><p><a href="summary.svg">总览图</a>　'
                 '<a href="comparison.csv">CSV</a>　<a href="comparison.json">JSON</a></p></main></html>')
    write(root / "index.html", "\n".join(lines))
