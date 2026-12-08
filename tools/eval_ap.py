# -*- coding: utf-8 -*-
"""用 pycocotools 算 MOT17 val_half 的检测 AP（COCO 口径）。

GT 规则：conf=1 且 cls=1 -> 正常标注（iscrowd=0）
         其余（conf=0）  -> ignore 区域（iscrowd=1，框落在里面不算 FP）
检测：board_det.py 输出的 MOT det txt（frame,-1,x,y,w,h,score,-1,-1,-1）

用法：
python eval_ap.py --det work/det/yolox_tiny_i8 ^
    --data-root work/datasets/MOT17/MOT17/train ^
    --seqs MOT17-02-FRCNN,MOT17-04-FRCNN,MOT17-05-FRCNN,MOT17-09-FRCNN,MOT17-10-FRCNN,MOT17-11-FRCNN,MOT17-13-FRCNN
"""
import argparse
import os
from collections import defaultdict

import numpy as np
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval


def read_seqinfo(path):
    d = {}
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('['):
                k, v = line.split('=', 1)
                d[k.strip()] = v.strip()
    return d


def load_txt(path):
    if not os.path.exists(path):
        return None
    arr = np.loadtxt(path, delimiter=',')
    if arr.ndim == 1:
        arr = arr[None, :]
    return arr


def build_gt(data_root, seqs):
    images, anns = [], []
    cats = [{'id': 1, 'name': 'pedestrian'}]
    img_id = 0
    ann_id = 1
    frame_map = {}  # (seq, frame) -> image_id
    stats = {}
    for seq in seqs:
        info = read_seqinfo(os.path.join(data_root, seq, 'seqinfo.ini'))
        W, H = int(info['imWidth']), int(info['imHeight'])
        gt = load_txt(os.path.join(data_root, seq, 'gt', 'gt.txt'))
        if gt is None:
            raise FileNotFoundError(seq + ' gt.txt 不存在')
        # val_half：GT 只保留后半段，帧号减偏移，与 --half 版检测对齐
        seq_len = int(info['seqLength'])
        off = seq_len // 2
        gt = gt[gt[:, 0] > off].copy()
        gt[:, 0] -= off
        frames = sorted(set(gt[:, 0].astype(int)))
        for fr in frames:
            img_id += 1
            frame_map[(seq, fr)] = img_id
            images.append({'id': img_id, 'file_name': '%s/img1/%06d.jpg' % (seq, fr),
                           'width': W, 'height': H})
        n_pos = n_ign = 0
        for row in gt:
            fr = int(row[0])
            x, y, w, h = float(row[2]), float(row[3]), float(row[4]), float(row[5])
            conf = int(row[6])
            cls = int(row[7])
            if w <= 0 or h <= 0:
                continue
            key = (seq, fr)
            if key not in frame_map:
                continue
            iscrowd = 0 if (conf == 1 and cls == 1) else 1
            anns.append({'id': ann_id, 'image_id': frame_map[key], 'category_id': 1,
                         'bbox': [x, y, w, h], 'area': w * h, 'iscrowd': iscrowd})
            ann_id += 1
            if iscrowd == 0:
                n_pos += 1
            else:
                n_ign += 1
        stats[seq] = {'frames': len(frames), 'pos': n_pos, 'ignore': n_ign, 'W': W, 'H': H, 'off': off}
    return {'images': images, 'annotations': anns, 'categories': cats}, frame_map, stats


def build_results(det_dir, seqs, frame_map):
    res = []
    per_seq = {}
    for seq in seqs:
        p = os.path.join(det_dir, seq + '.txt')
        arr = load_txt(p)
        if arr is None:
            print('[warn] 缺检测文件:', p)
            per_seq[seq] = 0
            continue
        n = 0
        for row in arr:
            fr = int(row[0])
            key = (seq, fr)
            if key not in frame_map:
                continue
            x, y, w, h = float(row[2]), float(row[3]), float(row[4]), float(row[5])
            s = float(row[6])
            if w <= 0 or h <= 0:
                continue
            res.append({'image_id': frame_map[key], 'category_id': 1,
                        'bbox': [x, y, w, h], 'score': s})
            n += 1
        per_seq[seq] = n
    return res, per_seq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--det', required=True, help='检测结果目录（内含 <seq>.txt）')
    ap.add_argument('--data-root', required=True, help='MOT17 train 根目录')
    ap.add_argument('--seqs', required=True, help='逗号分隔序列名')
    ap.add_argument('--out', default='', help='可选：把 summary 写到 json')
    args = ap.parse_args()

    seqs = [s.strip() for s in args.seqs.split(',') if s.strip()]
    gt_dict, frame_map, stats = build_gt(args.data_root, seqs)
    res, per_seq = build_results(args.det, seqs, frame_map)

    print('[info] 序列 %d，图像 %d，GT 正样本 %d，ignore %d，检测 %d' % (
        len(seqs), len(gt_dict['images']),
        sum(v['pos'] for v in stats.values()),
        sum(v['ignore'] for v in stats.values()), len(res)))
    for seq in seqs:
        st = stats[seq]
        print('  %-18s 帧 %4d  正样本 %5d  ignore %5d  检测 %6d' % (
            seq, st['frames'], st['pos'], st['ignore'], per_seq.get(seq, 0)))

    if not res:
        print('[error] 没有任何检测框，退出')
        return

    coco_gt = COCO()
    coco_gt.dataset = gt_dict
    coco_gt.createIndex()
    coco_dt = coco_gt.loadRes(res)

    E = COCOeval(coco_gt, coco_dt, 'bbox')
    E.evaluate()
    E.accumulate()
    E.summarize()

    names = ['AP50:95', 'AP50', 'AP75', 'AP_small', 'AP_medium', 'AP_large',
             'AR1', 'AR10', 'AR100', 'AR_small', 'AR_medium', 'AR_large']
    out = {}
    for i, nm in enumerate(names):
        if i < len(E.stats):
            out[nm] = float(E.stats[i])
    print('\n[主指标] AP50:95 = %.4f   AP50 = %.4f   AP75 = %.4f' % (
        out.get('AP50:95', -1), out.get('AP50', -1), out.get('AP75', -1)))

    if args.out:
        import json
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump({'summary': out, 'stats': stats, 'det_count': per_seq,
                       'det_dir': args.det}, f, ensure_ascii=False, indent=2)
        print('[ok] 写出', args.out)


if __name__ == '__main__':
    main()
