"""Build a portable MSVC runtime and an exact chartdbs.cpp baseline variant."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path.cwd()
CORE = ROOT / "core"
BUILD = CORE / "build"
RUNTIME = ROOT / "runtime"
EVIDENCE = ROOT / "evidence"
EVIDENCE.mkdir(exist_ok=True)
HEAD = "e300f484cf7641416267d2d7d1fc56a1c0ebda4a"
BASE = "92cd2df8c76aa180273a916c6936965e574da42c"
SOURCE = "gui/src/chartdbs.cpp"


def run(*command, cwd=ROOT):
    subprocess.run(command, cwd=cwd, check=True)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=CORE)


def digest(data):
    return hashlib.sha256(data).hexdigest()


assert git("rev-parse", "HEAD").decode().strip() == HEAD
changed = git("diff", "--name-only", BASE, HEAD).decode().splitlines()
assert sorted(changed) == sorted([SOURCE, "test/missing_mbtiles.md",
                                  "test/missing_mbtiles.py"]), changed
baseline = git("show", f"{BASE}:{SOURCE}")
fixed = git("show", f"{HEAD}:{SOURCE}")
unit = CORE / SOURCE
original = unit.read_bytes()
assert original.replace(b"\r\n", b"\n") == fixed

run("cmake", "--install", str(BUILD), "--config", "Release", "--prefix", str(RUNTIME))
for folder in (CORE / "cache/buildwin", CORE / "cache/vcpkg/installed/x64-windows/bin"):
    for dll in folder.glob("*.dll"):
        shutil.copy2(dll, RUNTIME / dll.name)
assert (RUNTIME / "opencpn.exe").is_file()
assert (RUNTIME / "opencpn-glutil.exe").is_file()
try:
    unit.write_bytes(baseline)
    run("cmake", "--build", str(BUILD), "--config", "Release", "--target",
        "opencpn", "--", "/m:2")
    shutil.copy2(BUILD / "Release/opencpn.exe", RUNTIME / "opencpn-before.exe")
finally:
    unit.write_bytes(original)

for config in BUILD.rglob("config.h"):
    source = config.read_text(errors="replace")
    ver = re.search(r'^#define VERSION_FULL "([^"]+)"', source, re.M)
    date = re.search(r'^#define VERSION_DATE "([^"]+)"', source, re.M)
    if ver and date:
        break
else:
    raise RuntimeError("Generated OpenCPN version header not found")

manifest = {"head": HEAD, "base": BASE, "version": ver[1], "build_date": date[1],
            "source_sha256": {"before": digest(baseline), "fixed": digest(fixed)},
            "binary_sha256": {name: digest((RUNTIME / name).read_bytes())
                              for name in ("opencpn.exe", "opencpn-before.exe")}}
record = json.dumps(manifest, indent=2)
(RUNTIME / "manifest.json").write_text(record)
(EVIDENCE / "manifest.json").write_text(record)
