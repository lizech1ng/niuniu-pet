"""
Precision frame-by-frame matting & RGBA WebP clipper for the new Bear Pajamas skin (小熊家居服).
Handles:
  - Cream bear-print pajamas against neutral studio backdrop (warm chrominance + Lab + Guided Filter)
  - Typing video (97 frames), Mouse video (97 frames, dynamic right hand/mouse),
    Slam video (51 frames — dynamically removes static keyboard mask while keyboard is lifted in f23..f40!),
    and gentle Idle loop synthesized from calm resting frames (slam f0..f4).
"""

import json
import os
import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "skins", "bear")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(DBG_DIR, exist_ok=True)

RAW_DIR = os.environ.get("GOGA_RAW_VIDEO_DIR", os.path.join(ROOT, "raw_videos", "bear"))
VID_TYPING = os.path.join(RAW_DIR, "typing.mp4")
VID_MOUSE = os.path.join(RAW_DIR, "mouse.mp4")
VID_SLAM = os.path.join(RAW_DIR, "slam.mp4")

DESK_Y = 568
OUT_SIZE = 440

# Snug 680x680 crop in 720x720 covering head, both sleeves, keyboard, and mouse cleanly
CROP_X0, CROP_Y0, CROP_SIZE = 38, 26, 680  # x=[38..718], y=[26..706]

# Static keyboard & mouse geometry in 720x720 coords (measured from bear_grid.jpg)
KB_POLY = np.array([(82, 586), (554, 586), (578, 682), (56, 682)], dtype=np.int32)
MOUSE_ELLIPSE = (660, 637, 56, 36, 18)


