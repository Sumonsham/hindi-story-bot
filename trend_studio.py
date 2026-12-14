"""TREND STUDIO - every cartoon is modelled on what is really being watched now (owner, 14 Dec 2026: "Ebar theke
amar moto noi. Youtube, facebook theke trending story bar kore sei onusare video banaben ... video ba golpo dekhe
kemon vabe, ki character kothai ki vabe animation hoyeche sei vabe niye apni banaben").

For each new episode (the night write run, slot by slot):
  1. TREND SCOUT - this week's most watched Bengali CARTOON videos on YouTube (YouTube's own search sorted by views,
     uploaded this week: extras.yt_trending; plus the day's trends.json) - live-action dramas, songs, films and
     shows the bot must never copy are left out; a video studied before is never used again; the three episodes of a
     day take three different videos.
  2. STORY ANALYST - Gemini WATCHES the video (its first 6 minutes, low resolution - the free API can watch a public
     YouTube video) and writes its TREND BLUEPRINT: why it is watched, the kind of story, the beats of its structure,
     the character roles (age, gender, look, clothes, manner), the places, the hook of the first seconds, the
     humour, the feeling, the pacing, and HOW IT IS ANIMATED (shots, camera, how the characters move and act, the
     backgrounds). Without the video, the title + tags + description give a smaller blueprint.
  3. The writer gets the blueprint as a STRICT model: the same kind of premise, the same structure, the same kinds
     of characters in the same kinds of places, the same kind of hook and humour - and the animation notes go into
     each scene's blocking / nature -> the tvtoon AI director (kidsbot: ep['trend_anim']).
  4. ORIGINALITY GUARD - the plot, names, lines and title of the trending video are NEVER copied (YouTube's reused
     content / copyright rules, Facebook's originality rules would take the channel's money away): Gemini compares
     the finished story with the video's own plot (kept only for this check) - too close -> written again once.

Facebook: Meta gives no way (no API) to look into other pages' Reels, and the bot never logs in anywhere - the
Facebook side is our own page's numbers (growth_report / brain). TREND_STUDIO=0 turns it all off."""
import datetime as dt
import json
import os
import re

import requests

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
QUERIES = ["bangla cartoon", "বাংলা কার্টুন", "bangla cartoon golpo", "রূপকথার গল্প কার্টুন", "bangla funny cartoon",
           "bhuter cartoon bangla", "thakurmar jhuli cartoon", "bengali moral stories cartoon"]
CARTOON = re.compile(r"(?i)cartoon|কার্টুন|animation|animated|anime|রূপকথা|rupkotha|thakurmar|ঠাকুরমার|golpo|গল্প|"
                     r"fairy|moral stor|bhoot|ভূত|panchatantra|পঞ্চতন্ত্র|gopal|গোপাল")
NOT_CARTOON = re.compile(r"(?i)natok|নাটক|natak|telefilm|funny video|prank|vlog|live|news|খবর|song|গান|music video|"
                         r"full movie|সিনেমা|cinema|trailer|reaction|squad|short film|web ?series|podcast|islamic|"
                         r"ইসলামিক|waz|ওয়াজ|tiktok|dj\b|dihan|দিহান|sofik|সফিক|palli gram|পল্লী গ্রাম")


def on():
    return os.environ.get("TREND_STUDIO", "1") != "0"


def _now():
    return dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(p, d):
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def is_cartoon(title):
    t = str(title or "")
    return bool(CARTOON.search(t)) and not NOT_CARTOON.search(t)


# ------------------------------------------------------------------------------------------- 1. the trend scout
def candidates(assets_dir, log=print, fresh=True):
    """this week's most watched cartoon videos [{id, title, views}] (most watched first, never one used before)"""
    used = set((_load(os.path.join(assets_dir, "trend_models.json")).get("used") or {}).keys())
    rows = {}
    tr = _load(os.path.join(assets_dir, "trends.json"))
    today = _now().date()
    for k, d in tr.items():
        if not (isinstance(d, dict) and str(k).startswith("cartoon_")):
            continue
        try:
            age = (today - dt.date.fromisoformat(str(d.get("date")))).days
        except Exception:
            continue
        if age > 4:
            continue
        for v in d.get("real") or []:
            if isinstance(v, dict) and v.get("id"):
                rows[v["id"]] = v
    if fresh:
        try:
            import extras
            for v in extras.yt_trending("cartoon", "bn", max_n=25, queries=QUERIES):
                rows[v["id"]] = v
        except Exception as e:
            log("  trend scout: YouTube search skipped:", str(e)[:100])
    out = [v for v in rows.values() if v["id"] not in used and is_cartoon(v.get("title"))
           and int(v.get("views") or 0) >= int(os.environ.get("TREND_MIN_VIEWS") or 20000)]
    out.sort(key=lambda v: -int(v.get("views") or 0))
    return out


