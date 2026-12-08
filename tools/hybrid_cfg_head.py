# -*- coding: utf-8 -*-
"""生成混合量化配置（head 全 FP16 版）：筛选 /head/ 下所有不含 dconv 的层，设为 float16。

用法（VM，~/mot_rknn 下）：
  python hybrid_cfg_head.py yolox_nano_mot17_416.quantization.cfg nano_hybrid_head.quantization.cfg
"""
import sys


def main():
    src, dst = sys.argv[1], sys.argv[2]
    lines = open(src, encoding="utf-8").read().splitlines()

    idx = None
    for i, ln in enumerate(lines):
        if ln.startswith("quantize_parameters:"):
            idx = i
            break
    if idx is None:
        raise SystemExit("找不到 quantize_parameters: 行")

    names = []
    for ln in lines[idx:]:
        s = ln.strip()
        if s.startswith("/") and s.endswith(":"):
            name = s[:-1]
            if name.startswith("/head/") and "dconv" not in name:
                names.append(name)

    seen, uniq = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            uniq.append(n)

    head = ["custom_quantize_layers:"]
    head += [f"    {n}: float16" for n in uniq]
    out = head + lines[idx:]
    open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")

    print(f"[ok] 写入 {dst}，共 {len(uniq)} 层设为 float16：")
    for n in uniq:
        print("  ", n)


if __name__ == "__main__":
    main()
