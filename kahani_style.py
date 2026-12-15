"""KAHANI STYLE - every cartoon is a story in the style of the owner's reference script, built on what is trending NOW
(owner, 15 Dec 2026 18:10: the reference script 'लालची ब्राह्मण (Lalchi Brahman) Hindi Kahaniya Animated Stories' -
"Script ta valo kore analysis korun, eta amar cartoon story engine e implement korbo. R golpo internet, youtube theke
cartoon video search kore ei reference er deoa video er moto story generate korte hobe r sei onusare video hobe. Ami je
subject category bolechilam segulo r thakbe na. Internet, google, facebook, youtube theke sob theke trending topic niye
ei style script onujayi apni video banaben").

1. THE STYLE (REFERENCE, below) - what the reference script does, distilled into rules for our writer: a family
   moral drama ('kahaniya' / 'golper cartoon'), grown-up everyday people, a 12-beat structure (ordinary life and a
   daydream -> a comic slap back to reality -> an unfair setback -> the low point in a humble room -> a scheme ->
   the disguise -> the scheme works -> the big temptation -> the two leads split -> greed grows -> the consequence ->
   the planted advice pays off -> the return and the hug), present-tense narration that SHOWS what is on screen
   (where we are, what each person looks like and wears when first seen, what they do), short quick dialogue, a
   line of advice planted early and paid off at the end, an archetype title ('লোভী ...').
2. THE TOPIC - no fixed subject categories any more: today's trending topics in India are collected
   (Google Trends' daily list, Google News, YouTube's most watched story cartoons of this week; Facebook gives no
   way to look into other pages, so its side is our own page's numbers in brain / growth_report) and Gemini picks ONE
   that a family moral story can grow from - only its SITUATION or THEME (a gold-price rise -> a greedy jeweller; fog
   and late trains -> a station porter), never a real person, never a tragedy, politics, religion against religion,
   crime victims or news events retold. The three episodes of a day take three different topics
   (assets/kahani_topics.json remembers them).
3. THE WRITER gets the premise + the style as a STRICT rule; the visual narration goes into the story's own fields
   (place, nature, blocking, the characters' look / clothes / behaviour), so the tvtoon engine draws what is said.

KAHANI_STYLE=0 = the old category programme. KAHANI_TOPICS=0 = the style without the trending topic."""
import datetime as dt
import json
import os
import random
import re
import xml.etree.ElementTree as ET

import requests

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 "
                    "Safari/537.36"}
# what to search on YouTube: animated story cartoons like the reference
QUERIES = ["bangla golpo cartoon", "bangla cartoon golpo", "rupkothar golpo cartoon", "bengali moral stories cartoon",
           "hindi kahaniya cartoon", "moral stories cartoon hindi", "lalchi cartoon kahani", "bangla moral golpo animation"]
BAD_TOPIC = re.compile(r"(?i)\b(?:murder\w*|killed|dead|death|died|rape\w*|suicide|accident\w*|blast|attack\w*|"
                       r"terror\w*|riots?|war|elections?|bjp|congress|tmc|modi|mamata|minister\w*|vote\w*|arrest\w*|"
                       r"court|hindu\w*|muslim\w*|mosque|church)\b|খুন|মৃত্যু|মারা গেল|ধর্ষণ|আত্মহত্যা|দুর্ঘটনা|"
                       r"নির্বাচন|মন্ত্রী|গ্রেফতার")

