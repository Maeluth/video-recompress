# -*- coding: utf-8 -*-
"""Операции над одиночными изображениями + генерация (третий домен ящика)."""
import os
import shutil
import subprocess
import tempfile

from .ffmpeg import find_ffmpeg, run_ffmpeg
from . import ai_tools


def _blend(src_img, enhanced_img, out, keep_pct, scale=2):
    """ffmpeg blend: keep_pct% оригинала, растянутого до размера результата."""
    ff = find_ffmpeg()
    r = subprocess.run(
        [ff, "-hide_banner", "-loglevel", "error", "-y",
         "-i", enhanced_img, "-i", src_img,
         "-filter_complex",
         "[1:v]scale=iw*%d:ih*%d:flags=lanczos,format=rgb24[b];"
         "[0:v]format=rgb24[a];[a][b]blend=all_mode=normal:all_opacity=%.3f"
         % (int(scale), int(scale),
            max(0.0, min(1.0, keep_pct / 100.0))),
         out], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0 and os.path.exists(out)


def image_enhance(src, dst, scale=2, model=None, detail_keep=45,
                  on_log=None, progress=None, cancel_check=None):
    """Real-ESRGAN к одной картинке + подмес оригинала. scale=1 -> x4->натив
    (чистка без роста)."""
    log = on_log or (lambda m: None)
    prog = progress or (lambda p, m="": None)
    if not ai_tools.has_esrgan():
        raise RuntimeError("Real-ESRGAN не установлен")
    wd = tempfile.mkdtemp(prefix="imgen_")
    try:
        i_src = os.path.join(wd, "in")
        o_dir = os.path.join(wd, "out")
        os.makedirs(i_src)
        # имя с числом: run_esrgan по нему строит шаблон даунскейла x4->x{scale}
        png = os.path.join(i_src, "0001.png")
        ff = find_ffmpeg()
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", src, png], check=True)
        prog(10, "нейросеть...")
        ai_tools.run_esrgan(i_src, o_dir, scale=int(scale),
                            model=model or "realesrgan-x4plus")
        res = None
        for root_, _d, files in os.walk(o_dir):
            for f in sorted(files):
                if f.lower().endswith((".png", ".jpg", ".jpeg")):
                    res = os.path.join(root_, f)
                    break
        # контроль размера: если даунскейл внутри не сработал — доводим сами
        if res:
            from PIL import Image as _I
            with _I.open(res) as im:
                rw, rh = im.size
            import subprocess as _sp
            from .ffmpeg import find_ffmpeg as _ff
            want = (0, 0)
            with _I.open(png) as im:
                sw, sh = im.size
            want = (int(sw * scale), int(sh * scale))
            if (rw, rh) != want:
                fixed = res + ".rs.png"
                _sp.run([_ff(), "-hide_banner", "-loglevel", "error", "-y",
                         "-i", res, "-vf", "scale=%d:%d:flags=lanczos" % want,
                         fixed], capture_output=True)
                if os.path.exists(fixed):
                    os.replace(fixed, res)
        if not res:
            raise RuntimeError("ESRGAN не вернул файл")
        if 0 < detail_keep < 100:
            prog(70, "blend оригинала %d%%..." % detail_keep)
            if _blend(src, res, dst, detail_keep, scale):
                return dst, "image_enhance x%s, keep %d%%" % (scale, detail_keep)
        shutil.copy2(res, dst)
        return dst, "image_enhance x%s (без blend)" % scale
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def image_clean(src, dst, on_log=None, progress=None, cancel_check=None):
    """Чистка линий на изображении: bilateral+deband+cas. Без роста пикселей."""
    prog = progress or (lambda p, m="": None)
    ff = find_ffmpeg()
    prog(10, "фильтр...")
    r = subprocess.run(
        [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
         "-vf", ("bilateral=sigmaS=4:sigmaR=0.15,"
                 "deband=1thr=0.012:2thr=0.02:3thr=0.02:4thr=0.02,"
                 "cas=0.6,unsharp=5:5:0.2:5:5:0.0"),
         dst], capture_output=True, text=True, encoding="utf-8", errors="replace")
    prog(100, "готово")
    if r.returncode != 0 or not os.path.exists(dst):
        raise RuntimeError("image_clean: " + (r.stderr[:300] or "нет выхода"))
    return dst, "image_clean (без изменения размера)"


def generate_image(prompt, dst, ref=None, negative="", width=512, height=512,
                   steps=20, cfg=7.0, seed=-1, strength=0.6,
                   model=None, on_log=None, progress=None, cancel_check=None):
    """Генерация картинки: по промту; с ref — img2img (референс-вариация)."""
    log = on_log or (lambda m: None)
    prog = progress or (lambda p, m="": None)
    exe = ai_tools.sd_cli()
    if not exe:
        raise RuntimeError("stable-diffusion.cpp не установлен "
                           "(раздел Картинки -> Установить, ~33 МБ)")
    mdl = model or ai_tools.sd_model_path()
    if not mdl:
        raise RuntimeError("Нет модели. Скачай SD1.5 (~2 ГБ) кнопкой или "
                           "положи .safetensors/.gguf в ai_engines/sd/models/")
    wd = tempfile.mkdtemp(prefix="sngen_")
    try:
        out_guess = os.path.join(wd, "gen.png")
        cmd = [exe, "-m", mdl, "-p", prompt, "-H", str(height), "-W", str(width),
               "--steps", str(steps), "--cfg-scale", str(cfg),
               "--seed", str(seed), "-o", out_guess]
        if negative:
            cmd += ["-n", negative]
        if ref:
            cmd += ["-i", ref, "--strength", str(strength)]
        prog(5, "генерация (%dx%d, %d шагов)..." % (width, height, steps))
        log("SD: prompt='%s' %dx%d steps=%d%s" %
            (prompt[:40], width, height, steps,
             " +референс" if ref else ""))
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=7200)
        got = None
        for cand in (out_guess,) + tuple(
                os.path.join(wd, f) for f in os.listdir(wd)
                if f.lower().endswith(".png")):
            if os.path.isfile(cand):
                got = cand
                break
        if not got:
            raise RuntimeError("генерация без результата: " +
                               (r.stderr or r.stdout or "")[:300])
        shutil.move(got, dst)
        prog(100, "готово")
        mode = "img2img(референс %.2f)" % strength if ref else "txt2img"
        return dst, "generate_image %s: '%s' (%dx%d, %d шагов, seed %s)" % (
            mode, prompt[:60], width, height, steps, seed)
    finally:
        shutil.rmtree(wd, ignore_errors=True)
