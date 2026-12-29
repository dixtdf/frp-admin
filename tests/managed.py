"""Run against the two binaries built by Actions, using temporary loopback fixtures."""
import http.client
import hashlib
import http.cookiejar
import http.server
import json
import os
from pathlib import Path
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time
from playwright.sync_api import sync_playwright
import urllib.request
from urllib.error import HTTPError, URLError

BIN = Path("upstream/bin").resolve()
ROOT = "http://127.0.0.1:17500"
api = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
procs = []
logs = []


def call(path, body=None, method=None, status=200, header=True):
    headers = {"Content-Type": "application/json"}
    if header:
        headers["X-Frp-Admin"] = "1"
    req = urllib.request.Request(ROOT + path, json.dumps(body).encode() if body is not None else None, headers, method=method)
    try:
        res = api.open(req, timeout=3)
    except HTTPError as e:
        res = e
    with res:
        assert not res.headers.get("WWW-Authenticate")
        data = json.load(res)
        assert res.status == status, (path, status, res.status, data)
        return data


def wait(fn):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if value := fn():
                return value
        except (URLError, ConnectionError, OSError):
            pass
        time.sleep(.25)
    raise AssertionError(f"timeout: {fn}")


def start(name, conf):
    log = open(conf + ".log", "a+")
    logs.append(log)
    p = subprocess.Popen([BIN / name, "-c", conf], stdout=log, stderr=subprocess.STDOUT)
    procs.append(p)
    return p


def stop(p):
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=10)


def echo(addr, tunnel=False):
    conn = http.client.HTTPConnection("127.0.0.1", addr, timeout=2)
    try:
        if tunnel:
            conn.set_tunnel("app.test", 80)
        conn.request("GET", "/probe")
        response = conn.getresponse()
        return response.status == 200 and response.read() == b"ok"
    except http.client.HTTPException:
        return False
    finally:
        conn.close()


