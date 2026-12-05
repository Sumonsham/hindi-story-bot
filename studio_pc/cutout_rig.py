"""BLENDER CUT-OUT RIG for a character painted on the PC (char_ai.py) - runs inside Blender.

Every part (head, torso, upper arms, forearms + hands, thighs, shins + feet) is a flat picture standing in the 3D
village; each hangs from its joint (shoulder, elbow, hip, knee, neck) so the limbs really swing and bend, the head
nods and turns its weight, the body breathes. Two eyelids (in the character's own skin colour) blink now and then,
and a mouth opens and closes while the character speaks (lip-sync to the speaking times; with a voice file, to its
loudness). Actions: walk, run, talk, wave, idle - timed in seconds.
"""
import json
import math
import os
import random

import bpy

LINE = (0.07, 0.04, 0.03)


def _img_mat(name, path):
    img = bpy.data.images.load(path)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Linear"
    emi = nt.nodes.new("ShaderNodeEmission")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Color"], emi.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(emi.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    _blend(m)
    return m


def _flat_mat(name, rgb, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Color"].default_value = (*rgb, 1)
    if alpha < 1:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(emi.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])
        _blend(m)
    else:
        nt.links.new(emi.outputs[0], out.inputs[0])
    return m


def _blend(m):
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        try:
            m.blend_method = "BLEND"
        except Exception:
            pass


def _empty(name, loc, parent=None):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    if parent is not None:
        e.parent = parent
    e.location = loc
    return e


def _plane(name, w, h, mat, loc, parent):
    bpy.ops.mesh.primitive_plane_add(size=1)
    p = bpy.context.object
    p.name = name
    for v in p.data.vertices:                       # stand it up in X-Z (facing the camera, which looks along +Y)
        x, y, _z = v.co
        v.co = (x * w, 0, y * h)
    p.data.materials.append(mat)
    p.parent = parent
    p.location = loc
    return p


def _disc(name, r, rgb, loc, parent, sy=1.0):
    bpy.ops.mesh.primitive_circle_add(radius=r, vertices=24, fill_type="NGON")
    p = bpy.context.object
    p.name = name
    for v in p.data.vertices:
        x, y, _z = v.co
        v.co = (x, 0, y * sy)
    p.data.materials.append(_flat_mat(name + "_m", rgb))
    p.parent = parent
    p.location = loc
    return p


