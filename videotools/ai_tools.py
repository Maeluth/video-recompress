"""Менеджер локальных AI-движков: Real-ESRGAN и RIFE (ncnn-vulkan).

Движки — портативные exe с Vulkan-бэкендом (работают на Intel/AMD/NVIDIA).
Скачиваются один раз в папку ai_engines/ рядом с программой.
"""

import os
import sys
import zipfile
import shutil
import subprocess
import urllib.request

from .ffmpeg import find_ffmpeg

# --- URL источников ---

# Официальный пакет Real-ESRGAN ncnn-vulkan (exe + модели), ~43 МБ
ESRGAN_URL = ("https://github.com/xinntao/Real-ESRGAN/releases/download/"
              "v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip")
ESRGAN_DIR = "esrgan"

# RIFE: nihui/rife-ncnn-vulkan — полный архив 412 МБ (все модели).
# Мы хостим slim-версию (exe + модель rife-v4.6, ~15 МБ) на своём релизе.
RIFE_SLIM_URL = None  # заполнится после загрузки slim-архива в наш репозиторий
RIFE_FULL_URL = ("https://github.com/nihui/rife-ncnn-vulkan/releases/download/"
                 "20221029/rife-ncnn-vulkan-20221029-windows.zip")
RIFE_DIR = "rife"

RIFE_MODEL = "rife-v4.6"   # используемая модель


def base_dir():
    """Папка для AI-движков (рядом с exe или в папке проекта)."""
    if getattr(sys, "frozen", False):
        root = os.path.dirname(sys.executable)
    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(root, "ai_engines")
    os.makedirs(d, exist_ok=True)
    return d


def esrgan_exe():
    d = os.path.join(base_dir(), ESRGAN_DIR)
    want = (("realesrgan-ncnn-vulkan", "realesrgan-ncnn-vulkan.exe")
            if os.name != "nt" else ("realesrgan-ncnn-vulkan.exe",))
    for root, _dirs, files in os.walk(d):
        for w in want:
            if w in files:
                return os.path.join(root, w)
    return None


def esrgan_models_dir():
    if not esrgan_exe():
        return None
    d = os.path.join(os.path.dirname(esrgan_exe()), "models")
    if os.path.isdir(d) and any(f.endswith(".bin") for f in os.listdir(d)):
        return d
    return None


def esrgan_available_models():
    d = esrgan_models_dir()
    if not d:
        return []
    return sorted(f[:-4] for f in os.listdir(d) if f.endswith(".bin"))


def rife_exe():
    d = os.path.join(base_dir(), RIFE_DIR)
    want = (("rife-ncnn-vulkan", "rife-ncnn-vulkan.exe")
            if os.name != "nt" else ("rife-ncnn-vulkan.exe",))
    for root, _dirs, files in os.walk(d):
        for w in want:
            if w in files:
                return os.path.join(root, w)
    return None


def rife_model_dir():
    if not rife_exe():
        return None
    cand = os.path.join(os.path.dirname(rife_exe()), "models", RIFE_MODEL)
    if os.path.isdir(cand):
        return cand
    # slim-вариант: модель лежит прямо в папке rife/
    cand2 = os.path.join(os.path.dirname(rife_exe()), RIFE_MODEL)
    if os.path.isdir(cand2):
        return cand2
    return None


def has_esrgan():
    return esrgan_exe() is not None and esrgan_models_dir() is not None


def has_rife():
    return rife_exe() is not None and rife_model_dir() is not None


def sd_cli():
    d = os.path.join(base_dir(), "sd")
    want = (("sd-cli", "sd-cli.exe") if os.name != "nt"
            else ("sd-cli.exe",))
    for root_, _dirs, files in os.walk(d):
        for w in want:
            if w in files:
                return os.path.join(root_, w)
    return None


def sd_model_path():
    d = os.path.join(base_dir(), "sd", "models")
    if not os.path.isdir(d):
        return None
    for root_, _dirs, files in os.walk(d):
        for f in sorted(files):
            if f.endswith((".gguf", ".safetensors", ".ckpt", ".pth")):
                return os.path.join(root_, f)
    return None


