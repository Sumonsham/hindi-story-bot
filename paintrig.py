"""The painted puppet rig (owner, 14 Dec 2026: "jibonto cartoon character animation jekhane sob kichui animated as per
story demand ... purely original movement"; he chose the FREE rig).

A character is painted ONCE as a model sheet (rig_art.py: front + side, arms clear of the body, plain background).
`build()` cuts that painting into body parts along the body found by MediaPipe Pose (both arms, both legs, the body
with the head), fills the body where an arm covered it, and gives every part a fine triangle mesh whose points follow
1-3 bones each (skinning) - so an elbow or a knee BENDS (no gap, no paper hinge), the head tilts and nods on the neck,
the chest breathes, the jaw drops. The eyes blink with a painted lid, the mouth takes A/E/O/closed shapes drawn in the
character's own colours. Every frame is drawn by OpenGL (moderngl, headless EGL software renderer - CPU only, free).

A pose = bone angles (+ root position / squash). `Actor` turns the story's acts (walk, point, wave, namaste, laugh,
talk with beat gestures, shrug, surprise, fear, hands on hips, look at someone, idle breathing / weight shift / blinks)
into poses over time with anticipation, ease in / out and follow-through; a walk plants each foot (2-bone IK) and the
body moves at the feet's ground speed.
Nothing here posts anything. Switch: PAINT_RIG=0 off."""
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# MediaPipe pose ids
NOSE, LEYE, REYE, LEAR, REAR, MOUTH_L, MOUTH_R = 0, 2, 5, 7, 8, 9, 10
LSH, RSH, LEL, REL, LWR, RWR = 11, 12, 13, 14, 15, 16
LHIP, RHIP, LKN, RKN, LAN, RAN, LHEEL, RHEEL, LTOE, RTOE = 23, 24, 25, 26, 27, 28, 29, 30, 31, 32

BONES = ["root", "chest", "head", "jaw",
         "a_upper", "a_fore", "b_upper", "b_fore",          # a = the arm on the picture's left, b = right
         "l_thigh", "l_shin", "m_thigh", "m_shin"]           # l = leg on the picture's left, m = right
PARENT = {"root": None, "chest": "root", "head": "chest", "jaw": "head",
          "a_upper": "chest", "a_fore": "a_upper", "b_upper": "chest", "b_fore": "b_upper",
          "l_thigh": "root", "l_shin": "l_thigh", "m_thigh": "root", "m_shin": "m_thigh"}
BI = {b: i for i, b in enumerate(BONES)}


def on():
    return os.environ.get("PAINT_RIG", "1") != "0"


