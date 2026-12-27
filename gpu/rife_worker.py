#!/usr/bin/env python3
"""RIFE torch worker (v4.25 zip): сокет-демон 127.0.0.1:8321.

Протокол: строка JSON {"i0","i1","o","t","tta"} -> {"ok":...}.
"""
import json
import socket
import sys
import threading

sys.path.insert(0, "/opt/Practical-RIFE")
sys.path.insert(0, "/opt/Practical-RIFE/train_log")

import numpy as np
import cv2
import torch
from RIFE_HDv3 import Model


def to_tensor(img):
    h, w = img.shape[:2]
    nh = h + (-h % 64)
    nw = w + (-w % 64)
    if nh != h or nw != w:
        img = cv2.copyMakeBorder(img, 0, nh - h, 0, nw - w, cv2.BORDER_REFLECT)
    t = torch.from_numpy(img.astype(np.float32) / 255.0)
    return t.permute(2, 0, 1).unsqueeze(0).cuda(), (h, w)


class Rife:
    def __init__(self):
        self.m = Model(local_rank=-1)
        self.m.load_model("/opt/Practical-RIFE/train_log", rank=-1)
        self.m.eval()
        self.lock = threading.Lock()

    @torch.no_grad()
    def _infer(self, a, b, t):
        return self.m.inference(a, b, timestep=t, scale=1.0)

    def pair(self, i0, i1, o, t=0.5, tta=False):
        im0 = cv2.imread(i0, cv2.IMREAD_COLOR)
        im1 = cv2.imread(i1, cv2.IMREAD_COLOR)
        if im0 is None or im1 is None:
            raise RuntimeError("read fail: %s %s" % (i0, i1))
        a, hw = to_tensor(im0)
        b, _ = to_tensor(im1)
        with self.lock:
            out = self._infer(a, b, t)
            if tta:
                af = torch.flip(a, dims=[3])
                bf = torch.flip(b, dims=[3])
                outf = torch.flip(self._infer(af, bf, t), dims=[3])
                out = (out + outf) / 2.0
        img = out.squeeze(0).permute(1, 2, 0).clamp_(0, 1)
        img = (img.cpu().numpy() * 255.0 + 0.5).astype(np.uint8)[:hw[0], :hw[1]]
        cv2.imwrite(o, img)


def main():
    rife = Rife()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 8321))
    srv.listen(8)
    sys.stderr.write("RIFE-WORKER READY\n")
    sys.stderr.flush()
    while True:
        c, _ = srv.accept()
        with c:
            buf = b""
            while b"\n" not in buf:
                d = c.recv(4096)
                if not d:
                    break
                buf += d
            if not buf:
                continue
            try:
                req = json.loads(buf.split(b"\n", 1)[0].decode())
                rife.pair(req["i0"], req["i1"], req["o"],
                          float(req.get("t", 0.5)), bool(req.get("tta")))
                c.sendall(b'{"ok":true}\n')
            except Exception as e:
                c.sendall(json.dumps(
                    {"ok": False, "err": str(e)[:200]}).encode() + b"\n")


if __name__ == "__main__":
    main()
