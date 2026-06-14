"""GIF: видео → GIF, изображение → видео/GIF, скриншоты."""

import os
import subprocess
from .ffmpeg import find_ffmpeg, run_ffmpeg
from .video import get_info


def video_to_gif(input_path, output_path=None, start_sec=None,
                 duration_sec=5, fps=15, width=480,
                 progress_callback=None, cancel_check=None):
    """Конвертирует фрагмент видео в анимированный GIF."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(input_path)
        output_path = f"{base}.gif"

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    args = []
    if start_sec is not None:
        args.extend(["-ss", str(start_sec)])
    args.extend(["-i", input_path])
    if duration_sec:
        args.extend(["-t", str(duration_sec)])

    # Палитра для лучшего качества
    palette_filter = f"fps={fps},scale={width}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"

    args.extend([
        "-filter_complex", palette_filter,
        "-loop", "0",
        "-y", output_path,
    ])

    seg_dur = min(duration_sec or total_dur, total_dur)
    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, seg_dur)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False


def image_to_video(image_path, output_path=None, duration_sec=5, fps=30,
                   width=None, height=None,
                   progress_callback=None, cancel_check=None):
    """
    Создаёт видео из одного изображения (статичный кадр).
    Можно использовать как лёгкий «гиф» — без звука, 1 кадр.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_path:
        base, _ext = os.path.splitext(image_path)
        output_path = f"{base}_vid.mp4"

    args = [
        "-loop", "1",
        "-i", image_path,
        "-t", str(duration_sec),
        "-r", str(fps),
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
    ]
    if width or height:
        scale = f"scale={width or -2}:{height or -2}"
        args.insert(-6, "-vf")
        args.insert(-6, scale)

    args.append(output_path)

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, duration_sec)
    if cancelled:
        if os.path.exists(output_path): os.remove(output_path)
        return None, True
    if rc != 0:
        if os.path.exists(output_path): os.remove(output_path)
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
    return output_path, False


def extract_frames(input_path, output_dir=None, interval=5,
                   format="png", width=None,
                   progress_callback=None, cancel_check=None):
    """
    Извлекает кадры каждые N секунд.
    Кадры сохраняются как frame_001.png, frame_002.png, ...
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg не найден")

    if not output_dir:
        base, _ext = os.path.splitext(input_path)
        output_dir = f"{base}_frames"
    os.makedirs(output_dir, exist_ok=True)

    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))

    vf = f"fps=1/{interval}"
    if width:
        vf += f",scale={width}:-1"

    output_pattern = os.path.join(output_dir, f"frame_%03d.{format}")

    args = [
        "-i", input_path,
        "-vf", vf,
        "-q:v", "2",
        "-y", output_pattern,
    ]

    rc, cancelled = run_ffmpeg(args, progress_callback, cancel_check, total_dur)
    if cancelled:
        return None, True
    if rc != 0:
        raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)

    # Считаем количество кадров
    files = sorted(f for f in os.listdir(output_dir) if f.endswith(f".{format}"))
    return output_dir, files, False
