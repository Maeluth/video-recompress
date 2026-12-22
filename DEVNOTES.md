# DEVNOTES: Video Recompress

> Локально. Не публиковать.

## v2.6 — Нейро-восстановление (главная новая подсистема)

### Архитектура (pre/post-конвейер, VFR-честная)
```
gif/mp4 (VFR) -> PNG (passthrough!) -> анализ движения (numpy-поток)
  -> PRE: atadenoise+deband (шум путает RIFE)
  -> интерполяция: RIFE нативными таймстепами (-s 0.25/0.5/0.75 из РЕАЛЬНОЙ пары,
     никакого каскада синтез->синтез) | cloud-сегменты (FLF2V, 1 вызов на сегмент)
     | дубли (static/cut)
  -> POST: ESRGAN x2 по ВСЕМ финальным кадрам + blend detail_keep% оригинала
  -> полишинг (deband+unsharp) -> сборка @ target_fps
```

### Классификатор движения (motion.py)
- метрики на пару: diff, mag, mag_s (px/с!), coherence, periodic, fast, dt
- классы: static / object / pan / grid / global / cut
- периодичность = НОРМАЛИЗОВАННАЯ АВТОКОРРЕЛЯЦИЯ с гармоникой (гармонический
  тест; ранние версии на self-diff давали false positive на гладких кадрах)
- VFR: dt нормализует пороги (скорость, а не смещение!)
- валидация: checkerboard=0.99, stripes=1.0, smooth/noise=0.0;
  на «Contact» совпало с человеческой оценкой (1-я половина global, кат на паре 18)

### Known issues / TODO
- [x] ESRGAN: скачивается отдельно архив моделей (v0.1.0 RealESRGAN-ncnn-vulkan.zip),
      exe ищет `realesrgan-x4plus.bin` — переименован при установке
- [ ] animevideov3-модель (мягче для аниме) — взять из UpScayl-bin или обученных
- [ ] анти-фликер режим (RIFE -z temporal TTA) — кнопка в GUI («AI-источники плющит»)
- [ ] дедупликация кадров перед ESRGAN (статичные/дубли не гонять N раз)
- [ ] slim-архивы движков (rife ~15 МБ с 1 моделью, esr exe+models ~75 МБ)
      -> релиз ai-engines-v1 в Maeluth/video-recompress -> вшить URL в ai_tools
      (иначе юзеры качают 412 МБ полный RIFE)
- [ ] GUI: вкладка Нейро протестирована только из-под кода — прогнать manually
- [ ] сборка .exe с ai_engines вне бандла (папка рядом) + first-run установка
- [ ] cloud: fal/replicate/LTX клиента протестировать с реальным ключом

### Ловушки, на которые наступили (не забыть!)
- image2-мухер дублирует кадры при VFR (591 файлов вместо 33) — только -fps_mode passthrough
- ffmpeg metadata file= ломается на кириллических/бэкслеш-путях -> относительные + cwd
- rife-ncnn-vulkan парсит -s через ЛОКАЛЬ (ru = «0,5») — автофолбэк разделителя
- консоль cp1251: в кодированных строках библиотек не использовать →/≈/≠
- mkstemp + ffmpeg без -y = пустой выход; -y + ошибка = мусорный файл
  (run_ffmpeg чистит выход при rc!=0; neural валидит is_valid_video)

## Идеи
- Версия без GUI (CLI + конфиг) — есть: recompress_cli.py (neural ещё не подключён к CLI!)
- Авто-выбор оптимальных настроек (анализ -> пресет) — основа есть (plan_routing)
