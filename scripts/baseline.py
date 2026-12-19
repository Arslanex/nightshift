"""Taban listesi anahtarı, okuma ve yazma.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
from pathlib import Path

BASELINE = "arch/baseline.json"

def baseline_key(v) -> tuple:
    """Taban listesi anahtarı: satır numaraları kaymasın diye atılır; izinli dosya listesi (A4) standart genişleyince
    değişir, anahtara girmez."""
    msg = re.sub(r":\d+\b", "", v[2])
    msg = re.sub(r"\(?\bsatır \d+\)?:? ?", "", msg).strip()   # C6 "satır 47: ...", B0 "(satır 1)"
    if v[0] == "A4" and " yalnız şunları taşır:" in msg:
        msg = msg.split(" yalnız şunları taşır:")[0] + " yalnız şunları taşır:"
    # envanter ya da standart genişleyince değişen listeler (S1 envanter, A1/A3 izinliler) anahtara girmez
    msg = re.sub(r"\((envanter|katmanlar|izinliler): [^)]*\)", r"(\1)", msg)
    if v[0] == "A1" and msg.startswith("kökte yalnız "):
        msg = "kökte yalnız izinli dosyalar olabilir"
    return (v[0], v[1], msg)


def load_baseline(cfg) -> set[tuple[str, str, str]]:
    path = cfg.project / BASELINE
    if not path.exists():
        return set()
    return {tuple(x) for x in json.loads(path.read_text(encoding="utf-8"))}

def write_baseline(cfg, errors: list[tuple[str, str, str]]) -> Path:
    path = cfg.project / BASELINE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted({tuple(e) for e in errors}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path
