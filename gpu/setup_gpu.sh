#!/usr/bin/env bash
# setup_gpu.sh — подготовка Ubuntu-сервера с RTX 4090 для Video Toolkit (нейро-конвейер)
# Идея: всё в ~/vt, идемпотентно, повторный запуск безопасен.
set -uo pipefail

VT=$HOME/vt
ENG=$VT/ai_engines
mkdir -p "$ENG/rife" "$ENG/esrgan/models"

need() { command -v "$1" >/dev/null 2>&1; }

echo "== 1. системные пакеты =="
if ! need ffmpeg || ! need python3; then
  sudo apt-get update -y
  sudo apt-get install -y ffmpeg unzip wget python3-pip python3-numpy python3-pil
else
  echo "ffmpeg/python3 уже есть: $(ffmpeg -version 2>/dev/null | head -1)"
fi
pip3 install --user --quiet numpy pillow 2>/dev/null || true

dl() { # dl <url> <файл> — докачка (сервер к github бывает дерганый)
  [ -s "$2" ] && { echo "уже скачано: $2"; return 0; }
  echo "скачиваю $1"
  wget -c -q --tries=8 --timeout=30 -O "$2" "$1"
}

echo "== 2. RIFE ncnn-vulkan (linux, со всеми моделями) =="
if [ ! -f "$ENG/rife/rife-ncnn-vulkan" ]; then
  cd "$ENG"
  dl "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip" rife.zip
  unzip -q -o rife.zip -d rife_tmp
  ROOTD=$(find rife_tmp -maxdepth 1 -type d -name 'rife-ncnn-vulkan*')
  mv "$ROOTD/rife-ncnn-vulkan" "$ENG/rife/"
  chmod +x "$ENG/rife/rife-ncnn-vulkan"
  mkdir -p "$ENG/rife/models"
  # zip несёт модели в папках models-<name>/ -> приводим к models/<name>/
  for d in "$ROOTD"/models-*; do
    [ -d "$d" ] || continue
    mv "$d" "$ENG/rife/models/$(basename "$d" | sed 's/^models-//')"
  done
  cd ~; rm -rf "$ENG/rife.zip" "$ENG/rife_tmp"
fi
ls "$ENG/rife/models" 2>/dev/null | head -5 || echo "[!] моделей RIFE не видно — проверь распаковку"

echo "== 3. Real-ESRGAN ncnn-vulkan (linux exe) =="
if [ ! -f "$ENG/esrgan/realesrgan-ncnn-vulkan" ]; then
  cd "$ENG"
  dl "https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases/download/v0.2.0/realesrgan-ncnn-vulkan-v0.2.0-ubuntu.zip" esr.zip
  unzip -q -o esr.zip -d esr_tmp
  E=$(find esr_tmp -type f -name 'realesrgan-ncnn-vulkan' | head -1)
  mv "$E" "$ENG/esrgan/"; chmod +x "$ENG/esrgan/realesrgan-ncnn-vulkan"
  cd ~; rm -rf "$ENG/esr.zip" "$ENG/esr_tmp"
fi

echo "== 4. модели ESRGAN =="
# 4a._localsource_: при загрузке проекта scp'им сюда x4plus (проверено локально)
if [ ! -f "$ENG/esrgan/models/realesrgan-x4plus.bin" ]; then
  echo "[!] нет realesrgan-x4plus.bin/.param в $ENG/esrgan/models — положи их через scp (см. README)"
fi
# 4b. аниме-модель: попытка с зеркал, отсутствие НЕ фатально (конвейер возьмёт x4plus)
if [ ! -f "$ENG/esrgan/models/realesr-animevideov3-x4.bin" ]; then
  for u in \
    "https://huggingface.co/eumatrix/Real-ESRGAN-ncnn/resolve/main/realesr-animevideov3-x4.bin" \
    "https://huggingface.co/eumatrix/Real-ESRGAN-ncnn/resolve/main/realesr-animevideov3-x4.param"; do
    f="$ENG/esrgan/models/$(basename "$u")"
    dl "$u" "$f" || rm -f "$f"
  done
fi
ls -la "$ENG/esrgan/models/" 2>/dev/null

echo "== 5. проверка окружения =="
need ffmpeg && echo "ffmpeg: OK"
nvidia-smi -L 2>/dev/null || echo "[!] nvidia-smi не виден — нужен образ с драйвером NVIDIA"
vk=$(python3 -c "import ctypes;ctypes.CDLL('libvulkan.so.1');print('Vulkan: OK')" 2>/dev/null)
echo "${vk:-[!] нет libvulkan: sudo apt-get install -y libvulkan1}"
"$ENG/rife/rife-ncnn-vulkan" -v >/dev/null 2>&1 && echo "rife linux: OK"
"$ENG/esrgan/realesrgan-ncnn-vulkan" -v >/dev/null 2>&1 && echo "esrgan linux: OK"

echo
echo "=== готов. Запуск конвейера (из ~/vt, рядом должны лежать videotools/ и recompress_cli.py): ==="
echo "python3 recompress_cli.py neural input.mp4 -o out.mp4 --fps 60 --ease-span 3"
echo "Модель для аниме: --emodel realesr-animevideov3-x4 (если скачалась) либо realesrgan-x4plus"
