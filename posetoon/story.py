"""Lines (speaker, text, voice wav) -> a finished pose-show film with lip-sync and the voices on the sound track.
    lines = [{"who": "lumi", "text": "...", "wav": "a.wav"}, ...]  (the bots' own recorded line voices go here)"""
import os, subprocess, tempfile
from .engine import Show, Actor, IW
from .lipsync import Voice
from .mouths import load_grid

LUMI_MOUTH = {2: (290, 234, 58), 5: (270, 233, 60), 7: (270, 233, 60)}            # measured on the owner's art (sprite px)
GOPAL_MOUTH = {4: (365, 283, 150), 12: (430, 288, 190), 9: (335, 301, 135), 11: (428, 312, 145)}


def dialogue(show, lines, left="lumi", right="gopal", xs=None, pause=0.45, t0=0.0, poses=None):
    """lays the talk / listen cues, the camera, the captions, the voices; returns (end time, wav list with start times)"""
    xs = xs or {left: 640, right: 1130}
    poses = poses or {"lumi": ([2, 5, 7], [20, 6]), "gopal": ([4, 12, 9], [3, 7])}
    t, audio = t0, []
    for ln in lines:
        v = Voice(ln["wav"], show.fps)
        who = ln["who"]
        other = right if who == left else left
        talk, rest = poses[who][0], poses[other][1]
        end = t + v.dur + 0.1
        show.cues.append((who, t, end, "talk", {"poses": talk, "x": xs[who], "hold": 1.4}))
        show.cues.append((other, t, end, "stand", {"poses": poses[other][1], "x": xs[other], "hold": 2.0}))
        show.voices.append((who, t + 0.05, v))
        show.caps.append((t, end, ln.get("caption") or ln["text"]))
        show.cam.append((t - 0.3, xs[who] + 60, 1.38))
        audio.append((t + 0.05, ln["wav"]))
        t = end + pause
    return t, audio


def mix(audio, dur, out):
    """the voices at their start times -> one wav"""
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for _, w in audio:
        cmd += ["-i", w]
    fl = "".join(f"[{i}:a]adelay={int(t * 1000)}|{int(t * 1000)}[a{i}];" for i, (t, _) in enumerate(audio))
    fl += "".join(f"[a{i}]" for i in range(len(audio))) + f"amix=inputs={len(audio)}:normalize=0,apad=whole_dur={dur}[o]"
    subprocess.run(cmd + ["-filter_complex", fl, "-map", "[o]", "-ar", "44100", out], check=True)


def make_actors(files_l, files_g, grid):
    sprites = load_grid(grid)
    lumi = Actor("lumi", files_l, {"stand": [1, 4, 6, 20], "talk": [2, 5, 12, 7], "walk": [8, 9, 11, 13, 14, 15, 18],
                                    "laugh": [17], "react": [19, 21], "x0": -400}, 640)
    gop = Actor("gopal", files_g, {"stand": [3, 7, 5], "talk": [4, 12, 9, 11], "walk": [6, 8, 10, 13, 14],
                                    "laugh": [17], "think": [19], "react": [18, 20], "x0": IW + 400}, 560)
    lumi.set_mouths(sprites, LUMI_MOUTH)
    gop.set_mouths(sprites, GOPAL_MOUTH)
    return lumi, gop
