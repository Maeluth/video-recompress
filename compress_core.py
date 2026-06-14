"""
Ядро сжатия видео — общая логика для CLI и GUI версий.
Не зависит от argparse / tkinter.
"""

import subprocess
import sys
import os
import shutil
import re
import zipfile
import urllib.request
import tempfile
from collections import Counter


# ---------------------------------------------------------------------------
# Encoder / preset configs
# ---------------------------------------------------------------------------

ENCODER_META = {
    "libx264":    {"type": "cpu",   "label": "CPU H.264",        "quality_flag": "crf"},
    "libx265":    {"type": "cpu",   "label": "CPU H.265/HEVC",   "quality_flag": "crf"},
    "h264_qsv":   {"type": "qsv",   "label": "Intel QSV H.264",  "quality_flag": "global_quality"},
    "hevc_qsv":   {"type": "qsv",   "label": "Intel QSV H.265",  "quality_flag": "global_quality"},
    "h264_nvenc": {"type": "nvenc", "label": "NVIDIA NVENC H.264","quality_flag": "qp"},
    "hevc_nvenc": {"type": "nvenc", "label": "NVIDIA NVENC H.265","quality_flag": "qp"},
    "h264_amf":   {"type": "amf",   "label": "AMD AMF H.264",    "quality_flag": "qp_i"},
    "hevc_amf":   {"type": "amf",   "label": "AMD AMF H.265",    "quality_flag": "qp_i"},
}

PRESET_CONFIG = {
    "archive": {
        "quality": 15,
        "cpu":   {"preset": "slow",      "gop": 300},
        "qsv":   {"preset": "slow",      "gop": 300},
        "nvenc": {"preset": "p7",        "gop": 300},
        "amf":   {"preset": "quality",   "gop": 300},
    },
    "high": {
        "quality": 20,
        "cpu":   {"preset": "medium",    "gop": 250},
        "qsv":   {"preset": "medium",    "gop": 250},
        "nvenc": {"preset": "p6",        "gop": 250},
        "amf":   {"preset": "balanced",  "gop": 250},
    },
    "balanced": {
        "quality": 25,
        "cpu":   {"preset": "medium",    "gop": 300},
        "qsv":   {"preset": "fast",      "gop": 300},
        "nvenc": {"preset": "p4",        "gop": 300},
        "amf":   {"preset": "balanced",  "gop": 300},
    },
    "small": {
        "quality": 28,
        "cpu":   {"preset": "fast",      "gop": 400},
        "qsv":   {"preset": "fast",      "gop": 400},
        "nvenc": {"preset": "p2",        "gop": 400},
        "amf":   {"preset": "speed",     "gop": 400},
    },
    "tiny": {
        "quality": 32,
        "cpu":   {"preset": "veryfast",  "gop": 600},
        "qsv":   {"preset": "veryfast",  "gop": 600},
        "nvenc": {"preset": "p1",        "gop": 600},
        "amf":   {"preset": "speed",     "gop": 600},
    },
}

PRESET_LABELS = {
    "archive":  "Архивное (почти lossless)",
    "high":     "Высокое (visually lossless)",
    "balanced": "Сбалансированное",
    "small":    "Маленький размер",
    "tiny":     "Максимальное сжатие",
}


# ---------------------------------------------------------------------------
# ffmpeg discovery
# ---------------------------------------------------------------------------

def _find_exe(name):
    """Ищет исполняемый файл: рядом с .exe, в PATH, в winget."""
    # 1. Рядом с запущенным .exe (для PyInstaller)
    exe_dir = os.path.dirname(sys.executable)
    candidate = os.path.join(exe_dir, name)
    if os.path.isfile(candidate):
        return candidate

    # 2. PATH
    found = shutil.which(name)
    if found:
        return found

    # 3. winget
    winget_base = os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"
    )
    if os.path.isdir(winget_base):
        for root, _dirs, files in os.walk(winget_base):
            if name in files:
                return os.path.join(root, name)

    return None


