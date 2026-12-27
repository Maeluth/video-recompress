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
    сжатия (в отличие от подсчёта числа уникальных цветов).
    2026-12: страховка против тёмных реальных сцен (хомяк!): в них палитра
    сжимается кверху, но суммарное богатство корзинок выдаёт текстуру."""
    fr = _sample_frames(path, n=3)
    if not fr:
        return 0.5
    vals = []
    rich = []
    for a in fr:
        q = (a >> 3).astype(np.int32)                    # 15-битный квант
        lin = (q[:, :, 0] << 10) | (q[:, :, 1] << 5) | q[:, :, 2]
        counts = np.bincount(lin.ravel())
        counts = np.sort(counts)[::-1]
        vals.append(float(counts[:64].sum()) / lin.size)
        rich.append(float((counts > 0).sum()))
    flat = float(np.clip(np.mean(vals), 0.0, 1.0))
    if np.mean(rich) > 2200:        # реальная сцена: слишком много цветовых
        flat = min(flat, 0.55)      # корзин даже после квантования
    return flat


def generatorness(path):
    """0..1 или None: «это генерация, а не съёмка» — по нарушению временной
    линейности движения. Реальный объект движется плавно: средний кадр
    предсказуем из соседей. AI перерисовывает каждый кадр заново —
    предсказание не работает (кипение/дрожание линий).

    2026-12, кейс хомяка (реальное быстрое движение + WhatsApp-блоки):
    * ошибка считается на СЛЕГКА РАЗМЫТЫх кадрах (GaussianBlur 1.5):
      макроблоки и зерно исчезают, а кипение СОДЕРЖАНИЯ (перерисовка
      форм) — остаётся;
    * слабая полоса (0.25<m<1.2): real => med|e| ~0.35, AI => 0.55+;
      это решающая улика: AI кипит даже почти в покое;
    * быстрая полоса (m>=0.6): med(e/m) у контакта 1.04, хомяка 0.87 —
      сама по себе не доказывает, и ПРИГЛУШАЕТСЯ, если слабая полоса
      чистая (это был blur);
    * нет ни одной достоверной пробы -> None (воздержание)."""
    import glob
    from PIL import Image, ImageFilter
    ff = find_ffmpeg()
    info = get_info(path)
    dur = float(info.get("duration") or 0) or 1.0
    wd = tempfile.mkdtemp(prefix="gen_")
    still_e = []
    fast_r = []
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
                im = Image.open(nm)
                im = im.filter(ImageFilter.GaussianBlur(1.5))
                stack.append(np.asarray(im, np.float32))
                if len(stack) == 3:
                    a, b, c = stack
                    m = float(np.abs(a - c).mean()) / 2.0
                    if m > 0.25:
                        e = float(np.abs(b - (a + c) * 0.5).mean())
                        if m < 1.2:
                            still_e.append(e)
                        if m >= 0.6:
                            fast_r.append(e / m)
                    stack.pop(0)
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    scores = []
    calm = len(still_e) >= 3 and float(np.median(still_e)) < 0.45
    if len(still_e) >= 3:
        se = float(np.median(still_e))
        scores.append(np.clip((se - 0.45) / 0.40, 0.0, 1.0))
    if len(fast_r) >= 3:
        s = np.clip((float(np.median(fast_r)) - 0.55) / 0.45, 0.0, 1.0)
        if calm:
            s = round(s * 0.45, 2)
        scores.append(float(s))
    if not scores:
        return None
    return round(float(np.clip(max(scores), 0.0, 1.0)), 2)


def crop_margins(path):
    """(dx, dy): чёрные поля по cropdetect на первых 60 кадрах."""
    import re
    import subprocess
    from collections import Counter
    ff = find_ffmpeg()
    info = get_info(path)
    W, H = int(info.get("width") or 0), int(info.get("height") or 0)
    if not W or not H:
        return 0, 0
    r = subprocess.run([ff, "-hide_banner", "-i", path, "-map", "v:0",
                        "-vf", "cropdetect=24:16:0", "-frames:v", "60",
                        "-an", "-f", "null", "-"],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    crops = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr or "")
    if not crops:
        return 0, 0
    w, h, _x, _y = max(Counter(crops).items(), key=lambda kv: kv[1])[0]
    w, h = int(w), int(h)
    if w < 0.7 * W or h < 0.7 * H:
        return 0, 0  # тёмное содержимое ≠ поля (страховка как в op_crop_black)
    return max(0, W - w), max(0, H - h)


def luma_stats(path):
    """(средняя, размах p5-p95) яркости по 240px сэмплам."""
    fr = _sample_frames(path, n=3, size=240)
    if not fr:
        return 128.0, 128.0
    vals = [float(a.mean(axis=2).mean()) for a in fr]
    rngs = []
    for a in fr:
        g = a.mean(axis=2).ravel()
        rngs.append(float(np.percentile(g, 95) - np.percentile(g, 5)))
    return float(np.mean(vals)), float(np.mean(rngs))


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
    barx, bary = crop_margins(path)
    lmean, lrang = luma_stats(path)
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

    # --- геометрия/свет: дешёвые победы ---------------------------------------
    do_crop = barx >= 24 or bary >= 24
    if do_crop:
        reasons.append(f"По краям кадра чёрные полосы {barx}x{bary} пикселя — "
                       "срежу: на них ушло ~30% разрешения и внимания зрителя")
    dull = lmean < 85 or lrang < 55
    if dull:
        reasons.append(f"Картинка серая (средняя яркость {lmean:.0f}, размах "
                       f"{lrang:.0f}) — выровняю свет и добавлю немного цвета")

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
    if do_crop:
        steps.insert(0, {"op": "crop_black",
                         "why": "съесть чёрные поля (экономит и пиксели, и время)",
                         "params": {}})
    if dull:
        steps.append({"op": "color_pop", "why": "вернуть свет и цвет",
                      "params": {"sat": 1.12}})
    # --- звук: тихо -> нормализуем (реальные съёмки на телефон) ---------
    try:
        from .audio import measure_loudness
        i_lufs = float(measure_loudness(path).get("input_i", 0.0))
        if i_lufs < -24.0:
            steps.append({"op": "audio_normalize",
                          "why": "запись тихая (%.0f LUFS) — поднять до "
                                 "стандарта без клиппинга" % i_lufs,
                          "params": {"target_i": -16.0}})
            reasons.append("Звук тихий (%.0f LUFS против -16 в норме) — "
                           "выровняю громкость двухпроходно" % i_lufs)
    except Exception:
        pass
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
            "signals": {**s, "flat": round(flat, 2), "sharp": round(sharp, 2),
                        "bars": [barx, bary], "luma": round(lmean),
                        "range": round(lrang)}}


# ---------------------------------------------------------------------------
# картинки: советник по одиночному изображению (тот же закон «метрики ->
# правила -> редактируемый рецепт», «не навреди» для чистых источников)
# ---------------------------------------------------------------------------

def _img_arrays(path, work=512):
    """(rgb_full, rgb_work, gray_work) — оригинал и уменьшенная рабочая копия."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    scale = min(1.0, work / float(max(w, h)))
    full = np.asarray(im).astype(np.int16)
    if scale < 1.0:
        iw, ih = max(1, int(w * scale)), max(1, int(h * scale))
        imw = im.resize((iw, ih), Image.LANCZOS)
    else:
        imw = im
    work_a = np.asarray(imw).astype(np.int16)
    return full, work_a


