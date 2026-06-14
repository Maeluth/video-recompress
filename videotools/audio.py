"""Обработка аудио."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def process_audio(input_path, output_path=None, volume=None, fade_in=None,
                  fade_out=None, normalize=False, denoise="off",
                  speed=None, mute=False,
                  eq=None, compressor=False,
                  progress_callback=None, cancel_check=None):
    """
    Обрабатывает аудиодорожку видео.

    volume: 0.0-5.0 (1.0 = исходная), None = без изменений
    fade_in: секунды нарастания, None = без
    fade_out: секунды затухания, None = без
    normalize: True = loudnorm нормализация громкости
    denoise: "off" / "light" / "medium" / "strong"
    speed: 0.5-2.0 (1.0 = исходная), None = без изменений
    eq: список из 9 int (-20..+20 dB) для частот 63,125,250,500,1k,2k,4k,8k,16k Гц.
        None или все 0 = без изменений
    compressor: True = сглаживание пиков (acompressor)
    mute: True = убрать звук полностью
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_audio{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    # Строим аудио-фильтр
    audio_filters = []

    if mute:
        args = [
            "-i", input_path,
            "-c:v", "copy",
            "-an",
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

    if volume is not None and volume != 1.0:
        audio_filters.append(f"volume={volume}")

    if fade_in is not None and fade_in > 0:
        audio_filters.append(f"afade=t=in:d={fade_in}")

    if fade_out is not None and fade_out > 0 and total_dur > fade_out:
        st = total_dur - fade_out
        audio_filters.append(f"afade=t=out:st={max(0, st)}:d={fade_out}")

    if speed is not None and speed != 1.0:
        # atempo поддерживает 0.5-2.0 за один проход
        # Для >2.0 или <0.5 нужно цепочка
        s = max(0.5, min(2.0, speed))
        audio_filters.append(f"atempo={s}")

    if normalize:
        audio_filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    dn_map = {
        "light":  "afftdn=nr=10",
        "medium": "afftdn=nr=20",
        "strong": "afftdn=nr=40",
    }
    if denoise in dn_map:
        audio_filters.append(dn_map[denoise])

    # Эквалайзер: 9 полос (63, 125, 250, 500, 1к, 2к, 4к, 8к, 16к Гц)
    if eq and any(g != 0 for g in eq):
        eq_freqs = [63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
        for f, g in zip(eq_freqs, eq[:9]):
            if g != 0:
                audio_filters.append(f"equalizer=f={f}:t=q:w=2:g={g}")

    # Компрессор
    if compressor:
        audio_filters.append(
            "acompressor=threshold=0.125:ratio=2:attack=20:release=250:"
            "makeup=1:knee=2"
        )

    af = ",".join(audio_filters)

    has_video = (get_info(input_path).get("width") is not None)

    if has_video:
        args = [
            "-i", input_path,
            "-c:v", "copy",
            "-af", af,
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            output_path,
        ]
    else:
        args = [
            "-i", input_path,
            "-af", af,
            "-c:a", "aac", "-b:a", "192k",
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
