"""Рецепты — сохранение и загрузка цепочек операций."""

import json
import os
import sys

# Встроенный каталог: готовые пресеты «на все случаи».
# Шаги исполняются ops.run_recipe; домены video/image/audio (этап B).
BUILTIN_RECIPES = {
    "мем-луп 60fps": dict(
        description="Гифка/мем в плавный луп под 60Гц: холды сжимаются, "
                    "щелчки становятся взмахами, графика чистится",
        steps=[
            {"op": "interpolate", "target_fps": 60, "ease_span": 3,
             "ease_strength": 0.75, "hold_min": 1},
            {"op": "line_clean"},
        ]),
    "ai-черновик в publish": dict(
        description="AI-генерация (кипение, рваные кадры) -> ремастер: "
                    "анти-дрожание, плавность, аккуратный апскейл",
        steps=[
            {"op": "interpolate", "target_fps": 48, "ease_span": 3,
             "ease_strength": 0.75, "antiflicker": True},
            {"op": "upscale", "scale": 2, "model": "realesr-animevideov3",
             "detail_keep": 55},
        ]),
    "старая плёнка": dict(
        description="VHS/старое видео: шум -> стабильность -> чистота",
        steps=[
            {"op": "denoise"},
            {"op": "interpolate", "target_fps": 50, "ease_span": 2},
            {"op": "line_clean"},
        ]),
    "без риска": dict(
        description="Бережная реставрация без изменения ритма: "
                    "шум + чистка линий, частоту не трогаем",
        steps=[
            {"op": "denoise"},
            {"op": "line_clean"},
        ]),
    "паузы в дрейф": dict(
        description="Финальный штрих к любому восстановленному видео: "
                    "микропаузы и прыжки на границах стояний становятся "
                    "медленным живым дрейфом",
        steps=[{"op": "smooth_holds"}]),
    "звук в норму": dict(
        description="Громкость к стандарту -16 LUFS (видео/подкаст)",
        steps=[{"op": "audio_normalize", "target_i": -16.0}]),
    "звук погромче": dict(
        description="Для телефона: цель -12 LUFS без клиппинга",
        steps=[{"op": "audio_normalize", "target_i": -12.0}]),
    "фото-продукт": dict(
        description="Картинка: нейро-апскейл x2, оригинал сохранён 40%",
        steps=[{"op": "image_enhance", "scale": 2, "detail_keep": 40}]),
    "скрин аккурат": dict(
        description="Скрин/графика: выровнять линии без роста пикселей",
        steps=[{"op": "image_clean"}]),
    "градиенты без лесенок": dict(
        description="Небо/заливки в полосах-ступенях: дебанда без потери деталей",
        steps=[{"op": "deband"}]),
    "мерцалка в стабиль": dict(
        description="Скачет яркость от кадра к кадру (слайды/старая камера)",
        steps=[{"op": "deflicker", "size": 10}]),
    "поля долой": dict(
        description="Чёрные полосы сверху/сбоку - автообрезка по cropdetect",
        steps=[{"op": "crop_black"}]),
    "тусклое видео оживить": dict(
        description="Серое видео: свет и цвет по правде, звук не трогаем",
        steps=[{"op": "color_pop", "sat": 1.15}]),
    "скан в читалку": dict(
        description="Фото документа: поля отрезаны, свет ровный, ч/б — "
                    "читается с телефона",
        steps=[
            {"op": "image_crop_border"},
            {"op": "image_levels", "cutoff": 2},
            {"op": "image_binarize"},
        ]),
    "тусклое фото оживить": dict(
        description="Серое фото: свет ровняем, шум не трогаем",
        steps=[{"op": "image_levels", "cutoff": 1}]),
    "голос как в радио": dict(
        description="Речь: эквалайзер под голос, лёгкая чистка, громкость в -16",
        steps=[{"op": "audio_eq", "preset": "voice"},
               {"op": "audio_denoise", "strength": "light"},
               {"op": "audio_normalize", "target_i": -16.0}]),
    "треск в запись починить": dict(
        description="Запись хрипит/трещит на громких местах: декаппинг, "
                    "потом шум и громкость",
        steps=[{"op": "audio_declip"},
               {"op": "audio_denoise", "strength": "light"},
               {"op": "audio_normalize", "target_i": -16.0}]),
    "запись без шипения": dict(
        description="Голосовая дорожка: шум фона долой, затем громкость в норму",
        steps=[{"op": "audio_denoise", "strength": "medium"},
               {"op": "audio_normalize", "target_i": -16.0}]),
    "ген и довести": dict(
        description="Промт -> картинка -> апскейл -> чистка "
                    "(prompt заменить в первом шаге)",
        steps=[
            {"op": "generate_image", "prompt": "", "width": 512,
             "height": 512, "steps": 18},
            {"op": "image_enhance", "scale": 2, "detail_keep": 35},
            {"op": "image_clean"},
        ]),
}


