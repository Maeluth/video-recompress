"""Геометрические операции: поворот, отражение, реверс, масштабирование."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def reverse(input_path, output_path=None,
            progress_callback=None, cancel_check=None):
    """Воспроизведение видео задом наперёд (реверс)."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_reversed{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    args = [
        "-i", input_path,
        "-vf", "reverse",
        "-af", "areverse",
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


def rotate(input_path, output_path=None, angle=90,
           progress_callback=None, cancel_check=None):
    """
    Поворот видео.
    angle: 90 (по часовой), 180, 270 (против часовой).
    """
    if angle not in (90, 180, 270):
        raise ValueError("Угол должен быть 90, 180 или 270")

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_rotated{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    # transpose: 1=90CW, 2=90CCW
    # Для 180 используем цепочку или vflip+hflip
    angle_map = {
        90:  "transpose=1",
        180: "transpose=1,transpose=1",
        270: "transpose=2",
    }

    vf = angle_map[angle]

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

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


def flip(input_path, output_path=None, direction="horizontal",
         progress_callback=None, cancel_check=None):
    """
    Отражение видео.
    direction: "horizontal" (зеркало), "vertical" (вверх ногами), "both".
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_flipped{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    flip_map = {
        "horizontal": "hflip",
        "vertical": "vflip",
        "both": "hflip,vflip",
    }
    vf = flip_map.get(direction, "hflip")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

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


def resize(input_path, output_path=None, width=None, height=None,
           scale=None, progress_callback=None, cancel_check=None):
    """
    Изменение разрешения.
    Можно указать width и height, или scale (0.5 = вдвое меньше).
    При scale сохраняются пропорции.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_resized{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    if scale is not None:
        vf = f"scale=iw*{scale}:ih*{scale}"
    elif width is not None and height is not None:
        vf = f"scale={width}:{height}"
    elif width is not None:
        vf = f"scale={width}:-2"
    elif height is not None:
        vf = f"scale=-2:{height}"
    else:
        raise ValueError("Укажите width, height или scale")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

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