def has_sd():
    return sd_cli() is not None


SD_WIN_VULKAN_URL = ("https://github.com/leejet/stable-diffusion.cpp/releases/"
                     "download/master-1307-0a45f1e/"
                     "sd-master-0a45f1e-bin-win-vulkan-x64.zip")
SD_LINUX_VULKAN_URL = ("https://github.com/leejet/stable-diffusion.cpp/releases/"
                       "download/master-1307-0a45f1e/"
                       "sd-master-0a45f1e-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip")
SD_MODEL_URL = ("https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/"
                "resolve/main/v1-5-pruned-emaonly.safetensors")


def install_sd(progress_callback=None, cancel_check=None):
    """Бинарники sd-cli/sd-server (Vulkan). Модель — отдельно, download_sd_model."""
    if has_sd():
        return True
    bd = os.path.join(base_dir(), "sd")
    os.makedirs(bd, exist_ok=True)
    url = SD_WIN_VULKAN_URL if os.name == "nt" else SD_LINUX_VULKAN_URL
    zp = os.path.join(bd, "sd.zip")
    try:
        if progress_callback:
            progress_callback(5, "stable-diffusion.cpp (~33 МБ)...")
        _download_any(url, zp, progress_callback, cancel_check)
        import zipfile
        with zipfile.ZipFile(zp) as z:
            z.extractall(bd)
        for root_, _d, files in os.walk(bd):
            for f in files:
                if f in ("sd-cli", "sd-server") or f.endswith((".so", ".dll")):
                    try:
                        os.chmod(os.path.join(root_, f), 0o755)
                    except OSError:
                        pass
        os.remove(zp)
        return has_sd()
    finally:
        if os.path.exists(zp):
            try: os.remove(zp)
            except OSError: pass


def download_sd_model(progress_callback=None, cancel_check=None, url=None):
    """~2 ГБ с докачкой по Range (уроки плохого сети). В sd/models/."""
    d = os.path.join(base_dir(), "sd", "models")
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, "v1-5-pruned-emaonly.safetensors")
    if os.path.exists(dest) and os.path.getsize(dest) > 1_000_000:
        return dest
    u = url or SD_MODEL_URL
    hdr = {"User-Agent": "VideoToolkit/2"}
    pos = os.path.getsize(dest) if os.path.exists(dest) else 0
    if pos:
        hdr["Range"] = "bytes=%d-" % pos
    req = urllib.request.Request(u, headers=hdr)
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = pos + int(resp.headers.get("Content-Length") or 0)
        mode = "ab" if pos else "wb"
        got = pos
        with open(dest, mode) as f:
            while True:
                if cancel_check and cancel_check():
                    return None
                chunk = resp.read(1024 * 512)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if progress_callback and total:
                    progress_callback(int(got * 100 / total),
                                      "модель SD1.5: %.0f/%.0f МБ" %
                                      (got / 1048576, total / 1048576))
    return dest


def engines_status():
    return {"esrgan": has_esrgan(), "rife": has_rife(), "sd": has_sd()}


# ---------------------------------------------------------------------------
# Загрузка
# ---------------------------------------------------------------------------

# Зеркала GitHub (основной URL иногда режет соединение)
_MIRRORS = [
    "",
    "https://gh-proxy.com/",
    "https://mirror.ghproxy.com/",
    "https://ghfast.top/",
]


def _download_any(url, dest, progress_callback=None, cancel_check=None):
    last_err = None
    for i, pre in enumerate(_MIRRORS):
        u = pre + url if pre else url
        try:
            if i > 0 and progress_callback:
                progress_callback(0, f"Зеркало #{i + 1}...")
            if _download(u, dest, progress_callback, cancel_check):
                return True
            return False  # отмена
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Все зеркала не сработали: {last_err}")