def browser_check():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: issues.append(str(e)))
        issues = []
        page.on("dialog", lambda d: (issues.append(d.type), d.dismiss()))
        page.on("response", lambda r: issues.append("Basic challenge") if "www-authenticate" in r.headers else None)
        page.goto(ROOT + "/static/#/manage")
        page.get_by_label("用户名").wait_for()
        page.screenshot(path=str(BIN.parent.parent / "dashboard-login.png"))
        page.get_by_label("用户名").fill("demo")
        page.get_by_label("密码").fill("incorrect")
        page.get_by_role("button", name="登录").click()
        page.get_by_role("alert").wait_for()
        page.locator("input[type=password]").fill("integration-only")
        page.get_by_role("button", name="登录").click()
        page.locator(".directory .client-card").filter(has_text="node0").get_by_role("link",name="概览").click()
        page.locator(".picker .el-tag").first.wait_for()
        page.get_by_role("button", name="代理映射", exact=True).click()
        page.get_by_role("button", name="添加映射").click()
        form = page.get_by_role("dialog")
        form.get_by_role("button",name="SSH",exact=True).click()
        assert form.get_by_label("本地端口").input_value()=="22"
        form.get_by_label("远程端口",exact=False).fill(str(int(ROOT.split(":")[-1])))
        form.get_by_text("服务端保留端口",exact=True).wait_for()
        form.get_by_role("button",name="自定义",exact=True).click()
        form.get_by_text("更多配置字段", exact=True).click()
        form.locator("summary").filter(has_text="plugin").first.click()
        plugin = form.locator("details").filter(has=page.locator("summary",has_text="plugin")).last
        assert set(plugin.locator("select option").all_text_contents()) >= {
            "http_proxy", "socks5", "static_file", "unix_domain_socket", "https2http",
            "https2https", "http2http", "http2https", "tls2raw", "virtual_net"}
        plugin.locator("select").first.select_option("static_file")
        plugin.get_by_label("localPath").fill("/srv/example")
        assert json.loads(form.get_by_label("高级字段").input_value())["plugin"]["localPath"] == "/srv/example"
        plugin.locator("select").first.select_option("")
        form.locator("summary").filter(has_text="transport").first.click()
        form.get_by_label("useEncryption").select_option("true")
        assert json.loads(form.get_by_label("高级字段").input_value())["transport"]["useEncryption"]
        form.get_by_text("更多配置字段", exact=True).click()
        form.get_by_label("名称").fill("from-browser")
        form.get_by_label("本地端口").fill("18080")
        form.get_by_label("远程端口", exact=False).fill("18089")
        form.get_by_role("button", name="确认保存").click()
        wait(lambda: echo(18089))
        page.get_by_text("from-browser", exact=True).first.wait_for()
        def capture(name):
            page.locator("#content").evaluate("e => e.scrollTo({top:0, behavior:'instant'})")
            page.wait_for_timeout(200)
            assert page.locator("#content").evaluate("e => e.scrollWidth <= e.clientWidth + 1"), name
            page.screenshot(path=str(BIN.parent.parent / f"dashboard-{name}.png"))

        page.get_by_text("配置已同步", exact=True).first.wait_for(timeout=20000)
        for width in [1366, 390]:
            page.set_viewport_size({"width":width, "height":900})
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator(".theme-switch").evaluate("e => e.getBoundingClientRect().right <= innerWidth")
            capture(width)
        page.set_viewport_size({"width":1366, "height":900})

        def save():
            with page.expect_response(lambda r: "/admin/devices?id=" in r.url and r.request.method == "PUT") as resp:
                form.get_by_role("button", name="确认保存").click()
            assert resp.value.status == 200, resp.value.text()
            form.wait_for(state="hidden")

        def row(name):
            return page.locator("article .line").filter(has=page.locator("b", has_text=name))

        def change(name, action):
            row(name).get_by_role("button", name=action, exact=True).click()

        def exercise(name):
            change(name, "停用")
            save()
            row(name).get_by_role("button", name="启用").wait_for()
            change(name, "启用")
            save()
            row(name).get_by_role("button", name="停用").wait_for()
            change(name, "删除")
            save()
            row(name).wait_for(state="detached")

        change("from-browser", "编辑")
        form.get_by_label("远程端口", exact=False).fill("18090")
        form.get_by_label("高级字段").fill('{"transport":{"useCompression":true}}')
        save()
        wait(lambda: echo(18090))
        row("from-browser").get_by_text("18090", exact=False).wait_for()
        change("from-browser", "编辑")
        assert json.loads(form.get_by_label("高级字段").input_value())["transport"]["useCompression"]
        form.get_by_role("button",name="取消").click()
        form.wait_for(state="hidden")
        exercise("from-browser")
        page.get_by_role("button",name="Visitor",exact=True).click()
        page.get_by_role("button", name="添加 Visitor").click()
        form.get_by_label("名称").fill("ui-visitor")
        form.get_by_label("目标代理名").fill("peer-service")
        form.get_by_label("共享密钥").fill("fixture")
        form.get_by_label("监听端口").fill("18197")
        save()
        change("ui-visitor", "编辑")
        form.get_by_label("监听端口").fill("18198")
        save()
        row("ui-visitor").get_by_text("18198", exact=False).wait_for()
        exercise("ui-visitor")
        page.get_by_role("button", name="配置与备注").click()
        form.get_by_label("名称").fill("UI node")
        form.get_by_label("分组").fill("lab")
        form.get_by_label("标签", exact=False).fill("qa,canary")
        form.get_by_label("状态上报周期", exact=False).fill("10")
        save()
        def button(name):
            page.get_by_role("button", name=name, exact=True).click()

        button("设备概况")
        page.get_by_role("heading", name="UI node").wait_for()
        original_page=page.url
        assert "#/clients/" in original_page and original_page.endswith("/overview")
        page.locator(".picker .el-select").click()
        page.get_by_role("option").filter(has_text="node1").click()
        page.wait_for_function("previous => location.href !== previous",arg=original_page)
        page.locator(".metrics").wait_for()
        assert not page.get_by_role("heading", name="UI node").count()
        page.go_back()
        page.get_by_role("heading", name="UI node").wait_for()
        assert page.url==original_page
        for term in ("lab","canary"):
            page.locator(".picker .el-select").click()
            page.locator(".picker input").fill(term)
            page.get_by_role("option").filter(has_text="UI node").wait_for()
            page.get_by_role("option").filter(has_text="node1").wait_for(state="hidden")
            assert page.get_by_role("option").count()==1
            page.get_by_role("heading",name="UI node",exact=True).click()
            page.get_by_role("option").first.wait_for(state="hidden")
        print("OK: Chrome proxy and Visitor CRUD, disable/enable, advanced field round trip, group search")
        button("配置中心")
        editor = page.locator(".desk textarea")
        for fmt in ["toml", "yaml", "json"]:
            with page.expect_response(lambda r: "op=convert" in r.url) as resp:
                page.locator(".desk select").select_option(fmt)
            assert resp.value.ok, resp.value.text()
            page.wait_for_function("() => document.querySelector('.desk textarea').value.includes('interval')")
            page.wait_for_timeout(250)
        assert json.loads(editor.input_value())["interval"] == 10
        editor.fill(editor.input_value()+" ")
        button("版本历史")
        page.get_by_role("button",name="继续编辑").click()
        assert editor.input_value().endswith(" ")
        button("版本历史")
        page.get_by_role("button",name="放弃修改").click()
        page.wait_for_function("() => location.hash.includes('/config?') && location.hash.includes('view=history')")
        page.get_by_text("预览回滚", exact=False).first.click()
        page.get_by_role("button", name="确认应用", exact=False).wait_for()
        button("双端向导")
        panel = page.locator(".desk")
        panel.locator("select").first.select_option(index=0)
        panel.get_by_label("代理名称").fill("pair-demo")
        panel.get_by_label("本地端口").fill("18080")
        panel.get_by_label("共享密钥").fill("pair-only")
        panel.get_by_label("监听端口").fill("18199")
        button("校验并预览")
        panel.get_by_text("目标已配置",exact=False).wait_for()
        page.get_by_role("button", name="确认应用", exact=False).click()
        wait(lambda: echo(18199))
        button("代理映射")
        button("映射诊断")
        panel.locator("select").select_option(label="proxies/pair-demo")
        button("检查状态")
        panel.locator("p").filter(has_text="RTT").wait_for()
        panel.get_by_role("link",name="查看相关日志").click()
        panel.get_by_text("实时状态日志").wait_for()
        assert panel.get_by_placeholder("搜索事件或映射").input_value()=="pair-demo"
        capture("monitor")
        for tab in ["配置中心", "设置", "资源监控"]:
            button(tab)
            page.set_viewport_size({"width":390, "height":900})
            page.locator("article .desk").first.wait_for()
            assert page.evaluate("document.querySelector('#content').scrollWidth <= innerWidth"), tab
        button("EN")
        button("Summary")
        page.locator(".metrics").wait_for()
        button("Proxies")
        page.get_by_role("button", name="Add proxy", exact=True).wait_for()
        for _ in range(2):
            dark = page.evaluate("document.documentElement.classList.contains('dark')")
            page.locator(".theme-switch").click()
            page.wait_for_function("previous => document.documentElement.classList.contains('dark') !== previous", arg=dark)
        button("中")
        page.set_viewport_size({"width":1366, "height":900})

        def translated(zh, en):
            page.get_by_text(zh, exact=True).first.wait_for()
            button("EN")
            page.get_by_text(en, exact=True).first.wait_for()
            assert page.locator("html").get_attribute("lang") == "en"
            button("中")
            page.get_by_text(zh, exact=True).first.wait_for()
            assert page.locator("html").get_attribute("lang") == "zh-CN"

        page.goto(ROOT + "/static/#/")
        translated("网络流量", "Network Traffic")
        page.get_by_text("监听端口", exact=True).wait_for()
        capture("overview")
        page.set_viewport_size({"width":390,"height":900})
        capture("overview-mobile")
        page.set_viewport_size({"width":1366,"height":900})
        page.goto(ROOT + "/static/#/clients")
        translated("查看客户端及其连接状态", "Manage connected clients and their status")
        page.get_by_placeholder("搜索客户端…").wait_for()
        page.locator(".el-pagination__total").filter(has_text="共").wait_for()
        page.locator(".client-name-link").first.wait_for()
        capture("clients")
        button("卡片")
        page.locator(".results.cards").wait_for()
        button("列表")
        page.get_by_label("分组",exact=True).select_option(label="lab")
        assert page.locator(".client-card").count()==1
        page.get_by_label("分组",exact=True).select_option(index=0)
        page.get_by_placeholder("搜索客户端…").fill("canary")
        assert page.locator(".client-card").count()==1
        page.set_viewport_size({"width":390,"height":900})
        capture("clients-mobile")
        page.set_viewport_size({"width":1366,"height":900})
        page.locator(".client-card").filter(has_text="node0").get_by_role("link",name="概览").click()
        translated("首次连接", "First Connected")
        capture("client-detail")
        page.goto(ROOT + "/static/#/proxies")
        translated("查看和管理所有代理映射", "View and manage all proxy configurations")
        page.get_by_placeholder("搜索映射…").wait_for()
        capture("proxies")
        button("清理离线映射")
        page.get_by_text("确定清理所有离线映射吗？", exact=True).wait_for()
        button("取消")
        page.locator(".proxy-card").filter(has_text="pair-demo").first.click()
        translated("流量统计", "Traffic Statistics")
        page.get_by_text("加密", exact=True).wait_for()
        capture("proxy-detail")
        page.get_by_role("link", name="编辑映射",exact=False).first.click()
        assert form.get_by_label("名称").input_value()=="pair-demo"
        form.get_by_role("button",name="取消").click()
        button("任务与操作")
        page.get_by_text("最近 100 个任务").wait_for()
        button("重新加载")
        with page.expect_response(lambda r:"/admin/fleet?" in r.url and r.request.method=="POST") as response:
            button("确认操作")
        assert response.value.status==200
        wait(lambda: echo(18199))
        page.goto(ROOT + "/static/#/manage?tab=server&id=unknown")
        page.get_by_label("frps source").wait_for()
        assert page.url.endswith("#/server/config")
        assert not page.locator(".manage,.picker,.enrollment").count()
        assert page.locator(".sidebar-link.active").count()==1
        assert page.locator(".sidebar-link.active span").inner_text()=="服务端管理"
        capture("server")
        page.locator(".theme-switch").click()
        page.locator("html.dark").wait_for()
        capture("server-dark")
        page.locator(".theme-switch").click()
        page.locator("html.dark").wait_for(state="detached")
        page.set_viewport_size({"width":390,"height":900})
        capture("server-mobile")
        button("全屏")
        page.locator(".source.expanded").wait_for()
        assert page.get_by_label("配置格式").is_visible()
        page.keyboard.press("Escape")
        page.locator(".source.expanded").wait_for(state="detached")
        page.set_viewport_size({"width":1366,"height":900})
        for name,part in (("全局限制","limits"),("版本历史","history"),("维护与升级","maintenance")):
            page.locator(".server-page .tabs").get_by_role("link",name=name).click()
            page.wait_for_url("**/#/server/"+part)
            page.locator(".server-page .el-tag").wait_for()
            assert not page.locator(".manage,.picker").count()
        page.go_back()
        page.wait_for_url("**/#/server/history")
        page.reload()
        page.get_by_label("选择备份").wait_for()
        assert page.get_by_label("frps source").is_editable() is False
        for label,route in (("任务中心","tasks"),("日志与告警","events")):
            page.locator(".sidebar").get_by_role("link",name=label,exact=True).click()
            page.wait_for_url("**/#/"+route)
            page.locator(".surface .row").first.wait_for()
            capture(route)
        page.locator(".sidebar").get_by_role("link",name="客户端管理").click()
        button("添加客户端")
        page.get_by_role("heading",name="新设备注册模板").wait_for()
        page.get_by_role("button",name="复制注册配置").wait_for()
        page.wait_for_function("() => document.querySelector('.enrollment textarea')?.value.includes('serverPort = 17000')")
        template=page.locator(".enrollment textarea").input_value()
        assert "7400" not in template and "webServer" not in template and "integration" not in template
        assert not page.locator(".picker,.server-page,.device-tabs").count()
        button("复制配置")
        source=page.locator(".enrollment select")
        source.select_option(label=source.locator("option").filter(has_text="node0").inner_text())
        button("创建脱敏副本")
        copied=json.loads(page.get_by_label("Configuration",exact=True).input_value())
        assert "common" not in copied and "pair-only" not in json.dumps(copied)
        assert copied["proxies"] and all(p["enabled"] is False for p in copied["proxies"])
        assert all(not p.get("remotePort") and not p.get("secretKey") for p in copied["proxies"])
        assert not page.locator('.desk input[type="checkbox"]:checked').count()
        assert page.locator(".picker").count()==1 and not page.locator(".server-page,.device-tabs").count()
        print("OK: scoped server navigation, legacy bookmarks, history, device switching and enrollment")
        page.goto(ROOT + "/static/#/clients")
        page.goto(ROOT + "/static/#/manage?key=unknown-node")
        page.get_by_role("heading",name="等待客户端注册").wait_for()
        assert not page.get_by_role("button",name="添加映射").count()
        print("OK: bilingual overview, clients, proxies, pagination, dialog and detail views")
        print("OK: generated plugin and transport fields, light/dark theme")
        print("OK: Chrome three formats, history, paired STCP forwarding, diagnostics, mobile tabs, language")
        page.get_by_role("button", name="退出登录").click()
        page.get_by_label("用户名").wait_for()
        assert not issues, issues
        browser.close()
        print("OK: Chrome login, failed credentials, add mapping, desktop/mobile layout, logout")