class Rig:
    """one painted character in the scene. height_m = its height in the village (an adult ~2.0)"""

    def __init__(self, rig_dir, height_m, x=0.0, y=0.0, name=None):
        R = json.load(open(os.path.join(rig_dir, "rig.json"), encoding="utf-8"))
        self.R, self.dir = R, rig_dir
        k = {int(a): tuple(b) for a, b in R["keypoints"].items()}
        self.k = k
        foot = max(k[10][1], k[13][1]) + R["head_h"] * 0.12
        top = k[0][1] - R["head_h"] * 0.62
        self.s = height_m / (foot - top)               # metres per picture pixel
        self.cx, self.foot = (k[8][0] + k[11][0]) / 2.0, foot
        nm = name or R["name"]
        self.root = _empty(f"{nm}_root", (x, y, 0))
        self.hip = _empty(f"{nm}_hip", self.P((self.cx, (k[8][1] + k[11][1]) / 2)), self.root)
        hip_w = self.P((self.cx, (k[8][1] + k[11][1]) / 2))
        rel = lambda p, base: (self.P(p)[0] - base[0], 0, self.P(p)[2] - base[2])
        self.j = {}
        self.j["neck"] = _empty(f"{nm}_neck", rel(k[1], hip_w), self.hip)
        neck_w = self.P(k[1])
        for side, (sh, el, hp, kn) in {"R": (2, 3, 8, 9), "L": (5, 6, 11, 12)}.items():
            self.j["sh_" + side] = _empty(f"{nm}_sh{side}", rel(k[sh], hip_w), self.hip)
            self.j["el_" + side] = _empty(f"{nm}_el{side}", rel(k[el], self.P(k[sh])), self.j["sh_" + side])
            self.j["hp_" + side] = _empty(f"{nm}_hp{side}", (self.P(k[hp])[0], 0, self.P(k[hp])[2]), self.root)
            self.j["kn_" + side] = _empty(f"{nm}_kn{side}", rel(k[kn], self.P(k[hp])), self.j["hp_" + side])
        holder = {"torso": (self.hip, hip_w), "head": (self.j["neck"], neck_w),
                  "upperarm_R": (self.j["sh_R"], self.P(k[2])), "forearm_R": (self.j["el_R"], self.P(k[3])),
                  "upperarm_L": (self.j["sh_L"], self.P(k[5])), "forearm_L": (self.j["el_L"], self.P(k[6])),
                  "thigh_R": (self.j["hp_R"], self.P(k[8])), "shin_R": (self.j["kn_R"], self.P(k[9])),
                  "thigh_L": (self.j["hp_L"], self.P(k[11])), "shin_L": (self.j["kn_L"], self.P(k[12]))}
        self.parts = {}
        for pn, info in R["parts"].items():
            par, base = holder[pn]
            x0, y0, x1, y1 = info["box"]
            w, h = (x1 - x0) * self.s, (y1 - y0) * self.s
            c = self.P(((x0 + x1) / 2, (y0 + y1) / 2))
            dz = -0.004 * info["z"]                    # (the drawing order: a higher z is nearer the camera)
            self.parts[pn] = _plane(f"{nm}_{pn}", w, h, _img_mat(f"{nm}_{pn}_m", os.path.join(rig_dir, info["file"])),
                                    (c[0] - base[0], dz, c[2] - base[2]), par)
        # the face: eyelids (skin) and a mouth that opens - both on the head
        F = R["face"]
        skin = tuple(F.get("skin", (0.8, 0.6, 0.45)))
        hd = R["head_h"] * self.s
        self.lids = [_disc(f"{nm}_lid{i}", hd * 0.085, skin, (self.P(e)[0] - neck_w[0], -0.06, self.P(e)[2] - neck_w[2] + hd * 0.01),
                           self.j["neck"], sy=1.0) for i, e in enumerate(F["eyes"])]
        self.mouth = _disc(f"{nm}_mouth", hd * 0.09, (0.32, 0.08, 0.07),
                           (self.P(F["mouth"])[0] - neck_w[0], -0.065, self.P(F["mouth"])[2] - neck_w[2]), self.j["neck"], sy=0.55)
        for o in self.lids + [self.mouth]:
            o.scale = (1, 1, 0.0001)
        self.x = x
        self.rnd = random.Random(nm)

    def P(self, p):
        """picture pixel -> metres relative to the character's feet centre"""
        return ((p[0] - self.cx) * self.s, 0.0, (self.foot - p[1]) * self.s)

    # ------------------------------------------------------------------------------------------ acting
    def key(self, f, ob, rot=None, loc=None, scale=None):
        if rot is not None:
            ob.rotation_euler = (0, rot, 0)
            ob.keyframe_insert("rotation_euler", frame=f)
        if loc is not None:
            ob.location = loc
            ob.keyframe_insert("location", frame=f)
        if scale is not None:
            ob.scale = scale
            ob.keyframe_insert("scale", frame=f)

    def perform(self, actions, fps, n, talk_level=None):
        """actions: [{"t0", "t1", "do": walk|run|talk|wave|idle, "to_x"}] -> keys on every 2nd frame"""
        x = self.x
        base_hip = tuple(self.hip.location)
        rnd = self.rnd
        blinks = []
        t = rnd.uniform(0.8, 2.5)
        while t < n / fps:
            blinks.append(t)
            t += rnd.uniform(2.2, 4.5)
        for f in range(1, n + 1, 2):
            t = (f - 1) / fps
            act = next((a for a in actions if a["t0"] <= t < a["t1"]), {"do": "idle"})
            do = act["do"]
            ph = 2 * math.pi * t * (1.0 if do == "walk" else 1.7 if do == "run" else 0.0)
            sw = {"walk": 0.38, "run": 0.62}.get(do, 0.0)
            if do in ("walk", "run") and "to_x" in act:
                u = (t - act["t0"]) / max(0.01, act["t1"] - act["t0"])
                x = act.get("_from", x) if "_from" in act else x
                if "_from" not in act:
                    act["_from"] = self.x if not hasattr(self, "_xlast") else self._xlast
                x = act["_from"] + (act["to_x"] - act["_from"]) * u
            self._xlast = x
            breathe = 1.0 + 0.012 * math.sin(2 * math.pi * t / 3.6)
            bob = abs(math.sin(ph)) * (0.035 if do == "walk" else 0.07 if do == "run" else 0.0)
            self.key(f, self.root, loc=(x, self.root.location.y, bob))
            self.key(f, self.hip, loc=base_hip, scale=(1, 1, breathe))
            for side, sg in (("R", 1), ("L", -1)):
                leg = sw * math.sin(ph + (0 if side == "R" else math.pi))
                knee = -abs(sw) * 0.9 * max(0.0, math.sin(ph + (0 if side == "R" else math.pi) + 0.6))
                self.key(f, self.j["hp_" + side], rot=leg * 0.9)
                self.key(f, self.j["kn_" + side], rot=knee * sg * 0.0 + knee)
                arm = -leg * 0.8 + sg * 0.04 * math.sin(2 * math.pi * t / 3.6)
                fore = -0.15 * abs(math.sin(ph)) if do in ("walk", "run") else 0.0
                if do == "talk" and side == "R":           # a speaking hand: up a little and beating the words
                    arm = -0.35 + 0.12 * math.sin(2 * math.pi * t * 1.3)
                    fore = -0.55 + 0.15 * math.sin(2 * math.pi * t * 2.1)
                if do == "wave" and side == "L":
                    arm = 2.3
                    fore = 0.5 * math.sin(2 * math.pi * t * 2.5)
                self.key(f, self.j["sh_" + side], rot=arm * sg * -1 if side == "L" else arm)
                self.key(f, self.j["el_" + side], rot=fore if side == "R" else -fore)
            nod = 0.05 * math.sin(2 * math.pi * t * 1.6) if do == "talk" else 0.02 * math.sin(2 * math.pi * t / 4.1)
            self.key(f, self.j["neck"], rot=nod)
            # lips: open and close while speaking (loudness when a voice level list is given)
            if do == "talk":
                lv = talk_level(t) if talk_level else (0.5 + 0.5 * math.sin(2 * math.pi * t * 6.3) * math.sin(2 * math.pi * t * 1.7))
                op = max(0.0001, min(1.0, lv))
            else:
                op = 0.0001
            self.key(f, self.mouth, scale=(1, 1, op))
            shut = any(0 <= t - b < 0.13 for b in blinks)
            for lid in self.lids:
                self.key(f, lid, scale=(1, 1, 1.0 if shut else 0.0001))
