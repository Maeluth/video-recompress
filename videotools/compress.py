"""Сжатие видео с GPU-ускорением."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, detect_gpu_encoder, ENCODER_META, run_ffmpeg
from .video import get_info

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


def build_cmd(input_path, output_path, encoder, quality, speed_preset, gop, enc_type, vf=None):
    cmd = [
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
        cmd.extend(["-bf", "7", "-b_strategy", "1"])
        cmd.extend(["-adaptive_i", "1", "-adaptive_b", "1"])
        cmd.extend(["-extbrc", "1", "-look_ahead_depth", "40"])
    elif enc_type == "nvenc":
        cmd.extend(["-qp", str(quality)])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop), "-bf", "4"])
    elif enc_type == "amf":
        cmd.extend(["-qp_i", str(quality), "-qp_p", str(quality), "-qp_b", str(quality)])
        cmd.extend(["-preset", speed_preset])
        cmd.extend(["-g", str(gop), "-bf", "3"])

    if vf:
        cmd.extend(["-vf", vf])

    cmd.extend(["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"])
    cmd.append(output_path)
    return cmd


def compress(input_path, preset="balanced", encoder="auto",
             quality=None, gop=None, output_path=None,
             vf=None, progress_callback=None, cancel_check=None):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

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

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    args = build_cmd(input_path, output_path, encoder, q, speed, g, enc_type, vf)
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
