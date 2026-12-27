"""Video Toolkit — GUI: темы, сравнение, замена аудио."""

import sys
import os
import threading
import time
import winreg

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tkinterdnd2 import DND_FILES, TkinterDnD
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import sv_ttk

from videotools.ffmpeg import (
    find_ffmpeg, ensure_ffmpeg, detect_gpu_encoder, ENCODER_META,
    run_ffmpeg,
)
from videotools.video import get_info, format_duration, format_size, estimate_size, is_valid_video
from videotools.compress import compress, PRESET_CONFIG, PRESET_LABELS
from videotools.trim import trim
from videotools.concat import concat
from videotools.filters import apply_filters
from videotools.convert import change_fps, extract_audio, replace_audio as replace_audio_fn
from videotools.watermark import add_text, add_watermark, add_gif_overlay
from videotools.audio import process_audio
from videotools.stabilize import stabilize
from videotools.geometry import reverse, rotate, flip, resize
from videotools.presets import load_presets, save_preset, delete_preset, list_presets
from videotools.context_menu import is_registered, register, unregister
from videotools.subtitles import burn_subtitles
from videotools.gif import video_to_gif, image_to_video, extract_frames
from videotools.chroma import chromakey, chromakey_replace
from videotools.speed import speed as speed_fn
from videotools.upscale import upscale
from videotools.pipeline import run_pipeline
from videotools.gpu_pipeline import gpu_compress
from videotools.recipes import list_recipes, save_recipe, delete_recipe, run_recipe
from videotools.updater import check_update, CURRENT_VERSION
from videotools.reports import generate_report
from videotools.upscale import upscale
from videotools import neural, ai_tools, cloud_flf2v
from videotools.motion import analyze_video, print_report

