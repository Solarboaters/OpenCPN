from pathlib import Path
import subprocess, shlex, re, json, os, argparse

parser = argparse.ArgumentParser(
    description="Build instrumented real OpenCPN applications for a pen-cache comparison"
)
for name in ["source", "build", "output"]:
    parser.add_argument("--" + name, required=True, type=Path)
parser.add_argument("--fixed", default="f3ee5c7d77f4984316857c97d73d1d56ebbbfca8")
a = parser.parse_args()
src = a.source.resolve()
build = a.build.resolve()
task = a.output.resolve()
task.mkdir(parents=True, exist_ok=True)
head = a.fixed


def show(ref):
    return subprocess.check_output(
        ["git", "-C", str(src), "show", ref + ":gui/src/chcanv.cpp"], text=True
    )


assert (src / "gui/src/chcanv.cpp").read_text() in [show(head + "^"), show(head)], (
    "build source must match the PR or its parent"
)
probe = """
#include <cstdio>
#include <cstdlib>
namespace {
struct PenListAccess : wxPenList {
 static size_t Count(wxPenList &value) { auto member = &PenListAccess::list; return (value.*member).GetCount(); }
};
class PenRefresh : public wxTimer {
 ChartCanvas *canvas;
 public: explicit PenRefresh(ChartCanvas *c):canvas(c) {StartOnce(100);}
 void Notify() override {canvas->Refresh(false);delete this;}
};
class PenCountProbe {
 ChartCanvas *canvas; const char *kind; size_t before;
 public:
 PenCountProbe(ChartCanvas *c, const char *k):canvas(c),kind(k),before(PenListAccess::Count(*wxThePenList)) {}
 ~PenCountProbe() {
  static int tides=0,currents=0;
  int count = kind[0]=='t' ? ++tides : ++currents;
  std::printf("PEN_PROBE %s %d %zu %zu\\n",kind,count,before,PenListAccess::Count(*wxThePenList));
  std::printf("PEN_DATA %d\\n",ptcmgr ? ptcmgr->Get_max_IDX() : -1);
  std::fflush(stdout);
  const char *mode=std::getenv("PEN_MODE");
  if (mode && (mode[0]=='t' ? kind[0]=='t' : kind[0]=='c')) {
   if(count>=100) { wxTheApp->CallAfter([](){std::fflush(stdout);std::exit(0);}); }
   else new PenRefresh(canvas);
  }
 }
};
}
"""
flags = (build / "CMakeFiles/opencpn.dir/flags.make").read_text()
args = []
for key in ["CXX_DEFINES", "CXX_INCLUDES", "CXX_FLAGS"]:
    args += shlex.split(re.search(r"^" + key + r" = (.*)$", flags, re.M)[1])
env = os.environ.copy()
commands = {}
for label, ref in [("before", head + "^"), ("after", head)]:
    s = show(ref)
    (task / (label + "-original.cpp")).write_text(s)
    marker = "void ChartCanvas::DrawAllTidesInBBox(ocpnDC &dc, LLBBox &BBox) {"
    s = s.replace(
        marker, probe + "\n" + marker + '\n  PenCountProbe pen_probe(this, "tides");', 1
    )
    marker = "void ChartCanvas::DrawAllCurrentsInBBox(ocpnDC &dc, LLBBox &BBox) {"
    s = s.replace(marker, marker + '\n  PenCountProbe pen_probe(this, "currents");', 1)
    p = task / (label + ".cpp")
    p.write_text(s)
    obj = task / (label + ".o")
    compile = ["/usr/bin/c++", *args, "-c", str(p), "-o", str(obj)]
    link = shlex.split((build / "CMakeFiles/opencpn.dir/link.txt").read_text())
    link[link.index("CMakeFiles/opencpn.dir/gui/src/chcanv.cpp.o")] = str(obj)
    link[link.index("-o") + 1] = str(task / ("opencpn-" + label))
    commands[label] = {"compile": compile, "link": link}
    with (task / (label + "-build.log")).open("w") as log:
        subprocess.run(
            compile,
            cwd=build,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
        subprocess.run(
            link, cwd=build, env=env, stdout=log, stderr=subprocess.STDOUT, check=True
        )
    print(label, "build passed", flush=True)
(task / "build-commands.json").write_text(json.dumps(commands, indent=2))
