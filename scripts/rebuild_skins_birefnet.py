"""
Unified studio-grade BiRefNet + Real-3D-Mouse + Rounded-Keyboard skin rebuilder (CPU).

Rebuilds skins from raw_videos/<skin_id>/ using:
  1. BiRefNet-general-lite (ONNX CPU) for hair-strand-level person, clothing, armpit & finger alpha
  2. 2x supersampled rounded keyboard polygon (zero flicker, never dropped by AI)
  3. Exact organic 3D mouse silhouette (GrabCut convex-hull or precision mouse shape) with smooth
     per-frame displacement tracking underneath BiRefNet's fingers in mouse.mp4
  4. Foreground color decontamination + outward RGB bleed (zero dark-wallpaper halos)
  5. 3-frame temporal fringe smoothing + premultiplied INTER_AREA 440x440 WebP export

Usage:
  python scripts/rebuild_skins_birefnet.py --skins suit goga_king --workers 2 --threads 4
  python scripts/rebuild_skins_birefnet.py --skins all
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
import time
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_ROOT = os.path.join(ROOT, "raw_videos")
SKINS_ROOT = os.path.join(ROOT, "assets", "skins")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(DBG_DIR, exist_ok=True)

OUT_SIZE = 440
DEFAULT_MODEL = os.path.join(
    os.path.expanduser("~"),
    ".rembg",
    "models",
    "birefnet-general-lite",
    "birefnet-general-lite.onnx",
)

# Worker-local ONNX session
_WORKER_SESS: ort.InferenceSession | None = None
_WORKER_INP: str = ""
_WORKER_OUT: str = ""
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _init_worker(model_path: str, threads: int) -> None:
    global _WORKER_SESS, _WORKER_INP, _WORKER_OUT
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    _WORKER_SESS = ort.InferenceSession(model_path, sess_options=so, providers=["CPUExecutionProvider"])
    _WORKER_INP = _WORKER_SESS.get_inputs()[0].name
    _WORKER_OUT = _WORKER_SESS.get_outputs()[0].name


def _infer_single(bgr: np.ndarray) -> np.ndarray:
    assert _WORKER_SESS is not None
    h, w = bgr.shape[:2]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = cv2.resize(rgb, (1024, 1024), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    img = (img - _MEAN) / _STD
    inp = np.transpose(img, (2, 0, 1))[None, ...]
    out = _WORKER_SESS.run([_WORKER_OUT], {_WORKER_INP: inp})[0]
    pred = np.squeeze(out)
    if pred.min() < -0.1 or pred.max() > 1.1:
        pred = 1.0 / (1.0 + np.exp(-np.clip(pred, -20.0, 20.0)))
    pred = np.clip(pred, 0.0, 1.0).astype(np.float32)
    return cv2.resize(pred, (w, h), interpolation=cv2.INTER_LINEAR)


def infer_batch(
    frames: list[np.ndarray],
    pool: ProcessPoolExecutor | None,
    label: str,
) -> list[np.ndarray]:
    n = len(frames)
    t0 = time.perf_counter()
    results: list[np.ndarray] = []
    if pool is None:
        for i, f in enumerate(frames):
            results.append(_infer_single(f))
            if (i + 1) % 20 == 0 or (i + 1) == n:
                elapsed = time.perf_counter() - t0
                rate = (i + 1) / max(elapsed, 1e-3)
                eta = (n - i - 1) / max(rate, 1e-3)
                print(f"    [{label}] {i + 1}/{n} ({elapsed:.1f}s elapsed, ~{eta:.0f}s left)", flush=True)
    else:
        for i, alpha in enumerate(pool.map(_infer_single, frames, chunksize=2)):
            results.append(alpha)
            if (i + 1) % 20 == 0 or (i + 1) == n:
                elapsed = time.perf_counter() - t0
                rate = (i + 1) / max(elapsed, 1e-3)
                eta = (n - i - 1) / max(rate, 1e-3)
                print(f"    [{label}] {i + 1}/{n} ({elapsed:.1f}s elapsed, ~{eta:.0f}s left)", flush=True)
    return results


def load_video_frames(path: str) -> list[np.ndarray]:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video: {path}")
    frames: list[np.ndarray] = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    cap.release()
    return frames


def align_vertical_idle(idle_frames: list[np.ndarray], ref_frame: np.ndarray) -> list[np.ndarray]:
    ih, iw = idle_frames[0].shape[:2]
    rh, rw = ref_frame.shape[:2]
    if (ih, iw) == (rh, rw):
        return idle_frames
    tpl = ref_frame[180:660, 100:620]
    best = (-1.0, 1.0, 0, 0)
    for sc in np.linspace(0.97, 1.03, 13):
        rz = cv2.resize(idle_frames[0], (int(round(iw * sc)), int(round(ih * sc))), interpolation=cv2.INTER_AREA)
        if rz.shape[0] < tpl.shape[0] or rz.shape[1] < tpl.shape[1]:
            continue
        res = cv2.matchTemplate(rz, tpl, cv2.TM_CCOEFF_NORMED)
        _, val, _, loc = cv2.minMaxLoc(res)
        if val > best[0]:
            best = (val, float(sc), int(loc[0] - 100), int(loc[1] - 180))
    score, sc, cx0, cy0 = best
    print(f"  Aligned vertical idle -> 720x720: score={score:.4f}, scale={sc:.4f}, crop=({cx0}, {cy0})", flush=True)
    new_w, new_h = int(round(iw * sc)), int(round(ih * sc))
    out: list[np.ndarray] = []
    for f in idle_frames:
        rz = cv2.resize(f, (new_w, new_h), interpolation=cv2.INTER_AREA)
        bg_val = np.median(rz[20:80, 20:80], axis=(0, 1)).astype(np.uint8)
        canvas = np.empty((rh, rw, 3), dtype=np.uint8)
        canvas[:, :] = bg_val
        sx0, sy0 = max(0, cx0), max(0, cy0)
        dx0, dy0 = max(0, -cx0), max(0, -cy0)
        cw = min(rw - dx0, new_w - sx0)
        ch = min(rh - dy0, new_h - sy0)
        canvas[dy0:dy0 + ch, dx0:dx0 + cw] = rz[sy0:sy0 + ch, sx0:sx0 + cw]
        out.append(canvas)
    return out


def stabilize_to_reference(frames: list[np.ndarray], ref_frame: np.ndarray, desk_y: int) -> list[np.ndarray]:
    h, w = ref_frame.shape[:2]
    tpl_y0, tpl_y1, tpl_x0, tpl_x1 = 626, 694, 150, 470
    tpl = cv2.cvtColor(ref_frame[tpl_y0:tpl_y1, tpl_x0:tpl_x1], cv2.COLOR_BGR2GRAY)
    th, tw = tpl.shape[:2]
    sample_ids = list(range(0, len(frames), 5))
    if sample_ids[-1] != len(frames) - 1:
        sample_ids.append(len(frames) - 1)
    scales, dxs, dys = [], [], []
    scale_grid = np.linspace(0.98, 1.14, 33)
    for idx in sample_ids:
        gray = cv2.cvtColor(frames[idx], cv2.COLOR_BGR2GRAY)
        best = (-1.0, 1.0, 0.0, 0.0)
        for sc in scale_grid:
            s_tw = max(16, int(round(tw / sc)))
            s_th = max(16, int(round(th / sc)))
            t_rz = cv2.resize(tpl, (s_tw, s_th), interpolation=cv2.INTER_AREA)
            roi = gray[540:718, 60:560]
            if roi.shape[0] < s_th or roi.shape[1] < s_tw:
                continue
            res = cv2.matchTemplate(roi, t_rz, cv2.TM_CCOEFF_NORMED)
            _, val, _, loc = cv2.minMaxLoc(res)
            if val > best[0]:
                rx, ry = loc[0] + 60, loc[1] + 540
                best = (val, float(sc), float(tpl_x0 - sc * rx), float(tpl_y0 - sc * ry))
        scales.append(best[1])
        dxs.append(best[2])
        dys.append(best[3])
    t_s = np.array(sample_ids, dtype=np.float64)
    t_all = np.arange(len(frames), dtype=np.float64)
    deg = min(2, len(sample_ids) - 1)
    p_sc = np.polyval(np.polyfit(t_s, scales, deg), t_all)
    p_tx = np.polyval(np.polyfit(t_s, dxs, deg), t_all)
    p_ty = np.polyval(np.polyfit(t_s, dys, deg), t_all)
    print(f"  Stabilized mouse: scale {p_sc[0]:.3f}->{p_sc[-1]:.3f}, tx {p_tx[0]:+.1f}->{p_tx[-1]:+.1f}", flush=True)
    out: list[np.ndarray] = []
    for i, f in enumerate(frames):
        M = np.array([[p_sc[i], 0.0, p_tx[i]], [0.0, p_sc[i], p_ty[i]]], dtype=np.float32)
        bg_col = tuple(int(v) for v in np.median(f[20:70, 30:80], axis=(0, 1)))
        warped = cv2.warpAffine(f, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=bg_col)
        pad_l = max(0, int(np.ceil(p_tx[i])) + 2)
        if pad_l > 0:
            warped[:desk_y, :min(pad_l, 50)] = bg_col
        out.append(warped)
    return out


def build_kb_mask(h: int, w: int, kb_poly: np.ndarray) -> np.ndarray:
    kb = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(kb, [kb_poly * 2], 255)
    kb = cv2.morphologyEx(kb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (23, 23)))
    return cv2.resize(kb.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)


def build_ellipse_mouse_mask(h: int, w: int, ell: tuple[int, int, int, int, int]) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    ms = np.zeros((h * 2, w * 2), dtype=np.uint8)
    mcx, mcy, mrx, mry, mang = ell
    cv2.ellipse(ms, (mcx * 2, mcy * 2), (mrx * 2, mry * 2), mang, 0, 360, 255, thickness=-1)
    ms_f = cv2.resize(ms.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    ys, xs = np.where(ms_f > 0.5)
    tight = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    return ms_f, tight


def extract_grabcut_mouse_mask(
    bgr0: np.ndarray,
    desk_y: int,
    mouse_box: tuple[int, int, int, int],
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Extract exact organic 3D mouse silhouette from frame 0 using GrabCut + convex smoothing."""
    h, w = bgr0.shape[:2]
    x0, y0, x1, y1 = mouse_box
    roi = bgr0[y0:y1, x0:x1]
    rh, rw = roi.shape[:2]

    lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    grad = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    desk_sample = cv2.cvtColor(bgr0[desk_y + 18:min(h - 6, desk_y + 82), 6:36], cv2.COLOR_BGR2LAB).astype(np.float32)
    desk_lab = np.median(desk_sample.reshape(-1, 3), axis=0)
    dL = lab[:, :, 0] - desk_lab[0]
    dist_desk = np.linalg.norm(lab - desk_lab[None, None, :], axis=2)

    bright = (dL > 8.0) & (np.arange(rh)[:, None] > 10) & (np.arange(rh)[:, None] < rh - 8)
    ys_b, xs_b = np.where(bright)
    mx_c = float(np.median(xs_b)) if len(xs_b) > 40 else rw * 0.52
    my_c = float(np.median(ys_b)) if len(ys_b) > 40 else rh * 0.50

    yy, xx = np.mgrid[0:rh, 0:rw]
    ang = np.deg2rad(20.0)
    ux = (xx - mx_c) * np.cos(ang) + (yy - my_c) * np.sin(ang)
    uy = -(xx - mx_c) * np.sin(ang) + (yy - my_c) * np.cos(ang)
    norm_r2 = (ux / 56.0) ** 2 + (uy / 36.0) ** 2

    gc_mask = np.full((rh, rw), cv2.GC_PR_BGD, dtype=np.uint8)
    gc_mask[:6, :] = cv2.GC_BGD
    gc_mask[-6:, :] = cv2.GC_BGD
    gc_mask[:, :8] = cv2.GC_BGD
    gc_mask[norm_r2 > 1.35] = cv2.GC_BGD
    gc_mask[(dist_desk < 7.5) & (grad < 10.0) & (norm_r2 > 0.75)] = cv2.GC_BGD
    gc_mask[norm_r2 <= 0.98] = cv2.GC_PR_FGD
    gc_mask[(norm_r2 < 0.65) & (dL > 6.0)] = cv2.GC_FGD

    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(roi, gc_mask, None, bgd, fgd, 5, cv2.GC_INIT_WITH_MASK)

    fg = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
    n_c, lbl, st, _ = cv2.connectedComponentsWithStats(fg)
    if n_c > 1:
        best = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        fg = (lbl == best).astype(np.uint8)

    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull_mask = np.zeros_like(fg)
    if cnts:
        hull = cv2.convexHull(max(cnts, key=cv2.contourArea))
        cv2.drawContours(hull_mask, [hull], -1, 1, thickness=-1)
    hull_mask = cv2.erode(hull_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    alpha_roi = cv2.GaussianBlur(hull_mask.astype(np.float32), (3, 3), 0.7)

    full = np.zeros((h, w), dtype=np.float32)
    full[y0:y1, x0:x1] = alpha_roi
    ys, xs = np.where(hull_mask > 0)
    tight = (x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()), y0 + int(ys.max()))
    return full, tight


