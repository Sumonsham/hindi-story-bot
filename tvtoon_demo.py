"""DEMO - the VECTOR cartoon in the owner's model style (14 Dec 2026: he sent a Bengali horror-cartoon video and asked
for the same kind of look "dutor jonnoi" - for both bots - "ektu light bariye").

Two short scenes with our own vector villagers (real faces, sleeveless vests, dhoti / checked lungi, gamchha) in
HAND-PAINTED sets:
  1. cartoon bot - a sunny village path by a pond, two villagers talk, one laughs, drifting clouds, swaying palms;
  2. horror bot  - a rainy night at a village tea stall under a hurricane lantern, rain falling, a nervous talk.
2 Cloudflare pictures (the two sets, made once, kept in assets/rig/sets). Voices: Chirp (tests use only Chirp).
Nothing is posted. Run: workflow mode tvtoon_demo"""
import copy
import os
import subprocess

os.environ.setdefault("TVTOON_VOICE", "chirp")

import main as M          # noqa: E402
import extras            # noqa: E402
from tvtoon import characters as CH  # noqa: E402
from tvtoon import scene as SC  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "assets", "rig", "sets")
WORK = os.path.join(HERE, "work_tvdemo")
OUT = os.path.join(HERE, "assets", "qa")

PLACES = {"village_day": ("a sunny Bengal village path beside a lotus pond, coconut palms, mud houses with thatched "
                          "roofs, bright late morning", "pukur_ghat", "", 11.0, "kids"),
          "stall_night": ("a small village tea stall of bamboo and tin roof at night in heavy rain, a hurricane lantern "
                          "glowing inside, shelves with glass jars, a wooden bench in front, dark bamboo grove behind, "
                          "wet muddy road", "village_road", "", 21.5, "horror")}


def _sets():
    from PIL import Image
    from tvtoon import paintbg as PB
    out = {}
    for k, (place, loc, room, hour, look) in PLACES.items():
        p = os.path.join(SETS, k + "_hp.png")
        if not os.path.exists(p):
            pr = PB.prompt(place, "", (), hour, look, loc, room, "heavy rain" if "rain" in place else "")
            for attempt in range(2):
                try:
                    data = M.cf_request(M.CF_MODEL, (PB.NO_PEOPLE if attempt else "") + pr, None, w=1344, h=576,
                                        seed=4400 + attempt + len(out) * 10)
                    with open(p + ".raw", "wb") as f:
                        f.write(data)
                    im = Image.open(p + ".raw").convert("RGB")
                    n = PB.people(im)
                    M.log(f"tvtoon demo: painted {k}, painted people found: {n}")
                    im.save(p)
                    if not n:
                        break
                except Exception as e:
                    M.log(f"tvtoon demo: painting {k} failed: {str(e)[:120]}")
            if os.path.exists(p + ".raw"):
                os.remove(p + ".raw")
        out[k] = p if os.path.exists(p) else os.path.join(SETS, "village.png")
    return out


def _cast():
    """our own demo villagers (new designs from the library's bodies)"""
    def mk(cid, base, name, **kw):
        s = copy.deepcopy(CH.get(base))
        for k, v in kw.items():
            if isinstance(v, dict):
                s.setdefault(k, {}).update(v)
            else:
                s[k] = v
        s["name_bn"], s["name_en"] = name, name
        CH.SPECS[cid] = s
        return cid
    a = mk("demo_haru", "lib_k_driver_1b055", "হারু", costume={"type": "kurta_dhoti", "sleeve": "none"},
           accessories=["gamchha_waist", "gamchha_head"], age=40,
           colours={"kurta": "#4d5a2c", "dhoti": "#efe9dc", "gamchha_waist": "#2e9a6a", "gamchha_head": "#b8312f",
                    "skin": "#9a6444"}, face={"moustache": "thick"})
    b = mk("demo_nitai", "lib_k_kanai_e9984", "নিতাই", costume={"type": "kurta_dhoti", "sleeve": "none", "lower": "lungi"},
           accessories=["gamchha_neck"], age=35, hair={"style": "crop"},
           colours={"kurta": "#2b3f73", "dhoti": "#3d7a4a", "gamchha_neck": "#b8312f", "skin": "#a8704a"}, face={"beard": 0})
    c = mk("demo_bholanath", "lib_k_village_head_40c18", "ভোলানাথ", accessories=["glasses_round"])
    return a, b, c


