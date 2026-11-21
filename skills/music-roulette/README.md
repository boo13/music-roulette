# music-roulette skill

One source, linked for all three agents on each Mac that uses it.

| Agent | Link |
|---|---|
| Claude Code | `~/.claude/skills/music-roulette` |
| Codex | `~/.codex/skills/music-roulette` |
| Gemini / Antigravity | `~/.gemini/config/skills/music-roulette` |

Each points at `skills/music-roulette` in this repository. Linked on the Mac Studio on 2026-11-20. Other Macs need their own links:

```bash
for d in ~/.claude/skills ~/.codex/skills ~/.gemini/config/skills; do
  mkdir -p "$d" && ln -s "$PWD/skills/music-roulette" "$d/music-roulette"
done
```
