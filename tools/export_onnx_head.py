"""YOLOX 导出图改造：砍掉图内 decode/NMS，输出 6 个原始张量（RKNN 部署用）。

在 yolox-export 环境、ByteTrack 仓库根目录下运行：
    python tools\\export_onnx_head.py -f exps\\example\\mot\\yolox_s_mot17.py ^
        -c YOLOX_outputs\\yolox_s_mot17\\best_ckpt.pth.tar --size 640

输出（每个尺度一组，顺序固定）：
    reg_0 [1,4,H0,W0]   objcls_0 [1,2,H0,W0]
    reg_1 [1,4,H1,W1]   objcls_1 [1,2,H1,W1]
    reg_2 [1,4,H2,W2]   objcls_2 [1,2,H2,W2]
objcls 内部通道序为 [obj, cls]，nc=1 时通道数 2。
"""

import argparse
import os
import types

import torch
import torch.nn as nn

from yolox.exp import get_exp


def patch_head(head):
    """替换 head.forward 的 eval 分支：只留卷积 + sigmoid，砍掉 cat/flatten/permute。"""

    def forward(self, xin, labels=None, imgs=None):
        outs = []
        for k, (cls_conv, reg_conv, stride_this_level, x) in enumerate(
            zip(self.cls_convs, self.reg_convs, self.strides, xin)
        ):
            x = self.stems[k](x)
            cls_out = self.cls_preds[k](cls_conv(x))          # [1, nc, H, W]
            reg_feat = reg_conv(x)
            reg_out = self.reg_preds[k](reg_feat)             # [1, 4,  H, W]
            obj_out = self.obj_preds[k](reg_feat)             # [1, 1,  H, W]
            outs.append(reg_out)                              # reg 单独一路
            outs.append(torch.cat([obj_out.sigmoid(), cls_out.sigmoid()], 1))
        return tuple(outs)                                    # 6 个输出

    head.forward = types.MethodType(forward, head)
    head.decode_in_inference = False


def find_stem(model):
    """往下找 CSPDarknet 的 stem。

    YOLOX -> YOLOPAFPN(名字也叫 backbone) -> CSPDarknet(.stem)，所以不能只看
    model.backbone.stem（那层是 YOLOPAFPN，没有 stem）。返回 (owner, stem)。
    """
    mod = model
    for _ in range(4):
        if hasattr(mod, "stem"):
            return mod, mod.stem
        nxt = getattr(mod, "backbone", None)
        if nxt is None:
            break
        mod = nxt
    return None, None