def specs():
    st = _sets()
    haru, nitai, bhola = _cast()
    day = {"location": "pukur_ghat", "fps": 24, "aspect": "16:9", "size": [1280, 720], "subtitles": True, "look": "kids",
           "bg_image": st["village_day"], "cast": [{"id": haru, "x": 600}, {"id": nitai, "x": 1700}],
           "beats": [{"pause": 0.8, "shot": "wide"},
                     {"who": haru, "walk_to": 1250},
                     {"who": haru, "say": "কী রে নিতাই, আজ এত সকাল সকাল পুকুরপাড়ে?", "to": nitai, "emotion": "happy"},
                     {"who": nitai, "gesture": "shrug", "sec": 1.0},
                     {"who": nitai, "say": "মাছ ধরতে এসেছি গো, আজ বড় রুই উঠবেই!", "to": haru, "emotion": "happy"},
                     {"who": haru, "emotion": "laughing", "sec": 1.8, "shot": "wide"}]}
    night = {"location": "village_road", "fps": 24, "aspect": "16:9", "size": [1280, 720], "subtitles": True,
             "horror": True, "weather": "heavy rain at night", "world": {"hours": [[0, 21.5]], "weather": "rain"},
             "bg_image": st["stall_night"], "cast": [{"id": bhola, "x": 1500}, {"id": haru, "x": 1150}],
             "beats": [{"pause": 1.2, "shot": "wide"},
                       {"who": haru, "say": "এই বৃষ্টির রাতে বাঁশবনের রাস্তা দিয়ে একা ফিরব কী করে, ভোলাদা?",
                        "to": bhola, "emotion": "scared"},
                       {"who": bhola, "gesture": "point", "sec": 1.0},
                       {"who": bhola, "say": "ওই রাস্তায় রাতে কেউ যায় না রে হারু। লোকে বলে, ওখানে কে যেন দাঁড়িয়ে থাকে।",
                        "to": haru, "emotion": "scared"},
                       {"who": haru, "emotion": "scared", "sec": 1.6, "shot": "close"},
                       {"pause": 1.0, "shot": "wide"}]}
    return [("village_day", day), ("stall_night", night)]


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    clips = []
    for name, sp in specs():
        out = os.path.join(WORK, f"tv_{name}.mp4")
        M.log(f"tvtoon demo: scene {name}")
        SC.render(sp, out, work_dir=os.path.join(WORK, name), log=M.log)
        clips.append(out)
    lst = os.path.join(WORK, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(c)}'\n" for c in clips)
    full = os.path.join(WORK, "tv_full.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-b:a", "128k", full], check=True)
    small = os.path.join(OUT, "tvtoon_demo.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", full, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "24", "-c:a", "aac", "-b:a", "128k", small], check=True)
    M._qa_sheet(full, os.path.join(OUT, "tvtoon_demo.jpg"))
    M.log(f"tvtoon demo ready: {small} ({os.path.getsize(small) // 1024} KB)")
    tok = extras.env("TELEGRAM_BOT_TOKEN")
    if tok:
        try:
            import requests
            cid = extras.tg_chat_id(tok)
            with open(small, "rb") as fh:
                requests.post(f"https://api.telegram.org/bot{tok}/sendVideo", timeout=180,
                              data={"chat_id": cid, "caption": "নতুন ভেক্টর কার্টুন ডেমো: গ্রামের মানুষ, হাতে-আঁকা "
                                                               "জীবন্ত পটভূমি, বৃষ্টির রাত (কিছু পোস্ট হয়নি)"},
                              files={"video": fh})
        except Exception as e:
            M.log("tvtoon demo: Telegram skipped:", str(e)[:100])


if __name__ == "__main__":
    main()
