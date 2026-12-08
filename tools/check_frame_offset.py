# -*- coding: utf-8 -*-
"""验证 val_half 帧偏移：img1 的哪一帧才对得上 GT frame 1。"""
import sys

sys.path.insert(0, r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main")

import cv2
import numpy as np
import torch
from yolox.exp import get_exp

PTH = r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main\YOLOX_outputs\yolox_s_mot17\best_ckpt.pth.tar"
EXP = r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main\exps\example\mot\yolox_s_mot17.py"
DIR = r"D:\毕设\03-毕设-实验数据与产出\work\datasets\MOT17\MOT17\train\MOT17-04-FRCNN\img1"
GT = r"D:\毕设\02-毕设-算法与代码\TrackEval\data\gt\mot_challenge\MOT17-train\MOT17-04-FRCNN\gt\gt.txt"
SIZE, PAD = 640, 114
MEANS = np.array([123.675, 116.28, 103.53], np.float32)
STD = np.array([58.395, 57.12, 57.375], np.float32)


def letterbox_tl(img, size):
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), PAD, np.uint8)
    out[:nh, :nw] = resized
    return out, r


def nms(xyxy, scores, st, nt):
    keep = scores > st
    b, s = xyxy[keep], scores[keep]
    if len(b) == 0:
        return b, s
    xywh = np.stack([b[:, 0], b[:, 1], b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]], 1)
    idx = np.array(cv2.dnn.NMSBoxes(xywh.tolist(), s.tolist(), st, nt)).reshape(-1)
    return b[idx], s[idx]


def iou_vec(a, b):
    x1 = np.maximum(a[0], b[:, 0]); y1 = np.maximum(a[1], b[:, 1])
    x2 = np.minimum(a[2], b[:, 2]); y2 = np.minimum(a[3], b[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    aa = (a[2] - a[0]) * (a[3] - a[1])
    bb = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (aa + bb - inter + 1e-9)


def main():
    exp = get_exp(EXP, None)
    model = exp.get_model()
    sd = torch.load(PTH, map_location="cpu")
    if isinstance(sd, dict) and "model" in sd:
        sd = sd["model"]
    model.load_state_dict(sd)
    model.eval()

    gt = np.loadtxt(GT, delimiter=",")
    g = gt[(gt[:, 0] == 1) & (gt[:, 6] == 1)]
    gtxyxy = np.stack([g[:, 2], g[:, 3], g[:, 2] + g[:, 4], g[:, 3] + g[:, 5]], 1)

    for fn in ("000001.jpg", "000100.jpg", "000500.jpg", "000525.jpg", "000526.jpg", "000527.jpg", "000550.jpg"):
        p = DIR + "\\" + fn
        img = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            print(fn, "读不到")
            continue
        lb, r = letterbox_tl(img, SIZE)
        # BGR -> RGB：与 yolox/data/data_augment.py 的 preproc 第 203 行 `padded_img[:, :, ::-1]` 一致。
        # 早期版本漏了这一步，把 BGR 直接喂给按 RGB 训练/推理的模型，检测退化（数字被低估）。
        lb = np.ascontiguousarray(lb[:, :, ::-1])
        x = ((lb.astype(np.float32) - MEANS) / STD).transpose(2, 0, 1)[None]
        with torch.no_grad():
            pt = np.asarray(model(torch.from_numpy(x))[0].numpy(), np.float32)
        pb = np.stack([pt[:, 0] - pt[:, 2] / 2, pt[:, 1] - pt[:, 3] / 2,
                       pt[:, 0] + pt[:, 2] / 2, pt[:, 1] + pt[:, 3] / 2], 1)
        ps = pt[:, 4] * pt[:, 5]
        b, s = nms(pb, ps, 0.001, 0.7)
        b = b / r
        hi = b[s > 0.6]
        best = np.array([iou_vec(t, hi).max() if len(hi) else 0 for t in gtxyxy])
        print(f"[{fn} vs GT frame1] 框数>0.6={len(hi)} maxIoU 均值 {best.mean():.3f} 中位 {np.median(best):.3f} >0.5 比例 {(best > 0.5).mean()*100:.1f}%")


if __name__ == "__main__":
    main()
