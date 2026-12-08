# -*- coding: utf-8 -*-
"""把 GT 与 PT 检测画到原图上，直观看错位方式。"""
import sys

sys.path.insert(0, r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main")

import cv2
import numpy as np
import torch
from yolox.exp import get_exp

PTH = r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main\YOLOX_outputs\yolox_s_mot17\best_ckpt.pth.tar"
EXP = r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main\exps\example\mot\yolox_s_mot17.py"
IMG = r"D:\毕设\03-毕设-实验数据与产出\work\datasets\MOT17\MOT17\train\MOT17-04-FRCNN\img1\000001.jpg"
GT = r"D:\毕设\02-毕设-算法与代码\TrackEval\data\gt\mot_challenge\MOT17-train\MOT17-04-FRCNN\gt\gt.txt"
OUT = r"D:\毕设\03-毕设-实验数据与产出\work\debug\frame1_tri.jpg"
BASE = r"D:\毕设\02-毕设-算法与代码\TrackEval\data\trackers\mot_challenge\MOT17-train\bytetrack_s\data\MOT17-04-FRCNN.txt"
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


def main():
    exp = get_exp(EXP, None)
    model = exp.get_model()
    sd = torch.load(PTH, map_location="cpu")
    if isinstance(sd, dict) and "model" in sd:
        sd = sd["model"]
    model.load_state_dict(sd)
    model.eval()

    img = cv2.imdecode(np.fromfile(IMG, dtype=np.uint8), cv2.IMREAD_COLOR)
    lb, r = letterbox_tl(img, SIZE)
    # BGR -> RGB，与 yolox preproc 第 203 行一致；漏了会让检测退化
    lb = np.ascontiguousarray(lb[:, :, ::-1])
    x = ((lb.astype(np.float32) - MEANS) / STD).transpose(2, 0, 1)[None]
    with torch.no_grad():
        pt = np.asarray(model(torch.from_numpy(x))[0].numpy(), np.float32)
    pb = np.stack([pt[:, 0] - pt[:, 2] / 2, pt[:, 1] - pt[:, 3] / 2,
                   pt[:, 0] + pt[:, 2] / 2, pt[:, 1] + pt[:, 3] / 2], 1)
    ps = pt[:, 4] * pt[:, 5]
    b, s = nms(pb, ps, 0.001, 0.7)
    b = b / r

    print("检测框 x 范围 %.0f ~ %.0f, y 范围 %.0f ~ %.0f, 图 %dx%d" % (b[:, 0].min(), b[:, 2].max(), b[:, 1].min(), b[:, 3].max(), img.shape[1], img.shape[0]))
    hi = b[s > 0.6]
    print("高分框(>0.6) x 范围 %.0f ~ %.0f, y 范围 %.0f ~ %.0f" % (hi[:, 0].min(), hi[:, 2].max(), hi[:, 1].min(), hi[:, 3].max()))

    gt = np.loadtxt(GT, delimiter=",")
    g = gt[(gt[:, 0] == 1) & (gt[:, 6] == 1)]
    gtxyxy = np.stack([g[:, 2], g[:, 3], g[:, 2] + g[:, 4], g[:, 3] + g[:, 5]], 1)
    print("GT 框 x 范围 %.0f ~ %.0f, y 范围 %.0f ~ %.0f" % (gtxyxy[:, 0].min(), gtxyxy[:, 2].max(), gtxyxy[:, 1].min(), gtxyxy[:, 3].max()))

    # 只画前 40 个高分框，避免太乱
    for i in range(min(40, len(hi))):
        x1, y1, x2, y2 = hi[i].astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), 3)      # 红=我们
    for i in range(len(gtxyxy)):
        x1, y1, x2, y2 = gtxyxy[i].astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 2)      # 绿=GT

    base = np.loadtxt(BASE, delimiter=",")
    b1 = base[base[:, 0] == 1]
    for r in b1:
        x, y, w, h = r[2], r[3], r[4], r[5]
        if r[6] > 0.6:
            cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (255, 0, 0), 2)  # 蓝=基线

    cv2.putText(img, "red=our  blue=baseline  green=GT", (30, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3)
    out = cv2.resize(img, (1280, 720))
    cv2.imencode(".jpg", out)[1].tofile(OUT)
    print("saved", OUT)


if __name__ == "__main__":
    main()
