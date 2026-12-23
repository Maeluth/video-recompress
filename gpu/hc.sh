#!/usr/bin/env bash
~/vt/venv/bin/pip install --quiet numpy pillow 2>&1 | tail -1
cd ~/vt
cat > /tmp/hc.py <<'PY'
from videotools.motion import HAS_NUMPY
import numpy
print("HAS_NUMPY:", HAS_NUMPY, "numpy:", numpy.__version__)
if not HAS_NUMPY:
    import sys; sys.exit(0)
from videotools.motion import analyze_video
res = analyze_video("samples/bbb.mp4")
import statistics
diffs = [r["diff_avg"] for r in res]
cls = {}
for r in res: cls[r["class"]] = cls.get(r["class"], 0) + 1
print("bbb пар:", len(res), "классы:", cls)
print("diff: med", round(statistics.median(diffs),2), "max", round(max(diffs),1))
res2 = analyze_video("samples/degraded.mp4")
d2 = [r["diff_avg"] for r in res2]
c2 = {}
for r in res2: c2[r["class"]] = c2.get(r["class"], 0) + 1
print("degraded пар:", len(res2), "классы:", c2, "diff med", round(statistics.median(d2),2))
PY
~/vt/venv/bin/python /tmp/hc.py
