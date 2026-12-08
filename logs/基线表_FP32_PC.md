# FP32 PC 端基线表（全文对比锚点）

> 方案 §4.2 第 4 条。评测协议：MOT17 半训练集验证（train_half 训练 / val_half 验证，7 个 FRCNN 序列，2652 帧）。
> 指标口径：TrackEval（官方预处理 DO_PREPROC=True）。**不与 ByteTrack 论文数字直接比较**（分辨率与训练口径不同）。
> 创建：2026-12-01；最后更新：2026-12-02（三档全部录入）。
> 完成状态：nano ✅、tiny ✅、s ✅ —— **阶段二基线表已闭合**，可进入阶段三。

## 主表

| 模型 | 输入尺寸 | 参数量 | FLOPs | COCO mAP(官方参考) | 微调后 AP50 / AP50:95 | MOTA | IDF1 | HOTA | IDs |
|---|---|---|---|---|---|---|---|---|---|
| YOLOX-Nano | 416×416 | 0.90M | 1.08G | 25.8 | **67.3 / 34.7** | **45.76** | **53.07** | **43.03** | **271** |
| YOLOX-Tiny | 416×416 | 5.03M | 6.44G | 32.8 | **73.7 / 41.5** | **53.08** | **57.72** | **48.11** | **260** |
| **YOLOX-S** | 640×640 | 8.94M | 26.76G | 40.5 | **82.3 / 49.4** | **63.97** | **68.75** | **56.00** | **291** |

## YOLOX-Tiny 行完整记录（2026-12-02 实测）

**训练配置**
- exp：`ByteTrack-main\ByteTrack-main\exps\example\mot\yolox_tiny_mot17.py`
- 数据：MOT17 train_half（2664 帧）训练 / val_half（2652 帧）验证，严格不重叠（与 nano/s 同口径）
- 权重来源：官方 COCO yolox_tiny.pth 微调，person 单类
- 80 epochs 跑满，batch 16，fp16，初始 lr 2.5e-4（随 batch 线性缩放），末轮 1.25e-5（cosine），random_size (10,13)→320–416，workers 4
- 结构确认：日志 Model Summary **Params 5.03M / Gflops 6.44**，与官方 5.06M/6.45G 吻合
- 最佳权重：`YOLOX_outputs\yolox_tiny_mot17\best_ckpt.pth.tar`，best AP 73.66；末 4 次评估 AP50 0.736→0.736→0.736→0.737，约第 75 轮后已收敛（80 轮口径与 nano/s 一致）
- 训练耗时：18:14–20:22，约 **2 小时 08 分**（nano 1h49m、s 约 3h）
- 环境：RTX 4060 Laptop 8GB / torch 2.0.1+cu118 / numpy 1.26.4

