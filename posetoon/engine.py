"""Pose-swap cut-out show: complete illustrated poses (the owner's own art) are swapped by what the person does -
walk cycle, talk gestures, laugh, think - with breathing, sway, shadows, a moving camera and a living background."""
import glob, json, math, os, subprocess
import cv2, numpy as np
from .cutout import cut

IW, IH = 1600, 900          # internal canvas; the camera crops + scales it to the output size


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


class Actor:
    def __init__(self, name, files, spec, height, flip_default=False):
        self.name, self.spec = name, spec
        raw = {i: cut(f) for i, f in enumerate(files)}
        stand_h = np.median([raw[i].shape[0] for i in spec["stand"]])
        self.k = height / stand_h
        self.sp = {}
        for i, c in raw.items():
            if i in sum([spec.get(k, []) for k in ("stand", "talk", "walk", "laugh", "react", "think")], []):
                s = cv2.resize(c, (max(1, int(c.shape[1] * self.k)), max(1, int(c.shape[0] * self.k))), interpolation=cv2.INTER_AREA)
                self.sp[i] = s
        self.walk = self._cycle(spec["walk"])
        self.t0 = 0.0
        self.mouths = None                  # (grid sprites, {pose id: (cx, cy, w) in ORIGINAL sprite px})
        self._mc = {}

    def set_mouths(self, sprites, boxes):
        self.mouths = (sprites, boxes)

    def talk_sprite(self, pid, shape):
        """the pose with a grid mouth painted on it (cached); the plain pose when it has no mouth box"""
        if self.mouths is None or pid not in self.mouths[1] or shape is None:
            return self.sp[pid]
        key = (pid, shape)
        if key not in self._mc:
            from .mouths import paint
            cx, cy, w = [v * self.k for v in self.mouths[1][pid]]
            self._mc[key] = paint(self.sp[pid], self.mouths[0], shape, cx, cy, w)
        return self._mc[key]

    def _cycle(self, ids):
        """order the walk poses into a loop: nearest silhouette next (feet / arms change a little each step)"""
        def sil(i):
            a = self.sp[i][..., 3]
            h, w = a.shape
            can = np.zeros((300, 300), np.uint8)
            r = cv2.resize(a, (int(w * 300 / h), 300))
            x0 = max(0, 150 - r.shape[1] // 2)
            can[:, x0:x0 + r.shape[1]] = r[:, :300 - x0]
            return can.astype(np.float32) / 255
        S = {i: sil(i) for i in ids}
        order = [ids[0]]
        left = set(ids[1:])
        while left:
            c = order[-1]
            nxt = min(left, key=lambda j: np.abs(S[c] - S[j]).sum())
            order.append(nxt)
            left.discard(nxt)
        return order


def blit(frame, spr, cx, by, alpha=1.0, flip=False, scale=1.0, rot=0.0):
    """sprite (RGBA, feet at its bottom centre) onto frame (BGR float) - feet at (cx, by)"""
    if flip:
        spr = spr[:, ::-1]
    if scale != 1.0 or rot:
        h, w = spr.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h), rot, scale)       # about the feet
        pad = int(0.15 * max(h, w))
        spr = cv2.copyMakeBorder(spr, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
        M = cv2.getRotationMatrix2D((w / 2 + pad, h + pad), rot, scale)
        spr = cv2.warpAffine(spr, M, (spr.shape[1], spr.shape[0]), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        h2, w2 = spr.shape[:2]
        x0, y0 = int(cx - (w / 2 + pad)), int(by - (h + pad))
    else:
        h2, w2 = spr.shape[:2]
        x0, y0 = int(cx - w2 / 2), int(by - h2)
    H, W = frame.shape[:2]
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w2), min(H, y0 + h2)
    if xa >= xb or ya >= yb:
        return
    s = spr[ya - y0:yb - y0, xa - x0:xb - x0]
    a = (s[..., 3:4].astype(np.float32) / 255.0) * alpha
    frame[ya:yb, xa:xb] = frame[ya:yb, xa:xb] * (1 - a) + s[..., :3].astype(np.float32) * a


def shadow(frame, cx, by, w, alpha=0.35):
    ov = np.zeros(frame.shape[:2], np.float32)
    cv2.ellipse(ov, (int(cx), int(by)), (int(w), int(w * 0.13)), 0, 0, 360, 1.0, -1)
    ov = cv2.GaussianBlur(ov, (0, 0), 9) * alpha
    frame *= (1 - ov[..., None])


class Show:
    def __init__(self, bg_path, fps=24, out=(1280, 720)):
        bg = cv2.imread(bg_path)
        h, w = bg.shape[:2]
        k = max(IW * 1.12 / w, IH * 1.12 / h)                      # a margin for the slow push-in / drift
        self.bg = cv2.resize(bg, (int(w * k), int(h * k)), interpolation=cv2.INTER_CUBIC)
        self.fps, self.out = fps, out
        self.actors = {}
        self.cues = []                                             # (name, t0, t1, kind, data)
        self.cam = []                                              # (t, cx, zoom)
        self.caps = []
        self.floor = int(IH * 0.93)
        self.voices = []                                           # (name, t0, Voice)

    def add(self, a):
        self.actors[a.name] = a

    # ---- what an actor does at time t -> (pose id, x, flip, bob, scale, rot)
    def state(self, name, t):
        a = self.actors[name]
        sp = a.spec
        last = None
        for (n, t0, t1, kind, d) in self.cues:
            if n != name or t < t0:
                continue
            last = (t0, t1, kind, d)
            if t <= t1:
                break
        if last is None:
            return sp["stand"][0], sp["x0"], False, 0, 1, 0, 1.0, None
        t0, t1, kind, d = last
        tt = t - t0
        breath = 1 + 0.008 * math.sin(t * 2 * math.pi * 0.27 + hash(name) % 7)
        sway = 0.5 * math.sin(t * 2 * math.pi * 0.19 + hash(name) % 5)
        if kind == "walk":
            x0, x1 = d["x0"], d["x1"]
            u = ease(min(tt / max(t1 - t0, 1e-3), 1.0)) if d.get("ease", True) else min(tt / (t1 - t0), 1)
            x = x0 + (x1 - x0) * u
            if t > t1:
                x = x1
                return d.get("end", sp["stand"][0]), x, d.get("flip", False), 0, breath, sway, 1.0, None
            idx = int(tt * d.get("rate", 7.0)) % len(a.walk)
            bob = -abs(math.sin(tt * d.get("rate", 7.0) * math.pi / len(a.walk) * 2)) * 9
            return a.walk[idx], x, x1 < x0, bob, 1.0, 0.0, 1.0, None
        if kind in ("stand", "talk", "laugh", "pose"):
            seq = d["poses"]
            hold = d.get("hold", 1.6)
            i = int(tt / hold) % len(seq)
            frac = (tt - int(tt / hold) * hold) / hold
            nxt = seq[(i + 1) % len(seq)] if (frac > 1 - 0.04 and len(seq) > 1 and kind != "pose") else None
            mix = (frac - (1 - 0.04)) / 0.04 if nxt is not None else 0
            lb = 0
            if kind == "laugh":
                lb = -abs(math.sin(tt * 9.0)) * 7
            if kind == "talk":
                lb = -abs(math.sin(tt * 5.3)) * 2.2          # a small nod on the voice's beats
            return seq[i], d.get("x", sp["x0"]), d.get("flip", False), lb, breath, sway, mix, nxt
        return sp["stand"][0], sp["x0"], False, 0, breath, sway, 1.0, None

    def mouth_shape(self, name, t):
        """the grid mouth for a speaking actor at time t (None = no voice then: the painted mouth stays)"""
        for (n, t0, v) in self.voices:
            if n == name and t0 <= t <= t0 + v.dur + 0.15:
                return v.shape(t - t0)
        return None

    def camera(self, t):
        c = self.cam
        if t <= c[0][0]:
            return c[0][1], c[0][2]
        for (a, b) in zip(c, c[1:]):
            if a[0] <= t <= b[0]:
                u = ease((t - a[0]) / max(b[0] - a[0], 1e-3))
                return a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u
        return c[-1][1], c[-1][2]

    def frame(self, t, dur):
        # living background: a slow push-in + a tiny breeze drift
        bh, bw = self.bg.shape[:2]
        z = 1.0 + 0.05 * (t / dur)
        cw, ch = IW / z * 1.0, IH / z * 1.0
        ox = (bw - cw) / 2 + 12 * math.sin(t * 0.35)
        oy = (bh - ch) / 2 + 5 * math.sin(t * 0.27)
        M = np.float32([[IW / cw, 0, -ox * IW / cw], [0, IH / ch, -oy * IH / ch]])
        fr = cv2.warpAffine(self.bg, M, (IW, IH), flags=cv2.INTER_LINEAR).astype(np.float32)
        # drifting light patches (sun through the trees)
        yy, xx = np.mgrid[0:IH, 0:IW].astype(np.float32)
        glow = 0.06 * (1 + np.sin(xx / 210 + t * 0.6) * np.sin(yy / 160 - t * 0.4))
        fr *= (1 + glow[..., None] * np.array([0.8, 1.0, 1.1], np.float32))
        names = sorted(self.actors, key=lambda n: self.state(n, t)[1])
        for n in names:
            a = self.actors[n]
            pid, x, flip, bob, breath, sway, mix, nxt = self.state(n, t)
            if x < -300 or x > IW + 300:
                continue
            by = self.floor
            shadow(fr, x, by, a.sp[pid].shape[1] * 0.34)
            shp = self.mouth_shape(n, t)
            S = (lambda q: a.talk_sprite(q, shp)) if shp is not None else (lambda q: a.sp[q])
            if nxt is not None and mix > 0:
                blit(fr, S(pid), x, by + bob, 1 - mix, flip, breath, sway)
                blit(fr, S(nxt), x, by + bob, mix, flip, breath, sway)
            else:
                blit(fr, S(pid), x, by + bob, 1.0, flip, breath, sway)
        # vignette
        v = 1 - 0.28 * (((xx - IW / 2) / (IW / 2)) ** 2 + ((yy - IH / 2) / (IH / 2)) ** 2) / 2
        fr *= v[..., None]
        fr = np.clip(fr, 0, 255).astype(np.uint8)
        cx, zm = self.camera(t)
        w, h = IW / zm, IH / zm
        x0 = min(max(cx - w / 2, 0), IW - w)
        y0 = min(max(IH * 0.60 - h / 2 + (1 - 1 / zm) * IH * 0.12, 0), IH - h)
        M = np.float32([[self.out[0] / w, 0, -x0 * self.out[0] / w], [0, self.out[1] / h, -y0 * self.out[1] / h]])
        return cv2.warpAffine(fr, M, self.out, flags=cv2.INTER_AREA if zm < 1.05 else cv2.INTER_LINEAR)

    def caption(self, img, t):
        txt = next((c for (a, b, c) in self.caps if a <= t <= b), None)
        if not txt:
            return img
        from PIL import Image, ImageDraw, ImageFont, features
        fp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts", "NotoSansBengali-Bold.ttf")
        f = ImageFont.truetype(fp, 34, layout_engine=ImageFont.Layout.RAQM)
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(pil, "RGBA")
        f2 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
        import re as _re
        segs = [(m, f2 if _re.fullmatch(r"[:,\-—.…\"]+", m) else f) for m in _re.findall(r"[:,\-—.…\"]+|[^:,\-—.…\"]+", txt)]
        w = sum(d.textlength(m, font=ft) for m, ft in segs)
        x, y = (self.out[0] - w) / 2, self.out[1] - 78
        d.rounded_rectangle((x - 18, y - 8, x + w + 18, y + 52), 12, fill=(0, 0, 0, 150))
        for m, ft in segs:
            d.text((x, y), m, font=ft, fill=(255, 255, 255, 255))
            x += d.textlength(m, font=ft)
        pil = pil
        return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)

    def render(self, path, dur, audio=None):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{self.out[0]}x{self.out[1]}",
               "-r", str(self.fps), "-i", "-"] + (["-i", audio, "-c:a", "aac", "-b:a", "160k", "-shortest"] if audio else []) + ["-c:v", "libx264", "-crf", "19", "-preset", "veryfast", "-pix_fmt", "yuv420p", path + ".tmp.mp4"]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(int(dur * self.fps)):
            p.stdin.write(self.caption(self.frame(i / self.fps, dur), i / self.fps).tobytes())
        p.stdin.close()
        p.wait()
        os.replace(path + ".tmp.mp4", path)
