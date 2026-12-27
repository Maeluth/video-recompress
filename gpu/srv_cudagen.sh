#!/bin/bash
exec >> /root/srv_cudagen.log 2>&1
echo "=== $(date) ==="
pkill -f sd-server 2>/dev/null
cd /opt/ai_engines/sd_cuda
nohup ./sd-server -m /opt/ai_engines/sd/models/v1-5-pruned-emaonly.safetensors \
  -l 127.0.0.1 --listen-port 8368 --backend cuda0 > /root/sdserver.log 2>&1 &
for i in $(seq 1 45); do
  curl -s -m 2 -o /dev/null http://127.0.0.1:8368/sdapi/v1/options && break
  sleep 2
done
echo "порт ждёт: $(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:8368/sdapi/v1/options)"
T0=$(date +%s)
for s in 1 2 3 4; do
curl -s -m 300 -X POST http://127.0.0.1:8368/sdapi/v1/txt2img -H 'Content-Type: application/json' -d "{
 \"prompt\": \"chibi demon girl mascot, orange horns, big red eyes, flat vector sticker, thick outlines, white background\",
 \"negative_prompt\": \"text, watermark, blurry, realistic\",
 \"width\": 512, \"height\": 512, \"steps\": 20, \"cfg_scale\": 7.0, \"seed\": $((100+s))
}" | /opt/vt/bin/python3 -c "import sys,json,base64; d=json.load(sys.stdin); open('/tmp/gen/pack_$s.png','wb').write(base64.b64decode(d['images'][0]))" 2>/dev/null && echo "img $s ok"
done
echo "пачка из 4 картинок за $(($(date +%s)-T0)) секунд"
ls -la /tmp/gen/pack_*.png
pkill -f sd-server
