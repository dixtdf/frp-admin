"""Check the host updater without changing any system service or external release."""
from pathlib import Path
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging/upgrade"))
import supervisor as host

binary = Path("upstream/bin/frpc").resolve()
version = host.subprocess.check_output([binary, "--version"], text=True).strip()
tag = "v" + version + "-admin.10"
stem = "frp_" + version + "_linux_amd64"
buffer = io.BytesIO()
with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
    archive.add(binary, arcname=stem + "/frpc")
data = buffer.getvalue()
digest = "sha256:" + hashlib.sha256(data).hexdigest()


def fetch(url, limit):
    if url == "https://api.github.com/repos/dixtdf/frp-admin/releases/tags/" + tag:
        return json.dumps(dict(tag_name=tag, draft=False, prerelease=False,
                               assets=[dict(name=stem + ".tar.gz", size=len(data), digest=digest)])).encode()
    assert url == f"https://github.com/dixtdf/frp-admin/releases/download/{tag}/{stem}.tar.gz"
    return data if scenario != "corrupt" else data[:-1] + bytes([data[-1] ^ 1])


host.fetch = fetch
for scenario in ["corrupt", "rollback", "confirmed", "interrupted", "stale"]:
    with tempfile.TemporaryDirectory() as tmp:
        host.ROOT = root = Path(tmp)
        host.BINARY = root / "frpc"
        host.BINARY.write_bytes(b"old")
        host.CONFIG = root / "frpc.toml"
        host.CONFIG.write_text('serverAddr = "127.0.0.1"\nserverPort = 7000\n')
        before = dict(registered=True, online=True, build="v" + version + "-admin.9", mode="full",
                      clientID="qa", server="127.0.0.1:7000", failed=0, proxies=1)
        host.record(root / "status.json", before)
        req = dict(Tag=tag, Revision=4, Digest=digest)
        if scenario == "interrupted":
            host.record(root / "pending.json", req)
            host.BINARY.rename(root / "frpc.previous")
            host.BINARY.write_bytes(b"partial")
        host.record(root / "request.json", dict(req, Created=int(time.time()), From=before["build"],
                    Arch="amd64", Base=hashlib.sha256(host.CONFIG.read_bytes()).hexdigest()))
        if scenario == "stale":
            host.CONFIG.write_text("# changed")
        restarts = []
        def restart():
            restarts.append(host.BINARY.read_bytes()[:3])
            host.record(root / "status.json", dict(before, build=tag))
        host.restart = restart
        if scenario == "rollback":
            check = host.registered
            host.registered = lambda *_: False
        host.supervise()
        if scenario == "rollback":
            host.registered = check
        outcome = json.loads((root / "result.json").read_bytes())["State"]
        assert not (root / "request.json").exists() and not (root / "pending.json").exists()
        if scenario == "confirmed":
            assert outcome == scenario and host.BINARY.read_bytes() == binary.read_bytes()
            assert (root / "frpc.previous").read_bytes() == b"old"
        else:
            assert host.BINARY.read_bytes() == b"old"
            if scenario in ("rollback","interrupted"):
                assert outcome == "rollback" and restarts[-1] == b"old"
            else:
                assert outcome == "failed" and not restarts
        print("OK:", scenario, outcome)

# End-to-end task path with actual, differently stamped clients. The network
# release manifest is a fixture and systemd is represented by process restarts.
import http.cookiejar
import os
import shutil
import subprocess
import urllib.request
from urllib.error import HTTPError, URLError

def wait(fn):
    for _ in range(120):
        try:
            if value := fn():
                return value
        except (URLError, OSError, ValueError, IndexError, KeyError):
            pass
        time.sleep(.25)
    raise RuntimeError("upgrade integration timed out: " + str(fn))


api = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(path, body=None, status=200):
    req = urllib.request.Request("http://127.0.0.1:19852/admin/" + path,
                                 json.dumps(body).encode() if body else None,
                                 {"X-Frp-Admin":"1","Content-Type":"application/json"})
    try:
        res = api.open(req, timeout=3)
    except HTTPError as e:
        res = e
    with res:
        assert res.status == status, (path,res.status)
        return json.load(res)


with tempfile.TemporaryDirectory() as tmp:
    host.ROOT = root = Path(tmp)
    host.BINARY = root / "frpc"
    host.CONFIG = root / "frpc.toml"
    shutil.copy2(binary.parent / "test-client-9",host.BINARY)
    server_config = dict(bindAddr="127.0.0.1", bindPort=19852, adminPortReuse=True, adminAutoCert=True,
                         adminStore=str(root / "server"), auth=dict(token="integration"),
                         webServer=dict(addr="127.0.0.1",port=19852,user="demo",password="integration-test"))
    (root / "frps.json").write_text(json.dumps(server_config))
    server = subprocess.Popen([binary.parent / "frps","-c",root / "frps.json"],cwd=root)
    client = None
    def stop(p):
        if p and p.poll() is None:
            p.terminate()
            p.wait(timeout=10)
    def start():
        global client
        stop(client)
        env = dict(os.environ,FRP_ADMIN_STATUS=str(root / "status.json"),FRP_ADMIN_UPGRADE_DIR=tmp)
        client = subprocess.Popen([host.BINARY,"-c",host.CONFIG],cwd=root,env=env)
    host.restart = start
    try:
        wait(lambda:call("session",dict(user="demo",password="integration-test")))
        pin = call("tools?op=pair")["pin"]
        host.CONFIG.write_text(f'''serverAddr = "127.0.0.1"
serverPort = 19852
clientID = "updater"
adminMode = "full"
adminServerPin = "{pin}"
auth.token = "integration"
[[proxies]]
name = "upgrade-check"
type = "tcp"
remotePort = 19853
localPort = 19852
''')
        initial = host.CONFIG.read_bytes()
        start()
        wait(lambda:host.read_status()["registered"] and host.read_status()["proxies"]==1)
        device = call("devices")[0]
        assert "upgrade" in device["Platform"]["Capabilities"]
        key = device["ID"]
        url = "fleet?id=" + key
        def state():
            return call(url)[key][0]["State"]
        for scenario,rev in [("confirmed",10),("rollback",11)]:
            tag = "v" + version + "-admin." + str(rev)
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer,mode="w:gz") as archive:
                archive.add(binary.parent/"test-client-10",arcname=stem+"/frpc")
            data = buffer.getvalue()
            digest = "sha256:"+hashlib.sha256(data).hexdigest()
            d=call("devices")[0]
            args=dict(Revision=d["Revision"],Confirm="updater",Tag=tag,Digest=digest)
            call(url+"&op=upgrade",dict(args,Confirm="other"),409)
            call(url+"&op=upgrade",args)
            wait(lambda:(root/"request.json").exists())
            call(url+"&op=restart",dict(Revision=d["Revision"]+1),409)
            assert state() != "success"
            if scenario=="rollback":
                # Wrong build must not be accepted. Shorten only the timeout.
                check=host.registered
                host.registered=lambda target,previous:wait(lambda:host.read_status()["registered"]) and host.read_status()["build"]==target
            host.supervise()
            wait(lambda:state() == ("success" if scenario=="confirmed" else "rollback"))
            after=call("devices")[0]
            assert after["ID"]==key and after["Platform"]["Build"]=="v"+version+"-admin.10"
            assert host.CONFIG.read_bytes()==initial
            wait(lambda:host.read_status()["registered"] and host.read_status()["proxies"]==1)
            assert urllib.request.urlopen("http://127.0.0.1:19853/healthz",timeout=5).status==200
            print("OK: live frpc task, fixed identity and forwarded request",scenario)
    finally:
        stop(client)
        stop(server)
