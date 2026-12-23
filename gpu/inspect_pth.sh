#!/usr/bin/env bash
set -e
cd ~/vt/models
[ -s RealESRGAN_x4plus_anime_6B.pth ] || curl -sL --retry 5 -O "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth"
ls -la *.pth
~/vt/venv/bin/python - <<'PY'
import torch
sd = torch.load('/root/vt/models/RealESRGAN_x4plus_anime_6B.pth', map_location='cpu', weights_only=False)
if isinstance(sd, dict) and 'params' in sd: sd = sd['params']
if isinstance(sd, dict) and 'params_ema' in sd: sd = sd['params_ema']
ks = list(sd.keys())
print(len(ks), "ключей; первые:", ks[:4])
import re
blocks = sorted({int(m.group(1)) for k in ks for m in [re.match(r'body\.(\d+)\.', k)] if m})
print("RRDB блоков:", len(blocks))
print("top-level:", sorted({k.split('.')[0] for k in ks}))
PY