WINDOW_TITLE = "Video Toolkit |\\T/| Maeluth"
WINDOW_SIZE = "1180x760"


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.geometry(WINDOW_SIZE)
        try:
            self.root.state("zoomed")   # 18 вкладкам нужен полный экран
        except Exception:
            pass
        self.root.resizable(True, True)
        self.root.minsize(1240, 640)
        self.cancel_flag = False
        self.ffmpeg_ok = False
        self.dev_mode = False
        self._dev_warned = False
        self._op_start_time = 0

        self._load_theme()
        self._build_ui()
        self._apply_theme()
        self.root.after(300, self._startup)

        # Контекстное меню: загружаем файл из аргументов командной строки
        for arg in sys.argv[1:]:
            if os.path.isfile(arg):
                self.root.after(600, lambda f=arg: self._open_file_from_context(f))
                break

    # ==================================================================
    # Theme
    # ==================================================================

    def _load_theme(self):
        """Читает сохранённую тему или определяет системную."""
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            apps_light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            self._system_dark = (apps_light == 0)
        except Exception:
            self._system_dark = False
        self.theme_var = tk.StringVar(value="system")

    def _apply_theme(self):
        mode = self.theme_var.get()
        if mode == "dark":
            sv_ttk.set_theme("dark")
        elif mode == "light":
            sv_ttk.set_theme("light")
        else:  # system
            sv_ttk.set_theme("dark" if self._system_dark else "light")
        # Sun Valley перерисовывает layout'ы — нативные вкладки прячем ПОСЛЕ темы,
        # навигация — собственной полосой (полный контроль ширины/шрифта)
        try:
            st = ttk.Style()
            st.layout("Hidden.TNotebook.Tab", [])
        except Exception:
            pass
        try:
            self._refresh_tabstrip()
        except Exception:
            pass
        self._update_theme_buttons()

    def _set_theme(self, mode):
        self.theme_var.set(mode)
        self._apply_theme()
        # Update custom widget colors (Text widget, etc.)
        self._update_custom_colors()

    def _update_theme_buttons(self):
        current = self.theme_var.get()
        for btn, val in [(self.thm_light, "light"), (self.thm_dark, "dark"), (self.thm_system, "system")]:
            if val == current:
                btn.state(["pressed"])
            else:
                btn.state(["!pressed"])

    def _update_custom_colors(self):
        """Обновляет цвета для не-ttk виджетов."""
        try:
            bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
            fg = "white" if bg and sum(int(bg[i:i+2], 16) for i in (1, 3, 5)) < 380 else "black"
        except Exception:
            bg, fg = "#f0f0f0", "black"
        for attr in ["cp_cmd", "cc_text", "bt_list", "cm_log", "q_list"]:
            if hasattr(self, attr):
                w = getattr(self, attr)
                try:
                    w.configure(bg=bg, fg=fg, insertbackground=fg)
                except Exception:
                    pass

    def _toggle_context_menu(self):
        if is_registered():
            unregister()
            self.status_var.set("Контекстное меню удалено")
        else:
            # Сначала удаляем старую запись (если .exe был перемещён)
            unregister()
            if register():
                # Перезапускаем Проводник для применения
                import subprocess
                try:
                    subprocess.run(["taskkill", "/f", "/im", "explorer.exe"],
                                   capture_output=True, timeout=5)
                except Exception:
                    pass
                subprocess.Popen(["explorer.exe"])
                self.status_var.set(
                    "Контекстное меню добавлено. ПКМ по файлу → Сжать через Video Toolkit"
                )
                messagebox.showinfo(
                    "Контекстное меню",
                    "Пункт «Сжать через Video Toolkit» добавлен в меню ПКМ.\n\n"
                    "Windows 11: ПКМ → «Показать больше опций» → Сжать...\n"
                    "Или ПКМ с зажатым Shift.\n\n"
                    f"Программа: {os.path.abspath(sys.executable)}",
                )
            else:
                self._error(
                    "Не удалось изменить реестр.\n"
                    "Запустите приложение от имени администратора."
                )

    def _cm_update_label(self):
        pass

    def _show_about(self):
        update_info = ""
        if hasattr(self, "_update_url") and self._update_url:
            update_info = f"\nДоступно обновление: {self._update_url}"
        messagebox.showinfo(
            "О программе",
            f"Video Toolkit\n\n"
            f"Качественная обработка видео без потери качества.\n"
            f"{format_size(0)}Сжатие, фильтры, аудио, стабилизация и многое другое.\n\n"
            f"Автор: Maeluth |\\T/|\n\n"
            f"Версия: {CURRENT_VERSION}{update_info}\n\n"
            f"Собрано на Python + ffmpeg + sv_ttk",
        )

    # ==================================================================
    # Startup
    # ==================================================================

    def _startup(self):
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            self.ffmpeg_ok = True
            gpu = detect_gpu_encoder()
            self.gpu_label.config(text="GPU")
            self.gpu_detail.config(text=gpu)
            self.status_var.set(f"ffmpeg найден. GPU: {gpu}. Готов.")
        else:
            self.gpu_label.config(text="CPU", foreground="#cc6600")
            self.gpu_detail.config(text="(только)", foreground="#cc6600")
            self.status_var.set("ffmpeg НЕ найден. Без GPU будет ОЧЕНЬ медленно.")
            self._ask_install_ffmpeg()

        # Проверка обновлений (фоном)
        check_update(callback=self._on_update_available)

    def _ask_install_ffmpeg(self):
        answer = messagebox.askyesno(
            "ffmpeg не найден",
            "ffmpeg не найден.\n\nСкачать и установить автоматически? (~104 МБ)\n\n"
            "Без ffmpeg программа не работает.\n"
            "Без GPU даже короткое видео будет кодироваться минутами.",
        )
        if answer:
            self._install_ffmpeg()

    def _install_ffmpeg(self):
        self.status_var.set("Скачивание ffmpeg...")
        def target():
            try:
                exe_dir = os.path.dirname(sys.executable)
                def prog(pct, msg):
                    self.root.after(0, lambda: self.progress.configure(value=pct))
                    self.root.after(0, lambda: self.status_var.set(msg))
                path = ensure_ffmpeg(progress_callback=prog, cancel_check=lambda: self.cancel_flag)
                if path:
                    self.root.after(0, self._on_installed)
                else:
                    self.root.after(0, lambda: self.status_var.set("Установка отменена"))
            except Exception as e:
                self._error(f"Ошибка установки ffmpeg:\n{e}")
        threading.Thread(target=target, daemon=True).start()

    def _on_installed(self):
        self.ffmpeg_ok = True
        self.progress["value"] = 100
        gpu = detect_gpu_encoder()
        self.gpu_label.config(text="GPU", foreground="#1a7a1a")
        self.gpu_detail.config(text=gpu, foreground="#888")
        self.status_var.set(f"ffmpeg установлен. GPU: {gpu}. Готов.")

    def _on_update_available(self, version, url):
        self._update_url = url
        self.root.after(0, lambda: self.status_var.set(
            f"Доступна версия v{version}! ? → О программе"))

    def _open_file_from_context(self, path):
        """Загружает файл из контекстного меню Windows."""
        self._switch_tab(0)  # Сжатие
        self.cp_file.set(path)
        self._show_video_info(self.cp_file, self.cp_info)
        self._show_estimate(path, self.cp_preset.get(), self.cp_est)
        self.status_var.set(f"Загружено: {os.path.basename(path)}")

    def _switch_tab(self, index):
        """Переключает на указанную вкладку ноутбука."""
        self.notebook.select(index)

    # --- Рецепты ---

    def _recipe_save(self):
        name = tk.simpledialog.askstring("Рецепт", "Название рецепта:")
        if not name: return
        # Сохраняем текущие настройки сжатия как рецепт
        steps = [{"op": "compress", "preset": self.cp_preset.get()}]
        save_recipe(name, steps, "Рецепт сжатия")
        self.status_var.set(f"Рецепт '{name}' сохранён")

    def _recipe_load(self):
        names = list_recipes()
        if not names:
            messagebox.showinfo("Рецепты", "Нет рецептов")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("Рецепты")
        dlg.geometry("480x360")
        dlg.transient(self.root); dlg.grab_set()
        ttk.Label(dlg, text="Двойной клик — выполнить над файлом.",
                  font=("Segoe UI", 9)).pack(padx=12, pady=(12, 4), anchor="w")
        lb = tk.Listbox(dlg, font=("Segoe UI", 10))
        for n in names:
            lb.insert("end", n)
        lb.pack(fill="both", expand=True, padx=12, pady=4)
        desc = ttk.Label(dlg, text="", wraplength=440, justify="left",
                         font=("Segoe UI", 9), foreground="#777")
        desc.pack(fill="x", padx=12)

        def _show(*_a):
            sel = lb.curselection()
            if not sel:
                return
            rec = __import__("videotools.recipes",
                             fromlist=["load_recipe"]).load_recipe(lb.get(sel[0]))
            desc.configure(text=(rec or {}).get("description", ""))
        lb.bind("<<ListboxSelect>>", _show)

        def _run(name=None, path=None):
            sel = lb.curselection()
            if name is None:
                if not sel:
                    return
                name = lb.get(sel[0])
            if path is None:
                path = filedialog.askopenfilename(
                    title="Файл для рецепта '%s'" % name,
                    filetypes=[("Все файлы", "*.*")])
            if not path or not os.path.isfile(path):
                return
            dlg.destroy()

            def target():
                try:
                    from videotools.recipes import run_recipe
                    out, cancelled = run_recipe(
                        path, name,
                        output_path=os.path.splitext(path)[0] + "_recept" +
                                    (".png" if os.path.splitext(path)[1].lower()
                                     in (".png", ".jpg", ".jpeg", ".bmp", ".webp")
                                     else ".mp4"),
                        progress_callback=self._progress,
                        cancel_check=self._check_cancel)
                    if out and not cancelled:
                        self.root.after(0, lambda: self._done(
                            os.path.getsize(path), os.path.getsize(out), out))
                    else:
                        self.root.after(0, lambda: self._error("рецепт не выполнен"))
                except Exception as e:
                    self.root.after(0, lambda: self._error("рецепт: %s" % str(e)[:300]))
            self._run_in_thread(target)

        lb.bind("<Double-1>", lambda e: _run())
        bf = ttk.Frame(dlg)
        bf.pack(fill="x", padx=12, pady=12)
        ttk.Button(bf, text="Выполнить над файлом...",
                   command=lambda: _run()).pack(side="left")

        def _as_preset():
            sel = lb.curselection()
            if not sel:
                return
            name = lb.get(sel[0])
            rec = __import__("videotools.recipes",
                             fromlist=["load_recipe"]).load_recipe(name)
            if rec and rec.get("steps") and rec["steps"][0].get("op") == "compress":
                dlg.destroy()
                self._switch_tab(0)
                self.cp_preset.set(rec["steps"][0].get("preset", "balanced"))
                self.status_var.set("Рецепт '%s' -> пресет сжатия" % name)
            else:
                messagebox.showinfo("Рецепт",
                                    "Этот рецепт — не про сжатие. Нажмите "
                                    "«Выполнить над файлом»")
        ttk.Button(bf, text="Как пресет сжатия",
                   command=_as_preset).pack(side="left", padx=6)
        ttk.Button(bf, text="Закрыть", command=dlg.destroy).pack(side="right")
        dlg.wait_window()

    def _recipe_manage(self):
        names = list_recipes()
        if not names:
            messagebox.showinfo("Рецепты", "Нет сохранённых рецептов")
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("Управление рецептами")
        dlg.geometry("400x300")
        dlg.transient(self.root); dlg.grab_set()
        ttk.Label(dlg, text="Двойной клик — удалить.", font=("Segoe UI", 9)).pack(padx=12, pady=(12, 6))
        lb = tk.Listbox(dlg, font=("Segoe UI", 10))
        for n in names: lb.insert("end", n)
        lb.pack(fill="both", expand=True, padx=12, pady=6)

        def _del(event):
            sel = lb.curselection()
            if sel:
                name = lb.get(sel[0])
                if messagebox.askyesno("Удалить", f"Удалить рецепт '{name}'?"):
                    delete_recipe(name)
                    lb.delete(sel[0])
        lb.bind("<Double-1>", _del)
        ttk.Button(dlg, text="Закрыть", command=dlg.destroy).pack(pady=12)
        dlg.wait_window()

    # ==================================================================
    # UI
    # ==================================================================

    def _build_ui(self):
        self._build_header()

        # Меню-бар (вместо 16 вкладок)
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        video_menu = tk.Menu(menubar, tearoff=0)
        video_menu.add_command(label="Сжатие         Ctrl+1", command=lambda: self._switch_tab(0))
        video_menu.add_command(label="Обрезка", command=lambda: self._switch_tab(1))
        video_menu.add_command(label="Склейка", command=lambda: self._switch_tab(2))
        video_menu.add_command(label="Фильтры (шум)  Ctrl+2", command=lambda: self._switch_tab(3))
        video_menu.add_command(label="Конвертация", command=lambda: self._switch_tab(4))
        video_menu.add_command(label="Водяной знак", command=lambda: self._switch_tab(5))
        menubar.add_cascade(label="Видео", menu=video_menu)

        batch_menu = tk.Menu(menubar, tearoff=0)
        batch_menu.add_command(label="Пакетная обработка  Ctrl+8", command=lambda: self._switch_tab(6))
        batch_menu.add_command(label="Очередь задач", command=lambda: self._switch_tab(11))
        menubar.add_cascade(label="Инструменты", menu=batch_menu)

        audio_menu = tk.Menu(menubar, tearoff=0)
        audio_menu.add_command(label="Обработка аудио", command=lambda: self._switch_tab(8))
        menubar.add_cascade(label="Аудио", menu=audio_menu)

        fx_menu = tk.Menu(menubar, tearoff=0)
        fx_menu.add_command(label="Стабилизация        Ctrl+3", command=lambda: self._switch_tab(9))
        fx_menu.add_command(label="Геометрия", command=lambda: self._switch_tab(10))
        fx_menu.add_command(label="Хромакей", command=lambda: self._switch_tab(14))
        fx_menu.add_command(label="Конструктор        Ctrl+4", command=lambda: self._switch_tab(15))
        fx_menu.add_command(label="Апскейл             Ctrl+9", command=lambda: self._switch_tab(16))
        fx_menu.add_command(label="Нейро-восстановление", command=lambda: self._switch_tab(17))
        fx_menu.add_command(label="Картинки и генерация", command=lambda: self._switch_tab(18))
        menubar.add_cascade(label="Эффекты", menu=fx_menu)

        export_menu = tk.Menu(menubar, tearoff=0)
        export_menu.add_command(label="GIF & Кадры        Ctrl+6", command=lambda: self._switch_tab(13))
        export_menu.add_command(label="Субтитры           Ctrl+5", command=lambda: self._switch_tab(12))
        export_menu.add_command(label="Сравнение          Ctrl+7", command=lambda: self._switch_tab(7))
        menubar.add_cascade(label="Экспорт", menu=export_menu)

        # Рецепты
        recipe_menu = tk.Menu(menubar, tearoff=0)
        recipe_menu.add_command(label="Сохранить рецепт...", command=self._recipe_save)
        recipe_menu.add_command(label="Загрузить рецепт...", command=self._recipe_load)
        recipe_menu.add_separator()
        recipe_menu.add_command(label="Управление рецептами", command=self._recipe_manage)
        recipe_menu.add_separator()
        recipe_menu.add_command(label="Экспорт пресета в .bat", command=self._export_bat)
        menubar.add_cascade(label="Рецепты", menu=recipe_menu)

        # Вид (тема)
        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Светлая", command=lambda: self._set_theme("light"))
        view_menu.add_command(label="Тёмная", command=lambda: self._set_theme("dark"))
        view_menu.add_command(label="Как в системе", command=lambda: self._set_theme("system"))
        menubar.add_cascade(label="Вид", menu=view_menu)

        # Справка
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="О программе", command=self._show_about)
        menubar.add_cascade(label="?", menu=help_menu)

        # Ноутбук (вкладки скрыты — переключение через меню)
        style = ttk.Style()
        style.layout("Hidden.TNotebook.Tab", [])
        self.notebook = ttk.Notebook(self.root, style="Hidden.TNotebook")
        try:
            self.style.configure("Hidden.TNotebook.Tab", padding=[7, 5],
                                 font=("Segoe UI", 9))
            self.style.configure("TNotebook.Tab", padding=[7, 5],
                                 font=("Segoe UI", 9))
        except Exception:
            pass
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 0))
        self._tab_compress()
        self._tab_trim()
        self._tab_concat()
        self._tab_filters()
        self._tab_convert()
        self._tab_watermark()
        self._tab_batch()
        self._tab_compare()
        self._tab_audio()
        self._tab_stabilize()
        self._tab_geometry()
        self._tab_queue()
        self._tab_subtitles()
        self._tab_gif()
        self._tab_chroma()
        self._tab_enhance()
        self._tab_upscale()
        self._tab_neural()
        self._tab_images()

        # Полоса вкладок — когда все вкладки созданы
        self._build_tabstrip()

        # Горячие клавиши
        self.root.bind("<Control-Key-1>", lambda e: self._switch_tab(0))
        self.root.bind("<Control-Key-2>", lambda e: self._switch_tab(3))
        self.root.bind("<Control-Key-3>", lambda e: self._switch_tab(9))
        self.root.bind("<Control-Key-4>", lambda e: self._switch_tab(15))
        self.root.bind("<Control-Key-5>", lambda e: self._switch_tab(12))
        self.root.bind("<Control-Key-6>", lambda e: self._switch_tab(13))
        self.root.bind("<Control-Key-7>", lambda e: self._switch_tab(7))
        self.root.bind("<Control-Key-8>", lambda e: self._switch_tab(6))
        self.root.bind("<Control-Key-9>", lambda e: self._switch_tab(16))
        self.root.bind("<Control-Key-0>", lambda e: self._switch_tab(17))

        bottom = ttk.Frame(self.root, padding=(12, 4))
        bottom.pack(fill="x", side="bottom")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x", pady=(2, 2))
        sf = ttk.Frame(bottom); sf.pack(fill="x")
        self.status_var = tk.StringVar(value="Проверка ffmpeg...")
        ttk.Label(sf, textvariable=self.status_var, font=("Segoe UI", 9)).pack(side="left")
        self.eta_var = tk.StringVar(value="")
        ttk.Label(sf, textvariable=self.eta_var, font=("Segoe UI", 9)).pack(side="left", padx=(12, 0))
        self.result_var = tk.StringVar(value="")
        ttk.Label(sf, textvariable=self.result_var, font=("Segoe UI", 9),
                  foreground="#1a7a1a").pack(side="right")

    def _build_header(self):
        header = ttk.Frame(self.root, padding=(12, 8, 12, 2))
        header.pack(fill="x")

        # Левая: железо
        hw = ttk.Frame(header); hw.pack(side="left")
        ttk.Label(hw, text="Ускорение:", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.gpu_label = ttk.Label(hw, text="...", font=("Segoe UI", 9, "bold"), foreground="#1a7a1a")
        self.gpu_label.pack(side="left", padx=(4, 0))
        self.gpu_detail = ttk.Label(hw, text="", font=("Segoe UI", 9), foreground="#888")
        self.gpu_detail.pack(side="left", padx=(4, 0))
        ttk.Label(hw, text=" | Без GPU = медленно", font=("Segoe UI", 8),
                  foreground="#cc6600").pack(side="left", padx=(10, 0))

        # Центр: тема
        theme_frame = ttk.Frame(header); theme_frame.pack(side="left", padx=(30, 0))
        ttk.Label(theme_frame, text="Тема:", font=("Segoe UI", 9)).pack(side="left", padx=(0, 4))
        self.thm_light = ttk.Button(theme_frame, text="☀", width=3,
                                     command=lambda: self._set_theme("light"))
        self.thm_light.pack(side="left", padx=1)
        self.thm_dark = ttk.Button(theme_frame, text="☾", width=3,
                                    command=lambda: self._set_theme("dark"))
        self.thm_dark.pack(side="left", padx=1)
        self.thm_system = ttk.Button(theme_frame, text="🖥", width=3,
                                      command=lambda: self._set_theme("system"))
        self.thm_system.pack(side="left", padx=1)

        # Контекстное меню
        cm = ttk.Button(theme_frame, text="📎", width=3,
                        command=self._toggle_context_menu)
        cm.pack(side="left", padx=(8, 0))
        self._cm_update_label()

        # О программе
        ttk.Button(theme_frame, text="?", width=2, command=self._show_about).pack(side="left", padx=(8, 0))

        # Правая: режим
        mode_frame = ttk.Frame(header); mode_frame.pack(side="right")
        ttk.Label(mode_frame, text="Режим:", font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.mode_btn_simple = ttk.Button(mode_frame, text="Простой", width=10,
                                          command=lambda: self._set_mode(False))
        self.mode_btn_simple.pack(side="left", padx=(0, 1))
        self.mode_btn_dev = ttk.Button(mode_frame, text="Разработчик", width=14,
                                       command=lambda: self._set_mode(True))
        self.mode_btn_dev.pack(side="left")
        self._update_mode_buttons()

    # ==================================================================
    # Mode
    # ==================================================================

    def _set_mode(self, dev):
        if dev and not self._dev_warned:
            ok = messagebox.askokcancel(
                "Режим разработчика",
                "Открывает ВСЕ параметры кодирования.\n\n"
                "Изменение без понимания может ухудшить качество,\n"
                "сломать файл или сделать кодирование крайне долгим.\n\nПродолжить?",
            )
            if not ok: return
            self._dev_warned = True
        self.dev_mode = dev
        self._update_mode_buttons()
        self._tab_compress_mode()
        self._tab_filters_mode()
        self._tab_convert_mode()
        self._tab_images_mode()

    def _update_mode_buttons(self):
        if self.dev_mode:
            self.mode_btn_simple.state(["!pressed"]); self.mode_btn_dev.state(["pressed"])
        else:
            self.mode_btn_simple.state(["pressed"]); self.mode_btn_dev.state(["!pressed"])

    # ==================================================================
    # Helpers
    # ==================================================================

    def _drop_entry(self, parent, row, col=0, colspan=3, label="Файл:",
                    sticky="ew", pady=4, padx=12):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=col, columnspan=colspan, sticky=sticky, pady=pady, padx=padx)
        ttk.Label(frame, text=label).pack(side="left")
        var = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=var)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.drop_target_register(DND_FILES)
        entry.dnd_bind("<<Drop>>", lambda e: self._on_drop(var, e))
        ttk.Button(frame, text="Обзор", command=lambda: self._pick_file(var)).pack(side="left")
        return var

    def _on_drop(self, var, event):
        path = event.data.strip()
        if path.startswith("{") and path.endswith("}"): path = path[1:-1]
        if os.path.isfile(path):
            var.set(path)
            if hasattr(self, "_active_info_label"):
                self._show_video_info(var, self._active_info_label)

    def _pick_file(self, var, filetypes=None):
        if filetypes is None:
            filetypes = [("Видео", "*.mp4 *.mov *.avi *.mkv *.webm *.m4v"), ("Все", "*.*")]
        path = filedialog.askopenfilename(title="Выберите файл", filetypes=filetypes)
        if path: var.set(path)

    def _pick_image(self, var):
        path = filedialog.askopenfilename(
            title="Выберите изображение",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.bmp"), ("Все", "*.*")])
        if path: var.set(path)

    def _pick_folder(self, var):
        path = filedialog.askdirectory(title="Выберите папку")
        if path: var.set(path)

    def _pick_audio(self, var):
        path = filedialog.askopenfilename(
            title="Выберите аудио",
            filetypes=[("Аудио", "*.mp3 *.aac *.wav *.m4a *.ogg *.wma *.flac"), ("Все", "*.*")])
        if path: var.set(path)

    def _run_in_thread(self, target):
        self.cancel_flag = False
        self.progress["value"] = 0
        self.eta_var.set("")
        self.result_var.set("")
        self._op_start_time = time.time()
        self.status_var.set("Выполнение...")
        threading.Thread(target=target, daemon=True).start()

    def _progress(self, pct, eta=""):
        self.root.after(0, lambda: self.progress.configure(value=pct))
        if eta: self.root.after(0, lambda: self.eta_var.set(f"Осталось: {eta}"))

    def _check_cancel(self): return self.cancel_flag

    def _done(self, before_size, after_size, out_path):
        if not is_valid_video(out_path, min_size_kb=50):
            self._error("Выходной файл повреждён или пуст. Возможно, ffmpeg завершился с ошибкой.\n"
                       f"Файл: {out_path}")
            return
        ratio = before_size / after_size if after_size > 0 else 1
        elapsed = time.time() - self._op_start_time
        self.root.after(0, lambda: self.progress.configure(value=100))
        self.root.after(0, lambda: self.eta_var.set(""))
        self.root.after(0, lambda: self.status_var.set(f"Готово за {elapsed:.0f}с"))
        self.root.after(0, lambda: self.result_var.set(
            f"{format_size(before_size)} → {format_size(after_size)} (в {ratio:.1f} раз) | {out_path}"))

    def _error(self, msg):
        self.root.after(0, lambda: self.status_var.set("Ошибка"))
        self.root.after(0, lambda: self.eta_var.set(""))
        self.root.after(0, lambda: self._show_error_dialog(msg))

    def _show_error_dialog(self, msg):
        """Показывает ошибку в диалоге с возможностью копирования текста."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Ошибка")
        dlg.geometry("550x300")
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()
        frame = ttk.Frame(dlg, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Произошла ошибка (текст можно выделить и скопировать):",
                  font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))
        txt = tk.Text(frame, wrap="word", font=("Consolas", 9), height=10)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", msg)
        txt.configure(state="disabled")
        btn = ttk.Button(frame, text="OK", command=dlg.destroy)
        btn.pack(pady=(8, 0))
        dlg.wait_window()

    def _show_video_info(self, path_var, label_widget):
        path = path_var.get()
        if not path or not os.path.isfile(path): return
        try:
            info = get_info(path)
            if info.get("width"):
                size = os.path.getsize(path); dur = float(info.get("duration", 0))
                br = int(info.get("bit_rate", 0)) / 1000
                label_widget.configure(
                    text=f"{format_size(size)}, {info['width']}x{info['height']}, "
                         f"{format_duration(dur)}, {info.get('codec_name','?')}, {br:.0f} кбит/с")
        except Exception: pass

    def _show_estimate(self, path, preset, label_widget):
        try:
            lo, hi = estimate_size(path, preset)
            if lo > 0:
                label_widget.configure(text=f"Прогноз: {lo}-{hi} МБ ({PRESET_LABELS.get(preset, preset)})")
        except Exception: pass

    def _extract_frame(self, path, timestamp, output_png):
        """Извлекает кадр в PNG."""
        ffmpeg = find_ffmpeg()
        import subprocess
        subprocess.run([
            ffmpeg, "-hide_banner", "-ss", str(timestamp), "-i", path,
            "-vframes", "1", "-q:v", "2", "-y", output_png,
        ], capture_output=True, check=True)

    def _psnr_compare(self, orig, comp, callback):
        """Запускает PSNR сравнение и возвращает результат через callback."""
        ffmpeg = find_ffmpeg()
        import subprocess as sp
        cmd = [
            ffmpeg, "-hide_banner",
            "-i", orig, "-i", comp,
            "-lavfi", "[0:v][1:v]psnr",
            "-f", "null", "NUL",
        ]
        proc = sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.PIPE,
                         text=True, encoding="utf-8", errors="replace")
        import re
        out = ""
        for line in proc.stderr:
            if self.cancel_flag:
                proc.terminate(); break
            if "PSNR" in line:
                out = line
        proc.wait()
        # Parse "PSNR y:40.29 u:46.45 v:46.62 average:41.57"
        m = re.search(r"PSNR\s+y:([\d.]+)\s+u:([\d.]+)\s+v:([\d.]+)\s+average:([\d.]+)", out)
        if m:
            result = {"y": float(m.group(1)), "u": float(m.group(2)),
                      "v": float(m.group(3)), "avg": float(m.group(4))}
            callback(result)
        else:
            callback(None)

    # ==================================================================
    # Tab 1: Сжатие
    # ==================================================================
    def _build_tabstrip(self):
        """Своя полоса вкладок: нативные ttk-вкладки тема режет по ~5 символов."""
        names = []
        for i in range(int(self.notebook.index("end"))):
            names.append(self.notebook.tab(i, "text"))
        # "Видео | Инструменты..." группировать не будем — просто компактный ряд
        self._ts_frame = tk.Frame(self.root)
        self._ts_frame.pack(fill="x", padx=8, pady=(4, 0), before=self.notebook)
        self._ts_labels = []
        for i, nm in enumerate(names):
            lb = tk.Label(self._ts_frame, text=nm, font=("Segoe UI", 10), padx=9, pady=4,
                          cursor="hand2")
            lb.pack(side="left")
            lb.bind("<Button-1>", lambda e, k=i: self.notebook.select(k))
            self._ts_labels.append(lb)
        self.notebook.bind("<<NotebookTabChanged>>",
                           lambda e: self._refresh_tabstrip())
        self._refresh_tabstrip()

    def _refresh_tabstrip(self):
        if not getattr(self, "_ts_labels", None):
            return
        try:
            dark = (self.theme_var.get() == "dark") or (
                self.theme_var.get() == "system" and self._system_dark)
        except Exception:
            dark = True
        bg_off = "#2b2b2b" if dark else "#e8e8e8"
        fg_off = "#d8d8d8" if dark else "#404040"
        bg_on = "#2f6fb0"
        fg_on = "#ffffff"
        cur = None
        try:
            cur = int(self.notebook.index("current") if str(self.notebook.index("end")) != "0" else None)
        except Exception:
            cur = None
        for i, lb in enumerate(self._ts_labels):
            on = (i == cur)
            lb.configure(bg=bg_on if on else bg_off, fg=fg_on if on else fg_off)
        self._ts_frame.configure(bg=self.root.cget("bg"))

    def _tab_compress(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Сжатие")
        tab.columnconfigure(0, weight=1)
        self.cp_file = self._drop_entry(tab, 0, label="Видео:")
        self._active_info_label = tk.StringVar()
        cp_info = ttk.Label(tab, text="", font=("Segoe UI", 9))
        cp_info.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        self.cp_file.trace_add("write", lambda *a: (
            self._show_video_info(self.cp_file, cp_info),
            self._show_estimate(self.cp_file.get(), self.cp_preset.get(), self.cp_est)
        ))

        self.cp_simple = ttk.Frame(tab)
        self.cp_simple.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(self.cp_simple, text="Качество:").grid(row=0, column=0, sticky="w")
        self.cp_preset = tk.StringVar(value="balanced")
        c = ttk.Combobox(self.cp_simple, textvariable=self.cp_preset,
                         values=list(PRESET_LABELS.keys()), state="readonly", width=20)
        c.grid(row=0, column=1, sticky="w", padx=6)
        pl = ttk.Label(self.cp_simple, text=PRESET_LABELS["balanced"])
        pl.grid(row=0, column=2, sticky="w", padx=6)
        c.bind("<<ComboboxSelected>>", lambda e: (
            pl.configure(text=PRESET_LABELS.get(self.cp_preset.get(), "")),
            self._show_estimate(self.cp_file.get(), self.cp_preset.get(), self.cp_est)))
        self.cp_est = ttk.Label(tab, text="", font=("Segoe UI", 9))
        self.cp_est.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 4))
        self._build_cp_dev(tab)
        bf = ttk.Frame(tab)
        bf.grid(row=10, column=0, columnspan=3, pady=8, padx=12, sticky="w")
        ttk.Button(bf, text="Сжать", command=self._run_compress).pack(side="left")
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)
        self._tab_compress_mode()

    def _build_cp_dev(self, tab):
        self.cp_dev = ttk.LabelFrame(tab, text="Параметры разработчика", padding=8)
        self.cp_dev.grid(row=4, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        for row in range(6): self.cp_dev.columnconfigure(row, weight=0)
        self.cp_dev.columnconfigure(3, weight=1)

        ttk.Label(self.cp_dev, text="Качество:").grid(row=0, column=0, sticky="w")
        self.cp_quality = tk.IntVar(value=25)
        ttk.Scale(self.cp_dev, from_=0, to=51, variable=self.cp_quality, orient="horizontal", length=160,
                  command=lambda v: self.cp_qval.configure(text=str(int(float(v))))).grid(row=0, column=1, sticky="w", padx=6)
        self.cp_qval = ttk.Label(self.cp_dev, text="25", width=3); self.cp_qval.grid(row=0, column=2, sticky="w")
        ttk.Label(self.cp_dev, text="0=lossless 20=vis.lossless 25=balanced 32=tiny",
                  font=("Segoe UI", 8)).grid(row=0, column=3, sticky="w", padx=6)

        ttk.Label(self.cp_dev, text="GOP:").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.cp_gop = tk.IntVar(value=300)
        ttk.Scale(self.cp_dev, from_=10, to=1000, variable=self.cp_gop, orient="horizontal", length=160,
                  command=lambda v: self.cp_gval.configure(text=str(int(float(v))))).grid(row=1, column=1, sticky="w", padx=6, pady=(4, 0))
        self.cp_gval = ttk.Label(self.cp_dev, text="300", width=4); self.cp_gval.grid(row=1, column=2, sticky="w", pady=(4, 0))
        ttk.Label(self.cp_dev, text="I-кадр каждые N кадров", font=("Segoe UI", 8)).grid(row=1, column=3, sticky="w", padx=6, pady=(4, 0))

        ttk.Label(self.cp_dev, text="B-фреймы:").grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.cp_bf = tk.IntVar(value=7)
        ttk.Scale(self.cp_dev, from_=0, to=16, variable=self.cp_bf, orient="horizontal", length=160,
                  command=lambda v: self.cp_bfval.configure(text=str(int(float(v))))).grid(row=2, column=1, sticky="w", padx=6, pady=(4, 0))
        self.cp_bfval = ttk.Label(self.cp_dev, text="7", width=3); self.cp_bfval.grid(row=2, column=2, sticky="w", pady=(4, 0))
        ttk.Label(self.cp_dev, text="0=без B-фреймов 4-7=оптимально", font=("Segoe UI", 8)).grid(row=2, column=3, sticky="w", padx=6, pady=(4, 0))

        ttk.Label(self.cp_dev, text="Энкодер:").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.cp_encoder = tk.StringVar(value="auto")
        ttk.Combobox(self.cp_dev, textvariable=self.cp_encoder,
                     values=["auto"] + list(ENCODER_META.keys()), state="readonly", width=16).grid(
            row=3, column=1, sticky="w", padx=6, pady=(6, 0))
        ttk.Label(self.cp_dev, text="Preset:").grid(row=3, column=2, sticky="w", padx=(16, 0), pady=(6, 0))
        self.cp_speed = tk.StringVar(value="medium")
        ttk.Combobox(self.cp_dev, textvariable=self.cp_speed,
                     values=["ultrafast","superfast","veryfast","faster","fast","medium","slow","slower","veryslow"],
                      state="readonly", width=12).grid(row=3, column=3, sticky="w", padx=6, pady=(6, 0))

        # Пользовательские пресеты
        ttk.Label(self.cp_dev, text="Свои пресеты:").grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.cp_user_preset = tk.StringVar(value="")
        self.cp_user_combo = ttk.Combobox(self.cp_dev, textvariable=self.cp_user_preset,
                                          values=[], state="readonly", width=18)
        self.cp_user_combo.grid(row=4, column=1, sticky="w", padx=6, pady=(8, 0))
        self.cp_user_combo.bind("<<ComboboxSelected>>", self._cp_load_user_preset)
        ttk.Button(self.cp_dev, text="Сохранить", command=self._cp_save_preset).grid(
            row=4, column=2, sticky="w", padx=(6, 0), pady=(8, 0))
        ttk.Button(self.cp_dev, text="Удалить", command=self._cp_delete_preset).grid(
            row=4, column=3, sticky="w", padx=6, pady=(8, 0))
        self._cp_refresh_user_presets()

        ttk.Label(self.cp_dev, text="Команда ffmpeg:").grid(row=5, column=0, sticky="w", pady=(8, 0))
        self.cp_cmd = tk.Text(self.cp_dev, height=2, width=70, font=("Consolas", 8), state="disabled")
        self.cp_cmd.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(2, 0))

    def _tab_compress_mode(self):
        if self.dev_mode: self.cp_simple.grid_remove(); self.cp_dev.grid()
        else: self.cp_simple.grid(); self.cp_dev.grid_remove()

    def _cp_refresh_user_presets(self):
        names = list_presets()
        self.cp_user_combo.configure(values=names)

    def _cp_save_preset(self):
        name = self.cp_user_preset.get().strip()
        if not name:
            messagebox.showwarning("Пресет", "Введите имя пресета"); return
        settings = {
            "quality": self.cp_quality.get(),
            "gop": self.cp_gop.get(),
            "bf": self.cp_bf.get(),
            "encoder": self.cp_encoder.get(),
            "speed": self.cp_speed.get(),
        }
        save_preset(name, settings)
        self._cp_refresh_user_presets()
        self.cp_user_preset.set(name)
        self.status_var.set(f"Пресет '{name}' сохранён")

    def _cp_delete_preset(self):
        name = self.cp_user_preset.get()
        if not name: return
        if messagebox.askyesno("Удалить", f"Удалить пресет '{name}'?"):
            delete_preset(name)
            self._cp_refresh_user_presets()
            self.cp_user_preset.set("")
            self.status_var.set(f"Пресет '{name}' удалён")

    def _cp_load_user_preset(self, event=None):
        name = self.cp_user_preset.get()
        presets = load_presets()
        if name in presets:
            s = presets[name]
            self.cp_quality.set(s.get("quality", 25))
            self.cp_qval.configure(text=str(s.get("quality", 25)))
            self.cp_gop.set(s.get("gop", 300))
            self.cp_gval.configure(text=str(s.get("gop", 300)))
            self.cp_bf.set(s.get("bf", 7))
            self.cp_bfval.configure(text=str(s.get("bf", 7)))
            self.cp_encoder.set(s.get("encoder", "auto"))
            self.cp_speed.set(s.get("speed", "medium"))

    def _run_compress(self):
        path = self.cp_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        if self.dev_mode:
            ename = self.cp_encoder.get()
            encoder = ename if ename != "auto" else detect_gpu_encoder()
            enc_meta = ENCODER_META[encoder]; enc_type = enc_meta["type"]
            q, g, bf, speed = self.cp_quality.get(), self.cp_gop.get(), self.cp_bf.get(), self.cp_speed.get()
            cmd_parts = [f"ffmpeg -i input.mp4 -c:v {encoder}"]
            if enc_type == "cpu": cmd_parts.append(f"-crf {q} -preset {speed} -g {g} -bf {bf}")
            elif enc_type == "qsv": cmd_parts.append(f"-global_quality {q} -preset {speed} -g {g} -bf {bf}")
            elif enc_type == "nvenc": cmd_parts.append(f"-qp {q} -preset {speed} -g {g} -bf {bf}")
            elif enc_type == "amf": cmd_parts.append(f"-qp_i {q} -qp_p {q} -qp_b {q} -preset {speed} -g {g} -bf {bf}")
            cmd_parts.append("-c:a aac -b:a 192k output.mp4")
            self.cp_cmd.configure(state="normal"); self.cp_cmd.delete("1.0", "end")
            self.cp_cmd.insert("1.0", " \\\n    ".join(cmd_parts)); self.cp_cmd.configure(state="disabled")

            from videotools.compress import build_cmd
            out_path = path.rsplit(".", 1)[0] + "_dev.mp4"
            info = get_info(path); total_dur = float(info.get("duration", 0))
            import subprocess
            def target():
                try:
                    al = build_cmd(path, out_path, encoder, q, speed, g, enc_type)
                    if "-bf" in al: al[al.index("-bf") + 1] = str(bf)
                    else: al.insert(-4, "-bf"); al.insert(-4, str(bf))
                    rc, cancelled = run_ffmpeg(al, self._progress, self._check_cancel, total_dur)
                    if cancelled: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    if rc != 0: raise subprocess.CalledProcessError(rc, al)
                    self._done(before, os.path.getsize(out_path), out_path)
                except Exception as e: self._error(str(e))
        else:
            preset = self.cp_preset.get()
            def target():
                try:
                    out, c = compress(path, preset=preset, progress_callback=self._progress, cancel_check=self._check_cancel)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    self._done(before, os.path.getsize(out), out)
                except Exception as e: self._error(str(e))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 2: Обрезка  (сокращённо)
    # ==================================================================
    def _tab_trim(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Резка")
        tab.columnconfigure(0, weight=1)
        self.tr_file = self._drop_entry(tab, 0, label="Видео:")
        f = ttk.Frame(tab); f.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(f, text="Начало (сек):").pack(side="left")
        self.tr_start = tk.StringVar(value="0"); ttk.Entry(f, textvariable=self.tr_start, width=8).pack(side="left", padx=6)
        ttk.Label(f, text="Конец (0=до конца):").pack(side="left", padx=(12, 0))
        self.tr_end = tk.StringVar(value="0"); ttk.Entry(f, textvariable=self.tr_end, width=8).pack(side="left", padx=6)
        ttk.Label(tab, text="Быстрая обрезка без перекодирования (может быть неточной).",
                  font=("Segoe UI", 8), foreground="#888").grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=(2, 8))
        bf = ttk.Frame(tab); bf.grid(row=3, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Обрезать", command=self._run_trim).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_trim(self):
        path = self.tr_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        s = float(self.tr_start.get() or 0); e = float(self.tr_end.get() or 0)
        if e <= 0: e = None
        def target():
            try:
                out, c = trim(path, start_sec=s if s > 0 else None, end_sec=e,
                              progress_callback=self._progress, cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 3: Склейка
    # ==================================================================
    def _tab_concat(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Склейка")
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, text="Файлы (по одному на строку):").grid(row=0, column=0, sticky="w", padx=12, pady=(6,2))
        self.cc_text = tk.Text(tab, height=5, width=68)
        self.cc_text.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        br = ttk.Frame(tab); br.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Button(br, text="Добавить файлы", command=self._add_concat_files).pack(side="left")
        ttk.Button(br, text="Очистить", command=lambda: self.cc_text.delete("1.0","end")).pack(side="left", padx=6)
        ttk.Label(tab, text="Переход:").grid(row=3, column=0, sticky="w", padx=12, pady=(6,2))
        self.cc_trans = tk.StringVar(value="none")
        ttk.Radiobutton(tab, text="Без перехода", variable=self.cc_trans, value="none").grid(row=3, column=1, sticky="w", padx=6)
        ttk.Radiobutton(tab, text="Затемнение", variable=self.cc_trans, value="fade").grid(row=3, column=2, sticky="w", padx=6)
        bf = ttk.Frame(tab); bf.grid(row=4, column=0, columnspan=3, pady=8, padx=12, sticky="w")
        ttk.Button(bf, text="Склеить", command=self._run_concat).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _add_concat_files(self):
        paths = filedialog.askopenfilenames(title="Выберите видео (в нужном порядке)",
                                            filetypes=[("Видео", "*.mp4 *.mov *.avi *.mkv"), ("Все", "*.*")])
        for p in paths: self.cc_text.insert("end", p + "\n")

    def _run_concat(self):
        paths = [l.strip() for l in self.cc_text.get("1.0","end").split("\n") if l.strip()]
        if len(paths) < 2: messagebox.showwarning("Файлы", "Добавьте минимум 2 видео"); return
        trans = self.cc_trans.get()
        def target():
            try:
                base, _ = os.path.splitext(paths[0]); out_path = f"{base}_joined.mp4"
                before = sum(os.path.getsize(p) for p in paths if os.path.isfile(p))
                out, c = concat(paths, output_path=out_path, transition=trans,
                                progress_callback=self._progress, cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 4: Фильтры
    # ==================================================================
    def _tab_filters(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Фильтры")
        tab.columnconfigure(0, weight=1)
        self.fl_file = self._drop_entry(tab, 0, label="Видео:")
        self.fl_simple = ttk.Frame(tab); self.fl_simple.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(self.fl_simple, text="Denoise:").grid(row=0, column=0, sticky="w", pady=2)
        self.fl_dn = tk.StringVar(value="off")
        ttk.Combobox(self.fl_simple, textvariable=self.fl_dn, values=["off","light","medium","strong"],
                     state="readonly", width=10).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(self.fl_simple, text="Sharpen:").grid(row=0, column=2, sticky="w", padx=(16,0), pady=2)
        self.fl_sh = tk.StringVar(value="off")
        ttk.Combobox(self.fl_simple, textvariable=self.fl_sh, values=["off","light","medium","strong"],
                     state="readonly", width=10).grid(row=0, column=3, sticky="w", padx=6)
        ttk.Label(self.fl_simple, text="Качество:").grid(row=1, column=0, sticky="w", pady=(8,2))
        self.fl_preset = tk.StringVar(value="balanced")
        ttk.Combobox(self.fl_simple, textvariable=self.fl_preset,
                     values=list(PRESET_LABELS.keys()), state="readonly", width=14).grid(row=1, column=1, sticky="w", padx=6)

        self.fl_dev = ttk.LabelFrame(tab, text="Разработчик: цветокоррекция", padding=8)
        self.fl_dev.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Label(self.fl_dev, text="Яркость:").grid(row=0, column=0, sticky="w")
        self.fl_bright = tk.DoubleVar(value=0.0)
        ttk.Scale(self.fl_dev, from_=-0.5, to=0.5, variable=self.fl_bright, orient="horizontal", length=140,
                  command=lambda v: self.fl_bval.configure(text=f"{float(v):.2f}")).grid(row=0, column=1, sticky="w", padx=6)
        self.fl_bval = ttk.Label(self.fl_dev, text="0.00", width=5); self.fl_bval.grid(row=0, column=2, sticky="w")
        ttk.Label(self.fl_dev, text="Контраст:").grid(row=0, column=3, sticky="w", padx=(16,0))
        self.fl_contrast = tk.DoubleVar(value=1.0)
        ttk.Scale(self.fl_dev, from_=0.5, to=2.0, variable=self.fl_contrast, orient="horizontal", length=140,
                  command=lambda v: self.fl_cval.configure(text=f"{float(v):.2f}")).grid(row=0, column=4, sticky="w", padx=6)
        self.fl_cval = ttk.Label(self.fl_dev, text="1.00", width=5); self.fl_cval.grid(row=0, column=5, sticky="w")
        ttk.Label(self.fl_dev, text="Насыщенность:").grid(row=1, column=0, sticky="w", pady=(4,0))
        self.fl_sat = tk.DoubleVar(value=1.0)
        ttk.Scale(self.fl_dev, from_=0.0, to=3.0, variable=self.fl_sat, orient="horizontal", length=140,
                  command=lambda v: self.fl_sval.configure(text=f"{float(v):.2f}")).grid(row=1, column=1, sticky="w", padx=6, pady=(4,0))
        self.fl_sval = ttk.Label(self.fl_dev, text="1.00", width=5); self.fl_sval.grid(row=1, column=2, sticky="w", pady=(4,0))
        ttk.Label(tab, text="Denoise убирает шум, Sharpen добавляет чёткость.",
                  font=("Segoe UI", 8)).grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(2,6))
        bf = ttk.Frame(tab); bf.grid(row=4, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Применить", command=self._run_filters).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)
        self._tab_filters_mode()

    def _tab_filters_mode(self):
        if self.dev_mode: self.fl_dev.grid()
        else: self.fl_dev.grid_remove()

    def _run_filters(self):
        path = self.fl_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        ek = {}
        if self.dev_mode:
            ek = {"brightness": self.fl_bright.get(), "contrast": self.fl_contrast.get(),
                  "saturation": self.fl_sat.get()}
        def target():
            try:
                out, c = apply_filters(path, denoise=self.fl_dn.get(), sharpen=self.fl_sh.get(),
                                       preset=self.fl_preset.get(), progress_callback=self._progress,
                                       cancel_check=self._check_cancel, **ek)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 5: Конвертация
    # ==================================================================
    def _tab_convert(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Формат")
        tab.columnconfigure(0, weight=1)
        self.cv_file = self._drop_entry(tab, 0, label="Видео:")
        self.cv_simple = ttk.Frame(tab); self.cv_simple.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(self.cv_simple, text="Целевой FPS:").grid(row=0, column=0, sticky="w")
        self.cv_fps = tk.StringVar(value="60")
        ttk.Combobox(self.cv_simple, textvariable=self.cv_fps, values=["24","30","60","120"],
                     state="readonly", width=6).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(self.cv_simple, text="Качество:").grid(row=0, column=2, sticky="w", padx=(16,0))
        self.cv_preset = tk.StringVar(value="balanced")
        ttk.Combobox(self.cv_simple, textvariable=self.cv_preset,
                     values=list(PRESET_LABELS.keys()), state="readonly", width=14).grid(row=0, column=3, sticky="w", padx=6)

        self.cv_dev = ttk.Frame(tab); self.cv_dev.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(self.cv_dev, text="Свой FPS:").pack(side="left")
        self.cv_custom_fps = tk.StringVar(value="")
        ttk.Entry(self.cv_dev, textvariable=self.cv_custom_fps, width=6).pack(side="left", padx=6)
        ttk.Label(self.cv_dev, text="(напр. 48)", font=("Segoe UI", 8)).pack(side="left", padx=6)

        # Замена аудио
        self.cv_audio_frame = ttk.LabelFrame(tab, text="Замена аудиодорожки", padding=8)
        self.cv_audio_frame.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=6)
        ttk.Label(self.cv_audio_frame, text="Аудиофайл:").grid(row=0, column=0, sticky="w")
        self.cv_audio = tk.StringVar()
        ttk.Entry(self.cv_audio_frame, textvariable=self.cv_audio).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(self.cv_audio_frame, text="Обзор",
                   command=lambda: self._pick_audio(self.cv_audio)).grid(row=0, column=2)
        self.cv_audio_frame.columnconfigure(1, weight=1)

        # Скорость
        sp_frame = ttk.LabelFrame(tab, text="Скорость видео (slow-mo / fast-forward)", padding=6)
        sp_frame.grid(row=4, column=0, columnspan=3, sticky="ew", padx=12, pady=6)
        ttk.Label(sp_frame, text="Скорость:").pack(side="left")
        self.cv_speed = tk.DoubleVar(value=1.0)
        ttk.Scale(sp_frame, from_=0.25, to=4.0, variable=self.cv_speed, orient="horizontal", length=180,
                  command=lambda v: self.cv_speed_val.configure(
                      text=f"{float(v):.2f}x" if float(v) != 1.0 else "1.0x")).pack(side="left", padx=6)
        self.cv_speed_val = ttk.Label(sp_frame, text="1.0x", width=6, font=("Segoe UI", 9, "bold"))
        self.cv_speed_val.pack(side="left")
        ttk.Label(sp_frame, text="0.25x=замедл.  1x=исход  2x=ускор.  4x=оч.быстро",
                  font=("Segoe UI", 8)).pack(side="left", padx=6)
        ttk.Button(sp_frame, text="Применить скорость", command=self._run_speed).pack(side="right", padx=(12, 0))

        ttk.Label(tab, text="30→60: интерполяция (плавнее, файл БОЛЬШЕ). Без GPU — очень медленно.",
                  font=("Segoe UI", 8), foreground="#cc6600").grid(row=5, column=0, columnspan=3, sticky="w", padx=12, pady=(2,4))
        bf = ttk.Frame(tab); bf.grid(row=6, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Конвертировать FPS", command=self._run_convert).pack(side="left")
        ttk.Button(bf, text="Извлечь аудио", command=self._run_extract_audio).pack(side="left", padx=8)
        ttk.Button(bf, text="Заменить аудио", command=self._run_replace_audio).pack(side="left", padx=8)
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)
        self._tab_convert_mode()

    def _tab_convert_mode(self):
        if self.dev_mode: self.cv_dev.grid()
        else: self.cv_dev.grid_remove()

    def _run_convert(self):
        path = self.cv_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        custom = self.cv_custom_fps.get().strip()
        tfps = int(custom) if custom else int(self.cv_fps.get())
        def target():
            try:
                out, c = change_fps(path, target_fps=tfps, preset=self.cv_preset.get(),
                                    progress_callback=self._progress, cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_extract_audio(self):
        path = self.cv_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        def target():
            try:
                out, c = extract_audio(path)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_replace_audio(self):
        path = self.cv_file.get().strip()
        audio = self.cv_audio.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        if not os.path.isfile(audio): messagebox.showwarning("Файл", "Выберите аудиофайл"); return
        before = os.path.getsize(path)
        def target():
            try:
                out, c = replace_audio_fn(path, audio, progress_callback=self._progress,
                                          cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_speed(self):
        path = self.cv_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        factor = self.cv_speed.get()
        if factor == 1.0: messagebox.showinfo("Скорость", "Скорость не изменена (1.0x)"); return

        def target():
            try:
                out, c = speed_fn(path, factor=factor, progress_callback=self._progress,
                                  cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 6: Водяной знак
    # ==================================================================
    def _tab_watermark(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Знак")
        tab.columnconfigure(0, weight=1)
        self.wm_file = self._drop_entry(tab, 0, label="Видео:")
        mf = ttk.Frame(tab); mf.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        self.wm_mode = tk.StringVar(value="text")
        ttk.Radiobutton(mf, text="Текст", variable=self.wm_mode, value="text", command=self._wm_toggle).pack(side="left")
        ttk.Radiobutton(mf, text="Картинка", variable=self.wm_mode, value="image", command=self._wm_toggle).pack(side="left", padx=12)
        ttk.Radiobutton(mf, text="GIF", variable=self.wm_mode, value="gif", command=self._wm_toggle).pack(side="left", padx=12)
        self.wm_text_frame = ttk.Frame(tab); self.wm_text_frame.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(self.wm_text_frame, text="Текст:").pack(side="left")
        self.wm_text = tk.StringVar(value=""); ttk.Entry(self.wm_text_frame, textvariable=self.wm_text, width=30).pack(side="left", padx=6)
        self.wm_img_frame = ttk.Frame(tab); self.wm_img_frame.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(self.wm_img_frame, text="Изобр.:").pack(side="left")
        self.wm_img = tk.StringVar(); ttk.Entry(self.wm_img_frame, textvariable=self.wm_img, width=30).pack(side="left", padx=6)
        ttk.Button(self.wm_img_frame, text="Обзор", command=lambda: self._pick_image(self.wm_img)).pack(side="left")
        self.wm_gif_frame = ttk.Frame(tab); self.wm_gif_frame.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(self.wm_gif_frame, text="GIF:").pack(side="left")
        self.wm_gif = tk.StringVar(); ttk.Entry(self.wm_gif_frame, textvariable=self.wm_gif, width=30).pack(side="left", padx=6)
        ttk.Button(self.wm_gif_frame, text="Обзор",
                   command=lambda: self._pick_image(self.wm_gif)).pack(side="left")
        pf = ttk.Frame(tab); pf.grid(row=4, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(pf, text="Позиция:").pack(side="left")
        self.wm_pos = tk.StringVar(value="bottom-right")
        for v, l in [("top-left","↖"),("top-right","↗"),("bottom-left","↙"),("bottom-right","↘"),("center","◎")]:
            ttk.Radiobutton(pf, text=l, variable=self.wm_pos, value=v).pack(side="left", padx=2)
        ttk.Label(tab, text="Наложение требует перекодирования.",
                  font=("Segoe UI", 8)).grid(row=5, column=0, columnspan=3, sticky="w", padx=12, pady=(2,6))
        bf = ttk.Frame(tab); bf.grid(row=6, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Наложить", command=self._run_watermark).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)
        self._wm_toggle()

    def _wm_toggle(self):
        mode = self.wm_mode.get()
        self.wm_text_frame.grid() if mode == "text" else self.wm_text_frame.grid_remove()
        self.wm_img_frame.grid() if mode == "image" else self.wm_img_frame.grid_remove()
        self.wm_gif_frame.grid() if mode == "gif" else self.wm_gif_frame.grid_remove()

    def _run_watermark(self):
        path = self.wm_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        def target():
            try:
                if self.wm_mode.get() == "text":
                    out, c = add_text(path, self.wm_text.get(), position=self.wm_pos.get(),
                                      progress_callback=self._progress, cancel_check=self._check_cancel)
                elif self.wm_mode.get() == "gif":
                    gif = self.wm_gif.get().strip()
                    if not os.path.isfile(gif): self._error("Выберите GIF"); return
                    out, c = add_gif_overlay(path, gif, position=self.wm_pos.get(),
                                             progress_callback=self._progress,
                                             cancel_check=self._check_cancel)
                else:
                    img = self.wm_img.get().strip()
                    if not os.path.isfile(img): self._error("Выберите изображение"); return
                    out, c = add_watermark(path, img, position=self.wm_pos.get(),
                                           progress_callback=self._progress, cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 7: Пакетная обработка
    # ==================================================================
    def _tab_batch(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Пакет")
        tab.columnconfigure(0, weight=1)
        ff = ttk.Frame(tab); ff.grid(row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=(8,4))
        ttk.Label(ff, text="Папка с видео:").pack(side="left")
        self.bt_folder = tk.StringVar(); ttk.Entry(ff, textvariable=self.bt_folder).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(ff, text="Обзор", command=lambda: self._pick_folder(self.bt_folder)).pack(side="left")
        ttk.Button(ff, text="Сканировать", command=self._scan_folder).pack(side="left", padx=(6,0))
        self.bt_list = tk.Text(tab, height=8, width=70)
        self.bt_list.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        pf = ttk.Frame(tab); pf.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(pf, text="Качество:").pack(side="left")
        self.bt_preset = tk.StringVar(value="balanced")
        ttk.Combobox(pf, textvariable=self.bt_preset, values=list(PRESET_LABELS.keys()),
                     state="readonly", width=14).pack(side="left", padx=6)
        ttk.Label(pf, text=PRESET_LABELS["balanced"]).pack(side="left", padx=6)
        ttk.Label(tab, text="Все видео из папки будут сжаты. Исходники не удаляются.",
                  font=("Segoe UI", 8)).grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(2,6))
        bf = ttk.Frame(tab); bf.grid(row=4, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Обработать всё", command=self._run_batch).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _scan_folder(self):
        folder = self.bt_folder.get().strip()
        if not os.path.isdir(folder): messagebox.showwarning("Папка", "Выберите папку"); return
        videos = []
        for f in os.listdir(folder):
            if f.lower().endswith((".mp4",".mov",".avi",".mkv",".webm",".m4v")):
                videos.append(os.path.join(folder, f))
        self.bt_list.delete("1.0","end")
        total = 0
        for v in sorted(videos):
            sz = os.path.getsize(v); total += sz
            self.bt_list.insert("end", f"{format_size(sz):>8s}  {os.path.basename(v)}\n")
        self.bt_list.insert("end", f"\n--- Всего: {len(videos)} файлов, {format_size(total)} ---\n")

    def _run_batch(self):
        folder = self.bt_folder.get().strip()
        if not os.path.isdir(folder): messagebox.showwarning("Папка", "Выберите папку"); return
        videos = []
        for f in os.listdir(folder):
            if f.lower().endswith((".mp4",".mov",".avi",".mkv",".webm",".m4v")):
                videos.append(os.path.join(folder, f))
        if not videos: messagebox.showwarning("Папка", "Нет видео в папке"); return
        preset = self.bt_preset.get()
        total_before = sum(os.path.getsize(v) for v in videos)
        self.bt_list.delete("1.0","end")
        def target():
            total_after = 0; done = 0
            for v in videos:
                if self.cancel_flag: break
                self.root.after(0, lambda v=v: self.bt_list.insert("end", f"Сжатие: {os.path.basename(v)}...\n"))
                self.root.after(0, lambda: self.bt_list.see("end"))
                try:
                    out, cancelled = compress(v, preset=preset, progress_callback=self._progress, cancel_check=self._check_cancel)
                    if cancelled: break
                    after = os.path.getsize(out); total_after += after; done += 1
                    r = os.path.getsize(v) / after
                    self.root.after(0, lambda a=after, r=r, o=out:
                        self.bt_list.insert("end", f"  OK: {format_size(a)} (в {r:.1f}x) → {os.path.basename(o)}\n"))
                except Exception as e:
                    self.root.after(0, lambda e=e: self.bt_list.insert("end", f"  ОШИБКА: {e}\n"))
                self.root.after(0, lambda: self.bt_list.see("end"))
            if self.cancel_flag:
                self.root.after(0, lambda: self.status_var.set("Пакет: отменено"))
            else:
                self.root.after(0, lambda: self.progress.configure(value=100))
                self.root.after(0, lambda: self.status_var.set(
                    f"Пакет готов: {done}/{len(videos)}, {format_size(total_before)} → {format_size(total_after)}"))
                self.root.after(0, lambda: self.bt_list.insert("end",
                    f"\n=== Готово: {done} файлов, {format_size(total_before)} → {format_size(total_after)}\n"))
                self.root.after(0, lambda: self.bt_list.see("end"))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 8: Сравнение качества
    # ==================================================================
    def _tab_compare(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text="Сравн.")
        tab.columnconfigure(0, weight=1); tab.columnconfigure(1, weight=1)

        ttk.Label(tab, text="Исходное видео:").grid(row=0, column=0, sticky="w", padx=12, pady=(8,2))
        self.cm_orig = self._drop_entry(tab, 1, col=0, colspan=2, label="Оригинал:", padx=12)

        ttk.Label(tab, text="Сжатое видео:").grid(row=2, column=0, sticky="w", padx=12, pady=(8,2))
        self.cm_comp = self._drop_entry(tab, 3, col=0, colspan=2, label="Сжатое:", padx=12)

        ttk.Label(tab, text="Метка времени (сек):").grid(row=4, column=0, sticky="w", padx=12, pady=(8,2))
        frm = ttk.Frame(tab); frm.grid(row=5, column=0, columnspan=2, sticky="w", padx=12, pady=2)
        self.cm_ts = tk.StringVar(value="0")
        ttk.Entry(frm, textvariable=self.cm_ts, width=10).pack(side="left")
        ttk.Label(frm, text="(секунда, для сравнения кадров)", font=("Segoe UI", 8)).pack(side="left", padx=6)

        bf = ttk.Frame(tab); bf.grid(row=6, column=0, columnspan=2, pady=8, padx=12, sticky="w")
        ttk.Button(bf, text="Сравнить (PSNR)", command=self._run_psnr).pack(side="left")
        ttk.Button(bf, text="Извлечь кадры", command=self._run_extract_frames).pack(side="left", padx=8)
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

        self.cm_result = ttk.Label(tab, text="", font=("Segoe UI", 10))
        self.cm_result.grid(row=7, column=0, columnspan=2, sticky="w", padx=12, pady=6)

        self.cm_quality = ttk.Label(tab, text="", font=("Segoe UI", 9))
        self.cm_quality.grid(row=8, column=0, columnspan=2, sticky="w", padx=12)

        self.cm_log = tk.Text(tab, height=5, width=70, font=("Consolas", 8), state="disabled")
        self.cm_log.grid(row=9, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 0))

    def _run_psnr(self):
        orig = self.cm_orig.get().strip()
        comp = self.cm_comp.get().strip()
        if not os.path.isfile(orig) or not os.path.isfile(comp):
            messagebox.showwarning("Файлы", "Выберите оба видеофайла"); return
        self.cancel_flag = False
        self.cm_result.configure(text="Вычисление PSNR...")
        self.cm_quality.configure(text="")
        self.cm_log.configure(state="normal"); self.cm_log.delete("1.0","end")
        self.cm_log.insert("1.0", f"Оригинал: {orig}\nСжатое: {comp}\nАнализ...\n")
        self.cm_log.configure(state="disabled")

        def cb(result):
            if result:
                y, u, v, avg = result["y"], result["u"], result["v"], result["avg"]
                self.cm_result.configure(
                    text=f"Y: {y:.2f} dB  |  U: {u:.2f} dB  |  V: {v:.2f} dB  |  Общий: {avg:.2f} dB")
                if avg >= 40: q = "Визуально прозрачно — отличить невозможно"
                elif avg >= 35: q = "Едва заметно при пристальном сравнении"
                elif avg >= 30: q = "Заметно при сравнении"
                else: q = "Значительная потеря качества"
                self.cm_quality.configure(text=q)
                self.cm_log.configure(state="normal"); self.cm_log.insert("end", f"\nPSNR: {avg:.2f} dB — {q}")
                self.cm_log.configure(state="disabled")
            else:
                self.cm_result.configure(text="Не удалось вычислить PSNR")
                self.cm_quality.configure(text="Возможно, видео разного размера или длительности")

        threading.Thread(target=lambda: self._psnr_compare(orig, comp, cb), daemon=True).start()

    def _run_extract_frames(self):
        orig = self.cm_orig.get().strip()
        comp = self.cm_comp.get().strip()
        if not os.path.isfile(orig):
            messagebox.showwarning("Файлы", "Выберите оба видеофайла"); return
        try:
            ts = float(self.cm_ts.get() or 0)
        except ValueError:
            messagebox.showwarning("Время", "Введите число (секунды)"); return
        base, _ = os.path.splitext(orig)
        png_orig = f"{base}_frame_orig.png"
        png_comp = f"{base}_frame_comp.png"

        self.cm_log.configure(state="normal"); self.cm_log.delete("1.0","end")
        self.cm_log.insert("1.0", f"Извлечение кадра на {ts}с...\n")
        self.cm_log.configure(state="disabled")

        def target():
            try:
                import subprocess
                self._extract_frame(orig, ts, png_orig)
                if os.path.exists(comp):
                    self._extract_frame(comp, ts, png_comp)
                self.root.after(0, lambda: self.cm_log.configure(state="normal"))
                self.root.after(0, lambda: self.cm_log.insert("end",
                    f"Оригинал: {png_orig}\nСжатое: {png_comp}\nОткройте оба файла для визуального сравнения."))
                self.root.after(0, lambda: self.cm_log.configure(state="disabled"))
                self.root.after(0, lambda: self.cm_result.configure(text="Кадры извлечены"))
                self.root.after(0, lambda: self.status_var.set(
                    f"Кадры сохранены: ..._frame_orig.png, ..._frame_comp.png"))
                import subprocess
                subprocess.Popen(["explorer", "/select,", os.path.abspath(png_orig)])
            except Exception as e:
                self._error(str(e))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 9: Аудио
    # ==================================================================

    def _tab_audio(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Аудио")
        tab.columnconfigure(0, weight=1)

        self.au_file = self._drop_entry(tab, 0, label="Видео:")

        # Громкость
        f1 = ttk.Frame(tab)
        f1.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        ttk.Label(f1, text="Громкость:").pack(side="left")
        self.au_volume = tk.DoubleVar(value=1.0)
        ttk.Scale(f1, from_=0.0, to=5.0, variable=self.au_volume, orient="horizontal", length=160,
                  command=lambda v: self.au_vval.configure(text=f"{float(v):.1f}x")).pack(side="left", padx=6)
        self.au_vval = ttk.Label(f1, text="1.0x", width=5)
        self.au_vval.pack(side="left")
        ttk.Label(f1, text="0=тихо  1=исходная  2=в 2 раза громче", font=("Segoe UI", 8)).pack(side="left", padx=6)

        # Фейды
        f2 = ttk.Frame(tab)
        f2.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        ttk.Label(f2, text="Fade in (сек):").pack(side="left")
        self.au_fadein = tk.StringVar(value="0")
        ttk.Entry(f2, textvariable=self.au_fadein, width=6).pack(side="left", padx=6)
        ttk.Label(f2, text="Fade out (сек):").pack(side="left", padx=(16, 0))
        self.au_fadeout = tk.StringVar(value="0")
        ttk.Entry(f2, textvariable=self.au_fadeout, width=6).pack(side="left", padx=6)

        # Скорость
        f3 = ttk.Frame(tab)
        f3.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        ttk.Label(f3, text="Скорость:").pack(side="left")
        self.au_speed = tk.DoubleVar(value=1.0)
        ttk.Scale(f3, from_=0.5, to=2.0, variable=self.au_speed, orient="horizontal", length=160,
                  command=lambda v: self.au_sval.configure(text=f"{float(v):.2f}x")).pack(side="left", padx=6)
        self.au_sval = ttk.Label(f3, text="1.00x", width=6)
        self.au_sval.pack(side="left")
        ttk.Label(f3, text="0.5=замедлить  2.0=ускорить", font=("Segoe UI", 8)).pack(side="left", padx=6)

        # Чекбоксы
        f4 = ttk.Frame(tab)
        f4.grid(row=4, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        self.au_normalize = tk.BooleanVar(value=False)
        ttk.Checkbutton(f4, text="Нормализовать громкость (loudnorm)", variable=self.au_normalize).pack(side="left")
        self.au_mute = tk.BooleanVar(value=False)
        ttk.Checkbutton(f4, text="Убрать звук (mute)", variable=self.au_mute).pack(side="left", padx=(16, 0))

        # Шумоподавление
        f5 = ttk.Frame(tab)
        f5.grid(row=5, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(f5, text="Шумоподавление:").pack(side="left")
        self.au_denoise = tk.StringVar(value="off")
        ttk.Combobox(f5, textvariable=self.au_denoise,
                     values=["off", "light", "medium", "strong"],
                     state="readonly", width=10).pack(side="left", padx=6)
        ttk.Label(f5, text="(afftdn)", font=("Segoe UI", 8)).pack(side="left")

        # Эквалайзер 9 полос
        eq_frame = ttk.LabelFrame(tab, text="Эквалайзер (dB)", padding=6)
        eq_frame.grid(row=6, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 2))
        self.au_eq = []
        freqs = ["63", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"]
        for i, label in enumerate(freqs):
            col = i
            var = tk.IntVar(value=0)
            self.au_eq.append(var)
            ttk.Label(eq_frame, text=label, font=("Segoe UI", 8)).grid(
                row=0, column=col, padx=1)
            val_label = ttk.Label(eq_frame, text="0", font=("Segoe UI", 8), width=3)
            val_label.grid(row=2, column=col, padx=1)
            scale = ttk.Scale(
                eq_frame, from_=-20, to=20, variable=var,
                orient="vertical", length=80,
                command=lambda v, vl=val_label: vl.configure(
                    text=f"{int(float(v)):+d}")
            )
            scale.grid(row=1, column=col, padx=1, pady=(2, 0))
        eq_frame.columnconfigure(tuple(range(9)), weight=1)

        # Компрессор
        f6 = ttk.Frame(tab)
        f6.grid(row=7, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        self.au_compressor = tk.BooleanVar(value=False)
        ttk.Checkbutton(f6, text="Компрессор (сглаживание пиков, выравнивание громкости)",
                        variable=self.au_compressor).pack(side="left")

        f_ebu = ttk.LabelFrame(tab, text="Громкость по стандарту (точная, 2 прохода)",
                               padding=6)
        f_ebu.grid(row=8, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Label(f_ebu, text="цель, LUFS:").pack(side="left")
        self.au_lufs = tk.StringVar(value="-16")
        ttk.Combobox(f_ebu, textvariable=self.au_lufs,
                     values=["-16", "-14", "-12", "-20", "-23"], width=5).pack(
            side="left", padx=6)
        ttk.Label(f_ebu, text="(-16 видео/подкаст, -14 ютуб, -23 ТВ)").pack(side="left")
        ttk.Button(f_ebu, text="Выровнять громкость",
                   command=self._run_loudnorm).pack(side="right")

        ttk.Label(tab, text="Обработка применяется к аудиодорожке. Видео не перекодируется.",
                  font=("Segoe UI", 8)).grid(row=9, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 8))

        bf = ttk.Frame(tab)
        bf.grid(row=10, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Применить", command=self._run_audio).pack(side="left")
        ttk.Button(bf, text="Извлечь аудио (MP3)", command=self._run_extract_audio_tab).pack(side="left", padx=8)
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_loudnorm(self):
        path = self.au_file.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning("Файл", "Выберите видео или аудио"); return
        try:
            target = float(self.au_lufs.get())
        except ValueError:
            target = -16.0
        base, ext = os.path.splitext(path)
        if ext.lower() not in (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v",
                               ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"):
            ext = ".mp4"
        dst = base + "_norm" + ext

        def target_fn():
            try:
                from videotools.audio import audio_normalize_auto
                audio_normalize_auto(path, dst, target_i=target,
                                     on_log=lambda m: None,
                                     progress=self._progress,
                                     cancel_check=self._check_cancel)
                self.root.after(0, lambda: self._done(os.path.getsize(path),
                                                      os.path.getsize(dst), dst))
            except Exception as e:
                self.root.after(0, lambda: self._error("loudnorm: %s" % str(e)[:300]))
        self._run_in_thread(target_fn)

    def _run_audio(self):
        path = self.au_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        fi = float(self.au_fadein.get() or 0)
        fo = float(self.au_fadeout.get() or 0)

        def target():
            try:
                out, c = process_audio(
                    path,
                    volume=self.au_volume.get() if self.au_volume.get() != 1.0 else None,
                    fade_in=fi if fi > 0 else None,
                    fade_out=fo if fo > 0 else None,
                    normalize=self.au_normalize.get(),
                    denoise=self.au_denoise.get(),
                    speed=self.au_speed.get() if self.au_speed.get() != 1.0 else None,
                    mute=self.au_mute.get(),
                    eq=[v.get() for v in self.au_eq],
                    compressor=self.au_compressor.get(),
                    progress_callback=self._progress, cancel_check=self._check_cancel,
                )
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_extract_audio_tab(self):
        path = self.au_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        def target():
            try:
                out, c = extract_audio(path)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 10: Стабилизация
    # ==================================================================

    def _tab_stabilize(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Стаб.")
        tab.columnconfigure(0, weight=1)

        self.st_file = self._drop_entry(tab, 0, label="Видео:")

        f = ttk.Frame(tab)
        f.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Label(f, text="Сглаживание:").pack(side="left")
        self.st_smooth = tk.IntVar(value=10)
        ttk.Scale(f, from_=1, to=30, variable=self.st_smooth, orient="horizontal", length=200,
                  command=lambda v: self.st_sval.configure(text=str(int(float(v))))).pack(side="left", padx=6)
        self.st_sval = ttk.Label(f, text="10", width=3)
        self.st_sval.pack(side="left")
        ttk.Label(f, text="1=минимально  10=стандарт  30=максимально (больше кропа)",
                  font=("Segoe UI", 8)).pack(side="left", padx=6)

        ttk.Label(tab,
                  text="2-pass стабилизация (vidstab). Убирает дрожание камеры.\n"
                  "Работает только на CPU. Длинное видео — долго.\n"
                  "Чем сильнее сглаживание, тем больше кадр обрезается по краям.",
                  font=("Segoe UI", 8), foreground="#cc6600").grid(
            row=2, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 10))

        bf = ttk.Frame(tab)
        bf.grid(row=3, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Стабилизировать", command=self._run_stabilize).pack(side="left")
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_stabilize(self):
        path = self.st_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)

        def target():
            try:
                out, c = stabilize(path, smoothing=self.st_smooth.get(),
                                   progress_callback=self._progress,
                                   cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 11: Геометрия (поворот, реверс, масштаб)
    # ==================================================================

    def _tab_geometry(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Геом.")
        tab.columnconfigure(0, weight=1)

        self.geo_file = self._drop_entry(tab, 0, label="Видео:")

        # --- Поворот ---
        rot = ttk.LabelFrame(tab, text="Поворот", padding=6)
        rot.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 2))
        self.geo_rot = tk.IntVar(value=0)
        for v, t in [(0, "0°"), (90, "90° ↻"), (180, "180°"), (270, "90° ↺")]:
            ttk.Radiobutton(rot, text=t, variable=self.geo_rot, value=v).pack(side="left", padx=4)

        # --- Отражение ---
        fl = ttk.LabelFrame(tab, text="Отражение", padding=6)
        fl.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        self.geo_flip = tk.StringVar(value="none")
        for v, t in [("none", "Нет"), ("horizontal", "↔ Горизонтально"), ("vertical", "↕ Вертикально"), ("both", "↔↕ Оба")]:
            ttk.Radiobutton(fl, text=t, variable=self.geo_flip, value=v).pack(side="left", padx=4)

        # --- Реверс ---
        rv = ttk.LabelFrame(tab, text="Реверс", padding=6)
        rv.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        self.geo_reverse = tk.BooleanVar(value=False)
        ttk.Checkbutton(rv, text="Видео задом наперёд",
                        variable=self.geo_reverse).pack(side="left")
        ttk.Label(rv, text="(требует полного перекодирования, только CPU)",
                  font=("Segoe UI", 8), foreground="#cc6600").pack(side="left", padx=6)

        # --- Масштаб ---
        sc = ttk.LabelFrame(tab, text="Масштаб (разрешение)", padding=6)
        sc.grid(row=4, column=0, columnspan=3, sticky="ew", padx=12, pady=2)
        self.geo_scale_mode = tk.StringVar(value="none")
        ttk.Radiobutton(sc, text="Без изменений", variable=self.geo_scale_mode,
                        value="none", command=self._geo_scale_toggle).pack(side="left")
        ttk.Radiobutton(sc, text="Масштаб %", variable=self.geo_scale_mode,
                        value="percent", command=self._geo_scale_toggle).pack(side="left", padx=4)
        self.geo_scale_pct = tk.StringVar(value="50")
        self.geo_pct_entry = ttk.Entry(sc, textvariable=self.geo_scale_pct, width=6)
        self.geo_pct_entry.pack(side="left", padx=4)
        ttk.Label(sc, text="%", font=("Segoe UI", 8)).pack(side="left")
        ttk.Radiobutton(sc, text="Ширина:", variable=self.geo_scale_mode,
                        value="width", command=self._geo_scale_toggle).pack(side="left", padx=(12, 0))
        self.geo_width = tk.StringVar(value="1280")
        self.geo_w_entry = ttk.Entry(sc, textvariable=self.geo_width, width=6)
        self.geo_w_entry.pack(side="left", padx=4)
        ttk.Radiobutton(sc, text="Высота:", variable=self.geo_scale_mode,
                        value="height", command=self._geo_scale_toggle).pack(side="left", padx=(12, 0))
        self.geo_height = tk.StringVar(value="720")
        self.geo_h_entry = ttk.Entry(sc, textvariable=self.geo_height, width=6)
        self.geo_h_entry.pack(side="left", padx=4)
        self._geo_scale_toggle()

        ttk.Label(tab, text="Если выбрано несколько операций, они применяются последовательно: реверс → поворот → отражение → масштаб.\n"
                  "Все операции (кроме реверса) используют GPU где возможно.",
                  font=("Segoe UI", 8), foreground="#888").grid(
            row=5, column=0, columnspan=3, sticky="w", padx=12, pady=(6, 10))

        bf = ttk.Frame(tab)
        bf.grid(row=6, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Применить", command=self._run_geometry).pack(side="left")
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _geo_scale_toggle(self):
        mode = self.geo_scale_mode.get()
        if mode == "percent":
            self.geo_pct_entry.configure(state="normal")
            self.geo_w_entry.configure(state="disabled")
            self.geo_h_entry.configure(state="disabled")
        elif mode == "width":
            self.geo_w_entry.configure(state="normal")
            self.geo_pct_entry.configure(state="disabled")
            self.geo_h_entry.configure(state="disabled")
        elif mode == "height":
            self.geo_h_entry.configure(state="normal")
            self.geo_pct_entry.configure(state="disabled")
            self.geo_w_entry.configure(state="disabled")
        else:
            for e in (self.geo_pct_entry, self.geo_w_entry, self.geo_h_entry):
                e.configure(state="disabled")

    def _run_geometry(self):
        path = self.geo_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)
        angle = self.geo_rot.get()
        flip_dir = self.geo_flip.get()
        do_reverse = self.geo_reverse.get()
        scale_mode = self.geo_scale_mode.get()

        # Собираем последовательность операций
        def target():
            current_path = path
            current_name = path
            try:
                # 1. Реверс (первым, т.к. он самый тяжёлый)
                if do_reverse:
                    out, c = reverse(current_path, progress_callback=self._progress,
                                     cancel_check=self._check_cancel)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    current_path = out

                # 2. Поворот
                if angle != 0:
                    base, ext = os.path.splitext(current_path)
                    out_path = f"{base}_rot{ext or '.mp4'}"
                    out, c = rotate(current_path, output_path=out_path, angle=angle,
                                    progress_callback=self._progress,
                                    cancel_check=self._check_cancel)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    current_path = out

                # 3. Отражение
                if flip_dir != "none":
                    base, ext = os.path.splitext(current_path)
                    out_path = f"{base}_flip{ext or '.mp4'}"
                    out, c = flip(current_path, output_path=out_path, direction=flip_dir,
                                  progress_callback=self._progress,
                                  cancel_check=self._check_cancel)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    current_path = out

                # 4. Масштаб
                if scale_mode != "none":
                    base, ext = os.path.splitext(current_path)
                    out_path = f"{base}_scaled{ext or '.mp4'}"
                    kw = {}
                    if scale_mode == "percent":
                        kw["scale"] = float(self.geo_scale_pct.get()) / 100
                    elif scale_mode == "width":
                        kw["width"] = int(self.geo_width.get())
                    elif scale_mode == "height":
                        kw["height"] = int(self.geo_height.get())
                    out, c = resize(current_path, output_path=out_path,
                                    progress_callback=self._progress,
                                    cancel_check=self._check_cancel, **kw)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    current_path = out

                self._done(before, os.path.getsize(current_path), current_path)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 12: Очередь задач
    # ==================================================================

    def _tab_queue(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Очередь")
        tab.columnconfigure(0, weight=1)

        # Список задач
        ttk.Label(tab, text="Задачи (перетащите файлы для быстрого добавления):").grid(
            row=0, column=0, sticky="w", padx=12, pady=(8, 2))

        self.q_list = tk.Text(tab, height=10, width=70, font=("Consolas", 9))
        self.q_list.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=12, pady=2)
        tab.rowconfigure(1, weight=1)

        # Хранилище задач: [(label, file, op, kwargs), ...]
        self.q_tasks = []

        # Кнопки управления списком
        f1 = ttk.Frame(tab)
        f1.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Button(f1, text="+ Сжатие", command=lambda: self._q_add("compress")).pack(side="left", padx=1)
        ttk.Button(f1, text="+ Обрезка", command=lambda: self._q_add("trim")).pack(side="left", padx=1)
        ttk.Button(f1, text="+ Фильтры", command=lambda: self._q_add("filters")).pack(side="left", padx=1)
        ttk.Button(f1, text="+ FPS", command=lambda: self._q_add("convert")).pack(side="left", padx=1)
        ttk.Button(f1, text="+ Аудио", command=lambda: self._q_add("audio")).pack(side="left", padx=1)
        ttk.Button(f1, text="+ Реверс", command=lambda: self._q_add("reverse")).pack(side="left", padx=1)
        ttk.Button(f1, text="Удалить", command=self._q_remove).pack(side="left", padx=(12, 0))
        ttk.Button(f1, text="Очистить всё", command=self._q_clear).pack(side="left", padx=4)

        # Drag-drop на весь список
        self.q_list.drop_target_register(DND_FILES)
        self.q_list.dnd_bind("<<Drop>>", self._q_drop)

        # Кнопки выполнения
        f2 = ttk.Frame(tab)
        f2.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=6)
        ttk.Button(f2, text="Выполнить все задачи", command=self._q_run_all).pack(side="left")
        ttk.Button(f2, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _q_drop(self, event):
        """Drag&drop файлов в очередь — добавляет как задачи сжатия."""
        data = event.data.strip()
        paths = []
        for p in data.split():
            p = p.strip()
            if p.startswith("{") and p.endswith("}"):
                p = p[1:-1]
            if os.path.isfile(p):
                paths.append(p)
        for p in paths:
            self.q_tasks.append((f"Сжатие {os.path.basename(p)}", p, "compress", {"preset": "balanced"}))
        self._q_refresh()

    def _q_add(self, op):
        path = filedialog.askopenfilename(
            title=f"Выберите файл для: {op}",
            filetypes=[("Видео", "*.mp4 *.mov *.avi *.mkv *.webm *.m4v"), ("Все", "*.*")],
        )
        if not path:
            return

        name = os.path.basename(path)

        if op == "compress":
            self.q_tasks.append((f"Сжатие {name}", path, "compress", {"preset": "balanced"}))
        elif op == "trim":
            self.q_tasks.append((f"Обрезка {name}", path, "trim", {"start": 0, "end": None}))
        elif op == "filters":
            self.q_tasks.append((f"Фильтры {name}", path, "filters",
                                 {"denoise": "light", "sharpen": "off"}))
        elif op == "convert":
            self.q_tasks.append((f"FPS {name}", path, "convert", {"target_fps": 60}))
        elif op == "audio":
            self.q_tasks.append((f"Аудио {name}", path, "audio",
                                 {"volume": 1.5, "normalize": True}))
        elif op == "reverse":
            self.q_tasks.append((f"Реверс {name}", path, "reverse", {}))
        self._q_refresh()

    def _q_remove(self):
        sel = self.q_list.tag_ranges("sel")
        if sel:
            line = int(self.q_list.index(sel[0]).split(".")[0])
            if 1 <= line <= len(self.q_tasks):
                del self.q_tasks[line - 1]
                self._q_refresh()

    def _q_clear(self):
        self.q_tasks.clear()
        self._q_refresh()

    def _q_refresh(self):
        self.q_list.configure(state="normal")
        self.q_list.delete("1.0", "end")
        for i, (label, file, op, kw) in enumerate(self.q_tasks, 1):
            kw_str = ", ".join(f"{k}={v}" for k, v in kw.items() if v is not None)
            self.q_list.insert("end", f"{i}. {label}  [{kw_str}]\n")
        self.q_list.configure(state="disabled")

    def _q_run_all(self):
        if not self.q_tasks:
            messagebox.showwarning("Очередь", "Добавьте задачи"); return
        total = len(self.q_tasks)
        self.q_list.configure(state="normal")
        self.q_list.delete("1.0", "end")
        self.q_list.insert("end", f"Запуск {total} задач...\n\n")
        self.q_list.configure(state="disabled")

        def target():
            done = 0
            for i, (label, file, op, kw) in enumerate(self.q_tasks):
                if self.cancel_flag: break
                self.root.after(0, lambda l=label:
                    (self.q_list.configure(state="normal"),
                     self.q_list.insert("end", f"[{i+1}/{total}] {l}...\n"),
                     self.q_list.see("end"),
                     self.q_list.configure(state="disabled")))

                try:
                    if op == "compress":
                        out, c = compress(file, progress_callback=self._progress,
                                          cancel_check=self._check_cancel, **kw)
                    elif op == "trim":
                        out, c = trim(file, progress_callback=self._progress,
                                      cancel_check=self._check_cancel, **kw)
                    elif op == "filters":
                        out, c = apply_filters(file, progress_callback=self._progress,
                                               cancel_check=self._check_cancel, **kw)
                    elif op == "convert":
                        out, c = change_fps(file, progress_callback=self._progress,
                                            cancel_check=self._check_cancel, **kw)
                    elif op == "audio":
                        out, c = process_audio(file, progress_callback=self._progress,
                                               cancel_check=self._check_cancel, **kw)
                    elif op == "reverse":
                        out, c = reverse(file, progress_callback=self._progress,
                                         cancel_check=self._check_cancel)
                    else:
                        continue

                    if c: break
                    done += 1
                    after = os.path.getsize(out)
                    self.root.after(0, lambda a=after, o=out:
                        (self.q_list.configure(state="normal"),
                         self.q_list.insert("end", f"  ✓ {format_size(a)} → {os.path.basename(o)}\n"),
                         self.q_list.see("end"),
                         self.q_list.configure(state="disabled")))
                except Exception as e:
                    self.root.after(0, lambda e=e:
                        (self.q_list.configure(state="normal"),
                         self.q_list.insert("end", f"  ✗ ОШИБКА: {e}\n"),
                         self.q_list.see("end"),
                         self.q_list.configure(state="disabled")))

            if self.cancel_flag:
                self.root.after(0, lambda: self.status_var.set("Очередь: отменено"))
            else:
                self.root.after(0, lambda: self.progress.configure(value=100))
                self.root.after(0, lambda: self.status_var.set(f"Очередь готова: {done}/{total}"))
                self.root.after(0, lambda:
                    (self.q_list.configure(state="normal"),
                     self.q_list.insert("end", f"\n=== Готово: {done}/{total} ===\n"),
                     self.q_list.see("end"),
                     self.q_list.configure(state="disabled")))

        self._run_in_thread(target)

    # ==================================================================
    # Tab 13: Субтитры
    # ==================================================================

    def _tab_subtitles(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Титры")
        tab.columnconfigure(0, weight=1)

        self.sb_file = self._drop_entry(tab, 0, label="Видео:")

        f = ttk.Frame(tab)
        f.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Label(f, text="Субтитры (.srt):").pack(side="left")
        self.sb_srt = tk.StringVar()
        ttk.Entry(f, textvariable=self.sb_srt).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(f, text="Обзор",
                   command=lambda: self._pick_file(self.sb_srt, [("SRT", "*.srt"), ("Все", "*.*")])).pack(side="left")

        f2 = ttk.Frame(tab)
        f2.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(f2, text="Размер шрифта:").pack(side="left")
        self.sb_size = tk.IntVar(value=24)
        ttk.Scale(f2, from_=12, to=48, variable=self.sb_size, orient="horizontal", length=120,
                  command=lambda v: self.sb_sz.configure(text=str(int(float(v))))).pack(side="left", padx=6)
        self.sb_sz = ttk.Label(f2, text="24", width=3); self.sb_sz.pack(side="left")

        ttk.Label(f2, text="Цвет:").pack(side="left", padx=(16, 0))
        self.sb_color = tk.StringVar(value="white")
        ttk.Combobox(f2, textvariable=self.sb_color,
                     values=["white", "yellow", "green", "cyan", "red", "magenta"],
                     state="readonly", width=10).pack(side="left", padx=6)

        ttk.Label(tab, text="SRT субтитры будут вшиты в видео. Требует перекодирования.",
                  font=("Segoe UI", 8)).grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 8))

        bf = ttk.Frame(tab); bf.grid(row=4, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Вшить субтитры", command=self._run_subtitles).pack(side="left")
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_subtitles(self):
        path = self.sb_file.get().strip()
        srt = self.sb_srt.get().strip()
        if not os.path.isfile(path) or not os.path.isfile(srt):
            messagebox.showwarning("Файлы", "Выберите видео и SRT файл"); return
        before = os.path.getsize(path)

        def target():
            try:
                out, c = burn_subtitles(path, srt, font_size=self.sb_size.get(),
                                        font_color=self.sb_color.get(),
                                        progress_callback=self._progress,
                                        cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 14: GIF & Кадры
    # ==================================================================

    def _tab_gif(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="GIF")
        tab.columnconfigure(0, weight=1)

        # --- Видео → GIF ---
        g1 = ttk.LabelFrame(tab, text="Видео → GIF", padding=6)
        g1.grid(row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 2))
        self.gf_file = self._drop_entry(g1, 0, colspan=3, label="Видео:", padx=6, pady=2)
        f1 = ttk.Frame(g1); f1.grid(row=1, column=0, columnspan=3, sticky="w", padx=6, pady=2)
        ttk.Label(f1, text="Начало (сек):").pack(side="left")
        self.gf_start = tk.StringVar(value="0"); ttk.Entry(f1, textvariable=self.gf_start, width=6).pack(side="left", padx=6)
        ttk.Label(f1, text="Длит. (сек):").pack(side="left", padx=(12, 0))
        self.gf_dur = tk.StringVar(value="5"); ttk.Entry(f1, textvariable=self.gf_dur, width=6).pack(side="left", padx=6)
        ttk.Label(f1, text="FPS:").pack(side="left", padx=(12, 0))
        self.gf_fps = tk.StringVar(value="15")
        ttk.Combobox(f1, textvariable=self.gf_fps, values=["8","10","12","15","20","24","30"],
                     state="readonly", width=4).pack(side="left", padx=6)
        ttk.Label(f1, text="Ширина:").pack(side="left", padx=(12, 0))
        self.gf_w = tk.StringVar(value="480")
        ttk.Entry(f1, textvariable=self.gf_w, width=5).pack(side="left", padx=6)
        ttk.Button(f1, text="Создать GIF", command=self._run_video_to_gif).pack(side="right", padx=(12, 0))

        # --- Изображение → Видео/GIF ---
        g2 = ttk.LabelFrame(tab, text="Изображение → Видео", padding=6)
        g2.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 2))
        self.gf_img = tk.StringVar()
        f2 = ttk.Frame(g2); f2.grid(row=0, column=0, columnspan=3, sticky="ew", padx=6, pady=2)
        ttk.Label(f2, text="Изобр.:").pack(side="left")
        ttk.Entry(f2, textvariable=self.gf_img).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(f2, text="Обзор", command=lambda: self._pick_image(self.gf_img)).pack(side="left")
        f3 = ttk.Frame(g2); f3.grid(row=1, column=0, columnspan=3, sticky="w", padx=6, pady=2)
        ttk.Label(f3, text="Длит. (сек):").pack(side="left")
        self.gf_imgdur = tk.StringVar(value="5"); ttk.Entry(f3, textvariable=self.gf_imgdur, width=6).pack(side="left", padx=6)
        ttk.Button(f3, text="Создать видео", command=self._run_image_to_video).pack(side="right", padx=(20, 0))

        # --- Скриншоты ---
        g3 = ttk.LabelFrame(tab, text="Скриншоты (раскадровка)", padding=6)
        g3.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 2))
        f4 = ttk.Frame(g3); f4.grid(row=0, column=0, columnspan=3, sticky="w", padx=6, pady=2)
        ttk.Label(f4, text="Каждые (сек):").pack(side="left")
        self.gf_iv = tk.StringVar(value="5"); ttk.Entry(f4, textvariable=self.gf_iv, width=6).pack(side="left", padx=6)
        ttk.Label(f4, text="Ширина (0=исход):").pack(side="left", padx=(12, 0))
        self.gf_iw = tk.StringVar(value="0"); ttk.Entry(f4, textvariable=self.gf_iw, width=6).pack(side="left", padx=6)
        ttk.Button(f4, text="Извлечь кадры", command=self._run_extract_frames_tab).pack(side="right", padx=(20, 0))

        ttk.Label(tab, text="GIF и скриншоты используют видео из поля «Видео → GIF».",
                  font=("Segoe UI", 8)).grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 8))

    def _run_video_to_gif(self):
        path = self.gf_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видео"); return
        before = os.path.getsize(path)
        s = float(self.gf_start.get() or 0)
        d = float(self.gf_dur.get() or 5)
        fps = int(self.gf_fps.get())
        w = int(self.gf_w.get())

        def target():
            try:
                out, c = video_to_gif(path, start_sec=s if s > 0 else None,
                                      duration_sec=d, fps=fps, width=w,
                                      progress_callback=self._progress,
                                      cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_image_to_video(self):
        path = self.gf_img.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите изображение"); return
        before = os.path.getsize(path)
        dur = float(self.gf_imgdur.get() or 5)

        def target():
            try:
                out, c = image_to_video(path, duration_sec=dur, progress_callback=self._progress,
                                        cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_extract_frames_tab(self):
        path = self.gf_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видео"); return
        interval = float(self.gf_iv.get() or 5)
        w = int(self.gf_iw.get() or 0)

        def target():
            try:
                out_dir, files, c = extract_frames(path, interval=interval,
                                                    width=w if w > 0 else None,
                                                    progress_callback=self._progress,
                                                    cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self.root.after(0, lambda: self.progress.configure(value=100))
                self.root.after(0, lambda: self.status_var.set(f"Извлечено {len(files)} кадров"))
                self.root.after(0, lambda: self.result_var.set(f"Папка: {out_dir}"))
                import subprocess; subprocess.Popen(["explorer", os.path.abspath(out_dir)])
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 15: Хромакей
    # ==================================================================

    def _tab_chroma(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Хрома")
        tab.columnconfigure(0, weight=1)

        self.ch_file = self._drop_entry(tab, 0, label="Видео:")

        f1 = ttk.Frame(tab)
        f1.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(f1, text="Цвет фона:").pack(side="left")
        self.ch_color = tk.StringVar(value="0x00FF00")
        ttk.Combobox(f1, textvariable=self.ch_color,
                     values=["0x00FF00", "0x0000FF", "0xFF0000", "0x00FFFF", "0xFF00FF"],
                     state="readonly", width=12).pack(side="left", padx=6)
        ttk.Label(f1, text="Порог:").pack(side="left", padx=(16, 0))
        self.ch_sim = tk.DoubleVar(value=0.3)
        ttk.Scale(f1, from_=0.01, to=1.0, variable=self.ch_sim, orient="horizontal", length=100,
                  command=lambda v: self.ch_simval.configure(text=f"{float(v):.2f}")).pack(side="left", padx=6)
        self.ch_simval = ttk.Label(f1, text="0.30", width=5); self.ch_simval.pack(side="left")
        ttk.Label(f1, text="Сглаж.:").pack(side="left", padx=(16, 0))
        self.ch_blend = tk.DoubleVar(value=0.1)
        ttk.Scale(f1, from_=0.0, to=0.5, variable=self.ch_blend, orient="horizontal", length=100,
                  command=lambda v: self.ch_bval.configure(text=f"{float(v):.2f}")).pack(side="left", padx=6)
        self.ch_bval = ttk.Label(f1, text="0.10", width=5); self.ch_bval.pack(side="left")

        # Замена фона
        bg_frame = ttk.LabelFrame(tab, text="Замена фона на изображение/видео (опционально)", padding=6)
        bg_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=6)
        ttk.Label(bg_frame, text="Фон:").grid(row=0, column=0, sticky="w")
        self.ch_bg = tk.StringVar()
        ttk.Entry(bg_frame, textvariable=self.ch_bg).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(bg_frame, text="Обзор",
                   command=lambda: self._pick_image(self.ch_bg)).grid(row=0, column=2)
        bg_frame.columnconfigure(1, weight=1)

        ttk.Label(tab, text="Удаление/замена цветного фона (зелёный экран). Требует перекодирования.",
                  font=("Segoe UI", 8)).grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 8))

        bf = ttk.Frame(tab); bf.grid(row=4, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Убрать фон", command=self._run_chroma).pack(side="left")
        ttk.Button(bf, text="Заменить фон", command=self._run_chroma_replace).pack(side="left", padx=8)
        ttk.Button(bf, text="Отмена", command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_chroma(self):
        path = self.ch_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видео"); return
        before = os.path.getsize(path)

        def target():
            try:
                out, c = chromakey(path, color=self.ch_color.get(),
                                   similarity=self.ch_sim.get(), blend=self.ch_blend.get(),
                                   progress_callback=self._progress,
                                   cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    def _run_chroma_replace(self):
        path = self.ch_file.get().strip()
        bg = self.ch_bg.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видео"); return
        if not os.path.isfile(bg): messagebox.showwarning("Фон", "Выберите файл фона"); return
        before = os.path.getsize(path)

        def target():
            try:
                out, c = chromakey_replace(path, bg, color=self.ch_color.get(),
                                           similarity=self.ch_sim.get(), blend=self.ch_blend.get(),
                                           progress_callback=self._progress,
                                           cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 16: Конструктор (конвейер обработки)
    # ==================================================================

    def _tab_enhance(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Констр.")
        tab.columnconfigure(0, weight=1)

        self.en_file = self._drop_entry(tab, 0, label="Видео:")

        # Шаги конвейера
        steps_frame = ttk.Frame(tab)
        steps_frame.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=8, pady=4)
        tab.rowconfigure(1, weight=1)

        canvas = tk.Canvas(steps_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(steps_frame, orient="vertical", command=canvas.yview)
        self.en_scroll = ttk.Frame(canvas)
        self.en_scroll.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.en_scroll, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Переменные для шагов
        self.en_artifacts = tk.BooleanVar(value=False)
        self.en_artifacts_val = tk.StringVar(value="medium")
        self.en_restore_motion = tk.BooleanVar(value=False)  # tmedian — по умолчанию ВЫКЛ
        self.en_restore_radius = tk.IntVar(value=2)  # 1=простой, 2-3=адаптивный

        self.en_fps = tk.BooleanVar(value=True)
        self.en_fps_val = tk.IntVar(value=60)
        self.en_fps_quality = tk.BooleanVar(value=False)  # Качественная интерполяция

        self.en_dn = tk.BooleanVar(value=True)
        self.en_dn_val = tk.StringVar(value="medium")
        self.en_dn_gpu = tk.BooleanVar(value=True)  # GPU (vpp_qsv) vs CPU (hqdn3d/nlmeans)

        self.en_sh = tk.BooleanVar(value=False)
        self.en_sh_val = tk.StringVar(value="medium")
        self.en_sh_gpu = tk.BooleanVar(value=True)  # GPU (vpp_qsv detail) vs CPU (unsharp)

        self.en_up = tk.BooleanVar(value=False)
        self.en_up_val = tk.DoubleVar(value=2.0)
        self.en_up_gpu = tk.BooleanVar(value=True)  # GPU (scale_qsv) vs CPU (lanczos)
        self.en_up_neural = tk.BooleanVar(value=False)  # Real-ESRGAN через ops
        self.en_up_model = tk.StringVar(value="realesr-animevideov3")
        self.en_up_keep = tk.IntVar(value=45)

        self.en_lc = tk.BooleanVar(value=False)  # чистка линий (flat-арт, без роста)

        self.en_color = tk.BooleanVar(value=False)
        self.en_bright = tk.DoubleVar(value=0.0)
        self.en_contrast = tk.DoubleVar(value=1.0)
        self.en_sat = tk.DoubleVar(value=1.0)

        self.en_cmp = tk.BooleanVar(value=True)
        self.en_cmp_val = tk.StringVar(value="balanced")

        self.en_check = tk.BooleanVar(value=False)
        self.en_check_val = tk.IntVar(value=38)

        self._en_build_step(0, "0. Артефакты", "Убрать дефекты сжатия (deblock)", self.en_artifacts, self._en_art_ui,
                            "Убирает «квадраты» из исходного видео ПЕРЕД обработкой.\n"
                            "deblock — быстрый H.264-деблокинг.")
        self._en_build_step(1, "1. FPS", "Плавность", self.en_fps, self._en_fps_ui,
                            "Обычный режим — minterpolate (CPU). Нейро-режим — RIFE\n"
                            "+ «живое движение» + сжатие пауз (нужен движок вкладки Нейро).")
        self._en_build_step(2, "2. Denoise", "Убрать шум (временной)", self.en_dn, self._en_dn_ui,
                            "Убирает зернистость, сохраняя детали. atadenoise — смотрит на\n"
                            "соседние кадры, отличает шум от текстуры. GPU — vpp_qsv (мгновенно).")
        self._en_build_step(3, "3. Sharpen", "Добавить чёткость", self.en_sh, self._en_sh_ui,
                            "GPU — vpp_qsv detail. CPU — unsharp.")
        self._en_build_step(4, "4. Апскейл", "Увеличить разрешение", self.en_up, self._en_up_ui,
                            "GPU — scale_qsv (мгновенно). CPU — lanczos+nlmeans.")
        self._en_build_step(5, "5. Чистка линий", "Ровные линии без роста (флэт-арт)", self.en_lc, self._en_lc_ui,
                            "bilateral+deband+cas: чистые заливки и плотный контур\n"
                            "без изменения разрешения. Идеально для флэт-аниме.")
        self._en_build_step(6, "6. Цвет", "Цветокоррекция", self.en_color, self._en_color_ui,
                            "Яркость, контраст, насыщенность. GPU — procamp, CPU — eq.")
        self._en_build_step(7, "7. Сжатие", "Сжать видео (всегда GPU)", self.en_cmp, self._en_cmp_ui,
                            "HEVC QSV или авто-определение GPU.")
        self._en_build_step(8, "8. Проверка", "Авто-контроль качества (CPU)", self.en_check, self._en_check_ui,
                            "После сжатия: PSNR < порога → авто-sharpen.")

        bf = ttk.Frame(tab)
        bf.grid(row=2, column=0, columnspan=3, pady=8, padx=12, sticky="w")
        ttk.Button(bf, text="Запустить конвейер", command=self._run_pipeline).pack(side="left")
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _en_lc_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_lc.get():
            ttk.Label(parent, text="цепочка: bilateral -> deband -> cas -> микро-унsharp "
                                   "(разрешение не меняется)",
                      font=("Segoe UI", 8), foreground="#888").pack(side="left")

    def _en_build_step(self, row, title, desc, var, ui_fn, hint):
        frame = ttk.LabelFrame(self.en_scroll, text=title, padding=6)
        frame.grid(row=row, column=0, sticky="ew", padx=4, pady=2)
        frame.columnconfigure(0, weight=1)

        if not hasattr(self, "_en_inner_frames"):
            self._en_inner_frames = {}

        hdr = ttk.Frame(frame)
        hdr.grid(row=0, column=0, sticky="ew")
        ttk.Label(hdr, text=desc, font=("Segoe UI", 9, "bold")).pack(side="left")

        inner = ttk.Frame(frame)
        inner.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        self._en_inner_frames[row] = inner

        def _toggle():
            ui_fn(inner)

        ttk.Radiobutton(hdr, text="Вкл", variable=var, value=True,
                        command=_toggle).pack(side="right", padx=2)
        ttk.Radiobutton(hdr, text="Нет", variable=var, value=False,
                        command=_toggle).pack(side="right", padx=2)

        ui_fn(inner)

        if hint:
            ttk.Label(frame, text=hint, font=("Segoe UI", 8), foreground="#888").grid(
                row=2, column=0, sticky="w", pady=(2, 0))

    def _en_art_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_artifacts.get():
            ttk.Label(parent, text="Сила:").pack(side="left")
            ttk.Combobox(parent, textvariable=self.en_artifacts_val,
                         values=["light", "medium", "strong"], state="readonly", width=10).pack(side="left", padx=6)
            ttk.Label(parent, text="(deblock)", font=("Segoe UI", 8), foreground="#888").pack(side="left", padx=6)
            # Восстановление размытия
            ttk.Separator(parent, orient="vertical").pack(side="left", padx=(16, 8), fill="y")
            ttk.Checkbutton(parent, text="Восст. размытие (tmedian)",
                            variable=self.en_restore_motion).pack(side="left")
            ttk.Label(parent, text="Радиус:").pack(side="left", padx=(8, 2))
            ttk.Combobox(parent, textvariable=self.en_restore_radius,
                         values=[1, 2, 3], state="readonly", width=3).pack(side="left")
            ttk.Label(parent,
                      text="r=1 просто | r=2 адаптивно | r=3 сильно. r≥2: авто-маска по движению",
                      font=("Segoe UI", 7), foreground="#1a7a1a").pack(side="left", padx=4)

    # UI-функции для каждого шага
    def _en_fps_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_fps.get():
            ttk.Label(parent, text="Целевой FPS:").pack(side="left")
            ttk.Combobox(parent, textvariable=self.en_fps_val,
                         values=[24, 30, 60, 120], state="readonly", width=5).pack(side="left", padx=6)
            ttk.Checkbutton(parent, text="Нейро (RIFE + живое движение)",
                            variable=self.en_fps_quality).pack(side="left", padx=12)

    def _en_dn_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_dn.get():
            ttk.Label(parent, text="Уровень:").pack(side="left")
            ttk.Combobox(parent, textvariable=self.en_dn_val,
                         values=["light", "medium", "strong"], state="readonly", width=10).pack(side="left", padx=6)
            gpu_btn = ttk.Checkbutton(parent, text="GPU (vpp_qsv)", variable=self.en_dn_gpu)
            gpu_btn.pack(side="left", padx=12)
            gpu_btn.state(["!disabled"] if detect_gpu_encoder() and "qsv" in detect_gpu_encoder() else ["disabled"])

    def _en_sh_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_sh.get():
            ttk.Label(parent, text="Уровень:").pack(side="left")
            ttk.Combobox(parent, textvariable=self.en_sh_val,
                         values=["light", "medium", "strong"], state="readonly", width=10).pack(side="left", padx=6)
            ttk.Checkbutton(parent, text="GPU (vpp_qsv)", variable=self.en_sh_gpu).pack(side="left", padx=12)

    def _en_up_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_up.get():
            ttk.Label(parent, text="Масштаб:").pack(side="left")
            ttk.Scale(parent, from_=1.0, to=4.0, variable=self.en_up_val, orient="horizontal", length=100).pack(side="left", padx=6)
            lbl = ttk.Label(parent, text=f"{self.en_up_val.get():.1f}x")
            lbl.pack(side="left")
            self.en_up_val.trace_add("write", lambda *a: lbl.configure(text=f"{self.en_up_val.get():.1f}x"))
            ttk.Checkbutton(parent, text="GPU (scale_qsv)", variable=self.en_up_gpu).pack(side="left", padx=12)
            ttk.Checkbutton(parent, text="нейро ESRGAN", variable=self.en_up_neural,
                            command=lambda: self._en_up_ui(
                                self._en_inner_frames.get(4, parent))).pack(side="left", padx=4)
            if self.en_up_neural.get():
                try:
                    models = ai_tools.esrgan_available_models() or \
                        ["realesr-animevideov3", "realesrgan-x4plus"]
                except Exception:
                    models = ["realesr-animevideov3", "realesrgan-x4plus"]
                ttk.Combobox(parent, textvariable=self.en_up_model,
                             values=models, state="readonly", width=22).pack(side="left", padx=6)
                ttk.Label(parent, text="оригинал %:").pack(side="left")
                tk.Spinbox(parent, from_=0, to=90, textvariable=self.en_up_keep, width=3).pack(side="left", padx=2)

    def _en_color_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_color.get():
            for label, var, rng in [("Ярк:", self.en_bright, (-0.5, 0.5)),
                                     ("Конт:", self.en_contrast, (0.5, 2.0)),
                                     ("Нас:", self.en_sat, (0.0, 3.0))]:
                ttk.Label(parent, text=label).pack(side="left", padx=(4, 0))
                ttk.Scale(parent, from_=rng[0], to=rng[1], variable=var, orient="horizontal", length=80).pack(side="left", padx=2)

    def _en_cmp_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_cmp.get():
            ttk.Label(parent, text="Качество:").pack(side="left")
            ttk.Combobox(parent, textvariable=self.en_cmp_val,
                         values=list(PRESET_LABELS.keys()), state="readonly", width=14).pack(side="left", padx=6)

    def _en_check_ui(self, parent):
        for w in parent.winfo_children(): w.destroy()
        if self.en_check.get():
            ttk.Label(parent, text="Мин. PSNR:").pack(side="left")
            ttk.Scale(parent, from_=30, to=45, variable=self.en_check_val, orient="horizontal", length=100).pack(side="left", padx=6)
            lbl = ttk.Label(parent, text="38 dB")
            lbl.pack(side="left")
            self.en_check_val.trace_add("write", lambda *a: lbl.configure(text=f"{self.en_check_val.get()} dB"))

    def _run_pipeline(self):
        path = self.en_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)

        steps = [
            {"id": "restore_motion", "enabled": self.en_restore_motion.get(), "params": {"radius": self.en_restore_radius.get()}},
            {"id": "artifacts", "enabled": self.en_artifacts.get(),
             "params": {"strength": self.en_artifacts_val.get()}},
            {"id": "fps", "enabled": self.en_fps.get(),
             "params": {"target_fps": self.en_fps_val.get()}, "ai": self.en_fps_quality.get()},
            {"id": "denoise", "enabled": self.en_dn.get() and not self.en_dn_gpu.get(),
             "params": {"level": self.en_dn_val.get()}},
            {"id": "sharpen", "enabled": self.en_sh.get() and not self.en_sh_gpu.get(),
             "params": {"level": self.en_sh_val.get()}},
            {"id": "upscale",
             "enabled": self.en_up.get() and (self.en_up_neural.get() or not self.en_up_gpu.get()),
             "params": {"scale": self.en_up_val.get(),
                        "model": self.en_up_model.get(),
                        "keep": self.en_up_keep.get()},
             "ai": self.en_up_neural.get()},
            {"id": "line_clean", "enabled": self.en_lc.get(), "params": {}},
            {"id": "color", "enabled": self.en_color.get(),
             "params": {"brightness": self.en_bright.get(), "contrast": self.en_contrast.get(),
                        "saturation": self.en_sat.get()}},
            {"id": "compress", "enabled": self.en_cmp.get(),
             "params": {"preset": self.en_cmp_val.get()}},
            {"id": "autocheck", "enabled": self.en_check.get(),
             "params": {"threshold": self.en_check_val.get()}},
        ]
        steps = [s for s in steps if s["enabled"]]
        if not steps:
            messagebox.showwarning("Конвейер", "Включите хотя бы один шаг"); return

        # Если GPU-денойз/шарп/апскейл включены — используем gpu_compress как отдельный шаг
        use_gpu_vpp = (
            (self.en_dn.get() and self.en_dn_gpu.get()) or
            (self.en_sh.get() and self.en_sh_gpu.get()) or
            (self.en_up.get() and self.en_up_gpu.get() and not self.en_up_neural.get()) or
            self.en_color.get()
        ) and self.en_cmp.get() and detect_gpu_encoder() and "qsv" in detect_gpu_encoder()

        def target():
            try:
                if use_gpu_vpp:
                    # GPU-пайплайн: сначала CPU-шаги, потом gpu_compress
                    current = path
                    temp_files = []
                    cpu_steps = [s for s in steps if s["id"] not in ("compress", "autocheck")]

                    if cpu_steps:
                        from videotools.pipeline import run_pipeline
                        out, c = run_pipeline(path, output_path=None, steps=cpu_steps,
                                              progress_callback=self._progress,
                                              cancel_check=self._check_cancel)
                        if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                        current = out
                        temp_files.append(out)
                        self.root.after(0, lambda: self.status_var.set("CPU-шаги: готово"))

                    # GPU-сжатие
                    dn_map = {"light": 20, "medium": 40, "strong": 70}
                    sh_map = {"light": 20, "medium": 40, "strong": 70}
                    kw = {"quality": PRESET_CONFIG.get(self.en_cmp_val.get(), PRESET_CONFIG["balanced"])["quality"],
                          "speed_preset": "fast"}
                    if self.en_dn.get() and self.en_dn_gpu.get():
                        kw["denoise"] = dn_map.get(self.en_dn_val.get(), 0)
                    if self.en_sh.get() and self.en_sh_gpu.get():
                        kw["sharpen"] = sh_map.get(self.en_sh_val.get(), 0)
                    if self.en_up.get() and self.en_up_gpu.get() and not self.en_up_neural.get():
                        kw["upscale_scale"] = self.en_up_val.get()
                    if self.en_color.get():
                        kw["brightness"] = self.en_bright.get()
                        kw["contrast"] = self.en_contrast.get()
                        kw["saturation"] = self.en_sat.get()

                    out, c = gpu_compress(current, progress_callback=self._progress,
                                          cancel_check=self._check_cancel, **kw)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    for fp in temp_files:
                        try: os.remove(fp)
                        except OSError: pass

                    # Финальная проверка
                    if not is_valid_video(out, min_size_kb=50):
                        raise Exception("GPU-пайплайн: выходной файл повреждён или пуст")
                    self._done(before, os.path.getsize(out), out)

                else:
                    # CPU-пайплайн (единый)
                    from videotools.pipeline import run_pipeline
                    out, c = run_pipeline(path, output_path=None, steps=steps,
                                          progress_callback=self._progress,
                                          cancel_check=self._check_cancel)
                    if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                    if not is_valid_video(out, min_size_kb=50):
                        raise Exception("Пайплайн: выходной файл повреждён или пуст")
                    self._done(before, os.path.getsize(out), out)

            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Tab 17: Апскейл
    # ==================================================================

    def _tab_upscale(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Апскейл")
        tab.columnconfigure(0, weight=1)

        self.up_file = self._drop_entry(tab, 0, label="Видео:")

        f1 = ttk.Frame(tab)
        f1.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(f1, text="Масштаб:").pack(side="left")
        self.up_scale = tk.DoubleVar(value=2.0)
        ttk.Scale(f1, from_=1.0, to=4.0, variable=self.up_scale, orient="horizontal", length=150,
                  command=lambda v: self.up_sval.configure(text=f"{float(v):.1f}x")).pack(side="left", padx=6)
        self.up_sval = ttk.Label(f1, text="2.0x", width=5, font=("Segoe UI", 9, "bold"))
        self.up_sval.pack(side="left")

        ttk.Label(f1, text="Или точный размер:").pack(side="left", padx=(16, 0))
        self.up_w = tk.StringVar(value="")
        ttk.Entry(f1, textvariable=self.up_w, width=6).pack(side="left", padx=6)
        ttk.Label(f1, text="×").pack(side="left")
        self.up_h = tk.StringVar(value="")
        ttk.Entry(f1, textvariable=self.up_h, width=6).pack(side="left", padx=4)

        f2 = ttk.Frame(tab)
        f2.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(f2, text="Качество:").pack(side="left")
        self.up_mode = tk.StringVar(value="enhanced")
        ttk.Radiobutton(f2, text="Быстрое (lanczos)", variable=self.up_mode, value="fast").pack(side="left", padx=6)
        ttk.Radiobutton(f2, text="Улучшенное (nlmeans+sharpen)", variable=self.up_mode, value="enhanced").pack(side="left", padx=6)

        ttk.Label(tab, text="Апскейл увеличивает разрешение. Улучшенный режим убирает шум и добавляет чёткость.\n"
                  "Работает только на CPU. Большой масштаб = долго.",
                  font=("Segoe UI", 8), foreground="#cc6600").grid(
            row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(4, 10))

        bf = ttk.Frame(tab)
        bf.grid(row=4, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Апскейл", command=self._run_upscale).pack(side="left")
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)

    def _run_upscale(self):
        path = self.up_file.get().strip()
        if not os.path.isfile(path): messagebox.showwarning("Файл", "Выберите видеофайл"); return
        before = os.path.getsize(path)

        tw = int(self.up_w.get()) if self.up_w.get().strip() else None
        th = int(self.up_h.get()) if self.up_h.get().strip() else None
        scale = self.up_scale.get() if not tw and not th else 2.0
        mode = self.up_mode.get()

        def target():
            try:
                out, c = upscale(path, target_width=tw, target_height=th,
                                 scale=scale, mode=mode,
                                 progress_callback=self._progress,
                                 cancel_check=self._check_cancel)
                if c: self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._done(before, os.path.getsize(out), out)
            except Exception as ex: self._error(str(ex))
        self._run_in_thread(target)

    # ==================================================================
    # Экспорт пресета в .bat
    # ==================================================================

    def _export_bat(self):
        preset = self.cp_preset.get()
        path = filedialog.asksaveasfilename(
            title="Сохранить .bat скрипт",
            filetypes=[("BAT файл", "*.bat")],
            defaultextension=".bat",
            initialfile=f"compress_{preset}.bat",
        )
        if not path:
            return

        esc = chr(37)
        # Находим ffmpeg
        ffmpeg = find_ffmpeg()
        ffmpeg_line = "ffmpeg" if not ffmpeg else ffmpeg

        bat = f'''@echo off
chcp 65001 >nul
echo ====================================
echo  Сжатие видео — пресет: {preset}
echo  Экспортировано из Video Toolkit
echo  Автор: Maeluth |\\T/|
echo ====================================
echo.

if "{esc}~1"=="" (
    echo Перетащите видеофайл на этот скрипт!
    pause
    exit /b
)

set "INPUT={esc}~1"
set "OUTPUT={esc}~dpn1_enc.mp4"

echo Исходный: {esc}INPUT{esc}
echo Выходной: {esc}OUTPUT{esc}
echo.

{ffmpeg_line} -hide_banner -y -i "{esc}INPUT{esc}" -c:v hevc_qsv -global_quality {PRESET_CONFIG[preset]["quality"]} -preset {PRESET_CONFIG[preset]["qsv"]["preset"]} -g {PRESET_CONFIG[preset]["qsv"]["gop"]} -bf 7 -b_strategy 1 -adaptive_i 1 -adaptive_b 1 -extbrc 1 -look_ahead_depth 40 -c:a aac -b:a 192k -movflags +faststart "{esc}OUTPUT{esc}"

if {esc}ERRORLEVEL{esc}{esc} NEQ 0 (
    echo.
    echo ОШИБКА! ffmpeg не найден.
    echo Установите: winget install ffmpeg
    pause
) else (
    echo.
    echo ГОТОВО! Файл: {esc}OUTPUT{esc}
    pause
)
'''
        with open(path, "w", encoding="utf-8") as f:
            f.write(bat)
        self.status_var.set(f".bat скрипт сохранён: {path}")


    # ==================================================================
    # Tab 18: Нейро-восстановление (адаптивное: motion → ESRGAN → RIFE/облако)
    # ==================================================================

    def _tab_neural(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Нейро")
        tab.columnconfigure(0, weight=1)

        self.nr_file = self._drop_entry(tab, 0, label="Видео/GIF:")

        # Статус движков
        eng = ttk.LabelFrame(tab, text="Локальные AI-движки", padding=6)
        eng.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        self.nr_eng_lbl = ttk.Label(eng, text="", font=("Segoe UI", 9))
        self.nr_eng_lbl.pack(side="left")
        self.nr_eng_btn = ttk.Button(eng, text="Скачать движки (~60 МБ)",
                                     command=self._nr_install_engines)
        self._nr_refresh_engines()

        # Параметры интерполяции
        f1 = ttk.Frame(tab)
        f1.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(f1, text="Интерполяция:").pack(side="left")
        self.nr_factor = tk.StringVar(value="auto")
        ttk.Combobox(f1, textvariable=self.nr_factor,
                     values=["auto", "25", "48", "60", "x2", "x4"], state="readonly", width=6).pack(side="left", padx=6)
        ttk.Label(f1, text="(auto ~24fps; 25/48 = целевой fps; x2/x4 = множитель)").pack(side="left")

        f2 = ttk.Frame(tab)
        f2.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        self.nr_enhance = tk.BooleanVar(value=True)
        ttk.Checkbutton(f2, text="Улучшать кадр (ESRGAN)", variable=self.nr_enhance)\
            .pack(side="left")
        self.nr_ease = tk.BooleanVar(value=True)
        ttk.Checkbutton(f2, text="Живое движение", variable=self.nr_ease)\
            .pack(side="left", padx=(14, 0))
        ttk.Label(f2, text="захват:").pack(side="left", padx=(6, 2))
        self.nr_espan = tk.StringVar(value="3")
        ttk.Combobox(f2, textvariable=self.nr_espan,
                     values=["1", "2", "3", "4"], state="readonly", width=3).pack(side="left")
        ttk.Label(f2, text="сила:").pack(side="left", padx=(8, 2))
        self.nr_estrength = tk.IntVar(value=75)
        ttk.Scale(f2, from_=0, to=100, variable=self.nr_estrength, orient="horizontal",
                  length=90, command=lambda v: self.nr_str_lbl.configure(
                      text=f"{int(float(v))}%")).pack(side="left")
        self.nr_str_lbl = ttk.Label(f2, text="75%", width=4)
        self.nr_str_lbl.pack(side="left")
        ttk.Label(f2, text="увел. x").pack(side="left", padx=(10, 0))
        self.nr_escale = tk.StringVar(value="2")
        ttk.Combobox(f2, textvariable=self.nr_escale, values=["2", "4"],
                     state="readonly", width=4).pack(side="left", padx=2)

        f2b = ttk.Frame(tab)
        f2b.grid(row=4, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        self.nr_hold = tk.BooleanVar(value=True)
        ttk.Checkbutton(f2b, text="Сжимать паузы",
                        variable=self.nr_hold).pack(side="left")
        ttk.Label(f2b, text="минимум кадров:").pack(side="left", padx=(4, 2))
        self.nr_holdmin = tk.IntVar(value=3)
        tk.Spinbox(f2b, from_=1, to=8, textvariable=self.nr_holdmin, width=3).pack(side="left")
        self.nr_lclean = tk.BooleanVar(value=True)
        ttk.Checkbutton(f2b, text="Чистить линии (без роста)",
                        variable=self.nr_lclean).pack(side="left", padx=(14, 0))
        ttk.Label(f2b, text="(последнее — для рисованной/плоской графики)",
                  font=("Segoe UI", 8), foreground="#888").pack(side="left", padx=6)
        self.nr_tta = tk.BooleanVar(value=False)
        ttk.Checkbutton(f2b, text="Анти-дрожание (TTA, ~x2 времени)",
                        variable=self.nr_tta).pack(side="left", padx=(14, 0))

        # Бюджет автоматики (умная маршрутизация цена/качество)
        f3 = ttk.Frame(tab)
        f3.grid(row=5, column=0, columnspan=3, sticky="w", padx=12, pady=4)
        ttk.Label(f3, text="Автоматика:").pack(side="left")
        self.nr_budget = tk.StringVar(value="balanced")
        for val, lab in [("eco", "экономно (RIFE)"), ("balanced", "баланс"), ("max", "максимум качества")]:
            ttk.Radiobutton(f3, text=lab, variable=self.nr_budget, value=val).pack(side="left", padx=4)
        ttk.Label(f3, text="| клетка/морфинг → облако сегментами",
                  font=("Segoe UI", 8), foreground="#888").pack(side="left", padx=6)

        # ESRGAN: модель + сохранение деталей
        f4 = ttk.Frame(tab)
        f4.grid(row=6, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(f4, text="Модель ESRGAN:").pack(side="left")
        self._esr_known = ["realesr-animevideov3", "realesrgan-x4plus",
                           "realesrgan-x4plus-anime"]
        try:
            _avail = ai_tools.esrgan_available_models() or []
        except Exception:
            _avail = []
        _vals = ([m for m in self._esr_known if m in _avail] +
                 [m for m in self._esr_known if m not in _avail] +
                 [m for m in _avail if m not in self._esr_known])
        self.nr_emodel = tk.StringVar(value=_vals[0] if _vals else "realesrgan-x4plus")
        self.nr_emodel_cb = ttk.Combobox(f4, textvariable=self.nr_emodel,
                                         values=_vals, state="readonly", width=22)
        self.nr_emodel_cb.pack(side="left", padx=6)
        self.nr_emodel_cb.bind("<<ComboboxSelected>>",
                               lambda e: self._nr_model_hint())
        self.nr_emodel_hint = ttk.Label(f4, text="", font=("Segoe UI", 9))
        self.nr_emodel_hint.pack(side="left", padx=(8, 2))
        self.nr_emodel_status = ttk.Label(f4, text="", font=("Segoe UI", 9, "bold"))
        self.nr_emodel_status.pack(side="left")
        self._nr_model_hint()

        # «Сохранение оригинала» — отдельной строкой, иначе слайдер уезжал за край
        self.nr_keep_row = ttk.Frame(tab)
        self.nr_keep_row.grid(row=7, column=0, columnspan=3, sticky="w", padx=12, pady=2)
        ttk.Label(self.nr_keep_row, text="Сохранение оригинала:").pack(side="left")
        self.nr_keep = tk.IntVar(value=35)
        self.nr_keep_lbl = ttk.Label(self.nr_keep_row, text="35%", width=4)
        ttk.Scale(self.nr_keep_row, from_=0, to=80, variable=self.nr_keep,
                  orient="horizontal", length=200,
                  command=lambda v: self.nr_keep_lbl.configure(
                      text=f"{int(float(v))}%")).pack(side="left", padx=6)
        self.nr_keep_lbl.pack(side="left")

        # Облачные настройки
        cl = ttk.LabelFrame(tab, text="Откуда брать улучшение", padding=6)
        cl.grid(row=8, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        cmode = ttk.Frame(cl); cmode.pack(fill="x", pady=(0, 2))
        self._nr_mode_row = cmode
        self.nr_mode = tk.StringVar(value="hybrid")
        ttk.Radiobutton(cmode, text="Только локальные движки (без интернета и ключей)",
                        variable=self.nr_mode, value="local",
                        command=self._nr_mode_toggle).pack(side="left")
        ttk.Radiobutton(cmode, text="Локально + облако для сложных мест",
                        variable=self.nr_mode, value="hybrid",
                        command=self._nr_mode_toggle).pack(side="left", padx=12)
        ttk.Label(cmode, text="(облако = твой API-ключ провайдера, ~$0.02–0.30 за кусок)",
                  font=("Segoe UI", 8), foreground="#888").pack(side="left")
        self._nr_cloud_body = ttk.Frame(cl)
        self._nr_cloud_body.pack(fill="x")
        cfg = cloud_flf2v.load_config()
        crow = ttk.Frame(self._nr_cloud_body); crow.pack(fill="x")
        ttk.Label(crow, text="Модель:").pack(side="left")
        self.nr_model = tk.StringVar(value=cfg.get("model_id", "fal/wan-flf2v"))
        model_names = [m["label"] for m in cloud_flf2v.catalog()]
        model_ids = [m["id"] for m in cloud_flf2v.catalog()]
        self.nr_model_combo = ttk.Combobox(crow, values=model_names, state="readonly", width=42)
        if self.nr_model.get() in model_ids:
            self.nr_model_combo.current(model_ids.index(self.nr_model.get()))
        self.nr_model_combo.pack(side="left", padx=6)
        self._nr_model_ids = model_ids

        crow2 = ttk.Frame(self._nr_cloud_body); crow2.pack(fill="x", pady=(4, 0))
        ttk.Label(crow2, text="API-ключ:").pack(side="left")
        self.nr_key = tk.StringVar(value=cfg.get("api_key", ""))
        self.nr_key_entry = ttk.Entry(crow2, textvariable=self.nr_key, show="*", width=40)
        self.nr_key_entry.pack(side="left", padx=6)
        self.nr_save_btn = ttk.Button(crow2, text="Сохранить", command=self._nr_save_cfg)
        self.nr_save_btn.pack(side="left")
        self.nr_key_status = ttk.Label(crow2, text="", font=("Segoe UI", 8))
        self.nr_key_status.pack(side="left", padx=8)

        crow3 = ttk.Frame(self._nr_cloud_body); crow3.pack(fill="x", pady=(4, 0))
        ttk.Label(crow3, text="Промпт движения (опц.):").pack(side="left")
        self.nr_prompt = tk.StringVar(value="")
        self.nr_prompt_entry = ttk.Entry(crow3, textvariable=self.nr_prompt, width=50)
        self.nr_prompt_entry.pack(side="left", padx=6)
        self._nr_mode_toggle()

        # Кнопки
        bf = ttk.Frame(tab)
        bf.grid(row=9, column=0, columnspan=3, pady=6, padx=12, sticky="w")
        ttk.Button(bf, text="Автопилот (советник)", command=self._nr_autopilot)\
            .pack(side="left")
        self.nr_recipe_btn = ttk.Button(bf, text="Выполнить рецепт",
                                        command=self._nr_run_recipe,
                                        state="disabled")
        self.nr_recipe_btn.pack(side="left", padx=8)
        ttk.Button(bf, text="Только анализ движения", command=self._nr_analyze).pack(side="left", padx=8)
        ttk.Button(bf, text="Восстановить", command=self._nr_run).pack(side="left", padx=8)
        ttk.Button(bf, text="Отмена",
                   command=lambda: setattr(self, "cancel_flag", True)).pack(side="left", padx=8)
        ttk.Button(bf, text="Очистить журнал", command=self._nr_clear_log)\
            .pack(side="right")

        # Лог
        self.nr_log = tk.Text(tab, height=5, width=70, font=("Consolas", 8),
                              state="disabled")
        self.nr_log.grid(row=10, column=0, columnspan=3, sticky="nsew", padx=12, pady=(4, 8))
        tab.rowconfigure(10, weight=1)

    # --- handlers ---

    ESR_HINTS = {
        "realesr-animevideov3":
            "мягкая аниме-модель: мультики и графика — самый бережный вариант",
        "realesrgan-x4plus":
            "фото-модель: съёмка и игра; на плоской графике даёт «мазок»",
        "realesrgan-x4plus-anime":
            "резкий аниме-вариант: контурнее, но жёстче к цветам",
    }

    # ==================================================================
    # КАРТИНКИ: советник, чистка, нейро-апскейл, генерация (домен image)
    # ==================================================================

    def _tab_images(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="Картинки")
        tab.columnconfigure(0, weight=1)

        self.img_file = self._drop_entry(tab, 0, label="Картинка:")

        eng = ttk.LabelFrame(tab, text="Движки", padding=6)
        eng.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        self.img_eng_lbl = ttk.Label(eng, text="", font=("Segoe UI", 9))
        self.img_eng_lbl.pack(side="left")
        self.img_sd_btn = ttk.Button(eng, text="Установить генератор (~33 МБ + модель)",
                                     command=self._img_install_sd)
        self.img_sd_btn.pack(side="left", padx=8)
        self._img_refresh_engines()

        # --- советник ---
        f_adv = ttk.LabelFrame(tab, text="Автопилот для картинки", padding=6)
        f_adv.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Button(f_adv, text="Советовать", command=self._img_analyze)\
            .pack(side="left")
        self.img_go_btn = ttk.Button(f_adv, text="Выполнить совет",
                                     command=self._img_run_advice, state="disabled")
        self.img_go_btn.pack(side="left", padx=8)
        ttk.Label(f_adv, text="смотрит на резкость/плоскость/шум и пишет, что сделать",
                  font=("Segoe UI", 8), foreground="#888").pack(side="left")
        self.img_adv = tk.Text(f_adv, height=5, wrap="word", font=("Segoe UI", 9),
                               state="disabled")
        self.img_adv.pack(fill="x", pady=(6, 0))
        self._img_advice = []

        # --- прямые операции ---
        f_ops = ttk.LabelFrame(tab, text="Операции", padding=6)
        f_ops.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        ttk.Button(f_ops, text="Чистка линий (без роста)", command=self._img_clean)\
            .pack(side="left")
        ttk.Button(f_ops, text="Нейро-улучшение", command=self._img_enhance)\
            .pack(side="left", padx=8)
        ttk.Label(f_ops, text="x").pack(side="left")
        self.img_scale = tk.StringVar(value="2")
        ttk.Combobox(f_ops, textvariable=self.img_scale, values=["1", "2", "4"],
                     state="readonly", width=3).pack(side="left", padx=2)
        ttk.Label(f_ops, text="оригинал:").pack(side="left", padx=(10, 2))
        self.img_keep = tk.IntVar(value=45)
        ttk.Scale(f_ops, from_=0, to=100, variable=self.img_keep, orient="horizontal",
                  length=90, command=lambda v: self.img_keep_lbl.configure(
                      text="%d%%" % int(float(v)))).pack(side="left")
        self.img_keep_lbl = ttk.Label(f_ops, text="45%", width=4)
        self.img_keep_lbl.pack(side="left")
        f_ops2 = ttk.Frame(tab)
        f_ops2.grid(row=4, column=0, columnspan=3, sticky="w", padx=12,
                    pady=(2, 0))
        ttk.Button(f_ops2, text="Свет", command=self._img_levels)\
            .pack(side="left")
        ttk.Button(f_ops2, text="Поля", command=self._img_crop)\
            .pack(side="left", padx=6)
        ttk.Button(f_ops2, text="Ч/Б скан", command=self._img_bin)\
            .pack(side="left")
        ttk.Button(f_ops2, text="Документ целиком", command=self._img_doc)\
            .pack(side="left", padx=6)
        ttk.Button(f_ops2, text="Батч по папке...", command=self._img_batch)\
            .pack(side="left")
        ttk.Label(f_ops2, text="(для фото документов/скринов)",
                  font=("Segoe UI", 8), foreground="#888").pack(side="left")

        # --- генерация ---
        f_gen = ttk.LabelFrame(tab, text="Картинка из текста", padding=6)
        f_gen.grid(row=5, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        row1 = ttk.Frame(f_gen)
        row1.pack(fill="x")
        ttk.Label(row1, text="Промт:").pack(side="left")
        self.img_prompt = tk.StringVar()
        ttk.Entry(row1, textvariable=self.img_prompt).pack(
            side="left", fill="x", expand=True, padx=6)
        row2 = ttk.Frame(f_gen)
        row2.pack(fill="x", pady=(4, 0))
        ttk.Label(row2, text="Референс (необяз.):").pack(side="left")
        self.img_ref = tk.StringVar()
        ttk.Entry(row2, textvariable=self.img_ref).pack(
            side="left", fill="x", expand=True, padx=6)
        ttk.Button(row2, text="Обзор",
                   command=lambda: self._pick_image(self.img_ref)).pack(side="left")
        self.img_ref_lbl = ttk.Label(row2, text="", font=("Segoe UI", 8),
                                     foreground="#888")
        self.img_ref_lbl.pack(side="left", padx=6)
        row2.bind("<KeyRelease>", lambda e: None)

        self.img_dev = ttk.Frame(f_gen)
        self.img_dev.pack(fill="x", pady=(4, 0))
        ttk.Label(self.img_dev, text="размер:").pack(side="left")
        self.img_size = tk.StringVar(value="512x512")
        ttk.Combobox(self.img_dev, textvariable=self.img_size,
                     values=["384x384", "512x512", "512x768", "768x512", "768x768"],
                     width=8).pack(side="left", padx=4)
        ttk.Label(self.img_dev, text="шагов:").pack(side="left", padx=(8, 2))
        self.img_steps = tk.IntVar(value=18)
        tk.Spinbox(self.img_dev, from_=4, to=60, textvariable=self.img_steps,
                   width=3).pack(side="left")
        ttk.Label(self.img_dev, text="seed:").pack(side="left", padx=(8, 2))
        self.img_seed = tk.IntVar(value=-1)
        tk.Spinbox(self.img_dev, from_=-1, to=999999999, textvariable=self.img_seed,
                   width=8).pack(side="left")
        ttk.Label(self.img_dev, text="сила референса:").pack(side="left", padx=(8, 2))
        self.img_strength = tk.IntVar(value=65)
        ttk.Scale(self.img_dev, from_=10, to=95, variable=self.img_strength,
                  orient="horizontal", length=80,
                  command=lambda v: self.img_str_lbl.configure(
                      text="%.2f" % (int(float(v)) / 100.0))).pack(side="left")
        self.img_str_lbl = ttk.Label(self.img_dev, text="0.65", width=5)
        self.img_str_lbl.pack(side="left")
        ttk.Button(f_gen, text="Сгенерировать", command=self._img_generate)\
            .pack(anchor="w", pady=(6, 0))
        ttk.Label(f_gen, text="на ноутбуке ~30-60 сек; с референсом рисует вариацию исходной картинки",
                  font=("Segoe UI", 8), foreground="#888").pack(anchor="w")

        logf = ttk.LabelFrame(tab, text="Журнал", padding=4)
        logf.grid(row=6, column=0, columnspan=3, sticky="nsew", padx=12, pady=4)
        tab.rowconfigure(6, weight=1)
        self.img_logw = tk.Text(logf, height=6, wrap="word", font=("Consolas", 9),
                                state="disabled")
        self.img_logw.pack(fill="both", expand=True)

        self._tab_images_mode()

    def _tab_images_mode(self):
        if self.dev_mode:
            self.img_dev.pack(fill="x", pady=(4, 0))
        else:
            self.img_dev.pack_forget()

    def _img_log(self, msg):
        def _add():
            self.img_logw.configure(state="normal")
            self.img_logw.insert("end", msg + "\n")
            self.img_logw.see("end")
            self.img_logw.configure(state="disabled")
        self.root.after(0, _add)

    def _img_refresh_engines(self):
        try:
            from videotools import ai_tools
            parts = []
            parts.append("Real-ESRGAN: " + ("есть" if ai_tools.has_esrgan() else "нет"))
            if ai_tools.has_sd():
                mdl = ai_tools.sd_model_path()
                parts.append("генератор: есть, модель " +
                             ("загружена" if mdl else "НЕ скачана (~2 ГБ)"))
            else:
                parts.append("генератор: нет")
            self.img_eng_lbl.configure(text="   |   ".join(parts))
            if ai_tools.has_sd() and ai_tools.sd_model_path():
                self.img_sd_btn.configure(state="disabled", text="Генератор установлен")
        except Exception as e:
            self.img_eng_lbl.configure(text="движки: не проверить (%s)" % str(e)[:60])

    def _img_install_sd(self):
        def target():
            try:
                from videotools import ai_tools
                if not ai_tools.has_sd():
                    self._img_log("качаю stable-diffusion.cpp (Vulkan)...")
                    ok = ai_tools.install_sd(progress_callback=self._img_sd_prog,
                                             cancel_check=self._check_cancel)
                    if not ok:
                        self.root.after(0, lambda: self._error("не удалось скачать движок"))
                        return
                    self._img_log("движок установлен")
                self._img_log("качаю модель SD1.5 (~2 ГБ, можно прервать и продолжить позже)...")
                p = ai_tools.download_sd_model(progress_callback=self._img_sd_prog,
                                               cancel_check=self._check_cancel)
                if p:
                    self._img_log("модель готова: " + os.path.basename(p))
                    self.root.after(0, lambda: self._done_img("генератор установлен"))
                else:
                    self._img_log("отменено (прогресс докачки сохранён)")
            except Exception as e:
                self.root.after(0, lambda: self._error("установка: %s" % str(e)[:300]))
            self.root.after(0, self._img_refresh_engines)
        self._run_in_thread(target)

    def _img_sd_prog(self, pct, msg=""):
        self._progress(pct, msg)

    def _done_img(self, text):
        self.root.after(0, lambda: self.progress.configure(value=100))
        self.root.after(0, lambda: self.status_var.set("Готово"))
        self.root.after(0, lambda: self.result_var.set(text))

    def _img_out_path(self, suffix):
        src = self.img_file.get().strip()
        base, ext = os.path.splitext(src)
        if ext.lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
            base = src
        return base + suffix + ".png"

    def _img_analyze(self):
        path = self.img_file.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning("Файл", "Выберите картинку"); return

        def target():
            try:
                from videotools.advisor import prescribe_image
                r = prescribe_image(path)
                def show():
                    self.img_adv.configure(state="normal")
                    self.img_adv.delete("1.0", "end")
                    sig = r["signals"]
                    self.img_adv.insert("end", "метрики: %dx%d, плоскость %.2f, "
                                        "резкость %.2f, шум %.2f\n" % (
                                            sig["w"], sig["h"], sig["flat"],
                                            sig["sharp"], sig["noise"]))
                    for reason in r["reasons"]:
                        self.img_adv.insert("end", "  - " + reason + "\n")
                    if r["steps"]:
                        ops = ", ".join(st["op"] for st in r["steps"])
                        self.img_adv.insert("end", "шаги: " + ops + "\n")
                    self.img_adv.configure(state="disabled")
                    self._img_advice = r["steps"]
                    self.img_go_btn.configure(
                        state="normal" if r["steps"] else "disabled")
                self.root.after(0, show)
                self._img_log("совет получен: %d шагов" % len(r["steps"]))
            except Exception as e:
                self.root.after(0, lambda: self._error("анализ: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _img_run_advice(self):
        src = self.img_file.get().strip()
        if not os.path.isfile(src) or not self._img_advice:
            return
        dst = self._img_out_path("_fixed")

        def target():
            try:
                from videotools.ops import run_recipe
                out, rep = run_recipe(src, dst, self._img_advice,
                                      on_log=self._img_log,
                                      progress=self._progress,
                                      cancel_check=self._check_cancel)
                if out and os.path.isfile(out):
                    self._img_log("готово: " + out)
                    self.root.after(0, lambda: self._done_img(out))
                else:
                    self.root.after(0, lambda: self._error("не получилось"))
            except Exception as e:
                self.root.after(0, lambda: self._error("рецепт: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _img_clean(self):
        src = self.img_file.get().strip()
        if not os.path.isfile(src):
            messagebox.showwarning("Файл", "Выберите картинку"); return
        dst = self._img_out_path("_clean")

        def target():
            try:
                from videotools.imgops import image_clean
                image_clean(src, dst, on_log=self._img_log,
                            progress=self._progress,
                            cancel_check=self._check_cancel)
                self.root.after(0, lambda: self._done_img(dst))
            except Exception as e:
                self.root.after(0, lambda: self._error("чистка: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _img_enhance(self):
        src = self.img_file.get().strip()
        if not os.path.isfile(src):
            messagebox.showwarning("Файл", "Выберите картинку"); return
        dst = self._img_out_path("_ai")
        scale = int(self.img_scale.get() or 2)
        keep = self.img_keep.get()

        def target():
            try:
                from videotools.imgops import image_enhance
                image_enhance(src, dst, scale=scale, detail_keep=keep,
                              on_log=self._img_log, progress=self._progress,
                              cancel_check=self._check_cancel)
                self.root.after(0, lambda: self._done_img(dst))
            except Exception as e:
                self.root.after(0, lambda: self._error("улучшение: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _img_simple(self, op_name, suffix, title):
        src = self.img_file.get().strip()
        if not os.path.isfile(src):
            messagebox.showwarning("Файл", "Выберите картинку"); return
        dst = self._img_out_path(suffix)

        def target():
            try:
                from videotools.ops import OPS
                OPS[op_name]["fn"](src, dst, on_log=self._img_log,
                                   progress=self._progress,
                                   cancel_check=self._check_cancel)
                self.root.after(0, lambda: self._done_img(dst))
            except Exception as e:
                self.root.after(0, lambda: self._error("%s: %s" % (title, str(e)[:300])))
        self._run_in_thread(target)

    def _img_levels(self):
        self._img_simple("image_levels", "_light", "свет")

    def _img_crop(self):
        self._img_simple("image_crop_border", "_crop", "поля")

    def _img_bin(self):
        self._img_simple("image_binarize", "_bw", "бинаризация")

    def _img_doc(self):
        src = self.img_file.get().strip()
        if not os.path.isfile(src):
            messagebox.showwarning("Файл", "Выберите фото документа"); return
        dst = self._img_out_path("_doc")

        def target():
            try:
                from videotools.recipes import load_recipe
                from videotools.ops import run_recipe
                steps = load_recipe("скан в читалку")["steps"]
                out, rep = run_recipe(src, dst, steps, on_log=self._img_log,
                                      progress=self._progress,
                                      cancel_check=self._check_cancel)
                if out and os.path.isfile(out):
                    self.root.after(0, lambda: self._done_img(out))
                else:
                    self.root.after(0, lambda: self._error("не вышло"))
            except Exception as e:
                self.root.after(0, lambda: self._error("документ: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _img_batch(self):
        """Прогнать выбранную операцию над всей папкой картинок."""
        folder = filedialog.askdirectory(title="Папка с картинками")
        if not folder:
            return
        ops = [("image_clean", "чистка линий"),
               ("image_enhance", "нейро-улучшение x2"),
               ("image_levels", "вытянуть свет"),
               ("image_binarize", "скан в ч/б"),
               ("image_crop_border", "отрезать поля")]
        dlg = tk.Toplevel(self.root)
        dlg.title("Батч: выбери операцию")
        dlg.geometry("340x260")
        dlg.transient(self.root); dlg.grab_set()
        lb = tk.Listbox(dlg, font=("Segoe UI", 10))
        for _oid, nm in ops:
            lb.insert("end", nm)
        lb.pack(fill="both", expand=True, padx=12, pady=10)
        lb.selection_set(0)

        def go():
            sel = lb.curselection()
            if not sel:
                return
            oid = ops[sel[0]][0]
            dlg.destroy()

            def target():
                import glob as _g
                files = [f for f in sorted(_g.glob(os.path.join(folder, "*")))
                         if f.lower().endswith((".png", ".jpg", ".jpeg",
                                                ".bmp", ".webp"))]
                od = os.path.join(folder, "vt_" + oid)
                os.makedirs(od, exist_ok=True)
                from videotools.ops import OPS
                n_ok = 0
                for i, f in enumerate(files, 1):
                    if self._check_cancel():
                        break
                    out = os.path.join(
                        od, os.path.splitext(os.path.basename(f))[0]
                        + "_" + oid + ".png")
                    self._img_log("[%d/%d] %s" % (i, len(files),
                                                  os.path.basename(f)))
                    try:
                        OPS[oid]["fn"](f, out, on_log=self._img_log,
                                       progress=lambda p, m="": self._progress(
                                           100.0 * (i - 1 + p / 100.0)
                                           / max(1, len(files))),
                                       cancel_check=self._check_cancel)
                        n_ok += 1
                    except Exception as e:
                        self._img_log("   пропуск: " + str(e)[:120])
                self._img_log("батч готов %d/%d -> %s" % (n_ok, len(files), od))
                self.root.after(0, lambda: self._done_img(od))
            self._run_in_thread(target)

        ttk.Button(dlg, text="Запустить", command=go).pack(pady=(0, 10))

    def _img_generate(self):
        prompt = self.img_prompt.get().strip()
        if not prompt:
            messagebox.showwarning("Промт", "Напишите, что нарисовать"); return
        ref = self.img_ref.get().strip() or None
        if ref and not os.path.isfile(ref):
            messagebox.showwarning("Референс", "Файл референса не найден"); return
        try:
            w, h = (int(x) for x in self.img_size.get().lower().split("x"))
        except Exception:
            w = h = 512
        folder = os.path.dirname(self.img_file.get().strip()) or os.path.expanduser("~")
        import time as _t
        dst = os.path.join(folder, "gen_" + _t.strftime("%Y%m%d_%H%M%S") + ".png")
        steps = int(self.img_steps.get() or 18)
        seed = int(self.img_seed.get())
        strength = self.img_strength.get() / 100.0

        def target():
            try:
                from videotools.imgops import generate_image
                generate_image(prompt, dst, ref=ref, width=w, height=h,
                               steps=steps, seed=seed, strength=strength,
                               on_log=self._img_log, progress=self._progress,
                               cancel_check=self._check_cancel)
                self.root.after(0, lambda: self._done_img(dst))
            except Exception as e:
                self.root.after(0, lambda: self._error("генерация: %s" % str(e)[:300]))
        self._run_in_thread(target)


    def _nr_model_hint(self):
        try:
            m = self.nr_emodel.get()
            txt = self.ESR_HINTS.get(m, "пользовательская модель")
            try:
                avail = ai_tools.esrgan_available_models() or []
            except Exception:
                avail = []
            has = (not avail) or (m in avail) or (m + "-x4" in avail)
            self.nr_emodel_hint.configure(text=txt, foreground="#d6d6d6")
            self.nr_emodel_status.configure(
                text="✓ установлена" if has else "⚠ не установлена — возьмём имеющуюся",
                foreground="#3fbf5f" if has else "#e0a030")
        except Exception:
            pass

    def _nr_mode_toggle(self):
        on = self.nr_mode.get() == "hybrid"
        body = getattr(self, "_nr_cloud_body", None)
        if body is not None:
            if on:
                if not body.winfo_ismapped():
                    body.pack(fill="x", after=self._nr_mode_row)
            else:
                body.pack_forget()
        self._nr_model_hint()

    def _nr_clear_log(self):
        try:
            self.nr_log.configure(state="normal")
            self.nr_log.delete("1.0", "end")
            self.nr_log.configure(state="disabled")
        except Exception:
            pass

    def _nr_refresh_engines(self):
        st = ai_tools.engines_status()
        if st["rife"] and st["esrgan"]:
            self.nr_eng_lbl.configure(
                text="✅ Всё на месте, докачивать не нужно:   RIFE — делает движение "
                     "плавным (новые кадры)   •   ESRGAN — делает кадр резче и крупнее")
            self.nr_eng_btn.pack_forget()
        else:
            miss = [n for n, k in (("RIFE (плавность)", "rife"),
                                   ("ESRGAN (резкость)", "esrgan")) if not st[k]]
            self.nr_eng_lbl.configure(
                text="Не хватает: " + ", ".join(miss) +
                     " — нажмите кнопку справа (один раз, ~60 МБ)")
            self.nr_eng_btn.pack(side="right")

    def _nr_install_engines(self):
        def target():
            try:
                if not ai_tools.has_esrgan():
                    self.root.after(0, lambda: self.status_var.set("Скачивание Real-ESRGAN (~43 МБ)..."))
                    ok = ai_tools.install_esrgan(progress_callback=self._progress,
                                                 cancel_check=self._check_cancel)
                    if not ok: raise Exception("ESRGAN: загрузка не удалась")
                if not ai_tools.has_rife():
                    import json
                    hint = "RIFE"
                    self.root.after(0, lambda: self.status_var.set(
                        "Скачивание RIFE — первый раз может занять время (412 МБ), пока нет slim-архива..."))
                    ok = ai_tools.install_rife(progress_callback=self._progress,
                                               cancel_check=self._check_cancel)
                    if not ok: raise Exception("RIFE: загрузка не удалась")
                self.root.after(0, self._nr_refresh_engines)
                self.root.after(0, lambda: self.status_var.set("AI-движки установлены."))
            except Exception as ex:
                self._error(str(ex))
        self._run_in_thread(target)

    def _nr_save_cfg(self):
        idx = self.nr_model_combo.current()
        model_id = self._nr_model_ids[idx] if 0 <= idx < len(self._nr_model_ids) else "fal/wan-flf2v"
        provider = cloud_flf2v.get_model_info(model_id)["provider"]
        cloud_flf2v.save_config({"provider": provider,
                                 "api_key": self.nr_key.get().strip(),
                                 "model_id": model_id})
        self.nr_key_status.configure(
            text="ключ сохранён ✓" if self.nr_key.get().strip() else "без ключа облако выключено",
            foreground="#1a7a1a" if self.nr_key.get().strip() else "#cc6600")

    def _nr_log_line(self, msg):
        self.root.after(0, lambda m=msg:
            (self.nr_log.configure(state="normal"),
             self.nr_log.insert("end", m + "\n"),
             self.nr_log.see("end"),
             self.nr_log.configure(state="disabled")))

    def _nr_analyze(self):
        path = self.nr_file.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning("Файл", "Выберите видео/GIF"); return

        def target():
            try:
                from videotools.motion import plan_routing
                self._nr_log_line("=== Анализ движения ===")
                res = analyze_video(path,
                                    progress_callback=lambda p, m: self._progress(min(p, 95), m),
                                    cancel_check=self._check_cancel)
                if not res:
                    self._nr_log_line("Анализ не дал данных (пустой источник?)"); return
                for line in print_report(res).split("\n"):
                    self._nr_log_line(line)
                # план маршрутизации
                factor_sel = self.nr_factor.get()
                if factor_sel.startswith("x"):
                    f_hint = int(factor_sel[1:])
                elif factor_sel.isdigit():
                    f_hint = max(2, int(int(factor_sel) / 6))
                else:
                    f_hint = 4
                cloud_ready = cloud_flf2v.is_configured()
                acts, segs, ncloud = plan_routing(res, budget=self.nr_budget.get(),
                                                  cloud_ready=cloud_ready,
                                                  factor=f_hint)
                from collections import Counter
                cnt = Counter(acts.values())
                self._nr_log_line("")
                self._nr_log_line(f"План (бюджет: {self.nr_budget.get()}):")
                self._nr_log_line(f"  RIFE: {cnt.get('rife', 0)} пар | "
                                  f"дубли: {cnt.get('dup', 0)} | "
                                  f"облако: {cnt.get('cloud', 0)} пар "
                                  f"= {len(segs)} сегмент(а/ов)")
                if segs:
                    idx = self.nr_model_combo.current()
                    mid = self._nr_model_ids[idx] if 0 <= idx < len(self._nr_model_ids) else "fal/wan-flf2v"
                    cost = cloud_flf2v.estimate_cost(mid, len(segs))
                    self._nr_log_line(f"  Оценка стоимости облака: ≈ ${cost} "
                                      f"(модель {mid})")
                self.root.after(0, lambda: self.progress.configure(value=100))
                self.root.after(0, lambda: self.status_var.set("Анализ готов"))
            except Exception as ex:
                self._error(str(ex))
        self._run_in_thread(target)

    def _nr_autopilot(self):
        path = self.nr_file.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning("Файл", "Выберите видео/GIF"); return

        def target():
            try:
                from videotools import advisor
                self._nr_log_line("=== Советник: анализ источника... ===")
                r = advisor.prescribe(path)
                st = r["settings"]

                def apply():
                    # применяем рекомендации к полям вкладки
                    try:
                        self.nr_factor.set(str(int(st["target_fps"])))
                    except Exception:
                        self.nr_factor.set("48")
                    self.nr_enhance.set(bool(st["enhance"]))
                    self.nr_ease.set(bool(st["easing"]))
                    self.nr_espan.set(str(st["ease_span"]))
                    self.nr_estrength.set(int(st["ease_strength"] * 100))
                    try:
                        self.nr_str_lbl.configure(
                            text=f"{int(st['ease_strength']*100)}%")
                    except Exception:
                        pass
                    self.nr_hold.set(bool(st["hold_compact"]))
                    try:
                        self.nr_tta.set(bool(st.get("antiflicker", False)))
                    except Exception:
                        pass
                    self.nr_holdmin.set(int(st["hold_min"]))
                    self.nr_lclean.set(bool(st["line_clean"]))
                    self.nr_escale.set(str(st["esrgan_scale"]))
                    self.nr_keep.set(int(st["detail_keep"]))
                    mdl = st.get("esrgan_model")
                    if mdl:
                        try:
                            self.nr_emodel.set(mdl)
                        except Exception:
                            pass
                    self.nr_budget.set(st.get("budget", "balanced"))
                    # объяснения
                    self._nr_log_line("=== Что увидел советник ===")
                    for reason in r["reasons"]:
                        self._nr_log_line("  • " + reason)
                    friendly = {"interpolate": "верну плавность движения",
                                "upscale": "подниму чёткость/разрешение",
                                "line_clean": "выровняю линии (без раздувания)",
                                "denoise": "уберу дрожь и шум",
                                "crop_black": "срежу чёрные поля",
                                "color_pop": "выровняю свет и цвет",
                                "deband": "сглажу ступени на градиентах",
                                "deflicker": "успокою мерцание яркости",
                                "audio_normalize": "громкость в стандарт",
                                "audio_denoise": "уберу шум в звуке"}
                    sig = r["signals"]
                    self._nr_log_line(
                        f"  [плоскостность={sig.get('flat')} "
                        f"резкость={sig.get('sharp')} "
                        f"паддинг={'да' if sig.get('padded') else 'нет'} "
                        f"VFR={'да' if sig.get('vfr') else 'нет'}]")
                    rec = r.get("recipe") or {}
                    steps = rec.get("steps", [])
                    self._nr_log_line("=== Что сделаю (можно править руками) ===")
                    if not steps:
                        self._nr_log_line("  Ничего — видео хорошее, трогать не нужно")
                    for i, st_ in enumerate(steps, 1):
                        op_f = friendly.get(st_["op"], st_["op"])
                        self._nr_log_line(f"  {i}. {op_f}   ({st_['op']})")
                        if st_.get("why"):
                            self._nr_log_line(f"      зачем: {st_['why']}")
                    self._nr_recipe = steps

                    def _gate():
                        self.nr_recipe_btn.configure(
                            state="normal" if steps else "disabled")
                    self.root.after(0, _gate)
                    self._nr_log_line("Поля вкладки уже настроены под этот план — "
                                      "жми «Восстановить» или меняй как хочешь.")
                    self.progress.configure(value=100)
                    self.status_var.set("Советник применил рекомендации")

                self.root.after(0, apply)
            except Exception as ex:
                self._error(str(ex))
        self._run_in_thread(target)

    def _nr_run_recipe(self):
        """Полный цикл: советник выписал список операций - исполняем как есть."""
        path = self.nr_file.get().strip()
        steps = getattr(self, "_nr_recipe", None)
        if not os.path.isfile(path) or not steps:
            return
        dst = os.path.splitext(path)[0] + "_rec.mp4"

        def target():
            try:
                from videotools.ops import run_recipe
                out, rep = run_recipe(path, dst, steps,
                                      on_log=self._nr_log_line,
                                      progress=self._progress,
                                      cancel_check=self._check_cancel)
                if out and os.path.isfile(out):
                    self._nr_log_line("рецепт исполнен: " + out)
                    self.root.after(0, lambda: self._done(
                        os.path.getsize(path), os.path.getsize(out), out))
                else:
                    self.root.after(0, lambda: self._error(rep or "пусто"))
            except Exception as e:
                self.root.after(0, lambda: self._error("рецепт: %s" % str(e)[:300]))
        self._run_in_thread(target)

    def _nr_run(self):
        path = self.nr_file.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning("Файл", "Выберите видео/GIF"); return
        before = os.path.getsize(path)
        factor_sel = self.nr_factor.get()
        kwargs = {}
        if factor_sel.startswith("x"):
            kwargs["interp_factor"] = int(factor_sel[1:])
        elif factor_sel.isdigit():
            kwargs["target_fps"] = int(factor_sel)

        def target():
            try:
                idx = self.nr_model_combo.current()
                model_id = self._nr_model_ids[idx] if 0 <= idx < len(self._nr_model_ids) else None
                # актуализируем конфиг перед запуском
                if model_id:
                    cloud_flf2v.save_config({
                        "provider": cloud_flf2v.get_model_info(model_id)["provider"],
                        "api_key": self.nr_key.get().strip(),
                        "model_id": model_id,
                    })
                out, report = neural.neural_restore(
                    path,
                    target_fps=None,
                    enhance=self.nr_enhance.get(),
                    esrgan_scale=int(self.nr_escale.get() or 2),
                    esrgan_model=self.nr_emodel.get(),
                    detail_keep=self.nr_keep.get(),
                    budget=self.nr_budget.get(),
                    max_cloud_segments=6,
                    easing=self.nr_ease.get(),
                    ease_span=int(self.nr_espan.get()),
                    ease_strength=self.nr_estrength.get() / 100.0,
                    hold_compact=self.nr_hold.get(),
                    hold_min=int(self.nr_holdmin.get() or 3),
                    line_clean=self.nr_lclean.get(),
                    antiflicker=self.nr_tta.get(),
                    allow_cloud=(self.nr_mode.get() == "hybrid"),
                    prompt=self.nr_prompt.get().strip(),
                    on_log=self._nr_log_line,
                    progress_callback=self._progress,
                    cancel_check=self._check_cancel,
                    **kwargs,
                )
                if out is None:
                    self.root.after(0, lambda: self.status_var.set("Отменено")); return
                self._nr_log_line(f"Отчёт: {report}")
                self._done(before, os.path.getsize(out), out)
            except Exception as ex:
                self._error(str(ex))
        self._run_in_thread(target)


def main():
    root = TkinterDnD.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
