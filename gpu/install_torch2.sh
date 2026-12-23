#!/usr/bin/env bash
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq python3-pip python3-venv >/dev/null 2>&1 || apt-get install -y python3-pip python3-venv 2>&1 | tail -1
python3 -m venv ~/vt/venv
~/vt/venv/bin/pip install --quiet --upgrade pip 2>&1 | tail -1 || true
echo "=== torch cu124 (большое колесо, качается) ==="
~/vt/venv/bin/pip install --quiet torch --index-url https://download.pytorch.org/whl/cu124 2>&1 | tail -2
~/vt/venv/bin/pip install --quiet pillow numpy 2>&1 | tail -1 || true
echo "=== проверка ==="
~/vt/venv/bin/python - <<'PY'
import torch
print("torch", torch.__version__, "cuda:", torch.cuda.is_available())
if torch.cuda.is_available(): print("dev:", torch.cuda.get_device_name(0))
PY
cd ~/vt
[ -s models/realesr-animevideov3.pth ] || wget -c -q --tries=5 -O models/realesr-animevideov3.pth "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/realesr-animevideov3.pth"
ls -la models/
echo TORCH_READY
