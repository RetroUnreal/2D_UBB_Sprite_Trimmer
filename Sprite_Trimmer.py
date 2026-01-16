import os
import glob
import time
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True

# ================= USER SETTINGS =================
FOLDER = r"YOUR/OUTPUT/FOLDER/HERE"
ALPHA_THRESHOLD = 1   # try 1–3 for anti-aliased edges
MAKE_BACKUPS = False # automatically makes backups of your sprites, i find it easier to do this manually so i leave it as false.
PADDING = 0
# =================================================

def alpha_mask(im, thr):
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    a = im.getchannel("A")
    return a.point(lambda v: 255 if v > thr else 0)

def bbox_from_mask(mask):
    return mask.getbbox()

def union_bbox(bboxes):
    if not bboxes:
        return None
    l = min(b[0] for b in bboxes)
    u = min(b[1] for b in bboxes)
    r = max(b[2] for b in bboxes)
    btm = max(b[3] for b in bboxes)
    return (l, u, r, btm)

def clamp_bbox(bbox, w, h):
    l,u,r,btm = bbox
    l = max(0, min(l, w)); r = max(0, min(r, w))
    u = max(0, min(u, h)); btm = max(0, min(btm, h))
    return (l,u,r,btm)

def expand_bbox(bbox, pad, w, h):
    l,u,r,btm = bbox
    return clamp_bbox((l-pad, u-pad, r+pad, btm+pad), w, h)

def replace_with_retry(src, dst, tries=30, delay=0.1):
    last = None
    for _ in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            last = e
            time.sleep(delay)
    raise last

def lowest_opaque_row(mask):
    # returns y of lowest opaque pixel (0 is top). none if empty.
    bb = mask.getbbox()
    if bb is None:
        return None
    # bb = (l, u, r, btm) where btm is exclusive
    return bb[3] - 1

def main():
    files = sorted(glob.glob(os.path.join(FOLDER, "*.png")))
    files = [f for f in files if not f.endswith(".tmp.png") and not f.endswith(".bak.png")]
    if not files:
        raise SystemExit("No PNG files found")

    # pass 1: compute union bbox in ORIGINAL space
    bboxes = []
    for path in files:
        try:
            im = Image.open(path).convert("RGBA")
        except OSError as e:
            print(f"SKIP (bad PNG): {os.path.basename(path)} -> {e}")
            continue
        m = alpha_mask(im, ALPHA_THRESHOLD)
        bb = bbox_from_mask(m)
        if bb:
            bboxes.append(bb)

    ubb = union_bbox(bboxes)
    if not ubb:
        raise SystemExit("No non-transparent pixels found (check threshold).")

    # crop all frames to the same ubb (expanded + clamped per-image),
    # then baseline-align within that cropped result.
    print(f"Union bbox: {ubb}")

    # pass 2: determine baseline (lowest opaque row)
    cropped_frames = []
    baseline = None

    for path in files:
        try:
            im = Image.open(path).convert("RGBA")
        except OSError:
            continue

        w,h = im.size
        target = expand_bbox(ubb, PADDING, w, h)
        cropped = im.crop(target)

        m = alpha_mask(cropped, ALPHA_THRESHOLD)
        low = lowest_opaque_row(m)
        if low is None:
            continue

        cropped_frames.append((path, cropped, low))
        baseline = low if baseline is None else max(baseline, low)

    if baseline is None:
        raise SystemExit("All frames empty after crop (check threshold).")

    out_w, out_h = cropped_frames[0][1].size
    print(f"Output size: {out_w}x{out_h}, baseline row: {baseline}")

    # pass 3: write aligned frames
    for path, cropped, low in cropped_frames:
        dy = baseline - low  # shift DOWN by dy to put lowest pixel at baseline
        canvas = Image.new("RGBA", (out_w, out_h), (0,0,0,0))
        canvas.paste(cropped, (0, dy))

        if MAKE_BACKUPS:
            bak = path[:-4] + ".bak.png"
            if not os.path.exists(bak):
                try:
                    os.replace(path, bak)
                except PermissionError:
                    print(f"NOTE: backup skipped (locked): {os.path.basename(path)}")

        tmp = path[:-4] + ".tmp.png"
        canvas.save(tmp)
        try:
            replace_with_retry(tmp, path)
        except PermissionError as e:
            print(f"FAIL (locked): {os.path.basename(path)} -> {e}")
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            continue

        print(f"Aligned: {os.path.basename(path)}")

if __name__ == "__main__":
    main()
