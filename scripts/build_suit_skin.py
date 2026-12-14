"""
Precision frame-by-frame matting & RGBA WebP builder for the Business Suit skin (精英小西装).

Inputs (in raw_videos/suit/):
  - idle.mp4   (720x720 @ 24fps): kept f0..f84 calm blinking/idle @ 18fps
  - typing.mp4 (720x720 @ 24fps): trimmed 4 static lead-in frames so hands land on center keys right at f16
                                  (97 frames @ 26fps, perfectly matching FSM bridge_end=16)
  - mouse.mp4  (720x720 @ 24fps): camera zoom-out stabilized back to typing[0] keyboard geometry,
                                  kept active segment f0..f85 (86 frames @ 26fps)
  - slam.mp4   (720x720 @ 24fps): compressed lead-in & peak hold -> 44 punchy frames @ 30fps
                                  (impact frame at index 29, settles in Pose IN)

Outputs (in assets/skins/suit/):
  - idle.webp, typing.webp, mouse.webp, slam.webp, poster.webp (440x440 RGBA) + meta.json
"""

from __future__ import annotations

import json
import os
import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.environ.get("GOGA_RAW_VIDEO_DIR", os.path.join(ROOT, "raw_videos", "suit"))
OUT_DIR = os.path.join(ROOT, "assets", "skins", "suit")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(DBG_DIR, exist_ok=True)

OUT_SIZE = 440
DESK_Y = 596

# Exact 720x720 static keyboard & mouse geometry measured from skin3_grid_f0.png
KB_POLY = np.array([(58, 605), (546, 605), (554, 697), (44, 697)], dtype=np.int32)
MOUSE_ELLIPSE = (646, 650, 48, 32, 20)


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


def stabilize_to_reference(frames: list[np.ndarray], ref_frame: np.ndarray) -> list[np.ndarray]:
    """Cancel gentle camera zoom-out / drift (seen in mouse.mp4) by locking keyboard geometry onto ref_frame."""
    h, w = ref_frame.shape[:2]
    # Use the crisp front-center keyboard keys band as scale/translation anchor (avoiding hands on sides)
    tpl_y0, tpl_y1, tpl_x0, tpl_x1 = 626, 694, 150, 470
    tpl = cv2.cvtColor(ref_frame[tpl_y0:tpl_y1, tpl_x0:tpl_x1], cv2.COLOR_BGR2GRAY)
    th, tw = tpl.shape[:2]

    # Sample every 5 frames for fast, ultra-smooth scale & shift curve
    sample_ids = list(range(0, len(frames), 5))
    if sample_ids[-1] != len(frames) - 1:
        sample_ids.append(len(frames) - 1)

    scales, dxs, dys = [], [], []
    # Scale factor > 1.0 means frame needs to be zoomed IN to match ref_frame
    scale_grid = np.linspace(0.98, 1.14, 33)
    for idx in sample_ids:
        gray = cv2.cvtColor(frames[idx], cv2.COLOR_BGR2GRAY)
        best = (-1.0, 1.0, 0.0, 0.0)
        for sc in scale_grid:
            # Instead of resizing full frame, resize template by 1/sc to find it in raw frame
            s_tw = max(16, int(round(tw / sc)))
            s_th = max(16, int(round(th / sc)))
            t_rz = cv2.resize(tpl, (s_tw, s_th), interpolation=cv2.INTER_AREA)
            # Restrict search to plausible keyboard region
            roi = gray[540:718, 60:560]
            if roi.shape[0] < s_th or roi.shape[1] < s_tw:
                continue
            res = cv2.matchTemplate(roi, t_rz, cv2.TM_CCOEFF_NORMED)
            _, val, _, loc = cv2.minMaxLoc(res)
            if val > best[0]:
                # Top-left in raw frame is (loc[0] + 60, loc[1] + 540)
                rx = loc[0] + 60
                ry = loc[1] + 540
                # Mapping: ref_x = sc * raw_x + tx  =>  tx = tpl_x0 - sc * rx
                tx = tpl_x0 - sc * rx
                ty = tpl_y0 - sc * ry
                best = (val, float(sc), float(tx), float(ty))
        scales.append(best[1])
        dxs.append(best[2])
        dys.append(best[3])

    # Fit smooth degree-2 polynomial across time to eliminate 1px template jitter
    t_s = np.array(sample_ids, dtype=np.float64)
    t_all = np.arange(len(frames), dtype=np.float64)
    deg = min(2, len(sample_ids) - 1)
    p_sc = np.polyval(np.polyfit(t_s, scales, deg), t_all)
    p_tx = np.polyval(np.polyfit(t_s, dxs, deg), t_all)
    p_ty = np.polyval(np.polyfit(t_s, dys, deg), t_all)
    print(
        f"Stabilized mouse ({len(frames)} frames): "
        f"scale {p_sc[0]:.3f}->{p_sc[-1]:.3f}, tx {p_tx[0]:+.1f}->{p_tx[-1]:+.1f}, ty {p_ty[0]:+.1f}->{p_ty[-1]:+.1f}"
    )

    out: list[np.ndarray] = []
    for i, f in enumerate(frames):
        M = np.array([[p_sc[i], 0.0, p_tx[i]], [0.0, p_sc[i], p_ty[i]]], dtype=np.float32)
        bg_col = tuple(int(v) for v in np.median(f[20:70, 30:80], axis=(0, 1)))
        warped = cv2.warpAffine(
            f, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=bg_col
        )
        # Ensure warped left border strip cleanly blends as studio background (no seam line)
        pad_l = max(0, int(np.ceil(p_tx[i])) + 2)
        if pad_l > 0:
            warped[:DESK_Y, :min(pad_l, 50)] = bg_col
        out.append(warped)
    return out


