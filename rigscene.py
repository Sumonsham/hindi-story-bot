"""Characters ACT in a painted place (owner, 14 Dec 2026: "jibonto cartoon ... sob kichui animated as per story demand").

`Actor` holds a character's rigs (paintrig.Rig: 'front' and a 3/4 'side' view) and its performance - acts over time:
  walk (to x)   - the 3/4 view; each foot is PLANTED (2-bone IK to the ground), the hips drop and rise with the
                  stride, the arms swing against the legs, the body travels at the feet's own speed (no sliding)
  point / wave / namaste / laugh / shrug / surprise / fear / hips (hands on hips) / bow / nod / listen / think
  talk          - the mouth from the voice (lipsync_bn: Rhubarb phonetic + Bengali vowels, closed in silence), the
                  head nods on the voice's stresses, one hand beats with the sentence
  idle (always) - breathing, weight shift, small head moves, blinks every 2-5 s, hands settling
Every act eases in with a little anticipation and out with follow-through (overshoot) - pose to pose with
slow in / slow out, never linear. `render_scene` draws the place (camera moves with the action, depth parallax on
the painting), the actors with soft contact shadows, and writes the clip with its sound.
Nothing here posts anything."""
import math
import os
import subprocess

import numpy as np

import paintrig as PR


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def back(x, s=1.4):
    """ease out with a small overshoot (follow-through)"""
    x = min(1.0, max(0.0, x)) - 1.0
    return 1.0 + x * x * ((s + 1) * x + s)


def _ik(hip, ankle, l1, l2, knee_fwd=1.0):
    """2-bone IK in the sheet's coordinates: the knee point for the hip and the ankle target (knee forward = +x)"""
    d = ankle - hip
    L = float(np.linalg.norm(d))
    L = min(max(L, abs(l1 - l2) + 1e-3), l1 + l2 - 1e-3)
    a = math.atan2(d[1], d[0])
    cos_ = (l1 * l1 + L * L - l2 * l2) / (2 * l1 * L)
    b = math.acos(max(-1.0, min(1.0, cos_)))
    ang = a - b * knee_fwd          # knee to the +x side (forward for a figure facing right)
    return hip + l1 * np.array([math.cos(ang), math.sin(ang)])


def _ang(v):
    return math.atan2(v[1], v[0])


# ------------------------------------------------------------------ poses of the acts (bone angles, radians)
# a = the arm on the picture's LEFT, b = the arm on the picture's RIGHT. An arm hangs down; a positive angle turns it
# clockwise on the screen (arm a outward/up = +, arm b outward/up = -).
def act_pose(kind, tau, dur, p):
    s = math.sin
    q = {}
    if kind == "point":                      # towards the picture's left (side=-1) or right (side=+1)
        if p.get("side", 1) < 0:
            q = {"a_upper": 1.45, "a_fore": 0.12, "head": -0.06, "chest": -0.03}
        else:
            q = {"b_upper": -1.45, "b_fore": -0.12, "head": 0.06, "chest": 0.03}
    elif kind == "wave":
        q = {"b_upper": -2.35, "b_fore": -0.35 + 0.38 * s(2 * math.pi * 2.2 * tau), "head": 0.05}
    elif kind == "namaste":
        q = {"ik": ("namaste",), "bow": 0.45}
    elif kind == "laugh":
        k = s(2 * math.pi * 4.2 * tau)
        q = {"ik": ("belly",), "head": -0.04 * k,
             "chest": 0.025 * k, "sq": 0.018 * k, "y": -4 * abs(k), "mouth": "laugh"}
    elif kind == "shrug":
        q = {"a_upper": 0.5, "a_fore": -1.0, "b_upper": -0.5, "b_fore": 1.0, "head": 0.12, "sq": 0.02}
    elif kind == "surprise":
        q = {"a_upper": 1.0, "a_fore": -1.5, "b_upper": -1.0, "b_fore": 1.5, "head": -0.04, "sq": -0.03, "y": -6,
             "mouth": "O"}
    elif kind == "fear":
        tr = 0.03 * s(2 * math.pi * 9 * tau)
        q = {"ik": ("cower",), "head": 0.05 + tr, "chest": tr,
             "sq": 0.04, "mouth": "small", "x": -10 * p.get("away", 1)}
    elif kind == "hips":
        q = {"ik": ("hips",)}
    elif kind == "think":
        q = {"ik": ("chin",), "head": 0.12}
    elif kind == "talk_beat":                 # an open hand that rises with the sentence
        arm = p.get("arm", "b")
        k = 0.12 * s(2 * math.pi * 0.9 * tau)
        if arm == "b":
            q = {"b_upper": -0.55 + k, "b_fore": -1.25 - k}
        else:
            q = {"a_upper": 0.55 - k, "a_fore": 1.25 + k}
    elif kind == "nod":
        q = {"head": 0.0, "nod": 0.07 * max(0.0, s(2 * math.pi * 1.6 * tau))}
    elif kind == "bow":
        q = {"bow": 1.0}
    return q


