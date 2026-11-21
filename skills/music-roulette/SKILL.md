---
name: music-roulette
description: Build and preview a Music Roulette playlist from a concept written by the coding agent.
---

# Music Roulette

Use this skill when the user asks for a playlist or gives a musical theme.

Write the concept JSON yourself. Do not call a model provider. It must match this shape:

```json
{
  "genre": "Dunedin sound",
  "description": "Two or three plain sentences about the sound and where it came from.",
  "playlist_name": "Jangle from the Bottom of the World",
  "quote": "An optional short quote",
  "quote_source": "The quote source, or an empty string",
  "tracks": [
    {"artist": "The Clean", "title": "Tally Ho!"}
  ]
}
```

Include 14 to 18 real released songs, with at most two songs per artist. Use canonical studio song titles without remix, live, video, or artist-name suffixes.

1. Save the JSON to a temporary file outside the repository.
2. Run `roulette preview --concept FILE`.
3. Show the user every pick and dropped seed from the preview.
4. Run `roulette make --concept FILE`.
5. Return the playlist link.

For the scheduled default, do not write a concept. Run `roulette make` with no `--concept` argument so the configured providers and recent-genre history are used.
