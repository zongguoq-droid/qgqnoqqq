# -*- coding: utf-8 -*-
"""诊断：同一帧上，ONNX 与板端 npz 的 top 框坐标直接对比，看错位模式。

用法（VM）：
  python det_diag.py --onnx onnx/yolox_nano_mot17_416.onnx \
      --board /mnt/hgfs/work/align/board_nano_i8.npz --list align/list_416.txt
"""
import argparse

import cv2
import numpy as np
import onnxruntime as ort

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


def topk(b, s, k=5, thr=0.3):
    m = s > thr
    b, s = b[m], s[m]
    if len(b) == 0:
        return []
    idx = np.argsort(-s)[:k]
    return [(s[j], b[j]) for j in idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--board", required=True)
    ap.add_argument("--list", required=True)
    ap.add_argument("--frame", type=int, default=0)
    args = ap.parse_args()

    files = [l.strip() for l in open(args.list, encoding="utf-8") if l.strip()]
    im = cv2.imread(files[args.frame], cv2.IMREAD_COLOR)[:, :, ::-1]
    print("[info] 图:", files[args.frame], "shape:", im.shape)

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    iname = sess.get_inputs()[0].name
    print("[info] ONNX 输入:", sess.get_inputs()[0].shape)
    x = ((im.astype(np.float32) - MEANS) / STD).transpose(2, 0, 1)[None]
    o = sess.run(None, {iname: x})
    print("[info] ONNX 输出 shape:", [tuple(v.shape) for v in o])
    ro, rs = nms(*decode6(o))
    print(f"\nONNX 框数(score>0.3): {int((rs>0.3).sum())}")
    for s, b in topk(ro, rs):
        print(f"  score={s:.3f}  xyxy=({b[0]:.1f},{b[1]:.1f},{b[2]:.1f},{b[3]:.1f})  "
              f"w={b[2]-b[0]:.1f} h={b[3]-b[1]:.1f}")

    d = np.load(args.board)
    keys = sorted(d.files, key=lambda k: int(k.replace("out", "")))
    bd = [d[k] for k in keys]
    print("[info] 板端输出 shape:", [tuple(b[0].shape) for b in bd])
    bo = [bd[k][args.frame][0] for k in range(6)]   # 去掉 batch 维
    bb, bs = nms(*decode6(bo))
    print(f"\n板端框数(score>0.3): {int((bs>0.3).sum())}")
    for s, b in topk(bb, bs):
        print(f"  score={s:.3f}  xyxy=({b[0]:.1f},{b[1]:.1f},{b[2]:.1f},{b[3]:.1f})  "
              f"w={b[2]-b[0]:.1f} h={b[3]-b[1]:.1f}")

    # 张量层面：逐输出对比首元素与统计
    print("\n=== 张量统计（第 0 帧）===")
    for k in range(6):
        a = np.asarray(o[k], np.float32)
        if a.ndim == 4:
            a = a[0]
        c = np.asarray(bo[k], np.float32)
        print(f"out{k}: ONNX mean={a.mean():.4f} std={a.std():.4f} | 板端 mean={c.mean():.4f} std={c.std():.4f}")


if __name__ == "__main__":
    main()
