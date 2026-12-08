"""导出环境自检：一条命令确认 yolox-export 是否满足阶段三的全部硬性要求。

用法（在仓库根目录、yolox-export 环境）：
    python tools\\check_export_env.py
    python tools\\check_export_env.py --exp exps\\example\\mot\\yolox_tiny_mot17.py

检查项：
  1. Python 3.10
  2. torch 2.0.0（版本高于 2.0.0 会导致 .data 外置权重 -> INT8 量化 NaN）
  3. torchvision 0.15.1、numpy < 2
  4. onnx 1.18.0、onnxruntime（L1 对齐要用）
  5. yolox 是否 import 到仓库内版本（而非 pip 装的 Megvii 版）
  6. exp 能否构建模型、参数量是否正常
  7. best_ckpt 是否存在（给了 --exp 就按同名目录找）
  8. 端到端小尺寸导出：6 个输出、无 .data、图内无 NMS/Transpose
  9. onnxruntime 与 PyTorch 逐输出余弦相似度（验证改造没伤数值）
"""

import argparse
import importlib
import os
import sys
import tempfile
import time

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(TOOLS_DIR)

EXPECT_PY = (3, 10)
EXPECT_TORCH = "2.0.0"
EXPECT_TV = "0.15.1"
EXPECT_ONNX = "1.18.0"

_rows = []


def report(level, name, value, hint=""):
    _rows.append((level, name, value, hint))
    line = f"[{level:4s}] {name:20s} {value}"
    print(line)
    if hint and level in ("FAIL", "WARN"):
        print(f"       -> {hint}")


def safe(fn, name, default_level="FAIL"):
    try:
        return fn()
    except Exception as e:
        report(default_level, name, f"异常：{type(e).__name__}: {e}")
        return None


