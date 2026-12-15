"""owner, 15 Dec 2026: the reference script's style + the day's trending topic, no fixed subject categories"""
import os

import kahani_style as KS


def test_style_rule_has_the_reference_structure():
    r = KS.style_rule("Title idea: লোভী স্যাকরা\nStory: ...")
    assert "12 BEATS" in r and "THE COMIC SLAP" in r and "PAY-OFF" in r and "লোভী স্যাকরা" in r
    assert "where we are" in r and "CLOTHES" in r


def test_bad_topics_are_skipped():
    assert KS.BAD_TOPIC.search("5 killed in accident") and KS.BAD_TOPIC.search("Modi rally")
    assert not KS.BAD_TOPIC.search("gold price rise") and not KS.BAD_TOPIC.search("a courtyard reward")


def test_pick_one_trend_per_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(KS, "collect", lambda d, log=print: {"date": "x", "trends": ["gold price"], "news": [], "youtube": []})
    calls = []

    def fake(prompt, key, models, log):
        calls.append(prompt)
        return {"trend": "gold price", "title": "লোভী স্যাকরা", "leads": "two brothers", "premise": "A story.",
                "places": ["shop"], "moral": "honesty"}
    monkeypatch.setattr(KS, "_gemini", fake)
    a = KS.pick(str(tmp_path), "2026-12-16@7", "k", ["m"], log=lambda *a: None)
    b = KS.pick(str(tmp_path), "2026-12-16@7", "k", ["m"], log=lambda *a: None)
    assert a == b and len(calls) == 1 and "লোভী স্যাকরা" in KS.premise_text(a)
    KS.pick(str(tmp_path), "2026-12-16@13", "k", ["m"], log=lambda *a: None)
    assert "gold price" in calls[-1].split("Already used today")[1][:80]       # the next slot is told to take another


def test_off_switch(monkeypatch):
    monkeypatch.setenv("KAHANI_STYLE", "0")
    assert not KS.on()
