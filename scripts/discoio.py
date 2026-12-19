"""Keşif notları: yazma, okuma ve dosya listesi.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


# ── yardımcılar ──────────────────────────────────────────────────────────────────────────────────
def wdir(project: Path) -> Path:
    d = project / _dc().WORK
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(project: Path, name: str, data) -> None:
    path = wdir(project) / name
    tmp = path.with_suffix(path.suffix + ".tmp")
    if name.endswith(".jsonl"):
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    else:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load(project: Path, name: str):
    path = project / _dc().WORK / name
    if not path.exists():
        raise SystemExit(f"discover: {name} yok; önce önceki aşamayı koş (nightshift discover run)")
    text = path.read_text(encoding="utf-8")
    if name.endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return json.loads(text)


def repo_files(project: Path) -> list[str]:
    if (project / ".git").exists():
        res = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=project, capture_output=True, text=True)
        if res.returncode == 0:
            return sorted(f for f in res.stdout.splitlines() if not any(p in _dc().SKIP for p in f.split("/")[:-1]))
    out = []
    for dirpath, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in _dc().SKIP]
        rel = Path(dirpath).relative_to(project)
        out += [(rel / f).as_posix() for f in files]
    return sorted(out)


def norm(token: str) -> str:
    """Alan adı biçimi: küçük harf, yaygın son ekler atılır, basit çoğul tekile iner."""
    t = token.lower().strip("_")
    parts = t.split("_")
    while len(parts) > 1 and parts[-1] in _dc().SUFFIX:
        parts = parts[:-1]
    t = "_".join(parts)
    if len(t) > 4 and t.endswith("ies"):
        t = t[:-3] + "y"
    elif len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def first_line(doc: str | None) -> str:
    if not doc:
        return ""
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            return line[:200]
    return ""


