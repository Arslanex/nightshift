#!/usr/bin/env python3
"""nightshift kaynak derlemesi: bin/, scripts/, tests/ altındaki Python 3.10+ sözdizimi.
Yalnız stdlib. Çıkış 0 temiz, 1 sözdizimi hatası."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREES = ("bin", "scripts", "tests")


def sources() -> list[Path]:
    files = [ROOT / "bin" / "nightshift"]
    for tree in TREES:
        files += sorted((ROOT / tree).rglob("*.py"))
    seen, out = set(), []
    for path in files:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        out.append(path)
    return out


def problems() -> list[str]:
    bad = []
    for path in sources():
        rel = path.relative_to(ROOT).as_posix()
        try:
            compile(path.read_text(encoding="utf-8"), rel, "exec")
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            bad.append(f"{rel}: {exc}")
    return bad


def main() -> int:
    bad = problems()
    if bad:
        print("lint: kaynak derlenmedi", file=sys.stderr)
        for line in bad:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"lint: {len(sources())} dosya derlendi")
    return 0


if __name__ == "__main__":
    sys.exit(main())
