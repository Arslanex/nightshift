"""Adımlar: Steps.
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


# ── Sıralı adımlar: servis metodunun yaptıkları, kod sırasıyla ──────────────────────────────────────
def _doc(node, limit: int = 160) -> str:
    """Açıklamanın ilk paragrafı tek satırda (cümle satır sonunda kesilmez); uzunsa sözcük sınırında kısaltılır."""
    doc = _host()._am().ast.get_docstring(node) if isinstance(node, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef, _host()._am().ast.ClassDef)) else None
    para = " ".join((doc or "").strip().split("\n\n")[0].split())
    if len(para) <= limit:
        return para
    cut = para[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"

def _short(text: str, n: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"

class Steps:
    """Servis metodunu kod sırasıyla yürür: her dış çağrı bir adım (call, uses, out), her koşullu hata bir denetim
    (check, raises). Feature'ın kendi metotları açılır, içindeki adımlar 'in: <metot>' ile işaretlenir. Sınıf kurucuları,
    günlük ve yerleşik çağrılar adım değildir."""

    def __init__(self, idx: _am().Index, feature: str, max_depth: int = 5):
        self.idx, self.feature, self.max_depth = idx, feature, max_depth
        self.ol = _host().Outline(idx, feature)
        self.rows: list[dict] = []
        self.seen: set[tuple[str, str]] = set()

    def run(self, mod: _am().Module, fn, cls) -> list[dict]:
        self._fn(mod, fn, cls, None, 0)
        return self._merge(self.rows)

    def _fn(self, mod: _am().Module, fn, cls, where: str | None, depth: int) -> None:
        key = (mod.path, f"{cls.name if cls else ''}.{fn.name}")
        if key in self.seen or depth > self.max_depth:
            return
        self.seen.add(key)
        fields, local = self.ol.scope(mod, fn, cls)
        aliases = {s.targets[0].id: s.value.attr for s in _host()._am().ast.walk(fn)
                   if isinstance(s, _host()._am().ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], _host()._am().ast.Name)
                   and isinstance(s.value, _host()._am().ast.Attribute) and isinstance(s.value.value, _host()._am().ast.Name)}
        ctx = {"mod": mod, "fields": fields, "local": local, "aliases": aliases, "in": where, "depth": depth}
        self._body(fn.body, ctx, None)

    def _body(self, stmts, ctx, cond: str | None) -> None:
        for st in stmts:
            if isinstance(st, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef, _host()._am().ast.ClassDef)):
                continue
            if isinstance(st, _host()._am().ast.If):
                self._calls(st.test, ctx, None)
                test = _short(_host()._am().ast.unparse(st.test))
                self._body(st.body, ctx, test)
                self._body(st.orelse, ctx, f"not ({test})" if st.orelse else None)
            elif isinstance(st, (_host()._am().ast.Try, getattr(_host()._am().ast, "TryStar", _host()._am().ast.Try))):
                self._body(st.body, ctx, cond)
                for h in st.handlers:
                    self._body(h.body, ctx, f"except {_host()._am().ast.unparse(h.type)}" if h.type else "except")
                self._body(st.orelse, ctx, cond)
                self._body(st.finalbody, ctx, cond)
            elif isinstance(st, (_host()._am().ast.For, _host()._am().ast.AsyncFor, _host()._am().ast.While)):
                self._calls(st.iter if not isinstance(st, _host()._am().ast.While) else st.test, ctx, None)
                self._body(st.body, ctx, cond)
                self._body(st.orelse, ctx, cond)
            elif isinstance(st, (_host()._am().ast.With, _host()._am().ast.AsyncWith)):
                for item in st.items:
                    self._calls(item.context_expr, ctx, None)
                self._body(st.body, ctx, cond)
            elif isinstance(st, _host()._am().ast.Raise):
                code = _host()._code_of(st.exc, ctx["aliases"]) if isinstance(st.exc, _host()._am().ast.Call) else None
                if code:
                    self._calls(st.exc, ctx, None, skip=st.exc)
                    self._row(ctx, {"check": cond or "her zaman", "raises": code})
            elif isinstance(st, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign, _host()._am().ast.AugAssign)):
                targets = st.targets if isinstance(st, _host()._am().ast.Assign) else [st.target]
                out = ", ".join(_host()._am().ast.unparse(t).strip("()") for t in targets)
                self._calls(st.value, ctx, out) if st.value is not None else None
            elif isinstance(st, _host()._am().ast.Return) and st.value is not None:
                self._calls(st.value, ctx, None)
            elif isinstance(st, _host()._am().ast.Expr):
                self._calls(st.value, ctx, None)

    def _calls(self, expr, ctx, out: str | None, skip=None) -> None:
        if expr is None:
            return
        calls = sorted((c for c in _host()._am().ast.walk(expr) if isinstance(c, _host()._am().ast.Call) and c is not skip),
                       key=lambda c: (c.lineno, c.col_offset))
        top = expr.value if isinstance(expr, _host()._am().ast.Await) else expr
        for call in calls:
            code = _host()._code_of(call, ctx["aliases"])
            if code and call is not top:
                continue
            target = self.ol._callee(ctx["mod"], call.func, ctx["fields"], ctx["local"])
            if target is None or not target[1]:
                continue
            path, name = target
            if "." not in name and not isinstance(self.idx.definition(path, name)[1], (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)):
                continue  # sınıf ya da tip kurucusu (OrderRepo(s), CustomerId(x)): adım değil
            this_out = out if call is top else None
            if self.ol.own(path):
                self._own(ctx, path, name, this_out)
                continue
            dep = _host()._am().dep_key(path)
            if not dep:
                continue
            row = {"call": name, "uses": dep}
            if this_out:
                row["out"] = this_out
            self._row(ctx, row)

    def _own(self, ctx, path: str, name: str, out: str | None) -> None:
        mod = self.idx.by_path.get(path)
        if mod is None:
            return
        cls_name, _, meth = name.rpartition(".")
        cls = mod.classes.get(cls_name) if cls_name else None
        fn = next((f for f in cls.body if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and f.name == meth), None) \
            if cls else mod.funcs.get(name)
        if fn is None:
            return
        mark = len(self.rows)
        row = {"call": name}
        if out:
            row["out"] = out
        doc = _doc(fn)
        if doc:
            row["do"] = doc
        self._row(ctx, row)
        before = len(self.rows)
        self._fn(mod, fn, cls, meth, ctx["depth"] + 1)
        if len(self.rows) == before and not out:  # içi boş (yalnız hesap): adım yazılmaz
            del self.rows[mark]

    def _row(self, ctx, row: dict) -> None:
        if ctx["in"]:
            row = {"in": ctx["in"], **row}
        self.rows.append(row)

    @staticmethod
    def _merge(rows: list[dict]) -> list[dict]:
        """Art arda aynı paketin aynı sınıfına giden çıktısız çağrılar tek adım olur (OrderRepo.add, OrderRepo.save)."""
        out: list[dict] = []
        for r in rows:
            prev = out[-1] if out else None
            if prev and "call" in r and "call" in prev and r.get("uses") and r.get("uses") == prev.get("uses") \
                    and r.get("in") == prev.get("in") and not r.get("out") and not prev.get("out") \
                    and r["call"].split(".")[0] == prev["call"].split(", ")[-1].split(".")[0]:
                if r["call"] not in prev["call"].split(", "):
                    prev["call"] += ", " + r["call"]
                continue
            if prev and r == prev:
                continue
            out.append(r)
        return out
