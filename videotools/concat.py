"""Склейка нескольких видео."""

import os
import subprocess
import tempfile
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def concat(input_paths, output_path=None, transition="none",
           fade_duration=0.5, progress_callback=None, cancel_check=None):
    """
    Склеивает несколько видео в одно.

    transition: "none" — без перехода, "fade" — затемнение между клипами.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if len(input_paths) < 2:
        raise ValueError("Нужно минимум 2 видео для склейки")

    if not output_path:
        base, _ext = os.path.splitext(input_paths[0])
        output_path = f"{base}_joined.mp4"

    # Общая длительность для прогресса
    total_dur = 0
    for p in input_paths:
        info = get_info(p)
        total_dur += float(info.get("duration", 0))

    if transition == "none":
        return _concat_simple(input_paths, output_path, total_dur,
                              progress_callback, cancel_check)
    else:
        return _concat_fade(input_paths, output_path, fade_duration, total_dur,
                            progress_callback, cancel_check)


def _concat_simple(paths, output, total_dur, progress_callback, cancel_check):
    """Быстрая склейка через concat demuxer."""
    # Пишем временный файл списка
    fd, list_path = tempfile.mkstemp(suffix=".txt", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for p in paths:
                f.write(f"file '{p}'\n")

        args = [
            "-f", "concat", "-safe", "0",
            "-i", list_path,
            "-c", "copy",
            "-movflags", "+faststart",
            output,
        ]
        rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    finally:
        if os.path.exists(list_path):
            os.remove(list_path)

    if cancelled:
        if os.path.exists(output):
            os.remove(output)
        return None, True
    if rc != 0:
        if os.path.exists(output):
            os.remove(output)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)

    return output, False


def _concat_fade(paths, output, fade_dur, total_dur, progress_callback, cancel_check):
    """Склейка с плавным затемнением через filter_complex."""
    # Сложный фильтр с fade между каждым видео
    # Используем перекодирование
    filter_parts = []
    for i, p in enumerate(paths):
        filter_parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
        filter_parts.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")

    v_inputs = " ".join(f"[v{i}]" for i in range(len(paths)))
    a_inputs = " ".join(f"[a{i}]" for i in range(len(paths)))

    n = len(paths)
    if n == 2:
        v_fade = (
            f"{v_inputs}concat=n={n}:v=1:a=0,"
            f"fade=t=in:d=0.1,fade=t=out:d={fade_dur}:st={total_dur - fade_dur - 0.1}[vout]"
        )
    else:
        v_fade = f"{v_inputs}concat=n={n}:v=1:a=0[vout]"

    filter_str = ";".join(filter_parts) + ";" + v_fade + ";" + \
                 f"{a_inputs}concat=n={n}:v=0:a=1[aout]"

    args = []
    for p in paths:
        args.extend(["-i", p])
    args.extend([
        "-filter_complex", filter_str,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-crf", "20", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output,
    ])

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)

    if cancelled:
        if os.path.exists(output):
            os.remove(output)
        return None, True
    if rc != 0:
        if os.path.exists(output):
            os.remove(output)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)

    return output, False
