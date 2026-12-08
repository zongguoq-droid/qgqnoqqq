# -*- coding: utf-8 -*-
"""把跟踪结果截断到 TrackEval 实际有 GT 的帧范围（gt 末帧）。

MOT17 的 gt.txt 末帧比序列末帧早一帧（末帧无有效标注），
若按 seqLength//2 截断会多留一帧，TrackEval 会报 timestep 越界。
"""
import os
import sys

SEQS = ['MOT17-02-FRCNN', 'MOT17-04-FRCNN', 'MOT17-05-FRCNN', 'MOT17-09-FRCNN',
        'MOT17-10-FRCNN', 'MOT17-11-FRCNN', 'MOT17-13-FRCNN']

base = r'D:\毕设\02-毕设-算法与代码\TrackEval\data\trackers\mot_challenge\MOT17-train'
root = r'D:\毕设\03-毕设-实验数据与产出\work\datasets\MOT17\MOT17\train'


def seq_len(p):
    with open(p, encoding='utf-8', errors='ignore') as f:
        for line in f:
            if line.strip().startswith('seqLength='):
                return int(line.strip().split('=', 1)[1])
    return None


def gt_max_frame(gt_path, off):
    mx = 0
    with open(gt_path, encoding='utf-8') as f:
        for line in f:
            v = line.strip().split(',')
            if len(v) < 9:
                continue
            fr = int(float(v[0]))
            if fr > off and fr > mx:
                mx = fr
    return mx - off


for tracker in sys.argv[1:]:
    total = 0
    for seq in SEQS:
        L = seq_len(os.path.join(root, seq, 'seqinfo.ini'))
        off = L // 2
        fmax = gt_max_frame(os.path.join(root, seq, 'gt', 'gt.txt'), off)
        p = os.path.join(base, tracker, 'data', seq + '.txt')
        keep = []
        drop = 0
        with open(p, encoding='utf-8') as f:
            for line in f:
                if not line.strip():
                    continue
                fid = int(line.split(',', 1)[0])
                if fid <= fmax:
                    keep.append(line.rstrip('\n'))
                else:
                    drop += 1
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(keep) + ('\n' if keep else ''))
        print('  %s: GT 末帧 %d，保留 %d 行，截掉 %d 行' % (seq, fmax, len(keep), drop))
        total += len(keep)
    print('[%s] 截断后合计 %d 行\n' % (tracker, total))