def operations(a, b):
    aid, bid = a.split("=")[-1], b.split("=")[-1]
    policy = "/admin/policy?id=" + aid
    watch = "/admin/observe?op=watch&id=" + aid
    assert "canary" in call(a)[0]["Tags"]
    assert call("/admin/tools?op=history&id=" + aid)
    records = call(watch)
    assert records["History"] and records["Events"]
    assert "pair-only" not in json.dumps(records)
    call("/admin/observe?op=diagnose&id="+aid+"&kind=proxies&name=unknown", status=404)
    snapshot = call("/admin/tools?op=backup")
    assert "pair-only" not in json.dumps(snapshot)
    assert "pair-only" not in json.dumps(call(a+"&config=1"))
    sample=dict(proxies=[dict(name="demo",type="stcp",secretKey="discard-me",localPort=80)])
    library="/admin/tools?op=templates"
    saved=call(library,dict(Name="demo",Config=sample))
    assert "discard-me" not in json.dumps(saved) and saved==call(library)
    assert call(library,dict(Name="demo",Remove=True))=={}
    edits = [dict(row, Label="batch") for row in snapshot]
    deps=call("/admin/tools?op=dependencies",edits)
    assert any(v["Target"]=="pair-demo" and v["Owner"]==aid and v["ID"]==bid and v["Ready"] for v in deps)
    refs=call("/admin/tools?op=dependencies",[dict(ID=aid,Config={})])
    assert any(v["Target"]=="pair-demo" and not v["Ready"] for v in refs)
    assert "pair-only" not in json.dumps(deps)
    assert len(call("/admin/tools?op=preview", edits)) == 2
    assert call(a)[0]["Label"] == "UI node"
    stale = [edits[0],dict(edits[1],Revision=9999)]
    call("/admin/tools?op=apply",stale,status=409)
    assert call("/admin/devices?id="+edits[0]["ID"])[0]["Revision"] == edits[0]["Revision"]
    call("/admin/tools?op=apply", edits)
    assert all(row["Label"] == "batch" for row in call("/admin/devices"))
    call("/admin/tools?op=apply", snapshot, status=409)
    for row in snapshot:
        row["Revision"] += 1
    call("/admin/tools?op=apply", snapshot)
    assert call(a)[0]["Label"] == "UI node"
    rule = dict(Ports=[18200], Domains=["*.reserved.example"])
    call(policy, rule)
    call("/admin/policy?id="+bid, dict(Domains=["host.reserved.example"]), status=409)
    call(b, dict(Revision=call(b)[0]["Revision"], Config={"proxies":[dict(name="conflict",type="tcp",localPort=80,remotePort=18200)]}),"PUT",409)
    wait(lambda: echo(18199))
    call(policy, dict(rule, Bytes=1))
    wait(lambda: (call(watch)["Paused"] or {}).get("*"))
    wait(lambda: any(i["Kind"]=="quota" and not i["Resolved"] for i in call(watch)["Alerts"]))
    wait(lambda: not any(s["Name"]=="pair-demo" for s in (call(a)[0]["States"] or [])))
    call(policy, rule)
    wait(lambda: echo(18199))
    wait(lambda: any(i["Kind"]=="quota" and i["Resolved"] for i in call(watch)["Alerts"]))
    print("OK: history, live events, tags, batch preview/apply, restore, conflict, reservations, quota and recovery")
    call("/admin/access?op=user",dict(Name="observer",Role="viewer",Password="fixture-only-secret"))
    token=call("/admin/access?op=token",dict(Name="monitor",Role="viewer",Days=1))

    def bearer(path, status):
        req=urllib.request.Request(ROOT+path, headers={"Authorization":"Bearer "+token})
        try:
            res=urllib.request.urlopen(req,timeout=3)
        except HTTPError as exc:
            res=exc
        assert res.status==status,(path,res.status)
        return json.load(res)

    assert "Config" not in bearer(a+"&config=1",200)[0]
    for endpoint in ("tools?op=ports","tools?op=templates","observe?op=all","fleet","release?op=info","tools?op=backup"):
        bearer("/admin/"+endpoint,403)
    bearer("/admin/audit",403)
    bearer("/api/v2/proxies",403)
    call("/admin/access?op=revoke",dict(Name="monitor"))
    bearer(a,401)
    audit=json.dumps(call("/admin/audit"))
    assert "observer" not in audit and "fixture-only-secret" not in audit and token not in audit and "revoke" in audit
    call("/admin/session",method="DELETE")
    user=call("/admin/session",dict(User="observer",Password="fixture-only-secret"))
    assert user["role"]=="viewer"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page()
        page.set_default_timeout(10000)
        private=[]
        page.on("request",lambda r:private.append(r.url) if "/admin/server" in r.url or "/admin/audit" in r.url else None)
        page.goto(ROOT+"/static/#/manage?tab=server")
        page.get_by_label("用户名").fill("observer")
        page.locator("input[type=password]").fill("fixture-only-secret")
        page.get_by_role("button",name="登录").click()
        page.locator(".directory .client-card").first.wait_for()
        assert "#/clients" in page.url
        page.locator(".client-name-link").first.click()
        page.locator(".metrics").wait_for()
        assert not page.get_by_role("button",name="添加映射").count()
        for path in ("audit","security/accounts","devices/tasks","server/history","batch","tasks","events","templates","enroll"):
            page.goto(ROOT+"/static/#/"+path)
            page.wait_for_function("() => location.hash==='#/clients'")
            page.locator(".directory").wait_for()
        assert not private and page.locator(".sidebar-link").count()==2
        assert not page.locator(".server-page,.enrollment").count()
        browser.close()
        print("OK: viewer cannot open privileged pages by navigation, deep link or legacy redirect")
    assert "Config" not in call(a+"&config=1")[0]
    call(a,dict(Revision=0,Config={}),method="PUT",status=403)
    call("/admin/session",dict(User="demo",Password="integration-only"))
    print("OK: account creation, token issuance, role boundaries, revocation, redacted audit")


class WSSEdge(socketserver.BaseRequestHandler):
    """Match upstream's WSS deployment: TLS at the edge, WS on loopback."""
    def handle(self):
        def forward(src, dest):
            try:
                while payload := src.recv(65536):
                    dest.sendall(payload)
            except OSError:
                pass
            finally:
                try:
                    dest.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        with socket.create_connection(("127.0.0.1",17000)) as backend:
            worker = threading.Thread(target=forward, args=(self.request, backend), daemon=True)
            worker.start()
            forward(backend, self.request)


