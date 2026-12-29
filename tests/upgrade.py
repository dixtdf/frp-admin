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
