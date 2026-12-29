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
    udp_targets: tuple[tuple[str, int], ...] = ()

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
        targets = tuple(_target(item) for item in raw.get("udp_targets") or ())
        return cls(level, targets)


def _target(text: str) -> tuple[str, int]:
    host, separator, port = str(text).strip().rpartition(":")
    if not separator or not host or not port.isdecimal() or not 0 < int(port) < 65536:
        raise ConfigError(f"UDP target {text!r} must look like host:port")
    return host, int(port)
