#!/usr/bin/env bash
echo "=== поиск свежих realesrgan-ncnn-vulkan сборок (ncnn>=20221029) ==="
# upscayl-bin (maintained ncnn vulkan binaries)
curl -s --max-time 25 "https://api.github.com/repos/upscayl/upscayl-bin/releases" | grep -E '"tag_name"|"browser_download_url".*(realesrgan|linux)' | head
echo "---- вариант A: nihui репозитории"
for r in nihui/real-esrgan-ncnn-vulkan nihui/realesrgan-ncnn-vulkan; do
  echo "[$r]"; curl -s --max-time 20 "https://api.github.com/repos/$r/releases/latest" | grep -E '"tag_name"|browser_download_url' | head
done
echo "---- вариант B: p5ujr5/realesrgan-ncnn-vulkan (upstream, обновлённый ncnn)"
curl -s --max-time 20 "https://api.github.com/repos/p5ujr5/realesrgan-ncnn-vulkan/releases" | grep browser_download_url | grep -iE "linux|ubuntu" | head
