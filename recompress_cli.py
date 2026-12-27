"""
Video Toolkit CLI — качественная обработка видео.
Установка: python recompress_cli.py <команда> [аргументы]
"""

import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from videotools.video import get_info, diagnose, format_duration, format_size
from videotools.compress import compress, PRESET_LABELS
from videotools.trim import trim, trim_reencode
from videotools.concat import concat
from videotools.filters import apply_filters
from videotools.convert import change_fps, extract_audio, replace_audio
from videotools.watermark import add_text, add_watermark
from videotools.audio import process_audio
from videotools.stabilize import stabilize
from videotools.geometry import reverse, rotate, flip, resize
from videotools.enhance import enhance
from videotools.neural import neural_restore


def progress(pct, _msg=None):
    print(f"\r  Прогресс: {pct}%", end="", flush=True)
    return False


def cmd_compress(args):
    print(f"Сжатие: {args.input}")
    print(f"Пресет: {args.preset} ({PRESET_LABELS[args.preset]})")
    before = os.path.getsize(args.input)
    out, _ = compress(args.input, preset=args.preset, encoder=args.encoder,
                      quality=args.quality, gop=args.gop,
                      output_path=args.output,
                      progress_callback=progress)
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)} (в {before/after:.1f} раз)")
    print(f"Файл: {out}")


def cmd_trim(args):
    before = os.path.getsize(args.input)
    out, _ = trim(args.input, start_sec=args.start, end_sec=args.end,
                  output_path=args.output, progress_callback=progress)
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)}")
    print(f"Файл: {out}")


def cmd_concat(args):
    paths = args.files
    if len(paths) < 2:
        print("Нужно минимум 2 файла")
        return
    before = sum(os.path.getsize(p) for p in paths if os.path.isfile(p))
    base, _ = os.path.splitext(paths[0])
    out_path = args.output or f"{base}_joined.mp4"
    out, _ = concat(paths, output_path=out_path, transition=args.transition or "none",
                    progress_callback=progress)
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)}")
    print(f"Файл: {out}")


def cmd_filters(args):
    before = os.path.getsize(args.input)
    out, _ = apply_filters(args.input, denoise=args.denoise, sharpen=args.sharpen,
                           preset=args.preset, output_path=args.output,
                           progress_callback=progress)
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)}")
    print(f"Файл: {out}")


def cmd_convert(args):
    before = os.path.getsize(args.input)
    out, _ = change_fps(args.input, target_fps=args.fps, preset=args.preset,
                        output_path=args.output, progress_callback=progress)
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)}")
    print(f"Файл: {out}")


def cmd_extract_audio(args):
    out, _ = extract_audio(args.input, format=args.format, output_path=args.output)
    print(f"Аудио извлечено: {out}")


def cmd_watermark(args):
    before = os.path.getsize(args.input)
    if args.text:
        out, _ = add_text(args.input, args.text, position=args.position,
                          output_path=args.output, progress_callback=progress)
    elif args.image:
        out, _ = add_watermark(args.input, args.image, position=args.position,
                               output_path=args.output, progress_callback=progress)
    else:
        print("Укажите --text или --image")
        return
    after = os.path.getsize(out)
    print(f"\n{format_size(before)} → {format_size(after)}")
    print(f"Файл: {out}")


