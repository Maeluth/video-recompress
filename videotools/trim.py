"""Обрезка видео (trim)."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def trim(input_path, start_sec=None, end_sec=None, duration_sec=None,
         output_path=None, progress_callback=None, cancel_check=None):
    """
    Вырезает фрагмент видео.
    start_sec: начало (секунды), если None — с начала.
    end_sec: конец (секунды), если None — до конца.
    duration_sec: длительность фрагмента (альтернатива end_sec).
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_trimmed{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    args = ["-i", input_path]

    if start_sec is not None:
        args.extend(["-ss", str(start_sec)])
    if end_sec is not None:
        args.extend(["-to", str(end_sec)])
    elif duration_sec is not None:
        if start_sec is None:
            args.extend(["-to", str(duration_sec)])
        else:
            args.extend(["-t", str(duration_sec)])

    args.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
    args.append(output_path)

    # Быстрая обрезка без перекодирования (если возможно)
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


def trim_reencode(input_path, start_sec=None, end_sec=None,
                  output_path=None, progress_callback=None, cancel_check=None):
    """
    Обрезка с перекодированием (точнее, но медленнее).
    Используется когда -c copy даёт артефакты.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_trimmed{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    seg_dur = total_dur
    if start_sec is not None and end_sec is not None:
        seg_dur = end_sec - start_sec
    elif end_sec is not None:
        seg_dur = end_sec
    elif start_sec is not None:
        seg_dur = total_dur - start_sec

    args = [
        "-i", input_path,
        "-ss", str(start_sec or 0),
        "-to", str(end_sec or total_dur),
        "-c:v", "libx264", "-crf", "18",
        "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, seg_dur)

    if cancelled:
        if os.path.exists(output_path):
            os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path):
            os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)

    return output_path, False