# ------------------------------------------------------------------------------------------------- 1. the style
REFERENCE = {
    "genre": "family moral drama told as an animated story ('golper cartoon' / 'kahaniya'), for all ages: grown-up "
             "everyday people, a little comedy, real feeling, a clear moral shown through what happens",
    "beats": [
        "1 ORDINARY LIFE + A DREAM: the two leads (brothers / friends / husband-wife / neighbours) at their everyday "
        "work in a real place; one says a big hope aloud; they stop, smile, and we SEE their daydream",
        "2 THE COMIC SLAP: someone shoves them or shouts - they jump out of the dream",
        "3 THE UNFAIR SETBACK: a boss / landlord / customer blames them (often wrongly) and throws them out",
        "4 THE LOW POINT: at night in their small humble room (one telling detail, e.g. a god's picture on the wall) "
        "they talk - nobody respects us; an old saying of their mother / father is remembered (THE ADVICE, planted)",
        "5 THE SCHEME: they decide on a clever, slightly wrong shortcut to money / respect and go to a new town",
        "6 THE DISGUISE / NEW LIFE: describe how they now look (clothes, hair, props) and the new place they set up in",
        "7 IT WORKS: people come; a funny moment shows the trick working; money and gifts pile up",
        "8 THE BIG TEMPTATION / TEST: a rich or royal offer (a king, a zamindar, a rich merchant) - one lead refuses",
        "9 THE SPLIT: the two leads argue; one has truly changed (the advice has become real for him), the other "
        "walks off to grab more",
        "10 GREED GROWS: the greedy one tricks two or three townspeople out of more (each a short funny scene) and plans "
        "to run away",
        "11 THE CONSEQUENCE: alone on a lonely road / forest he meets real danger (robbers, a flood, a trap) and is "
        "helpless",
        "12 THE PAY-OFF + RETURN: he remembers THE ADVICE, does it with his whole heart, the danger turns away in a "
        "believable way; he understands, goes back, says sorry; they hug - the moral is SHOWN, never preached by the "
        "narrator",
    ],
    "narration": "present tense, short sentences that SHOW the screen: start every scene by saying where we are "
                 "('রাজু আর দীপু এখন চম্পকনগরে।'), describe each person the FIRST time we see them (clothes, hair, "
                 "glasses, what they carry), and say what people DO (stop work and look up smiling; pushes them out; "
                 "sits down with folded hands) - the narrator is the camera, not a lecturer",
    "dialogue": "short, direct, quick back-and-forth; everyday words; feelings said plainly; a touch of comedy; each "
                "side character (boss, shopkeeper, jeweller, king, minister, robbers) has one clear manner",
    "cast": "two leads + 5-8 side characters who each get one short scene; at least one powerful person and one "
            "danger",
    "places": "5-8 real places, each its own scene: a workplace (garage / shop / field / factory), a small room, a "
              "big tree outside a town, a market street with shops, a palace or rich house, a lonely road or forest",
    "title": "an archetype + its flaw or quality, like 'লোভী ব্রাহ্মণ' (Greedy Brahmin): 'লোভী ...', 'চালাক ...', "
             "'অহংকারী ...', 'গরিব ...', 'সৎ ...', 'হিংসুটে ...' + the person's trade - 2-4 words",
    "length": "about 8-10 minutes: 45-70 lines (narration + dialogue)",
}


def style_rule(premise=None):
    R = REFERENCE
    out = ("\nTHE CHANNEL'S STORY STYLE - A STRICT RULE (studied from the owner's reference script, an animated "
           "'kahaniya' story):\n"
           f"* KIND: {R['genre']}.\n"
           "* BUILD IT ON THESE 12 BEATS (same order; our own people, place and events):\n  - "
           + "\n  - ".join(R["beats"]) + "\n"
           f"* NARRATION: {R['narration']}.\n"
           f"* DIALOGUE: {R['dialogue']}.\n"
           f"* CAST: {R['cast']}.  PLACES: {R['places']}.\n"
           f"* TITLE: {R['title']}.  LENGTH: {R['length']}.\n"
           "* FOR OUR ANIMATION (fill the story's fields from what the narrator says): every scene's 'place' is the "
           "real place, 'nature' its time / weather / what moves, 'blocking' who stands where and moves where; every "
           "character's description gives age, body, face, hair, CLOTHES and props exactly as the narrator describes "
           "them, and 'behaviour' how he / she moves; a disguise is a NEW look for the same person (say it).\n"
           "* NEVER: blood, gore, a killing shown, mocking any religion or caste, real living people, brand names.\n")
    if premise:
        out += ("\nTODAY'S STORY - FROM WHAT IS TRENDING NOW (build the 12 beats on this premise; the trend is only its "
                f"situation, never a real person or a news event retold):\n{premise}\n")
    return out


