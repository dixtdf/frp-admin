"""Check released Linux executables together on private ephemeral test services."""
import http.server
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = Path.cwd()
API = "http://127.0.0.1:27500"
LOGIN = {"user": "test", "password": "for-loopback-only"}


def wait(procs, predicate):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        for proc in procs:
            assert proc.poll() is None, proc.args
        try:
            if predicate():
                return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(.2)
    raise AssertionError("timed out waiting for " + str(predicate))


def fetch(path, headers=None, data=None, expected=200):
    req = urllib.request.Request(API + path, data=data, headers=headers or {})
    try:
        res = urllib.request.urlopen(req, timeout=3)
    except urllib.error.HTTPError as error:
        res = error
    with res:
        assert "WWW-Authenticate" not in res.headers
        assert res.status == expected, (path, res.status, expected)
        return res.headers, res.read()


def forwarded():
    with socket.create_connection(("127.0.0.1", 28081), timeout=1) as sock:
        sock.sendall(b"GET / HTTP/1.0\r\n\r\n")
        return b"200 OK" in sock.recv(256)


def check(server, client, wire):
    procs = []
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048",
                        "-keyout", "key.pem", "-out", "cert.pem", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=IP:127.0.0.1", "-days", "1"],
                       cwd=root, check=True, stderr=subprocess.DEVNULL)
        (root / "frps.toml").write_text("""
bindAddr = "127.0.0.1"
bindPort = 27000
proxyBindAddr = "127.0.0.1"
auth.token = "loopback"
transport.tls.certFile = "cert.pem"
transport.tls.keyFile = "key.pem"
webServer.addr = "127.0.0.1"
webServer.port = 27500
webServer.user = "test"
webServer.password = "for-loopback-only"
webServer.pprofEnable = true
enablePrometheus = true
""")
        if server=="enhanced":
            path=root/"frps.toml"
            path.write_text(path.read_text().replace("bindPort = 27000","bindPort = 27500\nadminPortReuse = true"))
        (root / "frpc.toml").write_text(f"""
clientID = "legacy-proof"
serverAddr = "127.0.0.1"
serverPort = {27500 if server=="enhanced" else 27000}
auth.token = "loopback"
transport.tls.trustedCaFile = "cert.pem"
transport.wireProtocol = "{wire}"
[[proxies]]
name = "local-web"
type = "tcp"
localPort = 28080
remotePort = 28081
""")

        def start(kind, name):
            p = subprocess.Popen([ROOT / kind / name, "-c", name+".toml"], cwd=root)
            procs.append(p)
            return p

        try:
            start(server, "frps")
            wait(procs, lambda: fetch("/healthz"))
            node = start(client, "frpc")
            wait(procs, forwarded)
            if server == "enhanced":
                for path in ["/metrics", "/debug/pprof/", "/api/v2/clients", "/admin/devices"]:
                    fetch(path, expected=401)
                header, _ = fetch("/admin/session", {"X-Frp-Admin": "1"}, json.dumps(LOGIN).encode())
                auth = {"Cookie": header["Set-Cookie"].split(";")[0], "X-Frp-Admin": "1"}
                fetch("/metrics", auth)
                fetch("/debug/pprof/", auth)
                assert b"legacy-proof" in fetch("/api/v2/clients", auth)[1]

                def devices():
                    return json.loads(fetch("/admin/devices", auth)[1])

                if client == "original":
                    assert devices() == []
                    assert json.loads(fetch("/admin/registration",auth)[1])[0]["State"]=="legacy"
                else:
                    wait(procs, lambda: len(devices()) == 1)
                    node.terminate()
                    node.wait(5)
                    procs.remove(node)
                    wait(procs, lambda: not devices()[0]["Online"])
                    key = root / "frpc.toml.device"
                    key.rename(root / "old-key")
                    start(client, "frpc")
                    wait(procs, forwarded)
                    wait(procs, key.exists)
                    time.sleep(2)
                    assert not devices()[0]["Online"], "new key accepted an existing managed identity"
            else:
                assert not (root / "frpc.toml.device").exists()
            print("OK:", server, "frps /", client, "frpc /", wire)
        finally:
            for proc in reversed(procs):
                proc.terminate()
                proc.wait(10)


class TestPage(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()


with http.server.ThreadingHTTPServer(("127.0.0.1", 28080), TestPage) as local:
    threading.Thread(target=local.serve_forever, daemon=True).start()
    for version in ("v1", "v2"):
        check("original", "enhanced", version)
        check("enhanced", "original", version)
        check("enhanced", "enhanced", version)
