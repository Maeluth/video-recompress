#!/usr/bin/env bash
echo "--- report:"
grep -E "RIFE-кадров|Стадии|Выход" ~/vt/out_doc_x2_report.txt
echo "--- driver:"
nvidia-smi --query-gpu=driver_version --format=csv,noheader
echo "--- vulkan ICD files:"
ls /usr/share/vulkan/icd.d/ 2>/dev/null; ls /etc/vulkan/icd.d/ 2>/dev/null || echo "нет /etc/vulkan/icd.d"
echo "--- libGLX_nvidia / glvnd:"
find /usr/lib -name "libGLX_nvidia*" 2>/dev/null | head -2
dpkg -l | grep -E "libnvidia-gl|nvidia-driver" | awk '{print $2, $3}'
echo "--- rife прямой тест:"
cd ~/vt && mkdir -p t && ffmpeg -y -loglevel error -i inputs/doc_2026-12-23_06-09-00.mp4 -vf "select='eq(n\,1)+eq(n\,2)'" -vsync 0 t/f%d.png 2>/dev/null
ls t/
./ai_engines/rife/rife-ncnn-vulkan -0 t/f1.png -1 t/f2.png -o t/mid.png -m ai_engines/rife/models/rife-v4.6 -s 0.5 2>&1 | head -3
ls -la t/mid.png 2>/dev/null || echo "RIFE ПАДЕНИЕ"
