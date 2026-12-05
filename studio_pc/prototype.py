"""THE FIRST 30-SECOND PROTOTYPE of the PC cinematic engine (owner's master prompt, phase 3):
a Bengali village in Blender - a road, a pond, trees and grass in the wind, moving clouds, flying birds, children
playing with a ball, a villager passing - three ORIGINAL characters made for this story (not the old packs), and a
moving cinematic camera. No AI model is downloaded: the characters come from our own engine (cards.py), the world is
built by Blender itself (village.py).

    python studio_pc/prototype.py <out_dir>              (cards + sound; then Blender renders the film)
    python studio_pc/prototype.py <out_dir> --cards-only
Without a real voice key the lines are spoken by a test tone (the lips still follow it)."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

STORY = {   # a tiny story of our own: its people are designed from these words (tvtoon/prep.py), nothing reused
    "title": "পুকুরপাড়ের বিকেল",
    "characters": [
        {"name": "Nitai", "gender": "male", "age": "adult", "look": "tall thin farmer, dark skin, short black hair, thin moustache, white vest, green checked lungi, red gamchha on the shoulder"},
        {"name": "Kamala", "gender": "female", "age": "adult", "look": "plump cheerful woman, wheat skin, black hair in a bun, yellow saree with a blue border, red bindi, glass bangles"},
        {"name": "Haru", "gender": "male", "age": "old", "look": "old village postman, bald with white side hair, round glasses, khaki shirt and khaki trousers, a brown satchel"},
        {"name": "Tukun", "gender": "male", "age": "child", "look": "small boy, curly hair, orange t-shirt, blue shorts"},
        {"name": "Pinki", "gender": "female", "age": "child", "look": "little girl, two pigtails, pink frock"},
    ],
}


def actors():
    from tvtoon import prep as PR
    out = {}
    for ch in STORY["characters"]:
        a = PR.ensure(ch, "kids", story_title=STORY["title"])
        if not a:
            raise RuntimeError(f"could not design {ch['name']}")
        out[ch["name"]] = a
    return out


def spec(a):
    N, K, H, T, P = (a[k] for k in ("Nitai", "Kamala", "Haru", "Tukun", "Pinki"))
    return {"location": "village_courtyard", "fps": 24, "aspect": "16:9", "subtitles": False,
            "world": {"wind": 0.8, "hours": [[0.0, 16.4], [30.0, 17.2]], "seed": 5},
            "cast": [{"id": N, "x": 520}, {"id": K, "x": 1720}, {"id": H, "x": 2050, "z": 0.25},
                     {"id": T, "x": 1150, "z": 0.7}, {"id": P, "x": 2350, "z": 0.7}],
            "beats": [{"pause": 1.5},
                      {"who": T, "walk_to": 2150, "gait": "run", "with_prev": True},
                      {"who": N, "walk_to": 1300},
                      {"who": P, "walk_to": 1250, "gait": "run", "with_prev": True},
                      {"who": N, "say": "কী গো কমলা, আজ পুকুরের জল এত নড়ছে কেন?", "to": K, "emotion": "surprised"},
                      {"who": K, "say": "হাওয়া উঠেছে গো, দেখছ না গাছগুলো কেমন দুলছে!", "to": N, "gesture": "explain"},
                      {"who": T, "walk_to": 2300, "gait": "run", "with_prev": True},
                      {"who": H, "say": "চিঠি আছে! নিতাই, তোমার নামে শহর থেকে চিঠি!", "to": N, "emotion": "happy",
                       "gesture": "wave"},
                      {"who": P, "walk_to": 1150, "gait": "run", "with_prev": True},
                      {"who": N, "emotion": "laughing", "sec": 1.6},
                      {"who": K, "say": "যাও, পড়ে শোনাও সবাইকে!", "to": N, "emotion": "happy"},
                      {"who": N, "walk_to": 1850},
                      {"pause": 1.5}]}


def main(out, cards_only=False):
    os.makedirs(out, exist_ok=True)
    if not os.environ.get("GEMINI_API_KEY"):                   # (a test tone speaks: no voice service needed)
        sys.path.insert(0, os.path.join(HERE, "tests"))
        try:
            from tvtoon import voices as VO
            import numpy as np
            import wave

            def fake(cid, text, emotion="neutral", log=print):
                p = os.path.join(out, f"tone_{abs(hash((cid, text))) % 10**8}.wav")
                if not os.path.exists(p):
                    sr = 24000
                    n = int(sr * max(1.2, len(text) * 0.075))
                    tt = np.arange(n) / sr
                    env = (np.sin(2 * np.pi * 3.1 * tt) > -0.2).astype(float)
                    sig = (0.25 * np.sin(2 * np.pi * (170 if "female" not in cid else 240) * tt) * env * 32767).astype(np.int16)
                    with wave.open(p, "wb") as w:
                        w.setnchannels(1)
                        w.setsampwidth(2)
                        w.setframerate(sr)
                        w.writeframes(sig.tobytes())
                return p, "test tone"
            VO.line = fake
        except Exception:
            pass
    a = actors()
    sp = spec(a)
    with open(os.path.join(out, "story.json"), "w", encoding="utf-8") as f:
        json.dump({"story": STORY, "actors": a, "spec": sp}, f, ensure_ascii=False, indent=1)
    from studio_pc import cards
    tr = cards.export(sp, os.path.join(out, "cards"), fps=24, t1=30.0)
    print(f"cards ready: {tr['frames']} frames, {len(tr['chars'])} characters")
    if cards_only:
        return
    blender = os.environ.get("BLENDER") or "blender"
    script = os.path.join(HERE, "studio_pc", "village.py")
    cmd = ([blender, "--background", "--python", script, "--"] if os.path.basename(blender).lower().startswith("blender")
           else [sys.executable, script]) + [os.path.join(out, "cards"), os.path.join(out, "film.mp4")]
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main(sys.argv[1], "--cards-only" in sys.argv)
