"""Изменение скорости видео (slow-mo / fast-forward)."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def speed(input_path, output_path=None, factor=1.0,
          progress_callback=None, cancel_check=None):
    """
    Изменяет скорость видео и аудио синхронно.

    factor: 0.5 = замедление в 2 раза, 2.0 = ускорение в 2 раза.
    0.25-0.5 и 2.0-4.0 тоже работают (через цепочку фильтров).
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_speed{ext or '.mp4'}"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    # setpts для видео: setpts=PTS/factor
    # atempo для аудио: поддерживает 0.5-2.0 за раз
    # Для выхода за пределы — цепочка atempo=...,atempo=...

    vf = f"setpts={1/factor:.4f}*PTS"

    if 0.5 <= factor <= 2.0:
        af = f"atempo={factor:.4f}"
    elif factor < 0.5:
        af = f"atempo=0.5,atempo={factor*2:.4f}"
    else:
        af = f"atempo=2.0,atempo={factor/2:.4f}"

    args = [
        "-i", input_path,
        "-vf", vf,
        "-af", af,
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur / factor)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False
