# Troubleshooting

Run `roulette doctor` first. Use `roulette doctor --offline` when network access is intentionally unavailable.

| Failure | Reported line | Fix |
|---|---|---|
| Model retired | `PROVIDER FAIL: model <name> is no longer offered` | Set a current model under `[concept.<provider>].model`, or move a working provider earlier in `[concept].providers`. |
| Usage limit | `roulette make` reports that the provider hit a usage limit, then tries the next provider | Wait for the limit to reset, add another provider, or switch that provider between `login` and `api` with available quota. This is a run-time failure, not a reliable doctor check. |
| CLI not signed in | `PROVIDER FAIL: not signed in` | Run the provider's login command (`claude auth login`, `codex login`, or the Antigravity sign-in), then rerun `roulette doctor`. |
| Sign-in expired after seven days | `LIBRARY FAIL: Authorization rejected: run YouTube setup again` | Publish the OAuth consent app to Production, then run `roulette init --mode library` and sign in again. |
| Link dead | `LINK FAIL: temporary playlist did not resolve` | Run `roulette make --force` to mint a fresh link, or use library mode for a durable playlist. |
| Not enough tracks | `roulette make` reports `Only <n> tracks matched; need at least <n>` | Run `roulette preview` to inspect dropped seeds, correct the concept, or lower `[match].min_tracks` only if a shorter playlist is acceptable. This is checked during matching, not by doctor. |
| Slack post failed | `SLACK FAIL: <webhook variable> is not set` when the variable is missing; otherwise `roulette make` returns exit 2 | Export the configured webhook variable and run `roulette resend`. If it is already set, verify or replace the Slack incoming webhook. |
| yt-dlp missing | `SEARCH FAIL: yt-dlp is not installed` | Install it with `brew install yt-dlp`, or remove `"ytdlp"` from `[match].search`. |