def cmd_audio(args):
    before = os.path.getsize(args.input)
    out, _ = process_audio(
        args.input, output_path=args.output,
        volume=args.volume, fade_in=args.fade_in, fade_out=args.fade_out,
        normalize=args.normalize, denoise=args.denoise,
        speed=args.speed, mute=args.mute,
        eq=args.eq,
        compressor=args.compressor,
        progress_callback=progress,
    )
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_stabilize(args):
    before = os.path.getsize(args.input)
    out, _ = stabilize(args.input, smoothing=args.smoothing, output_path=args.output,
                       progress_callback=progress)
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_reverse(args):
    before = os.path.getsize(args.input)
    out, _ = reverse(args.input, output_path=args.output, progress_callback=progress)
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_rotate(args):
    before = os.path.getsize(args.input)
    out, _ = rotate(args.input, angle=args.angle, output_path=args.output,
                    progress_callback=progress)
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_flip(args):
    before = os.path.getsize(args.input)
    out, _ = flip(args.input, direction=args.direction, output_path=args.output,
                  progress_callback=progress)
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_resize(args):
    before = os.path.getsize(args.input)
    kw = {}
    if args.scale: kw["scale"] = args.scale
    elif args.width: kw["width"] = args.width
    elif args.height: kw["height"] = args.height
    else:
        print("Укажите --width, --height или --scale"); return
    out, _ = resize(args.input, output_path=args.output, progress_callback=progress, **kw)
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_enhance(args):
    before = os.path.getsize(args.input)
    out, _ = enhance(
        args.input, output_path=args.output,
        fps_mode=args.fps, custom_fps=args.custom_fps,
        denoise=args.denoise, sharpen=args.sharpen,
        compress_preset=args.preset,
        progress_callback=progress,
    )
    if out:
        after = os.path.getsize(out)
        print(f"\n{format_size(before)} → {format_size(after)}")
        print(f"Файл: {out}")


def cmd_neural(args):
    before = os.path.getsize(args.input)
    kwargs = {}
    if args.fps:
        kwargs["target_fps"] = args.fps
    if args.factor:
        kwargs["interp_factor"] = args.factor

    def prog2(pct, eta=""):
        print(f"\r  {pct}% {eta}", end="", flush=True)

    out, report = neural_restore(
        args.input, output_path=args.output,
        enhance=not args.no_esrgan,
        pre_denoise=not args.no_pre,
        esrgan_scale=args.scale, esrgan_model=args.model,
        detail_keep=args.keep,
        budget=args.budget,
        easing=not args.no_easing,
        ease_span=args.ease_span,
        ease_strength=args.ease_strength,
        hold_compact=not args.no_hold_compact,
        hold_min=args.hold_min,
        line_clean=not args.no_line_clean,
        antiflicker=args.antiflicker,
        prompt=args.prompt,
        on_log=lambda m: None,
        progress_callback=prog2,
        **kwargs,
    )
    print()
    if out:
        after = os.path.getsize(out)
        print(f"{format_size(before)} -> {format_size(after)}")
        print(f"Файл: {out}")
        print(f"Отчёт: {report}")