class Actor:
    def __init__(self, name, rigs, x, ground_y, height, facing=1, view="front"):
        self.name, self.rigs = name, rigs
        self.x0, self.ground, self.h = float(x), float(ground_y), float(height)
        self.facing0, self.view0 = facing, view
        self.acts = []          # (t0, t1, kind, params)
        self.walks = []         # (t0, t1, x0, x1)
        self.talks = []         # (t0, t1) when this actor speaks
        self.mouth = {}         # frame -> (open, wide, round)
        self.look = []          # (t0, t1, side)
        self.seed = abs(hash(name)) % 1000
        rng = np.random.RandomState(self.seed)
        t, self.blinks = 0.6 + rng.rand(), []
        while t < 900:
            self.blinks.append(t)
            t += 1.8 + 3.2 * rng.rand()

    # where the actor is at time t (walks), its facing and view
    def place(self, t):
        x, facing, view, walking = self.x0, self.facing0, self.view0, None
        for (t0, t1, x0, x1) in self.walks:
            if t >= t1:
                x = x1
                facing = 1 if x1 >= x0 else -1
                view = self.view0
            elif t >= t0:
                walking = (t0, t1, x0, x1)
                facing = 1 if x1 >= x0 else -1
                view = "side" if "side" in self.rigs else "front"
                break
        for (t0, t1, f) in [(a, b, p.get("face")) for a, b, k, p in self.acts if k == "face"]:
            if t0 <= t:
                facing = f
        return x, facing, view, walking

    def frame(self, t, fps):
        """(rig, pose, x, facing, sprites) at time t"""
        x, facing, view, walking = self.place(t)
        rig = self.rigs.get(view) or self.rigs["front"]
        ph = self.seed * 0.37
        # idle: breathing, weight shift, small head moves, hands settle
        br = math.sin(2 * math.pi * 0.27 * t + ph)
        pose = {"breath": br, "chest": 0.006 * math.sin(2 * math.pi * 0.11 * t + ph),
                "root": 0.008 * math.sin(2 * math.pi * 0.09 * t + ph),
                "head": 0.025 * math.sin(2 * math.pi * 0.13 * t + 1.3 * ph) + 0.01 * math.sin(2 * math.pi * 0.41 * t),
                "a_upper": 0.035 + 0.02 * br, "b_upper": -0.035 - 0.02 * br,
                "a_fore": -0.06, "b_fore": 0.06}
        mouth_force = None
        bow = 0.0
        nod = 0.0
        for (t0, t1, kind, p) in self.acts:
            if kind == "face" or t < t0 - 0.05 or t > t1 + 0.6:
                continue
            dur = t1 - t0
            tin = min(0.38, 0.35 * dur)
            if t < t0 + tin:
                w = back((t - t0) / tin, 1.2)
                # anticipation: a small move the other way just before
                if (t - t0) / tin < 0.25:
                    w = -0.08 * math.sin(math.pi * (t - t0) / tin / 0.25)
            elif t > t1:
                w = 1.0 - ease((t - t1) / 0.6)
            else:
                w = 1.0
            q = act_pose(kind, t - t0, dur, p)
            if "ik" in q:
                for k_, v in hand_ik(rig, q["ik"][0], t - t0).items():
                    base = pose.get(k_, 0.0)
                    pose[k_] = base + w * (v - base)
            for k_, v in q.items():
                if k_ == "ik":
                    continue
                if k_ == "mouth":
                    if w > 0.5:
                        mouth_force = v
                    continue
                if k_ == "bow":
                    bow = max(bow, w * v)
                    continue
                if k_ == "nod":
                    nod += w * v
                    continue
                base = pose.get(k_, 0.0)
                pose[k_] = base + w * (v - (base if k_ in ("a_upper", "b_upper", "a_fore", "b_fore") else 0.0))
        # talking: head nods on the voice's stresses, the jaw follows the mouth
        f = int(round(t * fps))
        mo = self.mouth.get(f)
        sprites = []
        speaking = any(a <= t <= b for a, b in self.talks)
        if speaking:
            e = self.mouth.get(f, (0, 0.5, 0))[0]
            e1 = self.mouth.get(f - 2, (0, 0.5, 0))[0]
            nod += 0.05 * max(0.0, e - e1)
            pose["head"] = pose.get("head", 0) + 0.02 * math.sin(2 * math.pi * 0.7 * t)
        if bow:
            pose["chest"] = pose.get("chest", 0.0)
            pose["sq"] = pose.get("sq", 0.0) + 0.025 * bow
            nod += 0.16 * bow
        if nod:
            pose["head_nod"] = nod
        if mouth_force:
            sprites.append("mouth_" + mouth_force)
            pose["jaw_open"] = 0.6
        elif mo and mo[0] > 0.08:
            o, wd, rd = mo
            if rd > 0.5:
                nm = "O"
            elif wd > 0.6 and o < 0.45:
                nm = "E"
            elif o > 0.55:
                nm = "A"
            else:
                nm = "small"
            sprites.append("mouth_" + nm)
            pose["jaw_open"] = min(1.0, o)
        # blinks (2 frames half, 2 closed, 1 half); during a laugh the eyes squeeze
        for b in self.blinks:
            dt = t - b
            if 0 <= dt < 0.2:
                sprites.append("lid_closed" if 0.05 <= dt < 0.14 else "lid_half")
                break
        if mouth_force == "laugh":
            sprites = [s_ for s_ in sprites if not s_.startswith("lid")] + ["lid_half"]
        # looking at someone: the head turns a little that way
        for (t0, t1, side) in self.look:
            if t0 <= t <= t1:
                pose["head"] = pose.get("head", 0) + 0.06 * side * ease((t - t0) / 0.5)
        if walking:
            pose, x = self._walk(rig, pose, t, walking)
        return rig, pose, x, facing, sprites

    def _walk(self, rig, pose, t, w):
        t0, t1, x0, x1 = w
        J = rig.J
        sc = self.h / rig.height                         # world px per sheet px
        # legs in sheet coordinates (the 3/4 view faces right; the mirror makes it face left)
        legs = {}
        for k in ("l", "m"):
            hip = np.array([J[k + "_hip"][0], rig.hip_y], np.float32)
            kn, an = J[k + "_kn"], J[k + "_an"]
            legs[k] = (hip, float(np.linalg.norm(kn - hip)), float(np.linalg.norm(an - kn)), kn, an)
        Lleg = np.mean([legs[k][1] + legs[k][2] for k in legs])
        stride = 0.42 * Lleg                             # one step, sheet px
        dist = abs(x1 - x0) / sc                         # sheet px to travel
        T = max(0.3, t1 - t0)
        nsteps = max(2, int(round(dist / stride)))
        stride = dist / nsteps
        step_t = T / nsteps
        tau = t - t0
        u = tau / step_t                                 # steps done
        # ease in the first half step and out the last (start / stop on a contact pose)
        travel = stride * u
        k_step = int(u)
        fr = u - k_step                                  # 0..1 inside this step
        sgn = 1.0
        # body travel in world px; the stance foot stays where it was planted
        x = x0 + (x1 - x0) * min(1.0, tau / T)
        out = dict(pose)
        drop = 0.0
        ang = {}
        for k, phase0 in (("l", 0.0), ("m", 1.0)):
            hip, l1, l2, kn0, an0 = legs[k]
            # the leg that is on the ground during even steps is 'l'
            on_ground = ((k_step + (0 if k == "l" else 1)) % 2) == 0
            if on_ground:
                dx = stride * (0.5 - fr)                 # planted: moves back relative to the hips
                lift = 0.0
            else:
                dx = stride * (-0.5 + fr)                # swinging forward
                lift = 0.11 * Lleg * math.sin(math.pi * fr)
            legs_len = l1 + l2
            drop = max(drop, legs_len - math.sqrt(max(1.0, legs_len ** 2 - dx ** 2)) if on_ground else 0.0)
            ang[k] = (dx, lift, on_ground)
        # the hips: down at the contact, up in the passing position (a real bob, from the legs' geometry)
        for k, (dx, lift, on_ground) in ang.items():
            hip, l1, l2, kn0, an0 = legs[k]
            hip_w = hip + np.array([0.0, drop * 0.92])
            target = np.array([hip[0] + dx, an0[1] - lift], np.float32)
            knee = _ik(hip_w, target, l1, l2, knee_fwd=-1.0)
            a_t = _ang(knee - hip_w) - _ang(kn0 - hip)
            a_s = _ang(target - knee) - _ang(an0 - kn0) - a_t
            out[k + "_thigh"] = a_t
            out[k + "_shin"] = a_s
        out["y"] = out.get("y", 0.0) + drop * 0.92
        # arms swing against the legs; the chest twists a hair; the head stays steady
        sw = math.sin(math.pi * u)
        out["a_upper"] = out.get("a_upper", 0) + 0.32 * sw
        out["b_upper"] = out.get("b_upper", 0) + 0.32 * sw
        out["a_fore"] = out.get("a_fore", 0) - 0.18 - 0.1 * abs(sw)
        out["b_fore"] = out.get("b_fore", 0) - 0.18 - 0.1 * abs(sw)
        out["chest"] = out.get("chest", 0) + 0.02 * sw
        out["head"] = out.get("head", 0) - 0.02 * sw
        out["root"] = out.get("root", 0) + 0.025          # a slight lean into the walk
        return out, x


