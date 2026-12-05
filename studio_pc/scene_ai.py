"""THE PAINTED WORLD, MADE ON THE PC (owner, 5 Dec 2026: "aro realistic - sob kichu aro realistic").

For every place of the story the local picture engine (ComfyUI + DreamShaper 8 on the NVIDIA card) paints a rich,
detailed background of THAT place - its time of day, weather, trees, water - with nobody in it (a first picture
768x432, then a second pass at 1152x648 for detail). Then:
  depth.png      how far every pixel is (MiDaS small, MIT, on the CPU) - Blender bends the picture by it, so a
                 moving camera sees real depth (near things slide past far things)
  live_leaf.png  where the leaves and plants are (they sway in the wind in Blender)
  live_water.png where the water is (it ripples and glints in Blender)

    <ComfyUI python> scene_ai.py <scenes.json> <out_dir> --comfy <ComfyUI folder>
scenes.json: {"title": "...", "scenes": [{"id": "pond", "place": "...", "time": "afternoon", "weather": "breezy"}]}
"""
import json
import os
import sys
import time
import urllib.request

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from char_ai import _post  # noqa: E402

STYLE = ("wide establishing shot, background painting for a high quality 2D animated film, rich detailed painted "
         "environment, natural realistic light and colours, atmospheric depth, soft clouds, eye level camera, a wide open "
         "flat dry earthen ground filling the whole bottom third of the picture (where people will stand, no water "
         "there), empty of people")
NEG = ("people, person, man, woman, child, character, face, crowd, animal, text, letters, watermark, logo, frame, "
       "border, blurry, low quality, photo, 3d render, distorted, tilted horizon")
MIDAS_URL = "https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx"


def workflow(prompt, seed, prefix, ckpt):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 768, "height": 432, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed, "steps": 26, "cfg": 7.0,
                                                   "sampler_name": "dpmpp_2m", "scheduler": "karras",
                                                   "positive": ["2", 0], "negative": ["3", 0],
                                                   "latent_image": ["4", 0], "denoise": 1.0}},
        "6": {"class_type": "LatentUpscaleBy", "inputs": {"samples": ["5", 0], "upscale_method": "bislerp",
                                                          "scale_by": 1.5}},
        "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed + 1, "steps": 18, "cfg": 6.5,
                                                   "sampler_name": "dpmpp_2m", "scheduler": "karras",
                                                   "positive": ["2", 0], "negative": ["3", 0],
                                                   "latent_image": ["6", 0], "denoise": 0.48}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["1", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def paint(server, comfy_dir, prompt, seed, prefix, log=print):
    ckpts = os.listdir(os.path.join(comfy_dir, "models", "checkpoints"))
    ckpt = next((c for c in ckpts if "dreamshaper" in c.lower()), None) or next(c for c in ckpts if c.endswith(".safetensors"))
    pid = _post(server, "/prompt", {"prompt": workflow(prompt, seed, prefix, ckpt)})["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < 1200:
        time.sleep(2)
        h = _post(server, f"/history/{pid}")
        if pid in h:
            if h[pid].get("status", {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI: " + json.dumps(h[pid]["status"].get("messages", ""))[-400:])
            for node in h[pid].get("outputs", {}).values():
                for im in node.get("images", []):
                    log(f"    painted in {time.time() - t0:.0f} s")
                    return os.path.join(comfy_dir, "output", im.get("subfolder", ""), im["filename"])
    raise RuntimeError("ComfyUI did not finish in 20 minutes")


def depth(rgb, model_dir, log=print):
    """near = 255, far = 0 (L image, the size of rgb)"""
    w, h = rgb.size
    try:
        import onnxruntime as ort
        mp = os.path.join(model_dir, "midas_small.onnx")
        if not os.path.exists(mp):
            log("    getting the depth model (MiDaS small, 66 MB) ...")
            urllib.request.urlretrieve(MIDAS_URL, mp + ".part")
            os.replace(mp + ".part", mp)
        s = ort.InferenceSession(mp, providers=["CPUExecutionProvider"])
        x = np.asarray(rgb.resize((256, 256), Image.BICUBIC), np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        out = s.run(None, {s.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0].reshape(256, 256)
        lo, hi = np.percentile(out, 2), np.percentile(out, 98)
        d = np.clip((out - lo) / (hi - lo + 1e-6), 0, 1)
        img = Image.fromarray((d * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    except Exception as e:
        log(f"    depth model not available ({str(e)[:80]}) - a simple ground-to-sky depth is used")
        g = np.linspace(0, 1, h, dtype=np.float32)[:, None].repeat(w, 1) ** 1.6
        img = Image.fromarray((g * 255).astype(np.uint8))
    return img.filter(ImageFilter.GaussianBlur(4))


def living_masks(rgb):
    """(leaf mask, water mask) as L images: leaves = green and leafy, water = blue in the lower part (never the sky)"""
    hsv = np.asarray(rgb.convert("HSV"), np.float32)
    H_, S_, V_ = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    h, w = H_.shape
    yy = np.arange(h)[:, None].repeat(w, 1) / float(h)
    leaf = (H_ >= 60) & (H_ <= 170) & (S_ >= 0.22) & (V_ >= 0.14)
    water = (H_ >= 165) & (H_ <= 255) & (S_ >= 0.12) & (V_ >= 0.22) & (yy > 0.5)
    g = np.asarray(rgb.convert("L").filter(ImageFilter.FIND_EDGES), np.float32)            # (water is smooth;
    busy = np.asarray(Image.fromarray(g.astype(np.uint8)).filter(ImageFilter.BoxBlur(9)), np.float32) > 38   # a boat
    water &= ~busy                                                                                  # is not)
    out = []
    for m in (leaf, water):
        im = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(7))
        out.append(im.filter(ImageFilter.GaussianBlur(3)))
    return out


def make_all(spec, out_root, server, comfy_dir, model_dir, log=print):
    os.makedirs(out_root, exist_ok=True)
    for i, sc in enumerate(spec.get("scenes") or []):
        d = os.path.join(out_root, sc.get("id") or f"scene{i + 1}")
        if os.path.exists(os.path.join(d, "plate.png")):
            continue
        os.makedirs(d, exist_ok=True)
        prompt = f"{sc.get('place', '')}, {sc.get('time', 'afternoon')} light, {sc.get('weather', '')}, {STYLE}"
        log(f"  {os.path.basename(d)}: painting the place ...")
        src = paint(server, comfy_dir, prompt, 1000 + 97 * i + len(spec.get("title", "")), f"sks_place_{i}", log)
        rgb = Image.open(src).convert("RGB").resize((1920, 1080), Image.LANCZOS)
        rgb.save(os.path.join(d, "plate.png"))
        depth(rgb, model_dir, log).save(os.path.join(d, "depth.png"))
        lf, wt = living_masks(rgb)
        lf.save(os.path.join(d, "live_leaf.png"))
        wt.save(os.path.join(d, "live_water.png"))
        log(f"  {os.path.basename(d)}: depth + living masks ready")


if __name__ == "__main__":
    a = sys.argv[1:]
    comfy = a[a.index("--comfy") + 1]
    models = a[a.index("--models") + 1] if "--models" in a else os.path.dirname(a[1])
    make_all(json.load(open(a[0], encoding="utf-8")), a[1], a[a.index("--server") + 1] if "--server" in a else
             "http://127.0.0.1:8188", comfy, models)
