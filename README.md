# Video Recompress

Video compression GUI tool with tkinter interface and ffmpeg backend. Supports batch processing, presets, and real-time preview.

## Quick Start

```bash
pip install -r requirements.txt
python recompress_app.py
```

## Features

- Tkinter GUI interface
- Batch video compression
- Preset-based encoding (fast/balanced/quality)
- GPU-accelerated pipeline (NVENC, VAAPI)
- Video trimming, filters, watermarks
- Conversion between formats
- Subtitle embedding

## Requirements

- Python 3.10+
- FFmpeg installed and in PATH
- Optional: NVIDIA GPU for hardware acceleration
