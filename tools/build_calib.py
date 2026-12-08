# -*- coding: utf-8 -*-
"""场景分层校准集生成（方案 §5.2 / 指导 §6.2）。

从 MOT17 / MOT20 train 的 gt 里按三个维度分层抽帧：
  - 人数最多（n_person）
  - 平均可见度最低（mean_vis）
  - 运动模糊最强（Laplacian 方差最小）

支持多个根目录（双源），按 --weights 分配配额；默认按序列数比例。

输出：
  D:\\毕设\\03-毕设-实验数据与产出\\work\\calib\\imgs_416\\*.png
  D:\\毕设\\03-毕设-实验数据与产出\\work\\calib\\imgs_640\\*.png
  D:\\毕设\\03-毕设-实验数据与产出\\work\\calib\\mot_calib_300_416.txt   （VM 绝对路径）
  D:\\毕设\\03-毕设-实验数据与产出\\work\\calib\\mot_calib_300_640.txt
  D:\\毕设\\03-毕设-实验数据与产出\\work\\calib\\calib_frames.csv        （序列,帧号,人数,可见度,模糊度）

用法：
  python D:\\毕设\\03-毕设-实验数据与产出\\work\\tools\\build_calib.py --n 300
"""
import argparse
import os

import cv2
import numpy as np

PAD = 114


def imread_unicode(path):
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite_unicode(path, img_rgb):
    ext = os.path.splitext(path)[1] or ".png"
    ok, buf = cv2.imencode(ext, np.ascontiguousarray(img_rgb[:, :, ::-1]))
    if not ok:
        raise IOError(f"imencode 失败: {path}")
    buf.tofile(path)


def preprocess(img_bgr, size, pad=PAD):
    h, w = img_bgr.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    out = np.full((size, size, 3), pad, dtype=np.uint8)
    out[:nh, :nw] = resized
    return np.ascontiguousarray(out[:, :, ::-1])


def load_gt(gt_path):
    """返回 {frame: [n_person, mean_vis]}，只统计 mark==1 且 class==1 的框。"""
    stat = {}
    if not os.path.exists(gt_path):
        return stat
    with open(gt_path, encoding="utf-8") as f:
        for line in f:
            v = line.strip().split(",")
            if len(v) < 9:
                continue
            fr, mark, cls = int(float(v[0])), int(float(v[6])), int(float(v[7]))
            vis = float(v[8])
            if mark != 1 or cls != 1:
                continue
            s = stat.setdefault(fr, [0, 0.0])
            s[0] += 1
            s[1] += vis
    for fr, s in stat.items():
        s[1] = s[1] / s[0] if s[0] else 0.0
    return stat


