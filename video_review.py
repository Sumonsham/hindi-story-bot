"""THE DIRECTOR'S LAST LOOK (owner, 14 Dec 2026: "Nijey video dekhe tar por analysis kore post korun" - after a 2 PM
horror video whose pictures did not follow the story: painted giant people behind the cartoon cast, cast standing on a
table, rain inside a hall, white rings in the air).

Before anything is posted, the finished video is WATCHED: 16 frames spread over the whole film (each with its time,
the scene's place and the line being said at that moment) go to Gemini with the story's own summary. For every frame
it answers: does the picture show THIS story's moment (place, time, people, mood)? It names every visible fault
(painted people behind our cast, someone standing on furniture, a person cut off, rain indoors, rings in the air,
empty or broken picture, a wrong-looking person, no fear in a horror moment) and gives the film a score out of 10.

  * every fault is logged, written to work/video_review.json and sent to the owner on Telegram in Bengali;
  * a film that clearly does NOT tell the story (score < VIDEO_REVIEW_MIN, default 3, or >= 40 % of the frames with
    a severe fault) is NOT posted - the run stops like the quality gate (the self-healing run makes it once more);
  * no key / no answer = the review is skipped and said so (never a fake pass). VIDEO_REVIEW=0 turns it off."""
import base64
import json
import os
import re
import subprocess

import requests

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest"]

ASK = """You are the director of a Bengali {kind} series, giving the FINISHED episode its last look before it is posted.
The story: {summary}
Below are {n} frames from the whole film, in order. Before each frame: its time, the place of that scene and what is
being said at that moment.
Judge strictly but fairly, like a human viewer:
* does each frame show THIS story's moment (the right kind of place, time of day, the people of the scene, the mood)?
* faults to name (only when clearly visible): "story" (the picture shows something else than the moment),
  "background" (a painted person / giant figure / hands behind our drawn cartoon people), "scale" (our people
  standing on a table / furniture, or tiny / huge for the place), "frame" (a person cut off by the edge so that only a
  body without head is seen), "weather" (rain inside a room, rings / circles floating in the air), "broken" (an
  empty, black, frozen or garbled picture), "cast" (a person clearly drawn against the story - woman as man, adult as
  child), "mood" ({mood_rule}).
Answer ONLY JSON:
{{"score": 1-10 (10 = a professional episode that tells this story well),
  "frames": [{{"t": seconds, "fits_story": true/false, "faults": [{{"kind": "...", "how_bad": 1-3, "what": "short
  English"}}]}}],
  "summary_bn": "2-3 short Bengali sentences for the owner: what is good, what is wrong"}}"""


def on():
    return os.environ.get("VIDEO_REVIEW", "1") != "0"


def _dur(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def _frame(path, t, out):
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                        "scale=640:-2", "-q:v", "5", out], capture_output=True, timeout=120)
    return r.returncode == 0 and os.path.exists(out)


def review(video, story, moments, work, kind="horror", log=print, n=16):
    """moments(t) -> (place, line) at second t of the film. -> report dict or None (skipped)"""
    key = os.environ.get("GEMINI_API_KEY")
    if not on() or os.environ.get("MOCK") == "1" or not key or not os.path.exists(video):
        return None
    d = _dur(video)
    if d < 20:
        return None
    parts, times = [], []
    for k in range(n):
        t = d * (0.03 + 0.94 * k / max(1, n - 1))
        f = os.path.join(work, f"review_{k:02d}.jpg")
        if not _frame(video, t, f):
            continue
        place, line = ("", "")
        try:
            place, line = moments(t)
        except Exception:
            pass
        parts.append({"text": f"Frame at {t:.0f} s - place: {str(place)[:160]} - said: {str(line)[:160]}"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(open(f, "rb").read()).decode()}})
        times.append(t)
    if len(times) < 6:
        return None
    summ = str(story.get("summary") or story.get("logline") or story.get("title") or "")[:900]
    mood_rule = ("a horror moment that looks bright, cheerful and not frightening at all" if kind == "horror"
                 else "a sad or dark picture in a happy children's moment")
    parts.append({"text": ASK.format(kind=kind, summary=summ, n=len(times), mood_rule=mood_rule)})
    for m in (os.environ.get("VIDEO_REVIEW_MODELS") or ",".join(MODELS)).split(","):
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{m.strip()}:generateContent", headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": parts}],
                                    "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
                              timeout=300)
            if not r.ok:
                log(f"  director's last look: {m} answered {r.status_code}")
                continue
            txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
            j = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
        except Exception as e:
            log("  director's last look:", str(e)[:100])
            continue
        fr = [f for f in (j.get("frames") or []) if isinstance(f, dict)]
        severe = [f for f in fr if (f.get("fits_story") is False) or
                  any(int((x or {}).get("how_bad") or 1) >= 3 for x in (f.get("faults") or []))]
        score = float(j.get("score") or 0)
        rep = {"score": score, "frames": fr, "severe_share": round(len(severe) / max(1, len(fr)), 2),
               "summary_bn": str(j.get("summary_bn") or "")[:600], "model": m.strip()}
        lim = float(os.environ.get("VIDEO_REVIEW_MIN") or 3)
        rep["pass"] = not (score and score < lim) and rep["severe_share"] < 0.4
        try:
            with open(os.path.join(work, "video_review.json"), "w", encoding="utf-8") as f_:
                json.dump(rep, f_, ensure_ascii=False, indent=1)
        except Exception:
            pass
        faults = {}
        for f in fr:
            for x in f.get("faults") or []:
                if isinstance(x, dict) and x.get("kind"):
                    faults[x["kind"]] = faults.get(x["kind"], 0) + 1
        log(f"  director's last look: {score:.0f}/10, frames not fitting the story {rep['severe_share']:.0%}, "
            f"faults {faults} -> {'post' if rep['pass'] else 'NOT posted'}")
        return rep
    log("  director's last look: no answer - skipped (not a pass)")
    return None


def moments_from(scene_parts, part_times, subs_by_part=None):
    """a moments(t) function from the bot's scene list and the part start times"""
    def f(t):
        i = 0
        for k, st in enumerate(part_times or []):
            if st <= t:
                i = k
        sp = scene_parts[min(i, len(scene_parts) - 1)] if scene_parts else {}
        line = ""
        lines = [ln for ln in (sp.get("lines") or []) if str(ln.get("text", "")).strip()]
        subs = (subs_by_part or {}).get(i) or []
        rel = t - (part_times[i] if part_times else 0)
        for k, s in enumerate(subs):
            if s[0] <= rel and k < len(lines):
                line = lines[k].get("text", "")
        if not line and lines:
            line = lines[0].get("text", "")
        return sp.get("place", ""), line
    return f
