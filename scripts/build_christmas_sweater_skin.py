"""
Precision frame-by-frame matting & RGBA WebP builder for the Christmas Sweater skin (圣诞毛衣装).

Inputs (in raw_videos/christmas_sweater/):
  - idle.mp4   (720x1280 @ 24fps): template-aligned to 720x720 matching typing f0, kept f0..f84 @ 18fps
  - typing.mp4 (720x720  @ 24fps): kept f0..f96 (f0..f16 Pose OUT->IN bridge + f16..f96 rapid typing) @ 26fps
  - mouse.mp4  (720x720  @ 24fps): kept f0..f96 active mouse movement @ 26fps
  - slam.mp4   (720x720  @ 24fps): trimmed slow lead-in & long peak hold -> 42 crisp frames @ 30fps
                                   (impact at index 29, settles in Pose IN)

Outputs (in assets/skins/christmas_sweater/):
  - idle.webp, typing.webp, mouse.webp, slam.webp, poster.webp (440x440 RGBA) + meta.json
"""

from __future__ import annotations

import json
import os
import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.environ.get("GOGA_RAW_VIDEO_DIR", os.path.join(ROOT, "raw_videos", "christmas_sweater"))
OUT_DIR = os.path.join(ROOT, "assets", "skins", "christmas_sweater")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(DBG_DIR, exist_ok=True)

OUT_SIZE = 440
DESK_Y = 599

# Exact 720x720 static keyboard & mouse geometry measured from skin2_grid_f0.png
KB_POLY = np.array([(42, 605), (554, 605), (568, 699), (24, 699)], dtype=np.int32)
MOUSE_ELLIPSE = (658, 656, 52, 36, 20)


