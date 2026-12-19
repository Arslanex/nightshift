#!/usr/bin/env python3
"""nightshift kaynak denetimi: bin/, scripts/, tests/, standards/, examples/ altındaki Python 3.10+ sözdizimi ve biçim.
Derleme; satır sonu boşluğu, sekme, CR ve eksik son satır sonu. Yalnız stdlib.
Çıkış 0 temiz, 1 sorun."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREES = ("bin", "scripts", "tests", "standards", "examples")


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
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            bad.append(f"{rel}: {exc}")
            continue
        try:
            compile(text, rel, "exec")
        except SyntaxError as exc:
            bad.append(f"{rel}: {exc}")
        if b"\r" in raw:
            bad.append(f"{rel}: CR satır sonu")
        if b"\t" in raw:
            bad.append(f"{rel}: sekme")
        if text and not text.endswith("\n"):
            bad.append(f"{rel}: son satır sonu yok")
        for i, line in enumerate(text.splitlines(), 1):
            if line.endswith(" ") or line.endswith("\t"):
                bad.append(f"{rel}:{i}: satır sonu boşluğu")
    return bad


def main() -> int:
    bad = problems()
    if bad:
        print("lint: kaynak denetimi geçmedi", file=sys.stderr)
        for line in bad:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"lint: {len(sources())} dosya temiz")
    return 0


if __name__ == "__main__":
    sys.exit(main())
