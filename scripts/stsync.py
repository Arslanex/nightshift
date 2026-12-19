"""Adımlar: eşleme ve senkron.
Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """steps kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _host():
    if HOST is None:
        raise RuntimeError("bind(steps) çağrılmadı")
    return HOST


def _calls(v) -> list[str]:
    return [c.strip() for c in str(v or "").split(",") if c.strip()]

def step_matches(have: dict, want: dict) -> bool:
    """Yazılı adım kodun bu adımı mı: hata kodu aynı, çağrılar kodda (kısa ad Sınıf.metot'un sonu sayılır), paket aynı.
    Bu üçü yoksa denetim metni karşılaştırılır. out ve in adlandırmadır, eşleşmeyi bozmaz."""
    if have.get("raises") and str(have["raises"]) != str(want.get("raises", "")):
        return False
    if have.get("call"):
        got = _calls(want.get("call"))
        if not all(any(g == c or g.endswith("." + c) for g in got) for c in _calls(have["call"])):
            return False
    if have.get("uses"):
        hu, wu = str(have["uses"]), str(want.get("uses", ""))
        if hu != wu and hu.split(":")[0] != wu.split(":")[0]:
            return False
    if not (have.get("raises") or have.get("call") or have.get("uses")):
        return bool(have.get("check")) and str(have["check"]) == str(want.get("check", ""))
    return True

def match_steps(have: list, want: list) -> list[int | None]:
    """Yazılı adımları kod adımlarına sırayla eşler (alt dizi): her yazılı adım için kodda karşılığının sırası ya da None."""
    out: list[int | None] = []
    j = 0
    for h in have:
        h = h if isinstance(h, dict) else {}
        k = next((k for k in range(j, len(want)) if step_matches(h, want[k])), None)
        out.append(k)
        if k is not None:
            j = k + 1
    return out

def synced_steps(have: list, want: list) -> list[dict]:
    """Koddan çıkan adımlar, eşleşen yazılı adımın insan alanları (do, note, writes) korunarak."""
    pairs = match_steps(have, want)
    keep = {k: have[i] for i, k in enumerate(pairs) if k is not None and isinstance(have[i], dict)}
    rows = []
    for k, w in enumerate(want):
        row = {x: w[x] for x in _host().STEP_KEYS if x in w and x not in ("do", "note", "writes")}
        old = keep.get(k, {})
        if old.get("out") and not row.get("out"):
            row["out"] = old["out"]
        for x in ("writes", "do", "note"):
            if x in old:
                row[x] = old[x]
        rows.append(row)
    return rows

def sync_flow_text(text: str, key: str, rows: list[dict]) -> str:
    """Akış dosyasının metninde yalnız 'key' akışının steps bloğunu değiştirir; yorumlar ve diğer alanlar kalır."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if _host()._am().re.match(rf"^{_host()._am().re.escape(key)}\s*:", ln)), None)
    if start is None:
        raise ValueError(f"akış dosyada yok: {key}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i].startswith((" ", "#"))), len(lines))
    st = next((i for i in range(start + 1, end) if _host()._am().re.match(r"^  steps\s*:", lines[i])), None)
    if st is None:
        raise ValueError(f"{key}: steps bloğu yok")
    stop = st + 1
    while stop < end and (lines[stop].startswith("    ") or not lines[stop].strip() and stop + 1 < end and lines[stop + 1].startswith("    -")):
        stop += 1
    block = ["  steps:", *[f"    - {step_text(r)}" for r in rows]] if rows else ["  steps: []"]
    return "\n".join(lines[:st] + block + lines[stop:])

def step_text(row: dict) -> str:
    parts = []
    for k in _host().STEP_KEYS:
        if k in row:
            v = row[k]
            parts.append(f"{k}: {_host()._am().json.dumps(v, ensure_ascii=False) if isinstance(v, str) else '[' + ', '.join(v) + ']'}")
    return "{" + ", ".join(parts) + "}"

def find_method(idx: _am().Index, feature: str, service: str, concept: list[str] | None = None):
    """Feature'da Sınıf.metot. concept verilirse (akış dosyasının yolu) önce o alt paketin modülleri aranır:
    iki alt pakette aynı adlı sınıf olduğunda akış kendi kavramının koduna bağlanır."""
    cls_name, _, meth = service.partition(".")
    hits = []
    for mod in idx.mods.values():
        if not mod.path.startswith(f"features/{feature}/") and mod.path != f"features/{feature}":
            continue
        cls = mod.classes.get(cls_name)
        if cls is None:
            continue
        for f in cls.body:
            if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and f.name == meth:
                if concept is None:
                    return mod, cls, f
                hits.append((mod, cls, f))
    if concept is not None:
        return next((h for h in hits if _host()._am()._concept(h[0], feature) == concept), hits[0] if hits else (None, None, None))
    return None, None, None

def flow_code_concept(flow: dict) -> list[str]:
    """Akış dosyasının yolundan servisin olması gereken alt paket ([] = feature kökü)."""
    parts = _host()._am().flow_file_parts(flow["file"])
    if not parts:
        return []
    return [] if parts[1] == [flow["feature"]] else parts[1]
