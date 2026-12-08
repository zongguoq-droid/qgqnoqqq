# -*- coding: utf-8 -*-
"""nano 专项：多种导出/优化组合下，同时看 cosine 与检测框匹配率。

    python probe_nano.py --list align/list_416.txt --limit 5

默认测：
  onnx/yolox_nano_mot17_416.onnx           (Focus->PixelUnshuffle)
  onnx/yolox_nano_mot17_416_nofocus_416.onnx (不换 Focus)
各跑 opt=3 与 opt=1。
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
STRIDES = (8, 16, 32)


def cos(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def to_nchw(a):
    a = np.asarray(a, np.float32)
    if a.ndim == 4 and a.shape[-1] in (2, 4) and a.shape[1] not in (2, 4):
        return a.transpose(0, 3, 1, 2)
    return a


def decode6(outs):
    boxes, scores = [], []
    for i, s in enumerate(STRIDES):
        reg, oc = outs[2 * i][0], outs[2 * i + 1][0]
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


def match_rate(ref, tgt, thr=0.9):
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
    ap.add_argument("--list", default="align/list_416.txt")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--onnx", nargs="*", default=[
        "onnx/yolox_nano_mot17_416.onnx",
        "onnx/yolox_nano_mot17_416_nofocus_416.onnx",
    ])
    ap.add_argument("--levels", default="3,1")
    args = ap.parse_args()

    with open(args.list, encoding="utf-8") as f:
        files = [ln.strip() for ln in f if ln.strip()][: args.limit]

    for onnx in args.onnx:
        sess = ort.InferenceSession(onnx, providers=["CPUExecutionProvider"])
        name = sess.get_inputs()[0].name
        refs, ref_boxes = [], []
        for p in files:
            im = cv2.imread(p, cv2.IMREAD_COLOR)[:, :, ::-1]
            x = ((im.astype(np.float32) - M) / S).transpose(2, 0, 1)[None]
            o = sess.run(None, {name: x})
            refs.append([np.asarray(v, np.float32) for v in o])
            ref_boxes.append(nms(*decode6(o)))
        print(f"\n=== {onnx} ===")

        for lv in [int(v) for v in args.levels.split(",")]:
            rk = RKNN(verbose=False)
            assert rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                             optimization_level=lv) == 0
            assert rk.load_onnx(model=onnx) == 0
            assert rk.build(do_quantization=False) == 0
            assert rk.init_runtime(target=None) == 0

            cs_all, mr_all = [], []
            for i, p in enumerate(files):
                im = cv2.imread(p, cv2.IMREAD_COLOR)[:, :, ::-1]
                outs = [to_nchw(o) for o in rk.inference(inputs=[im[None]], data_format="nhwc")]
                mp = {(o.shape[1], o.shape[2], o.shape[3]): o for o in outs}
                cs = [cos(refs[i][k], mp[(refs[i][k].shape[1], refs[i][k].shape[2], refs[i][k].shape[3])])
                      for k in range(6)]
                cs_all.append(min(cs))
                b, s = nms(*decode6([mp[(r.shape[1], r.shape[2], r.shape[3])] for r in refs[i]]))
                m1 = ref_boxes[i][1] > 0.3
                m2 = s > 0.3
                mr_all.append(match_rate(ref_boxes[i][0][m1], b[m2]))
            rk.release()
            print(f"  opt={lv}  min cosine={min(cs_all):.6f}  "
                  f"框匹配率={np.mean(mr_all)*100:.2f}% (最差 {np.min(mr_all)*100:.2f}%)")


if __name__ == "__main__":
    main()
