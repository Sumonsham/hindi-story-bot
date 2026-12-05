"""ORIGINAL CHARACTERS MADE ON THE PC (owner, 5 Dec 2026: "ager kono vector, asset use hobe na - sob PC theke
automatic generate hobe").

For every character of a story:
  1. a POSE GUIDE is drawn (an OpenPose skeleton standing straight, arms a little away from the body, legs apart -
     the same for everyone, so every character comes out in the same rig-ready pose);
  2. the local picture engine (ComfyUI on the NVIDIA card, DreamShaper 8 + the OpenPose ControlNet - all free, all
     on the PC) paints the character from the story's own description on a plain white background;
  3. the background is taken away (white connected to the edges) and the picture is CUT INTO PARTS along the
     skeleton we gave it: head, torso, upper arms, forearms (+ hands), thighs, shins (+ feet). Every limb part ends
     in a round joint that overlaps its neighbour, so a bending elbow or knee never opens a gap;
  4. rig.json records every part's file, its pivot (shoulder, elbow, hip, knee, neck) and where the eyes and the
     mouth are (for blinking and lip-sync in Blender).
The same name + the same description = the same seed = the same character in every scene of the story.

    <ComfyUI python> char_ai.py <story.json> <out_dir> [--server http://127.0.0.1:8188]
story.json: {"title": "...", "characters": [{"name", "gender", "age", "look"}]}
"""
import hashlib
import json
import math
import os
import sys
import time
import urllib.request

from PIL import Image, ImageDraw, ImageFilter

W, H = 512, 768
# OpenPose (COCO-18) order: 0 nose 1 neck 2 Rsho 3 Relb 4 Rwri 5 Lsho 6 Lelb 7 Lwri 8 Rhip 9 Rknee 10 Rank
#                           11 Lhip 12 Lknee 13 Lank 14 Reye 15 Leye 16 Rear 17 Lear   (R = the character's right)
LIMBS = [(1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13), (1, 0),
         (0, 14), (14, 16), (0, 15), (15, 17)]
COLORS = [(255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0),
          (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255),
          (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85)]


def skeleton(child=False):
    """the standing pose (pixels in a 512 x 768 picture); a child is shorter with a bigger head"""
    cx = W / 2
    top, foot = (150, 730) if child else (70, 735)
    hgt = foot - top
    hd = hgt * (0.2 if child else 0.14)                       # head height
    neck_y = top + hd * 1.05
    sh_y = neck_y + hgt * 0.035
    sh_w = hgt * (0.12 if child else 0.13)
    hip_y = top + hgt * (0.52 if child else 0.5)
    hip_w = hgt * 0.07
    arm = hgt * 0.17
    k = {}
    k[1] = (cx, neck_y)
    k[0] = (cx, top + hd * 0.55)
    k[14], k[15] = (cx - hd * 0.16, top + hd * 0.45), (cx + hd * 0.16, top + hd * 0.45)
    k[16], k[17] = (cx - hd * 0.36, top + hd * 0.5), (cx + hd * 0.36, top + hd * 0.5)
    k[2], k[5] = (cx - sh_w, sh_y), (cx + sh_w, sh_y)
    a = math.radians(24)                                       # the arms a little away from the body
    k[3] = (k[2][0] - arm * math.sin(a), k[2][1] + arm * math.cos(a))
    k[4] = (k[3][0] - arm * 0.92 * math.sin(a), k[3][1] + arm * 0.92 * math.cos(a))
    k[6] = (k[5][0] + arm * math.sin(a), k[5][1] + arm * math.cos(a))
    k[7] = (k[6][0] + arm * 0.92 * math.sin(a), k[6][1] + arm * 0.92 * math.cos(a))
    k[8], k[11] = (cx - hip_w, hip_y), (cx + hip_w, hip_y)
    leg = (foot - hip_y) * 0.5
    k[9], k[12] = (cx - hip_w * 1.25, hip_y + leg), (cx + hip_w * 1.25, hip_y + leg)
    k[10], k[13] = (cx - hip_w * 1.45, foot - 8), (cx + hip_w * 1.45, foot - 8)
    return {i: (round(x, 1), round(y, 1)) for i, (x, y) in k.items()}, hd


