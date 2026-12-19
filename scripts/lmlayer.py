"""Lib analizi: katman, graf ve döngü.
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
    """libmap kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _lm():
    if HOST is None:
        raise RuntimeError("bind(libmap) çağrılmadı")
    return HOST


# ── L4 motor katmanı, LY döngü ──────────────────────────────────────────────────────────────
def _reached(idx, tpath: str, tname: str | None) -> str:
    """Import satırının gerçekten yüklediği modül: `from .a import b` b bir modülse a/b, değilse a."""
    if tname and f"{tpath}/{tname}" in idx.by_path:
        return f"{tpath}/{tname}"
    return tpath

def layering(idx, am, pkg: str) -> list[tuple[str, str, str]]:
    """L4: (dosya, hedef, neden). Yalnız aşaması olan paketlerde (motor düzeni)."""
    st = set(_lm().stages(idx, pkg))
    if not st:
        return []
    out = []
    for m in _lm()._mods(idx, pkg):
        rest = m.path[len(pkg) + 1:].split("/") if m.path != pkg else []
        if rest and rest[0] in st:
            role = "stage"
        elif rest == [_lm().FACADE]:
            role = "facade"
        elif rest == [_lm().TESTING] or not rest:
            role = "root"
        else:
            role = "helper"
        skip = am._type_only(m)
        seen = set()
        for local, (tpath, tname) in m.imports.items():
            if local in skip:
                continue
            got = _reached(idx, tpath, tname)
            if not (got == pkg or got.startswith(pkg + "/")) or got in seen:
                continue
            seen.add(got)
            t = got[len(pkg) + 1:].split("/") if got != pkg else []
            short = got[len(pkg) + 1:] or "(paket kökü)"
            why = None
            if role == "stage":
                if not t:
                    why = "aşama paket kökünü import etmez (yukarıyı bilmez)"
                elif t == [_lm().FACADE]:
                    why = "aşama cepheyi (engine.py) import etmez"
                elif t[0] in st and t[0] != rest[0] and len(t) > 1:
                    why = f"başka aşamaya yalnız kapısından girilir (doğrusu: from ..{t[0]} import ...)"
            elif role == "helper" and t and t[0] in st:
                why = "kök yardımcısı aşama import etmez (ortak kod aşamaların altında durur)"
            elif role == "facade" and not t:
                why = "cephe kendi paket kökünü import etmez"
            elif role in ("facade", "root") and t and t[0] in st and len(t) > 1:
                why = f"aşamaya yalnız kapısından girilir (doğrusu: from .{t[0]} import ...)"
            if why:
                out.append((m.rel, short, why))
    return out

def _children_key(container: str):
    def key(path: str) -> str | None:
        if not path.startswith(container + "/"):
            return None
        return path[len(container) + 1:].split("/")[0]
    return key

def graph(idx, am, container: str) -> tuple[list[str], dict[str, set[str]]]:
    """Bir klasörün doğrudan çocukları (modül ya da alt paket) arasındaki import grafiği."""
    mods = [m for m in idx.mods.values() if m.path.startswith(container + "/")]
    key = _children_key(container)
    names = sorted({key(m.path) for m in mods})
    return names, am._internal_edges(idx, mods, key)

def cycles(idx, am, pkg: str) -> list[tuple[str, list[str]]]:
    """LY: paketin her klasöründe çocuklar arası döngü: (klasör, gösterim yolu)."""
    out = []
    for c in sorted({m.path for m in _lm()._mods(idx, pkg) if m.is_pkg}):
        names, edges = graph(idx, am, c)
        for comp in am._sccs(names, edges):
            if len(comp) > 1:
                out.append((c, am._cycle_path(comp, edges)))
    return out

def levels(am, names: list[str], edges: dict[str, set[str]]) -> tuple[list[list[str]], list[list[str]]]:
    comps = am._sccs(names, edges)
    comp_of = {n: i for i, comp in enumerate(comps) for n in comp}
    level: dict[int, int] = {}

    def lvl(i: int) -> int:
        if i not in level:
            deps = {comp_of[d] for n in comps[i] for d in edges.get(n, ()) if d in comp_of and comp_of[d] != i}
            level[i] = -1   # döngü koruması
            level[i] = 1 + max((lvl(d) for d in deps), default=-1)
        return level[i]

    rows: list[list[str]] = []
    for i, comp in enumerate(comps):
        k = lvl(i)
        while len(rows) <= k:
            rows.append([])
        rows[k] += comp
    return [sorted(r) for r in rows], [c for c in comps if len(c) > 1]

# ── LT tip yolu ───────────────────────────────────────────────────────────────────────────────
def crossings(idx, am) -> list[dict]:
    """lib'de tanımlı adın lib dışından, kanonik yol (lib paket kökü) dışından alındığı importlar ve yeniden dışa açımlar.
    Her kayıt: {rel, kind: via|interface|reexport, names, via, lib}. `import app.x as y` biçimi izlenmez (ad düzeyinde değil)."""
    if "_lib_crossings" in idx.__dict__:
        return idx.__dict__["_lib_crossings"]
    out = idx.__dict__.setdefault("_lib_crossings", [])
    for m in sorted(idx.mods.values(), key=lambda m: m.rel):
        layer = m.path.split("/")[0]
        if layer == "lib":
            continue
        mine = am.pkg_key(m.path)
        got: dict[tuple[str, str], list[str]] = {}
        for local, (tpath, tname) in m.imports.items():
            if tname is None or tpath == "lib" or tpath.startswith("lib/"):
                continue
            where = idx.resolve(tpath, tname)[0]
            if not where.startswith("lib/") or (mine and am.pkg_key(tpath) == mine):
                continue
            got.setdefault((am.pkg_key(tpath) or tpath, "/".join(where.split("/")[:2])), []).append(tname)
        for (via, lib), names in sorted(got.items()):
            out.append({"rel": m.rel, "kind": "interface" if layer == "interface" else "via", "names": sorted(set(names)),
                        "via": via, "lib": lib})
        if m.is_pkg and layer == "features" and m.path.count("/") == 1 and m.all:
            names = sorted(n for n in m.all if n in m.imports and idx.resolve(*m.imports[n])[0].startswith("lib/"))
            libs = sorted({"/".join(idx.resolve(*m.imports[n])[0].split("/")[:2]) for n in names})
            if names:
                out.append({"rel": m.rel, "kind": "reexport", "names": names, "via": m.path, "lib": ", ".join(libs)})
    return out
