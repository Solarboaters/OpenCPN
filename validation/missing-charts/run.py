"""Exercise real MBTiles chart loads on a disposable native Windows desktop."""
from collections import Counter
import ctypes
from ctypes import wintypes
import hashlib
import json
import ntpath
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time

from PIL import ImageGrab

ROOT = Path.cwd()
RUNTIME = ROOT / "runtime"
EVIDENCE = ROOT / "evidence"
EVIDENCE.mkdir(exist_ok=True)
CHARTS = ROOT / "fixtures" / "chart files"
SAVED = ROOT / "saved-charts"
NAMES = ("a.mbtiles", "b.mbtiles")
MANIFEST = json.loads((RUNTIME / "manifest.json").read_text())
USER = ctypes.windll.user32
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
USER.GetForegroundWindow.restype = wintypes.HWND
USER.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
USER.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
USER.IsWindowVisible.argtypes = [wintypes.HWND]
USER.SetForegroundWindow.argtypes = [wintypes.HWND]
USER.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
USER.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
USER.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def windows(pid):
    found = []

    @ENUM
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        USER.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and USER.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(1024)
            USER.GetWindowTextW(hwnd, title, len(title))
            found.append((hwnd, title.value))
        return True

    USER.EnumWindows(collect, 0)
    return found


def main_window(pid):
    return next((hwnd for hwnd, title in windows(pid) if title.startswith("OpenCPN")), None)


def key(code):
    USER.keybd_event(code, 0, 0, 0)
    USER.keybd_event(code, 0, 2, 0)


def log_path(profile):
    return profile / "opencpn.log"


def read_log(profile):
    return log_path(profile).read_text(encoding="utf-8-sig", errors="replace") if log_path(profile).is_file() else ""


def counts(log, marker):
    result = Counter()
    for line in log.splitlines():
        _, match, path = line.partition(marker)
        if match and ntpath.normcase(ntpath.dirname(path)) == ntpath.normcase(str(CHARTS)):
            name = ntpath.basename(path).lower()
            if name in NAMES:
                result[name] += 1
    return {name: result[name] for name in NAMES}


def screenshot(file):
    image = ImageGrab.grab().convert("RGB")
    image.save(file)
    return image.getcolors(image.width * image.height) or []


def config(profile):
    charts = str(CHARTS).replace("\\", "\\\\")
    version = f"Version {MANIFEST['version']} Build {MANIFEST['build_date']}"
    (profile / "opencpn.conf").write_text(
        f"[Settings]\nNavMessageShown=1\nConfigVersionString={version}\nOpenGL=1\n"
        "[Canvas]\nCanvasConfig=0\n[Canvas/CanvasConfig1]\n"
        "canvasVPLatLon=51,-1\ncanvasVPScale=0.002\ncanvasQuilt=1\n"
        f"[ChartDirectories]\nChartDir1={charts}\nChartDir2={charts}\n")


