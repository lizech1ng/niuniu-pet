"""
High-precision frame-by-frame video matting for VideoPet (粉色小猪咕咕嘎嘎双视频桌宠).
Uses:
  - Per-frame gradient backdrop estimation
  - Chrominance + Lab trimap + Guided Filter soft fur matting (preserves fine piggy fleece!)
  - Foreground color decontamination (zero white halo on dark wallpapers!)
  - Locked jitter-free keyboard & mouse alpha masks + dynamic per-frame moving hands/sleeves
  - 3-frame temporal alpha smoothing on the fur fringe to eliminate edge flicker
"""

import json
import os
import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.environ.get("GOGA_RAW_VIDEO_DIR", os.path.join(ROOT, "raw_videos", "piggy"))
VID_IDLE = os.path.join(RAW_DIR, "idle.mp4")
VID_TYPING = os.path.join(RAW_DIR, "typing.mp4")

FRAMES_DIR = os.path.join(ROOT, "assets", "frames")
DBG_DIR = os.path.join(ROOT, "assets", "_debug")
os.makedirs(DBG_DIR, exist_ok=True)

DESK_Y = 559
OUT_SIZE = 440

# Crop window in 720x720 -> 670x670 snug square containing ears, keyboard, and mouse
CROP_X0, CROP_Y0, CROP_SIZE = 46, 26, 670  # x=[46..716], y=[26..696]

# Static locked keyboard & mouse geometry in 720x720 coords (measured from grid_f0 & grid_f50)
KB_POLY = np.array([(114, 586), (546, 586), (575, 680), (75, 680)], dtype=np.int32)
MOUSE_ELLIPSE = (654, 637, 47, 32, 26)


def guided_filter_gray(guide_bgr: np.ndarray, p: np.ndarray, radius: int = 6, eps: float = 1e-3) -> np.ndarray:
    """Fast edge-preserving guided filter using grayscale luminance + pink chrominance guide."""
    # Use grayscale + magenta channel (R - G) as guide so pink fur edges stay ultra-sharp!
    b, g, r = cv2.split(guide_bgr.astype(np.float32) / 255.0)
    I = np.clip(0.45 * (0.299 * r + 0.587 * g + 0.114 * b) + 0.55 * np.clip(r - g + 0.5, 0.0, 1.0), 0.0, 1.0)
    k = (2 * radius + 1, 2 * radius + 1)
    mean_I = cv2.boxFilter(I, cv2.CV_32F, k)
    mean_p = cv2.boxFilter(p, cv2.CV_32F, k)
    corr_Ip = cv2.boxFilter(I * p, cv2.CV_32F, k)
    cov_Ip = corr_Ip - mean_I * mean_p
    mean_II = cv2.boxFilter(I * I, cv2.CV_32F, k)
    var_I = mean_II - mean_I * mean_I
    a = cov_Ip / (var_I + eps)
    b_coef = mean_p - a * mean_I
    mean_a = cv2.boxFilter(a, cv2.CV_32F, k)
    mean_b = cv2.boxFilter(b_coef, cv2.CV_32F, k)
    return np.clip(mean_a * I + mean_b, 0.0, 1.0)


