"""Artwork for the painted puppet rig (owner, 14 Dec 2026: "jibonto cartoon character animation ... purely original
movement"; chose the FREE puppet rig: each character painted ONCE in an open pose, then cut into body parts and moved
by bones). Nothing is posted.

Makes, for the demo cast (Gopal, Raja): a FRONT model sheet (arms clear of the body, legs apart, closed mouth) and a
SIDE (profile) model sheet, with the demo cast sheet as the identity reference; plus the two demo places painted
EMPTY (no people), so the rigged characters can act in them. 2 pictures per character + 1 per place, made once and
kept in assets/rig/ (the cache is used when the file exists).
Run: workflow mode rig_art"""
import os

import main as M

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets", "rig")

SHEET = ("2D character model sheet for an animation rig, {style}. ONE person only: {look}. Full body from the top of "
         "the head to the bare feet, the whole figure inside the picture with space around it. {pose} Plain flat light "
         "grey background, no floor, no shadow, no props, no other people, no text.")
FRONT = ("Standing straight and facing the camera, both arms hanging relaxed and held a little AWAY from the body so "
         "there is a clear gap of background between each arm and the torso, open relaxed hands with the palms "
         "towards the legs, legs slightly apart with a clear gap between the feet, mouth closed with a gentle smile, "
         "eyes open looking at the camera.")
SIDE = ("Seen exactly from the side, a true profile facing to the RIGHT, standing upright, the near arm hanging "
        "straight down beside the body, legs slightly apart in a relaxed standing pose, mouth closed, looking ahead.")
STYLE = ("high quality 2D hand-drawn animated feature-film character (a modern Indian animated film), clean confident "
         "line art, flat cel colours with soft shading, natural proportions, the same design as the reference")
EMPTY = ("{style}. An EMPTY place with NO people and no animals in it: {place}. Wide shot at eye level, a clear open "
         "floor area in the lower middle of the picture where characters will stand later.")


def _one(prompt, path, ref=None, w=768, h=1024, seed=1):
    if os.path.exists(path) and os.path.getsize(path) > 20_000:
        M.log(f"rig art: kept {os.path.relpath(path, HERE)}")
        return True
    for attempt in range(2):
        try:
            data = M.cf_request(M.CF_MODEL, prompt, ref, w=w, h=h, seed=seed + attempt)
            with open(path, "wb") as f:
                f.write(data)
            M.log(f"rig art: made {os.path.relpath(path, HERE)}")
            return True
        except Exception as e:
            M.log(f"rig art: attempt {attempt + 1} failed: {str(e)[:160]}")
            if M.CF_QUOTA_OUT:
                return False
    return False


def main():
    import painted_demo as D
    os.makedirs(OUT, exist_ok=True)
    ref = os.path.join(HERE, "assets", "qa", "painted_demo_cast.jpg")
    ref = ref if os.path.exists(ref) else None
    for i, c in enumerate(D.STORY["characters"]):
        d = os.path.join(OUT, c["name"].lower())
        os.makedirs(d, exist_ok=True)
        _one(SHEET.format(style=STYLE, look=c["look"], pose=FRONT), os.path.join(d, "front.png"), ref, seed=700 + i)
        _one(SHEET.format(style=STYLE, look=c["look"], pose=SIDE), os.path.join(d, "side.png"), ref, seed=800 + i)
    sets = os.path.join(OUT, "sets")
    os.makedirs(sets, exist_ok=True)
    for i, (name, sc) in enumerate(zip(("court", "village"), D.SCENES)):
        _one(EMPTY.format(style=M.ART_STYLE.split(", the SAME")[0], place=sc["place"]), os.path.join(sets, name + ".png"),
             None, w=1024, h=576, seed=900 + i)


if __name__ == "__main__":
    main()
