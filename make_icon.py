"""Генерация иконки для Video Toolkit."""

from PIL import Image, ImageDraw, ImageFont
import os

def generate_icon(path):
    """Создаёт иконку .ico с логотипом TieflingMori."""
    sizes = [256, 128, 64, 48, 32, 16]
    images = []

    for s in sizes:
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        # Фон: тёмный скруглённый квадрат
        pad = max(2, s // 16)
        r = max(4, s // 8)
        d.rounded_rectangle(
            [pad, pad, s - pad - 1, s - pad - 1],
            radius=r, fill=(30, 30, 35, 255)
        )

        # Логотип: "|\T/|" стилизованный
        # Вертикальные линии по краям
        lw = max(2, s // 32)
        # Левая "|" (рог)
        lx = max(4, s // 8)
        rh = max(4, s // 8)
        d.line([(lx, s - rh), (lx - rh, rh)], fill=(180, 130, 255, 255), width=lw)
        # Правая "|" (рог)
        rx = s - max(4, s // 8)
        d.line([(rx, s - rh), (rx + rh, rh)], fill=(180, 130, 255, 255), width=lw)
        # Буква T (главный элемент, ярче)
        cx = s // 2
        th = s // 3
        tw = s // 4
        d.line([(cx, s - th), (cx, th)], fill=(220, 200, 255, 255), width=lw * 2)
        d.line([(cx - tw, th), (cx + tw, th)], fill=(220, 200, 255, 255), width=lw * 2)

        # Нижняя подпись: маленькая буква M (для Mori) — только на больших размерах
        if s >= 64:
            try:
                f = ImageFont.truetype("segoeui.ttf", max(6, s // 8))
            except Exception:
                f = ImageFont.load_default()
            mb = d.textbbox((0, 0), "M", font=f)
            mw = mb[2] - mb[0]
            mh = mb[3] - mb[1]
            d.text((s // 2 - mw // 2, s - mh - pad), "M", fill=(140, 100, 220, 255), font=f)

        images.append(img)

    # Сохраняем как .ico
    images[0].save(path, format="ICO", sizes=[(im.width, im.height) for im in images])
    return path


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(base, "icon.ico")
    generate_icon(icon_path)
    print(f"Icon saved: {icon_path}")