def image_metrics(path):
    """{size, flat, sharp, noise} — дешёвые метры для одной картинки."""
    full, a = _img_arrays(path)
    h, w = a.shape[:2]
    # плоскостность: доля пикселей в ТОП-64 квантованных цветов
    q = (a >> 3).astype(np.int32)
    lin = (q[:, :, 0] << 10) | (q[:, :, 1] << 5) | q[:, :, 2]
    counts = np.sort(np.bincount(lin.ravel()))[::-1]
    flat = float(np.clip(counts[:64].sum() / lin.size, 0.0, 1.0))
    # резкость: Лапласиан на яркости (та же нормировка, что в sharpness)
    g = a.mean(axis=2).astype(np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1]
           + g[1:-1, :-2] + g[1:-1, 2:])
    m = float(g.max() - g.min()) or 1.0
    sharp = float(np.clip(np.var(lap) / (m * m) * 40.0, 0.0, 1.0))
    # шум: разброс Лапласиана в «ровных» областях (где соседний контраст мал).
    # На чистом флэте ~0; JPEG-шум и зерно поднимают его заметно.
    gy, gx = np.abs(np.diff(g, axis=0)), np.abs(np.diff(g, axis=1))
    lowdy, lowdx = gy[:, :-1], gx[:-1, :]
    flatmask = (lowdy < 1.5) & (lowdx < 1.5)
    lap2 = np.abs(lap)
    mm = flatmask[:lap2.shape[0], :lap2.shape[1]]
    sel = lap2[mm]
    noise = float(np.median(sel) / m * 40.0) if sel.size > 200 else 0.0
    return {"w": int(full.shape[1]), "h": int(full.shape[0]),
            "flat": round(flat, 2), "sharp": round(sharp, 2),
            "noise": round(noise, 3)}


