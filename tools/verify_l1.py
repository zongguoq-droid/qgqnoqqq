"""L1 精度对齐：PyTorch（改造前/改造后） vs ONNX。

验证两件事：
  1) 导出无损 —— 改造后 PyTorch 的 6 个输出与 ONNX 逐元素 cosine 应 ≈ 1；
  2) 改造无损 —— ONNX 解码出的框与原生 PyTorch 解码出的框应基本重合。

在 yolox 环境、ByteTrack 仓库根目录下运行：
    set PYTHONPATH=<仓库根>
    python tools\\verify_l1.py -f exps\\example\\mot\\yolox_s_mot17.py ^
        -c YOLOX_outputs\\yolox_s_mot17\\best_ckpt.pth.tar ^
        --onnx D:\\毕设\\work\\onnx\\yolox_s_mot17_640.onnx --size 640 --n 50
"""

import argparse
import glob
import os
import sys

import cv2
import numpy as np
import onnxruntime as ort
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from export_onnx_head import patch_head, replace_focus  # noqa: E402
from yolox.exp import get_exp  # noqa: E402

MEANS = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
STRIDES = (8, 16, 32)
OUT_NAMES = ["reg_0", "objcls_0", "reg_1", "objcls_1", "reg_2", "objcls_2"]


def imread_unicode(path, flags=cv2.IMREAD_COLOR):
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), flags)


def preprocess(img_bgr, size, pad=114):
    h, w = img_bgr.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), pad, dtype=np.uint8)
    out[:nh, :nw] = resized
    out = out[:, :, ::-1]                    # BGR -> RGB
    return np.ascontiguousarray(out), r


def to_tensor(nhwc_uint8):
    x = nhwc_uint8.astype(np.float32) / 255.0
    x = (x - MEANS) / STD
    return torch.from_numpy(x.transpose(2, 0, 1)[None]).contiguous()


def decode6(outs):
    """6 张量 -> (xyxy, score)，坐标为输入尺度。"""
    boxes, scores = [], []
    for i, s in enumerate(STRIDES):
        reg = outs[2 * i][0]
        oc = outs[2 * i + 1][0]
        _, h, w = reg.shape
        gy, gx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
        cx = (reg[0] + gx) * s
        cy = (reg[1] + gy) * s
        bw = np.exp(reg[2]) * s
        bh = np.exp(reg[3]) * s
        sc = (oc[0] * oc[1]).reshape(-1)
        b = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1).reshape(-1, 4)
        boxes.append(b)
        scores.append(sc)
    return np.concatenate(boxes), np.concatenate(scores)


def native_boxes(det):
    """原生输出 [N, 5+nc] 的 xywh -> xyxy + score。"""
    cx, cy, bw, bh = det[:, 0], det[:, 1], det[:, 2], det[:, 3]
    sc = det[:, 4] * det[:, 5] if det.shape[1] >= 6 else det[:, 4]
    b = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1)
    return b, sc


def nms(xyxy, scores, score_thr, nms_thr):
    keep = scores > score_thr
    b, s = xyxy[keep], scores[keep]
    if len(b) == 0:
        return b, s
    xywh = np.stack([b[:, 0], b[:, 1], b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]], 1)
    idx = cv2.dnn.NMSBoxes(xywh.tolist(), s.tolist(), score_thr, nms_thr)
    idx = np.array(idx).reshape(-1)
    return b[idx], s[idx]


def iou_matrix(a, b):
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), dtype=np.float32)
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[..., 0] * wh[..., 1]
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (area_a[:, None] + area_b[None, :] - inter + 1e-9)


def match_rate(b_ref, b_tgt, iou_thr=0.9):
    if len(b_ref) == 0:
        return 1.0 if len(b_tgt) == 0 else 0.0
    m = iou_matrix(b_ref, b_tgt)
    used, hit = set(), 0
    for i in range(len(b_ref)):
        for j in np.argsort(-m[i]):
            if m[i, j] < iou_thr:
                break
            if j in used:
                continue
            used.add(j)
            hit += 1
            break
    return hit / len(b_ref)


