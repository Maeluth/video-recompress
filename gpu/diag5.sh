#!/usr/bin/env bash
cd ~/vt
echo "--- экспортирует ли libGLX_nvidia vk_icdGetInstanceProcAddr:"
nm -D /usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0 2>/dev/null | grep -c vk_icdGetInstanceProcAddr || \
  objdump -T /usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0 2>/dev/null | grep -c vk_icdGetInstanceProcAddr
echo "--- тест ESRGAN с __GLX_VENDOR_LIBRARY_NAME=nvidia:"
export __GLX_VENDOR_LIBRARY_NAME=nvidia
export NVIDIA_VISIBLE_DEVICES=0
rm -f t/e_out.png
./ai_engines/esrgan/realesrgan-ncnn-vulkan -i t/f1.png -o t/e_out.png -n realesrgan-x4plus -m ai_engines/esrgan/models -g 0 2>&1 | tail -2
[ -f t/e_out.png ] && echo "ESR OK size=$(stat -c%s t/e_out.png)" || echo "ESR всё ещё fail"
echo "--- время RIFE на 800px (10 пар) для бенчмарка:"
mkdir -p t/b && cp t/f1.png t/b/a.png && cp t/f2.png t/b/b.png
S=$(date +%s.%N)
for i in $(seq 1 10); do ./ai_engines/rife/rife-ncnn-vulkan -0 t/b/a.png -1 t/b/b.png -o t/b/m$i.png -m ai_engines/rife/models/rife-v4.6 -s 0.5 2>/dev/null; done
E=$(date +%s.%N)
python3 -c "print('10 пар RIFE за %.2fс => %.2fс/кадр (RIFE 800px GPU)'%($E-$S,($E-$S)/10))"
ls t/b/m*.png | wc -l
