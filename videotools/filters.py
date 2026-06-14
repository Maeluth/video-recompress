"""Фильтры: denoise, sharpen, color correction."""

import os
import subprocess
from .compress import compress as _compress


def apply_filters(input_path, output_path=None, denoise="off", sharpen="off",
                  brightness=None, contrast=None, saturation=None,
                  preset="balanced", encoder="auto",
                  progress_callback=None, cancel_check=None):
    """
    Применяет видеофильтры и сжимает.

    denoise:  "off" / "light" / "medium" / "strong"
    sharpen:  "off" / "light" / "medium" / "strong"
    brightness: -1.0 до 1.0 (0 = без изменений)
    contrast:   0.5 до 2.0 (1.0 = без изменений)
    saturation: 0.0 до 3.0 (1.0 = без изменений)
    """
    filters = []

    # Denoise: hqdn3d (high quality denoise 3d)
    dn_map = {
        "light":  "hqdn3d=2:1:3:3",
        "medium": "hqdn3d=4:2:6:4",
        "strong": "hqdn3d=8:4:12:6",
    }
    if denoise in dn_map:
        filters.append(dn_map[denoise])

    # Sharpen: unsharp
    sh_map = {
        "light":  "unsharp=3:3:0.5:3:3:0.5",
        "medium": "unsharp=5:5:0.8:5:5:0.8",
        "strong": "unsharp=7:7:1.0:7:7:1.0",
    }
    if sharpen in sh_map:
        filters.append(sh_map[sharpen])

    # Color
    color_parts = []
    if brightness is not None and brightness != 0:
        color_parts.append(f"brightness={brightness}")
    if contrast is not None and contrast != 1.0 and contrast != 1:
        color_parts.append(f"contrast={contrast}")
    if saturation is not None and saturation != 1.0 and saturation != 1:
        color_parts.append(f"saturation={saturation}")
    if color_parts:
        filters.append("eq=" + ":".join(color_parts))

    vf = ",".join(filters) if filters else None

    return _compress(
        input_path, preset=preset, encoder=encoder,
        output_path=output_path, vf=vf,
        progress_callback=progress_callback, cancel_check=cancel_check,
    )
