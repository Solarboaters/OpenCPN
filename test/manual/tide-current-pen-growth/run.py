from pathlib import Path
import os, sys, subprocess, shutil, time, json, tempfile, argparse

parser = argparse.ArgumentParser(
    description="Run one isolated Linux chart redraw comparison"
)
parser.add_argument("label", choices=["before", "after"])
parser.add_argument("mode", choices=["tides", "currents", "both"])
for name in ["workspace", "source", "output"]:
    parser.add_argument("--" + name, required=True, type=Path)
parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
a = parser.parse_args()
root = a.workspace.resolve()
src = a.source.resolve()
task = a.output.resolve()
label = a.label
mode = a.mode
tag = label + "-" + mode
for path in [src, task]:
    if not path.is_relative_to(root):
        parser.error("Source and output must be within the workspace")

if "--inside" not in sys.argv:
    temp = Path(tempfile.mkdtemp(prefix="temp-" + tag + "-", dir=task))
    cmd = [
        "bwrap",
        "--die-with-parent",
        "--unshare-pid",
        "--unshare-net",
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        str(Path.home()),
        "--bind",
        str(root),
        str(root),
        "--bind",
        str(temp),
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--chdir",
        str(root),
        "python3",
        str(Path(__file__).resolve()),
        *sys.argv[1:],
        "--inside",
    ]
    r = subprocess.run(cmd)
    sys.exit(r.returncode)
stage = Path("/tmp/ocpn")
stage.mkdir(exist_ok=True)
shutil.copy2(task / ("opencpn-" + label), stage / "opencpn")
for s in (src / "data").iterdir():
    if not (stage / s.name).exists():
        (stage / s.name).symlink_to(s, target_is_directory=s.is_dir())
ui = stage / "uidata"
ui.mkdir(exist_ok=True)
for d in ["resources/bitmaps", "data/svg"]:
    for s in (src / d).iterdir():
        if not (ui / s.name).exists():
            (ui / s.name).symlink_to(s, target_is_directory=s.is_dir())
conf = """[Settings]
NavMessageShown=1
ConfigVersionString=Version 5.15.0 Build 2026-12-04
OpenGL=0
ChartObjectScaleFactor=5
[Canvas]
CanvasConfig=0
[Canvas/CanvasConfig1]
canvasVPLatLon="37.8, -122.45"
canvasVPScale=0.02
canvasShowTides=%d
canvasShowCurrents=%d
""" % (mode != "currents", mode != "tides")
(stage / "opencpn.conf").write_text(conf)
(task / (tag + "-initial.conf")).write_text(conf)
env = os.environ.copy()
env["DISPLAY"] = ":171"
env["GDK_SCALE"] = "2"
env["PEN_MODE"] = "tides" if mode == "tides" else "currents"
Path("/tmp/.X11-unix").mkdir(exist_ok=True)
with (task / (tag + "-xvfb.log")).open("w") as xlog:
    x = subprocess.Popen(
        [
            "Xvfb",
            ":171",
            "-screen",
            "0",
            "1280x900x24",
            "-nolisten",
            "tcp",
            "-extension",
            "GLX",
        ],
        stdout=xlog,
        stderr=subprocess.STDOUT,
    )
    try:
        for i in range(100):
            if Path("/tmp/.X11-unix/X171").exists():
                break
            time.sleep(0.05)
        with (task / (tag + ".log")).open("w") as log:
            try:
                r = subprocess.run(
                    [str(stage / "opencpn"), "-p", "-G", "-c", str(stage)],
                    env=env,
                    cwd=stage,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=40,
                )
                code = r.returncode
            except subprocess.TimeoutExpired:
                code = 124
    finally:
        x.terminate()
        x.wait()
if (stage / "opencpn.log").exists():
    shutil.copy2(stage / "opencpn.log", task / (tag + "-app.log"))
(task / (tag + "-result.json")).write_text(json.dumps({"exit": code}))
print(tag, "exit", code)
print(
    "\n".join(
        l
        for l in (task / (tag + ".log")).read_text(errors="replace").splitlines()
        if "PEN_PROBE" in l
    )[-1000:]
)
(stage / "opencpn").unlink()
if code:
    sys.exit(1)
