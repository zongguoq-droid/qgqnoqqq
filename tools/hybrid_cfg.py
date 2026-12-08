# -*- coding: utf-8 -*-
"""生成自定义混合量化配置：只把 6 个输出节点设 float16，其余保持 int8。

做法：保留原 cfg 的 quantize_parameters 段（每层量化参数），
把开头的 custom_quantize_layers 段替换成我们指定的清单。

用法（VM，~/mot_rknn 下）：
  python hybrid_cfg.py yolox_nano_mot17_416.quantization.cfg nano_hybrid_custom.quantization.cfg
"""
import sys

LAYERS = [
    "reg_0_int8", "reg_1_int8", "reg_2_int8",
    "objcls_0_int8", "objcls_1_int8", "objcls_2_int8",
]


def main():
    src, dst = sys.argv[1], sys.argv[2]
    lines = open(src, encoding="utf-8").read().splitlines()

    idx = None
    for i, ln in enumerate(lines):
        if ln.startswith("quantize_parameters:"):
            idx = i
            break
    if idx is None:
        raise SystemExit("找不到 quantize_parameters: 行，cfg 格式和预期不符")

    head = ["custom_quantize_layers:"]
    head += [f"    {name}: float16" for name in LAYERS]

    out = head + lines[idx:]
    open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print(f"[ok] 写入 {dst}")
    print("    替换 custom_quantize_layers 为:")
    for name in LAYERS:
        print("      ", name, ": float16")


if __name__ == "__main__":
    main()
