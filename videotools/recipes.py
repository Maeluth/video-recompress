"""Рецепты — сохранение и загрузка цепочек операций."""

import json
import os
import sys


def _recipes_path():
    exe_dir = os.path.dirname(sys.executable)
    return os.path.join(exe_dir, "vt_recipes.json")


def list_recipes():
    path = _recipes_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return list(data.keys())
    except Exception:
        return []


def load_recipe(name):
    path = _recipes_path()
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get(name)
    except Exception:
        return None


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
            kw = {k: v for k, v in step.items() if k != "op"}
            c = False  # ops-ветки сами управляют отменой

            stage_pct = int((i / total) * 100) if total > 0 else 0

            def _prog(pct, eta=""):
                if progress_callback:
                    overall = int(stage_pct + pct / total)
                    progress_callback(overall, eta)

            if i == total - 1 and output_path:
                out_path = output_path
            else:
                fd, fp = tempfile.mkstemp(suffix=".mp4")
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
            elif op in ("denoise", "interpolate", "upscale", "line_clean",
                        "lineclean"):
                # нейро-операции из реестра ops (этап B, DESIGN.md)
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
