"""Информация о видео и диагностика."""

import subprocess
import os
import re
from collections import Counter
from .ffmpeg import find_ffprobe


def get_info(path):
    """Возвращает dict: width, height, codec_name, bit_rate, duration, has_b_frames, profile, fps."""
    ffprobe = find_ffprobe()
    info = {}
    if ffprobe:
        cmd = [
            ffprobe, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,avg_frame_rate,duration,"
            "codec_name,bit_rate,profile,has_b_frames,nb_frames",
            "-of", "default=noprint_wrappers=1",
            path,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        for line in r.stdout.strip().split("\n"):
            if "=" in line:
                k, v = line.split("=", 1)
                info[k] = v
    else:
        from .ffmpeg import find_ffmpeg
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            r = subprocess.run([ffmpeg, "-i", path], capture_output=True, text=True)
            stderr = r.stderr
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", stderr)
            if m:
                info["duration"] = str(
                    int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                )
            m = re.search(r"Video:\s*(\S+)[^,]*,\s*(\S+).*?(\d+)x(\d+)", stderr)
            if m:
                info["codec_name"] = m.group(1)
                info["width"] = m.group(3)
                info["height"] = m.group(4)
            m = re.search(r"(\d+)\s*kb/s", stderr)
            if m:
                info["bit_rate"] = str(int(m.group(1)) * 1000)

    def _parse_rate(s):
        try:
            a, b = str(s).split("/")
            return int(a) / int(b) if int(b) else 0.0
        except Exception:
            return 0.0

    r_rate = _parse_rate(info.get("r_frame_rate", ""))
    a_rate = _parse_rate(info.get("avg_frame_rate", ""))
    # VFR: r_frame_rate — это теймбейс, а не реальные fps.
    # Если они расходятся >25% — доверяем avg_frame_rate.
    vfr = bool(a_rate and r_rate and abs(r_rate - a_rate) / a_rate > 0.25)
    fps = a_rate if (a_rate and (vfr or not r_rate)) else r_rate
    info["vfr"] = "1" if vfr else "0"
    info["fps"] = f"{fps:.2f}" if fps else "?"
    return info


def get_frame_types(path, count=60):
    ffprobe = find_ffprobe()
    if not ffprobe:
        return []
    cmd = [
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_frames",
        "-show_entries", "frame=pict_type",
        "-read_intervals", f"%+#{count}",
        "-of", "csv=p=0",
        path,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return [line.strip() for line in r.stdout.strip().split("\n") if line.strip()]


def diagnose(path):
    lines = [f"Диагностика: {os.path.basename(path)}", "-" * 50]
    info = get_info(path)
    w, h = info.get("width", "?"), info.get("height", "?")
    br = int(info.get("bit_rate", 0)) / 1000 if info.get("bit_rate") else 0
    codec = info.get("codec_name", "?")
    profile = info.get("profile", "?")
    has_b = info.get("has_b_frames", "?")
    lines.append(f"  Разрешение : {w}x{h}")
    lines.append(f"  Видеокодек  : {codec} (profile={profile})")
    lines.append(f"  Битрейт     : {br:.0f} кбит/с")
    lines.append(f"  B-фреймы    : {has_b}")
    issues = []
    pixels = int(w or 0) * int(h or 0)
    if br > 0 and pixels > 0:
        expected_max = max(pixels / 5000, 2000)
        if br > expected_max * 1.5:
            issues.append(
                f"АНМАЛЬНЫЙ БИТРЕЙТ: {br:.0f} кбит/с для {w}x{h} — "
                f"норма: {expected_max:.0f} кбит/с"
            )
    try:
        types = get_frame_types(path, 60)
        counts = Counter(types)
        total = len(types)
        for t in ("I", "P", "B"):
            c = counts.get(t, 0)
            lines.append(f"    {t}-кадров: {c} ({c/total*100:.0f}%)" if total else f"    {t}-кадров: ?")
        if counts.get("B", 0) == 0 and has_b == "0":
            issues.append("B-КАДРЫ ОТСУТСТВУЮТ — добавление даст +30-50% сжатия.")
        if counts.get("I", 0) > total * 0.6:
            issues.append(f"Большинство кадров — I-кадры ({counts['I']}/{total}) — каждый как JPEG.")
    except Exception:
        pass
    if issues:
        lines.append(f"\n  Проблем: {len(issues)}")
        for i, msg in enumerate(issues, 1):
            lines.append(f"\n  {i}. {msg}")
    else:
        lines.append("\n  Проблем не обнаружено.")
    return "\n".join(lines)


def format_duration(sec):
    m, s = divmod(int(float(sec)), 60)
    return f"{m}м {s}с"


def format_size(size_bytes):
    return f"{size_bytes / (1024 * 1024):.1f} МБ"


def is_valid_video(path, min_size_kb=100):
    """Проверяет что файл существует, не пустой и содержит видео-поток."""
    if not os.path.isfile(path):
        return False
    if os.path.getsize(path) < min_size_kb * 1024:
        return False
    info = get_info(path)
    return info.get("width") is not None


def estimate_size(input_path, preset="balanced"):
    """
    Грубая оценка размера выходного файла.
    Возвращает (min_mb, max_mb) или (0, 0) если не удалось.
    """
    info = get_info(input_path)
    dur = float(info.get("duration", 0))
    w = int(info.get("width", 0))
    h = int(info.get("height", 0))
    if not dur or not w or not h:
        return 0, 0

    # Примерный битрейт для HEVC QSV при разных quality
    # для 720p30. Масштабируется под разрешение.
    pixels = w * h
    ref_pixels = 1280 * 720

    bitrate_map = {
        "archive":  (4000, 6000),
        "high":     (2000, 3500),
        "balanced": (1000, 2000),
        "small":    (600, 1300),
        "tiny":     (300, 800),
    }

    br_min, br_max = bitrate_map.get(preset, (1000, 2000))
    scale = pixels / ref_pixels
    br_min = int(br_min * scale)
    br_max = int(br_max * scale)

    # Аудио: ~200 кбит/с
    audio_br = 200
    total_br_min = br_min + audio_br
    total_br_max = br_max + audio_br

    # Размер в килобитах: битрейт(кбит/с) * длительность(с)
    size_min_kb = total_br_min * dur / 8 / 1024
    size_max_kb = total_br_max * dur / 8 / 1024

    return round(size_min_kb, 1), round(size_max_kb, 1)
