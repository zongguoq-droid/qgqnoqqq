# -*- coding: utf-8 -*-
"""查明 RKNN 的 mean/std 到底按什么公式执行。

只跑一个 Identity 图，把 RKNN 的输出与 5 种候选公式逐一比对，
哪个 max|Δ| 接近 0，就是它实际做的事。

    python probe_norm2.py
"""
import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]
M = np.array(MEANS[0], np.float32)
S = np.array(STD[0], np.float32)
SHAPE = (1, 3, 32, 32)


def cos(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def main():
    # Identity 图
    x = helper.make_tensor_value_info("images", TensorProto.FLOAT, SHAPE)
    y = helper.make_tensor_value_info("out", TensorProto.FLOAT, SHAPE)
    g = helper.make_graph([helper.make_node("Identity", ["images"], ["out"])], "g", [x], [y])
    m = helper.make_model(g, opset_imports=[helper.make_opsetid("", 11)])
    m.ir_version = 8
    onnx.checker.check_model(m)
    onnx.save(m, "id2.onnx")

    rng = np.random.RandomState(7)
    img = (rng.rand(32, 32, 3) * 255).astype(np.uint8)
    xf = img.astype(np.float32)

    # 期望：RKNN 内部做 (x - mean) / std
    expect = (xf - M) / S

    rk = RKNN(verbose=False)
    assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                     optimization_level=3) == 0
    assert rk.load_onnx(model="id2.onnx") == 0
    assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0
    out = np.asarray(rk.inference(inputs=[img[None]], data_format="nhwc")[0], np.float32)
    if out.shape != SHAPE:
        out = out.transpose(0, 3, 1, 2)
    print("RKNN 输出: shape", out.shape,
          "min=%.4f max=%.4f mean=%.4f" % (out.min(), out.max(), out.mean()))
    print("期望值  : min=%.4f max=%.4f mean=%.4f\n" % (expect.min(), expect.max(), expect.mean()))

    cands = {
        "x (0-255 原值)": xf,
        "(x-mean)/std  [期望]": (xf - M) / S,
        "x/255": xf / 255.0,
        "(x/255-mean)/std": (xf / 255.0 - M) / S,
        "x*std+mean": xf * S + M,
        "(x-mean)/std 但 BGR 通道": ((xf[:, :, ::-1] - M[:3][::-1]) / S[:3]).astype(np.float32),
    }

    print(f"{'候选':30s}{'cosine':>12s}{'max|Δ|':>14s}{'mean':>12s}")
    best = ("", 1e9)
    for name, arr in cands.items():
        if arr.shape != out.shape:
            arr = np.ascontiguousarray(arr.transpose(2, 0, 1)[None])
        d = float(np.abs(arr - out).max())
        print(f"{name:30s}{cos(arr, out):12.6f}{d:14.4e}{arr.mean():12.4f}")
        if d < best[1]:
            best = (name, d)

    print(f"\n最接近: {best[0]}  max|Δ|={best[1]:.3e}")
    rk.release()


if __name__ == "__main__":
    main()