def _recipes_path():
    exe_dir = os.path.dirname(sys.executable)
    return os.path.join(exe_dir, "vt_recipes.json")


def list_recipes():
    path = _recipes_path()
    names = list(BUILTIN_RECIPES.keys())
    if not os.path.isfile(path):
        return names
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k in data.keys():
            if k not in names:
                names.append(k)
        return names
    except Exception:
        return names


def load_recipe(name):
    path = _recipes_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if name in data:  # пользовательские перекрывают встроенные
                return data[name]
        except Exception:
            pass
    return BUILTIN_RECIPES.get(name)


def save_recipe(name, steps, description=""):
    """Сохраняет цепочку операций.
    steps: [{"op": "compress", "preset": "balanced"}, {"op": "fps", "target": 60}, ...]
    """
    path = _recipes_path()
    recipes = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                recipes = json.load(f)
        except Exception:
            pass
    recipes[name] = {"steps": steps, "description": description}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(recipes, f, ensure_ascii=False, indent=2)


def delete_recipe(name):
    path = _recipes_path()
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            recipes = json.load(f)
        if name in recipes:
            del recipes[name]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(recipes, f, ensure_ascii=False, indent=2)
            return True
    except Exception:
        pass
    return False


def run_recipe(input_path, recipe_name, output_path=None,
               progress_callback=None, cancel_check=None):
    """Выполняет сохранённый рецепт над видео."""
    recipe = load_recipe(recipe_name)
    if not recipe:
        raise ValueError(f"Рецепт '{recipe_name}' не найден")

    from .compress import compress
    from .convert import change_fps
    from .filters import apply_filters
    from .geometry import reverse, rotate, flip, resize
    from .audio import process_audio
    from .stabilize import stabilize
    from .speed import speed as speed_fn
    import tempfile

    current = input_path
    temp_files = []
    steps = recipe.get("steps", [])
    total = len(steps)

    try:
        for i, step in enumerate(steps):
            if cancel_check and cancel_check():
                return None, True

            op = step.get("op")
            kw = {k: v for k, v in step.items()
                  if k not in ("op", "why", "params")}
            kw.update(step.get("params") or {})
            c = False  # ops-ветки сами управляют отменой

            stage_pct = int((i / total) * 100) if total > 0 else 0

            def _prog(pct, eta=""):
                if progress_callback:
                    overall = int(stage_pct + pct / total)
                    progress_callback(overall, eta)

            if i == total - 1 and output_path:
                out_path = output_path
            else:
                # картинка-операции пишут .png — иначе ffmpeg не угадает формат
                from . import ops as _ops
                dom = _ops.DOMAINS.get(op, "video")
                sfx = ".png" if dom == "image" else ".mp4"
                fd, fp = tempfile.mkstemp(suffix=sfx)
                os.close(fd)
                temp_files.append(fp)
                out_path = fp

            if op == "compress":
                current, c = compress(current, output_path=out_path,
                                      progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "fps":
                current, c = change_fps(current, output_path=out_path,
                                        progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "filters":
                current, c = apply_filters(current, output_path=out_path,
                                           progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "reverse":
                current, c = reverse(current, output_path=out_path,
                                     progress_callback=_prog, cancel_check=cancel_check)
            elif op in ("rotate", "flip", "resize"):
                fn = {"rotate": rotate, "flip": flip, "resize": resize}[op]
                current, c = fn(current, output_path=out_path,
                                progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "audio":
                current, c = process_audio(current, output_path=out_path,
                                           progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "stabilize":
                current, c = stabilize(current, output_path=out_path,
                                       progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "speed":
                current, c = speed_fn(current, output_path=out_path,
                                      progress_callback=_prog, cancel_check=cancel_check, **kw)
            elif op == "neural":
                # полный нейро-пресет (как вкладка «Нейро») одной операцией
                from .neural import neural_restore
                res = neural_restore(current, output_path=out_path, **kw)
                if not res or not res[0]:
                    return None, True
                current = out_path
            elif op in ("denoise", "interpolate", "upscale", "lineclean") or (
                    op in __import__("videotools.ops", fromlist=["OPS"]).OPS):
                # операции из реестра ops (этап B, DESIGN.md) — все домены;
                # реестр читаем динамически, новые op добавляются в один файл
                from . import ops as ops_mod
                oid = "line_clean" if op == "lineclean" else op
                entry = ops_mod.OPS.get(oid)
                if not entry:
                    raise ValueError(f"Неизвестная операция: {op}")
                got, rep = entry["fn"](current, out_path, on_log=None,
                                       progress=_prog,
                                       cancel_check=cancel_check, **kw)
                if got is None:
                    return None, True
                current = out_path
            else:
                raise ValueError(f"Неизвестная операция: {op}")

            if c:
                return None, True

        return current, False

    finally:
        for fp in temp_files:
            if os.path.exists(fp):
                try: os.remove(fp)
                except OSError: pass
