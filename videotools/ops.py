# -*- coding: utf-8 -*-
"""
ops.py — слой операций (DESIGN.md, закон 1): каждая операция самостоятельна,
«файлы вошёл -> файл вышел», без каких-либо скрытых зависимостей от других
операций.

neural_restore (вкладка «Нейро») = готовый рецепт из этих стадий; но любую
операцию можно вызвать одну — из CLI, очереди или будущего конструктора
рецептов (этап B).
"""
import os
import shutil
import subprocess
import tempfile

from .ffmpeg import find_ffmpeg

from .video import get_info
from .motion import analyze_video
from . import neural
from . import ai_tools
from .ai_tools import rife_pair
from .neural import (extract_frames, assemble_frames, _frame_paths,
                     _light_temporal, build_plan, execute_interpolation,
                     apply_upscale, apply_polish)

# рекомендуемый порядок (физика, не догма — см. warn_order)
ORDER = ["denoise", "interpolate", "upscale", "line_clean"]

# Паспорт цены, мс/кадр: (GPU 4090, ноутбучный iGPU/CPU). Замеры сессии
# 2026-12: RIFE 800px GPU ~0.05c, iGPU ~1.2c; ESRGAN anime-x4 GPU ~2.3c,
# iGPU(ncnn) ~43c; ffmpeg-цепочки на iGPU масштабируются с пикселями.
COST = {
    # (мс/кадр GPU, мс/кадр ноутбук); для картинок/звука ~= на весь файл
    "denoise":     (20,   150),
    "interpolate": (50,  1200),
    "upscale":     (2300, 43000),
    "line_clean":  (40,   350),
    "deband":      (10,    80),
    "deflicker":   (15,   120),
    "color_pop":   (12,   100),
    "crop_black":  (10,    90),
    "smooth_holds": (30,   900),
    "image_enhance":    (2300, 90000),
    "image_clean":      (300,  3000),
    "image_levels":     (5,    40),
    "image_binarize":   (30,   250),
    "image_crop_border": (20,  150),
    # цена генерации ~квадратична по пикселям: 384^2=37c, 512^2=362с,
    # 512x768=1050c на Iris Xe (загрузка модели включена в каждый вызов)
    "generate_image":   (3000, 240000),
    "audio_denoise":    (20,   90),
    "audio_declip":     (30,  140),
    "audio_eq":         (15,   70),
    "audio_normalize":  (120,  600),
}


def recipe_cost(steps, n_frames):
    """-> (секунды на GPU, секунд на ноутбуке) для рецепта."""
    g = l = 0.0
    for st in steps:
        c = COST.get(st.get("op"), (0, 0))
        g += c[0] * n_frames / 1000.0
        l += c[1] * n_frames / 1000.0
    return g, l


def warn_order(seq):
    """Предупреждения о спорных порядках. Не запреты: комбинирование свободно."""
    w = []
    if "upscale" in seq and "interpolate" in seq:
        if seq.index("upscale") < seq.index("interpolate"):
            w.append("апскейл перед интерполяцией: обработка кадров, которые "
                     "интерполятор часть создаст заново — дороже и может усилить "
                     "артефакты вставки")
    if "denoise" in seq and "interpolate" in seq:
        if seq.index("denoise") > seq.index("interpolate"):
            w.append("денойз после интерполяции: шум мешал угадывать движение "
                     "на входе — инбеты могли унаследовать дрожь")
    return w


def _open_log(on_log):
    return on_log if on_log else (lambda m: None)


def _factor_for(target_fps, src_fps):
    f = max(1, round((target_fps or src_fps * 2) / max(src_fps, 1e-6)))
    return 1 if f <= 1 else (2 if f <= 2 else (4 if f <= 4 else 8))


# ---------------------------------------------------------------------------
# операции
# ---------------------------------------------------------------------------

