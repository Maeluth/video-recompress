"""Конструктор обработки — замена enhance.py."""

import os
import tempfile
from .video import get_info
from .compress import compress
from .convert import change_fps
from .filters import apply_filters
from .upscale import upscale
from .filters import remove_artifacts
from .ffmpeg import find_ffmpeg, run_ffmpeg
import subprocess


def run_pipeline(input_path, output_path, steps, progress_callback=None, cancel_check=None):
    """
    Запускает конвейер обработки.
    steps: список dict с ключами:
        {"id": "fps", "enabled": True, "params": {...}, "ai": False}
    """
    if not os.path.isfile(input_path):
        raise FileNotFoundError(f"Файл не найден: {input_path}")

    if not output_path:
        base, ext = os.path.splitext(input_path)
        output_path = f"{base}_processed{ext or '.mp4'}"

    enabled = [s for s in steps if s.get("enabled", True)]
    if not enabled:
        raise ValueError("Включите хотя бы один шаг")

    total = len(enabled)
    current_path = input_path
    temp_files = []

    def _prog(pct, eta=""):
        if progress_callback:
            stage = enabled.index(step)

    try:
        for idx, step in enumerate(enabled):
            if cancel_check and cancel_check():
                return None, True

            sid = step.get("id")
            p = step.get("params", {})
            ai = step.get("ai", False)
            c = False  # ветки без ffmpeg-вызова (ops-нейро) не задают c
            is_last = (idx == len(enabled) - 1)

            # Прогресс этапа
            stage_base = int((idx / total) * 100)

            def stage_prog(pct, eta=""):
                if progress_callback:
                    overall = min(stage_base + int(pct / total), 99)
                    progress_callback(overall, eta)

            if is_last and sid == "compress":
                out_file = output_path
            else:
                fd, fp = tempfile.mkstemp(suffix=".mp4")
                os.close(fd)
                temp_files.append(fp)
                out_file = fp

            if sid == "restore_motion":
                # Адаптивный tmedian: радиус зависит от движения
                # Статика → r=2, норма → r=1, быстро → без обработки
                radius = p.get("radius", 2)
                if radius < 2:
                    # Простой tmedian для r=1
                    vf = f"tmedian=radius={radius}"
                else:
                    # Адаптивная цепочка: tmedian r=1 + r=2, маска по движению
                    vf = (
                        f"split=3[sm_a][sm_b][sm_c];"
                        f"[sm_a]tmedian=radius={radius - 1}[t_mild];"
                        f"[sm_b]tmedian=radius={radius}[t_strong];"
                        f"[sm_c]tblend=all_mode=difference,format=gray,"
                        f"lutyuv=y='if(lt(val\\,30)\\,0\\,if(lt(val\\,100)\\,128\\,255))'[mask];"
                        f"[t_mild][t_strong][mask]maskedmerge"
                    )

                args = [
                    "-i", current_path,
                    "-filter_complex", vf,
                    "-c:v", "libx264", "-crf", "18", "-preset", "fast",
                    "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", out_file,
                ]
                rc, c = run_ffmpeg(args, stage_prog, cancel_check, float(get_info(current_path).get("duration", 0)))
                if c: return None, True
                if rc != 0:
                    raise subprocess.CalledProcessError(rc, ["ffmpeg"] + args)
                current_path = out_file

            elif sid == "artifacts":
                strength = p.get("strength", "medium")
                current_path, c = remove_artifacts(
                    current_path, strength=strength,
                    output_path=out_file,
                    progress_callback=stage_prog,
                    cancel_check=cancel_check,
                )

            elif sid == "fps":
                tfps = p.get("target_fps", 60)
                from . import ai_tools as _ai
                if ai and _ai.engines_status().get("rife"):
                    # нейро-режим: RIFE + easing/hold через реестр ops
                    from . import ops as _ops
                    got, rep = _ops.op_interpolate(
                        current_path, out_file,
                        target_fps=int(tfps),
                        easing=p.get("easing", True),
                        ease_span=p.get("ease_span", 3),
                        ease_strength=p.get("ease_strength", 0.75),
                        hold_compact=p.get("hold_compact", True),
                        hold_min=p.get("hold_min", 3),
                        pre_denoise=p.get("pre_denoise", False),
                        budget="eco",
                        antiflicker=p.get("antiflicker", False),
                        progress=stage_prog, cancel_check=cancel_check)
                    if got is None:
                        return None, True
                    current_path = out_file
                else:
                    current_path, c = change_fps(
                        current_path, target_fps=tfps,
                        output_path=out_file,
                        progress_callback=stage_prog,
                        cancel_check=cancel_check,
                    )
                    if c:
                        return None, True

            elif sid == "denoise":
                level = p.get("level", "light")
                if ai:
                    level = "strong"  # nlmeans через filters? Нет, для nlmeans нужен отдельный подход
                current_path, c = apply_filters(
                    current_path, denoise=level, sharpen="off",
                    output_path=out_file,
                    progress_callback=stage_prog,
                    cancel_check=cancel_check,
                )

            elif sid == "sharpen":
                level = p.get("level", "light")
                current_path, c = apply_filters(
                    current_path, denoise="off", sharpen=level,
                    output_path=out_file,
                    progress_callback=stage_prog,
                    cancel_check=cancel_check,
                )

            elif sid == "upscale":
                scale_val = p.get("scale", 2.0)
                from . import ai_tools as _ai
                if ai and _ai.engines_status().get("esrgan"):
                    # нейро-апскейл Real-ESRGAN + blend (реестр ops)
                    from . import ops as _ops
                    got, rep = _ops.op_upscale(
                        current_path, out_file,
                        scale=int(scale_val) if float(scale_val) == int(scale_val) else 2,
                        model=p.get("model", "realesr-animevideov3"),
                        detail_keep=p.get("keep", 45),
                        progress=stage_prog, cancel_check=cancel_check)
                    if got is None:
                        return None, True
                    current_path = out_file
                else:
                    mode = "enhanced" if ai else "fast"
                    current_path, c = upscale(
                        current_path, scale=scale_val, mode=mode,
                        output_path=out_file,
                        progress_callback=stage_prog,
                        cancel_check=cancel_check,
                    )

            elif sid == "line_clean":
                from . import ops as _ops
                got, rep = _ops.op_line_clean(
                    current_path, out_file,
                    progress=stage_prog, cancel_check=cancel_check)
                if got is None:
                    return None, True
                current_path = out_file

            elif sid == "color":
                current_path, c = apply_filters(
                    current_path,
                    brightness=p.get("brightness"),
                    contrast=p.get("contrast"),
                    saturation=p.get("saturation"),
                    output_path=out_file,
                    progress_callback=stage_prog,
                    cancel_check=cancel_check,
                )

            elif sid == "compress":
                preset = p.get("preset", "balanced")
                current_path, c = compress(
                    current_path, preset=preset,
                    output_path=out_file,
                    progress_callback=stage_prog,
                    cancel_check=cancel_check,
                )

            elif sid == "autocheck":
                # Последний шаг после сжатия (уже применённого ранее)
                threshold = p.get("threshold", 38)
                if progress_callback:
                    progress_callback(95, "Проверка качества...")

                # Быстрый PSNR на ключевых кадрах
                psnr_ok = _quick_psnr_check(input_path, current_path, threshold)
                if not psnr_ok:
                    if progress_callback:
                        progress_callback(97, "Авто-исправление...")
                    # Дополнительный sharpen
                    fd, fp = tempfile.mkstemp(suffix=".mp4")
                    os.close(fd)
                    temp_files.append(fp)
                    fixed, c = apply_filters(
                        current_path, sharpen="light",
                        output_path=fp,
                        progress_callback=lambda p, e: progress_callback(98, f"Исправление... {e}") if progress_callback else None,
                        cancel_check=cancel_check,
                    )
                    if not c:
                        current_path = fixed
                        # Переименовываем в выходной файл
                        if os.path.exists(output_path):
                            os.remove(output_path)
                        os.rename(current_path, output_path)
                        current_path = output_path
                if progress_callback:
                    progress_callback(100, "Готово!")
                continue  # не обновляем out_file

            else:
                continue

            if c:
                return None, True
            current_path = out_file or current_path

        # Гарантируем что выходной файл существует
        import shutil
        if current_path != output_path and os.path.exists(current_path):
            try:
                shutil.copy2(current_path, output_path)
            except Exception:
                pass
        elif current_path != output_path and not os.path.exists(current_path):
            raise RuntimeError(f"Последний шаг не создал выходной файл: {current_path}")

        if not os.path.exists(output_path):
            raise RuntimeError(f"Выходной файл не создан: {output_path}")

        from .video import is_valid_video
        if not is_valid_video(output_path, min_size_kb=50):
            sz = os.path.getsize(output_path) if os.path.exists(output_path) else 0
            raise RuntimeError(f"Выходной файл повреждён или пуст ({sz} байт): {output_path}")

        return output_path, False

    finally:
        for fp in temp_files:
            if os.path.exists(fp):
                try: os.remove(fp)
                except OSError: pass


def _quick_psnr_check(orig_path, comp_path, threshold_db=38):
    """Быстрая проверка PSNR — True если качество ОК."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return True  # не можем проверить — считаем что ОК

    import re
    try:
        proc = subprocess.Popen(
            [ffmpeg, "-hide_banner", "-i", orig_path, "-i", comp_path,
             "-lavfi", "[0:v][1:v]psnr", "-f", "null", "NUL"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        out = ""
        for line in proc.stderr:
            if "PSNR" in line and "average" in line:
                out = line
                break
        proc.wait(timeout=60)

        m = re.search(r"average:([\d.]+)", out)
        if m:
            avg = float(m.group(1))
            return avg >= threshold_db
    except Exception:
        pass
    return True  # не удалось проверить — ОК
