# -*- coding: utf-8 -*-
"""诊断：检测框 / 轨迹框 与 GT 的 IoU 匹配情况，定位是检测坐标错还是跟踪错。"""
import sys

import numpy as np


def read_gt(path):
    out = []
    for ln in open(path, encoding="utf-8"):
        p = ln.strip().split(",")
        if len(p) < 9:
            continue
        if int(float(p[7])) != 1:          # class 1 = pedestrian
            continue
        if float(p[6]) != 1:               # conf 1 = 有效标注
            continue
        x, y, w, h = (float(v) for v in p[2:6])
        if w <= 0 or h <= 0:
            continue
        out.append((int(float(p[0])), [x, y, x + w, y + h]))
    return out


def read_box(path, min_score=0.0):
    out = []
    for ln in open(path, encoding="utf-8"):
        p = ln.strip().split(",")
        if len(p) < 7:
            continue
        s = float(p[6])
        if s < min_score:
            continue
        x, y, w, h = (float(v) for v in p[2:6])
        out.append((int(float(p[0])), [x, y, x + w, y + h], s))
    return out


def iou(a, b):
    lt = np.maximum(a[:2], b[:2])
    rb = np.minimum(a[2:], b[2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[0] * wh[1]
    aa = (a[2] - a[0]) * (a[3] - a[1])
    bb = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (aa + bb - inter + 1e-9)


def stat(name, boxes, gt_by_frame, frame):
    g = [b for f, b in gt_by_frame if f == frame]
    d = [b for f, b, _ in boxes if f == frame]
    if not g or not d:
        print(f"{name}: gt={len(g)} det={len(d)} -> 空")
        return
    m = np.zeros((len(g), len(d)))
    for i, gb in enumerate(g):
        for j, db in enumerate(d):
            m[i, j] = iou(gb, db)
    mx = m.max(axis=1)
    print(f"{name}: gt={len(g)} det={len(d)}  maxIoU: 均值 {mx.mean():.3f} "
          f"中位 {np.median(mx):.3f}  >0.5 比例 {(mx > 0.5).mean() * 100:.1f}%")
    # 打印前 5 个 GT 框与最匹配的 det
    for i in range(min(5, len(g))):
        j = int(m[i].argmax())
        print(f"   gt[{i}]={[round(v,1) for v in g[i]]}  best det={[round(v,1) for v in d[j]]}  iou={m[i,j]:.3f}")


if __name__ == "__main__":
    gt_path, det_path, trk_path, frame = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    gt = read_gt(gt_path)
    det = read_box(det_path, 0.6)
    trk = read_box(trk_path, 0.0)
    print(f"=== frame {frame} ===")
    stat("检测(score>0.6)", det, gt, frame)
    stat("轨迹", trk, gt, frame)
