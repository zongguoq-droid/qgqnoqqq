# -*- coding: utf-8 -*-
"""诊断：原生 head 输出 与 6 张量解码 是否逐元素一致（同一 anchor 顺序）。"""
import sys, os
import numpy as np
import torch

sys.path.insert(0, r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main")
sys.path.insert(0, r"D:\毕设\02-毕设-算法与代码\ByteTrack-main\ByteTrack-main\tools")
from yolox.exp import get_exp
from export_onnx_head import patch_head

MEANS = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
STRIDES = (8, 16, 32)

exp = get_exp(r"exps\example\mot\yolox_s_mot17.py", None)
m = exp.get_model()
ck = torch.load(r"YOLOX_outputs\yolox_s_mot17\best_ckpt.pth.tar", map_location="cpu")
m.load_state_dict(ck.get("model", ck))
m.eval()

torch.manual_seed(0)
x = torch.rand(1, 3, 640, 640) * 2 - 1

with torch.no_grad():
    nat = m(x)[0].numpy()          # [8400, 6] 已解码
    outs = [o.numpy() for o in m.head(m.backbone(x))] if False else None

# 逐 level 手工解码 6 张量
with torch.no_grad():
    feats = m.backbone(x)
    # 原生 head 的输出（未 patch）
    raw = m.head(feats)
print("原生 det:", nat.shape, "前3行:\n", nat[:3])

# 用 get_output_and_grid 手动取每层未解码张量
regs, objs, clss = [], [], []
head = m.head
with torch.no_grad():
    for k, (cls_conv, reg_conv, stride, xi) in enumerate(
            zip(head.cls_convs, head.reg_convs, head.strides, feats)):
        y = head.stems[k](xi)
        cls_o = head.cls_preds[k](cls_conv(y)).sigmoid()
        reg_f = reg_conv(y)
        reg_o = head.reg_preds[k](reg_f)
        obj_o = head.obj_preds[k](reg_f).sigmoid()
        regs.append(reg_o[0].numpy()); objs.append(obj_o[0].numpy()); clss.append(cls_o[0].numpy())

boxes, scores = [], []
for i, s in enumerate(STRIDES):
    reg = regs[i]; _, h, w = reg.shape
    gy, gx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    cx = (reg[0] + gx) * s; cy = (reg[1] + gy) * s
    bw = np.exp(reg[2]) * s; bh = np.exp(reg[3]) * s
    sc = (objs[i][0] * clss[i][0]).reshape(-1)
    boxes.append(np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1).reshape(-1, 4))
    scores.append(sc)
mine_xyxy = np.concatenate(boxes); mine_sc = np.concatenate(scores)

# 原生 det 的 xywh -> xyxy
cx, cy, bw, bh = nat[:, 0], nat[:, 1], nat[:, 2], nat[:, 3]
nat_xyxy = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], 1)
nat_sc = nat[:, 4] * nat[:, 5]

print("\n我的解码 前3行(中心式):\n", np.stack([(mine_xyxy[:3,0]+mine_xyxy[:3,2])/2,
      (mine_xyxy[:3,1]+mine_xyxy[:3,3])/2,
      mine_xyxy[:3,2]-mine_xyxy[:3,0], mine_xyxy[:3,3]-mine_xyxy[:3,1],
      mine_sc[:3]],1))
print("\n逐元素 max|Δ| 坐标:", np.abs(nat_xyxy - mine_xyxy).max())
print("逐元素 max|Δ| score:", np.abs(nat_sc - mine_sc).max())
print("原生 det 前3行 xywh:", nat[:3, :4])
print("我的 前3行 xywh:", np.stack([(mine_xyxy[:3,0]+mine_xyxy[:3,2])/2,
      (mine_xyxy[:3,1]+mine_xyxy[:3,3])/2,
      mine_xyxy[:3,2]-mine_xyxy[:3,0], mine_xyxy[:3,3]-mine_xyxy[:3,1]],1))
