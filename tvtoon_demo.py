"""DEMO 3 - the VECTOR cartoon again, upgraded (owner, 14 Dec 2026: "victor character rakhte bollam. Sudhu aro morden
r aro realistic banate bollam" + "background ... jibonto" + "background hatey aka").

The same little Gopal story acted by our tvtoon vector characters (style V4: thinner modern lines, no sack bellies,
a deeper lit relief with a rim of light) in two HAND-PAINTED empty sets (assets/rig/sets - made earlier, no new
pictures), with the living place: drifting clouds, swaying leaves, rippling water, birds under the open sky.
Voices: Chirp (the owner's rule: tests use Chirp only). Nothing is posted.
Run: workflow mode tvtoon_demo"""
import os
import subprocess

os.environ.setdefault("TVTOON_VOICE", "chirp")

import main as M          # noqa: E402
import extras            # noqa: E402
from tvtoon import scene as SC  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "assets", "rig", "sets")
WORK = os.path.join(HERE, "work_tvdemo")
OUT = os.path.join(HERE, "assets", "qa")
KING, GOPAL = "lib_k_proud_king_1_72c5b", "lib_k_kanai_e9984"


PLACES = {"court": ("a royal court hall of an 18th-century Bengal king, carved pillars, a red carpet down the "
                     "middle, a golden throne against the back wall, tall windows", "ghar", "court hall"),
          "village": ("a sunny Bengal village path beside a lotus pond, coconut palms, mud houses with thatched roofs",
                      "pukur_ghat", "")}


def _sets():
    """the two places painted ONCE in the new hand-painted style (2 Cloudflare pictures, kept), checked for painted
    people; the earlier sets are the fallback"""
    from PIL import Image
    from tvtoon import paintbg as PB
    out = {}
    for k, (place, loc, room) in PLACES.items():
        p = os.path.join(SETS, k + "_hp.png")
        if not os.path.exists(p):
            pr = PB.prompt(place, "", (), 11.0, "kids", loc, room)
            for attempt in range(2):
                try:
                    data = M.cf_request(M.CF_MODEL, (PB.NO_PEOPLE if attempt else "") + pr, None, w=1344, h=576,
                                        seed=4400 + attempt)
                    with open(p + ".raw", "wb") as f:
                        f.write(data)
                    im = Image.open(p + ".raw").convert("RGB")
                    n = PB.people(im)
                    M.log(f"tvtoon demo: painted {k} (hand-painted), painted people found: {n}")
                    im.save(p)
                    if not n:
                        break
                except Exception as e:
                    M.log(f"tvtoon demo: painting {k} failed: {str(e)[:120]}")
            if os.path.exists(p + ".raw"):
                os.remove(p + ".raw")
        out[k] = p if os.path.exists(p) else os.path.join(SETS, k + ".png")
    return out


def specs():
    st = _sets()
    court = {"location": "ghar", "fps": 24, "aspect": "16:9", "size": [1280, 720], "subtitles": True,
             "bg_image": st["court"],
             "cast": [{"id": KING, "x": 1650}, {"id": GOPAL, "x": 700}],
             "beats": [{"pause": 0.8, "shot": "wide"},
                       {"who": GOPAL, "walk_to": 1250, "with_prev": False},
                       {"who": GOPAL, "gesture": "namaste", "sec": 1.4},
                       {"who": KING, "say": "গোপাল, আজ এমন একটা কথা বলো, যা শুনে আমি হাসব আবার কাঁদব!", "to": GOPAL,
                        "emotion": "happy"},
                       {"who": GOPAL, "gesture": "shrug", "sec": 1.2},
                       {"who": GOPAL, "say": "মহারাজ, সে তো সহজ কাজ! কাল সকালেই দেখাব।", "to": KING,
                        "emotion": "happy"},
                       {"who": KING, "emotion": "laughing", "sec": 1.8, "shot": "wide"}]}
    village = {"location": "pukur_ghat", "fps": 24, "aspect": "16:9", "size": [1280, 720], "subtitles": True,
               "bg_image": st["village"],
               "cast": [{"id": GOPAL, "x": 600}],
               "beats": [{"pause": 0.6, "shot": "wide"},
                         {"who": GOPAL, "walk_to": 1500},
                         {"who": GOPAL, "say": "হাঁড়িতে আছে রসগোল্লা আর লঙ্কা, একসঙ্গে!", "emotion": "happy"},
                         {"who": GOPAL, "say": "মহারাজ রসগোল্লা খেয়ে হাসবেন, আর লঙ্কা খেয়ে কাঁদবেন! হা হা হা!",
                          "emotion": "laughing"},
                         {"who": GOPAL, "gesture": "wave", "sec": 2.0, "shot": "wide"},
                         {"pause": 1.0}]}
    return [("court", court), ("village", village)]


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
                              data={"chat_id": cid, "caption": "ভেক্টর কার্টুন ডেমো: নতুন চেহারা, হাতে-আঁকা জীবন্ত "
                                                               "পটভূমি (কিছু পোস্ট হয়নি)"},
                              files={"video": fh})
        except Exception as e:
            M.log("tvtoon demo: Telegram skipped:", str(e)[:100])


if __name__ == "__main__":
    main()
