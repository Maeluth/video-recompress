#!/usr/bin/env bash
cd ~/vt
echo "--- loader version:"
dpkg -l | grep -E "libvulkan1|vulkan" | awk '{print $2,$3}'
echo "--- rife --gpu-info (что видит ncnn):"
./ai_engines/rife/rife-ncnn-vulkan --gpu-info 2>&1 | head -8
echo "--- ESRGAN с VK_DRIVER_FILES:"
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
rm -f t/e_out.png
./ai_engines/esrgan/realesrgan-ncnn-vulkan -i t/f1.png -o t/e_out.png -n realesrgan-x4plus -m ai_engines/esrgan/models 2>&1 | tail -2
[ -f t/e_out.png ] && echo "ESR OK size=$(stat -c%s t/e_out.png)" || echo "ESR fail"
echo "--- ESRGAN с --dry-run / версия:"
./ai_engines/esrgan/realesrgan-ncnn-vulkan --version 2>&1 | head -2
echo "--- альтернативный ICD путь (x86_64):"
ls /usr/share/vulkan/icd.d/
echo "--- есть ли Vulkan от nouveau/lava:"
ls /usr/share/vulkan/icd.d/ /usr/share/vulkan/explicit_layer.d/ 2>/dev/null
