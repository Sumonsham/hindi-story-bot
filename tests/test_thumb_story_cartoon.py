"""Story-aware cartoon thumbnails (owner, 5 Dec 2026): 10 kinds of story, MOCK (no Gemini)."""
import os
import tempfile

from PIL import Image, ImageDraw

os.environ.setdefault("MOCK", "1")

import thumb_director as TD  # noqa: E402
import thumb_story as TS  # noqa: E402


def story(title, setting, hero, moment, scenes):
    return {"title": title, "setting": setting,
            "thumbnail_image": {"hero": hero, "moment": moment, "place": setting},
            "scenes": [{"place": setting, "lines": [{"speaker": "narrator", "text": t} for t in sc]} for sc in scenes]}


CARTOON = {
    "village_comedy": story("গোপালের হাঁড়ি", "a colourful Bengal village", "Gopal", "Gopal hiding a pot behind his back",
                            [["সকাল।"], ["গোপাল হাঁড়ি নিয়ে দৌড়, সবাই হাসি।"], ["শেষ।"]]),
    "family": story("মায়ের হাতের পায়েস", "a Bengali home kitchen", "Mini", "Mini surprising her mother with payesh",
                    [["রান্নাঘর।"], ["মা অবাক, চমক!"], ["রাত।"]]),
    "magic": story("সোনার বাঁশি", "a riverside meadow", "Bablu", "the golden flute glowing in Bablu's hands",
                   [["মাঠ।"], ["বাঁশি থেকে জাদু আলো, অবাক।"], ["বাড়ি।"]]),
    "moral": story("সত্যি কথার জয়", "a village school", "Rani", "Rani returning the lost purse",
                   [["স্কুল।"], ["রানি পার্স ফেরত দিল, জয়।"], ["শেষ।"]]),
    "forest": story("জঙ্গলের গুপ্তধন", "a dense green forest", "Tukai", "Tukai finding a treasure box under roots",
                    [["জঙ্গল।"], ["গুপ্তধন খুঁজে পেল, লাফ!"], ["ফেরা।"]]),
    "myth": story("গণেশের ইঁদুর", "a temple courtyard", "Ganesha", "Ganesha's mouse carrying a laddoo",
                  [["মন্দির।"], ["ইঁদুর লাড্ডু নিয়ে দৌড়, হাসি।"], ["প্রণাম।"]]),
    "mystery": story("হারানো চাবির রহস্য", "an old rooftop", "Pupu", "Pupu with a magnifying glass at the water tank",
                     [["ছাদ।"], ["চাবি খুঁজ, চমক!"], ["পাওয়া গেল।"]]),
    "school": story("টিফিনের চোর", "a classroom", "Raju", "Raju catching the tiffin thief",
                    [["ক্লাস।"], ["চোর ধরা, সবাই হাসি।"], ["ছুটি।"]]),
    "animal": story("বুদ্ধিমান শিয়াল", "a pond side", "the fox", "the fox tricking the crocodile",
                    [["পুকুর।"], ["শিয়াল লাফ দিয়ে বাঁচা!"], ["শেষ।"]]),
    "fantasy": story("মেঘের দেশের রাজকন্যা", "a kingdom in the clouds", "Princess Meghla", "Meghla riding a cloud horse",
                     [["আকাশ।"], ["মেঘের ঘোড়ায় জাদু উড়ান, অবাক।"], ["ফেরা।"]]),
}


def test_ten_cartoon_stories_each_get_their_own_prompt():
    seen = set()
    for i, (kind, st) in enumerate(CARTOON.items()):
        bp = TS.blueprint(st, st["title"], "cartoon", log=lambda *a: None)
        assert bp["title"] == st["title"] and bp["scene"]["scene"] == 2, kind
        d = TD.design("cartoon", f"2026-12-{10 + i:02d}@13", hours=(7, 13, 19))
        p = TD.image_prompt(d, TD.read_story(st, st["title"], "cartoon", log=lambda *a: None))
        assert st["thumbnail_image"]["hero"].split()[-1] in p, kind
        assert "NO photorealism" in p and "NO 3D render" in p and len(p) <= 1990
        seen.add(p)
    assert len(seen) == 10


def test_cartoon_quality_loop_keeps_the_best():
    w = tempfile.mkdtemp()
    base, fin = os.path.join(w, "b.jpg"), os.path.join(w, "t.jpg")

    def make(a, fix):
        im = Image.new("RGB", (1280, 720), (90, 160, 220))
        if a == 1:
            ImageDraw.Draw(im).ellipse([500, 120, 800, 650], fill=(250, 210, 120))
        im.save(base)
        return True
    rep = TS.run(make, lambda: Image.open(base).save(fin), base, fin, "সোনার বাঁশি", {}, "cartoon", w,
                 log=lambda *a: None)
    assert rep["passed"] and rep["chosen"] == "thumb_base_try2.jpg"
