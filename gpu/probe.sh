#!/usr/bin/env bash
cd ~/vt/ai_engines || exit 1
echo "--- rife models:"; ls rife/models 2>/dev/null | head
echo "--- rife -v:"; ./rife/rife-ncnn-vulkan -v 2>&1 | head -1
echo "--- esr -v:"; ./esrgan/realesrgan-ncnn-vulkan -v 2>&1 | head -1
echo "--- probe mirrors for animevideov3 ncnn:"
for u in \
 "https://huggingface.co/Xirema/RealESRGAN-ncnn/resolve/main/realesr-animevideov3-x4.bin" \
 "https://huggingface.co/Abdenasser/RealESRGAN-ncnn/resolve/main/realesr-animevideov3-x4.bin" \
 "https://huggingface.co/Artsama/realesrgan-ncnn-models/resolve/main/realesr-animevideov3-x4.bin" \
 "https://github.com/upscayl/upscayl/releases/download/v2.15.0/models.zip"; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -I -L --max-time 20 "$u")
  echo "$code  $u"
done
