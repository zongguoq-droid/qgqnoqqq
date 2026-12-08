# -*- coding: utf-8 -*-
"""
YOLOX-MOT 的 RKNN 转换（fp / i8 两种模式）
放在 ~/mot_rknn/ 下运行，在 conda 环境 RKNN-Toolkit2-2.3.2 里。

预处理口径与训练侧 yolox data_augment.preproc 等价：
  输入 uint8 NHWC，RGB（BGR 已在 preprocess 里反转）
  mean = 0.485/0.456/0.406 × 255
  std  = 0.229/0.224/0.225 × 255
实测等价误差 max|Δ| = 2.38e-07（D:\\毕设\\03-毕设-实验数据与产出\\work\\tools\\check_preproc.py）
"""
import argparse
import os
import sys

from rknn.api import RKNN

MEAN = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]


def build(args):
    if not os.path.exists(args.onnx):
        sys.exit(f"[error] onnx 不存在: {args.onnx}")
    if args.mode == "i8" and not args.calib:
        sys.exit("[error] i8 模式必须给 --calib")
    if args.mode == "i8" and not os.path.exists(args.calib):
        sys.exit(f"[error] 校准清单不存在: {args.calib}")

    print(f"[info] mode={args.mode}  onnx={args.onnx}  ({os.path.getsize(args.onnx)/1e6:.1f} MB)")

    rknn = RKNN(verbose=True)
    cfg = dict(
        mean_values=MEAN,
        std_values=STD,
        target_platform="rk3588",
        optimization_level=args.opt_level,
        compress_weight=True,
        single_core_mode=args.single_core,
    )
    if args.mode == "i8":
        cfg.update(
            quantized_dtype="asymmetric_quantized-8",
            quantized_algorithm=args.algorithm,
            quantized_method="channel",
        )
    ret = rknn.config(**cfg)
    if ret != 0:
        sys.exit(f"[error] rknn.config 失败, ret={ret}")

    ret = rknn.load_onnx(model=args.onnx)
    if ret != 0:
        sys.exit(f"[error] load_onnx 失败, ret={ret}（若报 unsupported op，回 Windows 用 --no-focus 重导）")

    do_q = args.mode == "i8"
    ret = rknn.build(do_quantization=do_q, dataset=args.calib if do_q else None)
    if ret != 0:
        sys.exit(f"[error] build 失败, ret={ret}")

    if args.snapshot:
        print(f"[info] accuracy_analysis -> {args.snapshot}")
        ret = rknn.accuracy_analysis(
            inputs=args.snapshot_list or None,
            output_dir=args.snapshot,
            target=None,
        )
        if ret != 0:
            print(f"[warn] accuracy_analysis 失败, ret={ret}，继续导出")

    if args.memory:
        try:
            rknn.eval_memory()
        except Exception as e:
            print(f"[warn] eval_memory 跳过: {e}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    ret = rknn.export_rknn(args.out)
    if ret != 0:
        sys.exit(f"[error] export_rknn 失败, ret={ret}")

    print(f"[ok] exported: {args.out}  ({os.path.getsize(args.out)/1e6:.1f} MB)")
    rknn.release()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--onnx", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--mode", choices=["fp", "i8"], default="fp")
    p.add_argument("--opt-level", dest="opt_level", type=int, default=3, choices=[0, 1, 2, 3],
                   help="optimization_level，3=速度优先（默认），0=关闭影响精度的优化规则")
    p.add_argument("--single-core", dest="single_core", action="store_true",
                   help="单 NPU 核模式，避免多核切分带来的精度差异")
    p.add_argument("--calib", default="", help="i8 模式：校准图片清单 txt（VM 绝对路径）")
    p.add_argument("--algorithm", default="normal", choices=["normal", "mmse", "kl_divergence"])
    p.add_argument("--snapshot", default="", help="accuracy_analysis 输出目录")
    p.add_argument("--snapshot-list", dest="snapshot_list", nargs="*", default=[])
    p.add_argument("--memory", action="store_true")
    build(p.parse_args())