def cosine(a, b):
    a = a.ravel().astype(np.float64)
    b = b.ravel().astype(np.float64)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def pick_images(root, n):
    files = []
    for seq in sorted(os.listdir(root)):
        d = os.path.join(root, seq, "img1")
        if not os.path.isdir(d):
            continue
        pics = sorted(glob.glob(os.path.join(d, "*.jpg")))
        if pics:
            files.append((seq, pics[len(pics) // 2]))
    out = []
    i = 0
    while len(out) < n and files:
        seq, p = files[i % len(files)]
        out.append((seq, p))
        i += 1
        if i > n * 20:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-f", "--exp", required=True)
    ap.add_argument("-c", "--ckpt", required=True)
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--root", default=r"D:\毕设\work\datasets\mot\test")
    ap.add_argument("--score-thr", type=float, default=0.001)
    ap.add_argument("--nms-thr", type=float, default=0.7)
    ap.add_argument("--match-score", type=float, default=0.3)
    ap.add_argument("--no-focus", action="store_true", help="对照：导出时没用 Focus 替换，这里也不替换")
    args = ap.parse_args()

    exp = get_exp(args.exp, None)
    model = exp.get_model()
    ck = torch.load(args.ckpt, map_location="cpu")
    model.load_state_dict(ck.get("model", ck))
    model.eval()

    sess = ort.InferenceSession(args.onnx, providers=["CPUExecutionProvider"])
    onnx_in = sess.get_inputs()[0].name
    print(f"onnx: {args.onnx}")
    print(f"  in : {onnx_in} {sess.get_inputs()[0].shape}")
    print(f"  out: {[o.name for o in sess.get_outputs()]}\n")

    items = pick_images(args.root, args.n)
    print(f"样本 {len(items)} 张  size={args.size}\n")

    # ---------- 1) 原生 PyTorch 的检测框 ----------
    native = []
    for seq, p in items:
        img = imread_unicode(p)
        x_uint8, _ = preprocess(img, args.size)
        with torch.no_grad():
            det = model(to_tensor(x_uint8))[0].numpy()
        # 原生侧也要过同一套 NMS，否则 8400 个原始框会去比过滤后的结果
        native.append(nms(*native_boxes(det), args.score_thr, args.nms_thr))
    print(f"[1/3] 原生 PyTorch 推理完成（{len(items)} 张）")

    # ---------- 2) 改造后 PyTorch + ONNX 的 6 输出 ----------
    if not args.no_focus:
        replace_focus(model)
    patch_head(model.head)
    model.eval()

    cos_rows = []
    rate_pt_onnx, rate_nat_onnx = [], []
    for idx, (seq, p) in enumerate(items):
        img = imread_unicode(p)
        x_uint8, _ = preprocess(img, args.size)
        xt = to_tensor(x_uint8)

        with torch.no_grad():
            feats = model.backbone(xt)
            outs_pt = [o.numpy() for o in model.head(feats)]
        outs_onnx = sess.run(None, {onnx_in: xt.numpy()})

        cs = [cosine(a, b) for a, b in zip(outs_pt, outs_onnx)]
        cos_rows.append(cs)

        b_pt, s_pt = nms(*decode6(outs_pt), args.score_thr, args.nms_thr)
        b_on, s_on = nms(*decode6(outs_onnx), args.score_thr, args.nms_thr)
        b_nat, s_nat = native[idx]
        m1 = s_pt > args.match_score
        m2 = s_on > args.match_score
        m3 = s_nat > args.match_score
        rate_pt_onnx.append(match_rate(b_pt[m1], b_on[m2]))
        rate_nat_onnx.append(match_rate(b_nat[m3], b_on[m2]))

    cos_arr = np.array(cos_rows)
    print("\n[2/3] 逐输出 cosine（改造后 PyTorch vs ONNX）")
    print(f"{'输出':10s}{'均值':>12s}{'最小':>12s}")
    for i, name in enumerate(OUT_NAMES):
        print(f"{name:10s}{cos_arr[:, i].mean():12.8f}{cos_arr[:, i].min():12.8f}")

    r1 = np.array(rate_pt_onnx)
    r2 = np.array(rate_nat_onnx)
    print("\n[3/3] 检测框一致性（score>%.1f, IoU>0.9 匹配率）" % args.match_score)
    print(f"  改造后 PyTorch vs ONNX : 均值 {r1.mean()*100:6.2f}%   最差 {r1.min()*100:6.2f}%")
    print(f"  原生 PyTorch   vs ONNX : 均值 {r2.mean()*100:6.2f}%   最差 {r2.min()*100:6.2f}%")

    cos_ok = cos_arr.min() > 0.999
    rate_ok = r2.mean() > 0.99
    print("\n" + "=" * 56)
    print(f"结论：{'通过' if cos_ok and rate_ok else '不通过'}"
          f"（cosine>0.999 / 框匹配率>99%）")
    if not cos_ok:
        print("  逐输出 cosine 不足 → 导出环节有问题，先查 Focus 置换")
    if not rate_ok:
        print("  框匹配率不足 → 改造改变了检测结果，先用 --no-focus 重导对比")
    return 0 if (cos_ok and rate_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
