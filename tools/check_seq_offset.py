# -*- coding: utf-8 -*-
"""扫描检测 txt 的所有帧，对 GT 第 1 帧算匹配率，定位真实帧偏移。"""
import sys
import numpy as np

gt_path = sys.argv[1]
det_path = sys.argv[2]
gt_frame = int(sys.argv[3]) if len(sys.argv) > 3 else 1


def iou_mat(a, b):
    ax1, ay1, aw, ah = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    bx1, by1, bw, bh = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    xx1 = np.maximum(ax1[:, None], bx1[None])
    yy1 = np.maximum(ay1[:, None], by1[None])
    xx2 = np.minimum(ax2[:, None], bx2[None])
    yy2 = np.minimum(ay2[:, None], by2[None])
    w = np.clip(xx2 - xx1, 0, None)
    h = np.clip(yy2 - yy1, 0, None)
    inter = w * h
    return inter / ((aw * ah)[:, None] + (bw * bh)[None] - inter + 1e-9)


gt = np.loadtxt(gt_path, delimiter=',')
det = np.loadtxt(det_path, delimiter=',')
if det.ndim == 1:
    det = det[None, :]

g = gt[(gt[:, 0] == gt_frame) & (gt[:, 6] == 1) & (gt[:, 7] == 1)][:, 2:6]
print('GT 帧 %d 正样本数: %d' % (gt_frame, len(g)))
if len(g) == 0:
    sys.exit()

rows = []
for fr in sorted(set(det[:, 0].astype(int))):
    d = det[det[:, 0] == fr][:, 2:6]
    if len(d) == 0:
        continue
    m = iou_mat(g, d)
    rate = float((m.max(axis=1) > 0.5).mean())
    rows.append((fr, rate))

rows.sort(key=lambda x: -x[1])
print('按匹配率排序，前 10 帧:')
for fr, r in rows[:10]:
    print('  检测帧 %4d  匹配率 %.3f' % (fr, r))
print('检测帧 %d 的匹配率: %.3f' % (
    gt_frame, dict(rows).get(gt_frame, float('nan'))))
