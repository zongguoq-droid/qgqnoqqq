# 毕设实验脚本与记录（`work\`）

本仓库跟踪**文本类实验资产**，大数据与模型文件留在本地不入库。

## 入库内容

| 目录/文件 | 内容 |
| --- | --- |
| `tools/` | 36 个实验脚本：板端检测 `board_det.py`、跟踪 `track_from_det.py`、截断 `truncate_track.py`、AP 评测 `eval_ap.py` / `eval_ap_split.py`、校准集构建 `build_calib.py`、模型转换 `convert_mot.py`、一致性校验 `sim_det_check.py` / `det_check.py` / `board_align.py`、诊断脚本等 |
| `logs/` | `量化诊断_阶段三.md`（阶段三全过程与结论）、`基线表_FP32_PC.md`（阶段二 PC 基线与三档主表）、`对齐报告_阶段三.md`、`L3连板对齐记录_2026-12-05.md` |
| `calib/` | `calib_frames.csv`、`mot_calib_300_{416,640}.txt`、`mot_calib_30_416.txt`、`coco20_abs.txt`（校准清单，不含图片） |
| `align/` | `frames.txt`、`list_416.txt`、`list_640.txt`（对齐清单，不含图片与 npz） |
| `rknn/` | `MD5清单.txt`（12 个模型哈希）、`hybrid_cfg/`（nano 混合量化的 3 份 `.quantization.cfg` + README） |

## 不入库内容（见 `.gitignore`）

| 目录 | 体积 | 原因 |
| --- | --- | --- |
| `datasets/` | 22.8 GB | MOT17/MOT20 数据集 |
| `calib/imgs_*` | ~170 MB | 300 张校准图（可由 `tools/build_calib.py` 重建） |
| `align/images_*`、`align/*.npz` | ~53 MB | 对齐图与板端输出 |
| `det/`、`track/` | 202 MB | 检测 txt 与轨迹 txt（可由 `board_det.py` / `track_from_det.py` 重跑得到） |
| `onnx/`、`models/`、`rknn/*.rknn` | ~310 MB | 模型文件（哈希见 `rknn/MD5清单.txt`） |
| `_old_leaky_20261208/` | 78 MB | 泄漏校准集版本的归档 |

## 相关文档

- 环境与产物总清单：`D:\毕设\工程环境配置总表_2026-12-06.md`
- 阶段三指导（量化部署）：`D:\毕设\04-毕设-RK3588部署\阶段三指导_量化部署_本机4060适配版.md`
- 代码仓库：`https://github.com/zongguoq-droid/qgqnoqqq`，分支 `thesis-work`（本仓库）与 `bytetrack-thesis`（ByteTrack 侧）
