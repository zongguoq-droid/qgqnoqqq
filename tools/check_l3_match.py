# -*- coding: utf-8 -*-
"""L3 输出重排检查：打印「板端输出 × 模拟器输出」的 cosine 匹配矩阵。

用途：排除 compare_l3.py 按索引比对时，因 RKNN 重排输出顺序导致的误判。
用法（VM，先 conda activate RKNN-Toolkit2-2.3.2）：
  python check_l3_match.py --onnx onnx/yolox_nano_mot17_416.onnx \
      --board align/board_nano_fp.npz --list align/list_416.txt --size 416
"""
import argparse

import cv2
import numpy as np
from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]


def align_shape(a, ref):
    """板端 NHWC -> 模拟器 NCHW；不兼容时返回 None。"""
    if a.shape == ref.shape:
        return a
    if a.ndim == 4 and a.shape[0] == ref.shape[0]:
        if a.shape[1] == ref.shape[1]:
            return a
        if a.shape[3] == ref.shape[1]:
            return a.transpose(0, 3, 1, 2)
    return None


def cosine(x, y):
    x = x.reshape(-1).astype(np.float64)
    y = y.reshape(-1).astype(np.float64)
    nx, ny = np.linalg.norm(x), np.linalg.norm(y)
    if nx == 0 or ny == 0:
        return 1.0 if nx == ny else 0.0
    return float(x @ y / (nx * ny))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--board", required=True)
    ap.add_argument("--list", required=True)
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 张，0=全部")
    ap.add_argument("--calib", default="", help="给定时模拟器侧按 INT8 量化构建（校准清单 txt）")
    ap.add_argument("--opt-level", dest="opt_level", type=int, default=3, choices=[0, 1, 2, 3],
                    help="与转换时保持一致的 optimization_level")
    ap.add_argument("--single-core", dest="single_core", action="store_true",
                    help="与转换时保持一致的单核模式")
    args = ap.parse_args()

    files = [l.strip() for l in open(args.list, encoding="utf-8") if l.strip()]
    if args.limit:
        files = files[: args.limit]
    print(f"[info] {len(files)} 张")

    # ---- 模拟器一侧 ----
    rk = RKNN(verbose=False)
    rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
              optimization_level=args.opt_level, compress_weight=True,
              single_core_mode=args.single_core)
    assert rk.load_onnx(model=args.onnx) == 0
    if args.calib:
        assert rk.build(do_quantization=True, dataset=args.calib) == 0
    else:
        assert rk.build(do_quantization=False) == 0
    assert rk.init_runtime(target=None) == 0

    sim = None
    for i, p in enumerate(files):
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None:
            raise IOError(p)
        x = np.ascontiguousarray(img[:, :, ::-1])[None]
        outs = rk.inference(inputs=[x], data_format="nhwc")
        if sim is None:
            sim = [np.zeros((len(files),) + np.asarray(o).shape, np.float32) for o in outs]
            print("[info] 模拟器输出顺序:", [tuple(np.asarray(o).shape) for o in outs])
        for j, o in enumerate(outs):
            sim[j][i] = np.asarray(o).reshape(sim[j][i].shape)
    rk.release()

    # ---- 板端一侧 ----
    d = np.load(args.board)
    keys = sorted(d.files, key=lambda k: int(k.replace("out", "")))
    board = [d[k] for k in keys]
    print("[info] 板端输出顺序:", [tuple(b.shape) for b in board])
    print("[info] 板端 dtype:", sorted({str(b.dtype) for b in board}))

    nB, nS = len(board), len(sim)
    mat = np.full((nB, nS), np.nan)
    for ib in range(nB):
        for js in range(nS):
            b = align_shape(board[ib], sim[js])
            if b is None:
                continue
            cs = [cosine(b[k], sim[js][k]) for k in range(len(files))]
            mat[ib, js] = float(np.mean(cs))

    print("\n=== 匹配矩阵（行=板端 out_i，列=模拟器 out_j，值=平均 cosine）===")
    print("         " + "".join(f"  sim{j:<12}" for j in range(nS)))
    for ib in range(nB):
        cells = []
        for js in range(nS):
            cells.append("      --      " if np.isnan(mat[ib, js]) else f"{mat[ib, js]:<15.6f}")
        print(f"board{ib:<2} " + "".join(cells))

    print("\n=== 每行最佳匹配 ===")
    remap = []
    for ib in range(nB):
        js = int(np.nanargmax(mat[ib]))
        remap.append(js)
        flag = "" if js == ib else "  <-- 顺序不同"
        print(f"board{ib} -> sim{js}  cosine={mat[ib, js]:.6f}{flag}")
    print("\n重排映射:", remap)
    if remap == list(range(nB)):
        print("结论：输出顺序与索引一致，不是错位问题。")
    else:
        print("结论：存在重排，compare_l3.py 的按索引比对会误判；需按上方映射重排后再比。")


if __name__ == "__main__":
    main()