# ------------------------------------------------------------------------------------------------- 2. the topic
def _get(url, timeout=20):
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
        return r.text if r.ok else ""
    except Exception:
        return ""


def google_trends(geo="IN", n=20):
    """today's trending searches in India (Google Trends' public daily RSS)"""
    out = []
    for url in (f"https://trends.google.com/trending/rss?geo={geo}", f"https://trends.google.com/trends/trendingsearches/daily/rss?geo={geo}"):
        txt = _get(url)
        if not txt:
            continue
        try:
            root = ET.fromstring(txt)
            for it in root.iter("item"):
                t = (it.findtext("title") or "").strip()
                if t and t not in out:
                    out.append(t)
        except Exception:
            continue
        if out:
            break
    return out[:n]


def google_news(n=20):
    """today's top Google News headlines (Bengali + English India)"""
    out = []
    for url in ("https://news.google.com/rss?hl=bn&gl=IN&ceid=IN:bn", "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"):
        txt = _get(url)
        try:
            for it in ET.fromstring(txt).iter("item"):
                t = re.sub(r"\s+-\s+[^-]+$", "", (it.findtext("title") or "").strip())
                if t and t not in out:
                    out.append(t)
        except Exception:
            continue
    return out[:n]


def youtube_stories(n=15, log=print):
    """this week's most watched animated story cartoons like the reference (YouTube's own search, by views)"""
    try:
        import extras
        rows = extras.yt_trending("cartoon", "bn", max_n=n, queries=QUERIES)
        return [f"{v.get('title', '')} ({int(v.get('views') or 0):,} views)" for v in rows if v.get("title")][:n]
    except Exception as e:
        log("  kahani: YouTube search skipped:", str(e)[:100])
        return []


def collect(assets_dir, log=print):
    """the day's trend pool, fetched once a day (assets/kahani_topics.json 'pool')"""
    path = os.path.join(assets_dir, "kahani_topics.json")
    db = _load(path)
    today = _today()
    pool = db.get("pool") or {}
    if pool.get("date") == today and (pool.get("trends") or pool.get("news") or pool.get("youtube")):
        return pool
    pool = {"date": today, "trends": [t for t in google_trends() if not BAD_TOPIC.search(t)],
            "news": [t for t in google_news() if not BAD_TOPIC.search(t)], "youtube": youtube_stories(log=log),
            "facebook": "Meta gives no way to look into other pages; our own page's numbers are in brain / growth_report"}
    db["pool"] = pool
    _save(path, db)
    log(f"  kahani: trend pool - {len(pool['trends'])} Google trends, {len(pool['news'])} headlines, "
        f"{len(pool['youtube'])} YouTube story cartoons")
    return pool


PICK = """You are the head writer of a {lang} family cartoon channel that tells animated moral stories exactly in the
style below. From TODAY'S TRENDS IN INDIA choose ONE trend that a warm, funny, moral family story can grow from - take
only its SITUATION or THEME (e.g. gold prices rise -> a greedy jeweller; winter fog and late trains -> a station porter;
a cricket match -> a village boy's dream), NEVER a real person, a tragedy, politics, religion against religion, a crime
victim or a news event retold. Skip trends that cannot become such a story. The YouTube list shows which kinds of story
cartoons families watch most this week - let it guide the KIND of story, never copy a title or plot.
Not one of these recent premises again: {recent}
{hint}
STYLE: {style}

TODAY'S TRENDS
Google Trends (India): {trends}
Google News: {news}
YouTube - most watched story cartoons this week: {youtube}

Answer ONLY JSON: {{"trend": "the trend you chose (as listed)", "why": "why it makes a good story now",
"title": "the story's archetype title in {lang} (2-4 words, like 'লোভী ব্রাহ্মণ')",
"leads": "the two leads (relation, trade, age, one-line look and clothes)",
"premise": "6-9 sentences in English: the whole story along the 12 beats, with the planted ADVICE and its pay-off",
"places": ["5-8 places in order"], "moral": "the moral, in one line (shown, never preached)"}}"""


