#!/usr/bin/env python3
"""Шим realesrgan-ncnn-vulkan на PyTorch CUDA (RRDBNet), без Vulkan.

Интерфейс: -i <indir|png> -o <outdir|png> -n <model> -s <scale> [-m dir] [-f png]
Пишет <stem>_x{scale}.png точно как ncnn-сборка.
"""
import os
import sys

import numpy as np
import cv2
import torch

sys.path.insert(0, "/opt/Practical-RIFE")  # не нужен, но единый путь


class ResidualDenseBlock(torch.nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        def c(i, o):
            return torch.nn.Conv2d(i, o, 3, 1, 1)
        self.conv1 = c(nf, gc); self.conv2 = c(nf + gc, gc)
        self.conv3 = c(nf + 2 * gc, gc); self.conv4 = c(nf + 3 * gc, gc)
        self.conv5 = c(nf + 4 * gc, nf)

    def forward(self, x):
        x1 = torch.nn.functional.leaky_relu(self.conv1(x), 0.2)
        x2 = torch.nn.functional.leaky_relu(
            self.conv2(torch.cat((x, x1), 1)), 0.2)
        x3 = torch.nn.functional.leaky_relu(
            self.conv3(torch.cat((x, x1, x2), 1)), 0.2)
        x4 = torch.nn.functional.leaky_relu(
            self.conv4(torch.cat((x, x1, x2, x3), 1)), 0.2)
        x5 = torch.nn.functional.leaky_relu(
            self.conv5(torch.cat((x, x1, x2, x3, x4), 1)), 0.2)
        return x5 * 0.2 + x


class RRDB(torch.nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.rdb1 = ResidualDenseBlock(nf, gc)
        self.rdb2 = ResidualDenseBlock(nf, gc)
        self.rdb3 = ResidualDenseBlock(nf, gc)

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(torch.nn.Module):
    def __init__(self, nf=64, nb=6, gc=32):
        super().__init__()
        self.conv_first = torch.nn.Conv2d(3, nf, 3, 1, 1)
        self.body = torch.nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = torch.nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = torch.nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = torch.nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = torch.nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = torch.nn.Conv2d(nf, 3, 3, 1, 1)

    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.conv_up1(torch.nn.functional.interpolate(
            feat, scale_factor=2, mode="nearest"))
        feat = torch.nn.functional.leaky_relu(feat, 0.2)
        feat = self.conv_up2(torch.nn.functional.interpolate(
            feat, scale_factor=2, mode="nearest"))
        return self.conv_last(torch.nn.functional.leaky_relu(
            self.conv_hr(feat), 0.2))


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
def upscale(img, model, tile=384, pad=32):
    h, w, _ = img.shape
    out = np.zeros((h * 4, w * 4, 3), np.uint8)
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(h, y + tile + pad), min(w, x + tile + pad)
            t = (torch.from_numpy(img[y0:y1, x0:x1].transpose(2, 0, 1))
                 .float().div_(255).cuda())
            o = (model(t.unsqueeze(0)).clamp_(0, 1).squeeze(0).cpu().numpy()
                 .transpose(1, 2, 0) * 255).astype(np.uint8)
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
    pth_map = {
        "realesrgan-x4plus": ("RealESRGAN_x4plus.pth", 23),
        "realesr-animevideov3": ("RealESRGAN_x4plus_anime_6B.pth", 6),
        "realesr-animevideov3-x2": ("RealESRGAN_x4plus_anime_6B.pth", 6),
    }
    fname, nb = pth_map.get(model_name,
                            ("RealESRGAN_x4plus_anime_6B.pth", 6))
    pth = os.path.join(mdir, fname)
    if not os.path.exists(pth):
        sys.stderr.write("нет весов " + pth + "\n")
        return 2
    m = RRDBNet(nb=nb)
    sd = torch.load(pth, map_location="cpu", weights_only=False)
    for key in ("params_ema", "params"):
        if isinstance(sd, dict) and key in sd:
            sd = sd[key]
            break
    sd = {(k[7:] if k.startswith("module.") else k): v
          for k, v in sd.items()}
    m.load_state_dict(sd)
    m.eval().cuda()

    os.makedirs(outdir, exist_ok=True)
    if os.path.isfile(indir):
        files = [os.path.basename(indir)]
        indir = os.path.dirname(indir)
    else:
        files = [f for f in sorted(os.listdir(indir))
                 if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))]
    for f in files:
        stem = os.path.splitext(f)[0]
        img = cv2.imread(os.path.join(indir, f), cv2.IMREAD_COLOR)
        if img is None:
            continue
        x4 = upscale(img, m)
        if scale == 4:
            res = x4
        elif scale == 2:
            res = cv2.resize(x4, (x4.shape[1] // 2, x4.shape[0] // 2),
                             interpolation=cv2.INTER_AREA)
        else:
            res = cv2.resize(x4, (x4.shape[1] // 4, x4.shape[0] // 4),
                             interpolation=cv2.INTER_AREA)
        # ncnn-сборка xinntao кладёт файлы с ТЕМИ ЖЕ именами, что вход
        cv2.imwrite(os.path.join(outdir, stem + ".png"), res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
