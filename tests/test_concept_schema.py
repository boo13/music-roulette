import json

import pytest

from roulette.concept.schema import JSON_SCHEMA, clean_title, parse_concept
from roulette.types import ConceptInvalid


def tracks(n, per_artist=1):
    return [{"artist": f"Band {i // per_artist}", "title": f"Song {i}"} for i in range(n)]


def concept(**over):
    base = {
        "genre": "Dunedin sound",
        "description": "Jangly guitars from the bottom of the world.",
        "playlist_name": "Jangle South",
        "quote": "Tally ho.",
        "quote_source": "Somebody",
        "tracks": tracks(15),
    }
    base.update(over)
    return base


def test_dict_round_trip():
    c = parse_concept(concept())
    assert c.genre == "Dunedin sound"
    assert len(c.tracks) == 15
    assert c.tracks[0].artist == "Band 0" and c.tracks[0].title == "Song 0"
    assert c.quote_source == "Somebody"


def test_fenced_json():
    text = "```json\n" + json.dumps(concept()) + "\n```"
    assert parse_concept(text).playlist_name == "Jangle South"


def test_prose_wrapped_json():
    text = "Sure! Here is today's playlist:\n\n" + json.dumps(concept()) + "\n\nEnjoy the jangle. [1]"
    assert len(parse_concept(text).tracks) == 15


def test_prose_with_fence_in_middle():
    text = "Here you go:\n```json\n" + json.dumps(concept()) + "\n```\nHope you like it."
    assert parse_concept(text).genre == "Dunedin sound"


def test_no_json_is_invalid():
    with pytest.raises(ConceptInvalid) as err:
        parse_concept("I could not think of a genre today.")
    assert "JSON" in err.value.reasons[0]


def test_legacy_artists_key():
    raw = concept()
    raw["artists"] = raw.pop("tracks")
    assert len(parse_concept(raw).tracks) == 15


def test_bare_artist_strings_rejected():
    raw = concept(tracks=tracks(14) + ["The Clean", "The Chills"])
    with pytest.raises(ConceptInvalid) as err:
        parse_concept(raw)
    assert len(err.value.reasons) == 2
    assert "bare artist name" in err.value.reasons[0]
    assert "The Clean" in err.value.reasons[0]


def test_artist_dash_title_string_accepted():
    raw = concept(tracks=tracks(14) + ["The Clean - Tally Ho!"])
    c = parse_concept(raw)
    assert c.tracks[-1].artist == "The Clean" and c.tracks[-1].title == "Tally Ho!"


def test_three_per_artist_trimmed():
    raw = concept(tracks=[{"artist": "The Clean", "title": f"Song {i}"} for i in range(3)] + tracks(12))
    c = parse_concept(raw)
    assert [t.title for t in c.tracks if t.artist == "The Clean"] == ["Song 0", "Song 1"]
    assert len(c.tracks) == 14


def test_per_artist_cap_ignores_case():
    raw = concept(tracks=[{"artist": a, "title": t} for a, t in [("The Clean", "A"), ("the clean", "B"), ("THE CLEAN", "C")]] + tracks(10))
    assert len([t for t in parse_concept(raw).tracks if t.artist.casefold() == "the clean"]) == 2


def test_exact_duplicates_dropped():
    raw = concept(tracks=tracks(12) + [{"artist": "Band 0", "title": "song 0"}])
    assert len(parse_concept(raw).tracks) == 12


def test_missing_fields_all_listed():
    raw = concept(genre="", description="  ", playlist_name=None)
    with pytest.raises(ConceptInvalid) as err:
        parse_concept(raw)
    joined = " ".join(err.value.reasons)
    assert "genre" in joined and "description" in joined and "playlist_name" in joined


def test_track_without_title_or_artist():
    raw = concept(tracks=tracks(12) + [{"artist": "X", "title": ""}, {"artist": "", "title": "Y"}])
    with pytest.raises(ConceptInvalid) as err:
        parse_concept(raw)
    assert len(err.value.reasons) == 2


def test_too_few_tracks():
    with pytest.raises(ConceptInvalid) as err:
        parse_concept(concept(tracks=tracks(7)))
    assert "at least 8" in err.value.reasons[0]


def test_eight_accepted_and_long_list_truncated():
    assert len(parse_concept(concept(tracks=tracks(8))).tracks) == 8
    assert len(parse_concept(concept(tracks=tracks(30))).tracks) == 24


def test_missing_tracks():
    raw = concept()
    del raw["tracks"]
    with pytest.raises(ConceptInvalid) as err:
        parse_concept(raw)
    assert "tracks" in err.value.reasons[0]


def test_quote_optional():
    raw = concept()
    del raw["quote"], raw["quote_source"]
    c = parse_concept(raw)
    assert c.quote == "" and c.quote_source == ""


@pytest.mark.parametrize(
    "title, expected",
    [
        ("The Clean - Tally Ho!", "Tally Ho!"),
        ("Tally Ho! (Official Video)", "Tally Ho!"),
        ("Tally Ho! [Official Music Video]", "Tally Ho!"),
        ("Tally Ho! (Lyric Video)", "Tally Ho!"),
        ("Tally Ho! (2008 Remaster)", "Tally Ho!"),
        ("The Clean – Tally Ho! (Official Audio)", "Tally Ho!"),
        ("Getting Older (Live)", "Getting Older (Live)"),
        ("Pink Frost", "Pink Frost"),
        ("Other Band - Song", "Other Band - Song"),
    ],
)
def test_clean_title(title, expected):
    assert clean_title(title, "The Clean") == expected


def test_titles_cleaned_in_parse():
    raw = concept(tracks=[{"artist": "The Clean", "title": "The Clean - Tally Ho! (Official Video)"}] + tracks(10))
    assert parse_concept(raw).tracks[0].title == "Tally Ho!"


def test_json_schema_is_strict_subset():
    assert JSON_SCHEMA["additionalProperties"] is False
    assert set(JSON_SCHEMA["required"]) == set(JSON_SCHEMA["properties"])
    item = JSON_SCHEMA["properties"]["tracks"]["items"]
    assert item["required"] == ["artist", "title"] and item["additionalProperties"] is False
    json.dumps(JSON_SCHEMA)
