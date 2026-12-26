"""python -m posetoon.demo_lipsync <out.mp4> [voice dir] - a 3-line talk with lip-sync. With no recorded voices a
speech-LIKE stand-in tone is used (test only)."""
import json, os, sys
from . import story, standin
from .engine import Show

if __name__ == "__main__":
    out, wd = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "/tmp/claude-0/ls/")
    os.makedirs(wd, exist_ok=True)
    T = [("lumi", "লুমি: গোপালদা, নমস্কার! কোথায় চললে?", 6, 1), ("gopal", "গোপাল: লুমি দিদি, গ্রামে এক আজব গাছ জন্মেছে!", 8, 2),
         ("lumi", "লুমি: গাছ? কেমন গাছ গো?", 4, 3)]
    L = []
    for i, (w, tx, n, sd) in enumerate(T):
        p = f"{wd}l{i}.wav"
        if not os.path.exists(p):
            standin.make(p, n, sd)
        L.append({"who": w, "text": tx, "wav": p})
    f = lambda n: json.load(open(f"/tmp/claude-0/{n}_idx.json"))
    lu, go = story.make_actors(f("lumi"), f("gopal"), "/tmp/claude-0/mouth_grid.png")
    sh = Show("assets/sets/market_1.jpg")
    sh.add(lu); sh.add(go)
    sh.cam = [(0, 800, 1.0)]
    end, aud = story.dialogue(sh, L, t0=0.4)
    sh.cam.sort()
    end += 0.4
    story.mix(aud, end, wd + "mix.wav")
    sh.render(out, end, audio=wd + "mix.wav")
