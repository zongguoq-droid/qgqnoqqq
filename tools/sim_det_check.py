# -*- coding: utf-8 -*-
"""模拟器 INT8 vs ONNX FP32 的检测级匹配率：判断框偏移是量化本身造成的，还是板端 runtime 造成的。

用法（VM，~/mot_rknn 下）：
  python sim_det_check.py --onnx onnx/yolox_nano_mot17_416.onnx \
      --calib calib/mot_calib_300_416.txt --list align/list_416.txt
"""
import argparse

import cv2
import numpy as np
import onnxruntime as ort
from rknn.api import RKNN

MEANS = np.array([123.675, 116.28, 103.53], np.float32)
STD = np.array([58.395, 57.12, 57.375], np.float32)
STRIDES = (8, 16, 32)


def decode6(outs):
    boxes, scores = [], []
    for i, s in enumerate(STRIDES):
        reg, oc = np.asarray(outs[2 * i], np.float32), np.asarray(outs[2 * i + 1], np.float32)
        if reg.ndim == 4:
            reg = reg[0]
        if oc.ndim == 4:
            oc = oc[0]
        _, h, w = reg.shape
        gy, gx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
        cx, cy = (reg[0] + gx) * s, (reg[1] + gy) * s
        bw, bh = np.exp(reg[2]) * s, np.exp(reg[3]) * s
        sc = (oc[0] * oc[1]).reshape(-1)
        boxes.append(np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1).reshape(-1, 4))
        scores.append(sc)
    return np.concatenate(boxes), np.concatenate(scores)


def nms(xyxy, scores, st=0.001, nt=0.7):
    keep = scores > st
    b, s = xyxy[keep], scores[keep]
    if len(b) == 0:
        return b, s
    xywh = np.stack([b[:, 0], b[:, 1], b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]], 1)
    idx = np.array(cv2.dnn.NMSBoxes(xywh.tolist(), s.tolist(), st, nt)).reshape(-1)
    return b[idx], s[idx]


def iou_mat(a, b):
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), np.float32)
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[..., 0] * wh[..., 1]
    aa = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    bb = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (aa[:, None] + bb[None, :] - inter + 1e-9)


def match_rate(ref, tgt, thr=0.5):
    if len(ref) == 0:
        return 1.0 if len(tgt) == 0 else 0.0
    m = iou_mat(ref, tgt)
    used, hit = set(), 0
    for i in range(len(ref)):
        for j in np.argsort(-m[i]):
            if m[i, j] < thr:
                break
            if j in used:
                continue
            used.add(j)
            hit += 1
            break
    return hit / len(ref)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--calib", default="", help="给了就现场 build INT8")
    ap.add_argument("--rknn", default="", help="给了就直接加载已转好的 rknn 跑模拟器（更快）")
    ap.add_argument("--list", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--score", type=float, default=0.3)
    ap.add_argument("--iou", type=float, default=0.5)
    args = ap.parse_args()

    files = [l.strip() for l in open(args.list, encoding="utf-8") if l.strip()]
    if args.limit:
        files = files[: args.limit]
    print(f"[info] {len(files)} 张")
    if not args.rknn:
        print(f"[info] 模拟器 INT8 build 中（校准 {args.calib}），要等几分钟...")

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    iname = sess.get_inputs()[0].name
    print("[info] ONNX 已加载")

    rk = RKNN(verbose=False)
    if args.rknn:
        assert rk.load_rknn(args.rknn) == 0
        assert rk.init_runtime(target=None) == 0
    else:
        assert args.calib, "要么给 --calib，要么给 --rknn"
        assert rk.config(mean_values=[MEANS.tolist()], std_values=[STD.tolist()],
                         target_platform="rk3588", optimization_level=3,
                         compress_weight=True, single_core_mode=False) == 0
        assert rk.load_onnx(model=args.onnx) == 0
        assert rk.build(do_quantization=True, dataset=args.calib) == 0
        assert rk.init_runtime(target=None) == 0
    print("[info] 模拟器 INT8 就绪")

    mrs, ref_cnt, tgt_cnt = [], [], []
    for p in files:
        im = cv2.imread(p, cv2.IMREAD_COLOR)[:, :, ::-1]
        x = ((im.astype(np.float32) - MEANS) / STD).transpose(2, 0, 1)[None]
        rb, rs = nms(*decode6(sess.run(None, {iname: x})))

        outs = rk.inference(inputs=[im[None]], data_format="nhwc")
        bb, bs = nms(*decode6([np.asarray(o)[0] for o in outs]))

        m1, m2 = rs > args.score, bs > args.score
        mrs.append(match_rate(rb[m1], bb[m2], thr=args.iou))
        ref_cnt.append(int(m1.sum()))
        tgt_cnt.append(int(m2.sum()))
    rk.release()

    mrs = np.array(mrs)
    print(f"\n[模拟器 INT8] 框匹配率(score>{args.score}, IoU{args.iou}): 平均 {mrs.mean()*100:.2f}%  "
          f"中位 {np.median(mrs)*100:.2f}%  最差 {mrs.min()*100:.2f}%")
    print(f"框数: ONNX 平均 {np.mean(ref_cnt):.1f}，模拟器 INT8 平均 {np.mean(tgt_cnt):.1f}")


if __name__ == "__main__":
    main()
