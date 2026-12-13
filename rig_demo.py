"""DEMO 2 - the painted PUPPET RIG (owner, 14 Dec 2026: "Etai creativity nei. Low effort. Ami jibonto cartoon
character animation chai ... cartoon gulo purely original movement korbe"; he chose the free rig).

The same little Gopal story as demo 1, now ACTED: Gopal walks into the court (planted feet), greets the king with
folded hands, the king speaks and points at him, Gopal shrugs and answers, the king laughs; on the village path Gopal
walks while the narrator speaks, thinks with his hand at his chin, points, laughs holding his belly and waves.
Mouths follow the voices (Rhubarb + Bengali vowels), eyes blink, the place lives (leaves, water, birds).
Model sheets from rig_art.py (assets/rig/<name>/front_a.png, side_a.png - limbs spread for a clean cut).
Voices: Gemini (the bot's own voices; gTTS only if Gemini cannot). Nothing is posted.
Run: workflow mode rig_demo  (or: python rig_demo.py)"""
import math
import os
import subprocess
import wave

import numpy as np

import main as M
import extras
import paintrig as PR
import rigscene as RS

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "assets", "rig")
WORK = os.path.join(HERE, "work_rigdemo")
OUT = os.path.join(HERE, "assets", "qa")
FPS = 25

VOICES = {"Raja": ("Charon", "a dignified, warm Bengali king, deep voice, amused"),
          "Gopal": ("Puck", "Gopal Bhar, a witty plump Bengali jester, playful and quick"),
          "narrator": ("Iapetus", "a warm Bengali storyteller for children")}
COURT = [("Raja", "গোপাল, আজ এমন একটা কথা বলো, যা শুনে আমি হাসব আবার কাঁদব!", "playful"),
         ("Gopal", "মহারাজ, সে তো সহজ কাজ! কাল সকালেই দেখাব।", "confident")]
VILLAGE = [("narrator", "পরদিন সকালে গোপাল গুনগুন করতে করতে রাজসভার দিকে চলল।", "warm"),
           ("Gopal", "হাঁড়িতে আছে রসগোল্লা আর লঙ্কা, একসঙ্গে!", "sly"),
           ("Gopal", "মহারাজ রসগোল্লা খেয়ে হাসবেন, আর লঙ্কা খেয়ে কাঁদবেন! হা হা হা!", "laughing"),
           ("narrator", "সেই কথা শুনে গোটা রাজসভা হেসে লুটোপুটি খেল।", "happy")]


def _cut(name, view):
    """the model sheet without its background (cached next to it)"""
    from PIL import Image
    src = os.path.join(ART, name, view + ".png")
    out = os.path.join(ART, name, view + "_cut.png")
    if not os.path.exists(out):
        from rembg import new_session, remove
        o = remove(Image.open(src).convert("RGB"), session=new_session("isnet-anime"))
        o.save(out)
    return np.array(Image.open(out).convert("RGBA"))


def _dur(p):
    with wave.open(p) as w:
        return w.getnframes() / float(w.getframerate())


def _voice(who, text, emo, path):
    voice, persona = VOICES[who]
    try:
        if M.gemini_line(text, (voice, persona), emo, "bn", path) and os.path.exists(path):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ar", "44100", "-ac", "1",
                            path + ".n.wav"], check=True)
            os.replace(path + ".n.wav", path)
            return "gemini"
    except Exception as e:
        M.log(f"rig demo: Gemini voice failed ({str(e)[:100]}) - demo voice")
    from gtts import gTTS
    gTTS(text, lang="bn").save(path + ".mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path + ".mp3", "-ar", "44100", "-ac", "1", path],
                   check=True)
    return "gtts"


def _scene_audio(lines, tag, gap=0.45, start=0.6):
    """record the lines, place them on one track; returns (wav, [(t0, t1, who, text)], total)"""
    timing, wavs, t = [], [], start
    for k, (who, text, emo) in enumerate(lines):
        p = os.path.join(WORK, f"{tag}_{k}.wav")
        if not os.path.exists(p):
            src = _voice(who, text, emo, p)
            M.log(f"rig demo: line {tag}/{k + 1} voice = {src}")
        d = _dur(p)
        timing.append((t, t + d, who, text))
        wavs.append((p, t))
        t += d + gap
    return wavs, timing


