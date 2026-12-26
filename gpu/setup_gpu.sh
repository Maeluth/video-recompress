#!/usr/bin/env bash
# setup_gpu.sh v2 — Ubuntu с NVIDIA-драйвером (4090). Один проход, без интерактива.
set -uo pipefail
VT=${VT:-$HOME/vt}
ENG=$VT/ai_engines
mkdir -p "$ENG/rife/models" "$ENG/esrgan/models" "$VT/inputs" "$VT/samples"

echo "== 1. пакеты =="
export DEBIAN_FRONTEND=noninteractive
need() { command -v "$1" >/dev/null 2>&1; }
if ! need ffmpeg || ! need python3; then
  apt-get update -qq
  apt-get install -y -qq ffmpeg unzip wget python3-venv python3-pip libvulkan1 2>&1 | tail -1
fi
[ -x "$VT/venv/bin/python" ] || python3 -m venv "$VT/venv"
"$VT/venv/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1
"$VT/venv/bin/pip" install --quiet numpy pillow 2>&1 | tail -1

dl() { # dl url file  — с докачкой
  [ -s "$2" ] && { echo "уже есть: $(basename "$2")"; return 0; }
  echo "скачиваю $(basename "$2")..."
  wget -c -q --tries=8 --timeout=30 -O "$2" "$1" || { rm -f "$2"; echo "СБОЙ: $1"; return 1; }
}

echo "== 2. RIFE (linux, все модели) =="
if [ ! -f "$ENG/rife/rife-ncnn-vulkan" ] || [ -z "$(ls -A "$ENG/rife/models" 2>/dev/null)" ]; then
  cd "$ENG"
  dl "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip" rife.zip
  rm -rf rife_tmp && unzip -q -o rife.zip -d rife_tmp
  R=$(find rife_tmp -maxdepth 1 -type d -name 'rife-ncnn-vulkan*')
  find "$R" -maxdepth 1 -type f -name rife-ncnn-vulkan -exec mv -f {} "$ENG/rife/" \;
  chmod +x "$ENG/rife/rife-ncnn-vulkan"
  # модели — любые директории с *.bin (раскладка архива менялась)
  find "$R" -mindepth 1 -maxdepth 2 -type d | while read -r d; do
    ls "$d"/*.bin >/dev/null 2>&1 || continue
    b=$(basename "$d"); b=${b#models-}
    [ -d "$ENG/rife/models/$b" ] || mv "$d" "$ENG/rife/models/$b"
  done
  rm -rf rife.zip rife_tmp; cd ~
  echo "модели RIFE: $(ls "$ENG/rife/models" | tr '\n' ' ')"
fi

echo "== 3. Real-ESRGAN (linux exe) =="
if [ ! -f "$ENG/esrgan/realesrgan-ncnn-vulkan" ]; then
  cd "$ENG"
  dl "https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases/download/v0.2.0/realesrgan-ncnn-vulkan-v0.2.0-ubuntu.zip" esr.zip
  rm -rf esr_tmp && unzip -q -o esr.zip -d esr_tmp
  find esr_tmp -type f -name realesrgan-ncnn-vulkan -exec mv -f {} "$ENG/esrgan/" \;
  chmod +x "$ENG/esrgan/realesrgan-ncnn-vulkan"
  rm -rf esr.zip esr_tmp; cd ~
fi
# модели ESRGAN: если их положил scp (models_x4plus/) — переносим;
# аниме-6B — добираем с GitHub (pTh для torch-апскейлера)
if [ -d "$VT/models_x4plus" ]; then
  mv -f "$VT"/models_x4plus/*.bin "$VT"/models_x4plus/*.param "$ENG/esrgan/models/" 2>/dev/null
  rmdir "$VT/models_x4plus" 2>/dev/null
fi
if [ ! -f "$VT/models/RealESRGAN_x4plus_anime_6B.pth" ]; then
  mkdir -p "$VT/models"
  dl "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth" \
     "$VT/models/RealESRGAN_x4plus_anime_6B.pth" || true
fi

echo "== 4. torch для CUDA-апскейлера (обход vulkan-болячки 620-open) =="
if ! "$VT/venv/bin/python" -c "import torch" >/dev/null 2>&1; then
  "$VT/venv/bin/pip" install --quiet torch --index-url https://download.pytorch.org/whl/cu124 2>&1 | tail -1 \
    || "$VT/venv/bin/pip" install --quiet torch 2>&1 | tail -1
fi

echo "== 5. самопроверка =="
[ -f "$ENG/rife/rife-ncnn-vulkan" ] && echo "rife: OK ($(ls "$ENG/rife/models" | wc -l) моделей)"
[ -f "$ENG/esrgan/realesrgan-ncnn-vulkan" ] && ls "$ENG/esrgan/models"/*.bin >/dev/null 2>&1 && echo "esrgan: OK"
nvidia-smi -L | head -1
"$VT/venv/bin/python" - <<'PY' 2>/dev/null || echo "[!] torch/cuda недоступен — ncnn-путь"
import torch; print("torch cuda:", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")
PY
echo
echo "=== готов. A/B Contact:  python3 $VT/gpu/srv_contact_ab.py ==="