**跟踪配置（与 nano/s 完全相同，ByteTrack 默认）**
- track_thresh 0.6 / track_buffer 30 / match_thresh 0.9 / conf 0.001 / nms 0.7 / **tsize 416** / fp16
- **fps 口径**：`mot_evaluator.py` 里 frame_rate 恒为 30，但会按序列覆盖 track_buffer（05/06→14、13/14→25，其余 30），覆盖在 139–144 行、tracker 在 161–162 行 frame_id==1 时才重建，所以生效。最终 `buffer_size` = 30 / 14 / 25。板端链路的 `track_from_det.py` 走"frame_rate 取 seqinfo"的等价路径，算出来同样是 30 / 14 / 25。
- 轨迹产物：`YOLOX_outputs\yolox_tiny_mot17\track_results\`（7 序列；TrackEval 计入检测 36820 条）

**检测指标（val_half）**：AP50 73.7 / AP50:95 41.5 / AP75 42.3；small **1.3** / medium 30.1 / large 55.7（AP50:95 分尺寸）；AR@100 49.9

**跟踪指标（TrackEval COMBINED）**
- MOTA 53.082 / MOTP 79.200 / IDF1 57.722 / HOTA 48.113（DetA 45.913 / AssA 51.242 / LocA 81.820）
- IDSW 260 / Frag 431 / FP 3977 / FN 21047 / Recall 60.95% / Precision 89.20%
- MT / PT / ML：108 / 123 / 108
- 分序列：05 最高 MOTA 66.5、04 最高 HOTA 55.2 / IDF1 65.8；02 最弱（MOTA 28.0 / HOTA 27.5 / IDF1 33.5）、13（MOTA 35.3）
- 结果文件：`TrackEval\data\trackers\mot_challenge\MOT17-train\bytetrack_tiny\pedestrian_summary.txt`（含 detailed.csv 与曲线图）

**PC 端速度（参照值，非板端口径）**
- 跟踪端到端：13.38ms（前向 9.63 + 关联 3.75）≈ **74.7 FPS**；batch 1、fp16、416 输入、含数据读取
- 纯推理（训练评估口径 batch 8）：2.66ms（**前向 1.56 + NMS 1.10**，不含读图与跟踪）

**关键观察**：tiny 端到端速度（13.38ms）**快于计算量仅其 1/6 的 nano（15.55ms）**——"FLOPs 小 ≠ 快"的最强实测证据（详见三模型对比）。

---

## YOLOX-Nano 行完整记录（2026-12-02 实测）

**训练配置**
- exp：`ByteTrack-main\ByteTrack-main\exps\example\mot\yolox_nano_mot17.py`
- 数据：MOT17 train_half（2664 帧）训练 / val_half（2652 帧）验证，严格不重叠（与 s 档同口径）
- 权重来源：官方 COCO yolox_nano.pth 微调，person 单类
- 80 epochs 跑满，batch 16，fp16，初始 lr 2.5e-4（随 batch 线性缩放），末轮 1.25e-5（cosine），random_size (10,13)→320–416，workers 4
- 结构确认：日志 Model Summary **Params 0.90M / Gflops 1.08**，与官方 0.91M/1.08G 吻合 → nano 特有的 depthwise 结构定义生效
- 最佳权重：第 80 轮（末轮，AP50 67.33），`YOLOX_outputs\yolox_nano_mot17\best_ckpt.pth.tar`
- 训练耗时：15:27–17:17，约 1 小时 49 分（s 档约 3 小时）
- 收敛状态：末 4 次评估 AP50 0.669→0.670→0.671→0.673，增幅 0.1 点量级，判定收益耗尽；**为保持三档口径一致，统一 80 epochs，不追加轮次**
- 环境：RTX 4060 Laptop 8GB / torch 2.0.1+cu118 / numpy 1.26.4

**跟踪配置（与 s 档完全相同，ByteTrack 默认）**
- track_thresh 0.6 / track_buffer 30 / match_thresh 0.9 / conf 0.001 / nms 0.7 / **tsize 416** / fp16
- fps / buffer 口径同 tiny 行（buffer_size 实际为 30 / 14 / 25）
- 轨迹产物：`YOLOX_outputs\yolox_nano_mot17\track_results\`（7 序列，32040 条检测记录）

**检测指标（val_half）**：AP50 67.3 / AP50:95 34.7 / AP75 30.6；small **1.1** / medium 23.4 / large 48.3（AP50:95 分尺寸）；AR@100 44.9

**跟踪指标（TrackEval COMBINED）**
- MOTA 45.762 / MOTP 77.498 / IDF1 53.066 / HOTA 43.028（DetA 39.145 / AssA 47.938 / LocA 80.414）
- IDSW 271 / Frag 395 / FP 3554 / FN 25404 / Recall 52.86% / Precision 88.91%
- MT / PT / ML：82 / 125 / **132**（s 为 139 / 126 / 74）
- 分序列：04 最好（MOTA 57.1 / HOTA 49.4 / IDF1 62.6）；02 最弱（MOTA 19.3 / HOTA 28.5 / IDF1 29.3）、13（MOTA 25.9）、10（MOTA 31.2）
- 结果文件：`TrackEval\data\trackers\mot_challenge\MOT17-train\bytetrack_nano\pedestrian_summary.txt`（含 detailed.csv 与曲线图）

**PC 端速度（参照值，非板端口径）**
- 跟踪端到端：15.55ms（前向 11.08 + 关联 4.47）≈ **64.3 FPS**；batch 1、fp16、416 输入、含数据读取
- 纯推理（训练评估口径）：1.45ms（**前向 0.80 + NMS 0.65**，不含读图与跟踪）

**已知观察点**：见文末《三模型横向对比》第 2 节（nano 角色＝论证算力利用率，方案 §4.3）。要点：FLOPs 24.8× 仅换 1.34× 端到端速度、NMS 占其纯推理 44.8%、IDs 偏少属指标陷阱（Recall 仅 52.86%、ML 132）、small AP 1.1% 近乎失效、INT8 余量最小需关注量化崩溃风险。

**复现命令**：见《阶段二指导_PC端基线_本机4060适配版.md》§5.2 / §6（nano 用 `-b 16`、`--tsize 416`、tracker 名 `bytetrack_nano`）。

---

## YOLOX-S 行完整记录（2026-12-01 实测）

**训练配置**
- exp：`ByteTrack-main\ByteTrack-main\exps\example\mot\yolox_s_mot17.py`
- 数据：MOT17 train_half（2664 帧）训练 / val_half（2652 帧）验证，严格不重叠
- 权重来源：官方 COCO yolox_s.pth 微调，person 单类
- 80 epochs 跑满，batch 8，fp16，lr 1.25e-4（随 batch 线性缩放），random_size (14,20)→448–640，workers 4
- 最佳权重：第 78 轮，`YOLOX_outputs\yolox_s_mot17\best_ckpt.pth.tar`
- 环境：RTX 4060 Laptop 8GB / torch 2.0.1+cu118 / numpy 1.26.4（版本矩阵见阶段一文档）

**跟踪配置（ByteTrack 默认，基线固定）**
- track_thresh 0.6 / track_buffer 30 / match_thresh 0.9 / conf 0.001 / nms 0.7 / tsize 640 / fp16
- fps / buffer 口径同 tiny 行（buffer_size 实际为 30 / 14 / 25）
- 轨迹产物：`YOLOX_outputs\yolox_s_mot17\track_results\`（7 序列，42488 条）

**检测指标（val_half）**：AP50 82.3 / AP50:95 49.4 / AP75 52.6；small 6.9 / medium 38.3 / large 62.4（AP50:95 分尺寸）

**跟踪指标（TrackEval COMBINED）**
- MOTA 63.965 / MOTP 80.366 / IDF1 68.749 / HOTA 56.003（DetA 54.138 / AssA 58.476 / LocA 82.905）
- IDSW 291 / Frag 511 / FP 3531 / FN 15597 / Recall 71.06% / Precision 91.56%
- 分序列：04 最好（MOTA 77.5 / HOTA 65.3），02 最弱（MOTA 35.9 / HOTA 33.6，移动相机+小目标）
- 结果文件：`TrackEval\data\trackers\mot_challenge\MOT17-train\bytetrack_s\pedestrian_summary.txt`（含 detailed.csv 与曲线图）

**PC 端速度（参照值，非板端口径）**
- 单帧 20.87ms（前向 14.93 + 关联 5.94）≈ 47.9 FPS；batch 1、fp16、640 输入、含数据读取
- 训练时评估口径纯推理 5.92ms（前向 4.69 + NMS 1.23，不含读图与跟踪）

**已知观察点**：见文末《三模型横向对比》。要点：small 目标 AP 仅 6.9%（640 部署分辨率下远处行人短板，分辨率消融讨论点）；三档共同在序列 02（移动相机+小目标）最弱 → 场景切片分析对象；s 为三档精度上限，亦是量化损失的减数基准。

**复现命令**：见《阶段二指导_PC端基线_本机4060适配版.md》§5.2 / §6。

---

## 三模型横向对比（PC 端 FP32 基线，2026-12-02）

> 同数据（train_half 训练 / val_half 验证）、同 ByteTrack 参数、同 fp16、同分辨率口径（nano/tiny 416，s 640）、同 80 epochs。唯一变量为检测器规格。

### 1. 精度—计算量—速度总表

| 项 | Nano | Tiny | S |
|---|---|---|---|
| 参数量 | 0.90M | 5.03M | 8.94M |
| FLOPs | 1.08G | 6.44G | 26.76G |
| 输入尺寸 | 416 | 416 | 640 |
| AP50 | 67.3 | 73.7 | **82.3** |
| AP50:95 | 34.7 | 41.5 | **49.4** |
| MOTA | 45.76 | 53.08 | **63.97** |
| IDF1 | 53.07 | 57.72 | **68.75** |
| HOTA | 43.03 | 48.11 | **56.00** |
| DetA / AssA | 39.15 / 47.94 | 45.91 / 51.24 | 54.14 / 58.48 |
| Recall | 52.86% | 60.95% | **71.06%** |
| FN / FP | 25404 / 3554 | 21047 / 3977 | 15597 / 3531 |
| IDSW / Frag | 271 / 395 | **260** / 431 | 291 / 511 |
| MT / PT / ML | 82 / 125 / **132** | 108 / 123 / 108 | **139** / 126 / 74 |
| small AP（AP50:95） | 1.1 | 1.3 | **6.9** |
| 纯推理（batch8 fp16） | **1.45ms** | 2.66ms | 5.92ms |
| └ 前向 / NMS | 0.80 / 0.65 | 1.56 / 1.10 | 4.69 / 1.23 |
| 跟踪端到端（batch1） | 15.55ms | **13.38ms** | 20.87ms |
| └ 前向 / 关联 | 11.08 / 4.47 | 9.63 / 3.75 | 14.93 / 5.94 |
| PC FPS（参照） | 64.3 | **74.7** | 47.9 |

### 2. 核心发现

**① FLOPs 与速度严重非线性，且出现速度反转（本表最重要结论）**

- FLOPs 递增 24.8×（nano→s）：纯推理仅升 4.1×（1.45→5.92ms），端到端仅升 **1.34×**（15.55→20.87ms）；
- **反转**：tiny 的 FLOPs 是 nano 的 6.0 倍，端到端却**更快**（13.38ms vs 15.55ms），单帧前向也更快（9.63 vs 11.08ms）。nano 特有的 depthwise（深度可分离）卷积在小批量下单帧延迟不降反升；
- 佐证：nano 的 batch1 前向（11.08ms）是其 batch8 单张前向（0.80ms）的 **13.9 倍**（s 仅 3.2 倍）——nano 的优势只在批量吞吐场景体现，单帧延迟场景被固定开销（算子启动、访存、低占用率）吃掉。

**② 固定开销占比随模型变小而膨胀**

NMS 占纯推理比例：nano **44.8%**、tiny 41.4%、s 20.8%。模型越小，NMS/预处理这类不随模型缩小的开销占比越高 → 直接支持方案 §5.1「把 decode/NMS 移出模型图」与 §6.1「CPU 后处理预留 4ms 预算」的设计依据。

**③ 效率拐点：nano→tiny 性价比远高于 tiny→s**

| 步长 | ΔFLOPs | ΔHOTA | 每 GFLOP 换到的 HOTA |
|---|---|---|---|
| nano → tiny | +5.36G | +5.08 | **0.95** |
| tiny → s | +20.32G | +7.89 | **0.39** |

绝对效率（HOTA/GFLOPs）：nano 39.8 > tiny 7.5 > s 2.1。**边际收益上 tiny 是效率拐点**：再往 s 走，算力增至约 4.2 倍（+20.3 GFLOPs）只多 7.9 个 HOTA。

**④ IDs 指标陷阱（方法论，务必写入论文）**

IDSW 排序 nano(271) ≈ tiny(260) < s(291)，看似 nano/tiny 更稳；但 Recall 排序完全相反（52.86 < 60.95 < 71.06），ML（几乎全程丢失目标）nano 132 > tiny 108 > s 74。**轻量模型有大量目标从未被跟住，轨迹未存活到发生身份跳变，所以 IDSW 天然偏低。** 真实关联能力看 IDF1 / AssA：s(68.75/58.48) > tiny(57.72/51.24) > nano(53.07/47.94)，排序符合预期。**结论：IDs 必须与 Recall/ML/Frag 成对报告，单独引用 IDs 会得出反向结论。**

**⑤ 小目标能力**：small AP 6.9 / 1.3 / 1.1（s/tiny/nano）。416 输入下 tiny 与 nano 的远处行人检测近乎失效，s 也仅 6.9%。若部署要求远处行人可跟踪，416 档位整体排除 → 分辨率消融（方案 §8.1）的必讨论项。

**⑥ 一致性观察**：三档都是序列 02（移动相机+小目标）最弱（MOTA 19.3 / 28.0 / 35.9），04/05/11（固定相机）最强 → 支撑按场景切片报告指标（方案 §8.2）。

### 3. 选型结论与阶段三安排

- **不能只按 FLOPs 选型**：PC 端已出现「更小的 nano 反而比 tiny 慢」的反转，说明 FLOPs 不是延迟的可靠代理指标；
- **三档在阶段三仍全部转换**（主表 3×3 完整性需要），但**产品形态预期落在 tiny（速度优先）或 s（精度优先）**，nano 定位为「算力利用率」论证组，与方案 §4.3 一致；
- **板端待验证假设**：depthwise 卷积在 NPU 上是否同样出现单帧延迟劣势（NPU 的逐层固定开销与 MAC 阵列利用率问题与 GPU 机制不同，不能直接外推，须实测）；
- **量化风险预判**：nano AP50:95 仅 34.7、tiny 41.5，INT8 余量小于 s（49.4），量化后 nano 可能显著下滑甚至崩溃。届时如实报告并做敏感层分析，不预设数字。

**数据可信度说明**
- 待查项：三档关联耗时（4.47 / 3.75 / 5.94ms）与检测数量排序不完全对应，暂不做机理解释，板端阶段复测确认；
- PC FPS 为 batch1、含数据读取的参照值，非板端口径，仅用于阶段四对照。

---

## 阶段三：板端量化后主表（2026-12-08 复测收口）

> 链路：板端 `board_det.py --half`（val_half 后半段）→ PC ByteTrack（与基线同参数）→ TrackEval。
> 来源文件：`TrackEval\data\trackers\mot_challenge\MOT17-train\bytetrack_{tiny,s}_{fp,i8}\pedestrian_summary.txt`。
> 2026-12-08 更新：发现原校准集混入 val_half 帧（数据泄漏），已重建并重转 INT8 模型，tiny / s 的 INT8 两行为复测值；FP16 与 FP32 未受影响，数字不变。

| 档位 | 精度 | MOTA | IDF1 | HOTA | Recall | FP | FN | IDSW |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| nano | FP32 | 45.762 | 53.066 | 43.028 | 52.86% | 3554 | 25404 | 271 |
| nano | FP16 | 板端崩溃（cosine 0.646–0.772，NMS 后 1.4 框） | — | — | — | — | — | — |
| nano | INT8 | 不部署 | — | — | — | — | — | — |
| tiny | FP32 | 53.082 | 57.722 | 48.113 | 60.945% | 3977 | 21047 | 260 |
| tiny | FP16 | 51.167 | 56.343 | 46.874 | 59.735% | 4372 | 21699 | 245 |
| tiny | INT8 | 50.147 | 54.911 | 45.487 | 59.041% | 4504 | 22073 | 289 |
| s | FP32 | 63.965 | 68.749 | 56.003 | 71.058% | 3531 | 15597 | 291 |
| s | FP16 | 61.360 | 66.002 | 53.839 | 69.764% | 4230 | 16294 | 299 |
| s | INT8 | 60.659 | 66.879 | 53.903 | 68.998% | 4177 | 16707 | 317 |

**损失分解（MOTA）**

| 档位 | 总损失 FP32→INT8 | 平台损失 FP32→FP16 | 量化损失 FP16→INT8 |
| --- | --- | --- | --- |
| tiny | −2.935 | −1.915 | −1.020 |
| s | −3.306 | −2.605 | −0.701 |

**结论**：两档量化净损失均在 1.1 点以内；主要损失来自板端 RKNN 的 FP16 实现与 PC PyTorch 的平台差异，不能全部归因于量化算法。

**校准集泄漏修复的前后对比（同一评测集）**

| 档位 | 指标 | 泄漏校准集（初版） | 干净校准集（复测） | 变化 |
| --- | --- | --- | --- | --- |
| s | HOTA | 53.244 | 53.903 | +0.659 |
| s | MOTA | 60.546 | 60.659 | +0.113 |
| s | IDF1 | 65.848 | 66.879 | +1.031 |
| s | AP50:95 | 48.70 | 48.85 | +0.15 |
| tiny | HOTA | 45.276 | 45.487 | +0.211 |
| tiny | MOTA | 50.243 | 50.147 | −0.096 |
| tiny | IDF1 | 55.004 | 54.911 | −0.093 |
| tiny | AP50:95 | 40.92 | 40.91 | −0.01 |

修复后指标无系统性下降（s 档 HOTA 反而 +0.66、IDF1 +1.03），与事前诊断给出的"影响 ≤ 0.04 AP 点"量级一致 —— 说明原缺陷属方法论瑕疵，未抬高结论。初版数据留档于 `work\_old_leaky_20261208\`。

**关键坑**：MOT17 val_half 的 GT 只覆盖序列后半段且帧号从 1 重编，板端检测必须用 `--half`，否则整体错位半个序列（曾致 s 档 MOTA 误算 −55.856）。

