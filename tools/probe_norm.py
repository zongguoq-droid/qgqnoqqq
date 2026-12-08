# -*- coding: utf-8 -*-
"""判定 RKNN 模拟器是否真的对 uint8 输入执行了 (x-mean)/std。

【已废弃 / 有 bug，勿引用其数值 · 2026-12-08 标注】
  第 55-56 行先 `img / 255.0` 再减 255 尺度的 mean/std，属于**双重归一化**：
  参考侧变成 x = (img/255 - 123.675) / 58.395（数值约 −2.1），
  而 RKNN 侧吃的是原始 uint8、由 config 里的 mean/std 归一化（数值约 0），
  两条链路的输入尺度根本不同，cosine 必然很低，据此判"RKNN 没做归一化"是不可信的。
  正确写法见 `probe_l2b.py` / `sim_align.py`：不做 /255，直接用 (uint8 - mean) / std。
  本脚本仅作为排查过程留档，结论未被任何最终数据依赖。

用三个极简 ONNX：
  id.onnx      Identity                    —— 输出应等于归一化后的输入
  conv.onnx    单层 3x3 Conv               —— 测卷积本身
  silu.onnx    Conv + Sigmoid + Mul        —— 测 SiLU 那条链路

    python probe_norm.py
"""
import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper, numpy_helper
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]
M = np.array(MEANS[0], np.float32)
S = np.array(STD[0], np.float32)
SHAPE = (1, 3, 32, 32)


def save(graph, path):
    m = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 11)])
    m.ir_version = 8
    onnx.checker.check_model(m)
    onnx.save(m, path)


def make_id(path):
    x = helper.make_tensor_value_info("images", TensorProto.FLOAT, SHAPE)
    y = helper.make_tensor_value_info("out", TensorProto.FLOAT, SHAPE)
    save(helper.make_graph([helper.make_node("Identity", ["images"], ["out"])], "g", [x], [y]), path)


def make_conv(path, with_silu):
    rng = np.random.RandomState(0)
    w = (rng.randn(3, 3, 3, 3) * 0.1).astype(np.float32)
    b = (rng.randn(3) * 0.1).astype(np.float32)
    inits = [numpy_helper.from_array(w, "W"), numpy_helper.from_array(b, "B")]
    nodes = [helper.make_node("Conv", ["images", "W", "B"], ["c"], pads=[1, 1, 1, 1])]
    if with_silu:
        nodes += [helper.make_node("Sigmoid", ["c"], ["s"]),
                  helper.make_node("Mul", ["c", "s"], ["out"])]
        out_name = "out"
    else:
        out_name = "c"
    x = helper.make_tensor_value_info("images", TensorProto.FLOAT, SHAPE)
    y = helper.make_tensor_value_info(out_name, TensorProto.FLOAT, SHAPE)
    save(helper.make_graph(nodes, "g", [x], [y], inits), path)


def run(onnx_path, img_rgb_uint8, tag):
    x = img_rgb_uint8.astype(np.float32) / 255.0
    x = ((x - M) / S).transpose(2, 0, 1)[None]
    sess = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
    ref = np.asarray(sess.run(None, {sess.get_inputs()[0].name: x})[0], np.float32)

    rk = RKNN(verbose=False)
    assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                     optimization_level=3) == 0
    assert rk.load_onnx(model=onnx_path) == 0
    assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0
    out = np.asarray(rk.inference(inputs=[img_rgb_uint8[None]], data_format="nhwc")[0], np.float32)
    if out.shape != ref.shape:
        out = out.transpose(0, 3, 1, 2)

    a, b = ref.ravel().astype(np.float64), out.ravel().astype(np.float64)
    cos = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
    print(f"\n[{tag}] shape ref={ref.shape} rknn={out.shape}")
    print(f"  ref  min={ref.min():8.4f} max={ref.max():8.4f} mean={ref.mean():8.4f}")
    print(f"  rknn min={out.min():8.4f} max={out.max():8.4f} mean={out.mean():8.4f}")
    print(f"  cosine = {cos:.8f}   max|Δ| = {np.abs(ref - out).max():.4e}")
    rk.release()
    return cos


def main():
    img = (np.random.RandomState(1).rand(32, 32, 3) * 255).astype(np.uint8)
    make_id("id.onnx")
    make_conv("conv.onnx", False)
    make_conv("silu.onnx", True)

    c1 = run("id.onnx", img, "Identity")
    c2 = run("conv.onnx", img, "Conv")
    c3 = run("silu.onnx", img, "Conv+SiLU")

    print("\n" + "=" * 60)
    print("判读：")
    print("  Identity cos≈1  → 归一化 (x-mean)/std 正常执行")
    print("  Identity cos低  → RKNN 没按预期归一化，问题在输入端")
    print("  Conv cos≈1      → 卷积正常，问题在激活/结构")
    print(f"\n结果: id={c1:.6f}  conv={c2:.6f}  silu={c3:.6f}")


if __name__ == "__main__":
    main()
