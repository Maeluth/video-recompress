#!/usr/bin/env python3
"""A/B на сервере: Contact в двух контрактах.
restore   = easing/холды + аниме-апскейл x2 (как старый RESTORED, но быстрее)
remaster  = + анти-дрожание TTA + модель говорит смелее (решение советника)
Плюс смета времени по факту — для экономики будущих прогонов."""
import os, sys, time, json
sys.path.insert(0, os.path.expanduser("~/vt")); os.chdir(os.path.expanduser("~/vt"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SRC = os.path.expanduser("~/vt/inputs/Contact (1).gif.mp4")
if not os.path.exists(SRC):
    print("нет входа ~/vt/inputs/Contact (1).gif.mp4"); sys.exit(1)

from videotools.advisor import prescribe
from videotools.ops import op_interpolate, op_upscale, op_line_clean

r = prescribe(SRC)
st = r["settings"]
print("=== диагноз советника ===")
for x in r["reasons"]:
    print(" •", x)

def run(name, tta, upscale):
    dst = os.path.expanduser(f"~/vt/out_{name}.mp4")
    t0 = time.time()
    _, rep = op_interpolate(SRC, dst, target_fps=48, easing=True,
                            ease_span=3, ease_strength=0.75,
                            hold_compact=True, hold_min=3,
                            pre_denoise=True, antiflicker=tta,
                            on_log=lambda m: print("   ", str(m)[:100]))
    dt = time.time() - t0
    print(f"[{name}] interpolate: {rep} за {dt:.0f}с")
    if upscale:
        t0 = time.time()
        model = "RealESRGAN_x4plus_anime_6B.pth" if os.path.exists(
            os.path.expanduser("~/vt/models/RealESRGAN_x4plus_anime_6B.pth")) else None
        # ncnn-путь для consistency с домом; torch-апскейлер — по флагу env
        if os.environ.get("USE_TORCH") and model:
            ret = os.system(f"~/vt/venv/bin/python ~/vt/gpu/gpu_upscale.py "
                            f"{dst} {dst} 48 2")
        else:
            _, rep2 = op_upscale(dst, dst + ".up.mp4", scale=2,
                                 model=model or "realesrgan-x4plus",
                                 detail_keep=st.get("detail_keep", 45),
                                 on_log=lambda m: print("   ", str(m)[:100]))
            os.replace(dst + ".up.mp4", dst)
            print(f"[{name}] upscale: {rep2} за {time.time()-t0:.0f}с")
    print(f"[{name}] ГОТОВО -> {dst}")
    return dst

run("restore", tta=False, upscale=True)
run("remaster", tta=bool(st.get("antiflicker")), upscale=True)

for f in ("out_restore.mp4", "out_remaster.mp4"):
    p = os.path.expanduser("~/vt/" + f)
    if os.path.exists(p):
        print(f"{f}: {os.path.getsize(p)/1048576:.2f} МБ")
