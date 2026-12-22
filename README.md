# Video Recompress

Video compression GUI tool with tkinter interface and ffmpeg backend. Supports batch processing, presets, and real-time preview.

## Setup

1. Install FFmpeg:
   - **Windows**: Download from https://ffmpeg.org/download.html and add to PATH
   - **macOS**: `brew install ffmpeg`
   - **Linux**: `sudo apt install ffmpeg`

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Run:
   ```bash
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
