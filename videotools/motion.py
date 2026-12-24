"""Анализ движения между кадрами (v3).

Метрики на пару:
- diff:  средний |A-B| (0-255)
- mag:   медианный блоковый поток, px (на ширине 160)
- fast:  поток упёрся в окно поиска (движение больше окна)
- coh:   согласованность направлений (1 = все блоки движутся одинаково)
- per:   периодичность кадра (решётка/клетка) 0..1

Классы: static / object / pan / grid / global / cut
- grid = решётка + движение -> поток неоднозначен (самоподобие клеток),
  RIFE может «прыгать по клеткам» -> кандидат в облачную генерацию
- cut  = смена сцены -> никогда не интерполировать

Бюджетная логика (plan_routing): проблемные СОСЕДНИЕ пары склеиваются
в сегменты — один облачный вызов FLF2V на весь сегмент (дешевле И связнее).
"""

import os
import re
import shutil
import subprocess
import tempfile

from .ffmpeg import find_ffmpeg
from .video import get_info

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

AN_W = 128         # ширина анализа (скорость важнее точности для классификации)
MAX_OFF = 5        # окно поиска смещения, px (на этой ширине)
BLOCK = 12         # размер блока
T_STATIC_DIFF = 1.5       # fallback; динамический порог считает _static_cut
FLOW_MIN_DIFF = 0.12      # ниже — только шум сжатия, поток не считаем
T_DUP_EXACT = 0.45     # ниже этого diff пара = реальный дубль (пиксель-в-пиксель)
T_CUT_DIFF = 55.0
T_MOVE = 0.6         # минимальный «настоящий» поток, px
T_PAN_COH = 0.85
T_GLOBAL_DIFF = 9.0
T_PERIODIC = 0.55    # гармонический скор решётки


# ---------------------------------------------------------------------------

def analyze_video(input_path, progress_callback=None, cancel_check=None):
    """Публичный вход. Для VFR-источников учитывает реальные паузы (dt)."""
    times = get_frame_times(input_path)
    if HAS_NUMPY:
        try:
            return _analyze_flow(input_path, progress_callback, cancel_check, times)
        except RuntimeError:
            raise
        except Exception:
            pass
    return _analyze_quadrants(input_path, progress_callback, cancel_check, times)


def get_frame_times(path):
    """Реальные таймкоды кадров (VFR-safe). Пустой список при неудаче."""
    from .ffmpeg import find_ffprobe
    ff = find_ffprobe()
    if not ff:
        return []
    try:
        r = subprocess.run(
            [ff, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "frame=pts_time", "-of", "csv=p=0", path],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60)
        ts = []
        for line in r.stdout.splitlines():
            line = line.strip().strip(",")
            try:
                ts.append(float(line))
            except ValueError:
                pass
        return ts
    except Exception:
        return []


def _dt_series(times, n_pairs):
    """dt каждой пары; если таймкодов нет — пустой список."""
    if len(times) >= n_pairs + 1:
        d = [times[i + 1] - times[i] for i in range(n_pairs)]
        return d
    return []


# ---------------------------------------------------------------------------
# Периодичность (гармонический тест)
# ---------------------------------------------------------------------------

