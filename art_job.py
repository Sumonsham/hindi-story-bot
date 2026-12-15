"""Owner-ordered art test (15 Dec 2026, "ja ja lagbe setar jonno apni Cloudflare theke nin ... cartoon bot use korun").

Reads <dir>/job.json (a list of pictures: name, prompt, refs, w, h, seed, cut) and makes each missing picture with
Cloudflare FLUX.2 klein (the cartoon bot's key), the refs sent as input_image_0..3. A figure on a plain background
is also cut out (<name>_cut.png). Hard cap: job.json max_pictures. Nothing is posted; nothing goes into production.
"""
import base64
import io
import json
import os
import sys
import time

import numpy as np
import requests
from PIL import Image

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"


def accounts():
    out = []
    for suf in ("", "_2"):
        a, t = os.environ.get("CF_ACCOUNT_ID" + suf, ""), os.environ.get("CF_API_TOKEN" + suf, "")
        if a and t:
            out.append((a, t))
    return out


def _jpeg(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((504, 504))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=92)
    return b.getvalue()


def cutout(rgb):
    import cv2
    a = np.asarray(rgb.convert("RGB")).astype(np.int16)
    h, w = a.shape[:2]
    bg = np.median(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]), axis=0)
    near = (np.abs(a - bg).sum(axis=2) < 46).astype(np.uint8)
    mask = np.zeros((h + 2, w + 2), np.uint8)
    for (x, y) in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if near[y, x] == 1:
            cv2.floodFill(near, mask, (x, y), 2)
    alpha = np.where(near == 2, 0, 255).astype(np.uint8)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return Image.fromarray(np.dstack([np.asarray(rgb.convert("RGB")), alpha]), "RGBA")


def main(d):
    job = json.load(open(os.path.join(d, "job.json")))
    cap = int(job.get("max_pictures", 8))
    used, report = 0, []
    acc = accounts()
    if not acc:
        print("no Cloudflare key - nothing made")
        return 1
    for j in job["jobs"]:
        out = os.path.join(d, j["name"] + ".png")
        if os.path.exists(out):
            report.append({"name": j["name"], "ok": True, "cached": True})
            continue
        ok = False
        for attempt in range(2):
            if used >= cap:
                break
            fields = {"prompt": (None, j["prompt"][:2000]), "width": (None, str(j["w"])),
                      "height": (None, str(j["h"])), "seed": (None, str(j.get("seed", 1) + attempt))}
            for k, rp in enumerate(j.get("refs", [])[:4]):
                fields[f"input_image_{k}"] = (f"r{k}.jpg", _jpeg(os.path.join(d, rp)), "image/jpeg")
            a, t = acc[min(attempt, len(acc) - 1)]
            r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{a}/ai/run/{MODEL}",
                              headers={"Authorization": f"Bearer {t}"}, files=fields, timeout=180)
            img = (r.json().get("result") or {}).get("image") if r.ok else None
            if img:
                used += 1
                im = Image.open(io.BytesIO(base64.b64decode(img))).convert("RGB")
                im.save(out)
                if j.get("cut"):
                    cutout(im).save(os.path.join(d, j["name"] + "_cut.png"))
                ok = True
                print(f"{j['name']}: ok {im.size}", flush=True)
                break
            print(f"{j['name']}: HTTP {r.status_code} {r.text[:200]}", flush=True)
            if r.status_code == 429:
                time.sleep(20)
        report.append({"name": j["name"], "ok": ok})
    json.dump({"pictures_used": used, "report": report}, open(os.path.join(d, "report.json"), "w"), indent=1)
    print("pictures used:", used)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
