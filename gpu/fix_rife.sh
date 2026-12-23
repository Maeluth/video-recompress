#!/usr/bin/env bash
set -u
ENG=~/vt/ai_engines
cd "$ENG"
if [ ! -s rife.zip ]; then
  echo "download rife zip..."
  wget -c -q --tries=8 --timeout=30 -O rife.zip "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip" || { echo DOWNLOAD_FAIL; exit 1; }
fi
unzip -q -o rife.zip -d rife_tmp
echo "--- tree after extract:"
find rife_tmp -maxdepth 2 | head -25
mkdir -p rife/models
# все директории, содержащие srmdxcl/encparams (модели ncnn) — в rife/models/<имя>
find rife_tmp -mindepth 1 -maxdepth 2 -type d | while read -r d; do
  if ls "$d"/*.bin >/dev/null 2>&1; then
    b=$(basename "$d"); b=${b#models-}
    [ -d "rife/models/$b" ] || mv "$d" "rife/models/$b"
  fi
done
# exe на место, если ещё не там
[ -f rife/rife-ncnn-vulkan ] || find rife_tmp -type f -name rife-ncnn-vulkan -exec mv {} rife/ \;
chmod +x rife/rife-ncnn-vulkan
echo "--- installed models:"
ls rife/models
rm -rf rife_tmp rife.zip
echo "--- test rife:"
printf 'hello\n' > /dev/null
ls "$ENG"/esrgan/models/
