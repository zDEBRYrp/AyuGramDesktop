"""Inspect a plugin and return JSON for the desktop plugin manager."""

import json
import sys
from pathlib import Path

from metadata import inspect_source


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: inspect_plugin.py <plugin>", file=sys.stderr)
        return 2
    try:
        result = inspect_source(Path(sys.argv[1])).as_dict()
    except (OSError, ValueError, UnicodeError, SyntaxError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
