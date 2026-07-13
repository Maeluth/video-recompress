"""GPU-ускоренный конвейер через Intel QSV (VPP + HEVC)."""

import os
import tempfile
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg, detect_gpu_encoder
from .video import get_info


def gpu_compress(input_path, output_path=None,
                 denoise=0, sharpen=0,
                 brightness=None, contrast=None, saturation=None,
                 upscale_w=None, upscale_h=None, upscale_scale=None,
                 quality=25, speed_preset="fast",
                 progress_callback=None, cancel_check=None):
    """
    Полностью GPU-ускоренное сжатие с Intel QSV.

    Все операции (decode → filters → encode) на GPU без выгрузки в CPU.

    denoise: 0-100 (0=выкл)
    sharpen: 0-100 (0=выкл)
    brightness: -100..100
    contrast: 0.0-10.0 (1.0=исход)
    saturation: 0.0-10.0 (1.0=исход)
    upscale_w/h: точный размер. upscale_scale: множитель (1.5-4.0)
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    gpu = detect_gpu_encoder()
    if "qsv" not in gpu:
        raise RuntimeError("GPU-ускорение требует Intel QSV. Обнаружен: " + gpu)

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_gpu{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))
    src_w = int(info.get("width", 0))
    src_h = int(info.get("height", 0))

    # Строим QSV VPP цепочку
    vpp_parts = []

    if denoise > 0:
        vpp_parts.append(f"denoise={min(denoise, 100)}")

    if sharpen > 0:
        vpp_parts.append(f"detail={min(sharpen, 100)}")

    # Параметры procamp
    procamp_opts = []
    if brightness is not None and brightness != 0:
        procamp_opts.append(f"brightness={brightness}")
    if contrast is not None and abs(contrast - 1.0) > 0.01:
        procamp_opts.append(f"contrast={contrast}")
    if saturation is not None and abs(saturation - 1.0) > 0.01:
        procamp_opts.append(f"saturation={saturation}")
    if procamp_opts:
        vpp_parts.append("procamp=1:" + ":".join(procamp_opts))

    if vpp_parts:
        vf = "vpp_qsv=" + ":".join(vpp_parts)
    else:
        vf = None

    # Апскейл через scale_qsv
    if upscale_scale:
        tw = int(src_w * upscale_scale) - int(src_w * upscale_scale) % 2
        th = int(src_h * upscale_scale) - int(src_h * upscale_scale) % 2
    elif upscale_w:
        tw = upscale_w - upscale_w % 2
        th = upscale_h or int(src_h * (tw / src_w)) - int(src_h * (tw / src_w)) % 2
    else:
        tw = th = None

    if tw and th and (tw != src_w or th != src_h):
        scale_part = f"scale_qsv={tw}:{th}"
        if vf:
            vf += "," + scale_part
        else:
            vf = scale_part

    # Для QSV hwaccel: инициализируем устройство
    use_qsv = ("hevc_qsv" in gpu or "h264_qsv" in gpu)

    args = []
    if use_qsv:
        args.extend([
            "-init_hw_device", "qsv=hw",
            "-hwaccel", "qsv",
            "-hwaccel_output_format", "qsv",
        ])
    args.extend(["-i", input_path])

    if vf:
        args.extend(["-vf", vf])

    args.extend([
        "-c:v", gpu,
        "-global_quality", str(quality),
        "-preset", speed_preset,
        "-g", "300",
        "-bf", "7",
        "-b_strategy", "1",
        "-adaptive_i", "1", "-adaptive_b", "1",
        "-extbrc", "1", "-look_ahead_depth", "40",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ])

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False