def _periodicity_score(frame):
    """
    Метод: нормализованная автокорреляция ncc(L) по лагам.
    Решётка -> локальные МАКСИМУМЫ ncc на L, 2L (клетка повторяется).
    Гладкое/шумовое -> ncc монотонно убывает, локальных пиков нет.
    """
    f = frame.astype(np.float32)
    best = 0.0
    for axis in (1, 0):
        n = f.shape[axis]
        maxlag = min(36, n // 3)
        if maxlag < 8:
            continue
        ncc = np.zeros(maxlag + 1, dtype=np.float32)
        for lag in range(1, maxlag + 1):
            if axis == 1:
                a = f[:, :-lag]
                b = f[:, lag:]
            else:
                a = f[:-lag, :]
                b = f[lag:, :]
            am, bm = a.mean(), b.mean()
            cov = ((a - am) * (b - bm)).mean()
            var = 0.5 * ((a - am) ** 2).mean() + 0.5 * ((b - bm) ** 2).mean()
            ncc[lag] = cov / var if var > 1e-3 else 0.0
        # ищем локальные максимумы ncc[L] ≥ 0.55, L ≥ 4
        for L in range(4, maxlag - 1):
            if ncc[L] < 0.55:
                continue
            if ncc[L] < ncc[L - 1] + 0.04 or ncc[L] < ncc[L + 1] + 0.04:
                continue  # не локальный пик
            lo_b = ncc[1:L].min() if L > 1 else 0.0
            hi = min(maxlag, 2 * L)
            lo_a = ncc[L + 1:hi + 1].min() if hi > L else ncc[L] - 0.5
            depth = ncc[L] - max(lo_b, lo_a)
            best = max(best, min(1.0, depth * 1.4) * ncc[L])
    return float(best)


# ---------------------------------------------------------------------------
# Блоковый поток
# ---------------------------------------------------------------------------

def _flow_metrics(a, b):
    h, w = a.shape
    af = a.astype(np.int16)
    offs = [(dx, dy) for dy in range(-MAX_OFF, MAX_OFF + 1)
            for dx in range(-MAX_OFF, MAX_OFF + 1)]
    errs = np.full((len(offs), h, w), np.inf, dtype=np.float32)
    for k, (dx, dy) in enumerate(offs):
        ax0, ax1 = max(0, dx), min(w, w + dx)
        ay0, ay1 = max(0, dy), min(h, h + dy)
        d = np.abs(af[ay0:ay1, ax0:ax1] -
                   b[ay0 - dy:ay1 - dy, ax0 - dx:ax1 - dx]).astype(np.float32)
        errs[k, ay0:ay1, ax0:ax1] = d
    best = errs.argmin(axis=0)

    vecs = []
    for by in range(0, h - BLOCK + 1, BLOCK):
        for bx in range(0, w - BLOCK + 1, BLOCK):
            blk = best[by:by + BLOCK, bx:bx + BLOCK]
            vals, counts = np.unique(blk, return_counts=True)
            vecs.append(offs[int(vals[counts.argmax()])])
    if not vecs:
        return 0.0, 1.0, False, 0.0, 0.0
    v = np.array(vecs, dtype=np.float32)
    mags = np.hypot(v[:, 0], v[:, 1])
    mag = float(np.median(mags))
    edge = float(MAX_OFF ** 2 * 2) ** 0.5 - 0.1
    fast = bool((mags >= edge).mean() > 0.5)
    moving = mags > 0.5
    if moving.sum() < max(3, len(mags) * 0.2):
        return mag, 1.0, fast, 0.0, 0.0
    ang = np.arctan2(v[moving, 1], v[moving, 0])
    coh = float(np.hypot(np.cos(ang).mean(), np.sin(ang).mean()))
    # средняя ВЕКТОРНАЯ скорость (для сплайна траектории)
    vx = float(v[moving, 0].mean())
    vy = float(v[moving, 1].mean())
    return mag, coh, fast, vx, vy


# ---------------------------------------------------------------------------

def _analyze_flow(path, progress_callback, cancel_check, times=None):
    info = get_info(path)
    total_dur = float(info.get("duration", 0)) or 0.0
    ff = find_ffmpeg()
    w_src = int(info.get("width") or 1)
    h_src = int(info.get("height") or 1)
    w = AN_W
    h = max(16, round(h_src * w / w_src))
    h = h if h % 2 == 0 else h + 1

    proc = subprocess.Popen(
        [ff, "-hide_banner", "-loglevel", "error", "-i", path,
         "-fps_mode", "passthrough",
         "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    # dt-нормализация: скорость важнее смещения
    if times and len(times) > 2:
        dts = [times[i + 1] - times[i] for i in range(len(times) - 1)]
        dt_med = sorted(dts)[len(dts) // 2] if dts else 0.0
    else:
        dts, dt_med = [], 0.0

    results = []
    pending = []
    fs = w * h
    prev = None
    prev_per = 0.0
    pair = -1
    n_done = 0

    try:
        while True:
            buf = proc.stdout.read(fs)
            if len(buf) < fs:
                break
            n_done += 1
            if cancel_check and cancel_check():
                proc.kill()
                return results
            fr = np.frombuffer(buf, dtype=np.uint8).reshape(h, w)
            if prev is not None:
                pair += 1
                diff = float(np.abs(fr.astype(np.int16) - prev.astype(np.int16)).mean())
                cur_per = _periodicity_score(fr)
                per = max(cur_per, prev_per)
                prev_per = cur_per
                dt = dts[pair] if pair < len(dts) else 0.0
                # масштаб времени: относительно медианного интервала
                tsc = (dt_med / dt) if (dt_med and dt > 0) else 1.0
                if diff <= FLOW_MIN_DIFF or diff > T_CUT_DIFF:
                    mag, coh, fast, vx, vy = 0.0, 1.0, False, 0.0, 0.0
                else:
                    mag, coh, fast, vx, vy = _flow_metrics(prev, fr)
                pending.append((pair, diff, per, dt, tsc,
                                mag, coh, fast, vx, vy))
                _ = None
                if progress_callback and total_dur > 0 and pair % 10 == 0:
                    sec = times[pair] if times and pair < len(times) else pair * (dt_med or 0.145)
                    progress_callback(min(int(sec / total_dur * 100), 99),
                                      "Анализ потока...")
            else:
                prev_per = _periodicity_score(fr)
            prev = fr
    finally:
        try:
            proc.stdout.close()
            proc.terminate()
        except Exception:
            pass
    # второй проход: динамический порог статики по всему материалу
    static_th = _static_cut([q[1] for q in pending], dt_med)
    for (pair, diff, per, dt, tsc, mag, coh, fast, vx, vy) in pending:
        cls = ("static" if (diff <= static_th and mag < T_MOVE)
               else _classify(diff * tsc, mag * tsc, coh, per, fast))
        results.append({
            "pair": pair,
            "diff_avg": round(diff, 2),
            "mag": round(mag, 2),
            "mag_s": round(mag / max(dt, 0.01), 1),   # px/с на 128-шкале
            "vx": round(vx, 2),
            "vy": round(vy, 2),
            "coherence": round(coh, 2),
            "periodic": round(per, 2),
            "fast": fast,
            "dt": round(dt, 3),
            "class": cls,
            "static_th": round(static_th, 2),
        })
    return results


def _static_cut(diffs, dt_med=0.033):
    """Динамический порог статики: БИМОДАЛЬНЫЙ разрыв в распределении diff.
    60fps-кино даёт малый diff на каждом шаге при непрерывном движении —
    абсолютный порог его в статике не ловит. Пороги здесь — в единицах
    'в секунду' (через dt_med), а не 'на кадр'."""
    dt_med = dt_med if dt_med and dt_med > 0 else 0.033
    s = sorted(d for d in diffs if d < T_CUT_DIFF)
    if len(s) < 6:
        return FLOW_MIN_DIFF
    med = s[len(s) // 2]
    if med / dt_med < 12:
        # материал тихий целиком (слайды/экранка): статика почти всё
        return max(FLOW_MIN_DIFF, min(0.8, s[int(len(s) * 0.94)]))
    best, cut = 1.8, None
    lo = max(1, int(len(s) * 0.06))          # под разрывом должен быть кластер
    hi = int(len(s) * 0.94)                  # но не «вся картина статична»
    jump_abs = max(0.4, 6.0 * dt_med)        # разрыв значим и в секундных
    for i in range(lo, hi):
        if s[i + 1] - s[i] < jump_abs:
            continue
        r = s[i + 1] / max(s[i], 1e-6)
        if r > best:
            best, cut = r, s[i]
    return cut if cut is not None else max(FLOW_MIN_DIFF, 0.9 * s[0])


def _classify(diff, mag, coh, per, fast):
    # NOTE: static решается ДО вызова — динамическим _static_cut по материалу.
    # Абсолютный порог здесь глушил 60fps-контент (малый diff на кадр — норма).
    if diff > T_CUT_DIFF:
        return "cut"
    if per > T_PERIODIC and (mag > T_MOVE or fast):
        return "grid"
    if mag >= T_MOVE and coh >= T_PAN_COH and not fast:
        return "pan"
    if diff > T_GLOBAL_DIFF and coh < 0.75:
        return "global"
    return "object"


# ---------------------------------------------------------------------------
# Бюджетная маршрутизация: сегменты + ценовой потолок
# ---------------------------------------------------------------------------

def plan_routing(results, budget="balanced", cloud_ready=False,
                 max_segments=6, cloud_segment_pairs=4, factor=2):
    """
    Возвращает (actions {pair: 'dup'|'rife'|'cloud'}, segments, cloud_calls)

    segments: список (start_pair, end_pair_inclusive) для ОДНОГО cloud-вызова.
    Смысл: соседние проблемные пары объединяем — генерим один клип FLF2V
    на весь сегмент вместо N вызовов (дешевле и связнее).

    budget:
      eco      — облако только для сегментов «полного бессилия RIFE»
                 (grid+fast/cut-кластеры), мало сегментов
      balanced — все grid/global сегменты в облако (сверху по цене)
      max      — все не-pan сегменты с заметным движением
    """
    def hard(r):
        c = r["class"]
        if c == "grid":
            return True
        if c == "global":
            return budget in ("balanced", "max") or r.get("fast")
        if c in ("pan", "object"):
            return budget == "max" and (r["mag"] > 1.5 or r.get("fast"))
        return False  # static / cut

    n = len(results)
    flags = [hard(results[i]) for i in range(n)]

    # склейка в сегменты (до cloud_segment_pairs подряд, разрыв=мягкая пара не прерывает,
    # если следующая тоже hard)
    segments = []
    i = 0
    while i < n:
        if flags[i]:
            j = i
            while j + 1 < n and flags[j + 1] and (j + 1 - i) < cloud_segment_pairs - 1:
                j += 1
            # вес сегмента = сумма diff (приоритет для бюджета)
            wsum = sum(results[k]["diff_avg"] for k in range(i, j + 1))
            segments.append([i, j, wsum])
            i = j + 1
        else:
            i += 1

    # бюджет: берём тяжелейшие сегменты первыми
    cloud_on = cloud_ready and budget != "eco" or (budget == "eco" and cloud_ready)
    if budget == "eco":
        seg_max = min(max_segments, 3)
    else:
        seg_max = max_segments
    chosen = []
    if cloud_ready:
        by_weight = sorted(segments, key=lambda s: -s[2])
        chosen = [tuple(s[:2]) for s in by_weight[:seg_max]]

    cloud_set_pairs = set()
    for (a, b) in chosen:
        for k in range(a, b + 1):
            cloud_set_pairs.add(k)

    actions = {}
    for r in results:
        c = r["class"]
        if c == "cut":
            actions[r["pair"]] = "dup"
        elif c == "static":
            # дубль когда потока НЕТ (mag≈0) — RIFE тут выдумает мерцание.
            # Через RIFE ведём только «медленное, но живое» (mag>0): пиксельный
            # diff их недооценивает, а поток видит движение -> честный slow-out.
            if float(r.get("mag", 0)) >= 0.3 and float(r.get("diff_avg", 0)) >= T_DUP_EXACT:
                actions[r["pair"]] = "rife"
            else:
                actions[r["pair"]] = "dup"
        elif r["pair"] in cloud_set_pairs:
            actions[r["pair"]] = "cloud"
        else:
            actions[r["pair"]] = "rife"
    return actions, chosen, len(chosen)


# ---------------------------------------------------------------------------
# Fallback без numpy + отчёты
# ---------------------------------------------------------------------------

def _analyze_quadrants(input_path, progress_callback, cancel_check):
    ff = find_ffmpeg()
    info = get_info(input_path)
    total_dur = float(info.get("duration", 0))
    workdir = tempfile.mkdtemp(prefix="motion_")
    meta_names = [f"q{i}.meta" for i in range(4)]
    vf = (
        "scale=320:-2,tblend=all_mode=difference,split=4[da][db][dc][dd];"
        "[da]crop=iw/2:ih/2:0:0,scale=1:1:flags=area,signalstats,"
        f"metadata=print:key=lavfi.signalstats.YAVG:file={meta_names[0]};"
        "[db]crop=iw/2:ih/2:in_w/2:0,scale=1:1:flags=area,signalstats,"
        f"metadata=print:key=lavfi.signalstats.YAVG:file={meta_names[1]};"
        "[dc]crop=iw/2:ih/2:0:in_h/2,scale=1:1:flags=area,signalstats,"
        f"metadata=print:key=lavfi.signalstats.YAVG:file={meta_names[2]};"
        "[dd]crop=iw/2:ih/2:in_w/2:in_h/2,scale=1:1:flags=area,signalstats,"
        f"metadata=print:key=lavfi.signalstats.YAVG:file={meta_names[3]}"
    )
    try:
        cmd = [ff, "-hide_banner", "-y", "-i", input_path, "-an",
               "-filter_complex", vf, "-f", "null", "-"]
        proc = subprocess.Popen(cmd, cwd=workdir, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
        for line in proc.stderr:
            if cancel_check and cancel_check():
                proc.terminate()
                return []
            if "time=" in line and total_dur > 0 and progress_callback:
                m = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", line)
                if m:
                    sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                    progress_callback(min(int(sec / total_dur * 100), 99), "Анализ движения...")
        proc.wait()
        qv = []
        for name in meta_names:
            vals = []
            p = os.path.join(workdir, name)
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = re.search(r"lavfi\.signalstats\.YAVG=([\d.]+)", line)
                        if m:
                            vals.append(float(m.group(1)))
            if vals:
                vals = vals[1:]
            qv.append(vals)
        n_pairs = min((len(v) for v in qv), default=0)
        out = []
        for i in range(n_pairs):
            q = [x[i] for x in qv]
            avg = sum(q) / 4.0
            if avg < T_STATIC_DIFF:
                cls = "static"
            elif avg > T_CUT_DIFF:
                cls = "cut"
            elif max(q) >= max(min(q), 0.1) * 2.2 and (max(q) - min(q)) > 6:
                cls = "object"
            elif sum(1 for x in q if x > 12.0) >= 3:
                cls = "global"
            else:
                cls = "object"
            out.append({"pair": i, "diff_avg": round(avg, 2), "class": cls,
                        "q": [round(x, 2) for x in q],
                        "mag": 0.0, "coherence": 0.0, "periodic": 0.0, "fast": False})
        return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


ALL_CLASSES = ("static", "object", "pan", "grid", "global", "cut")


def summary(results):
    from collections import Counter
    cnt = Counter(r["class"] for r in results)
    total = len(results) or 1
    return {
        "counts": dict(cnt),
        "percent": {k: round(v * 100 / total) for k, v in cnt.items()},
        "cuts": [r["pair"] for r in results if r["class"] == "cut"],
        "grid": [r["pair"] for r in results if r["class"] == "grid"],
        "worst": max((r["diff_avg"] for r in results), default=0),
    }


def print_report(results):
    s = summary(results)
    lines = ["=== Анализ движения ==="]
    if not results:
        lines.append("  нет данных")
    for k in ALL_CLASSES:
        if k in s["counts"]:
            lines.append(f"  {k:8s}: {s['counts'][k]:4d} пар ({s['percent'][k]}%)")
    lines.append(f"  Худший diff: {s['worst']:.1f}")
    if s["cuts"]:
        lines.append(f"  Склейки: {len(s['cuts'])} шт (пары {s['cuts'][:12]}...)")
    if s["grid"]:
        lines.append(f"  Решётка (клетка+движение): {len(s['grid'])} пар — RIFE ненадёжен")
    return "\n".join(lines)
