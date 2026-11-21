from types import SimpleNamespace

import pytest

from roulette.match import match_concept
from roulette.match.scorer import normalize_title, rank_candidates, score_candidate
from roulette.types import Concept, NotEnoughTracks, Seed


def config(**overrides):
    values = {"search": ["ytm", "ytdlp"], "min_tracks": 1, "max_tracks": 24, "title_floor": 0.72, "artist_floor": 0.6}
    values.update(overrides)
    return SimpleNamespace(**values)


def candidate(video_id, title, artist, duration=210, uploader=""):
    return {"videoId": video_id, "title": title, "artists": [artist], "duration_s": duration, "uploader": uploader or artist}


def one(artist, title):
    return Concept("genre", "Two sentences. Still here.", "name", [Seed(artist, title)])


def test_stones_does_not_match_rolling_stones_and_accepts_short_right_track():
    results = [
        candidate("wrong", "See Red", "The Rolling Stones", 210),
        candidate("right", "See Red", "The Stones", 95),
    ]
    matched = match_concept(one("The Stones", "See Red"), config(search=["ytm"]), search_fns={"ytm": lambda query, n: results})
    assert matched.tracks[0].video_id == "right"
    assert matched.tracks[0].duration_s == 95


def test_the_beat_rejects_walkout_clip():
    bad = candidate("bad", "Lil Yachty with the HARDEST walk out EVER", "Lil Yachty", 30)
    with pytest.raises(NotEnoughTracks):
        match_concept(one("The Beat", "Mirror in the Bathroom"), config(search=["ytm"]), search_fns={"ytm": lambda query, n: [bad]})


def test_flowered_up_rejects_tv_review_and_reports_drop_when_minimum_allows_it():
    bad = candidate("bad", "Flowered Up Weekender review on Video-View ITV 1992", "Flowered Up", 400)
    result = match_concept(one("Flowered Up", "Weekender"), config(search=["ytm"], min_tracks=0), search_fns={"ytm": lambda query, n: [bad]})
    assert not result.tracks
    assert result.dropped[0].artist == "Flowered Up"
    assert "no candidate above" in result.dropped[0].reason


@pytest.mark.parametrize("duration", [95, 13 * 60])
def test_correct_tracks_of_any_duration_are_accepted(duration):
    good = candidate(str(duration), "Weekender", "Flowered Up", duration)
    result = match_concept(one("Flowered Up", "Weekender"), config(search=["ytm"]), search_fns={"ytm": lambda query, n: [good]})
    assert result.tracks[0].duration_s == duration


def test_first_source_with_valid_candidate_wins():
    calls = []
    searches = {
        "ytm": lambda query, n: calls.append("ytm") or [candidate("good", "Song", "Band")],
        "ytdlp": lambda query, n: calls.append("ytdlp") or [candidate("later", "Song", "Band")],
    }
    result = match_concept(one("Band", "Song"), config(), search_fns=searches)
    assert result.tracks[0].video_id == "good"
    assert calls == ["ytm"]


def test_english_beat_variant_requires_very_high_title_match_and_explains_it():
    good = candidate("good", "Mirror in the Bathroom", "The English Beat")
    result = match_concept(one("The Beat", "Mirror in the Bathroom"), config(search=["ytm"]), search_fns={"ytm": lambda query, n: [good]})
    assert "known artist-name variant" in result.tracks[0].reason


def test_ytdlp_artist_prefix_is_compared_as_a_whole_name():
    results = [
        {"videoId": "bad", "title": "The Rolling Stones - See Red", "uploader": "uploads", "duration_s": 200},
        {"videoId": "good", "title": "The Stones - See Red", "uploader": "uploads", "duration_s": 95},
    ]
    matched = match_concept(one("The Stones", "See Red"), config(search=["ytdlp"]), search_fns={"ytdlp": lambda query, n: results})
    assert matched.tracks[0].video_id == "good"