def _arm_ik(rig, side, target):
    J = rig.J
    S, E, Wr = J[side + "_sh"], J[side + "_el"], J[side + "_wr"]
    l1, l2 = float(np.linalg.norm(E - S)), float(np.linalg.norm(Wr - E))
    c1 = _ik(S, np.asarray(target, np.float64), l1, l2, 1.0)
    c2 = _ik(S, np.asarray(target, np.float64), l1, l2, -1.0)
    out_ = min if side == "a" else max                  # the elbow stays on the outside
    Ek = out_((c1, c2), key=lambda c: c[0])
    a_u = _ang(Ek - S) - _ang(E - S)
    tgt = np.asarray(target, np.float64)
    if np.linalg.norm(tgt - S) > l1 + l2:
        tgt = S + (tgt - S) * (l1 + l2 - 1) / np.linalg.norm(tgt - S)
    a_f = _ang(tgt - Ek) - _ang(Wr - E) - a_u
    off = getattr(rig, "rest_off", {})
    a_u -= off.get(side + "_upper", 0.0)
    a_f -= off.get(side + "_fore", 0.0)
    a_f = (a_f + math.pi) % (2 * math.pi) - math.pi
    a_u = (a_u + math.pi) % (2 * math.pi) - math.pi
    return {side + "_upper": a_u, side + "_fore": a_f}