def find_ffmpeg():
    return _find_exe("ffmpeg.exe")


def find_ffprobe():
    return _find_exe("ffprobe.exe")


# ---------------------------------------------------------------------------
# Auto-download ffmpeg
# ---------------------------------------------------------------------------

FFMPEG_VERSION = "8.1.1"
FFMPEG_URL = (
    f"https://github.com/GyanD/codexffmpeg/releases/download/"
    f"{FFMPEG_VERSION}/ffmpeg-{FFMPEG_VERSION}-essentials_build.zip"
)


def _download_with_progress(url, dest_path, progress_callback, cancel_check):
    """
    Скачивает файл с прогрессом.
    progress_callback(pct, msg) — вызывается периодически.
    cancel_check() — если True, прервать.
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VideoCompressor/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 256 * 1024
            with open(dest_path, "wb") as f:
                while True:
                    if cancel_check and cancel_check():
                        return False
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0 and progress_callback:
                        pct = min(int(downloaded / total * 100), 100)
                        mb = downloaded / (1024 * 1024)
                        total_mb = total / (1024 * 1024)
                        progress_callback(pct, f"Скачивание ffmpeg... {mb:.0f}/{total_mb:.0f} МБ")
        return True
    except Exception as e:
        raise RuntimeError(f"Ошибка скачивания: {e}")


def install_ffmpeg(dest_dir, progress_callback=None, cancel_check=None):
    """
    Скачивает и распаковывает ffmpeg (essentials build) в dest_dir.
    Возвращает путь к ffmpeg.exe или None.
    """
    zip_path = os.path.join(dest_dir, "ffmpeg_temp.zip")

    try:
        if progress_callback:
            progress_callback(0, "Скачивание ffmpeg...")

        ok = _download_with_progress(
            FFMPEG_URL, zip_path, progress_callback, cancel_check,
        )
        if not ok:
            return None

        if progress_callback:
            progress_callback(100, "Распаковка...")

        with zipfile.ZipFile(zip_path, "r") as zf:
            # Ищем bin/ffmpeg.exe внутри архива
            ffmpeg_member = None
            ffprobe_member = None
            for name in zf.namelist():
                if name.endswith("/bin/ffmpeg.exe"):
                    ffmpeg_member = name
                elif name.endswith("/bin/ffprobe.exe"):
                    ffprobe_member = name

            if not ffmpeg_member:
                raise RuntimeError("ffmpeg.exe не найден в архиве")

            # Извлекаем только нужные файлы
            zf.extract(ffmpeg_member, dest_dir)
            src_ffmpeg = os.path.join(dest_dir, ffmpeg_member)
            dst_ffmpeg = os.path.join(dest_dir, "ffmpeg.exe")
            if os.path.exists(dst_ffmpeg):
                os.remove(dst_ffmpeg)
            os.rename(src_ffmpeg, dst_ffmpeg)

            if ffprobe_member:
                zf.extract(ffprobe_member, dest_dir)
                src_ffprobe = os.path.join(dest_dir, ffprobe_member)
                dst_ffprobe = os.path.join(dest_dir, "ffprobe.exe")
                if os.path.exists(dst_ffprobe):
                    os.remove(dst_ffprobe)
                os.rename(src_ffprobe, dst_ffprobe)

        # Удаляем временные папки архива
        for name in os.listdir(dest_dir):
            full = os.path.join(dest_dir, name)
            if os.path.isdir(full) and name.startswith("ffmpeg-"):
                shutil.rmtree(full, ignore_errors=True)

        # Проверяем
        r = subprocess.run(
            [dst_ffmpeg, "-version"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError("ffmpeg не запускается после установки")

        return dst_ffmpeg

    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


def ensure_ffmpeg(progress_callback=None, cancel_check=None):
    """
    Проверяет наличие ffmpeg. Если нет — скачивает в папку с программой.
    Возвращает путь к ffmpeg.exe.
    """
    path = find_ffmpeg()
    if path:
        return path

    exe_dir = os.path.dirname(sys.executable)
    return install_ffmpeg(exe_dir, progress_callback, cancel_check)


# ---------------------------------------------------------------------------
# Auto-detect best encoder
# ---------------------------------------------------------------------------

def detect_gpu_encoder():
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return "libx264"
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True, text=True,
    )
    text = r.stdout + r.stderr
    for name in ("hevc_qsv", "hevc_nvenc", "hevc_amf",
                 "h264_qsv", "h264_nvenc", "h264_amf"):
        if name in text:
            return name
    return "libx264"


# ---------------------------------------------------------------------------
# Video info (for display, uses ffmpeg fallback)
# ---------------------------------------------------------------------------

def get_video_info(path):
    """Возвращает dict с width, height, codec_name, bit_rate, duration, has_b_frames."""
    ffprobe = find_ffprobe()
    info = {}

    if ffprobe:
        cmd = [
            ffprobe, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,duration,codec_name,"
            "bit_rate,profile,has_b_frames",
            "-of", "default=noprint_wrappers=1",
            path,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        for line in r.stdout.strip().split("\n"):
            if "=" in line:
                k, v = line.split("=", 1)
                info[k] = v
    else:
        # Fallback: parse ffmpeg stderr
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            return info
        r = subprocess.run(
            [ffmpeg, "-i", path],
            capture_output=True, text=True,
        )
        stderr = r.stderr
        # Duration: "Duration: 00:02:23.04"
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", stderr)
        if m:
            info["duration"] = str(
                int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            )
        # Video stream: "Stream #0:0 ... Video: h264 ... 720x1280 ..."
        m = re.search(
            r"Video:\s*(\S+)[^,]*,\s*(\S+).*?(\d+)x(\d+)", stderr
        )
        if m:
            info["codec_name"] = m.group(1)
            info["width"] = m.group(3)
            info["height"] = m.group(4)
        # Bitrate
        m = re.search(r"(\d+)\s*kb/s", stderr)
        if m:
            info["bit_rate"] = str(int(m.group(1)) * 1000)

    return info


# ---------------------------------------------------------------------------
# Diagnose (CLI feature)
# ---------------------------------------------------------------------------

def get_first_frame_types(path, count=60):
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


def diagnose_video(path):
    lines = []
    lines.append(f"Диагностика: {os.path.basename(path)}")
    lines.append("-" * 50)

    info = get_video_info(path)
    w, h = info.get("width", "?"), info.get("height", "?")
    br = int(info.get("bit_rate", 0)) / 1000 if info.get("bit_rate") else 0
    dur = float(info.get("duration", 0))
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
        frame_types = get_first_frame_types(path, 60)
        counts = Counter(frame_types)
        total = len(frame_types)
        for t in ("I", "P", "B"):
            c = counts.get(t, 0)
            lines.append(f"    {t}-кадров: {c} ({c/total*100:.0f}%)" if total else f"    {t}-кадров: ?")

        if counts.get("B", 0) == 0 and has_b == "0":
            issues.append(
                "B-КАДРЫ ОТСУТСТВУЮТ — редактор не использовал B-фреймы. "
                "Добавление даст +30-50% сжатия при том же качестве."
            )
        if counts.get("I", 0) > total * 0.6:
            issues.append(
                f"Большинство кадров — I-кадры ({counts['I']}/{total}) — "
                "каждый как JPEG. Главная причина большого размера."
            )
    except Exception:
        pass

    if issues:
        lines.append(f"\n  Найдено проблем: {len(issues)}")
        for i, msg in enumerate(issues, 1):
            lines.append(f"\n  {i}. {msg}")
    else:
        lines.append("\n  Проблем не обнаружено.")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Build ffmpeg command
# ---------------------------------------------------------------------------

def build_ffmpeg_cmd(ffmpeg_path, input_path, output_path, encoder, quality,
                      speed_preset, gop, enc_type):
    cmd = [
        ffmpeg_path, "-hide_banner",
        "-i", input_path,
        "-c:v", encoder,
    ]

    if enc_type == "cpu":
        cmd.extend(["-crf", str(quality)])
        if encoder == "libx264":
            cmd.extend(["-sc_threshold", "0", "-tune", "film"])
        else:
            cmd.extend(["-tune", "grain", "-x265-params", "log-level=error"])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop), "-keyint_min", str(max(1, gop // 10))])
        cmd.extend(["-bf", "4"])

    elif enc_type == "qsv":
        cmd.extend(["-global_quality", str(quality)])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop)])
        cmd.extend(["-bf", "7"])
        cmd.extend(["-b_strategy", "1"])
        cmd.extend(["-adaptive_i", "1"])
        cmd.extend(["-adaptive_b", "1"])
        cmd.extend(["-extbrc", "1"])
        cmd.extend(["-look_ahead_depth", "40"])

    elif enc_type == "nvenc":
        cmd.extend(["-qp", str(quality)])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop)])
        cmd.extend(["-bf", "4"])

    elif enc_type == "amf":
        cmd.extend([
            "-qp_i", str(quality),
            "-qp_p", str(quality),
            "-qp_b", str(quality),
        ])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop)])
        cmd.extend(["-bf", "3"])

    cmd.extend(["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"])
    cmd.append(output_path)
    return cmd


# ---------------------------------------------------------------------------
# Compress (callable from GUI with progress callback)
# ---------------------------------------------------------------------------

def compress(input_path, preset="balanced", encoder="auto",
             quality=None, gop=None, output_path=None,
             progress_callback=None):
    """
    Сжимает видео. Возвращает (output_path, was_cancelled).

    progress_callback(percent, message) — вызывается во время кодирования.
    Если возвращает True — кодирование прерывается.
    """
    ffmpeg_path = find_ffmpeg()
    if not ffmpeg_path:
        raise FileNotFoundError(
            "ffmpeg не найден.\n"
            "Установите: winget install ffmpeg\n"
            "Или положите ffmpeg.exe в папку с программой."
        )

    if encoder == "auto":
        encoder = detect_gpu_encoder()

    if encoder not in ENCODER_META:
        raise ValueError(f"Неизвестный энкодер: {encoder}")

    enc_meta = ENCODER_META[encoder]
    enc_type = enc_meta["type"]

    preset_cfg = PRESET_CONFIG[preset]
    q = quality if quality is not None else preset_cfg["quality"]
    g = gop if gop is not None else preset_cfg[enc_type]["gop"]
    speed = preset_cfg[enc_type]["preset"]

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        suffix = f"_{preset}" if preset != "balanced" else "_enc"
        output_path = f"{base}{suffix}.mp4"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    cmd = build_ffmpeg_cmd(
        ffmpeg_path, input_path, output_path, encoder,
        q, speed, g, enc_type,
    )

    # Get total duration for progress
    info = get_video_info(input_path)
    total_dur = float(info.get("duration", 0))

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    was_cancelled = False

    for line in proc.stderr:
        # Progress: "frame=  123 fps=..."
        m = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", line)
        if m and total_dur > 0 and progress_callback:
            sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            pct = min(int(sec / total_dur * 100), 100)
            if progress_callback(pct, line.strip()):
                proc.terminate()
                was_cancelled = True
                break

    proc.wait()

    if was_cancelled:
        if os.path.exists(output_path):
            os.remove(output_path)
        return None, True

    if proc.returncode != 0:
        if os.path.exists(output_path):
            os.remove(output_path)
        raise subprocess.CalledProcessError(proc.returncode, cmd)

    return output_path, False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def format_duration(sec):
    m, s = divmod(int(float(sec)), 60)
    return f"{m}м {s}с"


def format_size(size_bytes):
    return f"{size_bytes / (1024 * 1024):.1f} МБ"


def fmt_cmd(cmd):
    return " ".join(f'"{c}"' if " " in c else c for c in cmd)
