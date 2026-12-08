# -*- coding: utf-8 -*-
"""生成 L2/L3 共用的对齐图集：50 张，416 与 640 各一套。

输出（共享目录，VM 里可见）：
    D:\\毕设\\03-毕设-实验数据与产出\\work\\align\\images_416\\<序列>_<帧号>.jpg
    D:\\毕设\\03-毕设-实验数据与产出\\work\\align\\images_640\\<序列>_<帧号>.jpg
    D:\\毕设\\03-毕设-实验数据与产出\\work\\align\\list_416.txt   每行一张，VM 绝对路径
    D:\\毕设\\03-毕设-实验数据与产出\\work\\align\\list_640.txt
    D:\\毕设\\03-毕设-实验数据与产出\\work\\align\\frames.txt     序列名,帧号,原图路径（板端 dump 用）

在 yolox 环境跑：
    python D:\\毕设\\03-毕设-实验数据与产出\\work\\tools\\build_align_set.py --n 50
"""
import argparse
import glob
import os

import cv2
import numpy as np

MEANS = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def imread_unicode(path):
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite_unicode(path, img_rgb):
    """img_rgb 是 RGB 数组；cv2.imencode 按 BGR 解释，所以存盘前要翻回来。"""
    ext = os.path.splitext(path)[1] or ".jpg"
    ok, buf = cv2.imencode(ext, np.ascontiguousarray(img_rgb[:, :, ::-1]))
    if not ok:
        raise IOError(f"imencode 失败: {path}")
    buf.tofile(path)          # 中文路径必须走 tofile


def preprocess(img_bgr, size, pad=114):
    h, w = img_bgr.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), pad, dtype=np.uint8)
    out[:nh, :nw] = resized
    return np.ascontiguousarray(out[:, :, ::-1])       # RGB


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot\test")
    ap.add_argument("--out", default=r"D:\毕设\03-毕设-实验数据与产出\work\align")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--vm-dir", default="/home/elf/mot_rknn/align")
    args = ap.parse_args()

    seqs = []
    for seq in sorted(os.listdir(args.root)):
        d = os.path.join(args.root, seq, "img1")
        if os.path.isdir(d):
            pics = sorted(glob.glob(os.path.join(d, "*.jpg")))
            if pics:
                seqs.append((seq, pics))

    picked = []
    per = args.n // len(seqs) if seqs else 0
    extra = args.n % len(seqs) if seqs else 0
    for si, (seq, pics) in enumerate(seqs):
        k = per + (1 if si < extra else 0)
        if k <= 0:
            continue
        step = max(len(pics) // (k + 1), 1)
        for j in range(k):
            idx = min(step * (j + 1), len(pics) - 1)
            picked.append((seq, pics[idx]))

    print(f"选中 {len(picked)} 张，来自 {len(seqs)} 个序列")

    for size in (416, 640):
        os.makedirs(os.path.join(args.out, f"images_{size}"), exist_ok=True)

    lines = {416: [], 640: []}
    frames = []
    for seq, p in picked:
        img = imread_unicode(p)
        if img is None:
            print(f"[skip] 读不出: {p}")
            continue
        stem = f"{seq}_{os.path.splitext(os.path.basename(p))[0]}"
        for size in (416, 640):
            lb = preprocess(img, size)
            rel = f"images_{size}/{stem}.png"          # PNG 无损，保证逐像素可复现
            imwrite_unicode(os.path.join(args.out, rel), lb)
            lines[size].append(f"{args.vm_dir}/{rel}")
        frames.append(f"{seq},{os.path.splitext(os.path.basename(p))[0]},{p}")

    for size in (416, 640):
        with open(os.path.join(args.out, f"list_{size}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines[size]) + "\n")
        d = os.path.join(args.out, f"images_{size}")
        n = len(os.listdir(d))
        print(f"images_{size}: {n} 张  list_{size}.txt: {len(lines[size])} 行")

    with open(os.path.join(args.out, "frames.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(frames) + "\n")
    print(f"frames.txt: {len(frames)} 行")


if __name__ == "__main__":
    main()