def hand_ik(rig, what, tau=0.0):
    """bone angles that put the wrists at a place on the body (sheet coordinates)"""
    J, h = rig.J, rig.height
    neck, pel = J["neck"].astype(np.float64), J["pelvis"].astype(np.float64)
    cx = float(neck[0])
    if what == "namaste":
        c = neck + 0.30 * (pel - neck)
        ta, tb = c + (-0.045 * h, 0.03 * h), c + (0.045 * h, 0.03 * h)
    elif what == "belly":
        c = neck + 0.62 * (pel - neck)
        ta, tb = c + (-0.10 * h, 0), c + (0.10 * h, 0)
    elif what == "hips":
        ta = np.array([J["l_hip"][0] - 0.03 * h, pel[1] - 0.05 * h])
        tb = np.array([J["m_hip"][0] + 0.03 * h, pel[1] - 0.05 * h])
    elif what == "chin":
        nose = J["nose"].astype(np.float64)
        tb = nose + (0.02 * h, 0.09 * h)
        ta = neck + 0.55 * (pel - neck) + (0.06 * h, 0)
    else:   # cower: both hands up in front of the chest
        c = neck + 0.18 * (pel - neck)
        ta, tb = c + (-0.03 * h, -0.02 * h), c + (0.03 * h, -0.02 * h)
    out = {}
    out.update(_arm_ik(rig, "a", ta))
    out.update(_arm_ik(rig, "b", tb))
    return out


