# -*- coding: utf-8 -*-
"""验证 letterbox 布局对检测精度的影响：居中 vs 左上，同一张图、同一个 ONNX。"""
import cv2
import numpy as np
import onnxruntime as ort

ONNX = r"D:\毕设\03-毕设-实验数据与产出\work\onnx\yolox_s_mot17_640.onnx"
IMG = r"D:\毕设\03-毕设-实验数据与产出\work\datasets\MOT17\MOT17\train\MOT17-04-FRCNN\img1\000001.jpg"
GT = r"D:\毕设\02-毕设-算法与代码\TrackEval\data\gt\mot_challenge\MOT17-train\MOT17-04-FRCNN\gt\gt.txt"
SIZE = 640
PAD = 114
STRIDES = (8, 16, 32)


def letterbox(img, size, center):
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(round(h * r)), int(round(w * r))
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), PAD, np.uint8)
    dh, dw = ((size - nh) // 2, (size - nw) // 2) if center else (0, 0)
    out[dh:dh + nh, dw:dw + nw] = resized
    return out, r, (dw, dh)


def decode6(outs):
    boxes, scores = [], []
    for i, s in enumerate(STRIDES):
        reg = np.asarray(outs[2 * i], np.float32)
        oc = np.asarray(outs[2 * i + 1], np.float32)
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
    sess = ort.InferenceSession(ONNX, providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0]
    print("ONNX input:", inp.name, inp.type, inp.shape)

    img = cv2.imdecode(np.fromfile(IMG, dtype=np.uint8), cv2.IMREAD_COLOR)
    gt = np.loadtxt(GT, delimiter=",")
    g = gt[(gt[:, 0] == 1) & (gt[:, 6] == 1)]           # frame 1，pedestrian
    gtxyxy = np.stack([g[:, 2], g[:, 3], g[:, 2] + g[:, 4], g[:, 3] + g[:, 5]], 1)
    print("原图", img.shape, " GT 框数", len(g))

    def prep(im, mode):
        if mode == "bgr255":       # YOLOX ONNX 内置 PreProcess 的约定：BGR、0-255
            return np.ascontiguousarray(im.transpose(2, 0, 1), dtype=np.float32)[None]
        if mode == "rgb255":       # 颜色翻成 RGB、0-255
            return np.ascontiguousarray(im[:, :, ::-1].transpose(2, 0, 1), dtype=np.float32)[None]
        # 手动归一化（怀疑是双重归一化）
        x = im[:, :, ::-1].astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        return x.transpose(2, 0, 1)[None]

    for mode, center in (("bgr255", False), ("rgb255", False), ("norm", False)):
        lb, r, (dw, dh) = letterbox(img, SIZE, center)
        outs = sess.run(None, {inp.name: prep(lb, mode)})
        b, s = nms(*decode6(outs), 0.001, 0.7)
        b = b.copy()
        b[:, [0, 2]] -= dw
        b[:, [1, 3]] -= dh
        b /= r
        hi = b[s > 0.6]
        best = np.array([iou_vec(t, hi).max() if len(hi) else 0 for t in gtxyxy])
        print(f"[{mode}] 框数(all {len(b)} / >0.6 {len(hi)})  maxIoU 均值 {best.mean():.3f} 中位 {np.median(best):.3f}  >0.5 比例 {(best > 0.5).mean()*100:.1f}%")


if __name__ == "__main__":
    main()