def op_denoise(src, dst, strength=None, on_log=None, progress=None,
               cancel_check=None):
    """Лёгкий временной денойз alone (без интерполяции/апскейла)."""
    log = _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    info = get_info(src)
    fps = float(info.get("fps") or 30) or 30
    wd = tempfile.mkdtemp(prefix="op_denoise_")
    try:
        prog(5, "извлечение кадров")
        fdir = os.path.join(wd, "frames")
        extract_frames(src, fdir)
        prog(25, "денойз")
        paths, w = _light_temporal(fdir, wd)
        if w:
            log("[!] " + w)
        if not paths:
            raise RuntimeError("денойз не вернул кадров")
        out_dir = os.path.join(wd, "renum")
        os.makedirs(out_dir, exist_ok=True)
        for i, p in enumerate(paths, 1):
            shutil.copy2(p, os.path.join(out_dir, f"frame_{i:04d}.png"))
        prog(80, "сборка")
        assemble_frames(out_dir, dst, fps)
        prog(100, "готово")
        return dst, f"denoise: {len(paths)} кадров @ {fps:.1f} fps"
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def op_interpolate(src, dst, target_fps=48, easing=True, ease_span=3,
                   ease_strength=0.75, hold_compact=True, hold_min=3,
                   pre_denoise=True, budget="eco", cloud_ready=None,
                   prompt="", antiflicker=False, on_log=None, progress=None,
                   cancel_check=None):
    """Интерполяция движения: анализ -> план (холды/easing/маршруты) -> RIFE.
    Отдельная операция: апскейл/полинг не трогает."""
    log = _open_log(on_log)
    if cloud_ready is None:
        from . import cloud_flf2v
        cloud_ready = cloud_flf2v.is_configured() and budget != "eco"
    info = get_info(src)
    src_fps = float(info.get("fps") or 30) or 30
    engines = ai_tools.engines_status()
    wd = tempfile.mkdtemp(prefix="op_interp_")
    try:
        fdir = os.path.join(wd, "frames")
        extract_frames(src, fdir)
        raw = _frame_paths(fdir)
        if not raw:
            raise RuntimeError("Нет кадров")
        analysis = analyze_video(src, progress_callback=None,
                                 cancel_check=cancel_check)
        plan = build_plan(info, analysis, float(target_fps),
                          _factor_for(target_fps, src_fps), src_fps,
                          easing=easing, ease_span=ease_span,
                          ease_strength=ease_strength,
                          hold_compact=hold_compact, hold_min=hold_min,
                          budget=budget, cloud_ready=cloud_ready,
                          log=log)
        frames = raw
        if pre_denoise:
            frames, w = _light_temporal(fdir, wd)
            if w:
                log("[!] " + w)
        res = execute_interpolation(frames, plan, wd, engines, prompt=prompt,
                                    tta=antiflicker, log=log, prog=progress,
                                    cancel_check=cancel_check)
        if res is None:
            return None, "отменено"
        out_dir, n, stats = res
        assemble_frames(out_dir, dst, plan["out_fps"])
        return dst, (f"interpolate: {len(raw)} -> {n} кадров @ "
                     f"{plan['out_fps']:.0f} fps, RIFE-мидов: {stats['rife_calls']}")
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def op_upscale(src, dst, scale=2, model="realesr-animevideov3",
               detail_keep=45, on_log=None, progress=None, cancel_check=None):
    """Нейро-апскейл всех кадров + blend оригинала. Частоту/темп не меняет."""
    log = _open_log(on_log)
    engines = ai_tools.engines_status()
    if not engines.get("esrgan"):
        raise RuntimeError("Real-ESRGAN не установлен (вкладка Нейро -> движки)")
    info = get_info(src)
    fps = float(info.get("fps") or 30) or 30
    wd = tempfile.mkdtemp(prefix="op_upscale_")
    try:
        fdir = os.path.join(wd, "frames")
        extract_frames(src, fdir)
        out_dir, n, done = apply_upscale(
            fdir, wd, scale=scale, model=model, detail_keep=detail_keep,
            log=log, prog=progress)
        if not done:
            raise RuntimeError("апскейл не дал результата")
        assemble_frames(out_dir, dst, fps)
        return dst, f"upscale: {n} кадров x{scale} ({model}), keep {detail_keep}%"
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def op_smooth_holds(src, dst, thresh=1.7, max_jump=55, max_span=70,
                     on_log=None, progress=None, cancel_check=None):
    """Микропаузы -> медленный дрейф. Находит стояния дублей в ГОТОВОМ
    видео и перевязывает их RIFE-морфом между состояниями до/после
    (ease-кривая), хвост затухает, но не замирает. Склейки не трогает."""
    import shutil
    import tempfile
    import numpy as np
    from PIL import Image
    from .video import get_info
    from .ffmpeg import find_ffmpeg
    from .neural import extract_frames, assemble_frames
    log = _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    info = get_info(src)
    out_fps = float(info.get("fps") or 60) or 60
    wd = tempfile.mkdtemp(prefix="sholds_")
    try:
        prog(5, "расчёт движения...")
        fdir = os.path.join(wd, "f")
        extract_frames(src, fdir)
        files = _frame_paths(fdir)
        n = len(files)
        if n < 4:
            shutil.copy2(src, dst)
            return dst, "smooth_holds: кадров слишком мало"
        arr = np.stack([np.asarray(Image.open(f).convert("L"), np.int16)
                        .astype(np.float32) for f in files])
        d = np.abs(arr[1:] - arr[:-1]).mean(axis=(1, 2))
        modified = 0
        i = 0
        while i < len(d):
            if cancel_check and cancel_check():
                return None, "отменено"
            if d[i] < thresh:
                j = i
                while j < len(d) and d[j] < thresh:
                    j += 1
                run_len = j - i
                if run_len >= 2:
                    prev_idx, next_idx = i, j + 1
                    tail = next_idx >= n
                    if not tail:
                        span = next_idx - prev_idx
                        jump = float(np.abs(arr[prev_idx]
                                            - arr[next_idx]).mean())
                        inner = float(d[i:j].max())
                        if (inner < thresh and span <= max_span
                                and jump <= max_jump):
                            for k in range(i + 1, next_idx):
                                x = ((k - prev_idx) / float(span))
                                x = x * x * (3 - 2 * x)
                                if 0.02 <= x <= 0.98:
                                    rife_pair(files[prev_idx], files[next_idx],
                                              files[k], t=x)
                                    modified += 1
                    else:
                        last = n - 1
                        if last > prev_idx:
                            for k in range(i + 1, last + 1):
                                x = (k - prev_idx) / float(last - prev_idx)
                                xe = 1 - (1 - x) ** 3
                                if xe < 0.99:
                                    rife_pair(files[prev_idx], files[last],
                                              files[k], t=max(0.02, xe))
                                    modified += 1
                i = j + 1
            else:
                i += 1
        log("smooth_holds: дрейфом заменено %d кадров" % modified)
        prog(90, "сборка...")
        assemble_frames(fdir, dst, out_fps)
        return dst, "smooth_holds: %d кадров -> дрейф (%.0f fps)" % (
            modified, out_fps)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def _vf_pass(src, dst, vf, label, on_log=None, progress=None,
             cancel_check=None, crf=17):
    """Однопроходная ffmpeg-фильтроперация: качество-страховка crf17, звук copy."""
    import subprocess
    from .ffmpeg import find_ffmpeg
    _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    ff = find_ffmpeg()
    prog(5, label)
    # pix_fmt строго 420: фильтры (normalize/eq) умеют выводить gbrp,
    # и libx264 без явного указания пишет High 4:4:4 — такой mp4
    # аппаратный декодер Windows не открывает (0x80004005)
    base = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
            "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-profile:v", "high"]
    r = subprocess.run(base + ["-c:a", "copy", "-movflags", "+faststart", dst],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        # кодек звука не дружит с контейнером — перекодируем aac
        r = subprocess.run(base + ["-c:a", "aac", "-b:a", "192k",
                                   "-movflags", "+faststart", dst],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    prog(100, "готово")
    if r.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) < 1000:
        if os.path.exists(dst):
            os.remove(dst)
        raise RuntimeError(label + ": " + (r.stderr or "")[:300])
    return dst, label


def op_deband(src, dst, on_log=None, progress=None, cancel_check=None):
    return _vf_pass(src, dst, "deband=1thr=0.02:2thr=0.02:3thr=0.02:4thr=0.02",
                    "deband (ступени градиентов сглажены)", on_log, progress,
                    cancel_check)


def op_deflicker(src, dst, size=10, on_log=None, progress=None,
                 cancel_check=None):
    return _vf_pass(src, dst, "deflicker=mode=pm:size=%d" % int(size),
                    "deflicker (мерцание яркости уравнено)", on_log, progress,
                    cancel_check)


def op_color_pop(src, dst, sat=1.12, on_log=None, progress=None,
                 cancel_check=None):
    return _vf_pass(src, dst,
                    "normalize=strength=0.5,eq=saturation=%.2f" % float(sat),
                    "color_pop (свет ровный, цвет сочнее)", on_log, progress,
                    cancel_check)


def op_crop_black(src, dst, margin=16, on_log=None, progress=None,
                  cancel_check=None):
    """Найти и отрезать чёрные поля (cropdetect по 120 кадрам)."""
    import re
    import subprocess
    from .ffmpeg import find_ffmpeg
    log = _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    ff = find_ffmpeg()
    prog(5, "ищем поля...")
    r = subprocess.run([ff, "-hide_banner", "-i", src, "-map", "v:0",
                        "-vf", "cropdetect=24:16:0", "-frames:v", "120",
                        "-an", "-f", "null", "-"],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    crops = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr or "")
    info = get_info(src)
    W, H = int(info.get("width") or 0), int(info.get("height") or 0)
    if not crops or not W:
        shutil.copy2(src, dst)
        return dst, "crop_black: не измерено, оставлен оригинал"
    # медианный кадр: самый частый вариант
    from collections import Counter
    w, h, x, y = max(Counter(crops).items(), key=lambda kv: kv[1])[0]
    w, h, x, y = int(w), int(h), int(x), int(y)
    if W - w < margin and H - h < margin:
        shutil.copy2(src, dst)
        log("поля %dx%d не заметны - без изменений" % (W - w, H - h))
        return dst, "crop_black: полей нет"
    if w < 0.7 * W or h < 0.7 * H:
        # тёмное содержимое обмануло cropdetect - страшно, не режем
        shutil.copy2(src, dst)
        log("cropdetect предложил %dx%d из %dx%d - слишком агрессивно, "
            "оставляем" % (w, h, W, H))
        return dst, "crop_black: отказ от обрезки (тёмный кадр)"
    prog(40, "обрезаю %dx%d+%d+%d" % (w, h, x, y))
    return _vf_pass(src, dst, "crop=%d:%d:%d:%d" % (w, h, x, y),
                    "crop_black (%d,%d -> %dx%d)" % (W, H, w, h),
                    on_log, progress, cancel_check)


def op_line_clean(src, dst, on_log=None, progress=None, cancel_check=None):
    """Чистка линий без роста пикселей: bilateral+deband+cas. Флэт-арт друг."""
    _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    info = get_info(src)
    fps = float(info.get("fps") or 30) or 30
    wd = tempfile.mkdtemp(prefix="op_lclean_")
    try:
        prog(5, "извлечение кадров")
        fdir = os.path.join(wd, "frames")
        extract_frames(src, fdir)
        n = len(_frame_paths(fdir))
        prog(30, "фильтр-цепочка")
        pol = apply_polish(fdir, wd, fps, esrgan_done=True, line_clean=True,
                           n_frames=n)
        prog(80, "сборка")
        assemble_frames(pol, dst, fps)
        prog(100, "готово")
        return dst, f"line_clean: {n} кадров (разрешение без изменений)"
    finally:
        shutil.rmtree(wd, ignore_errors=True)


# ---------------------------------------------------------------------------
# реестр (для CLI/конструктора/советника — этап B) + чужие домены
# ---------------------------------------------------------------------------

def _img_enhance_shim(src, dst, scale=2, model=None, detail_keep=45,
                      on_log=None, progress=None, cancel_check=None):
    from .imgops import image_enhance
    return image_enhance(src, dst, scale=scale, model=model,
                         detail_keep=detail_keep, on_log=on_log,
                         progress=progress, cancel_check=cancel_check)


def _img_clean_shim(src, dst, on_log=None, progress=None, cancel_check=None):
    from .imgops import image_clean
    return image_clean(src, dst, on_log=on_log, progress=progress,
                       cancel_check=cancel_check)


def _gen_img_shim(src, dst, prompt="", ref=None, width=512, height=512,
                  steps=20, seed=-1, strength=0.6, negative="",
                  on_log=None, progress=None, cancel_check=None):
    from .imgops import generate_image
    if ref and not os.path.isfile(ref):
        raise FileNotFoundError(ref)
    return generate_image(prompt, dst, ref=ref, width=width, height=height,
                          steps=steps, seed=seed, strength=strength,
                          negative=negative, on_log=on_log, progress=progress,
                          cancel_check=cancel_check)


def _img_levels_shim(src, dst, cutoff=1, on_log=None, progress=None,
                     cancel_check=None):
    from .imgops import image_levels
    return image_levels(src, dst, cutoff=cutoff, on_log=on_log,
                        progress=progress, cancel_check=cancel_check)


def _img_bin_shim(src, dst, thresh=-1, on_log=None, progress=None,
                  cancel_check=None):
    from .imgops import image_binarize
    return image_binarize(src, dst, thresh=thresh, on_log=on_log,
                          progress=progress, cancel_check=cancel_check)


def _img_crop_shim(src, dst, tol=12, pad=8, on_log=None, progress=None,
                   cancel_check=None):
    from .imgops import image_crop_border
    return image_crop_border(src, dst, tol=tol, pad=pad, on_log=on_log,
                             progress=progress, cancel_check=cancel_check)


def _audio_declip_shim(src, dst, on_log=None, progress=None,
                       cancel_check=None):
    from .audio import audio_declip
    return audio_declip(src, dst, on_log=on_log, progress=progress,
                        cancel_check=cancel_check)


_EQ_PRESETS = {
    "voice":   [0, 0, -2, -3, -1, 2, 3, 2, 0],     # разборчивость речи
    "podcast": [0, -1, -2, 0, 1, 2, 2, 1, 0],      # тёплый подкаст
    "bass":    [6, 4, 2, 0, 0, -1, -2, -2, -3],    # качаем низ
    "thin_fix":[4, 3, 1, 0, 0, 0, -1, -2, -3],     # тонкий звук -> тело
}


def _audio_eq_shim(src, dst, preset="voice", on_log=None, progress=None,
                   cancel_check=None):
    from .audio import process_audio
    eq = _EQ_PRESETS.get(preset)
    if eq is None:
        raise RuntimeError("нет такого эквалайзер-пресета: " + preset)
    out, c = process_audio(src, output_path=dst, eq=list(eq),
                           progress_callback=progress,
                           cancel_check=cancel_check)
    return out, "audio_eq (%s)" % preset


def _audio_dn_shim(src, dst, strength="medium", on_log=None, progress=None,
                   cancel_check=None):
    from .audio import audio_denoise_standalone
    return audio_denoise_standalone(src, dst, strength=strength, on_log=on_log,
                                    progress=progress, cancel_check=cancel_check)


def _audio_norm_shim(src, dst, target_i=-16.0, on_log=None, progress=None,
                     cancel_check=None):
    from .audio import audio_normalize_auto
    return audio_normalize_auto(src, dst, target_i=target_i, on_log=on_log,
                                progress=progress, cancel_check=cancel_check)

OPS = {
    "denoise": dict(title="Временной денойз", fn=op_denoise,
                    needs="ffmpeg",
                    desc="Убирает дрожь/шум между кадрами, темп не меняет"),
    "interpolate": dict(title="Интерполяция движения", fn=op_interpolate,
                        needs="rife",
                        desc="RIFE + сплайн скорости + сжатие пауз: частота вверх, "
                             "темп сохранён"),
    "upscale": dict(title="Нейро-апскейл", fn=op_upscale,
                    needs="esrgan",
                    desc="Real-ESRGAN по всем кадрам + blend оригинала "
                         "(осторожно с флэт-графикой!)"),
    "line_clean": dict(title="Чистка линий", fn=op_line_clean,
                       needs="ffmpeg",
                       desc="bilateral+deband+cas: ровные линии без роста "
                            "пикселей — выбор для флэт-арти"),
    "image_enhance": dict(title="Нейро-картинка", fn=_img_enhance_shim,
                          needs="esrgan", domain="image",
                          desc="Real-ESRGAN к фото/картинке + blend оригинала"),
    "image_clean": dict(title="Чистка картинки", fn=_img_clean_shim,
                        needs="ffmpeg", domain="image",
                        desc="выровнять линии на изображении без роста"),
    "generate_image": dict(title="Картинка из текста", fn=_gen_img_shim,
                           needs="sd", domain="image",
                           desc="промт -> картинка; +референс -> вариация "
                                "(stable-diffusion.cpp, Vulkan, локально)"),
    "deband": dict(title="Убрать ступени", fn=op_deband, needs="ffmpeg",
                   domain="video",
                   desc="deband: Bands на градиентах (небо/фоны/заливки)"),
    "deflicker": dict(title="Убрать мерцание", fn=op_deflicker,
                      needs="ffmpeg", domain="video",
                      desc="deflicker: скачки яркости между кадрами (слайды, старое)"),
    "color_pop": dict(title="Цвет оживить", fn=op_color_pop, needs="ffmpeg",
                      domain="video",
                      desc="normalize+eq: тусклое видео -> ровный свет и цвет"),
    "smooth_holds": dict(title="Паузы в дрейф", fn=op_smooth_holds,
                         needs="rife", domain="video",
                         desc="мёртвые стояния дублей превращает в медленный "
                              "живой дрейф; хвост затухает, не замирая"),
    "crop_black": dict(title="Отрезать поля", fn=op_crop_black,
                       needs="ffmpeg", domain="video",
                       desc="авто-обрезка чёрных полос (cropdetect)"),
    "image_levels": dict(title="Вытянуть свет", fn=_img_levels_shim,
                         needs="none", domain="image",
                         desc="авто-равнение гистограммы: тусклое фото -> живое"),
    "image_binarize": dict(title="Скан в ч/б", fn=_img_bin_shim,
                           needs="none", domain="image",
                           desc="порог Оцу: документ/фото текста -> чистый ч/б"),
    "image_crop_border": dict(title="Отрезать поля", fn=_img_crop_shim,
                              needs="none", domain="image",
                              desc="снять ровный фон по краям (сканы/скрины)"),
    "audio_declip": dict(title="Убрать треск клиппинга", fn=_audio_declip_shim,
                         needs="ffmpeg", domain="audio",
                         desc="adeclip: чинит порезанные на пиках записи"),
    "audio_eq": dict(title="Эквалайзер-пресет", fn=_audio_eq_shim,
                     needs="ffmpeg", domain="audio",
                     desc="voice/podcast/bass/thin_fix - 9 полос под задачу"),
    "audio_denoise": dict(title="Убрать шум в звуке", fn=_audio_dn_shim,
                          needs="ffmpeg", domain="audio",
                          desc="afftdn light/medium/strong, видео не трогает"),
    "audio_normalize": dict(title="Громкость в норму", fn=_audio_norm_shim,
                            needs="ffmpeg", domain="audio",
                            desc="двухпроходный loudnorm (видео или аудио), "
                                 "цель обычно -16 LUFS"),
}

for _k in ("denoise", "interpolate", "upscale", "line_clean"):
    OPS[_k].setdefault("domain", "video")


# ---------------------------------------------------------------------------
# исполнитель рецептов (этап B): рецепт = список шагов, исполняется подряд,
# прогресс делится между шагами, отмена проверяется между шагами.
# ---------------------------------------------------------------------------

def run_recipe(src, dst, steps, on_log=None, progress=None, cancel_check=None):
    """steps: [{"op": id, "params": {...}, "why": "..."}] или {"steps":[...]}"""
    if isinstance(steps, dict):
        steps = steps.get("steps", [])
    log = _open_log(on_log)
    prog = progress or (lambda p, m="": None)
    if not steps:
        shutil.copy2(src, dst)
        log("рецепт пуст — файл скопирован без изменений")
        return dst, "пустой рецепт (копия)"
    warns = warn_order([s.get("op") for s in steps])
    for w in warns:
        log("[!] порядок: " + w)
    wd = tempfile.mkdtemp(prefix="vt_recipe_")
    reports = []
    try:
        cur = src
        last = len(steps) - 1
        for si, st in enumerate(steps):
            if cancel_check and cancel_check():
                return None, "отменено"
            oid = st.get("op")
            entry = OPS.get(oid)
            if not entry:
                raise ValueError("неизвестная операция в рецепте: %r" % oid)
            log(f"[{si+1}/{len(steps)}] {entry['title']}"
                + (f" — {st['why']}" if st.get("why") else ""))
            p0 = 96.0 * si / len(steps)
            p1 = 96.0 * (si + 1) / len(steps)

            def _sub(p, m="", _a=p0, _b=p1, _t=entry["title"]):
                prog(_a + max(0.0, min(100.0, p)) / 100.0 * (_b - _a),
                     f"{_t}: {m}")

            kw = {k: v for k, v in st.items() if k not in ("op", "why", "params")}
            kw.update(st.get("params") or {})
            if si == last:
                same = os.path.abspath(dst) == os.path.abspath(src)
                out = os.path.join(wd, "final.mp4") if same else dst
            else:
                sfx = ".png" if DOMAINS.get(oid) == "image" else ".mp4"
                out = os.path.join(wd, f"step{si}{sfx}")
            got, rep = entry["fn"](cur, out, on_log=log, progress=_sub,
                                   cancel_check=cancel_check, **kw)
            if got is None:
                return None, rep or "отменено"
            reports.append(rep)
            cur = got
            # закон ящика: операции не должны тайком терять звук.
            # видеопроизводные шаги (interpolate/line_clean/...) собирают
            # видео из кадров — аудио оригинала возвращаем ремуксом.
            if (oid in ("interpolate", "line_clean", "upscale", "denoise",
                        "deband", "deflicker", "color_pop", "crop_black",
                        "smooth_holds")
                    and cur.lower().endswith((".mp4", ".mkv", ".mov", ".webm"))
                    and cur != src):
                try:
                    from .audio import _has_audio
                    if _has_audio(src) and not _has_audio(cur):
                        fixed = cur + ".aud.mp4"
                        subprocess.run(
                            [find_ffmpeg(), "-hide_banner", "-loglevel",
                             "error", "-y", "-i", cur, "-i", src,
                             "-map", "0:v:0", "-map", "1:a:0",
                             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                             "-af", "aresample=async=1", fixed],
                            capture_output=True)
                        if os.path.exists(fixed) and os.path.getsize(fixed) > 1000:
                            os.replace(fixed, cur)
                            log("аудио оригинала возвращено (ремукс)")
                except Exception:
                    pass
        if os.path.abspath(cur) != os.path.abspath(dst):
            shutil.copy2(cur, dst)
            cur = dst
        return cur, "\n".join(reports)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


# домены для интерфейсов
DOMAINS = {k: v.get('domain', 'video') for k, v in OPS.items()}
