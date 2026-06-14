"""Интеграция в контекстное меню Windows."""

import winreg
import sys
import os


REG_PATH_ALL = r"*\shell\VideoToolkit"
REG_CMD_ALL = REG_PATH_ALL + r"\command"

VIDEO_EXTS = [".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv", ".flv"]


def is_registered():
    try:
        key = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, REG_PATH_ALL)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False


def _set_key(root, path, values):
    """Устанавливает значения в ключ реестра."""
    key = winreg.CreateKey(root, path)
    for name, val in values.items():
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, val)
    winreg.CloseKey(key)


def _del_key(root, path):
    try:
        winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass


def register():
    exe = os.path.abspath(sys.executable)

    try:
        # 1. Для ВСЕХ файлов (в меню "Показать больше опций" на Win11)
        _set_key(winreg.HKEY_CLASSES_ROOT, REG_PATH_ALL, {
            "": "Сжать через Video Toolkit",
            "Position": "Top",
        })
        _set_key(winreg.HKEY_CLASSES_ROOT, REG_CMD_ALL, {
            "": f'"{exe}" "%1"',
        })

        # 2. Для видео-расширений (появляется и в основном меню Win11)
        for ext in VIDEO_EXTS:
            sfapath = rf"SystemFileAssociations\{ext}\shell\VideoToolkit"
            try:
                _set_key(winreg.HKEY_CLASSES_ROOT, sfapath, {
                    "": "Сжать через Video Toolkit",
                })
                _set_key(winreg.HKEY_CLASSES_ROOT, sfapath + r"\command", {
                    "": f'"{exe}" "%1"',
                })
            except Exception:
                pass

        return True
    except Exception:
        return False


def unregister():
    # Все файлы
    _del_key(winreg.HKEY_CLASSES_ROOT, REG_CMD_ALL)
    _del_key(winreg.HKEY_CLASSES_ROOT, REG_PATH_ALL)

    # Видео-расширения
    for ext in VIDEO_EXTS:
        sfapath = rf"SystemFileAssociations\{ext}\shell\VideoToolkit"
        _del_key(winreg.HKEY_CLASSES_ROOT, sfapath + r"\command")
        _del_key(winreg.HKEY_CLASSES_ROOT, sfapath)

    return True