def track_mouse_sequence(
    frames: list[np.ndarray],
    bgr0: np.ndarray,
    static_mouse_alpha: np.ndarray,
    mouse_tight: tuple[int, int, int, int],
) -> list[np.ndarray]:
    """Track smooth mouse (dx, dy) across mouse.mp4 and shift the exact 3D mouse silhouette."""
    h, w = bgr0.shape[:2]
    tx0, ty0, tx1, ty1 = mouse_tight
    my_mid = ty0 + int((ty1 - ty0) * 0.35)
    tpl = cv2.cvtColor(bgr0[my_mid:ty1, tx0:tx1], cv2.COLOR_BGR2GRAY)
    tpl_mask = (static_mouse_alpha[my_mid:ty1, tx0:tx1] > 0.5).astype(np.uint8) * 255

    pad_x, pad_y = 22, 16
    sx0, sy0 = max(0, tx0 - pad_x), max(0, my_mid - pad_y)
    sx1, sy1 = min(w, tx1 + pad_x), min(h, ty1 + pad_y)

    raw_dx, raw_dy = [], []
    prev_dx, prev_dy = 0.0, 0.0
    for f in frames:
        search = cv2.cvtColor(f[sy0:sy1, sx0:sx1], cv2.COLOR_BGR2GRAY)
        dx, dy = prev_dx, prev_dy
        if search.shape[0] >= tpl.shape[0] and search.shape[1] >= tpl.shape[1]:
            res = cv2.matchTemplate(search, tpl, cv2.TM_CCOEFF_NORMED, mask=tpl_mask)
            _, val, _, loc = cv2.minMaxLoc(res)
            if np.isfinite(val) and val > 0.32:
                dx = float(np.clip((sx0 + loc[0]) - tx0, -18, 22))
                dy = float(np.clip((sy0 + loc[1]) - my_mid, -12, 12))
        raw_dx.append(dx)
        raw_dy.append(dy)
        prev_dx, prev_dy = dx, dy

    # 5-frame median + gentle moving average so the tracked mouse glides with zero jitter
    n = len(frames)
    dx_arr = np.array(raw_dx, dtype=np.float32)
    dy_arr = np.array(raw_dy, dtype=np.float32)
    sm_dx = np.array([np.median(dx_arr[max(0, i - 2):min(n, i + 3)]) for i in range(n)], dtype=np.float32)
    sm_dy = np.array([np.median(dy_arr[max(0, i - 2):min(n, i + 3)]) for i in range(n)], dtype=np.float32)
    if n >= 5:
        k = np.array([0.15, 0.20, 0.30, 0.20, 0.15], dtype=np.float32)
        sm_dx = np.convolve(np.pad(sm_dx, 2, mode="edge"), k, mode="valid")
        sm_dy = np.convolve(np.pad(sm_dy, 2, mode="edge"), k, mode="valid")

    shifted_list: list[np.ndarray] = []
    for i in range(n):
        M = np.array([[1.0, 0.0, float(sm_dx[i])], [0.0, 1.0, float(sm_dy[i])]], dtype=np.float32)
        shifted = cv2.warpAffine(static_mouse_alpha, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0.0)
        shifted_list.append(shifted)
    return shifted_list


