# Linux drawing-path validation for OpenCPN #5612

This optional manual probe supports the existing PR; it is not a competing fix or a proposed mandatory CI job.

## Result, 10 December 2026

With shipped San Francisco Bay tide/current data, software rendering, GTK scale 2 and chart-object scale 5, the actual `ChartCanvas` routines produced:

| Display | Original: added cached pens per redraw | PR: added cached pens per redraw |
| --- | ---: | ---: |
| Tides | 3 | 0 |
| Currents | 2 | 0 |
| Both | 5 | 0 |

Each run collected at least 100 redraws, checking draws 11–100 after startup. With both enabled, the original cache reached 505 entries at draw 100; the corrected cache stayed at 6. The separate display runs independently reproduce both sources of growth.

The source under comparison is the entire `gui/src/chcanv.cpp` at parent `053c5984eb29a157a0425715cc862406b071280f` versus PR head `f3ee5c7d77f4984316857c97d73d1d56ebbbfca8`. This translation unit was recompiled and linked into the same full Linux application for both runs. Other application objects came from our existing build at `ab7bfb8977b83a9753d2773d907bd7561a98bc23`; its original `chcanv.cpp` is byte-identical to this PR's parent, checked by the build script. Thus this is a controlled drawing-path comparison, not an independent full build of every file at the PR head.

Instrumentation only reads the real wxWidgets pen-list size around each complete routine and schedules redraws. Drawing bodies, station data and the pen list are not replaced or simulated. A temporary mount/network namespace, portable profile and Xvfb avoid the installed application profile and GPU. The probe deliberately exits after collecting samples, so it does not validate clean shutdown. No pixel-equivalence, measured CPU-speedup, overnight endurance, OpenGL, Windows, macOS or vessel-hardware claim.

## Reproduce

Requires Linux, Python 3, bubblewrap with user namespaces, Xvfb, a working C++ compiler and wxGTK 3.2, plus an already-completed **Unix Makefiles** OpenCPN build. Ninja/MSVC build directories are not supported by this helper. The existing source must have the same `chcanv.cpp` as the PR or its parent, and contain the two git revisions. Keep source, build dependencies and output below one workspace directory, separate from your real navigation profile. Custom dependency include/link paths may be supplied through `CPATH`, `LIBRARY_PATH` and `LD_LIBRARY_PATH` as for the original build.

```sh
python3 build.py --source /path/workspace/OpenCPN --build /path/workspace/build --output /path/workspace/pen-probe

for version in before after; do
  for mode in tides currents both; do
    python3 run.py "$version" "$mode" --workspace /path/workspace --source /path/workspace/OpenCPN --output /path/workspace/pen-probe
  done
done
python3 check.py /path/workspace/pen-probe
```

The build writes two instrumented translation units, object files and application executables to the output folder, leaving the checkout and original build objects untouched. Each run uses a fresh disposable profile, real bundled harmonic data, a view at 37.8/-122.45 and scale 0.02. Log entries include the loaded station count and pen counts before/after each function. `check.py` requires actual baseline growth and zero corrected growth; a successful process exit with no rendered samples is a failure.

The scripts retain logs, generated source and small test profiles for inspection. Generated executables and objects can be removed after preserving the evidence.
