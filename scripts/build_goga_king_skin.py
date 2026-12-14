"""
Precision frame-by-frame matting & RGBA WebP builder for the Goga King T-shirt skin (咕嘎大王T恤).

Inputs (in raw_videos/goga_king/):
  - idle.mp4   (720x720 @ 24fps): kept f0..f84 calm blinking/idle @ 18fps
  - typing.mp4 (720x720 @ 24fps): kept f0..f96 (hands land right at f16, 97 frames @ 26fps)
  - mouse.mp4  (720x720 @ 24fps): kept f0..f96 active mouse movement @ 26fps
  - slam.mp4   (720x720 @ 24fps): f0..f20 crisp fist-raise + 4 hold frames + f58..f78 punchy slam & Pose IN settle
                                  => 46 frames @ 32fps (impact frame at index 31)

Outputs (in assets/skins/goga_king/):
  - idle.webp, typing.webp, mouse.webp, slam.webp, poster.webp (440x440 RGBA) + meta.json
"""

from __future__ import annotations

import json
import os
import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.environ.get("GOGA_RAW_VIDEO_DIR", os.path.join(ROOT, "raw_videos", "goga_king"))
OUT_DIR = os.path.join(ROOT, "assets", "skins", "goga_king")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(DBG_DIR, exist_ok=True)

OUT_SIZE = 440
DESK_Y = 593

# Exact 720x720 static keyboard & mouse geometry measured from skin4_grid_f0.png
KB_POLY = np.array([(58, 605), (546, 605), (554, 697), (44, 697)], dtype=np.int32)
MOUSE_ELLIPSE = (646, 649, 47, 31, 20)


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


