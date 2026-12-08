# nano 混合量化配置（2026-12-08 从 VM `~/mot_rknn/` 回拷）

用途：论文"nano 量化敏感性分析"三方案的**唯一配置证据** + 可重编译链路。
nano 不进入主表，这里是它的混合量化尝试记录。

## 文件

| 文件 | 说明 |
| --- | --- |
| `yolox_nano_mot17_416.model` | 3.5 MB，`hybrid_quantization_step1` 产物（RKNN 中间格式） |
| `yolox_nano_mot17_416.data` | 850 KB，step1 同时产出的校准统计数据 |
| `yolox_nano_mot17_416.quantization.cfg` | 109 KB，step1 生成的默认模板（含 92 条 `float16`） |
| `nano_hybrid_head.quantization.cfg` | 102 KB，**方案二**：`/head/` 非 depthwise 层全回退 float16（42 条），产出 `yolox_nano_mot17_i8_head.rknn`，板端 57.28% |
| `nano_hybrid_custom.quantization.cfg` | 100 KB，**方案一**：输出节点回退 float16（6 条：3 个尺度 × reg/objcls），产出 `yolox_nano_mot17_i8_hybrid.rknn`，板端 56.67% |

> 历史命令里的 `nano_head_custom.quantization.cfg` 就是 `nano_hybrid_head.quantization.cfg`（同一份配置，归档时改名）。
> 第三个方案（mmse，43.13%）不是混合量化，走 `convert_mot.py --algorithm mmse` + `calib/mot_calib_30_416.txt`（30 张）。

## 重编译（VM，RKNN-Toolkit2-2.3.2 conda 环境）

```bash
cd ~/mot_rknn
# 把 .model / .data / .cfg 放回工作目录（或直接从共享目录读入）
python hybrid_step2.py --model yolox_nano_mot17_416.model --data yolox_nano_mot17_416.data \
    --cfg nano_hybrid_head.quantization.cfg --out rknn/yolox_nano_mot17_i8_head.rknn
```

验证：产物与 `work\rknn\yolox_nano_mot17_i8_head.rknn` 比对 MD5（`3678130085f69f24f22f2b910ce8fc76`，2.63 MiB）。同机同版本下编译应确定；若不一致，先确认 cfg 是否被改动过。

## 数据来源与注意

- 20 张 / 30 张校准清单已归档在 `work\calib\`；300 张场景清单在 `work\calib\mot_calib_300_416.txt`。
- `mot_calib_30_416.txt` 是**旧（泄漏版）300 清单的前 30 行**，与现行 300 清单不同前缀；严格复现 mmse 需要旧图，但 nano 不进主表，影响仅限留档。
- 结论见 `work\logs\量化诊断_阶段三.md` §1、§5.8：三方案均无效（≤1.54 点提升），瓶颈在 depthwise backbone。
