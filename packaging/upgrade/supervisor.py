#!/usr/bin/env python3
"""Opt-in Linux standalone frpc updater. No command, URL or path comes from frps."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request

REPO = "dixtdf/frp-admin"
ROOT = Path("/var/lib/frpc-upgrade")
BINARY = Path("/usr/local/bin/frpc")
CONFIG = Path("/etc/frp/frpc.toml")
LIMIT = 128 << 20


def require(test):
    if not test:
        raise ValueError("upgrade check failed")


def version(tag):
    match = re.fullmatch(r"v(\d{1,8})\.(\d{1,8})\.(\d{1,8})(?:-admin\.([1-9]\d{0,7}))?", tag, re.ASCII)
    require(match)
    return tuple(map(int, match.groups("0")))


class AssetsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        require(target.scheme == "https" and target.netloc in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com"})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    with urllib.request.build_opener(AssetsOnly()).open(url, timeout=30) as f:
        data = f.read(limit + 1)
        require(len(data) <= limit)
        return data


def release(q, target):
    tag, arch = q["Tag"], q["Arch"]
    require(version(tag) > version(q["From"]))
    require(re.fullmatch("[a-z0-9_]{2,20}", arch))
    base = tag[1:].split("-")[0]
    stem = f"frp_{base}_linux_{arch}"
    name = stem + ".tar.gz"
    info = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/tags/{tag}", 2 << 20))
    require(info["tag_name"] == tag and not info["draft"] and not info["prerelease"])
    asset, = [a for a in info["assets"] if a["name"] == name]
    size = asset["size"]
    require(asset["digest"] == q["Digest"] and 0 < size <= LIMIT)
    data = fetch(f"https://github.com/{REPO}/releases/download/{tag}/{name}", size)
    require(len(data) == size and "sha256:" + hashlib.sha256(data).hexdigest() == q["Digest"])
    import io
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        member = archive.getmember(stem + "/frpc")
        require(member.isfile() and 0 < member.size <= LIMIT)
        with archive.extractfile(member) as source, target.open("xb") as out:
            shutil.copyfileobj(source, out)
            out.flush()
            os.fsync(out.fileno())
    target.chmod(0o755)
    output = subprocess.check_output([target, "--version"], timeout=10)
    require(output.decode().strip() == base)
    subprocess.run([target, "verify", "-c", CONFIG], check=True, timeout=15,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def restart():
    subprocess.run(["/usr/bin/systemctl", "restart", "frpc.service"], check=True, timeout=45)


def read_status():
    return json.loads((ROOT / "status.json").read_bytes())


def registered(tag, before):
    for _ in range(90):
        try:
            s = read_status()
            if (s["registered"] and s["online"] and s["build"] == tag and
                    s["clientID"] == before["clientID"] and s["server"] == before["server"] and
                    not s.get("error") and s["failed"] <= before["failed"] and s["proxies"] >= before["proxies"]):
                return True
        except (OSError, KeyError, ValueError):
            pass
        time.sleep(1)
    return False


def record(path, value):
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as out:
        out.write(json.dumps(value).encode())
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def supervise():
    req, result = ROOT / "request.json", ROOT / "result.json"
    backup = BINARY.with_name("frpc.previous")
    pending = ROOT / "pending.json"
    status = ROOT / "status.json"
    q = json.loads(req.read_bytes())
    receipt = {k: q[k] for k in ("Revision", "Tag", "Digest")}
    if result.exists() and all(json.loads(result.read_bytes()).get(k) == v for k, v in receipt.items()):
        pending.unlink(missing_ok=True)
        req.unlink()
        return
    state = "failed"
    try:
        # A previous interruption after staging must be recovered first.
        require(not pending.exists())
        before = read_status()
        require(before["registered"] and before["online"] and before["build"] == q["From"])
        require(before["mode"] == "full" and 0 <= time.time() - q["Created"] < 180)
        require(BINARY.is_file() and not BINARY.is_symlink() and BINARY.name == "frpc")
        with tempfile.TemporaryDirectory(dir=BINARY.parent) as tmp:
            candidate = Path(tmp) / "frpc"
            release(q, candidate)
            require(hashlib.sha256(CONFIG.read_bytes()).hexdigest() == q["Base"])
            require(json.loads(req.read_bytes()) == q and time.time() - q["Created"] < 240)
            shutil.copy2(BINARY, Path(tmp) / "previous")
            os.replace(Path(tmp) / "previous", backup)
            record(pending, receipt)
            os.replace(candidate, BINARY)
            status.unlink(missing_ok=True)
            restart()
            require(registered(q["Tag"], before))
            require(hashlib.sha256(CONFIG.read_bytes()).hexdigest() == q["Base"])
            state = "confirmed"
    except Exception as exc:
        print("Upgrade check failed:", type(exc).__name__, flush=True)
        if pending.exists():
            require(json.loads(pending.read_bytes()) == receipt)
            if backup.exists():
                os.replace(backup, BINARY)
            restart()
            state = "rollback"
    record(result, dict(receipt, State=state))
    pending.unlink(missing_ok=True)
    req.unlink()


if __name__ == "__main__":
    os.umask(0o077)
    supervise()