def cmd_ops(args):
    """Отдельные нейро-операции из реестра (DESIGN.md: функции по одной)."""
    from videotools import ops as ops_mod
    if args.op == "list":
        for k, v in ops_mod.OPS.items():
            print(f"{k:15s} [{v.get('domain','video'):5s}|{v['needs']:6s}] "
                  f"{v['title']} — {v['desc']}")
        print("порядок-подсказка:", " -> ".join(ops_mod.ORDER))
        return
    if not args.input:
        print("нужен входной файл (или op list)"); return
    name = "line_clean" if args.op == "lineclean" else args.op
    entry = ops_mod.OPS.get(name)
    if not entry:
        print("нет такой операции:", args.op); return
    if not os.path.isfile(args.input) and not os.path.isdir(args.input):
        print("нет файла:", args.input); return
    dst = args.output or (os.path.splitext(args.input)[0] + f"_{name}.mp4")
    kw = {}
    if name == "interpolate":
        kw = dict(target_fps=args.fps or 48,
                  easing=not args.no_easing, ease_span=args.ease_span,
                  ease_strength=args.ease_strength,
                  hold_compact=not args.no_hold, hold_min=args.hold_min,
                  pre_denoise=not args.no_pre, budget=args.budget,
                  prompt=args.prompt or "", antiflicker=args.antiflicker)
    elif name == "upscale":
        kw = dict(scale=args.scale, model=args.model, detail_keep=args.keep)
    elif name == "image_enhance":
        kw = dict(scale=args.scale, model=args.model or None,
                  detail_keep=args.detail)
    elif name == "generate_image":
        try:
            w, h = (int(x) for x in args.size.lower().split("x"))
        except Exception:
            w = h = 512
        kw = dict(prompt=args.prompt, ref=args.ref, width=w, height=h,
                  steps=args.steps, seed=args.seed, strength=args.strength,
                  negative=args.negative)
    elif name == "audio_normalize":
        kw = dict(target_i=args.lufs)
    elif name == "audio_denoise":
        kw = dict(strength=args.dn)
    elif name == "audio_eq":
        kw = dict(preset=args.eq)
    elif name == "image_levels":
        kw = dict(cutoff=args.cutoff)
    elif name == "image_binarize":
        kw = dict(thresh=args.thresh)
    elif name == "color_pop":
        kw = dict(sat=args.sat)
    elif name == "deflicker":
        kw = dict(size=args.flick_size)
    if os.path.isdir(args.input):
        # батч: папка картинок/видео -> операция над каждым файлом
        exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp") if (
            entry.get("domain") == "image") else (
            ".mp4", ".mkv", ".mov", ".avi", ".webm", ".gif")
        files = [f for f in sorted(os.listdir(args.input))
                 if f.lower().endswith(exts)
                 and not any(os.path.splitext(f)[0].endswith("_" + k)
                             for k in ops_mod.OPS)]
        if not files:
            print("в папке нет подходящих файлов"); return
        od = args.output if (args.output and os.path.isdir(args.output)) \
            else os.path.join(args.input, "vt_" + name)
        os.makedirs(od, exist_ok=True)
        sfx = ".png" if entry.get("domain") == "image" else ".mp4"
        okc = 0
        for i, f in enumerate(files, 1):
            d_out = os.path.join(od, os.path.splitext(f)[0] + "_" + name + sfx)
            print("[%d/%d] %s" % (i, len(files), f))
            try:
                entry["fn"](os.path.join(args.input, f), d_out,
                            on_log=lambda m: print("   " + m), **kw)
                okc += 1
            except Exception as e:
                print("   пропуск:", str(e)[:150])
        print("готово %d/%d -> %s" % (okc, len(files), od))
        return
    out, rep = entry["fn"](args.input, dst, on_log=lambda m: print("  " + m), **kw)
    if out:
        print("->", out)
        print(rep)


