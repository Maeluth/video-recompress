"""
CLI-версия пересжатия видео.
Импортирует compress_core.py для всей логики.
"""

import sys
import os
import argparse

# Добавляем папку скрипта в путь (на случай если запущен не из неё)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from compress_core import (
    compress, diagnose_video, find_ffmpeg, find_ffprobe,
    detect_gpu_encoder, ENCODER_META, PRESET_LABELS,
    get_video_info, format_duration, format_size, fmt_cmd,
    build_ffmpeg_cmd, PRESET_CONFIG,
)


def print_presets():
    print("""
Встроенные пресеты:
  archive   – почти lossless, для архива         (очень большой файл)
  high      – visually lossless                  (рекомендуется)
  balanced  – оптимальный баланс качество/размер
  small     – маленький размер, хорошее качество
  tiny      – максимальное сжатие, приемлемое качество

Что делают B-кадры:
  I-кадр = полное изображение (как JPEG)
  P-кадр = только изменения от предыдущего
  B-кадр = изменения от предыдущего И следующего (самый эффективный!)
  Редакторы часто ставят bframes=0, из-за чего каждый P-кадр
  несёт в 2-5 раз больше данных. Добавление B-кадров даёт
  +30-50% сжатия при том же визуальном качестве.

Энкодеры:
  CPU:    libx264, libx265        – макс. качество, медленно
  Intel:  h264_qsv, hevc_qsv      – GPU Quick Sync, очень быстро
  NVIDIA: h264_nvenc, hevc_nvenc  – GPU NVENC
  AMD:    h264_amf, hevc_amf      – GPU AMF
""")


def main():
    parser = argparse.ArgumentParser(
        description="Качественное пересжатие видео с GPU-ускорением",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  python recompress_video.py video.mp4
  python recompress_video.py video.mp4 --preset high
  python recompress_video.py video.mp4 --diagnose
  python recompress_video.py --presets
""",
    )
    parser.add_argument("input", nargs="?", help="Путь к исходному видеофайлу")
    parser.add_argument("-o", "--output", help="Путь к выходному файлу")
    parser.add_argument(
        "--preset", default="balanced",
        choices=["archive", "high", "balanced", "small", "tiny"],
    )
    parser.add_argument(
        "--encoder", default="auto",
        help="Энкодер (auto = автоопределение GPU)",
    )
    parser.add_argument("--quality", type=int, help="Качество (0=lossless, 20=отлично)")
    parser.add_argument("--gop", type=int, help="Макс. кадров между I-кадрами")
    parser.add_argument("--diagnose", action="store_true",
                        help="Диагностика видео")
    parser.add_argument("--presets", action="store_true", help="Описание пресетов")
    parser.add_argument("--list-encoders", action="store_true",
                        help="Список доступных энкодеров")
    parser.add_argument("--dry-run", action="store_true",
                        help="Только показать команду")

    args = parser.parse_args()

    if args.presets:
        print_presets()
        return

    if not args.input:
        parser.print_help()
        return

    if not os.path.exists(args.input):
        print(f"[ОШИБКА] Файл не найден: {args.input}")
        sys.exit(1)

    if args.diagnose:
        print(diagnose_video(args.input))
        return

    if args.list_encoders:
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            print("[ОШИБКА] ffmpeg не найден")
            return
        import subprocess
        r = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True,
        )
        text = r.stdout + r.stderr
        for name, meta in ENCODER_META.items():
            ok = name in text
            print(f"  {'+ ДОСТУПЕН' if ok else '- нет':13s} {name:14s}  {meta['label']}")
        return

    encoder = args.encoder
    if encoder == "auto":
        encoder = detect_gpu_encoder()

    if encoder not in ENCODER_META:
        print(f"[ОШИБКА] Неизвестный энкодер: {encoder}")
        print(f"Доступные: {', '.join(ENCODER_META.keys())}")
        sys.exit(1)

    enc_meta = ENCODER_META[encoder]
    enc_type = enc_meta["type"]

    input_size = os.path.getsize(args.input)
    print(f"Исходный файл : {args.input}")
    print(f"Размер        : {format_size(input_size)}")
    print()

    info = get_video_info(args.input)
    if info.get("width"):
        dur = float(info.get("duration", 0))
        print(f"Разрешение    : {info['width']}x{info['height']}")
        print(f"Кодек         : {info.get('codec_name', '?')} "
              f"(profile={info.get('profile','?')}, "
              f"B-frames={info.get('has_b_frames','?')})")
        print(f"Длительность  : {format_duration(dur)}")
        if info.get("bit_rate"):
            print(f"Битрейт       : {int(info['bit_rate'])/1000:.0f} кбит/с")
        print()

    type_label = "GPU" if enc_type != "cpu" else "CPU"

    preset_cfg = PRESET_CONFIG[args.preset]
    quality = args.quality if args.quality is not None else preset_cfg["quality"]
    gop = args.gop if args.gop is not None else preset_cfg[enc_type]["gop"]
    speed = preset_cfg[enc_type]["preset"]

    output = args.output
    if not output:
        base, _ext = os.path.splitext(args.input)
        suffix = f"_{args.preset}" if args.preset != "balanced" else "_enc"
        output = f"{base}{suffix}.mp4"

    if args.dry_run:
        cmd = build_ffmpeg_cmd(
            find_ffmpeg() or "ffmpeg", args.input, output, encoder,
            quality, speed, gop, enc_type,
        )
        print(f"Энкодер       : {encoder} ({enc_meta['label']}, {type_label})")
        print(f"Пресет        : {args.preset}")
        print(f"{enc_meta['quality_flag']:14s}: {quality}")
        print(f"Скорость      : {speed}")
        print(f"GOP           : {gop}")
        print(f"Выходной файл : {output}")
        print()
        print("Команда ffmpeg:")
        print(f"  {fmt_cmd(cmd)}")
        print()
        print("[DRY RUN] Команда не выполнена.")
        return

    print(f"Энкодер       : {encoder} ({enc_meta['label']}, {type_label})")
    print(f"Пресет        : {args.preset} ({PRESET_LABELS[args.preset]})")
    print(f"Выходной файл : {output}")
    print()
    print("Кодирование...")

    def progress(pct, _msg):
        print(f"\r  Прогресс: {pct}%", end="", flush=True)
        return False

    try:
        out, cancelled = compress(
            args.input, args.preset, encoder,
            quality, gop, output, progress_callback=progress,
        )
        print()
    except FileNotFoundError as e:
        print(f"\n[ОШИБКА] {e}")
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"\n[ОШИБКА] ffmpeg завершился с ошибкой (код {e.returncode})")
        sys.exit(1)

    if cancelled:
        print("\n[ОТМЕНЕНО]")
        sys.exit(1)

    output_size = os.path.getsize(output)
    ratio = input_size / output_size
    saved = (1 - output_size / input_size) * 100
    print()
    print("=" * 50)
    print("ГОТОВО")
    print(f"  Было  : {format_size(input_size)}")
    print(f"  Стало : {format_size(output_size)}")
    print(f"  Сжатие: в {ratio:.1f} раз  (экономия {saved:.0f}%)")
    print(f"  Файл  : {output}")
    print("=" * 50)


if __name__ == "__main__":
    main()