# ----------------------------------------------------------------------------------------- 2. the story analyst
BLUEPRINT = """You are the story analyst and animation director of a Bengali children's cartoon channel. You are
WATCHING a much-watched Bengali cartoon video (title: "{title}", {views:,} views this week). Study it closely - what
happens, who is in it, where, and how it is animated - so that our studio can make OUR OWN ORIGINAL episode with the
same appeal. Answer ONLY JSON (English, short and concrete):
{{"why_watched": "why families watch this (the pull of it) - 1-2 sentences",
  "genre": "e.g. funny ghost story / moral family drama / magic fairy tale / animal fable / school comedy",
  "premise_type": "the KIND of situation it is built on, in general words (not its exact plot)",
  "structure": ["5-8 beats of how its story is built, in GENERAL words (setup, problem, twist, ...)"],
  "characters": [{{"role": "e.g. greedy landlord / clever little girl / funny ghost", "age": "child / young / adult /
                  old", "gender": "male / female", "look": "body, face, hair", "clothes": "what they wear",
                  "manner": "how they move, talk and react"}}],
  "places": ["the kinds of places, with time of day and weather"],
  "hook": "what the first 5-10 seconds show and say to hold the viewer",
  "humour": "what kind of jokes / funny moments",
  "emotion": "the feeling it leaves (and where the emotional peak is)",
  "pacing": "how fast it moves, scene length, how long a talk goes on",
  "dialogue": "how the characters talk (dialect, catch-phrases style, narrator or not)",
  "animation": {{"style": "the drawing style and colours", "shots": "the usual shots and how often they change",
                "camera": "camera moves", "acting": "how the characters move, gesture and show feelings",
                "backgrounds": "what the backgrounds look like and what moves in them", "effects": "effects used"}},
  "title_pattern": "how its title is built (words, emotion, brackets) - no copying of the title",
  "their_plot": "its exact plot in 3 sentences (ONLY used to make sure we do NOT copy it)",
  "do_not_copy": ["its own names, catch-phrases, signature characters or anything that is clearly theirs"]}}"""


def _gemini(parts, key, models, log, video=False, timeout=420):
    cfg = {"temperature": 0.3, "responseMimeType": "application/json"}
    if video:
        cfg["mediaResolution"] = "MEDIA_RESOLUTION_LOW"
    for m in models:
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{m}:generateContent", headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": parts}], "generationConfig": cfg}, timeout=timeout)
            if not r.ok:
                log(f"  trend studio: {m} answered {r.status_code}")
                continue
            txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
            m_ = re.search(r"\{.*\}", txt, re.S)
            if m_:
                return json.loads(m_.group(0))
        except Exception as e:
            log("  trend studio:", str(e)[:100])
    return None


def blueprint(v, key, models, log=print):
    """the trend blueprint of one video (watched; or from its page facts if it cannot be watched)"""
    title, views = str(v.get("title", ""))[:140], int(v.get("views") or 0)
    parts = [{"fileData": {"fileUri": f"https://www.youtube.com/watch?v={v['id']}"},
              "videoMetadata": {"startOffset": "0s", "endOffset": f"{int(os.environ.get('TREND_WATCH_SEC') or 360)}s"}},
             {"text": BLUEPRINT.format(title=title, views=views)}]
    bp = _gemini(parts, key, models, log, video=True)
    how = "watched"
    if not isinstance(bp, dict) or not bp.get("structure"):
        how = "read"
        facts = ""
        try:
            import extras
            meta = extras.yt_video_meta(v["id"])
            facts = json.dumps(meta, ensure_ascii=False)[:1500] if meta else ""
        except Exception:
            pass
        bp = _gemini([{"text": BLUEPRINT.replace("You are\nWATCHING", "You are READING ABOUT").format(title=title, views=views)
                       + "\nYou cannot see the video; use its title and these page facts, and say only what they "
                         "support (general words): " + facts}], key, models, log)
    if not isinstance(bp, dict):
        return None
    bp["_src"] = {"id": v["id"], "title": title, "views": views, "how": how}
    return bp


