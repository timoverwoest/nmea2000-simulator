"""The options which Home Assistant passes to the app."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

LOG_LEVELS = ("debug", "info", "warning", "error")


class ConfigError(ValueError):
    """The options are invalid."""


@dataclass(frozen=True, slots=True)
class Options:
    """The validated options."""

    log_level: str = "info"

    @classmethod
    def load(cls, path: Path) -> Options:
        """Read the options file; without a file the defaults apply."""
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as err:
            raise ConfigError(f"{path} is not valid JSON") from err
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> Options:
        """Validate the options."""
        level = raw.get("log_level", "info")
        if level not in LOG_LEVELS:
            raise ConfigError(f"Unknown log level: {level}")
        return cls(level)
