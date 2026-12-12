"""
Precision frame-by-frame matting for the mouse-moving video (97 frames @ 22.38 FPS).
Handles dynamic moving right hand + moving wireless mouse on the right side (x up to 718)
with zero clipping and zero bare-tabletop residue.
"""

import json
import os
import sys
import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_video_frames as bvf

VID_MOUSE = os.environ.get("GOGA_VID_MOUSE", os.path.join(bvf.RAW_DIR, "mouse.mp4"))
OUT_DIR = os.path.join(bvf.FRAMES_DIR, "mouse")
DBG_DIR = bvf.DBG_DIR


def matte_mouse_frame(bgr: np.ndarray, kb_f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Same fine guided-filter fur matting above DESK_Y + locked keyboard,
    PLUS extended right-hand skin/pink detection (x up to 718) and dynamic moving wireless mouse contour!
    """
    h, w = bgr.shape[:2]
    desk_y = bvf.DESK_Y
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    grad = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    # 1. Above desk_y: identical precision guided-filter fur matting
    sub_bgr = bgr[:desk_y, :].astype(np.float32)
    sub_lab = lab[:desk_y, :]
    left_b = np.median(sub_bgr[:, 4:34, :], axis=1)
    right_b = np.median(sub_bgr[:, w - 34:w - 4, :], axis=1)
    t_x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    bg_bgr_field = left_b[:, None, :] * (1.0 - t_x) + right_b[:, None, :] * t_x

    left_l = np.median(sub_lab[:, 4:34, :], axis=1)
    right_l = np.median(sub_lab[:, w - 34:w - 4, :], axis=1)
    bg_lab_field = left_l[:, None, :] * (1.0 - t_x) + right_l[:, None, :] * t_x

    dist_lab = np.linalg.norm(sub_lab - bg_lab_field, axis=2)
    chroma_diff = np.hypot(sub_lab[:, :, 1] - bg_lab_field[:, :, 1], sub_lab[:, :, 2] - bg_lab_field[:, :, 2])
    sat_sub = hsv[:desk_y, :, 1]

    bg_cand = ((dist_lab < 9.5) & (chroma_diff < 5.0) & (sat_sub < 14.0)).astype(np.uint8)
    n_cc, cc_lbl = cv2.connectedComponents(bg_cand, connectivity=4)
    # Include armpit pockets touching desk_y outside the baby's center torso (x < 235 or x > 495)!
    armpit_lbls = set(cc_lbl[desk_y - 1, :235].tolist()) | set(cc_lbl[desk_y - 1, 495:].tolist())
    edge_lbls = set(cc_lbl[0, :].tolist()) | set(cc_lbl[:, 0].tolist()) | set(cc_lbl[:, w - 1].tolist()) | armpit_lbls
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)
    # Fill ONLY true interior tiny holes (never re-fill armpit pockets!)
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        if hst[i, cv2.CC_STAT_AREA] < 200:
            fg_filled[hlbl == i] = 1

    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    sure_fg = cv2.erode(fg_filled, k5, iterations=1)
    sure_bg = 1 - cv2.dilate(fg_filled, k5, iterations=1)

    soft_raw = np.clip((np.maximum(dist_lab / 16.0, chroma_diff / 9.0) - 0.42) / 0.58, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = bvf.guided_filter_gray(bgr[:desk_y, :], alpha_init, radius=3, eps=6e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.24) / 0.66, 0.0, 1.0)

    # 2. Below desk_y: locked keyboard + extended hands (left + moving right hand up to x=718) + dynamic moving mouse!
    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:desk_y, :] = alpha_upper

    # Extended hands/sleeves crossing desk_y (x from 76 all the way to 718!)
    ly0, ly1 = desk_y - 4, 650
    cr_l = ycrcb[ly0:ly1, :, 1]
    cb_l = ycrcb[ly0:ly1, :, 2]
    sat_l = hsv[ly0:ly1, :, 1]
    a_l = lab[ly0:ly1, :, 1]
    hand_sleeve = (
        ((cr_l >= 138.5) & (cb_l <= 125.0) & (sat_l >= 39.0)) |
        ((a_l >= 138.5) & (sat_l >= 39.0))
    ).astype(np.uint8) * 255
    hand_sleeve[:, :76] = 0
    hand_sleeve = cv2.morphologyEx(hand_sleeve, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    hand_sleeve = cv2.morphologyEx(hand_sleeve, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    h_cnts, _ = cv2.findContours(hand_sleeve, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hand_clean = np.zeros_like(hand_sleeve)
    for c in h_cnts:
        if cv2.contourArea(c) > 140:
            cv2.drawContours(hand_clean, [c], -1, 255, thickness=-1)
    hand_f = cv2.GaussianBlur(hand_clean.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)

    # Track moving wireless mouse via its crisp dark underside rim & scroll-wheel contour,
    # then stamp a tight supersampled smooth mouse ellipse (zero white tabletop box!)
    mx0, my0, mx1, my1 = 595, 610, w - 2, 684
    roi_gray = gray[my0:my1, mx0:mx1]
    roi_grad = grad[my0:my1, mx0:mx1]
    # Mouse bottom edge & center wheel are darker than bright beige tabletop (gray < 175) with crisp edges
    m_cue = ((roi_gray < 180) & (roi_grad > 14.0)).astype(np.uint8)
    ys_m, xs_m = np.where(m_cue > 0)
    if len(xs_m) > 25:
        mcx = int(np.clip(np.median(xs_m) + mx0 - 2, 642, 676))
        mcy = int(np.clip(np.percentile(ys_m, 78) + my0 - 33, 622, 646))
    else:
        mcx, mcy = 654, 636

    ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.ellipse(ms_hi, (mcx * 2, mcy * 2), (47 * 2, 34 * 2), 26, 0, 360, 255, thickness=-1)
    ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)

    lower_combined = np.maximum(kb_f, ms_f)
    lower_combined[ly0:ly1, :] = np.maximum(lower_combined[ly0:ly1, :], hand_f)
    alpha_full[desk_y:, :] = lower_combined[desk_y:, :]
    alpha_full[desk_y - 2:desk_y + 2, :] = np.maximum(alpha_full[desk_y - 2:desk_y + 2, :], lower_combined[desk_y - 2:desk_y + 2, :])

    # 3. Foreground color decontamination on upper fur fringe
    clean_bgr = bgr.astype(np.float32).copy()
    fringe = (alpha_upper > 0.02) & (alpha_upper < 0.99)
    if np.any(fringe):
        interior_blur = cv2.GaussianBlur(sub_bgr * (sure_fg[:, :, None]), (13, 13), sigmaX=3.5)
        weight_blur = np.maximum(cv2.GaussianBlur(sure_fg.astype(np.float32), (13, 13), sigmaX=3.5), 1e-4)[:, :, None]
        nearest_fg = interior_blur / weight_blur
        a_exp = np.maximum(alpha_upper[:, :, None], 0.35)
        decont = np.clip((sub_bgr - (1.0 - alpha_upper[:, :, None]) * bg_bgr_field) / a_exp, 0.0, 255.0)
        mix = np.clip((alpha_upper - 0.35) / 0.55, 0.0, 1.0)[:, :, None]
        clean_bgr[:desk_y, :][fringe] = (mix * decont + (1.0 - mix) * nearest_fg)[fringe]

    return alpha_full, np.clip(clean_bgr, 0, 255).astype(np.uint8)


def main():
    cap = cv2.VideoCapture(VID_MOUSE)
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 22.38
    raw_frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        raw_frames.append(f)
    cap.release()

    h, w = raw_frames[0].shape[:2]
    kb_f, _ = bvf.build_static_lower_masks(h, w)

    alphas, clean_bgrs = [], []
    for f in raw_frames:
        a, c = matte_mouse_frame(f, kb_f)
        alphas.append(a)
        clean_bgrs.append(c)

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(DBG_DIR, exist_ok=True)
    n = len(raw_frames)
    check_ids = [0, 26, 36, 61, 88]
    check_imgs = []

    for i in range(n):
        a_cur = alphas[i]
        a_prev = alphas[max(0, i - 1)]
        a_next = alphas[min(n - 1, i + 1)]
        a_smooth = a_cur.copy()
        fringe_band = (a_cur > 0.02) & (a_cur < 0.98)
        fringe_band[bvf.DESK_Y - 12:, :] = False
        a_smooth[fringe_band] = 0.18 * a_prev[fringe_band] + 0.64 * a_cur[fringe_band] + 0.18 * a_next[fringe_band]

        bgr_c = clean_bgrs[i][bvf.CROP_Y0:bvf.CROP_Y0 + bvf.CROP_SIZE, bvf.CROP_X0:bvf.CROP_X0 + bvf.CROP_SIZE]
        a_c = a_smooth[bvf.CROP_Y0:bvf.CROP_Y0 + bvf.CROP_SIZE, bvf.CROP_X0:bvf.CROP_X0 + bvf.CROP_SIZE]
        rgba_c = np.dstack([bgr_c[:, :, ::-1], np.clip(a_c * 255.0, 0, 255).astype(np.uint8)])

        im = Image.fromarray(rgba_c).resize((bvf.OUT_SIZE, bvf.OUT_SIZE), Image.Resampling.LANCZOS)
        im.save(os.path.join(OUT_DIR, f"{i:03d}.png"), optimize=False, compress_level=4)
        if i in check_ids:
            check_imgs.append(im)

    # Update meta.json
    meta_path = os.path.join(bvf.FRAMES_DIR, "meta.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    meta["mouse_frames"] = n
    meta["mouse_fps"] = round(fps, 2)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # Dark checkerboard verify sheet + zoomed mouse/right-hand strip
    tiles = []
    sz = 300
    for im in check_imgs:
        bg = Image.new("RGBA", (sz, sz), (28, 33, 44, 255))
        arr = np.array(bg)
        for y in range(0, sz, 24):
            for x in range(0, sz, 24):
                if ((x // 24) + (y // 24)) % 2 == 1:
                    arr[y:y + 24, x:x + 24, :3] = [42, 50, 66]
        bg = Image.fromarray(arr)
        bg.alpha_composite(im.resize((sz, sz), Image.Resampling.LANCZOS))
        tiles.append(np.array(bg.convert("RGB")))
    out = os.path.join(DBG_DIR, "mouse_matte_verify.png")
    Image.fromarray(np.hstack(tiles)).save(out)

    # 2x zoom on moving right hand & mouse (f36)
    bg2 = Image.new("RGBA", (440, 440), (28, 33, 44, 255))
    arr2 = np.array(bg2)
    for y in range(0, 440, 24):
        for x in range(0, 440, 24):
            if ((x // 24) + (y // 24)) % 2 == 1:
                arr2[y:y + 24, x:x + 24, :3] = [42, 50, 66]
    bg2 = Image.fromarray(arr2)
    bg2.alpha_composite(check_imgs[2])
    bg2.convert("RGB").crop((240, 290, 440, 440)).resize((400, 300), Image.Resampling.NEAREST).save(
        os.path.join(DBG_DIR, "mouse_zoom_hand.png")
    )
    print(f"Processed mouse: {n} frames @ {fps:.2f} fps -> {OUT_DIR}")


if __name__ == "__main__":
    main()
