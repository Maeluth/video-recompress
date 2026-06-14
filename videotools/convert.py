"""Конвертация FPS и форматов."""

import os
import subprocess
from .compress import compress as _compress


def change_fps(input_path, target_fps=60, output_path=None,
               preset="balanced", encoder="auto",
               progress_callback=None, cancel_check=None):
    """
    Изменяет частоту кадров. Использует minterpolate для AI-подобной
    интерполяции (если target_fps > исходного).

    Если target_fps <= исходного — просто дропает кадры.
    """
    from .video import get_info
    info = get_info(input_path)
    src_fps = float(info.get("fps", 30))

    if target_fps <= src_fps:
        # Простой дроп кадров через fps фильтр
        vf = f"fps={target_fps}"
    else:
        # Интерполяция через minterpolate
        # mi_mode=mci — motion-compensated interpolation
        vf = f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"

    return _compress(
        input_path, preset=preset, encoder=encoder,
        output_path=output_path, vf=vf,
        progress_callback=progress_callback, cancel_check=cancel_check,
    )


def extract_audio(input_path, output_path=None,
                  format="mp3", bitrate="192k",
                  progress_callback=None, cancel_check=None):
    """Извлекает аудиодорожку из видео."""
    from .ffmpeg import find_ffmpeg, run_ffmpeg

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        output_path = f"{base}.{format}"

    args = [
        "-i", input_path,
        "-vn",
        "-c:a", "libmp3lame" if format == "mp3" else "aac",
        "-b:a", bitrate,
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, 0)
    if cancelled:
        if os.path.exists(output_path):
            os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path):
            os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False


def replace_audio(input_path, audio_path, output_path=None,
                  preset="balanced", encoder="auto",
                  progress_callback=None, cancel_check=None):
    """Заменяет аудиодорожку в видео."""
    from .ffmpeg import find_ffmpeg, run_ffmpeg
    from .video import get_info

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        output_path = f"{base}_newaudio.mp4"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    args = [
        "-i", input_path,
        "-i", audio_path,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest",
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
