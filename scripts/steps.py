"""Servis adımları, Outline ve Steps.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import json

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


# ── Çağrı taslağı: bir servis metodundan bağımlılık adımları ve hata kodları ──────────────────────
def _ann_type(idx: _am().Index, mod: _am().Module, ann, depth: int = 0) -> tuple[str, str | None] | None:
    if ann is None or depth > 3:
        return None
    if isinstance(ann, _am().ast.Name) and ann.id not in mod.classes and ann.id not in mod.imports:
        for n in mod.tree.body:  # aynı modülde takma ad
            if isinstance(n, _am().ast.Assign) and any(isinstance(x, _am().ast.Name) and x.id == ann.id for x in n.targets):
                return _ann_type(idx, mod, n.value, depth + 1)
    got = _ann_type_raw(idx, mod, ann)
    if got and got[1]:
        d_mod, node = idx.definition(*got)
        if d_mod is not None and node is None:  # tip takma adı: X = Annotated[Sınıf, Depends(...)]
            for n in d_mod.tree.body:
                if isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) and n.value is not None and any(
                        isinstance(x, _am().ast.Name) and x.id == got[1] for x in (n.targets if isinstance(n, _am().ast.Assign) else [n.target])):
                    return _ann_type(idx, d_mod, n.value, depth + 1) or got
    return got


def _ann_type_raw(idx: _am().Index, mod: _am().Module, ann) -> tuple[str, str | None] | None:
    if ann is None:
        return None
    for node in _am().ast.walk(ann):
        if isinstance(node, _am().ast.Name):
            got = idx.lookup(mod, node.id)
            if got:
                return got
        if isinstance(node, _am().ast.Attribute) and isinstance(node.value, _am().ast.Name):
            got = idx.lookup(mod, node.value.id)
            if got:
                return idx.resolve(got[0] if got[1] is None else got[0], node.attr if got[1] is None else got[1])
    return None


def _class_fields(idx: _am().Index, mod: _am().Module, cls: _am().ast.ClassDef) -> dict[str, tuple[str, str | None]]:
    fields: dict[str, tuple[str, str | None]] = {}
    for n in cls.body:
        if isinstance(n, _am().ast.AnnAssign) and isinstance(n.target, _am().ast.Name):
            t = _ann_type(idx, mod, n.annotation)
            if t:
                fields[n.target.id] = t
        # __init__ ve bağlam girişi (__enter__/__aenter__: UnitOfWork gibi depoları orada kuran sınıflar)
        if isinstance(n, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and n.name in ("__init__", "__enter__", "__aenter__"):
            params = {a.arg: _ann_type(idx, mod, a.annotation) for a in n.args.args + n.args.kwonlyargs}
            for s in _am().ast.walk(n):
                if isinstance(s, _am().ast.Assign) and len(s.targets) == 1:
                    t = s.targets[0]
                    if isinstance(t, _am().ast.Attribute) and isinstance(t.value, _am().ast.Name) and t.value.id == "self":
                        if isinstance(s.value, _am().ast.Name) and params.get(s.value.id):
                            fields[t.attr] = params[s.value.id]
                        elif isinstance(s.value, _am().ast.Call) and isinstance(s.value.func, (_am().ast.Name, _am().ast.Attribute)):
                            got = _ann_type(idx, mod, s.value.func)   # self.x = Sınıf(...): alanın tipi o sınıf
                            if got and got[1] and isinstance(idx.definition(*got)[1], _am().ast.ClassDef):
                                fields.setdefault(t.attr, got)
                elif isinstance(s, _am().ast.AnnAssign) and isinstance(s.target, _am().ast.Attribute):
                    t2 = _ann_type(idx, mod, s.annotation)
                    if t2:
                        fields[s.target.attr] = t2
    return fields


def _chain(expr) -> list[str] | None:
    names = []
    while isinstance(expr, _am().ast.Attribute):
        names.append(expr.attr)
        expr = expr.value
    if isinstance(expr, _am().ast.Call):
        return None
    if isinstance(expr, _am().ast.Name):
        return [expr.id, *reversed(names)]
    return None


def _code_of(call: _am().ast.Call, aliases: dict[str, str] | None = None) -> str | None:
    f = call.func
    name = f.attr if isinstance(f, _am().ast.Attribute) else f.id if isinstance(f, _am().ast.Name) else ""
    if not name.endswith("Error") or not call.args:
        return None
    arg = call.args[0]
    if isinstance(arg, _am().ast.Attribute):
        return arg.attr
    if isinstance(arg, _am().ast.Name) and aliases and arg.id in aliases:
        return aliases[arg.id]  # code = Code.x; raise XError(code)
    if isinstance(arg, _am().ast.Name) and arg.id.isupper():
        return arg.id
    return None


def step_target(idx: "Index", path: str, name: str | None, func: _am().ast.expr | None = None) -> bool:
    """Bu çağrı akışın bağımlılığı sayılır mı. Tek istisna: modülde atamayla kurulan bir nesnenin metodu
    (metrics.SAYAC.set(...), SAYAC.inc(): ölçüm ve log gibi; çözücü adı SAYAC'ta bırakır). Adım çıkarıcı (Steps) bu
    çağrıyı adım yazmaz; bağımlılık toplayıcı (Outline) sayarsa akış iki kontrolü birden geçemez (adım yazılırsa sıra,
    yazılmazsa adımlar kızarır). Adı doğrudan çağrılan modül nesnesi (async_session()) ve adsız modül erişimi yine sayılır."""
    if not name or "." in name:
        return True
    if not (isinstance(func, _am().ast.Attribute) and func.attr != name):
        return True  # SAYAC() ya da modul.SAYAC(): adın kendisi çağrılıyor
    mod, node = idx.definition(path, name)
    if mod is None or node is not None:
        return True
    for n in mod.tree.body:  # yalnız modül düzeyinde atamayla kurulan ad; içe aktarılıp yeniden açılan sınıf sayılır
        targets = n.targets if isinstance(n, _am().ast.Assign) else [n.target] if isinstance(n, _am().ast.AnnAssign) else []
        for t in targets:
            names = t.elts if isinstance(t, (_am().ast.Tuple, _am().ast.List)) else [t]
            if any(isinstance(x, _am().ast.Name) and x.id == name for x in names):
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
        key = _am().dep_key(path)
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
        aliases = {s.targets[0].id: s.value.attr for s in _am().ast.walk(fn)
                   if isinstance(s, _am().ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], _am().ast.Name)
                   and isinstance(s.value, _am().ast.Attribute) and isinstance(s.value.value, _am().ast.Name)}
        calls = sorted((c for c in _am().ast.walk(fn) if isinstance(c, _am().ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for call in calls:
            self.code(_code_of(call, aliases))
            target = self._callee(mod, call.func, fields, local)
            if target is None:
                continue
            path, name = target
            if getattr(self, "targets", None) is not None and name and "." in name and \
                    isinstance(idx.definition(path, name.split(".")[0])[1], _am().ast.ClassDef):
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
        for s in _am().ast.walk(fn):
            if isinstance(s, (_am().ast.With, _am().ast.AsyncWith)):   # with Sınıf(...) as x: x, __enter__'ın döndüğü tip (yoksa sınıfın kendisi)
                for item in s.items:
                    if isinstance(item.optional_vars, _am().ast.Name):
                        t = self.with_type(mod, item.context_expr, fields, local, isinstance(s, _am().ast.AsyncWith))
                        if t:
                            local[item.optional_vars.id] = t
                continue
            if not (isinstance(s, _am().ast.Assign) and len(s.targets) == 1):
                continue
            tgt, val = s.targets[0], s.value
            pairs = [(tgt, val)]
            if isinstance(tgt, _am().ast.Tuple) and isinstance(val, _am().ast.Tuple) and len(tgt.elts) == len(val.elts):
                pairs = list(zip(tgt.elts, val.elts))   # a, b = X(...), deps.y
            for t_node, v in pairs:
                if isinstance(t_node, _am().ast.Name):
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
        if not isinstance(d_node, _am().ast.ClassDef) or d_mod is None:
            return None
        enter = next((f for f in d_node.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))
                      and f.name == ("__aenter__" if is_async else "__enter__")), None)
        if enter is None or enter.returns is None:
            return t
        ret = enter.returns
        name = ret.value if isinstance(ret, _am().ast.Constant) and isinstance(ret.value, str) else \
            ret.id if isinstance(ret, _am().ast.Name) else None
        if name in (d_node.name, "Self", "typing.Self"):
            return t
        got = _ann_type(idx, d_mod, ret)
        return got if got and got[1] and isinstance(idx.definition(*got)[1], _am().ast.ClassDef) else t

    def expr_type(self, mod: _am().Module, expr, fields, local) -> tuple[str, str] | None:
        """İfadenin sınıf tipi: Sınıf(...), kur(...) -> dönüş tipi, ya da deps.a.b alan zinciri."""
        idx = self.idx
        expr = expr.value if isinstance(expr, _am().ast.Await) else expr
        if isinstance(expr, _am().ast.Call):
            t = self._callee(mod, expr.func, fields, local)
            if not (t and t[1]):
                return None
            d_mod, d_node = idx.definition(*t)
            if isinstance(d_node, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and d_node.returns is not None and d_mod:
                t = _ann_type(idx, d_mod, d_node.returns)  # kurucu fonksiyon: dönüş tipi
                d_mod, d_node = idx.definition(*t) if t and t[1] else (None, None)
            return t if isinstance(d_node, _am().ast.ClassDef) else None
        chain = _chain(expr) if isinstance(expr, (_am().ast.Attribute, _am().ast.Name)) else None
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
            if not isinstance(d_node, _am().ast.ClassDef):
                return None
            t = _class_fields(idx, d_mod, d_node).get(attr)
        if t and t[1] and isinstance(idx.definition(*t)[1], _am().ast.ClassDef):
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
                    isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == rest[0] for f in c.body)), None)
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
            if not isinstance(d_node, _am().ast.ClassDef):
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
            fn = next((f for f in cls.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == meth), None)
            if fn:
                self.walk_function(mod, fn, cls, depth + 1)
            return
        node = mod.funcs.get(name)
        if node is not None:
            self.walk_function(mod, node, None, depth + 1)


# ── Sıralı adımlar: servis metodunun yaptıkları, kod sırasıyla ──────────────────────────────────────
def _doc(node, limit: int = 160) -> str:
    """Açıklamanın ilk paragrafı tek satırda (cümle satır sonunda kesilmez); uzunsa sözcük sınırında kısaltılır."""
    doc = _am().ast.get_docstring(node) if isinstance(node, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef, _am().ast.ClassDef)) else None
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
        self.ol = Outline(idx, feature)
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
        aliases = {s.targets[0].id: s.value.attr for s in _am().ast.walk(fn)
                   if isinstance(s, _am().ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], _am().ast.Name)
                   and isinstance(s.value, _am().ast.Attribute) and isinstance(s.value.value, _am().ast.Name)}
        ctx = {"mod": mod, "fields": fields, "local": local, "aliases": aliases, "in": where, "depth": depth}
        self._body(fn.body, ctx, None)

    def _body(self, stmts, ctx, cond: str | None) -> None:
        for st in stmts:
            if isinstance(st, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef, _am().ast.ClassDef)):
                continue
            if isinstance(st, _am().ast.If):
                self._calls(st.test, ctx, None)
                test = _short(_am().ast.unparse(st.test))
                self._body(st.body, ctx, test)
                self._body(st.orelse, ctx, f"not ({test})" if st.orelse else None)
            elif isinstance(st, (_am().ast.Try, getattr(_am().ast, "TryStar", _am().ast.Try))):
                self._body(st.body, ctx, cond)
                for h in st.handlers:
                    self._body(h.body, ctx, f"except {_am().ast.unparse(h.type)}" if h.type else "except")
                self._body(st.orelse, ctx, cond)
                self._body(st.finalbody, ctx, cond)
            elif isinstance(st, (_am().ast.For, _am().ast.AsyncFor, _am().ast.While)):
                self._calls(st.iter if not isinstance(st, _am().ast.While) else st.test, ctx, None)
                self._body(st.body, ctx, cond)
                self._body(st.orelse, ctx, cond)
            elif isinstance(st, (_am().ast.With, _am().ast.AsyncWith)):
                for item in st.items:
                    self._calls(item.context_expr, ctx, None)
                self._body(st.body, ctx, cond)
            elif isinstance(st, _am().ast.Raise):
                code = _code_of(st.exc, ctx["aliases"]) if isinstance(st.exc, _am().ast.Call) else None
                if code:
                    self._calls(st.exc, ctx, None, skip=st.exc)
                    self._row(ctx, {"check": cond or "her zaman", "raises": code})
            elif isinstance(st, (_am().ast.Assign, _am().ast.AnnAssign, _am().ast.AugAssign)):
                targets = st.targets if isinstance(st, _am().ast.Assign) else [st.target]
                out = ", ".join(_am().ast.unparse(t).strip("()") for t in targets)
                self._calls(st.value, ctx, out) if st.value is not None else None
            elif isinstance(st, _am().ast.Return) and st.value is not None:
                self._calls(st.value, ctx, None)
            elif isinstance(st, _am().ast.Expr):
                self._calls(st.value, ctx, None)

    def _calls(self, expr, ctx, out: str | None, skip=None) -> None:
        if expr is None:
            return
        calls = sorted((c for c in _am().ast.walk(expr) if isinstance(c, _am().ast.Call) and c is not skip),
                       key=lambda c: (c.lineno, c.col_offset))
        top = expr.value if isinstance(expr, _am().ast.Await) else expr
        for call in calls:
            code = _code_of(call, ctx["aliases"])
            if code and call is not top:
                continue
            target = self.ol._callee(ctx["mod"], call.func, ctx["fields"], ctx["local"])
            if target is None or not target[1]:
                continue
            path, name = target
            if "." not in name and not isinstance(self.idx.definition(path, name)[1], (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)):
                continue  # sınıf ya da tip kurucusu (OrderRepo(s), CustomerId(x)): adım değil
            this_out = out if call is top else None
            if self.ol.own(path):
                self._own(ctx, path, name, this_out)
                continue
            dep = _am().dep_key(path)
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
        fn = next((f for f in cls.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == meth), None) \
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


STEP_KEYS = ("in", "call", "check", "raises", "uses", "out", "writes", "do", "note")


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
        row = {x: w[x] for x in STEP_KEYS if x in w and x not in ("do", "note", "writes")}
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
    start = next((i for i, ln in enumerate(lines) if _am().re.match(rf"^{_am().re.escape(key)}\s*:", ln)), None)
    if start is None:
        raise ValueError(f"akış dosyada yok: {key}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i].startswith((" ", "#"))), len(lines))
    st = next((i for i in range(start + 1, end) if _am().re.match(r"^  steps\s*:", lines[i])), None)
    if st is None:
        raise ValueError(f"{key}: steps bloğu yok")
    stop = st + 1
    while stop < end and (lines[stop].startswith("    ") or not lines[stop].strip() and stop + 1 < end and lines[stop + 1].startswith("    -")):
        stop += 1
    block = ["  steps:", *[f"    - {step_text(r)}" for r in rows]] if rows else ["  steps: []"]
    return "\n".join(lines[:st] + block + lines[stop:])


def step_text(row: dict) -> str:
    parts = []
    for k in STEP_KEYS:
        if k in row:
            v = row[k]
            parts.append(f"{k}: {_am().json.dumps(v, ensure_ascii=False) if isinstance(v, str) else '[' + ', '.join(v) + ']'}")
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
            if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == meth:
                if concept is None:
                    return mod, cls, f
                hits.append((mod, cls, f))
    if concept is not None:
        return next((h for h in hits if _am()._concept(h[0], feature) == concept), hits[0] if hits else (None, None, None))
    return None, None, None


def flow_code_concept(flow: dict) -> list[str]:
    """Akış dosyasının yolundan servisin olması gereken alt paket ([] = feature kökü)."""
    parts = _am().flow_file_parts(flow["file"])
    if not parts:
        return []
    return [] if parts[1] == [flow["feature"]] else parts[1]

