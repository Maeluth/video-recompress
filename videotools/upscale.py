"""Апскейл видео (увеличение разрешения с улучшением качества)."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def upscale(input_path, output_path=None,
            target_width=None, target_height=None, scale=2.0,
            mode="enhanced",
            progress_callback=None, cancel_check=None):
    """
    Увеличивает разрешение видео с улучшением качества.

    target_width/target_height: точные размеры
    scale: множитель (2.0 = вдвое больше, 1.5 = на 50%)
    mode: "fast" (только lanczos) / "enhanced" (lanczos + nlmeans + unsharp)
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_upscaled{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))
    src_w = int(info.get("width", 0))
    src_h = int(info.get("height", 0))

    # Рассчитываем целевое разрешение
    if target_width and target_height:
        tw, th = target_width, target_height
    elif target_width:
        ratio = target_width / src_w
        tw, th = target_width, int(src_h * ratio)
    elif target_height:
        ratio = target_height / src_h
        tw, th = int(src_w * ratio), target_height
    else:
        tw, th = int(src_w * scale), int(src_h * scale)

    # Чётные размеры (требование кодеков)
    tw = tw - tw % 2
    th = th - th % 2

    # Фильтры в зависимости от режима
    if mode == "fast":
        vf = f"scale={tw}:{th}:flags=lanczos"
    else:
        # enhanced: scale + легкий denoise + sharpen
        vf = (
            f"scale={tw}:{th}:flags=lanczos,"
            f"nlmeans=1.0:7:5:3:3,"  # легкий nlmeans denoise
            f"unsharp=5:5:0.5:5:5:0.5"  # лёгкий sharpen
        )

    args = [
        "-i", input_path,
        "-vf", vf,
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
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
