"""A concept a person supplies: a JSON file, or `-` for stdin."""

from __future__ import annotations

import sys
from pathlib import Path

from roulette.concept.schema import parse_concept
from roulette.types import Concept, RouletteError

NAME = "file"


def read(path: str | Path) -> str:
    """Return the raw text at path, or stdin when path is '-'."""
    if str(path) == "-":
        return sys.stdin.read()
    p = Path(path).expanduser()
    try:
        return p.read_text()
    except OSError as exc:
        raise RouletteError(f"cannot read concept file {p}: {exc.strerror or exc}") from exc


def load(path: str | Path) -> Concept:
    """Read and validate a supplied concept; it carries no model label."""
    concept = parse_concept(read(path))
    concept.provider = NAME
    concept.model = ""
    concept.label = ""
    return concept
