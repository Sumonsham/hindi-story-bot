import cv2, numpy as np


def cut(path, tol=7):
    """picture on a flat white / grey background -> RGBA cropped to the character. The background is only what is
    connected to the picture's edge, so a white dhoti inside its dark outline stays."""
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        raise IOError(path)
    if im.shape[2] == 4 and im[..., 3].min() < 250:
        rgba = im
    else:
        bgr = im[..., :3].copy()
        h, w = bgr.shape[:2]
        bg = np.median(np.concatenate([bgr[0], bgr[-1], bgr[:, 0], bgr[:, -1]]), axis=0)
        mask = np.zeros((h + 2, w + 2), np.uint8)
        lo = (tol,) * 3
        filled = bgr.copy()
        for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)]:
            if mask[seed[1] + 1, seed[0] + 1] == 0 and np.abs(bgr[seed[1], seed[0]].astype(int) - bg).max() < 40:
                cv2.floodFill(filled, mask, seed, (0, 0, 0), lo, lo, cv2.FLOODFILL_MASK_ONLY | (255 << 8))
        back = mask[1:-1, 1:-1] > 0
        alpha = np.where(back, 0, 255).astype(np.uint8)
        alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab, st, _ = cv2.connectedComponentsWithStats(alpha)
        if n > 1:                                   # keep real pieces (>= 0.5 % of the biggest), drop specks
            big = st[1:, 4].max()
            ok = [i + 1 for i in range(n - 1) if st[i + 1, 4] >= 0.005 * big]
            alpha = np.where(np.isin(lab, ok), 255, 0).astype(np.uint8)
        alpha = cv2.GaussianBlur(alpha, (3, 3), 0)
        rgba = np.dstack([bgr, alpha])
    ys, xs = np.where(rgba[..., 3] > 20)
    return rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
