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


def _ffprobe():
    ff = find_ffmpeg() or ""
    p = os.path.join(os.path.dirname(ff),
                     "ffprobe.exe" if os.name == "nt" else "ffprobe")
    return p if os.path.exists(p) else "ffprobe"


def _has_audio(path):
    r = subprocess.run([_ffprobe(), "-v", "error", "-select_streams", "a",
                        "-show_entries", "stream=index", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def measure_loudness(path, cancel_check=None):
    """Первый проход loudnorm: фактические I/TP/LRA/offset."""
    import json, re, subprocess
    ffmpeg = find_ffmpeg()
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", path, "-map", "a:0",
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", r.stderr or "")
    if not m:
        raise RuntimeError("не удалось измерить громкость")
    return json.loads(m.group(0))


_DN_FILTERS = {
    "light": "afftdn=nr=6:nf=-35",
    "medium": "afftdn=nr=12:nf=-38",
    "strong": "afftdn=nr=18:nf=-40,highpass=f=80",
}


def audio_denoise_standalone(src, dst, strength="medium", on_log=None,
                            progress=None, cancel_check=None):
    """Почистить шум/шипение в аудио (видео копируется без пережатия)."""
    import subprocess
    prog = progress or (lambda p, m="": None)
    if not _has_audio(src):
        raise RuntimeError("в файле нет аудиодорожки")
    flt = _DN_FILTERS.get(strength, _DN_FILTERS["medium"])
    ffmpeg = find_ffmpeg()
    prog(10, "шумоподавление (%s)..." % strength)
    r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", src, "-map", "0:v:0", "-map", "0:a:0",
                        "-c:v", "copy", "-af", flt, "-ar", "48000",
                        "-c:a", "aac", "-b:a", "192k", dst],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        r2 = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                             "-y", "-i", src, "-vn", "-af", flt,
                             "-ar", "48000", dst],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
        if r2.returncode != 0:
            raise RuntimeError("denoise: " + (r.stderr or r2.stderr)[:300])
    prog(100, "готово")
    return dst, "audio_denoise (%s)" % strength


def audio_declip(src, dst, on_log=None, progress=None, cancel_check=None):
    """Починить клиппинг (треск нарезанного пика) - adeclip. Видео copy."""
    import subprocess
    prog = progress or (lambda p, m="": None)
    if not _has_audio(src):
        raise RuntimeError("в файле нет аудиодорожки")
    ffmpeg = find_ffmpeg()
    prog(10, "деклиппинг...")
    r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", src, "-map", "0:v:0", "-map", "0:a:0",
                        "-c:v", "copy", "-af", "adeclip",
                        "-ar", "48000", "-c:a", "aac", "-b:a", "192k", dst],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        r2 = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                             "-y", "-i", src, "-vn", "-af", "adeclip",
                             "-ar", "48000", dst],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
        if r2.returncode != 0:
            raise RuntimeError("adeclip: " + (r.stderr or r2.stderr)[:300])
    prog(100, "готово")
    return dst, "audio_declip (adeclip)"


def audio_normalize_auto(src, dst, target_i=-16.0, target_tp=-1.5,
                         on_log=None, progress=None, cancel_check=None):
    """Двухпроходная EBU-подобная нормализация: измеряем -> точим линейно.
    Работает и с видео (видео-поток копируется), и с аудиофайлами."""
    import subprocess
    log = on_log or (lambda m: None)
    prog = progress or (lambda p, m="": None)
    ffmpeg = find_ffmpeg()
    if not _has_audio(src):
        raise RuntimeError("в файле нет аудиодорожки")
    prog(5, "измеряем громкость...")
    m = measure_loudness(src, cancel_check)
    log("измерено: I=%s LUFS, TP=%s dB, LRA=%s" %
        (m.get("input_i"), m.get("input_tp"), m.get("input_lra")))
    flt = ("loudnorm=I=%.1f:TP=%.1f:LRA=11:linear=true:measured_I=%s:"
           "measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s"
           % (target_i, target_tp, m["input_i"], m["input_tp"],
              m["input_lra"], m["input_thresh"], m["target_offset"]))
    prog(40, "применяем...")
    # видео?
    r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", src, "-map", "0:v:0", "-map", "0:a:0",
                        "-c:v", "copy", "-af", flt,
                        "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", dst],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        # аудиофайл без видео
        r2 = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                             "-y", "-i", src, "-vn", "-af", flt,
                             "-ar", "48000", dst],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
        if r2.returncode != 0:
            raise RuntimeError("loudnorm: " + (r.stderr or r2.stderr)[:300])
    prog(100, "готово")
    return dst, "audio_normalize: %s -> %.1f LUFS" % (m.get("input_i"), target_i)
