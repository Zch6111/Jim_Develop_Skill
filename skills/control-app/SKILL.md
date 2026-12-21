---
name: control-app
description: 启动或连接隔离的开发实例，使用 Playwright、CDP 和本地 HTTP 检查复现 Web 或 API 行为，采集失败画面、请求和性能证据。适合界面问题与弱网验收。
---

# 控制测试应用

先读目标项目运行说明、[功能地图](../feature-map/SKILL.md)和现有测试夹具。优先复用已有启动器。分配空闲端口、独立测试库或 schema、临时数据目录和独立浏览器上下文。用实例标识确认目标，等待就绪后再操作。结束时只回收自己创建的资源。不要占用其他任务的浏览器或工作区。

内置 [control.py](scripts/control.py) 面向使用合成数据的本机服务。CONTROL 指向该文件的绝对路径，Jim CLI 调用的子进程可读取 JIM_CONTROL。HTTP 检查只依赖标准库。浏览器检查需在隔离环境安装 Python Playwright（已验证 1.64.1）及 Chromium，已有 Chrome 可加 `--channel chrome`。录像另需 Playwright 的 ffmpeg。

```sh
python3 "$CONTROL" api "$LOCAL_URL/healthz" --status 200 --equals '{"ready":true}'
python3 "$CONTROL" web "$LOCAL_URL" --out "$EVIDENCE/inspect"
python3 "$CONTROL" web "$LOCAL_URL" --steps scenarios/query.json --width 390 \
  --cpu 3 --latency-ms 100 --trace --out "$EVIDENCE/slow"
```

URL 必须是 127.0.0.1 或 [::1] 上的 HTTP(S) 服务。实例不得连接生产数据或真实第三方写接口。本机地址可能是代理，浏览器拦截只作辅助，不能替代环境隔离。工具默认阻止常见跨源页面请求、WebSocket 和 Service Worker。需要这些能力时改用项目原生隔离夹具。API 模式发送 GET，不跟随重定向，可校验 JSON 顶层字段，适用于小响应。

## 场景

以用户可见结果为终点。先读 aria.txt，选择角色与准确名称或标签，必要时用 selector。每个步骤给一个定位方式。可用 click、fill、press、scroll、visible、hidden、text。流式页面在最终文本出现后还应等待明确的完成信号。

```json
[
  {"action": "fill", "label": "City", "value": "Oslo"},
  {"action": "click", "role": "button", "name": "Go"},
  {"action": "text", "selector": "output", "value": "Oslo"}
]
```

每次使用新的输出目录。检查 page.png、aria.txt、report.json。报告含已完成步骤数、请求路径、状态、错误和 CDP 指标。未带断言的观察只用于定位。浏览器异常、控制台错误、失败请求、HTTP 错误和步骤失败会使运行失败。需要更详细的 DOM、网络和日志时用 `--trace` 采集 trace.zip，使用 `playwright show-trace 路径` 在本机检查。可用 `--video` 录制。产物可能含正文、路径参数和身份信息，仅使用测试账号，审阅脱敏后再分享。

比较性能时固定数据、视口、延迟与 CPU 设置，跨多次运行对比同一指标。单次脚本耗时不能代表帧率。需要拖拽、上传、请求乱序、逐帧采样、持续会话、自定义 JS 或更复杂协议时，按[项目命令](../cli-builder/SKILL.md)封装 Playwright 或原生驱动，避免修改通用分发器。
