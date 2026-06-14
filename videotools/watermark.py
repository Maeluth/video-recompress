"""Водяной знак и наложение текста."""

import os
import subprocess
from .compress import compress as _compress


def add_text(input_path, text, output_path=None,
             position="bottom-right", font_size=24,
             font_color="white", font_file=None,
             preset="balanced", encoder="auto",
             progress_callback=None, cancel_check=None):
    """
    Добавляет текст на видео.

    position: "top-left", "top-right", "bottom-left", "bottom-right", "center"
    font_file: путь к .ttf шрифту (если None — стандартный)
    """
    pos_map = {
        "top-left":     "x=10:y=10",
        "top-right":    "x=w-tw-10:y=10",
        "bottom-left":  "x=10:y=h-th-10",
        "bottom-right": "x=w-tw-10:y=h-th-10",
        "center":       "x=(w-tw)/2:y=(h-th)/2",
    }
    pos = pos_map.get(position, pos_map["bottom-right"])

    font_arg = f":fontfile='{font_file}'" if font_file and os.path.exists(font_file) else ""
    draw = (
        f"drawtext=text='{text}':{pos}:"
        f"fontsize={font_size}:fontcolor={font_color}"
        f":box=1:boxcolor=black@0.4:boxborderw=5"
        f"{font_arg}"
    )

    return _compress(
        input_path, preset=preset, encoder=encoder,
        output_path=output_path, vf=draw,
        progress_callback=progress_callback, cancel_check=cancel_check,
    )


def add_watermark(input_path, watermark_path, output_path=None,
                  position="bottom-right", scale=0.15, opacity=0.7,
                  preset="balanced", encoder="auto",
                  progress_callback=None, cancel_check=None):
    """
    Накладывает изображение (водяной знак) на видео.

    watermark_path: путь к PNG/JPG
    scale: относительный размер от ширины видео (0.15 = 15%)
    opacity: прозрачность 0.0-1.0
    """
    pos_map = {
        "top-left":     "overlay=10:10",
        "top-right":    "overlay=W-w-10:10",
        "bottom-left":  "overlay=10:H-h-10",
        "bottom-right": "overlay=W-w-10:H-h-10",
        "center":       "overlay=(W-w)/2:(H-h)/2",
    }
    overlay = pos_map.get(position, pos_map["bottom-right"])

    vf = (
        f"[1:v]format=rgba,colorchannelmixer=aa={opacity}"
        f"[wm];[0:v][wm]{overlay}"
    )

    # Для watermark нужен особый подход — два входа
    from .ffmpeg import find_ffmpeg, run_ffmpeg
    from .video import get_info

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        output_path = f"{base}_watermarked.mp4"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    from .ffmpeg import detect_gpu_encoder
    encoder_name = encoder if encoder != "auto" else detect_gpu_encoder()

    args = [
        "-i", input_path,
        "-i", watermark_path,
        "-filter_complex", vf,
        "-c:v", encoder_name,
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    if cancelled:
        if os.path.exists(output_path):
            os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path):
            os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False


def add_gif_overlay(input_path, gif_path, output_path=None,
                    position="bottom-right", opacity=0.9, scale=None,
                    progress_callback=None, cancel_check=None):
    """
    Накладывает анимированный GIF поверх видео.
    Не требует ImageMagick — ffmpeg читает GIF напрямую.

    scale: ширина GIF в пикселях (None = оригинальный размер)
    opacity: 0.0-1.0
    """
    from .ffmpeg import find_ffmpeg, run_ffmpeg
    from .video import get_info

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        output_path = f"{base}_gif.mp4"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    pos_map = {
        "top-left":     "10:10",
        "top-right":    "W-w-10:10",
        "bottom-left":  "10:H-h-10",
        "bottom-right": "W-w-10:H-h-10",
        "center":       "(W-w)/2:(H-h)/2",
    }
    ov_pos = pos_map.get(position, "W-w-10:H-h-10")

    # Цепочка фильтров для GIF: масштабируем (если нужно), задаём прозрачность
    gif_chain = f"[1:v]format=rgba"
    if scale:
        gif_chain += f",scale={scale}:-1"
    gif_chain += f",colorchannelmixer=aa={opacity}[gif]"

    # Объединяем
    filter_complex = f"{gif_chain};[0:v][gif]overlay={ov_pos}:shortest=1"

    args = [
        "-i", input_path,
        "-ignore_loop", "0",
        "-i", gif_path,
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
