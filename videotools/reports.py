"""Отчёты — генерация сводки об операции."""

import os
import time
import subprocess


def generate_report(input_path, output_path, operation_name, params,
                    before_size=None, after_size=None,
                    psnr_data=None):
    """
    Создаёт текстовый отчёт рядом с выходным файлом.

    psnr_data: {"y": float, "u": float, "v": float, "avg": float} или None
    """
    if not output_path or not os.path.isfile(output_path):
        return None

    base, _ext = os.path.splitext(output_path)
    report_path = f"{base}_report.txt"

    before = before_size or os.path.getsize(input_path)
    after = after_size or os.path.getsize(output_path)

    lines = [
        "=" * 50,
        "  Video Toolkit — Отчёт об операции",
        "=" * 50,
        f"  Дата: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"  Операция: {operation_name}",
        "",
        f"  Исходный файл: {os.path.basename(input_path)}",
        f"  Выходной файл: {os.path.basename(output_path)}",
        "",
        f"  Размер до: {before / (1024*1024):.1f} МБ",
        f"  Размер после: {after / (1024*1024):.1f} МБ",
        f"  Сжатие: в {before/after:.1f} раз ({((1-after/before)*100):.0f}%)",
        "",
    ]

    if params:
        lines.append("  Параметры:")
        for k, v in params.items():
            lines.append(f"    {k}: {v}")
        lines.append("")

    if psnr_data:
        avg = psnr_data["avg"]
        lines.append("  PSNR (качество):")
        lines.append(f"    Y (яркость):  {psnr_data['y']:.2f} dB")
        lines.append(f"    U (цвет):     {psnr_data['u']:.2f} dB")
        lines.append(f"    V (цвет):     {psnr_data['v']:.2f} dB")
        lines.append(f"    Общий:        {avg:.2f} dB")
        if avg >= 40:
            lines.append("    Оценка: визуально прозрачно")
        elif avg >= 35:
            lines.append("    Оценка: едва заметно")
        else:
            lines.append("    Оценка: заметная разница")
        lines.append("")

    lines.append("=" * 50)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return report_path
