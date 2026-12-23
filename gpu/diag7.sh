#!/usr/bin/env bash
cd ~/vt
echo "--- ядро NVIDIA (загруженный модуль):"
cat /proc/driver/nvidia/version 2>/dev/null
echo "--- modinfo версии:"
modinfo nvidia 2>/dev/null | grep -E "^version|^name" | head
echo "--- lsmod:"
lsmod | grep -E "^nvidia" | awk '{print $1}'
echo "--- userspace libs:"
ls /usr/lib/x86_64-linux-gnu/ | grep -E "libnvidia-ml|libGLX_nvidia" | head
echo "--- открытый модуль? (open variant):"
ls /lib/modules/$(uname -r)/updates/dkms/ 2>/dev/null | grep -i nvidia | head
cat /sys/module/nvidia/version 2>/dev/null | sed 's/^/sysfs nvidia.version=/'
echo "--- ЗАПУСК RIFE с --dryrun-like: реально ли GPU? сравни mid с naive-blend:"
ffmpeg -y -loglevel error -i t/f1.png -i t/f2.png -filter_complex blend=all_mode=average t/blend.png 2>/dev/null
python3 - <<'PY'
import numpy as np, os
from PIL import Image
def g(p): return np.asarray(Image.open(p).convert('L').resize((64,64)),float)
if os.path.exists('t/blend.png') and os.path.exists('t/mid.png'):
    m=g('t/mid.png'); bl=g('t/blend.png')
    print("mid vs naive-blend diff:", round(float(np.abs(m-bl).mean()),2),
          "(большое => RIFE реально считает на GPU, ~0 => это бленд/фейк)")
else:
    print("нет файлов для сравнения")
PY