def guided_filter_suit(guide_bgr: np.ndarray, p: np.ndarray, radius: int = 2, eps: float = 4e-4) -> np.ndarray:
    """Crisp luminance-weighted guided filter ideal for dark hair & navy suit against bright backdrop."""
    b, g, r = cv2.split(guide_bgr.astype(np.float32) / 255.0)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = np.clip((r + g - 2.0 * b) * 0.5 + 0.5, 0.0, 1.0)
    I = np.clip(0.75 * luma + 0.25 * warm, 0.0, 1.0)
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
    # Sample inward (x=28..64 and x=w-64..w-28) to avoid the subtle ~18px dark vignette strip on typing.mp4 edges!
    top_lab = np.median(sub_lab[12:48, np.r_[28:140, w - 140:w - 28], :], axis=(0, 1))

    left_b = np.median(sub_bgr[:, 28:60, :], axis=1)
    right_b = np.median(sub_bgr[:, w - 60:w - 28, :], axis=1)
    left_l = np.median(sub_lab[:, 28:60, :], axis=1)
    right_l = np.median(sub_lab[:, w - 60:w - 28, :], axis=1)

    left_bad = np.linalg.norm(left_l - top_lab[None, :], axis=1) > 16.0
    right_bad = np.linalg.norm(right_l - top_lab[None, :], axis=1) > 16.0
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
    gain_match: float = 1.0,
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
    dist_lab = np.sqrt((dL * 0.90) ** 2 + (da * 1.35) ** 2 + (db * 1.35) ** 2)

    # Neutral bright studio wall (L~220..248, S~1..6); dark hair & navy suit contrast sharply!
    # Also include the subtle darker grey border strips on outer 22px of typing.mp4.
    bg_cand = (
        ((dist_lab < 16.0) & (sat_sub < 14.0) & (grad_sub < 22.0))
        | ((dist_lab < 14.0) & (dL > -16.0) & (sat_sub < 10.0) & (grad_sub < 44.0))
    ).astype(np.uint8)
    outer_strip = np.zeros((upper_h, w), dtype=bool)
    outer_strip[:, :22] = True
    outer_strip[:, w - 22:] = True
    bg_cand[outer_strip & (sub_lab[:, :, 0] > 175.0) & (sat_sub < 16.0)] = 1

    n_cc, cc_lbl, cc_st, _ = cv2.connectedComponentsWithStats(bg_cand, connectivity=4)
    # Seed top, left/right inward columns, AND every pure-background pocket touching the desk line (clears armpit triangles!)
    desk_seed = set(cc_lbl[upper_h - 1, :].tolist()) | set(cc_lbl[upper_h - 4, :].tolist())
    edge_lbls = (
        set(cc_lbl[0, :].tolist())
        | set(cc_lbl[14, :].tolist())
        | set(cc_lbl[:, 0].tolist())
        | set(cc_lbl[:, 28].tolist())
        | set(cc_lbl[:, w - 1].tolist())
        | set(cc_lbl[:, w - 28].tolist())
        | desk_seed
    )
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    # Cut out large enclosed background gaps (e.g. armpits / between raised arms and head),
    # while protecting the white dress shirt collar AND white shirt cuffs (area < 320px)!
    for lbl in range(1, n_cc):
        if lbl in edge_lbls:
            continue
        area = int(cc_st[lbl, cv2.CC_STAT_AREA])
        if area < 320:
            continue
        bx = int(cc_st[lbl, cv2.CC_STAT_LEFT])
        by = int(cc_st[lbl, cv2.CC_STAT_TOP])
        bw = int(cc_st[lbl, cv2.CC_STAT_WIDTH])
        bh = int(cc_st[lbl, cv2.CC_STAT_HEIGHT])
        cx, cy = bx + bw * 0.5, by + bh * 0.5
        in_shirt_or_face = (260 <= cx <= 460) and (120 <= cy <= 560)
        if not in_shirt_or_face:
            m_lbl = cc_lbl == lbl
            if float(sat_sub[m_lbl].mean()) < 10.0 and float(dist_lab[m_lbl].mean()) < 12.5:
                upper_bg_bin[m_lbl] = 1

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)

    # Fill interior holes (bright white shirt collar / white shirt cuffs)
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        area = int(hst[i, cv2.CC_STAT_AREA])
        cx = float(hst[i, cv2.CC_STAT_LEFT] + hst[i, cv2.CC_STAT_WIDTH] * 0.5)
        cy = float(hst[i, cv2.CC_STAT_TOP] + hst[i, cv2.CC_STAT_HEIGHT] * 0.5)
        if area < 320 or ((260 <= cx <= 460) and (330 <= cy <= 500) and area < 2500):
            fg_filled[hlbl == i] = 1

    # Shave 1.5px off silhouette to cleanly eliminate studio rim-light around dark hair & navy jacket
    fg_tight = cv2.erode(fg_filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    sure_fg = cv2.erode(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=1)
    sure_bg = 1 - cv2.dilate(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)

    soft_raw = np.clip((dist_lab / 20.0 - 0.45) / 0.55, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = guided_filter_suit(bgr[:upper_h, :], alpha_init, radius=2, eps=4e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.32) / 0.60, 0.0, 1.0)

    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:upper_h, :] = alpha_upper

    # 2. Below DESK_Y: rounded keyboard + static/dynamic mouse + warm hands & dark navy cuffs
    # (Cleanly drops the entire grey tabletop AND the bottom-right AI watermark!)
    if dynamic_mouse:
        mx0, my0, mx1, my1 = 590, 610, w - 4, 700
        m_cue = ((gray[my0:my1, mx0:mx1] < 185) & (grad[my0:my1, mx0:mx1] > 14.0)).astype(np.uint8)
        ys_m, xs_m = np.where(m_cue > 0)
        if len(xs_m) > 30:
            mcx = int(np.clip(np.median(xs_m) + mx0 + 4, 642, 672))
            mcy = int(np.clip(np.percentile(ys_m, 70) + my0 - 16, 644, 662))
        else:
            mcx, mcy = MOUSE_ELLIPSE[0], MOUSE_ELLIPSE[1]
        ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        cv2.ellipse(ms_hi, (mcx * 2, mcy * 2), (47 * 2, 31 * 2), 20, 0, 360, 255, thickness=-1)
        cur_ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    else:
        cur_ms_f = ms_f

    lower_combined = np.maximum(kb_f, cur_ms_f)

    ly0, ly1 = DESK_Y - 4, 704
    cr_l = ycrcb[ly0:ly1, :, 1]
    cb_l = ycrcb[ly0:ly1, :, 2]
    sat_l = hsv[ly0:ly1, :, 1]
    L_l = lab[ly0:ly1, :, 0]
    hand_cuff = (
        ((cr_l >= 138.0) & (cb_l <= 124.0) & (sat_l >= 40.0))
        | (L_l < 85.0)
    ).astype(np.uint8) * 255
    if not dynamic_mouse:
        hand_cuff[:, 615:] = 0
    hand_cuff = cv2.morphologyEx(hand_cuff, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    hand_cuff = cv2.morphologyEx(hand_cuff, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    h_cnts, _ = cv2.findContours(hand_cuff, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_clean = np.zeros_like(hand_cuff)
    for c in h_cnts:
        if cv2.contourArea(c) > 85:
            cv2.drawContours(h_clean, [c], -1, 255, thickness=-1)
    hand_f = cv2.GaussianBlur(h_clean.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)
    lower_combined[ly0:ly1, :] = np.maximum(lower_combined[ly0:ly1, :], hand_f)

    alpha_full[DESK_Y:, :] = lower_combined[DESK_Y:, :]
    alpha_full[DESK_Y - 2:DESK_Y + 2, :] = np.maximum(
        alpha_full[DESK_Y - 2:DESK_Y + 2, :], lower_combined[DESK_Y - 2:DESK_Y + 2, :]
    )

    # 3. Color decontamination + Outward RGB bleed (zero white studio rim around dark hair & navy suit!)
    clean_bgr = bgr.astype(np.float32).copy()
    if abs(gain_match - 1.0) > 1e-4:
        clean_bgr = np.clip(clean_bgr * gain_match, 0.0, 255.0)
        sub_bgr_g = clean_bgr[:upper_h, :]
    else:
        sub_bgr_g = sub_bgr

    interior_blur = cv2.GaussianBlur(sub_bgr_g * (sure_fg[:, :, None]), (25, 25), sigmaX=6.0)
    weight_blur = cv2.GaussianBlur(sure_fg.astype(np.float32), (25, 25), sigmaX=6.0)[:, :, None]
    valid_near = weight_blur[:, :, 0] > 1e-4
    nearest_fg = np.where(weight_blur > 1e-4, interior_blur / np.maximum(weight_blur, 1e-4), sub_bgr_g)

    bg_bleed = (alpha_upper <= 0.01) & valid_near
    clean_bgr[:upper_h, :][bg_bleed] = nearest_fg[bg_bleed]

    rim_band = (alpha_upper > 0.01) & (sure_fg == 0)
    if np.any(rim_band):
        dehalo = np.minimum(sub_bgr_g, nearest_fg + 6.0)
        mix = np.clip((alpha_upper - 0.68) / 0.29, 0.0, 1.0)[:, :, None]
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
    gain_match: float = 1.0,
) -> list[Image.Image]:
    alphas: list[np.ndarray] = []
    cleans: list[np.ndarray] = []
    for f in frames:
        a, c = matte_frame(f, kb_f, ms_f, dynamic_mouse=dynamic_mouse, gain_match=gain_match)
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
    print(f"Built suit/{tag}.webp: {n} frames @ {out_fps:.2f} fps ({mb:.2f} MB)")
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

    h, w = raw_typing[0].shape[:2]
    kb_f, ms_f = build_static_masks(h, w)

    # 1. Idle: f0..f84 (85 frames @ 18fps, calm blinking)
    idle_sel = raw_idle[0:85]
    # 2. Typing: compress static opening f0..f9 into 3 frames so hands land on center keys at index 15..16 (97 frames @ 26fps)
    typing_indices = [0, 4, 8] + list(range(10, 104))
    typing_sel = [raw_typing[i] for i in typing_indices]
    # 3. Mouse: take active front segment f0..f85 and stabilize zoom-out back onto typing[0] keyboard geometry
    mouse_sel = stabilize_to_reference(raw_mouse[0:86], raw_typing[0])
    # 4. Slam: fast wind-up (5) + crisp raise (14) + short hold (4) + punchy slam & Pose IN settle (21) => 44 frames @ 30fps
    #          Original impact f70 is at index 5 + 14 + 4 + (70 - 64) = 29!
    slam_indices = [0, 10, 16, 20, 22] + list(range(23, 37)) + [40, 48, 56, 62] + list(range(64, 85))
    slam_sel = [raw_slam[i] for i in slam_indices]

    IDLE_FPS = 18.0
    TYPING_FPS = 26.0
    MOUSE_FPS = 26.0
    SLAM_FPS = 30.0

    # Gentle exposure match across clips so state switches have uniform face/suit brightness
    idle_imgs = process_clip(idle_sel, "idle", IDLE_FPS, kb_f, ms_f, gain_match=1.00)
    typ_imgs = process_clip(typing_sel, "typing", TYPING_FPS, kb_f, ms_f, gain_match=1.03)
    mou_imgs = process_clip(mouse_sel, "mouse", MOUSE_FPS, kb_f, ms_f, dynamic_mouse=True, gain_match=0.97)
    slm_imgs = process_clip(slam_sel, "slam", SLAM_FPS, kb_f, ms_f, is_slam=True, gain_match=1.01)

    idle_imgs[0].save(os.path.join(OUT_DIR, "poster.webp"), format="WEBP", quality=92)

    meta = {
        "id": "suit",
        "name": "精英小西装",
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
        "slam_start_retract": 4.0,
        "slam_impact_frame": 29.0,
        "slam_end_pose": "in",
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("Wrote meta.json:", meta)

    row1 = np.hstack([
        render_on_checkerboard(idle_imgs[0], 280),
        render_on_checkerboard(idle_imgs[40], 280),
        render_on_checkerboard(typ_imgs[0], 280),
        render_on_checkerboard(typ_imgs[50], 280),
    ])
    row2 = np.hstack([
        render_on_checkerboard(mou_imgs[40], 280),
        render_on_checkerboard(mou_imgs[80], 280),
        render_on_checkerboard(slm_imgs[18], 280),
        render_on_checkerboard(slm_imgs[29], 280),
    ])
    verify_p = os.path.join(DBG_DIR, "suit_verify.png")
    Image.fromarray(np.vstack([row1, row2])).save(verify_p)
    print("Saved verification sheet:", verify_p)

    z_typ = Image.fromarray(render_on_checkerboard(typ_imgs[50], 440))
    z_mou = Image.fromarray(render_on_checkerboard(mou_imgs[60], 440))
    z_slm = Image.fromarray(render_on_checkerboard(slm_imgs[18], 440))
    z_idl = Image.fromarray(render_on_checkerboard(idle_imgs[0], 440))
    zoom_row = np.hstack([
        np.array(z_idl.crop((110, 20, 290, 200)).resize((300, 300), Image.Resampling.NEAREST)),   # dark hair edge
        np.array(z_typ.crop((140, 200, 320, 380)).resize((300, 300), Image.Resampling.NEAREST)),  # white collar & tie
        np.array(z_mou.crop((260, 260, 440, 440)).resize((300, 300), Image.Resampling.NEAREST)),  # stabilized mouse & hand
        np.array(z_slm.crop((20, 100, 200, 280)).resize((300, 300), Image.Resampling.NEAREST)),   # raised open palm
    ])
    zoom_p = os.path.join(DBG_DIR, "suit_zoom.png")
    Image.fromarray(zoom_row).save(zoom_p)
    print("Saved zoom inspection sheet:", zoom_p)


if __name__ == "__main__":
    main()
