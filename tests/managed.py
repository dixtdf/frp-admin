"""Run against the two binaries built by Actions, using temporary loopback fixtures."""
import http.cookiejar
import http.server
import json
import os
from pathlib import Path
import socket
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


def echo(addr):
    with socket.create_connection(("127.0.0.1", addr), timeout=1) as sock:
        sock.sendall(b"GET /probe HTTP/1.0\r\n\r\n")
        return b"200 OK" in sock.recv(256)


def browser_check():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: print("Dashboard error:", e))
        issues = []
        page.on("dialog", lambda d: (issues.append(d.type), d.dismiss()))
        page.on("response", lambda r: issues.append("Basic challenge") if "www-authenticate" in r.headers else None)
        page.goto(ROOT + "/static/#/manage")
        page.get_by_label("用户名").fill("demo")
        page.get_by_label("密码").fill("incorrect")
        page.get_by_role("button", name="登录").click()
        page.get_by_role("alert").wait_for()
        page.locator("input[type=password]").fill("integration-only")
        page.get_by_role("button", name="登录").click()
        page.get_by_role("button", name="添加映射").click()
        form = page.get_by_role("dialog")
        form.get_by_label("名称").fill("from-browser")
        form.get_by_label("本地端口").fill("18080")
        form.get_by_label("远程端口", exact=False).fill("18089")
        form.get_by_role("button", name="确认保存").click()
        wait(lambda: echo(18089))
        page.get_by_text("from-browser", exact=True).first.wait_for()
        for width in [1366, 390]:
            page.set_viewport_size({"width":width, "height":900})
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(BIN.parent.parent / f"dashboard-{width}.png"), full_page=True)
        page.get_by_role("button", name="退出登录").click()
        page.get_by_label("用户名").wait_for()
        assert not issues, issues
        browser.close()
        print("OK: Chrome login, failed credentials, add mapping, desktop/mobile layout, logout")


def main():
    subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-keyout", "key.pem",
                    "-out", "cert.pem", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-days", "1"], check=True, stderr=subprocess.DEVNULL)
    Path("probe").write_text("ok")
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 18080), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    Path("s.toml").write_text("""
bindAddr = "127.0.0.1"
bindPort = 17000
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
    stop(server)
    start("frps", "s.toml")
    wait(lambda: call("/admin/session", login))
    wait(lambda: read()["Applied"] == 5 and echo(18084))
    print("OK: sessions, v1/v2, isolated forwarding, revisions, rollback, offline edits, restart")
    browser_check()


with tempfile.TemporaryDirectory() as root:
    os.chdir(root)
    try:
        main()
    except Exception:
        for log in logs:
            log.seek(0)
            print(log.read()[-2500:])
        raise
    finally:
        for p in procs:
            stop(p)
        for log in logs:
            log.close()
        os.chdir(BIN)
