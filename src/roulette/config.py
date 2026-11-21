"""One TOML config merged over packaged defaults."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "roulette"


def config_path() -> Path:
    override = os.environ.get("ROULETTE_CONFIG")
    return Path(override).expanduser() if override else config_dir() / "config.toml"


def data_dir() -> Path:
    override = os.environ.get("ROULETTE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "roulette"


@dataclass
class ProviderConfig:
    name: str
    route: str
    model: str
    label: str
    timeout_s: int = 240
    command: str = ""  # optional path to the login-route binary


@dataclass
class Config:
    providers: list[str]
    provider: dict[str, ProviderConfig]
    taste: str
    recent_genres: int
    search: list[str]
    min_tracks: int
    max_tracks: int
    title_floor: float
    artist_floor: float
    mode: str
    outputs: list[str]
    title_prefix: bool
    oauth_path: Path
    privacy: str
    slack_webhook_env: str
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def slack_webhook_url(self) -> str:
        return os.environ.get(self.slack_webhook_env, "").strip()


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_defaults() -> dict[str, Any]:
    return tomllib.loads(resources.files("roulette").joinpath("defaults.toml").read_text())


def load_config(path: Path | None = None) -> Config:
    raw = load_defaults()
    path = path or config_path()
    if path.exists():
        raw = _merge(raw, tomllib.loads(path.read_text()))
    return from_dict(raw)


def from_dict(raw: dict[str, Any]) -> Config:
    concept, match, deliver = raw["concept"], raw["match"], raw["deliver"]
    providers = {
        name: ProviderConfig(
            name=name,
            route=str(body.get("route", "login")),
            model=str(body.get("model", "")),
            label=str(body.get("label", name)),
            timeout_s=int(body.get("timeout_s", 240)),
            command=str(body.get("command", "")),
        )
        for name, body in concept.items()
        if isinstance(body, dict)
    }
    oauth = str(deliver.get("library", {}).get("oauth_path", "")).strip()
    return Config(
        providers=[str(p) for p in concept["providers"]],
        provider=providers,
        taste=str(concept.get("taste", "")),
        recent_genres=int(concept.get("recent_genres", 10)),
        search=[str(s) for s in match["search"]],
        min_tracks=int(match["min_tracks"]),
        max_tracks=int(match["max_tracks"]),
        title_floor=float(match["title_floor"]),
        artist_floor=float(match["artist_floor"]),
        mode=str(deliver["mode"]),
        outputs=[str(o) for o in deliver["outputs"]],
        title_prefix=bool(deliver.get("title_prefix", True)),
        oauth_path=Path(oauth).expanduser() if oauth else config_dir() / "oauth.json",
        privacy=str(deliver.get("library", {}).get("privacy", "unlisted")),
        slack_webhook_env=str(deliver.get("slack", {}).get("webhook_env", "ROULETTE_SLACK_WEBHOOK_URL")),
        raw=raw,
    )
