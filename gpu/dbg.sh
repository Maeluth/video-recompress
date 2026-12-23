#!/usr/bin/env bash
cd ~/vt
cat > /tmp/dbg.py <<'PY'
import numpy as np, os
from PIL import Image
def rd(p, w=128):
    im = Image.open(p).convert('L')
    im = im.resize((w, int(im.height*w/im.width)))
    return np.asarray(im, np.float32)
os.system("ffmpeg -hide_banner -loglevel error -y -i samples/bbb.mp4 -fps_mode passthrough -frames:v 40 /tmp/bbb_%03d.png")
f = sorted(__import__('glob').glob('/tmp/bbb_*.png'))
print("кадров извлечено:", len(f))
if len(f) >= 30:
    a = rd(f[0]); 
    for i in range(1, min(30, len(f))):
        b = rd(f[i])
        print(i, round(float(np.abs(b-a).mean()),2), end='  ')
        if i%5==0: print()
    print()
print("--- ffprobe:")
print(os.popen("ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,codec_name,pix_fmt,nb_frames -of default=nw=1 samples/bbb.mp4").read())
PY
~/vt/venv/bin/python /tmp/dbg.py