def main():
    subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-keyout", "key.pem",
                    "-out", "cert.pem", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1,DNS:app.test",
                    "-days", "1"], check=True, stderr=subprocess.DEVNULL)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("cert.pem", "key.pem")
    edge = socketserver.ThreadingTCPServer(("127.0.0.1", 17006), WSSEdge)
    edge.daemon_threads = True
    secure_web = http.server.ThreadingHTTPServer(("127.0.0.1", 18443), http.server.SimpleHTTPRequestHandler)
    for service in (edge, secure_web):
        service.socket = tls.wrap_socket(service.socket, server_side=True)
        threading.Thread(target=service.serve_forever, daemon=True).start()
    Path("probe").write_text("ok")
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 18080), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    Path("s.toml").write_text("""
bindAddr = "127.0.0.1"
bindPort = 17000
kcpBindPort = 17001
quicBindPort = 17002
vhostHTTPPort = 17003
vhostHTTPSPort = 17004
tcpmuxHTTPConnectPort = 17005
webServer.addr = "127.0.0.1"
webServer.port = 17500
webServer.user = "demo"
webServer.password = "integration-only"
auth.token = "integration"
transport.tls.certFile = "cert.pem"
transport.tls.keyFile = "key.pem"
""")
    server = start("frps", "s.toml")
    login = {"user": "demo", "password": "integration-only"}
    wait(lambda: call("/admin/session", status=401))
    call("/admin/devices", status=401)
    call("/admin/session", {}, status=401)
    call("/admin/session", login, status=403, header=False)
    call("/admin/session", login)
    assert b"html" in api.open(ROOT + "/").read()
    assert call("/admin/devices") == []
    clients = {}
    for i, wire in enumerate(["v1", "v2"]):
        conf = f"c{i}.toml"
        Path(conf).write_text(f"""
clientID = "node{i}"
serverAddr = "127.0.0.1"
serverPort = 17000
auth.token = "integration"
transport.tls.trustedCaFile = "cert.pem"
transport.wireProtocol = "{wire}"
""")
        clients[i] = start("frpc", conf)
    wait(lambda: len(call("/admin/devices")) == 2)
    a, b = ["/admin/devices?id=" + d["ID"] for d in call("/admin/devices")]

    def read(url=a):
        return call(url)[0]

    def put(url, revision, port, **extra):
        proxy = dict(type="tcp", name="web" + url[-8:], localPort=18080, remotePort=port)
        proxy.update(extra)
        return call(url, dict(Revision=revision, Config=dict(proxies=[proxy], interval=15)), "PUT")

    assert read()["Stats"]["Verified"]
    put(a, 0, 18081)
    put(b, 0, 18082)
    wait(lambda: echo(18081) and echo(18082))
    duplicate=dict(type="tcp",name="duplicate",localPort=18080,remotePort=18081)
    call(b,dict(Revision=1,Config=dict(proxies=[duplicate])),"PUT",409)
    assert echo(18081) and echo(18082)
    with socket.socket() as busy:
        busy.bind(("127.0.0.1",0))
        busy.listen()
        duplicate["remotePort"]=busy.getsockname()[1]
        call(b,dict(Revision=1,Config=dict(proxies=[duplicate])),"PUT",409)
        assert echo(18082)
    wait(lambda: read()["Applied"] == 1 and read(b)["Applied"] == 1)
    call(a, dict(Revision=0, Config={}), "PUT", status=409)
    call(a, dict(Revision=1, Config={"proxies": [{"type": "bogus"}]}), "PUT", status=422)
    put(a, 1, 18083)
    wait(lambda: echo(18083))
    put(a, 2, 18083, enabled=False)
    wait(lambda: read()["Applied"] == 3)
    assert echo(18082)
    call(a, dict(Revision=3, Undo=True), "PUT")
    wait(lambda: read()["Applied"] == 4 and echo(18083))
    stop(clients[0])
    wait(lambda: not read()["Online"])
    put(a, 4, 18084)
    clients[0] = start("frpc", "c0.toml")
    wait(lambda: read()["Applied"] == 5 and echo(18084))
    call(b, dict(Revision=1, Config={"proxies": [], "visitors": []}), "PUT")
    wait(lambda: read(b)["Applied"] == 2 and not read(b)["States"])
    call("/admin/session", method="DELETE")
    call(a, status=401)
    staged = dict(MaxPortsPerClient=100, UserConnTimeout=12, VhostHTTPTimeout=65)
    url = "/admin/policy?op=server"
    call("/admin/session", login)
    call(url, staged)
    assert call(url)["Active"] != staged
    Path("frp-admin-data", "b"*64+".device.json").write_text("corrupt")
    stop(server)
    start("frps", "s.toml")
    wait(lambda: call("/admin/session", login))
    wait(lambda: read()["Applied"] == 5 and echo(18084))
    assert call(url)["Active"] == staged
    assert call("/admin/access")["Quarantined"] == 1
    print("OK: staged limits after restart, damaged record isolation")
    print("OK: sessions, v1/v2, isolated forwarding, revisions, rollback, offline edits, restart")
    browser_check()
    operations(a, b)
    for i, proto in enumerate(["kcp", "quic", "websocket", "wss"], start=2):
        port = {"kcp": 17001, "quic": 17002, "wss": 17006}.get(proto, 17000)
        conf = f"c{i}.toml"
        Path(conf).write_text(Path("c0.toml").read_text().replace("node0", f"node{i}").replace(
            "17000", str(port)) + f'transport.protocol = "{proto}"\nadminLowPower = {str(i == 2).lower()}\n')
        clients[i] = start("frpc", conf)
    wait(lambda: len(call("/admin/devices")) == 6)
    for i, row in enumerate(call("/admin/devices")[2:], start=2):
        path = "/admin/devices?id=" + row["ID"]
        assert read(path)["Stats"]["LowPower"] == (i == 2)
        put(path, 0, 18100+i)
        wait(lambda: echo(18100+i))
        print("OK: managed forwarding over", read(path)["Stats"]["Transport"])
    private = dict(type="stcp", name="peer-service", localPort=18080, secretKey="test-only")
    web = dict(type="http", name="http-service", localPort=18080, customDomains=["app.test"])
    udp = dict(type="udp", name="udp-service", localPort=18180, remotePort=18181)
    https = dict(type="https", name="https-service", localPort=18443, customDomains=["app.test"])
    mux = dict(type="tcpmux", name="mux-service", localPort=18080, multiplexer="httpconnect", customDomains=["app.test"])
    sudp = dict(type="sudp", name="private-udp", localPort=18180, secretKey="test-only")
    xtcp = dict(type="xtcp", name="p2p", localPort=18080, secretKey="test-only")
    call(a, dict(Revision=read()["Revision"], Config={"proxies":[private, web, udp, https, mux, sudp, xtcp]}), "PUT")
    visitor = dict(name="peer-client", type="stcp", serverName="peer-service", bindPort=18182, secretKey="test-only")
    visitors = [visitor, dict(visitor, name="udp-peer", type="sudp", serverName="private-udp", bindPort=18183),
                dict(visitor, name="p2p-peer", type="xtcp", serverName="p2p", bindPort=18184)]
    call(b, dict(Revision=read(b)["Revision"], Config={"visitors":visitors}), "PUT")
    wait(lambda: echo(18182))
    def probe_http():
        req = urllib.request.Request("http://127.0.0.1:17003/probe", headers={"Host":"app.test"})
        return urllib.request.urlopen(req,timeout=2).read()==b"ok"
    wait(probe_http)
    def probe_https():
        ctx = ssl.create_default_context(cafile="cert.pem")
        with socket.create_connection(("127.0.0.1", 17004), timeout=2) as raw:
            with ctx.wrap_socket(raw, server_hostname="app.test") as sock:
                sock.sendall(b"GET /probe HTTP/1.0\r\nHost: app.test\r\n\r\n")
                with http.client.HTTPResponse(sock) as response:
                    response.begin()
                    return response.status == 200 and response.read() == b"ok"
    wait(probe_https)
    wait(lambda: echo(17005, tunnel=True))
    print("OK: STCP visitor, HTTP, HTTPS and TCPMUX")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1",18180))
        receiver.settimeout(1)
        def udp_forward(port):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                sender.sendto(b"probe",("127.0.0.1",port))
                return receiver.recv(128)==b"probe"
        wait(lambda: udp_forward(18181))
        wait(lambda: udp_forward(18183))
    wait(lambda: len([s for s in read()["States"] if s["Phase"] == "running"]) == 7)
    wait(lambda: len([s for s in read(b)["States"] if s["Phase"] == "running"]) == 3)
    print("OK: UDP and SUDP transfers, XTCP registered and visitor listener started")
    full_management()