def pose_full(rig, pose):
    return PR.pose_matrices(rig, pose)


# ------------------------------------------------------------------ the scene
def _shadow_sprite():
    import cv2
    s = np.zeros((64, 256, 4), np.uint8)
    m = np.zeros((64, 256), np.float32)
    cv2.ellipse(m, (128, 32), (118, 24), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    m = cv2.GaussianBlur(m, (0, 0), 7)
    s[..., 3] = (m * 120).astype(np.uint8)
    return s


def render_scene(bg_rgb, actors, duration, audio, out_mp4, W=1280, H=720, fps=25, camera=None, log=print,
                 place="", night=False):
    """bg_rgb: the empty painted place (H0 x W0 x 3, its pixels = the world's coordinates). actors: [Actor].
    camera(t) -> (cx, cy, zoom) in world px (the frame's centre and how many frame px per world px)"""
    import cv2
    rd = PR.Renderer(W, H)
    bh, bw = bg_rgb.shape[:2]
    bg = np.dstack([bg_rgb, np.full((bh, bw), 255, np.uint8)])
    shadow = _shadow_sprite()
    AL, L = None, None
    try:                                     # the place lives: leaves sway, water ripples, birds under open sky
        import alive25d as AL
        L = {"bg": np.ascontiguousarray(bg_rgb[..., ::-1]).astype(np.float32), "place": place}
        AL.prepare(L, seed=7, night=night, wind=0.5)
    except Exception as e:
        log(f"  rig scene: still background ({str(e)[:80]})")
        AL = None
    base_zoom = max(W / bw, H / bh)
    if camera is None:
        camera = lambda t: (bw / 2, bh / 2, base_zoom)                      # noqa: E731
    tmp = out_mp4 + ".part.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r",
           str(fps), "-i", "-"]
    if audio:
        cmd += ["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", tmp]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(duration * fps))
    for fi in range(n):
        t = fi / fps
        cx, cy, z = camera(t)
        z = max(z, base_zoom)
        cx = min(max(cx, W / (2 * z)), bw - W / (2 * z))
        cy = min(max(cy, H / (2 * z)), bh - H / (2 * z))
        cam = np.array([[z, 0, W / 2 - z * cx], [0, z, H / 2 - z * cy], [0, 0, 1]], np.float64)
        rd.clear((0, 0, 0))
        if AL is not None:
            try:
                b_ = AL.background(L, t)
                b_ = AL.sky(np.asarray(b_, np.float32), L, t, close=z > 2.2 * base_zoom)
                bg[..., :3] = np.clip(b_, 0, 255).astype(np.uint8)[..., ::-1]
                rd.picture("bg", bg, cam, dynamic=True)
            except Exception:
                AL = None
                rd.picture("bg", bg, cam)
        else:
            rd.picture("bg", bg, cam)
        items = []
        for a in actors:
            rig, pose, x, facing, sprites = a.frame(t, fps)
            sc = a.h / rig.height
            foot = np.array([rig.J["pelvis"][0], rig.bottom])
            # world placement: the sheet's foot point -> (x, ground); a mirror when facing the other way
            fl = -1.0 if facing < 0 else 1.0
            V = cam @ np.array([[sc * fl, 0, x - sc * fl * foot[0]], [0, sc, a.ground - sc * foot[1]], [0, 0, 1]])
            items.append((a.ground, a, rig, pose, V, sprites, x, sc))
        for g, a, rig, pose, V, sprites, x, sc in sorted(items, key=lambda q: q[0]):
            sw = 0.62 * a.h * 0.42
            S = cam @ np.array([[sw / 256 * 2.1, 0, x - sw * 1.05], [0, 0.05 * a.h / 64 * 1.6, g - 0.05 * a.h * 0.8],
                                [0, 0, 1]])
            rd.picture("shadow", shadow, S)
            M = pose_full(rig, pose)
            rd.rig(rig, M, V, sprites=sprites)
        fr = rd.read()
        pr.stdin.write(np.ascontiguousarray(fr).tobytes())
        if fi and fi % (fps * 10) == 0:
            log(f"  rig scene: {fi // fps} s of {duration:.0f} s")
    pr.stdin.close()
    if pr.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    os.replace(tmp, out_mp4)
    return out_mp4