def decontam_and_downsample(bgr: np.ndarray, alpha: np.ndarray, gain_match: float = 1.0) -> Image.Image:
    bgr_f = bgr.astype(np.float32)
    if abs(gain_match - 1.0) > 1e-4:
        bgr_f = np.clip(bgr_f * gain_match, 0.0, 255.0)
    sure_fg = (alpha > 0.94).astype(np.float32)
    num = cv2.GaussianBlur(bgr_f * sure_fg[:, :, None], (21, 21), sigmaX=5.0)
    den = cv2.GaussianBlur(sure_fg, (21, 21), sigmaX=5.0)[:, :, None]
    valid = den[:, :, 0] > 1e-4
    nearest = np.where(den > 1e-4, num / np.maximum(den, 1e-4), bgr_f)

    out = bgr_f.copy()
    out[(alpha <= 0.02) & valid] = nearest[(alpha <= 0.02) & valid]
    rim = (alpha > 0.02) & (alpha < 0.94) & valid
    if np.any(rim):
        dehalo = np.minimum(bgr_f, nearest + 6.0)
        mix = np.clip((alpha - 0.50) / 0.44, 0.0, 1.0)[:, :, None]
        out[rim] = (mix * dehalo + (1.0 - mix) * nearest)[rim]

    rgb_f = np.clip(out[:, :, ::-1], 0, 255)
    aw = cv2.resize(alpha, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
    pmr = cv2.resize(rgb_f * alpha[:, :, None], (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
    rgb_o = np.where(aw[:, :, None] > 1e-4, pmr / np.maximum(aw[:, :, None], 1e-4), 0.0)
    rgba = np.dstack([np.clip(rgb_o, 0, 255), np.clip(aw * 255.0, 0, 255)]).astype(np.uint8)
    return Image.fromarray(rgba)


def render_on_checkerboard(im: Image.Image, sz: int = 280) -> np.ndarray:
    bg = Image.new("RGBA", (sz, sz), (26, 31, 42, 255))
    arr = np.array(bg)
    for y in range(0, sz, 20):
        for x in range(0, sz, 20):
            if ((x // 20) + (y // 20)) % 2 == 1:
                arr[y:y + 20, x:x + 20, :3] = [40, 48, 64]
    bg = Image.fromarray(arr)
    bg.alpha_composite(im.resize((sz, sz), Image.Resampling.LANCZOS))
    return np.array(bg.convert("RGB"))


SKIN_SPECS: dict[str, dict[str, Any]] = {
    "suit": {
        "name": "精英小西装",
        "desk_y": 596,
        "kb_poly": np.array([(58, 605), (546, 605), (554, 697), (44, 697)], dtype=np.int32),
        "mouse_mode": "grabcut",
        "mouse_box": (575, 602, 698, 704),
        "idle_slice": list(range(0, 85)),
        "typing_slice": [0, 4, 8] + list(range(10, 104)),
        "mouse_slice": list(range(0, 86)),
        "slam_slice": [0, 10, 16, 20, 22] + list(range(23, 37)) + [40, 48, 56, 62] + list(range(64, 85)),
        "stabilize_mouse": True,
        "align_idle": False,
        "gains": {"idle": 1.00, "typing": 1.03, "mouse": 0.97, "slam": 1.01},
        "poster_from": "idle",
        "meta": {
            "fps": 26.0, "mouse_fps": 26.0, "slam_fps": 30.0, "idle_fps": 18.0,
            "slam_start_idle": 1.0, "slam_start_retract": 4.0, "slam_impact_frame": 29.0, "slam_end_pose": "in",
        },
        "verify_slam": (18, 27, 29),
    },
    "goga_king": {
        "name": "咕嘎大王T恤",
        "desk_y": 593,
        "kb_poly": np.array([(58, 605), (546, 605), (554, 697), (44, 697)], dtype=np.int32),
        "mouse_mode": "grabcut",
        "mouse_box": (575, 602, 698, 704),
        "idle_slice": list(range(0, 85)),
        "typing_slice": list(range(0, 97)),
        "mouse_slice": list(range(0, 97)),
        "slam_slice": list(range(0, 21)) + [26, 36, 46, 56] + list(range(58, 79)),
        "stabilize_mouse": False,
        "align_idle": False,
        "gains": {"idle": 1.0, "typing": 1.0, "mouse": 1.0, "slam": 1.0},
        "poster_from": "typing",
        "meta": {
            "fps": 26.0, "mouse_fps": 26.0, "slam_fps": 32.0, "idle_fps": 18.0,
            "slam_start_idle": 2.0, "slam_start_retract": 8.0, "slam_impact_frame": 31.0, "slam_end_pose": "in",
        },
        "verify_slam": (19, 29, 31),
    },
    "christmas": {
        "name": "圣诞红绒连帽",
        "desk_y": 594,
        "kb_poly": np.array([(44, 603), (554, 603), (568, 699), (25, 699)], dtype=np.int32),
        "mouse_mode": "ellipse",
        "mouse_ellipse": (660, 656, 52, 36, 20),
        "idle_slice": list(range(0, 55)),
        "typing_slice": list(range(0, 57)),
        "mouse_slice": list(range(0, 83)),
        "slam_slice": list(range(0, 21)) + [24, 36, 48, 58] + list(range(60, 81)),
        "stabilize_mouse": False,
        "align_idle": False,
        "gains": {"idle": 1.025, "typing": 1.0, "mouse": 1.0, "slam": 1.0},
        "poster_from": "typing",
        "meta": {
            "fps": 28.0, "mouse_fps": 28.0, "slam_fps": 32.0, "idle_fps": 17.0,
            "slam_start_idle": 2.0, "slam_start_retract": 8.0, "slam_impact_frame": 33.0, "slam_end_pose": "in",
        },
        "verify_slam": (18, 31, 33),
    },
    "christmas_sweater": {
        "name": "圣诞毛衣装",
        "desk_y": 599,
        "kb_poly": np.array([(42, 605), (554, 605), (568, 699), (24, 699)], dtype=np.int32),
        "mouse_mode": "ellipse",
        "mouse_ellipse": (658, 656, 52, 36, 20),
        "idle_slice": list(range(0, 85)),
        "typing_slice": list(range(0, 97)),
        "mouse_slice": list(range(0, 97)),
        "slam_slice": [0, 12, 22, 26, 28, 30] + list(range(31, 43)) + [46, 56, 66, 75] + list(range(77, 97)),
        "stabilize_mouse": False,
        "align_idle": True,
        "gains": {"idle": 1.0, "typing": 1.0, "mouse": 1.0, "slam": 1.0},
        "poster_from": "typing",
        "meta": {
            "fps": 26.0, "mouse_fps": 26.0, "slam_fps": 30.0, "idle_fps": 18.0,
            "slam_start_idle": 1.0, "slam_start_retract": 5.0, "slam_impact_frame": 29.0, "slam_end_pose": "in",
        },
        "verify_slam": (16, 27, 29),
    },
}


def rebuild_skin(skin_id: str, pool: ProcessPoolExecutor | None) -> None:
    spec = SKIN_SPECS[skin_id]
    raw_dir = os.path.join(RAW_ROOT, skin_id)
    out_dir = os.path.join(SKINS_ROOT, skin_id)
    os.makedirs(out_dir, exist_ok=True)
    print(f"\n========== Rebuilding skin: {skin_id} ({spec['name']}) ==========", flush=True)
    t_skin = time.perf_counter()

    raw_idle = load_video_frames(os.path.join(raw_dir, "idle.mp4"))
    raw_typing = load_video_frames(os.path.join(raw_dir, "typing.mp4"))
    raw_mouse = load_video_frames(os.path.join(raw_dir, "mouse.mp4"))
    raw_slam = load_video_frames(os.path.join(raw_dir, "slam.mp4"))

    ref0 = raw_typing[0]
    h, w = ref0.shape[:2]
    desk_y = int(spec["desk_y"])

    if spec["align_idle"]:
        raw_idle = align_vertical_idle(raw_idle, ref0)

    idle_frames = [raw_idle[i] for i in spec["idle_slice"]]
    typing_frames = [raw_typing[i] for i in spec["typing_slice"]]
    mouse_frames = [raw_mouse[i] for i in spec["mouse_slice"]]
    if spec["stabilize_mouse"]:
        mouse_frames = stabilize_to_reference(mouse_frames, ref0, desk_y)
    slam_frames = [raw_slam[i] for i in spec["slam_slice"]]

    kb_alpha = build_kb_mask(h, w, spec["kb_poly"])
    if spec["mouse_mode"] == "grabcut":
        static_mouse_alpha, mouse_tight = extract_grabcut_mouse_mask(ref0, desk_y, spec["mouse_box"])
    else:
        static_mouse_alpha, mouse_tight = build_ellipse_mouse_mask(h, w, spec["mouse_ellipse"])

    # Precompute smooth tracked 3D mouse masks for mouse.mp4
    tracked_mouse_masks = track_mouse_sequence(mouse_frames, ref0, static_mouse_alpha, mouse_tight)

    clips_cfg = [
        ("idle", idle_frames, float(spec["meta"]["idle_fps"]), False, False),
        ("typing", typing_frames, float(spec["meta"]["fps"]), False, False),
        ("mouse", mouse_frames, float(spec["meta"]["mouse_fps"]), True, False),
        ("slam", slam_frames, float(spec["meta"]["slam_fps"]), False, True),
    ]

    built: dict[str, list[Image.Image]] = {}
    for tag, frs, out_fps, is_mouse, is_slam in clips_cfg:
        ai_alphas = infer_batch(frs, pool, f"{skin_id}/{tag}")
        n = len(frs)
        combined: list[np.ndarray] = []
        for i in range(n):
            a = ai_alphas[i].copy()
            # Clean any bottom tabletop shadow below keyboard/mouse (keep fingers & mouse intact!)
            a[703:, :] = 0.0
            # Drop stray isolated corner residue on bottom-left/right desk margins outside keyboard & mouse
            m_mask = tracked_mouse_masks[i] if is_mouse else static_mouse_alpha
            a = np.maximum(a, np.maximum(kb_alpha, m_mask))
            combined.append(a)

        gain = float(spec["gains"].get(tag, 1.0))
        pil_frames: list[Image.Image] = []
        for i in range(n):
            a_cur = combined[i]
            a_prev = combined[max(0, i - 1)]
            a_next = combined[min(n - 1, i + 1)]
            a_sm = a_cur.copy()
            fringe = (a_cur > 0.02) & (a_cur < 0.98)
            fringe[220 if is_slam else (desk_y - 12):, :] = False
            a_sm[fringe] = 0.18 * a_prev[fringe] + 0.64 * a_cur[fringe] + 0.18 * a_next[fringe]
            pil_frames.append(decontam_and_downsample(frs[i], a_sm, gain_match=gain))

        out_p = os.path.join(out_dir, f"{tag}.webp")
        pil_frames[0].save(
            out_p,
            format="WEBP",
            save_all=True,
            append_images=pil_frames[1:],
            duration=int(round(1000.0 / out_fps)),
            loop=0,
            quality=90,
            method=4,
        )
        mb = os.path.getsize(out_p) / (1024 * 1024)
        print(f"  Saved {skin_id}/{tag}.webp: {n} frames @ {out_fps:.1f} fps ({mb:.2f} MB)", flush=True)
        built[tag] = pil_frames

    poster_src = built[spec["poster_from"]][0]
    poster_src.save(os.path.join(out_dir, "poster.webp"), format="WEBP", quality=92)

    meta = {
        "id": skin_id,
        "name": spec["name"],
        **spec["meta"],
        "idle_frames": len(built["idle"]),
        "typing_frames": len(built["typing"]),
        "mouse_frames": len(built["mouse"]),
        "slam_frames": len(built["slam"]),
        "frame_size": OUT_SIZE,
    }
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # Save dark-checkerboard verification sheets
    s0, s1, s2 = spec["verify_slam"]
    row1 = np.hstack([
        render_on_checkerboard(built["idle"][0], 280),
        render_on_checkerboard(built["idle"][min(40, len(built["idle"]) - 1)], 280),
        render_on_checkerboard(built["typing"][0], 280),
        render_on_checkerboard(built["typing"][min(40, len(built["typing"]) - 1)], 280),
    ])
    row2 = np.hstack([
        render_on_checkerboard(built["mouse"][min(40, len(built["mouse"]) - 1)], 280),
        render_on_checkerboard(built["slam"][s0], 280),
        render_on_checkerboard(built["slam"][s1], 280),
        render_on_checkerboard(built["slam"][s2], 280),
    ])
    Image.fromarray(np.vstack([row1, row2])).save(os.path.join(DBG_DIR, f"{skin_id}_birefnet_verify.png"))

    z_idl = Image.fromarray(render_on_checkerboard(built["idle"][0], 440))
    z_typ = Image.fromarray(render_on_checkerboard(built["typing"][min(40, len(built["typing"]) - 1)], 440))
    z_mou = Image.fromarray(render_on_checkerboard(built["mouse"][min(40, len(built["mouse"]) - 1)], 440))
    z_slm = Image.fromarray(render_on_checkerboard(built["slam"][s0], 440))
    zoom_row = np.hstack([
        np.array(z_idl.crop((100, 10, 320, 210)).resize((300, 270), Image.Resampling.NEAREST)),
        np.array(z_typ.crop((240, 260, 440, 440)).resize((300, 270), Image.Resampling.NEAREST)),
        np.array(z_mou.crop((240, 260, 440, 440)).resize((300, 270), Image.Resampling.NEAREST)),
        np.array(z_slm.crop((20, 80, 220, 260)).resize((300, 270), Image.Resampling.NEAREST)),
    ])
    Image.fromarray(zoom_row).save(os.path.join(DBG_DIR, f"{skin_id}_birefnet_zoom.png"))
    print(f"Finished {skin_id} in {(time.perf_counter() - t_skin) / 60:.1f} min!", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skins", nargs="+", default=["all"], help="Skin IDs or 'all'")
    ap.add_argument("--workers", type=int, default=2, help="Number of CPU worker processes")
    ap.add_argument("--threads", type=int, default=6, help="ONNX intra-op threads per worker")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    args = ap.parse_args()

    targets = list(SKIN_SPECS.keys()) if args.skins == ["all"] else args.skins
    for sid in targets:
        if sid not in SKIN_SPECS:
            raise SystemExit(f"Unknown skin '{sid}'. Choices: {list(SKIN_SPECS.keys())}")

    print(f"Starting BiRefNet CPU rebuild for {targets} (workers={args.workers}, threads={args.threads})", flush=True)
    if args.workers <= 1:
        _init_worker(args.model, args.threads)
        for sid in targets:
            rebuild_skin(sid, None)
    else:
        with ProcessPoolExecutor(
            max_workers=args.workers,
            initializer=_init_worker,
            initargs=(args.model, args.threads),
        ) as pool:
            for sid in targets:
                rebuild_skin(sid, pool)
    print("\nALL REQUESTED SKINS REBUILT SUCCESSFULLY!", flush=True)


if __name__ == "__main__":
    main()