def pick(assets_dir, slot_key, key, models, lang="Bengali", hint="", log=print):
    """today's premise for this slot (once per slot; the day's three slots take three different trends)"""
    if os.environ.get("KAHANI_TOPICS") == "0" or not key:
        return None
    path = os.path.join(assets_dir, "kahani_topics.json")
    db = _load(path)
    slots = db.setdefault("slots", {})
    if isinstance(slots.get(slot_key), dict):
        return slots[slot_key]
    pool = collect(assets_dir, log)
    if not (pool.get("trends") or pool.get("news") or pool.get("youtube")):
        log("  kahani: no trend could be read today - the style alone")
        return None
    day = str(slot_key).split("@")[0]
    taken = [s.get("trend") for k, s in slots.items() if str(k).startswith(day) and isinstance(s, dict)]
    recent = [s.get("premise", "")[:140] for k, s in sorted(slots.items())[-12:] if isinstance(s, dict)]
    J = lambda x: json.dumps(x, ensure_ascii=False)
    prompt = PICK.format(lang=lang, recent=J(recent), style=style_rule()[:2500],
                         hint=("Already used today (choose another): " + J(taken)) + (("\n" + hint) if hint else ""),
                         trends=J(pool.get("trends") or []), news=J(pool.get("news") or []),
                         youtube=J(pool.get("youtube") or []))
    js = _gemini(prompt, key, models, log)
    if not isinstance(js, dict) or not js.get("premise"):
        log("  kahani: no premise from the trends - the style alone")
        return None
    if BAD_TOPIC.search(str(js.get("premise", "")) + " " + str(js.get("trend", ""))):
        log("  kahani: the premise touched a forbidden subject - the style alone")
        return None
    js["_date"] = day
    slots[slot_key] = js
    for k in sorted(slots)[:-45]:
        slots.pop(k, None)
    _save(path, db)
    log(f"  kahani: today's story from the trend '{str(js.get('trend'))[:60]}' -> {js.get('title')}")
    return js


def premise_text(js):
    if not js:
        return None
    return (f"Title idea: {js.get('title')}\nLeads: {js.get('leads')}\nStory: {js.get('premise')}\n"
            f"Places: {', '.join(js.get('places') or [])}\nMoral (shown, not preached): {js.get('moral')}\n"
            f"(from today's trend: {js.get('trend')} - {js.get('why')})")


FALLBACK = [   # (used only when no trend can be read: premises in the reference style, our own)
    "two friends who repair bicycles are thrown out by a stingy owner, pose as fortune-tellers in a new town, one "
    "learns honesty while the other's greed lands him in trouble",
    "a lazy milkman and his clever wife try to get rich by watering the milk, a rich buyer's test exposes them, and "
    "the wife's old saying saves the family",
    "two sisters selling sweets in a fair: one cheats with the weights, a royal order comes, and the honest one's "
    "patience wins",
    "a proud goldsmith and his poor apprentice: the king's crown is ordered, greed swaps the gold, and the apprentice's "
    "honesty saves both",
    "a jealous neighbour copies a farmer's lucky deed to get rich and gets the opposite, until he learns to share",
]


# ------------------------------------------------------------------------------------------------- helpers
def on():
    return os.environ.get("KAHANI_STYLE", "1") != "0"


def _today():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(p, d):
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _gemini(prompt, key, models, log):
    for m in models:
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{m}:generateContent", headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}},
                              timeout=180)
            if not r.ok:
                log(f"  kahani: {m} answered {r.status_code}")
                continue
            txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
            m_ = re.search(r"\{.*\}", txt, re.S)
            if m_:
                return json.loads(m_.group(0))
        except Exception as e:
            log("  kahani:", str(e)[:100])
    return None


def fallback_premise():
    return random.choice(FALLBACK)
