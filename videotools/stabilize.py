"""Стабилизация видео (2-pass vidstab)."""

import os
import subprocess
import tempfile
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def stabilize(input_path, output_path=None, smoothing=10,
              progress_callback=None, cancel_check=None):
    """
    2-pass стабилизация видео через vidstabdetect + vidstabtransform.

    smoothing: 1-30 (10 = по умолчанию, больше = плавнее но больше кропа).
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_stabilized{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    # Временный файл для данных трансформации
    fd, trf_path = tempfile.mkstemp(suffix=".trf")
    os.close(fd)

    try:
        # --- Pass 1: детектирование ---
        if progress_callback:
            progress_callback(0, "Анализ движения (pass 1)...")

        args1 = [
            "-i", input_path,
            "-vf", f"vidstabdetect=shakiness=5:accuracy=15:result={trf_path}",
            "-f", "null", "NUL",
        ]

        rc, cancelled = run_ffmpeg(
            args1,
            lambda pct, eta: progress_callback(pct // 2, f"Анализ движения... {eta}") if progress_callback else None,
            cancel_check, total_dur,
        )
        if cancelled:
            if os.path.exists(output_path):
                os.remove(output_path)
            return None, True
        if rc != 0:
            raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args1)

        if cancel_check and cancel_check():
            return None, True

        # --- Pass 2: применение + перекодирование ---
        if progress_callback:
            progress_callback(50, "Применение стабилизации (pass 2)...")

        # vidstabtransform с zoom (автоматический кроп для заполнения краёв)
        vf = (
            f"vidstabtransform=input={trf_path}:"
            f"smoothing={smoothing}:zoom=5:optzoom=2:maxangle=0"
        )

        args2 = [
            "-i", input_path,
            "-vf", vf,
            "-c:v", "libx264",
            "-crf", "18",
            "-preset", "fast",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            output_path,
        ]

        rc, cancelled = run_ffmpeg(
            args2,
            lambda pct, eta: progress_callback(50 + pct // 2, f"Стабилизация... {eta}") if progress_callback else None,
            cancel_check, total_dur,
        )
        if cancelled:
            if os.path.exists(output_path):
                os.remove(output_path)
            return None, True
        if rc != 0:
            if os.path.exists(output_path):
                os.remove(output_path)
            raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args2)

    finally:
        if os.path.exists(trf_path):
            os.remove(trf_path)

    return output_path, False
