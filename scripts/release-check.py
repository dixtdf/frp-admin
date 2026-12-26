"""Check platform coverage, archive layout and executable names against upstream."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import zipfile

release = json.loads(Path(sys.argv[1]).read_text())
tag = sys.argv[2]
assert tag == release["tag_name"] and not release["prerelease"] and not release["draft"]
expected = {a["name"] for a in release["assets"]}
checksums = Path("frp_sha256_checksums.txt")
actual = {p.name for p in Path.cwd().iterdir()}
if checksums.name not in expected or actual != expected - {checksums.name} or not actual:
    raise SystemExit(f"Archive mismatch: {actual ^ (expected - {checksums.name})}")
lines = []
for name in sorted(actual):
    assert name.startswith(f"frp_{tag[1:]}_")
    win = name.endswith(".zip")
    stem = name.removesuffix(".zip" if win else ".tar.gz")
    suffix = ".exe" if win else ""
    files = {f"{stem}/{n}" for n in ("frpc" + suffix, "frps" + suffix, "frpc.toml", "frps.toml", "LICENSE")}
    if win:
        with zipfile.ZipFile(name) as z:
            assert z.testzip() is None
            contents = {i.filename for i in z.infolist() if not i.is_dir()}
    else:
        with tarfile.open(name) as t:
            contents = {m.name for m in t if m.isfile()}
            for binary in ("frpc", "frps"):
                assert t.getmember(f"{stem}/{binary}").mode & 0o111
    assert contents == files, (name, contents)
    lines.append(hashlib.sha256(Path(name).read_bytes()).hexdigest() + "  " + name)
checksums.write_text("\n".join(lines)+"\n")
print("Confirmed", len(lines), "archives")
