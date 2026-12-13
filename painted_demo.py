"""DEMO of the painted 2D cartoon (owner, 14 Dec 2026: "Kemon hobe ekta demo din"). Nothing is posted.

A short Gopal Bhar scene (2 places, 3 painted shots, 6 lines): the story's own cast sheet + 3 shot paintings from
Cloudflare (4 pictures), a free demo voice (gTTS - the real videos keep the Gemini voices, the demo does not use
their daily limit), every shot brought alive by cartoon25d (kids mode). Saves assets/qa/painted_demo.mp4 (small) and
assets/qa/painted_demo.jpg, and sends the video to the owner on Telegram.
Run: workflow mode painted_demo  (or: python painted_demo.py)"""
import os
import subprocess
import wave

os.environ.setdefault("CARTOON_STYLE", "2d")
os.environ.setdefault("C25D_KIDS", "1")
os.environ.setdefault("C25D_FEAR", "0")
os.environ.setdefault("C25D_DIP", "0")
os.environ.setdefault("C25D_ACT", "1")
os.environ.setdefault("C25D_LOCK", "1")

import main as M          # noqa: E402  (the bot's own picture makers, style and cast sheet)
import extras            # noqa: E402
import cartoon25d        # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "work_demo")
OUT_DIR = os.path.join(HERE, "assets", "qa")

STORY = {
    "setting": "a Bengal village and King Krishnachandra's court in Krishnanagar, 18th century, bright daytime",
    "characters": [
        {"name": "Gopal", "gender": "male", "age": "adult", "look": "Gopal Bhar, a short plump cheerful Bengali man "
         "with a round face, a small tuft of hair (tiki) on a shaved head, a thin moustache, a white dhoti and an "
         "orange kurta with a cream shawl, barefoot"},
        {"name": "Raja", "gender": "male", "age": "adult", "look": "King Krishnachandra, a tall dignified Bengali king "
         "with a neat black beard, a gold and white turban with a jewel, a rich blue silk sherwani with gold "
         "embroidery, pearl necklace, golden slippers"},
    ],
}
SCENES = [
    {"place": "the royal court hall with carved pillars, red carpets and soft sunlight", "mood": "happy",
     "shots": [("Raja sits on his golden throne smiling and pointing at Gopal, Gopal stands before him with folded "
                "hands, medium wide shot", ["Raja", "Gopal"])],
     "lines": [("Raja", "গোপাল, আজ এমন একটা কথা বলো, যা শুনে আমি হাসব আবার কাঁদব!"),
               ("Gopal", "মহারাজ, সে তো সহজ কাজ! কাল সকালেই দেখাব।")]},
    {"place": "a sunny village path beside a pond with lotus flowers and coconut trees", "mood": "funny",
     "shots": [("Gopal walks happily along the village path carrying a small clay pot, full body, side view",
                ["Gopal"]),
               ("Gopal laughs with his hand on his belly, close medium shot, the pond behind him", ["Gopal"])],
     "lines": [("narrator", "পরদিন সকালে গোপাল একটা মাটির হাঁড়ি নিয়ে রাজসভার দিকে চলল।"),
               ("Gopal", "হাঁড়িতে আছে রসগোল্লা আর লঙ্কা, একসঙ্গে!"),
               ("Gopal", "মহারাজ রসগোল্লা খেয়ে হাসবেন, আর লঙ্কা খেয়ে কাঁদবেন! হা হা হা!"),
               ("narrator", "সেই কথা শুনে গোটা রাজসভা হেসে লুটোপুটি খেল।")]},
]


def _say(text, path):
    from gtts import gTTS
    mp3 = path + ".mp3"
    gTTS(text, lang="bn").save(mp3)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ar", "44100", "-ac", "2", path], check=True)


