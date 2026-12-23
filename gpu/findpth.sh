#!/usr/bin/env bash
echo "=== ассеты релизов Real-ESRGAN с 'animevideov3' ==="
for tag in v0.2.2.4 v0.2.2.3 v0.2.2.2 v0.2.2.1 v0.2.2 v0.2.0; do
  hit=$(curl -sL --max-time 20 "https://api.github.com/repos/xinntao/Real-ESRGAN/releases/tags/$tag" | grep -oE '"browser_download_url": *"[^"]*animevideov3[^"]*"')
  [ -n "$hit" ] && echo "[$tag] $hit"
done
echo "=== и просто все .pth в v0.2.2.4 ==="
curl -sL --max-time 20 "https://api.github.com/repos/xinntao/Real-ESRGAN/releases/tags/v0.2.2.4" | grep -oE '"name": *"[^"]*\.pth"'
