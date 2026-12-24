# -*- coding: utf-8 -*-
"""
advisor.py — локальный «эксперт-советник»: смотрит видео и выписывает
настройки восстановления так, как сделал бы человек, разбирающий кадры.

Принципы:
  * детерминированность: метрики -> правила, никаких чёрных ящиков;
  * объяснимость: каждое решение сопровождается строкой «почему»;
  * «не навреди»: хороший источник получает минимум вмешательства.

Данные: get_info + motion.analyze_video + два дешёвых пробатора по сэмплам
(плоскостность заливок, резкость) — всё считает CPU за секунды.
"""
import os
import shutil
import subprocess
import tempfile

import numpy as np

from .video import get_info
from .ffmpeg import find_ffmpeg


# ---------------------------------------------------------------------------
# пробаторы по нескольким кадрам
# ---------------------------------------------------------------------------

def _sample_frames(path, n=4, size=160):
    """n均匀ных по времени кадров -> list[np (h,w,3) int16]."""
    ff = find_ffmpeg()
    info = get_info(path)
    dur = float(info.get("duration") or 0) or 1.0
    out = []
    wd = tempfile.mkdtemp(prefix="adv_")
    try:
        for i in range(n):
            t = dur * (i + 0.5) / n
            p = os.path.join(wd, f"s{i}.png")
            r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                                "-ss", f"{t:.3f}", "-i", path,
                                "-frames:v", "1", "-vf", f"scale={size}:-2", p],
                               capture_output=True)
            if r.returncode == 0 and os.path.isfile(p):
                from PIL import Image
                out.append(np.asarray(Image.open(p).convert("RGB")).astype(np.int16))
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    return out


def flatness(path):
    """0..1: доля пикселей, закрытых ТОП-64 квантованными цветами.
    Плоская графика: 0.6-0.95. Фото/градации: 0.1-0.35. Устойчиво к шуму
    сжатия (в отличие от подсчёта числа уникальных цветов)."""
    fr = _sample_frames(path, n=3)
    if not fr:
        return 0.5
    vals = []
    for a in fr:
        q = (a >> 3).astype(np.int32)                    # 15-битный квант
        lin = (q[:, :, 0] << 10) | (q[:, :, 1] << 5) | q[:, :, 2]
        counts = np.bincount(lin.ravel())
        counts = np.sort(counts)[::-1]
        vals.append(float(counts[:64].sum()) / lin.size)
    return float(np.clip(np.mean(vals), 0.0, 1.0))


def sharpness(path):
    """0..1: Лапласиан на нормированной яркости.
    <0.35 — мыло (апскейл есть что вытягивать); >0.8 — и так резко."""
    fr = _sample_frames(path, n=3, size=240)
    if not fr:
        return 0.5
    sc = []
    for a in fr:
        g = a.mean(axis=2).astype(np.float32)
        lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1]
               + g[1:-1, :-2] + g[1:-1, 2:])
        m = float(g.max() - g.min()) or 1.0
        sc.append(np.var(lap) / (m * m) * 40.0)          # эмпирическая нормировка
    return float(np.clip(np.median(sc), 0.0, 1.0))


# ---------------------------------------------------------------------------
# сигналы из анализа
# ---------------------------------------------------------------------------

def _signals(info, analysis):
    n = len(analysis) or 1
    s = {}
    s["vfr"] = info.get("vfr") in ("1", 1, True)
    s["src_fps"] = float(info.get("fps") or 0)
    s["w"] = int(info.get("width") or 0)
    s["h"] = int(info.get("height") or 0)

    classes = [r.get("class") for r in analysis]
    s["static_share"] = classes.count("static") / n
    s["cut_share"] = classes.count("cut") / n
    s["global_share"] = classes.count("global") / n
    s["grid_share"] = classes.count("grid") / n

    diffs = np.array([r.get("diff_avg", 0.0) for r in analysis], dtype=np.float64)
    mags = np.array([r.get("mag", 0.0) for r in analysis], dtype=np.float64)
    s["diff_med"] = float(np.median(diffs)) if n else 0.0
    s["diff_max"] = float(diffs.max()) if n else 0.0
    s["mag_max"] = float(mags.max()) if n else 0.0

    dts = np.array([r.get("dt", 0.0) for r in analysis], dtype=np.float64)
    dts = dts[dts > 0]
    dt_med = float(np.median(dts)) if len(dts) else 1.0 / max(s["src_fps"], 1)
    dt_cv = float(dts.std() / dts.mean()) if len(dts) > 2 else 0.0
    s["dt_med"] = dt_med
    # реальная частота анимации под паддингом: сколько не-статичных пар
    live = max(1, int(n * (1 - s["static_share"])))
    s["anim_fps"] = live / max(n * dt_med, 1e-6) if dt_med > 0 else 0.0
    s["padded"] = (not s["vfr"] and dt_cv < 0.15
                   and s["static_share"] > 0.45 and s["diff_max"] > 10)

    s["noisy_static"] = sum(1 for r in analysis
                            if r.get("class") == "static"
                            and 0.4 < r.get("diff_avg", 0) < 3.0)
    s["dur"] = float(info.get("duration") or 0) or (
        int(float(info.get("nb_frames") or 0)) / max(s["src_fps"], 1))
    return s