def test_dedupes_video_id_and_artist_title_and_caps():
    concept = Concept("g", "desc", "n", [Seed("Band", "One"), Seed("Band", "One"), Seed("Band", "Two")])
    found = {
        "Band One": [candidate("same", "One", "Band")],
        "Band Two": [candidate("two", "Two", "Band")],
    }
    result = match_concept(concept, config(search=["ytm"], max_tracks=1), search_fns={"ytm": lambda query, n: found[query]})
    assert [track.video_id for track in result.tracks] == ["same"]


def test_normalize_and_penalties_from_port():
    assert normalize_title("Song, Title! ft. X") == "song title"
    candidates = [
        candidate("live", "Real Song (Live at Wembley)", "The Band"),
        candidate("remix", "Real Song (Remix)", "The Band"),
        candidate("album", "Real Song - Full Album", "The Band"),
        candidate("studio", "Real Song", "The Band"),
    ]
    ranked = rank_candidates("The Band", "Real Song", candidates)
    assert ranked[0][0]["videoId"] == "studio"
    variants = {item[0]["videoId"]: item[1] for item in ranked}
    assert "live" in variants["live"].penalties
    assert "remix" in variants["remix"].penalties
    assert "full album" in variants["album"].penalties


def test_instrumental_penalized_unless_requested():
    item = candidate("x", "Song (Instrumental)", "A")
    assert score_candidate("A", "Song", item).score < score_candidate("A", "Song", item, want_instrumental=True).score


@pytest.mark.parametrize(
    ("artist", "title", "alternate"),
    [
        ("Flowered Up", "Weekender", "Weekender (Beyond The Wizards Sleeve Re-Animation)"),
        ("The Beat", "Mirror in the Bathroom", "Mirror in the Bathroom (Film Soundtrack Version)"),
        ("Beggar & Co", "(Somebody) Help Me Out", "(Somebody) Help me Out (Elitechnique Remix) (feat. Elitechnique)"),
    ],
)
def test_plain_recording_ranked_second_beats_alternate_version(artist, title, alternate):
    results = [
        candidate("alternate", alternate, artist),
        candidate("plain", title, artist, 13 * 60),
    ]
    result = match_concept(one(artist, title), config(search=["ytm"]), search_fns={"ytm": lambda query, n: results})
    assert result.tracks[0].video_id == "plain"


def test_only_alternate_version_is_accepted_and_explained():
    alternate = candidate(
        "alternate",
        "(Somebody) Help me Out (Elitechnique Remix) (feat. Elitechnique)",
        "Beggar & Co",
    )
    result = match_concept(
        one("Beggar & Co", "(Somebody) Help Me Out"),
        config(search=["ytm"]),
        search_fns={"ytm": lambda query, n: [alternate]},
    )
    assert result.tracks[0].video_id == "alternate"
    assert result.tracks[0].reason == "only an alternate version was found: Elitechnique Remix"


def test_alternate_from_first_source_defers_to_plain_recording_from_next_source():
    calls = []
    searches = {
        "ytm": lambda query, n: calls.append("ytm") or [candidate("alternate", "Song (Club Mix)", "Band")],
        "ytdlp": lambda query, n: calls.append("ytdlp") or [candidate("plain", "Song", "Band")],
    }
    result = match_concept(one("Band", "Song"), config(), search_fns=searches)
    assert result.tracks[0].video_id == "plain"
    assert calls == ["ytm", "ytdlp"]


@pytest.mark.parametrize("suffix", ["Remastered", "2011 Remaster", "Single Version", '7" Single', "Mono", "Stereo"])
def test_harmless_mastering_and_release_tags_are_not_alternate_versions(suffix):
    scored = score_candidate("Band", "Song", candidate("x", f"Song ({suffix})", "Band"))
    assert not scored.version_qualifiers
    assert scored.score == 1.0


def test_dash_suffixed_alternate_is_eligible_when_it_is_the_only_match():
    item = candidate("x", "Song - Acoustic Version", "Band")
    result = match_concept(one("Band", "Song"), config(search=["ytm"]), search_fns={"ytm": lambda query, n: [item]})
    assert result.tracks[0].reason == "only an alternate version was found: Acoustic Version"
