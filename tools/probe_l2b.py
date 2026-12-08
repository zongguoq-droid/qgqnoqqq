# -*- coding: utf-8 -*-
"""L2 深挖：打印 ONNX 与 RKNN 输出的统计量与元素片段，判断是归一化没生效还是通道错位。"""
import argparse

import cv2
import numpy as np
import onnxruntime as ort
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]
M = np.array(MEANS[0], np.float32)
S = np.array(STD[0], np.float32)
NAMES = ["reg_0", "objcls_0", "reg_1", "objcls_1", "reg_2", "objcls_2"]


def cos(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def to_nchw(a):
    a = np.asarray(a, np.float32)
    if a.ndim == 4 and a.shape[-1] in (2, 4) and a.shape[1] not in (2, 4):
        return a.transpose(0, 3, 1, 2)
    return a


def stat(name, a):
    a = np.asarray(a, np.float32)
    print(f"  {name:9s} shape={a.shape} min={a.min():9.4f} max={a.max():9.4f} "
          f"mean={a.mean():9.4f} std={a.std():9.4f}")
    flat = a.reshape(-1)
    print(f"            前8个: {np.round(flat[:8], 5)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--size", type=int, required=True)
    args = ap.parse_args()

    raw = cv2.imread(args.img, cv2.IMREAD_COLOR)
    rgb = np.ascontiguousarray(raw[:, :, ::-1])
    print(f"图: {rgb.shape}  uint8 范围 [{rgb.min()}, {rgb.max()}]  mean={rgb.mean():.2f}")

    xr = ((rgb.astype(np.float32) - M) / S).transpose(2, 0, 1)[None]
    print(f"ONNX 输入: min={xr.min():.3f} max={xr.max():.3f} mean={xr.mean():.3f}\n")

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    ref = [np.asarray(o, np.float32) for o in sess.run(None, {sess.get_inputs()[0].name: xr})]

    rk = RKNN(verbose=False)
    assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                     optimization_level=3, compress_weight=True, single_core_mode=False) == 0
    assert rk.load_onnx(model=args.onnx) == 0
    assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0

    outs = [to_nchw(o) for o in rk.inference(inputs=[rgb[None]], data_format="nhwc")]
    mp = {(o.shape[1], o.shape[2], o.shape[3]): o for o in outs}
    got = [mp[(o.shape[1], o.shape[2], o.shape[3])] for o in ref]

    print("=== ONNX ===")
    for n, o in zip(NAMES, ref):
        stat(n, o)
    print("\n=== RKNN ===")
    for n, o in zip(NAMES, got):
        stat(n, o)

    print("\n=== 逐通道均值（objcls，看是否 [obj,cls] 被调换） ===")
    for i in (1, 3, 5):
        r, g = ref[i][0], got[i][0]
        print(f"{NAMES[i]:9s} ONNX c0={r[0].mean():.4f} c1={r[1].mean():.4f} | "
              f"RKNN c0={g[0].mean():.4f} c1={g[1].mean():.4f}")

    print("\n=== 通道/空间假设检验（reg_0） ===")
    r, g = ref[0][0], got[0][0]
    print(f"  原样        cos={cos(r, g):.6f}")
    print(f"  通道翻转    cos={cos(r[::-1], g):.6f}")
    print(f"  空间转置    cos={cos(r.transpose(1, 2, 0), g):.6f}")
    print(f"  上下翻转    cos={cos(r[:, ::-1, :], g):.6f}")
    print(f"  左右翻转    cos={cos(r[:, :, ::-1], g):.6f}")

    rk.release()


if __name__ == "__main__":
    main()
