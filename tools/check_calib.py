# -*- coding: utf-8 -*-
"""校准集校验（指导 §6.4）：shape 正确 + 与 preprocess 逐像素一致（max|Δ| 必须为 0）。

注意存盘约定：imwrite_unicode 存的是 RGB 数组，cv2.imread 读回是 BGR，
所以先 [:, :, ::-1] 翻回 RGB 再与 preprocess 的结果比。
"""
import os
import random
import sys

import cv2
import numpy as np

PAD = 114
ROOTS = [r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot\train", r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot20\train"]
OUT = r"D:\毕设\03-毕设-实验数据与产出\work\calib"


def imread_u(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)


def preprocess(img_bgr, size):
    h, w = img_bgr.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), PAD, dtype=np.uint8)
    out[:nh, :nw] = resized
    return np.ascontiguousarray(out[:, :, ::-1])


def src_path(stem):
    seq, fr = stem.rsplit("_", 1)
    for r in ROOTS:
        p = os.path.join(r, seq, "img1", f"{int(fr):06d}.jpg")
        if os.path.exists(p):
            return p
    return None


bad = 0
random.seed(0)
for size in (416, 640):
    d = os.path.join(OUT, f"imgs_{size}")
    files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
    print(f"imgs_{size}: {len(files)} 张")
    for f in random.sample(files, 5):
        img = imread_u(os.path.join(d, f))
        if img.shape != (size, size, 3):
            print(f"  [FAIL] {f} shape={img.shape}")
            bad += 1
            continue
        p = src_path(os.path.splitext(f)[0])
        if p is None:
            print(f"  [FAIL] 找不到原图: {f}")
            bad += 1
            continue
        ref = preprocess(imread_u(p), size)
        got = img[:, :, ::-1]
        diff = int(np.abs(ref.astype(np.int16) - got.astype(np.int16)).max())
        flag = "OK " if diff == 0 else "BAD"
        print(f"  [{flag}] {f}  max|Δ|={diff}")
        bad += (diff != 0)

print("通过" if bad == 0 else f"失败 {bad} 项")
sys.exit(1 if bad else 0)
