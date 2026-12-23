#!/usr/bin/env bash
set -e
cd ~/vt
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq vulkan-tools >/dev/null 2>&1 || true
echo "--- vulkaninfo (системный тест Vulkan):"
vulkaninfo --summary 2>&1 | grep -E "deviceName|driverID|apiVersion|VkPhysicalDevice|ERROR" | head -6 || echo "vulkaninfo пусто/ошибка"
echo "--- понижу api_version в ICD json до 1.3.270:"
cp /usr/share/vulkan/icd.d/nvidia_icd.json /root/nvidia_icd.json.bak
sed -i 's/"api_version" : "1.4.357"/"api_version" : "1.3.270"/' /usr/share/vulkan/icd.d/nvidia_icd.json
grep api_version /usr/share/vulkan/icd.d/nvidia_icd.json
echo "--- ESRGAN после понижения api_version:"
rm -f t/e_out.png
./ai_engines/esrgan/realesrgan-ncnn-vulkan -i t/f1.png -o t/e_out.png -n realesrgan-x4plus -m ai_engines/esrgan/models 2>&1 | tail -1
if [ -f t/e_out.png ]; then
  echo "ESR OK size=$(stat -c%s t/e_out.png)"
  S=$(date +%s.%N); for i in $(seq 1 5); do ./ai_engines/esrgan/realesrgan-ncnn-vulkan -i t/f1.png -o t/e_$i.png -n realesrgan-x4plus -m ai_engines/esrgan/models 2>/dev/null; done; E=$(date +%s.%N)
  python3 -c "print('ESRGAN x4plus 800px: 5 кадров за %.1fс = %.2fс/кадр'%($E-$S,($E-$S)/5))"
else
  echo "ESR всё ещё fail — верну api_version"
  cp /root/nvidia_icd.json.bak /usr/share/vulkan/icd.d/nvidia_icd.json
fi
