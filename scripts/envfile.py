#!/usr/bin/env python3
"""nightshift env: .env dosyalarıyla değer görmeden çalışmak. Anahtar adları, dolu/boş bilgisi ve .env.example'daki açıklama
satırı basılır; değer hiçbir çıktıya girmez. Yazma yalnız tek anahtarı değiştirir, öbür satırlara dokunmaz.

  nightshift env [keys] [--file F]                 anahtarlar: ad, dolu|boş, örnekteki açıklama (kısa)
  nightshift env check [--file F] [--example E]    örnekte olup dosyada olmayan (eksik), dosyada olup örnekte olmayan (fazla), boşlar
  nightshift env set KEY [--file F] (--value V | --stdin)   anahtarı yazar ya da değiştirir; çıktı yalnız anahtar adı
  nightshift env unset KEY [--file F]              anahtarı siler

--file ana proje köküne göre çözülür, iş worktree'sinden koşulsa da: .env git dışıdır, worktree'de yoktur, tek kopyası
ana dizindedir. Dosya verilmezse proje kökünde ve bir alt klasörde (backend/.env gibi) bulunan .env dosyaları gezilir. Sır değeri için
--stdin: değer komut satırına ve konuşmaya girmez (kullanıcı kendi terminalinde koşar).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
EXAMPLE_NAMES = (".env.example", ".env.sample", ".env.template", ".env.dist")
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__"}


class EnvError(Exception):
    pass


def parse(path: Path) -> list[tuple[str, bool, str]]:
    """[(anahtar, dolu mu, hemen üstündeki yorum)]: değer döndürülmez."""
    out, comment = [], ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip()
        if s.startswith("#"):
            comment = s.lstrip("#").strip()
            continue
        m = LINE.match(raw)
        if m:
            value = m.group(2).strip()
            if value[:1] in "\"'" and value[-1:] == value[:1] and len(value) >= 2:
                value = value[1:-1]
            elif "#" in value:
                value = value.split(" #", 1)[0].strip()
            out.append((m.group(1), bool(value), comment))
        if not s.startswith("#"):
            comment = ""
    return out


def env_files(root: Path) -> list[Path]:
    found = []
    for d in [root, *sorted(p for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIRS and not p.name.startswith("."))]:
        found += sorted(p for p in d.glob(".env*") if p.is_file() and p.name not in EXAMPLE_NAMES)
    return found


def example_for(path: Path, given: str | None, root: Path) -> Path | None:
    if given:
        p = (root / given).resolve()
        return p if p.is_file() else None
    for d in (path.parent, root):
        for name in EXAMPLE_NAMES:
            if (d / name).is_file():
                return d / name
    return None


def resolve(root: Path, given: str | None) -> list[Path]:
    if given:
        p = (root / given).resolve()
        if not p.is_file():
            raise EnvError(f"dosya yok: {given}")
        return [p]
    files = env_files(root)
    if not files:
        raise EnvError("projede .env dosyası yok (örnek dosyalar sayılmaz); --file ile ver")
    return files


def rel(p: Path, root: Path) -> str:
    try:
        return p.relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(p)


def short(text: str, n: int = 70) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def cmd_keys(root: Path, a) -> int:
    for f in resolve(root, a.file):
        ex = example_for(f, a.example, root)
        notes = {k: c for k, _, c in parse(ex)} if ex else {}
        rows = parse(f)
        print(f"{rel(f, root)}: {len(rows)} anahtar" + (f" (açıklama: {rel(ex, root)})" if ex else ""))
        width = max((len(k) for k, _, _ in rows), default=0)
        for k, filled, c in rows:
            note = notes.get(k) or c
            print(f"  {k:<{width}}  {'dolu' if filled else 'boş '}" + (f"  # {short(note)}" if note else ""))
    return 0


def cmd_check(root: Path, a) -> int:
    bad = 0
    for f in resolve(root, a.file):
        ex = example_for(f, a.example, root)
        have = {k: filled for k, filled, _ in parse(f)}
        print(f"{rel(f, root)}" + (f" ↔ {rel(ex, root)}" if ex else " (örnek dosya yok: yalnız boşlar)"))
        if ex:
            want = [k for k, _, _ in parse(ex)]
            missing = [k for k in want if k not in have]
            extra = [k for k in have if k not in set(want)]
            if missing:
                bad += 1
                print("  eksik: " + ", ".join(missing))
            if extra:
                print("  fazla (örnekte yok): " + ", ".join(extra))
        empty = [k for k, filled in have.items() if not filled]
        if empty:
            print("  boş: " + ", ".join(empty))
        if not (ex and (missing or extra)) and not empty:
            print("  tamam")
    return 1 if bad else 0


def write_atomic(path: Path, text: str) -> None:
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".nightshift-env-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def one_file(root: Path, given: str | None) -> Path:
    if given:
        p = (root / given).resolve()
        if not p.parent.is_dir():
            raise EnvError(f"klasör yok: {p.parent}")
        return p
    files = env_files(root)
    if len(files) != 1:
        raise EnvError("hangi dosya? --file ile ver (" + (", ".join(rel(f, root) for f in files) or "projede .env yok") + ")")
    return files[0]


def quote(value: str) -> str:
    if "\n" in value:
        raise EnvError("değer birden çok satır olamaz")
    return value if re.fullmatch(r"[A-Za-z0-9_./:@%+,-]*", value) else '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def cmd_set(root: Path, a) -> int:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", a.key):
        raise EnvError(f"geçersiz anahtar: {a.key}")
    if (a.value is None) == (not a.stdin):
        raise EnvError("değer için --value V ya da --stdin (biri)")
    value = sys.stdin.readline().rstrip("\n") if a.stdin else a.value
    path = one_file(root, a.file)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    new = f"{a.key}={quote(value)}"
    hits = [i for i, ln in enumerate(lines) if (m := LINE.match(ln)) and m.group(1) == a.key]
    if hits:
        lines[hits[0]] = new
        for i in reversed(hits[1:]):
            del lines[i]
    else:
        lines.append(new)
    write_atomic(path, "\n".join(lines) + "\n")
    print(f"{rel(path, root)}: {a.key} {'güncellendi' if hits else 'eklendi'} ({'dolu' if value else 'boş'})")
    return 0


def cmd_unset(root: Path, a) -> int:
    path = one_file(root, a.file)
    if not path.exists():
        raise EnvError(f"dosya yok: {rel(path, root)}")
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [ln for ln in lines if not ((m := LINE.match(ln)) and m.group(1) == a.key)]
    if len(kept) == len(lines):
        print(f"{rel(path, root)}: {a.key} yoktu")
        return 0
    write_atomic(path, "\n".join(kept) + ("\n" if kept else ""))
    print(f"{rel(path, root)}: {a.key} silindi")
    return 0


def main(argv: list[str], root: Path) -> int:
    p = argparse.ArgumentParser(prog="nightshift env", description="değer görmeden .env: anahtarlar, denetim, yazma")
    sub = p.add_subparsers(dest="cmd")
    for name in ("keys", "check"):
        s = sub.add_parser(name)
        s.add_argument("--file")
        s.add_argument("--example")
    s = sub.add_parser("set")
    s.add_argument("key")
    s.add_argument("--file")
    s.add_argument("--value")
    s.add_argument("--stdin", action="store_true", help="değeri standart girdiden oku (sır için; konuşmaya girmez)")
    s = sub.add_parser("unset")
    s.add_argument("key")
    s.add_argument("--file")
    if not argv or argv[0].startswith("-"):
        argv = ["keys", *argv]
    a = p.parse_args(argv)
    try:
        return {"keys": cmd_keys, "check": cmd_check, "set": cmd_set, "unset": cmd_unset}[a.cmd](root, a)
    except EnvError as exc:
        print(f"nightshift env: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path.cwd()))
