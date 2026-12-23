#!/usr/bin/env bash
set -e
mkdir -p ~/vt/samples
cd ~/vt/samples
# 1) чистый 1080p кейс (Blender тестовые видео, CC-лицензия)
[ -s bbb.mp4 ] || curl -sL --retry 4 -o bbb.mp4 "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/1080/Big_Buck_Bunny_1080_10s_2MB.mp4"
# 2) синтетический деград: 1080->240p, 12fps (дубли до 30), шум, сильное сжатие
if [ ! -s degraded.mp4 ]; then
  ffmpeg -y -loglevel error -i bbb.mp4 -an \
    -vf "fps=12,scale=240:-2,fps=30,noise=alls=12:allf=t,setsar=1" \
    -c:v libx264 -crf 34 degraded.mp4
fi
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames -of csv=p=0 bbb.mp4 degraded.mp4
