"""
Matte the off-work celebration video into a crisp, halo-free transparent WebP clip
saved at assets/offwork.webp (440x440, 30 fps) for VideoPet.
"""
import os
import cv2
import numpy as np
from PIL import Image

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VID_OFFWORK = os.environ.get("GOGA_VID_OFFWORK", os.path.join(BASE_DIR, "raw_videos", "offwork.mp4"))
OUT_PATH = os.path.join(BASE_DIR, "assets", "offwork.webp")
DEBUG_DIR = os.path.join(BASE_DIR, "assets", "_debug")

CROP_X0, CROP_Y0, CROP_SIZE = 25, 6, 670
OUT_SIZE = 440


def guided_filter(guide_bgr: np.ndarray, src: np.ndarray, radius: int = 2, eps: float = 4e-4) -> np.ndarray:
    g = cv2.cvtColor(guide_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    p = src.astype(np.float32)
    k = (2 * radius + 1, 2 * radius + 1)
    mean_I = cv2.boxFilter(g, -1, k)
    mean_p = cv2.boxFilter(p, -1, k)
    mean_Ip = cv2.boxFilter(g * p, -1, k)
    cov_Ip = mean_Ip - mean_I * mean_p
    mean_II = cv2.boxFilter(g * g, -1, k)
    var_I = mean_II - mean_I * mean_I
    a = cov_Ip / (var_I + eps)
    b = mean_p - a * mean_I
    mean_a = cv2.boxFilter(a, -1, k)
    mean_b = cv2.boxFilter(b, -1, k)
    return np.clip(mean_a * g + mean_b, 0.0, 1.0)


def build_scaled_desk_masks(h: int, w: int, y_desk: int) -> tuple[np.ndarray, np.ndarray]:
    """Scale the f0 keyboard & mouse masks smoothly as the camera zooms in."""
    # At f0 (y_desk=565), keyboard sits y=585..676, x=88..576; mouse sits (638, 636)
    # Camera zooms slightly downward/inward around anchor (360, 220)
    scale = max(1.0, (y_desk - 220.0) / (565.0 - 220.0))
    cx, cy = 360.0, 220.0

    def tx(pt):
        return [int(round(cx + (pt[0] - cx) * scale)), int(round(cy + (pt[1] - cy) * scale))]

    kb_pts_0 = [
        [108, 585], [556, 585], [574, 650], [573, 668], [563, 675],
        [98, 675], [88, 668], [87, 650],
    ]
    kb_pts = np.array([[tx(p)[0] * 2, tx(p)[1] * 2] for p in kb_pts_0], dtype=np.int32)
    kb_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(kb_hi, [kb_pts], 255)
    kb_f = cv2.resize(kb_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)

    mx, my = tx([638, 636])
    ms_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.ellipse(
        ms_hi,
        (mx * 2, my * 2),
        (int(round(48 * scale * 2)), int(round(33 * scale * 2))),
        22,
        0,
        360,
        255,
        thickness=-1,
    )
    ms_f = cv2.resize(ms_hi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    return kb_f, ms_f


def matte_frame(bgr: np.ndarray, y_desk: int) -> tuple[np.ndarray, np.ndarray]:
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.sqrt(gx * gx + gy * gy)

    upper_h = max(480, min(h - 2, y_desk))
    sub_bgr = bgr[:upper_h, :].astype(np.float32)
    sub_lab = lab[:upper_h, :]
    sat_sub = hsv[:upper_h, :, 1]
    grad_sub = grad[:upper_h, :]

    # Sample bright studio backdrop from top corners
    bg_samples = np.concatenate([
        sub_lab[8:45, 8:45].reshape(-1, 3),
        sub_lab[8:45, w - 45:w - 8].reshape(-1, 3),
    ], axis=0)
    bg_lab = np.median(bg_samples, axis=0)

    dL = (sub_lab[:, :, 0] - bg_lab[0]) * 0.72
    da = (sub_lab[:, :, 1] - bg_lab[1]) * 1.45
    db = (sub_lab[:, :, 2] - bg_lab[2]) * 1.35
    dist_lab = np.sqrt(dL * dL + da * da + db * db)

    # Backdrop candidate (studio white wall: low Lab dist, low saturation, low gradient)
    bg_cand = ((dist_lab < 13.5) & (sat_sub < 18.0) & (grad_sub < 22.0)).astype(np.uint8)

    n_cc, cc_lbl = cv2.connectedComponents(bg_cand, connectivity=4)
    bottom_corners = set(cc_lbl[upper_h - 1, :150].tolist()) | set(cc_lbl[upper_h - 1, w - 150:].tolist())
    edge_lbls = set(cc_lbl[0, :].tolist()) | set(cc_lbl[:, 0].tolist()) | set(cc_lbl[:, w - 1].tolist()) | bottom_corners
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)

    # Fill tiny interior holes
    fg_filled = fg_bin.copy()
    bg_holes = (1 - fg_bin).astype(np.uint8)
    nh, hlbl, hst, _ = cv2.connectedComponentsWithStats(bg_holes)
    for i in range(1, nh):
        if hst[i, cv2.CC_STAT_AREA] < 1600:
            fg_filled[hlbl == i] = 1

    fg_tight = cv2.erode(fg_filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    sure_fg = cv2.erode(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)), iterations=1)
    sure_bg = 1 - cv2.dilate(fg_tight, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)

    soft_raw = np.clip((dist_lab / 18.0 - 0.45) / 0.55, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)
    alpha_refined = guided_filter(bgr[:upper_h, :], alpha_init, radius=2, eps=4e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.30) / 0.62, 0.0, 1.0)

    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:upper_h, :] = alpha_upper

    # Below y_desk: keyboard + mouse + hands crossing desk in early frames
    kb_f, ms_f = build_scaled_desk_masks(h, w, y_desk)
    lower_combined = np.maximum(kb_f, ms_f)

    # Also preserve warm baby skin hands crossing y_desk in the opening frames
    if y_desk < 590:
        ly0, ly1 = max(0, y_desk - 4), min(h, y_desk + 68)
        cr_l = ycrcb[ly0:ly1, :, 1]
        cb_l = ycrcb[ly0:ly1, :, 2]
        sat_l = hsv[ly0:ly1, :, 1]
        hand = ((cr_l >= 138.0) & (cb_l <= 125.0) & (sat_l >= 38.0)).astype(np.uint8) * 255
        hand = cv2.morphologyEx(hand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        hand = cv2.morphologyEx(hand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        hand_f = cv2.GaussianBlur(hand.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)
        lower_combined[ly0:ly1, :] = np.maximum(lower_combined[ly0:ly1, :], hand_f)

    alpha_full[upper_h:, :] = lower_combined[upper_h:, :]
    b0 = max(0, upper_h - 2)
    b1 = min(h, upper_h + 2)
    alpha_full[b0:b1, :] = np.maximum(alpha_full[b0:b1, :], lower_combined[b0:b1, :])

    # Outward RGB bleed + rim decontamination (prevents white halos on pink plush ears!)
    clean_bgr = bgr.astype(np.float32).copy()
    interior_blur = cv2.GaussianBlur(sub_bgr * (sure_fg[:, :, None]), (25, 25), sigmaX=6.0)
    weight_blur = cv2.GaussianBlur(sure_fg.astype(np.float32), (25, 25), sigmaX=6.0)[:, :, None]
    valid_near = weight_blur[:, :, 0] > 1e-4
    nearest_fg = np.where(weight_blur > 1e-4, interior_blur / np.maximum(weight_blur, 1e-4), sub_bgr)

    bg_bleed = (alpha_upper <= 0.01) & valid_near
    clean_bgr[:upper_h, :][bg_bleed] = nearest_fg[bg_bleed]

    rim_band = (alpha_upper > 0.01) & (sure_fg == 0)
    if np.any(rim_band):
        dehalo = np.minimum(sub_bgr, nearest_fg + 8.0)
        mix = np.clip((alpha_upper - 0.68) / 0.30, 0.0, 1.0)[:, :, None]
        clean_bgr[:upper_h, :][rim_band] = (mix * dehalo + (1.0 - mix) * nearest_fg)[rim_band]

    return alpha_full, np.clip(clean_bgr, 0, 255).astype(np.uint8)


def main():
    cap = cv2.VideoCapture(VID_OFFWORK)
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
    raw = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        raw.append(f)
    cap.release()
    n = len(raw)

    # Measure & smooth per-frame desk horizon
    raw_yd = []
    for f in raw:
        strip = f[:, 10:50].mean(axis=(1, 2))
        grad = np.diff(strip)
        raw_yd.append(500 + int(np.argmin(grad[500:710])))
    yd_arr = np.array(raw_yd, dtype=np.float32)
    # 5-frame smoothing
    yd_smooth = [int(round(np.median(yd_arr[max(0, i - 2):min(n, i + 3)]))) for i in range(n)]

    alphas, cleans = [], []
    for i, f in enumerate(raw):
        a, c = matte_frame(f, yd_smooth[i])
        alphas.append(a)
        cleans.append(c)

    pil_frames = []
    for i in range(n):
        bgr_c = cleans[i][CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        a_c = alphas[i][CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        rgb_out = cv2.resize(bgr_c[:, :, ::-1], (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
        a_out = cv2.resize(a_c, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)
        rgba_out = np.dstack([rgb_out, np.clip(a_out * 255.0, 0, 255).astype(np.uint8)])
        pil_frames.append(Image.fromarray(rgba_out))

    pil_frames[0].save(
        OUT_PATH,
        format="WEBP",
        save_all=True,
        append_images=pil_frames[1:],
        duration=int(round(1000.0 / fps)),
        loop=0,
        quality=90,
        method=4,
    )
    mb = os.path.getsize(OUT_PATH) / (1024 * 1024)
    print(f"Built assets/offwork.webp: {n} frames @ {fps:.2f} fps ({mb:.2f} MB)")

    # Save dark-checkerboard verification sheet
    os.makedirs(DEBUG_DIR, exist_ok=True)
    tiles = []
    for idx in [0, 18, 35, 52, n - 1]:
        rgba = np.array(pil_frames[idx])
        h2, w2 = rgba.shape[:2]
        yy, xx = np.mgrid[0:h2, 0:w2]
        chk = (((yy // 16) + (xx // 16)) % 2) == 0
        bg = np.where(chk[:, :, None], np.array([28, 32, 42], np.float32), np.array([42, 46, 58], np.float32))
        a = rgba[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(rgba[:, :, :3].astype(np.float32) * a + bg * (1.0 - a), 0, 255).astype(np.uint8)
        tiles.append(cv2.resize(comp, (280, 280), interpolation=cv2.INTER_AREA))
    v_out = os.path.join(DEBUG_DIR, "offwork_verify.png")
    Image.fromarray(np.hstack(tiles)).save(v_out)
    print("Saved verify sheet:", v_out)


if __name__ == "__main__":
    main()