def full_management():
    path=Path("router.toml")
    path.write_text("""clientID = "router"
adminMode = "full"
adminConflictPolicy = "manual"
adminConfirmSeconds = 12
adminDestinations = ["127.0.0.1:17029"]
adminTokens.next = "integration"
serverAddr = "127.0.0.1"
serverPort = 17000
loginFailExit = false
auth.token = "integration"
transport.tls.trustedCaFile = "cert.pem"
[[proxies]]
name = "local-private"
type = "stcp"
secretKey = "fixture-local-key"
localPort = 18080
""")
    proc=start("frpc",str(path))
    row=wait(lambda: next((d for d in call("/admin/devices") if d["ClientID"]=="router" and d.get("Digest")),None))
    url="/admin/devices?id="+row["ID"]
    def state():
        return call(url+"&config=1")[0]
    def push(cfg,**options):
        d=state()
        return call(url,dict(Revision=d["Revision"],Config=cfg,**options),"PUT")["Revision"]
    d=state()
    assert d["Platform"]["Mode"]=="full" and "fixture-local-key" not in json.dumps(d)
    cfg=d["Config"]
    cfg["proxies"].append(dict(name="router-web",type="tcp",localPort=18080,remotePort=18233))
    rev=push(cfg)
    wait(lambda: state()["Applied"]==rev or state()["Error"])
    assert not state()["Error"],state()["Error"]
    wait(lambda: echo(18233))
    check="/admin/check?id="+row["ID"]
    call(check,dict(Name="unknown"),status=404)
    call(check,dict(Name="router-web",Address="localhost"),status=400)
    report=call(check,dict(Name="router-web"))
    assert report["TCP"]=="ok" and report["DNS"]=="ok" and report["HTTP"]=="n/a"
    assert "fixture-local-key" in path.read_text() and "router-web" in path.read_text()
    before=path.read_bytes()
    with socket.socket() as busy:
        busy.bind(("127.0.0.1",0))
        busy.listen()
        bad=json.loads(json.dumps(cfg))
        bad["proxies"][1]["remotePort"]=18234
        bad["visitors"]=[dict(name="occupied",type="stcp",bindAddr="127.0.0.1",bindPort=busy.getsockname()[1],
                              serverName="local-private",secretKey="fixture-local-key")]
        failed=push(bad)
        wait(lambda:state()["Attempt"]==failed and "rolled back" in state()["Error"])
        wait(lambda:echo(18233))
        wait(lambda:any(p["Name"]=="router-web" and p["Phase"]=="running" for p in state()["States"]))
        assert path.read_bytes()==before
        assert call("/admin/fleet?id="+row["ID"])[row["ID"]][0]["State"]=="rollback"
    print("OK: failed visitor bind restored the original file and live forwarding")
    cfg["common"]["transport"]["poolCount"]=2
    cfg["common"]["adminCredential"]="next"
    rev=push(cfg)
    wait(lambda: state()["Applied"]==rev and echo(18233) and not Path("router.toml.pending").exists())
    assert state()["Stats"]["Pool"]==2
    cfg["common"]["serverPort"]=17029
    rev=push(cfg)
    wait(lambda: state()["Attempt"]==rev and "rolled back" in state()["Error"])
    wait(lambda: echo(18233))
    assert "17029" not in [str(line) for line in path.read_text().splitlines() if line.startswith("serverPort")]
    cfg["common"]["serverPort"]=17000
    rev=push(cfg,Digest=state()["Digest"])
    wait(lambda: state()["Applied"]==rev)
    stop(proc)
    path.write_text(path.read_text()+"\n# local edit\n")
    start("frpc",str(path))
    wait(lambda: state()["Online"] and state()["Drift"])
    call(url,dict(Revision=rev,Config=cfg),"PUT",409)
    rev=push(cfg,Digest=state()["Digest"])
    wait(lambda: state()["Applied"]==rev and echo(18233))
    print("OK: full file replacement, protected local secrets, restart, credential alias, connection rollback and drift")



