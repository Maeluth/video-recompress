"""Нейро-восстановление: адаптивный конвейер (v3, pre/post-архитектура).

Порядок и зачем:
1. Распаковка кадров (passthrough, VFR-честно)
2. Анализ движения: static/object/pan/grid/global/cut (+ dt каждой пары)
3. PRE — лёгкий временной денойз (atadenoise/deband): шум путает поток
   RIFE; чистим дилер-шум ДО интерполяции, без галлюцинаций
4. Интерполяция по маршруту: RIFE нативными таймстепами (каждый фантом
   предсказан из РЕАЛЬНОЙ пары — никакого каскада синтез->синтез),
   cloud-сегменты для grid/global, дубли для static/cut
5. POST — основной ESRGAN по ВСЕМ финальным кадрам (единый вид у
   оригиналов и фантомов) + blend с апскейлом оригинала (detail_keep)
6. Полишинг: deband + мягкий unsharp
7. Сборка (dt-планирование сохраняет темп VFR) + отчёт
"""

import os
import subprocess
import tempfile
import shutil

from .ffmpeg import find_ffmpeg
from .video import get_info
from .motion import analyze_video, print_report, plan_routing
from . import ai_tools
from . import cloud_flf2v


# ---------------------------------------------------------------------------
# базовые шаги
# ---------------------------------------------------------------------------

def extract_frames(input_path, out_dir):
    """-fps_mode passthrough: ровно один PNG на реальный кадр (VFR-safe)."""
    os.makedirs(out_dir, exist_ok=True)
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-y", "-loglevel", "error", "-i", input_path,
           "-fps_mode", "passthrough",
           "-pix_fmt", "rgb24", os.path.join(out_dir, "frame_%04d.png")]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"Распаковка кадров: {p.stderr[:400]}")
    return sorted(f for f in os.listdir(out_dir) if f.endswith(".png"))


def assemble_frames(frames_dir, output_path, fps, pattern="frame_%04d.png",
                    crf=16):
    out_parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(out_parent or ".", exist_ok=True)
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-y", "-loglevel", "error",
           "-framerate", f"{fps:.4f}",
           "-i", os.path.join(frames_dir, pattern),
           "-c:v", "libx264", "-crf", str(crf), "-preset", "medium",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"Сборка: {p.stderr[:400]}")
    return output_path


def _frame_paths(d):
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".png"))


# ---------------------------------------------------------------------------
# PRE: лёгкий временной денойз (для чистого входа RIFE)
# ---------------------------------------------------------------------------

def _polish_vf(esrgan_done, line_clean):
    """Цепь финальной обработки. Без ESRGAN включается режим «чистки линий»:
    bilateral (шум заливок при целых контурах) -> deband -> cas (резкость без
    гало) -> микро-унsharp. Разрешение НЕ меняется — качество не пикселями."""
    if (not esrgan_done) and line_clean:
        return ("bilateral=sigmaS=4:sigmaR=0.15,"
                "deband=1thr=0.012:2thr=0.02:3thr=0.02:4thr=0.02,"
                "cas=0.6,unsharp=5:5:0.2:5:5:0.0")
    return ("deband=1thr=0.015:2thr=0.025:3thr=0.025:4thr=0.025,"
            "unsharp=5:5:0.3:5:5:0.0")


