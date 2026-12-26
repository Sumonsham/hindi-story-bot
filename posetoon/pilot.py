"""python -m posetoon.pilot <out.mp4> - Lumi Didi + Gopal Bhar, the owner's own art. Nothing is posted."""
import json, sys
from .engine import Show, Actor, IW

ART = "/tmp/claude-0/art/"


def files(n):
    return json.load(open(f"/tmp/claude-0/{n}_idx.json"))


def build():
    sh = Show("assets/sets/market_1.jpg")
    lumi = Actor("lumi", files("lumi"), {"stand": [1, 4, 6, 20], "talk": [2, 5, 12, 7], "walk": [8, 9, 11, 13, 14, 15, 18],
                                          "laugh": [17], "react": [19, 21], "x0": -400}, 640)
    gop = Actor("gopal", files("gopal"), {"stand": [3, 7, 5], "talk": [4, 12, 9, 11], "walk": [6, 8, 10, 13, 14],
                                          "laugh": [17], "think": [19], "react": [18, 20], "x0": IW + 400}, 560)
    sh.add(lumi); sh.add(gop)
    L, G = 640, 1130
    c = sh.cues
    c.append(("lumi", 0.0, 3.6, "walk", {"x0": -250, "x1": L, "rate": 7.5, "end": 1}))
    c.append(("gopal", 0.6, 4.2, "walk", {"x0": IW + 250, "x1": G, "rate": 7.5, "end": 7, "flip": False}))
    c.append(("lumi", 3.6, 8.2, "talk", {"poses": [2, 12, 4], "x": L, "hold": 1.5}))
    c.append(("gopal", 4.2, 8.2, "stand", {"poses": [3, 7], "x": G, "hold": 2.0}))
    c.append(("gopal", 8.2, 13.6, "talk", {"poses": [9, 12, 4, 12], "x": G, "hold": 1.4}))
    c.append(("lumi", 8.2, 13.6, "stand", {"poses": [20, 6], "x": L, "hold": 2.2}))
    c.append(("lumi", 13.6, 16.8, "talk", {"poses": [5, 12], "x": L, "hold": 1.5}))
    c.append(("gopal", 13.6, 16.8, "stand", {"poses": [19, 3], "x": G, "hold": 1.6}))
    c.append(("gopal", 16.8, 21.0, "talk", {"poses": [19, 18, 12, 4], "x": G, "hold": 1.0}))
    c.append(("lumi", 16.8, 21.0, "stand", {"poses": [6, 4], "x": L, "hold": 2.0}))
    c.append(("gopal", 21.0, 24.0, "laugh", {"poses": [17], "x": G}))
    c.append(("lumi", 21.0, 24.0, "laugh", {"poses": [17], "x": L}))
    c.append(("lumi", 24.0, 28.0, "walk", {"x0": L, "x1": IW + 300, "rate": 7.5, "ease": True}))
    c.append(("gopal", 24.4, 28.0, "walk", {"x0": G, "x1": IW + 450, "rate": 7.5}))
    sh.cam = [(0, 800, 1.0), (3.4, 800, 1.0), (4.4, L + 60, 1.35), (8.0, L + 60, 1.35), (8.6, G - 40, 1.38), (13.4, G - 40, 1.38),
              (14.0, L + 60, 1.35), (16.6, L + 60, 1.35), (17.2, G - 40, 1.4), (20.8, G - 60, 1.45), (21.6, 800, 1.1), (23.8, 800, 1.1), (28, 800, 1.0)]
    sh.caps = [(3.9, 7.9, "লুমি: গোপালদা, নমস্কার! এত সকালে কোথায় চললে?"),
               (8.4, 13.4, "গোপাল: লুমি দিদি, শুনলাম গ্রামে নাকি এক আজব গাছ জন্মেছে!"),
               (13.8, 16.6, "লুমি: গাছ? কেমন গাছ গো?"),
               (17.0, 20.8, "গোপাল: যার ডালে ডালে মিষ্টি ফলে! ভাবো তো, কী মজা!")]
    return sh, 28.0


if __name__ == "__main__":
    sh, dur = build()
    sh.render(sys.argv[1], dur)