def pick(assets_dir, slot_key, key, models, log=print):
    """the blueprint for this slot (made once per slot, kept in assets/trend_models.json)"""
    path = os.path.join(assets_dir, "trend_models.json")
    db = _load(path)
    slots = db.setdefault("slots", {})
    if slot_key in slots and isinstance(slots[slot_key], dict):
        return slots[slot_key]
    if not key:
        return None
    day = str(slot_key).split("@")[0]
    taken = {s.get("_src", {}).get("id") for k, s in slots.items() if str(k).startswith(day) and isinstance(s, dict)}
    for v in [c for c in candidates(assets_dir, log) if c["id"] not in taken][:3]:
        bp = blueprint(v, key, models, log)
        db.setdefault("used", {})[v["id"]] = {"day": day, "title": v.get("title", "")[:120], "views": v.get("views")}
        if bp:
            slots[slot_key] = bp
            for k in sorted(slots)[:-30]:                     # (the last 30 slots are kept)
                slots.pop(k, None)
            _save(path, db)
            log(f"  trend studio: modelled on a trending cartoon ({bp['_src']['how']}): {bp['_src']['title'][:70]} "
                f"({int(bp['_src']['views'] or 0):,} views)")
            return bp
    _save(path, db)
    log("  trend studio: no trending cartoon could be studied for this slot")
    return None


# ------------------------------------------------------------------------------------------ 3. the writer's rule
def rule(bp, myth=False):
    if not bp:
        return ""
    J = lambda x: json.dumps(x, ensure_ascii=False)
    chars = "; ".join(f"{c.get('role')} ({c.get('age')} {c.get('gender')}, {c.get('look')}, wears {c.get('clothes')}, "
                      f"{c.get('manner')})" for c in (bp.get("characters") or [])[:6] if isinstance(c, dict))
    an = bp.get("animation") or {}
    head = ("\nTODAY'S TREND MODEL - A STRICT RULE (our channel now makes what families are really watching this week; "
            "this blueprint comes from studying a much-watched Bengali cartoon):\n")
    if myth:
        head = ("\nTODAY'S TREND MODEL (the subject of this episode is fixed - take from this blueprint only the hook, "
                "the pacing, the humour, the way people talk and the way it is animated):\n")
    return (head
            + f"* why families watch it: {bp.get('why_watched', '')}\n"
            + ("" if myth else f"* the kind of story: {bp.get('genre', '')} - {bp.get('premise_type', '')}\n"
               f"* build it on the same structure: {J(bp.get('structure') or [])}\n"
               f"* the same KINDS of characters (our own names and faces): {chars}\n"
               f"* the same kinds of places: {J(bp.get('places') or [])}\n")
            + f"* the hook of the first seconds: {bp.get('hook', '')}\n"
            + f"* humour: {bp.get('humour', '')}; feeling: {bp.get('emotion', '')}\n"
            + f"* pacing: {bp.get('pacing', '')}; how people talk: {bp.get('dialogue', '')}\n"
            + f"* how it is animated (write every scene's 'blocking', 'nature' and every character's 'behaviour' so "
              f"that our animation moves the same way): shots {an.get('shots', '')}; camera {an.get('camera', '')}; "
              f"acting {an.get('acting', '')}; backgrounds {an.get('backgrounds', '')}\n"
            + f"* the title: built like theirs ({bp.get('title_pattern', '')}) but our own words\n"
            + "* ORIGINALITY (absolute): our OWN plot events, names, lines, jokes and title - never its plot, never its "
              f"names or catch-phrases, nothing of: {J(bp.get('do_not_copy') or [])}. Same appeal, a new story.\n")


def anim_note(bp):
    """the animation notes for the tvtoon AI director (short)"""
    an = (bp or {}).get("animation") or {}
    s = "; ".join(f"{k}: {an.get(k)}" for k in ("acting", "shots", "camera") if an.get(k))
    return s[:500]


# ------------------------------------------------------------------------------------- 4. the originality guard
def too_close(story, bp, key, models, log=print):
    """(True, why) when our story copies the trending video's plot / names / lines"""
    if not bp or not key or not bp.get("their_plot"):
        return False, ""
    ours = json.dumps({"title": story.get("title"), "summary": story.get("summary"),
                       "lines": [str(l.get("text", "")) for sc in (story.get("scenes") or [])[:8]
                                 for l in (sc.get("lines") or [])[:6]]}, ensure_ascii=False)[:5000]
    ans = _gemini([{"text": "A trending cartoon's plot: " + str(bp.get("their_plot"))[:800] + "\nIts own names / "
                    "phrases: " + json.dumps(bp.get("do_not_copy") or [], ensure_ascii=False)[:400] + "\nIts title: "
                    + str((bp.get("_src") or {}).get("title", ""))[:140] + "\n\nOUR new story: " + ours + "\n\nSame KIND of "
                    "story, structure and character types is allowed and wanted. Is our story a COPY - the same chain of "
                    "specific events, the same names, the same lines or catch-phrases, or nearly the same title? Answer "
                    "ONLY JSON: {\"copy\": true/false, \"why\": \"one sentence\"}"}], key, models, log, timeout=120)
    if isinstance(ans, dict) and ans.get("copy") is True:
        return True, str(ans.get("why", ""))[:200]
    return False, ""
