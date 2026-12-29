"""Compare a new canboat.json with the one in use, before replacing it.

Usage: python3 tools/check_database.py path/to/new/canboat.json
"""

import json
from pathlib import Path
import sys

CURRENT = Path(__file__).parent.parent / "nmea2000_simulator/n2ksim/data/canboat.json"


def load(path: Path) -> tuple[str, dict[tuple[int, str], dict]]:
    """Return the version and the definitions."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["Version"], {(item["PGN"], item["Id"]): item for item in data["PGNs"]}


def main() -> int:
    """Print what is new, gone and changed."""
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    old_version, old = load(CURRENT)
    new_version, new = load(Path(sys.argv[1]))
    print(f"{old_version} -> {new_version}")
    for title, keys in (
        ("New", new.keys() - old.keys()),
        ("Gone", old.keys() - new.keys()),
        ("Changed", {key for key in old.keys() & new.keys() if old[key] != new[key]}),
    ):
        print(f"\n{title}: {len(keys)}")
        for pgn, name in sorted(keys):
            print(f"  {pgn} {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
