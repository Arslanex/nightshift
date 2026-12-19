"""Lib analizi: saflık ve dış paket.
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


def packages(idx) -> list[str]:
    return [f"lib/{n}" for n in idx.cfg.inventory.get("lib", [])]

def _mods(idx, pkg: str) -> list:
    return sorted((m for m in idx.mods.values() if m.path == pkg or m.path.startswith(pkg + "/")), key=lambda m: m.rel)

def _match(prefix: str, dotted: str) -> bool:
    return dotted == prefix or dotted.startswith(prefix + ".")

def _excepted(cfg, rel: str, target: str) -> bool:
    """architecture.yaml exceptions: {from: dosya ya da klasör, to: modül ya da ad (noktalı), why}."""
    for e in cfg.exceptions:
        src, to = str(e.get("from", "")).rstrip("/"), str(e.get("to", "")).replace("/", ".")
        bare = rel[:-3] if rel.endswith(".py") else rel
        if (rel == src or bare == src or rel.startswith(src + "/")) and _match(to, target):
            return True
    return False

def rules(cfg) -> dict:
    return cfg.core.get("lib_rules") or {}

def stages(idx, pkg: str) -> list[str]:
    """Aşama = paket kökünün alt paketi (kendi __init__.py'si olan klasör); testing/ paketi aşama değildir."""
    return sorted({m.path.split("/")[2] for m in _mods(idx, pkg) if m.is_pkg and m.path.count("/") == 2
                   and m.path.split("/")[2] != _lm().TESTING})

def helpers(idx, pkg: str) -> list[str]:
    """Kök yardımcısı: kökteki modül (engine, testing ve __init__ hariç)."""
    return sorted(m.path.split("/")[2] for m in _mods(idx, pkg)
                  if not m.is_pkg and m.path.count("/") == 2 and m.path.split("/")[2] not in _lm().ROOT_SKIP)

# ── L1 saflık ─────────────────────────────────────────────────────────────────────────────────
def _guarded(mod) -> set[int]:
    """`if TYPE_CHECKING:` gövdesindeki satırlar: yalnız tip için import, çalışma anında yüklenmez."""
    out: set[int] = set()
    for n in ast.walk(mod.tree):
        if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test):
            for b in n.body:
                out.update(range(b.lineno, (b.end_lineno or b.lineno) + 1))
    return out

def _qualnames(mod) -> dict[str, str]:
    q: dict[str, str] = {}
    for n in ast.walk(mod.tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.asname:
                    q[a.asname] = a.name
                else:
                    q[a.name.split(".")[0]] = a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
            for a in n.names:
                q[a.asname or a.name] = f"{n.module}.{a.name}"
    return q

def _chain(node) -> list[str] | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return [node.id] + parts[::-1]
    return None

def impurities(cfg, mod) -> list[tuple[str, str, int]]:
    """Modüldeki somut I/O: (ad, tür, satır). Takma adlar çözülür; istisnalar (exceptions) düşülür."""
    r = rules(cfg)
    mods, names, meths = r.get("modules") or {}, r.get("names") or {}, set(r.get("methods") or [])
    q = _qualnames(mod)
    skip = _guarded(mod)
    paths = any(v == "pathlib" or v.startswith("pathlib.") for v in q.values())   # yol metotları yalnız pathlib kullanan modülde
    local = set(mod.funcs) | set(mod.classes) | {n.id for n in ast.walk(mod.tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} \
        | {a.arg for n in ast.walk(mod.tree) if isinstance(n, ast.arguments) for a in [*n.posonlyargs, *n.args, *n.kwonlyargs]}
    hits: dict[str, tuple[str, int]] = {}

    def hit(qual: str, kind: str, line: int) -> None:
        if not _excepted(cfg, mod.rel, qual) and qual not in hits:
            hits[qual] = (kind, line)

    for n in ast.walk(mod.tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)) and not getattr(n, "level", 0) and n.lineno not in skip:
            full = [a.name for a in n.names] if isinstance(n, ast.Import) else \
                [n.module] + [f"{n.module}.{a.name}" for a in n.names] if n.module else []
            for f in full:
                for m, kind in mods.items():
                    if _match(m, f):
                        hit(m, kind, n.lineno)
        elif isinstance(n, (ast.Attribute, ast.Name)):
            ch = _chain(n)
            if not ch:
                continue
            root = q.get(ch[0])
            if root is None:
                if ch[0] in names and ch[0] not in local and len(ch) == 1:
                    hit(ch[0], names[ch[0]], n.lineno)   # yerleşik: open
                continue
            dotted = ".".join([root, *ch[1:]])
            for nm, kind in names.items():
                if "." in nm and _match(nm, dotted):
                    hit(nm, kind, n.lineno)
        if paths and isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in meths:
            hit(f"pathlib.{n.func.attr}", "dosya", n.lineno)
    return sorted(((k, v[0], v[1]) for k, v in hits.items()), key=lambda x: (x[2], x[0]))

def _stdlib() -> set[str]:
    return set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}

def allowed_external(cfg) -> list[str]:
    own = [str(e.get("module")) for e in ((cfg.manifest.get("lib") or {}).get("external") or []) if isinstance(e, dict)]
    return list(rules(cfg).get("external") or []) + own

def foreign(cfg, mod) -> list[tuple[str, int]]:
    """L2: izin listesinde olmayan üçüncü taraf importlar (modül, satır)."""
    std, own, ok = _stdlib(), cfg.pkgname, allowed_external(cfg)
    skip = _guarded(mod)
    out = {}
    for n in ast.walk(mod.tree):
        if getattr(n, "lineno", None) in skip:
            continue
        if isinstance(n, ast.Import):
            full = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
            full = [n.module]
            if not any(_match(a, n.module) for a in ok):
                full = [f"{n.module}.{a.name}" for a in n.names]
        else:
            continue
        for f in full:
            top = f.split(".")[0]
            if top in std or top == own or any(_match(a, f) for a in ok):
                continue
            out.setdefault(top, n.lineno)
    return sorted(out.items())

def purity(idx, pkg: str) -> dict:
    cache = idx.__dict__.setdefault("_lib_purity", {})
    if pkg in cache:
        return cache[pkg]
    cfg = idx.cfg
    found = [f"{q} ({m.rel.split('/', 2)[-1]})" for m in _mods(idx, pkg) for q, _, _ in impurities(cfg, m)]
    bad = len(found)
    exc = [f"{e.get('from')} → {e.get('to')}: {e.get('why')}" for e in cfg.exceptions
           if str(e.get("from", "")).startswith(pkg + "/") or str(e.get("from", "")).rstrip("/") == pkg]
    out = {"state": f"ihlal ({bad})" if bad else ("istisnalı" if exc else "saf"), "exceptions": exc}
    if found:
        out["violations"] = found[:6]
    cache[pkg] = out
    return out
