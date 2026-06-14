"""
GUI-приложение для сжатия видео.
Запуск: python recompress_app.py
Сборка .exe: pyinstaller --onefile --windowed --name "VideoCompressor" recompress_app.py
"""

import sys
import os
import threading
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from compress_core import (
    compress, find_ffmpeg, ensure_ffmpeg, FFMPEG_URL,
    PRESET_LABELS, format_size, get_video_info,
)

WINDOW_TITLE = "Video Compressor"
WINDOW_SIZE = "620x470"


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.geometry(WINDOW_SIZE)
        self.root.resizable(False, False)
        self.cancel_flag = False
        self.running = False
        self.ffmpeg_ok = False

        self._build_ui()
        self.root.after(200, self._ensure_ffmpeg_on_start)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        pad = {"padx": 18, "pady": 4}
        padx = {"padx": 18}
        frame = ttk.Frame(self.root, padding=24)
        frame.pack(fill="both", expand=True)

        # Заголовок
        ttk.Label(
            frame, text="Качественное сжатие видео",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", **pad)

        ttk.Label(
            frame,
            text="Без видимой потери качества. Исправляет неэффективное\n"
                 "кодирование редакторов (B-фреймы, битрейт). GPU-ускорение.\n"
                 "Результат зависит от исходного файла: уже хорошо сжатое видео\n"
                 "почти не уменьшится. Кривой экспорт из редактора — до -86%.",
            font=("Segoe UI", 9),
            foreground="#666",
        ).pack(anchor="w", pady=(0, 2), **padx)

        note_frame = ttk.Frame(frame)
        note_frame.pack(fill="x", pady=(0, 10), **padx)
        ttk.Label(
            note_frame,
            text="[!]",
            font=("Segoe UI", 9, "bold"),
            foreground="#cc8800",
        ).pack(side="left")
        ttk.Label(
            note_frame,
            text="Не универсальный компрессор. Предназначен для случаев, "
                 "когда редактор видео (CapCut и др.)\n"
                 "      экспортирует нееффективно: завышенный битрейт, "
                 "отсутствие B-фреймов, все кадры как I-фреймы.",
            font=("Segoe UI", 8),
            foreground="#996600",
        ).pack(side="left")

        # --- Файл ---
        file_frame = ttk.Frame(frame)
        file_frame.pack(fill="x", **pad)
        ttk.Label(file_frame, text="Видео:").pack(side="left")
        self.file_var = tk.StringVar()
        self.file_entry = ttk.Entry(file_frame, textvariable=self.file_var)
        self.file_entry.pack(side="left", fill="x", expand=True, padx=(6, 6))
        ttk.Button(file_frame, text="Обзор", command=self._pick_file).pack(side="left")

        # --- Пресет ---
        preset_frame = ttk.Frame(frame)
        preset_frame.pack(fill="x", **pad)
        ttk.Label(preset_frame, text="Качество:").pack(side="left")
        self.preset_var = tk.StringVar(value="balanced")
        combo = ttk.Combobox(
            preset_frame, textvariable=self.preset_var,
            values=list(PRESET_LABELS.keys()),
            state="readonly", width=32,
        )
        combo.pack(side="left", padx=(6, 6))
        self.preset_label = ttk.Label(
            preset_frame,
            text=PRESET_LABELS[self.preset_var.get()],
            foreground="#888",
        )
        self.preset_label.pack(side="left")
        combo.bind("<<ComboboxSelected>>", self._on_preset_change)

        # --- Кнопки ---
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill="x", pady=(14, 6), **padx)
        self.go_btn = ttk.Button(
            btn_frame, text="Сжать", command=self._start_compress,
        )
        self.go_btn.pack(side="left")
        self.cancel_btn = ttk.Button(
            btn_frame, text="Отмена", command=self._cancel,
            state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(8, 0))

        # --- Прогресс ---
        self.progress = ttk.Progressbar(
            frame, mode="determinate", length=560,
        )
        self.progress.pack(fill="x", pady=(6, 0), **padx)

        self.status_var = tk.StringVar(value="Проверка ffmpeg...")
        self.status_label = ttk.Label(
            frame, textvariable=self.status_var,
            font=("Segoe UI", 9), foreground="#555",
        )
        self.status_label.pack(anchor="w", **pad)

        # --- Результат ---
        self.result_var = tk.StringVar(value="")
        self.result_label = ttk.Label(
            frame, textvariable=self.result_var,
            font=("Segoe UI", 10), foreground="#1a7a1a",
            wraplength=570,
        )
        self.result_label.pack(anchor="w", pady=(4, 0), **padx)

    # ------------------------------------------------------------------
    # ffmpeg auto-install on startup
    # ------------------------------------------------------------------

    def _ensure_ffmpeg_on_start(self):
        existing = find_ffmpeg()
        if existing:
            self.ffmpeg_ok = True
            self.status_var.set("ffmpeg найден. Готов к работе.")
            return

        answer = messagebox.askyesno(
            "ffmpeg не найден",
            "Для работы программы нужен ffmpeg.\n\n"
            "Скачать и установить автоматически?\n"
            "(~40 МБ, потребуется интернет)",
        )
        if not answer:
            self.status_var.set(
                "ffmpeg не найден. Скачайте ffmpeg.exe и положите рядом с программой."
            )
            return

        self._run_ffmpeg_install()

    def _run_ffmpeg_install(self):
        self.go_btn.config(state="disabled")
        self.status_var.set("Скачивание ffmpeg...")
        self.progress["value"] = 0

        thread = threading.Thread(target=self._install_thread, daemon=True)
        thread.start()

    def _install_thread(self):
        try:
            exe_dir = os.path.dirname(sys.executable)

            def prog(pct, msg):
                self.root.after(0, self._update_install_progress, pct, msg)

            path = ensure_ffmpeg(
                progress_callback=prog,
                cancel_check=lambda: self.cancel_flag,
            )
        except Exception as e:
            self.root.after(0, self._on_install_error, str(e))
            return

        if path:
            self.root.after(0, self._on_install_done, path)
        else:
            self.root.after(0, self._on_install_cancelled)

    def _update_install_progress(self, pct, msg):
        self.progress["value"] = pct
        self.status_var.set(msg)

    def _on_install_done(self, path):
        self.ffmpeg_ok = True
        self.progress["value"] = 100
        self.status_var.set("ffmpeg установлен. Готов к работе.")
        self.go_btn.config(state="normal")

    def _on_install_error(self, msg):
        self.go_btn.config(state="normal")
        self.progress["value"] = 0
        self.status_var.set("Ошибка установки ffmpeg")
        messagebox.showerror(
            "Ошибка",
            f"Не удалось установить ffmpeg:\n\n{msg}\n\n"
            f"Установите вручную: winget install ffmpeg\n"
            f"Или скачайте с:\n{FFMPEG_URL}",
        )

    def _on_install_cancelled(self):
        self.go_btn.config(state="normal")
        self.progress["value"] = 0
        self.status_var.set(
            "Установка ffmpeg отменена. Скачайте ffmpeg.exe рядом с программой."
        )

    # ------------------------------------------------------------------
    # File pick + compress
    # ------------------------------------------------------------------

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Выберите видео",
            filetypes=[
                ("Видео", "*.mp4 *.mov *.avi *.mkv *.webm *.m4v"),
                ("Все файлы", "*.*"),
            ],
        )
        if path:
            self.file_var.set(path)
            self._show_input_info(path)

    def _on_preset_change(self, _event=None):
        key = self.preset_var.get()
        self.preset_label.config(text=PRESET_LABELS.get(key, ""))

    def _show_input_info(self, path):
        try:
            info = get_video_info(path)
            if info.get("width"):
                size = os.path.getsize(path)
                dur = float(info.get("duration", 0))
                m, s = divmod(int(dur), 60)
                br = int(info.get("bit_rate", 0)) / 1000
                self.status_var.set(
                    f"Исходный: {format_size(size)}, "
                    f"{info['width']}x{info['height']}, "
                    f"{m}м{s}с, {info.get('codec_name','?')}, {br:.0f} кбит/с"
                )
        except Exception:
            pass

    def _start_compress(self):
        if not self.ffmpeg_ok:
            messagebox.showwarning(
                "ffmpeg",
                "ffmpeg не установлен. Перезапустите программу\n"
                "или положите ffmpeg.exe в папку с программой.",
            )
            return

        path = self.file_var.get().strip()
        if not path:
            messagebox.showwarning("Файл", "Укажите путь к видеофайлу")
            return
        if not os.path.isfile(path):
            messagebox.showerror("Файл", f"Файл не найден:\n{path}")
            return

        preset = self.preset_var.get()
        self.running = True
        self.cancel_flag = False
        self.go_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.progress["value"] = 0
        self.result_var.set("")
        self.status_var.set("Кодирование...")

        thread = threading.Thread(
            target=self._run_compress, args=(path, preset), daemon=True,
        )
        thread.start()

    def _run_compress(self, path, preset):
        input_size = os.path.getsize(path)

        def progress(pct, _msg):
            if self.cancel_flag:
                return True
            self.root.after(0, self._update_progress, pct)
            return False

        try:
            out_path, cancelled = compress(
                path, preset=preset, progress_callback=progress,
            )
        except Exception as e:
            self.root.after(0, self._on_error, str(e))
            return

        if cancelled:
            self.root.after(0, self._on_cancelled)
            return

        output_size = os.path.getsize(out_path)
        ratio = input_size / output_size
        saved = (1 - output_size / input_size) * 100
        self.root.after(
            0, self._on_done, input_size, output_size, ratio, saved, out_path,
        )

    def _update_progress(self, pct):
        if self.running:
            self.progress["value"] = pct
            self.status_var.set(f"Кодирование... {pct}%")

    def _on_done(self, before, after, ratio, saved, out_path):
        self.running = False
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.progress["value"] = 100
        self.status_var.set("Готово!")
        self.result_var.set(
            f"Было {format_size(before)}  →  стало {format_size(after)}  "
            f"(в {ratio:.1f} раз, -{saved:.0f}%)\n"
            f"Файл: {out_path}"
        )

    def _on_error(self, msg):
        self.running = False
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.progress["value"] = 0
        self.status_var.set("Ошибка")
        messagebox.showerror("Ошибка", msg)

    def _on_cancelled(self):
        self.running = False
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.progress["value"] = 0
        self.status_var.set("Отменено")

    def _cancel(self):
        self.cancel_flag = True
        self.cancel_btn.config(state="disabled")
        self.status_var.set("Отмена...")


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
