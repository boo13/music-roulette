import datetime as dt
import random

from roulette.concept import lenses
from roulette.concept.prompt import build_prompt, repair_prompt


def test_prompt_contents():
    p = build_prompt(today=dt.date(2026, 11, 20), recent_genres=["Dunedin sound", "Zouk"], taste="", lens="Favor X.")
    assert "2026-11-20" in p
    assert "Favor X." in p
    assert "Dunedin sound, Zouk" in p
    assert '"tracks"' in p and "14 to 18" in p
    assert "at most two entries per artist" in p
    assert "taste note" not in p


def test_name_not_required_to_hold_date():
    p = build_prompt(today="2026-11-20", recent_genres=[], taste="", lens="L.")
    assert "include the date" not in p
    assert "Do not put a date in it" in p
    assert p.count("2026-11-20") == 1


def test_taste_and_empty_recent():
    p = build_prompt(today="2026-11-20", recent_genres=[], taste="  no metal, lean pre-1990 ", lens="L.")
    assert "taste note: no metal, lean pre-1990" in p
    assert "recently used genres: none." in p


def test_random_lens_comes_from_axes():
    all_lenses = {s for axis in lenses.AXES for s in axis}
    p = build_prompt(today="2026-11-20", recent_genres=[], taste="")
    assert any(s in p for s in all_lenses)


def test_pick_lens_varies():
    rng = random.Random(1)
    picks = {lenses.pick_lens(rng) for _ in range(40)}
    assert len(picks) > 10
    assert len(lenses.AXES) == 6


def test_repair_prompt_lists_reasons():
    p = repair_prompt("BASE", ["genre is missing or empty", "track 3 has no artist"])
    assert p.startswith("BASE")
    assert "- genre is missing or empty" in p and "- track 3 has no artist" in p
