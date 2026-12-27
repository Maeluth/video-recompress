# |\T/| Video Toolkit

Ящик инструментов для видео, картинок и звука: сотни приёмов, готовые
пресеты, авто-советник — и никакой платы за AI-сервисы. Работает локально
(ffmpeg + лёгкие нейродвижки), всё открыто.

## Возможности

**Видео**
- Сжатие (пресеты GPU/CPU), резка, склейка, фильтры, конвертация,
  стабилизация, геометрия, хромакей, водяные знаки, субтитры, GIF, очередь
- Нейро-восстановление: интерполяция движения (RIFE) с «живой» плавностью
  (easing по ключевым кадрам), нейро-апскейл (Real-ESRGAN) с подмесом
  оригинала, анти-дрожание (TTA) для AI-генераций
- Советник: смотрит файл (fps, паузы, генеративность, плоскость, резкость)
  и выписывает редактируемый рецепт — хорошему источнику говорит «не трогай»

**Картинки**
- Нейро-улучшение одиночных изображений + blend оригинала
- Чистка линий без роста пикселей (флэт-арт, скрины)
- Генерация из текста и вариации по референсу (stable-diffusion.cpp,
  Vulkan, ~30 сек на офисном ноутбуке)
- Скан-документы: поля, свет, ч/б (адаптивный порог Оцу)

**Звук**
- Точная двухпроходная нормализация громкости (EBU, цель в LUFS)
- Шумоподавление без перекодирования видео, фейды, эквалайзер, компрессор

**Рецепты** — любая цепочка шагов из всех доменов сразу:
`промт -> картинка -> нейро x2 -> чистка` или
`интерполяция -> апскейл -> громкость в норму`. 9 встроенных пресетов,
свои сохраняются; один и тот же рецепт исполняется из GUI, CLI и файла.

## Быстрый старт

Скачать `VideoToolkit.exe` из Releases, положить рядом папку `ai_engines`
(или скачать движки кнопками во вкладках «Нейро»/«Картинки»), запустить.
Режимы: «простой» и «разработчик». Интерфейс русский, drag-and-drop файлов.

Нужен только FFmpeg (встроен в exe-сборку рядом; из исходников — в PATH).

## Из исходников

```bash
pip install -r requirements.txt
python recompress_gui.py        # GUI
python recompress_cli.py --help # CLI
```

CLI — три входа у каждой операции (DESIGN.md):

```bash
python recompress_cli.py op list
python recompress_cli.py op image_clean in.png
python recompress_cli.py op audio_normalize film.mp4 -o film_norm.mp4 --lufs -16
python recompress_cli.py op image_levels C:\пиктоги            # батч по папке
python recompress_cli.py prescribe video.mp4        # советник -> рецепт
python recompress_cli.py apply recipe.json in.mp4 out.mp4
```

## Сборка exe

```bash
python -m PyInstaller --noconfirm --clean --onefile --windowed \
  --name VideoToolkit --icon icon.ico --collect-all tkinterdnd2 \
  --collect-all sv_ttk --hidden-import numpy \
  --hidden-import videotools.advisor --hidden-import videotools.ops \
  --hidden-import videotools.imgops recompress_gui.py
```

## Архитектура и планы

- `DESIGN.md` — законы ящика (операция = файл в/файл из, свободное
  смешение, «не навреди») и карта развития
- `ROADMAP.md` — волны операций (что добавляем и как правильно)
- `DEVNOTES.md` — ловушки, на которых мы уже наступили
- `gpu/` — сценарии аренды сервера (4090) для тяжёлых прогонов

## Лицензия и автор

Maeluth. Движки: ffmpeg (LGPL/GPL), Real-ESRGAN (BSD-3), RIFE (BSD-3),
stable-diffusion.cpp (MIT) — остаются собственными проектами,
подтягиваются отдельными файлами.
