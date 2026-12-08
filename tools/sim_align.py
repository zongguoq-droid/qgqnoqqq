# -*- coding: utf-8 -*-
"""L2 对齐：ONNX(onnxruntime) vs RKNN 模拟器，逐输出 cosine。

注意：RKNN 的 load_rknn 加载的模型不能在模拟器上推理，必须
load_onnx -> build -> init_runtime(target=None)，所以本脚本自己 build。

在 VM 的 RKNN-Toolkit2-2.3.2 环境运行：
    python sim_align.py --onnx onnx/yolox_s_mot17_640.onnx --mode fp \
        --list align/list_640.txt --size 640 --limit 10

判据（方案 §5.5）：FP16 cosine > 0.999；INT8 cosine > 0.99。
"""
import argparse
import os
import time

import cv2
import numpy as np
import onnxruntime as ort
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]
MEANS_NP = np.array(MEANS[0], np.float32)
STD_NP = np.array(STD[0], np.float32)


def read_list(path):
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip()]


def to_nchw(a):
    a = np.asarray(a, dtype=np.float32)
    if a.ndim == 4 and a.shape[-1] in (2, 4) and a.shape[1] not in (2, 4):
        return a.transpose(0, 3, 1, 2)
    return a


def cosine(a, b):
    a = a.ravel().astype(np.float64)
    b = b.ravel().astype(np.float64)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--mode", choices=["fp", "i8"], default="fp")
    ap.add_argument("--calib", default="")
    ap.add_argument("--list", required=True)
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 张，0 为全部")
    ap.add_argument("--export", default="", help="可选：把 build 出的 rknn 导到这个路径")
    args = ap.parse_args()

    files = read_list(args.list)
    if args.limit:
        files = files[: args.limit]
    print(f"[info] {len(files)} 张  size={args.size}  mode={args.mode}")
    print(f"[info] onnx={args.onnx}")

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name

    # ---- build（模拟器唯一可行的路径） ----
    rk = RKNN(verbose=False)
    cfg = dict(mean_values=MEANS, std_values=STD, target_platform="rk3588",
               optimization_level=3, compress_weight=True, single_core_mode=False)
    if args.mode == "i8":
        cfg.update(quantized_dtype="asymmetric_quantized-8",
                   quantized_algorithm="normal", quantized_method="channel")
    assert rk.config(**cfg) == 0, "config 失败"
    assert rk.load_onnx(model=args.onnx) == 0, "load_onnx 失败"

    do_q = args.mode == "i8"
    if do_q and not os.path.exists(args.calib):
        raise SystemExit(f"[error] 校准清单不存在: {args.calib}")

    t0 = time.time()
    assert rk.build(do_quantization=do_q, dataset=args.calib if do_q else None) == 0, "build 失败"
    print(f"[info] build 完成，用时 {time.time() - t0:.1f}s")

    if args.export:
        os.makedirs(os.path.dirname(os.path.abspath(args.export)) or ".", exist_ok=True)
        assert rk.export_rknn(args.export) == 0, "export_rknn 失败"
        print(f"[info] 已导出 {args.export} ({os.path.getsize(args.export)/1e6:.1f} MB)")

    assert rk.init_runtime(target=None) == 0, "init_runtime(target=None) 失败"

    acc = None
    for i, p in enumerate(files):
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None:
            print(f"[skip] 读不出 {p}")
            continue
        img = np.ascontiguousarray(img[:, :, ::-1])       # BGR -> RGB（存盘时就是 RGB）

        # 注意：MEANS_NP 已是 0-255 尺度（0.485×255），不要再除 255
        x = ((img.astype(np.float32) - MEANS_NP) / STD_NP).transpose(2, 0, 1)[None]

        outs_on = [np.asarray(o, np.float32) for o in sess.run(None, {in_name: x})]
        outs_rk = [to_nchw(o) for o in rk.inference(inputs=[img[None]], data_format="nhwc")]

        if i == 0:
            print("[info] onnx 输出形状:", [o.shape for o in outs_on])
            print("[info] rknn 输出形状:", [o.shape for o in outs_rk])

        rk_map = {(o.shape[1], o.shape[2], o.shape[3]): o for o in outs_rk}
        vec = []
        for o in outs_on:
            k = (o.shape[1], o.shape[2], o.shape[3])
            if k not in rk_map:
                raise RuntimeError(f"rknn 输出里找不到形状 {k}")
            vec.append(cosine(o, rk_map[k]))
        acc = vec if acc is None else [min(a, b) for a, b in zip(acc, vec)]
        if (i + 1) % 5 == 0 or i == 0:
            print(f"  {i + 1}/{len(files)}  min cosine = {min(vec):.8f}")

    print("\n" + "=" * 52)
    print(f"{'输出':10s}{'最小 cosine':>16s}")
    for j, c in enumerate(acc):
        print(f"out{j:<7d}{c:16.8f}")
    print("=" * 52)
    worst = min(acc)
    thr = 0.999 if args.mode == "fp" else 0.99
    print(f"最差 cosine = {worst:.8f}")
    print(f"结论：{'通过' if worst > thr else '不通过'}（{args.mode} 判据 > {thr}）")
    rk.release()
    return 0 if worst > thr else 1


if __name__ == "__main__":
    raise SystemExit(main())
