#!/usr/bin/env python3
"""Шим realesrgan-ncnn-vulkan -> CUDA. Две модели как в оригинале:
  realesr-animevideov3 -> SRVGGNetCompact (2.5MB, резкие аниме-линии)
  realesrgan-x4plus    -> RRDBNet  (gpu_upscale.py)
Папка-режим, выходные имена = входные (как ncnn)."""
import os
import sys

sys.path.insert(0, os.environ.get("UPG_DIR", "/root/vt/gpu"))
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
import gpu_upscale as U


class SRVGGNetCompact(nn.Module):
    """basicsr SRVGGNetCompact (он же animevideov3): conv+prelu *N,
    pixelshuffle + nearest-residual."""
    def __init__(self, num_feat=64, num_conv=16, upscale=4):
        super().__init__()
        self.upscale = upscale
        self.body = nn.ModuleList()
        self.body.append(nn.Conv2d(3, num_feat, 3, 1, 1))
        self.body.append(nn.PReLU(num_feat))
        for _ in range(num_conv):
            self.body.append(nn.Conv2d(num_feat, num_feat, 3, 1, 1))
            self.body.append(nn.PReLU(num_feat))
        self.body.append(nn.Conv2d(num_feat, 3 * upscale * upscale, 3, 1, 1))
        self.upsampler = nn.PixelShuffle(upscale)

    def forward(self, x):
        out = x
        for v in self.body:
            out = v(out)
        out = self.upsampler(out)
        base = F.interpolate(x, scale_factor=self.upscale, mode="nearest")
        return out + base


def parse(argv):
    kv = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-i", "-o", "-n", "-s", "-m", "-f", "-t", "-g"):
            kv[a] = argv[i + 1]
            i += 2
        else:
            i += 1
    return kv


@torch.no_grad()
def run_srvgg(rgb, model, tile=512, pad=16):
    h, w, _ = rgb.shape
    out = np.zeros((h * 4, w * 4, 3), np.uint8)
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(h, y + tile + pad), min(w, x + tile + pad)
            t = torch.from_numpy(rgb[y0:y1, x0:x1].copy().transpose(2, 0, 1))
            t = t.float().div_(255).unsqueeze(0).cuda()
            o = model(t).clamp_(0, 1).squeeze(0).permute(1, 2, 0)
            o = (o.cpu().numpy() * 255 + 0.5).astype(np.uint8)
            cy, cx = (y - y0) * 4, (x - x0) * 4
            bh, bw = min(tile, h - y) * 4, min(tile, w - x) * 4
            out[y*4:y*4+bh, x*4:x*4+bw] = o[cy:cy+bh, cx:cx+bw]
    return out


def main():
    kv = parse(sys.argv[1:])
    indir, outdir = kv["-i"], kv["-o"]
    scale = int(kv.get("-s", "4"))
    model_name = kv.get("-n", "realesr-animevideov3")
    mdir = kv.get("-m", "/opt/ai_engines/esrgan/models")

    if model_name == "realesrgan-x4plus":
        m = U.load(os.path.join(mdir, "RealESRGAN_x4plus.pth"), 23)
        kind = "rrdb"
    else:
        sd = torch.load(os.path.join(mdir, "realesr-animevideov3.pth"),
                        map_location="cpu", weights_only=False)
        sd = sd.get("params_ema", sd.get("params", sd))
        m = SRVGGNetCompact()
        m.load_state_dict(sd)
        m = m.eval().cuda()
        kind = "srv"

    os.makedirs(outdir, exist_ok=True)
    if os.path.isfile(indir):
        files = [os.path.basename(indir)]
        indir = os.path.dirname(indir)
    else:
        files = [f for f in sorted(os.listdir(indir))
                 if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))]
    for f in files:
        stem = os.path.splitext(f)[0]
        im = np.array(Image.open(os.path.join(indir, f)).convert("RGB"))
        if kind == "srv":
            x4 = run_srvgg(im, m)
        else:
            x4 = U.upscale(im, m, tile=320, pad=24, scale=4)
        if scale == 4:
            res = x4
        elif scale == 2:
            res = np.asarray(Image.fromarray(x4).resize(
                (x4.shape[1] // 2, x4.shape[0] // 2), Image.LANCZOS))
        else:
            res = np.asarray(Image.fromarray(x4).resize(
                (x4.shape[1] // 4, x4.shape[0] // 4), Image.LANCZOS))
        Image.fromarray(res).save(os.path.join(outdir, stem + ".png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
