#!/bin/bash
# Selectel user-data для сервера "Delores" (RTX 4090, Ubuntu 26.04 GPU Driver 595)
# Всё, что нужно ДО захода агента: пакеты, venv+torch, движки и модели.
set -x
exec > >(tee /var/log/user-data.log) 2>&1

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ffmpeg python3-venv python3-pip curl unzip git

# --- python-окружение с torch (CUDA-колеса тащат свой рантайм) ---
python3 -m venv /opt/vt
/opt/vt/bin/pip install --upgrade pip
/opt/vt/bin/pip install torch --index-url https://download.pytorch.org/whl/cu124
/opt/vt/bin/pip install numpy pillow requests

# --- каталог движков ---
mkdir -p /opt/ai_engines && cd /opt/ai_engines

# ncnn-Vulkan движки (если vkCreateInstance снова -9 на 595 - не страшно:
# есть PyTorch-путь; но проверим в сессии)
curl -L -o realesrgan.zip https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases/download/v0.2.3/realesrgan-ncnn-vulkan-20220424-ubuntu.zip && unzip -o -q realesrgan.zip -d realesrgan && chmod +x realesrgan/realesrgan-ncnn-vulkan || true
curl -L -o rife.zip https://github.com/hzjo/RIFE-ncnn-vulkan/releases/download/ncnn-20220519/rife-ncnn-vulkan-20220519-ubuntu.zip && unzip -o -q rife.zip -d rife && chmod +x rife/rife-ncnn-vulkan || true

# модели ESRGAN (маленькие, берём сразу; имя файла - ровно как ждёт ncnn-build)
mkdir -p realesrgan/models
[ -f realesrgan/models/RealESRGAN_x4plus_anime_6B.pth ] || \
curl -L -o realesrgan/models/RealESRGAN_x4plus_anime_6B.pth \
  https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth || true
curl -L -o realesrgan/models/RealESRGAN_x4plus.pth \
  https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth || true

# stable-diffusion.cpp (Vulkan) + модель SD1.5 - тяжёлое, качаем в фоне
curl -L -o sd.zip https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1307-0a45f1e/sd-master-0a45f1e-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip \
  && unzip -o -q sd.zip -d sd && chmod +x sd/sd-* || true

nohup bash -c 'mkdir -p /opt/ai_engines/sd/models && curl -L -o /opt/ai_engines/sd/models/v1-5-pruned-emaonly.safetensors https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors' >/var/log/sdmodel.log 2>&1 &

nvidia-smi -L || echo "DRIVER ISSUE - check in session"
touch /root/vt_setup.done
