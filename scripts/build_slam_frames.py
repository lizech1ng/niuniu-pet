"""Run precision matting on the Enter desk-slam video and render dark-checkerboard check."""

import json
import os
import sys
import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_video_frames as bvf

VID_SLAM = os.environ.get("GOGA_VID_SLAM", os.path.join(bvf.RAW_DIR, "slam.mp4"))
OUT_DIR = os.path.join(bvf.FRAMES_DIR, "slam")
DBG_DIR = bvf.DBG_DIR


def main():
    cap = cv2.VideoCapture(VID_SLAM)
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
    raw_frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        raw_frames.append(f)
    cap.release()

    h, w = raw_frames[0].shape[:2]
    kb_f, ms_f = bvf.build_static_lower_masks(h, w)

    alphas, clean_bgrs = [], []
    for f in raw_frames:
        a, c = bvf.matte_single_frame(f, kb_f, ms_f)
        alphas.append(a)
        clean_bgrs.append(c)

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(DBG_DIR, exist_ok=True)
    n = len(raw_frames)
    check_ids = [15, 25, 27, 30, 38]
    check_imgs = []

    for i in range(n):
        a_cur = alphas[i]
        a_prev = alphas[max(0, i - 1)]
        a_next = alphas[min(n - 1, i + 1)]
        a_smooth = a_cur.copy()
        # Only smooth upper hood/ears fringe (avoid blurring fast-moving raised fists around y=330..560!)
        fringe_band = (a_cur > 0.02) & (a_cur < 0.98)
        fringe_band[320:, :] = False
        a_smooth[fringe_band] = 0.18 * a_prev[fringe_band] + 0.64 * a_cur[fringe_band] + 0.18 * a_next[fringe_band]

        bgr_c = clean_bgrs[i][bvf.CROP_Y0:bvf.CROP_Y0 + bvf.CROP_SIZE, bvf.CROP_X0:bvf.CROP_X0 + bvf.CROP_SIZE]
        a_c = a_smooth[bvf.CROP_Y0:bvf.CROP_Y0 + bvf.CROP_SIZE, bvf.CROP_X0:bvf.CROP_X0 + bvf.CROP_SIZE]
        rgba_c = np.dstack([bgr_c[:, :, ::-1], np.clip(a_c * 255.0, 0, 255).astype(np.uint8)])

        im = Image.fromarray(rgba_c).resize((bvf.OUT_SIZE, bvf.OUT_SIZE), Image.Resampling.LANCZOS)
        im.save(os.path.join(OUT_DIR, f"{i:03d}.png"), optimize=False, compress_level=4)
        if i in check_ids:
            check_imgs.append(im)

    # Update meta.json with slam info
    meta_path = os.path.join(bvf.FRAMES_DIR, "meta.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    meta["slam_frames"] = n
    meta["slam_fps"] = round(fps, 2)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # Dark checkerboard preview of key slam frames (f15, f25, f27, f30, f38)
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
    out = os.path.join(DBG_DIR, "slam_matte_verify.png")
    Image.fromarray(np.hstack(tiles)).save(out)
    print(f"Processed slam: {n} frames @ {fps:.2f} fps -> {OUT_DIR}")
    print("Saved verify:", out)


if __name__ == "__main__":
    main()
