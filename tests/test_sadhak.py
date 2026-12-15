"""(owner, 16 Dec 2026) the nightly series 'সাধক বামাক্ষ্যাপা' - his life in order, only the saved facts"""
import os
os.environ.setdefault("MOCK", "1")


def test_parts_in_order_and_facts():
    import sadhak_series as SS
    ps = SS.parts()
    assert [p["n"] for p in ps] == list(range(1, len(ps) + 1)) and len(ps) >= 12
    assert SS.next_part([])["n"] == 1
    h = [{"category": "bamakhepa"}] * 3 + [{"category": "kahani"}]
    assert SS.next_part(h)["n"] == 4
    assert SS.next_part([{"category": "bamakhepa"}] * len(ps)) is None
    for p in ps:
        assert p["facts"] and all(i < len(SS.data()["sources"]) for i in p["src"])
        f = SS.facts(p)
        assert f["events"] == p["facts"] and f["sources"]
        r = SS.rule(p, len(ps))
        assert p["title_bn"] in r and "Never invent" in r and "সত্য ঘটনা" in r


def test_main_knows_the_series():
    import main
    assert "bamakhepa" in main.GOD_SERIES and "bamakhepa" in main.MYTH
    assert main.MYTH_LOOKS.get("bamakhepa") and main.MYTH_ALIASES.get("bamdev") == "bamakhepa"


def test_drawn_looks():
    from tvtoon import kids, prep, characters as CH  # noqa: F401
    for cid in ("bamakhepa", "bama_balak", "kailashpati", "tara"):
        assert cid in CH.SPECS
    assert prep.deity_of({"name": "Bamakhepa", "name_local": "বামাক্ষ্যাপা", "look": "", "age": 40, "kind": "person"}) == "bamakhepa"
    assert prep.deity_of({"name": "Bama", "name_local": "বামা", "look": "boy of Atla", "age": 10, "kind": "person"}) == "bama_balak"
    assert prep.deity_of({"name": "Tara", "name_local": "তারা", "look": "a girl", "age": 10, "kind": "person"}) is None
