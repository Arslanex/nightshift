"""Lib analizi: port, yüzey ve tür.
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


# ── Kart: yüzey, portlar, harita ──────────────────────────────────────────────────────────────
def _is_protocol(c: ast.ClassDef) -> bool:
    return any(ast.unparse(b).split("[")[0].endswith("Protocol") for b in c.bases)

def _meths(c: ast.ClassDef) -> set[str]:
    return {f.name for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}

def ports(idx, pkg: str) -> dict[str, dict]:
    """Paketin Protocol'leri -> {implemented_by: aynı metotları taşıyan dış sınıflar, test_double: testing.py'deki sınıflar}.
    Fonksiyon, lambda ya da fabrika ile verilen uygulama statik olarak bulunamaz: implemented_by boşsa 'bilinmiyor'.
    Eşleşme metot adıyladır: liste adaydır, kesin değildir."""
    cache = idx.__dict__.setdefault("_lib_ports", {})
    if pkg in cache:
        return cache[pkg]
    out = cache.setdefault(pkg, {})
    testing = idx.by_path.get(f"{pkg}/{_lm().TESTING}")
    for m in _lm()._mods(idx, pkg):
        for c in m.classes.values():
            if not _is_protocol(c) or not _meths(c):
                continue
            need = _meths(c)
            impl = sorted(f"{o.rel}:{k.name}" for o in idx.mods.values()
                          if not (o.path == pkg or o.path.startswith(pkg + "/")) and o.path.split("/")[0] in ("features", "infra", "interface", "worker")
                          for k in o.classes.values() if not _is_protocol(k) and need <= _meths(k))
            doubles = sorted(k.name for k in (testing.classes.values() if testing else []) if need <= _meths(k))
            out[c.name] = {"implemented_by": impl[:4] or ["bilinmiyor"], "test_double": doubles}
    return out

def outside_names(idx, pkg: str) -> set[str]:
    cache = idx.__dict__.setdefault("_lib_outside", {})
    if pkg in cache:
        return cache[pkg]
    names: set[str] = cache.setdefault(pkg, set())
    for m in idx.mods.values():
        if m.path == pkg or m.path.startswith(pkg + "/"):
            continue
        if any(t == pkg or t.startswith(pkg + "/") or idx.resolve(t, n)[0].startswith(pkg + "/") for t, n in m.imports.values()):
            for n in ast.walk(m.tree):
                if isinstance(n, ast.Name):
                    names.add(n.id)
                elif isinstance(n, ast.Attribute):
                    names.add(n.attr)
    return names

def surface(idx, pkg: str) -> dict[str, list[str]]:
    root = idx.by_path.get(pkg)
    out = {"facade": [], "config": [], "ports": [], "types": [], "functions": [], "values": [], "unused": []}
    if root is None or not root.all:
        return out
    used = outside_names(idx, pkg)
    for name in root.all:
        path, sym = idx.resolve(pkg, name)
        mod = idx.by_path.get(path)
        node = (mod.classes.get(sym) or mod.funcs.get(sym)) if mod and sym else None
        if isinstance(node, ast.ClassDef):
            if _is_protocol(node):
                kind = "ports"
            elif name.endswith("Engine") or path == f"{pkg}/{_lm().FACADE}" and _meths(node):
                kind = "facade"
            elif path == f"{pkg}/config" or name.endswith("Config"):
                kind = "config"
            else:
                kind = "types"
        elif node is not None:
            kind = "functions"
        else:
            kind = "values"
        out[kind].append(name)
        if name not in used:
            out["unused"].append(name)
    return out

def stage_map(idx, am, pkg: str) -> dict:
    """Motor: aşamalar (seviye, döngü, kod satırı, modül sayısı, kapı), kök yardımcılarını kullanan aşamalar, cephe.
    Saf paket: konu modülleri (seviye, döngü, kod satırı)."""
    st = _lm().stages(idx, pkg)
    names, edges = _lm().graph(idx, am, pkg)

    def lines(prefix: str) -> int:
        return sum(am.code_lines(m.text, m.tree) for m in idx.mods.values() if m.path == prefix or m.path.startswith(prefix + "/"))

    if st:
        sub = {n: {d for d in edges.get(n, ()) if d in st} for n in st}
        lv, cyc = _lm().levels(am, st, sub)
        items = {}
        for s in st:
            gate = idx.by_path.get(f"{pkg}/{s}")
            item = {"lines": lines(f"{pkg}/{s}"), "modules": sum(1 for m in idx.mods.values() if m.path == f"{pkg}/{s}" or m.path.startswith(f"{pkg}/{s}/"))}
            if gate is not None and gate.all:
                item["gate"] = gate.all[:6] + (["…"] if len(gate.all) > 6 else [])
            items[s] = item
        help_ = {h: sorted(s for s in st if h in edges.get(s, ())) for h in _lm().helpers(idx, pkg)}
        out = {"levels": lv, "cycles": cyc, "items": items, "helpers": help_}
        if f"{pkg}/{_lm().FACADE}" in idx.by_path:
            inside = sorted({t for r, t, _ in _lm().layering(idx, am, pkg) if r.endswith(f"/{_lm().FACADE}.py")})
            out["facade"] = {"lines": lines(f"{pkg}/{_lm().FACADE}"), "reaches_inside": inside}
        return {"stages": out}
    mods = [n for n in names if n not in (_lm().TESTING,)]
    sub = {n: {d for d in edges.get(n, ()) if d in mods} for n in mods}
    lv, cyc = _lm().levels(am, mods, sub)
    return {"modules": {"levels": lv, "cycles": cyc, "items": {n: {"lines": lines(f"{pkg}/{n}")} for n in mods}}}

def kind(idx, pkg: str) -> str:
    return "engine" if _lm().stages(idx, pkg) or f"{pkg}/{_lm().FACADE}" in idx.by_path or ports(idx, pkg) else "pure"
