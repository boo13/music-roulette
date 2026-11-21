# Build contract

Read `_port/2026-11-20-music-roulette-standalone-plan.md` first: it is the spec. `_port/` holds the AIHome code being ported, for reference only; it is git-ignored and will be deleted. Never import from it.

`src/roulette/types.py`, `src/roulette/config.py` and `src/roulette/defaults.toml` are fixed. Do not edit them; if one is wrong, say so in your report.

## Who owns what

| Path | Public functions other packages call |
|---|---|
| `src/roulette/concept/` | `schema.parse_concept(obj_or_text) -> Concept` (raises `ConceptInvalid`); `prompt.build_prompt(*, today, recent_genres, taste) -> str`; `generate(config, *, today, recent_genres) -> Concept` in `concept/__init__.py` (tries `config.providers` in order, raises `ConceptError`) ; `providers.check(provider_config) -> tuple[bool, str]` for doctor |
| `src/roulette/match/` | `match_concept(concept, config, *, search_fns=None) -> MatchResult` in `match/__init__.py` (raises `NotEnoughTracks`) |
| `src/roulette/deliver/` | `link.mint_link(video_ids) -> tuple[str, str]`; `link.resolve_queue(list_id, first_id) -> list[tuple[str, str]]`; `youtube.create_playlist(title, description, tracks, config) -> Playlist`; `youtube.check(config) -> tuple[bool, str]`; `slack.post(text, webhook_url) -> bool`; `deliver(concept, match_result, config) -> Playlist` in `deliver/__init__.py` |
| `src/roulette/state.py` | Run records under `config.data_dir()/runs/`; see the plan's "Run record and recovery" |
| `src/roulette/cli.py` | Written last, by a later task |

## Rules

- Python 3.11+, standard library first. Optional SDKs are imported inside the function that needs them, with a one-line error naming the extra to install (`uv sync --extra claude`).
- No model name, label or path to a home directory in code. Model names come from `Config`.
- No code comments unless the why is non-obvious. One-line docstrings at most.
- Tests go in `tests/test_<package>_*.py`, run offline, and must not touch the network, real credentials or the real config or data directory (use `tmp_path` and `monkeypatch`). Anything that needs the network is marked `@pytest.mark.live` and skipped unless `ROULETTE_LIVE=1`.
- Run tests with `uv run --offline pytest -q`. Dependencies are already installed; do not add any.
- Do not run git. Do not edit files outside the paths you own.
- Report: what you built, the exact test command and its last line of output, anything you could not verify, and any contract problem.
