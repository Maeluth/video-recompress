"""Облачные FLF2V-движки (first-last-frame -> video).

Для «тупиковых» пар кадров, где локальный RIFE бессилен (сильный морфинг,
перестройка пространства): отправляем кадр A и кадр B в облачную видеомодель
и получаем настоящие промежуточные кадры.

Провайдеры (ключ пользователя, не наш):
- fal.ai  (wan-flf2v и др.)
- Replicate (LTX-Video FLF2V)
- LTX API (ltx-2 pro, last_frame_uri)

Все три принимают 2 картинки и отдают видео между ними.
"""

import os
import sys
import json
import time
import base64
import urllib.request
import urllib.error


# ---------------------------------------------------------------------------
# Каталог моделей: готовые варианты + что они умеют
# ---------------------------------------------------------------------------

MODEL_CATALOG = [
    {
        "id": "fal/wan-flf2v",
        "provider": "fal",
        "model": "fal-ai/wan-flf2v",
        "label": "Wan 2.1 FLF2V (fal.ai) — качество/цена, ~1 мин",
        "resolutions": ["480p", "720p"],
        "est_usd": 0.05,
        "notes": "Отличная связность движения. Принимает base64-картинки.",
    },
    {
        "id": "replicate/ltx-flf2v",
        "provider": "replicate",
        "model": "lightricks/ltx-video-flf2v",
        "label": "LTX-Video FLF2V (Replicate) — быстрая",
        "resolutions": ["512p"],
        "est_usd": 0.02,
        "notes": "Очень быстрая, чуть ниже детализация.",
    },
    {
        "id": "ltx/api-flf2v",
        "provider": "ltx",
        "model": "ltx-2-5-pro",
        "label": "LTX-2.5 Pro (api.ltx.io) — максимум качества",
        "resolutions": ["1080p"],
        "est_usd": 0.30,
        "notes": "Дороже, лучшее движение и детализация.",
    },
]


def catalog():
    return list(MODEL_CATALOG)


def estimate_cost(model_id, n_calls):
    """Грубая оценка стоимости в USD (цены в каталоге — ориентировочные,
    можно переопределить в ai_cloud.json ключом \"prices\": {model_id: usd})."""
    m = get_model_info(model_id)
    prices = load_config().get("prices", {})
    per = prices.get(model_id, m.get("est_usd", 0))
    return round(n_calls * per, 3)


# ---------------------------------------------------------------------------
# Конфиг провайдера
# ---------------------------------------------------------------------------

def config_path():
    if getattr(sys, "frozen", False):
        root = os.path.dirname(sys.executable)
    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "ai_cloud.json")


def load_config():
    p = config_path()
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"provider": "fal", "api_key": "", "model_id": "fal/wan-flf2v"}