def main():
    t0 = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", default=r"exps\example\mot\yolox_s_mot17.py")
    ap.add_argument("--size", type=int, default=128, help="自检导出的输入尺寸，默认 128")
    ap.add_argument("--no-ort", action="store_true", help="跳过 onnxruntime 数值比对")
    args = ap.parse_args()

    print("=" * 68)
    print("导出环境自检（yolox-export）")
    print(f"仓库根目录: {REPO_DIR}")
    print("=" * 68)

    # 0. 环境位置
    report("INFO", "python", f"{sys.version.split()[0]}  ({sys.executable})")
    report("INFO", "conda 环境", os.environ.get("CONDA_DEFAULT_ENV", "<未激活 conda 环境>"))

    # 1. Python 版本
    if sys.version_info[:2] == EXPECT_PY:
        report("OK", "python 版本", sys.version.split()[0])
    else:
        report("FAIL", "python 版本", sys.version.split()[0], "必须是 3.10，cp310 轮子的前提")

    # 2. torch
    torch = safe(lambda: importlib.import_module("torch"), "import torch", "FAIL")
    if torch is not None:
        ver = torch.__version__
        if ver.startswith(EXPECT_TORCH):
            report("OK", "torch", ver)
        else:
            report("FAIL", "torch", ver,
                   f"必须 2.0.0（当前 {ver.split('+')[0]}），否则导出 .data 外置权重，INT8 量化报 NaN")

    # 3. torchvision / numpy
    tv = safe(lambda: importlib.import_module("torchvision"), "import torchvision", "WARN")
    if tv is not None:
        if tv.__version__.startswith(EXPECT_TV):
            report("OK", "torchvision", tv.__version__)
        else:
            report("WARN", "torchvision", tv.__version__, f"建议与 torch 2.0.0 配套的 {EXPECT_TV}")

    np = safe(lambda: importlib.import_module("numpy"), "import numpy", "FAIL")
    if np is not None:
        if int(np.__version__.split(".")[0]) < 2:
            report("OK", "numpy", np.__version__)
        else:
            report("FAIL", "numpy", np.__version__,
                   "必须 <2（RKNN-Toolkit2 上限 1.26.4），且 torch 2.0.0 按 numpy 1.x ABI 编译")

    # 4. onnx / onnxruntime
    onnx = safe(lambda: importlib.import_module("onnx"), "import onnx", "FAIL")
    if onnx is not None:
        if onnx.__version__ == EXPECT_ONNX:
            report("OK", "onnx", onnx.__version__)
        else:
            report("WARN", "onnx", onnx.__version__, f"阶段一锁定 {EXPECT_ONNX}，与转换侧保持一致")

    ort = None
    if not args.no_ort:
        ort = safe(lambda: importlib.import_module("onnxruntime"), "import onnxruntime", "WARN")
        if ort is not None:
            report("OK", "onnxruntime", ort.__version__)
        else:
            report("WARN", "onnxruntime", "未安装", "L1 对齐要用：pip install onnxruntime -i https://mirrors.aliyun.com/pypi/simple/")

    # 5. yolox 来源
    if REPO_DIR not in sys.path:
        sys.path.insert(0, REPO_DIR)
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    yolox = safe(lambda: importlib.import_module("yolox"), "import yolox", "FAIL")
    if yolox is not None:
        f = getattr(yolox, "__file__", "") or ""
        if os.path.abspath(f).startswith(REPO_DIR):
            report("OK", "yolox 来源", "仓库内版本")
        else:
            report("FAIL", "yolox 来源", f, "import 到了 pip 装的 Megvii 版，会报 'Namespace' object has no attribute 'cache'")
        pypath = os.environ.get("PYTHONPATH", "")
        if REPO_DIR.lower() in pypath.lower():
            report("OK", "PYTHONPATH", "已指向仓库根目录")
        else:
            report("WARN", "PYTHONPATH", pypath or "<空>",
                   f"运行导出前需 set PYTHONPATH={REPO_DIR}，否则子进程会 import 错版本")

    # 6. 构建 exp 模型
    if torch is None or yolox is None:
        report("SKIP", "模型构建", "前置失败，跳过")
        _summary(t0)
        return

    try:
        from yolox.exp import get_exp
    except Exception as e:
        report("FAIL", "yolox.exp 导入", f"{type(e).__name__}: {e}",
               "缺依赖，按报错补：pip install tabulate / loguru / pycocotools 等")
        _summary(t0)
        return
    exp_path = args.exp if os.path.isabs(args.exp) else os.path.join(REPO_DIR, args.exp)
    if not os.path.exists(exp_path):
        report("FAIL", "exp 文件", exp_path, "路径不存在，检查 --exp")
        _summary(t0)
        return
    exp = get_exp(exp_path, None)
    report("OK", "exp 文件", os.path.basename(exp_path))

    try:
        model = exp.get_model()
        model.eval()
        n_param = sum(p.numel() for p in model.parameters()) / 1e6
        head_attrs = [a for a in ("stems", "cls_convs", "reg_convs", "reg_preds", "obj_preds") if hasattr(model.head, a)]
        if len(head_attrs) == 5:
            report("OK", "head 结构", f"{n_param:.2f} M 参数，nc={exp.num_classes}")
        else:
            report("FAIL", "head 结构", f"缺属性：{head_attrs}", "该版本的 head 字段名不同，export_onnx_head.py 需适配")
            _summary(t0)
            return
        _m, _stem = model, None
        for _ in range(4):
            if hasattr(_m, "stem"):
                _stem = _m.stem
                break
            _m = getattr(_m, "backbone", None)
            if _m is None:
                break
        report("INFO", "backbone.stem", type(_stem).__name__)   # YOLOX 三档都是 Focus
    except Exception as e:
        report("FAIL", "模型构建", f"{type(e).__name__}: {e}")
        _summary(t0)
        return

    # 7. checkpoint
    ckpt_dir = os.path.join(REPO_DIR, "YOLOX_outputs", exp.exp_name)
    candidates = [os.path.join(ckpt_dir, n) for n in ("best_ckpt.pth.tar", "latest_ckpt.pth.tar", "best_ckpt.pth")]
    ckpt = next((c for c in candidates if os.path.exists(c)), None)
    if ckpt:
        try:
            ck = torch.load(ckpt, map_location="cpu")
            model.load_state_dict(ck.get("model", ck))
            report("OK", "checkpoint", os.path.basename(ckpt))
        except Exception as e:
            report("FAIL", "checkpoint 加载", f"{type(e).__name__}: {e}")
    else:
        report("WARN", "checkpoint", "未找到", f"{ckpt_dir} 下无 best_ckpt.pth.tar，本次用随机权重做图结构自检")
        if os.path.isdir(ckpt_dir):
            report("WARN", "weights", "随机初始化", "图结构可查，但数值比对无意义")

    # 8. 端到端导出
    try:
        import export_onnx_head as eoh
        report("OK", "导出脚本", "tools/export_onnx_head.py 可导入")
    except Exception as e:
        report("FAIL", "导出脚本", f"{type(e).__name__}: {e}", "缺少 tools/export_onnx_head.py")
        _summary(t0)
        return

    if not args.size % 32 == 0:
        report("FAIL", "自检尺寸", str(args.size), "必须是 32 的倍数")
        _summary(t0)
        return

    try:
        eoh.replace_focus(model)
        report("OK", "Focus 替换", "PixelUnshuffle 等价替换通过")
    except Exception as e:
        report("FAIL", "Focus 替换", f"{type(e).__name__}: {e}", "用 --no-focus 重导可绕过，但 Focus 会留在图里，NPU 上偏慢")
    eoh.patch_head(model.head)

    dummy = torch.rand(1, 3, args.size, args.size) * 255.0
    tmp_path = os.path.join(tempfile.gettempdir(), f"_export_check_{args.size}.onnx")
    try:
        with torch.no_grad():
            t_export = time.time()
            torch.onnx.export(
                model, dummy, tmp_path, opset_version=11,
                input_names=["images"],
                output_names=["reg_0", "objcls_0", "reg_1", "objcls_1", "reg_2", "objcls_2"],
                do_constant_folding=True,
            )
            report("OK", "导出耗时", f"{time.time() - t_export:.1f} s")
    except Exception as e:
        report("FAIL", "ONNX 导出", f"{type(e).__name__}: {e}")
        _summary(t0)
        return

    data_flag = os.path.exists(tmp_path + ".data")
    if data_flag:
        report("FAIL", "外置权重", "存在 .onnx.data", "torch 不是 2.0.0，或导出路径含中文以外的问题")
    else:
        report("OK", "外置权重", "无 .data（单文件）")

    m = onnx.load(tmp_path)
    try:
        onnx.checker.check_model(m)
        report("OK", "onnx 校验", "checker 通过")
    except Exception as e:
        report("FAIL", "onnx 校验", f"{type(e).__name__}: {e}")

    # 输出形状
    expect = [(4, args.size // 8), (2, args.size // 8),
              (4, args.size // 16), (2, args.size // 16),
              (4, args.size // 32), (2, args.size // 32)]
    outs = m.graph.output
    shapes = [[d.dim_value for d in o.type.tensor_type.shape.dim] for o in outs]
    shape_ok = (len(outs) == 6)
    if shape_ok:
        for s, (c, hw) in zip(shapes, expect):
            shape_ok &= (len(s) == 4 and s[1] == c and s[2] == hw and s[3] == hw)
    if shape_ok:
        report("OK", "输出张量", f"6 个，形状正确（{args.size} 输入）")
        for o, s in zip(outs, shapes):
            print(f"       {o.name:10s} {s}")
    else:
        report("FAIL", "输出张量", f"{len(outs)} 个 {shapes}", "改造未生效或输入尺寸不对，期望 6 个 reg/objcls 交替")

    # 图内杂算子：NMS 必须没有；Transpose 只允许出现在输入侧（PixelUnshuffle 引出）
    nms = [n for n in m.graph.node if n.op_type == "NonMaxSuppression"]
    if nms:
        report("FAIL", "NMS", f"{len(nms)} 个", "NMS 必须移出图，NPU 不支持")
    else:
        report("OK", "NMS", "0 个")

    tr = [n for n in m.graph.node if n.op_type == "Transpose"]
    if not tr:
        report("OK", "Transpose", "0 个")
    elif all(any("unshuffle" in o for o in n.output) for n in tr):
        report("INFO", "Transpose", f"{len(tr)} 个，位于输入侧（PixelUnshuffle）",
               "")
        print("       输入侧 1 个小 Transpose 换掉 4 个 Slice + 1 个大 Concat，是净收益；")
        print("       若 RKNN 转换报该节点不支持，用 --no-focus 回退（Focus 也能跑，只是慢）")
    else:
        report("FAIL", "Transpose", f"{len(tr)} 个，且不在输入侧", "还有 permute 残留在图里")

    # 9. 数值比对
    if ort is not None and shape_ok:
        try:
            sess = ort.InferenceSession(tmp_path, providers=["CPUExecutionProvider"])
            with torch.no_grad():
                t_out = model(dummy)
            o_out = sess.run(None, {"images": dummy.numpy()})
            cos = []
            for a, b in zip(t_out, o_out):
                a = a.numpy().reshape(-1).astype("float64")
                b = b.reshape(-1).astype("float64")
                c = float((a @ b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
                cos.append(c)
            worst = min(cos)
            if worst > 0.999:
                report("OK", "torch vs onnx", f"最小余弦 {worst:.6f}")
            else:
                report("FAIL", "torch vs onnx", f"最小余弦 {worst:.6f}", "导出图与 PyTorch 不一致，先查 Focus 置换与 opset")
        except Exception as e:
            report("WARN", "数值比对", f"{type(e).__name__}: {e}")

    # 清理
    for p in (tmp_path, tmp_path + ".data"):
        if os.path.exists(p):
            os.remove(p)

    _summary(t0)


def _summary(t0):
    fails = [r for r in _rows if r[0] == "FAIL"]
    warns = [r for r in _rows if r[0] == "WARN"]
    print("-" * 68)
    if not fails:
        print(f"结论：通过（{len(warns)} 条警告）  用时 {time.time() - t0:.1f}s")
        if warns:
            print("警告项不影响导出，但建议消除：")
            for _, name, val, _h in warns:
                print(f"  - {name}: {val}")
        print("下一步：python tools\\export_onnx_head.py -f <exp> -c <best_ckpt.pth.tar> --size <416|640>")
    else:
        print(f"结论：不通过（{len(fails)} 项 FAIL，{len(warns)} 项 WARN）  用时 {time.time() - t0:.1f}s")
        for _, name, val, hint in fails:
            print(f"  FAIL {name}: {val}")
            if hint:
                print(f"       -> {hint}")
    print("=" * 68)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
