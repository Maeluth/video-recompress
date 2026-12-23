#!/usr/bin/env bash
cd ~/vt
echo "--- missing deps of libGLX_nvidia:"
ldd /usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0 2>&1 | grep -i "not found" || echo "нет отсутствующих зависимостей"
echo "--- glvkspirv / eglcore present:"
ls /usr/lib/x86_64-linux-gnu/ | grep -E "glvkspirv|nvidia-eglcore|nvidia-glsi" | head
echo "--- чистый запуск RIFE (удаляю выход, 3 повтора):"
for i in 1 2 3; do
  rm -f t/mid.png
  timeout 60 ./ai_engines/rife/rife-ncnn-vulkan -0 t/f1.png -1 t/f2.png -o t/mid.png -m ai_engines/rife/models/rife-v4.6 -s 0.5 2>&1 | tail -1
  python3 - <<'PY'
import os,numpy as np
from PIL import Image
if os.path.exists('t/mid.png'):
    a=np.asarray(Image.open('t/f1.png').convert('L').resize((64,64)),float)
    b=np.asarray(Image.open('t/f2.png').convert('L').resize((64,64)),float)
    m=np.asarray(Image.open('t/mid.png').convert('L').resize((64,64)),float)
    print("mid.png создан. mid-f1=%.1f mid-f2=%.1f"%(abs(m-a).mean(),abs(m-b).mean()))
else:
    print("mid.png НЕ создан в этом прогоне")
PY
done
echo "--- ESRGAN чистый тест:"
cp t/f1.png t/e_in.png
rm -f t/e_out.png
timeout 60 ./ai_engines/esrgan/realesrgan-ncnn-vulkan -i t/e_in.png -o t/e_out.png -n realesrgan-x4plus -m ai_engines/esrgan/models 2>&1 | tail -2
python3 -c "import os;print('esr out:', os.path.exists('t/e_out.png') and os.path.getsize('t/e_out.png'))"
echo "=== report tail:"
tail -c 400 ~/vt/out_doc_x2_report.txt
