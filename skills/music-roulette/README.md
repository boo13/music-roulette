# music-roulette skill

An agent skill for Claude Code, Codex and Antigravity. The agent writes the playlist concept itself and runs `roulette make --concept`.

Link it into each agent's skills folder from the repository root:

```bash
for d in ~/.claude/skills ~/.codex/skills ~/.gemini/config/skills; do
  mkdir -p "$d" && ln -s "$PWD/skills/music-roulette" "$d/music-roulette"
done
```

Keep only the lines for the agents you use.
