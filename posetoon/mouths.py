"""The owner's 12-mouth grid (4 x 3) -> transparent mouth sprites, and a mouth painted onto a pose."""
import cv2, numpy as np

# grid cells (row-major): 0 closed smile, 1 small open, 2 open + teeth, 3 big open, 4 round O/U, 5 wide E/I smile,
# 6 neutral flat, 7 lip bite (F/V), 8 soft closed, 9 open smile, 10 flat closed, 11 very wide open
CLOSED, SMALL, MID, BIG, ROUND, WIDE, FV = 0, 1, 2, 3, 4, 5, 7


def load_grid(path):
    im = cv2.imread(path)
    h, w = im.shape[:2]
    cw, ch = w / 4, h / 3
    out = []
    for r in range(3):
        for c in range(4):
            cell = im[int(r * ch) + 18:int((r + 1) * ch) - 18, int(c * cw) + 18:int((c + 1) * cw) - 18].astype(np.float32)
            bg = np.median(np.concatenate([cell[:12].reshape(-1, 3), cell[-12:].reshape(-1, 3)]), axis=0)
            d = np.linalg.norm(cell - bg, axis=2)
            a = np.clip((d - 14) / 26, 0, 1)
            a = cv2.GaussianBlur(a, (0, 0), 1.2)
            ys, xs = np.where(a > 0.3)
            x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
            spr = np.dstack([cell, a * 255])[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)
            out.append(spr)
    return out


def paint(pose, sprites, shape, cx, cy, w, hide=0.8):
    """pose RGBA sprite -> a copy with the painted mouth replaced by grid mouth `shape`.
    (cx, cy, w) = the painted mouth's centre and width; the old mouth is hidden with the skin colour around it."""
    p = pose.copy()
    bgr = p[..., :3].astype(np.float32)
    H, W = p.shape[:2]
    # skin colour = the median of a ring just outside the mouth
    ring = np.zeros((H, W), np.uint8)
    cv2.ellipse(ring, (int(cx), int(cy)), (int(w * 0.9), int(w * 0.55)), 0, 0, 360, 255, int(w * 0.10))
    skin = np.median(bgr[(ring > 0) & (p[..., 3] > 200)], axis=0)
    cover = np.zeros((H, W), np.float32)
    cv2.ellipse(cover, (int(cx), int(cy)), (int(w * hide * 0.62), int(w * hide * 0.40)), 0, 0, 360, 1.0, -1)
    cover = cv2.GaussianBlur(cover, (0, 0), w * 0.04)[..., None]
    bgr = bgr * (1 - cover) + skin * cover
    if shape is not None:
        s = sprites[shape]
        k = (w * 0.8) / s.shape[1]
        s = cv2.resize(s, (max(2, int(s.shape[1] * k)), max(2, int(s.shape[0] * k))), interpolation=cv2.INTER_AREA)
        x0, y0 = int(cx - s.shape[1] / 2), int(cy - s.shape[0] / 2)
        xa, ya = max(0, x0), max(0, y0)
        xb, yb = min(W, x0 + s.shape[1]), min(H, y0 + s.shape[0])
        t = s[ya - y0:yb - y0, xa - x0:xb - x0]
        a = t[..., 3:4].astype(np.float32) / 255
        bgr[ya:yb, xa:xb] = bgr[ya:yb, xa:xb] * (1 - a) + t[..., :3] * a
    p[..., :3] = np.clip(bgr, 0, 255).astype(np.uint8)
    return p
