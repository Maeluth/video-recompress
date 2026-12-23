#!/usr/bin/env python3
"""Проверка советника на 4 кейсах с заранее известными ожидаемыми решениями."""
import os, sys, json
sys.path.insert(0, os.path.expanduser("~/vt")); os.chdir(os.path.expanduser("~/vt"))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
from videotools.advisor import prescribe

CASES = [
    ("doc (padded anime cycle)", "~/vt/inputs/doc_2026-12-23_06-09-00.mp4",
     "fps60, hold_min=1, без ESRGAN, line_clean"),
    ("Contact (VFR AI-gif 320)", "~/vt/inputs/Contact (1).gif.mp4",
     "48fps dt-план, ESRGAN x2 (мелкий флэт!)? — flat>0.68 + мелкий => anime_6B x2"),
    ("BBB 1080 (чистый источник)", "~/vt/samples/bbb.mp4",
     "НЕ ТРОГАЙ"),
    ("BBB-degraded (мыло+dups+шум 240p)", "~/vt/samples/degraded.mp4",
     "интерполяция + ESRGAN + denoise"),
]

for name, path, expect in CASES:
    p = os.path.expanduser(path)
    if not os.path.exists(p):
        print(f"### {name}: НЕТ ФАЙЛА"); continue
    r = prescribe(p)
    print("=" * 72)
    print(f"### {name}   (ожидали: {expect})")
    print(f"--- settings: {json.dumps(r['settings'], ensure_ascii=False)}")
    print(f"--- signals:  flat={r['signals'].get('flat')} sharp={r['signals'].get('sharp')} "
          f"padded={r['signals'].get('padded')} vfr={r['signals'].get('vfr')} "
          f"static={r['signals'].get('static_share'):.2f} anim_fps={r['signals'].get('anim_fps'):.1f}")
    for i, reason in enumerate(r["reasons"], 1):
        print(f"  {i}. {reason}")
