"""nightshift layout'un kod zekâsı (yalnız Python backend): çapa, akış denetimi, plan, etki, taban listesi.

Elle tutulan: arch/architecture.yaml (owns, tests) ve arch/flows/<feature>/<kavram>.yaml. Geri kalan her şey koddan üretilir.
Yalnız stdlib. layout.py bu modülü yükler; doğrudan çalıştırılmaz.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path

METHODS = ("get", "post", "put", "patch", "delete")
DATA_DIRS = ("repos", "models", "collections")
ENTRY = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/\S*)$|^cli \S+( \S+)*$|^(job|schedule|ws|tool|event) \S+$|^webhook \S+ \S+$|^call$")
USES = re.compile(r"^(infra|lib|features)/([a-z][a-z0-9_]*)(?::([a-z][a-z0-9_]*))?$")
CONTRACT_REF = re.compile(r"(?:#|//)\s*contract:\s*([A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*)+)")
BASELINE = "arch/baseline.json"
FLOWS_DIR = "arch/flows"      # akışlar: <proje>/arch/flows/<feature>/<kavram yolu>.yaml; kimlik = yol + anahtar
FLOW_FILE_CAP = 12            # bir akış dosyasında bundan çok akış: kavramı böl (uyarı)
INTENT = {"problem", "who", "success", "out_of_scope"}   # akışın isteğe bağlı niyet başlığı


def _mapped(cfg) -> bool:
    return bool(getattr(cfg, "mapped", False))


def _module(cfg, path: str) -> str:
    return cfg.view.module(path) if _mapped(cfg) else path


def _real(cfg, rel: str) -> str:
    return cfg.real(rel) if hasattr(cfg, "real") else rel


def first_line(text: str | None) -> str:
    for line in (text or "").strip().splitlines():
        if line.strip():
            line = line.strip()
            return line if len(line) <= 110 else line[:107] + "..."
    return ""


# ── İndeks: modüller, importlar, tanımlar ─────────────────────────────────────────────────────
class Module:
    def __init__(self, rel: str, tree: ast.Module, text: str):
        self.rel, self.tree, self.text = rel, tree, text
        self.path = rel[:-12] if rel.endswith("/__init__.py") else rel[:-3]  # x/y (paket ya da modül)
        self.is_pkg = rel.endswith("/__init__.py")
        self.doc = first_line(ast.get_docstring(tree))
        self.imports: dict[str, tuple[str, str | None]] = {}  # yerel ad -> (modül yolu, sembol)
        self.classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        self.funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.all: list[str] | None = None
        for n in tree.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets) and isinstance(n.value, (ast.List, ast.Tuple)):
                    self.all = [e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]


class Index:
    def __init__(self, cfg, reader=None):
        self.cfg = cfg
        self.read = reader or (lambda rel: (cfg.src / _real(cfg, rel)).read_text(encoding="utf-8", errors="replace"))
        self.mods: dict[str, Module] = {}
        self.by_path: dict[str, Module] = {}
        self.errors: list[tuple[str, str]] = []

    def load(self, rels: list[str]) -> "Index":
        for rel in rels:
            if not rel.endswith(".py"):
                continue
            try:
                text = self.read(rel)
                mod = Module(rel, ast.parse(text), text)
            except (SyntaxError, OSError, ValueError) as exc:
                self.errors.append((rel, str(exc)))
                continue
            self.mods[rel] = mod
            self.by_path[mod.path] = mod
        for mod in self.mods.values():
            self._imports(mod)
        return self

    def _imports(self, mod: Module) -> None:
        pkg = self.cfg.pkgname
        real = _real(self.cfg, mod.rel)  # göreli import gerçek konuma göredir
        real_path = real[:-12] if real.endswith("/__init__.py") else real[:-3]
        base_parts = real_path.split("/") if mod.is_pkg else real_path.split("/")[:-1]
        for n in ast.walk(mod.tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    parts = a.name.split(".")
                    if parts[0] == pkg:
                        mod.imports[a.asname or parts[0]] = (_module(self.cfg, "/".join(parts[1:])), None)
            elif isinstance(n, ast.ImportFrom):
                if n.level:
                    base = base_parts[: len(base_parts) - (n.level - 1)] if n.level > 1 else base_parts
                    target = "/".join(base + (n.module.split(".") if n.module else []))
                elif n.module and n.module.split(".")[0] == pkg:
                    target = "/".join(n.module.split(".")[1:])
                else:
                    continue
                target = _module(self.cfg, target)
                for a in n.names:
                    if a.name != "*":
                        mod.imports[a.asname or a.name] = (target, a.name)

    def resolve(self, path: str, name: str | None, depth: int = 0) -> tuple[str, str | None]:
        """(modül, sembol) -> sembolün tanımlandığı (modül, sembol); paket __init__ yeniden dışa aktarımlarını izler."""
        if name is None or depth > 6:
            return path, name
        sub = f"{path}/{name}" if path else name
        sub = _module(self.cfg, sub)
        if sub in self.by_path:
            return sub, None
        mod = self.by_path.get(path)
        if mod is None:
            return path, name
        if name in mod.classes or name in mod.funcs:
            return path, name
        if name in mod.imports:
            tpath, tname = mod.imports[name]
            return self.resolve(tpath, tname, depth + 1)
        return path, name

    def lookup(self, mod: Module, name: str) -> tuple[str, str | None] | None:
        if name in mod.classes or name in mod.funcs:
            return mod.path, name
        if name in mod.imports:
            return self.resolve(*mod.imports[name])
        return None

    def definition(self, path: str, name: str | None):
        mod = self.by_path.get(path)
        if mod is None or name is None:
            return None, None
        return mod, mod.classes.get(name) or mod.funcs.get(name)


_LM = None


def libmap():
    """lib analizi (scripts/libmap.py): kart ve çapa check ile aynı sonucu kullanır."""
    global _LM
    if _LM is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("nightshift_libmap_" + __name__, Path(__file__).with_name("libmap.py"))
        _LM = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_LM)
    return _LM


def dep_key(path: str) -> str | None:
    parts = path.split("/")
    if len(parts) < 2 or parts[0] not in ("infra", "lib", "features"):
        return None
    key = f"{parts[0]}/{parts[1]}"
    if parts[0] == "infra" and len(parts) >= 4 and parts[2] in DATA_DIRS:
        key += f":{parts[3]}"
    return key


def pkg_key(path: str) -> str | None:
    parts = path.split("/")
    if len(parts) >= 2 and parts[0] in ("infra", "lib", "features", "interface"):
        return f"{parts[0]}/{parts[1]}"
    return None


# ── Çağrı taslağı: bir servis metodundan bağımlılık adımları ve hata kodları ──────────────────────
def _ann_type(idx: Index, mod: Module, ann, depth: int = 0) -> tuple[str, str | None] | None:
    if ann is None or depth > 3:
        return None
    if isinstance(ann, ast.Name) and ann.id not in mod.classes and ann.id not in mod.imports:
        for n in mod.tree.body:  # aynı modülde takma ad
            if isinstance(n, ast.Assign) and any(isinstance(x, ast.Name) and x.id == ann.id for x in n.targets):
                return _ann_type(idx, mod, n.value, depth + 1)
    got = _ann_type_raw(idx, mod, ann)
    if got and got[1]:
        d_mod, node = idx.definition(*got)
        if d_mod is not None and node is None:  # tip takma adı: X = Annotated[Sınıf, Depends(...)]
            for n in d_mod.tree.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and any(
                        isinstance(x, ast.Name) and x.id == got[1] for x in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                    return _ann_type(idx, d_mod, n.value, depth + 1) or got
    return got


def _ann_type_raw(idx: Index, mod: Module, ann) -> tuple[str, str | None] | None:
    if ann is None:
        return None
    for node in ast.walk(ann):
        if isinstance(node, ast.Name):
            got = idx.lookup(mod, node.id)
            if got:
                return got
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            got = idx.lookup(mod, node.value.id)
            if got:
                return idx.resolve(got[0] if got[1] is None else got[0], node.attr if got[1] is None else got[1])
    return None


def _class_fields(idx: Index, mod: Module, cls: ast.ClassDef) -> dict[str, tuple[str, str | None]]:
    fields: dict[str, tuple[str, str | None]] = {}
    for n in cls.body:
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            t = _ann_type(idx, mod, n.annotation)
            if t:
                fields[n.target.id] = t
        # __init__ ve bağlam girişi (__enter__/__aenter__: UnitOfWork gibi depoları orada kuran sınıflar)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in ("__init__", "__enter__", "__aenter__"):
            params = {a.arg: _ann_type(idx, mod, a.annotation) for a in n.args.args + n.args.kwonlyargs}
            for s in ast.walk(n):
                if isinstance(s, ast.Assign) and len(s.targets) == 1:
                    t = s.targets[0]
                    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                        if isinstance(s.value, ast.Name) and params.get(s.value.id):
                            fields[t.attr] = params[s.value.id]
                        elif isinstance(s.value, ast.Call) and isinstance(s.value.func, (ast.Name, ast.Attribute)):
                            got = _ann_type(idx, mod, s.value.func)   # self.x = Sınıf(...): alanın tipi o sınıf
                            if got and got[1] and isinstance(idx.definition(*got)[1], ast.ClassDef):
                                fields.setdefault(t.attr, got)
                elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Attribute):
                    t2 = _ann_type(idx, mod, s.annotation)
                    if t2:
                        fields[s.target.attr] = t2
    return fields


def _chain(expr) -> list[str] | None:
    names = []
    while isinstance(expr, ast.Attribute):
        names.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Call):
        return None
    if isinstance(expr, ast.Name):
        return [expr.id, *reversed(names)]
    return None


def _code_of(call: ast.Call, aliases: dict[str, str] | None = None) -> str | None:
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
    if not name.endswith("Error") or not call.args:
        return None
    arg = call.args[0]
    if isinstance(arg, ast.Attribute):
        return arg.attr
    if isinstance(arg, ast.Name) and aliases and arg.id in aliases:
        return aliases[arg.id]  # code = Code.x; raise XError(code)
    if isinstance(arg, ast.Name) and arg.id.isupper():
        return arg.id
    return None


def step_target(idx: "Index", path: str, name: str | None, func: ast.expr | None = None) -> bool:
    """Bu çağrı akışın bağımlılığı sayılır mı. Tek istisna: modülde atamayla kurulan bir nesnenin metodu
    (metrics.SAYAC.set(...), SAYAC.inc(): ölçüm ve log gibi; çözücü adı SAYAC'ta bırakır). Adım çıkarıcı (Steps) bu
    çağrıyı adım yazmaz; bağımlılık toplayıcı (Outline) sayarsa akış iki kontrolü birden geçemez (adım yazılırsa sıra,
    yazılmazsa adımlar kızarır). Adı doğrudan çağrılan modül nesnesi (async_session()) ve adsız modül erişimi yine sayılır."""
    if not name or "." in name:
        return True
    if not (isinstance(func, ast.Attribute) and func.attr != name):
        return True  # SAYAC() ya da modul.SAYAC(): adın kendisi çağrılıyor
    mod, node = idx.definition(path, name)
    if mod is None or node is not None:
        return True
    for n in mod.tree.body:  # yalnız modül düzeyinde atamayla kurulan ad; içe aktarılıp yeniden açılan sınıf sayılır
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        for t in targets:
            names = t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]
            if any(isinstance(x, ast.Name) and x.id == name for x in names):
                return False
    return True


class Outline:
    def __init__(self, idx: Index, feature: str):
        self.idx, self.feature = idx, feature
        self.deps: list[str] = []
        self.codes: list[str] = []
        self.calls: dict[str, list[str]] = {}   # bağımlılık -> çağrılan Sınıf.metot adları (sırayla)
        self.seen: set[tuple[str, str]] = set()
        self.via: list[str] = []   # başka feature'ın çağrılan metodundan geçen hata kodları (ekip dışına 404 gibi)

    def own(self, path: str) -> bool:
        return bool(self.feature) and (path == f"features/{self.feature}" or path.startswith(f"features/{self.feature}/"))

    def add(self, path: str, name: str | None = None) -> None:
        key = dep_key(path)
        if key and not self.own(path) and key not in self.deps:
            self.deps.append(key)
        if key and not self.own(path) and name and name not in self.calls.setdefault(key, []):
            self.calls[key].append(name)

    def code(self, code: str | None) -> None:
        if code and code not in self.codes:
            self.codes.append(code)

    def walk_function(self, mod: Module, fn, cls: ast.ClassDef | None, depth: int = 0) -> None:
        key = (mod.path, f"{cls.name if cls else ''}.{fn.name}")
        if key in self.seen or depth > 5:
            return
        self.seen.add(key)
        idx = self.idx
        fields, local = self.scope(mod, fn, cls)
        aliases = {s.targets[0].id: s.value.attr for s in ast.walk(fn)
                   if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)
                   and isinstance(s.value, ast.Attribute) and isinstance(s.value.value, ast.Name)}
        calls = sorted((c for c in ast.walk(fn) if isinstance(c, ast.Call)), key=lambda c: (c.lineno, c.col_offset))
        for call in calls:
            self.code(_code_of(call, aliases))
            target = self._callee(mod, call.func, fields, local)
            if target is None:
                continue
            path, name = target
            if getattr(self, "targets", None) is not None and name and "." in name and \
                    isinstance(idx.definition(path, name.split(".")[0])[1], ast.ClassDef):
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

    def scope(self, mod: Module, fn, cls: ast.ClassDef | None):
        """Fonksiyonun içindeki adların tipleri: sınıf alanları, parametre tipleri ve x = Sınıf(...) / x = kur(...) -> Sınıf."""
        idx = self.idx
        fields = _class_fields(idx, mod, cls) if cls else {}
        local: dict[str, tuple[str, str | None]] = {}
        for a in fn.args.args + fn.args.kwonlyargs:
            t = _ann_type(idx, mod, a.annotation)
            if t:
                local[a.arg] = t
        for s in ast.walk(fn):
            if isinstance(s, (ast.With, ast.AsyncWith)):   # with Sınıf(...) as x: x, __enter__'ın döndüğü tip (yoksa sınıfın kendisi)
                for item in s.items:
                    if isinstance(item.optional_vars, ast.Name):
                        t = self.with_type(mod, item.context_expr, fields, local, isinstance(s, ast.AsyncWith))
                        if t:
                            local[item.optional_vars.id] = t
                continue
            if not (isinstance(s, ast.Assign) and len(s.targets) == 1):
                continue
            tgt, val = s.targets[0], s.value
            pairs = [(tgt, val)]
            if isinstance(tgt, ast.Tuple) and isinstance(val, ast.Tuple) and len(tgt.elts) == len(val.elts):
                pairs = list(zip(tgt.elts, val.elts))   # a, b = X(...), deps.y
            for t_node, v in pairs:
                if isinstance(t_node, ast.Name):
                    t = self.expr_type(mod, v, fields, local)
                    if t:
                        local[t_node.id] = t
        return fields, local

    def with_type(self, mod: Module, expr, fields, local, is_async: bool) -> tuple[str, str] | None:
        """with ifadesinin as hedefinin tipi: bağlam sınıfının __enter__ (async'te __aenter__) dönüş bildirimi; bildirim
        yoksa ya da 'self'/sınıfın kendi adıysa sınıfın kendisi."""
        idx = self.idx
        t = self.expr_type(mod, expr, fields, local)
        if not (t and t[1]):
            return None
        d_mod, d_node = idx.definition(*t)
        if not isinstance(d_node, ast.ClassDef) or d_mod is None:
            return None
        enter = next((f for f in d_node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                      and f.name == ("__aenter__" if is_async else "__enter__")), None)
        if enter is None or enter.returns is None:
            return t
        ret = enter.returns
        name = ret.value if isinstance(ret, ast.Constant) and isinstance(ret.value, str) else \
            ret.id if isinstance(ret, ast.Name) else None
        if name in (d_node.name, "Self", "typing.Self"):
            return t
        got = _ann_type(idx, d_mod, ret)
        return got if got and got[1] and isinstance(idx.definition(*got)[1], ast.ClassDef) else t

    def expr_type(self, mod: Module, expr, fields, local) -> tuple[str, str] | None:
        """İfadenin sınıf tipi: Sınıf(...), kur(...) -> dönüş tipi, ya da deps.a.b alan zinciri."""
        idx = self.idx
        expr = expr.value if isinstance(expr, ast.Await) else expr
        if isinstance(expr, ast.Call):
            t = self._callee(mod, expr.func, fields, local)
            if not (t and t[1]):
                return None
            d_mod, d_node = idx.definition(*t)
            if isinstance(d_node, (ast.FunctionDef, ast.AsyncFunctionDef)) and d_node.returns is not None and d_mod:
                t = _ann_type(idx, d_mod, d_node.returns)  # kurucu fonksiyon: dönüş tipi
                d_mod, d_node = idx.definition(*t) if t and t[1] else (None, None)
            return t if isinstance(d_node, ast.ClassDef) else None
        chain = _chain(expr) if isinstance(expr, (ast.Attribute, ast.Name)) else None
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
            if not isinstance(d_node, ast.ClassDef):
                return None
            t = _class_fields(idx, d_mod, d_node).get(attr)
        if t and t[1] and isinstance(idx.definition(*t)[1], ast.ClassDef):
            return t
        return None

    def _callee(self, mod: Module, func, fields, local) -> tuple[str, str | None] | None:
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
                    isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == rest[0] for f in c.body)), None)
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
            if not isinstance(d_node, ast.ClassDef):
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
            fn = next((f for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == meth), None)
            if fn:
                self.walk_function(mod, fn, cls, depth + 1)
            return
        node = mod.funcs.get(name)
        if node is not None:
            self.walk_function(mod, node, None, depth + 1)


# ── Sıralı adımlar: servis metodunun yaptıkları, kod sırasıyla ──────────────────────────────────────
def _doc(node, limit: int = 160) -> str:
    """Açıklamanın ilk paragrafı tek satırda (cümle satır sonunda kesilmez); uzunsa sözcük sınırında kısaltılır."""
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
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

    def __init__(self, idx: Index, feature: str, max_depth: int = 5):
        self.idx, self.feature, self.max_depth = idx, feature, max_depth
        self.ol = Outline(idx, feature)
        self.rows: list[dict] = []
        self.seen: set[tuple[str, str]] = set()

    def run(self, mod: Module, fn, cls) -> list[dict]:
        self._fn(mod, fn, cls, None, 0)
        return self._merge(self.rows)

    def _fn(self, mod: Module, fn, cls, where: str | None, depth: int) -> None:
        key = (mod.path, f"{cls.name if cls else ''}.{fn.name}")
        if key in self.seen or depth > self.max_depth:
            return
        self.seen.add(key)
        fields, local = self.ol.scope(mod, fn, cls)
        aliases = {s.targets[0].id: s.value.attr for s in ast.walk(fn)
                   if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)
                   and isinstance(s.value, ast.Attribute) and isinstance(s.value.value, ast.Name)}
        ctx = {"mod": mod, "fields": fields, "local": local, "aliases": aliases, "in": where, "depth": depth}
        self._body(fn.body, ctx, None)

    def _body(self, stmts, ctx, cond: str | None) -> None:
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(st, ast.If):
                self._calls(st.test, ctx, None)
                test = _short(ast.unparse(st.test))
                self._body(st.body, ctx, test)
                self._body(st.orelse, ctx, f"not ({test})" if st.orelse else None)
            elif isinstance(st, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                self._body(st.body, ctx, cond)
                for h in st.handlers:
                    self._body(h.body, ctx, f"except {ast.unparse(h.type)}" if h.type else "except")
                self._body(st.orelse, ctx, cond)
                self._body(st.finalbody, ctx, cond)
            elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                self._calls(st.iter if not isinstance(st, ast.While) else st.test, ctx, None)
                self._body(st.body, ctx, cond)
                self._body(st.orelse, ctx, cond)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                for item in st.items:
                    self._calls(item.context_expr, ctx, None)
                self._body(st.body, ctx, cond)
            elif isinstance(st, ast.Raise):
                code = _code_of(st.exc, ctx["aliases"]) if isinstance(st.exc, ast.Call) else None
                if code:
                    self._calls(st.exc, ctx, None, skip=st.exc)
                    self._row(ctx, {"check": cond or "her zaman", "raises": code})
            elif isinstance(st, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = st.targets if isinstance(st, ast.Assign) else [st.target]
                out = ", ".join(ast.unparse(t).strip("()") for t in targets)
                self._calls(st.value, ctx, out) if st.value is not None else None
            elif isinstance(st, ast.Return) and st.value is not None:
                self._calls(st.value, ctx, None)
            elif isinstance(st, ast.Expr):
                self._calls(st.value, ctx, None)

    def _calls(self, expr, ctx, out: str | None, skip=None) -> None:
        if expr is None:
            return
        calls = sorted((c for c in ast.walk(expr) if isinstance(c, ast.Call) and c is not skip),
                       key=lambda c: (c.lineno, c.col_offset))
        top = expr.value if isinstance(expr, ast.Await) else expr
        for call in calls:
            code = _code_of(call, ctx["aliases"])
            if code and call is not top:
                continue
            target = self.ol._callee(ctx["mod"], call.func, ctx["fields"], ctx["local"])
            if target is None or not target[1]:
                continue
            path, name = target
            if "." not in name and not isinstance(self.idx.definition(path, name)[1], (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue  # sınıf ya da tip kurucusu (OrderRepo(s), CustomerId(x)): adım değil
            this_out = out if call is top else None
            if self.ol.own(path):
                self._own(ctx, path, name, this_out)
                continue
            dep = dep_key(path)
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
        fn = next((f for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == meth), None) \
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
    start = next((i for i, ln in enumerate(lines) if re.match(rf"^{re.escape(key)}\s*:", ln)), None)
    if start is None:
        raise ValueError(f"akış dosyada yok: {key}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i].startswith((" ", "#"))), len(lines))
    st = next((i for i in range(start + 1, end) if re.match(r"^  steps\s*:", lines[i])), None)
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
            parts.append(f"{k}: {json.dumps(v, ensure_ascii=False) if isinstance(v, str) else '[' + ', '.join(v) + ']'}")
    return "{" + ", ".join(parts) + "}"


def find_method(idx: Index, feature: str, service: str, concept: list[str] | None = None):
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
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == meth:
                if concept is None:
                    return mod, cls, f
                hits.append((mod, cls, f))
    if concept is not None:
        return next((h for h in hits if _concept(h[0], feature) == concept), hits[0] if hits else (None, None, None))
    return None, None, None


def flow_code_concept(flow: dict) -> list[str]:
    """Akış dosyasının yolundan servisin olması gereken alt paket ([] = feature kökü)."""
    parts = flow_file_parts(flow["file"])
    if not parts:
        return []
    return [] if parts[1] == [flow["feature"]] else parts[1]


# ── Rotalar ve testler ───────────────────────────────────────────────────────────────────────
def module_const(idx: Index, path: str, name: str):
    """Modüldeki NAME = <sabit> değeri (ör. interface/api/app PREFIX)."""
    mod = idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            return n.value.value
    return None


def routes(idx: Index, units: dict | None = None) -> list[dict]:
    """HTTP uçları: kind: http yüzeyler (api, admin), birim tanımı olmayan eski düzen ve öbür yüzeylerin (webhooks,
    realtime, mcp) giriş dosyasında elle tanımlanmış HTTP uçları. O yüzeylerin genel dağıtıcısı (HANDLERS'tan seçen
    POST /{provider}, GET /) bir uç değildir, girişleri kendi tablosundadır (EVENTS, CHANNELS, TOOLS)."""
    out = []
    for mod in idx.mods.values():
        if not mod.path.startswith("interface/"):
            continue
        parts = mod.path.split("/")
        unit = (units or {}).get("/".join(parts[:2]))
        entry_file = unit is not None and len(parts) == 3 and parts[2] == str(unit.get("entry") or "app.py").removesuffix(".py")
        other = unit is not None and unit.get("kind") not in (None, "http")
        if other and not entry_file:   # işleyici klasörü (providers/, channels/ …) tablodan okunur
            continue
        base = ""
        if len(parts) >= 3 and parts[2] == "routes":  # yüzey (interface/<yüzey>/app.py PREFIX) altına bağlanır
            base = str(module_const(idx, f"interface/{parts[1]}/app", "PREFIX") or "")
        elif entry_file:   # yüzeyin kendi dosyasındaki yönlendirici yüzeyin önekiyle bağlanır
            base = str(module_const(idx, mod.path, "PREFIX") or "")
        prefixes: dict[str, str] = {}
        for n in mod.tree.body:
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
                for kw in n.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                        for t in n.targets:
                            if isinstance(t, ast.Name):
                                prefixes[t.id] = base + kw.value.value
        for fn in mod.tree.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in fn.decorator_list:
                if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in METHODS):
                    continue
                if not dec.args or not isinstance(dec.args[0], ast.Constant):
                    continue
                router = dec.func.value.id if isinstance(dec.func.value, ast.Name) else ""
                if other and any(isinstance(n, ast.Name) and n.id == "HANDLERS" for n in ast.walk(fn)):
                    continue   # genel dağıtıcı (HANDLERS'tan seçer): girişleri yüzeyin tablosunda
                calls = {c.func.attr for stmt in fn.body for c in ast.walk(stmt)  # süsleyici (router.get) sayılmaz
                         if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)}
                ol = Outline(idx, "")
                ol.targets, ol.where = set(), {}
                ol.walk_function(mod, fn, None)
                if not ol.targets:   # gövde servis çağırmıyor: işi parametredeki Depends(f) yapıyor (ör. /me -> caller)
                    _follow_depends(idx, mod, fn, ol)
                out.append({"targets": ol.targets, "where": ol.where, "func": fn.name, "guards": _guards(idx, mod, fn, dec), "targets_known": bool(ol.targets), "method": dec.func.attr.upper(), "path": str(dec.args[0].value), "prefix": prefixes.get(router, (base or None) if entry_file else None),
                            "file": mod.rel, "line": fn.lineno, "calls": calls})
    return out


def match_route(rts: list[dict], entry: str) -> dict | None:
    method, _, path = entry.partition(" ")
    for r in rts:
        if r["method"] != method:
            continue
        if r["prefix"] is not None and (r["prefix"] + r["path"]).rstrip("/") == path.rstrip("/"):
            return r
    for r in rts:  # önek çözülemediyse sonek eşleşmesi
        if r["method"] == method and r["prefix"] is None and r["path"] not in ("", "/") and path.endswith(r["path"]):
            return r
    return None


def test_index(cfg) -> dict[str, list[tuple[str, str | None, int]]]:
    root = tests_root(cfg)
    out: dict[str, list[tuple[str, str | None, int]]] = {}
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        rel = path.relative_to(cfg.project).as_posix()
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"):
                out.setdefault(n.name, []).append((rel, None, n.lineno))
            elif isinstance(n, ast.ClassDef):
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test_"):
                        out.setdefault(m.name, []).append((rel, n.name, m.lineno))
    return out


def tests_root(cfg) -> Path:
    return cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")


def node_id(hit: tuple[str, str | None, int], name: str) -> str:
    rel, cls, _ = hit
    return f"{rel}::{cls}::{name}" if cls else f"{rel}::{name}"


def mirror_dirs(cfg, pkg: str) -> list[str]:
    root = tests_root(cfg)
    groups = (cfg.manifest.get("tests") or {}).get("groups") or ["unit", "integration"]
    out = []
    for g in groups:
        d = root / g / pkg
        if d.is_dir():
            out.append(d.relative_to(cfg.project).as_posix())
    return out


# ── Hata kodları ve veri sahipliği ───────────────────────────────────────────────────────────
def error_codes(idx: Index, feature: str) -> set[str] | None:
    names: set[str] = set()
    found = False
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        if mod is None:
            continue
        found = True
        for n in mod.tree.body:
            if isinstance(n, ast.ClassDef) and n.name.endswith("ErrorCode"):
                for s in n.body:
                    t = s.targets[0] if isinstance(s, ast.Assign) else s.target if isinstance(s, ast.AnnAssign) else None
                    if isinstance(t, ast.Name):
                        names.add(t.id)
            t = n.targets[0] if isinstance(n, ast.Assign) else n.target if isinstance(n, ast.AnnAssign) else None
            if isinstance(t, ast.Name) and t.id.isupper():
                names.add(t.id)
    return names if found else None


def owners(cfg) -> dict[str, str] | None:
    owns = cfg.owns
    if not owns:
        return None
    out = {}
    for feat, tables in owns.items():
        for t in tables or []:
            out[str(t)] = str(feat)
    return out


def owns_violations(cfg, idx: Index) -> list[tuple[str, str, str]]:
    own = owners(cfg)
    if own is None:
        return []
    out = []
    for mod in idx.mods.values():
        parts = mod.path.split("/")
        if parts[0] != "features" or len(parts) < 2:
            continue
        feat = parts[1]
        for local, (tpath, tname) in mod.imports.items():
            path, _ = idx.resolve(tpath, tname)
            key = dep_key(path)
            if not key or ":" not in key:
                continue
            table = key.split(":")[1]
            owner = own.get(table)
            if owner is None:
                out.append(("O1", mod.rel, f"'{table}' hiçbir feature'a ait değil ({'arch/data.yaml' if cfg.data is not None else 'architecture.yaml owns'})"))
            elif owner not in (feat, "shared"):
                out.append(("O1", mod.rel, f"'{table}' {owner} feature'ının verisi; {feat} doğrudan kullanamaz ({local})"))
    return out


# ── Akışlar ──────────────────────────────────────────────────────────────────────────────────
SEGMENT = re.compile(r"[a-z][a-z0-9_]*")


def flow_file_parts(rel: str) -> tuple[str, list[str]] | None:
    """arch/flows/<feature>/<kavram yolu noktalı>.yaml -> (feature, [kavram, ...]); yerleşim dışıysa None.
    Her feature tek klasör; alt kavram dosya adında noktayla (catalog.admin.yaml = koddaki features/<f>/catalog/admin/).
    Düz feature'ın kavramı kendi adıdır (arch/flows/mail/mail.yaml).
    Kimlikten dosya: ilk parça klasör, son parça dosyadaki ad, aradakiler noktalı dosya adı."""
    if not rel.startswith(FLOWS_DIR + "/") or not rel.endswith(".yaml"):
        return None
    parts = rel[len(FLOWS_DIR) + 1:-len(".yaml")].split("/")
    if len(parts) != 2 or not all(parts):
        return None
    concept = parts[1].split(".")
    return (parts[0], concept) if all(concept) else None


def flow_file_of(ident: str) -> str:
    """Akış kimliği -> dosyası: billing.catalog.admin.create -> arch/flows/billing/catalog.admin.yaml."""
    parts = ident.split(".")
    return f"{FLOWS_DIR}/{parts[0]}/{'.'.join(parts[1:-1])}.yaml"


def load_flows(project: Path, parse) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """arch/flows/<feature>/<kavram yolu>.yaml -> [{id, feature, file, name, key, spec}], şema hataları.
    Kimlik: <feature>.<kavram yolu>.<anahtar>; name = <kavram yolu>.<anahtar>; key = dosyadaki kısa ad."""
    flows, errors, seen = [], [], {}
    base = project / FLOWS_DIR
    for path in sorted(base.rglob("*.yaml")) if base.is_dir() else []:
        rel = path.relative_to(project).as_posix()
        parts = flow_file_parts(rel)
        if parts is None:
            errors.append(("F0", rel, f"akış dosyası {FLOWS_DIR}/<feature>/<kavram>.yaml yerinde olmalı; alt kavram "
                                      f"klasör değil dosya adında noktayla (<kavram>.<alt>.yaml). Eski yerleşimi "
                                      f"çevirmek için: nightshift layout flows-migrate"))
            continue
        feature, concept = parts
        bad = [s for s in [feature, *concept] if not SEGMENT.fullmatch(s)]
        if bad:
            errors.append(("F0", rel, f"klasör ve dosya adı parçaları küçük harf, rakam ve '_' olur (kod paketi gibi): {', '.join(bad)}"))
            continue
        try:
            data = parse(path.read_text(encoding="utf-8")) or {}
        except ValueError as exc:
            errors.append(("F0", rel, f"okunamadı: {exc}"))
            continue
        if not isinstance(data, dict):
            errors.append(("F0", rel, "akış adı -> tanım eşlemesi olmalı"))
            continue
        for key, spec in data.items():
            key = str(key)
            if "." in key:
                errors.append(("F0", f"{rel}#{key}", "akış adı noktasız kısa addır; kavram dosya yolundan gelir"))
                continue
            name = ".".join([*concept, key])
            if f"{feature}.{name}" in seen:
                errors.append(("F0", f"{rel}#{key}", f"akış kimliği tekil değil: {feature}.{name} ({seen[f'{feature}.{name}']} ile aynı)"))
                continue
            seen[f"{feature}.{name}"] = f"{rel}#{key}"
            flows.append({"id": f"{feature}.{name}", "feature": feature, "file": rel, "name": name, "key": key, "spec": spec})
    return flows, errors


def flow_file_warnings(flows: list[dict]) -> list[tuple[str, str, str]]:
    """FS: tek dosyada FLOW_FILE_CAP'ten çok akış (uyarı)."""
    count: dict[str, int] = {}
    for f in flows:
        count[f["file"]] = count.get(f["file"], 0) + 1
    return [("FS", rel, f"{n} akış tek dosyada (üst sınır {FLOW_FILE_CAP}): feature'ı kavram alt paketlerine böl, "
                        f"akış dosyaları onları izler (uyarı)")
            for rel, n in sorted(count.items()) if n > FLOW_FILE_CAP]


def flow_place_warnings(p: "Project") -> list[tuple[str, str, str]]:
    """FP: akış dosyasının yolu, servis metodunun koddaki alt paketiyle aynı değil (kod henüz yoksa sessiz)."""
    out = []
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        try:
            mod, _, fn = find_method(p.idx, f["feature"], str(spec.get("service", "")), flow_code_concept(f))
        except (KeyError, AttributeError, ValueError):
            continue
        if fn is None or mod is None:
            continue
        want = flow_file_of(".".join([f["feature"], *(_concept(mod, f["feature"]) or [f["feature"]]), f["key"]]))
        if want != f["file"]:
            out.append(("FP", f"{f['file']}#{f['key']}",
                        f"servis {mod.rel} içinde; akış {want} dosyasında olmalı (dosya yolu kodun alt paketini izler) (uyarı)"))
    return out


def _no_descriptions(spec):
    if not isinstance(spec, dict):
        return spec
    out = {k: v for k, v in spec.items() if k != "summary"}
    if isinstance(out.get("steps"), list):
        out["steps"] = [{k: v for k, v in s.items() if k not in ("do", "note")} if isinstance(s, dict) else s for s in out["steps"]]
    if isinstance(out.get("outcomes"), dict):
        out["outcomes"] = {n: ({k: v for k, v in o.items() if k != "summary"} if isinstance(o, dict) else o)
                           for n, o in out["outcomes"].items()}
    return out


def schema_problems(cfg, flow: dict) -> list[str]:
    spec, feat = flow["spec"], flow["feature"]
    if not isinstance(spec, dict):
        return ["tanım bir eşleme olmalı"]
    out = []
    if "TODO" in json.dumps(_no_descriptions(spec), ensure_ascii=False):   # açıklama cümlesinde "TODO" serbest metindir
        out.append("taslakta doldurulmamış TODO var (do, uses, entry ya da test)")
    extra = set(spec) - {"entry", "service", "steps", "outcomes", "intent", "summary", "satisfies"}
    if extra:
        out.append(f"bilinmeyen alan: {', '.join(sorted(extra))}")
    sat = spec.get("satisfies", [])
    if not (isinstance(sat, list) and all(isinstance(x, str) and re.fullmatch(r"FR-\d{4}", x) for x in sat)):
        out.append("satisfies karşıladığı gereksinimlerin listesi olmalı ([FR-0001])")
    if "summary" in spec and not (isinstance(spec["summary"], str) and spec["summary"].strip()):
        out.append("summary akışı anlatan bir cümle olmalı")
    if "intent" in spec:      # şekillendirmede yazılan niyet: sorun, kim, ölçü, kapsam dışı (koda karşı denetlenmez)
        it = spec["intent"]
        bad = set(it) - INTENT if isinstance(it, dict) else {"eşleme değil"}
        if bad or not isinstance(it, dict) or not all(isinstance(v, str) and v.strip() for v in it.values()):
            out.append(f"intent yalnız {', '.join(sorted(INTENT))} alanlarını metin olarak taşır")
    if not isinstance(spec.get("entry"), str) or not ENTRY.match(spec["entry"]):
        out.append("entry 'POST /yol', 'webhook <sağlayıcı> <olay>', 'job|schedule|ws|tool|event|cli <ad>' ya da 'call' olmalı")
    if not isinstance(spec.get("service"), str) or not re.fullmatch(r"[A-Z]\w*\.[a-z_]\w*", spec["service"]):
        out.append("service 'Sınıf.metot' olmalı")
    own = owners(cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feat, "shared")}
    inv = cfg.inventory
    steps = spec.get("steps")
    if not isinstance(steps, list):   # boş liste geçerli: servis başka pakete gitmiyor (yalnız kendi mantığı)
        out.append("steps liste olmalı")
        steps = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or set(step) - set(STEP_KEYS) or not ({"uses", "call", "check"} & set(step)):
            out.append(f"adım {i}: alanlar {', '.join(STEP_KEYS)}; uses, call ya da check zorunlu")
            continue
        if "do" in step and not (isinstance(step["do"], str) and step["do"].strip()):
            out.append(f"adım {i}: do adımı anlatan bir cümle olmalı")
        if "check" in step and not step.get("raises"):
            out.append(f"adım {i}: check bir hata kodu atar (raises)")
        if "uses" not in step:
            continue
        m = USES.match(str(step["uses"]))
        if not m:
            out.append(f"adım {i}: uses 'katman/paket[:veri]' olmalı: {step['uses']}")
            continue
        layer, pkg, detail = m.groups()
        if pkg not in inv.get(layer, []) + cfg.planned.get(layer, []):   # planlı paket yazılabilir; verify kodu arar
            out.append(f"adım {i}: {layer}/{pkg} envanterde yok")
        if layer == "features":
            order = inv.get("features", [])
            if pkg == feat:
                out.append(f"adım {i}: feature kendi adımını uses olarak yazmaz")
            elif feat in order and pkg in order and order.index(pkg) < order.index(feat):
                out.append(f"adım {i}: {feat}, solundaki {pkg}'i kullanamaz")
        if detail and layer != "infra":
            out.append(f"adım {i}: ':veri' yalnız infra için")
        if detail and mine is not None and detail not in mine:
            out.append(f"adım {i}: '{detail}' bu feature'ın verisi değil (owns)")
    outcomes = spec.get("outcomes")
    if not isinstance(outcomes, dict) or "ok" not in outcomes:
        out.append("outcomes içinde ok dalı zorunlu")
        outcomes = outcomes if isinstance(outcomes, dict) else {}
    known = None
    for name, oc in outcomes.items():
        if not isinstance(oc, dict):
            out.append(f"dal {name}: eşleme olmalı")
            continue
        bad = set(oc) - {"returns", "error", "writes", "test", "summary", "from"}
        if bad:
            out.append(f"dal {name}: bilinmeyen alan {', '.join(sorted(bad))}")
        if "summary" in oc and not (isinstance(oc["summary"], str) and oc["summary"].strip()):
            out.append(f"dal {name}: summary dalı anlatan bir cümle olmalı")
        if not oc.get("test"):
            out.append(f"dal {name}: test zorunlu")
        if name == "ok" and oc.get("error"):
            out.append("ok dalında error olmaz")
        kind = str(spec.get("entry") or "").partition(" ")[0]
        http = kind.lower() in METHODS or kind in (cfg.core.get("http_borne") or [])
        if "from" in oc and (oc["from"] != "entry" or not oc.get("error") or oc.get("writes") or not http):   # issue #5
            out.append(f"dal {name}: from yalnız 'entry' olur ve yalnız HTTP girişli akışta (hatayı servis değil girişin "
                       "bağımlılığı atar, ör. kimlik); error ister, writes almaz")
        if name != "ok" and not oc.get("error") and not oc.get("returns"):
            out.append(f"dal {name}: error ya da returns zorunlu (sessiz dal aynı yanıtı döner)")
        writes = oc.get("writes") or []
        if not isinstance(writes, list):
            out.append(f"dal {name}: writes liste olmalı")
        elif mine is not None:
            for t in writes:
                if t not in mine:
                    out.append(f"dal {name}: '{t}' bu feature'ın verisi değil (owns)")
    return out


def covered(derived: str, declared: list[str]) -> bool:
    dp, _, dd = derived.partition(":")
    for u in declared:
        up, _, ud = u.partition(":")
        if up == dp and (not ud or not dd or ud == dd):
            return True
    return False


def present(declared: str, derived: list[str]) -> bool:
    up, _, ud = declared.partition(":")
    return any(d.partition(":")[0] == up and (not ud or d.partition(":")[2] == ud) for d in derived)


def full_entry_owned(flows: list[dict], r: dict) -> bool:
    """Rota herhangi bir feature'ın akış girişi mi."""
    for f in flows:
        entry = f["spec"].get("entry") if isinstance(f["spec"], dict) else None
        if isinstance(entry, str) and match_route([r], entry) is r:
            return True
    return False


class Project:
    """Bir projenin kod ve akış bilgisi; komutlar bunu kullanır."""

    def __init__(self, cfg, rels: list[str]):
        self.cfg = cfg
        self.rels = rels
        self.idx = Index(cfg).load(rels)
        self.flows, self.flow_errors = load_flows(cfg.project, cfg.parse_yaml)
        self._routes = None
        self._tests = None
        self.env_note = ""  # verify --run: ortam hazır değilse ilk hata satırı
        self.env_hosts: list[str] = []  # verify --run: bağlanılamayan adresler
        self.run_note = ""  # verify --run: test komutu hiç test koşamadıysa (import, yorumlayıcı) ilk hata satırı

    @property
    def routes(self):
        if self._routes is None:
            self._routes = routes(self.idx, self.cfg.units)
        return self._routes

    @property
    def tests(self):
        if self._tests is None:
            self._tests = test_index(self.cfg)
        return self._tests

    def branch_test(self, flow: dict, oc) -> tuple[str, list, str | None]:
        """Dalın testi: (ad, bulunan dosyalar en yakından, boşluk metni ya da None)."""
        test = str(oc.get("test") or "") if isinstance(oc, dict) else ""
        hits = self.test_hits(flow, test) if test and test not in ("eksik", "TODO") else []
        return test, hits, None if hits else "testi yazılmamış" if test in ("", "eksik", "TODO") else f"{test} yok"

    def test_hits(self, flow: dict, name: str) -> list[tuple[str, str | None, int]]:
        """Akışın dalındaki test adının dosyaları, en yakından: servisin alt paketinin test klasörü, feature'ın test ağacı,
        feature'ı import eden test, sonra geri kalan. Aynı adlı test başka feature'da da olabilir (test_service.py:test_create);
        dönen liste en iyi sıradaki eşleri taşır: birden çoksa (ör. unit/ ve integration/ aynalarında aynı ad) hepsi koşulur.
        Canlı ortam gruplarındaki (smoke, load, ...) aynı adlı test, başka yoksa sayılır."""
        hits = self.tests.get(name) or []
        live = [h for h in hits if set(str(h[0]).split("/")[:-1]) & LIVE_GROUPS]   # smoke, load...: dal testi değil
        hits = [h for h in hits if h not in live] or live
        if len(hits) < 2:
            return list(hits)
        pkg = "/" + "/".join(["features", flow["feature"], *flow_code_concept(flow)]) + "/"
        feat = f"/features/{flow['feature']}/"

        def rank(h) -> int:
            path = "/" + h[0]
            if pkg in path and "/" not in path.split(pkg, 1)[1]:
                return 0
            if feat in path:
                return 1
            return 2 if _tests_feature(self, h[0], flow["feature"]) else 3
        best = min(rank(h) for h in hits)
        return [h for h in hits if rank(h) == best]

    def test_hit(self, flow: dict, name: str):
        hits = self.test_hits(flow, name)
        return hits[0] if hits else None

    def contract_rule_ids(self, feature: str) -> list[str]:
        """Akışın feature'ından ulaşılabilen modüllerdeki `# contract: <ad>.<kural>` kimlikleri."""
        seen: set[str] = set()
        found: list[str] = []
        stack = [m for m in self.idx.mods.values()
                 if m.path == f"features/{feature}" or m.path.startswith(f"features/{feature}/")]
        while stack:
            mod = stack.pop()
            if mod.path in seen:
                continue
            seen.add(mod.path)
            found += CONTRACT_REF.findall(mod.text)
            for tpath, tname in mod.imports.values():
                path, _ = self.idx.resolve(tpath, tname)
                other = self.idx.by_path.get(path)
                if other is not None and other.path not in seen:
                    stack.append(other)
        return list(dict.fromkeys(found))

    def test_sources(self) -> str:
        if getattr(self, "_test_blob", None) is None:
            root = tests_root(self.cfg)
            parts = []
            if root.is_dir():
                for path in sorted(root.rglob("test_*.py")):
                    if "__pycache__" in path.parts:
                        continue
                    parts.append(path.read_text(encoding="utf-8", errors="replace"))
            self._test_blob = "\n".join(parts)
        return self._test_blob

    def flow(self, ident: str) -> dict | None:
        return next((f for f in self.flows if f["id"] == ident), None)

    def select(self, target: str | None) -> list[dict]:
        if not target:
            return self.flows
        target = target.removeprefix("features/")
        return [f for f in self.flows if f["id"] == target or f["id"].startswith(target + ".")]

    def derive(self, flow: dict) -> dict:
        spec = flow["spec"] if isinstance(flow["spec"], dict) else {}
        mod, cls, fn = find_method(self.idx, flow["feature"], str(spec.get("service", "")), flow_code_concept(flow))
        res = {"service": None, "deps": [], "codes": [], "via": []}
        if fn is not None:
            ol = Outline(self.idx, flow["feature"])
            ol.walk_function(mod, fn, cls)
            res = {"service": f"{mod.rel}:{fn.lineno}", "deps": ol.deps, "codes": ol.codes, "via": ol.via}
        return res

    def evaluate(self, flow: dict, run: str | None = None) -> list[tuple[str, bool | None, str]]:
        """Akışın kontrol listesi: (etiket, durum, ayrıntı). durum None: doğrulanamadı."""
        rows: list[tuple[str, bool | None, str]] = []
        problems = schema_problems(self.cfg, flow)
        rows.append(("şema", not problems, "; ".join(problems) or "geçerli"))
        if problems:
            return rows
        spec = flow["spec"]
        entry = spec["entry"]
        meth = spec["service"].split(".")[1]
        rows.append(("giriş", *self.entry_status(flow)))
        d = self.derive(flow)
        if d["service"] is None:
            rows.append(("servis", False, f"{spec['service']} yok"))
        else:
            rows.append(("servis", True, f"{spec['service']}  {d['service']}"))
            declared = list(dict.fromkeys(s["uses"] for s in spec["steps"] if s.get("uses")))
            missing = [u for u in declared if not present(u, d["deps"])]
            hidden = [x for x in d["deps"] if not covered(x, declared)]
            rows.append(("adımlar", not missing and not hidden,
                         f"{len(declared) - len(missing)}/{len(declared)} kodda" +
                         (f"; kodda yok: {', '.join(missing)} (adım silinmiş ya da bağımlılık tipsiz: kurucu parametresine tip yaz)"
                          if missing else "") +
                         (f"; gizli bağımlılık: {', '.join(hidden)}" if hidden else "")))
        if d["service"] is not None and any("call" in s or "check" in s for s in spec["steps"]):
            rows.append(("sıra", *self.order_status(flow)))
        errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
        at_entry = entry_errors(spec)
        served = served_errors(spec)
        known = error_codes(self.idx, flow["feature"])
        anywhere = set(_code_values(self.idx, flow["feature"], anywhere=True)) if at_entry else set()
        via = d.get("via") or []
        unknown = [e for e in errors if known is not None and e not in known and e not in via and not (e in at_entry and e in anywhere)]
        if unknown:
            hint = " (from: entry kodu akışın feature'ında, core'da ya da tek bir feature'da olmalı)" if set(unknown) & at_entry else ""
            rows.append(("hata kodları", False, f"ErrorCode listesinde yok: {', '.join(unknown)}{hint}"))
        if d["service"] is not None:
            undeclared = [c for c in d["codes"] if c not in errors]
            unraised = [e for e in served if e not in d["codes"] and e not in via]   # çağrılan feature'dan geçen dal da atılmıştır; from: entry dalını giriş atar
            rows.append(("dallar", not undeclared and not unraised,
                          "her hata dalı kodda" if not undeclared and not unraised else
                          "; ".join(x for x in (f"kodda atılıyor, niyette yok: {', '.join(undeclared)}" if undeclared else "",
                                                f"niyette var, kodda atılmıyor: {', '.join(unraised)}" if unraised else "") if x)))
        ids = {str(oc["test"]): [node_id(h, str(oc["test"])) for h in self.test_hits(flow, str(oc["test"]))]
               for oc in spec["outcomes"].values() if self.tests.get(str(oc["test"]))}
        results: dict[str, bool | None] = {}
        broken: dict[str, str] = {}
        if run and ids:  # önce hepsi tek çağrıda; kalırsa hangisi olduğunu bulmak için tek tek
            if run_tests(self.cfg, run, sorted({n for v in ids.values() for n in v}))[0]:
                results = {k: True for k in ids}
            else:
                for k, v in ids.items():
                    results[k], note = run_tests(self.cfg, run, v)
                    if note.startswith("komut: "):   # test hiç koşmadı: ortam değil komut ya da import sorunu
                        self.run_note = self.run_note or note[len("komut: "):]
                        broken[k] = note[len("komut: "):]
                        continue
                    self.env_note = self.env_note or note.partition("\n")[0][:200]
                    self.env_hosts += [h for h in endpoints(note) if h not in self.env_hosts]
        for name, oc in spec["outcomes"].items():
            test, hits, gap = self.branch_test(flow, oc)
            if gap:
                rows.append((f"dal {name}", False, gap))
                continue
            loc = f"{hits[0][0]}:{hits[0][2]}" + (f" (+{len(hits) - 1} aynı adlı; hepsi koşulur)" if len(hits) > 1 else "")
            if run:
                ok = results[test]
                said = "geçti" if ok else "kaldı" if ok is False else \
                    f"koşulamadı: {broken[test]}" if test in broken else "koşulamadı: ortam hazır değil"
                rows.append((f"dal {name}", ok, f"{test}  {loc}  {said}"))
            else:
                rows.append((f"dal {name}", True, f"{test}  {loc}"))
        ids = self.contract_rule_ids(flow["feature"])
        if ids:
            blob = self.test_sources()
            missing = [i for i in ids if i not in blob]
            rows.append(("sözleşme", not missing, "test yok: " + ", ".join(missing) if missing else ", ".join(ids)))
        return rows

    def order_status(self, flow: dict) -> tuple[bool, str]:
        """Yazılı adımlar kodda aynı sırayla var mı. Kodun ek adımları (commit, alan doğrulaması, yardımcı çağrısı) sırayı
        bozmaz: yeni bağımlılığı 'adımlar', yeni hata dalını 'dallar' satırı yakalar. do/note/writes/out insanındır."""
        spec = flow["spec"]
        mod, cls, fn = find_method(self.idx, flow["feature"], spec["service"], flow_code_concept(flow))
        derived = Steps(self.idx, flow["feature"]).run(mod, fn, cls)
        pairs = match_steps(spec["steps"], derived)
        missing = [i for i, j in enumerate(pairs) if j is None]
        extra = len(derived) - sum(1 for j in pairs if j is not None)
        tail = f" (kodda ayrıca {extra} adım; dosyaya eklemek için: nightshift layout draft --sync {flow['id']})" if extra else ""
        if not missing:
            return True, f"{len(pairs)} adım kodla aynı sırada" + tail
        keys = ("in", "call", "check", "raises", "uses", "out")
        s = spec["steps"][missing[0]]
        show = "{" + ", ".join(f"{k}: {s[k]}" for k in keys if s.get(k)) + "}"
        return False, (f"adım {missing[0] + 1} kodda bu sırada yok: {show} (dosya {len(pairs)}, kod {len(derived)} adım;"
                       f" koddan eşitle: nightshift layout draft --sync {flow['id']})")

    def entry_status(self, flow: dict) -> tuple[bool | None, str]:
        """Giriş noktası kodda mı ve servisi çağırıyor mu. None: bu tür otomatik doğrulanmıyor."""
        spec = flow["spec"]
        entry, meth = spec["entry"], spec["service"].partition(".")[2]
        kind, _, name = entry.partition(" ")
        if kind in [m.upper() for m in METHODS]:
            r = match_route(self.routes, entry)
            if r is None:
                return False, f"{entry} rotası yok"
            if spec["service"] not in r["targets"] and (r["targets_known"] or meth not in r["calls"]):
                return False, f"{entry} ({r['file']}:{r['line']}) {spec['service']}() çağırmıyor"
            return True, f"{entry}  {r['file']}:{r['line']}"
        if kind in ("job", "schedule"):
            file, table = ("worker/kinds", "KINDS") if kind == "job" else ("worker/schedules", "SCHEDULES")
            hit = self.table_hit([file], table, name, meth)
            if hit is None:  # Kind(name="x", run=r.run) / Schedule("x", ..., r.metot) kaydı
                e = next((e for e in worker_entries(self) if e["kind"] == kind and e["name"] == name
                          and spec["service"] in e["where"]), None)
                hit = f"{e['file']}:{e['line']}" if e else None
            if hit is None:
                return False, f"{entry}: {file}.py {table} tablosunda '{name}' yok ya da {meth}() çağırmıyor"
            return True, f"{entry}  {hit}"
        unit = next(((d, u) for d, u in (self.cfg.units or {}).items() if u.get("kind") == kind and u.get("table")), None)
        if unit is not None:
            d, u = unit
            key = name
            if u.get("named") == "provider":
                provider, _, key = name.partition(" ")
                files = [f"{d}/{u['handlers']}/{provider}"]
            else:
                files = sorted(m.path for m in self.idx.mods.values() if m.path.startswith(f"{d}/{u['handlers']}/") and not m.is_pkg)
            hit = self.table_hit(files, u["table"], key, meth)
            if hit is None and kind == "cli":  # argparse/click komutu: tablo yerine komut ağacı
                e = next((e for e in cli_entries(self) if e["name"] == name and spec["service"] in e["where"]), None)
                hit = f"{e['file']}:{e['line']}" if e else None
            if hit is None:
                where = files[0] + ".py" if u.get("named") == "provider" else f"{d}/{u['handlers']}/*.py"
                return False, f"{entry}: {where} {u['table']} tablosunda '{key}' yok ya da {meth}() çağırmıyor"
            return True, f"{entry}  {hit}"
        if kind == "cli":
            e = next((e for e in cli_entries(self) if e["name"] == name), None)
            if e is None:
                return False, f"{entry}: komut bulunamadı"
            if spec["service"] not in e["where"]:
                return False, f"{entry} ({e['file']}:{e['line']}) {spec['service']}() çağırmıyor"
            return True, f"{entry}  {e['file']}:{e['line']}"
        if kind == "call":
            cls = spec["service"].partition(".")[0]
            if cls not in self.surface(f"features/{flow['feature']}"):
                return False, f"call: {cls} features/{flow['feature']} yüzeyinde (__all__) yok"
            users = sorted(u for u in self.graph()[1].get(f"features/{flow['feature']}", ()) if u.startswith("features/"))
            return True, f"call: {cls} dışa açık" + (f"; kullanan: {', '.join(users)}" if users else "")
        return None, f"{entry}: bu giriş türü otomatik doğrulanmıyor"

    def table_hit(self, paths: list[str], table: str, name: str, meth: str) -> str | None:
        """Verilen modüllerde TABLE = {name: ... .meth(...)} kaydı var mı (ör. KINDS = {"download": lambda c, r: c.downloads.run(r)})."""
        for path in paths:
            mod = self.idx.by_path.get(path)
            if mod is None:
                continue
            for n in mod.tree.body:
                targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
                if not any(isinstance(t, ast.Name) and t.id == table for t in targets) or not isinstance(n.value, ast.Dict):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if isinstance(k, ast.Constant) and k.value == name and v is not None and any(
                            isinstance(x, ast.Attribute) and x.attr == meth for x in ast.walk(v)):
                        return f"{mod.rel}:{k.lineno}"
        return None

    def registered(self, name: str, meth: str) -> str | None:
        """worker/ altında name anahtarlı bir kayıt meth'i çağırıyor mu (ör. KINDS = {"download": ... .run(...)})."""
        for mod in self.idx.mods.values():
            if not mod.path.startswith("worker/"):
                continue
            for node in ast.walk(mod.tree):
                if not isinstance(node, ast.Dict):
                    continue
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == name and v is not None and any(
                            isinstance(x, ast.Attribute) and x.attr == meth for x in ast.walk(v)):
                        return f"{mod.rel}:{k.lineno}"
        return None

    def contradictions(self) -> list[tuple[str, str, str]]:
        """Kodla çelişen akışlar (kod henüz yokken hata vermez); nightshift layout check kullanır."""
        out = list(self.flow_errors)
        for f in self.flows:
            problems = schema_problems(self.cfg, f)
            if problems:
                out += [("F0", f"{f['file']}#{f['key']}", p) for p in problems]
                continue
            spec = f["spec"]
            d = self.derive(f)
            errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
            if d["service"] is None:
                continue  # kod henüz yok: eksikler plan'da, çelişki değil
            declared = list(dict.fromkeys(s["uses"] for s in spec["steps"] if s.get("uses")))
            for x in d["deps"]:
                if not covered(x, declared):
                    out.append(("F2", f"{f['file']}#{f['key']}", f"gizli bağımlılık: kod {x} kullanıyor, adımlarda yok ({d['service']})"))
            for c in d["codes"]:
                if c not in errors:
                    out.append(("F7", f"{f['file']}#{f['key']}", f"tanımsız dal: kod {c} atıyor, outcomes'ta yok"))
        out += self.unowned_routes()
        out += self.status_gaps()
        return out

    def http_status(self) -> dict | None:
        """interface/http/errors.py STATUS = {"kod": durum}; dosya ya da tablo yoksa None."""
        mod = self.idx.by_path.get("interface/http/errors")
        by_kind: dict[str, int | None] = {}
        for n in mod.tree.body if mod else ():
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            if any(isinstance(t, ast.Name) and t.id == "STATUS" for t in targets) and isinstance(n.value, ast.Dict):
                return {k.value: (v.value if isinstance(v, ast.Constant) else None) for k, v in zip(n.value.keys, n.value.values)
                        if isinstance(k, ast.Constant)}
            # durum türe göre: {ErrorKind.NOT_FOUND: 404, ...}; kodun türü ErrorCode("x", ErrorKind.NOT_FOUND) çağrısından
            if targets and isinstance(n.value, ast.Dict) and n.value.keys and all(isinstance(k, ast.Attribute) for k in n.value.keys):
                by_kind = {k.attr: (v.value if isinstance(v, ast.Constant) else None) for k, v in zip(n.value.keys, n.value.values)}
        if not by_kind:
            return None
        out: dict = {}
        for m in self.idx.mods.values():
            if m.path == "core/errors" or (m.path.startswith("features/") and m.path.endswith("/errors")):
                for _, value, kind in _code_entries(m):
                    if kind in by_kind:
                        out[value] = by_kind[kind]
        return out

    def entry_kind(self, entry: str) -> str:
        kind = entry.partition(" ")[0]
        return "http" if kind in [m.upper() for m in METHODS] else kind

    def status_gaps(self) -> list[tuple[str, str, str]]:
        """F8: HTTP çekirdeğinden geçen akışların her hata kodu interface/http/errors.py STATUS'ta bir duruma eşlenmeli."""
        borne = set(self.cfg.core.get("http_borne") or [])
        flows = [f for f in self.flows if isinstance(f["spec"], dict) and isinstance(f["spec"].get("entry"), str)
                 and self.entry_kind(f["spec"]["entry"]) in borne]
        if not flows:
            return []
        status = self.http_status()
        out = []
        values: dict = {}
        for f in flows:
            for name, oc in (f["spec"].get("outcomes") or {}).items():
                if not isinstance(oc, dict) or not oc.get("error"):
                    continue
                vals = branch_values(self.idx, f["feature"], oc, values)
                if str(oc["error"]) not in vals and str(oc["error"]) not in vals.values():
                    continue  # kod henüz yazılmadı: niyet çelişki değildir; plan 'giriş' adımında STATUS satırını ister
                code = vals.get(str(oc["error"]), str(oc["error"]))
                if status is None:
                    out.append(("F8", f"{f['file']}#{f['key']}", f"HTTP girişli akış var ama interface/http/errors.py STATUS tablosu yok ({code})"))
                elif code not in status:
                    out.append(("F8", f"{f['file']}#{f['key']}", f"'{code}' hata kodu interface/http/errors.py STATUS'ta yok: istemci hangi HTTP durumunu alacak?"))
        return sorted(set(out))

    def unowned_routes(self) -> list[tuple[str, str, str]]:
        """Akış dosyası olan feature'larda akışa bağlanmamış HTTP uçları."""
        out = []
        feats = {f["feature"] for f in self.flows}
        for feat in sorted(feats):
            services = {str(f["spec"].get("service", "")).split(".")[0] for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            methods = {str(f["spec"].get("service", "")).partition(".")[2] for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            entries = {f["spec"].get("entry") for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            for r in self.routes:
                full = (r["prefix"] or "") + r["path"]
                if f"{r['method']} {full}" in entries:
                    continue
                if full_entry_owned(self.flows, r):
                    continue
                hit = {f"{c}.{m}" for c in services for m in self._methods_of(feat, {c})}
                if (r["targets"] & hit) if r["targets_known"] else (r["calls"] & self._methods_of(feat, services)):
                    out.append(("F4", f"{r['file']}:{r['line']}", f"{r['method']} {full}: {feat} servisini çağırıyor ama akışı yok"))
        return out

    def _service_classes(self, feat: str) -> set[str]:
        return {c for m in self.idx.mods.values() if m.path.startswith(f"features/{feat}/") for c in m.classes}

    def _methods_of(self, feat: str, classes: set[str]) -> set[str]:
        out = set()
        for m in self.idx.mods.values():
            if m.path.startswith(f"features/{feat}/"):
                for name in classes:
                    c = m.classes.get(name)
                    if c:
                        out |= {f.name for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}
        return out

    # ── Paket grafiği ──
    def graph(self) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
        uses: dict[str, set[str]] = {}
        used: dict[str, set[str]] = {}
        for mod in self.idx.mods.values():
            src = pkg_key(mod.path)
            if not src:
                continue
            for tpath, tname in mod.imports.values():
                path, _ = self.idx.resolve(tpath, tname)
                dst = pkg_key(path)
                if dst and dst != src:
                    uses.setdefault(src, set()).add(dst)
                    used.setdefault(dst, set()).add(src)
        return uses, used

    def purpose(self, pkg: str) -> str:
        mod = self.idx.by_path.get(pkg)
        if mod is None and _mapped(self.cfg):  # paket __init__'i yok: ilk modülün docstring'i
            mod = next((m for k, m in sorted(self.idx.by_path.items()) if k.startswith(pkg + "/") and m.doc), None)
        return mod.doc if mod else ""

    def surface(self, pkg: str) -> list[str]:
        mod = self.idx.by_path.get(pkg)
        return list(mod.all or []) if mod else []

    def boundary(self, pkg: str) -> dict[str, str]:
        """Paketin sınırı (kart onayı bunu onaylar): dışa açılan adlar ve paket modüllerinin `_`'sız her sınıf ve işlevi,
        modül yoluyla (aynı ad iki modülde olabilir): işlev imzası; sınıfta genel yöntem imzaları, alanlar ve Enum üyeleri."""
        out = dict(_signatures(self.idx, pkg))
        for m in self.idx.by_path.values():
            if m.path == pkg or m.path.startswith(pkg + "/"):
                for n in [*m.classes.values(), *m.funcs.values()]:
                    if not n.name.startswith("_"):
                        out[f"{m.path}:{n.name}"] = _arrow(n) if not isinstance(n, ast.ClassDef) else _class_shape(n)
        return out


# Testin kendisi değil, koştuğu ortam hazır değil: veritabanı, kuyruk ya da başka bir servise bağlanılamadı.
ENV_DOWN = re.compile(
    r"Connection refused|ConnectionRefusedError|ECONNREFUSED|could not connect to server|connection to server at .{0,80}failed"
    r"|Cannot connect to the Docker daemon|Temporary failure in name resolution|nodename nor servname provided"
    r"|Name or service not known|Error \d+ connecting to", re.I)


SECTION = re.compile(r"^_{3,} (.+?) _{3,}$", re.M)      # pytest: her kalan ya da hatalı testin bölüm başlığı
ASSERTED = re.compile(r"^E\s+(AssertionError|assert\b)", re.M)


def _env_line(text: str) -> str | None:
    """Metin bir ortam hatasıyla bitiyorsa o satır; test bir doğrulamada kaldıysa (assert) None."""
    if ASSERTED.search(text):
        return None
    m = ENV_DOWN.search(text)
    if not m:
        return None
    start = text.rfind("\n", 0, m.start()) + 1
    end = text.find("\n", m.end())
    return text[start:end if end >= 0 else None].strip()


def env_down(output: str) -> str | None:
    """Koşu yalnız ortam yüzünden kaldıysa ilk ortam hatası satırı; tek bir test bile başka sebeple kaldıysa None.
    pytest çıktısında her kalan test ayrı bölümdür ve hepsi ortam hatası olmalı; bölüm yoksa tüm çıktıya bakılır."""
    heads = list(SECTION.finditer(output))
    if not heads:
        return _env_line(output)
    tail = re.search(r"^=+ short test summary info =+$", output, re.M)
    stop = tail.start() if tail else len(output)
    notes = []
    for i, h in enumerate(heads):
        if h.start() >= stop:
            break
        end = min(heads[i + 1].start() if i + 1 < len(heads) else stop, stop)
        notes.append(_env_line(output[h.end():end]))
    return "\n".join(notes) if notes and all(notes) else None  # her kalan testin ortam satırı


ENDPOINT = re.compile(r"\(\s*'?([\w.:-]+?)'?\s*,\s*(\d{2,5})\s*[,)]"     # ('127.0.0.1', 5432) / ('::1', 5432, 0, 0)
                      r"|server at \"([\w.:-]+)\"(?: \([^)]*\))?, port (\d{2,5})"  # psycopg: server at "localhost" (::1), port 5432
                      r"|(?:\b|(?<=@))((?:localhost|\d{1,3}(?:\.\d{1,3}){3}|[\w-]+(?:\.[\w-]+)+|(?<=connecting to )[\w-]+|(?<=@)[\w-]+)):(\d{2,5})\b")  # localhost:6379, @db:5432
SOURCE_EXT = {"sql", "yml", "yaml", "toml", "ini", "cfg", "json", "html", "txt", "md", "py", "pyi", "js", "mjs", "ts", "tsx", "jsx", "go", "rb", "java", "kt", "rs", "php", "cs", "c", "h", "cpp"}
KNOWN_PORTS = {"5432": "PostgreSQL", "6379": "Redis", "3306": "MySQL", "27017": "MongoDB", "5672": "RabbitMQ",
               "9200": "Elasticsearch", "11211": "Memcached"}


def endpoints(text: str) -> list[str]:
    """Bağlanılamayan adresler (host:port), sırayla ve tekrarsız. Hangi servis olduğu tahmin edilmez; yalnız
    varsayılan portu bilinen servis adı yanına 'varsayılan portu' diye yazılır."""
    out: list[str] = []
    for m in ENDPOINT.finditer(text):
        host, port = next((m.group(i), m.group(i + 1)) for i in (1, 3, 5) if m.group(i))
        if host.rpartition(".")[2] in SOURCE_EXT:  # base.py:3311 dosya satırıdır, adres değil
            continue
        item = f"{host}:{port}" + (f" ({KNOWN_PORTS[port]} varsayılan portu)" if port in KNOWN_PORTS else "")
        if item not in out:
            out.append(item)
    return out


def run_tests(cfg, template: str, ids: list[str]) -> tuple[bool | None, str]:
    """(True, "") geçti, (False, "") kaldı, (None, neden) koşulamadı: ortam hazır değil."""
    if not ids:
        return True, ""
    cmd = template.replace("{ids}", " ".join(_q(i) for i in ids))
    res = subprocess.run(cmd, shell=True, cwd=cfg.project, capture_output=True, text=True)
    if res.returncode == 0:
        return True, ""
    out = res.stdout + "\n" + res.stderr
    note = env_down(out)
    if note:
        return None, note
    broken = run_broken(res.returncode, out)
    return (None, "komut: " + broken) if broken else (False, "")


BROKEN = re.compile(r"(ModuleNotFoundError: .*|No module named .*|ImportError: .*|ImportError while importing .*|command not found.*|"
                    r"No such file or directory.*|ERROR: (?:usage|file or directory not found).*|no tests ran.*|"
                    r"SyntaxError: .*)", re.I)


def run_broken(code: int, output: str) -> str | None:
    """Test komutu hiç test koşmadıysa (yorumlayıcı ya da modül yok, import ya da toplama hatası, pytest 2-5, kabuk 126/127)
    ilk hata satırı: bu "kaldı" değil "koşulamadı"dır. Testler koşup kaldıysa None."""
    if code == 1 and re.search(r"\b\d+ (?:passed|failed)\b", output) and \
            not re.search(r"^ERROR collecting|errors? during collection", output, re.M):
        return None   # testler koştu, en az biri kaldı: gerçek "kaldı"
    m = BROKEN.search(output)
    if m:
        return m.group(1).strip()[:200]
    if code in (2, 3, 4, 5, 126, 127):
        line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
        return f"çıkış {code}" + (f": {line[:180]}" if line else "")
    return None


def _q(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


# ── Komut çıktıları ──────────────────────────────────────────────────────────────────────────
def chain_order(idx: Index, path: str, var: str) -> list[str]:
    """Giriş dosyasındaki VAR = [a, b.c, "d"] listesinin sırası (ilk ad)."""
    mod = idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == var for t in n.targets) and isinstance(n.value, (ast.List, ast.Tuple)):
            out = []
            for e in n.value.elts:
                x = e
                while isinstance(x, (ast.Attribute, ast.Call)):
                    x = x.value if isinstance(x, ast.Attribute) else x.func
                out.append(x.id if isinstance(x, ast.Name) else str(x.value) if isinstance(x, ast.Constant) else "?")
            return out
    return []


def entry_map(p: "Project") -> list[str]:
    """Girişler: her yüzeyin zinciri ve oradan giren akışlar (dışarı açılan her şey tek yerde)."""
    units = p.cfg.units or {}
    present = [d for d in units if any(m.path == d or m.path.startswith(d + "/") for m in p.idx.mods.values())]
    if not present:
        return []
    kernel = chain_order(p.idx, "interface/http/server", "MIDDLEWARE")
    by_unit: dict[str, list[str]] = {d: [] for d in present}
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        entry = str(spec.get("entry") or "")
        kind = p.entry_kind(entry) if entry else ""
        d = None
        if kind == "http":
            r = match_route(p.routes, entry)
            d = "/".join(r["file"].split("/")[-4:-2]) if r else None
            d = d if d in by_unit else None
        elif kind in ("job", "schedule"):
            d = "worker"
        else:
            d = next((u for u, spec_u in units.items() if spec_u.get("kind") == kind), None)
        if d in by_unit:
            by_unit[d].append(f"{entry} → {f['id']}")
    out = ["girişler (dışarı açılan her şey):"]
    status = p.http_status()
    for d in present:
        u = units[d]
        var = "RUNTIME" if d == "worker" else "MIDDLEWARE"
        own = chain_order(p.idx, f"{d}/{u['entry'][:-3]}", var)
        if d == "interface/http":
            out.append(f"  {d:20} çekirdek zincir: {' → '.join(kernel) or '-'}" + (f" · hata tablosu: {len(status)} kod" if status is not None else " · hata tablosu YOK"))
            continue
        prefix = module_const(p.idx, f"{d}/app", "PREFIX")
        head = (f"{prefix} " if prefix else "") + "zincir: " + " → ".join(
            (["(çekirdek)"] if u.get("kind") in (p.cfg.core.get("http_borne") or []) else []) + own) if (own or u.get("kind") in (p.cfg.core.get("http_borne") or [])) else "zincir: -"
        out.append(f"  {d:20} {head}")
        for e in sorted(by_unit[d]):
            out.append(f"      {e}")
    return out


FLOW_CAP = 12  # bundan çok akışı olan feature'da akışlar tek satır; ayrıntı kavram adıyla istenir


# ── kavram haritası ve servis döngüleri ──────────────────────────────────────────────────────────
def _doc_lines(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return out


def code_line_set(text: str, tree: ast.AST | None = None) -> set[int]:
    """Kod satırları: boş satır, yalnız yorum taşıyan satır ve docstring hariç (belgelemek boyutu büyütmez)."""
    if tree is None:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
    docs = _doc_lines(tree) if tree is not None else set()
    return {i for i, line in enumerate(text.splitlines(), 1)
            if line.strip() and not line.lstrip().startswith("#") and i not in docs}


def code_lines(text: str, tree: ast.AST | None = None) -> int:
    return len(code_line_set(text, tree))


def _span(lines: set[int], node) -> int:
    return sum(1 for i in range(node.lineno, (node.end_lineno or node.lineno) + 1) if i in lines)


def _sccs(nodes: list[str], edges: dict[str, set[str]]) -> list[list[str]]:
    """Güçlü bağlı bileşenler (Tarjan); her bileşen sıralı, liste deterministik."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[list[str]] = []
    counter = [0]

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in sorted(edges.get(v, ())):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            out.append(sorted(comp))

    for v in sorted(nodes):
        if v not in index:
            visit(v)
    return sorted(out)


def _cycle_path(comp: list[str], edges: dict[str, set[str]]) -> list[str]:
    """Bileşen içinde ilk düğümden kendine dönen en kısa yol (gösterim için)."""
    start = comp[0]
    inside = set(comp)
    prev: dict[str, str] = {}
    queue = [start]
    seen = {start}
    while queue:
        v = queue.pop(0)
        for w in sorted(edges.get(v, ())):
            if w == start:
                path = [v]
                while path[-1] != start:
                    path.append(prev[path[-1]])
                return list(reversed(path)) + [start]
            if w in inside and w not in seen:
                seen.add(w)
                prev[w] = v
                queue.append(w)
    return comp + [start]


def _type_only(mod: Module) -> set[str]:
    """Yalnız `if TYPE_CHECKING:` altında import edilen yerel adlar: çalışma anında bağımlılık değil (döngü kırmanın olağan yolu)."""
    cache = mod.__dict__.get("_type_only")
    if cache is not None:
        return cache
    typed, real = set(), set()
    def visit(nodes, guarded: bool) -> None:
        for n in nodes:
            if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test):
                visit(n.body, True)
                visit(n.orelse, guarded)
                continue
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                names = {(a.asname or a.name).split(".")[0] if isinstance(n, ast.Import) else (a.asname or a.name) for a in n.names}
                (typed if guarded else real).update(names)
            for field in ("body", "orelse", "finalbody", "handlers"):
                sub = getattr(n, field, None)
                if isinstance(sub, list):
                    visit(sub, guarded)
    visit(mod.tree.body, False)
    mod.__dict__["_type_only"] = typed - real
    return mod.__dict__["_type_only"]


def _internal_edges(idx: Index, mods: list[Module], key) -> dict[str, set[str]]:
    """Modüller arası import kenarları, key(modül yolu) düğüme çevirir (None: düğüm değil). Hem doğrudan import edilen modül
    (çalışma anında yüklenir) hem adın tanımlandığı modül (yeniden dışa aktarım izlenerek) kenar sayılır. Yalnız tip için
    (`TYPE_CHECKING`) yapılan importlar sayılmaz."""
    edges: dict[str, set[str]] = {}
    for m in mods:
        src = key(m.path)
        if src is None:
            continue
        skip = _type_only(m)
        for local, (tpath, tname) in m.imports.items():
            if local in skip:
                continue
            for path in {tpath, idx.resolve(tpath, tname)[0]}:
                dst = key(path)
                if dst is not None and dst != src:
                    edges.setdefault(src, set()).add(dst)
    return edges


def service_cycles(idx: Index, feature: str) -> list[list[str]]:
    """Feature içindeki service.py dosyalarının import grafiğindeki döngüler: her biri gösterim yolu (proje-göreli rel)."""
    root = f"features/{feature}"
    mods = [m for m in idx.mods.values() if m.path.startswith(root + "/") or m.path == root]
    services = {m.path: m.rel for m in mods if m.path.endswith("/service")}
    if len(services) < 2:
        return []
    edges = _internal_edges(idx, [m for m in mods if m.path in services], lambda path: path if path in services else None)
    out = []
    for comp in _sccs(list(services), edges):
        if len(comp) > 1:
            out.append([services[n] for n in _cycle_path(comp, edges)])
    return out


def _infra_kinds(idx: Index) -> dict[str, str]:
    if "_infra_kinds" in idx.__dict__:
        return idx.__dict__["_infra_kinds"]
    kinds: dict[str, str] = idx.__dict__.setdefault("_infra_kinds", {})
    for m in idx.mods.values():
        parts = m.path.split("/")
        if parts[0] == "infra" and len(parts) >= 2:
            if len(parts) >= 3 and parts[2] in DATA_DIRS:
                kinds[parts[1]] = "data"
            else:
                kinds.setdefault(parts[1], "adapter")
    return kinds


def concept_map(idx: Index, feature: str, max_lines: int = 400) -> dict:
    """Feature'ın kavram haritası (koddan): kavram = feature kökünün alt paketi. levels: her seviye yalnız alttakileri import
    eder (döngüdeki kavramlar aynı seviyede, cycles'ta listelenir); seviye içi alfabetik. Elle yazılmaz."""
    root = f"features/{feature}"
    mods = [m for m in idx.mods.values() if m.path.startswith(root + "/")]

    def concept_of(path: str) -> str | None:
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != "features" or parts[1] != feature:
            return None
        if len(parts) == 3 and not (path in idx.by_path and idx.by_path[path].is_pkg):
            return None   # kökteki modül (schema, helpers, errors…): kavram değil
        return parts[2]

    names = sorted({c for m in mods for c in [concept_of(m.path)] if c})
    if not names:
        return {}
    edges = _internal_edges(idx, mods, concept_of)
    comps = _sccs(names, edges)
    comp_of = {n: i for i, comp in enumerate(comps) for n in comp}
    level: dict[int, int] = {}

    def lvl(i: int) -> int:
        if i in level:
            return level[i]
        deps = {comp_of[d] for n in comps[i] for d in edges.get(n, ()) if comp_of[d] != i}
        level[i] = 1 + max((lvl(d) for d in deps), default=-1)
        return level[i]

    levels: list[list[str]] = []
    for i, comp in enumerate(comps):
        k = lvl(i)
        while len(levels) <= k:
            levels.append([])
        levels[k] += comp
    levels = [sorted(row) for row in levels]
    infra = _infra_kinds(idx)

    def adapters(ms: list[Module]) -> set[str]:
        out = set()
        for m in ms:
            for tpath, tname in m.imports.values():
                parts = idx.resolve(tpath, tname)[0].split("/")
                if parts[0] == "infra" and len(parts) >= 2 and infra.get(parts[1]) == "adapter":
                    out.add(f"infra/{parts[1]}")
        return out

    scheduled = idx.__dict__.get("_scheduled")   # worker'ın (kuyruk, saat) ve runner'ların doğrudan kullandığı modüller
    if scheduled is None:
        scheduled = set()
        for m in idx.mods.values():
            if m.path.split("/")[0] == "worker" or m.path.endswith("/runner"):
                scheduled |= {p for tp, tn in m.imports.values() for p in (tp, idx.resolve(tp, tn)[0])}
        idx.__dict__["_scheduled"] = scheduled
    items: dict[str, dict] = {}
    for c in names:
        base = f"{root}/{c}"
        svc = idx.by_path.get(f"{base}/service")
        item: dict = {}
        if svc is not None:
            lines = code_line_set(svc.text, svc.tree)
            item["lines"] = len(lines)
            item["classes"] = {k: _span(lines, n) for k, n in svc.classes.items() if not k.startswith("_")}
            meths = [(f"{k}.{f.name}", _span(lines, f)) for k, n in svc.classes.items()
                     for f in n.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
            meths += [(n.name, _span(lines, n)) for n in svc.funcs.values()]
            top = sorted(meths, key=lambda x: (-x[1], x[0]))[:3]
            if top:
                item["longest"] = dict(top)
        if f"{base}/runner" in idx.by_path:
            item["runner"] = True
        parent = adapters([svc] if svc is not None else [])
        subs: dict[str, list[str]] = {}
        for s in sorted({m.path.split("/")[3] for m in mods if m.path.startswith(base + "/") and len(m.path.split("/")) >= 5}):
            sm = [m for m in mods if m.path.startswith(f"{base}/{s}/")]
            why = []
            if any(m.path.endswith("/runner") or m.path in scheduled for m in sm):
                why.append("schedule")
            why += sorted(adapters(sm) - parent)
            ssvc = idx.by_path.get(f"{base}/{s}/service")
            if ssvc is not None and item.get("lines", 0) + code_lines(ssvc.text, ssvc.tree) > max_lines:
                why.append("size")   # üst kavramın servisine katılsa sınır aşılır
            subs[s] = why or ["?"]
        if subs:
            item["subs"] = subs
        items[c] = item
    return {"levels": levels, "cycles": [c for c in comps if len(c) > 1], "items": items}


def _max_lines(cfg) -> int:
    svc = ((cfg.core.get("contract") or {}).get("service") or {})
    return int(svc.get("max_lines") or 400)


def concept_lines(cmap: dict, folders: int) -> list[str]:
    """Kavram haritasının kısa hali (çapa): seviye başına bir satır."""
    if not cmap:
        return []
    cyc = cmap["cycles"]
    head = f"  {len(cmap['items'])} kavram · {folders} klasör · " + (
        "döngü: " + "; ".join(" ↔ ".join(c) for c in cyc) if cyc else "döngü yok")
    out = [head]
    for i, row in enumerate(cmap["levels"]):
        bits = []
        for c in row:
            n = len(cmap["items"][c].get("subs") or {})
            bits.append(f"{c} ({n} alt)" if n else c)
        out.append(f"  {i:>2}  " + " · ".join(bits))
    return out


def anchor(p: Project, target: str | None, concept: str | None = None, files: bool = False) -> list[str]:
    uses, used = p.graph()
    cfg = p.cfg
    own = cfg.owns
    if not target:
        lines = []
        for layer in ("infra", "lib", "features", "interface"):
            for pkg in cfg.inventory.get(layer, []):
                key = f"{layer}/{pkg}"
                bits = [f"{key:28} {p.purpose(key) or '(amaç yok: __init__ docstring)'}"]
                if layer == "features":
                    out_ = sorted(k for k in uses.get(key, ()) if k.startswith("features/"))
                    if out_:
                        bits.append("→ " + ", ".join(k.split("/")[1] for k in out_))
                    if own.get(pkg):
                        bits.append("veri: " + ", ".join(own[pkg]))
                    n = len([f for f in p.flows if f["feature"] == pkg])
                    if n:
                        bits.append(f"{n} akış")
                else:
                    if layer == "lib" and key in p.idx.by_path:
                        bits.append(f"{libmap().kind(p.idx, key)} · {libmap().purity(p.idx, key)['state']}")
                    by = sorted(k for k in used.get(key, ()) if not k.startswith("interface/"))
                    if by:
                        bits.append("← " + ", ".join(k.split("/")[1] if k.startswith("features/") else k for k in by))
                lines.append("  ·  ".join(bits))
            for pkg in cfg.planned.get(layer, []):   # tasarımda öngörülen, kodu yok: güvenme, görevi açınca kurulur
                bits = [f"{layer + '/' + pkg:28} (planlı: kodu yok)"]
                if layer == "features" and own.get(pkg):
                    bits.append("veri: " + ", ".join(own[pkg]))
                lines.append("  ·  ".join(bits))
        return lines + entry_map(p)
    key = target.strip("/")
    if key.count("/") != 1 or key.split("/")[0] not in ("infra", "lib", "features", "interface"):
        raise ValueError("hedef 'katman/paket' olmalı (ör. features/billing)")
    if key.startswith("lib/") and key in p.idx.by_path:
        return lib_anchor(p, key, concept, files)
    lines = [f"{key}  {p.purpose(key)}"]
    surf = p.surface(key)
    if surf:
        lines.append(f"  yüzey ({len(surf)}): " + ", ".join(surf[:25]) + (" ..." if len(surf) > 25 else ""))
    if used.get(key):
        lines.append("  kullanan: " + ", ".join(sorted(used[key])))
    if uses.get(key):
        lines.append("  kullandığı: " + ", ".join(sorted(uses[key])))
    tests = mirror_dirs(cfg, key)
    if tests:
        lines.append("  testler: " + ", ".join(tests))
    mine = [m for m in sorted(p.idx.mods.values(), key=lambda m: m.rel)
            if (m.path == key or m.path.startswith(key + "/")) and not (m.is_pkg and m.path == key)]
    cmap = concept_map(p.idx, key.split("/")[1], _max_lines(cfg)) if key.startswith("features/") else {}
    if cmap:
        folders = len({m.rel.rsplit("/", 1)[0] for m in mine})
        lines.append("  kavramlar (seviye: yalnız alttakileri import eder):")
        lines += ["  " + x for x in concept_lines(cmap, folders)]
    if files or not cmap:
        lines.append("  dosyalar:")
        lines += [f"    {mod.rel:52} {mod.doc}" for mod in mine]
    elif not concept:
        lines.append(f"  dosyalar ({len(mine)}): nightshift layout anchor {key} --files")
    flows = [f for f in p.flows if f["feature"] == key.split("/")[1]] if key.startswith("features/") else []
    if concept:
        want = concept.replace("/", ".")
        flows = [f for f in flows if f["name"].startswith(want + ".") or f["id"] == want or f["name"] == want]
        if not flows:
            raise ValueError(f"{key}: '{concept}' kavramında akış yok")
        lines = [f"{key}  {concept}: {len(flows)} akış"]
    elif len(flows) > FLOW_CAP:
        groups: dict[str, list[str]] = {}
        for f in flows:
            groups.setdefault(f["name"].rsplit(".", 1)[0], []).append(f["key"])
        lines.append(f"  akışlar ({len(flows)}); ayrıntı: nightshift layout anchor {key} <kavram>")
        for name, ids in groups.items():
            lines.append(f"    {name:20} {', '.join(ids)}")
        return lines
    for f in flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        d = p.derive(f)
        try:
            ok, detail = p.entry_status(f)
        except (KeyError, AttributeError):
            ok, detail = False, ""
        lines.append(f"  akış {f['id']}")
        lines.append(f"    giriş   {detail if ok else str(spec.get('entry')) + '  (kodda yok)'}")
        lines.append(f"    servis  {spec.get('service')}  {d['service'] or '(kodda yok)'}")
        lines.append(f"    adımlar " + " → ".join(d["deps"] or [s.get('uses', '?') + '?' for s in spec.get('steps') or [] if isinstance(s, dict)]))
        for name, oc in (spec.get("outcomes") or {}).items():
            if not isinstance(oc, dict):
                continue
            hit = p.test_hit(f, str(oc.get("test")))
            where = f"{hit[0]}:{hit[2]}" if hit else "(test yok)"
            what = oc.get("error") or oc.get("returns") or ""
            lines.append(f"    {name:12} {what:28} {oc.get('test')}  {where}")
    return lines


def lib_anchor(p: Project, key: str, stage: str | None = None, files: bool = False) -> list[str]:
    """lib paketinin tek ekranlık özeti: tür, saflık, cephe, portlar, aşamalar (ya da konu modülleri), kullananlar.
    stage verilirse yalnız o aşamanın modülleri."""
    lm, idx = libmap(), p.idx
    mine = [m for m in sorted(idx.mods.values(), key=lambda m: m.rel) if m.path.startswith(key + "/")]
    if stage:
        base = f"{key}/{stage.strip('/')}"
        rows = [m for m in mine if m.path == base or m.path.startswith(base + "/")]
        if not rows:
            raise ValueError(f"{key}: '{stage}' aşaması ya da modülü yok (olanlar: {', '.join(lm.stages(idx, key) or lm.helpers(idx, key))})")
        out = [f"{key}  {stage}: {len(rows)} modül"]
        out += [f"    {m.rel:52} {code_lines(m.text, m.tree):>4}  {m.doc}" for m in rows]
        return out
    pur = lm.purity(idx, key)
    out = [f"{key}  {p.purpose(key)} · {lm.kind(idx, key)} · {pur['state']}"]
    surf = lm.surface(idx, key)
    for name in surf["facade"]:
        path, sym = idx.resolve(key, name)
        mod = idx.by_path.get(path)
        cls = mod.classes.get(sym) if mod and sym else None
        init = next((f for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == "__init__"), None) if cls else None
        args = ", ".join(a.arg for a in init.args.args[1:] + init.args.kwonlyargs) if init else ""
        out.append(f"  cephe: {name}({args})")
    if surf["functions"]:
        out.append(f"  kararlar ({len(surf['functions'])}): " + ", ".join(surf["functions"][:12]) + (" ..." if len(surf["functions"]) > 12 else ""))
    ports = lm.ports(idx, key)
    for i, (name, v) in enumerate(sorted(ports.items())):
        impl = ", ".join(x.rsplit(":", 1)[-1] + (f" ({pkg_key(x.split(':')[0][:-3]) or ''})" if x != "bilinmiyor" else "") for x in v["implemented_by"])
        out.append(f"  {'portlar: ' if i == 0 else '         '}{name} ← {impl}" + (f" · test: {', '.join(v['test_double'])}" if v["test_double"] else ""))
    for e in pur["exceptions"]:
        out.append(f"  istisna: {e}")
    if pur.get("violations"):
        out.append("  saflık ihlali (L1): " + ", ".join(pur["violations"]))
    smap = lm.stage_map(idx, am_self(), key)
    if "stages" in smap:
        s = smap["stages"]
        cyc = "; ".join(" ↔ ".join(c) for c in s["cycles"]) or "döngü yok"
        out.append(f"  aşamalar (seviye: yalnız alttakileri kullanır): {len(s['items'])} aşama · {cyc}")
        out += [f"    {i:>2}  " + " · ".join(row) for i, row in enumerate(s["levels"])]
        if s.get("facade"):
            out.append(f"  cephe: {s['facade']['lines']} kod satırı" + (f" · kapıyı atlıyor: {', '.join(s['facade']['reaches_inside'])}" if s["facade"]["reaches_inside"] else ""))
    else:
        s = smap["modules"]
        out.append(f"  konu modülleri: " + " · ".join(f"{n} ({v['lines']})" for n, v in s["items"].items())
                   + (" · döngü: " + "; ".join(" ↔ ".join(c) for c in s["cycles"]) if s["cycles"] else ""))
    _, used = p.graph()
    if used.get(key):
        out.append("  kullanan: " + ", ".join(sorted(used[key])))
    if files:
        out.append("  dosyalar:")
        out += [f"    {m.rel:52} {m.doc}" for m in mine]
    else:
        out.append(f"  ayrıntı: nightshift layout anchor {key} <aşama> · dosyalar ({len(mine)}): --files")
    return out


def am_self():
    """libmap'in kullandığı archmap fonksiyonları (modül sys.modules'a kaydedilmeden yüklenir)."""
    from types import SimpleNamespace
    return SimpleNamespace(_type_only=_type_only, _internal_edges=_internal_edges, _sccs=_sccs, _cycle_path=_cycle_path,
                           code_lines=code_lines, pkg_key=pkg_key)


FLOW_PARTS = ("intent", "entry", "steps", "outcomes")


def _flat(v) -> str:
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def flow_view(p: Project, ident: str, part: str | None = None) -> list[str]:
    """Tek akış, dosyayı açmadan: niyet, giriş (kodda nerede), servis, adımlar, dallar ve testleri (dosya:satır).
    part verilirse yalnız o bölüm. Kimlik tam değilse sonu ya da başı eşleşen tek akış alınır; birden çoksa adaylar."""
    f = p.flow(ident)
    if f is None:
        feature = any(x["feature"] == ident for x in p.flows)
        group = [x for x in p.flows if ident in (x["id"].rsplit(".", 1)[0], x["id"].rsplit(".", 1)[0].split(".", 1)[-1])]
        group = [x for x in group if not (feature and x["feature"] == ident)]   # düz feature'ın kendi dosyası: anchor
        short = [x for x in p.flows if x["id"].endswith("." + ident) and x not in group]
        if feature and not group and not short:
            raise ValueError(f"{ident} bir feature: dosyaları ve akışları için nightshift layout anchor features/{ident}")
        if group and not short and not feature:   # bir dosyanın (kavramın) adı verildi: içindeki akışlar
            files = sorted({x["file"] for x in group})
            return [f"{', '.join(files)}: {len(group)} akış; tekini: nightshift layout flow <kimlik>"] + \
                   [f"  {x['id']}" for x in group]
        if len(short) == 1 and not group and not feature:
            f = short[0]
        else:
            cands = short + group if (short or group) else [x for x in p.flows if x["id"].startswith(ident + ".")]
            if len(cands) == 1 and not feature:
                f = cands[0]
            else:
                near = ", ".join(x["id"] for x in cands[:12]) + (" ..." if len(cands) > 12 else "")
                hint = f"; features/{ident} için: nightshift layout anchor features/{ident}" if feature else ""
                raise ValueError(f"akış yok: {ident}" + (f"; adaylar: {near}" if cands else
                                 "; ad biliyorsan: nightshift layout find <ad>, liste: nightshift layout anchor features/<feature>") + hint)
    spec = f["spec"] if isinstance(f["spec"], dict) else {}
    try:
        text = (p.cfg.project / f["file"]).read_text(encoding="utf-8").splitlines()
        line = next((n for n, s in enumerate(text, 1) if (m := _TOP_KEY.match(s)) and m.group(2) == f["key"]), 0)
    except OSError:
        line = 0
    out = [f"akış {f['id']}  ({f['file']}{':' + str(line) if line else ''}; değiştirmek için bu dosya)"]
    if isinstance(spec.get("summary"), str) and not part:
        out.append(f"  özet    {spec['summary']}")
    bad = schema_problems(p.cfg, f)
    if bad:
        out.append("  tanım geçersiz: " + "; ".join(bad))
    want = (part,) if part else FLOW_PARTS
    if "intent" in want:
        it = spec.get("intent") if isinstance(spec.get("intent"), dict) else {}
        if it:
            out += [f"  niyet   {k}: {v}" for k, v in it.items()]
        elif part:
            out.append("  niyet   (yazılmamış)")
    if "entry" in want:
        try:
            ok, detail = p.entry_status(f) if spec else (False, "")
        except (KeyError, AttributeError, TypeError):
            ok, detail = False, ""
        d = p.derive(f) if spec else {"service": None}
        out.append(f"  giriş   {detail or spec.get('entry')}" + ("" if ok else "  (kodda yok)" if ok is False else ""))
        out.append(f"  servis  {spec.get('service')}  {d['service'] or '(kodda yok)'}")
    if "steps" in want:
        raw = spec.get("steps")
        steps = [s for s in raw if isinstance(s, dict)] if isinstance(raw, list) else []
        out.append(f"  adımlar ({len(steps)})" if steps else "  adımlar (yok: servis başka pakete gitmiyor)")
        for i, s in enumerate(steps, 1):
            if isinstance(s.get("do"), str):   # insan cümlesi önce, teknik satır altında
                out.append(f"    {i:2}. {s['do']}")
                out.append("        " + "  ".join(f"{k}: {_flat(s[k])}" for k in STEP_KEYS if k in s and k != "do"))
            else:
                out.append(f"    {i:2}. " + "  ".join(f"{k}: {_flat(s[k])}" for k in STEP_KEYS if k in s))
    if "outcomes" in want:
        out.append("  dallar")
        raw = spec.get("outcomes")
        ocs = {str(n): oc for n, oc in raw.items() if isinstance(oc, dict)} if isinstance(raw, dict) else {}
        width = max((len(str(n)) for n in ocs), default=0)
        for name, oc in ocs.items():
            test = str(oc.get("test"))
            hit = p.test_hit(f, test)
            where = f"test {test}  {hit[0]}:{hit[2]}" if hit else \
                "testi yazılmamış" if test in ("eksik", "TODO", "None") else f"test {test}  (testlerde yok)"
            what = f"hata {oc['error']}" if oc.get("error") else f"döner {oc['returns']}" if oc.get("returns") else ""
            extra = "  ".join(f"{k}: {_flat(oc[k])}" for k in oc if k not in ("error", "returns", "test", "summary"))
            out.append(f"    {name:{width}}  {what:30} {where}" + (f"  {extra}" if extra else ""))
            if isinstance(oc.get("summary"), str):
                out.append(f"    {'':{width}}  {oc['summary']}")
    return out


# ── Girişler: dışarı açılan her şey (HTTP, CLI, iş, zamanlanmış iş) ve ardındaki servis metotları ────────────
def _follow_depends(idx: "Index", mod: "Module", fn, ol: "Outline", depth: int = 0, seen: set | None = None) -> None:
    """Ucun parametrelerindeki Depends(f) fonksiyonlarını (başka modülde de olsa, ör. interface/http/deps.py) ve onların
    Depends'lerini yürür; servis çağrıları ucun hedefi sayılır. Yönlendirici ve süsleyici dependencies= koruyucudur, yürünmez."""
    seen = set() if seen is None else seen
    if depth > 3:
        return
    args = fn.args.args + fn.args.kwonlyargs
    names = [n for a in args for n in _depends_names(a.annotation)]
    names += [n for d in [*fn.args.defaults, *[k for k in fn.args.kw_defaults if k is not None]] for n in _depends_names(d)]
    for name in dict.fromkeys(names):
        hit = idx.lookup(mod, name)
        if hit is None:
            continue
        dmod, node = idx.definition(*hit)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or (dmod.path, node.name) in seen:
            continue
        seen.add((dmod.path, node.name))
        ol.walk_function(dmod, node, None)
        _follow_depends(idx, dmod, node, ol, depth + 1, seen)


def _depends_names(node) -> list[str]:
    """Bir ifadedeki Depends(f) / Security(f) çağrılarının f adları."""
    out = []
    for c in ast.walk(node) if node is not None else ():
        if isinstance(c, ast.Call) and isinstance(c.func, (ast.Name, ast.Attribute)) and \
                (c.func.id if isinstance(c.func, ast.Name) else c.func.attr) in ("Depends", "Security") and c.args:
            f = c.args[0]
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name:
                out.append(name)
    return out


def _alias_depends(idx: "Index", mod: "Module", name: str, depth: int = 0) -> list[str]:
    """X = Annotated[T, Depends(f)] takma adının f'i (başka modülde tanımlı olabilir)."""
    if depth > 3:
        return []
    for n in mod.tree.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and any(
                isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
            return _depends_names(n.value)
    hit = idx.lookup(mod, name)
    if hit and hit[1]:
        d_mod = idx.by_path.get(hit[0])
        if d_mod is not None and d_mod is not mod:
            return _alias_depends(idx, d_mod, hit[1], depth + 1)
    return []


def _guards(idx: "Index", mod: "Module", fn, dec) -> list[str]:
    """Bir ucun bağımlılık koruyucuları: parametre tipleri, varsayılanlar, süsleyici ve yönlendirici dependencies=."""
    out: list[str] = []
    args = fn.args.args + fn.args.kwonlyargs
    defaults = list(fn.args.defaults) + [d for d in fn.args.kw_defaults if d is not None]
    for a in args:
        ann = a.annotation
        out += _depends_names(ann)
        if isinstance(ann, ast.Name):
            out += _alias_depends(idx, mod, ann.id)
    for d in defaults:
        out += _depends_names(d)
    for kw in dec.keywords:
        if kw.arg == "dependencies":
            out += _depends_names(kw.value)
    router = dec.func.value.id if isinstance(dec.func.value, ast.Name) else None
    for n in mod.tree.body:
        if router and isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == router for t in n.targets) \
                and isinstance(n.value, ast.Call):
            for kw in n.value.keywords:
                if kw.arg == "dependencies":
                    out += _depends_names(kw.value)
    return list(dict.fromkeys(out))


def _targets(p: "Project", mod: "Module", fn, cls=None) -> dict[str, str]:
    """Fonksiyonun çağırdığı Sınıf.metot'lar -> tanım modülü."""
    ol = Outline(p.idx, "")
    ol.targets, ol.where = set(), {}
    ol.walk_function(mod, fn, cls)
    return dict(ol.where)


def cli_entries(p: "Project") -> list[dict]:
    """argparse (add_parser + set_defaults(handler=f)) ve click/typer (@x.command) komutları."""
    out = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("interface/"):
            continue
        funcs = {f.name: f for f in mod.tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for fn in funcs.values():
            for dec in fn.decorator_list:  # @app.command("ad") / @click.command()
                call = dec if isinstance(dec, ast.Call) else None
                attr = (call.func if call else dec)
                if isinstance(attr, ast.Attribute) and attr.attr == "command":
                    name = call.args[0].value if call and call.args and isinstance(call.args[0], ast.Constant) else fn.name.replace("_", "-")
                    out.append({"kind": "cli", "name": str(name), "file": mod.rel, "line": fn.lineno, "func": fn.name,
                                "where": _targets(p, mod, fn)})
            parsers: dict[str, tuple[str | None, str]] = {}   # değişken -> (üst değişken, komut adı)
            subs: dict[str, str | None] = {}                  # add_subparsers değişkeni -> sahibi parser değişkeni
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call):
                    f = n.value.func
                    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                        if f.attr == "add_parser" and n.value.args and isinstance(n.value.args[0], ast.Constant):
                            parsers[n.targets[0].id] = (f.value.id, str(n.value.args[0].value))
                        elif f.attr == "add_subparsers":
                            subs[n.targets[0].id] = f.value.id
            for n in ast.walk(fn):
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "set_defaults"
                        and isinstance(n.func.value, ast.Name) and n.func.value.id in parsers):
                    continue
                handler = next((k.value for k in n.keywords if k.arg in ("handler", "func", "run")), None)
                hname = handler.id if isinstance(handler, ast.Name) else None
                if hname not in funcs:
                    continue
                words, var = [], n.func.value.id
                for _ in range(6):
                    if var not in parsers:
                        break
                    parent, word = parsers[var]
                    words.insert(0, word)
                    var = subs.get(parent, parent)
                out.append({"kind": "cli", "name": " ".join(words), "file": mod.rel, "line": funcs[hname].lineno,
                            "func": hname, "where": _targets(p, mod, funcs[hname])})
    return out


def worker_entries(p: "Project") -> list[dict]:
    """worker/ kayıtları: Kind(name="x", run=r.run) ve Schedule("x", aralık, r.metot) biçimleri; standart KINDS/SCHEDULES
    tabloları ayrıca table_hit ile okunur. Adı dizge, hedefi Sınıf.metot olan her kayıt bir giriştir."""
    cache = p.__dict__.get("_worker_entries")
    if cache is not None:
        return cache
    out = []
    feats = set(p.cfg.inventory.get("features", []))
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("worker/"):
            continue
        for n in mod.tree.body:  # standart tablo: KINDS = {"ad": lambda c, r: c.<feature>.<metot>(r)}
            if not (isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Dict)):
                continue
            table = next((t.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)), "")
            kind = "schedule" if re.search(r"schedul|cron", table, re.I) else "job"
            for k, v in zip(n.value.keys, n.value.values):
                if not (isinstance(k, ast.Constant) and isinstance(k.value, str)) or v is None:
                    continue
                for c in ast.walk(v):
                    chain = _chain(c.func) if isinstance(c, ast.Call) else None
                    feat = next((x for x in (chain or [])[:-1] if x in feats), None)
                    if not feat:
                        continue
                    hit = find_service_method(p.idx, feat, chain[-1])
                    if hit:
                        out.append({"kind": kind, "name": k.value, "file": mod.rel, "line": k.lineno, "func": table,
                                    "where": {hit[1]: hit[0]}})
                        break
        for fn in [n for n in ast.walk(mod.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            ol = Outline(p.idx, "")
            fields, local = ol.scope(mod, fn, None)
            for c in ast.walk(fn):
                if not isinstance(c, ast.Call):
                    continue
                cname = c.func.id if isinstance(c.func, ast.Name) else c.func.attr if isinstance(c.func, ast.Attribute) else ""
                if not cname[:1].isupper():
                    continue
                kw = {k.arg: k.value for k in c.keywords if k.arg}
                label = kw.get("name") or (c.args[0] if c.args else None)
                if not (isinstance(label, ast.Constant) and isinstance(label.value, str)):
                    continue
                refs = ([kw["run"]] if "run" in kw else []) + [v for v in [*c.args[1:], *kw.values()] if isinstance(v, ast.Attribute)]
                for ref in refs:
                    t = ol._callee(mod, ref, fields, local)
                    if t and t[1] and "." in t[1]:
                        kind = "schedule" if re.search(r"schedul|cron|periodic", cname, re.I) else "job"
                        out.append({"kind": kind, "name": label.value, "file": mod.rel, "line": c.lineno,
                                    "func": cname, "where": {t[1]: t[0]}})
                        break
    p.__dict__["_worker_entries"] = out
    return out


def unit_entries(p: "Project") -> list[dict]:
    """Standart giriş yüzeylerinin tabloları (EVENTS, CHANNELS, TOOLS, TOPICS, COMMANDS): {"ad": lambda c, x: c.<feature>.<metot>(...)}."""
    out = []
    feats = set(p.cfg.inventory.get("features", []))
    for d, u in (p.cfg.units or {}).items():
        if not u.get("table") or not u.get("handlers") or u.get("kind") in (None, "http", "job", "schedule"):
            continue
        for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
            if not mod.path.startswith(f"{d}/{u['handlers']}/") or mod.is_pkg:
                continue
            provider = mod.path.rsplit("/", 1)[1]
            for n in mod.tree.body:
                if not (isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Dict) and any(
                        isinstance(t, ast.Name) and t.id == u["table"] for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if not (isinstance(k, ast.Constant) and isinstance(k.value, str)) or v is None:
                        continue
                    for c in ast.walk(v):
                        chain = _chain(c.func) if isinstance(c, ast.Call) else None
                        feat = next((x for x in (chain or [])[:-1] if x in feats), None)
                        hit = find_service_method(p.idx, feat, chain[-1]) if feat else None
                        if hit:
                            name = f"{provider} {k.value}" if u.get("named") == "provider" else k.value
                            out.append({"kind": u["kind"], "name": name, "file": mod.rel, "line": k.lineno,
                                        "func": u["table"], "where": {hit[1]: hit[0]}})
                            break
    return out


def find_service_method(idx: "Index", feature: str, meth: str) -> tuple[str, str] | None:
    """Feature'da bu adlı metodu olan tek sınıf (önce *Service): (modül, Sınıf.metot)."""
    hits = [(m.path, f"{c.name}.{meth}") for m in idx.mods.values()
            if m.path == f"features/{feature}" or m.path.startswith(f"features/{feature}/")
            for c in m.classes.values() if any(isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == meth for f in c.body)]
    hits = sorted(set(hits))
    svc = [h for h in hits if h[1].split(".")[0].endswith("Service")]
    return (svc or hits)[0] if len(svc or hits) == 1 else None


def entries(p: "Project") -> list[dict]:
    """Projenin bütün girişleri tek listede: {kind, name, file, line, func, where{Sınıf.metot: modül}, guards?}."""
    cache = p.__dict__.get("_entries")
    if cache is not None:
        return cache
    out = [{"kind": "http", "name": f"{r['method']} {(r['prefix'] or '') + r['path']}", "file": r["file"], "line": r["line"],
            "func": r.get("func", ""), "where": r.get("where", {}), "guards": r.get("guards", [])} for r in p.routes]
    out += cli_entries(p) + worker_entries(p) + unit_entries(p)
    p.__dict__["_entries"] = out
    return out


def entry_feature(e: dict) -> dict[str, str]:
    """Girişin hedeflerinden feature'dakiler: Sınıf.metot -> feature."""
    out = {}
    for name, path in e["where"].items():
        parts = path.split("/")
        if parts[0] == "features" and len(parts) >= 2:
            out[name] = parts[1]
    return out


WRITE_VERBS = ("add", "create", "insert", "save", "update", "delete", "remove", "upsert", "put", "set", "mark",
               "record", "store", "append", "write", "bump", "increment", "touch", "revoke", "replace", "clear", "purge")


def _do_text(dep: str, calls: list[str]) -> str:
    calls = [c for c in calls if "." in c and not c.rpartition(".")[2][:1].isupper()] or calls   # kurucu değil, çağrılan metot
    if calls:
        return ", ".join(calls[:2]) + (f" (+{len(calls) - 2})" if len(calls) > 2 else "")
    layer, _, rest = dep.partition("/")
    return f"{rest} kullan"


def _concept(mod: "Module", feature: str) -> list[str]:
    parts = mod.path.split("/")[2:]
    return parts if mod.is_pkg else parts[:-1]


def draft(p: Project, feature: str) -> str:
    """Taslağın tek metin hâli (ekrana basmak için): dosya başına bölüm."""
    files = draft_files(p, feature)
    if not files:
        return f"# {feature.removeprefix('features/')}: taslak çıkacak yeni giriş yok\n"
    return "\n".join(f"# ═══ {rel}\n{text}" for rel, text in files.items())


def draft_files(p: Project, feature: str) -> dict[str, str]:
    """Akış taslağı, kavram dosyası başına: {arch/flows/<feature>/<kavram yolu>.yaml: metin}.
    Akış taslağı, girişten aşağı: her giriş (HTTP, CLI, iş, zamanlanmış iş) -> bu feature'da çağırdığı servis metodu ->
    adımlar (çağrılan Sınıf.metot ve veri) -> dallar (dönen değer, yazılan veri, hata kodları) -> tahmini testler.
    Girişi olmayan metot akış değildir (başka akışın adımıdır); başlıkta sayılır. İnsan gözden geçirir."""
    feature = feature.removeprefix("features/")
    if feature not in p.cfg.inventory.get("features", []):
        raise ValueError(f"feature envanterde yok: {feature}")
    known = {(str(f["spec"].get("entry")), str(f["spec"].get("service"))) for f in p.flows if isinstance(f["spec"], dict)}
    usable = _branch_tests(p.tests)
    tests = {name: hits for name, hits in usable.items() if any(f"/features/{feature}/" in "/" + h[0] for h in hits)}
    if _mapped(p.cfg):  # testler aynalı değil: feature'ın gerçek modüllerini import eden test dosyaları
        tests = {name: hits for name, hits in usable.items() if any(_tests_feature(p, h[0], feature) for h in hits)}
    words = _test_words(p, tests)
    values = _code_values(p.idx, feature)
    own = owners(p.cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feature, "shared")}
    blocks: dict[str, list[str]] = {}   # kavram yolu + kısa ad (noktalı) -> satırlar
    served: set[str] = set()
    assigned: dict[str, str] = {}   # test -> akış anahtarı (aynı test iki akışa verilmez)
    for e in entries(p):
        for service, feat in entry_feature(e).items():
            if feat != feature:
                continue
            served.add(service)
            entry = e["name"] if e["kind"] == "http" else f"{e['kind']} {e['name']}"
            if (entry, service) in known:
                continue
            home = p.idx.by_path.get(e["where"].get(service, ""))
            mod, cls, fn = find_method(p.idx, feature, service, _concept(home, feature) if home else None)
            if fn is None:
                continue
            concept = _concept(mod, feature)
            where = concept or [feature]
            short, n = fn.name, 2
            while ".".join([*where, short]) in blocks:
                short, n = f"{fn.name}_{n}", n + 1
            key = ".".join([*where, short])
            ol = Outline(p.idx, feature)
            ol.walk_function(mod, fn, cls)
            near = tests
            if concept:  # önce servisin kendi alt kavramının aynası
                mark = "/" + "/".join(["features", feature, *concept]) + "/"
                near = {t: h for t, h in tests.items() if any(mark in "/" + x[0] for x in h)} or tests
            by_path = _path_tests(p, entry) if e["kind"] == "http" else {}
            blocks[key] = _draft_flow(p, near, words, values, ol, fn, short, entry, service, mine, assigned, by_path)
    skipped = sorted(f"{c.name}.{f.name}" for mod in p.idx.mods.values()
                     if mod.path == f"features/{feature}" or mod.path.startswith(f"features/{feature}/")
                     for c in mod.classes.values() if c.name.endswith(("Service", "Runner"))
                     for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and not f.name.startswith("_") and f"{c.name}.{f.name}" not in served)
    if not blocks:
        return {}
    by_file: dict[str, list[str]] = {}
    for key in sorted(blocks):
        by_file.setdefault(flow_file_of(f"{feature}.{key}"), []).append(key)
    out = {}
    for rel, keys in by_file.items():
        missing = sum(line.count("test: TODO") for k in keys for line in blocks[k])
        lines = [f"# {feature}/{rel[len(FLOWS_DIR) + len(feature) + 2:-5]}: {len(keys)} akış (her biri bir girişten), "
                 f"testi bulunamayan dal: {missing}",
                 "# writes: depo metodunun adından tahmin (add/create/update/delete...); returns: servis imzasından."]
        if rel == next(iter(by_file)):
            lines.append(f"# girişsiz servis metodu (akış değil, başka akışların adımı): {len(skipped)}"
                         + (f" — {', '.join(skipped[:8])}{' …' if len(skipped) > 8 else ''}" if skipped else ""))
        for k in keys:
            lines += [""] + blocks[k]
        out[rel] = "\n".join(lines) + "\n"
    return out


def _all_test_words(p: Project) -> dict[str, set[str]]:
    cache = p.__dict__.get("_all_test_words")
    if cache is None:
        cache = p.__dict__["_all_test_words"] = _test_words(p, p.tests)
    return cache


def _path_tests(p: Project, entry: str) -> dict[str, set[str]]:
    """Gövdesinde bu ucun yolu geçen testler (f-string değişkenleri ve yol parametreleri joker) -> sözcükleri."""
    method, _, path = entry.partition(" ")
    route = [x for x in path.split("/") if x]
    out = {}
    usable = _branch_tests(p.tests)
    for name, ws in _all_test_words(p).items():
        if name not in usable:
            continue
        for w in ws:
            if not w.startswith("/"):
                continue
            seg = [x for x in w.split("?")[0].split("/") if x]
            if len(seg) == len(route) and all(a == b or a.startswith("{") or b.startswith("{") for a, b in zip(route, seg)):
                out[name] = ws
                break
    return out


NEGATIVE = re.compile(r"(^|_)(rejects?|rejected|errors?|fails?|failed|invalid|denied|denies|forbidden|unauthori[sz]ed|conflicts?|"
                      r"missing|not_found|unknown|raises|refuses?|blocked|expired|too_|"
                      r"flood(ed|s)?|throttled?|rate_limit(ed)?|limited|locked|exceed(s|ed)?|[45]\d\d)(_|$)")

# Çalışan sunucu ya da yük isteyen test grupları: akış dalının testi olamaz (olağan koşuda çalışmazlar).
LIVE_GROUPS = {"smoke", "load", "perf", "performance", "bench", "benchmark", "stress"}


def _branch_tests(tests: dict) -> dict:
    """Dal testi adayı olabilecek testler: canlı ortam isteyen gruplardaki dosyalar düşer."""
    out = {}
    for name, hits in tests.items():
        keep = [h for h in hits if not (set(str(h[0]).split("/")[:-1]) & LIVE_GROUPS)]
        if keep:
            out[name] = keep
    return out


SILENT = re.compile(r"(^|_)(skips?|skipped|ignores?|noop|nothing|without|already|existing|unchanged|idempotent|again|twice)(_|$)")


def _pick(names: list[str], meth: str) -> tuple[str, str]:
    """Adaylardan tek test: tekse o; değilse adı metodu söyleyen tek aday; yoksa eksik + ipucu."""
    if len(names) == 1:
        return names[0], ""
    narrow = [n for n in names if f"_{meth}" in n]
    if len(narrow) == 1:
        return narrow[0], ""
    return "TODO", ", ".join(sorted(names)[:4])


def _draft_flow(p, tests, words, values, ol, fn, key, entry, service, mine, assigned, by_path=None) -> list[str]:
    """Tek akış bloğu: giriş, servis, adımlar ve dallar (tahmini testlerle)."""
    meth = fn.name
    mod, cls, _ = find_method(p.idx, ol.feature, service)
    rows = Steps(p.idx, ol.feature).run(mod, fn, cls)
    writes = []
    for r in rows:
        data = str(r.get("uses", "")).partition(":")[2]
        if data and (mine is None or data in mine) and any(
                c.strip().rpartition(".")[2].split("_")[0] in WRITE_VERBS for c in str(r.get("call", "")).split(",")):
            r["writes"] = [data]
            writes.append(data)
    writes = list(dict.fromkeys(writes))
    lines = [f"{key}:", f"  entry: {entry}", f"  service: {service}"]
    doc = _doc(fn)
    if doc:
        lines.append(f"  # {doc}")
    lines += ["  steps:", *[f"    - {step_text(r)}" for r in rows]] if rows else ["  steps: []"]
    ret = ast.unparse(fn.returns) if fn.returns is not None else ""
    ret = "" if ret in ("None", "'None'") else ret
    lines.append("  outcomes:")
    code_words = {w for c in ol.codes for w in (c, c.lower(), values.get(c)) if w}
    branch = {}
    by_path = {t: w for t, w in (by_path or {}).items() if t not in assigned}
    for code in ol.codes:
        test, hint = _guess_test(tests, meth, code, set(assigned), words=words, value=values.get(code))
        if test == "TODO" and by_path:  # uç yolunu çağıran ve bu hata kodunu söyleyen test
            marks = {code, code.lower(), values.get(code)} - {None}
            test, more = _pick([t for t, w in by_path.items() if w & marks], meth)
            hint = more or hint
        branch[code] = (test, hint)
    taken = set(assigned) | {v[0] for v in branch.values() if v[0] != "TODO"} | \
        {t for t in tests if words.get(t, set()) & code_words}   # hata kodu geçen test ok dalının testi olamaz
    taken |= {t for t in set(tests) | set(by_path) if NEGATIVE.search(t)}   # adı hata söyleyen test ok dalının testi değil
    ok = _guess_test(tests, meth, None, taken, words=words)
    if ok[0] == "TODO" and by_path:  # uç yolunu çağıran ve hiçbir hata kodu söylemeyen test
        ok = _pick([t for t, w in by_path.items() if t not in taken and not (w & code_words)], meth)
    if ok[0] == "TODO" and ok[1]:  # birden çok olumlu aday: hepsi ok davranışını sınar; ilki yazılır, diğerleri not olur
        names = sorted(ok[1].split(", "), key=lambda n: bool(SILENT.search(n)))   # sessiz dal adayları sona
        ok = (names[0], "diğer ok adayları: " + ", ".join(names[1:]) if names[1:] else "")
    for bname, code, (test, hint) in [("ok", None, ok), *[(c.lower(), c, branch[c]) for c in ol.codes]]:
        if test != "TODO":
            assigned[test] = key
        if hint:
            lines.append(f"    # {hint} (biri sessiz dal olabilir: returns ile ayrı yaz)" if bname == "ok" and hint.startswith("diğer")
                         else f"    # {bname} test adayları: {hint}" + (" (birden çoksa biri büyük olasılıkla sessiz dal: returns ile ayrı yaz)" if bname == "ok" else ""))
        parts = []
        if code:
            parts.append(f"error: {code}")
        if bname == "ok" and ret:
            parts.append(f"returns: {json.dumps(ret)}")
        if bname == "ok" and writes:
            parts.append(f"writes: [{', '.join(writes)}]")
        parts.append(f"test: {test}")
        lines.append(f"    {bname}: {{{', '.join(parts)}}}")
    return lines


def _tests_feature(p: Project, rel: str, feature: str) -> bool:
    cache = p.__dict__.setdefault("_test_imports", {})
    if rel not in cache:
        try:
            tree = ast.parse((p.cfg.project / rel).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            tree = None
        mods = set()
        for n in ast.walk(tree) if tree else ():
            if isinstance(n, ast.ImportFrom) and n.module and not n.level:
                mods.add(n.module)
            elif isinstance(n, ast.Import):
                mods |= {a.name for a in n.names}
        pkg = p.cfg.pkgname
        cache[rel] = {_module(p.cfg, "/".join(m.split(".")[1:])) for m in mods if m.split(".")[0] == pkg}
    return any(m == f"features/{feature}" or m.startswith(f"features/{feature}/") for m in cache[rel])


def _guess_entry(p: Project, meth: str, others: list[str], cls: str = "") -> str:
    hits = [r for r in p.routes if f"{cls}.{meth}" in r["targets"] or not r["targets_known"] and meth in r["calls"]]
    if len(hits) == 1:
        r = hits[0]
        return f"{r['method']} {(r['prefix'] or '') + r['path']}"
    for mod in p.idx.mods.values():
        if mod.path == "worker/kinds":  # iş tablosu (KINDS = {anahtar: servis metodu})
            for node in (n.value for n in mod.tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and any(
                    isinstance(t, ast.Name) and t.id == "KINDS" for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))):
                if isinstance(node, ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        if isinstance(k, ast.Constant) and v is not None and any(
                                isinstance(x, ast.Attribute) and x.attr == meth for x in ast.walk(v)):
                            return f"job {k.value}"
    if hits:
        return "TODO\n  # birden çok rota: " + ", ".join(f"{r['method']} {(r['prefix'] or '') + r['path']}" for r in hits)
    return "call" if others else "TODO"


def _test_words(p: Project, tests: dict) -> dict[str, set[str]]:
    """Test adı -> gövdesindeki dizgeler ve öznitelik adları (hata kodu eşlemesi için)."""
    out: dict[str, set[str]] = {}
    files = {h[0] for hits in tests.values() for h in hits}
    for rel in files:
        try:
            tree = ast.parse((p.cfg.project / rel).read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name in tests:
                out.setdefault(fn.name, set()).update(
                    {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)} |
                    {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)})
    return out


def _code_entries(mod) -> list[tuple[str, str, str | None]]:
    """Modüldeki hata kodları: (ad, değer, tür). İki biçim: düz sabit (NOT_FOUND = "x_not_found", modülde ya da
    adı Code/ErrorCode ile biten sınıfta) ve nesne (TICKET_NOT_FOUND = ErrorCode("ticket_not_found", ErrorKind.NOT_FOUND, ...)).
    Tür, HTTP durumu türe göre tutulan projede durumu bulmak içindir."""
    out: list[tuple[str, str, str | None]] = []

    def take(stmts) -> None:
        for n in stmts:
            t = n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else n.target if isinstance(n, ast.AnnAssign) else None
            v = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) else None
            if not isinstance(t, ast.Name) or v is None:
                continue
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                out.append((t.id, v.value, None))
            elif isinstance(v, ast.Call) and v.args and isinstance(v.args[0], ast.Constant) and isinstance(v.args[0].value, str):
                kind = v.args[1] if len(v.args) > 1 else next((k.value for k in v.keywords if k.arg == "kind"), None)
                out.append((t.id, v.args[0].value, kind.attr if isinstance(kind, ast.Attribute) else None))

    for n in mod.tree.body:
        if isinstance(n, ast.ClassDef):
            if n.name.endswith("Code"):
                take(n.body)
        else:
            take([n])
    return out


def entry_errors(spec: dict) -> set[str]:
    """Girişin bağımlılığının attığı dalların hata kodları (from: entry; ör. kimlik doğrulamanın 401/403'ü)."""
    return {str(oc["error"]) for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("from") == "entry" and oc.get("error")}


def served_errors(spec: dict) -> list[str]:
    """Servisin atması beklenen hata kodları (from: entry dalı hariç)."""
    return [oc["error"] for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("error") and oc.get("from") != "entry"]


def _code_values(idx: Index, feature: str, anywhere: bool = False) -> dict[str, str]:
    """Hata kodu adı -> değeri (ör. not_found -> download_not_found). anywhere: girişin bağımlılığının kodu başka bir
    feature'ın (ör. identity) errors modülünde olabilir; önce akışın feature'ı ve core, sonra öteki feature'lar. Öteki
    feature'larda aynı ad farklı değerle birden çok kez geçerse ad belirsizdir ve alınmaz."""
    out = {}
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        for name, value, _ in _code_entries(mod) if mod else ():
            out.setdefault(name, value)
    if anywhere:
        seen: dict[str, set[str]] = {}
        for path in sorted(p for p in idx.by_path if re.fullmatch(r"features/[^/]+/errors", p)):
            for name, value, _ in _code_entries(idx.by_path[path]):
                seen.setdefault(name, set()).add(value)
        out.update({n: next(iter(v)) for n, v in seen.items() if n not in out and len(v) == 1})
    return out


def branch_values(idx: Index, feature: str, oc, cache: dict) -> dict[str, str]:
    """Dalın hata kodu adı -> değeri tablosu: from: entry dalının kodu başka feature'da olabilir."""
    key = (feature, isinstance(oc, dict) and oc.get("from") == "entry")
    if key not in cache:
        cache[key] = _code_values(idx, *key)
    return cache[key]


def _guess_test(tests: dict, meth: str, code: str | None, taken: set[str] = frozenset(),
                words: dict | None = None, value: str | None = None) -> tuple[str, str]:
    names = sorted(n for n in tests if f"_{meth}_" in f"{n}_" and n not in taken)
    if not names and words:  # adı metodu söylemiyor: gövdesi metodu çağıran testler
        names = sorted(n for n in tests if n not in taken and meth in words.get(n, set()))
    if code:
        body = [n for n in names if words and ({code, code.lower(), value} - {None}) & words.get(n, set())]
        names = body or [n for n in names if code.lower() in n or code.lower().split("_")[0] in n]
    if len(names) > 1:  # daralt: adı metotla başlayan, sonra gövdesi metodu çağıran
        for narrow in ([n for n in names if n == f"test_{meth}" or n.startswith(f"test_{meth}_")],
                       [n for n in names if words and meth in words.get(n, set())]):
            if len(narrow) == 1:
                return narrow[0], ""
            if narrow:
                names = narrow
    if len(names) == 1:
        return names[0], ""
    return "TODO", ", ".join(names[:4])


ORDER = {"lib": 1, "infra": 2, "features": 3, "servis": 4, "adım": 5, "dal": 5, "giriş": 6, "test": 7}


def plan(p: Project, target: str | None) -> list[tuple[int, str, str, str]]:
    items: dict[tuple[str, str], set[str]] = {}

    def need(kind: str, what: str, flow: str) -> None:
        items.setdefault((kind, what), set()).add(flow)

    for f in p.select(target):
        if schema_problems(p.cfg, f):
            need("servis", f"{f['file']}#{f['key']}: şema hatası, önce düzelt", f["id"])
            continue
        spec = f["spec"]
        for s in [s for s in spec["steps"] if s.get("uses")]:
            layer, pkg, detail = USES.match(s["uses"]).groups()
            if not any(r.startswith(f"{layer}/{pkg}/") or r == f"{layer}/{pkg}.py" for r in p.rels):
                need(layer, f"{layer}/{pkg} paketi yok", f["id"])
            elif detail and not any(f"{layer}/{pkg}/{d}/{detail}.py" in p.rels for d in DATA_DIRS):
                need("infra", f"{layer}/{pkg}: '{detail}' veri modülü yok", f["id"])
        d = p.derive(f)
        if d["service"] is None:
            parts = flow_file_parts(f["file"]) or (f["feature"], [f["feature"]])
            where = "/".join(["features", f["feature"], *([] if parts[1] == [f["feature"]] else parts[1])])
            need("servis", f"{spec['service']} yok ({where}/service.py; yer akış dosyasının yolundan)", f["id"])
        else:
            for u in [u for u in spec["steps"] if u.get("uses")]:
                if not present(u["uses"], d["deps"]):
                    need("adım", f"{spec['service']}: '{u.get('do') or u.get('call') or ''}' ({u['uses']}) kodda yok", f["id"])
            for e in served_errors(spec):   # from: entry dalını girişin bağımlılığı atar; çağrılan feature'dan geçen dal da atılmıştır
                if e not in d["codes"] and e not in (d.get("via") or []):
                    need("dal", f"{spec['service']}: {e} dalı kodda yok", f["id"])
        known = error_codes(p.idx, f["feature"])
        anywhere = set(_code_values(p.idx, f["feature"], anywhere=True)) if entry_errors(spec) else set()
        for oc in spec["outcomes"].values():
            if oc.get("from") == "entry" and oc.get("error") in anywhere:
                continue   # kod kimlik feature'ında ya da core'da
            if oc.get("error") and (known is None or oc["error"] not in known):
                need("servis", f"features/{f['feature']}/errors.py: {oc['error']} hata kodu yok", f["id"])
        ok, detail = p.entry_status(f)
        if ok is False:
            need("giriş", detail, f["id"])
        if p.entry_kind(str(spec.get("entry") or "")) in set(p.cfg.core.get("http_borne") or []):
            status = p.http_status() or {}
            values: dict = {}
            for oc in spec["outcomes"].values():
                if oc.get("error") and branch_values(p.idx, f["feature"], oc, values).get(str(oc["error"]), str(oc["error"])) not in status:
                    need("giriş", f"interface/http/errors.py STATUS: {oc['error']} -> HTTP durumu", f["id"])
        for name, oc in spec["outcomes"].items():
            if not p.tests.get(str(oc["test"])):
                need("test", f"{oc['test']} ({name})", f["id"])
    rows = [(ORDER.get(k, 9), k, w, ", ".join(sorted(fl))) for (k, w), fl in items.items()]
    return sorted(rows)


def changed_files(cfg, base: str) -> list[str]:
    res = subprocess.run(["git", "diff", "--name-only", "--relative", "--no-renames", base], cwd=cfg.project, capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError(f"git diff başarısız: {res.stderr.strip()}")
    extra = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=cfg.project, capture_output=True, text=True).stdout
    return sorted({*res.stdout.split(), *extra.split()})


def _signatures(idx: Index, pkg: str) -> dict[str, str]:
    mod = idx.by_path.get(pkg)
    if mod is None:
        return {}
    out = {}
    for name in mod.all or []:
        d_mod, node = idx.definition(*idx.resolve(pkg, name))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[name] = _arrow(node)
        elif isinstance(node, ast.ClassDef):
            out[name] = _class_shape(node)
        else:
            out[name] = "?"
    return out


def _class_shape(node: ast.ClassDef) -> str:
    """Sınıfın dışa görünen biçimi: genel yöntemler ve kurucu imzaları, alanlar, sınıf düzeyi adlar (Enum üyeleri; değerleri değil)."""
    meths = sorted(f"{f.name}({_arrow(f)})" for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and (not f.name.startswith("_") or f.name == "__init__"))
    fields = sorted(ast.unparse(f) for f in node.body if isinstance(f, ast.AnnAssign))
    names = sorted(t.id for f in node.body if isinstance(f, ast.Assign) for t in f.targets if isinstance(t, ast.Name))
    return "|".join(meths + fields + names)


def _arrow(f) -> str:
    return ast.unparse(f.args) + "->" + (ast.unparse(f.returns) if f.returns else "")


def base_index(cfg, base: str, pkgs: set[str]) -> Index:
    """Tabandaki yalnız verilen paketlerin dosyaları (yüzey karşılaştırması için yeter)."""
    rels = [r for r in base_rels(cfg, base) if pkg_key(r.removesuffix(".py").removesuffix("/__init__")) in pkgs]
    return Index(cfg, base_reader(cfg, base)).load(rels)


def op_signatures(idx: Index, pkg: str) -> dict[str, str]:
    """Paketin dışa açtığı işlemler tek tek (sınıfın her genel yöntemi ayrı): yeni yöntem eklemek var olanı değiştirmez.
    Kurucu ve alan değişikliği burada görünmez (sınıf bütün olarak _signatures'ta)."""
    mod = idx.by_path.get(pkg)
    nodes = [idx.definition(*idx.resolve(pkg, name))[1] for name in (mod.all or [])] if mod else []
    for m in idx.by_path.values():   # __all__ dışındaki genel sınıf ve işlevler de (depoya UnitOfWork'ten ulaşılsa da)
        if m.path == pkg or m.path.startswith(pkg + "/"):
            nodes += [n for n in [*m.classes.values(), *m.funcs.values()] if not n.name.startswith("_")]
    out = {}
    for node in nodes:
        name = getattr(node, "name", None)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[name] = _arrow(node)
        elif isinstance(node, ast.ClassDef):
            out |= {f"{name}.{f.name}": _arrow(f) for f in node.body
                    if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}
    return out


def base_reader(cfg, base: str):
    prefix = cfg.src.relative_to(cfg.project).as_posix()

    def read(rel: str) -> str:
        res = subprocess.run(["git", "show", f"{base}:./{prefix}/{_real(cfg, rel)}"], cwd=cfg.project, capture_output=True, text=True)
        if res.returncode != 0:
            raise OSError(rel)
        return res.stdout
    return read


def base_rels(cfg, base: str) -> list[str]:
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    res = subprocess.run(["git", "ls-tree", "-r", "--name-only", base, prefix + "/"], cwd=cfg.project, capture_output=True, text=True)
    reals = [line[len(prefix) + 1:] for line in res.stdout.splitlines() if line.endswith(".py")]
    if not _mapped(cfg):
        return reals
    return [x for x in (cfg.view.logical(r) for r in reals) if x]


def src_pkgs(cfg, files: list[str]) -> set[str]:
    """Kaynak kökündeki değişen dosyaların paket anahtarları (infra/x, lib/y, ...)."""
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    src_prefix = "" if src_prefix == "./" else src_prefix
    out = set()
    for f in files:
        if f.startswith(src_prefix):
            rel = f[len(src_prefix):]
            rel = (cfg.view.logical(rel) or rel) if _mapped(cfg) else rel
            if key := pkg_key(rel.removesuffix(".py")):
                out.add(key)
    return out


def impact(p: Project, files: list[str], base: str | None, behavior: bool = False) -> dict:
    """Değişikliğin seçtiği akışlar ve testler. Yüzeyi değişen paketin (ya da `behavior`: imzası aynı, davranışı değişen
    işin paketlerinin) kullanıcıları geçişli alınır: core → lib → feature zincirinde feature akışı da seçilir. Seçilen
    test dosyası bütün takımın (en az 20 dosya) yarısını geçerse bütün takım koşar."""
    cfg = p.cfg
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_pkgs: set[str] = set()
    tests: set[str] = set()
    notes: list[str] = []
    for f in files:
        if f.startswith(FLOWS_DIR + "/") and f.endswith(".yaml"):
            parts = flow_file_parts(f)
            changed_pkgs.add(f"features/{parts[0] if parts else Path(f).stem}")
        elif f.startswith(src_prefix):
            changed_pkgs |= src_pkgs(cfg, [f])
        elif f.startswith(troot) and Path(f).name.startswith("test_") and (cfg.project / f).exists():
            tests.add(f)
    uses, used = p.graph()
    surface_changed: set[str] = set()
    base_idx = base_index(cfg, base, changed_pkgs) if base else None
    for pkg in changed_pkgs:
        if base_idx is None or _signatures(base_idx, pkg) != _signatures(p.idx, pkg):
            surface_changed.add(pkg)
    if not base:
        notes.append("taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)")
    affected = set(changed_pkgs)
    todo = list(surface_changed | (changed_pkgs if behavior else set()))
    reach: set[str] = set(todo)
    while todo:   # geçişli kullanıcılar
        for user in used.get(todo.pop(), set()) - reach:
            reach.add(user)
            todo.append(user)
    affected |= reach
    touched = changed_pkgs | reach
    for pkg in affected:
        tests |= set(mirror_dirs(cfg, pkg))
    flows = []
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        targets = {str(s.get("uses", "")).split(":")[0] for s in spec.get("steps") or [] if isinstance(s, dict)}
        if f"features/{f['feature']}" in touched or targets & touched:
            flows.append(f["id"])
            for oc in (spec.get("outcomes") or {}).values():
                for h in p.test_hits(f, str(oc.get("test"))) if isinstance(oc, dict) else ():
                    tests.add(node_id(h, str(oc["test"])))
    picked = _whole_suite(cfg, _dedupe(tests), notes)
    return {"changed": sorted(changed_pkgs), "surface_changed": sorted(surface_changed),
            "affected": sorted(affected), "flows": sorted(flows), "tests": picked, "notes": notes}


def _whole_suite(cfg, picked: list[str], notes: list[str]) -> list[str]:
    """Seçim bütün takımın (en az 20 dosya) yarısından çok dosyayı kapsıyorsa bütün takım: seçimin anlamı kalmaz.
    Küçük takımda seçim olduğu gibi kalır (okunur; bütünü zaten ucuz)."""
    root = tests_root(cfg)
    every = [f.relative_to(cfg.project).as_posix() for f in root.rglob("test_*.py")] if root.is_dir() else []
    heads = {t.split("::")[0] for t in picked}
    covered = [f for f in every if f in heads or any(f.startswith(h + "/") for h in heads)]
    if len(every) < 20 or len(covered) * 2 <= len(every):
        return picked
    notes.append(f"seçim {len(covered)}/{len(every)} test dosyası: yarıdan çok, bütün takım koşar")
    return [root.relative_to(cfg.project).as_posix()]


def _dedupe(tests: set[str]) -> list[str]:
    """Klasörün kapsadığı dosya ve düğümleri ele."""
    dirs = sorted(t for t in tests if "::" not in t and not t.endswith(".py"))
    out = []
    for t in sorted(tests):
        if any(t != d and (t.startswith(d + "/")) for d in dirs):
            continue
        out.append(t)
    return out


# ── Taban listesi ve sözleşme değişiklikleri ──────────────────────────────────────────────────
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


_TOP_KEY = re.compile(r"""^(["']?)([A-Za-z_][\w.-]*)\1\s*:""")
_OLD_ID_END = r"(?!\w|\.\w)"   # kimlik burada biter: ardından harf ya da '.harf' gelmez (cümle sonu noktası serbest)


def _split_old_flows(feature: str, text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Eski tek dosyayı böl: (dosya başlığı, [(anahtar, satırlar)]). Bir anahtarın hemen üstündeki sütun-0 yorumları
    (aradaki boş satırlar dahil) o anahtara gider; içerden girintili yorum önceki bloğun parçasıdır. Dosyanın en üstünde,
    ilk anahtara boş satırla ayrılan yorum grubu başlıktır ve her yeni dosyaya yazılır. '──' ayraçları atılır."""
    lines = text.splitlines()
    keys = [(n, m.group(2)) for n, line in enumerate(lines) if (m := _TOP_KEY.match(line))]
    if not keys:
        raise ValueError(f"{FLOWS_DIR}/{feature}.yaml: akış anahtarı bulunamadı; elle taşı")
    for n, line in enumerate(lines):
        if line and not line[0].isspace() and not line.startswith("#") and not _TOP_KEY.match(line):
            raise ValueError(f"{FLOWS_DIR}/{feature}.yaml:{n + 1}: anlaşılmayan üst düzey satır; elle taşı")

    def lead_start(s: int, floor: int, cross_blank: bool) -> int:
        k = s
        while k > floor and (lines[k - 1].startswith("#") or (cross_blank and not lines[k - 1].strip())):
            k -= 1
        while k < s and not lines[k].strip():
            k += 1
        return k

    starts = [lead_start(s, keys[n - 1][0] + 1 if n else 0, n > 0) for n, (s, _) in enumerate(keys)]
    head = [x for x in lines[:starts[0]] if "──" not in x]
    while head and not head[-1].strip():
        head.pop()
    blocks = []
    for n, (s, key) in enumerate(keys):
        b = starts[n + 1] if n + 1 < len(keys) else len(lines)
        block = [x for x in lines[starts[n]:b] if "──" not in x]
        while block and not block[0].strip():
            block.pop(0)
        while block and not block[-1].strip():
            block.pop()
        blocks.append((key, block))
    return head, blocks


def migrate_flows(cfg) -> tuple[list[tuple[str, list[str]]], dict[str, str], list[str]]:
    """Eski düzen arch/flows/<feature>.yaml -> arch/flows/<feature>/<kavram>.yaml. Metin ve yorumlar korunur;
    anahtar 'kavram.ad' ise dosya <kavram>.yaml ve anahtar 'ad'; noktasız anahtar <feature>/<feature>.yaml'a gider
    (kimliği <feature>.<feature>.<ad> olur). Ara düzendeki alt klasörler (<feature>/<a>/<b>.yaml) <feature>/<a.b>.yaml
    olur; kimlikler değişmez. Önce bütün hedefler denetlenir, sonra yazılır (yarım kalmaz).
    Taban listesindeki eski yollar ve kimlikler çevrilir.
    Döner: [(eski dosya, [yeni dosyalar])], {eski kimlik: yeni kimlik} (yalnız değişenler), eski kimlik geçen dosyalar."""
    base = cfg.project / FLOWS_DIR
    plan: list[tuple[Path, dict[str, list[str]]]] = []
    renamed, paths = {}, {}
    for path in sorted(base.glob("*.yaml")) if base.is_dir() else []:
        feature = path.stem
        head, blocks = _split_old_flows(feature, path.read_text(encoding="utf-8"))
        files: dict[str, list[str]] = {}
        taken: set[tuple[str, str]] = set()
        for key, block in blocks:
            *concept, short = key.split(".")
            concept = concept or [feature]
            rel = f"{FLOWS_DIR}/{feature}/{'.'.join(concept)}.yaml"
            k = next(n for n, x in enumerate(block) if _TOP_KEY.match(x))
            m = _TOP_KEY.match(block[k])
            block[k] = short + block[k][m.end() - 1:]      # ':' ve sonrası korunur
            if (rel, short) in taken:
                raise ValueError(f"{path.relative_to(cfg.project).as_posix()}: '{key}' ve başka bir anahtar {rel} içinde "
                                 f"aynı ada ({short}) düşüyor; birini yeniden adlandır (hiçbir şey yazılmadı)")
            taken.add((rel, short))
            files.setdefault(rel, []).extend(([""] if files.get(rel) else []) + block)
            old_id, new_id = f"{feature}.{key}", f"{feature}.{'.'.join(concept)}.{short}"
            if old_id != new_id:
                renamed[old_id] = new_id
            paths[f"{path.relative_to(cfg.project).as_posix()}#{key}"] = f"{rel}#{short}"
        plan.append((path, {rel: head + ([""] if head else []) + body for rel, body in files.items()}))
    # Ara düzen (0.3.0): arch/flows/<feature>/<a>/<b>.yaml -> arch/flows/<feature>/<a.b>.yaml; içerik ve kimlik aynı.
    for path in sorted(base.glob("*/*/**/*.yaml")) if base.is_dir() else []:
        parts = path.relative_to(base).as_posix()[:-len(".yaml")].split("/")
        rel = f"{FLOWS_DIR}/{parts[0]}/{'.'.join(parts[1:])}.yaml"
        old = path.relative_to(cfg.project).as_posix()
        plan.append((path, {rel: path.read_text(encoding="utf-8").splitlines()}))
        paths[old] = rel
    targets = [rel for _, files in plan for rel in files]
    twice = sorted({rel for rel in targets if targets.count(rel) > 1})
    if twice:
        raise ValueError(f"iki eski dosya aynı yere düşüyor: {', '.join(twice)}; birini elle birleştir (hiçbir şey yazılmadı)")
    clash = sorted(rel for _, files in plan for rel in files if (cfg.project / rel).exists())
    if clash:
        raise ValueError(f"hedef dosya zaten var: {', '.join(clash)}; eski ve yeni düzen birlikte, önce birini kaldır (hiçbir şey yazılmadı)")
    moved = []
    for path, files in plan:
        for rel, body in files.items():
            dest = cfg.project / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(body).rstrip("\n") + "\n", encoding="utf-8")
        path.unlink()
        moved.append((path.relative_to(cfg.project).as_posix(), list(files)))
    for d in sorted((x for x in base.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True) if base.is_dir() else []:
        if d.parent != base and not any(d.iterdir()):
            d.rmdir()               # boşalan alt kavram klasörü
    if not moved:
        return [], {}, []
    pat = re.compile("|".join(rf"(?<![\w.]){re.escape(o)}{_OLD_ID_END}" for o in sorted(renamed, key=len, reverse=True))) \
        if renamed else None
    bl = cfg.project / BASELINE
    if bl.exists():
        rows = json.loads(bl.read_text(encoding="utf-8") or "[]")
        out = []
        for rule, where, msg in rows:
            file, sep, key = where.partition("#")
            where = paths.get(where) or (paths[file] + sep + key if file in paths else where)
            out.append((rule, where, pat.sub(lambda m: renamed[m.group(0)], msg) if pat else msg))
        bl.write_text(json.dumps(sorted(set(out)), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    refs = []
    if pat:
        for d in (cfg.project / "arch", cfg.project / ".claude" / "plan", cfg.project / ".claude" / "work"):
            for f in sorted(d.rglob("*")) if d.is_dir() else []:
                rel = f.relative_to(cfg.project).as_posix()
                derived = rel in ("arch/entries.yaml", "arch/auth.yaml", "arch/tests.yaml", "arch/runtime.yaml", BASELINE) \
                    or rel.startswith(("arch/packages/", FLOWS_DIR + "/"))
                if f.is_file() and f.suffix in (".yaml", ".md", ".json") and not derived \
                        and pat.search(f.read_text(encoding="utf-8", errors="ignore")):
                    refs.append(rel)
    return moved, renamed, refs


def write_baseline(cfg, errors: list[tuple[str, str, str]]) -> Path:
    path = cfg.project / BASELINE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted({tuple(e) for e in errors}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def flow_changes(cfg, base: str, files: list[str]) -> list[tuple[str, str, str]]:
    """Değişen akış dosyalarındaki her akış: (dosya, anahtar, tür). Tür: describe, sync, intent (eklendi/silindi dahil)."""
    af = _archfacts()
    out = []
    for f in files:
        if not (f.startswith(FLOWS_DIR + "/") and f.endswith(".yaml")):
            continue
        old_text = subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        path = cfg.project / f
        try:
            old = (cfg.parse_yaml(old_text.stdout) or {}) if old_text.returncode == 0 else {}
            new = (cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
        except ValueError:
            out.append((f, "*", "intent"))
            continue
        old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                out.append((f, key, "intent"))
            elif old[key] != new[key]:
                kind = af.change_kind(old[key], new[key])
                if kind != "intent" and af.rebound_tests(old[key], new[key]):
                    # dolu bağı çevirmek niyet düzeyindedir; yalnız bağlar değiştiyse özgül tür (test görevi plan onayıyla kapatır)
                    kind = "rebind" if af.tests_only(old[key], new[key]) else "intent"
                elif kind == "describe" and af.bound_only(old[key], new[key]):
                    kind = "bind"   # yalnız bağsız dallar teste bağlandı
                elif kind in ("sync", "describe") and newly_bound(af, old[key], new[key]):
                    kind = "mixed"   # eşitlemeyle birlikte dal bağlandı: bağlama eşitlemenin arkasına saklanmaz (katı sınıfta insana)
                out.append((f, key, kind))
    return out


_AF = None


def _archfacts():
    global _AF
    if _AF is not None:
        return _AF
    import importlib.util
    spec = importlib.util.spec_from_file_location("nightshift_archfacts", Path(__file__).with_name("archfacts.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _AF = mod
    return mod


def newly_bound(af, old, new) -> bool:
    """Bağsız bir dal (boş, eksik, TODO) bu değişiklikte teste bağlandı."""
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    return isinstance(was, dict) and isinstance(now, dict) and any(
        isinstance(oc, dict) and not af._bound(oc) and af._bound(now.get(n) or {}) for n, oc in was.items())


def contract_changes(cfg, p: Project, base: str, strict: bool = False) -> list[str]:
    """Onay gerektiren değişiklikler: akış niyeti (dal, hata kodu, giriş, test bağı, yeni paket), taban listesinin büyümesi,
    akış testinin değişmesi ya da silinmesi. Yalnız açıklama ya da adımları koda eşitleme onay istemez (inceleyici görür);
    strict (yüksek risk) her akış dosyası değişikliğinde onay ister."""
    out = []
    files = changed_files(cfg, base)
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    def test_reason(f: str, key: str, kind: str) -> str:   # hangi akış olduğu gerekçede (test görevi kendi akışında plan onayıyla kapanır)
        verb = "bağı değişti" if kind == "rebind" else "bağlandı"
        return f"akış testi {verb}: {f}::{key} ({f[len(FLOWS_DIR) + 1:-len('.yaml')].replace('/', '.')}.{key})"
    rebind = lambda f, key: test_reason(f, key, "rebind")
    changes = flow_changes(cfg, base, files)
    if strict:   # yüksek risk: her akış dosyası değişikliği onay ister; yalnız test bağları değiştiyse gerekçe bunu söyler
        for f in files:
            if not f.startswith(FLOWS_DIR + "/"):
                continue
            mine = [(key, kind) for g, key, kind in changes if g == f]
            if mine and all(kind in ("rebind", "bind") for _, kind in mine):
                out += [test_reason(f, key, kind) for key, kind in mine]
            elif mine and all(kind in ("sync", "describe") for _, kind in mine):   # hangi akışlar: plan onayı işin kendi akışlarını kapsar
                stem = f.removeprefix(f"{FLOWS_DIR}/").removesuffix(".yaml").replace("/", ".")
                ids = ", ".join(f"{stem}.{key}" for key, _ in mine)
                out.append(f"akış adımları koda eşitlendi: {f} ({ids})")
            else:
                out.append(f"akış sözleşmesi değişti: {f}")
    else:
        for f, key, kind in changes:
            if kind == "intent":
                out.append(f"akış niyeti değişti: {f} {key}")
            elif kind == "rebind":
                out.append(rebind(f, key))
    for f in files:   # dış sözleşme: *Out'tan alan çıkmaz/tip değişmez, *In'e zorunlu alan eklenmez (istemci kırılır)
        if f.startswith(src_prefix + "features/") and f.endswith("/schema.py"):
            old = subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
            now = cfg.project / f
            breaks = schema_breaks(old.stdout if old.returncode == 0 else "", now.read_text(encoding="utf-8") if now.exists() else "")
            out += [f"API sözleşmesi kırıldı: {f} {x}" for x in breaks if published(cfg, base, f, re.split(r"[ .]", x, 1)[0])]
    if BASELINE in files:
        old = subprocess.run(["git", "show", f"{base}:./{BASELINE}"], cwd=cfg.project, capture_output=True, text=True)
        key = baseline_key
        before = {key(x) for x in json.loads(old.stdout)} if old.returncode == 0 and old.stdout.strip() else set()
        grown = {key(x) for x in load_baseline(cfg)} - before
        if grown:
            out.append(f"taban listesi {len(grown)} ihlal büyüdü")
    # Tabandaki akışların sonuç testleri değişti ya da silindi mi
    old_flows: dict[str, list[str]] = {}   # akış testi adı -> onu bağlayan akış kimlikleri
    flows_at = FLOWS_DIR + "/"
    for path in subprocess.run(["git", "ls-tree", "-r", "--name-only", base, flows_at], cwd=cfg.project,
                               capture_output=True, text=True).stdout.split():
        if path.endswith(".yaml"):
            text = subprocess.run(["git", "show", f"{base}:./{path}"], cwd=cfg.project, capture_output=True, text=True).stdout
            try:
                data = cfg.parse_yaml(text) or {}
            except ValueError:
                continue
            prefix = path[len(flows_at):-len(".yaml")].replace("/", ".")
            for key, spec in data.items():
                if isinstance(spec, dict):
                    for oc in (spec.get("outcomes") or {}).values():
                        if isinstance(oc, dict) and oc.get("test"):
                            ids = old_flows.setdefault(str(oc["test"]), [])
                            if f"{prefix}.{key}" not in ids:
                                ids.append(f"{prefix}.{key}")
    if not old_flows:
        return out
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_tests = [f for f in files if f.startswith(troot) and f.endswith(".py")]
    for f in changed_tests:
        old = subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        if old.returncode != 0:
            continue
        before = _test_bodies(old.stdout)
        after = _test_bodies((cfg.project / f).read_text(encoding="utf-8")) if (cfg.project / f).exists() else {}
        for name in old_flows:
            if name in before and before[name] != after.get(name):
                out.append(f"akış testi {'silindi' if name not in after else 'değişti'}: {f}::{name} ({', '.join(old_flows[name])})")
    return out


_TYPING_LOWER = {"List": "list", "Dict": "dict", "Set": "set", "FrozenSet": "frozenset", "Tuple": "tuple", "Type": "type"}


def _type_members(node: ast.expr | None) -> list[str]:
    """Tip notunu karşılaştırılabilir biçime çevirir: birleşim üyeleri sıralı liste. Optional[X] = X | None,
    Union[..] = |, typing.List = list, tırnaklı not çözülür, Annotated[T, ..] yalnız T'dir."""
    if node is None:
        return []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return _type_members(ast.parse(node.value, mode="eval").body)
        except SyntaxError:
            return [node.value]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return sorted(set(_type_members(node.left)) | set(_type_members(node.right)))
    if isinstance(node, ast.Subscript):
        head = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", None)
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if head == "Optional":
            return sorted(set(_type_members(args[0])) | {"None"})
        if head == "Union":
            return sorted(set().union(*(_type_members(a) for a in args)))
        if head == "Annotated":
            return _type_members(args[0])
        inner = ", ".join(" | ".join(_type_members(a)) for a in args)
        return [f"{_TYPING_LOWER.get(head, head)}[{inner}]"]
    if isinstance(node, ast.Attribute):
        return [_TYPING_LOWER.get(node.attr, node.attr) if getattr(node.value, "id", "") == "typing" else ast.unparse(node)]
    if isinstance(node, ast.Name):
        return [_TYPING_LOWER.get(node.id, node.id)]
    if isinstance(node, ast.Constant) and node.value is None:
        return ["None"]
    return [ast.unparse(node)]


def _field_call(stmt: ast.AnnAssign) -> ast.Call | None:
    """Alanın Field/field çağrısı: atanan değer ya da Annotated[..] içindeki."""
    is_field = lambda c: isinstance(c, ast.Call) and (getattr(c.func, "id", None) or getattr(c.func, "attr", None)) in ("Field", "field")
    if is_field(stmt.value):
        return stmt.value
    a = stmt.annotation
    if isinstance(a, ast.Subscript) and (getattr(a.value, "id", None) or getattr(a.value, "attr", None)) == "Annotated" \
            and isinstance(a.slice, ast.Tuple):
        return next((x for x in a.slice.elts[1:] if is_field(x)), None)
    return None


def _has_default(stmt: ast.AnnAssign) -> bool:
    """Alanın varsayılanı var mı. pydantic `Field(...)`, `Field()`, `Field(default=...)`, `Field(min_length=1)` zorunludur;
    `Field(<değer>)`, `default=<değer>`, `default_factory=` ve düz atama varsayılandır (Annotated içindeki Field de)."""
    call = _field_call(stmt)
    if call is None:
        return stmt.value is not None
    if stmt.value is not None and stmt.value is not call:
        return True
    ell = lambda x: isinstance(x, ast.Constant) and x.value is Ellipsis
    for k in call.keywords:
        if k.arg == "default":
            return not ell(k.value)
        if k.arg == "default_factory":
            return True
    return bool(call.args) and not ell(call.args[0])


def _wire_name(stmt: ast.AnnAssign, side: str) -> str:
    """Alanın teldeki adı: Out için serialization_alias, In için validation_alias, ikisi için alias; yoksa alan adı."""
    call = _field_call(stmt)
    kws = {k.arg: k.value for k in (call.keywords if call else []) if isinstance(k.value, ast.Constant) and isinstance(k.value.value, str)}
    key = "serialization_alias" if side == "Out" else "validation_alias"
    return (kws.get(key) or kws.get("alias") or ast.Constant(stmt.target.id)).value


def _schema_fields(text: str) -> dict[str, dict[str, tuple[list[str], bool]]]:
    """schema.py: *In/*Out sınıfı -> teldeki alan adı -> (tip üyeleri, varsayılanı var mı). Aynı dosyadaki taban
    sınıfların alanları kalıtılır; ClassVar, model_config ve field(init=False) alan değildir."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}

    def own(cls: ast.ClassDef, side: str, seen: frozenset) -> dict:
        got: dict = {}
        for b in cls.bases:
            name = getattr(b, "id", None)
            if name in classes and name not in seen:
                got.update(own(classes[name], side, seen | {name}))
        for st in cls.body:
            if not (isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)) or st.target.id == "model_config":
                continue
            if "ClassVar" in ast.unparse(st.annotation).split("[")[0]:
                continue
            call = _field_call(st)
            if call is not None and any(k.arg == "init" and isinstance(k.value, ast.Constant) and k.value.value is False
                                        for k in call.keywords):
                continue
            got[_wire_name(st, side)] = (_type_members(st.annotation), _has_default(st))
        return got

    return {name: own(c, "Out" if name.endswith("Out") else "In", frozenset({name}))
            for name, c in classes.items() if name.endswith(("In", "Out"))}


def published(cfg, base: str, schema: str, cls: str) -> bool:
    """Şema sınıfı base'de kendi tanımı dışında kaynakta geçiyor mu (başka dosyada ya da aynı dosyada başka sınıfın alanı
    veya tabanı olarak). Hiçbir yerde geçmeyen sınıf (scaffold'un yer tutucusu, henüz bağlanmamış çıktı) hiçbir yanıtta
    yoktur; değişmesi istemciyi kırmaz (issue #7)."""
    src = cfg.src.relative_to(cfg.project).as_posix()
    hit = subprocess.run(["git", "grep", "-n", "-w", "-F", "-e", cls, base, "--", src], cwd=cfg.project, capture_output=True, text=True)
    if hit.returncode > 1:   # okunamadı: yayınlanmış say
        return True
    own = re.compile(rf"^\s*class\s+{re.escape(cls)}\b")
    for line in hit.stdout.splitlines():
        _, path, rest = line.split(":", 2)
        if path != schema or not own.match(rest.partition(":")[2]):
            return True
    return False


def schema_breaks(old_text: str, new_text: str) -> list[str]:
    """İstemciyi kıran şema değişiklikleri (teldeki adla). Serbest: Out'a alan, In'e varsayılanlı alan eklemek,
    In tipini genişletmek. Kırıcı: Out'tan alan ya da sınıf çıkarmak, Out alan tipini değiştirmek, In'e varsayılansız
    alan eklemek, In'den alan çıkarmak (pydantic fazla alanı sessizce yok sayar: eski istemcinin değeri kaybolur),
    In alanının varsayılanını kaldırmak, In alan tipini daraltmak (yeni sürüm: /v2)."""
    old, new = _schema_fields(old_text), _schema_fields(new_text)
    show = lambda m: " | ".join(m)
    out = []
    for cls, fields in old.items():
        if cls.endswith("Out"):
            if cls not in new:
                out.append(f"{cls} kaldırıldı")
                continue
            for name, (typ, _) in fields.items():
                if name not in new[cls]:
                    out.append(f"{cls}.{name} kaldırıldı")
                elif new[cls][name][0] != typ:
                    out.append(f"{cls}.{name} tipi değişti ({show(typ)} → {show(new[cls][name][0])})")
        elif cls in new:
            out += [f"{cls}.{name} kaldırıldı (eski istemcinin gönderdiği değer sessizce yok sayılır)"
                    for name in fields if name not in new[cls]]
            for name, (typ, dflt) in new[cls].items():
                if name not in fields:
                    if not dflt:
                        out.append(f"{cls}.{name} zorunlu alan eklendi")
                    continue
                if fields[name][1] and not dflt:
                    out.append(f"{cls}.{name} zorunlu oldu (varsayılanı kaldırıldı)")
                if not set(fields[name][0]) <= set(typ):
                    out.append(f"{cls}.{name} tipi daraldı ({show(fields[name][0])} → {show(typ)})")
    return out


CLAIM_CALLS = ("raises", "warns", "expect", "fail")
CONDITIONAL_SKIPS = ("skipif", "skipIf", "skipUnless", "xfail")


def _call_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _skips(marks: list[ast.expr]) -> bool:
    """Koşulsuz atlama işareti: skip/skipTest; koşulu yazılmamış ya da sabit olan skipif/skipIf/skipUnless/xfail. Koşulu ifade
    olan (platforma bağlı) işaret atlama sayılmaz."""
    for m in marks:
        name = _call_name(m) if isinstance(m, ast.Call) else m.attr if isinstance(m, ast.Attribute) else m.id if isinstance(m, ast.Name) else ""
        cond = next(iter([*m.args, *(k.value for k in m.keywords if k.arg == "condition")]), None) if isinstance(m, ast.Call) else None
        fixed = cond is None or isinstance(cond, ast.Constant) and not isinstance(cond.value, str)   # dize koşul pytest'te ifadedir
        if name in ("skip", "skipTest") or name in CONDITIONAL_SKIPS and fixed:
            return True
    return False


def _claim_helpers(trees: list[ast.AST]) -> set[str]:
    """İddia taşıyan yardımcı adları (test olmayan işlevler; yardımcıyı çağıran yardımcı da, sabit noktaya kadar)."""
    fns = [n for t in trees for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("test_")]
    found: set[str] = set()
    while True:
        more = {f.name for f in fns if f.name not in found and _claims(f, found)}
        if not more:
            return found
        found |= more


def _claims(fn, helpers: set[str]) -> int:
    """İddia sayısı: sabit olmayan assert, assert* çağrısı (self.assertEqual, mock.assert_called_once), raises/warns/expect/fail,
    iddialı yardımcı (düz ad ya da self./cls. ile; svc.register gibi başka nesnenin metodu yardımcı sayılmaz). Koşulsuz
    atlanan test (işaret ya da gövdede doğrudan pytest.skip()/self.skipTest()) iddiasızdır."""
    direct = [x.value for x in fn.body if isinstance(x, ast.Expr) and isinstance(x.value, ast.Call)]
    if _skips(getattr(fn, "decorator_list", [])) or any(_call_name(c) in ("skip", "skipTest") for c in direct):
        return 0
    def helper(call: ast.Call) -> bool:
        f = call.func
        return (isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                and f.value.id in ("self", "cls")) and _call_name(call) in helpers
    return sum(1 for x in ast.walk(fn) if (isinstance(x, ast.Assert) and not isinstance(x.test, ast.Constant))
               or (isinstance(x, ast.Call) and ((n := _call_name(x)).startswith("assert") or n in CLAIM_CALLS or helper(x))))


def _test_claims(text: str, shared: set[str] = frozenset()) -> dict[str, tuple[int, str]]:
    """Test kimliği (`test_x` ya da `Sınıf::test_x`) -> (iddia sayısı, gövde dökümü). Yalnız modül ve sınıf gövdesi taranır
    (iç içe işlev test değildir); modülde ya da sınıfta koşulsuz atlama (işaret ya da pytestmark) içindeki testleri iddiasız yapar."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    helpers = _claim_helpers([tree]) | shared
    def marked(body) -> bool:   # pytestmark = pytest.mark.skip ya da [..., pytest.mark.skip]
        return any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets)
                   and _skips(n.value.elts if isinstance(n.value, (ast.List, ast.Tuple)) else [n.value]) for n in body)
    out: dict[str, tuple[int, str]] = {}
    def scan(body, prefix: str, skipped: bool) -> None:
        for n in body:
            if isinstance(n, ast.ClassDef):
                scan(n.body, f"{prefix}{n.name}::", skipped or _skips(n.decorator_list) or marked(n.body))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"):
                out[prefix + n.name] = (0 if skipped else _claims(n, helpers), ast.dump(ast.Module(n.body, [])))   # gövde: ad değişse de aynı
    scan(tree.body, "", marked(tree.body))
    return out


def test_changes(cfg, base: str, files: list[str]) -> tuple[list[str], list[str]]:
    """İşin değiştirdiği Python test dosyaları (pytest'in topladığı adlar): (sorunlar, onay gerekçeleri). Yeni ya da değişen test
    iddiasızsa sorun (yazar düzeltir); tabandaki testler toplamda azaldıysa ya da iddiaları düştüyse gerekçe (kapıyı yeşile
    boyamanın yolu; ad değişikliği ve taşıma toplamı düşürmez)."""
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    collected = lambda f: f.startswith(troot) and re.fullmatch(r"test_.*\.py|.*_test\.py", f.rsplit("/", 1)[-1])
    tests = [f for f in files if collected(f)]
    if not tests:
        return [], []
    trees = []
    for f in tests_root(cfg).rglob("*.py"):   # conftest ve yardımcı modüllerdeki iddialı yardımcılar
        if not collected(f.relative_to(cfg.project).as_posix()):
            try:
                trees.append(ast.parse(f.read_text(encoding="utf-8")))
            except (SyntaxError, OSError, UnicodeDecodeError):
                pass
    shared = _claim_helpers(trees)
    before: dict[str, tuple[int, str]] = {}
    after: dict[str, tuple[int, str]] = {}
    for f in tests:
        old = subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        if old.returncode == 0:
            before |= {f"{f}::{n}": v for n, v in _test_claims(old.stdout, shared).items()}
        if (cfg.project / f).exists():
            after |= {f"{f}::{n}": v for n, v in _test_claims((cfg.project / f).read_text(encoding="utf-8"), shared).items()}
    problems = [f"iddiasız test: {k} (iddia yok: assert, assert*, raises ya da iddialı yardımcı; atlanan test de iddiasızdır)"
                for k, (n, dump) in after.items() if n == 0 and before.get(k, (0, ""))[1] != dump]
    had, has = sum(n for n, _ in before.values()), sum(n for n, _ in after.values())
    if len(after) >= len(before) and has >= had:
        return problems, []
    moved = {dump for _, dump in after.values()}
    gone = [k for k, (_, dump) in before.items() if k not in after and dump not in moved]   # gövdesi başka adla duran taşınmıştır
    weaker = [f"{k} ({n}→{after[k][0]})" for k, (n, _) in before.items() if k in after and after[k][0] < n]
    return problems, [f"testler zayıfladı (test {len(before)}→{len(after)}, iddia {had}→{has}): "
                      + ", ".join([*(f"silindi {x}" for x in gone[:5]), *(f"iddia azaldı {x}" for x in weaker[:5])])]


def _test_bodies(text: str) -> dict[str, str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    return {n.name: ast.dump(n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")}


# ── Ajan okuma araçları: dosya açmadan imza, yer ve hata kodu ──────────────────────────────────
def _sig(fn, drop_self: bool) -> str:
    args = fn.args
    if drop_self and args.args and args.args[0].arg in ("self", "cls"):
        args = ast.arguments(posonlyargs=args.posonlyargs, args=args.args[1:], vararg=args.vararg, kwonlyargs=args.kwonlyargs,
                             kw_defaults=args.kw_defaults, kwarg=args.kwarg, defaults=args.defaults[-(len(args.args) - 1):] if len(args.defaults) >= len(args.args) else args.defaults)
    ret = f" -> {ast.unparse(fn.returns)}" if fn.returns and ast.unparse(fn.returns) != "None" or fn.name != "__init__" and fn.returns else ""
    return f"({ast.unparse(args)}){ret}"


def _named(fn, drop_self: bool, prefix: str = "") -> str:
    return ("async " if isinstance(fn, ast.AsyncFunctionDef) else "") + prefix + fn.name + _sig(fn, drop_self)


def _class_lines(cls: ast.ClassDef, rel: str) -> list[str]:
    bases = [ast.unparse(b) for b in cls.bases]
    if any(b.endswith("Enum") for b in bases):
        members = [t.id for n in cls.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
        return [f"{cls.name} (enum): {', '.join(members)}  {rel}:{cls.lineno}"]
    methods = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    fields = [f"{n.target.id}: {ast.unparse(n.annotation)}" for n in cls.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
    init = next((m for m in methods if m.name == "__init__"), None)
    head = f"{cls.name}{_sig(init, True) if init else ''}" + (f" ({', '.join(bases)})" if bases and not init else "")
    out = [f"{head}  {rel}:{cls.lineno}"]
    if fields:
        out.append("  alanlar: " + ", ".join(fields))
    for m in methods:
        if not m.name.startswith("_"):
            out.append(f"  {_named(m, True, '.')}  :{m.lineno}")
    return out


CAP = 40


def api(p: Project, pkg: str, name: str | None = None) -> list[str]:
    """Paketin dışa açık yüzeyi (__all__) imzalarıyla: kullanmak için dosyasını açmak gerekmez.
    Yüzey CAP satırı aşarsa yalnız adlar döner; ayrıntı ad verilerek istenir."""
    out = _api(p, pkg)
    if name:
        block, on = [], False
        for line in out[1:]:
            if not line.startswith("  "):
                on = re.split(r"[ (]", line.removeprefix("async "), 1)[0] == name
            if on:
                block.append(line)
        return block or [f"{pkg}: '{name}' yüzeyde yok; adlar: nightshift layout api {pkg}"]
    if len(out) > CAP:
        heads = [re.split(r"[ (]", line.removeprefix("async "), 1)[0] for line in out[1:] if not line.startswith("  ")]
        return [out[0], f"  yüzey {len(heads)} ad, {len(out) - 1} satır; imzalar: nightshift layout api {pkg} <Ad>",
                "  " + ", ".join(heads)]
    return out


def _api(p: Project, pkg: str) -> list[str]:
    pkg = pkg.rstrip("/")
    mod = p.idx.by_path.get(pkg)
    if mod is None and _mapped(p.cfg) and any(k.startswith(pkg + "/") for k in p.idx.by_path):
        from types import SimpleNamespace  # eşlemede paket __init__'i yok: modüllerinin açık adları
        mod = SimpleNamespace(doc=p.purpose(pkg), all=None)
    if mod is None:
        near = sorted(k for k, m in p.idx.by_path.items() if m.is_pkg and k.count("/") == 1 and pkg.split("/")[-1][:4] in k)
        return [f"{pkg}: paket yok" + (f"; yakın: {', '.join(near[:5])}" if near else "; liste: nightshift layout anchor")]
    out = [f"{pkg}  {mod.doc or '(amaç yok)'}"]
    if not mod.all:
        # __all__ bildirmeyen paket (core gibi): alt modüllerin açık adları
        for sub in sorted((m for k, m in p.idx.by_path.items() if k.startswith(pkg + "/") and not m.is_pkg), key=lambda m: m.rel):
            for node in [*sub.classes.values(), *sub.funcs.values()]:
                if not node.name.startswith("_"):
                    out += _class_lines(node, sub.rel) if isinstance(node, ast.ClassDef) else [f"{_named(node, False)}  {sub.rel}:{node.lineno}"]
        return out if len(out) > 1 else out + ["  __all__ yok ve açık ad yok"]
    for name in mod.all:
        path, sym = p.idx.resolve(pkg, name)
        target = p.idx.by_path.get(path)
        node = (target.classes.get(sym) or target.funcs.get(sym)) if target and sym else None
        if isinstance(node, ast.ClassDef):
            out += _class_lines(node, target.rel)
        elif node is not None:
            out.append(f"{_named(node, False)}  {target.rel}:{node.lineno}")
        else:
            out.append(f"{name}  ({path})")
    return out


def find(p: Project, name: str, limit: int = 20) -> list[str]:
    """Bir ad nerede: sınıf, fonksiyon, metot, rota, akış, hata kodu, kayıt tablosu anahtarı -> dosya:satır."""
    cls_name, _, meth = name.partition(".")
    hits: list[str] = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if name in mod.classes:
            hits.append(f"sınıf     {mod.rel}:{mod.classes[name].lineno}")
        if name in mod.funcs:
            hits.append(f"fonksiyon {mod.rel}:{mod.funcs[name].lineno}")
        if meth and cls_name in mod.classes:
            for m in mod.classes[cls_name].body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name == meth:
                    hits.append(f"metot     {mod.rel}:{m.lineno}")
        for n in mod.tree.body:
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            tname = next((t.id for t in targets if isinstance(t, ast.Name)), None)
            if tname and tname.isupper() and isinstance(n.value, ast.Dict):
                for k in n.value.keys:
                    if isinstance(k, ast.Constant) and k.value == name:
                        hits.append(f"kayıt     {mod.rel}:{k.lineno}  {tname}")
            if isinstance(n, ast.ClassDef) and any(ast.unparse(b).endswith("Enum") for b in n.bases):
                for m in n.body:
                    if isinstance(m, ast.Assign) and (any(isinstance(t, ast.Name) and t.id == name for t in m.targets)
                                                      or (isinstance(m.value, ast.Constant) and m.value.value == name)):
                        hits.append(f"hata kodu {mod.rel}:{m.lineno}  {n.name}")
    for r in p.routes:
        full = (r["prefix"] or "") + r["path"]
        if name in (full, f"{r['method']} {full}") or (name.startswith("/") and full.startswith(name)):
            hits.append(f"uç        {r['file']}:{r['line']}  {r['method']} {full}")
    for f in p.flows:
        if f["id"] == name or f["id"].startswith(name + ".") or name in (f["key"], f["name"]):
            hits.append(f"akış      {f['file']}  {f['id']}")
    for test, rows in p.tests.items():
        if test == name:
            hits += [f"test      {rel}:{line}" for rel, _, line in rows]
    hits = list(dict.fromkeys(hits))
    if not hits:
        return [f"{name}: bulunamadı"]
    return hits[:limit] + ([f"... {len(hits) - limit} sonuç daha"] if len(hits) > limit else [])


def errors_of(p: Project, feature: str) -> list[str]:
    """Feature'ın hata kodları: değer, HTTP durumu, atıldığı satır, hangi akış dalı ve testi."""
    feature = feature.removeprefix("features/")
    values = _code_values(p.idx, feature)
    if not values:
        return [f"features/{feature}: hata kodu yok (errors.py)"]
    status = p.http_status() or {}
    raised: dict[str, list[str]] = {}
    for mod in p.idx.mods.values():
        if mod.path.startswith(f"features/{feature}/"):
            for i, line in enumerate(mod.text.splitlines(), 1):
                for name in values:
                    if re.search(rf"\b(Code|\w*ErrorCode)\.{re.escape(name)}\b", line):
                        raised.setdefault(name, []).append(f"{mod.rel}:{i}")
    out = [f"features/{feature} hata kodları (ad = değer → HTTP; atan; akış dalı → test)"]
    own = {n for n, _, _ in _code_entries(p.idx.by_path[f"features/{feature}/errors"])} if f"features/{feature}/errors" in p.idx.by_path else set(values)
    used = {str(oc.get("error")) for f in p.flows if f["id"].startswith(feature + ".") and isinstance(f["spec"], dict)
            for oc in (f["spec"].get("outcomes") or {}).values() if isinstance(oc, dict)}
    for name, value in values.items():
        if name not in own and not raised.get(name) and name not in used and value not in used:
            continue   # çekirdeğin ortak kodu bu feature'da geçmiyor: listeyi doldurmaz
        http = status.get(value)
        out.append(f"{name} = {value} → {http if http is not None else 'HTTP yok (STATUS dışı)'}" + (f"; atan {', '.join(raised[name][:3])}" if raised.get(name) else "; atılmıyor"))
        for f in (f for f in p.flows if f["id"].startswith(feature + ".")):
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            for branch, oc in (spec.get("outcomes") or {}).items():
                if isinstance(oc, dict) and str(oc.get("error")) in (name, value):
                    hit = p.test_hit(f, str(oc.get("test")))
                    out.append(f"    {f['id']}#{branch} → {oc.get('test')}" + (f"  {hit[0]}:{hit[2]}" if hit else "  (test yok)"))
    return out
