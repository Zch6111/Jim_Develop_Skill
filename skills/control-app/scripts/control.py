#!/usr/bin/env python3
"""Operate a disposable loopback application. Never attach to a personal browser."""
import argparse
import http.client
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit


def endpoint(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "::1")
            or parsed.username is not None or parsed.password is not None
            or any(c in url for c in "\r\n\t\\")):
        raise ValueError("Use a loopback HTTP(S) URL without credentials")
    return parsed


def api(a):
    parsed = endpoint(a.url)
    connection = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = connection(parsed.hostname, parsed.port, timeout=10)
    try:
        conn.request("GET", (parsed.path or "/") + ("?" + parsed.query if parsed.query else ""))
        response = conn.getresponse()
        ok = response.status == a.status
        if a.equals is not None:
            expected = json.loads(a.equals)
            if not isinstance(expected, dict) or not expected:
                raise ValueError("--equals requires a non-empty JSON object")
            payload = json.loads(response.read(1_048_577))
            ok &= isinstance(payload, dict) and all(
                k in payload and type(payload[k]) is type(v) and payload[k] == v for k, v in expected.items())
        return {"ok": ok, "status": response.status}
    finally:
        conn.close()


def perform(page, step):
    if not isinstance(step, dict):
        raise ValueError("Each step must be an object")
    if "role" in step:
        item = page.get_by_role(step["role"], name=step["name"], exact=True)
    elif "label" in step:
        item = page.get_by_label(step["label"], exact=True)
    else:
        item = page.locator(step["selector"])
    action = step["action"]
    if action == "click":
        item.click()
    elif action == "fill":
        item.fill(step["value"])
    elif action == "press":
        item.press(step["value"])
    elif action == "scroll":
        item.scroll_into_view_if_needed()
    elif action in ("visible", "hidden"):
        item.wait_for(state=action)
    elif action == "text":
        from playwright.sync_api import expect
        item.wait_for(state="visible")
        expect(item).to_have_text(step["value"])
    else:
        raise ValueError(f"Unknown action {action}")


def web(a):
    from playwright.sync_api import sync_playwright
    origin = endpoint(a.url)
    steps = json.loads(a.steps.read_text(encoding="utf-8")) if a.steps else []
    if not isinstance(steps, list) or (a.steps and not steps):
        raise ValueError("Expected a non-empty list of steps")
    if a.cpu < 1 or a.latency_ms < 0 or a.width < 1:
        raise ValueError("Invalid browser settings")
    out = a.out
    out.mkdir(parents=True, exist_ok=False)
    report = {"ok": False, "out": str(out), "requests": [], "errors": [], "steps": 0}

    def route_request(route):
        u = urlsplit(route.request.url)
        if (u.scheme, u.netloc) == (origin.scheme, origin.netloc):
            route.continue_()
        else:
            report["errors"].append("off-origin request blocked")
            route.abort()

    def response_seen(r):
        report["requests"].append([r.request.method, urlsplit(r.url).path, r.status])
        if r.status >= 400:
            report["errors"].append(f"HTTP {r.status}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=a.channel)
        context = browser.new_context(viewport={"width": a.width, "height": 840},
                                      service_workers="block",
                                      record_video_dir=str(out) if a.video else None)
        context.route("**/*", route_request)
        context.route_web_socket("**/*", lambda ws: ws.close())
        context.on("response", response_seen)
        context.on("requestfailed", lambda r: report["errors"].append("request failed"))
        if a.trace:
            context.tracing.start(screenshots=True, snapshots=True)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: report["errors"].append("page error"))
        page.on("console", lambda msg: report["errors"].append("console error") if msg.type == "error" else None)
        try:
            cdp = context.new_cdp_session(page)
            cdp.send("Performance.enable")
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": a.cpu})
            if a.latency_ms:
                cdp.send("Network.enable")
                cdp.send("Network.emulateNetworkConditions", {
                    "offline": False, "latency": a.latency_ms,
                    "downloadThroughput": -1, "uploadThroughput": -1})
            page.goto(a.url, wait_until="load", timeout=15000)
            for step in steps:
                perform(page, step)
                report["steps"] += 1
            report["ok"] = not report["errors"]
        except Exception as error:
            report["errors"].append(f"step {report['steps'] + 1}: {type(error).__name__}")
        finally:
            try:
                page.screenshot(path=out / "page.png")
                (out / "aria.txt").write_text(page.locator("body").aria_snapshot(), encoding="utf-8")
                metrics = cdp.send("Performance.getMetrics")["metrics"]
                report["metrics"] = {m["name"]: m["value"] for m in metrics
                                     if m["name"] in ("LayoutCount", "ScriptDuration", "TaskDuration", "Nodes")}
            finally:
                if a.trace:
                    context.tracing.stop(path=out / "trace.zip")
                context.close()
                browser.close()
    report["ok"] = report["ok"] and not report["errors"]
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="kind", required=True)
    get = commands.add_parser("api", help="GET without following redirects")
    get.add_argument("url")
    get.add_argument("--status", type=int, default=200)
    get.add_argument("--equals", help="top-level expected fields in JSON")
    browser = commands.add_parser("web", help="play a local scenario and collect evidence")
    browser.add_argument("url")
    browser.add_argument("--steps", type=Path)
    browser.add_argument("--out", type=Path, required=True)
    browser.add_argument("--channel", help="e.g. chrome, default Playwright Chromium")
    browser.add_argument("--width", type=int, default=1280)
    browser.add_argument("--cpu", type=int, default=1)
    browser.add_argument("--latency-ms", type=int, default=0)
    browser.add_argument("--trace", action="store_true")
    browser.add_argument("--video", action="store_true")
    a = parser.parse_args()
    try:
        report = web(a) if a.kind == "web" else api(a)
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