def blur_score(img_bgr):
    """越小越糊。缩放后算 Laplacian 方差，省时间。"""
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    scale = 320.0 / max(h, w)
    if scale < 1:
        g = cv2.resize(g, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def read_seq_len(seq_dir):
    p = os.path.join(seq_dir, "seqinfo.ini")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if line.startswith("seqLength="):
                return int(line.split("=", 1)[1])
    return None


def pick(seq_dir, k, half=False):
    gt = load_gt(os.path.join(seq_dir, "gt", "gt.txt"))
    img_dir = os.path.join(seq_dir, "img1")
    frames = sorted(int(os.path.splitext(f)[0]) for f in os.listdir(img_dir) if f.endswith(".jpg"))
    if half:
        # 只取前半段（训练段），避免校准集与 val_half 评测段重叠造成数据泄漏
        seq_len = read_seq_len(seq_dir)
        if seq_len:
            fmax = seq_len // 2
            frames = [f for f in frames if f <= fmax]
            print(f"    [half] {os.path.basename(seq_dir)}: seqLength={seq_len}，只取 1..{fmax}")
    if not frames:
        return []

    # 1) 人数最多 / 2) 可见度最低（仅用 gt 覆盖到的帧）
    have_gt = [f for f in frames if f in gt]
    by_n = sorted(have_gt, key=lambda f: -gt[f][0]) if have_gt else []
    by_vis = sorted(have_gt, key=lambda f: gt[f][1]) if have_gt else []

    # 3) 模糊最强：对抽样帧算（全部帧太慢，取均匀子集）
    cand = frames[:: max(len(frames) // 220, 1)]
    blur = {}
    for f in cand:
        img = imread_unicode(os.path.join(img_dir, f"{f:06d}.jpg"))
        if img is not None:
            blur[f] = blur_score(img)
    by_blur = sorted(blur, key=lambda f: blur[f]) if blur else []

    n_n = max(int(k * 0.47), 1)
    n_v = max(int(k * 0.30), 1)
    n_b = max(int(k * 0.16), 1)

    chosen, seen = [], set()

    def take(lst, cnt):
        for f in lst:
            if len(chosen) >= k:
                return
            if cnt <= 0:
                return
            if f in seen:
                continue
            chosen.append(f)
            seen.add(f)
            cnt -= 1

    take(by_n, n_n)
    take(by_vis, n_v)
    take(by_blur, n_b)

    # 4) 剩余用均匀随机（固定种子，可复现）
    rng = np.random.RandomState(0)
    rest = [f for f in frames if f not in seen]
    rng.shuffle(rest)
    for f in rest:
        if len(chosen) >= k:
            break
        chosen.append(f)
        seen.add(f)

    return [(f, gt.get(f, [0, 0.0]), blur.get(f, -1.0)) for f in sorted(chosen)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", nargs="+",
                    default=[r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot\train",
                             r"D:\毕设\03-毕设-实验数据与产出\work\datasets\mot20\train"],
                    help="可传多个训练集根目录（MOT17 / MOT20）")
    ap.add_argument("--weights", nargs="+", type=float, default=None,
                    help="各 root 的配额占比，默认按序列数比例；双源推荐 0.6 0.4")
    ap.add_argument("--out", default=r"D:\毕设\03-毕设-实验数据与产出\work\calib")
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--vm-dir", default="/home/elf/mot_rknn/calib")
    ap.add_argument("--clean", action="store_true", help="先清空 imgs_* 下的旧图")
    ap.add_argument("--half-roots", nargs="+", default=["datasets\\mot\\train"],
                    help="对这些 root 只取前一半帧（seqLength//2，即训练段）。"
                         "按路径子串匹配，默认只对 MOT17 生效，避免校准集混入 val_half 评测帧。"
                         "传 --half-roots none 可全部关闭")
    args = ap.parse_args()

    groups = []
    for r in args.root:
        if not os.path.isdir(r):
            print(f"[skip] 根目录不存在: {r}")
            continue
        seqs = sorted(d for d in os.listdir(r) if os.path.isdir(os.path.join(r, d)))
        if seqs:
            groups.append((r, seqs))
    if not groups:
        raise SystemExit("没有可用序列")

    if args.weights:
        if len(args.weights) != len(groups):
            raise SystemExit(f"--weights 个数({len(args.weights)}) 与有效 root 数({len(groups)}) 不一致")
        s = sum(args.weights)
        w = [x / s for x in args.weights]
    else:
        tot = sum(len(sq) for _, sq in groups)
        w = [len(sq) / tot for _, sq in groups]

    quota = [int(round(args.n * x)) for x in w]
    quota[0] += args.n - sum(quota)

    # 判断每个 root 是否只取前半段
    half_roots = [] if (args.half_roots and args.half_roots[0].lower() == "none") else (args.half_roots or [])

    def need_half(root):
        norm = root.replace("/", "\\")
        return any(h.replace("/", "\\") in norm for h in half_roots)

    for size in (416, 640):
        d = os.path.join(args.out, f"imgs_{size}")
        os.makedirs(d, exist_ok=True)
        if args.clean:
            for f in os.listdir(d):
                if f.lower().endswith((".png", ".jpg")):
                    os.remove(os.path.join(d, f))

    lists = {416: [], 640: []}
    rows = []
    total = 0
    for (root, seqs), q in zip(groups, quota):
        per, extra = divmod(q, len(seqs))
        hf = need_half(root)
        print(f"[{root}] 配额 {q} 张 / {len(seqs)} 个序列" + ("（限前半段）" if hf else ""))
        for si, seq in enumerate(seqs):
            k = per + (1 if si < extra else 0)
            picked = pick(os.path.join(root, seq), k, half=hf)
            print(f"  {seq}: 取 {len(picked)} 帧")
            for fr, (np_, vis), bl in picked:
                src = os.path.join(root, seq, "img1", f"{fr:06d}.jpg")
                img = imread_unicode(src)
                if img is None:
                    continue
                stem = f"{seq}_{fr:06d}"
                for size in (416, 640):
                    lb = preprocess(img, size)
                    rel = f"imgs_{size}/{stem}.png"
                    imwrite_unicode(os.path.join(args.out, rel), lb)
                    lists[size].append(f"{args.vm_dir}/{rel}")
                rows.append(f"{seq},{fr},{np_},{vis:.4f},{bl:.1f}")
                total += 1

    for size in (416, 640):
        p = os.path.join(args.out, f"mot_calib_{args.n}_{size}.txt")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lists[size]) + "\n")

    with open(os.path.join(args.out, "calib_frames.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("seq,frame,n_person,mean_vis,blur\n" + "\n".join(rows) + "\n")

    # 泄漏自检：统计有多少帧落在 val_half（帧号 > seqLength//2）
    leak = {}
    for r in rows:
        seq, fr = r.split(",")[0], int(r.split(",")[1])
        d = None
        for root, seqs in groups:
            if seq in seqs and need_half(root):
                d = os.path.join(root, seq)
                break
        if d is None:
            continue
        L = read_seq_len(d)
        if L and fr > L // 2:
            leak[seq] = leak.get(seq, 0) + 1
    if leak:
        print("\n[泄漏自检] 失败！以下序列仍有帧落在 val_half: " + str(leak))
    else:
        print("\n[泄漏自检] 通过：受检序列 0 帧落在 val_half")

    print(f"\n共 {total} 帧，来自 {len(groups)} 个数据源、{sum(len(s) for _, s in groups)} 个序列")
    for size in (416, 640):
        n = len(os.listdir(os.path.join(args.out, f"imgs_{size}")))
        print(f"  imgs_{size}: {n} 张, list: {len(lists[size])} 行")


if __name__ == "__main__":
    main()
