# -*- coding: utf-8 -*-
"""数据泄漏诊断：把评测帧按"是否出现在校准集"分组，各自算 AP。

对照组：对 FP16 检测结果同样分组。FP16 不使用校准集，
若它也出现同样的组间差异，说明差异来自场景本身而非泄漏。

用法：
python eval_ap_split.py --det work/det/yolox_s_i8 ^
    --calib-csv work/calib/calib_frames.csv ^
    --data-root work/datasets/MOT17/MOT17/train ^
    --seqs MOT17-02-FRCNN,MOT17-04-FRCNN,...
"""
import argparse
import os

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


def build_all(data_root, seqs, calib_set):
    """返回 gt_dict, results(全量), 以及每张图是否属于校准帧。"""
    images, anns = [], []
    frame_map = {}
    img_flag = {}
    img_id = 0
    ann_id = 1
    for seq in seqs:
        info = read_seqinfo(os.path.join(data_root, seq, 'seqinfo.ini'))
        W, H = int(info['imWidth']), int(info['imHeight'])
        seq_len = int(info['seqLength'])
        off = seq_len // 2
        gt = load_txt(os.path.join(data_root, seq, 'gt', 'gt.txt'))
        gt = gt[gt[:, 0] > off].copy()
        gt[:, 0] -= off
        for fr in sorted(set(gt[:, 0].astype(int))):
            img_id += 1
            frame_map[(seq, fr)] = img_id
            img_flag[img_id] = (seq, fr) in calib_set
            images.append({'id': img_id, 'file_name': '%s/%06d.jpg' % (seq, fr),
                           'width': W, 'height': H})
        for row in gt:
            fr = int(row[0])
            x, y, w, h = float(row[2]), float(row[3]), float(row[4]), float(row[5])
            conf, cls = int(row[6]), int(row[7])
            if w <= 0 or h <= 0:
                continue
            key = (seq, fr)
            if key not in frame_map:
                continue
            iscrowd = 0 if (conf == 1 and cls == 1) else 1
            anns.append({'id': ann_id, 'image_id': frame_map[key], 'category_id': 1,
                         'bbox': [x, y, w, h], 'area': w * h, 'iscrowd': iscrowd})
            ann_id += 1
    gt_dict = {'images': images, 'annotations': anns,
               'categories': [{'id': 1, 'name': 'pedestrian'}]}
    return gt_dict, frame_map, img_flag


def load_results(det_dir, seqs, frame_map):
    res = []
    for seq in seqs:
        arr = load_txt(os.path.join(det_dir, seq + '.txt'))
        if arr is None:
            continue
        for row in arr:
            key = (seq, int(row[0]))
            if key not in frame_map:
                continue
            w, h = float(row[4]), float(row[5])
            if w <= 0 or h <= 0:
                continue
            res.append({'image_id': frame_map[key], 'category_id': 1,
                        'bbox': [float(row[2]), float(row[3]), w, h],
                        'score': float(row[6])})
    return res


def eval_subset(gt_dict, res, image_ids, tag):
    g = dict(gt_dict)
    g['images'] = [im for im in gt_dict['images'] if im['id'] in image_ids]
    g['annotations'] = [a for a in gt_dict['annotations'] if a['image_id'] in image_ids]
    r = [x for x in res if x['image_id'] in image_ids]
    if not g['images'] or not r:
        print('  [%s] 空，跳过' % tag)
        return None
    cg = COCO()
    cg.dataset = g
    cg.createIndex()
    cd = cg.loadRes(r)
    E = COCOeval(cg, cd, 'bbox')
    E.evaluate()
    E.accumulate()
    import io
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        E.summarize()
    return {'AP50:95': E.stats[0], 'AP50': E.stats[1], 'AP75': E.stats[2],
            'AR100': E.stats[8], 'imgs': len(g['images']),
            'gt_pos': sum(1 for a in g['annotations'] if a['iscrowd'] == 0),
            'dets': len(r)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--det', required=True)
    ap.add_argument('--calib-csv', required=True)
    ap.add_argument('--data-root', required=True)
    ap.add_argument('--seqs', required=True)
    ap.add_argument('--tag', default='')
    args = ap.parse_args()

    seqs = [s.strip() for s in args.seqs.split(',') if s.strip()]

    # 读校准清单，只保留 MOT17 且落在 val_half 的帧（帧号减 off）
    calib_set = set()
    with open(args.calib_csv, encoding='utf-8') as f:
        header = f.readline()
        for line in f:
            v = line.strip().split(',')
            if len(v) < 2:
                continue
            seq, fr = v[0], int(float(v[1]))
            if seq not in seqs:
                continue
            info = read_seqinfo(os.path.join(args.data_root, seq, 'seqinfo.ini'))
            off = int(info['seqLength']) // 2
            if fr > off:
                calib_set.add((seq, fr - off))

    gt_dict, frame_map, img_flag = build_all(args.data_root, seqs, calib_set)
    res = load_results(args.det, seqs, frame_map)

    in_ids = {i for i, f in img_flag.items() if f}
    out_ids = {i for i, f in img_flag.items() if not f}

    print('[%s] 检测目录: %s' % (args.tag or args.det, args.det))
    print('  校准帧(验证段内): %d 张   未校准帧: %d 张   总检测框: %d'
          % (len(in_ids), len(out_ids), len(res)))
    a = eval_subset(gt_dict, res, in_ids, '校准过的帧')
    b = eval_subset(gt_dict, res, out_ids, '未校准的帧')
    for nm, r in (('校准过的帧', a), ('未校准的帧', b)):
        if r:
            print('  %s: 图 %4d  GT正样本 %5d  AP50:95 %.4f  AP50 %.4f  AP75 %.4f  AR100 %.4f'
                  % (nm, r['imgs'], r['gt_pos'], r['AP50:95'], r['AP50'], r['AP75'], r['AR100']))
    if a and b:
        print('  ** 差值(校准-未校准): AP50:95 %+.4f  AP50 %+.4f  AP75 %+.4f **'
              % (a['AP50:95'] - b['AP50:95'], a['AP50'] - b['AP50'], a['AP75'] - b['AP75']))


if __name__ == '__main__':
    main()