def _download(url, dest, progress_callback=None, cancel_check=None):
    req = urllib.request.Request(url, headers={"User-Agent": "VideoToolkit/2"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        with open(dest, "wb") as f:
            while True:
                if cancel_check and cancel_check():
                    return False
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_callback and total:
                    mb = done / (1024 * 1024)
                    tmb = total / (1024 * 1024)
                    progress_callback(int(done * 100 / total),
                                      f"{mb:.0f}/{tmb:.0f} МБ")
    return True


def _unzip_flat_exclude_all_but(zip_path, dest_dir, keep_names=None):
    """Распаковывает zip, перенося файлы из верхнего каталога архива в dest_dir.

    keep_names: если задан (list), оставляем только пути, содержащие эти подстроки,
    плюс сами exe/dll.
    """
    os.makedirs(dest_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            low = name.lower()
            if keep_names:
                keep = any(k.lower() in low for k in keep_names) or \
                       low.endswith(".exe") or low.endswith(".dll")
                if not keep:
                    continue
            # срезаем верхние папки архива
            parts = name.replace("\\", "/").split("/")
            rel = parts[-1]
            if "models" in parts:
                idx = parts.index("models")
                rel = "/".join(parts[idx:])
            target = os.path.join(dest_dir, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while True:
                    data = src.read(1024 * 256)
                    if not data:
                        break
                    out.write(data)


def install_esrgan(progress_callback=None, cancel_check=None):
    if has_esrgan():
        return True
    bd = base_dir()
    zp = os.path.join(bd, "esrgan.zip")
    try:
        if progress_callback:
            progress_callback(0, "Скачивание Real-ESRGAN (~43 МБ)...")
        if not _download_any(ESRGAN_URL, zp, progress_callback, cancel_check):
            return False
        if progress_callback:
            progress_callback(95, "Распаковка...")
        _unzip_flat_exclude_all_but(zp, os.path.join(bd, ESRGAN_DIR))
        return has_esrgan()
    finally:
        if os.path.exists(zp):
            os.remove(zp)


def install_rife(progress_callback=None, cancel_check=None):
    """Ставит RIFE: сначала slim (если настроен), иначе полный архив."""
    if has_rife():
        return True
    bd = base_dir()
    url = RIFE_SLIM_URL or RIFE_FULL_URL
    zp = os.path.join(bd, "rife.zip")
    try:
        if progress_callback:
            size_hint = "15 МБ" if RIFE_SLIM_URL else "412 МБ (большой архив!)"
            progress_callback(0, f"Скачивание RIFE ({size_hint})...")
        if not _download(url, zp, progress_callback, cancel_check):
            return False
        if progress_callback:
            progress_callback(95, "Распаковка...")
        rife_dir = os.path.join(bd, RIFE_DIR)
        if RIFE_SLIM_URL:
            _unzip_flat_exclude_all_but(zp, rife_dir)
        else:
            # полный архив: берём только exe+dll+модель rife-v4.6
            _unzip_flat_exclude_all_but(
                zp, rife_dir,
                keep_names=[f"models/{RIFE_MODEL}", f"models\\{RIFE_MODEL}"])
        return has_rife()
    finally:
        if os.path.exists(zp):
            os.remove(zp)


# ---------------------------------------------------------------------------
# Вызов движков
# ---------------------------------------------------------------------------

def run_esrgan(input_dir, output_dir, scale=2, model="realesr-animevideov3",
               tile=0, gpu_id=None):
    """Улучшает ВСЕ изображения из input_dir -> output_dir (режим папки exe).

    Если запрошенной модели нет — берёт доступную, а не падает.

    ВАЖНО: realesrgan-x4plus имеет ФИКСИРОВАННЫЙ апскейл x4;
    -s 2 на этом exe даёт тайловый патчворк (баг сборки тайлов).
    Поэтому у x4plus всегда просим -s 4, нужный масштаб доводим
    даунскейлом ffmpeg.
    """
    exe = esrgan_exe()
    if not exe:
        raise FileNotFoundError("Real-ESRGAN не установлен")
    mdir = esrgan_models_dir()
    native_scale = scale
    if mdir:
        avail = esrgan_available_models()
        if avail and not any(f == f"{model}" for f in avail):
            preferred = [m for m in ("realesr-animevideov3", "realesrgan-x4plus")
                         if m in avail]
            model = preferred[0] if preferred else avail[0]
        if model == "realesrgan-x4plus":
            native_scale = 4
    os.makedirs(output_dir, exist_ok=True)
    cmd = [exe, "-i", input_dir, "-o", output_dir,
           "-n", model, "-s", str(native_scale), "-f", "png"]
    if mdir:
        cmd.extend(["-m", mdir])
    if tile:
        cmd.extend(["-t", str(tile)])
    if gpu_id is not None:
        cmd.extend(["-g", str(gpu_id)])
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ESRGAN ошибка: {proc.stderr[:400]}")

    # доводим x{native} -> x{scale}
    if native_scale != scale:
        ff = find_ffmpeg()
        names = sorted(f for f in os.listdir(output_dir) if f.endswith(".png"))
        if names:
            import re as _re
            m = _re.search(r"(\d+)\.png$", names[0])
            first_num = m.group(1) if m else None
            tmp_dir = output_dir + "_rs"
            os.makedirs(tmp_dir, exist_ok=True)
            frac = scale / native_scale
            in_pat = os.path.join(output_dir, names[0][:m.start()] + "%04d" + ".png") if m else None
            r = None
            if in_pat and first_num:
                r = subprocess.run(
                    [ff, "-hide_banner", "-y", "-loglevel", "error",
                     "-framerate", "100", "-start_number", first_num,
                     "-i", in_pat,
                     "-vf", f"scale=iw*{frac}:ih*{frac}:flags=lanczos",
                     os.path.join(tmp_dir, "frame_%04d.png")],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r is not None and r.returncode == 0 and os.listdir(tmp_dir):
                shutil.rmtree(output_dir)
                os.rename(tmp_dir, output_dir)
            else:
                shutil.rmtree(tmp_dir, ignore_errors=True)
    return output_dir


def rife_pair(frame0, frame1, out_path, model_dir=None, t=0.5, tta=False):
    """Кадр между frame0 и frame1 на таймстепе t (0..1) — нативный вход RIFE."""
    exe = rife_exe()
    if not exe:
        raise FileNotFoundError("RIFE не установлен")
    mdir = model_dir or rife_model_dir()
    global _RIFE_TS_SEP
    seps = (_RIFE_TS_SEP,) if _RIFE_TS_SEP else ('.', ',')
    last_err = ""
    for sep in seps:
        ts = f"{t:.3f}".replace('.', sep)
        cmd = [exe, "-0", frame0, "-1", frame1, "-o", out_path, "-f", "png",
               "-s", ts]
        if tta:
            cmd.append("-z")
        if mdir:
            cmd.extend(["-m", mdir])
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode == 0 and os.path.exists(out_path):
            if sep != '.':
                _RIFE_TS_SEP = sep          # запомнить локальный формат
            return out_path
        last_err = proc.stderr[:400]
        if "timestep" in last_err and _RIFE_TS_SEP is None:
            continue                        # пробуем другой разделитель
        break
    raise RuntimeError(f"RIFE ошибка: {last_err}")


_RIFE_TS_SEP = None  # None -> определим, '.' или ','


def rife_dir_interpolate(frames_dir, out_dir, num_interp=1):
    """Интерполяция всей папки кадров: вставляет num_interp кадров между каждой парой.

    exe-режим: -i frames_dir -o out_dir -n N вставляет N-1 промежуточных.
    Результат: out_dir содержит полный интерполированный набор.
    """
    exe = rife_exe()
    if not exe:
        raise FileNotFoundError("RIFE не установлен")
    os.makedirs(out_dir, exist_ok=True)
    cmd = [exe, "-i", frames_dir, "-o", out_dir,
           "-n", str(num_interp + 1), "-f", "png"]
    mdir = rife_model_dir()
    if mdir:
        cmd.extend(["-m", mdir])
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"RIFE ошибка: {proc.stderr[:400]}")
    return out_dir