def pose_image(k, path):
    img = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, (a, b) in enumerate(LIMBS):
        c = tuple(int(v * 0.6) for v in COLORS[i % len(COLORS)])
        d.line([k[a], k[b]], fill=c, width=8)
    for i in range(18):
        x, y = k[i]
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=COLORS[i])
    img.save(path)
    return path


def seed_of(ch, title):
    return int(hashlib.sha1(f"{title}|{ch.get('name')}|{ch.get('look')}".encode("utf-8")).hexdigest()[:8], 16)


STYLE = ("character design for a high quality 2D animated film, semi-realistic natural human proportions, detailed "
         "soft painted shading, clean outlines, realistic Bengali Indian person, natural skin and fabric folds, full "
         "body from head to feet, standing straight facing the viewer, arms hanging a little away from the body, both "
         "hands EMPTY and open with the palms at the sides, nothing held, legs slightly apart, feet visible, plain pure white background, nothing else in the picture")
NEG = ("photo, 3d render, plastic, chibi, big head, blurry, extra arms, extra legs, extra fingers, missing hands, cropped "
       "feet, cut off, holding, holding objects, ball, pot, basket, towel in hand, props, stick, umbrella, bag in hand, cloth in hand, weapon, halo, ornament frame, "
       "mandala, decorative border, sparkles, text, watermark, logo, frame, multiple people, background scenery, grey "
       "background, gradient background, floor, shadow on the ground, nsfw")


def workflow(prompt, neg, seed, pose_name, prefix, ckpt, cnet):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["1", 1]}},
        "4": {"class_type": "LoadImage", "inputs": {"image": pose_name}},
        "5": {"class_type": "ControlNetLoader", "inputs": {"control_net_name": cnet}},
        "6": {"class_type": "ControlNetApplyAdvanced", "inputs": {"positive": ["2", 0], "negative": ["3", 0],
                                                                   "control_net": ["5", 0], "image": ["4", 0],
                                                                   "strength": 1.0, "start_percent": 0.0,
                                                                   "end_percent": 1.0}},
        "7": {"class_type": "EmptyLatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed, "steps": 26, "cfg": 7.0,
                                                   "sampler_name": "dpmpp_2m", "scheduler": "karras",
                                                   "positive": ["6", 0], "negative": ["6", 1],
                                                   "latent_image": ["7", 0], "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["1", 2]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}},
    }


