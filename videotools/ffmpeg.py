"""Поиск, загрузка и запуск ffmpeg/ffprobe."""

import subprocess
import sys
import os
import shutil
import zipfile
import urllib.request
import tempfile


FFMPEG_VERSION = "8.1.1"
FFMPEG_URL = (
    f"https://github.com/GyanD/codexffmpeg/releases/download/"
    f"{FFMPEG_VERSION}/ffmpeg-{FFMPEG_VERSION}-essentials_build.zip"
)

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


def _find_exe(name):
    exe_dir = os.path.dirname(sys.executable)
    candidate = os.path.join(exe_dir, name)
    if os.path.isfile(candidate):
        return candidate
    found = shutil.which(name)
    if found:
        return found
    winget_base = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages")
    if os.path.isdir(winget_base):
        for root, _dirs, files in os.walk(winget_base):
            if name in files:
                return os.path.join(root, name)
    return None


def find_ffmpeg():
    for n in ("ffmpeg.exe", "ffmpeg"):
        p = _find_exe(n)
        if p:
            return p
    return None


def find_ffprobe():
    for n in ("ffprobe.exe", "ffprobe"):
        p = _find_exe(n)
        if p:
            return p
    return None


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


def _download_with_progress(url, dest_path, progress_callback, cancel_check):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VideoToolkit/2.0"})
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
    zip_path = os.path.join(dest_dir, "ffmpeg_temp.zip")
    try:
        if progress_callback:
            progress_callback(0, "Скачивание ffmpeg...")
        ok = _download_with_progress(FFMPEG_URL, zip_path, progress_callback, cancel_check)
        if not ok:
            return None
        if progress_callback:
            progress_callback(100, "Распаковка...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            ffmpeg_member = None
            ffprobe_member = None
            for name in zf.namelist():
                if name.endswith("/bin/ffmpeg.exe"):
                    ffmpeg_member = name
                elif name.endswith("/bin/ffprobe.exe"):
                    ffprobe_member = name
            if not ffmpeg_member:
                raise RuntimeError("ffmpeg.exe не найден в архиве")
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
        for name in os.listdir(dest_dir):
            full = os.path.join(dest_dir, name)
            if os.path.isdir(full) and name.startswith("ffmpeg-"):
                shutil.rmtree(full, ignore_errors=True)
        r = subprocess.run([dst_ffmpeg, "-version"], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg не запускается после установки")
        return dst_ffmpeg
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


def ensure_ffmpeg(progress_callback=None, cancel_check=None):
    path = find_ffmpeg()
    if path:
        return path
    exe_dir = os.path.dirname(sys.executable)
    return install_ffmpeg(exe_dir, progress_callback, cancel_check)


def run_ffmpeg(args, progress_callback=None, cancel_check=None, total_duration=0):
    """
    Запускает ffmpeg с отслеживанием прогресса.
    progress_callback(pct, eta_str) — pct=0..100, eta_str="1м 23с" или "".
    Возвращает (returncode, was_cancelled).
    """
    import re, time as time_mod
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")
    cmd = [ffmpeg, "-hide_banner", "-y"] + args
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
    )
    was_cancelled = False
    last_pct = 0
    for line in proc.stderr:
        if cancel_check and cancel_check():
            proc.terminate()
            was_cancelled = True
            break
        if progress_callback and total_duration > 0:
            m = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", line)
            if m:
                sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                pct = min(int(sec / total_duration * 100), 100)
                if pct <= last_pct and last_pct > 0:
                    continue
                last_pct = pct
                eta_str = ""
                sm = re.search(r"speed=\s*([\d.]+)x", line)
                if sm and pct > 0:
                    speed = float(sm.group(1))
                    if speed > 0:
                        remaining_sec = (total_duration - sec) / speed
                        if remaining_sec > 0:
                            m_r, s_r = divmod(int(remaining_sec), 60)
                            eta_str = f"{m_r}м {s_r}с" if m_r > 0 else f"{s_r}с"
                progress_callback(pct, eta_str)
    proc.wait()
    # Если ошибка — удаляем выходной файл (последний аргумент)
    if proc.returncode != 0 and not was_cancelled:
        out_file = args[-1] if args and not args[-1].startswith("-") else None
        if out_file and os.path.exists(out_file):
            os.remove(out_file)
    return proc.returncode, was_cancelled
