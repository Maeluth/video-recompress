"""Сохранение и загрузка пользовательских пресетов сжатия."""

import json
import os
import sys


def _presets_path():
    """Путь к файлу пресетов (рядом с .exe)."""
    exe_dir = os.path.dirname(sys.executable)
    return os.path.join(exe_dir, "vt_presets.json")


def load_presets():
    """Возвращает dict {name: {quality, gop, bf, encoder, speed}}."""
    path = _presets_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_preset(name, settings):
    """Сохраняет пресет под именем name. settings = {quality, gop, bf, encoder, speed}."""
    presets = load_presets()
    presets[name] = dict(settings)
    path = _presets_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(presets, f, ensure_ascii=False, indent=2)


def delete_preset(name):
    """Удаляет пресет по имени."""
    presets = load_presets()
    if name in presets:
        del presets[name]
        path = _presets_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(presets, f, ensure_ascii=False, indent=2)
        return True
    return False


def list_presets():
    """Возвращает список имён сохранённых пресетов."""
    return list(load_presets().keys())