def _post(server, path, data=None, timeout=60):
    req = urllib.request.Request(server + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def paint(server, comfy_dir, prompt, seed, pose_path, prefix, log=print):
    """one picture from the local ComfyUI -> its file path"""
    ckpts = os.listdir(os.path.join(comfy_dir, "models", "checkpoints"))
    ckpt = next((c for c in ckpts if "dreamshaper" in c.lower()), None) or next(c for c in ckpts if c.endswith(".safetensors"))
    cnet = next(c for c in os.listdir(os.path.join(comfy_dir, "models", "controlnet")) if "openpose" in c)
    inp = os.path.join(comfy_dir, "input", os.path.basename(pose_path))
    Image.open(pose_path).save(inp)
    wf = workflow(prompt, NEG, seed, os.path.basename(pose_path), prefix, ckpt, cnet)
    pid = _post(server, "/prompt", {"prompt": wf})["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(2)
        h = _post(server, f"/history/{pid}")
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                raise RuntimeError("ComfyUI: " + json.dumps(st.get("messages", ""))[:400])
            for node in h[pid].get("outputs", {}).values():
                for im in node.get("images", []):
                    p = os.path.join(comfy_dir, "output", im.get("subfolder", ""), im["filename"])
                    log(f"    painted in {time.time() - t0:.0f} s")
                    return p
    raise RuntimeError("ComfyUI did not finish in 15 minutes")


# ---------------------------------------------------------------------------------------------- cutting
_RB = None


def cut_out(src):
    """RGBA without the background: rembg (U2-Net, MIT, on the PC) first - it works on any background colour; the
    white-background flood fill when rembg is not installed"""
    try:
        from rembg import new_session, remove
        global _RB
        if _RB is None:                    # a SMALL model (~170 MB): the big default (1 GB) runs out of memory
            for nm in ("isnet-anime", "u2net"):
                try:
                    _RB = new_session(nm, providers=["CPUExecutionProvider"])
                    break
                except Exception:
                    continue
        out = remove(Image.open(src).convert("RGB"), session=_RB)
        if out.mode == "RGBA" and out.split()[3].getbbox():
            # the white gaps between an arm and the body (open to the outside) go too: the white background
            # reached from the picture's edges is cleared, whatever the AI kept
            from PIL import ImageChops
            outside = _cut_white(src).split()[3]
            out.putalpha(ImageChops.multiply(out.split()[3], outside))
            return out
    except Exception:
        pass
    return _cut_white(src)


def quality(rgba, k, hd_px=None):
    """a usable cut-out? one figure, about the size of the pose guide, not a box -> (ok, why)"""
    a = rgba.split()[3].point(lambda v: 255 if v > 128 else 0)
    bb = a.getbbox()
    if not bb:
        return False, "nothing left after the background was removed"
    w, h = rgba.size
    cover = sum(a.histogram()[255:]) / float(w * h)
    if cover > 0.55:
        return False, "the background was not removed (a box)"
    if cover < 0.05:
        return False, "the figure is too small"
    top_k = min(p[1] for p in k.values())
    bot_k = max(p[1] for p in k.values())
    if bb[3] - bb[1] < 0.75 * (bot_k - top_k):
        return False, "the figure is not full height"
    if bb[0] < 2 or bb[2] > w - 2:
        return False, "something touches the side edges (a prop or a frame)"
    # nothing big outside the body: a held stick, a cloth, a ball, a pot, a halo (the skirt / saree may be wide)
    hd = hd_px or (bot_k - top_k) * 0.15
    body = Image.new("L", rgba.size, 0)
    d = ImageDraw.Draw(body)
    for a_, b_ in ((2, 3), (3, 4), (5, 6), (6, 7), (8, 9), (9, 10), (11, 12), (12, 13), (1, 8), (1, 11), (2, 5), (8, 11)):
        d.line([k[a_], k[b_]], fill=255, width=int(hd * 0.95))
        for p_ in (k[a_], k[b_]):
            d.ellipse([p_[0] - hd * 0.5, p_[1] - hd * 0.5, p_[0] + hd * 0.5, p_[1] + hd * 0.5], fill=255)
    d.ellipse([k[0][0] - hd * 0.75, k[0][1] - hd * 0.85, k[0][0] + hd * 0.75, k[0][1] + hd * 0.7], fill=255)
    hip_y = (k[8][1] + k[11][1]) / 2
    cx = (k[8][0] + k[11][0]) / 2
    d.polygon([(cx - hd * 0.8, hip_y), (cx + hd * 0.8, hip_y), (cx + hd * 2.6, bot_k + hd * 0.3), (cx - hd * 2.6, bot_k + hd * 0.3)], fill=255)
    for p_ in (k[4], k[7]):                              # the open hands
        d.ellipse([p_[0] - hd * 0.6, p_[1] - hd * 0.3, p_[0] + hd * 0.6, p_[1] + hd * 0.9], fill=255)
    from PIL import ImageChops
    stray = ImageChops.subtract(a, body.filter(ImageFilter.MaxFilter(9)))
    ratio = sum(stray.histogram()[255:]) / float(max(1, sum(a.histogram()[255:])))
    if ratio > 0.09:
        return False, f"something big outside the body ({ratio:.0%}): a prop, a cloth or a frame"
    return True, ""


def _cut_white(src):
    """RGBA: the white background connected to the picture's edges becomes clear"""
    im = Image.open(src).convert("RGB")
    w, h = im.size
    px = im.load()
    bg = Image.new("L", (w, h), 0)
    bpx = bg.load()
    stack = [(x, y) for x in range(0, w, 4) for y in (0, h - 1)] + [(x, y) for y in range(0, h, 4) for x in (0, w - 1)]

    def light(c):
        return min(c) > 222 and max(c) - min(c) < 26
    while stack:
        x, y = stack.pop()
        if bpx[x, y] or not light(px[x, y]):
            continue
        bpx[x, y] = 255
        if x > 0:
            stack.append((x - 1, y))
        if x < w - 1:
            stack.append((x + 1, y))
        if y > 0:
            stack.append((x, y - 1))
        if y < h - 1:
            stack.append((x, y + 1))
    alpha = Image.eval(bg.filter(ImageFilter.MaxFilter(3)), lambda v: 255 - v).filter(ImageFilter.GaussianBlur(0.6))
    out = im.convert("RGBA")
    out.putalpha(alpha)
    return out


def _capsule(size, a, b, r):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.line([a, b], fill=255, width=int(2 * r))
    for p in (a, b):
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=255)
    return m


def _beyond(size, a, b, r, ext):
    """the hand / the foot: a round area just past the wrist / the ankle, along the limb"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1
    c = (b[0] + dx / ln * ext * 0.5, b[1] + dy / ln * ext * 0.5)
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse([c[0] - ext, c[1] - ext, c[0] + ext, c[1] + ext], fill=255)
    return m


def parts(rgba, k, hd, out_dir, name):
    """cut the character along the skeleton -> rig.json"""
    from PIL import ImageChops
    size = rgba.size
    alpha = rgba.split()[3]
    arm_r, leg_r = hd * 0.36, hd * 0.42
    defs = {   # part: (pivot keypoint, the mask)
        "upperarm_R": (2, _capsule(size, k[2], k[3], arm_r)),
        "forearm_R": (3, ImageChops.lighter(_capsule(size, k[3], k[4], arm_r * 0.9), _beyond(size, k[3], k[4], arm_r, hd * 0.42))),
        "upperarm_L": (5, _capsule(size, k[5], k[6], arm_r)),
        "forearm_L": (6, ImageChops.lighter(_capsule(size, k[6], k[7], arm_r * 0.9), _beyond(size, k[6], k[7], arm_r, hd * 0.42))),
        "thigh_R": (8, _capsule(size, k[8], k[9], leg_r)),
        "shin_R": (9, ImageChops.lighter(_capsule(size, k[9], k[10], leg_r * 0.9), _beyond(size, k[9], k[10], leg_r, hd * 0.5))),
        "thigh_L": (11, _capsule(size, k[11], k[12], leg_r)),
        "shin_L": (12, ImageChops.lighter(_capsule(size, k[12], k[13], leg_r * 0.9), _beyond(size, k[12], k[13], leg_r, hd * 0.5))),
    }
    head = Image.new("L", size, 0)
    ImageDraw.Draw(head).rectangle([0, 0, size[0], k[1][1] + hd * 0.05], fill=255)
    taken = Image.new("L", size, 0)
    for _n, (_p, m) in defs.items():
        taken = ImageChops.lighter(taken, m)
    torso = ImageChops.subtract(Image.new("L", size, 255), ImageChops.lighter(taken, head))
    # the torso keeps the round tops of the arms and legs under the joints (no hole when a limb swings)
    for j in (2, 5, 8, 11):
        ImageDraw.Draw(torso).ellipse([k[j][0] - arm_r, k[j][1] - arm_r, k[j][0] + arm_r, k[j][1] + arm_r], fill=255)
    rig = {"name": name, "size": list(size), "head_h": hd, "keypoints": {str(i): k[i] for i in k}, "parts": {}}
    order = ["thigh_L", "shin_L", "upperarm_L", "forearm_L", "thigh_R", "shin_R", "torso", "head", "upperarm_R",
             "forearm_R"]
    allp = dict(defs)
    allp["torso"] = (1, torso)
    allp["head"] = (1, head)
    os.makedirs(out_dir, exist_ok=True)
    for z, pn in enumerate(order):
        piv, m = allp[pn]
        a = ImageChops.multiply(alpha, m)
        bb = a.getbbox()
        if not bb:
            continue
        p = rgba.copy()
        p.putalpha(a)
        p = p.crop(bb)
        f = os.path.join(out_dir, f"{pn}.png")
        p.save(f)
        rig["parts"][pn] = {"file": os.path.basename(f), "box": list(bb), "pivot": list(k[piv]), "z": z}
    rig["face"] = {"eyes": [list(k[14]), list(k[15])], "mouth": [k[0][0], k[0][1] + hd * 0.22], "nose": list(k[0])}
    try:                                                     # the skin colour (for eyelids and the open mouth's edge)
        cx_, cy_ = int(k[0][0] + hd * 0.22), int(k[0][1] + hd * 0.05)
        px_ = [rgba.getpixel((cx_ + dx, cy_ + dy)) for dx in (-3, 0, 3) for dy in (-3, 0, 3)]
        px_ = [p_ for p_ in px_ if p_[3] > 200]
        rig["face"]["skin"] = [round(sum(p_[i] for p_ in px_) / len(px_) / 255.0, 3) for i in range(3)] if px_ else [0.8, 0.6, 0.45]
    except Exception:
        rig["face"]["skin"] = [0.8, 0.6, 0.45]
    with open(os.path.join(out_dir, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=1)
    return rig


def make_all(story, out_root, server, comfy_dir, log=print):
    os.makedirs(out_root, exist_ok=True)
    done = {}
    for ch in story.get("characters") or []:
        name = ch["name"]
        d = os.path.join(out_root, name)
        if os.path.exists(os.path.join(d, "rig.json")):          # (resume: already made)
            done[name] = d
            continue
        child = str(ch.get("age", "")).lower() in ("child", "kid", "boy", "girl")
        k, hd = skeleton(child)
        os.makedirs(d, exist_ok=True)
        pose = pose_image(k, os.path.join(d, f"pose_{'child' if child else 'adult'}.png"))
        who = (f"{'a little ' if child else 'an old ' if str(ch.get('age')).lower() == 'old' else 'a '}"
               f"{'girl' if child and str(ch.get('gender')).startswith('f') else 'boy' if child else 'woman' if str(ch.get('gender')).startswith('f') else 'man'}")
        prompt = f"{who}, {ch.get('look', '')}, {STYLE}"
        seed = seed_of(ch, story.get("title", ""))
        for attempt in range(3):                              # a bad picture is painted again (another seed)
            log(f"  {name}: painting ({attempt + 1}) ...")
            src = paint(server, comfy_dir, prompt, seed + 7919 * attempt, pose, f"sks_{name}", log)
            rgba = cut_out(src)
            ok, why = quality(rgba, k, hd)
            if ok:
                break
            log(f"  {name}: not usable - {why}")
        Image.open(src).save(os.path.join(d, "full.png"))
        rgba.save(os.path.join(d, "cutout.png"))
        parts(rgba, k, hd, d, name)
        done[name] = d
        log(f"  {name}: cut into parts")
    with open(os.path.join(out_root, "characters.json"), "w", encoding="utf-8") as f:
        json.dump({"title": story.get("title"), "characters": done}, f, ensure_ascii=False, indent=1)
    return done


if __name__ == "__main__":
    args = sys.argv[1:]
    server = args[args.index("--server") + 1] if "--server" in args else "http://127.0.0.1:8188"
    comfy = args[args.index("--comfy") + 1] if "--comfy" in args else os.path.join(os.getcwd(), "ComfyUI")
    st = json.load(open(args[0], encoding="utf-8"))
    make_all(st, args[1], server, comfy)