def guided_filter_goga(guide_bgr: np.ndarray, p: np.ndarray, radius: int = 2, eps: float = 4e-4) -> np.ndarray:
    """Edge-preserving guided filter combining luma (dark hair) + warm cream chrominance (cream T-shirt)."""
    b, g, r = cv2.split(guide_bgr.astype(np.float32) / 255.0)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = np.clip((r + g - 2.0 * b) * 0.5 + 0.5, 0.0, 1.0)
    I = np.clip(0.55 * luma + 0.45 * warm, 0.0, 1.0)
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
    # Sample inward (x=28..60 and x=w-60..w-28) so outer-edge compression strips never skew the wall field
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
    dist_lab = np.sqrt((dL * 0.90) ** 2 + (da * 1.35) ** 2 + (db * 1.45) ** 2)

    # Cool neutral studio wall (b~127, S~2) vs warm cream T-shirt (b~134..136, S~25..34) & warm baby skin!
    bg_cand = ((dist_lab < 14.5) & (db < 3.6) & (sat_sub < 12.5) & (grad_sub < 22.0)).astype(np.uint8)
    outer_strip = np.zeros((upper_h, w), dtype=bool)
    outer_strip[:, :22] = True
    outer_strip[:, w - 22:] = True
    bg_cand[outer_strip & (sub_lab[:, :, 0] > 180.0) & (sat_sub < 14.0)] = 1

    n_cc, cc_lbl, cc_st, _ = cv2.connectedComponentsWithStats(bg_cand, connectivity=4)
    # Seed every pure-background pixel touching the desk line (cleanly opens armpit triangles in mouse.mp4!)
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

    # Clear enclosed neutral background gaps outside the torso (e.g. armpits / raised arms)
    for lbl in range(1, n_cc):
        if lbl in edge_lbls:
            continue
        area = int(cc_st[lbl, cv2.CC_STAT_AREA])
        if area < 200:
            continue
        bx = int(cc_st[lbl, cv2.CC_STAT_LEFT])
        by = int(cc_st[lbl, cv2.CC_STAT_TOP])
        bw = int(cc_st[lbl, cv2.CC_STAT_WIDTH])
        bh = int(cc_st[lbl, cv2.CC_STAT_HEIGHT])
        cx, cy = bx + bw * 0.5, by + bh * 0.5
        in_core_torso = (200 <= cx <= 520) and (100 <= cy <= 590)
        if not in_core_torso:
            m_lbl = cc_lbl == lbl
            if float(sat_sub[m_lbl].mean()) < 10.0 and float(db[m_lbl].mean()) < 2.8:
                upper_bg_bin[m_lbl] = 1

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)

    # Fill interior holes (lanyard buckle / bright T-shirt specular highlights)
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        if hst[i, cv2.CC_STAT_AREA] < 2400:
            fg_filled[hlbl == i] = 1

    # Tight silhouette trim to shave off bright studio rim on dark hair while preserving cream sleeves
    fg_tight = cv2.erode(fg_filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    sure_fg = cv2.erode(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=1)
    sure_bg = 1 - cv2.dilate(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)

    soft_raw = np.clip((np.maximum(dist_lab / 18.0, db / 6.5) - 0.44) / 0.56, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = guided_filter_goga(bgr[:upper_h, :], alpha_init, radius=2, eps=4e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.30) / 0.62, 0.0, 1.0)

    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:upper_h, :] = alpha_upper

    # 2. Below DESK_Y: rounded keyboard + static/dynamic mouse + warm hands/arms (drops tabletop & AI watermark)
    if dynamic_mouse:
        mx0, my0, mx1, my1 = 592, 610, w - 4, 700
        m_cue = ((gray[my0:my1, mx0:mx1] < 190) & (grad[my0:my1, mx0:mx1] > 14.0)).astype(np.uint8)
        ys_m, xs_m = np.where(m_cue > 0)
        if len(xs_m) > 30:
            mcx = int(np.clip(np.median(xs_m) + mx0 + 6, 642, 672))
            mcy = int(np.clip(np.percentile(ys_m, 70) + my0 - 18, 642, 660))
        else:
            mcx, mcy = MOUSE_ELLIPSE[0], MOUSE_ELLIPSE[1]
        ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        cv2.ellipse(ms_hi, (mcx * 2, mcy * 2), (46 * 2, 30 * 2), 20, 0, 360, 255, thickness=-1)
        cur_ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    else:
        cur_ms_f = ms_f

    lower_combined = np.maximum(kb_f, cur_ms_f)

    ly0, ly1 = DESK_Y - 4, 704
    cr_l = ycrcb[ly0:ly1, :, 1]
    cb_l = ycrcb[ly0:ly1, :, 2]
    sat_l = hsv[ly0:ly1, :, 1]
    # Warm baby hands & wrists crossing DESK_Y (strictly ignores cool grey tabletop & watermark!)
    hand = ((cr_l >= 137.0) & (cb_l <= 125.0) & (sat_l >= 38.0)).astype(np.uint8) * 255
    if not dynamic_mouse:
        hand[:, 615:] = 0
    hand = cv2.morphologyEx(hand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    hand = cv2.morphologyEx(hand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    h_cnts, _ = cv2.findContours(hand, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_clean = np.zeros_like(hand)
    for c in h_cnts:
        if cv2.contourArea(c) > 85:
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
    print(f"Built goga_king/{tag}.webp: {n} frames @ {out_fps:.2f} fps ({mb:.2f} MB)")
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

    # 1. Idle: f0..f84 (85 frames @ 18fps)
    idle_sel = raw_idle[0:85]
    # 2. Typing: f0..f96 (97 frames @ 26fps; hands cleanly reach center keys right at f16!)
    typing_sel = raw_typing[0:97]
    # 3. Mouse: f0..f96 (97 frames @ 26fps)
    mouse_sel = raw_mouse[0:97]
    # 4. Slam: f0..f20 crisp raise + 4 short hold frames + f58..f78 punchy slam & Pose IN settle => 46 frames @ 32fps
    #          Original impact f64 is at index 21 + 4 + (64 - 58) = 31!
    slam_indices = list(range(0, 21)) + [26, 36, 46, 56] + list(range(58, 79))
    slam_sel = [raw_slam[i] for i in slam_indices]

    IDLE_FPS = 18.0
    TYPING_FPS = 26.0
    MOUSE_FPS = 26.0
    SLAM_FPS = 32.0

    idle_imgs = process_clip(idle_sel, "idle", IDLE_FPS, kb_f, ms_f)
    typ_imgs = process_clip(typing_sel, "typing", TYPING_FPS, kb_f, ms_f)
    mou_imgs = process_clip(mouse_sel, "mouse", MOUSE_FPS, kb_f, ms_f, dynamic_mouse=True)
    slm_imgs = process_clip(slam_sel, "slam", SLAM_FPS, kb_f, ms_f, is_slam=True)

    typ_imgs[0].save(os.path.join(OUT_DIR, "poster.webp"), format="WEBP", quality=92)

    meta = {
        "id": "goga_king",
        "name": "咕嘎大王T恤",
        "fps": TYPING_FPS,
        "mouse_fps": MOUSE_FPS,
        "slam_fps": SLAM_FPS,
        "idle_fps": IDLE_FPS,
        "idle_frames": len(idle_imgs),
        "typing_frames": len(typ_imgs),
        "mouse_frames": len(mou_imgs),
        "slam_frames": len(slm_imgs),
        "frame_size": OUT_SIZE,
        "slam_start_idle": 2.0,
        "slam_start_retract": 8.0,
        "slam_impact_frame": 31.0,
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
        render_on_checkerboard(slm_imgs[19], 280),
        render_on_checkerboard(slm_imgs[29], 280),
        render_on_checkerboard(slm_imgs[31], 280),
    ])
    verify_p = os.path.join(DBG_DIR, "goga_king_verify.png")
    Image.fromarray(np.vstack([row1, row2])).save(verify_p)
    print("Saved verification sheet:", verify_p)

    z_idl = Image.fromarray(render_on_checkerboard(idle_imgs[0], 440))
    z_typ = Image.fromarray(render_on_checkerboard(typ_imgs[50], 440))
    z_mou = Image.fromarray(render_on_checkerboard(mou_imgs[40], 440))
    z_slm = Image.fromarray(render_on_checkerboard(slm_imgs[19], 440))
    zoom_row = np.hstack([
        np.array(z_idl.crop((110, 20, 290, 200)).resize((300, 300), Image.Resampling.NEAREST)),   # dark hair edge
        np.array(z_typ.crop((220, 220, 400, 400)).resize((300, 300), Image.Resampling.NEAREST)),  # cream T-shirt sleeve edge
        np.array(z_mou.crop((260, 260, 440, 440)).resize((300, 300), Image.Resampling.NEAREST)),  # mouse & hand
        np.array(z_slm.crop((20, 120, 200, 300)).resize((300, 300), Image.Resampling.NEAREST)),   # raised fist & arm
    ])
    zoom_p = os.path.join(DBG_DIR, "goga_king_zoom.png")
    Image.fromarray(zoom_row).save(zoom_p)
    print("Saved zoom inspection sheet:", zoom_p)


if __name__ == "__main__":
    main()
