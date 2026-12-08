# -*- coding: utf-8 -*-
"""L3 比对（指导 §9.2，在 VM 里跑）：RKNN 模拟器 vs 板端 npz。

比的是"同一份 .rknn、同一批图、两个宿主"的实现差异，
所以两侧都吃 uint8 NHWC 原图，mean/std 由模型内部完成。
"""
import argparse
import os

import cv2
import numpy as np
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]


def align_shape(a, ref):
    """把 NHWC 的板端输出转成与模拟器一致的 NCHW。"""
    if a.shape == ref.shape:
        return a
    if a.ndim == 4 and a.shape[0] == ref.shape[0]:
        if a.shape[1] == ref.shape[1]:
            return a
        if a.shape[3] == ref.shape[1]:
            return a.transpose(0, 3, 1, 2)
    raise ValueError(f"输出形状无法对齐: board={a.shape} sim={ref.shape}")


def cosine(x, y):
    x = x.reshape(-1).astype(np.float64)
    y = y.reshape(-1).astype(np.float64)
    nx, ny = np.linalg.norm(x), np.linalg.norm(y)
    if nx == 0 or ny == 0:
        return 1.0 if nx == ny else 0.0
    return float(x @ y / (nx * ny))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--board", required=True, help="板端产出的 npz")
    ap.add_argument("--list", required=True, help="与板端同一份图片清单")
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    files = [ln.strip() for ln in open(args.list, encoding="utf-8") if ln.strip()]
    if args.limit:
        files = files[: args.limit]
    print(f"[info] {len(files)} 张  size={args.size}")

    # ---- 模拟器一侧 ----
    rk = RKNN(verbose=False)
    assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                     optimization_level=3, compress_weight=True, single_core_mode=False) == 0
    assert rk.load_onnx(model=args.onnx) == 0
    assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0

    sim = None
    for i, p in enumerate(files):
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None:
            raise IOError(p)
        x = np.ascontiguousarray(img[:, :, ::-1])[None]   # BGR->RGB, uint8 NHWC
        outs = rk.inference(inputs=[x], data_format="nhwc")
        if sim is None:
            sim = [np.zeros((len(files),) + np.asarray(o).shape, np.float32) for o in outs]
        for j, o in enumerate(outs):
            sim[j][i] = np.asarray(o).reshape(sim[j][i].shape)
    rk.release()

    # ---- 板端一侧 ----
    d = np.load(args.board)
    keys = sorted(d.files, key=lambda k: int(k.replace("out", "")))
    board = [d[k] for k in keys]
    if len(board) != len(sim):
        raise SystemExit(f"输出个数不一致: board={len(board)} sim={len(sim)}")

    print("\n" + "=" * 52)
    print(f"{'输出':<8}{'cosine':<16}{'max|Δ|':<16}{'mean|Δ|'}")
    worst = 1.0
    for j, (b, s) in enumerate(zip(board, sim)):
        b = align_shape(b, s)
        cs, ma, mm = [], [], []
        for k in range(len(files)):
            cs.append(cosine(b[k], s[k]))
            diff = np.abs(b[k].astype(np.float64) - s[k].astype(np.float64))
            ma.append(diff.max())
            mm.append(diff.mean())
        c = float(np.min(cs))
        worst = min(worst, c)
        print(f"out{j:<5}{c:<16.8f}{max(ma):<16.3e}{float(np.mean(mm)):.3e}")
    print("=" * 52)
    print(f"最差 cosine = {worst:.8f}")
    print("结论：" + ("通过（≥0.9999）" if worst >= 0.9999 else "不通过，按 §9.2 的排查顺序逐项查"))


if __name__ == "__main__":
    main()
