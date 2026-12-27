#!/usr/bin/env python3
"""smooth_holds: превращает мёртвые стояния дубликатов в медленный дрейф.

Для каждого ранна near-dup-кадров (дифф<0.8, длина>=2):
  - внутренний разброс мал ( холд настоящий )
  - границы: prev (перед ранном) и next (после)
  - если prev/next различаются (>=2): весь интервал prev->next
    перевязывается RIFE с ease-распределением t (щелок -> взмах)
Хвост (ранн до конца файла): ramp из последних двух разных кадров,
1 - (1-x)^3 -> движение затухает, но не замирает.
"""
import json
import os
import shutil
import socket
import subprocess
import sys

sys.path.insert(0, "/root/vt")
from videotools.ffmpeg import find_ffmpeg

SRC = sys.argv[1]
DST = sys.argv[2]
W = "/root/vt/wsh"


def rife(f0, f1, out, t):
    s = socket.create_connection(("127.0.0.1", 8321), timeout=120)
    with s:
        s.sendall((json.dumps({"i0": f0, "i1": f1, "o": out, "t": t}) + "\n").encode())
        resp = json.loads(s.recv(4096).decode())
    return resp.get("ok")


def smoothstep(x):
    return x * x * (3 - 2 * x)


def main():
    ff = find_ffmpeg()
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W + "/f")
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", SRC,
                    "-fps_mode", "passthrough", W + "/f/f%04d.png"], check=True)
    files = sorted(os.listdir(W + "/f"))
    n = len(files)
    import numpy as np
    from PIL import Image
    arr = np.stack([np.asarray(Image.open(W + "/f/" + f).convert("L"), np.int16)
                    for f in files])
    d = np.abs(arr[1:].astype(np.float32) - arr[:-1]).mean(axis=(1, 2))
    fps = 60
    # ранны дубликатов
    out_files = list(files)
    modified = 0
    i = 0
    while i < len(d):
        if d[i] < 0.8:
            j = i
            while j < len(d) and d[j] < 0.8:
                j += 1
            run_len = j - i  # дубы: кадры i+1..j (индексы файлов)
            if run_len >= 2:
                prev_idx = i          # кадр ДО начала стояния
                next_idx = j + 1      # первый живой кадр после
                tail = (next_idx >= n)
                if not tail and next_idx < n:
                    f0 = W + "/f/" + files[prev_idx]
                    f1 = W + "/f/" + files[next_idx]
                    span = next_idx - prev_idx
                    # меж边界 не слишком далеко и не склейка
                    jump = float(np.abs(arr[prev_idx].astype(np.float32)
                                         - arr[next_idx]).mean())
                    # разброс внутри холда мал? иначе это не холд
                    inner = d[i:j].max()
                    if inner < 0.8 and span <= 40 and jump <= 25:
                        for k in range(i + 1, next_idx):
                            x = smoothstep((k - prev_idx) / float(span))
                            if x <= 0.98 and x >= 0.02:
                                tgt = W + "/f/" + files[k]
                                rife(f0, f1, tgt + ".tmp.png", x)
                                if os.path.exists(tgt + ".tmp.png"):
                                    os.replace(tgt + ".tmp.png", tgt)
                                    modified += 1
                elif tail:
                    # хвост: morph от prev к последнему различимому
                    last_idx = n - 1
                    f0 = W + "/f/" + files[prev_idx]
                    f1 = W + "/f/" + files[last_idx]
                    if last_idx > prev_idx:
                        for k in range(i + 1, last_idx + 1):
                            x = (k - prev_idx) / float(last_idx - prev_idx)
                            xe = 1 - (1 - x) ** 3
                            tgt = W + "/f/" + files[k]
                            if xe < 0.99:
                                rife(f0, f1, tgt + ".tmp.png", max(0.02, xe))
                                if os.path.exists(tgt + ".tmp.png"):
                                    os.replace(tgt + ".tmp.png", tgt)
                                    modified += 1
            i = j + 1
        else:
            i += 1
    print("заменено кадров дрейфом:", modified)
    # собрать напрямую из нумерованной папки (image2)
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                    "-framerate", "60", "-start_number", "1",
                    "-i", W + "/f/f%04d.png",
                    "-c:v", "libx264", "-crf", "16",
                    "-preset", "medium", "-pix_fmt", "yuv420p", DST], check=True)
    print("SUMMARY: video with micro-drift instead of dead-holds ->", DST)


if __name__ == "__main__":
    main()
