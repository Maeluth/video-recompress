import os, sys, time

sys.path.insert(0, os.path.expanduser("~/vt"))
os.chdir(os.path.expanduser("~/vt"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from videotools.neural import neural_restore

src = os.path.expanduser("~/vt/inputs/doc_2026-12-23_06-09-00.mp4")
out = os.path.expanduser("~/vt/out_doc_x2.mp4")
t0 = time.time()
last = [t0]

def log(m):
    now = time.time()
    print(f"[{now - t0:7.1f}s] LOG {m.splitlines()[0][:110]}", flush=True)

def prog(p, m=""):
    now = time.time()
    print(f"[{now - t0:7.1f}s] {p:5.1f}% {m[:90]}", flush=True)

res, rep = neural_restore(src, output_path=out,
                          target_fps=60,
                          enhance=True, pre_denoise=True,
                          esrgan_model="realesrgan-x4plus", esrgan_scale=2,
                          detail_keep=55,
                          budget="balanced", polish=True,
                          easing=True, ease_span=3, ease_strength=0.8,
                          hold_compact=True, hold_min=1,
                          line_clean=True,
                          on_log=log, progress_callback=prog)
dt = time.time() - t0
if res:
    print(f"DONE {dt:.0f}s, {os.path.getsize(res)/1048576:.2f} MB -> {res}")
    open(os.path.expanduser("~/vt/out_doc_x2_report.txt"), "w").write(rep)
else:
    print("FAILED", dt)
