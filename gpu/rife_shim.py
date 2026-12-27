#!/usr/bin/env python3
"""Шим rife-ncnn-vulkan -> локальный torch-worker (сокет 8321).

Принимает те же флаги, что ai_tools.rife_pair:
  -0 <img> -1 <img> -o <img> -f png -s <t> [-z] [-m <dir>]
"""
import json
import os
import socket
import sys


def parse(argv):
    kv = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-0", "-1", "-o", "-m", "-f", "-s"):
            kv[a] = argv[i + 1]
            i += 2
        elif a == "-z":
            kv["-z"] = True
            i += 1
        else:
            i += 1
    return kv


def main():
    kv = parse(sys.argv[1:])
    need = ("-0", "-1", "-o")
    if not all(k in kv for k in need):
        sys.stderr.write("usage: -0 -1 -o [-s t] [-z]\n")
        return 2
    t = kv.get("-s", "0.5")
    try:
        t = float(t.replace(",", "."))
    except ValueError:
        t = 0.5
    req = {"i0": os.path.abspath(kv["-0"]),
           "i1": os.path.abspath(kv["-1"]),
           "o": os.path.abspath(kv["-o"]),
           "t": t, "tta": "-z" in kv}
    s = socket.create_connection(("127.0.0.1", 8321), timeout=600)
    with s:
        s.sendall((json.dumps(req) + "\n").encode())
        data = s.recv(4096)
    resp = json.loads(data.decode() or "{}")
    if resp.get("ok"):
        return 0
    sys.stderr.write(resp.get("err", "worker error") + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
