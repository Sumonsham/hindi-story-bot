"""THE BLENDER VILLAGE STAGE (owner's master prompt, phase 3) - a living Bengali village built by Blender itself:
sky, sun and moving clouds, far hills, huts with thatched roofs, a village road, a pond whose water really moves,
round trees and palms whose crowns sway in the wind (a slow sway + a quick flutter, every tree on its own phase),
grass tufts in the foreground, birds flapping across the sky, a ball the children throw to each other, and a
cinematic camera (a wide establishing shot, a dolly in while panning with the walker, a two-shot, a pull-back).
Our characters stand in it as cards (cards.py) at their own depth, so their feet stay on the ground as the camera
moves. EEVEE renders; ffmpeg makes the MP4 with the scene's own sound.

    blender --background --python village.py -- <cards_dir> <out.mp4> [--fast]       (or: python village.py ...)
"""
import json
import math
import os
import random
import subprocess
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
CARDS, OUT = os.path.abspath(argv[0]), os.path.abspath(argv[1])
FAST = "--fast" in argv
MODE = "rigs" if os.path.exists(os.path.join(CARDS, "acting.json")) else "cards"
U = 1 / 200.0                                       # tvtoon world units -> metres
X0 = 1600.0
if MODE == "rigs":                                  # characters painted on the PC (char_ai.py + cutout_rig.py)
    ACT = json.load(open(os.path.join(CARDS, "acting.json"), encoding="utf-8"))
    FPS = int(ACT.get("fps", 24))
    N = int(round(float(ACT["seconds"]) * FPS))
    TR = {"fps": FPS, "frames": N, "seconds": float(ACT["seconds"]), "chars": {}}
    for c in ACT["chars"]:
        xs, x = [], float(c["x0"])
        for f in range(1, N + 1):
            t = (f - 1) / FPS
            a_ = next((a for a in c["actions"] if a["t0"] <= t < a["t1"] and "to_x" in a), None)
            if a_:
                a_.setdefault("_from", x)
                x = a_["_from"] + (a_["to_x"] - a_["_from"]) * (t - a_["t0"]) / max(0.01, a_["t1"] - a_["t0"])
            xs.append(x / (U * 1.25 * (1.0 + c.get("depth", 0) * 0.4)) + X0)
        for a_ in c["actions"]:
            a_.pop("_from", None)
        TR["chars"][c["name"]] = {"depth": float(c.get("depth", 0)), "height": 0, "x": xs, "lift": [0] * N}
else:
    TR = json.load(open(os.path.join(CARDS, "track.json"), encoding="utf-8"))
    FPS, N = TR["fps"], TR["frames"]
