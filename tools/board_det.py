# -*- coding: utf-8 -*-
"""板端全序列检测：跑 MOT17 val_half 的 img1，输出 MOT 格式检测 txt，供 ByteTrack + TrackEval 评测。

与 board_align.py / det_check.py / sim_det_check.py 严格同口径：
  - preprocess：letterbox 左上对齐、pad=114、INTER_LINEAR、int 截断
  - 输入 uint8 NHWC（data_format="nhwc"），BGR -> RGB 在 CPU 侧完成
  - mean/std 已写进 .rknn 的 config，板端不再做归一化
  - decode：YOLOX 6 输出，stride 8/16/32，cx=(reg0+gx)*s、bw=exp(reg2)*s
  - score = objcls 的两通道乘积；NMS 用 cv2.dnn（先转 xywh）

输出：每个序列一个 txt，每行 `frame,-1,x,y,w,h,score,-1,-1,-1`（MOTChallenge 检测格式）。
x/y/w/h 已从 letterbox 坐标反算回原图，**不做裁剪**（MOT17 的 GT 允许框越界，见第 127 行注释）。

评测口径（必读）：
  ByteTrack 的三段分数用途是 >0.6 第一关联、0.1–0.6 第二关联、<0.1 丢弃。
  所以检测必须留到 **score 0.001**，否则第二关联的低分框被砍掉，MOTA / FP 会完全变样。
  --score 0.3 只适合冒烟测试看框对不对，**不能用于主表**。

用法（板端）：
  python3 board_det.py --rknn models/yolox_s_mot17_i8.rknn \
      --root /home/elf/mot_board/datasets/MOT17/train \
      --seqs MOT17-02-FRCNN,MOT17-04-FRCNN,MOT17-05-FRCNN,MOT17-09-FRCNN,MOT17-10-FRCNN,MOT17-11-FRCNN,MOT17-13-FRCNN \
      --size 640 --score 0.001 --nms 0.7 --out-dir det/yolox_s_i8 --half

只跑一个序列做冒烟测试时，把 --seqs 换成单个名字，加 --limit 20（此时可以给 --score 0.3 少写点框）。
"""
import argparse
import os

import cv2
import numpy as np
from rknnlite.api import RKNNLite

PAD = 114
STRIDES = (8, 16, 32)


def preprocess(path, size):
    """返回 (uint8 RGB letterbox 图, 缩放比 r, 原图 (h, w))。"""
    img = cv2.imread(path, cv2.IMREAD_COLOR)          # BGR
    if img is None:
        raise IOError(f"读不到: {path}")
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)                   # int 截断，不是 round
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), PAD, dtype=np.uint8)
    out[:nh, :nw] = resized
    return np.ascontiguousarray(out[:, :, ::-1]), r, (h, w)   # BGR -> RGB


def decode6(outs):
    """6 个原始输出 -> 拼接后的 xyxy 框与分数（letterbox 坐标系）。"""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rknn", required=True)
    ap.add_argument("--root", required=True, help="MOT17 train 根目录（下面每个序列有 img1/）")
    ap.add_argument("--seqs", required=True, help="逗号分隔的序列名")
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--score", type=float, default=0.001,
                    help="默认 0.001（评测口径，对齐基线 conf=0.001）；冒烟测试可显式给 0.3")
    ap.add_argument("--nms", type=float, default=0.7)
    ap.add_argument("--limit", type=int, default=0, help="每个序列只跑前 N 帧（冒烟测试用）")
    ap.add_argument("--half", action="store_true",
                    help="只跑 val_half 后半段（第 seqLength//2+1 帧起），帧号从 1 重新编号。"
                         "MOT17 的 TrackEval gt 是后半段重新编号的，不加这个参数会整体错位半个序列")
    ap.add_argument("--core", default="0_1_2", help="NPU 核掩码：0_1_2 / 0 / ALL")
    args = ap.parse_args()

    seqs = [s.strip() for s in args.seqs.split(",") if s.strip()]
    os.makedirs(args.out_dir, exist_ok=True)

    rk = RKNNLite()
    assert rk.load_rknn(args.rknn) == 0, "load_rknn 失败（确认 Lite2 是 2.3.2）"
    mask = getattr(RKNNLite, f"NPU_CORE_{args.core}")
    assert rk.init_runtime(core_mask=mask) == 0, "init_runtime 失败"
    print(f"[info] 模型 {args.rknn}  size={args.size}  score>{args.score}  nms={args.nms}")

    total = 0
    for seq in seqs:
        img_dir = os.path.join(args.root, seq, "img1")
        if not os.path.isdir(img_dir):
            raise SystemExit(f"目录不存在: {img_dir}")
        names = sorted(n for n in os.listdir(img_dir) if n.lower().endswith((".jpg", ".png")))
        off = 0
        if args.half:
            off = len(names) // 2
            names = names[off:]
            print(f"[info] {seq}: val_half 模式，跳过前 {off} 帧，从 {names[0]} 开始")
        if args.limit:
            names = names[: args.limit]
        out_path = os.path.join(args.out_dir, f"{seq}.txt")
        n_box = 0
        with open(out_path, "w", encoding="utf-8") as f:
            for k, fn in enumerate(names):
                p = os.path.join(img_dir, fn)
                x, r, (H, W) = preprocess(p, args.size)
                outs = rk.inference(inputs=[x[None]], data_format="nhwc")
                if outs is None:
                    raise RuntimeError(f"推理返回空: {p}")
                b, s = nms(*decode6(outs), args.score, args.nms)
                if len(b):
                    b = b / r                                   # 反算回原图
                    # 注意：这里**不裁剪**。MOT17 的 GT 允许框超出画面（如 MOT17-04 的
                    # gt 框底边到 1188，画面高 1080），基线检测也原样保留。
                    # 一旦 clip 到 [0, H-1]，框会被截短，IoU 从 0.96 掉到 0.07。
                    fid = int(os.path.splitext(fn)[0]) - off
                    for (x1, y1, x2, y2), sc in zip(b, s):
                        w_, h_ = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
                        f.write(f"{fid},-1,{x1:.2f},{y1:.2f},{w_:.2f},{h_:.2f},{sc:.4f},-1,-1,-1\n")
                    n_box += len(b)
                if (k + 1) % 50 == 0:
                    print(f"  {seq}: {k + 1}/{len(names)}  累计框 {n_box}")
        total += n_box
        print(f"[done] {seq}: {len(names)} 帧，{n_box} 框 -> {out_path}")

    rk.release()
    print(f"[all done] 共 {total} 框，输出目录 {args.out_dir}")


if __name__ == "__main__":
    main()
