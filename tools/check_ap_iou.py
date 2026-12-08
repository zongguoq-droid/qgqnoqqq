# -*- coding: utf-8 -*-
"""快速验证：某帧检测框与 GT 的 IoU，排查 AP 异常。"""
import sys
import numpy as np

gt_path = sys.argv[1]
det_path = sys.argv[2]
frame = int(sys.argv[3])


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

g = gt[(gt[:, 0] == frame) & (gt[:, 6] == 1) & (gt[:, 7] == 1)]
d = det[det[:, 0] == frame]
print('帧', frame, ': GT 正样本', len(g), ' 检测', len(d))
print('GT bbox 前3:', g[:3, 2:6].tolist())
print('DET 前3行:', d[:3].tolist())
if len(g) == 0 or len(d) == 0:
    print('空帧，退出')
    sys.exit()

print('检测分数: min %.4f  median %.4f  max %.4f' % (
    d[:, 6].min(), np.median(d[:, 6]), d[:, 6].max()))
m = iou_mat(g[:, 2:6], d[:, 2:6])
best = m.max(axis=1)
print('每 GT 的最佳 IoU（排序后后10个）:', np.round(np.sort(best)[-10:], 3).tolist())
print('IoU>0.5 的 GT:', int((best > 0.5).sum()), '/', len(g))
print('IoU>0.3 的 GT:', int((best > 0.3).sum()), '/', len(g))

# 按分数降序取前 100 个检测，再算
order = np.argsort(-d[:, 6])[:100]
m2 = iou_mat(g[:, 2:6], d[order, 2:6])
best2 = m2.max(axis=1)
print('top100 后 IoU>0.5 的 GT:', int((best2 > 0.5).sum()), '/', len(g))
