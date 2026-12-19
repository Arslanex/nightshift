"""Adımlar: Outline.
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


# ── Çağrı taslağı: bir servis metodundan bağımlılık adımları ve hata kodları ──────────────────────
def _ann_type(idx: _am().Index, mod: _am().Module, ann, depth: int = 0) -> tuple[str, str | None] | None:
    if ann is None or depth > 3:
        return None
    if isinstance(ann, _host()._am().ast.Name) and ann.id not in mod.classes and ann.id not in mod.imports:
        for n in mod.tree.body:  # aynı modülde takma ad
            if isinstance(n, _host()._am().ast.Assign) and any(isinstance(x, _host()._am().ast.Name) and x.id == ann.id for x in n.targets):
                return _ann_type(idx, mod, n.value, depth + 1)
    got = _ann_type_raw(idx, mod, ann)
    if got and got[1]:
        d_mod, node = idx.definition(*got)
        if d_mod is not None and node is None:  # tip takma adı: X = Annotated[Sınıf, Depends(...)]
            for n in d_mod.tree.body:
                if isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) and n.value is not None and any(
                        isinstance(x, _host()._am().ast.Name) and x.id == got[1] for x in (n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target])):
                    return _ann_type(idx, d_mod, n.value, depth + 1) or got
    return got

def _ann_type_raw(idx: _am().Index, mod: _am().Module, ann) -> tuple[str, str | None] | None:
    if ann is None:
        return None
    for node in _host()._am().ast.walk(ann):
        if isinstance(node, _host()._am().ast.Name):
            got = idx.lookup(mod, node.id)
            if got:
                return got
        if isinstance(node, _host()._am().ast.Attribute) and isinstance(node.value, _host()._am().ast.Name):
            got = idx.lookup(mod, node.value.id)
            if got:
                return idx.resolve(got[0] if got[1] is None else got[0], node.attr if got[1] is None else got[1])
    return None

def _class_fields(idx: _am().Index, mod: _am().Module, cls: _am().ast.ClassDef) -> dict[str, tuple[str, str | None]]:
    fields: dict[str, tuple[str, str | None]] = {}
    for n in cls.body:
        if isinstance(n, _host()._am().ast.AnnAssign) and isinstance(n.target, _host()._am().ast.Name):
            t = _ann_type(idx, mod, n.annotation)
            if t:
                fields[n.target.id] = t
        # __init__ ve bağlam girişi (__enter__/__aenter__: UnitOfWork gibi depoları orada kuran sınıflar)
        if isinstance(n, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and n.name in ("__init__", "__enter__", "__aenter__"):
            params = {a.arg: _ann_type(idx, mod, a.annotation) for a in n.args.args + n.args.kwonlyargs}
            for s in _host()._am().ast.walk(n):
                if isinstance(s, _host()._am().ast.Assign) and len(s.targets) == 1:
                    t = s.targets[0]
                    if isinstance(t, _host()._am().ast.Attribute) and isinstance(t.value, _host()._am().ast.Name) and t.value.id == "self":
                        if isinstance(s.value, _host()._am().ast.Name) and params.get(s.value.id):
                            fields[t.attr] = params[s.value.id]
                        elif isinstance(s.value, _host()._am().ast.Call) and isinstance(s.value.func, (_host()._am().ast.Name, _host()._am().ast.Attribute)):
                            got = _ann_type(idx, mod, s.value.func)   # self.x = Sınıf(...): alanın tipi o sınıf
                            if got and got[1] and isinstance(idx.definition(*got)[1], _host()._am().ast.ClassDef):
                                fields.setdefault(t.attr, got)
                elif isinstance(s, _host()._am().ast.AnnAssign) and isinstance(s.target, _host()._am().ast.Attribute):
                    t2 = _ann_type(idx, mod, s.annotation)
                    if t2:
                        fields[s.target.attr] = t2
    return fields

def _chain(expr) -> list[str] | None:
    names = []
    while isinstance(expr, _host()._am().ast.Attribute):
        names.append(expr.attr)
        expr = expr.value
    if isinstance(expr, _host()._am().ast.Call):
        return None
    if isinstance(expr, _host()._am().ast.Name):
        return [expr.id, *reversed(names)]
    return None

def _code_of(call: _am().ast.Call, aliases: dict[str, str] | None = None) -> str | None:
    f = call.func
    name = f.attr if isinstance(f, _host()._am().ast.Attribute) else f.id if isinstance(f, _host()._am().ast.Name) else ""
    if not name.endswith("Error") or not call.args:
        return None
    arg = call.args[0]
    if isinstance(arg, _host()._am().ast.Attribute):
        return arg.attr
    if isinstance(arg, _host()._am().ast.Name) and aliases and arg.id in aliases:
        return aliases[arg.id]  # code = Code.x; raise XError(code)
    if isinstance(arg, _host()._am().ast.Name) and arg.id.isupper():
        return arg.id
    return None

def step_target(idx: "Index", path: str, name: str | None, func: _am().ast.expr | None = None) -> bool:
    """Bu çağrı akışın bağımlılığı sayılır mı. Tek istisna: modülde atamayla kurulan bir nesnenin metodu
    (metrics.SAYAC.set(...), SAYAC.inc(): ölçüm ve log gibi; çözücü adı SAYAC'ta bırakır). Adım çıkarıcı (Steps) bu
    çağrıyı adım yazmaz; bağımlılık toplayıcı (Outline) sayarsa akış iki kontrolü birden geçemez (adım yazılırsa sıra,
    yazılmazsa adımlar kızarır). Adı doğrudan çağrılan modül nesnesi (async_session()) ve adsız modül erişimi yine sayılır."""
    if not name or "." in name:
        return True
    if not (isinstance(func, _host()._am().ast.Attribute) and func.attr != name):
        return True  # SAYAC() ya da modul.SAYAC(): adın kendisi çağrılıyor
    mod, node = idx.definition(path, name)
    if mod is None or node is not None:
        return True
    for n in mod.tree.body:  # yalnız modül düzeyinde atamayla kurulan ad; içe aktarılıp yeniden açılan sınıf sayılır
        targets = n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target] if isinstance(n, _host()._am().ast.AnnAssign) else []
        for t in targets:
            names = t.elts if isinstance(t, (_host()._am().ast.Tuple, _host()._am().ast.List)) else [t]
            if any(isinstance(x, _host()._am().ast.Name) and x.id == name for x in names):
                return False
    return True

class Outline:
    def __init__(self, idx: _am().Index, feature: str):
        self.idx, self.feature = idx, feature
        self.deps: list[str] = []
        self.codes: list[str] = []
        self.calls: dict[str, list[str]] = {}   # bağımlılık -> çağrılan Sınıf.metot adları (sırayla)
        self.seen: set[tuple[str, str]] = set()
        self.via: list[str] = []   # başka feature'ın çağrılan metodundan geçen hata kodları (ekip dışına 404 gibi)

    def own(self, path: str) -> bool:
        return bool(self.feature) and (path == f"features/{self.feature}" or path.startswith(f"features/{self.feature}/"))

    def add(self, path: str, name: str | None = None) -> None:
        key = _host()._am().dep_key(path)
        if key and not self.own(path) and key not in self.deps:
            self.deps.append(key)
        if key and not self.own(path) and name and name not in self.calls.setdefault(key, []):
            self.calls[key].append(name)

    def code(self, code: str | None) -> None:
        if code and code not in self.codes:
            self.codes.append(code)

    def walk_function(self, mod: _am().Module, fn, cls: _am().ast.ClassDef | None, depth: int = 0) -> None:
        key = (mod.path, f"{cls.name if cls else ''}.{fn.name}")
        if key in self.seen or depth > 5:
            return
        self.seen.add(key)
        idx = self.idx
        fields, local = self.scope(mod, fn, cls)
        aliases = {s.targets[0].id: s.value.attr for s in _host()._am().ast.walk(fn)
                   if isinstance(s, _host()._am().ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], _host()._am().ast.Name)
                   and isinstance(s.value, _host()._am().ast.Attribute) and isinstance(s.value.value, _host()._am().ast.Name)}
        calls = sorted((c for c in _host()._am().ast.walk(fn) if isinstance(c, _host()._am().ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for call in calls:
            self.code(_code_of(call, aliases))
            target = self._callee(mod, call.func, fields, local)
            if target is None:
                continue
            path, name = target
            if getattr(self, "targets", None) is not None and name and "." in name and \
                    isinstance(idx.definition(path, name.split(".")[0])[1], _host()._am().ast.ClassDef):
                self.targets.add(name)  # rota çözümü: Sınıf.metot
                self.where[name] = path
            if self.own(path):
                self._expand(path, name, call.func, depth)
            elif step_target(idx, path, name, call.func):
                self.add(path, name)
                other = path.split("/")[1] if path.startswith("features/") and path.count("/") >= 1 else None
                if other and name and "." in name and depth < 3:   # öbür feature'ın attığı kod bu akıştan da çıkar
                    sub = Outline(idx, other)
                    sub._expand(path, name, None, depth)
                    self.via += [c for c in [*sub.codes, *sub.via] if c not in self.via]

    def scope(self, mod: _am().Module, fn, cls: _am().ast.ClassDef | None):
        """Fonksiyonun içindeki adların tipleri: sınıf alanları, parametre tipleri ve x = Sınıf(...) / x = kur(...) -> Sınıf."""
        idx = self.idx
        fields = _class_fields(idx, mod, cls) if cls else {}
        local: dict[str, tuple[str, str | None]] = {}
        for a in fn.args.args + fn.args.kwonlyargs:
            t = _ann_type(idx, mod, a.annotation)
            if t:
                local[a.arg] = t
        for s in _host()._am().ast.walk(fn):
            if isinstance(s, (_host()._am().ast.With, _host()._am().ast.AsyncWith)):   # with Sınıf(...) as x: x, __enter__'ın döndüğü tip (yoksa sınıfın kendisi)
                for item in s.items:
                    if isinstance(item.optional_vars, _host()._am().ast.Name):
                        t = self.with_type(mod, item.context_expr, fields, local, isinstance(s, _host()._am().ast.AsyncWith))
                        if t:
                            local[item.optional_vars.id] = t
                continue
            if not (isinstance(s, _host()._am().ast.Assign) and len(s.targets) == 1):
                continue
            tgt, val = s.targets[0], s.value
            pairs = [(tgt, val)]
            if isinstance(tgt, _host()._am().ast.Tuple) and isinstance(val, _host()._am().ast.Tuple) and len(tgt.elts) == len(val.elts):
                pairs = list(zip(tgt.elts, val.elts))   # a, b = X(...), deps.y
            for t_node, v in pairs:
                if isinstance(t_node, _host()._am().ast.Name):
                    t = self.expr_type(mod, v, fields, local)
                    if t:
                        local[t_node.id] = t
        return fields, local

    def with_type(self, mod: _am().Module, expr, fields, local, is_async: bool) -> tuple[str, str] | None:
        """with ifadesinin as hedefinin tipi: bağlam sınıfının __enter__ (async'te __aenter__) dönüş bildirimi; bildirim
        yoksa ya da 'self'/sınıfın kendi adıysa sınıfın kendisi."""
        idx = self.idx
        t = self.expr_type(mod, expr, fields, local)
        if not (t and t[1]):
            return None
        d_mod, d_node = idx.definition(*t)
        if not isinstance(d_node, _host()._am().ast.ClassDef) or d_mod is None:
            return None
        enter = next((f for f in d_node.body if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef))
                      and f.name == ("__aenter__" if is_async else "__enter__")), None)
        if enter is None or enter.returns is None:
            return t
        ret = enter.returns
        name = ret.value if isinstance(ret, _host()._am().ast.Constant) and isinstance(ret.value, str) else \
            ret.id if isinstance(ret, _host()._am().ast.Name) else None
        if name in (d_node.name, "Self", "typing.Self"):
            return t
        got = _ann_type(idx, d_mod, ret)
        return got if got and got[1] and isinstance(idx.definition(*got)[1], _host()._am().ast.ClassDef) else t

    def expr_type(self, mod: _am().Module, expr, fields, local) -> tuple[str, str] | None:
        """İfadenin sınıf tipi: Sınıf(...), kur(...) -> dönüş tipi, ya da deps.a.b alan zinciri."""
        idx = self.idx
        expr = expr.value if isinstance(expr, _host()._am().ast.Await) else expr
        if isinstance(expr, _host()._am().ast.Call):
            t = self._callee(mod, expr.func, fields, local)
            if not (t and t[1]):
                return None
            d_mod, d_node = idx.definition(*t)
            if isinstance(d_node, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and d_node.returns is not None and d_mod:
                t = _ann_type(idx, d_mod, d_node.returns)  # kurucu fonksiyon: dönüş tipi
                d_mod, d_node = idx.definition(*t) if t and t[1] else (None, None)
            return t if isinstance(d_node, _host()._am().ast.ClassDef) else None
        chain = _chain(expr) if isinstance(expr, (_host()._am().ast.Attribute, _host()._am().ast.Name)) else None
        if not chain:
            return None
        root, rest = chain[0], chain[1:]
        if root == "self" and rest:
            t, rest = fields.get(rest[0]), rest[1:]
        else:
            t = local.get(root)
        for attr in rest:
            if t is None or not t[1]:
                return None
            d_mod, d_node = idx.definition(*t)
            if not isinstance(d_node, _host()._am().ast.ClassDef):
                return None
            t = _class_fields(idx, d_mod, d_node).get(attr)
        if t and t[1] and isinstance(idx.definition(*t)[1], _host()._am().ast.ClassDef):
            return t
        return None

    def _callee(self, mod: _am().Module, func, fields, local) -> tuple[str, str | None] | None:
        idx = self.idx
        chain = _chain(func)
        if not chain:
            return None
        root, rest = chain[0], chain[1:]
        if root == "self":
            if not rest:
                return None
            t = fields.get(rest[0])
            if t is None:
                own = mod.classes and next((c for c in mod.classes.values() if any(
                    isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and f.name == rest[0] for f in c.body)), None)
                return (mod.path, f"{own.name}.{rest[0]}") if own else None
            rest = rest[1:]
        elif root in local:
            t = local[root]
        else:
            t = idx.lookup(mod, root)
            if t is None:
                return None
        for attr in rest[:-1]:
            d_mod, d_node = idx.definition(*t)
            if not isinstance(d_node, _host()._am().ast.ClassDef):
                break
            nxt = _class_fields(idx, d_mod, d_node).get(attr)
            if nxt is None:
                break
            t = nxt
        if rest and t[1] is None:
            return idx.resolve(t[0], rest[0])
        if rest and t[1]:
            return t[0], f"{t[1]}.{rest[-1]}"
        return t

    def _expand(self, path: str, name: str | None, func, depth: int) -> None:
        if not name:
            return
        idx = self.idx
        mod = idx.by_path.get(path)
        if mod is None:
            return
        if "." in name:
            cls_name, meth = name.split(".", 1)
            cls = mod.classes.get(cls_name)
            if cls is None:
                return
            fn = next((f for f in cls.body if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and f.name == meth), None)
            if fn:
                self.walk_function(mod, fn, cls, depth + 1)
            return
        node = mod.funcs.get(name)
        if node is not None:
            self.walk_function(mod, node, None, depth + 1)