def phase3():
    global ROOT
    ROOT = "http://127.0.0.1:17620"
    Path("shared.toml").write_text("""
bindAddr = "127.0.0.1"
bindPort = 17620
webServer.addr = "127.0.0.1"
webServer.port = 17620
webServer.user = "demo"
webServer.password = "integration-only"
auth.token = "integration"
adminStore = "shared-data"
adminPortReuse = true
adminAutoCert = true
adminLegacyPort = 17621
adminLegacyToken = "integration-previous"
""")
    def controller():
        p = start("frps", "shared.toml")
        wait(lambda: call("/admin/session", {"user":"demo","password":"integration-only"}))
        pair = call("/admin/tools?op=pair")
        assert pair["stable"] and len(pair["pin"]) == 64
        return p, pair["pin"]
    server, pin = controller()
    stop(server)
    server, after = controller()
    assert pin == after
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":390,"height":920})
        page.set_default_timeout(12000)
        page.goto(ROOT+"/static/#/manage")
        page.get_by_label("用户名").fill("demo")
        page.locator("input[type=password]").fill("integration-only")
        def click(text):
            page.get_by_role("button",name=text,exact=True).click()
        click("登录")
        page.get_by_role("link",name="检查接入条件").click()
        click("资源监控")
        page.get_by_text("可用指纹配对",exact=False).wait_for()
        click("配置中心")
        page.locator(".empty textarea").wait_for()
        click("切换菜单")
        page.locator(".sidebar").get_by_role("link",name="服务端管理").click()
        page.get_by_label("frps source").wait_for()
        assert page.url.endswith("#/server/config")
        assert not page.locator(".manage").count()
        click("可视化编辑")
        click("文本编辑")
        click("全屏")
        click("收起")
        with page.expect_response(lambda r:r.url.endswith("/admin/server") and r.request.method=="POST") as response:
            click("校验并预览服务端配置")
        assert response.value.status==200
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()
        print("OK: empty fleet diagnostics and configuration, mobile server editor and validation")
    def connect(name, protocol, port, fingerprint):
        path = name + ".toml"
        Path(path).write_text(f"""
serverAddr = "127.0.0.1"
serverPort = {port}
loginFailExit = {str(name=="rejected").lower()}
adminMode = "full"
adminServerPin = "{fingerprint}"
transport.protocol = "{protocol}"
auth.token = "integration{'-previous' if name=='legacy' else ''}"
""")
        return start("frpc", path)
    wrong = connect("rejected", "tcp", 17620, "0"*64)
    wait(lambda: wrong.poll() is not None)
    assert wrong.returncode and not call("/admin/devices")
    for mode,cause in (("local","local"),("full","tls"),("merge","id")):
        Path("ordinary.json").write_text(json.dumps(dict(serverAddr="127.0.0.1",serverPort=17620,adminMode=mode,
             clientID="" if mode=="merge" else "ordinary",auth=dict(token="integration"))))
        p=start("frpc","ordinary.json")
        wait(lambda:any(row["State"]==cause for row in call("/admin/registration")))
        assert not call("/admin/devices")
        stop(p)
    for name in ("tcp","websocket","wss","legacy"):
        connect(name, "tcp" if name=="legacy" else name, 17621 if name=="legacy" else 17620, pin)
    wait(lambda: len([d for d in call("/admin/devices") if d["Online"] and d["Digest"]]) == 4)
    print("OK: persistent control certificate, incorrect pin rejected, HTTP/TCP/WS/WSS share a port, legacy port and automatic IDs")
    tcp_id=Path("tcp.toml.id").read_text()
    device=next(d for d in call("/admin/devices") if d["ClientID"]==tcp_id)
    url="/admin/devices?id="+device["ID"]
    def details():
        return call(url+"&config=1")[0]
    def configure(cfg,status=200):
        d=details()
        return call(url,dict(Revision=d["Revision"],Config=cfg,Label="家庭路由"),"PUT",status)
    cfg=details()["Config"]
    assert "integration" not in json.dumps(cfg)
    cfg["common"]["clientID"]=Path("legacy.toml.id").read_text()
    configure(cfg,409)
    cfg["common"].update(clientID="new-id",user="lab")
    cfg["common"]["options"]["metadatas"]={"site":"east"}
    rev=configure(cfg)["Revision"]
    wait(lambda: details()["Applied"]==rev and details()["ClientID"]=="new-id")
    assert details()["Label"]=="家庭路由" and "east" in Path("tcp.toml").read_text()
    assert len(call("/admin/devices"))==4
    with Path("tcp.toml").open("a") as f:
        f.write("\n# external server-first\n")
    wait(lambda: details()["Applied"]>rev and not details()["Drift"])
    assert "external server-first" in Path("tcp.toml.1").read_text()
    cfg=details()["Config"]
    cfg["common"]["adminConflictPolicy"]="local"
    rev=configure(cfg)["Revision"]
    wait(lambda: details()["Applied"]==rev)
    path=Path("tcp.toml")
    path.write_text(path.read_text().replace("poolCount = 1","poolCount = 3"))
    wait(lambda: details()["Applied"]>rev and details()["Stats"]["Pool"]==3)
    assert details()["RunningDigest"]==details()["Digest"]
    old=next(d for d in call("/admin/devices") if d["ClientID"]==Path("legacy.toml.id").read_text())
    oldurl="/admin/devices?id="+old["ID"]
    assert old["Endpoint"].endswith(":17621")
    moved=call(oldurl+"&config=1")[0]["Config"]
    moved["common"]["serverPort"]=17620
    moved["common"]["options"]["auth"]["token"]="integration"
    v=call(oldurl,dict(Revision=old["Revision"],Config=moved),"PUT")["Revision"]
    wait(lambda:call(oldurl)[0]["Applied"]==v and call(oldurl)[0]["Endpoint"].endswith(":17620"))
    assert "integration" not in json.dumps(call(oldurl+"&config=1"))
    print("OK: identity migration, collision rejection, server-first backup and local-first live drift")
    fleet="/admin/fleet?id="+device["ID"]
    def tasks():
        return call(fleet)[device["ID"]]
    def action(op):
        return call(fleet+"&op="+op,dict(Revision=details()["Revision"]))
    old_key=Path("tcp.toml.device").read_bytes()
    for op in ("pause","resume","rotate","restart","reload"):
        rev=action(op)["Revision"]
        wait(lambda: details()["Applied"]==rev and tasks()[0]["State"]=="success")
    assert old_key!=Path("tcp.toml.device").read_bytes()
    assert "validating" in tasks()[0]["Steps"]
    action("ban")
    wait(lambda: not details()["Online"])
    cfg=details()["Config"]
    cfg["common"]["transport"]["poolCount"]=5
    configure(cfg)
    assert tasks()[0]["State"]=="waiting"
    action("cancel")
    assert tasks()[1]["State"]=="cancelled" and details()["Config"]["common"]["transport"]["poolCount"]==3
    action("unban")
    wait(lambda: details()["Online"] and details()["Applied"]==details()["Revision"])
    wait(lambda: tasks()[0]["Action"]=="restore" and tasks()[0]["State"]=="success")
    assert tasks()[1]["Action"]=="unban"
    action("unbind")
    wait(lambda: details()["Unbound"] and not details()["Online"])
    wait(lambda:any(r["ClientID"]=="new-id" and r["State"]=="rejected" for r in call("/admin/registration")))
    action("bind")
    wait(lambda: details()["Online"] and not details()["Unbound"])
    previous=details()["IP"]
    action("disconnect")
    wait(lambda: details()["Online"] and details()["IP"]!=previous and tasks()[0]["Action"]=="disconnect")
    print("OK: tasks, pause/resume, key rotation, restart, reload, access control, offline cancel")
    endpoint = "/admin/server"
    initial = call(endpoint)
    d = details()
    assert d["Directory"]["Verified"] and d["Directory"]["Proxies"] == len(d["Config"].get("proxies") or [])
    assert {17620,17621}.issubset(call("/admin/tools?op=ports")["tcp"])
    for op in ("forget","upgrade"):
        call("/admin/fleet?id="+d["ID"]+"&op="+op,dict(Revision=d["Revision"],Confirm=d["ClientID"]),status=409)
    assert details()["Revision"]==d["Revision"]
    assert call("/admin/release?op=info")["role"]=="frps"
    assert call("/admin/release?op=info&id="+device["ID"])["role"]=="frpc"
    if os.getenv("AUDIT_RELEASE"):
        tag=os.environ["AUDIT_RELEASE"]
        def verify_asset():
            path="/admin/release?id="+device["ID"]+"&tag="+tag
            with api.open(ROOT+path,timeout=90) as result:
                release=json.load(result)
            assert release["tag"]==tag and release["platform"]["Build"]==tag
            assert release["asset"].endswith("_linux_amd64.tar.gz")
            with api.open(ROOT+path+"&op=download&digest="+release["digest"],timeout=120) as asset:
                data=asset.read()
            assert len(data)==release["size"] and "sha256:"+hashlib.sha256(data).hexdigest()==release["digest"]
        verify_asset()
        print("OK: authenticated release download, revision and verification against GitHub digest")
    call("/admin/release?tag=untrusted",status=422)
    assert initial["writable"] and initial["build"]
    Path("shared.toml").chmod(0o400)
    assert not call(endpoint)["writable"]
    call(endpoint,dict(Action="apply",Digest=initial["digest"],Format="toml",Text=initial["text"]),status=500)
    assert call(endpoint)["digest"]==initial["digest"] and not call(endpoint)["history"]
    Path("shared.toml").chmod(0o600)
    syntax=call(endpoint,dict(Action="preview",Digest=initial["digest"],Format="toml",Text="a = 1\nb = [}"),status=422)
    assert "line 2" in syntax["error"]
    for fmt in ("json","yaml","toml"):
        converted=call(endpoint,dict(Action="convert",Format=initial["format"],Text=initial["text"],Output=fmt,Digest=initial["digest"]))
        assert "adminPortReuse" in converted and "integration" not in converted
    assert "integration" not in initial["text"] and "integration" not in json.dumps(initial["fields"])
    def update(doc, **change):
        return dict(Action="apply", Digest=doc["digest"], Format="json", Text=json.dumps({**doc["fields"], **change}))
    call(endpoint, update(initial, unknown=True),status=422)
    call(endpoint, update(initial, custom404Page="/etc/passwd"),status=422)
    call(endpoint, {**update(initial),"Digest":"stale"},status=409)
    def refreshed():
        try:
            call("/admin/session", {"user":"demo","password":"integration-only"})
            return call(endpoint)
        except (AssertionError, OSError, http.client.HTTPException):
            return None
    hot=update(initial,userConnTimeout=16,maxPortsPerClient=42)
    assert not call(endpoint,{**hot,"Action":"preview"})["restart"]
    assert not call(endpoint,hot)["restart"]
    assert call("/admin/policy?op=server")["Active"]["MaxPortsPerClient"]==42
    initial=call(endpoint)
    backup=initial["history"][0]
    restored=call(endpoint+"?backup="+backup)
    assert "integration" not in restored["text"]
    call(endpoint,dict(Action="convert",Digest=initial["digest"],Output="json",Backup=backup),status=400)
    call(endpoint,dict(Action="preview",Digest=initial["digest"],Backup=backup))
    assert call(endpoint)["active"]==initial["active"]
    backup_file=Path("shared.toml.admin-history",backup)
    data=backup_file.read_bytes()
    backup_file.write_bytes(data+b"\n")
    call(endpoint+"?backup="+backup,status=500)
    backup_file.write_bytes(data)
    change = update(initial,vhostHTTPTimeout=65)
    assert call(endpoint, {**change,"Action":"preview"})["timeout"]==60
    trial=call(endpoint,change)
    time.sleep(1)
    doc=wait(refreshed)
    assert doc["deadline"] and doc["active"]==trial["digest"] and doc["fields"]["maxPortsPerClient"]==42
    call(endpoint,dict(Action="confirm",Digest=doc["digest"]))
    assert not call(endpoint)["deadline"]
    with socket.socket() as busy:
        busy.bind(("127.0.0.1",0))
        busy.listen()
        call(endpoint,update(doc,adminLegacyPort=busy.getsockname()[1]))
        time.sleep(1)
        restored=wait(refreshed)
        assert restored["digest"]==doc["digest"] and not restored["deadline"]
    print("OK: server admin-only configuration, secret masking, generation confirmation, port conflict rollback")
    assert details()["ClientID"]=="new-id" and details()["Label"]=="家庭路由"
    fallback = dict(adminMode="full",clientID="fallback",serverAddr="127.0.0.1",serverPort=17629,
                    adminFallbacks=["127.0.0.1:17620"],adminServerPin=pin,auth=dict(token="integration"))
    Path("fallback.json").write_text(json.dumps(fallback))
    start("frpc","fallback.json")
    entry=wait(lambda:next((d for d in call("/admin/devices") if d["ClientID"]=="fallback" and d.get("Digest")),None))
    assert entry["Endpoint"].endswith(":17620")
    f_url="/admin/devices?id="+entry["ID"]
    cfg=call(f_url+"&config=1")[0]["Config"]
    cfg["common"]["serverPort"]=17620
    change=call(f_url,dict(Revision=0,Config=cfg),"PUT")
    wait(lambda:call(f_url)[0]["Applied"]==change["Revision"])
    assert json.loads(Path("fallback.json").read_text())["serverPort"]==17620
    for key in ["earlier-secret","later-secret"]:
        d=call(f_url+"&config=1")[0]
        cfg=d["Config"]
        cfg["proxies"]=[dict(name="archived",type="stcp",secretKey=key,localPort=18080)]
        rev=call(f_url,dict(Revision=d["Revision"],Config=cfg),"PUT")["Revision"]
        wait(lambda:call(f_url)[0]["Applied"]==rev)
        assert key in Path("fallback.json").read_text()
    history=call("/admin/tools?op=history&id="+entry["ID"])
    assert "earlier-secret" not in json.dumps(history)
    old=history[0]
    restore=dict(ID=entry["ID"],Revision=rev,History=dict(At=old["At"],Revision=old["Revision"]), Config=old["Config"])
    preview=call("/admin/tools?op=preview",[restore])
    assert "earlier-secret" not in json.dumps(preview)
    call("/admin/tools?op=apply",preview)
    wait(lambda:call(f_url)[0]["Applied"]==rev+1)
    assert "earlier-secret" in Path("fallback.json").read_text()
    print("OK: fallback enrollment, read-only preflight and historical credential recovery")
    if os.getenv("EXTENDED_ACCEPTANCE"):
        migration_recovery()
        extended(entry,device)