def guided_filter_bear(guide_bgr: np.ndarray, p: np.ndarray, radius: int = 3, eps: float = 6e-4) -> np.ndarray:
    b, g, r = cv2.split(guide_bgr.astype(np.float32) / 255.0)
    # Combine luminance + warm yellow/cream chrominance (R+G - 2B) so cream sleeves & dark hair stay sharp!
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = np.clip((r + g - 2.0 * b) * 0.5 + 0.5, 0.0, 1.0)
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
    kb = cv2.morphologyEx(kb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (29, 29)))
    kb_f = cv2.resize(kb.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)

    ms = np.zeros((h * 2, w * 2), dtype=np.uint8)
    mcx, mcy, mrx, mry, mang = MOUSE_ELLIPSE
    cv2.ellipse(ms, (mcx * 2, mcy * 2), (mrx * 2, mry * 2), mang, 0, 360, 255, thickness=-1)
    ms_f = cv2.resize(ms.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    return kb_f, ms_f


def matte_bear_frame(
    bgr: np.ndarray,
    kb_f: np.ndarray,
    ms_f: np.ndarray,
    kb_on_desk: bool = True,
    dynamic_mouse: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    grad = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    # 1. Above DESK_Y: baby + lifted keyboard (when lifted in f23..f40, everything below DESK_Y except mouse is empty desk!)
    upper_h = DESK_Y
    sub_bgr = bgr[:upper_h, :].astype(np.float32)
    sub_lab = lab[:upper_h, :]
    left_b = np.median(sub_bgr[:, 4:30, :], axis=1)
    right_b = np.median(sub_bgr[:, w - 30:w - 4, :], axis=1)
    t_x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    bg_bgr_field = left_b[:, None, :] * (1.0 - t_x) + right_b[:, None, :] * t_x

    left_l = np.median(sub_lab[:, 4:30, :], axis=1)
    right_l = np.median(sub_lab[:, w - 30:w - 4, :], axis=1)
    bg_lab_field = left_l[:, None, :] * (1.0 - t_x) + right_l[:, None, :] * t_x

    dist_lab = np.linalg.norm(sub_lab - bg_lab_field, axis=2)
    # Cream pajamas are warmer (+b) than neutral white wall!
    b_diff = sub_lab[:, :, 2] - bg_lab_field[:, :, 2]
    sat_sub = hsv[:upper_h, :, 1]
    grad_sub = grad[:upper_h, :]

    bg_cand = ((dist_lab < 13.0) & (b_diff < 5.5) & (sat_sub < 17.0) & (grad_sub < 22.0)).astype(np.uint8)

    n_cc, cc_lbl = cv2.connectedComponents(bg_cand, connectivity=4)
    armpit_lbls = set(cc_lbl[upper_h - 1, :150].tolist()) | set(cc_lbl[upper_h - 1, 560:].tolist())
    edge_lbls = set(cc_lbl[0, :].tolist()) | set(cc_lbl[:, 0].tolist()) | set(cc_lbl[:, w - 1].tolist()) | armpit_lbls
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)
    # Fill interior holes (cream shirt highlights / lifted keyboard white keycaps)
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        if hst[i, cv2.CC_STAT_AREA] < 1600:
            fg_filled[hlbl == i] = 1

    # Pull the silhouette inward by 2px at 720p (~1.2px at 440p) to cleanly shave off the bright studio rim-light on dark hair!
    fg_tight = cv2.erode(fg_filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=1)
    k9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    sure_fg = cv2.erode(fg_tight, k9, iterations=1)
    sure_bg = 1 - cv2.dilate(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)

    soft_raw = np.clip((np.maximum(dist_lab / 18.0, b_diff / 9.5) - 0.48) / 0.52, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = guided_filter_bear(bgr[:upper_h, :], alpha_init, radius=2, eps=4e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.34) / 0.58, 0.0, 1.0)

    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:upper_h, :] = alpha_upper

    # 2. Below DESK_Y: mouse + (keyboard if on desk) + warm skin hands crossing DESK_Y
    if dynamic_mouse:
        mx0, my0, mx1, my1 = 595, 608, w - 2, 686
        m_cue = ((gray[my0:my1, mx0:mx1] < 182) & (grad[my0:my1, mx0:mx1] > 14.0)).astype(np.uint8)
        ys_m, xs_m = np.where(m_cue > 0)
        if len(xs_m) > 25:
            mcx = int(np.clip(np.median(xs_m) + mx0 - 2, 646, 676))
            mcy = int(np.clip(np.percentile(ys_m, 78) + my0 - 30, 624, 648))
        else:
            mcx, mcy = 660, 637
        ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        cv2.ellipse(ms_hi, (mcx * 2, mcy * 2), (55 * 2, 36 * 2), 18, 0, 360, 255, thickness=-1)
        cur_ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    else:
        cur_ms_f = ms_f

    lower_combined = np.maximum(kb_f, cur_ms_f) if kb_on_desk else cur_ms_f.copy()

    if kb_on_desk:
        ly0, ly1 = DESK_Y - 4, 650
        cr_l = ycrcb[ly0:ly1, :, 1]
        cb_l = ycrcb[ly0:ly1, :, 2]
        sat_l = hsv[ly0:ly1, :, 1]
        # Warm baby skin hands crossing DESK_Y (strictly ignores beige/white desk!)
        hand = ((cr_l >= 138.0) & (cb_l <= 125.0) & (sat_l >= 38.0)).astype(np.uint8) * 255
        hand[:, :42] = 0
        hand = cv2.morphologyEx(hand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        hand = cv2.morphologyEx(hand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        h_cnts, _ = cv2.findContours(hand, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h_clean = np.zeros_like(hand)
        for c in h_cnts:
            if cv2.contourArea(c) > 130:
                cv2.drawContours(h_clean, [c], -1, 255, thickness=-1)
        hand_f = cv2.GaussianBlur(h_clean.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)
        lower_combined[ly0:ly1, :] = np.maximum(lower_combined[ly0:ly1, :], hand_f)
        alpha_full[DESK_Y:, :] = lower_combined[DESK_Y:, :]
        alpha_full[DESK_Y - 2:DESK_Y + 2, :] = np.maximum(alpha_full[DESK_Y - 2:DESK_Y + 2, :], lower_combined[DESK_Y - 2:DESK_Y + 2, :])
    else:
        # Keyboard is lifted: combine upper baby+lifted_keyboard with stationary mouse!
        alpha_full = np.maximum(alpha_full, cur_ms_f)

    # 3. Color Decontamination + Outward RGB Bleed (prevents BOTH white studio rim AND WebP YUV DCT halo!)
    clean_bgr = bgr.astype(np.float32).copy()
    # Compute nearest pure-interior foreground color everywhere outside sure_fg (including transparent bg!)
    interior_blur = cv2.GaussianBlur(sub_bgr * (sure_fg[:, :, None]), (25, 25), sigmaX=6.0)
    weight_blur = cv2.GaussianBlur(sure_fg.astype(np.float32), (25, 25), sigmaX=6.0)[:, :, None]
    valid_near = weight_blur[:, :, 0] > 1e-4
    nearest_fg = np.where(weight_blur > 1e-4, interior_blur / np.maximum(weight_blur, 1e-4), sub_bgr)

    # (a) Transparent exterior within bleed zone: fill with nearest interior color so WebP DCT & Lanczos
    #     never bleed white background (242,242,242) across the dark hair boundary!
    bg_bleed = (alpha_upper <= 0.01) & valid_near
    clean_bgr[:upper_h, :][bg_bleed] = nearest_fg[bg_bleed]

    # (b) Outer 3px foreground rim (between sure_fg and alpha=0): strip any bright white studio rim!
    rim_band = (alpha_upper > 0.01) & (sure_fg == 0)
    if np.any(rim_band):
        # Semi-transparent edge pixels take pure nearest_fg; opaque rim pixels clamp away bright white spill
        dehalo = np.minimum(sub_bgr, nearest_fg + 6.0)
        mix = np.clip((alpha_upper - 0.70) / 0.28, 0.0, 1.0)[:, :, None]
        clean_bgr[:upper_h, :][rim_band] = (mix * dehalo + (1.0 - mix) * nearest_fg)[rim_band]

    # (c) Also bleed RGB into transparent pixels below DESK_Y around keyboard/mouse to avoid white WebP ringing
    lower_fg = (alpha_full[DESK_Y:, :] > 0.90).astype(np.float32)
    if np.any(lower_fg > 0):
        l_sub = clean_bgr[DESK_Y:, :]
        l_num = cv2.GaussianBlur(l_sub * lower_fg[:, :, None], (21, 21), sigmaX=5.0)
        l_den = cv2.GaussianBlur(lower_fg, (21, 21), sigmaX=5.0)[:, :, None]
        l_near = np.where(l_den > 1e-4, l_num / np.maximum(l_den, 1e-4), l_sub)
        l_bg = (alpha_full[DESK_Y:, :] <= 0.05) & (l_den[:, :, 0] > 1e-4)
        clean_bgr[DESK_Y:, :][l_bg] = l_near[l_bg]

    return alpha_full, np.clip(clean_bgr, 0, 255).astype(np.uint8)


def matte_and_save_webp(vpath: str, tag: str, kb_f: np.ndarray, ms_f: np.ndarray, is_slam: bool = False, is_mouse: bool = False):
    cap = cv2.VideoCapture(vpath)
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or (30.0 if is_slam else 22.38)
    raw = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        raw.append(f)
    cap.release()

    alphas, cleans = [], []
    for i, f in enumerate(raw):
        # In Bear slam video, keyboard is lifted off the desk during frames 23..40!
        kb_on_desk = not (is_slam and 23 <= i <= 40)
        a, c = matte_bear_frame(f, kb_f, ms_f, kb_on_desk=kb_on_desk, dynamic_mouse=is_mouse)
        alphas.append(a)
        cleans.append(c)

    n = len(raw)
    pil_frames = []
    for i in range(n):
        a_cur = alphas[i]
        a_prev = alphas[max(0, i - 1)]
        a_next = alphas[min(n - 1, i + 1)]
        a_smooth = a_cur.copy()
        fringe_band = (a_cur > 0.02) & (a_cur < 0.98)
        fringe_band[330 if is_slam else (DESK_Y - 12):, :] = False
        a_smooth[fringe_band] = 0.18 * a_prev[fringe_band] + 0.64 * a_cur[fringe_band] + 0.18 * a_next[fringe_band]

        bgr_c = cleans[i][CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        a_c = a_smooth[CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        # Downsample RGB and Alpha separately with INTER_AREA (zero Lanczos negative-lobe white halos!)
        rgb_out = cv2.resize(bgr_c[:, :, ::-1], (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
        a_out = cv2.resize(a_c, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
        rgba_out = np.dstack([rgb_out, np.clip(a_out * 255.0, 0, 255).astype(np.uint8)])
        pil_frames.append(Image.fromarray(rgba_out))

    out_p = os.path.join(OUT_DIR, f"{tag}.webp")
    pil_frames[0].save(
        out_p,
        format="WEBP",
        save_all=True,
        append_images=pil_frames[1:],
        duration=int(round(1000.0 / fps)),
        loop=0,
        quality=90,
        method=4,
    )
    mb = os.path.getsize(out_p) / (1024 * 1024)
    print(f"Built bear/{tag}.webp: {n} frames @ {fps:.2f} fps ({mb:.2f} MB)")
    return fps, pil_frames


def main():
    kb_f, ms_f = build_static_masks(720, 720)
    fps_t, typ_imgs = matte_and_save_webp(VID_TYPING, "typing", kb_f, ms_f)
    fps_m, mou_imgs = matte_and_save_webp(VID_MOUSE, "mouse", kb_f, ms_f, is_mouse=True)
    fps_s, slm_imgs = matte_and_save_webp(VID_SLAM, "slam", kb_f, ms_f, is_slam=True)

    # Synthesize gentle calm idle.webp from the peaceful resting opening frames slam[0..5]
    idle_imgs = slm_imgs[0:6]
    idle_imgs[0].save(
        os.path.join(OUT_DIR, "idle.webp"),
        format="WEBP",
        save_all=True,
        append_images=idle_imgs[1:],
        duration=140,
        loop=0,
        quality=90,
        method=4,
    )
    idle_imgs[0].save(os.path.join(OUT_DIR, "poster.webp"), format="WEBP", quality=92)

    meta = {
        "id": "bear",
        "name": "小熊家居服",
        "fps": round(fps_t, 2),
        "mouse_fps": round(fps_m, 2),
        "slam_fps": round(fps_s, 2),
        "idle_fps": 7.0,
        "slam_start_idle": 2.0,
        "slam_start_retract": 12.0,
        "slam_impact_frame": 41.0,
        "slam_end_pose": "out",
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # Render dark-checkerboard verification sheet: typing f50, mouse f50, slam f28 (lifted!), slam f35 (peak lift!), slam f42 (slammed!)
    samples = [typ_imgs[50], mou_imgs[50], slm_imgs[28], slm_imgs[35], slm_imgs[42]]
    tiles = []
    sz = 300
    for im in samples:
        bg = Image.new("RGBA", (sz, sz), (28, 33, 44, 255))
        arr = np.array(bg)
        for y in range(0, sz, 24):
            for x in range(0, sz, 24):
                if ((x // 24) + (y // 24)) % 2 == 1:
                    arr[y:y + 24, x:x + 24, :3] = [42, 50, 66]
        bg = Image.fromarray(arr)
        bg.alpha_composite(im.resize((sz, sz), Image.Resampling.LANCZOS))
        tiles.append(np.array(bg.convert("RGB")))
    out = os.path.join(DBG_DIR, "bear_skin_verify.png")
    Image.fromarray(np.hstack(tiles)).save(out)
    print("Saved bear verification sheet:", out)


if __name__ == "__main__":
    main()
