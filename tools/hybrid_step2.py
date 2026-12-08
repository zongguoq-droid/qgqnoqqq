# -*- coding: utf-8 -*-
"""混合量化 step2：按自定义 cfg 编译并导出 rknn。

用法（VM，~/mot_rknn 下）：
  python hybrid_step2.py --model yolox_nano_mot17_416.model \
      --data yolox_nano_mot17_416.data \
      --cfg nano_hybrid_custom.quantization.cfg \
      --out rknn/yolox_nano_mot17_i8_hybrid.rknn
"""
import argparse
import os

from rknn.api import RKNN


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="step1 产出的 .model")
    ap.add_argument("--data", required=True, help="step1 产出的 .data")
    ap.add_argument("--cfg", required=True, help="量化配置 .quantization.cfg")
    ap.add_argument("--out", required=True, help="输出 rknn 路径")
    args = ap.parse_args()

    for p in (args.model, args.data, args.cfg):
        if not os.path.exists(p):
            raise SystemExit(f"[error] 文件不存在: {p}")

    rk = RKNN(verbose=True)
    ret = rk.hybrid_quantization_step2(
        model_input=args.model,
        data_input=args.data,
        model_quantization_cfg=args.cfg)
    assert ret == 0, f"step2 失败 {ret}"

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    ret = rk.export_rknn(args.out)
    assert ret == 0, f"export_rknn 失败 {ret}"

    rk.release()
    print(f"[ok] {args.out}  {os.path.getsize(args.out)/1e6:.2f} MB")


if __name__ == "__main__":
    main()
