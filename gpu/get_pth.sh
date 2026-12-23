#!/usr/bin/env bash
cd ~/vt/models
rm -f realesr-animevideov3.pth
curl -sL --retry 6 --retry-delay 2 -w "http %{http_code} size %{size_download}\n" \
  -o realesr-animevideov3.pth \
  "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/realesr-animevideov3.pth"
ls -la realesr-animevideov3.pth
~/vt/venv/bin/python - <<'PY'
import torch
sd = torch.load('/root/vt/models/realesr-animevideov3.pth', map_location='cpu', weights_only=False)
if isinstance(sd, dict) and 'params' in sd: sd = sd['params']
if isinstance(sd, dict) and 'params_ema' in sd: sd = sd['params_ema']
ks = list(sd.keys())
print("state dict:", type(sd).__name__, len(ks), "keys; sample:", ks[:3])
PY