def exercise(label, present, from_profile=None):
    evidence = EVIDENCE / label
    evidence.mkdir()
    profile = evidence / "profile"
    profile.mkdir()
    if from_profile is None:
        config(profile)
    else:
        for name in ("opencpn.conf", "chartlist.dat", "navobj.db"):
            shutil.copy2(from_profile / name, profile / name)
    db = profile / "chartlist.dat"
    input_db = hashlib.sha256(db.read_bytes()).hexdigest() if db.exists() else None
    for name in NAMES:
        (CHARTS / name).unlink(missing_ok=True)
        if name in present:
            shutil.copy2(SAVED / name, CHARTS / name)
    exe = RUNTIME / ("opencpn-before.exe" if label == "before" else "opencpn.exe")
    command = [str(exe), "-p", "-c", str(profile)]
    env = dict(os.environ, GALLIUM_DRIVER="llvmpipe", LIBGL_ALWAYS_SOFTWARE="1")
    app = subprocess.Popen(command, cwd=RUNTIME, env=env)
    result = dict(command=command, input_chart_database_sha256=input_db)
    try:
        # Allow chart database startup and acknowledge the test fixture's rebuild prompt.
        started = time.monotonic()
        last_prompt = 0
        while time.monotonic() - started < 40 and app.poll() is None:
            log = read_log(profile)
            if "OnInitTimer...Finalize Canvases" in log or (
                label == "before" and sum(counts(log, "Problem initializing Chart ").values()) > 4
            ):
                break
            if label == "seed" and time.monotonic() - last_prompt > 5:
                active = USER.GetForegroundWindow()
                if any(hwnd == active for hwnd, _ in windows(app.pid)):
                    key(13)
                    last_prompt = time.monotonic()
            time.sleep(1)
        result["windows"] = [title for _, title in windows(app.pid)]
        hwnd = main_window(app.pid)
        if hwnd:
            USER.ShowWindow(hwnd, 3)
            USER.SetForegroundWindow(hwnd)
        # Same six alternating pan/zoom inputs and time window in every comparison.
        for index in range(6):
            if app.poll() is not None:
                break
            if hwnd and USER.GetForegroundWindow() == hwnd:
                rect = wintypes.RECT()
                USER.GetWindowRect(hwnd, ctypes.byref(rect))
                USER.SetCursorPos((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
                key(39 if index % 2 == 0 else 37)
                USER.mouse_event(0x0800, 0, 0, 120 if index % 2 == 0 else -120, 0)
                result["pan_zoom_inputs"] = result.get("pan_zoom_inputs", 0) + 1
            time.sleep(3)
        result["fixture_pixels"] = sum(count for count, rgb in screenshot(evidence / "screen.png")
                                       if rgb == (100, 160, 210))
        if app.poll() is None and hwnd:
            USER.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        try:
            result["exit_code"] = app.wait(timeout=15)
            result["forced_shutdown"] = False
        except subprocess.TimeoutExpired:
            result["forced_shutdown"] = True
    finally:
        if app.poll() is None:
            app.kill()
            app.wait(timeout=10)
        log = read_log(profile)
        result["attempts"] = counts(log, "Initializing Chart ")
        result["failures"] = counts(log, "Problem initializing Chart ")
        result["warnings"] = len(list((profile / "notifications").glob("Warning_*")))
        result["renderer"] = next((line for line in log.splitlines() if "Renderer String:" in line), "")
        result["startup_finalized"] = "OnInitTimer...Finalize Canvases" in log
        result["rebuilt_database"] = "Finished chart database Update" in log
        if db.exists() and db.stat().st_size >= 12:
            ver, entries, dirs = struct.unpack("<4sii", db.read_bytes()[:12])
            result["chart_database"] = dict(version=ver.decode("ascii", "replace"), entries=entries, dirs=dirs)
        (evidence / "result.json").write_text(json.dumps(result, indent=2))
        print(label, json.dumps(result), flush=True)
        # Keep the logs, screenshots, and result without thousands of tiny warnings.
        shutil.rmtree(profile / "notifications", ignore_errors=True)
    return result, profile


for name, sha in MANIFEST["binary_sha256"].items():
    assert hashlib.sha256((RUNTIME / name).read_bytes()).hexdigest() == sha
SAVED.mkdir()
helper = ROOT / "core/test/missing_mbtiles.py"
subprocess.run([sys.executable, str(helper), "create", str(CHARTS)], check=True)
for name in NAMES:
    shutil.copy2(CHARTS / name, SAVED / name)

seed, seed_profile = exercise("seed", NAMES)
assert seed["chart_database"] == {"version": "V018", "entries": 4, "dirs": 2}, seed
assert seed["startup_finalized"] and seed["exit_code"] == 0 and seed["fixture_pixels"] > 1000, seed
assert seed["attempts"] == {"a.mbtiles": 1, "b.mbtiles": 1} and not any(seed["failures"].values()), seed
before, _ = exercise("before", (), seed_profile)
fixed, fixed_profile = exercise("fixed", (), seed_profile)
partial, _ = exercise("partial", ("a.mbtiles",), fixed_profile)
restored, _ = exercise("restored", NAMES, fixed_profile)
assert before["input_chart_database_sha256"] == fixed["input_chart_database_sha256"]
assert not before["rebuilt_database"] and not fixed["rebuilt_database"]
assert sum(before["failures"].values()) > 2 and before["warnings"] > 4, before
for run in (seed, before, fixed, partial, restored):
    assert "llvmpipe" in run["renderer"].lower(), run
for run, missing in ((fixed, NAMES), (partial, ("b.mbtiles",)), (restored, ())):
    assert run["attempts"] == {name: 1 for name in NAMES}, run
    assert run["failures"] == {name: int(name in missing) for name in NAMES}, run
    assert run["warnings"] == 2 * len(missing), run
    assert run["startup_finalized"] and run.get("exit_code") == 0 and not run["forced_shutdown"], run
    assert run["pan_zoom_inputs"] == 6, run
assert partial["fixture_pixels"] > 1000 and restored["fixture_pixels"] > 1000
(EVIDENCE / "pass.json").write_text(json.dumps({"baseline_reproduced": True, "fixed_and_restored": True}))
