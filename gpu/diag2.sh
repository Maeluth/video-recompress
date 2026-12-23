#!/usr/bin/env bash
cd ~/vt
echo "--- nvidia_icd.json:"
cat /usr/share/vulkan/icd.d/nvidia_icd.json
echo "--- vk loader debug (rife):"
VK_LOADER_DEBUG=error ./ai_engines/rife/rife-ncnn-vulkan -0 t/f1.png -1 t/f2.png -o t/mid2.png -m ai_engines/rife/models/rife-v4.6 -s 0.5 2>&1 | grep -iv "could not find manifest\|WAYLAND\|wayland" | head -12
echo "--- отличается ли mid от f1/f2 (средний abs diff):"
python3 - <<'PY'
import numpy as np, glob
from PIL import Image
try:
    a=np.asarray(Image.open('t/f1.png').convert('L').resize((64,64)),float)
    b=np.asarray(Image.open('t/f2.png').convert('L').resize((64,64)),float)
    m=np.asarray(Image.open('t/mid.png').convert('L').resize((64,64)),float)
    print("mid vs f1:", round(float(np.abs(m-a).mean()),2), " mid vs f2:", round(float(np.abs(m-b).mean()),2))
except Exception as e:
    print("ERR", e)
PY
echo "--- есть ли GPU render node:"
ls -l /dev/dri/ 2>/dev/null || echo "нет /dev/dri"
echo "--- glvnd egl vendor:"
ls /usr/share/glvnd/egl_vendor.d/ 2>/dev/null || echo "нет glvnd egl_vendor.d"
