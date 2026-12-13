"""纯 numpy 的混合校验：确认 src.video_pet.blend_rgba 与 cv2.addWeighted 语义一致。

背景：视频帧之间做交叉淡化，旧实现用 opencv 的 addWeighted。openCV 是 112 MB 的
重量级依赖，而这里只用了一行，所以改成 uint16 整数运算的纯 numpy 实现，
把 cv2 从运行依赖里去掉（打包体积和安装失败率都大幅下降）。

本脚本不依赖 opencv，直接用 float 参考公式对比，允许 ±1 的舍入误差。

用法（在项目根目录）：
    python -m tests.check_blend
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

# 支持两种跑法：仓库根目录 `python -m tests.check_blend`，或直接
# `python tests\check_blend.py`（此时把仓库根目录塞进 sys.path）。
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from src.video_pet import blend_rgba
except Exception as exc:  # pragma: no cover - 环境问题要显式报出来
    print(f"[FAIL] 无法导入 src.video_pet.blend_rgba: {exc}")
    raise SystemExit(1)


TOLERANCE = 1


def reference(prev: np.ndarray, cur: np.ndarray, t: float) -> np.ndarray:
    t = min(1.0, max(0.0, float(t)))
    mixed = prev.astype(np.float64) * (1.0 - t) + cur.astype(np.float64) * t
    return np.clip(np.rint(mixed), 0, 255).astype(np.uint8)


def check_case(shape: tuple[int, ...], t: float, rng: np.random.Generator) -> str:
    prev = rng.integers(0, 256, size=shape, dtype=np.uint8)
    cur = rng.integers(0, 256, size=shape, dtype=np.uint8)
    got = blend_rgba(prev, cur, t)
    want = reference(prev, cur, t)

    if got.shape != want.shape:
        return f"shape {got.shape} != {want.shape}"
    if got.dtype != np.uint8:
        return f"dtype {got.dtype} != uint8"

    diff = np.abs(got.astype(np.int16) - want.astype(np.int16))
    worst = int(diff.max())
    if worst > TOLERANCE:
        idx = np.unravel_index(int(np.argmax(diff)), diff.shape)
        return f"max diff {worst} at {idx}: got={got[idx]} want={want[idx]}"
    return ""


def check_endpoints(rng: np.random.Generator) -> list[str]:
    problems = []
    for shape in [(1, 1, 4), (4, 5, 4), (37, 64, 4)]:
        prev = rng.integers(0, 256, size=shape, dtype=np.uint8)
        cur = rng.integers(0, 256, size=shape, dtype=np.uint8)
        if not np.array_equal(blend_rgba(prev, cur, 0.0), prev):
            problems.append(f"t=0 未还原上一帧 shape={shape}")
        if not np.array_equal(blend_rgba(prev, cur, 1.0), cur):
            problems.append(f"t=1 未到达下一帧 shape={shape}")
        if not np.array_equal(blend_rgba(prev, prev, 0.5), prev):
            problems.append(f"两帧相同时结果应不变 shape={shape}")
    return problems


def main() -> int:
    rng = np.random.default_rng(20240607)
    failures: list[str] = []

    cases = [
        ((1, 1, 4), 0.0),
        ((1, 1, 4), 1.0),
        ((16, 16, 4), 0.25),
        ((16, 16, 4), 0.5),
        ((23, 41, 4), 0.75),
        ((64, 64, 4), 0.13),
        ((64, 64, 4), 0.99),
        ((7, 3, 4), -0.5),   # 越界应被夹紧
        ((7, 3, 4), 1.5),
    ]
    for shape, t in cases:
        problem = check_case(shape, t, rng)
        if problem:
            failures.append(f"shape={shape} t={t}: {problem}")

    failures.extend(check_endpoints(rng))

    if failures:
        for f in failures:
            print(f"[FAIL] {f}")
        return 1

    print(f"[OK] blend_rgba 与参考实现一致（{len(cases)} 组随机用例，容差 ±{TOLERANCE}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
