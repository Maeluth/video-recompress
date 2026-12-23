#!/usr/bin/env bash
set -e
python3 --version
echo "=== PyPI default (manylinux wheels содержат CUDA12) ==="
~/vt/venv/bin/pip install --quiet --no-input torch --only-binary :all: 2>&1 | tail -3 || {
  echo "fallback: конкретная версия"; ~/vt/venv/bin/pip install --quiet torch==2.9.1 2>&1 | tail -3; }
~/vt/venv/bin/python - <<'PY'
import torch
print("torch", torch.__version__, "cuda:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("dev:", torch.cuda.get_device_name(0), "capability:", torch.cuda.get_device_capability(0))
    x = torch.rand(2048,2048, device='cuda')
    import time; t=time.time(); [torch.matmul(x,x) for _ in range(5)]; torch.cuda.synchronize()
    print("matmul test ok, %.3fs" % (time.time()-t))
PY
echo DONE
