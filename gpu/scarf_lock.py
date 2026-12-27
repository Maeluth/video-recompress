#!/usr/bin/env python3
"""scarf_lock: в области «тёплого» цвета (шарф) подмешиваем оригинал
(апсейзнутый ланцовсом), стабилизируя оттенок; остальной кадр — как есть."""
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, "/root/vt")
from videotools.ffmpeg import find_ffmpeg

ff = find_ffmpeg()
RESTORED = "/root/vt/contact_s60tta.mp4"
PREUP = "/root/vt/w60b/s60tta_i.mp4"      # 60fps, 320px, до апскейла
W = "/root/vt/slock"
KEEP = 0.85                                 # доля оригинала в маске

shutil.rmtree(W, ignore_errors=True)
for d in ("r", "o", "m"):
    os.makedirs(W + "/" + d)
subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", RESTORED,
                "-fps_mode", "passthrough", W + "/r/r%04d.png"], check=True)
subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", PREUP,
                "-fps_mode", "passthrough", W + "/o/o%04d.png"], check=True)

names = sorted(f for f in os.listdir(W + "/r"))
print("кадров:", len(names))
for i, fn in enumerate(names):
    r = np.asarray(Image.open(W + "/r/" + fn).convert("RGB"), np.float32)
    h, w = r.shape[:2]
    ob = W + "/o/" + ("o" + fn[1:])
    o = np.asarray(Image.open(ob).convert("RGB").resize((w, h), Image.LANCZOS),
                   np.float32)
    R, G, B = r[..., 0], r[..., 1], r[..., 2]
    warm = (R > 100) & (R - G > 40) & (G - B > 10)
    mask = Image.fromarray((warm * 255).astype(np.uint8))
    mask = mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(4))
    m = np.asarray(mask, np.float32)[..., None] / 255.0 * KEEP
    out = (o * m + r * (1 - m)).astype(np.uint8)
    Image.fromarray(out).save(W + "/m/m%04d.png" % (i + 1))

subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", "60", "-start_number", "1",
                "-i", W + "/m/m%04d.png",
                "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                "-pix_fmt", "yuv420p", "/root/vt/contact_lock.mp4"], check=True)
print("LOCK DONE")