def build_static_lower_masks(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """Build crisp, anti-aliased static masks for the stationary keyboard and mouse."""
    # Supersample 2x for ultra-smooth anti-aliased rounded corners
    kb = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(kb, [KB_POLY * 2], 255)
    k_round = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (29, 29))
    kb = cv2.morphologyEx(kb, cv2.MORPH_OPEN, k_round)
    kb_f = cv2.resize(kb.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)

    ms = np.zeros((h * 2, w * 2), dtype=np.uint8)
    mcx, mcy, mrx, mry, mang = MOUSE_ELLIPSE
    cv2.ellipse(ms, (mcx * 2, mcy * 2), (mrx * 2, mry * 2), mang, 0, 360, 255, thickness=-1)
    ms_f = cv2.resize(ms.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
    return kb_f, ms_f


def matte_single_frame(bgr: np.ndarray, kb_f: np.ndarray, ms_f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Returns (alpha_float32 [0..1], decontaminated_bgr_uint8) for one 720x720 frame.
    """
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)

    # 1. Smooth per-row studio backdrop estimate above DESK_Y
    sub_bgr = bgr[:DESK_Y, :].astype(np.float32)
    sub_lab = lab[:DESK_Y, :]
    left_b = np.median(sub_bgr[:, 4:34, :], axis=1)
    right_b = np.median(sub_bgr[:, w - 34:w - 4, :], axis=1)
    t_x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    bg_bgr_field = left_b[:, None, :] * (1.0 - t_x) + right_b[:, None, :] * t_x

    left_l = np.median(sub_lab[:, 4:34, :], axis=1)
    right_l = np.median(sub_lab[:, w - 34:w - 4, :], axis=1)
    bg_lab_field = left_l[:, None, :] * (1.0 - t_x) + right_l[:, None, :] * t_x

    dist_lab = np.linalg.norm(sub_lab - bg_lab_field, axis=2)
    # Pink fur has strong positive 'a' channel relative to neutral backdrop!
    chroma_diff = np.hypot(sub_lab[:, :, 1] - bg_lab_field[:, :, 1], sub_lab[:, :, 2] - bg_lab_field[:, :, 2])
    sat_sub = hsv[:DESK_Y, :, 1]

    # Border-connected sure background above desk
    bg_cand = ((dist_lab < 9.5) & (chroma_diff < 5.0) & (sat_sub < 14.0)).astype(np.uint8)
    n_cc, cc_lbl = cv2.connectedComponents(bg_cand, connectivity=4)
    edge_lbls = set(cc_lbl[0, :].tolist()) | set(cc_lbl[:, 0].tolist()) | set(cc_lbl[:, w - 1].tolist())
    edge_lbls.discard(0)
    upper_bg_bin = np.isin(cc_lbl, list(edge_lbls)).astype(np.uint8)

    # Initial foreground silhouette (largest connected component, holes filled)
    fg_bin = (1 - upper_bg_bin).astype(np.uint8)
    n_fg, fg_lbl, fg_st, _ = cv2.connectedComponentsWithStats(fg_bin)
    if n_fg > 1:
        best = 1 + int(np.argmax(fg_st[1:, cv2.CC_STAT_AREA]))
        fg_bin = (fg_lbl == best).astype(np.uint8)
    cnts, _ = cv2.findContours(fg_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    fg_filled = np.zeros_like(fg_bin)
    cv2.drawContours(fg_filled, cnts, -1, 1, thickness=-1)

    # Build tight soft trimap around the fluffy piggy fleece boundary (no wide haze!)
    k_fg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    k_bg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    sure_fg = cv2.erode(fg_filled, k_fg, iterations=1)
    sure_bg = 1 - cv2.dilate(fg_filled, k_bg, iterations=1)

    # Tight soft alpha inside the narrow 5px fur fringe based on chrominance & Lab distance
    soft_raw = np.clip((np.maximum(dist_lab / 16.0, chroma_diff / 9.0) - 0.42) / 0.58, 0.0, 1.0)
    alpha_init = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, soft_raw)).astype(np.float32)

    # Tight edge-preserving Guided Filter preserves fine fur texture with crisp 1.5-2px anti-aliasing
    alpha_refined = guided_filter_gray(bgr[:DESK_Y, :], alpha_init, radius=3, eps=6e-4)
    alpha_upper = np.where(sure_fg > 0, 1.0, np.where(sure_bg > 0, 0.0, alpha_refined)).astype(np.float32)
    alpha_upper = np.clip((alpha_upper - 0.24) / 0.66, 0.0, 1.0)

    # 2. Below DESK_Y: static keyboard + static mouse + dynamic moving hands/wrists/sleeves
    alpha_full = np.zeros((h, w), dtype=np.float32)
    alpha_full[:DESK_Y, :] = alpha_upper

    # Dynamic hands/wrists/cuffs below DESK_Y (strictly warm skin/pink hue, never grey tabletop!)
    lower_roi_y0, lower_roi_y1 = DESK_Y - 4, 636
    cr_l = ycrcb[lower_roi_y0:lower_roi_y1, :, 1]
    cb_l = ycrcb[lower_roi_y0:lower_roi_y1, :, 2]
    sat_l = hsv[lower_roi_y0:lower_roi_y1, :, 1]
    a_l = lab[lower_roi_y0:lower_roi_y1, :, 1]
    # Matches actual baby skin & pink sleeve cuffs strictly, rejecting pink-tinted beige tabletop shadows!
    hand_sleeve = (
        ((cr_l >= 138.0) & (cb_l <= 125.0) & (sat_l >= 38.0)) |
        ((a_l >= 138.0) & (sat_l >= 38.0))
    ).astype(np.uint8) * 255
    # Restrict to baby's horizontal arm span (x in [78..630])
    hand_sleeve[:, :78] = 0
    hand_sleeve[:, 630:] = 0
    hand_sleeve = cv2.morphologyEx(hand_sleeve, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    hand_sleeve = cv2.morphologyEx(hand_sleeve, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    h_cnts, _ = cv2.findContours(hand_sleeve, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hand_clean = np.zeros_like(hand_sleeve)
    for c in h_cnts:
        if cv2.contourArea(c) > 150:
            cv2.drawContours(hand_clean, [c], -1, 255, thickness=-1)
    hand_f = cv2.GaussianBlur(hand_clean.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)

    # No blind tabletop bridging: only keep actual keyboard, mouse, hands/pink sleeves!
    lower_combined = np.maximum(kb_f, ms_f)
    lower_combined[lower_roi_y0:lower_roi_y1, :] = np.maximum(lower_combined[lower_roi_y0:lower_roi_y1, :], hand_f)

    alpha_full[DESK_Y:, :] = lower_combined[DESK_Y:, :]
    alpha_full[DESK_Y - 2:DESK_Y + 2, :] = np.maximum(alpha_full[DESK_Y - 2:DESK_Y + 2, :], lower_combined[DESK_Y - 2:DESK_Y + 2, :])

    # 3. Foreground Color Decontamination on semi-transparent upper fur edges!
    clean_bgr = bgr.astype(np.float32).copy()
    fringe = (alpha_upper > 0.02) & (alpha_upper < 0.99)
    if np.any(fringe):
        interior_blur = cv2.GaussianBlur(sub_bgr * (sure_fg[:, :, None]), (13, 13), sigmaX=3.5)
        weight_blur = np.maximum(cv2.GaussianBlur(sure_fg.astype(np.float32), (13, 13), sigmaX=3.5), 1e-4)[:, :, None]
        nearest_fg = interior_blur / weight_blur
        a_exp = np.maximum(alpha_upper[:, :, None], 0.35)
        decont = np.clip((sub_bgr - (1.0 - alpha_upper[:, :, None]) * bg_bgr_field) / a_exp, 0.0, 255.0)
        # Pull fringe cleanly toward pure pink fur color so zero white veil remains!
        mix = np.clip((alpha_upper - 0.35) / 0.55, 0.0, 1.0)[:, :, None]
        clean_bgr[:DESK_Y, :][fringe] = (mix * decont + (1.0 - mix) * nearest_fg)[fringe]

    return alpha_full, np.clip(clean_bgr, 0, 255).astype(np.uint8)


def process_video(video_path: str, tag: str) -> tuple[float, int]:
    cap = cv2.VideoCapture(video_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 22.38
    raw_frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        raw_frames.append(f)
    cap.release()

    h, w = raw_frames[0].shape[:2]
    kb_f, ms_f = build_static_lower_masks(h, w)

    alphas = []
    clean_bgrs = []
    for f in raw_frames:
        a, c = matte_single_frame(f, kb_f, ms_f)
        alphas.append(a)
        clean_bgrs.append(c)

    # Gentle 3-frame temporal alpha smoothing on the outer fur fringe (reduces edge shimmer to zero!)
    out_dir = os.path.join(FRAMES_DIR, tag)
    os.makedirs(out_dir, exist_ok=True)
    n = len(raw_frames)
    saved_samples = []
    sample_ids = {0, n // 3, (2 * n) // 3, n - 1}

    for i in range(n):
        a_prev = alphas[max(0, i - 1)]
        a_cur = alphas[i]
        a_next = alphas[min(n - 1, i + 1)]
        # Smooth only semi-transparent fringe above DESK_Y (keep fast-moving hands crisp!)
        a_smooth = a_cur.copy()
        fringe_band = (a_cur > 0.02) & (a_cur < 0.98)
        fringe_band[DESK_Y - 12:, :] = False
        a_smooth[fringe_band] = 0.18 * a_prev[fringe_band] + 0.64 * a_cur[fringe_band] + 0.18 * a_next[fringe_band]

        # Crop to 670x670 snug square and resize cleanly to OUT_SIZE x OUT_SIZE
        bgr_c = clean_bgrs[i][CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        a_c = a_smooth[CROP_Y0:CROP_Y0 + CROP_SIZE, CROP_X0:CROP_X0 + CROP_SIZE]
        rgba_c = np.dstack([bgr_c[:, :, ::-1], np.clip(a_c * 255.0, 0, 255).astype(np.uint8)])

        im = Image.fromarray(rgba_c).resize((OUT_SIZE, OUT_SIZE), Image.Resampling.LANCZOS)
        im.save(os.path.join(out_dir, f"{i:03d}.png"), optimize=False, compress_level=4)
        if i in sample_ids:
            saved_samples.append((i, im))

    print(f"Processed '{tag}': {n} frames @ {fps:.2f} fps -> {out_dir}")
    return fps, n, saved_samples


def render_checkerboard_preview(idle_samples, typing_samples):
    def on_dark(im: Image.Image, sz: int = 340) -> Image.Image:
        bg = Image.new("RGBA", (sz, sz), (28, 33, 44, 255))
        arr = np.array(bg)
        for y in range(0, sz, 24):
            for x in range(0, sz, 24):
                if ((x // 24) + (y // 24)) % 2 == 1:
                    arr[y:y + 24, x:x + 24, :3] = [42, 50, 66]
        bg = Image.fromarray(arr)
        bg.alpha_composite(im.resize((sz, sz), Image.Resampling.LANCZOS))
        return bg.convert("RGB")

    row1 = np.hstack([np.array(on_dark(im)) for _, im in idle_samples])
    row2 = np.hstack([np.array(on_dark(im)) for _, im in typing_samples])
    sheet = np.vstack([row1, row2])
    out = os.path.join(DBG_DIR, "matte_verify.png")
    Image.fromarray(sheet).save(out)
    print("Saved matte verification sheet:", out)

    # Also save 2x zoomed crop of fluffy piggy ear + keyboard corner on dark background!
    _, sample_im = typing_samples[2]
    zoom_bg = on_dark(sample_im, 440)
    ear_crop = zoom_bg.crop((80, 0, 360, 220)).resize((560, 440), Image.Resampling.NEAREST)
    kb_crop = zoom_bg.crop((0, 310, 440, 440)).resize((880, 260), Image.Resampling.NEAREST)
    ear_crop.save(os.path.join(DBG_DIR, "zoom_ear.png"))
    kb_crop.save(os.path.join(DBG_DIR, "zoom_kb.png"))


def main():
    fps1, n1, s1 = process_video(VID_IDLE, "idle")
    fps2, n2, s2 = process_video(VID_TYPING, "typing")
    render_checkerboard_preview(s1, s2)

    # Build cute Windows icon from idle frame 0
    f0 = Image.open(os.path.join(FRAMES_DIR, "idle", "000.png")).convert("RGBA")
    icon = f0.crop((50, 5, 390, 345)).resize((256, 256), Image.Resampling.LANCZOS)
    icon.save(
        os.path.join(ROOT, "assets", "app_icon.ico"),
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )

    meta = {
        "fps": round((fps1 + fps2) * 0.5, 2),
        "idle_frames": n1,
        "typing_frames": n2,
        "frame_size": OUT_SIZE,
    }
    with open(os.path.join(FRAMES_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print("Done! Meta:", meta)


if __name__ == "__main__":
    main()
