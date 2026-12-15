"""(owner, 16 Dec 2026 00:26) the nightly series 'সাধক বামাক্ষ্যাপা' - his life from birth to his passing, one part
every night (7 PM) until it is finished. Everything comes from the saved life story assets/series/bamakhepa.json
(Wikipedia + the sources listed there): no event, person, place, miracle or meaning is invented. SADHAK_SERIES=0 off.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SID = "bamakhepa"
PATH = os.path.join(HERE, "assets", "series", "bamakhepa.json")


def on():
    return os.environ.get("SADHAK_SERIES", "1") != "0" and os.path.exists(PATH)


def data():
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def parts():
    return data()["parts"]


def done(history):
    """parts already POSTED (a part whose video failed is made again the next night)"""
    return sum(1 for h in (history or []) if h.get("category") == SID and h.get("kind") not in ("live", "compilation"))


def next_part(history):
    """the next part (dict) or None when the series is finished"""
    n = done(history)
    ps = parts()
    return ps[n] if n < len(ps) else None


def topics():
    return [p["topic"] for p in parts()]


def facts(part):
    """in the shape main._facts_text reads"""
    d = data()
    src = [d["sources"][i]["name"] for i in part.get("src", []) if i < len(d["sources"])]
    return {"scripture": "the saved life of Sadhak Bamakhepa (" + "; ".join(src) + ")",
            "events": list(part["facts"]), "people": list(part.get("people", [])),
            "places": list(part.get("places", [])),
            "meaning": "Bama's simple, childlike love for Ma Tara",
            "variants": ("this part tells devotees' beliefs - the narrator says so ('ভক্তরা বিশ্বাস করেন', "
                         "'লোকমুখে শোনা যায়')" if part.get("belief") else ""),
            "sources": [{"title": d["sources"][i]["name"], "url": d["sources"][i]["url"]}
                        for i in part.get("src", []) if i < len(d["sources"])],
            "never_say": ["any event, person, place, miracle, date or words not in these facts",
                          "'সত্য ঘটনা'", "any drawing of hemp smoking, nakedness, a death or a hanging - those facts are only TOLD"]}


def rule(part, total):
    d = data()
    looks = d["looks"]
    prev = [p for p in d["parts"] if p["n"] < part["n"]]
    recap = (" The narrator opens with 2 short lines of what the last part told: " + "; ".join(prev[-1]["facts"][-2:])
             if prev else "")
    return ("\nTHIS IS PART {n} OF {t} OF OUR NIGHTLY SERIES 'সাধক বামাক্ষ্যাপা' (the life of Sadhak Bamakhepa of "
            "Tarapith, 1837-1911, told in order from his birth to his passing). Part title (use it as the title): "
            "'{title}'. A STRICT RULE - this is a real holy man's life that people revere: tell ONLY the facts listed "
            "below, in their order. Never invent an event, a person, a place, a miracle, a date or a cause. If the facts are few, let the "
            "part be calmer and slower - show the real place, the time of day, the weather and what the people feel, "
            "but NEVER a new happening. The "
            "narrator tells the facts; the people may speak only short, simple lines that say what the facts say "
            "(e.g. the mother asking him to come home, the priests scolding, Ma Tara's words in the dream) - never a "
            "new happening or a new meaning. Where the facts say 'as devotees tell' / 'it is told' / 'a belief', the "
            "narrator says so in Bengali ('ভক্তরা বিশ্বাস করেন', 'লোকমুখে শোনা যায়', 'কথিত আছে'); never call it "
            "'সত্য ঘটনা'. Respectful Bengali for him and for Ma Tara (তিনি, বললেন, মা তারা). No joke, no parrot, "
            "no modern people, no Sumon / Sayan / Lumi, no 12-beat drama, no trend story. For viewers of ALL AGES, "
            "small and grown-up (the channel is for everybody): every fact is told honestly, but the hard ones (hemp, "
            "his going without clothes, the woman sent to tempt him, a death, a man who wanted to end his life) are "
            "only TOLD by the narrator in calm, respectful words - never drawn, never described in detail; he is always "
            "drawn in his waist cloth; the cremation ground is calm and holy, never gory; no blood. The places are the real ones: {places}. "
            "The people (same names, same looks every part): {looks}.{recap} End with one line that makes viewers wait "
            "for the next part{end}.\nTHE FACTS OF THIS PART (all of them, in this order, nothing else):\n{facts}\n").format(
        facts="\n".join(f"{k + 1}. {e}" for k, e in enumerate(part["facts"])), n=part["n"], t=total, title=part["title_bn"], places="; ".join(part.get("places", [])),
        looks="; ".join(f"{k}: {v}" for k, v in looks.items()), recap=recap,
        end=" (this is the LAST part: no 'next part' line; end on his passing with reverence)" if part["n"] >= total else "")


def description(part):
    """the sources under the video"""
    d = data()
    return ("\n\nএই পর্বের তথ্যসূত্র:\n" + "\n".join(f"• {d['sources'][i]['name']} - {d['sources'][i]['url']}"
                                                  for i in part.get("src", []) if i < len(d["sources"])))
