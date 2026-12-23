import os, sys, time
sys.path.insert(0, os.path.expanduser("~/vt")); os.chdir(os.path.expanduser("~/vt"))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
from videotools.neural import neural_restore

# Contact: локально это было ~28 мин (48fps, ESRGAN x2). Здесь движение на GPU,
# апскейл — line_clean (ESRGAN-бинарь на этом драйвере лежит).
src = os.path.expanduser("~/vt/inputs/Contact (1).gif.mp4")
out = os.path.expanduser("~/vt/out_contact_gpu.mp4")
t0 = time.time()
def prog(p, m=""): print(f"[{time.time()-t0:6.1f}s] {p:5.1f}% {m[:80]}", flush=True)
def log(m): print(f"[{time.time()-t0:6.1f}s] LOG {m.splitlines()[0][:100]}", flush=True)
res, rep = neural_restore(src, output_path=out, target_fps=48,
                          enhance=False, pre_denoise=True,
                          budget="balanced", polish=True,
                          easing=True, ease_span=3, ease_strength=0.75,
                          hold_compact=True, line_clean=True,
                          on_log=log, progress_callback=prog)
dt = time.time()-t0
if res:
    open(os.path.expanduser("~/vt/out_contact_gpu_report.txt"),"w").write(rep)
    print(f"CONTACT DONE {dt:.0f}s, {os.path.getsize(res)/1048576:.2f} MB")
else:
    print("FAILED", dt)
