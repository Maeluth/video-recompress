"""Хромакей — удаление/замена цветного фона."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def chromakey(input_path, output_path=None, color="0x00FF00",
              similarity=0.3, blend=0.1,
              progress_callback=None, cancel_check=None):
    """
    Удаляет цветной фон (зелёный экран по умолчанию).

    color: цвет в hex (0x00FF00 = зелёный), можно 0x0000FF (синий)
    similarity: 0.01-1.0, порог совпадения цвета
    blend: 0.0-1.0, сглаживание краёв
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_chroma{ext or '.mp4'}"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    vf = f"chromakey={color}:{similarity}:{blend}"

    args = [
        "-i", input_path,
        "-vf", vf,
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False


def chromakey_replace(input_path, background_path, output_path=None,
                      color="0x00FF00", similarity=0.3, blend=0.1,
                      progress_callback=None, cancel_check=None):
    """
    Заменяет цветной фон на изображение/видео.
    background_path: путь к фону (изображение или видео)
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_bg{ext or '.mp4'}"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    # chromakey убирает фон → делаем его прозрачным
    # overlay накладывает на фон
    filter_complex = (
        f"[1:v]scale=iw:ih[bg];"
        f"[0:v]chromakey={color}:{similarity}:{blend}[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2"
    )

    args = [
        "-i", input_path,
        "-i", background_path,
        "-filter_complex", filter_complex,
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False