def migration_recovery():
    """Keep the original certificate active while switching one of two clients."""
    global ROOT
    previous=ROOT
    ROOT="http://127.0.0.1:17720"
    Path("migration.toml").write_text("""
bindAddr = "127.0.0.1"
bindPort = 17720
webServer.addr = "127.0.0.1"
webServer.port = 17720
webServer.user = "demo"
webServer.password = "integration-only"
auth.token = "next-token"
adminStore = "migration-data"
adminPortReuse = true
adminAutoCert = true
adminLegacyPort = 17721
adminLegacyToken = "old-token"
adminLegacyCertFile = "cert.pem"
adminLegacyKeyFile = "key.pem"
""")
    login=dict(user="demo",password="integration-only")
    def reconnect():
        try:
            call("/admin/session",login)
            return call("/admin/server")
        except (AssertionError,OSError,http.client.HTTPException):
            return None
    start("frps","migration.toml")
    initial=wait(reconnect)
    pin=initial["pin"]
    old_ca=os.environ.get("SSL_CERT_FILE")
    os.environ["SSL_CERT_FILE"]=str(Path("cert.pem").resolve())
    try:
        for i in range(2):
            filename="migrate-"+str(i)+".json"
            Path(filename).write_text(json.dumps(dict(serverAddr="127.0.0.1",serverPort=17721,loginFailExit=False,
                clientID="migrate-"+str(i),adminMode="full",adminConfirmSeconds=12,auth=dict(token="old-token"),
                transport=dict(tls=dict(enable=True,useSystemCa=True)),
                proxies=[dict(name="old-"+str(i),type="tcp",localPort=18080,remotePort=17730+i)])))
            start("frpc",filename)
    finally:
        if old_ca is None:
            del os.environ["SSL_CERT_FILE"]
        else:
            os.environ["SSL_CERT_FILE"]=old_ca
    wait(lambda:len([d for d in call("/admin/devices") if d["Online"] and d["Digest"]])==2)
    wait(lambda:echo(17730) and echo(17731))
    a,b=call("/admin/devices")
    path="/admin/devices?id="+a["ID"]
    def read():
        return call(path+"&config=1")[0]
    def change(pin):
        cfg=read()["Config"]
        cfg["common"]["serverPort"]=17720
        opts=cfg["common"]["options"]
        opts["transport"]["tls"]["useSystemCa"]=False
        opts["auth"]["token"]="next-token"
        opts["adminServerPin"]=pin
        return call(path,dict(Revision=read()["Revision"],Config=cfg),"PUT")["Revision"]
    failed=change("0"*64)
    wait(lambda:read()["Attempt"]==failed and "rolled back" in read()["Error"])
    wait(lambda:echo(17730) and echo(17731))
    assert "old-token" in Path("migrate-0.json").read_text()
    rev=change(pin)
    wait(lambda:read()["Applied"]==rev and read()["Endpoint"].endswith(":17720"))
    assert call("/admin/devices?id="+b["ID"])[0]["Endpoint"].endswith(":17721")
    wait(lambda:echo(17730) and echo(17731))
    print("OK: system CA trust store, pin rejection, old and new TLS identities with independent tokens and live forwarding")
    doc=call("/admin/server")
    web=dict(doc["fields"]["webServer"],password="replace-in-test")
    preview=dict(Action="preview",Digest=doc["digest"],Format="json",Text=json.dumps({**doc["fields"],"webServer":web}))
    assert call("/admin/server",preview)["timeout"]==120
    edit=dict(Action="apply",Digest=doc["digest"],Format="json",Text=json.dumps({**doc["fields"],"vhostHTTPTimeout":78}))
    before=time.monotonic()
    trial=call("/admin/server",edit)
    time.sleep(2)
    pending=wait(reconnect)
    assert pending["deadline"] and pending["digest"]==trial["digest"]
    time.sleep(max(0,62-(time.monotonic()-before)))
    restored=wait(reconnect)
    assert restored["digest"]==initial["digest"] and not restored["deadline"] and restored["pin"]==pin
    wait(lambda:echo(17730) and echo(17731))
    wait(lambda:read()["Applied"]==rev)
    print("OK: dashboard migration timeout policy and live 60s automatic server recovery")
    ROOT=previous
    wait(reconnect)