WIND = float(os.environ.get("STAGE_WIND", "0.8"))
rnd = random.Random(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.frame_start, S.frame_end = 1, N
S.render.fps = FPS
S.render.engine = "BLENDER_EEVEE"
S.render.resolution_x, S.render.resolution_y = (960, 540) if FAST else (1280, 720)
S.eevee.taa_render_samples = 4 if FAST else 16
S.view_settings.view_transform = "Standard"          # true cartoon colours (no filmic grading)
S.render.image_settings.file_format = "PNG"
COL = S.collection


def T(t):           # seconds -> frame
    return 1 + t * FPS


def mat(name, rgb, emit=0.0, rough=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c)


OUTLINE = mat("outline", (0.06, 0.04, 0.03))
OUTLINE.use_backface_culling = True


def outline(ob, w=0.035):
    """the cartoon ink line: an inverted shell (works in any renderer, costs nothing)"""
    ob.data.materials.append(OUTLINE)
    md = ob.modifiers.new("ink", "SOLIDIFY")
    md.thickness = -w
    md.use_flip_normals = True
    md.material_offset = len(ob.data.materials) - 1
    md.use_rim = False


def add(op, name, m=None, ink=True, **kw):
    getattr(bpy.ops.mesh, op)(**kw)
    ob = bpy.context.object
    ob.name = name
    if m:
        ob.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    if ink:
        outline(ob)
    return ob


def empty(name, loc):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    COL.objects.link(e)
    return e


def key_rot(ob, f, axis_vals):
    ob.rotation_euler = axis_vals
    ob.keyframe_insert("rotation_euler", frame=f)


# ------------------------------------------------------------------------------------------------ sky and light
W = bpy.data.worlds.new("w")
S.world = W
W.use_nodes = True
W.node_tree.nodes["Background"].inputs[0].default_value = (*srgb("#bfe3f7"), 1)
W.node_tree.nodes["Background"].inputs[1].default_value = 0.9
sky = add("primitive_plane_add", "sky", ink=False, size=1, location=(0, 70, 14))
sky.scale = (140, 1, 40)
sky.rotation_euler = (math.pi / 2, 0, 0)
ms = bpy.data.materials.new("skygrad")
ms.use_nodes = True
nt = ms.node_tree
nt.nodes.clear()
o = nt.nodes.new("ShaderNodeOutputMaterial")
em = nt.nodes.new("ShaderNodeEmission")
cr = nt.nodes.new("ShaderNodeValToRGB")
tc = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc.outputs["Generated"], sep.inputs[0])
nt.links.new(sep.outputs["Y"], cr.inputs[0])
cr.color_ramp.elements[0].color = (*srgb("#ffe2b0"), 1)
cr.color_ramp.elements[1].color = (*srgb("#7cc3ee"), 1)
cr.color_ramp.elements[0].position = 0.38
nt.links.new(cr.outputs[0], em.inputs[0])
nt.links.new(em.outputs[0], o.inputs[0])
sky.data.materials.append(ms)
sun_disc = add("primitive_circle_add", "sun", mat("sundisc", srgb("#fff6c8"), emit=3.0), ink=False,
               radius=2.6, fill_type="NGON", location=(18, 69, 15))
sun_disc.rotation_euler = (math.pi / 2, 0, 0)
sun = bpy.data.objects.new("sunlight", bpy.data.lights.new("sunlight", "SUN"))
COL.objects.link(sun)
sun.data.energy = 3.2
sun.data.color = srgb("#fff0d8")
sun.rotation_euler = (math.radians(55), math.radians(-25), math.radians(35))
sun.data.keyframe_insert("energy", frame=1)
sun.data.energy = 2.6                                   # the afternoon goes golden
sun.data.color = srgb("#ffd59a")
sun.data.keyframe_insert("energy", frame=N)
sun.data.keyframe_insert("color", frame=N)

# far hills
for i, (x, y, r, c) in enumerate([(-30, 55, 22, "#7fb86a"), (5, 60, 28, "#8cc477"), (40, 55, 24, "#79b064"),
                                    (-10, 45, 16, "#69a556"), (25, 46, 18, "#5f9c4e")]):
    h = add("primitive_uv_sphere_add", f"hill{i}", mat(f"hill{i}", srgb(c)), ink=False, radius=1, location=(x, y, -r * 0.55))
    h.scale = (r * 1.6, r * 0.6, r)

# clouds that drift
CLOUD = mat("cloud", (1, 1, 1), emit=0.65)
for i in range(7):
    c0 = empty(f"cloud{i}", (rnd.uniform(-45, 35), rnd.uniform(48, 62), rnd.uniform(11, 19)))
    for j in range(4):
        p = add("primitive_ico_sphere_add", f"cl{i}_{j}", CLOUD, ink=False, subdivisions=2,
                radius=rnd.uniform(1.4, 2.4), location=(c0.location.x + j * 1.9 - 3, c0.location.y, c0.location.z + rnd.uniform(-0.4, 0.6)))
        p.scale = (1.3, 0.6, 0.75)
        p.parent = c0
        p.matrix_parent_inverse = c0.matrix_world.inverted()
    c0.keyframe_insert("location", frame=1)
    c0.location.x += 9 + 6 * WIND
    c0.keyframe_insert("location", frame=N)
    for fc in c0.animation_data.action.fcurves if hasattr(c0.animation_data.action, "fcurves") else []:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"

# ------------------------------------------------------------------------------------------------ the ground
ground = add("primitive_plane_add", "ground", mat("ground", srgb("#d9b27c")), ink=False, size=1, location=(0, 20, 0))
ground.scale = (220, 160, 1)
grassfield = add("primitive_plane_add", "field", mat("field", srgb("#9cc56d")), ink=False, size=1, location=(0, 34, 0.01))
grassfield.scale = (140, 12, 1)
road = add("primitive_plane_add", "road", mat("road", srgb("#e8cfa0")), ink=False, size=1, location=(0, 4.5, 0.02))
road.scale = (140, 2.2, 1)

# huts
WALL, ROOF, DOOR = mat("wall", srgb("#c98a55")), mat("roof", srgb("#e8c25a")), mat("door", srgb("#5a3a22"))
for i, (x, y, s) in enumerate([(-16, 22, 1.0), (-6, 27, 0.9), (13, 24, 1.1), (24, 30, 0.85)]):
    w = add("primitive_cube_add", f"hut{i}", WALL, size=1, location=(x, y, 1.3 * s))
    w.scale = (4.2 * s, 3.2 * s, 2.6 * s)
    r = add("primitive_cone_add", f"roof{i}", ROOF, vertices=4, radius1=4.0 * s, depth=2.6 * s, location=(x, y, 3.9 * s))
    r.rotation_euler = (0, 0, math.pi / 4)
    r.scale = (1.15, 0.9, 1)
    d = add("primitive_cube_add", f"door{i}", DOOR, ink=False, size=1, location=(x + 0.6 * s, y - 1.62 * s, 1.0 * s))
    d.scale = (1.0 * s, 0.05, 1.9 * s)

# ------------------------------------------------------------------------------------------------ the pond (it moves)
pond = add("primitive_grid_add", "pond", None, ink=False, x_subdivisions=120, y_subdivisions=60, size=1,
           location=(6, 12, 0.05))
pond.scale = (11, 4.2, 1)
wv = pond.modifiers.new("ripples", "WAVE")
wv.height, wv.width, wv.narrowness, wv.speed = 0.05, 0.5, 1.2, 0.08 + 0.05 * WIND
wv.start_position_x, wv.start_position_y = 0.2, -0.3
wm = bpy.data.materials.new("water")
wm.use_nodes = True
nt = wm.node_tree
nt.nodes.clear()
o_ = nt.nodes.new("ShaderNodeOutputMaterial")
tc_ = nt.nodes.new("ShaderNodeTexCoord")
sx_ = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc_.outputs["Generated"], sx_.inputs[0])
# an oval pond: everything outside the ellipse is clear (the ground shows)
dx_ = nt.nodes.new("ShaderNodeMath"); dx_.operation = "SUBTRACT"; dx_.inputs[1].default_value = 0.5
dy_ = nt.nodes.new("ShaderNodeMath"); dy_.operation = "SUBTRACT"; dy_.inputs[1].default_value = 0.5
nt.links.new(sx_.outputs["X"], dx_.inputs[0])
nt.links.new(sx_.outputs["Y"], dy_.inputs[0])
cx2 = nt.nodes.new("ShaderNodeMath"); cx2.operation = "POWER"; cx2.inputs[1].default_value = 2
cy2 = nt.nodes.new("ShaderNodeMath"); cy2.operation = "POWER"; cy2.inputs[1].default_value = 2
nt.links.new(dx_.outputs[0], cx2.inputs[0])
nt.links.new(dy_.outputs[0], cy2.inputs[0])
rr = nt.nodes.new("ShaderNodeMath"); rr.operation = "ADD"
nt.links.new(cx2.outputs[0], rr.inputs[0])
nt.links.new(cy2.outputs[0], rr.inputs[1])
inside = nt.nodes.new("ShaderNodeMath"); inside.operation = "LESS_THAN"; inside.inputs[1].default_value = 0.25
nt.links.new(rr.outputs[0], inside.inputs[0])
edge = nt.nodes.new("ShaderNodeMath"); edge.operation = "GREATER_THAN"; edge.inputs[1].default_value = 0.2
nt.links.new(rr.outputs[0], edge.inputs[0])
# moving ripples: wave bands bent by a slowly changing noise (its W is keyed through the film)
mp = nt.nodes.new("ShaderNodeMapping")
nt.links.new(tc_.outputs["Generated"], mp.inputs[0])
mp.inputs["Scale"].default_value = (6, 14, 1)
nz = nt.nodes.new("ShaderNodeTexNoise"); nz.noise_dimensions = "4D"
nz.inputs["Scale"].default_value = 3.0
nt.links.new(mp.outputs[0], nz.inputs["Vector"])
wvt = nt.nodes.new("ShaderNodeTexWave")
wvt.inputs["Scale"].default_value = 2.2
wvt.inputs["Distortion"].default_value = 6.0
nt.links.new(nz.outputs["Color"], wvt.inputs["Vector"])
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.55, 0.8
ramp.color_ramp.elements[0].color = (*srgb("#2f7fc4"), 1)
ramp.color_ramp.elements[1].color = (*srgb("#9fd6f5"), 1)
nt.links.new(wvt.outputs["Fac"], ramp.inputs[0])
shore = nt.nodes.new("ShaderNodeMixRGB")
nt.links.new(edge.outputs[0], shore.inputs[0])
nt.links.new(ramp.outputs[0], shore.inputs[1])
shore.inputs[2].default_value = (*srgb("#7a5a34"), 1)
emw = nt.nodes.new("ShaderNodeEmission")
emw.inputs["Strength"].default_value = 0.95
nt.links.new(shore.outputs[0], emw.inputs[0])
trw = nt.nodes.new("ShaderNodeBsdfTransparent")
mxw = nt.nodes.new("ShaderNodeMixShader")
nt.links.new(inside.outputs[0], mxw.inputs[0])
nt.links.new(trw.outputs[0], mxw.inputs[1])
nt.links.new(emw.outputs[0], mxw.inputs[2])
nt.links.new(mxw.outputs[0], o_.inputs[0])
try:
    wm.surface_render_method = "BLENDED"
except Exception:
    pass
pond.data.materials.append(wm)
nz.inputs["W"].default_value = 0.0
nz.inputs["W"].keyframe_insert("default_value", frame=1)
nz.inputs["W"].default_value = (0.6 + 0.6 * WIND) * N / FPS / 4.0
nz.inputs["W"].keyframe_insert("default_value", frame=N)
mp.inputs["Location"].default_value = (0, 0, 0)
mp.inputs["Location"].keyframe_insert("default_value", frame=1)
mp.inputs["Location"].default_value = (0.25 * WIND * N / FPS / 10, 0.05 * N / FPS / 10, 0)
mp.inputs["Location"].keyframe_insert("default_value", frame=N)

# ------------------------------------------------------------------------------------------------ trees in the wind
LEAF = [mat(f"leaf{i}", srgb(c)) for i, c in enumerate(("#3f9a3b", "#4caf45", "#2f8a36"))]
BARK = mat("bark", srgb("#7a4a2a"))
SWAY = []


def round_tree(x, y, s):
    tr = add("primitive_cylinder_add", f"trunk{x}", BARK, radius=0.32 * s, depth=4 * s, location=(x, y, 2 * s))
    top = empty(f"crown{x}", (x, y, 3.6 * s))
    for j, (dx, dz, r) in enumerate([(0, 1.6, 2.2), (-1.4, 0.6, 1.6), (1.3, 0.8, 1.7), (0.2, 2.6, 1.5)]):
        c = add("primitive_ico_sphere_add", f"leafball{x}_{j}", LEAF[j % 3], subdivisions=2, radius=r * s,
                location=(x + dx * s, y, 3.6 * s + dz * s))
        c.parent = top
        c.matrix_parent_inverse = top.matrix_world.inverted()
    SWAY.append((top, 0.05, rnd.uniform(0, 6.28), 1.0))
    return tr


def palm(x, y, s):
    tr = add("primitive_cylinder_add", f"palmtrunk{x}", BARK, radius=0.22 * s, depth=7 * s, location=(x, y, 3.5 * s))
    tr.rotation_euler = (0, math.radians(rnd.uniform(-6, 6)), 0)
    top = empty(f"palmtop{x}", (x, y, 7 * s))
    for k in range(9):
        a = k * 2 * math.pi / 9
        fr = add("primitive_cone_add", f"frond{x}_{k}", LEAF[k % 3], vertices=6, radius1=0.45 * s, depth=3.6 * s,
                 location=(x + math.cos(a) * 1.5 * s, y + math.sin(a) * 1.0 * s, 7 * s - 0.4 * s))
        fr.rotation_euler = (math.radians(70) * math.sin(a), -math.radians(70) * math.cos(a), 0)
        fr.scale = (1, 0.22, 1)
        fr.parent = top
        fr.matrix_parent_inverse = top.matrix_world.inverted()
        SWAY.append((fr, 0.06, rnd.uniform(0, 6.28), 2.4))           # every frond flutters on its own
    SWAY.append((top, 0.05, rnd.uniform(0, 6.28), 0.8))


for x, y, s in [(-24, 16, 1.1), (-10, 19, 1.0), (19, 17, 1.15), (31, 21, 1.0), (-2, 30, 0.9)]:
    round_tree(x, y, s)
for x, y, s in [(-19, 26, 1.0), (2, 22, 1.1), (16, 31, 0.95), (27, 14, 1.0)]:
    palm(x, y, s)

# grass tufts near the camera
GR = mat("grass", srgb("#5aa845"))
for i in range(46):
    x, y = rnd.uniform(-24, 24), rnd.uniform(-3.5, 1.5)
    base = empty(f"tuft{i}", (x, y, 0))
    for k in range(5):
        b = add("primitive_cone_add", f"blade{i}_{k}", GR, ink=False, vertices=4, radius1=0.07, depth=rnd.uniform(0.6, 1.1),
                location=(x + rnd.uniform(-0.25, 0.25), y + rnd.uniform(-0.1, 0.1), 0.4))
        b.rotation_euler = (0, rnd.uniform(-0.35, 0.35), 0)
        b.parent = base
        b.matrix_parent_inverse = base.matrix_world.inverted()
    SWAY.append((base, 0.18, x * 0.15, 1.6))

# every swaying thing: a slow sway + a quick flutter in the wind (keys every 3 frames, smooth)
for ob, amp, ph, sp in SWAY:
    base_rot = tuple(ob.rotation_euler)
    for f in range(1, N + 1, 3):
        t = (f - 1) / FPS
        a = amp * WIND * (math.sin(2 * math.pi * 0.35 * sp * t + ph) + 0.35 * math.sin(2 * math.pi * 1.3 * sp * t + 2 * ph))
        key_rot(ob, f, (base_rot[0] + 0.3 * a, base_rot[1] + a, base_rot[2]))

# ------------------------------------------------------------------------------------------------ birds
BIRD = mat("bird", (0.08, 0.06, 0.06))
for i in range(5):
    b0 = empty(f"bird{i}", (-40 - i * 4, 40, 13 + rnd.uniform(-1.5, 2.5)))
    body = add("primitive_uv_sphere_add", f"bbody{i}", BIRD, ink=False, radius=0.25, location=b0.location)
    body.scale = (1.6, 0.6, 0.6)
    body.parent = b0
    body.matrix_parent_inverse = b0.matrix_world.inverted()
    for side in (-1, 1):
        wng = add("primitive_plane_add", f"wing{i}{side}", BIRD, ink=False, size=0.7,
                  location=(b0.location.x, b0.location.y + side * 0.4, b0.location.z))
        wng.parent = b0
        wng.matrix_parent_inverse = b0.matrix_world.inverted()
        for f in range(1, N + 1, 2):
            key_rot(wng, f, (side * math.radians(35) * math.sin((f + i * 3) * 0.9), 0, 0))
    b0.keyframe_insert("location", frame=1)
    b0.location.x += 90
    b0.location.z += rnd.uniform(-2, 3)
    b0.keyframe_insert("location", frame=N)

