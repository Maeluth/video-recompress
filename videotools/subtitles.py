"""Субтитры — вшивание .srt в видео."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def burn_subtitles(input_path, srt_path, output_path=None,
                   font_size=24, font_color="white", font_file=None,
                   progress_callback=None, cancel_check=None):
    """
    Вшивает субтитры (.srt) в видео.

    font_file: путь к .ttf (None = стандартный шрифт ffmpeg)
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not os.path.isfile(srt_path):
        raise FileNotFoundError(f"Файл субтитров не найден: {srt_path}")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_subtitled{ext or '.mp4'}"

    # Экранируем спецсимволы в пути для subtitles фильтра
    srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")

    font_part = f":fontfile='{font_file.replace(chr(92), '/')}'" if font_file else ""
    vf = (
        f"subtitles='{srt_escaped}':"
        f"force_style='FontSize={font_size},PrimaryColour=&H{_color_hex(font_color)}'"
        f"{font_part}"
    )

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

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


def _color_hex(name):
    """Конвертирует имя цвета или #RRGGBB в BGR формат ffmpeg (BBGGRR)."""
    colors = {
        "white": "FFFFFF", "black": "000000", "red": "0000FF",
        "green": "00FF00", "blue": "FF0000", "yellow": "00FFFF",
        "cyan": "FFFF00", "magenta": "FF00FF",
    }
    if name.startswith("#"):
        hex_val = name[1:]
    else:
        hex_val = colors.get(name.lower(), "FFFFFF")
    # ffmpeg subtitles filter expects BBGGRR
    return hex_val[4:6] + hex_val[2:4] + hex_val[0:2]
