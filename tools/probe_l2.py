# -*- coding: utf-8 -*-
"""L2 失败定位：同一张图，用多种输入喂法喂 RKNN 模拟器，看哪种最接近 ONNX。

【已废弃 / 有 bug，勿引用其数值 · 2026-12-08 标注】
  第 48-49 行是 `x = rgb / 255.0` 之后再做 `(x - M) / S`，而 M/S 是 255 尺度的，
  等于双重归一化：参考输入落到约 −2 的量级，与 RKNN 侧（原始 uint8 + config 归一化）不同尺度，
  打印出来的 cosine 差异不能说明任何"喂法优劣"。
  正确写法见 `probe_l2b.py` / `sim_align.py`。本脚本仅作排查留档，结论未被最终数据依赖。

只 build 一次，然后反复 inference，所以几分钟能出结论。
    python probe_l2.py --onnx onnx/yolox_s_mot17_640.onnx --img align/images_640/MOT17-01-FRCNN_000051.jpg --size 640
"""
import argparse
import itertools

import cv2
import numpy as np
import onnxruntime as ort
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]
M = np.array(MEANS[0], np.float32)
S = np.array(STD[0], np.float32)


def cos(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def to_nchw(a):
    a = np.asarray(a, np.float32)
    if a.ndim == 4 and a.shape[-1] in (2, 4) and a.shape[1] not in (2, 4):
        return a.transpose(0, 3, 1, 2)
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--size", type=int, required=True)
    args = ap.parse_args()

    raw = cv2.imread(args.img, cv2.IMREAD_COLOR)     # imread 按 BGR 解释
    assert raw is not None
    rgb = np.ascontiguousarray(raw[:, :, ::-1])
    print(f"img {raw.shape}")

    # ONNX 参考：把图当 RGB 归一化
    xr = rgb.astype(np.float32) / 255.0
    xr = ((xr - M) / S).transpose(2, 0, 1)[None]
    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    ref = [np.asarray(o, np.float32) for o in sess.run(None, {sess.get_inputs()[0].name: xr})]

    rk = RKNN(verbose=False)
    assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                     optimization_level=3, compress_weight=True, single_core_mode=False) == 0
    assert rk.load_onnx(model=args.onnx) == 0
    assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0
    print("build ok\n")

    cand = {
        "nhwc_RGB": (rgb[None], "nhwc"),
        "nhwc_BGR": (np.ascontiguousarray(raw)[None], "nhwc"),
        "nchw_RGB": (np.ascontiguousarray(rgb.transpose(2, 0, 1)[None]), "nchw"),
        "nchw_BGR": (np.ascontiguousarray(raw.transpose(2, 0, 1)[None]), "nchw"),
    }

    print(f"{'喂法':12s}{'out0':>10s}{'out1':>10s}{'out2':>10s}{'out3':>10s}{'out4':>10s}{'out5':>10s}{'min':>10s}")
    best = None
    for name, (arr, fmt) in cand.items():
        try:
            outs = [to_nchw(o) for o in rk.inference(inputs=[arr], data_format=fmt)]
        except Exception as e:
            print(f"{name:12s}  error: {e}")
            continue
        mp = {(o.shape[1], o.shape[2], o.shape[3]): o for o in outs}
        cs = []
        for o in ref:
            k = (o.shape[1], o.shape[2], o.shape[3])
            cs.append(cos(o, mp[k]) if k in mp else float("nan"))
        vals = "".join(f"{c:10.6f}" for c in cs)
        mn = min(cs)
        print(f"{name:12s}{vals}{mn:10.6f}")
        if best is None or mn > best[1]:
            best = (name, mn)

    print(f"\n最佳喂法: {best[0]}  min cosine = {best[1]:.6f}")
    rk.release()


if __name__ == "__main__":
    main()
