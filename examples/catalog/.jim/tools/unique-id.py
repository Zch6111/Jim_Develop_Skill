"""Check that every catalog item has a unique integer ID."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=Path("catalog.json"))
    args = parser.parse_args()
    try:
        items = json.loads(args.file.read_text(encoding="utf-8"))
        if not isinstance(items, list) or not items:
            raise ValueError("expected a non-empty catalog")
        ids = [item["id"] for item in items]
        if not all(type(key) is int for key in ids) or len(ids) != len(set(ids)):
            raise ValueError("expected unique integer IDs")
    except (KeyError, TypeError, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "reason": str(error)}))
        return 1
    print(json.dumps({"ok": True, "items": len(items)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