def prescribe_image(path):
    """-> {"steps": [...для run_recipe...], "reasons": [...], "signals": {...}}"""
    mt = image_metrics(path)
    reasons, steps = [], []
    w, h = mt["w"], mt["h"]
    long_side = max(w, h)

    try:
        from . import ai_tools
        have_esrgan = ai_tools.has_esrgan()
        models = ai_tools.esrgan_available_models() if have_esrgan else []
    except Exception:
        have_esrgan, models = False, []

    if long_side >= 1600 and mt["sharp"] > 0.6 and mt["noise"] < 0.05:
        reasons.append(f"Картинка большая ({w}x{h}) и резкая — лучше не трогать: "
                       "любая обработка была бы шагом назад. Рецепт пустой")
        return {"steps": [], "reasons": reasons, "signals": mt}

    if mt["flat"] > 0.62:
        # рисованная графика
        if long_side < 700 and have_esrgan:
            anime = next((m for m in models if "anime" in m.lower()), None)
            model = anime or "realesrgan-x4plus"
            steps.append({"op": "image_enhance", "scale": 2, "model": model,
                          "detail_keep": 60})
            reasons.append(f"Маленькая рисованная картинка ({w}x{h}) — увеличим "
                           f"в 2 раза моделью {model}, вернём 60% оригинала")
            if not anime:
                reasons.append("'Анимационная' модель не установлена — беру "
                               "обычную и подмешиваю больше оригинала, чтобы "
                               "не поплыли линии")
        elif mt["sharp"] < 0.45:
            steps.append({"op": "image_clean"})
            reasons.append("Линии графики дрожат/размыты — выровняю фильтром "
                           "без раздувания пикселей")
        else:
            reasons.append(f"Плоская графика {w}x{h} и линии ровные — трогать "
                           "нечего (нейро-апскейл добавил бы мазку)")
    else:
        # фото/живая картинка
        if mt["noise"] > 0.3 and have_esrgan:
            steps.append({"op": "image_enhance", "scale": 1 if long_side >= 1200 else 2,
                          "model": "realesrgan-x4plus", "detail_keep": 45})
            reasons.append("В ровных областях видно шум/зерно — нейросеть "
                           "почистит и вернёт детали; "
                           + ("размер уже хороший, растить не буду"
                              if long_side >= 1200 else "кадр мелковат — тянем x2"))
        elif mt["sharp"] < 0.45 and have_esrgan:
            steps.append({"op": "image_enhance", "scale": 2,
                          "model": "realesrgan-x4plus",
                          "detail_keep": 40 if long_side < 1000 else 55})
            reasons.append(f"Картинка мыльная ({w}x{h}) — нейро-апскейл x2 "
                           "вытянет детали, оригинал подмешаем для характера")
        elif long_side < 600 and have_esrgan:
            steps.append({"op": "image_enhance", "scale": 2,
                          "model": "realesrgan-x4plus", "detail_keep": 50})
            reasons.append(f"Картинка мелкая ({w}x{h}) — увеличим x2")
        elif not steps:
            reasons.append("Фото чистое и достаточно резкое — вмешательство "
                           "не нужно; при желании можно x2-апскейл вручную")

    if not have_esrgan and any(s["op"] == "image_enhance" for s in steps):
        reasons.append("Движок Real-ESRGAN не установлен — установка во вкладке "
                       "«Картинки» (или шаги станут доступны после неё)")

    recipe = {"name": "auto", "source": os.path.basename(path), "steps": steps}
    return {"steps": steps, "reasons": reasons, "recipe": recipe,
            "signals": mt,
            "note": "рецепт можно править: это список операций, не приговор"}