def extended(entry,peer):
    """Run on throwaway CI clients. No access to external infrastructure."""
    url="/admin/devices?id="+entry["ID"]
    def device():
        return call(url+"&config=1")[0]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":1366,"height":920})
        page.set_default_timeout(12000)
        issues=[]
        page.on("pageerror",lambda e:issues.append(str(e)))
        page.goto(ROOT+"/static/#/manage?id="+entry["ID"]+"&tab=editor")
        page.get_by_label("用户名").fill("demo")
        page.locator("input[type=password]").fill("integration-only")
        def click(name):
            page.get_by_role("button",name=name,exact=True).click()
        click("登录")
        click("可视化配置")
        page.get_by_label("本地变更冲突策略").select_option("manual")
        click("返回文本")
        assert json.loads(page.get_by_label("Configuration",exact=True).input_value())["common"]["adminConflictPolicy"]=="manual"
        click("仅保存草稿")
        page.get_by_text("已暂存，未下发").wait_for()
        click("载入期望配置")
        with page.expect_response(lambda r:"op=draft" in r.url) as draft:
            click("载入草稿")
        assert draft.value.ok
        page.wait_for_function("() => document.querySelector('.desk textarea').value.includes('manual')")
        click("校验并预览")
        with page.expect_response(lambda r:"op=apply" in r.url) as apply:
            page.get_by_role("button",name="确认应用",exact=False).click()
        assert apply.value.ok
        wait(lambda:device()["Config"]["common"]["adminConflictPolicy"]=="manual" and device()["Applied"]==device()["Revision"])
        page.locator(".sidebar").get_by_role("link",name="批量管理").click()
        for system in ("OpenWrt","Linux","Windows","Docker","HTTP","低资源","TCP"):
            click(system)
            data=json.loads(page.get_by_label("Configuration",exact=True).input_value())
            assert data["interval"]==(60 if system in ("OpenWrt","低资源") else 15)
        page.get_by_placeholder("模板名称",exact=True).fill("qa")
        click("保存脱敏模板")
        page.get_by_role("button",name="qa",exact=True).wait_for()
        page.locator(".sidebar").get_by_role("link",name="配置模板").click()
        page.get_by_placeholder("查找模板").fill("qa")
        page.get_by_role("link",name="使用模板").click()
        page.get_by_role("button",name="qa",exact=True).wait_for()
        page.wait_for_function("() => document.querySelector('.desk textarea')?.value.includes('service-{clientID}')")
        click("删除指定模板")
        page.get_by_role("button",name="qa",exact=True).wait_for(state="detached")
        for text in ("fallback","new-id"):
            page.locator(".desk label").filter(has_text=text).locator('input[type="checkbox"]').check()
        with page.expect_response(lambda r:"op=preview" in r.url) as bulk:
            click("校验并预览")
        for edit in bulk.value.request.post_data_json:
            original=call("/admin/devices?id="+edit["ID"]+"&config=1")[0]["Config"]
            assert edit["Config"].get("common")==original.get("common")
        page.get_by_placeholder("批量名称",exact=False).fill("qa-{clientID}")
        page.get_by_placeholder("新分组",exact=False).fill("qa-fleet")
        page.get_by_placeholder("替换标签",exact=False).fill("east,canary")
        page.get_by_placeholder("上报周期",exact=False).fill("12")
        click("预览批量设置")
        page.get_by_text('qa-fallback',exact=False).first.wait_for()
        page.get_by_role("button",name="确认应用",exact=False).click()
        page.get_by_text("批量处理结果").wait_for()
        wait(lambda:device()["Label"]=="qa-fallback" and device()["Applied"]==device()["Revision"])
        wait(lambda:call("/admin/devices?id="+peer["ID"])[0]["Label"]=="qa-new-id")
        for target in [entry["ID"],peer["ID"]]:
            row=call("/admin/devices?id="+target)[0]
            assert row["Interval"]==12 and row["Tags"]==["east","canary"] and row["Group"]=="qa-fleet"
            assert call("/admin/fleet?id="+target)[target][0]["Label"]==row["Label"]
        page.locator(".manage .panel").filter(has_text="批量处理结果").get_by_role("button",name="关闭").click()
        nav=page.locator(".sidebar")
        nav.get_by_role("link",name="客户端管理").click()
        page.locator(".client-name-link").first.click()
        click("资源监控")
        click("30 天")
        click("日志与告警")
        click("暂停订阅")
        click("继续订阅")
        nav.get_by_role("link",name="账号与安全").click()
        page.get_by_role("link",name="用户与 API 令牌").click()
        page.locator(".surface form select").first.wait_for()
        assert not page.locator(".manage").count()
        nav.get_by_role("link",name="操作审计").click()
        click("订阅审计")
        click("暂停订阅")
        click("EN")
        nav.get_by_role("link",name="Clients",exact=True).click()
        page.locator(".client-name-link").first.click()
        page.locator(".metrics").wait_for()
        page.set_viewport_size({"width":390,"height":920})
        for tab in ("Tasks","Configuration","Monitoring","Logs & alerts","Settings"):
            click(tab)
            page.locator("article .desk").first.wait_for()
            assert page.evaluate("document.querySelector('#content').scrollWidth <= innerWidth"),tab
        for label in ("Access","Server management"):
            click("Toggle menu")
            nav.get_by_role("link",name=label,exact=True).click()
            page.locator(".surface").wait_for()
            assert page.evaluate("document.querySelector('#content').scrollWidth <= innerWidth"),label
        assert not issues,issues
        browser.close()
    before=device()
    endpoint="/admin/fleet?id="+entry["ID"]
    failed=json.loads(json.dumps(before["Config"]))
    failed["common"]["options"]["adminFallbacks"]=["unapproved.invalid:7000"]
    rev=call(url,dict(Revision=before["Revision"],Config=failed),"PUT")["Revision"]
    wait(lambda:device()["Attempt"]==rev and "not approved" in device()["Error"])
    retry=call(endpoint+"&op=retry",dict(Revision=rev))["Revision"]
    wait(lambda:device()["Attempt"]==retry and "not approved" in device()["Error"])
    assert call(endpoint)[entry["ID"]][0]["State"]=="failed"
    rev=call(url,dict(Revision=retry,Config=device()["Local"]),"PUT")["Revision"]
    wait(lambda:device()["Applied"]==rev)
    for i in range(32):
        rev=call(url,dict(Revision=rev,Label="history-"+str(i),Config=device()["Config"]),"PUT")["Revision"]
        wait(lambda:device()["Applied"]==rev)
    assert len(call("/admin/tools?op=history&id="+entry["ID"]))==30
    for i in range(32):
        doc=call("/admin/server")
        edit=dict(Action="apply",Digest=doc["digest"],Format="json",Text=json.dumps({**doc["fields"],"userConnTimeout":i+1}))
        assert not call("/admin/server",edit)["restart"]
    assert len(call("/admin/server")["history"])==30
    assert len(list(Path("shared.toml.admin-history").glob("*.sha256")))==30
    assert Path("fallback.json.3").is_file() and not Path("fallback.json.4").exists()
    print("OK: full visual editor, draft, seven presets, template library, two-device batch rename, audit, mobile tabs, task retry, 30/30/3 retention")
    transfer_acceptance(entry["ID"],peer["ID"])


def transfer_acceptance(src,dst):
    def row(id):
        return call("/admin/devices?id="+id+"&config=1")[0]
    def payload(d):
        return {k:d[k] for k in ("ID","Label","Group","Tags","Revision","Digest","Config")}
    def batch(*edits):
        preview=call("/admin/tools?op=preview",list(edits))
        call("/admin/tools?op=apply",preview)
        for edit in edits:
            wait(lambda:row(edit["ID"])["Applied"]==edit["Revision"]+1)
    def auto(id,name):
        p=wait(lambda:next((s for s in row(id)["States"] or [] if s["Name"]==name and s["Phase"]=="running"),None))
        port=int(p["Remote"].rsplit(":",1)[1])
        assert port>0
        wait(lambda:echo(port))
        return port
    src_edit=payload(row(src))
    mapping=dict(name="auto-port",type="tcp",localIP="127.0.0.1",localPort=18080,remotePort=0,
                 healthCheck=dict(type="http",path="/probe",timeoutSeconds=2,intervalSeconds=10,maxFailed=2),
                 transport=dict(useEncryption=True,useCompression=True,bandwidthLimit="1MB"))
    src_edit["Config"]["proxies"].append(mapping)
    batch(src_edit)
    assigned = auto(src,"auto-port")
    assert any(p["Name"]=="auto-port" and p["Port"]==assigned and p["ID"]==src for p in call("/admin/tools?op=ports")["owners"])
    diag=call("/admin/check?id="+src,dict(Name="auto-port"))
    assert diag["TCP"]=="ok" and diag["HTTP"]=="200" and diag["DNS"]=="ok"
    src_edit,dst_edit=payload(row(src)),payload(row(dst))
    moved=src_edit["Config"]["proxies"].pop()
    moved["name"]="transferred"
    dst_edit["Config"]["proxies"]=(dst_edit["Config"]["proxies"] or [])+[moved]
    batch(src_edit,dst_edit)
    auto(dst,"transferred")
    assert not any(p["Name"]=="auto-port" for p in row(src)["States"] or [])
    assert row(dst)["Config"]["proxies"][-1]["transport"]==mapping["transport"]
    edit=payload(row(dst))
    edit["Config"]["proxies"][-1]=dict(name="transferred",type="http",customDomains=["move.example.org"],localPort=18080)
    # This fixture has no HTTP vhost listener. A protocol change that cannot
    # register must preserve the previous TCP mapping.
    call("/admin/tools?op=apply",[edit])
    wait(lambda:"rolled back" in row(dst)["Error"])
    auto(dst,"transferred")
    evidence=call("/admin/observe?op=watch&id="+src+"&from="+str(int(time.time())-3600)+"&to="+str(int(time.time())))
    assert evidence["History"] and any(e["Mapping"]=="auto-port" and e["Kind"]=="mapping removed" for e in evidence["Events"])
    print("OK: auto allocation, HTTP health probe, managed transfer, failed protocol change, custom history, mapping-specific removal log")


with tempfile.TemporaryDirectory() as root:
    os.chdir(root)
    try:
        main()
        if os.getenv("PHASE3"):
            phase3()
    except Exception:
        for log in logs:
            log.seek(0)
            print(log.read()[-2500:])
        raise
    finally:
        for p in reversed(procs):
            stop(p)
        for log in logs:
            log.close()
        os.chdir(BIN)