def _ss(e0, e1, x):
    t = np.clip((x - e0) / max(1e-6, e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _seg_t(p, a, b):
    """parameter of p's projection on a->b (0..1 not clipped) and the distance to the segment"""
    ab = b - a
    L2 = max(1e-6, float(ab @ ab))
    t = ((p - a) @ ab) / L2
    q = a + np.clip(t, 0, 1)[..., None] * ab
    return t, np.linalg.norm(p - q, axis=-1)


def _capsule(shape, pts, r):
    import cv2
    m = np.zeros(shape, np.uint8)
    pts = [tuple(int(round(v)) for v in p) for p in pts]
    for a, b in zip(pts[:-1], pts[1:]):
        cv2.line(m, a, b, 255, int(max(2, 2 * r)), cv2.LINE_AA)
    for p in pts:
        cv2.circle(m, p, int(max(1, r)), 255, -1, cv2.LINE_AA)
    return m > 127


def _flat_fill(rgb, hole, valid):
    """fill a hole of a flat-coloured painting with the colour of the NEAREST painted pixel (not an ink line), so a
    kurta stays one clean colour and its folds do not smear (cv2.inpaint smeared ink + background in)"""
    import cv2
    g = rgb.astype(np.float32).mean(-1)
    src = valid & ~hole & (g > 70)
    if not src.any():
        return rgb
    _, lab = cv2.distanceTransformWithLabels((~src).astype(np.uint8), cv2.DIST_L2, 5,
                                             labelType=cv2.DIST_LABEL_PIXEL)
    ys, xs = np.nonzero(src)
    table = np.zeros((lab.max() + 1, 3), np.uint8)
    # labels number the zero pixels (the sources) in scan order
    order = np.zeros_like(lab)
    order_lab = lab[ys, xs]
    table[order_lab] = rgb[ys, xs]
    out = rgb.copy()
    out[hole] = table[lab[hole]]
    sm = cv2.GaussianBlur(out, (0, 0), 1.6)
    out[hole] = sm[hole]
    return out


# ===================================================================== building a rig from one painting
def keypoints(rgba):
    """33 body points of the painted person (MediaPipe Pose via act25d's models); None when no person is found"""
    import act25d
    rgb = rgba[..., :3].astype(np.float32)
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    flat = (rgb * a + 200 * (1 - a)).astype(np.uint8)[..., ::-1]           # on light grey, BGR
    H, W = flat.shape[:2]
    pad = int(0.15 * max(H, W))                                            # room round the figure for the detector
    big = np.full((H + 2 * pad, W + 2 * pad, 3), 200, np.uint8)
    big[pad:pad + H, pad:pad + W] = flat
    ps = act25d._poses(big)
    if not ps:
        return None
    p = max(ps, key=lambda q: float(q[:, 3].mean()))
    p = p.copy()
    p[:, 0] -= pad
    p[:, 1] -= pad
    return p


def _face_points(rgba, kp):
    """eye centres + mouth corners from YuNet (better on painted faces), else from the pose points"""
    import act25d
    rgb = rgba[..., :3]
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    flat = (rgb.astype(np.float32) * a + 200 * (1 - a)).astype(np.uint8)[..., ::-1]
    try:
        f = act25d._yunet(np.ascontiguousarray(flat))
    except Exception:
        f = []
    if len(f):
        r = max(f, key=lambda q: q[2] * q[3])
        return {"eyes": [(float(r[4]), float(r[5])), (float(r[6]), float(r[7]))],
                "mouth": [(float(r[10]), float(r[11])), (float(r[12]), float(r[13]))],
                "box": [float(v) for v in r[:4]], "src": "yunet"}
    e = [tuple(map(float, kp[LEYE, :2])), tuple(map(float, kp[REYE, :2]))]
    m = [tuple(map(float, kp[MOUTH_L, :2])), tuple(map(float, kp[MOUTH_R, :2]))]
    return {"eyes": e, "mouth": m, "box": None, "src": "pose"}


class Rig:
    """one character from one painted view: layers (texture + mesh + bone weights) and the rest joints"""

    def __init__(self, rgba, view="front", name=""):
        import cv2
        self.name, self.view = name, view
        rgba = np.ascontiguousarray(rgba)
        H, W = rgba.shape[:2]
        alpha = rgba[..., 3] > 40
        ys, xs = np.nonzero(alpha)
        if len(ys) < 500:
            raise ValueError("no figure in the painting")
        self.top, self.bottom = float(ys.min()), float(ys.max())
        self.height = self.bottom - self.top
        kp = keypoints(rgba)
        if kp is None:
            raise ValueError("no body found in the painting")
        P = lambda i: kp[i, :2].astype(np.float32)        # noqa: E731
        self.kp = kp
        # picture-left / picture-right limbs (MediaPipe's 'left' is the person's left = picture right in front view)
        sh = sorted([P(LSH), P(RSH)], key=lambda v: v[0])
        el = sorted([P(LEL), P(REL)], key=lambda v: v[0])
        wr = sorted([P(LWR), P(RWR)], key=lambda v: v[0])
        hp = sorted([P(LHIP), P(RHIP)], key=lambda v: v[0])
        kn = sorted([P(LKN), P(RKN)], key=lambda v: v[0])
        an = sorted([P(LAN), P(RAN)], key=lambda v: v[0])
        if view == "side":
            # a profile: the shoulders / hips sit almost on one point - keep them so, the legs split front / back
            pass
        dist = cv2.distanceTransform(alpha.astype(np.uint8), cv2.DIST_L2, 5)

        def width_at(p, lo=4.0):
            x, y = int(np.clip(p[0], 0, W - 1)), int(np.clip(p[1], 0, H - 1))
            return max(lo, float(dist[max(0, y - 3):y + 4, max(0, x - 3):x + 4].max()))
        J = {}
        J["pelvis"] = (hp[0] + hp[1]) / 2
        J["neck"] = (sh[0] + sh[1]) / 2
        nose = P(NOSE)
        J["headpivot"] = J["neck"] + 0.35 * (nose - J["neck"])
        J["nose"] = nose
        for k, s in (("a", 0), ("b", 1)):
            J[k + "_sh"], J[k + "_el"], J[k + "_wr"] = sh[s], el[s], wr[s]
            fore = wr[s] - el[s]
            J[k + "_tip"] = wr[s] + 0.6 * fore                 # the hand beyond the wrist
        for k, s in (("l", 0), ("m", 1)):
            J[k + "_hip"], J[k + "_kn"], J[k + "_an"] = hp[s], kn[s], an[s]
            J[k + "_toe"] = np.array([an[s][0], self.bottom], np.float32)
        self.J = J
        arm_r = {k: 0.62 * max(width_at(J[k + "_el"], 0.022 * self.height), width_at(J[k + "_wr"], 0.02 * self.height),
                               0.03 * self.height) for k in "ab"}
        arm_r = {k: min(v, 0.065 * self.height) for k, v in arm_r.items()}
        if view == "side":     # a 3/4 view: the arm lies on the body's silhouette, its width cannot be measured
            arm_r = {k: 0.042 * self.height for k in arm_r}
        self.arm_r = arm_r
        yy, xx = np.mgrid[0:H, 0:W]
        rgb = rgba[..., :3].copy()
        # the painted floor shadow under the feet is not the person (grey, low colour, below the ankles)
        hsv = cv2.cvtColor(np.ascontiguousarray(rgb[..., ::-1]), cv2.COLOR_BGR2HSV)
        ank = float(max(J["l_an"][1], J["m_an"][1]))
        shadow = alpha & (yy > ank) & (hsv[..., 1] < 22) & (hsv[..., 2] > 70) & (hsv[..., 2] < 215)
        alpha = alpha & ~shadow
        soft = np.where(shadow, 0, cv2.GaussianBlur(rgba[..., 3].astype(np.float32), (3, 3), 0))
        ys, xs = np.nonzero(alpha)
        self.bottom = float(ys.max())
        self.height = self.bottom - self.top
        neck_y = float(J["neck"][1])
        hip_y = float(min(J["l_hip"][1], J["m_hip"][1]))
        self.hip_y = hip_y
        hem = hip_y + 0.06 * self.height
        # the body (with the dhoti / long coat) goes down to the knees; the lower legs + feet are their own parts
        # (a dhoti cut in two at the hips broke apart in the walk - 14 Dec 2026)
        self.knee_y = cut_y = float(min(J["l_kn"][1], J["m_kn"][1])) + 0.01 * self.height
        # ---- who owns each painted pixel: the nearest of arm a / arm b / the torso (a polygon inside the body)
        inset = {k: 0.55 * arm_r[k] for k in "ab"}
        sa = J["a_sh"] + np.array([inset["a"], 0.0])
        sb = J["b_sh"] - np.array([inset["b"], 0.0])
        poly = np.array([sa, sb, J["m_hip"] + np.array([-0.2 * inset["b"], 0]),
                         J["l_hip"] + np.array([0.2 * inset["a"], 0])], np.float32)
        P = np.zeros((H, W), np.uint8)
        cv2.fillConvexPoly(P, poly.astype(np.int32), 255)
        dP = cv2.distanceTransform((P == 0).astype(np.uint8), cv2.DIST_L2, 5)
        pix = np.stack([xx[alpha], yy[alpha]], -1).astype(np.float32)
        d = {}
        for k in "ab":
            ch = [J[k + "_sh"], J[k + "_el"], J[k + "_wr"], J[k + "_tip"]]
            dd = np.full(len(pix), 1e9, np.float32)
            for p0, p1 in zip(ch[:-1], ch[1:]):
                _, ds = _seg_t(pix, p0, p1)
                dd = np.minimum(dd, ds)
            # beyond the hand tip the hand may go on a little (fingers)
            d[k] = dd
        dp = dP[alpha]
        lab = np.zeros(len(pix), np.uint8)                   # 0 body/legs, 1 arm a, 2 arm b
        py = pix[:, 1]
        for i_, k in ((1, "a"), (2, "b")):
            o = d["b" if k == "a" else "a"]
            reach = 1.15 if view == "side" else 2.4
            own = (d[k] < dp + 0.15 * arm_r[k]) & (d[k] < o) & (d[k] < reach * arm_r[k]) & \
                (py > neck_y - 0.02 * self.height)
            lab[own] = i_
        arm_masks = {}
        for i_, k in ((1, "a"), (2, "b")):
            m = np.zeros((H, W), bool)
            m[yy[alpha][lab == i_], xx[alpha][lab == i_]] = True
            m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0
            n, cc, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
            if n > 1:                                         # keep the piece that holds the elbow + wrist
                keep = np.zeros(n, bool)
                for q in (J[k + "_el"], J[k + "_wr"]):
                    x_, y_ = int(np.clip(q[0], 0, W - 1)), int(np.clip(q[1], 0, H - 1))
                    if cc[y_, x_] > 0:
                        keep[cc[y_, x_]] = True
                if not keep.any():
                    keep[1 + int(np.argmax(st[1:, 4]))] = True
                m = keep[cc] & (cc > 0)
            arm_masks[k] = m & alpha
        rest0 = (alpha & ~(arm_masks["a"] | arm_masks["b"])).astype(np.uint8)
        n, cc, st, cen = cv2.connectedComponentsWithStats(rest0, connectivity=4)
        if n > 2:
            main_ = 1 + int(np.argmax(st[1:, 4]))
            for c_ in range(1, n):
                if c_ == main_:
                    continue
                q = cen[c_]
                k = min("ab", key=lambda k_: float(np.linalg.norm(q - J[k_ + "_wr"])))
                arm_masks[k] |= cc == c_
        # the line between arm and body belongs to the arm (front part): a few pixels more for the arm layer
        ext = {k: (cv2.dilate(arm_masks[k].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & alpha for k in "ab"}
        arms_ext = ext["a"] | ext["b"]
        # ---- the body (+ head): the rest above the hem; where an arm lay ON the torso, the torso is filled in
        rest = alpha & ~arms_ext
        torso_zone = rest & (yy > neck_y - 0.01 * self.height) & (yy < cut_y)
        hull = np.zeros((H, W), np.uint8)
        pts_ = np.stack(np.nonzero(torso_zone)[::-1], -1).astype(np.int32)
        if len(pts_) > 10:
            cv2.fillConvexPoly(hull, cv2.convexHull(pts_), 255)
        covered = arms_ext & (hull > 0) & (yy < cut_y)
        body_m = (rest & (yy < cut_y + 0.03 * self.height)) | covered
        body_m = cv2.morphologyEx(body_m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
        hole = (covered | (cv2.dilate(covered.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & body_m)
        rgb_body = rgb
        if hole.any():
            filled = _flat_fill(rgb, hole, alpha & ~arms_ext)
            rgb_body = np.where(hole[..., None], filled, rgb).copy()
            # the torso's own outline where the arm hid it
            er = cv2.erode(body_m.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            edge = body_m & ~er & (cv2.dilate(covered.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
            dark = rgb[(rgb.astype(np.float32).mean(-1) < 60) & alpha]
            line = np.median(dark, 0) if len(dark) > 30 else np.array([40, 28, 24])
            rgb_body[edge] = line.astype(np.uint8)
        # ---- the legs: below the hips, split down the middle; the part under the kurta is filled from below
        mid = float(J["pelvis"][0])
        legs_all = alpha & ~arms_ext & (yy > cut_y - 0.05 * self.height)
        leg_masks = {}
        ov = (0.03 if view == "side" else 0.012) * self.height
        leg_masks["l"] = legs_all & (xx <= mid + ov)
        leg_masks["m"] = legs_all & (xx >= mid - ov)
        leg_rgb = rgb
        self.rgb = rgb
        self.layers = []
        if view == "side":
            ord_ = ["leg_m", "arm_b", "body", "leg_l", "arm_a"]
        else:
            ord_ = ["leg_l", "leg_m", "body", "arm_a", "arm_b"]
        spec = {"leg_l": (leg_rgb, leg_masks["l"], "leg", "l"), "leg_m": (leg_rgb, leg_masks["m"], "leg", "m"),
                "body": (rgb_body, body_m, "body", None),
                "arm_a": (rgb, ext["a"], "arm", "a"), "arm_b": (rgb, ext["b"], "arm", "b")}
        for nm in ord_:
            img, m, kind, side = spec[nm]
            if m.sum() < 50:
                continue
            a_ = np.where(m, soft, 0).astype(np.float32)
            if kind == "body":
                a_ = np.where(covered, 255.0, a_)
            tex = np.dstack([img, np.clip(a_, 0, 255)]).astype(np.uint8)
            self.layers.append(self._mesh(nm, kind, side, tex, m))
        # the model sheet's arms are spread (A-pose, for a clean cut); a pose angle of 0 = the arm HANGING relaxed a
        # little away from the body, so the sheet's own spread is taken out here
        self.rest_off = {}
        for k, out_ in (("a", -1.0), ("b", 1.0)):
            S_, E_ = J[k + "_sh"], J[k + "_el"]
            hang = math.atan2(1.0, out_ * math.tan(math.radians(9)))      # straight down, 9 deg outward
            self.rest_off[k + "_upper"] = (hang - math.atan2(E_[1] - S_[1], E_[0] - S_[0]))
            self.rest_off[k + "_upper"] = (self.rest_off[k + "_upper"] + math.pi) % (2 * math.pi) - math.pi
            fw, up = J[k + "_wr"] - E_, E_ - S_
            bend = math.atan2(fw[1], fw[0]) - math.atan2(up[1], up[0])
            bend = (bend + math.pi) % (2 * math.pi) - math.pi
            self.rest_off[k + "_fore"] = -bend + out_ * -0.08           # a relaxed small bend forward
        self.face = _face_points(rgba, kp)
        self.skin = self._skin_colour()
        self.line = self._line_colour()
        self.sprites = {}
        try:
            self._face_sprites()
        except Exception:
            self.sprites = {}

    # ----------------------------------------------------------------- meshes + weights
    def _mesh(self, nm, kind, side, tex, mask):
        import cv2
        H, W = mask.shape
        ys, xs = np.nonzero(mask)
        x0, x1, y0, y1 = max(0, xs.min() - 3), min(W, xs.max() + 4), max(0, ys.min() - 3), min(H, ys.max() + 4)
        step = max(5, int(self.height / 90))
        gx = np.arange(x0, x1 + step, step, dtype=np.float32)
        gy = np.arange(y0, y1 + step, step, dtype=np.float32)
        nx, ny = len(gx), len(gy)
        X, Y = np.meshgrid(gx, gy)
        dm = cv2.dilate(mask.astype(np.uint8), np.ones((2 * step + 1,) * 2, np.uint8)) > 0
        ins = dm[np.clip(Y, 0, H - 1).astype(int), np.clip(X, 0, W - 1).astype(int)]
        idx = -np.ones((ny, nx), np.int64)
        idx[ins] = np.arange(int(ins.sum()))
        tris = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a, b, c, d = idx[j, i], idx[j, i + 1], idx[j + 1, i], idx[j + 1, i + 1]
                if a >= 0 and b >= 0 and c >= 0:
                    tris.append((a, b, c))
                if b >= 0 and d >= 0 and c >= 0:
                    tris.append((b, d, c))
        V = np.stack([X[ins], Y[ins]], -1).astype(np.float32)
        Wt = self._weights(kind, side, V)
        # texture = the part's own picture (its rectangle) - uv in the whole picture's coordinates
        return {"name": nm, "kind": kind, "side": side, "tex": tex, "V": V, "T": np.array(tris, np.int32), "W": Wt}

    def _weights(self, kind, side, V):
        J = self.J
        n = len(V)
        Wt = np.zeros((n, len(BONES)), np.float32)
        h = self.height
        if kind == "arm":
            S, E, Wr, T = J[side + "_sh"], J[side + "_el"], J[side + "_wr"], J[side + "_tip"]
            t1, d1 = _seg_t(V, S, E)
            t2, d2 = _seg_t(V, E, Wr)
            L1 = float(np.linalg.norm(E - S))
            # position along the chain: <1 upper arm, >1 forearm; blend round the elbow
            u = np.where(d1 <= d2, np.clip(t1, -1, 1.2), 1.0 + np.clip(t2, -0.2, 2))
            band = max(0.08, 0.55 * self.arm_r[side] / max(1.0, L1))
            f = _ss(1.0 - band, 1.0 + band, u)
            up = 1.0 - f
            ch = 1.0 - _ss(0.0, 0.22, u)                      # the shoulder cap stays with the chest
            Wt[:, BI["chest"]] = ch
            Wt[:, BI[side + "_upper"]] = up * (1 - ch)
            Wt[:, BI[side + "_fore"]] = f * (1 - ch)
        elif kind == "leg":
            y = V[:, 1]
            ky = self.knee_y
            shin = _ss(ky - 0.03 * h, ky + 0.06 * h, y)
            Wt[:, BI[side + "_thigh"]] = 1 - shin
            Wt[:, BI[side + "_shin"]] = shin
        else:   # body + head (+ jaw)
            y = V[:, 1]
            neck_y = float(J["neck"][1])
            chin_y = neck_y - 0.02 * h
            head = _ss(chin_y + 0.03 * h, chin_y - 0.04 * h, y)          # above the chin -> head
            waist = float(J["pelvis"][1]) - 0.12 * h
            chest = _ss(waist + 0.08 * h, waist - 0.08 * h, y) * (1 - head)
            root = 1.0 - head - chest
            Wt[:, BI["root"]] = root
            Wt[:, BI["chest"]] = chest
            Wt[:, BI["head"]] = head
            mid = float(J["pelvis"][0])
            v = 0.95 * _ss(self.hip_y - 0.02 * h, self.knee_y, y)
            side_m = _ss(mid - 0.05 * h, mid + 0.05 * h, V[:, 0])
            Wt[:, BI["root"]] = root * (1 - v)
            Wt[:, BI["l_thigh"]] = root * v * (1 - side_m)
            Wt[:, BI["m_thigh"]] = root * v * side_m
            # the jaw: below the mouth line inside the face
            m = getattr(self, "face", None)
            mouth = None
            if m is None:
                kp = self.kp
                mouth = (kp[MOUTH_L, :2] + kp[MOUTH_R, :2]) / 2
                mw = float(np.linalg.norm(kp[MOUTH_L, :2] - kp[MOUTH_R, :2]))
            if mouth is not None:
                fw = max(mw * 2.2, 0.08 * h)
                dx = np.abs(V[:, 0] - mouth[0]) / fw
                jy = _ss(mouth[1] - 0.004 * h, mouth[1] + 0.012 * h, y) * _ss(neck_y + 0.01 * h, neck_y - 0.03 * h, y)
                jaw = np.clip(jy * (1 - _ss(0.45, 0.8, dx)), 0, 1) * head
                Wt[:, BI["head"]] -= jaw
                Wt[:, BI["jaw"]] = jaw
        s = Wt.sum(1, keepdims=True)
        Wt = np.where(s > 1e-6, Wt / np.maximum(s, 1e-6), 0)
        Wt[s[:, 0] <= 1e-6, BI["root"]] = 1.0
        return Wt

    def _skin_colour(self):
        e = np.array(self.face["eyes"], np.float32)
        c = e.mean(0)
        d = float(np.linalg.norm(e[0] - e[1])) or 0.05 * self.height
        x, y = int(c[0]), int(c[1] + 0.55 * d)                     # the cheek between eyes and mouth
        x = int(np.clip(x, 0, self.rgb.shape[1] - 1))
        y = int(np.clip(y, 0, self.rgb.shape[0] - 1))
        pts = []
        for ex, ey in e:
            for dy in (0.45, 0.55):
                xx, yy = int(ex), int(ey + dy * d)
                if 0 <= yy < self.rgb.shape[0] and 0 <= xx < self.rgb.shape[1]:
                    pts.append(self.rgb[yy, xx])
        return np.median(np.array(pts or [self.rgb[y, x]]), 0).astype(np.float32)

    def _line_colour(self):
        g = self.rgb.astype(np.float32).mean(-1)
        a = self.layers[0]["tex"][..., 3] if self.layers else None
        dark = self.rgb[(g < 60)]
        return np.median(dark, 0).astype(np.float32) if len(dark) > 30 else np.array([40, 28, 24], np.float32)

    # ----------------------------------------------------------------- the face: eyelids + mouth shapes
    def _sprite(self, name, img, bone="head"):
        import cv2
        m = img[..., 3] > 8
        if m.sum() < 10:
            return
        L = self._mesh(name, "sprite", None, img, m)
        Wt = np.zeros_like(L["W"])
        Wt[:, BI[bone]] = 1.0
        L["W"] = Wt
        self.sprites[name] = L

    def _face_sprites(self):
        import cv2
        H, W = self.rgb.shape[:2]
        e = np.array(self.face["eyes"], np.float32)
        d = float(np.linalg.norm(e[0] - e[1]))
        if d < 8:
            return
        skin = tuple(int(v) for v in self.skin)
        line = tuple(int(v) for v in self.line)
        # eyelids: the painted eye is covered from the top by a skin-coloured lid with a lash line on its edge
        rx, ry = 0.25 * d, 0.2 * d
        for name, frac in (("lid_half", 0.55), ("lid_closed", 1.0)):
            img = np.zeros((H, W, 4), np.uint8)
            for (ex, ey) in e:
                cx, cy = int(ex), int(ey)
                top = int(cy - ry * 1.15)
                bot = int(cy - ry + 2 * ry * frac)
                m = np.zeros((H, W), np.uint8)
                cv2.ellipse(m, (cx, cy), (int(rx * 1.12), int(ry * 1.2)), 0, 0, 360, 255, -1, cv2.LINE_AA)
                m[:max(0, top)] = 0
                m[bot + 1:] = 0
                img[m > 0, :3] = skin
                img[..., 3] = np.maximum(img[..., 3], m)
                # the lash line along the lid's edge (a curve)
                th = max(2, int(0.035 * d))
                if frac >= 1.0:
                    cv2.ellipse(img, (cx, bot - int(0.25 * ry)), (int(rx * 1.0), int(0.3 * ry)), 0, 10, 170,
                                (*line, 255), th, cv2.LINE_AA)
                else:
                    cv2.ellipse(img, (cx, bot - int(0.15 * ry)), (int(rx * 0.95), int(0.18 * ry)), 0, 0, 180,
                                (*line, 255), th, cv2.LINE_AA)
            self._sprite(name, img)
        # mouth shapes, drawn in the character's own line colour; the top of the mouth sits on the mouth line
        mth = np.array(self.face["mouth"], np.float32)
        mc = mth.mean(0)
        mw = max(float(np.linalg.norm(mth[0] - mth[1])), 0.32 * d)
        inside, tongue, teeth = (70, 24, 26), (205, 100, 100), (250, 248, 240)
        th = max(2, int(0.045 * mw))
        shapes = {"small": (0.42, 0.16, "e"), "A": (0.62, 0.38, "e"), "E": (0.78, 0.2, "e"), "O": (0.36, 0.36, "e"),
                  "laugh": (0.9, 0.5, "d"), "wide": (0.85, 0.3, "d")}
        for name, (w_, h_, kind) in shapes.items():
            img = np.zeros((H, W, 4), np.uint8)
            ax, ay = int(w_ * mw / 2), int(h_ * mw / 2)
            cx, cy = int(mc[0]), int(mc[1] + ay * 0.55)
            m = np.zeros((H, W), np.uint8)
            if kind == "d":     # a 'D' laugh: flat top, round bottom
                cv2.ellipse(m, (cx, cy - ay // 2), (ax, int(ay * 1.4)), 0, 0, 180, 255, -1, cv2.LINE_AA)
            else:
                cv2.ellipse(m, (cx, cy), (ax, ay), 0, 0, 360, 255, -1, cv2.LINE_AA)
            img[m > 0, :3] = inside
            img[..., 3] = m
            ys, xs = np.nonzero(m)
            if len(ys):
                y0, y1 = ys.min(), ys.max()
                tm = m.copy()
                tm[: int(y0 + 0.62 * (y1 - y0))] = 0
                img[tm > 0, :3] = tongue
                if h_ >= 0.2:
                    tt = m.copy()
                    tt[int(y0 + 0.2 * (y1 - y0)):] = 0
                    img[tt > 0, :3] = teeth
            cnt, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(img, cnt, -1, (*line, 255), th, cv2.LINE_AA)
            self._sprite("mouth_" + name, img, "jaw" if kind == "e" else "head")

    # ----------------------------------------------------------------- poses
    def joints_rest(self):
        J = self.J
        piv = {"root": J["pelvis"], "chest": np.array([J["pelvis"][0], J["pelvis"][1] - 0.12 * self.height]),
               "head": J["headpivot"] * 0 + np.array([J["neck"][0], J["neck"][1] - 0.01 * self.height]),
               "jaw": (self.kp[MOUTH_L, :2] + self.kp[MOUTH_R, :2]) / 2 + np.array([0, -0.01 * self.height]),
               "a_upper": J["a_sh"], "a_fore": J["a_el"], "b_upper": J["b_sh"], "b_fore": J["b_el"],
               "l_thigh": np.array([J["l_hip"][0], self.hip_y]), "l_shin": J["l_kn"],
               "m_thigh": np.array([J["m_hip"][0], self.hip_y]), "m_shin": J["m_kn"]}
        return {k: np.asarray(v, np.float32) for k, v in piv.items()}


def _aff(tx=0.0, ty=0.0, a=0.0, sx=1.0, sy=1.0):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c * sx, -s * sy, tx], [s * sx, c * sy, ty], [0, 0, 1]], np.float64)


def pose_matrices(rig, pose):
    """bone world matrices (picture coordinates of the model sheet) from a pose dict:
    angles in radians per bone (+ 'jaw_open' 0..1 handled as a drop), root: 'x','y' offset, 'sq' squash"""
    piv = rig.joints_rest()
    M = {}
    off = getattr(rig, "rest_off", {}) if not pose.get("_raw") else {}
    for b in BONES:
        p = piv[b]
        a = float(pose.get(b, 0.0)) + off.get(b, 0.0)
        if b == "root":
            sq = float(pose.get("sq", 0.0))
            foot = np.array([p[0], rig.bottom])
            L = _aff(foot[0] + pose.get("x", 0.0), foot[1] + pose.get("y", 0.0)) @ _aff(a=a, sx=1 + 0.5 * sq,
                                                                                    sy=1 - sq) @ _aff(-foot[0], -foot[1])
        elif b == "jaw":
            L = _aff(0, float(pose.get("jaw_open", 0.0)) * 0.018 * rig.height)
        elif b == "chest":
            br = float(pose.get("breath", 0.0))
            L = _aff(p[0], p[1]) @ _aff(a=a, sx=1 + 0.006 * br, sy=1 + 0.012 * br) @ _aff(-p[0], -p[1])
        elif b == "head":
            nod = float(pose.get("head_nod", 0.0))
            L = _aff(p[0], p[1]) @ _aff(a=a) @ _aff(0, nod * 0.09 * rig.height, 0, 1.0, 1.0 - 0.2 * nod) @ \
                _aff(-p[0], -p[1])
        else:
            L = _aff(p[0], p[1]) @ _aff(a=a) @ _aff(-p[0], -p[1])
        par = PARENT[b]
        M[b] = (M[par] @ L) if par else L
    return M


def world_point(rig, M, bone, p):
    v = M[bone] @ np.array([p[0], p[1], 1.0])
    return v[:2]


# ===================================================================== OpenGL drawing
_VS = """
#version 330
in vec2 pos; in vec2 uv; in vec4 bw0; in vec4 bw1; in vec4 bw2;
uniform mat3 B[12];
uniform mat3 view;
uniform vec2 size;
out vec2 v_uv;
void main(){
  vec3 p = vec3(pos,1.0);
  vec3 q = bw0.x*(B[0]*p)+bw0.y*(B[1]*p)+bw0.z*(B[2]*p)+bw0.w*(B[3]*p)
         + bw1.x*(B[4]*p)+bw1.y*(B[5]*p)+bw1.z*(B[6]*p)+bw1.w*(B[7]*p)
         + bw2.x*(B[8]*p)+bw2.y*(B[9]*p)+bw2.z*(B[10]*p)+bw2.w*(B[11]*p);
  vec3 s = view * vec3(q.xy,1.0);
  gl_Position = vec4(s.x/size.x*2.0-1.0, 1.0-s.y/size.y*2.0, 0.0, 1.0);
  v_uv = uv;
}"""
_FS = """
#version 330
uniform sampler2D tex; uniform vec4 tint; uniform float op;
in vec2 v_uv; out vec4 col;
void main(){ vec4 c = texture(tex, v_uv); c.rgb *= c.a; c.rgb = mix(c.rgb, tint.rgb*c.a, tint.a); col = c*op; }"""
_BVS = """
#version 330
in vec2 pos; in vec2 uv; uniform mat3 view; uniform vec2 size; out vec2 v_uv;
void main(){ vec3 s = view*vec3(pos,1.0); gl_Position=vec4(s.x/size.x*2.0-1.0,1.0-s.y/size.y*2.0,0.0,1.0); v_uv=uv; }"""
_BFS = """
#version 330
uniform sampler2D tex; uniform float op; in vec2 v_uv; out vec4 col;
void main(){ vec4 c = texture(tex, v_uv); c.rgb *= c.a; col = c*op; }"""


class Renderer:
    """draws rigs (+ a background picture, + extra RGBA sprites) into one frame with OpenGL (headless EGL)"""

    def __init__(self, W, H):
        import moderngl
        self.W, self.H = W, H
        try:
            self.ctx = moderngl.create_standalone_context(backend="egl")
        except Exception:
            self.ctx = moderngl.create_standalone_context()
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = (moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
        self.prog = self.ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        self.bprog = self.ctx.program(vertex_shader=_BVS, fragment_shader=_BFS)
        self.fbo = self.ctx.simple_framebuffer((W, H), components=4)
        self._cache = {}

    def _tex(self, key, rgba):
        t = self._cache.get(key)
        if t is None:
            import moderngl
            t = self.ctx.texture((rgba.shape[1], rgba.shape[0]), 4, np.ascontiguousarray(rgba).tobytes())
            t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            t.build_mipmaps()
            self._cache[key] = t
        return t

    def _layer_vao(self, rig, L):
        key = ("vao", id(rig), L["name"])
        v = self._cache.get(key)
        if v is None:
            h, w = L["tex"].shape[:2]
            uv = L["V"] / np.array([w, h], np.float32)
            Wt = np.zeros((len(L["V"]), 12), np.float32)
            Wt[:, :L["W"].shape[1]] = L["W"]
            data = np.hstack([L["V"], uv, Wt]).astype("f4")
            vbo = self.ctx.buffer(data.tobytes())
            ibo = self.ctx.buffer(L["T"].astype("i4").tobytes())
            v = self.ctx.vertex_array(self.prog, [(vbo, "2f 2f 4f 4f 4f", "pos", "uv", "bw0", "bw1", "bw2")], ibo)
            self._cache[key] = v
        return v

    def clear(self, rgb=(0, 0, 0)):
        self.fbo.use()
        self.fbo.clear(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1.0)

    def picture(self, key, rgba, view, w=None, h=None, op=1.0, dynamic=False):
        """a whole picture (background, prop, mouth sprite) drawn with the view matrix (picture px -> frame px)"""
        h_, w_ = rgba.shape[:2]
        w, h = w or w_, h or h_
        quad = np.array([[0, 0, 0, 0], [w, 0, 1, 0], [0, h, 0, 1], [w, h, 1, 1]], "f4")
        k = ("bq", key, w, h)
        vao = self._cache.get(k)
        if vao is None:
            vao = self.ctx.vertex_array(self.bprog, [(self.ctx.buffer(quad.tobytes()), "2f 2f", "pos", "uv")])
            self._cache[k] = vao
        tx = self._tex(("t", key), rgba)
        if dynamic:
            tx.write(np.ascontiguousarray(rgba).tobytes())
            tx.build_mipmaps()
        tx.use(0)
        self.bprog["view"].write(np.asarray(view, "f4").T.tobytes())
        self.bprog["size"].value = (self.W, self.H)
        self.bprog["op"].value = float(op)
        vao.render(mode=self.ctx.TRIANGLE_STRIP if hasattr(self.ctx, "TRIANGLE_STRIP") else 5)

    def rig(self, rig, M, view, op=1.0, tint=(0, 0, 0, 0), order=None, skip=(), sprites=()):
        mats = np.zeros((12, 3, 3), "f4")
        for b in BONES:
            mats[BI[b]] = M[b]
        self.prog["B"].write(np.ascontiguousarray(mats.transpose(0, 2, 1)).tobytes())
        self.prog["view"].write(np.asarray(view, "f4").T.tobytes())
        self.prog["size"].value = (self.W, self.H)
        self.prog["op"].value = float(op)
        self.prog["tint"].value = tuple(tint)
        layers = rig.layers if order is None else [L for n in order for L in rig.layers if L["name"] == n]
        for L in layers + [rig.sprites[n] for n in sprites if n in rig.sprites]:
            if L["name"] in skip:
                continue
            if L["name"] == "body":
                pass
            self._tex(("rig", id(rig), L["name"]), L["tex"]).use(0)
            if False and L["kind"] == "arm":             # (off: it fell on the sky too) a soft shadow of the arm on the body (it reads as in front)
                off = np.asarray(view, np.float64) @ np.array([[1, 0, 0.006 * rig.height], [0, 1, 0.008 * rig.height],
                                                               [0, 0, 1]])
                self.prog["view"].write(np.asarray(off, "f4").T.tobytes())
                self.prog["tint"].value = (0.15, 0.08, 0.05, 1.0)
                self.prog["op"].value = 0.28 * float(op)
                self._layer_vao(rig, L).render()
                self.prog["view"].write(np.asarray(view, "f4").T.tobytes())
                self.prog["tint"].value = tuple(tint)
                self.prog["op"].value = float(op)
            self._layer_vao(rig, L).render()

    def read(self):
        raw = self.fbo.read(components=3)
        return np.frombuffer(raw, np.uint8).reshape(self.H, self.W, 3)[::-1]
