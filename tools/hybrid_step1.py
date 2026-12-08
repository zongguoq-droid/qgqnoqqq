# -*- coding: utf-8 -*-
"""混合量化 step1：自动生成混合量化建议配置（proposal=True）。

用法（VM，~/mot_rknn 下，产物会落在当前目录）：
  python hybrid_step1.py --onnx onnx/yolox_nano_mot17_416.onnx \
      --calib calib/mot_calib_30_416.txt --proposal-size 20
"""
import argparse

from rknn.api import RKNN

MEANS = [[123.675, 116.28, 103.53]]
STD = [[58.395, 57.12, 57.375]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--calib", required=True)
    ap.add_argument("--proposal-size", dest="proposal_size", type=int, default=20,
                    help="生成建议时用多少张图评估")
    args = ap.parse_args()

    rk = RKNN(verbose=True)
    ret = rk.config(mean_values=MEANS, std_values=STD, target_platform="rk3588",
                    optimization_level=3, compress_weight=True,
                    quantized_dtype="asymmetric_quantized-8",
                    quantized_algorithm="normal", quantized_method="channel")
    assert ret == 0, f"config 失败 {ret}"

    ret = rk.load_onnx(model=args.onnx)
    assert ret == 0, f"load_onnx 失败 {ret}"

    ret = rk.hybrid_quantization_step1(
        dataset=args.calib,
        proposal=True,
        proposal_dataset_size=args.proposal_size)
    assert ret == 0, f"step1 失败 {ret}"

    rk.release()
    print("[ok] step1 完成，当前目录下应生成 .model / .data / .quantization.cfg")


if __name__ == "__main__":
    main()
