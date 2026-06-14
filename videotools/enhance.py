"""Улучшение видео: FPS → фильтры → сжатие (единый пайплайн)."""

import os
import tempfile
import subprocess
from .video import get_info
from .convert import change_fps
from .filters import apply_filters
from .compress import compress


def enhance(input_path, output_path=None,
            fps_mode="off", custom_fps=None,
            denoise="light", sharpen="light",
            compress_preset="balanced",
            progress_callback=None, cancel_check=None):
    """
    3-этапное улучшение:
    1. Увеличение FPS (интерполяция) — если fps_mode != "off"
    2. Denoise + sharpen
    3. Сжатие (balanced по умолчанию)

    fps_mode:
      "off"    — без изменения FPS
      "auto"   — 2× от исходного (30→60, 60→120)
      "custom" — использовать custom_fps
    """
    if not os.path.isfile(input_path):
        raise FileNotFoundError(f"Файл не найден: {input_path}")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_enhanced{ext or '.mp4'}"

    if os.path.abspath(input_path) == os.path.abspath(output_path):
        raise ValueError("Выходной файл совпадает с исходным")

    info = get_info(input_path)
    src_fps = int(float(info.get("fps", 30)))
    total_stages = 1
    if fps_mode != "off":
        total_stages = 3
    elif denoise != "off" or sharpen != "off":
        total_stages = 2
    # Если только сжатие — это просто compress(), но вызывать enhance ради этого не будут

    current_path = input_path
    temp_files = []
    stage = 0

    def _progress(pct, _eta=""):
        if progress_callback:
            overall = int((stage * 100 + pct) / total_stages)
            progress_callback(overall, _eta)

    def _check():
        return cancel_check() if cancel_check else False

    try:
        # --- Этап 1: FPS ---
        if fps_mode != "off":
            stage = 0
            if progress_callback:
                progress_callback(0, "Увеличение FPS...")

            if fps_mode == "auto":
                target_fps = src_fps * 2
            elif fps_mode == "custom" and custom_fps:
                target_fps = custom_fps
            else:
                target_fps = None

            if target_fps and target_fps > src_fps:
                fd, fp = tempfile.mkstemp(suffix=".mp4")
                os.close(fd)
                temp_files.append(fp)

                out, cancelled = change_fps(
                    current_path, target_fps=target_fps,
                    output_path=fp,
                    progress_callback=_progress,
                    cancel_check=_check,
                )
                if cancelled:
                    return None, True
                current_path = out
            else:
                # FPS не меняется (target <= src)
                pass

        # --- Этап 2: Фильтры ---
        if denoise != "off" or sharpen != "off":
            stage = 1 if fps_mode != "off" else 0
            if progress_callback:
                progress_callback(stage * 100 // total_stages, "Фильтры...")

            fd, fp = tempfile.mkstemp(suffix=".mp4")
            os.close(fd)
            temp_files.append(fp)

            out, cancelled = apply_filters(
                current_path,
                denoise=denoise,
                sharpen=sharpen,
                preset=compress_preset,
                output_path=fp,
                progress_callback=_progress,
                cancel_check=_check,
            )
            if cancelled:
                return None, True
            current_path = out

        # --- Этап 3: Сжатие ---
        stage = total_stages - 1
        if progress_callback:
            progress_callback(stage * 100 // total_stages, "Сжатие...")

        out, cancelled = compress(
            current_path,
            preset=compress_preset,
            output_path=output_path,
            progress_callback=_progress,
            cancel_check=_check,
        )
        if cancelled:
            return None, True

        return out, False

    finally:
        # Чистим временные файлы
        for fp in temp_files:
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass
