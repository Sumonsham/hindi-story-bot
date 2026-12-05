"""THE 2.5D PAINTED STAGE (Blender) - the place painted on the PC becomes a world with depth, wind and water:

  * the painting is laid on a finely divided sheet and BENT BY ITS DEPTH (near things come forward), so the camera's
    slow dolly and pan give real parallax - near trees slide past the far hills;
  * its leaves sway and flutter (live_leaf.png) and its water ripples (live_water.png), right in the picture;
  * birds cross the sky, a few leaves drift down, the light warms slowly;
  * the story's characters (painted on the PC, cut-out rigs) stand on the ground with soft shadows, walk, talk,
    wave, run, blink and move their lips.

    blender --background --python stage_plate.py -- <story_dir> <out.mp4> [--fast]
story_dir: acting.json ("scene": the place's folder name under scenes/), the characters' rig folders, scenes/<id>/
"""
import json
import math
import os
import random
import subprocess
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cutout_rig as CR  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
STORY, OUT = os.path.abspath(argv[0]), os.path.abspath(argv[1])
FAST = "--fast" in argv
ACT = json.load(open(os.path.join(STORY, "acting.json"), encoding="utf-8"))
FPS = int(ACT.get("fps", 24))
N = int(round(float(ACT["seconds"]) * FPS))
SC = os.path.join(STORY, "scenes", ACT.get("scene", "scene1"))
WIND = float(ACT.get("wind", 0.6))
rnd = random.Random(11)

bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.frame_start, S.frame_end = 1, N
S.render.fps = FPS
S.render.engine = "BLENDER_EEVEE"
S.render.resolution_x, S.render.resolution_y = (960, 540) if FAST else (1280, 720)
S.eevee.taa_render_samples = 4 if FAST else 12
S.view_settings.view_transform = "Standard"
W = bpy.data.worlds.new("w")
S.world = W
W.use_nodes = True
W.node_tree.nodes["Background"].inputs[0].default_value = (0.7, 0.8, 0.9, 1)

# ------------------------------------------------------------------------------------------------ the camera
CAM_Z, CAM_Y, LENS = 2.2, -10.0, 35.0
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
S.collection.objects.link(cam)
S.camera = cam
cam.data.lens = LENS
cam.rotation_euler = (math.radians(90), 0, 0)
moves = ACT.get("camera") or [  # (second, x, y, lens): a slow push in, a drift with the action, a gentle pull back
    [0, -0.8, CAM_Y, 33], [ACT["seconds"] * 0.35, 0.2, CAM_Y + 1.4, 38], [ACT["seconds"] * 0.7, 0.9, CAM_Y + 1.8, 40],
    [ACT["seconds"], 0.0, CAM_Y + 0.4, 34]]
for sec, x, y, lens in moves:
    f = 1 + int(sec * FPS)
    cam.location = (x, y, CAM_Z)
    cam.keyframe_insert("location", frame=min(N, f))
    cam.data.lens = lens
    cam.data.keyframe_insert("lens", frame=min(N, f))

# ------------------------------------------------------------------------------------------------ the painted world
PD = 22.0                                           # the painting's distance from the camera's start
fov = 2 * math.atan(36.0 / (2 * 33.0))              # the widest lens used
pw = 2 * (PD - CAM_Y) * math.tan(fov / 2) * 1.35    # wide enough for the camera's moves
ph = pw * 9 / 16
bpy.ops.mesh.primitive_grid_add(x_subdivisions=240, y_subdivisions=135, size=1)
plate = bpy.context.object
plate.name = "painting"
plate.scale = (pw, ph, 1)
plate.rotation_euler = (math.radians(90), 0, 0)    # facing the camera
plate.location = (0, PD, CAM_Z + ph * 0.06)
bpy.ops.object.transform_apply(scale=True)


def tex(path, non_color=False):
    img = bpy.data.images.load(path)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


dimg = tex(os.path.join(SC, "depth.png"), True)
dt = bpy.data.textures.new("depth", "IMAGE")
dt.image = dimg
dm = plate.modifiers.new("depth", "DISPLACE")
dm.texture = dt
dm.texture_coords = "UV"
dm.strength = -float(ACT.get("depth_m", 7.0))     # near things come towards the camera
dm.mid_level = 0.0

m = bpy.data.materials.new("painting")
m.use_nodes = True
nt = m.node_tree
nt.nodes.clear()
L = nt.links.new
out = nt.nodes.new("ShaderNodeOutputMaterial")
uv = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
L(uv.outputs["UV"], sep.inputs[0])
tnode = nt.nodes.new("ShaderNodeValue")             # the time (seconds), keyed through the film
tnode.outputs[0].default_value = 0.0
tnode.outputs[0].keyframe_insert("default_value", frame=1)
tnode.outputs[0].default_value = N / FPS
tnode.outputs[0].keyframe_insert("default_value", frame=N)
for fc in (m.node_tree.animation_data.action.fcurves if m.node_tree.animation_data and
           hasattr(m.node_tree.animation_data.action, "fcurves") else []):
    for kp in fc.keyframe_points:
        kp.interpolation = "LINEAR"


def mask(path):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = tex(path, True)
    L(uv.outputs["UV"], n.inputs["Vector"])
    return n.outputs["Color"]


def wave(freq, k_axis, k, amp, phase=0.0):
    """amp * sin(2 pi freq t + k * axis + phase)"""
    a = nt.nodes.new("ShaderNodeMath"); a.operation = "MULTIPLY"; a.inputs[1].default_value = 2 * math.pi * freq
    L(tnode.outputs[0], a.inputs[0])
    b = nt.nodes.new("ShaderNodeMath"); b.operation = "MULTIPLY"; b.inputs[1].default_value = k
    L(k_axis, b.inputs[0])
    c = nt.nodes.new("ShaderNodeMath"); c.operation = "ADD"
    L(a.outputs[0], c.inputs[0]); L(b.outputs[0], c.inputs[1])
    c2 = nt.nodes.new("ShaderNodeMath"); c2.operation = "ADD"; c2.inputs[1].default_value = phase
    L(c.outputs[0], c2.inputs[0])
    s = nt.nodes.new("ShaderNodeMath"); s.operation = "SINE"
    L(c2.outputs[0], s.inputs[0])
    e = nt.nodes.new("ShaderNodeMath"); e.operation = "MULTIPLY"; e.inputs[1].default_value = amp
    L(s.outputs[0], e.inputs[0])
    return e.outputs[0]


def mul(a, b):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = "MULTIPLY"
    L(a, n.inputs[0]); L(b, n.inputs[1])
    return n.outputs[0]


def add2(a, b):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = "ADD"
    L(a, n.inputs[0]); L(b, n.inputs[1])
    return n.outputs[0]


leaf, water = mask(os.path.join(SC, "live_leaf.png")), mask(os.path.join(SC, "live_water.png"))
lbw = nt.nodes.new("ShaderNodeRGBToBW"); L(leaf, lbw.inputs[0])
wbw = nt.nodes.new("ShaderNodeRGBToBW"); L(water, wbw.inputs[0])
# leaves: a slow sway + a quick flutter that travels across the picture; water: rolling ripples
a_l = 0.0016 + 0.0026 * WIND
lx = add2(wave(0.33 + 0.1 * WIND, sep.outputs["Y"], 18.0, a_l), wave(1.4 + 0.6 * WIND, sep.outputs["X"], 90.0, a_l * 0.35, 1.3))
ly = wave(0.9, sep.outputs["X"], 40.0, a_l * 0.3)
wx = wave(0.45, sep.outputs["Y"], 160.0, 0.0012 + 0.0008 * WIND)
wy = wave(0.6, sep.outputs["X"], 55.0, 0.0006)
dx = add2(mul(lx, lbw.outputs[0]), mul(wx, wbw.outputs[0]))
dy = add2(mul(ly, lbw.outputs[0]), mul(wy, wbw.outputs[0]))
cmb = nt.nodes.new("ShaderNodeCombineXYZ")
L(dx, cmb.inputs["X"]); L(dy, cmb.inputs["Y"])
vadd = nt.nodes.new("ShaderNodeVectorMath"); vadd.operation = "ADD"
L(uv.outputs["UV"], vadd.inputs[0]); L(cmb.outputs[0], vadd.inputs[1])
pimg = nt.nodes.new("ShaderNodeTexImage")
pimg.image = tex(os.path.join(SC, "plate.png"))
pimg.extension = "EXTEND"
L(vadd.outputs[0], pimg.inputs["Vector"])
# glints on the water: a few short bright sparkles that come and go (a moving 4D noise, only its peaks)
gmap = nt.nodes.new("ShaderNodeMapping")
gmap.inputs["Scale"].default_value = (70, 260, 1)
L(uv.outputs["UV"], gmap.inputs[0])
gnz = nt.nodes.new("ShaderNodeTexNoise"); gnz.noise_dimensions = "4D"
gnz.inputs["Scale"].default_value = 1.0
gnz.inputs["Detail"].default_value = 1.0
L(gmap.outputs[0], gnz.inputs["Vector"])
gtm = nt.nodes.new("ShaderNodeMath"); gtm.operation = "MULTIPLY"; gtm.inputs[1].default_value = 0.8
L(tnode.outputs[0], gtm.inputs[0]); L(gtm.outputs[0], gnz.inputs["W"])
grp = nt.nodes.new("ShaderNodeValToRGB")
grp.color_ramp.elements[0].position, grp.color_ramp.elements[1].position = 0.70, 0.78
L(gnz.outputs["Fac"], grp.inputs[0])
gbw = nt.nodes.new("ShaderNodeRGBToBW"); L(grp.outputs[0], gbw.inputs[0])
gw = mul(gbw.outputs[0], wbw.outputs[0])
gmul = nt.nodes.new("ShaderNodeMath"); gmul.operation = "MULTIPLY"; gmul.inputs[1].default_value = 0.45
L(gw, gmul.inputs[0])
mixc = nt.nodes.new("ShaderNodeMixRGB"); mixc.blend_type = "ADD"
L(gmul.outputs[0], mixc.inputs[0]); L(pimg.outputs["Color"], mixc.inputs[1])
mixc.inputs[2].default_value = (1, 1, 1, 1)
em = nt.nodes.new("ShaderNodeEmission")
L(mixc.outputs[0], em.inputs[0])
L(em.outputs[0], out.inputs[0])
plate.data.materials.append(m)
# the time-key interpolation is linear (the wind never speeds up and slows down between the two keys)
try:
    for fc in m.node_tree.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
except Exception:
    pass

# ------------------------------------------------------------------------------------------------ life in the air
BIRD = bpy.data.materials.new("bird")
BIRD.use_nodes = True
BIRD.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.05, 0.04, 0.04, 1)
for i in range(4):
    z = CAM_Z + rnd.uniform(4.5, 7.5)
    b0 = bpy.data.objects.new(f"bird{i}", None)
    S.collection.objects.link(b0)
    b0.location = (-30 - i * 3.5, 15 + rnd.uniform(-2, 3), z)
    for side in (-1, 1):
        bpy.ops.mesh.primitive_plane_add(size=0.6)
        w = bpy.context.object
        w.data.materials.append(BIRD)
        w.parent = b0
        w.location = (0, side * 0.3, 0)
        for f in range(1, N + 1, 2):
            w.rotation_euler = (side * math.radians(38) * math.sin((f + i * 4) * 0.8), 0, 0)
            w.keyframe_insert("rotation_euler", frame=f)
    b0.keyframe_insert("location", frame=1)
    b0.location.x += 70
    b0.keyframe_insert("location", frame=N)

# ------------------------------------------------------------------------------------------------ the characters
SH = bpy.data.materials.new("shadow")
SH.use_nodes = True
SH.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0, 0, 0, 1)
SH.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.3
try:
    SH.surface_render_method = "BLENDED"
except Exception:
    pass
for c in ACT["chars"]:
    d_ = float(c.get("depth", 0.0))
    rg = CR.Rig(os.path.join(STORY, c["rig"]), float(c.get("height", 1.8)), x=float(c["x0"]), y=1.0 + d_ * 6.0,
                name=c["name"])
    rg.perform([dict(a) for a in c["actions"]], FPS, N)
    bpy.ops.mesh.primitive_circle_add(radius=0.42, vertices=32, fill_type="NGON", location=(0, 0, 0.02))
    sh = bpy.context.object
    sh.scale = (1, 0.3, 1)
    sh.data.materials.append(SH)
    sh.parent = rg.root

# ------------------------------------------------------------------------------------------------ render
frames = os.path.join(os.path.dirname(OUT), "frames")
os.makedirs(frames, exist_ok=True)
if os.environ.get("STAGE_STILLS"):
    for f in [int(x) for x in os.environ["STAGE_STILLS"].split(",")]:
        S.frame_set(f)
        S.render.filepath = os.path.join(os.path.dirname(OUT), f"still_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    sys.exit(0)
done = sorted(f for f in os.listdir(frames) if f.startswith("f_") and f.endswith(".png"))
start = max(1, len(done) - 1) if done else 1           # resume where a stopped render stopped
for f in range(start, N + 1):
    S.frame_set(f)
    S.render.filepath = os.path.join(frames, f"f_{f:04d}.png")
    bpy.ops.render.render(write_still=True)
    if f % 48 == 0:
        print(f"rendered {f}/{N}", flush=True)
aud = os.path.join(STORY, "audio.wav")
cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(frames, "f_%04d.png")]
cmd += (["-i", aud, "-c:a", "aac", "-b:a", "160k", "-shortest"] if os.path.exists(aud) else [])
cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", OUT + ".part.mp4"]
subprocess.run(cmd, check=True)
os.replace(OUT + ".part.mp4", OUT)
print("film ready:", OUT)