def replace_focus(model):
    """Focus(slice+cat) -> PixelUnshuffle(2) + 同一个卷积，带数值一致性校验。

    YOLOX 三档（nano/tiny/s）的 CSPDarknet 都以 Focus 为 stem，卷积核 3x3、
    stride 1，所以三档都需要做这个替换；不做的话 slice+cat 会留在图里。
    """
    owner, stem = find_stem(model)
    if stem is None or type(stem).__name__ != "Focus":
        print(f"[focus] 未找到 Focus（stem 类型 {type(stem).__name__}），跳过替换")
        return False

    base = stem.conv                      # BaseConv(c1=in*4, c2=out, k)
    conv = base.conv                      # nn.Conv2d
    if conv.in_channels % 4:
        print(f"[focus] in_channels={conv.in_channels} 不是 4 的倍数，跳过替换")
        return False
    c_in = conv.in_channels // 4

    # YOLOX Focus 的拼接顺序：TL, BL, TR, BR   (network_blocks.py:201-207)
    # PixelUnshuffle 的通道顺序：按通道优先生成，k = c*4 + p，p 取 TL, TR, BL, BR
    focus_order = ["TL", "BL", "TR", "BR"]
    pu_order = ["TL", "TR", "BL", "BR"]
    branch = [focus_order.index(k) for k in pu_order]          # [0, 2, 1, 3]
    perm = [branch[p] * c_in + c for c in range(c_in) for p in range(4)]

    # 关键：Conv 与旧 Focus 共享同一个 module，置换是原地改权重，
    # 所以必须先拿"置换前"的输出做参照，否则等于拿改过的尺子量自己。
    probe = torch.rand(1, 3, 96, 96) * 255.0
    with torch.no_grad():
        ref = stem(probe).clone()

    with torch.no_grad():
        conv.weight.data = conv.weight.data[:, perm, :, :].contiguous()

    class UnshuffleStem(nn.Module):
        def __init__(self, unshuffle, base_conv):
            super().__init__()
            self.unshuffle = unshuffle
            self.base = base_conv          # 复用原 BaseConv，权重共享

        def forward(self, x):
            return self.base(self.unshuffle(x))

    new_stem = UnshuffleStem(nn.PixelUnshuffle(2), base).eval()

    with torch.no_grad():
        diff = (new_stem(probe) - ref).abs().max().item()
        scale = ref.abs().max().item()
    # 通道置换会改变卷积的累加顺序，float32 下必然有 1e-3 量级的舍入差，
    # 所以按相对误差判，绝对阈值会把正确实现误判为失败。
    tol = 1e-4 * max(scale, 1.0)
    print(f"[focus] 等价替换 max|diff| = {diff:.3e}（相对 {diff / max(scale, 1e-9):.2e}）")
    if diff >= tol:
        raise AssertionError("Focus 等价替换校验失败：核对 Focus 拼序，或改用 --no-focus")
    owner.stem = new_stem
    print("[focus] 已替换为 PixelUnshuffle(2) + 原卷积")
    return True


def main():
    ap = argparse.ArgumentParser("YOLOX RKNN export")
    ap.add_argument("-f", "--exp", required=True, help="exps/example/mot/yolox_*_mot17.py")
    ap.add_argument("-c", "--ckpt", required=True, help="best_ckpt.pth.tar")
    ap.add_argument("--size", type=int, required=True, choices=[416, 640],
                    help="导出输入尺寸，显式给，不读 exp.test_size")
    ap.add_argument("--output-dir", default=r"D:\毕设\work\onnx")
    ap.add_argument("--name", default=None, help="输出文件名前缀，默认取 exp 文件名")
    ap.add_argument("--opset", type=int, default=11)
    ap.add_argument("--no-focus", action="store_true", help="保留原 Focus，不做等价替换")
    args = ap.parse_args()

    exp = get_exp(args.exp, None)
    model = exp.get_model()
    ckpt = torch.load(args.ckpt, map_location="cpu")
    model.load_state_dict(ckpt.get("model", ckpt))
    model.eval()
    print(f"[exp] {args.exp}  size={args.size}  nc={exp.num_classes}")

    if not args.no_focus:
        replace_focus(model)
    patch_head(model.head)

    dummy = torch.rand(1, 3, args.size, args.size) * 255.0
    name = args.name or os.path.splitext(os.path.basename(args.exp))[0]
    os.makedirs(args.output_dir, exist_ok=True)
    out = os.path.join(args.output_dir, f"{name}_{args.size}.onnx")

    with torch.no_grad():
        torch.onnx.export(
            model, dummy, out,
            opset_version=args.opset,
            input_names=["images"],
            output_names=["reg_0", "objcls_0", "reg_1", "objcls_1", "reg_2", "objcls_2"],
            do_constant_folding=True,
        )

    # 自检：输出形状 + 无外置权重
    import onnx
    m = onnx.load(out)
    for o, i in zip(m.graph.output, range(len(m.graph.output))):
        dims = [d.dim_value for d in o.type.tensor_type.shape.dim]
        print(f"out: {o.name:10s} {dims}")
    if os.path.exists(out + ".data"):
        raise SystemExit("检测到 .data 外置权重：torch 版本不是 2.0.0，回 yolox-export 重导")
    print(f"saved: {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
