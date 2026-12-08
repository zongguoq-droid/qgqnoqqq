# -*- coding: utf-8 -*-
"""板端 L3 对齐（指导 §9.2）：把对齐图集跑出 6 个原始输出，存 npz 给 PC 比对。

与 PC 侧 preprocess / sim_align.py 严格同口径：
  - 输入 uint8 NHWC（data_format="nhwc"）
  - BGR -> RGB 在 CPU 侧完成
  - mean/std 已经写进 .rknn 的 config，板端不要再做归一化

用法（板端）：
  python3 board_align.py --rknn /home/elf/mot_board/models/yolox_s_mot17_fp.rknn \
      --list /home/elf/mot_board/align/list_640.txt --size 640 \
      --out /home/elf/mot_board/align/board_s_fp.npz
"""
import argparse
import os

import cv2
import numpy as np
from rknnlite.api import RKNNLite

PAD = 114


def preprocess(path, size):
    img = cv2.imread(path, cv2.IMREAD_COLOR)      # BGR
    if img is None:
        raise IOError(f"读不到: {path}")
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)               # int 截断，不是 round
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), PAD, dtype=np.uint8)
    out[:nh, :nw] = resized
    return np.ascontiguousarray(out[:, :, ::-1])  # BGR -> RGB


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rknn", required=True)
    ap.add_argument("--list", required=True, help="每行一个图片绝对路径")
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--core", default="0_1_2", help="NPU 核掩码：0_1_2 / 0 / ALL")
    args = ap.parse_args()

    files = [ln.strip() for ln in open(args.list, encoding="utf-8") if ln.strip()]
    if not files:
        raise SystemExit("清单为空")
    print(f"[info] {len(files)} 张  size={args.size}")

    rk = RKNNLite()
    assert rk.load_rknn(args.rknn) == 0, "load_rknn 失败（确认 Lite2 是 2.3.2）"
    mask = getattr(RKNNLite, f"NPU_CORE_{args.core}")
    assert rk.init_runtime(core_mask=mask) == 0, "init_runtime 失败"

    packed = None
    for i, p in enumerate(files):
        x = preprocess(p, args.size)[None]        # [1,H,W,C] uint8
        outs = rk.inference(inputs=[x], data_format="nhwc")
        if outs is None:
            raise RuntimeError(f"推理返回空: {p}")
        if packed is None:
            print("[info] 输出布局:", [tuple(o.shape) for o in outs])
            packed = [np.zeros((len(files),) + o.shape, o.dtype) for o in outs]
        for j, o in enumerate(outs):
            packed[j][i] = o
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{len(files)}")

    np.savez_compressed(args.out, **{f"out{j}": a for j, a in enumerate(packed)})
    print(f"saved: {args.out}  {os.path.getsize(args.out) / 1e6:.2f} MB")
    rk.release()


if __name__ == "__main__":
    main()