# ------------------------------------------------------------------------------------------------ our characters


def card(cid, info):
    d = os.path.join(CARDS, cid)
    files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
    img = bpy.data.images.load(os.path.join(d, files[0]))
    img.source = "SEQUENCE"
    cw, ch = TR["card"]
    h_m = info["height"] / 0.80 * U * 1.25           # (the card holds the body at 80 % of its height)
    w_m = h_m * cw / ch
    bpy.ops.mesh.primitive_plane_add(size=1)
    pl = bpy.context.object
    pl.name = f"card_{cid}"
    pl.scale = (w_m, h_m, 1)
    bpy.ops.object.transform_apply(scale=True)
    for v in pl.data.vertices:                      # the plane stands up, its feet line on the ground
        x, y, z = v.co
        v.co = (x, 0, y + h_m * 0.45)
    m = bpy.data.materials.new(f"m_{cid}")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.image_user.frame_duration = len(files)
    tex.image_user.frame_start = 1
    tex.image_user.use_auto_refresh = True
    tex.interpolation = "Linear"
    emi = nt.nodes.new("ShaderNodeEmission")
    tr_ = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Color"], emi.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tr_.outputs[0], mix.inputs[1])
    nt.links.new(emi.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        try:
            m.blend_method = "BLEND"
        except Exception:
            pass
    pl.data.materials.append(m)
    y = 1.2 + info["depth"] * 9.0                    # depth 0 = on the road in front, 0.7 = across the yard
    for f in range(1, N + 1):
        x = info["x"][f - 1]
        pl.location = ((x - X0) * U * 1.25 * (1.0 + info["depth"] * 0.4), y, info["lift"][f - 1] * U)
        pl.keyframe_insert("location", frame=f)
    # a soft round shadow on the ground under the feet
    sh = add("primitive_circle_add", f"shadow_{cid}", mat(f"sh_{cid}", (0, 0, 0)), ink=False, radius=w_m * 0.32,
             fill_type="NGON", location=(0, y + 0.05, 0.03))
    sh.scale = (1, 0.35, 1)
    sm = sh.data.materials[0]
    sm.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.25
    try:
        sm.surface_render_method = "BLENDED"
    except Exception:
        pass
    sh.parent = pl
    sh.matrix_parent_inverse = pl.matrix_world.inverted()
    return pl


if MODE == "cards":
    CARDS_OB = {cid: card(cid, info) for cid, info in TR["chars"].items()}
else:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cutout_rig as CR
    RIGS = {}
    for c in ACT["chars"]:
        d_ = c.get("depth", 0.0)
        rg = CR.Rig(os.path.join(CARDS, c["rig"]), float(c.get("height", 2.0)) * (1.0 - 0.0 * d_), x=float(c["x0"]),
                    y=1.2 + d_ * 9.0, name=c["name"])
        rg.perform([dict(a) for a in c["actions"]], FPS, N)
        sh = add("primitive_circle_add", f"shadow_{c['name']}", mat(f"sh_{c['name']}", (0, 0, 0)), ink=False,
                 radius=0.45, fill_type="NGON", location=(0, 0, 0.03))
        sh.scale = (1, 0.35, 1)
        sm = sh.data.materials[0]
        sm.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.25
        try:
            sm.surface_render_method = "BLENDED"
        except Exception:
            pass
        sh.parent = rg.root
        RIGS[c["name"]] = rg

# the children's ball: thrown from one child to the other whenever they pass
kids = [cid for cid, i in TR["chars"].items() if i["depth"] >= 0.6][:2]
if len(kids) == 2:
    ball = add("primitive_uv_sphere_add", "ball", mat("ball", srgb("#e8483c")), radius=0.16)
    ka, kb = (TR["chars"][k] for k in kids)
    y_k = 1.2 + ka["depth"] * 9.0 - 0.3
    period = int(FPS * 1.4)
    for f in range(1, N + 1):
        ph = ((f - 1) % period) / period
        frm, to = (ka, kb) if ((f - 1) // period) % 2 == 0 else (kb, ka)
        x0_ = (frm["x"][f - 1] - X0) * U * 1.25 * (1 + frm["depth"] * 0.4)
        x1_ = (to["x"][f - 1] - X0) * U * 1.25 * (1 + to["depth"] * 0.4)
        ball.location = (x0_ + (x1_ - x0_) * ph, y_k, 0.6 + 1.1 * math.sin(math.pi * ph))
        ball.keyframe_insert("location", frame=f)

# ------------------------------------------------------------------------------------------------ the camera
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
COL.objects.link(cam)
S.camera = cam
look = empty("look", (0, 4, 1.6))
con = cam.constraints.new("TRACK_TO")
con.target = look
con.track_axis, con.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
main = max(TR["chars"].items(), key=lambda kv: max(kv[1]["x"]) - min(kv[1]["x"]) if kv[1]["depth"] < 0.3 else -1)[1]


def mx(f):
    return (main["x"][min(N, max(1, f)) - 1] - X0) * U * 1.25


shots = [  # (second, camera position, look-at, lens): wide -> dolly in with the walker -> two-shot -> pull back
    (0.0, (-6, -26, 9), (0, 10, 2.0), 28),
    (4.0, (mx(int(T(4))) - 1, -14, 4), (mx(int(T(4))), 3, 1.7), 35),
    (10.0, (mx(int(T(10))) + 1, -9, 2.6), (mx(int(T(10))) + 1.5, 2, 1.6), 45),
    (18.0, (mx(int(T(18))) + 3, -8, 2.4), (mx(int(T(18))) + 2, 2, 1.6), 50),
    (24.0, (mx(int(T(24))) + 1, -12, 3.5), (mx(int(T(24))), 3, 1.7), 38),
    (TR["seconds"], (2, -24, 8), (2, 10, 2.2), 28),
]
for sec, pos, tgt, lens in shots:
    f = int(T(min(sec, TR["seconds"])))
    cam.location = pos
    cam.keyframe_insert("location", frame=f)
    look.location = tgt
    look.keyframe_insert("location", frame=f)
    cam.data.lens = lens
    cam.data.keyframe_insert("lens", frame=f)

# ------------------------------------------------------------------------------------------------ render
if os.environ.get("STAGE_STILLS"):                   # a few still frames to look at (no film)
    for f in [int(x) for x in os.environ["STAGE_STILLS"].split(",")]:
        S.frame_set(f)
        S.render.filepath = os.path.join(os.path.dirname(OUT), f"still_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    sys.exit(0)
frames = os.path.join(os.path.dirname(OUT), "frames")
os.makedirs(frames, exist_ok=True)
S.render.filepath = os.path.join(frames, "f_")
start = 1
done = sorted(f for f in os.listdir(frames) if f.startswith("f_") and f.endswith(".png"))
if done:                                             # resume: a stopped render goes on where it stopped
    start = max(1, len(done) - 1)
for f in range(start, N + 1):
    S.frame_set(f)
    S.render.filepath = os.path.join(frames, f"f_{f:04d}.png")
    bpy.ops.render.render(write_still=True)
    if f % 48 == 0:
        print(f"rendered {f}/{N}", flush=True)
aud = os.path.join(CARDS, "audio.wav")
cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(frames, "f_%04d.png")]
cmd += (["-i", aud, "-c:a", "aac", "-b:a", "160k", "-shortest"] if os.path.exists(aud) else [])
cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", OUT + ".part.mp4"]
subprocess.run(cmd, check=True)
os.replace(OUT + ".part.mp4", OUT)
print("film ready:", OUT)
