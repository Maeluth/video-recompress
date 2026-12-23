#!/usr/bin/env bash
set -e
echo "=== ставим CUDA PyTorch (реальный апскейл, мимо vulkan) ==="
python3 -m pip install --quiet --upgrade pip 2>&1 | tail -1 || true
# лёгкий CUDA-колесо только torch+c torchvision (без basicsr — свой SRVGG)
python3 -m pip install --quiet \
  torch==2.5.1 --index-url https://download.pytorch.org/whl/cu124 2>&1 | tail -3
echo "=== проверка CUDA ==="
python3 - <<'PY'
import torch
print("torch", torch.__version__, "cuda avail:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("device:", torch.cuda.get_device_name(0))
PY
echo "=== качаем аниме-модель (SRVGG compact) ==="
cd ~/vt
mkdir -p models
wget -c -q --tries=5 -O models/realesr-animevideov3.pth \
  "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/realesr-animevideov3.pth" || echo "pth fail"
ls -la models/
