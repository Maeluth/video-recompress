# |\T/| Video Toolkit

A toolbox for video, images and audio: dozens of standalone operations,
ready-made presets, and a local advisor that inspects a file and prescribes
an editable recipe — no paid AI services required. Everything runs on your
machine (FFmpeg + lightweight neural engines), everything is open.

## What it does

**Video**
- compression (GPU/CPU presets), trim, concat, filters, convert, stabilize,
  geometry, chroma key, watermarks, subtitles, GIF, batch & queue
- neural restoration: frame interpolation (RIFE) with motion-aware easing
  (keyframe splines, hold compaction), neural upscaling (Real-ESRGAN) with
  original-detail blending, TTA anti-flicker for AI-generated clips,
  dead-hold-to-drift pass, deband / deflicker / auto-crop / color ops

**Images**
- single-image neural enhance with detail blend, line cleanup (no upscaling),
  scan pipeline: border crop, levels, adaptive binarization (Otsu + backlight
  removal)
- text-to-image generation and reference-based variations
  (stable-diffusion.cpp, Vulkan/CUDA — ~30 s for 512² on an integrated GPU)

**Audio**
- two-pass EBU loudness normalization (target in LUFS, verified −48 → −16.04),
  denoise, declip, EQ presets — video stream is never re-encoded

**Recipes** — any chain of operations across all three domains is one file:
`prompt → image → upscale → cleanup` or `interpolate → upscale → loudness`.
Built-in catalog included; user recipes override by name. Same recipe runs
from GUI, CLI or a JSON file.

**Advisor** — measures the source (frame rate, holds, AI-generation
signature, flatness, sharpness, noise, black bars, loudness) and writes an
editable recipe with plain-language explanations. A good source gets an
empty recipe: the best processing is the one you don't need.

## Quick start

Download `VideoToolkit.exe` from Releases, keep the `ai_engines` folder next
to it (or download engines via the buttons in the UI). Russian interface,
two modes: simple / developer. Drag & drop supported.

FFmpeg is the only hard dependency (bundled in releases).

## From source

```bash
pip install -r requirements.txt
python recompress_gui.py        # GUI
python recompress_cli.py --help # CLI
```

Every operation has three entry points (GUI / CLI / recipe):

```bash
python recompress_cli.py op list
python recompress_cli.py op image_clean in.png
python recompress_cli.py op audio_normalize film.mp4 --lufs -16
python recompress_cli.py op image_levels C:\pics      # folder batch
python recompress_cli.py prescribe video.mp4          # advisor -> recipe.json
python recompress_cli.py apply recipe.json in.mp4 out.mp4
```

## Repository layout

- `videotools/` — engine modules: ops registry, advisor, neural pipeline,
  image/audio ops, recipes
- `recompress_gui.py`, `recompress_cli.py` — the two frontends
- `gpu/` — rented-GPU playbooks (CUDA wrappers/shims for 4090 sessions),
  findings from real sessions
- `DESIGN.md` — toolbox laws (operation = file in / file out, free
  composition, do-no-harm) · `ROADMAP.md` — next waves of operations ·
  `DEVNOTES.md` — traps we already stepped on

## License & credits

Maeluth. Engines remain their own projects, pulled as separate files:
FFmpeg (LGPL/GPL), Real-ESRGAN (BSD-3), RIFE (BSD-3),
stable-diffusion.cpp (MIT).