def load_video_frames(path: str) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video: {path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 24.0
    frames: list[np.ndarray] = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    cap.release()
    return frames, fps


def align_vertical_idle(idle_frames: list[np.ndarray], ref_frame: np.ndarray) -> list[np.ndarray]:
    """Align 720x1280 vertical idle video precisely onto the 720x720 typing f0 canvas."""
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
    print(f"Aligned vertical idle -> 720x720: score={score:.4f}, scale={sc:.4f}, crop=({cx0}, {cy0})")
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


def guided_filter_sweater(guide_bgr: np.ndarray, p: np.ndarray, radius: int = 3, eps: float = 5e-4) -> np.ndarray:
    """Edge-preserving guided filter sensitive to dark green knit, red hat, skin, AND warm white pompom."""
    b, g, r = cv2.split(guide_bgr.astype(np.float32) / 255.0)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = np.clip((r + 0.5 * g - 1.5 * b) * 0.5 + 0.5, 0.0, 1.0)
    I = np.clip(0.60 * luma + 0.40 * warm, 0.0, 1.0)
    k = (2 * radius + 1, 2 * radius + 1)
    mean_I = cv2.boxFilter(I, cv2.CV_32F, k)
    mean_p = cv2.boxFilter(p, cv2.CV_32F, k)
    corr_Ip = cv2.boxFilter(I * p, cv2.CV_32F, k)
    cov_Ip = corr_Ip - mean_I * mean_p
    mean_II = cv2.boxFilter(I * I, cv2.CV_32F, k)
    var_I = mean_II - mean_I * mean_I
    a = cov_Ip / (var_I + eps)
    b_coef = mean_p - a * mean_I
    return np.clip(cv2.boxFilter(a, cv2.CV_32F, k) * I + cv2.boxFilter(b_coef, cv2.CV_32F, k), 0.0, 1.0)


def build_static_masks(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    kb = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(kb, [KB_POLY * 2], 255)
    kb = cv2.morphologyEx(kb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (23, 23)))
    kb_f = cv2.resize(kb.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)

    ms = np.zeros((h * 2, w * 2), dtype=np.uint8)
    mcx, mcy, mrx, mry, mang = MOUSE_ELLIPSE
    cv2.ellipse(ms, (mcx * 2, mcy * 2), (mrx * 2, mry * 2), mang, 0, 360, 255, thickness=-1)
    ms_f = cv2.resize(ms.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    return kb_f, ms_f


def estimate_bg_fields(sub_bgr: np.ndarray, sub_lab: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    uh, w = sub_bgr.shape[:2]
    top_lab = np.median(sub_lab[6:36, np.r_[6:110, w - 110:w - 6], :], axis=(0, 1))

    left_b = np.median(sub_bgr[:, 2:22, :], axis=1)
    right_b = np.median(sub_bgr[:, w - 22:w - 2, :], axis=1)
    left_l = np.median(sub_lab[:, 2:22, :], axis=1)
    right_l = np.median(sub_lab[:, w - 22:w - 2, :], axis=1)

    left_bad = np.linalg.norm(left_l - top_lab[None, :], axis=1) > 20.0
    right_bad = np.linalg.norm(right_l - top_lab[None, :], axis=1) > 20.0
    if np.any(~left_bad):
        good_idx = np.where(~left_bad)[0]
        for r in np.where(left_bad)[0]:
            nearest = good_idx[np.argmin(np.abs(good_idx - r))]
            left_b[r] = left_b[nearest]
            left_l[r] = left_l[nearest]
    if np.any(~right_bad):
        good_idx = np.where(~right_bad)[0]
        for r in np.where(right_bad)[0]:
            nearest = good_idx[np.argmin(np.abs(good_idx - r))]
            right_b[r] = right_b[nearest]
            right_l[r] = right_l[nearest]

    k_v = min(21, uh if uh % 2 == 1 else uh - 1)
    left_b = cv2.GaussianBlur(left_b[:, None, :], (1, k_v), 0)[:, 0, :]
    right_b = cv2.GaussianBlur(right_b[:, None, :], (1, k_v), 0)[:, 0, :]
    left_l = cv2.GaussianBlur(left_l[:, None, :], (1, k_v), 0)[:, 0, :]
    right_l = cv2.GaussianBlur(right_l[:, None, :], (1, k_v), 0)[:, 0, :]

    t_x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    bg_bgr_field = left_b[:, None, :] * (1.0 - t_x) + right_b[:, None, :] * t_x
    bg_lab_field = left_l[:, None, :] * (1.0 - t_x) + right_l[:, None, :] * t_x
    return bg_bgr_field, bg_lab_field


def matte_frame(
    bgr: np.ndarray,
    kb_f: np.ndarray,
    ms_f: np.ndarray,
    dynamic_mouse: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    grad = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    upper_h = DESK_Y
    sub_bgr = bgr[:upper_h, :].astype(np.float32)
    sub_lab = lab[:upper_h, :]
    sat_sub = hsv[:upper_h, :, 1]
    grad_sub = grad[:upper_h, :]

    bg_bgr_field, bg_lab_field = estimate_bg_fields(sub_bgr, sub_lab)

    dL = sub_lab[:, :, 0] - bg_lab_field[:, :, 0]
    da = sub_lab[:, :, 1] - bg_lab_field[:, :, 1]
    db = sub_lab[:, :, 2] - bg_lab_field[:, :, 2]
    dist_lab = np.sqrt((dL * 0.90) ** 2 + (da * 1.40) ** 2 + (db * 1.35) ** 2)

    # All 4 videos share an ultra-clean neutral studio white backdrop (S~0.2..2.4)
    # White hat fur & pompom have noticeably lower L (by 20..90) and warmer +b / higher S (10..41)
    # Second clause catches narrow pure-white gaps between spread fingers where edge gradient is higher!
    bg_cand = (
        ((dist_lab < 13.0) & (db < 3.4) & (sat_sub < 9.5) & (grad_sub < 18.0))
        | ((dist_lab < 12.0) & (dL > -14.0) & (np.abs(db) < 2.8) & (sat_sub < 6.5) & (grad_sub < 42.0))
    ).astype(np.uint8)

    n_cc, cc_lbl, cc_st, _ = cv2.connectedComponentsWithStats(bg_cand, connectivity=4)
    desk_seed = set(cc_lbl[upper_h - 1, :100].tolist()) | set(cc_lbl[upper_h - 1, w - 130:].tolist())
    edge_lbls = (
        set(cc_lbl[0, :].tolist())
        | set(cc_lbl[:, 0].tolist())
        | set(cc_lbl[:, w - 1].tolist())
        | desk_seed
    )
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    # Also cut out enclosed pure-background pockets (between hat tail & head, and between raised palms & hat!)
    for lbl in range(1, n_cc):
        if lbl in edge_lbls:
            continue
        area = int(cc_st[lbl, cv2.CC_STAT_AREA])
        if area < 90:
            continue
        bx = int(cc_st[lbl, cv2.CC_STAT_LEFT])
        by = int(cc_st[lbl, cv2.CC_STAT_TOP])
        bw = int(cc_st[lbl, cv2.CC_STAT_WIDTH])
        bh = int(cc_st[lbl, cv2.CC_STAT_HEIGHT])
        cx, cy = bx + bw * 0.5, by + bh * 0.5
        # Protect face, full white hat brim (up to x=492), and central sweater
        in_core_body = (210 <= cx <= 492) and (95 <= cy <= 590)
        if not in_core_body:
            m_lbl = cc_lbl == lbl
            if float(sat_sub[m_lbl].mean()) < 7.5 and float(dist_lab[m_lbl].mean()) < 10.5:
                upper_bg_bin[m_lbl] = 1

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)

    # Fill ONLY tiny non-background pinhole noise (< 90px) so hat-tail & palm holes remain cleanly open
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        if hst[i, cv2.CC_STAT_AREA] < 90:
            fg_filled[hlbl == i] = 1

    fg_tight = cv2.erode(fg_filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    sure_fg = cv2.erode(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)), iterations=1)
    sure_bg = 1 - cv2.dilate(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=1)

    soft_raw = np.clip((np.maximum(dist_lab / 16.5, db / 6.0) - 0.42) / 0.58, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = guided_filter_sweater(bgr[:upper_h, :], alpha_init, radius=3, eps=4e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.28) / 0.64, 0.0, 1.0)

    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:upper_h, :] = alpha_upper

    # 2. Below DESK_Y: rounded keyboard + static/dynamic mouse + warm hands + red/green sweater cuffs
    if dynamic_mouse:
        mx0, my0, mx1, my1 = 595, 612, w - 2, 706
        m_cue = ((gray[my0:my1, mx0:mx1] < 190) & (grad[my0:my1, mx0:mx1] > 14.0)).astype(np.uint8)
        ys_m, xs_m = np.where(m_cue > 0)
        if len(xs_m) > 30:
            mcx = int(np.clip(np.median(xs_m) + mx0, 646, 672))
            mcy = int(np.clip(np.percentile(ys_m, 72) + my0 - 14, 650, 668))
        else:
            mcx, mcy = MOUSE_ELLIPSE[0], MOUSE_ELLIPSE[1]
        ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        cv2.ellipse(ms_hi, (mcx * 2, mcy * 2), (51 * 2, 35 * 2), 20, 0, 360, 255, thickness=-1)
        cur_ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    else:
        cur_ms_f = ms_f

    lower_combined = np.maximum(kb_f, cur_ms_f)

    ly0, ly1 = DESK_Y - 4, 706
    cr_l = ycrcb[ly0:ly1, :, 1]
    cb_l = ycrcb[ly0:ly1, :, 2]
    sat_l = hsv[ly0:ly1, :, 1]
    a_l = lab[ly0:ly1, :, 1]
    L_l = lab[ly0:ly1, :, 0]
    hand_cuff = (
        ((cr_l >= 139.0) & (cb_l <= 123.0) & (sat_l >= 44.0))
        | ((a_l >= 142.0) & (sat_l >= 55.0))
        | ((L_l < 110.0) & (sat_l >= 38.0))
    ).astype(np.uint8) * 255
    if not dynamic_mouse:
        hand_cuff[:, 625:] = 0
    hand_cuff = cv2.morphologyEx(hand_cuff, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    hand_cuff = cv2.morphologyEx(hand_cuff, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    h_cnts, _ = cv2.findContours(hand_cuff, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_clean = np.zeros_like(hand_cuff)
    for c in h_cnts:
        if cv2.contourArea(c) > 90:
            cv2.drawContours(h_clean, [c], -1, 255, thickness=-1)
    hand_f = cv2.GaussianBlur(h_clean.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)
    lower_combined[ly0:ly1, :] = np.maximum(lower_combined[ly0:ly1, :], hand_f)

    alpha_full[DESK_Y:, :] = lower_combined[DESK_Y:, :]
    alpha_full[DESK_Y - 2:DESK_Y + 2, :] = np.maximum(
        alpha_full[DESK_Y - 2:DESK_Y + 2, :], lower_combined[DESK_Y - 2:DESK_Y + 2, :]
    )

    # 3. Color decontamination + Outward RGB bleed (zero white halos on dark wallpapers!)
    clean_bgr = bgr.astype(np.float32).copy()
    interior_blur = cv2.GaussianBlur(sub_bgr * (sure_fg[:, :, None]), (25, 25), sigmaX=6.0)
    weight_blur = cv2.GaussianBlur(sure_fg.astype(np.float32), (25, 25), sigmaX=6.0)[:, :, None]
    valid_near = weight_blur[:, :, 0] > 1e-4
    nearest_fg = np.where(weight_blur > 1e-4, interior_blur / np.maximum(weight_blur, 1e-4), sub_bgr)

    bg_bleed = (alpha_upper <= 0.01) & valid_near
    clean_bgr[:upper_h, :][bg_bleed] = nearest_fg[bg_bleed]

    rim_band = (alpha_upper > 0.01) & (sure_fg == 0)
    if np.any(rim_band):
        dehalo = np.minimum(sub_bgr, nearest_fg + 7.0)
        mix = np.clip((alpha_upper - 0.65) / 0.32, 0.0, 1.0)[:, :, None]
        clean_bgr[:upper_h, :][rim_band] = (mix * dehalo + (1.0 - mix) * nearest_fg)[rim_band]

    lower_fg = (alpha_full[DESK_Y:, :] > 0.90).astype(np.float32)
    if np.any(lower_fg > 0):
        l_sub = clean_bgr[DESK_Y:, :]
        l_num = cv2.GaussianBlur(l_sub * lower_fg[:, :, None], (21, 21), sigmaX=5.0)
        l_den = cv2.GaussianBlur(lower_fg, (21, 21), sigmaX=5.0)[:, :, None]
        l_near = np.where(l_den > 1e-4, l_num / np.maximum(l_den, 1e-4), l_sub)
        l_bg = (alpha_full[DESK_Y:, :] <= 0.05) & (l_den[:, :, 0] > 1e-4)
        clean_bgr[DESK_Y:, :][l_bg] = l_near[l_bg]

    return alpha_full, np.clip(clean_bgr, 0, 255).astype(np.uint8)


def downsample_premult_pil(bgr: np.ndarray, alpha: np.ndarray) -> Image.Image:
    rgb = bgr[:, :, ::-1].astype(np.float32)
    aw = cv2.resize(alpha, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
    pmr = cv2.resize(rgb * alpha[:, :, None], (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
    rgb_o = np.where(aw[:, :, None] > 1e-4, pmr / np.maximum(aw[:, :, None], 1e-4), 0.0)
    rgba = np.dstack([np.clip(rgb_o, 0, 255), np.clip(aw, 0, 1) * 255.0]).astype(np.uint8)
    return Image.fromarray(rgba)


def process_clip(
    frames: list[np.ndarray],
    tag: str,
    out_fps: float,
    kb_f: np.ndarray,
    ms_f: np.ndarray,
    dynamic_mouse: bool = False,
    is_slam: bool = False,
) -> list[Image.Image]:
    alphas: list[np.ndarray] = []
    cleans: list[np.ndarray] = []
    for f in frames:
        a, c = matte_frame(f, kb_f, ms_f, dynamic_mouse=dynamic_mouse)
        alphas.append(a)
        cleans.append(c)

    n = len(frames)
    pil_frames: list[Image.Image] = []
    for i in range(n):
        a_cur = alphas[i]
        a_prev = alphas[max(0, i - 1)]
        a_next = alphas[min(n - 1, i + 1)]
        a_smooth = a_cur.copy()
        fringe = (a_cur > 0.02) & (a_cur < 0.98)
        fringe[220 if is_slam else (DESK_Y - 14):, :] = False
        a_smooth[fringe] = 0.18 * a_prev[fringe] + 0.64 * a_cur[fringe] + 0.18 * a_next[fringe]
        pil_frames.append(downsample_premult_pil(cleans[i], a_smooth))

    out_p = os.path.join(OUT_DIR, f"{tag}.webp")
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
    print(f"Built christmas_sweater/{tag}.webp: {n} frames @ {out_fps:.2f} fps ({mb:.2f} MB)")
    return pil_frames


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


def main() -> None:
    raw_idle, _ = load_video_frames(os.path.join(RAW_DIR, "idle.mp4"))
    raw_typing, _ = load_video_frames(os.path.join(RAW_DIR, "typing.mp4"))
    raw_mouse, _ = load_video_frames(os.path.join(RAW_DIR, "mouse.mp4"))
    raw_slam, _ = load_video_frames(os.path.join(RAW_DIR, "slam.mp4"))

    # Align 720x1280 vertical idle onto exact 720x720 typing canvas
    raw_idle_sq = align_vertical_idle(raw_idle, raw_typing[0])

    h, w = raw_typing[0].shape[:2]
    kb_f, ms_f = build_static_masks(h, w)

    # 1. Idle: f0..f84 (gentle blink & breathing, 85 frames)
    idle_sel = raw_idle_sq[0:85]
    # 2. Typing: f0..f96 (97 frames: f0..f16 clean Pose OUT->IN bridge, f16..f96 rapid typing)
    typing_sel = raw_typing[0:97]
    # 3. Mouse: f0..f96 (97 frames: active mouse sliding & clicking)
    mouse_sel = raw_mouse[0:97]
    # 4. Slam: compress slow lead-in (f0..f30 -> 6 frames) + crisp raise (f31..f42) + short peak hold (4 frames)
    #          + fast slam & Pose IN settle (f77..f96) => 42 frames; original impact f84 is at index 29!
    slam_indices = [0, 12, 22, 26, 28, 30] + list(range(31, 43)) + [46, 56, 66, 75] + list(range(77, 97))
    slam_sel = [raw_slam[i] for i in slam_indices]

    IDLE_FPS = 18.0
    TYPING_FPS = 26.0
    MOUSE_FPS = 26.0
    SLAM_FPS = 30.0

    idle_imgs = process_clip(idle_sel, "idle", IDLE_FPS, kb_f, ms_f)
    typ_imgs = process_clip(typing_sel, "typing", TYPING_FPS, kb_f, ms_f)
    mou_imgs = process_clip(mouse_sel, "mouse", MOUSE_FPS, kb_f, ms_f, dynamic_mouse=True)
    slm_imgs = process_clip(slam_sel, "slam", SLAM_FPS, kb_f, ms_f, is_slam=True)

    typ_imgs[0].save(os.path.join(OUT_DIR, "poster.webp"), format="WEBP", quality=92)

    meta = {
        "id": "christmas_sweater",
        "name": "圣诞毛衣装",
        "fps": TYPING_FPS,
        "mouse_fps": MOUSE_FPS,
        "slam_fps": SLAM_FPS,
        "idle_fps": IDLE_FPS,
        "idle_frames": len(idle_imgs),
        "typing_frames": len(typ_imgs),
        "mouse_frames": len(mou_imgs),
        "slam_frames": len(slm_imgs),
        "frame_size": OUT_SIZE,
        "slam_start_idle": 1.0,
        "slam_start_retract": 5.0,
        "slam_impact_frame": 29.0,
        "slam_end_pose": "in",
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("Wrote meta.json:", meta)

    # Verification sheets on dark checkerboard
    row1 = np.hstack([
        render_on_checkerboard(idle_imgs[0], 280),
        render_on_checkerboard(idle_imgs[40], 280),
        render_on_checkerboard(typ_imgs[0], 280),
        render_on_checkerboard(typ_imgs[50], 280),
    ])
    row2 = np.hstack([
        render_on_checkerboard(mou_imgs[40], 280),
        render_on_checkerboard(slm_imgs[16], 280),
        render_on_checkerboard(slm_imgs[27], 280),
        render_on_checkerboard(slm_imgs[29], 280),
    ])
    verify_p = os.path.join(DBG_DIR, "christmas_sweater_verify.png")
    Image.fromarray(np.vstack([row1, row2])).save(verify_p)
    print("Saved verification sheet:", verify_p)

    z_typ = Image.fromarray(render_on_checkerboard(typ_imgs[50], 440))
    z_mou = Image.fromarray(render_on_checkerboard(mou_imgs[40], 440))
    z_slm = Image.fromarray(render_on_checkerboard(slm_imgs[16], 440))
    z_idl = Image.fromarray(render_on_checkerboard(idle_imgs[0], 440))
    zoom_row = np.hstack([
        np.array(z_typ.crop((240, 80, 420, 260)).resize((300, 300), Image.Resampling.NEAREST)),   # pompom & hat tail
        np.array(z_idl.crop((80, 20, 260, 200)).resize((300, 300), Image.Resampling.NEAREST)),    # left hat white fur
        np.array(z_mou.crop((260, 260, 440, 440)).resize((300, 300), Image.Resampling.NEAREST)),  # mouse & right hand
        np.array(z_slm.crop((20, 80, 200, 260)).resize((300, 300), Image.Resampling.NEAREST)),    # raised open hand fingers
    ])
    zoom_p = os.path.join(DBG_DIR, "christmas_sweater_zoom.png")
    Image.fromarray(zoom_row).save(zoom_p)
    print("Saved zoom inspection sheet:", zoom_p)


if __name__ == "__main__":
    main()