def _mix(wavs, total, out):
    inputs, filt = [], []
    for k, (w, st) in enumerate(wavs):
        inputs += ["-i", w]
        filt.append(f"[{k}]adelay={int(st * 1000)}|{int(st * 1000)}[a{k}]")
    mix = "".join(f"[a{k}]" for k in range(len(wavs)))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex",
                    ";".join(filt) + f";{mix}amix=inputs={len(wavs)}:normalize=0,apad",
                    "-t", f"{total:.2f}", "-ar", "44100", "-ac", "2", out], check=True)


def _mouths(actor_by_name, timing, wav):
    import cartoon25d
    import lipsync_bn as LB
    env = cartoon25d.voice_envelope(wav, FPS)
    try:
        cues = LB.rhubarb_cues(wav)
    except Exception:
        cues = None
    for (t0, t1, who, text) in timing:
        a = actor_by_name.get(who)
        if a is None:
            continue
        arr, _ = LB.line_track(text, t0, t1, env, FPS, cues)
        f0 = int(t0 * FPS)
        for k, v in enumerate(arr):
            a.mouth[f0 + k] = tuple(float(x) for x in v)
        a.talks.append((t0, t1))


def _camera(keys):
    """keys: [(t, cx, cy, zoom)] -> camera(t) with slow-in / slow-out between the keys"""
    keys = sorted(keys)

    def cam(t):
        if t <= keys[0][0]:
            return keys[0][1:]
        for (ta, *a), (tb, *b) in zip(keys[:-1], keys[1:]):
            if ta <= t <= tb:
                u = RS.ease((t - ta) / max(1e-6, tb - ta))
                return tuple(x + (y - x) * u for x, y in zip(a, b))
        return keys[-1][1:]
    return cam


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    M.WORK = WORK
    M.log("rig demo: cutting the model sheets into body parts")
    rigs = {}
    for n in ("gopal", "raja"):
        rigs[n] = {"front": PR.Rig(_cut(n, "front_a"), "front", n), "side": PR.Rig(_cut(n, "side_a"), "side", n)}
        M.log(f"rig demo: {n}: {len(rigs[n]['front'].layers)} parts, face {rigs[n]['front'].face['src']}, "
              f"{len(rigs[n]['front'].sprites)} face shapes")
    from PIL import Image
    clips = []
    # ------------------------------------------------------------ scene 1: the court
    wavs, tm = _scene_audio(COURT, "court", start=5.4)
    (r0, r1, _, _), (g0, g1, _, _) = tm
    total = g1 + 3.4
    a_wav = os.path.join(WORK, "court.wav")
    _mix(wavs, total, a_wav)
    raja = RS.Actor("Raja", rigs["raja"], x=700, ground_y=545, height=410)
    gop = RS.Actor("Gopal", rigs["gopal"], x=-90, ground_y=545, height=330)
    gop.walks = [(0.5, 4.0, -90, 330)]
    gop.acts = [(4.2, 5.4, "namaste", {}), (r0 + 0.2, r1, "face", {"face": 1}),
                (r1 - 0.6, r1 + 0.4, "nod", {}),
                (g0, g0 + 1.3, "shrug", {}), (g0 + 1.4, g1 - 0.2, "talk_beat", {"arm": "b"}),
                (g1 + 0.2, g1 + 2.6, "laugh", {})]
    gop.look = [(r0, r1, 1)]
    raja.acts = [(4.4, 5.3, "nod", {}), (r0, r0 + 0.45 * (r1 - r0), "talk_beat", {"arm": "a"}),
                 (r0 + 0.5 * (r1 - r0), r1 + 0.3, "point", {"side": -1}),
                 (g0 + 0.3, g1, "hips", {}), (g1 + 0.1, g1 + 2.8, "laugh", {})]
    raja.look = [(g0, g1, -1), (0.8, 4.0, -1)]
    _mouths({"Raja": raja, "Gopal": gop}, tm, a_wav)
    cam = _camera([(0, 512, 300, 1.25), (3.6, 512, 300, 1.25), (5.0, 520, 330, 1.45), (r0 + 0.3, 600, 300, 1.8),
                   (r1, 610, 300, 1.85), (g0 + 0.2, 400, 310, 1.8), (g1, 390, 310, 1.85), (g1 + 0.8, 520, 320, 1.4),
                   (total, 520, 320, 1.35)])
    bg = np.array(Image.open(os.path.join(ART, "sets", "court.png")).convert("RGB"))
    out1 = os.path.join(WORK, "rig_court.mp4")
    M.log("rig demo: acting scene 1 (the court)")
    RS.render_scene(bg, [raja, gop], total, a_wav, out1, camera=cam, log=M.log, place="royal court hall indoors")
    clips.append(out1)
    # ------------------------------------------------------------ scene 2: the village path
    wavs, tm = _scene_audio(VILLAGE, "village", start=0.5)
    (n0, n1, _, _), (p0, p1, _, _), (q0, q1, _, _), (m0, m1, _, _) = tm
    total = m1 + 1.0
    a_wav = os.path.join(WORK, "village.wav")
    _mix(wavs, total, a_wav)
    gop2 = RS.Actor("Gopal", rigs["gopal"], x=60, ground_y=500, height=300)
    walk_end = max(n1 + 0.2, 4.0)
    gop2.walks = [(0.3, walk_end, 60, 560)]
    laugh_at = q1 - 1.6
    gop2.acts = [(p0, p0 + 0.55 * (p1 - p0), "think", {}), (p0 + 0.6 * (p1 - p0), p1 + 0.2, "point", {"side": 1}),
                 (q0, laugh_at, "talk_beat", {"arm": "a"}), (laugh_at, m0 + 1.6, "laugh", {}),
                 (m0 + 1.8, total, "wave", {})]
    _mouths({"Gopal": gop2}, tm, a_wav)
    keys = [(0, 160, 300, 1.6)]
    for k in range(1, 11):
        t = 0.3 + (walk_end - 0.3) * k / 10
        keys.append((t, 60 + 500 * k / 10 + 60, 300, 1.6))
    keys += [(p0 + 0.3, 560, 320, 1.95), (q1, 560, 320, 2.1), (m0 + 0.5, 540, 300, 1.5), (total, 520, 290, 1.4)]
    bg = np.array(Image.open(os.path.join(ART, "sets", "village.png")).convert("RGB"))
    out2 = os.path.join(WORK, "rig_village.mp4")
    M.log("rig demo: acting scene 2 (the village path)")
    RS.render_scene(bg, [gop2], total, a_wav, out2, camera=_camera(keys), log=M.log,
                    place="village path beside a pond outdoors")
    clips.append(out2)
    # ------------------------------------------------------------ join, small copy, QA sheet, Telegram
    lst = os.path.join(WORK, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(c)}'\n" for c in clips)
    full = os.path.join(WORK, "rig_demo_full.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", full],
                   check=True)
    small = os.path.join(OUT, "rig_demo.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", full, "-vf", "scale=1280:-2", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "24", "-c:a", "aac", "-b:a", "128k", small], check=True)
    M._qa_sheet(full, os.path.join(OUT, "rig_demo.jpg"))
    M.log(f"rig demo ready: {small} ({os.path.getsize(small) // 1024} KB)")
    tok = extras.env("TELEGRAM_BOT_TOKEN")
    if tok:
        try:
            import requests
            cid = extras.tg_chat_id(tok)
            with open(small, "rb") as fh:
                requests.post(f"https://api.telegram.org/bot{tok}/sendVideo", timeout=180,
                              data={"chat_id": cid, "caption": "পাপেট রিগ ডেমো: চরিত্র হাঁটে, হাত নাড়ে, কথা বলে "
                                                               "(কিছু পোস্ট হয়নি)"},
                              files={"video": fh})
        except Exception as e:
            M.log("rig demo: Telegram skipped:", str(e)[:100])


if __name__ == "__main__":
    main()
