# -*- coding: utf-8 -*-
"""
板端预处理口径一致性验证
把三种候选实现与训练侧 yolox.data.data_augment.preproc 逐元素比对。

用法（yolox 环境，任意目录）：
    set PYTHONPATH=D:\\毕设\\02-毕设-算法与代码\\ByteTrack-main\\ByteTrack-main
    python D:\\毕设\\03-毕设-实验数据与产出\\work\\tools\\check_preproc.py --size 416 --n 8
"""
import argparse
import glob
import os

import cv2
import numpy as np

from yolox.data.data_augment import preproc as yolox_preproc

# 训练 exp 里写死的值（exps/example/mot/yolox_*_mot17.py, yolox_base.py:210）
MEANS = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
PAD = 114


def letterbox_uint8(img_bgr, size):
    """板上实际做法：uint8 letterbox，左上对齐，pad=114。"""
    h, w = img_bgr.shape[:2]
    r = min(size[0] / h, size[1] / w)
    nh, nw = int(h * r), int(w * r)          # 训练侧就是 int() 截断，不是 round
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size[0], size[1], 3), PAD, dtype=np.uint8)
    out[:nh, :nw] = resized
    return out, r


def to_chw(x_bgr_uint8, mode):
    if mode == "BGR_0_255":                  # 旧文档口径（错误假设）
        x = x_bgr_uint8.astype(np.float32)
        return x.transpose(2, 0, 1)
    if mode == "RGB_imagenet":               # 训练侧真实口径
        x = x_bgr_uint8[:, :, ::-1].astype(np.float32) / 255.0
        x = (x - np.array(MEANS, dtype=np.float32)) / np.array(STD, dtype=np.float32)
        return np.ascontiguousarray(x.transpose(2, 0, 1))
    raise ValueError(mode)


def rknn_equiv(x_bgr_uint8):
    """RKNN config(mean=MEANS*255, std=STD*255) 的等价手算形式。"""
    rgb = x_bgr_uint8[:, :, ::-1].astype(np.float32)
    m = np.array(MEANS, dtype=np.float32) * 255.0
    s = np.array(STD, dtype=np.float32) * 255.0
    return np.ascontiguousarray(((rgb - m) / s).transpose(2, 0, 1))


def imread_unicode(path, flags=cv2.IMREAD_COLOR):
    """cv2.imread 不支持中文路径，必须走 fromfile + imdecode。"""
    buf = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(buf, flags)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=416)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--root", default=r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot\test")
    args = ap.parse_args()

    files = []
    for seq in sorted(os.listdir(args.root)):
        d = os.path.join(args.root, seq, "img1")
        if not os.path.isdir(d):
            continue
        pics = sorted(glob.glob(os.path.join(d, "*.jpg")))
        if pics:
            files.append(pics[len(pics) // 2])
    files = files[: args.n]
    print(f"样本 {len(files)} 张  size={args.size}\n")

    hdr = f"{'序列':22s} {'旧口径(BGR/0-255)':>22s} {'新口径(RGB/ImageNet)':>22s} {'RKNN折算':>16s}"
    print(hdr)
    print("-" * len(hdr))

    worst = {"BGR_0_255": 0.0, "RGB_imagenet": 0.0, "rknn": 0.0}
    for p in files:
        img = imread_unicode(p)
        assert img is not None, p
        ref, _ = yolox_preproc(img, (args.size, args.size), MEANS, STD)

        lb, _ = letterbox_uint8(img, (args.size, args.size))
        cand = {
            "BGR_0_255": to_chw(lb, "BGR_0_255"),
            "RGB_imagenet": to_chw(lb, "RGB_imagenet"),
            "rknn": rknn_equiv(lb),
        }
        diffs = {k: float(np.abs(v - ref).max()) for k, v in cand.items()}
        for k in worst:
            worst[k] = max(worst[k], diffs[k])
        print(f"{os.path.basename(os.path.dirname(os.path.dirname(p))):22s}"
              f"{diffs['BGR_0_255']:22.4f}{diffs['RGB_imagenet']:22.2e}{diffs['rknn']:16.2e}")

    print("-" * len(hdr))
    print(f"{'最大绝对误差':22s}{worst['BGR_0_255']:22.4f}"
          f"{worst['RGB_imagenet']:22.2e}{worst['rknn']:16.2e}")
    print()
    ok = worst["RGB_imagenet"] < 1e-5 and worst["rknn"] < 1e-4
    print(f"结论：新口径 {'通过' if ok else '不通过'}"
          f"（判据 逐元素 max|Δ| < 1e-5 / RKNN 折算 < 1e-4）")
    print(f"      旧口径最大偏差 {worst['BGR_0_255']:.3f}，"
          f"相当于输入分布整体偏移，模型必然失准")


if __name__ == "__main__":
    main()
