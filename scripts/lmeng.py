"""Lib analizi: motor sözleşmesi.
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


def _engine_mod(idx, pkg):
    return idx.by_path.get(f"{pkg}/{_lm().FACADE}")

def _is_list_ann(ann) -> bool:
    node = ann
    while isinstance(node, ast.Subscript):
        base = node.value
        name = base.id if isinstance(base, ast.Name) else getattr(base, "attr", "")
        if name in {"list", "List"}:
            return True
        node = node.slice if not isinstance(node.slice, ast.Tuple) else None
        if node is None:
            break
    return False

def _is_bool_ann(ann) -> bool:
    return isinstance(ann, ast.Name) and ann.id == "bool"

def _fields(cls: ast.ClassDef) -> dict[str, ast.AST | None]:
    out: dict[str, ast.AST | None] = {}
    for n in cls.body:
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            out[n.target.id] = n.annotation
    return out

def _pkg_class(idx, pkg: str, name: str) -> ast.ClassDef | None:
    for m in _lm()._mods(idx, pkg):
        got = m.classes.get(name)
        if got is not None:
            return got
    return None

def _return_names(fn) -> list[str]:
    if fn.returns is None:
        return []
    return [n.id for n in ast.walk(fn.returns) if isinstance(n, ast.Name)]

def _self_store(fn) -> list[int]:
    """Cephe metodunda self.x = satırları (__init__ sayılmaz, çağıran süzmeli)."""
    lines: list[int] = []
    for n in ast.walk(fn):
        targets = []
        if isinstance(n, ast.Assign):
            targets = list(n.targets)
        elif isinstance(n, ast.AnnAssign):
            targets = [n.target]
        elif isinstance(n, ast.AugAssign):
            targets = [n.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                lines.append(n.lineno)
    return lines

def _handler_names(h: ast.ExceptHandler) -> set[str]:
    if h.type is None:
        return {""}
    nodes = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    return {getattr(e, "id", "") or getattr(e, "attr", "") for e in nodes}

def _has_raise(body: list) -> bool:
    return any(isinstance(n, ast.Raise) for s in body for n in ast.walk(s))

def state_assigns(idx, pkg: str) -> list[tuple[str, str, int]]:
    """LS: motor cephesinde __init__ dışı self.x = . (dosya, fonksiyon, satır)."""
    mod = _engine_mod(idx, pkg)
    if mod is None:
        return []
    out = []
    for c in mod.classes.values():
        for f in c.body:
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) or f.name == "__init__":
                continue
            for line in _self_store(f):
                out.append((mod.rel, f"{c.name}.{f.name}", line))
    return out

def degraded_gaps(idx, pkg: str) -> list[tuple[str, str]]:
    """LD: ports.py'de Protocol varken cephe dönüş tipi degraded listesi taşımalı. (dosya, ileti)."""
    if not _lm().ports(idx, pkg) or _engine_mod(idx, pkg) is None:
        return []
    mod = _engine_mod(idx, pkg)
    found: list[ast.ClassDef] = []
    for c in mod.classes.values():
        for f in c.body:
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) or f.name.startswith("_"):
                continue
            for name in _return_names(f):
                cls = _pkg_class(idx, pkg, name)
                if cls is not None and not _lm()._is_protocol(cls):
                    found.append(cls)
    if not found:
        return [(mod.rel, "ports varken sonuç tipinde degraded listesi yok")]
    out = []
    seen = set()
    for cls in found:
        if cls.name in seen:
            continue
        seen.add(cls.name)
        fields = _fields(cls)
        has_deg = "degraded" in fields and _is_list_ann(fields["degraded"])
        flag = [n for n in ("missing", "ok") if n in fields and _is_bool_ann(fields[n])]
        rel = next((m.rel for m in _lm()._mods(idx, pkg) if cls.name in m.classes), mod.rel)
        if not has_deg:
            extra = f"; {', '.join(flag)} bayrağı yetmez" if flag else ""
            out.append((rel, f"{cls.name}: sonuç tipinde degraded: list[...] yok{extra}"))
        elif "missing" in flag:
            out.append((rel, f"{cls.name}: missing bool yetmez; degraded listesi asıl durumdur"))
    return out

def port_swallows(idx, pkg: str) -> list[tuple[str, int]]:
    """LP: engine.py geniş except (Exception/BaseException/çıplak) ve gövdede raise yok. (dosya, satır)."""
    mod = _engine_mod(idx, pkg)
    if mod is None:
        return []
    out = []
    for n in ast.walk(mod.tree):
        if not isinstance(n, ast.Try):
            continue
        for h in n.handlers:
            if not (_handler_names(h) & _lm()._BROAD) or _has_raise(h.body):
                continue
            out.append((mod.rel, h.lineno))
    return out
