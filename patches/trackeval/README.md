# TrackEval 改动补丁

本机 `TrackEval` 是上游 `https://github.com/JonathonLuiten/TrackEval` 的 clone，`origin` 指向上游作者，没有写权限，所以改动以补丁形式归档在本仓库。

## 0001-numpy-compat.patch

- 来源提交：`3bfbcf9`（本地 TrackEval `master` 分支 HEAD，作者 qgqnoqqq <zongguoq@gmail.com>）
- 改动：`np.float` / `np.int` → 内置 `float` / `int`，共 3 个文件、12 行
  - `trackeval/datasets/mot_challenge_2d_box.py`
  - `trackeval/metrics/hota.py`
  - `trackeval/metrics/identity.py`
- 原因：numpy ≥ 1.24 移除了 `np.float` / `np.int` 这两个别名，上游原版在当前环境会直接 `AttributeError`，评测跑不起来
- 性质：纯类型别名等价替换，不改变匹配阈值、预处理与统计逻辑，指标口径不变

## 应用方式

```bash
cd /path/to/TrackEval
git apply "patches/trackeval/0001-numpy-compat.patch"   # 只打改动
# 或保留提交信息：
git am "patches/trackeval/0001-numpy-compat.patch"
```

应用后用 `git diff --stat` 应看到 3 files changed, 12 insertions(+), 12 deletions(-)。