def _dur(p):
    with wave.open(p) as w:
        return w.getnframes() / float(w.getframerate())


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    M.WORK = WORK
    cast = M.Cast(STORY)
    seed = 20261214
    M.log("demo: the story's cast sheet")
    M.make_cast_sheet(cast, os.path.join(WORK, "cast.jpg"), seed)
    clips = []
    for i, sc in enumerate(SCENES):
        shots = []
        for g, (action, names) in enumerate(sc["shots"]):
            p = os.path.join(WORK, f"shot_{i}_{g}.jpg")
            M.log(f"demo: painting scene {i + 1} shot {g + 1}")
            if M.make_image(cast, action, sc["place"], names, p, seed + 7 * i + g):
                shots.append(p)
        if not shots:
            raise RuntimeError("no picture could be painted (Cloudflare limit?)")
        wavs, talk, t = [], [], 0.25
        for k, (who, text) in enumerate(sc["lines"]):
            w = os.path.join(WORK, f"line_{i}_{k}.wav")
            _say(text, w)
            d = _dur(w)
            talk.append((t, t + d, who == "narrator", "happy", text))
            wavs.append((w, t))
            t += d + 0.35
        total = t + 0.4
        audio = os.path.join(WORK, f"scene_{i}.wav")
        inputs, filt = [], []
        for k, (w, st) in enumerate(wavs):
            inputs += ["-i", w]
            filt.append(f"[{k}]adelay={int(st * 1000)}|{int(st * 1000)}[a{k}]")
        mix = "".join(f"[a{k}]" for k in range(len(wavs)))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex",
                        ";".join(filt) + f";{mix}amix=inputs={len(wavs)}:normalize=0,apad",
                        "-t", f"{total:.2f}", "-ar", "44100", "-ac", "2", audio], check=True)
        # a new painted shot when the next line starts (as in the real videos)
        segments = [(shots[min(k, len(shots) - 1)], 0.0 if k == 0 else max(0.0, talk[k][0] - 0.2))
                    for k in range(min(len(talk), max(len(shots), 1)))]
        meta = {"place": sc["place"], "ambience": [], "ghost_names": [],
                "actions": [a for a, _ in sc["shots"]], "speakers": [w for w, _ in sc["lines"]],
                "cast_sheet": cast.ref, "cast_names": [c["name"] for c in cast.chars.values()]}

        def _cut(pic, w_, h_):
            import numpy as np
            from rembg import remove
            return np.array(remove(pic, only_mask=True).convert("L").resize((w_, h_)))
        out = os.path.join(WORK, f"clip_{i}.mp4")
        M.log(f"demo: bringing scene {i + 1} alive")
        cartoon25d.render_scene(segments, audio, out, i, sc["mood"], talk=talk, meta=meta, W=1280, H=720, FPS=25,
                                SR=44100, cutout_fn=_cut, log=M.log)
        clips.append(out)
    lst = os.path.join(WORK, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(c)}'\n" for c in clips)
    full = os.path.join(WORK, "demo_full.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", full],
                   check=True)
    small = os.path.join(OUT_DIR, "painted_demo.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", full, "-vf", "scale=960:-2", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "96k", small], check=True)
    M._qa_sheet(full, os.path.join(OUT_DIR, "painted_demo.jpg"))
    for f in sorted(os.listdir(WORK)):                     # the paintings too (for the review)
        if f.startswith(("shot_", "cast")) and f.endswith(".jpg"):
            subprocess.run(["cp", os.path.join(WORK, f), os.path.join(OUT_DIR, "painted_demo_" + f)], check=False)
    M.log(f"demo ready: {small} ({os.path.getsize(small) // 1024} KB)")
    tok, = [extras.env("TELEGRAM_BOT_TOKEN")]
    if tok:
        try:
            import requests
            cid = extras.tg_chat_id(tok)
            with open(small, "rb") as fh:
                requests.post(f"https://api.telegram.org/bot{tok}/sendVideo", timeout=120,
                              data={"chat_id": cid, "caption": "নতুন আঁকা 2D কার্টুনের ডেমো (কিছু পোস্ট হয়নি; "
                                                               "ডেমোর গলা সাধারণ, আসল ভিডিওতে Gemini-র গলা)"},
                              files={"video": fh})
        except Exception as e:
            M.log("demo: Telegram skipped:", str(e)[:100])


if __name__ == "__main__":
    main()
