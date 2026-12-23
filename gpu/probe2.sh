#!/usr/bin/env bash
echo "--- rife tree:"
find ~/vt/ai_engines/rife -maxdepth 2 | head -30
echo "--- upscayl-bin release:"
curl -s --max-time 20 https://api.github.com/repos/upscayl/upscayl-bin/releases/latest | grep -E '"tag_name"|"name":|browser_download_url' | head -12
echo "--- nihui zip content (list without download):"
curl -s --max-time 20 -L -r 0-1 "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-ubuntu.zip" -o /dev/null -w 'zip http: %{http_code}\n'
