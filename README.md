# Music Roulette

Music Roulette turns a short playlist concept into a matched YouTube Music playlist. A configured Claude, Gemini, or Codex provider can write the concept, or you can supply the same small JSON object yourself. The rest of the run is ordinary code: it finds recordings, rejects weak matches, builds a link or library playlist, and sends the result.

## Quick start

The default link mode needs no Google account and should produce a first playlist in under five minutes.

```sh
uv tool install git+https://github.com/boo13/music-roulette
roulette init
roulette make
```

`roulette init` offers the model providers that work on your machine. `roulette make` prints the playlist URL when it finishes.

## Use it from your agent

Give Claude Code, Codex, or another coding agent this repository's URL and a theme, for example: "Use https://github.com/boo13/music-roulette to make me a playlist of 1980s Dunedin jangle pop." The agent writes the concept itself, so no model provider or `roulette init` is needed.

Agents, follow these steps:

1. Install the command if `roulette` is missing: `uv tool install git+https://github.com/boo13/music-roulette`. It needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.
2. Write the concept JSON described in [the skill](skills/music-roulette/SKILL.md): a genre, a short description, a playlist name, an optional quote, and 14 to 18 real released songs with at most two per artist. Save it to a temporary file outside the repository.
3. Run `roulette preview --concept FILE` and show the user the picks and any dropped songs.
4. Run `roulette make --concept FILE` and give the user the playlist link it prints.

The link plays right away with no sign-in. YouTube Music shows it as **Untitled List**, caps it at 50 tracks, and the link expires after some days. To save lasting playlists to an account instead, see [Library setup](docs/library-setup.md).

To make the skill load on its own, clone the repository and link `skills/music-roulette` into your agent's skills folder; [the skill README](skills/music-roulette/README.md) has the command.

## Supply a concept

There are four ways to provide the same concept JSON:

- Coding agent: see [Use it from your agent](#use-it-from-your-agent). The agent runs `roulette make --concept FILE`.
- Signed-in model command: configure a provider with `route = "login"`, then run `roulette make`.
- Model API: configure a provider with `route = "api"`, export its API key, then run `roulette make`.
- Chat app paste: run `roulette prompt`, paste that prompt into a chat app, then paste its answer into `roulette make --concept -`.

An existing JSON file also works directly:

```sh
roulette make --concept concept.json
```

## Choose and order models

Providers are tried in order. Each provider has a model and a display label:

```toml
[concept]
providers = ["claude", "gemini", "codex"]

[concept.claude]
route = "login"
model = "claude-opus-5-5"
label = "Opus 5.5"

[concept.gemini]
route = "login"
model = "gemini-4-argon"
label = "Argon"

[concept.codex]
route = "login"
model = "gpt-5.6-sol"
label = "Sol"
```

Change the order in `providers` to change the fallback order. Every playlist is titled with the label of the model that wrote it.

## Delivery modes

- `link` is the default. It needs no sign-in, but YouTube Music displays it as **Untitled List**, limits it to 50 tracks, and the link stops working after some days.
- `library` saves an unlisted playlist in your account. It requires OAuth setup and your own Google Cloud project because YouTube Data API quota is limited; see [Library setup](docs/library-setup.md).

Outputs can print to the terminal, post through a Slack incoming webhook, or write the message to a file.

## Commands

- `roulette make` runs or resumes the full pipeline.
- `roulette preview` matches a concept without creating a playlist.
- `roulette prompt` prints the shared prompt for a chat app.
- `roulette concept` generates concept JSON only.
- `roulette resend` retries unfinished outputs without rebuilding the playlist.
- `roulette history` lists saved runs.
- `roulette links` checks the lifetime of saved link-mode playlists.
- `roulette doctor` checks the current setup; add `--offline` to skip network checks.
- `roulette init` writes a small override config and checks it.
- `roulette schedule` prints or installs a daily launchd or cron entry.

## Files

The default config is `~/.config/roulette/config.toml`, or `$XDG_CONFIG_HOME/roulette/config.toml`. Set `ROULETTE_CONFIG` to use another file.

Run records and logs live in `~/.local/share/roulette/`, or `$XDG_DATA_HOME/roulette/`. Set `ROULETTE_DATA_DIR` to use another directory.

See [Troubleshooting](docs/troubleshooting.md) for common failures.
