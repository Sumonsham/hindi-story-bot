"""Find the painted mouth of a pose (cartoon faces): lips = the red / dark-brown small shape in the lower face.
Cached by hand-checked boxes in mouths.json when present; Gemini can fill the cache when a key is set."""
import cv2, numpy as np


def find(spr, lips="red"):
    """spr RGBA sprite -> (cx, cy, w) of the mouth in sprite pixels, or None"""
    h, w = spr.shape[:2]
    bgr, a = spr[..., :3], spr[..., 3]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    if lips == "red":      # coral / red lips
        m = ((H < 10) | (H > 168)) & (S > 90) & (V > 130)
    else:                  # a dark smile line / open dark mouth
        m = (V < 110) & (S > 60) & (H < 25)
    m &= a > 200
    m[: int(h * 0.075)] = 0
    m[int(h * 0.30):] = 0
    m = m.astype(np.uint8)
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    best, bs = None, 0
    for i in range(1, n):
        x, y, bw, bh, ar = st[i]
        if bw < w * 0.03 or bw > w * 0.30 or bh > bw * 1.2 or y < h * 0.10:
            continue
        sc = ar * (cen[i][1] / h)
        if sc > bs:
            best, bs = (float(cen[i][0]), float(cen[i][1]), float(bw)), sc
    return best
