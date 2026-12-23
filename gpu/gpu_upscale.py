#!/usr/bin/env python3
"""CUDA Real-ESRGAN (RRDBNet, веса RealESRGAN_x4plus_anime_6B) — точно как basicsr.
gpu_upscale.py <in.mp4> <out.mp4> <fps> <deliver_scale>  (1=нативный размер, 2=x2)"""
import os, sys, time, subprocess, shutil
import numpy as np
import torch, torch.nn as nn, torch.nn.functional as F
from PIL import Image
DEV = "cuda"

class ResidualDenseBlock(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        def c(i, o): return nn.Conv2d(i, o, 3, 1, 1)
        self.conv1 = c(nf, gc); self.conv2 = c(nf + gc, gc)
        self.conv3 = c(nf + 2 * gc, gc); self.conv4 = c(nf + 3 * gc, gc)
        self.conv5 = c(nf + 4 * gc, nf)
    def forward(self, x):
        x1 = F.leaky_relu(self.conv1(x), 0.2)
        x2 = F.leaky_relu(self.conv2(torch.cat((x, x1), 1)), 0.2)
        x3 = F.leaky_relu(self.conv3(torch.cat((x, x1, x2), 1)), 0.2)
        x4 = F.leaky_relu(self.conv4(torch.cat((x, x1, x2, x3), 1)), 0.2)
        x5 = F.leaky_relu(self.conv5(torch.cat((x, x1, x2, x3, x4), 1)), 0.2)
        return x5 * 0.2 + x

class RRDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.rdb1 = ResidualDenseBlock(nf, gc)
        self.rdb2 = ResidualDenseBlock(nf, gc)
        self.rdb3 = ResidualDenseBlock(nf, gc)
    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x

class RRDBNet(nn.Module):
    def __init__(self, in_ch=3, out_ch=3, nf=64, nb=6, gc=32, scale=4):
        super().__init__()
        self.scale = scale
        self.conv_first = nn.Conv2d(in_ch, nf, 3, 1, 1)
        self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, out_ch, 3, 1, 1)
    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.conv_up1(F.interpolate(feat, scale_factor=2, mode='nearest'))
        feat = F.leaky_relu(feat, 0.2)
        feat = self.conv_up2(F.interpolate(feat, scale_factor=2, mode='nearest'))
        return self.conv_last(F.leaky_relu(self.conv_hr(feat), 0.2))

def load(pth, nb):
    m = RRDBNet(nb=nb)
    sd = torch.load(pth, map_location="cpu", weights_only=False)
    for k in ("params_ema", "params_ema", "params"):
        if isinstance(sd, dict) and k in sd: sd = sd[k]; break
    if isinstance(sd, dict) and "params" in sd: sd = sd["params"]
    sd = {(k[7:] if k.startswith("module.") else k): v for k, v in sd.items()}
    m.load_state_dict(sd)   # strict: любая нестыковка архитектуры упадёт явно
    return m.eval().to(DEV)

@torch.no_grad()
def upscale(img, model, tile=320, pad=24, scale=4):
    h, w, _ = img.shape
    out = np.zeros((h * scale, w * scale, 3), np.uint8)
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(h, y + tile + pad), min(w, x + tile + pad)
            t = torch.from_numpy(img[y0:y1, x0:x1].transpose(2, 0, 1)).float().div_(255)
            o = (model(t.unsqueeze(0).to(DEV)).clamp_(0, 1).squeeze(0).cpu().numpy()
                 .transpose(1, 2, 0) * 255).astype(np.uint8)
            cy, cx = (y - y0) * scale, (x - x0) * scale
            bh, bw = min(tile, h - y) * scale, min(tile, w - x) * scale
            out[y*scale:y*scale+bh, x*scale:x*scale+bw] = o[cy:cy+bh, cx:cx+bw]
    return out

def main():
    src, dst, fps, ds = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    nb = int(os.environ.get("RRDB_NB", "23"))
    pth = os.path.expanduser(os.environ.get("RRDB_PTH", "~/vt/models/RealESRGAN_x4plus_anime_6B.pth"))
    ff = shutil.which("ffmpeg")
    wd = "/tmp/u" + os.path.basename(dst).replace('.', '_')
    shutil.rmtree(wd, ignore_errors=True); os.makedirs(wd + "/in"); os.makedirs(wd + "/x4")
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
                    "-fps_mode", "passthrough", wd + "/in/f%04d.png"], check=True)
    frames = sorted(os.listdir(wd + "/in"))
    model = load(pth, nb)
    print("model loaded:", os.path.basename(pth), f"nb={nb}", flush=True)
    t0 = time.time()
    for i, fn in enumerate(frames):
        im = np.array(Image.open(wd + "/in/" + fn).convert("RGB"))
        Image.fromarray(upscale(im, model)).save(wd + f"/x4/{fn}")
        if (i + 1) % 20 == 0 or i + 1 == len(frames):
            print(f"  {i+1}/{len(frames)} {time.time()-t0:.1f}s", flush=True)
    dt = time.time() - t0
    vw, vh = Image.open(wd + "/x4/" + frames[0]).size
    dw, dh = int(round(vw / 4 * ds)), int(round(vh / 4 * ds))
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-framerate", f"{fps}",
                    "-i", wd + "/x4/f%04d.png", "-vf", f"scale={dw}:{dh}:flags=lanczos",
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                    "-pix_fmt", "yuv420p", dst], check=True)
    print(f"UPSCALE DONE: {len(frames)} за {dt:.1f}s ({dt/len(frames):.2f}s/кадр) -> {dw}x{dh}")
    shutil.rmtree(wd, ignore_errors=True)

if __name__ == "__main__":
    main()