def _light_temporal(frames_dir, workdir):
    """atadenoise + deband без изменения размера. Шум гиф-палитры -> фон
    стабилен для оптического потока."""
    out = os.path.join(workdir, "pre")
    os.makedirs(out, exist_ok=True)
    ff = find_ffmpeg()
    r = subprocess.run(
        [ff, "-hide_banner", "-y", "-loglevel", "error",
         "-framerate", "100", "-i", os.path.join(frames_dir, "frame_%04d.png"),
         "-vf", ("atadenoise=0a=0.015:0b=0.03:1a=0.015:1b=0.03:2a=0.015:2b=0.03,"
                 "deband=1thr=0.02:2thr=0.03:3thr=0.03:4thr=0.03"),
         os.path.join(out, "frame_%04d.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.listdir(out):
        return _frame_paths(frames_dir), "pre-денойз не удался"
    return _frame_paths(out), ""


# ---------------------------------------------------------------------------
# POST: основной ESRGAN по финальным кадрам (с повышением разрешения)
# ---------------------------------------------------------------------------

def _esrgan_post(frames_dir, workdir, scale, model, detail_keep, tag="post"):
    """
    ESRGAN x{scale} по всем кадрам. Если detail_keep>0 — бленд с
    ланцовским апскейлом оригинала (сохраняет полупрозрачные детали,
    галлюцинации модели не доминируют). Результат в РАЗРЕШЕНИИ scale.
    """
    enh_dir = os.path.join(workdir, f"esr_{tag}")
    try:
        ai_tools.run_esrgan(frames_dir, enh_dir, scale=scale, model=model)
    except Exception as e:
        return None, f"ESRGAN: {e}"

    ff = find_ffmpeg()
    if detail_keep <= 0:
        return _frame_paths(enh_dir), ""

    # апскейл оригинала ланцовсом под размер ESRGAN
    up = os.path.join(workdir, f"up_{tag}")
    os.makedirs(up, exist_ok=True)
    r = subprocess.run(
        [ff, "-hide_banner", "-y", "-loglevel", "error",
         "-framerate", "100", "-i", os.path.join(frames_dir, "frame_%04d.png"),
         "-vf", f"scale=iw*{scale}:ih*{scale}:flags=lanczos",
         os.path.join(up, "frame_%04d.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.listdir(up):
        return _frame_paths(enh_dir), "blend-апскейл не удался, чистый ESRGAN"

    k = detail_keep / 100.0
    out = os.path.join(workdir, f"blend_{tag}")
    os.makedirs(out, exist_ok=True)
    expr = f"A*{1 - k:.3f}+B*{k:.3f}"
    r = subprocess.run(
        [ff, "-hide_banner", "-y", "-loglevel", "error",
         "-framerate", "100", "-i", os.path.join(enh_dir, "realesrgan_%04d.png"),
         "-framerate", "100", "-i", os.path.join(up, "frame_%04d.png"),
         "-filter_complex", f"[0:v][1:v]blend=all_expr='{expr}'",
         os.path.join(out, "frame_%04d.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.listdir(out):
        # вероятно другое именование выхода ESRGAN — пробуем frame_%04d
        r2 = subprocess.run(
            [ff, "-hide_banner", "-y", "-loglevel", "error",
             "-framerate", "100", "-i", os.path.join(enh_dir, "frame_%04d.png"),
             "-framerate", "100", "-i", os.path.join(up, "frame_%04d.png"),
             "-filter_complex", f"[0:v][1:v]blend=all_expr='{expr}'",
             os.path.join(out, "frame_%04d.png")],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r2.returncode != 0 or not os.listdir(out):
            return _frame_paths(enh_dir), "blend не удался, чистый ESRGAN"
    return _frame_paths(out), ""


# ---------------------------------------------------------------------------
# Облако на сегмент
# ---------------------------------------------------------------------------

def _cloud_segment(frames, seg_start, seg_end, pair_frames, out_dir, prompt,
                   progress_cb, cancel_check):
    f0 = frames[seg_start]
    f1 = frames[seg_end + 1]
    n_between = sum(pair_frames(p) for p in range(seg_start, seg_end + 1)) - 1
    if n_between < 1:
        return []
    mp4 = cloud_flf2v.generate_between(f0, f1, prompt=prompt,
                                       num_frames=max(9, min(81, n_between + 2)),
                                       progress_callback=progress_cb,
                                       cancel_check=cancel_check)
    if not mp4:
        return None
    tmp = tempfile.mkdtemp(prefix="cseg_")
    try:
        ff = find_ffmpeg()
        info = get_info(mp4)
        dur = float(info.get("duration", 1)) or 1
        fps = max(1, round(n_between / dur))
        subprocess.run([ff, "-hide_banner", "-y", "-loglevel", "error",
                        "-i", mp4, "-vf", f"fps={fps}",
                        os.path.join(tmp, "cf_%04d.png")], capture_output=True)
        got = _frame_paths(tmp)
        usable = got[1:-1] if len(got) > 2 else got
        if not usable:
            return None
        os.makedirs(out_dir, exist_ok=True)
        picked = []
        m = len(usable)
        for i in range(n_between):
            j = int(round(i * (m - 1) / max(1, n_between - 1))) if n_between > 1 else m // 2
            picked.append(usable[min(j, m - 1)])
        outs = []
        for i, p_ in enumerate(picked, 1):
            dst = os.path.join(out_dir, f"cs_{seg_start}_{i:03d}.png")
            shutil.copy2(p_, dst)
            outs.append(dst)
        return outs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.exists(mp4):
            os.remove(mp4)


# ---------------------------------------------------------------------------
# «Живое движение»: arc-length ремэппинг таймстепов (сплайн скорости)
# ---------------------------------------------------------------------------

def _easing_map(analysis, pair_dt, pair_frames_fn, span=3, strength=0.75):
    """
    «Живое движение» через Hermite-сплайн с настраиваемым охватом.

    Позиции ключей: P = cumsum(vx, vy) (средние векторы потока).
    Касательная ключа i: m_i = (P[i+span] - P[i-span]) / (2*span).
    span — глобальность охвата; strength (0..1) — доля сплайна
    (0 = линейно, 1 = полный ease). После смеси применяется ПОЛ ШАГА:
    соседние f не могут сблизиться ближе, чем half-uniform — это
    убивает «плоскогорья» (залипшие дубли) на концах сегментов,
    сохраняя холмы скорости.
    """
    try:
        import numpy as np
    except ImportError:
        return {}
    n = len(analysis)
    if n < 5:
        return {}
    span = max(1, min(4, int(span)))

    vx = np.array([float(r.get("vx", 0.0)) for r in analysis])
    vy = np.array([float(r.get("vy", 0.0)) for r in analysis])
    dt = np.array([pair_dt.get(r["pair"], 0.145) for r in analysis])
    dt[dt <= 0] = float(np.median(dt))

    Px = np.concatenate([[0.0], np.cumsum(vx)])   # позиции ключей 0..n
    Py = np.concatenate([[0.0], np.cumsum(vy)])
    tk = np.concatenate([[0.0], np.cumsum(dt)])
    if tk[-1] <= 0:
        return {}

    # касательные через охват span (в «индексном» времени ключей)
    def tangents(P):
        m = np.zeros_like(P)
        for i in range(len(P)):
            lo = max(i - span, 0)
            hi = min(i + span, len(P) - 1)
            denom = float(hi - lo) if hi > lo else 1.0
            m[i] = (P[hi] - P[lo]) / denom
        return m

    Mx = tangents(Px)
    My = tangents(Py)

    def hermite(p0, m0, p1, m1, s):
        s2, s3 = s * s, s * s * s
        return ((2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * m0
                + (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * m1)

    out = {}
    for r in analysis:
        i = r["pair"]
        cnt = pair_frames_fn(i) - 1
        if cnt <= 0 or i + 1 >= len(tk):
            continue
        # касательные через охват span (в «индексном» времени ключей)
        ax, ay = float(Px[i]), float(Py[i])
        dx, dy = float(Px[i + 1]) - ax, float(Py[i + 1]) - ay
        den = dx * dx + dy * dy
        if den < 0.09:   # хорда < ~0.3px: проекция на шум — не easeм
            continue
        # сырые f -> монотонизация -> смесь с равномерными (strength)
        # -> forward/backward проходы с полом шага (анти-плато)
        raw = []
        for j in range(cnt):
            s = (j + 1) / (cnt + 1)
            px = hermite(ax, float(Mx[i]), ax + dx, float(Mx[i + 1]), s)
            py = hermite(ay, float(My[i]), ay + dy, float(My[i + 1]), s)
            f = ((px - ax) * dx + (py - ay) * dy) / den
            raw.append(min(1.0, max(0.0, float(f))))
        # cummax (проекция хорды обязана идти вперёд)
        for j in range(1, cnt):
            raw[j] = max(raw[j], raw[j - 1])
        lam = max(0.0, min(1.0, float(strength)))
        ts = []
        for j in range(cnt):
            u = (j + 1) / (cnt + 1)
            ts.append(lam * raw[j] + (1 - lam) * u)
        min_step = 0.5 / (cnt + 1)
        # forward-пол от левой границы (ключ A!) — не только между фантомами,
        # но и от реальных кадров: фантом у самого ключа = видимое плато
        prev = min_step
        for j in range(cnt):
            ts[j] = max(ts[j], prev)
            prev = ts[j] + min_step
        if ts[-1] > 1.0 - min_step:            # не влезло — пропорц. сжатие
            k = (1.0 - min_step) / ts[-1]
            ts = [t * k for t in ts]
        ts = [min(0.96, max(0.04, t)) for t in ts]
        out[i] = ts
    return out


# ---------------------------------------------------------------------------
# Сжатие холдов: мёртвые паузы источника укорачиваем, кадры отдаём движению
# ---------------------------------------------------------------------------

def _compact_holds(analysis, actions, base_fn, max_hold=3, donor_cap=18):
    """
    mag~0 пары (источник реально стоит) съедают полный dt-слот -> «плато».
    Урезаем такую пару до max_hold кадров, излишек отдаём ближайшей
    ДВИЖУЩЕЙСЯ паре (справа или слева, не через cut). Сумма кадров и темп
    сохраняются; глаз читает «короткий замер -> поехали» вместо плоскогорья.
    Возвращает {pair: frames}.
    """
    plan = {r["pair"]: base_fn(r["pair"]) for r in analysis}
    cls = {r["pair"]: r["class"] for r in analysis}
    mg = {r["pair"]: float(r.get("mag", 0) or 0) for r in analysis}
    pairs = sorted(plan)

    def is_hold(i):
        return (cls.get(i) != "cut" and mg.get(i, 9.0) < 0.4
                and actions.get(i, "rife") == "dup" and plan[i] > max_hold)

    def is_motion(i):
        return (cls.get(i) in ("object", "global", "pan", "grid")
                and mg.get(i, 0) >= 1.0 and actions.get(i, "rife") != "dup"
                and plan[i] < donor_cap)

    for i in pairs:
        if not is_hold(i):
            continue
        steal = plan[i] - max_hold
        donors = []
        j = i + 1
        while j <= pairs[-1]:
            if cls.get(j) == "cut":
                break
            if is_motion(j):
                donors.append(j)
                break
            j += 1
        j = i - 1
        while j >= pairs[0]:
            if cls.get(j) == "cut":
                break
            if is_motion(j):
                donors.append(j)
                break
            j -= 1
        if not donors:
            continue
        half = (steal + len(donors) - 1) // len(donors)
        for d in donors:
            give = min(half, steal, donor_cap - plan[d])
            if give > 0:
                plan[d] += give
                steal -= give
            if steal <= 0:
                break
        # не пристроенный излишек остаётся в холде (корректность суммы)
        plan[i] = max_hold + steal
    return plan



def _rife_between(frame_a, frame_b, n_mids, workdir, tag, ts=None, tta=False):
    """
    n_mids промежуточных кадров, каждый предсказан напрямую из РЕАЛЬНОЙ
    пары. ts — явные таймстепы («живое движение»), иначе равномерные.
    """
    n = int(n_mids)
    if n <= 0:
        return []
    if ts is None or len(ts) != n:
        ts = [(j + 1) / (n + 1) for j in range(n)]
    out = []
    try:
        prev_t, prev_path = None, None
        for j, t in enumerate(ts):
            mid = os.path.join(workdir, f"rf_{tag}_{j}.png")
            if prev_t is not None and abs(t - prev_t) < 0.015:
                shutil.copy2(prev_path, mid)   # почти одинаковый шаг — бережём GPU
            else:
                ai_tools.rife_pair(frame_a, frame_b, mid, t=t, tta=tta)
            out.append(mid)
            prev_t, prev_path = t, mid
        return out
    except Exception:
        for p in out:
            try: os.remove(p)
            except OSError: pass
        return None


# ---------------------------------------------------------------------------
# Переиспользуемые стадии. Порядок: build_plan -> execute_interpolation ->
# apply_upscale -> apply_polish. neural_restore() ниже — лишь вызов этих
# стадий подряд; любую стадию можно вызвать отдельно (DESIGN.md, закон 1).
# ---------------------------------------------------------------------------

def build_plan(info, analysis, target_fps, factor, src_fps, *,
               easing=True, ease_span=3, ease_strength=0.75,
               hold_compact=True, hold_min=3,
               budget="balanced", cloud_ready=False,
               max_cloud_segments=6, cloud_segment_pairs=4,
               log=lambda m: None):
    """Анализ -> план исполнения (маршрутизация, dt-планы, холды, easing).
    Чистая функция чисел: кадры не трогает."""
    has_dt = bool(analysis) and float(analysis[0].get("dt") or 0) > 0
    out_fps = float(target_fps or (25 if has_dt else src_fps * factor))
    pair_dt = {r["pair"]: r.get("dt", 0.0) for r in analysis}

    # базовый план кадров: НАКОПИТЕЛЬНОЕ округление вместо round() на пару.
    # round(dt*fps) систематически плывёт дробным темпом: 30->48fps даёт
    # round(1.6)=2 на каждой паре = +25% длительности. Кумулятивный floor
    # сохраняет общую длительность с точностью до одного кадра.
    n_pairs = max(len(analysis), (max(pair_dt) + 1) if pair_dt else 0)
    dt_default = 0.0
    if pair_dt:
        pos = [v for v in pair_dt.values() if v > 0]
        dt_default = sorted(pos)[len(pos) // 2] if pos else (1.0 / max(src_fps, 1))
    base = {}
    acc_prev = 0.0
    acc = 0.0
    for i in range(n_pairs):
        acc += max(float(pair_dt.get(i, dt_default)), 0.0) * out_fps
        base[i] = max(1, min(int(acc) - int(acc_prev), 16))
        acc_prev = acc

    frame_plan = {}   # поверх base кладёт сжатие паузов (_compact_holds)

    def pair_frames(i):
        if i in frame_plan:
            return frame_plan[i]
        return base.get(i, max(1, min(int(round(
            (dt_default or 1.0 / max(src_fps, 1)) * out_fps)), 16)))

    actions, segments, ncloud = plan_routing(
        analysis, budget=budget, cloud_ready=cloud_ready,
        max_segments=max_cloud_segments,
        cloud_segment_pairs=cloud_segment_pairs, factor=factor)

    if hold_compact and analysis:
        def _base(i):
            return base.get(i, 1)
        try:
            frame_plan.update(_compact_holds(analysis, actions, _base,
                                             max_hold=max(1, int(hold_min))))
            touched = sum(1 for r in analysis
                          if frame_plan.get(r["pair"], 99) < _base(r["pair"]))
            if touched:
                log(f"Сжатие пауз: укорочено холдов — {touched} "
                    f"(кадры отданы соседнему движению)")
        except Exception as e:
            log(f"[!] hold-compact выключен: {e}")

    ease_ts = {}
    if easing and out_fps > src_fps * 1.15:
        try:
            ease_ts = _easing_map(analysis, pair_dt, pair_frames,
                                  span=ease_span, strength=ease_strength)
            if ease_ts:
                log(f"Живое движение: сплайн span={ease_span} "
                    f"strength={ease_strength*100:.0f}% ({len(ease_ts)} пар)")
        except Exception as e:
            log(f"[!] easing выключен: {e}")

    seg_map = {}
    for (a, b) in segments:
        for p in range(a, b + 1):
            seg_map[p] = (a, b)
    if budget != "eco":
        log(f"Облако: {ncloud} сегмент(ов)"
            if cloud_ready else "Облако: не настроен (ключ) -> всё локально")

    return {
        "out_fps": out_fps, "pair_dt": pair_dt, "frame_plan": frame_plan,
        "pair_frames": pair_frames, "actions": actions, "segments": segments,
        "seg_map": seg_map, "ease_ts": ease_ts,
        "need_interp": out_fps > src_fps * 1.15,
    }


def execute_interpolation(frames, plan, workdir, engines, *, prompt="",
                          tta=False, log=lambda m: None, prog=None,
                          cancel_check=None):
    """Заполняет промежутки по плану. -> (out_dir, n, stats) | None (отмена)."""
    prog = prog or (lambda p, m="": None)
    out_dir = os.path.join(workdir, "out")
    os.makedirs(out_dir, exist_ok=True)
    idx = [0]

    def emit(src):
        idx[0] += 1
        shutil.copy2(src, os.path.join(out_dir, f"frame_{idx[0]:04d}.png"))

    pair_frames = plan["pair_frames"]
    actions = plan["actions"]
    ease_ts = plan["ease_ts"]
    seg_map = plan["seg_map"]
    n = len(frames)
    if plan["need_interp"] and not engines["rife"]:
        log("[!] RIFE не установлен — вставки будут дубликатами")

    i = 0
    covered_until = -1
    seg_failed = set()
    cloud_done = 0
    rife_calls = 0

    while i < n:
        if cancel_check and cancel_check():
            return None
        if i > covered_until:
            emit(frames[i])
        if i == n - 1 or not plan["need_interp"] or i <= covered_until:
            i += 1
            continue

        act = actions.get(i, "rife")
        base_pct = 28 + (i / n) * 55

        def _cp(p, m=""):
            prog(min(base_pct + p * 0.25, 90), m)

        if act == "dup":
            for _ in range(pair_frames(i) - 1):
                emit(frames[i])
            i += 1
            continue

        if act == "cloud" and i in seg_map and i not in seg_failed:
            a, b = seg_map[i]
            got = _cloud_segment(frames, a, b, pair_frames,
                                 os.path.join(workdir, f"seg_{a}"),
                                 prompt, _cp, cancel_check)
            if got:
                for pth in got:
                    emit(pth)
                covered_until = b
                cloud_done += 1
                i = b + 1
                continue
            for p_ in range(a, b + 1):
                actions[p_] = "rife"
            seg_failed.add(i)
            if cancel_check and cancel_check():
                return None

        mids = _rife_between(frames[i], frames[i + 1],
                             pair_frames(i) - 1, workdir, str(i),
                             ts=ease_ts.get(i), tta=tta)
        if mids is None:
            for _ in range(pair_frames(i) - 1):
                emit(frames[i])
        else:
            rife_calls += len(mids)
            for m in mids:
                emit(m)
            for m in mids:
                try: os.remove(m)
                except OSError: pass
        i += 1

    return out_dir, idx[0], {"rife_calls": rife_calls, "cloud_done": cloud_done}


def apply_upscale(out_dir, workdir, *, scale=2, model="realesrgan-x4plus",
                  detail_keep=40, log=lambda m: None, prog=None):
    """POST-апскейл ВСЕХ финальных кадров + blend оригинала.
    -> (out_dir, n, done). Движок обязан быть (проверка на вызывающем)."""
    prog = prog or (lambda p, m="": None)
    paths = _frame_paths(out_dir)
    if not paths:
        return out_dir, 0, False
    prog(88, f"POST: ESRGAN x{scale} по {len(paths)} кадрам...")
    src_for_esr = os.path.join(workdir, "for_esr")
    os.makedirs(src_for_esr, exist_ok=True)
    for f in paths:
        shutil.copy2(f, os.path.join(src_for_esr, os.path.basename(f)))
    result, w = _esrgan_post(src_for_esr, workdir, scale, model, detail_keep)
    if w:
        log("[!] " + w)
    if not result:
        return out_dir, len(paths), False
    new_out = os.path.join(workdir, "post_out")
    os.makedirs(new_out, exist_ok=True)
    for i2, f in enumerate(result, 1):
        shutil.copy2(f, os.path.join(new_out, f"frame_{i2:04d}.png"))
    return new_out, len(result), True


def apply_polish(out_dir, workdir, out_fps, *, esrgan_done=False,
                 line_clean=True, n_frames=0):
    """Полишинг/чистка линий (edge-aware, когда ESRGAN не работал). -> out_dir."""
    pol = os.path.join(workdir, "pol")
    os.makedirs(pol, exist_ok=True)
    ff = find_ffmpeg()
    r = subprocess.run(
        [ff, "-hide_banner", "-y", "-loglevel", "error",
         "-framerate", f"{out_fps:.4f}",
         "-i", os.path.join(out_dir, "frame_%04d.png"),
         "-vf", _polish_vf(esrgan_done, line_clean),
         os.path.join(pol, "frame_%04d.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0 and len(os.listdir(pol)) >= max(1, n_frames) * 0.9:
        return pol
    return out_dir


# ---------------------------------------------------------------------------
# Главный вход
# ---------------------------------------------------------------------------

def neural_restore(input_path, output_path=None,
                   interp_factor=None, target_fps=None,
                   enhance=True,                 # POST ESRGAN
                   pre_denoise=True,             # PRE лёгкий временной денойз
                   esrgan_scale=2, esrgan_model="realesr-animevideov3",
                   detail_keep=40,
                   budget="balanced",
                   max_cloud_segments=6,
                   cloud_segment_pairs=4,
                   prompt="",
                   polish=True,
                   easing=True,               # «живое движение» (сплайн скорости)
                   ease_span=3,               # охват сплайна в ключах (1..4)
                   ease_strength=0.75,        # доля сплайна (0=линейно, 1=макс)
                   hold_compact=True,         # сжатие мёртвых пауз источника
                   hold_min=3,                # до скольки кадров укорачивать холд
                   line_clean=True,           # чистка линий без роста пикселей
                   allow_cloud=True,          # false -> облако не зовём даже с ключом
                   antiflicker=False,         # RIFE TTA (-z): анти-дрожание, ~x2 цены
                                              # (активна, когда ESRGAN не работал)
                   on_log=None,
                   progress_callback=None,
                   cancel_check=None):
    if not os.path.isfile(input_path):
        raise FileNotFoundError(input_path)
    if not output_path:
        base, _ = os.path.splitext(input_path)
        output_path = base + "_neural.mp4"

    def log(m):
        if on_log:
            on_log(m)

    def prog(p, m=""):
        if progress_callback:
            progress_callback(p, m)

    engines = ai_tools.engines_status()
    cloud_ready = bool(allow_cloud) and cloud_flf2v.is_configured()

    info = get_info(input_path)
    src_fps = float(info.get("fps") or 30) or 30
    src_w = int(info.get("width") or 0)

    if interp_factor:
        factor = max(1, int(interp_factor))
    elif target_fps:
        factor = max(1, round(target_fps / src_fps))
    else:
        factor = max(1, min(4, round(24 / src_fps)))
    factor = 1 if factor <= 1 else (2 if factor <= 2 else 4 if factor <= 4 else 8)

    workdir = tempfile.mkdtemp(prefix="neural_")
    try:
        # 1. кадры
        prog(2, "Извлечение кадров...")
        frames_dir = os.path.join(workdir, "frames")
        extract_frames(input_path, frames_dir)
        raw = _frame_paths(frames_dir)
        log(f"Кадров: {len(raw)} @ {src_fps:.1f} fps"
            + (" (VFR)" if info.get("vfr") == "1" else ""))
        if not raw:
            raise RuntimeError("Нет кадров")

        # 2. анализ
        prog(6, "Анализ движения...")
        analysis = analyze_video(input_path,
                                 progress_callback=lambda p, m: prog(6 + p * 0.14, m),
                                 cancel_check=cancel_check)
        if cancel_check and cancel_check():
            return None, True
        log(print_report(analysis))

        # 3. PRE: лёгкий временной денойз (помогает потоку RIFE)
        frames = raw
        if pre_denoise:
            prog(20, "PRE: временной денойз...")
            frames, w = _light_temporal(frames_dir, workdir)
            if w:
                log("[!] " + w)

        # 4. план исполнения (маршрутизация, сжатие пауз, easing) — стадия
        plan = build_plan(info, analysis, target_fps, factor, src_fps,
                          easing=easing, ease_span=ease_span,
                          ease_strength=ease_strength,
                          hold_compact=hold_compact, hold_min=hold_min,
                          budget=budget, cloud_ready=cloud_ready,
                          max_cloud_segments=max_cloud_segments,
                          cloud_segment_pairs=cloud_segment_pairs, log=log)
        out_fps = plan["out_fps"]
        pair_dt = plan["pair_dt"]

        # 5. интерполяция — стадия
        res = execute_interpolation(frames, plan, workdir, engines,
                                    prompt=prompt, tta=antiflicker, log=log,
                                    prog=prog, cancel_check=cancel_check)
        if res is None:
            return None, True
        out_dir, idx, stats = res
        rife_calls = stats["rife_calls"]
        cloud_done = stats["cloud_done"]

        # 6. POST: апскейл — отдельная операция (опциональна)
        esrgan_done = False
        if enhance and engines["esrgan"] and idx:
            out_dir, idx, esrgan_done = apply_upscale(
                out_dir, workdir, scale=esrgan_scale, model=esrgan_model,
                detail_keep=detail_keep, log=log, prog=prog)
        elif enhance and not engines["esrgan"]:
            log("[!] ESRGAN не установлен — POST пропущен")

        # 6.5 полишинг / чистка линий — отдельная операция
        # (без ESRGAN включает edge-aware режим: качество без роста пикселей)
        if polish and idx:
            prog(94, "Чистка линий..." if (line_clean and not esrgan_done) else "Полишинг...")
            out_dir = apply_polish(out_dir, workdir, out_fps,
                                   esrgan_done=esrgan_done,
                                   line_clean=line_clean, n_frames=idx)

        # 7. сборка
        prog(96, "Сборка...")
        assemble_frames(out_dir, output_path, fps=out_fps)

        # 8. отчёт
        dur_in = sum(pair_dt.values()) or (len(analysis) * (1.0 / max(src_fps, 1)))
        dur_out = idx / out_fps
        rep = [print_report(analysis), "",
               f"Вход:  {len(raw)} кадров, ~{dur_in:.2f} с"
               + (" (VFR)" if info.get("vfr") == "1" else f" @ {src_fps:.1f} fps"),
               f"Выход: {idx} кадров @ {out_fps:.0f} fps, {dur_out:.2f} с "
               f"(темп: {'сохранён' if abs(dur_out - dur_in) < 0.6 else 'сдвиг'})",
               f"RIFE-кадров синтезировано: {rife_calls}",
               f"Облачных сегментов: {cloud_done}",
               f"Стадии: pre-денойз={'да' if pre_denoise else 'нет'} "
               f"POST-ESRGAN={'да' if enhance and engines['esrgan'] else 'нет'} "
               f"полинг={'да' if polish else 'нет'}"
               + (f" чистка_линий={'да' if (line_clean and not esrgan_done) else 'нет'}")]
        report_path = os.path.splitext(output_path)[0] + "_report.txt"
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("\n".join(rep))
        prog(100, "Готово")
        return output_path, report_path

    finally:
        shutil.rmtree(workdir, ignore_errors=True)
