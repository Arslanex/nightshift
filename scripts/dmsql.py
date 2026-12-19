"""Veri modeli: SQL kodundan tablo.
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
    """datamodel kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dmod():
    if HOST is None:
        raise RuntimeError("bind(datamodel) çağrılmadı")
    return HOST


def _name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Subscript):
        return _name(node.value)
    return ""

def _kw(call: ast.Call | None, key: str):
    for k in (call.keywords if call is not None else []):
        if k.arg == key:
            return k.value
    return None

def _const(node):
    return node.value if isinstance(node, ast.Constant) else None

def _expr(node):
    """Tırnaklı ek açıklama ("str | None") açılır."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return None
    return node

def _unwrap(ann) -> tuple[ast.AST | None, bool]:
    """Mapped[X] içindeki tip ve Optional / Union[.., None] / | None var mı; Mapped değilse (None, False)."""
    ann = _expr(ann)
    if not (isinstance(ann, ast.Subscript) and _name(ann.value) == "Mapped"):
        return None, False
    inner, optional = _expr(ann.slice), False
    while inner is not None:
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Optional":
            inner, optional = _expr(inner.slice), True
            continue
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Union" and isinstance(inner.slice, ast.Tuple):
            parts = list(inner.slice.elts)
        elif isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.BitOr):
            parts = [inner.left, inner.right]
        else:
            break
        rest = [x for x in parts if not (isinstance(x, ast.Constant) and x.value is None)]
        if len(rest) == len(parts) or len(rest) != 1:
            return None, False   # gerçek birleşim: okunmaz
        inner, optional = _expr(rest[0]), True
    return inner, optional

def _tablename(cls: ast.ClassDef):
    """`__tablename__` değeri (metin değilse ''), yoksa None."""
    for s in cls.body:
        if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in s.targets):
            v = _const(s.value)
            return v if isinstance(v, str) else ""
    return None

def _classes(src: Path) -> tuple[dict, list[tuple[str, ast.ClassDef, str]], list[tuple[str, int, str]]]:
    """infra altındaki sınıflar (ad -> [(dosya, sınıf)]; taban ve mixin çözümü), models/ içindeki tablo sınıfları ve
    models/ içinde modül düzeyi X = Table("ad", ...) tabloları ((dosya, satır, ad); okunmaz, söylenir)."""
    index: dict[str, list] = {}
    tables, loose = [], []
    for path in sorted(src.glob("infra/*/**/*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        rel = path.relative_to(src).as_posix()
        for n in tree.body:
            if isinstance(n, ast.ClassDef):
                index.setdefault(n.name, []).append((rel, n))
                tname = _tablename(n) if path.parent.name == "models" else None
                if tname is not None:
                    tables.append((rel, n, tname))
            call = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) and path.parent.name == "models" else None
            if isinstance(call, ast.Call) and _name(call.func).split(".")[-1] == "Table":
                arg = call.args[0] if call.args else None
                loose.append((rel, n.lineno, arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else "?"))
    return index, tables, loose

def _enums(src: Path, by: str) -> dict[str, list[str] | None]:
    """Projedeki Enum sınıfları: ad -> üye adları (by="name"; SQLAlchemy Enum(PyEnum) adı saklar) ya da metin değerleri
    (by="value"; Mongo değeri saklar). Aynı ad iki yerde ya da değer metin değil: None."""
    out: dict[str, list[str] | None] = {}
    for path in sorted(src.rglob("*.py")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text) if "Enum" in text else None
        except (OSError, SyntaxError):
            continue
        for n in ast.walk(tree) if tree else []:
            if isinstance(n, ast.ClassDef) and any(_name(b).endswith("Enum") for b in n.bases):
                members = [st for st in n.body if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)]
                got = [st.targets[0].id if by == "name" else _const(st.value) for st in members]
                ok = all(isinstance(v, str) for v in got) and (bool(got) or by == "name")   # üyesiz değer listesi okunamadı
                out[n.name] = None if n.name in out or not ok else sorted(got)
    return out

def _base_chain(index: dict, cls: ast.ClassDef, rel: str, notes: list[str], skip, why_more=lambda _b, _d: "") -> tuple[list, bool]:
    """Taban ve mixin zinciri (önce en uzak): infra içinde tek tanımlı tabanlar; okunamayan taban (bulunamadı, birden çok
    yerde ya da why_more'un söylediği) not düşer ve kayıt `partial` olur."""
    chain, todo, seen, partial = [], [_name(b) for b in cls.bases], set(), False
    while todo:
        b = todo.pop(0)
        if b in seen or skip(b):
            continue
        seen.add(b)
        defs = index.get(b, [])
        why = "infra içinde bulunamadı" if not defs else "birden çok yerde tanımlı" if len(defs) > 1 else why_more(b, defs[0][1])
        if why:
            partial = True
            notes.append(f"{rel}:{cls.lineno}: {cls.name} tabanı {b} {why}: alanları okunmadı")
            continue
        chain.insert(0, defs[0])
        todo += [_name(x) for x in defs[0][1].bases]
    return chain, partial

def code_tables(src: Path) -> tuple[list[dict], list[str]]:
    """infra/*/models/*.py tabloları ve okunamayan yerler (dosya:satır: neden). Taban ve mixin sınıflarının alanları
    infra içinde tek tanımlıysa okunur; okunamayan tabanı olan tablo `partial` olur (planlı alanın ya da unique'in
    yokluğu söylenmez)."""
    index, found, loose = _classes(src)
    enums = _enums(src, "name")
    tables, notes = [], [f"{rel}:{line}: {name}: Table() ile tanımlı tablo okunmadı (ara tablo: data.yaml'a elle yaz ya da "
                         "Mapped sınıfı olarak tanımla)" for rel, line, name in loose]
    for rel, cls, tname in found:
        if not tname:
            notes.append(f"{rel}:{cls.lineno}: {cls.name}: __tablename__ metin değil")
            continue
        rec = {"module": Path(rel).stem, "table": tname, "file": rel, "fields": {}, "unique": set(), "partial": False}
        chain, rec["partial"] = _base_chain(index, cls, rel, notes,
                                            lambda b: b in _dmod().ROOT_BASES or (b == "Base" and b not in index),   # tanımsız Base: henüz iskelet
                                            lambda b, d: "kendisi tablo (kalıtımlı tablo okunmaz)" if _tablename(d) is not None
                                            else "tablonun kendi adını taşıyor" if b == cls.name else "")
        for where, c in chain + [(rel, cls)]:
            _dmod()._read_body(c, where, rec, notes, enums)
        tables.append(rec)
    return tables, notes
