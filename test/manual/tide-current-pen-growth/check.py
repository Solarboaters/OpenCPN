"""Check actual redraw samples, not process exit status alone."""

import argparse, json, re
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("output", type=Path)
a = p.parse_args()
results = []
for label in ["before", "after"]:
    for mode in ["both", "currents", "tides"]:
        stem = a.output / (label + "-" + mode)
        assert (
            json.loads(stem.with_name(stem.name + "-result.json").read_text())["exit"]
            == 0
        )
        text = stem.with_suffix(".log").read_text(errors="replace")
        assert any(int(n) > 0 for n in re.findall(r"PEN_DATA (\d+)", text)), (
            "No station data loaded"
        )
        rows = [
            (kind, int(n), int(x), int(y))
            for kind, n, x, y in re.findall(r"PEN_PROBE (\w+) (\d+) (\d+) (\d+)", text)
        ]
        for kind in ["tides", "currents"] if mode == "both" else [mode]:
            series = [r for r in rows if r[0] == kind and 11 <= r[1] <= 100]
            assert len(series) == 90, (
                label,
                mode,
                kind,
                "insufficient redraws",
                len(series),
            )
            delta = sorted({y - x for _, _, x, y in series})
            if label == "after":
                assert delta == [0], (mode, kind, "cache still grows", delta)
            else:
                assert min(delta) > 0, (mode, kind, "baseline not reproduced", delta)
            results.append(
                dict(
                    version=label,
                    mode=mode,
                    function=kind,
                    samples=len(series),
                    growth_per_draw=delta,
                )
            )
(a.output / "checked-results.json").write_text(json.dumps(results, indent=2) + "\n")
print("PASS: baseline growth and stable corrected caches in all three display modes")
