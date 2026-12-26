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


def generatorness(path):
    """0..1 или None: «это генерация, а не съёмка» — по нарушению временной
    линейности движения. Реальный объект движется плавно: средний кадр
    предсказуем из соседей. AI перерисовывает каждый кадр заново —
    предсказание не работает (кипение/дрожание линий).

    Берём только пары с существенным двухшаговым движением (m>0.6):
    на мелком движении отношение тонет в шуме сжатия. Негладкий
    высококадровый материал честно даёт None — метрика воздерживается."""
    import glob
    from PIL import Image
    ff = find_ffmpeg()
    info = get_info(path)
    dur = float(info.get("duration") or 0) or 1.0
    wd = tempfile.mkdtemp(prefix="gen_")
    ratios = []
    try:
        for k in range(4):
            t0 = dur * (0.08 + 0.26 * k)
            pat = os.path.join(wd, "w%d_%%03d.png" % k)
            subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                            "-ss", "%.3f" % t0, "-i", path,
                            "-fps_mode", "passthrough", "-frames:v", "10",
                            "-vf", "scale=192:192,format=gray", pat],
                           capture_output=True)
            stack = []
            for nm in sorted(glob.glob(os.path.join(wd, "w%d_*.png" % k))):
                stack.append(np.asarray(Image.open(nm), np.float32))
                if len(stack) == 3:
                    a, b, c = stack
                    m = float(np.abs(a - c).mean()) / 2.0
                    if m > 0.6:
                        e = float(np.abs(b - (a + c) * 0.5).mean())
                        ratios.append(e / m)
                    stack.pop(0)
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    if len(ratios) < 3:
        return None
    nonlin = float(np.median(ratios))
    return round(float(np.clip((nonlin - 0.40) / 0.50, 0.0, 1.0)), 2)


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
    gen = generatorness(path)
    reasons = []
    st = {
        "target_fps": (min(screen_fps, 48) if 0 < s["src_fps"] < 15
                       else min(screen_fps, max(25, int(round(s["src_fps"] * 2))))),
        "pre_denoise": True, "easing": True, "ease_span": 3, "ease_strength": 0.75,
        "hold_compact": True, "hold_min": 3,
        "enhance": False, "esrgan_scale": 2, "esrgan_model": "realesrgan-x4plus",
        "detail_keep": 45, "line_clean": True, "antiflicker": False,
        "budget": "balanced", "polish": True, "deviation": "restore",
    }
    if 0 < s["src_fps"] < 15:
        reasons.append(f"В видео всего ~{s['src_fps']:.0f} настоящих кадров в секунду — "
                       f"движение кубанское по природе; цель: {st['target_fps']} fps")

    # --- характер источника --------------------------------------------------
    if s["vfr"]:
        reasons.append("Кадры стоят неравными промежутками (след пересборки из GIF) — "
                       "ритм оставлю как у автора, ничего не ускорю и не замедлю")
    if s["padded"]:
        st["target_fps"] = min(screen_fps, 60)
        st["hold_min"] = 1
        reasons.append(f"Кадр то замирает, то резко прыгает: это анимация ~{s['anim_fps']:.0f} "
                       f"fps, записанная в {s['src_fps']:.0f}fps повторами. Повторы уберу, на их "
                       "место вставлю настоящие переходы — паузы станут короткими и упругими, "
                       "как задумано")
    elif s["static_share"] > 0.25:
        reasons.append("Есть длинные неподвижные куски — не буду растягивать на них "
                       "обработку, время достанется движению")

    # --- генеративность: кому принадлежат артефакты ---------------------------
    if gen is not None and gen >= 0.60:
        st["deviation"] = "remaster"
        st["antiflicker"] = True
        st["detail_keep"] = max(25, st["detail_keep"] - 12)
        reasons.append(
            "На том, что должно стоять, картинка 'кипит' (индекс генеративности "
            f"{gen:.2f}) — это следы AI-генерации, а не замысел. Оригиналу верим "
            "меньше: включаем ре-мастер (анти-дрожание при вставке кадров, модель "
            "решает сильнее оригинала). Цель — результат ЛУЧШЕ оригинала")
    elif gen is not None and gen < 0.35:
        st["detail_keep"] = min(70, st["detail_keep"] + 10)
        reasons.append(
            "Движение временнó непрерывно и предсказуемо (генеративность "
            f"{gen:.2f}) — похоже на реальную съёмку или чистый рендер: "
            "ре-мастер не включаем, оригинал — источник правды")
    elif gen is not None:
        reasons.append(
            f"Генеративность {gen:.2f} — пограничный случай: режим бережный, "
            "анти-дрожание можно включить вручную")
    else:
        reasons.append(
            "Движение непрерывно (метрика воздержалась) — признаков "
            "перерисовки кадров нет, работаем в бережном режиме")

    # --- движение -------------------------------------------------------------
    if s["global_share"] > 0.35 or s["mag_max"] > 5:
        reasons.append("Движение крупное, по всему кадру — сглажу разгон и торможение "
                       "каждого жеста целиком, иначе руки/камера выглядят роботизированно")
    if s["grid_share"] > 0.1:
        reasons.append("В кадре есть повторяющийся узор (сетка/полоски) — его легко "
                       '"перещёлкнуть" на клетку; локально обработаю бережно, а идеально '
                       "такое доводит облачный режим (нужен бесплатный ключ провайдера)")
    if s["cut_share"] > 0:
        reasons.append("Встречается резкая смена кадра — на границах склеек ничего "
                       "смешивать не буду: там не движение, а монтаж")
    if s["noisy_static"] >= max(2, 0.2 * len(analysis)):
        reasons.append("Картинка подрагивает даже в покое (след нейросетевой генерации) — "
                       "сначала уберу дрожь, потом разглажу движение")

    # --- картинка: развилка апскейла ------------------------------------------
    # плоская графика >=640px: апскейл = переконтраст/ложная фактура (проверено),
    # качество даёт чистка линий в нативе. Мелкий флэт — тянем аниме-моделью.
    if flat > 0.62:
        if s["w"] >= 640 or s["h"] >= 640:
            st["enhance"] = False
            reasons.append(f"Графика плоская (рисованная), размер уже нормальный "
                           f"({s['w']}x{s['h']}): нейросетевое увеличение добавило бы "
                           "'мазку' вместо деталей — линии просто выровняем фильтром, "
                           "пиксели не раздуваем")
        else:
            st["enhance"] = True
            st["esrgan_model"] = "RealESRGAN_x4plus_anime_6B"
            st["detail_keep"] = 60
            reasons.append(f"Маленькая рисованная картинка ({s['w']}x{s['h']}) — "
                           "увеличим бережной 'анимационной' моделью и вернём 60% "
                           "оригинала, чтобы персонаж остался самим собой")
    else:
        st["enhance"] = True
        st["esrgan_model"] = "realesrgan-x4plus"
        st["detail_keep"] = 40 if sharp < 0.45 else 55
        reasons.append(f"Картинка живая, с плавными переходами тонов — её увеличение "
                       f"нейросетью (x2) уберёт шум и проступят детали; {st['detail_keep']}% "
                       "оригинала подмешаем обратно для характера")

    # --- «не трогай» -----------------------------------------------------------
    good = (not s["vfr"] and not s["padded"] and s["src_fps"] >= screen_fps * 0.8
            and s["static_share"] < 0.15 and s["diff_med"] < 6.0
            and sharp > 0.55 and flat < 0.5)
    if good:
        st.update({"easing": False, "enhance": False, "hold_compact": False,
                   "polish": False, "pre_denoise": False,
                   "target_fps": int(screen_fps)})
        reasons.insert(0, "Видео чистое: частоты хватает, картинка резкая, движение "
                          "непрерывное. Лучшая обработка — та, которой не нужно: "
                          "рецепт пустой, трогать нечего")

    # --- смета --------------------------------------------------------------------
    out_frames = int(round(s["dur"] * st["target_fps"]))
    est_gpu = out_frames * (0.6 if st["enhance"] else 0.05)
    est_lap = out_frames * (43.0 if st["enhance"] else 1.5)
    reasons.append(f"По времени: на этом ноутбуке ~{max(1, round(est_lap/60))} мин"
                   + (", а на GPU-сервере ~{:.0f} мин — для длинных файлов лучше аренда".format(
                       max(1, est_gpu/60)) if est_lap > 1200 else ""))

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
            "antiflicker": st["antiflicker"],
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
