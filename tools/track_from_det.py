# -*- coding: utf-8 -*-
"""读板端 RKNN 输出的检测 txt，跑 ByteTrack 关联，输出 MOTChallenge 跟踪结果。

与 ByteTrack 官方 tools/demo_track.py 严格对齐的三点：
  1. 参数：track_thresh=0.6 / track_buffer=30 / match_thresh=0.9 / min_box_area=10 /
     aspect_ratio_thresh=1.6 / mot20=False / frame_rate 取 seqinfo.ini 的 frameRate
  2. 输出过滤：面积 > min_box_area 且 宽高比 <= aspect_ratio_thresh，才写入
  3. 空帧跳过 tracker.update（demo 里 outputs[0] is None 时不 update，内部 frame_id 也不递增）

fps 口径（易被误读，务必先看这里）：
  byte_tracker.py 里 frame_rate 与 track_buffer 只有一个用途——算
      buffer_size = int(frame_rate / 30.0 * track_buffer)
  之后 max_time_lost = buffer_size，frame_rate 不再参与任何计算。

  阶段二基线的 mot_evaluator.py 走的是"固定 frame_rate=30 + 按序列覆盖 track_buffer"：
      02/04/09/10/11  track_buffer=30  -> buffer 30
      05/06           track_buffer=14  -> buffer 14
      13/14           track_buffer=25  -> buffer 25
  （覆盖发生在 139-144 行，tracker 在 161-162 行 frame_id==1 时才真正重建，所以覆盖生效）

  本脚本走的是"固定 track_buffer=30 + frame_rate 取 seqinfo"：
      02/04/09/10/11  frameRate=30  -> int(30/30*30) = 30
      05              frameRate=14  -> int(14/30*30) = 14
      13              frameRate=25  -> int(25/30*30) = 25

  两条路径算出的 buffer_size 逐个序列完全相同（ByteTrack 硬编码的 14/25 正是这两个序列的真实帧率）。
  所以默认 --fps 0（读 seqinfo）与阶段二基线等价，不需要传 --fps 30；传 30 反而会让 05/13 偏离基线。


一个刻意的差异：
  BYTETracker.update 内部会做 `bboxes /= min(img_size/img_info)`，它假定输入是 letterbox 坐标。
  本脚本的输入已经是原图坐标（board_det.py 反算过），所以 img_info 与 img_size 都传 [h, w]，
  使 scale 恒为 1.0，避免被二次缩放。

输入：`frame,-1,x,y,w,h,score,-1,-1,-1`（原图坐标）
输出：`frame,track_id,x,y,w,h,score,-1,-1,-1`

用法（PC，yolox 环境，PYTHONPATH 指向 ByteTrack 根目录）：
  python track_from_det.py --det work/det/yolox_s_i8 --data-root work/datasets/MOT17/MOT17/train \
      --out work/track/yolox_s_i8 --seqs MOT17-02-FRCNN,MOT17-04-FRCNN
"""
import argparse
import configparser
import os

import numpy as np

from yolox.tracker.byte_tracker import BYTETracker


class TrackerArgs:
    def __init__(self, track_thresh, track_buffer, match_thresh, min_box_area,
                 aspect_ratio_thresh, mot20=False):
        self.track_thresh = track_thresh
        self.track_buffer = track_buffer
        self.match_thresh = match_thresh
        self.min_box_area = min_box_area
        self.aspect_ratio_thresh = aspect_ratio_thresh
        self.mot20 = mot20


def read_seqinfo(path):
    cfg = configparser.ConfigParser()
    cfg.read(path, encoding="utf-8")
    return (cfg.getint("Sequence", "seqLength"),
            cfg.getint("Sequence", "imHeight"),
            cfg.getint("Sequence", "imWidth"),
            cfg.getint("Sequence", "frameRate", fallback=30))


def read_det(path):
    """-> {frame_id: [[x1,y1,x2,y2,score], ...]}"""
    det = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            p = ln.strip().split(",")
            if len(p) < 7:
                continue
            fid = int(float(p[0]))
            x, y, w, h, s = (float(v) for v in p[2:7])
            det.setdefault(fid, []).append([x, y, x + w, y + h, s])
    return det


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--det", required=True, help="检测 txt 目录（每序列一个 txt）")
    ap.add_argument("--data-root", required=True, help="MOT17 train 根目录（读 seqinfo.ini）")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--seqs", required=True, help="逗号分隔的序列名")
    ap.add_argument("--track-thresh", type=float, default=0.6)
    ap.add_argument("--track-buffer", type=int, default=30)
    ap.add_argument("--match-thresh", type=float, default=0.9)
    ap.add_argument("--min-box-area", type=float, default=10.0)
    ap.add_argument("--aspect-ratio-thresh", type=float, default=1.6)
    ap.add_argument("--mot20", action="store_true")
    ap.add_argument("--fps", type=int, default=0,
                    help="0 = 用 seqinfo.ini 的 frameRate（与阶段二基线等价，见文件头说明）；"
                         "显式给 30 会让 MOT17-05/13 偏离基线，一般不要给")
    args = ap.parse_args()

    seqs = [s.strip() for s in args.seqs.split(",") if s.strip()]
    os.makedirs(args.out, exist_ok=True)
    print(f"[info] track_thresh={args.track_thresh} buffer={args.track_buffer} "
          f"match={args.match_thresh} min_area={args.min_box_area} "
          f"ar={args.aspect_ratio_thresh} mot20={args.mot20}")

    for seq in seqs:
        det_path = os.path.join(args.det, f"{seq}.txt")
        if not os.path.isfile(det_path):
            raise SystemExit(f"检测文件不存在: {det_path}")
        seq_len, h, w, fps_ini = read_seqinfo(os.path.join(args.data_root, seq, "seqinfo.ini"))
        fps = args.fps if args.fps else fps_ini

        targs = TrackerArgs(args.track_thresh, args.track_buffer, args.match_thresh,
                            args.min_box_area, args.aspect_ratio_thresh, args.mot20)
        tracker = BYTETracker(targs, frame_rate=fps)
        dets = read_det(det_path)

        out_path = os.path.join(args.out, f"{seq}.txt")
        n_line = 0
        n_empty = 0
        with open(out_path, "w", encoding="utf-8") as f:
            for fid in range(1, seq_len + 1):
                arr = dets.get(fid)
                if arr is None:
                    n_empty += 1          # 与 demo 一致：空帧不 update
                    continue
                online = tracker.update(np.asarray(arr, np.float32),
                                        [h, w], [h, w])     # scale 恒为 1.0
                for t in online:
                    tlwh = t.tlwh
                    if tlwh[3] <= 0:
                        continue
                    vertical = tlwh[2] / tlwh[3] > args.aspect_ratio_thresh
                    if tlwh[2] * tlwh[3] > args.min_box_area and not vertical:
                        f.write(f"{fid},{t.track_id},{tlwh[0]:.2f},{tlwh[1]:.2f},"
                                f"{tlwh[2]:.2f},{tlwh[3]:.2f},{t.score:.2f},-1,-1,-1\n")
                        n_line += 1
        print(f"[done] {seq}: seqLength={seq_len} 空帧={n_empty} 轨迹行={n_line} -> {out_path}")

    print("[all done]")


if __name__ == "__main__":
    main()