def save_config(cfg):
    with open(config_path(), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get_model_info(model_id):
    for m in MODEL_CATALOG:
        if m["id"] == model_id:
            return m
    raise ValueError(f"Неизвестная модель: {model_id}")


def is_configured():
    cfg = load_config()
    return bool(cfg.get("api_key"))


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def _img_data_url(path):
    """PNG/JPG -> base64 data URL (fal и replicate принимают data URI)."""
    with open(path, "rb") as f:
        data = f.read()
    ext = path.lower().rsplit(".", 1)[-1]
    mime = "image/png" if ext == "png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _http_json(url, method="GET", headers=None, body=None, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"HTTP {e.code}: {detail}")


def _download_file(url, dest, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": "VideoToolkit/2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(1024 * 512)
            if not chunk:
                break
            f.write(chunk)
    return dest


# ---------------------------------------------------------------------------
# Генерация видео между кадрами
# ---------------------------------------------------------------------------

def generate_between(first_png, last_png, prompt="", model_id=None,
                     num_frames=9, fps=24, progress_callback=None,
                     cancel_check=None):
    """
    Генерирует короткий видеоролик от first_png до last_png.

    num_frames: сколько кадров просим (у Wan/фала 4n+1: 9, 17, 25, ...).
    Возвращает путь к скачанному mp4 или None при отмене/ошибке.
    """
    cfg = load_config()
    if not cfg.get("api_key"):
        raise RuntimeError("API-ключ не настроен (Настройки -> Нейро-облако)")
    model = get_model_info(model_id or cfg.get("model_id", "fal/wan-flf2v"))

    provider = model["provider"]
    if provider == "fal":
        return _fal_generate(cfg["api_key"], model, first_png, last_png,
                             prompt, num_frames, progress_callback, cancel_check)
    elif provider == "replicate":
        return _replicate_generate(cfg["api_key"], model, first_png, last_png,
                                   num_frames, progress_callback, cancel_check)
    elif provider == "ltx":
        return _ltx_generate(cfg["api_key"], model, first_png, last_png,
                             prompt, num_frames, fps, progress_callback, cancel_check)
    raise ValueError(f"Неизвестный провайдер: {provider}")


# ---------------- fal.ai ----------------

def _fal_generate(api_key, model, first_png, last_png, prompt, num_frames,
                  progress_callback, cancel_check):
    req_id = None

    def submit():
        nonlocal req_id
        body = {
            "first_frame_url": _img_data_url(first_png),
            "last_frame_url": _img_data_url(last_png),
            "prompt": prompt or "The action continues smoothly between the two frames, consistent motion",
            "resolution": "720p",
            "output_format": "mp4",
            "duration": max(1, round(num_frames / 24, 1)),
        }
        r = _http_json(
            f"https://queue.fal.run/{model['model']}",
            method="POST",
            headers={"Authorization": f"Key {api_key}",
                     "Content-Type": "application/json"},
            body=body,
        )
        req_id = r["request_id"]
        return r

    submit()
    status_url = f"https://queue.fal.run/{model['model']}/requests/{req_id}"
    result_url = status_url

    waited = 0
    while waited < 900:
        if cancel_check and cancel_check():
            return None
        time.sleep(4)
        waited += 4
        if progress_callback:
            progress_callback(min(5 + waited, 90), f"Облако генерирует... {waited}с")
        st = _http_json(result_url, headers={"Authorization": f"Key {api_key}"})
        status = st.get("status")
        if status == "COMPLETED":
            payload = st.get("payload", st)
            video_url = None
            v = payload.get("video")
            if isinstance(v, dict):
                video_url = v.get("url") or v.get("video_url")
            elif isinstance(v, str):
                video_url = v
            if not video_url:
                raise RuntimeError(f"Нет URL видео в ответе: {json.dumps(payload)[:300]}")
            out = os.path.join(os.path.dirname(first_png), f"cloud_{req_id}.mp4")
            _download_file(video_url, out)
            return out
        elif status in ("FAILED", "ERROR"):
            raise RuntimeError(f"Генерация не удалась: {json.dumps(st)[:300]}")
    raise TimeoutError("Облако не ответило за 15 минут")


# ---------------- Replicate ----------------

def _replicate_generate(api_key, model, first_png, last_png, num_frames,
                        progress_callback, cancel_check):
    m = model["model"]
    version = None
    # узнать последнюю версию модели
    info = _http_json(f"https://api.replicate.com/v1/models/{m}",
                      headers={"Authorization": f"Bearer {api_key}"})
    if info.get("latest_version"):
        version = info["latest_version"]["id"]

    body = {
        "input": {
            "first_frame": _img_data_url(first_png),
            "last_frame": _img_data_url(last_png),
            "num_frames": num_frames,
            "frame_rate": 8,
            "prompt": "smooth continuous motion between the two keyframes",
        }
    }
    url = (f"https://api.replicate.com/v1/models/{m}/predictions" if version is None
           else "https://api.replicate.com/v1/predictions")
    if version:
        body["version"] = version

    pred = _http_json(url, method="POST",
                      headers={"Authorization": f"Bearer {api_key}",
                              "Content-Type": "application/json"},
                      body=body)
    poll_url = pred["urls"]["get"] if "urls" in pred else \
        f"https://api.replicate.com/v1/predictions/{pred['id']}"

    waited = 0
    while waited < 900:
        if cancel_check and cancel_check():
            return None
        time.sleep(4)
        waited += 4
        if progress_callback:
            progress_callback(min(5 + waited, 90), f"Replicate генерирует... {waited}с")
        st = _http_json(poll_url, headers={"Authorization": f"Bearer {api_key}"})
        status = st.get("status")
        if status == "succeeded":
            outp = st.get("output")
            if isinstance(outp, str):
                video_url = outp
            elif isinstance(outp, list) and outp:
                video_url = outp[0]
            else:
                raise RuntimeError("Replicate вернула пустой вывод")
            out = os.path.join(os.path.dirname(first_png), f"cloud_rep_{pred.get('id','x')}.mp4")
            _download_file(video_url, out)
            return out
        elif status in ("failed", "canceled"):
            raise RuntimeError(f"Replicate ошибка: {st.get('error')}")
    raise TimeoutError("Replicate не ответила за 15 минут")


# ---------------- LTX API ----------------

def _ltx_generate(api_key, model, first_png, last_png, prompt, num_frames, fps,
                  progress_callback, cancel_check):
    body = {
        "model": model["model"],
        "image_uri": _img_data_url(first_png),
        "last_frame_uri": _img_data_url(last_png),
        "prompt": prompt or "smooth continuous motion between the two keyframes",
        "duration": max(1, round(num_frames / max(fps, 1))),
        "fps": fps,
        "resolution": "1280x720",
    }
    r = _http_json("https://api.ltx.io/v2/image-to-video",
                   method="POST",
                   headers={"Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json"},
                   body=body)
    job_id = r.get("id") or r.get("job_id")
    status_url = f"https://api.ltx.io/v2/videos/{job_id}"

    waited = 0
    while waited < 900:
        if cancel_check and cancel_check():
            return None
        time.sleep(5)
        waited += 5
        if progress_callback:
            progress_callback(min(5 + waited, 90), f"LTX генерирует... {waited}с")
        st = _http_json(status_url, headers={"Authorization": f"Bearer {api_key}"})
        status = st.get("status")
        if status in ("complete", "succeeded", "ready"):
            video_url = None
            for key in ("video_url", "url", "download_url"):
                if st.get(key):
                    video_url = st[key]
                    break
            if not video_url:
                raise RuntimeError(f"LTX: нет URL видео: {json.dumps(st)[:300]}")
            out = os.path.join(os.path.dirname(first_png), f"cloud_ltx_{job_id}.mp4")
            _download_file(video_url, out)
            return out
        elif status in ("failed", "error"):
            raise RuntimeError(f"LTX ошибка: {json.dumps(st)[:300]}")
    raise TimeoutError("LTX не ответила за 15 минут")
