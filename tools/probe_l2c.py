# -*- coding: utf-8 -*-
"""定位 L2 偏差：同一份 ONNX，对比不同 optimization_level 下的模拟器输出。

【已废弃 / 有 bug，勿引用其数值 · 2026-12-08 标注】
  第 47-48 行 `x = rgb / 255.0` 之后再 `(x - M) / S`，M/S 是 255 尺度的，
  属于双重归一化，ONNX 参考输出本身就错了（通道翻转是对的，归一化尺度错了）。
  正确写法见 `probe_l2b.py` / `sim_align.py`。本脚本仅作排查留档，结论未被最终数据依赖。

    python probe_l2c.py --onnx onnx/yolox_s_mot17_640.onnx \
        --img align/images_640/MOT17-01-FRCNN_000051.jpg --size 640

会依次 build optimization_level=3 / 1 / 0，各跑一张图，打印逐输出 cosine。
"""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--levels", default="3,1,0")
    args = ap.parse_args()

    raw = cv2.imread(args.img, cv2.IMREAD_COLOR)
    rgb = np.ascontiguousarray(raw[:, :, ::-1])

    x = rgb.astype(np.float32) / 255.0
    x = ((x - M) / S).transpose(2, 0, 1)[None]
    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    ref = [np.asarray(o, np.float32) for o in sess.run(None, {sess.get_inputs()[0].name: x})]

    print(f"{'level':>6s}" + "".join(f"{n:>12s}" for n in NAMES) + f"{'min':>10s}")
    for lv in [int(v) for v in args.levels.split(",")]:
        rk = RKNN(verbose=False)
        assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                         optimization_level=lv, compress_weight=True,
                         single_core_mode=False) == 0
        assert rk.load_onnx(model=args.onnx) == 0
        assert rk.build(do_quantization=False) == 0
        assert rk.init_runtime(target=None) == 0
        outs = [to_nchw(o) for o in rk.inference(inputs=[rgb[None]], data_format="nhwc")]
        mp = {(o.shape[1], o.shape[2], o.shape[3]): o for o in outs}
        cs = [cos(o, mp[(o.shape[1], o.shape[2], o.shape[3])]) for o in ref]
        print(f"{lv:>6d}" + "".join(f"{c:12.6f}" for c in cs) + f"{min(cs):10.6f}")
        rk.release()


if __name__ == "__main__":
    main()