def cmd_prescribe(args):
    """Советник: анализ -> объяснения -> рецепт (можно править руками)."""
    import json
    from videotools import advisor
    ext = os.path.splitext(args.input)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"):
        r = advisor.prescribe_image(args.input)
        print("=== диагноз (картинка) ===")
        for i, x in enumerate(r["reasons"], 1):
            print(f"  {i}. {x}")
        print("=== рецепт ===")
        recipe = r["recipe"]
        print(json.dumps(recipe, ensure_ascii=False, indent=2))
        out = args.output or (os.path.splitext(args.input)[0] + "_recipe.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(recipe, f, ensure_ascii=False, indent=2)
        print("сохранено:", out)
        return
    r = advisor.prescribe(args.input)
    print("=== диагноз ===")
    for i, x in enumerate(r["reasons"], 1):
        print(f"  {i}. {x}")
    print("=== рецепт ===")
    print(json.dumps(r["recipe"], ensure_ascii=False, indent=2))
    out = args.output or (os.path.splitext(args.input)[0] + "_recipe.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(r["recipe"], f, ensure_ascii=False, indent=2)
    print("сохранено:", out)


def cmd_apply(args):
    """Исполнение рецепта (json) поверх файла — свободная композиция операций."""
    import json
    from videotools import ops as ops_mod
    with open(args.recipe, encoding="utf-8") as f:
        rec = json.load(f)
    steps = rec.get("steps", rec if isinstance(rec, list) else [])
    src = args.input or rec.get("source")
    def prog2(pct, eta=""):
        print(f"\r  {pct:.0f}% {eta}", end="", flush=True)
    out, rep = ops_mod.run_recipe(src, args.output, steps,
                                  on_log=lambda m: print(m), progress=prog2)
    print()
    if out:
        print("готово:", out)


def cmd_diagnose(args):
    print(diagnose(args.input))


def main():
    parser = argparse.ArgumentParser(description="Video Toolkit CLI")
    sub = parser.add_subparsers(dest="command")

    # compress
    cp = sub.add_parser("compress", help="Сжатие видео")
    cp.add_argument("input")
    cp.add_argument("--preset", default="balanced",
                    choices=["archive", "high", "balanced", "small", "tiny"])
    cp.add_argument("--encoder", default="auto")
    cp.add_argument("--quality", type=int)
    cp.add_argument("--gop", type=int)
    cp.add_argument("-o", "--output")

    # trim
    tr = sub.add_parser("trim", help="Обрезка")
    tr.add_argument("input")
    tr.add_argument("--start", type=float, default=0)
    tr.add_argument("--end", type=float)
    tr.add_argument("-o", "--output")

    # concat
    cc = sub.add_parser("concat", help="Склейка")
    cc.add_argument("files", nargs="+")
    cc.add_argument("--transition", choices=["none", "fade"], default="none")
    cc.add_argument("-o", "--output")

    # filters
    fl = sub.add_parser("filters", help="Фильтры")
    fl.add_argument("input")
    fl.add_argument("--denoise", choices=["off", "light", "medium", "strong"], default="off")
    fl.add_argument("--sharpen", choices=["off", "light", "medium", "strong"], default="off")
    fl.add_argument("--preset", default="balanced",
                    choices=["archive", "high", "balanced", "small", "tiny"])
    fl.add_argument("-o", "--output")

    # convert
    cv = sub.add_parser("convert", help="Конвертация FPS")
    cv.add_argument("input")
    cv.add_argument("--fps", type=int, default=60)
    cv.add_argument("--preset", default="balanced")
    cv.add_argument("-o", "--output")

    # extract audio
    ea = sub.add_parser("extract-audio", help="Извлечь аудио")
    ea.add_argument("input")
    ea.add_argument("--format", default="mp3")
    ea.add_argument("-o", "--output")

    # watermark
    wm = sub.add_parser("watermark", help="Водяной знак")
    wm.add_argument("input")
    wm.add_argument("--text")
    wm.add_argument("--image")
    wm.add_argument("--position", default="bottom-right",
                    choices=["top-left", "top-right", "bottom-left", "bottom-right", "center"])
    wm.add_argument("-o", "--output")

    # diagnose
    dg = sub.add_parser("diagnose", help="Диагностика видео")
    dg.add_argument("input")

    # audio
    au = sub.add_parser("audio", help="Обработка аудио")
    au.add_argument("input")
    au.add_argument("--volume", type=float, help="Громкость (1.0=исходная)")
    au.add_argument("--fade-in", type=float, help="Fade in, сек")
    au.add_argument("--fade-out", type=float, help="Fade out, сек")
    au.add_argument("--normalize", action="store_true", help="Нормализовать громкость")
    au.add_argument("--denoise", choices=["off","light","medium","strong"], default="off")
    au.add_argument("--speed", type=float, help="Скорость (0.5-2.0)")
    au.add_argument("--mute", action="store_true", help="Убрать звук")
    au.add_argument("--eq", type=int, nargs=9, metavar=("63","125","250","500","1k","2k","4k","8k","16k"),
                    help="9 значений эквалайзера (-20..20 dB)")
    au.add_argument("--compressor", action="store_true", help="Компрессор")
    au.add_argument("-o", "--output")

    # stabilize
    st = sub.add_parser("stabilize", help="Стабилизация видео")
    st.add_argument("input")
    st.add_argument("--smoothing", type=int, default=10, help="Сглаживание 1-30 (10=стандарт)")
    st.add_argument("-o", "--output")

    # reverse
    rv = sub.add_parser("reverse", help="Видео задом наперёд")
    rv.add_argument("input")
    rv.add_argument("-o", "--output")

    # rotate
    rt = sub.add_parser("rotate", help="Поворот видео")
    rt.add_argument("input")
    rt.add_argument("--angle", type=int, required=True, choices=[90, 180, 270])
    rt.add_argument("-o", "--output")

    # flip
    fp = sub.add_parser("flip", help="Отражение видео")
    fp.add_argument("input")
    fp.add_argument("--direction", choices=["horizontal", "vertical", "both"], default="horizontal")
    fp.add_argument("-o", "--output")

    # resize
    rs = sub.add_parser("resize", help="Изменение разрешения")
    rs.add_argument("input")
    rs.add_argument("--width", type=int, help="Ширина")
    rs.add_argument("--height", type=int, help="Высота")
    rs.add_argument("--scale", type=float, help="Масштаб (0.5 = вдвое меньше)")
    rs.add_argument("-o", "--output")

    # enhance
    en = sub.add_parser("enhance", help="Улучшение: FPS→фильтры→сжатие")
    en.add_argument("input")
    en.add_argument("--fps", choices=["off", "auto", "custom"], default="auto")
    en.add_argument("--custom-fps", type=int, help="Ручной целевой FPS")
    en.add_argument("--denoise", choices=["off","light","medium","strong"], default="light")
    en.add_argument("--sharpen", choices=["off","light","medium","strong"], default="light")
    en.add_argument("--preset", default="balanced",
                    choices=["archive","high","balanced","small","tiny"])
    en.add_argument("-o", "--output")

    # neural
    nr = sub.add_parser("neural", help="Нейро-восстановление (RIFE/ESRGAN/cloud)")
    nr.add_argument("input")
    nr.add_argument("--fps", type=int, default=None, help="Целевой fps (25/48)")
    nr.add_argument("--factor", type=int, default=None, help="Множитель (x2/x4)")
    nr.add_argument("--budget", choices=["eco", "balanced", "max"], default="balanced")
    nr.add_argument("--no-esrgan", action="store_true", help="Без POST ESRGAN")
    nr.add_argument("--no-pre", action="store_true", help="Без PRE денойза")
    nr.add_argument("--scale", type=int, default=2, help="ESRGAN масштаб (2/4)")
    nr.add_argument("--model", default="realesrgan-x4plus", help="Модель ESRGAN")
    nr.add_argument("--keep", type=int, default=40, help="% оригинала в blend (0-100)")
    nr.add_argument("--no-easing", action="store_true",
                    help="выключить «живое движение» (равномерные таймстепы)")
    nr.add_argument("--ease-span", type=int, default=3,
                    help="охват сплайна: 1 локальный, 2 средний, 3 глобальный, 4 очень")
    nr.add_argument("--ease-strength", type=float, default=0.75,
                    help="сила easing 0..1 (0=линейно, 1=максимум, без плато)")
    nr.add_argument("--no-hold-compact", action="store_true",
                    help="не сжимать мёртвые паузы источника (по умолчанию сжимаются)")
    nr.add_argument("--hold-min", type=int, default=3,
                    help="до скольки кадров укорачивать паузу (1=макс. щедрость к движению)")
    nr.add_argument("--no-line-clean", action="store_true",
                    help="выключить чистку линий (edge-aware, без роста пикселей)")
    nr.add_argument("--antiflicker", action="store_true",
                    help="RIFE TTA (-z): анти-дрожание для AI-источников, ~x2 времени")
    nr.add_argument("--prompt", default="", help="Промпт для облачных сегментов")
    nr.add_argument("-o", "--output")

    # op — отдельные нейро-операции (denoise|interpolate|upscale|lineclean|list)
    op = sub.add_parser("op",
                        help="Отдельная нейро-операция из реестра ops.OPS")
    op.add_argument("op", choices=["denoise", "interpolate", "upscale",
                                   "lineclean", "image_enhance",
                                   "image_clean", "generate_image",
                                   "image_levels", "image_binarize",
                                   "image_crop_border", "audio_normalize",
                                   "audio_denoise", "audio_declip",
                                   "audio_eq",
                                   "deband", "deflicker",
                                   "color_pop", "crop_black",
                                   "smooth_holds", "list"])
    op.add_argument("input", nargs="?")
    op.add_argument("-o", "--output")
    op.add_argument("--fps", type=int, default=None, help="цель для interpolate")
    op.add_argument("--no-easing", action="store_true")
    op.add_argument("--ease-span", type=int, default=3)
    op.add_argument("--ease-strength", type=float, default=0.75)
    op.add_argument("--no-hold", action="store_true", help="не сжимать паузы")
    op.add_argument("--hold-min", type=int, default=3)
    op.add_argument("--no-pre", action="store_true", help="без PRE-денойза")
    op.add_argument("--budget", choices=["eco", "balanced", "max"], default="eco")
    op.add_argument("--prompt", default="",
                    help="текст: облачный промпт движения / промт генерации")
    op.add_argument("--scale", type=int, default=2, help="для upscale")
    op.add_argument("--model", default="realesr-animevideov3",
                    help="модель upscale/генерации")
    op.add_argument("--keep", type=int, default=45, help="% оригинала для upscale")
    op.add_argument("--antiflicker", action="store_true",
                    help="TTA анти-дрожание для interpolate")
    op.add_argument("--ref", default=None, help="generate_image: референс-картинка")
    op.add_argument("--size", default="512x512", help="generate_image: WxH")
    op.add_argument("--steps", type=int, default=20, help="generate_image")
    op.add_argument("--seed", type=int, default=-1, help="generate_image")
    op.add_argument("--strength", type=float, default=0.6,
                    help="generate_image: сила при референсе (0..1)")
    op.add_argument("--negative", default="", help="generate_image")
    op.add_argument("--lufs", type=float, default=-16.0, help="audio_normalize")
    op.add_argument("--eq", default="voice",
                    choices=["voice", "podcast", "bass", "thin_fix"],
                    help="audio_eq пресет")
    op.add_argument("--dn", default="medium", choices=["light", "medium", "strong"],
                    help="audio_denoise сила")
    op.add_argument("--thresh", type=int, default=-1,
                    help="image_binarize порог (авто=Оцу)")
    op.add_argument("--cutoff", type=int, default=1, help="image_levels % отсечки")
    op.add_argument("--sat", type=float, default=1.12, help="color_pop насыщенность")
    op.add_argument("--flick-size", type=int, default=10, help="deflicker окно")
    op.add_argument("--detail", type=int, default=45, help="% оригинала image_enhance")

    # prescribe / apply — советник и исполнитель рецептов (этап B)
    pr = sub.add_parser("prescribe",
                        help="Анализ -> объяснения -> рецепт (JSON, правится руками)")
    pr.add_argument("input")
    pr.add_argument("-o", "--output", help="куда сохранить рецепт")

    ap = sub.add_parser("apply", help="Исполнить рецепт JSON над файлом")
    ap.add_argument("recipe")
    ap.add_argument("input")
    ap.add_argument("-o", "--output", required=True)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    try:
        {"compress": cmd_compress, "trim": cmd_trim, "concat": cmd_concat,
         "filters": cmd_filters, "convert": cmd_convert,
         "extract-audio": cmd_extract_audio, "watermark": cmd_watermark,
         "diagnose": cmd_diagnose, "audio": cmd_audio,
         "enhance": cmd_enhance, "neural": cmd_neural, "op": cmd_ops,
         "prescribe": cmd_prescribe, "apply": cmd_apply,
         "stabilize": cmd_stabilize,
         "reverse": cmd_reverse, "rotate": cmd_rotate,
         "flip": cmd_flip, "resize": cmd_resize,
         "enhance": cmd_enhance,
         }[args.command](args)
    except FileNotFoundError as e:
        print(f"[ОШИБКА] {e}")
    except Exception as e:
        print(f"[ОШИБКА] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