# ---------------------------------------------------------------------------
# прескриптор
# ---------------------------------------------------------------------------

def prescribe(path, analysis=None, screen_fps=60):
    """
    -> {"settings": {...аргументы neural_restore...},
        "reasons":  [объяснения...], "signals": {...}}
    """
    info = get_info(path)
    if analysis is None:
        from .motion import analyze_video
        analysis = analyze_video(path)
    s = _signals(info, analysis)

    flat = flatness(path)
    sharp = sharpness(path)
    reasons = []
    st = {
        "target_fps": (min(screen_fps, 48) if 0 < s["src_fps"] < 15
                       else min(screen_fps, max(25, int(round(s["src_fps"] * 2))))),
        "pre_denoise": True, "easing": True, "ease_span": 3, "ease_strength": 0.75,
        "hold_compact": True, "hold_min": 3,
        "enhance": False, "esrgan_scale": 2, "esrgan_model": "realesrgan-x4plus",
        "detail_keep": 45, "line_clean": True,
        "budget": "balanced", "polish": True,
    }
    if 0 < s["src_fps"] < 15:
        reasons.append(f"Низкая частота источника ({s['src_fps']:.1f} fps) — цель 48fps: "
                       "главная проблема таких файлов дискретность движения")

    # --- характер источника --------------------------------------------------
    if s["vfr"]:
        reasons.append("VFR (рваные паузы между кадрами) — кадры планируются по "
                       f"реальному dt, темп автора сохраняется; выход {st['target_fps']} fps")
    if s["padded"]:
        st["target_fps"] = min(screen_fps, 60)
        st["hold_min"] = 1
        reasons.append(f"CFR с дублями-паддингом: {s['static_share']*100:.0f}% пауз, "
                       f"прыжки до diff {s['diff_max']:.0f} за кадр => реальная анимация "
                       f"~{s['anim_fps']:.0f} fps. fps=60 (потолок экрана), холды режем "
                       "до 1 кадра, освобождённые кадры идут в интерполяцию щелчков")
    elif s["static_share"] > 0.25:
        reasons.append(f"{s['static_share']*100:.0f}% статичных пар — холд-компакт "
                       "сожмёт мёртвые паузы и отдаст кадры движению")

    # --- движение -------------------------------------------------------------
    if s["global_share"] > 0.35 or s["mag_max"] > 5:
        reasons.append(f"Крупные перемещения (global {s['global_share']*100:.0f}%, "
                       f"поток до {s['mag_max']:.1f}px) — сплайн широкого охвата span=3, "
                       "иначе торможения видны только в микродвижениях")
    if s["grid_share"] > 0.1:
        reasons.append(f"Периодические решётки в {s['grid_share']*100:.0f}% пар — "
                       "локальный интерполятор склонен перещёлкивать узор; "
                       "кандидат в облачную ветку (budget=eco/max)")
    if s["cut_share"] > 0:
        reasons.append(f"{s['cut_share']*100:.0f}% склеек — вокруг них автоматом дубли, "
                       "не morph (между сценами движения не существует)")
    if s["noisy_static"] >= max(2, 0.2 * len(analysis)):
        reasons.append(f"Дрожь на неподвижном ({s['noisy_static']} пар) — PRE-денойз "
                       "включён; если глаз видит фликер — добавить анти-фликер (RIFE TTA)")

    # --- картинка: развилка апскейла ------------------------------------------
    # плоская графика >=640px: апскейл = переконтраст/ложная фактура (проверено),
    # качество даёт чистка линий в нативе. Мелкий флэт — тянем аниме-моделью.
    if flat > 0.62:
        if s["w"] >= 640 or s["h"] >= 640:
            st["enhance"] = False
            reasons.append(f"Плоская графика (flat={flat:.2f}) в достаточном размере "
                           f"({s['w']}x{s['h']}): нейросетевой апскейл на флэт-заливках "
                           "даёт переконтраст и ложную фактуру — качество поднимаем "
                           "чисткой линий без роста пикселей")
        else:
            st["enhance"] = True
            st["esrgan_model"] = "RealESRGAN_x4plus_anime_6B"
            st["detail_keep"] = 60
            reasons.append(f"Плоская графика мелкого источника ({s['w']}x{s['h']}) — "
                           "апскейл аниме-моделью (не фото-x4plus), оригинала в blend 60%")
    else:
        st["enhance"] = True
        st["esrgan_model"] = "realesrgan-x4plus"
        st["detail_keep"] = 40 if sharp < 0.45 else 55
        reasons.append(f"Фото/градиенты (flat={flat:.2f}, sharp={sharp:.2f}) — ESRGAN x2, "
                       f"возврат оригинала {st['detail_keep']}%")

    # --- «не трогай» -----------------------------------------------------------
    good = (not s["vfr"] and not s["padded"] and s["src_fps"] >= screen_fps * 0.8
            and s["static_share"] < 0.15 and s["diff_med"] < 6.0
            and sharp > 0.55 and flat < 0.5)
    if good:
        st.update({"easing": False, "enhance": False, "hold_compact": False,
                   "polish": False, "pre_denoise": False,
                   "target_fps": int(screen_fps)})
        reasons.insert(0, "Источник качественный (частота ~экранная, движение сплошное, "
                          "резкий, фотографичный) — вмешательство минимально: "
                          "пережатие без обработки. Улучшательства ради ничего не делаем")

    # --- смета --------------------------------------------------------------------
    out_frames = int(round(s["dur"] * st["target_fps"]))
    est_gpu = out_frames * (0.6 if st["enhance"] else 0.05)
    est_lap = out_frames * (43.0 if st["enhance"] else 1.5)
    reasons.append(f"Смета: ~{out_frames} кадров; GPU-сервер ~ {est_gpu/60:.1f} мин, "
                   f"iGPU ноутбука ~ {est_lap/60:.0f} мин"
                   + (". Для этого пресета рекомендован сервер" if est_lap > 1200 else "."))

    # --- рецепт: советник говорит СПИСКОМ ОПЕРАЦИЙ (DESIGN.md, закон 4) ----------
    steps = []
    if not good and st["target_fps"] > s["src_fps"] * 1.05:
        why = ("заполнить дискретность движения" if s["src_fps"] < 15
               else "сгладить частоту")
        if s["padded"]:
            why = "превратить телепорты поз в махи (холды ужать, кадры — снапам)"
        steps.append({"op": "interpolate", "why": why, "params": {
            "target_fps": st["target_fps"], "easing": st["easing"],
            "ease_span": st["ease_span"], "ease_strength": st["ease_strength"],
            "hold_compact": st["hold_compact"], "hold_min": st["hold_min"],
            "pre_denoise": st["pre_denoise"], "budget": st["budget"],
        }})
    if st["enhance"]:
        steps.append({"op": "upscale", "why": "поднять разрешение и детальность",
                      "params": {"scale": st["esrgan_scale"],
                                 "model": st["esrgan_model"],
                                 "detail_keep": st["detail_keep"]}})
    elif st["line_clean"] and not good:
        steps.append({"op": "line_clean",
                      "why": "ровные линии без роста пикселей (флэт-арт)",
                      "params": {}})
    recipe = {"name": "auto", "source": os.path.basename(path),
              "steps": steps}
    try:
        from .ops import recipe_cost
        g, l = recipe_cost(steps, out_frames)
        recipe["est"] = {"frames": out_frames, "gpu_min": round(g / 60, 1),
                         "laptop_min": round(l / 60, 1)}
    except Exception:
        pass

    return {"settings": st, "reasons": reasons, "recipe": recipe,
            "signals": {**s, "flat": round(flat, 2), "sharp": round(sharp, 2)}}
