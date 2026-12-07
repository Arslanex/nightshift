"""crew layout'un kod zekâsı (yalnız Python backend): çapa, akış denetimi, plan, etki, taban listesi.

Elle tutulan: architecture.yaml (owns, tests) ve features/**/flows.yaml. Geri kalan her şey koddan üretilir.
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
ENTRY = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/\S*)$|^(cli|job|schedule|ws|tool|event) \S+$|^webhook \S+ \S+$|^call$")
USES = re.compile(r"^(infra|lib|features)/([a-z][a-z0-9_]*)(?::([a-z][a-z0-9_]*))?$")
BASELINE = ".claude/arch/baseline.json"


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
        self.read = reader or (lambda rel: (cfg.src / rel).read_text(encoding="utf-8", errors="replace"))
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
        base_parts = mod.path.split("/") if mod.is_pkg else mod.path.split("/")[:-1]
        for n in ast.walk(mod.tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    parts = a.name.split(".")
                    if parts[0] == pkg:
                        mod.imports[a.asname or parts[0]] = ("/".join(parts[1:]), None)
            elif isinstance(n, ast.ImportFrom):
                if n.level:
                    base = base_parts[: len(base_parts) - (n.level - 1)] if n.level > 1 else base_parts
                    target = "/".join(base + (n.module.split(".") if n.module else []))
                elif n.module and n.module.split(".")[0] == pkg:
                    target = "/".join(n.module.split(".")[1:])
                else:
                    continue
                for a in n.names:
                    if a.name != "*":
                        mod.imports[a.asname or a.name] = (target, a.name)

    def resolve(self, path: str, name: str | None, depth: int = 0) -> tuple[str, str | None]:
        """(modül, sembol) -> sembolün tanımlandığı (modül, sembol); paket __init__ yeniden dışa aktarımlarını izler."""
        if name is None or depth > 6:
            return path, name
        sub = f"{path}/{name}" if path else name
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
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "__init__":
            params = {a.arg: _ann_type(idx, mod, a.annotation) for a in n.args.args + n.args.kwonlyargs}
            for s in ast.walk(n):
                if isinstance(s, ast.Assign) and len(s.targets) == 1:
                    t = s.targets[0]
                    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                        if isinstance(s.value, ast.Name) and params.get(s.value.id):
                            fields[t.attr] = params[s.value.id]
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


class Outline:
    def __init__(self, idx: Index, feature: str):
        self.idx, self.feature = idx, feature
        self.deps: list[str] = []
        self.codes: list[str] = []
        self.seen: set[tuple[str, str]] = set()

    def own(self, path: str) -> bool:
        return bool(self.feature) and (path == f"features/{self.feature}" or path.startswith(f"features/{self.feature}/"))

    def add(self, path: str) -> None:
        key = dep_key(path)
        if key and not self.own(path) and key not in self.deps:
            self.deps.append(key)

    def code(self, code: str | None) -> None:
        if code and code not in self.codes:
            self.codes.append(code)

    def walk_function(self, mod: Module, fn, cls: ast.ClassDef | None, depth: int = 0) -> None:
        key = (mod.path, f"{cls.name if cls else ''}.{fn.name}")
        if key in self.seen or depth > 5:
            return
        self.seen.add(key)
        idx = self.idx
        fields = _class_fields(idx, mod, cls) if cls else {}
        local: dict[str, tuple[str, str | None]] = {}
        for a in fn.args.args + fn.args.kwonlyargs:
            t = _ann_type(idx, mod, a.annotation)
            if t:
                local[a.arg] = t
        for s in ast.walk(fn):
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
                val = s.value.value if isinstance(s.value, ast.Await) else s.value
                if isinstance(val, ast.Call):
                    t = self._callee(mod, val.func, fields, local)
                    if t and t[1]:
                        d_mod, d_node = idx.definition(*t)
                        if isinstance(d_node, ast.ClassDef):
                            local[s.targets[0].id] = t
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
            if self.own(path):
                self._expand(path, name, call.func, depth)
            else:
                self.add(path)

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


def find_method(idx: Index, feature: str, service: str):
    cls_name, _, meth = service.partition(".")
    for mod in idx.mods.values():
        if not mod.path.startswith(f"features/{feature}/") and mod.path != f"features/{feature}":
            continue
        cls = mod.classes.get(cls_name)
        if cls is None:
            continue
        for f in cls.body:
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == meth:
                return mod, cls, f
    return None, None, None


# ── Rotalar ve testler ───────────────────────────────────────────────────────────────────────
def module_const(idx: Index, path: str, name: str):
    """Modüldeki NAME = <sabit> değeri (ör. interface/api/app PREFIX)."""
    mod = idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            return n.value.value
    return None


def routes(idx: Index, units: dict | None = None) -> list[dict]:
    """HTTP uçları. Yalnız kind: http yüzeyler (api, admin) ve birim tanımı olmayan eski düzen sayılır; webhooks/realtime/mcp
    yüzeyinin genel dağıtıcısı (POST /{provider}) bir uç değildir, girişleri kendi tablosundadır (EVENTS, CHANNELS, TOOLS)."""
    out = []
    for mod in idx.mods.values():
        if not mod.path.startswith("interface/"):
            continue
        parts = mod.path.split("/")
        unit = (units or {}).get("/".join(parts[:2]))
        if unit is not None and unit.get("kind") not in (None, "http"):
            continue
        base = ""
        if len(parts) >= 3 and parts[2] == "routes":  # yüzey (interface/<yüzey>/app.py PREFIX) altına bağlanır
            base = str(module_const(idx, f"interface/{parts[1]}/app", "PREFIX") or "")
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
                calls = {c.func.attr for stmt in fn.body for c in ast.walk(stmt)  # süsleyici (router.get) sayılmaz
                         if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)}
                ol = Outline(idx, "")
                ol.targets = set()
                ol.walk_function(mod, fn, None)
                out.append({"targets": ol.targets, "targets_known": bool(ol.targets), "method": dec.func.attr.upper(), "path": str(dec.args[0].value), "prefix": prefixes.get(router),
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
    owns = cfg.manifest.get("owns")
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
                out.append(("O1", mod.rel, f"'{table}' hiçbir feature'a ait değil (architecture.yaml owns)"))
            elif owner not in (feat, "shared"):
                out.append(("O1", mod.rel, f"'{table}' {owner} feature'ının verisi; {feat} doğrudan kullanamaz ({local})"))
    return out


# ── Akışlar ──────────────────────────────────────────────────────────────────────────────────
def load_flows(cfg) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """features/**/flows.yaml -> [{id, feature, file, name, spec}], şema hataları."""
    flows, errors = [], []
    base = cfg.src / "features"
    if not base.is_dir():
        return flows, errors
    import importlib.machinery
    for path in sorted(base.rglob("flows.yaml")):
        rel = path.relative_to(cfg.src).as_posix()
        parts = rel.split("/")
        feature, concept = parts[1], parts[2:-1]
        try:
            data = cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}
        except ValueError as exc:
            errors.append(("F0", rel, f"okunamadı: {exc}"))
            continue
        if not isinstance(data, dict):
            errors.append(("F0", rel, "akış adı -> tanım eşlemesi olmalı"))
            continue
        for name, spec in data.items():
            ident = ".".join([feature, *concept, str(name)])
            flows.append({"id": ident, "feature": feature, "file": rel, "name": str(name), "spec": spec})
    seen = set()
    for f in flows:
        if f["id"] in seen:
            errors.append(("F0", f["file"], f"akış adı tekil değil: {f['id']}"))
        seen.add(f["id"])
    return flows, errors


def schema_problems(cfg, flow: dict) -> list[str]:
    spec, feat = flow["spec"], flow["feature"]
    if not isinstance(spec, dict):
        return ["tanım bir eşleme olmalı"]
    out = []
    if "TODO" in json.dumps(spec, ensure_ascii=False):
        out.append("taslakta doldurulmamış TODO var (do, uses, entry ya da test)")
    extra = set(spec) - {"entry", "service", "steps", "outcomes"}
    if extra:
        out.append(f"bilinmeyen alan: {', '.join(sorted(extra))}")
    if not isinstance(spec.get("entry"), str) or not ENTRY.match(spec["entry"]):
        out.append("entry 'POST /yol', 'webhook <sağlayıcı> <olay>', 'job|schedule|ws|tool|event|cli <ad>' ya da 'call' olmalı")
    if not isinstance(spec.get("service"), str) or not re.fullmatch(r"[A-Z]\w*\.[a-z_]\w*", spec["service"]):
        out.append("service 'Sınıf.metot' olmalı")
    own = owners(cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feat, "shared")}
    inv = cfg.inventory
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps:
        out.append("steps boş olamaz")
        steps = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or set(step) != {"do", "uses"}:
            out.append(f"adım {i}: yalnız do ve uses alanları")
            continue
        m = USES.match(str(step["uses"]))
        if not m:
            out.append(f"adım {i}: uses 'katman/paket[:veri]' olmalı: {step['uses']}")
            continue
        layer, pkg, detail = m.groups()
        if pkg not in inv.get(layer, []):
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
        bad = set(oc) - {"returns", "error", "writes", "test"}
        if bad:
            out.append(f"dal {name}: bilinmeyen alan {', '.join(sorted(bad))}")
        if not oc.get("test"):
            out.append(f"dal {name}: test zorunlu")
        if name == "ok" and oc.get("error"):
            out.append("ok dalında error olmaz")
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
        self.flows, self.flow_errors = load_flows(cfg)
        self._routes = None
        self._tests = None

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

    def flow(self, ident: str) -> dict | None:
        return next((f for f in self.flows if f["id"] == ident), None)

    def select(self, target: str | None) -> list[dict]:
        if not target:
            return self.flows
        target = target.removeprefix("features/")
        return [f for f in self.flows if f["id"] == target or f["id"].startswith(target + ".")]

    def derive(self, flow: dict) -> dict:
        spec = flow["spec"] if isinstance(flow["spec"], dict) else {}
        mod, cls, fn = find_method(self.idx, flow["feature"], str(spec.get("service", "")))
        res = {"service": None, "deps": [], "codes": []}
        if fn is not None:
            ol = Outline(self.idx, flow["feature"])
            ol.walk_function(mod, fn, cls)
            res = {"service": f"{mod.rel}:{fn.lineno}", "deps": ol.deps, "codes": ol.codes}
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
            declared = [s["uses"] for s in spec["steps"]]
            missing = [u for u in declared if not present(u, d["deps"])]
            hidden = [x for x in d["deps"] if not covered(x, declared)]
            rows.append(("adımlar", not missing and not hidden,
                         f"{len(declared) - len(missing)}/{len(declared)} kodda" +
                         (f"; kodda yok: {', '.join(missing)} (adım silinmiş ya da bağımlılık tipsiz: kurucu parametresine tip yaz)"
                          if missing else "") +
                         (f"; gizli bağımlılık: {', '.join(hidden)}" if hidden else "")))
        errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
        known = error_codes(self.idx, flow["feature"])
        unknown = [e for e in errors if known is not None and e not in known]
        if unknown:
            rows.append(("hata kodları", False, f"ErrorCode listesinde yok: {', '.join(unknown)}"))
        if d["service"] is not None:
            undeclared = [c for c in d["codes"] if c not in errors]
            unraised = [e for e in errors if e not in d["codes"]]
            rows.append(("dallar", not undeclared and not unraised,
                          "her hata dalı kodda" if not undeclared and not unraised else
                          "; ".join(x for x in (f"kodda atılıyor, niyette yok: {', '.join(undeclared)}" if undeclared else "",
                                                f"niyette var, kodda atılmıyor: {', '.join(unraised)}" if unraised else "") if x)))
        ids = {str(oc["test"]): node_id(self.tests[str(oc["test"])][0], str(oc["test"]))
               for oc in spec["outcomes"].values() if self.tests.get(str(oc["test"]))}
        results: dict[str, bool] = {}
        if run and ids:  # önce hepsi tek çağrıda; kalırsa hangisi olduğunu bulmak için tek tek
            if run_tests(self.cfg, run, sorted(set(ids.values()))):
                results = {k: True for k in ids}
            else:
                results = {k: run_tests(self.cfg, run, [v]) for k, v in ids.items()}
        for name, oc in spec["outcomes"].items():
            test = str(oc["test"])
            hits = self.tests.get(test)
            if not hits:
                rows.append((f"dal {name}", False, f"{test} yok"))
                continue
            loc = f"{hits[0][0]}:{hits[0][2]}"
            if run:
                ok = results[test]
                rows.append((f"dal {name}", ok, f"{test}  {loc}  {'geçti' if ok else 'kaldı'}"))
            else:
                rows.append((f"dal {name}", True, f"{test}  {loc}"))
        return rows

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
            if hit is None:
                where = files[0] + ".py" if u.get("named") == "provider" else f"{d}/{u['handlers']}/*.py"
                return False, f"{entry}: {where} {u['table']} tablosunda '{key}' yok ya da {meth}() çağırmıyor"
            return True, f"{entry}  {hit}"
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
        """Kodla çelişen akışlar (kod henüz yokken hata vermez); crew layout check kullanır."""
        out = list(self.flow_errors)
        for f in self.flows:
            problems = schema_problems(self.cfg, f)
            if problems:
                out += [("F0", f"{f['file']}#{f['name']}", p) for p in problems]
                continue
            spec = f["spec"]
            d = self.derive(f)
            errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
            if d["service"] is None:
                continue  # kod henüz yok: eksikler plan'da, çelişki değil
            declared = [s["uses"] for s in spec["steps"]]
            for x in d["deps"]:
                if not covered(x, declared):
                    out.append(("F2", f"{f['file']}#{f['name']}", f"gizli bağımlılık: kod {x} kullanıyor, adımlarda yok ({d['service']})"))
            for c in d["codes"]:
                if c not in errors:
                    out.append(("F7", f"{f['file']}#{f['name']}", f"tanımsız dal: kod {c} atıyor, outcomes'ta yok"))
        out += self.unowned_routes()
        out += self.status_gaps()
        return out

    def http_status(self) -> dict | None:
        """interface/http/errors.py STATUS = {"kod": durum}; dosya ya da tablo yoksa None."""
        mod = self.idx.by_path.get("interface/http/errors")
        for n in mod.tree.body if mod else ():
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            if any(isinstance(t, ast.Name) and t.id == "STATUS" for t in targets) and isinstance(n.value, ast.Dict):
                return {k.value: (v.value if isinstance(v, ast.Constant) else None) for k, v in zip(n.value.keys, n.value.values)
                        if isinstance(k, ast.Constant)}
        return None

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
        values: dict[str, dict] = {}
        for f in flows:
            if f["feature"] not in values:
                values[f["feature"]] = _code_values(self.idx, f["feature"])
            for name, oc in (f["spec"].get("outcomes") or {}).items():
                if not isinstance(oc, dict) or not oc.get("error"):
                    continue
                vals = values[f["feature"]]
                if str(oc["error"]) not in vals and str(oc["error"]) not in vals.values():
                    continue  # kod henüz yazılmadı: niyet çelişki değildir; plan 'giriş' adımında STATUS satırını ister
                code = vals.get(str(oc["error"]), str(oc["error"]))
                if status is None:
                    out.append(("F8", f"{f['file']}#{f['name']}", f"HTTP girişli akış var ama interface/http/errors.py STATUS tablosu yok ({code})"))
                elif code not in status:
                    out.append(("F8", f"{f['file']}#{f['name']}", f"'{code}' hata kodu interface/http/errors.py STATUS'ta yok: istemci hangi HTTP durumunu alacak?"))
        return sorted(set(out))

    def unowned_routes(self) -> list[tuple[str, str, str]]:
        """flows.yaml'ı olan feature'larda akışa bağlanmamış HTTP uçları."""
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
        return mod.doc if mod else ""

    def surface(self, pkg: str) -> list[str]:
        mod = self.idx.by_path.get(pkg)
        return list(mod.all or []) if mod else []


def run_tests(cfg, template: str, ids: list[str]) -> bool:
    if not ids:
        return True
    cmd = template.replace("{ids}", " ".join(_q(i) for i in ids))
    res = subprocess.run(cmd, shell=True, cwd=cfg.project, capture_output=True, text=True)
    return res.returncode == 0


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


def anchor(p: Project, target: str | None) -> list[str]:
    uses, used = p.graph()
    cfg = p.cfg
    own = cfg.manifest.get("owns") or {}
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
                    by = sorted(k for k in used.get(key, ()) if not k.startswith("interface/"))
                    if by:
                        bits.append("← " + ", ".join(k.split("/")[1] if k.startswith("features/") else k for k in by))
                lines.append("  ·  ".join(bits))
        return lines + entry_map(p)
    key = target.strip("/")
    if key.count("/") != 1 or key.split("/")[0] not in ("infra", "lib", "features", "interface"):
        raise ValueError("hedef 'katman/paket' olmalı (ör. features/billing)")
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
    lines.append("  dosyalar:")
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if mod.path == key or mod.path.startswith(key + "/"):
            if mod.is_pkg and mod.path == key:
                continue
            lines.append(f"    {mod.rel:52} {mod.doc}")
    flows = [f for f in p.flows if f["feature"] == key.split("/")[1]] if key.startswith("features/") else []
    for f in flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        d = p.derive(f)
        r = match_route(p.routes, str(spec.get("entry", ""))) if spec.get("entry") else None
        lines.append(f"  akış {f['id']}")
        lines.append(f"    giriş   {spec.get('entry')}  {r['file'] + ':' + str(r['line']) if r else '(kodda yok)'}")
        lines.append(f"    servis  {spec.get('service')}  {d['service'] or '(kodda yok)'}")
        lines.append(f"    adımlar " + " → ".join(d["deps"] or [s.get('uses', '?') + '?' for s in spec.get('steps') or [] if isinstance(s, dict)]))
        for name, oc in (spec.get("outcomes") or {}).items():
            if not isinstance(oc, dict):
                continue
            hits = p.tests.get(str(oc.get("test")))
            where = f"{hits[0][0]}:{hits[0][2]}" if hits else "(test yok)"
            what = oc.get("error") or oc.get("returns") or ""
            lines.append(f"    {name:12} {what:28} {oc.get('test')}  {where}")
    return lines


def draft(p: Project, feature: str) -> str:
    """Var olan koddan akış taslağı: giriş, servis, adımlar, dallar ve tahmini testler. İnsan gözden geçirir."""
    feature = feature.removeprefix("features/")
    if feature not in p.cfg.inventory.get("features", []):
        raise ValueError(f"feature envanterde yok: {feature}")
    known = {str(f["spec"].get("service")) for f in p.flows if isinstance(f["spec"], dict)}
    _, used = p.graph()
    others = sorted(u for u in used.get(f"features/{feature}", ()) if u.startswith("features/"))
    tests = {name: hits for name, hits in p.tests.items()
             if any(f"/features/{feature}/" in "/" + h[0] for h in hits)}
    words = _test_words(p, tests)
    values = _code_values(p.idx, feature)
    groups: dict[str, list[str]] = {}
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not (mod.path == f"features/{feature}" or mod.path.startswith(f"features/{feature}/")):
            continue
        for cls in mod.classes.values():
            if not cls.name.endswith("Service"):
                continue
            for fn in cls.body:
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or fn.name.startswith("_"):
                    continue
                service = f"{cls.name}.{fn.name}"
                if service in known:
                    continue
                ol = Outline(p.idx, feature)
                ol.walk_function(mod, fn, cls)
                entry = _guess_entry(p, fn.name, others)
                concept = mod.path.split("/")[2:-1] if not mod.is_pkg else mod.path.split("/")[2:]
                where = "/".join(["features", feature, *concept, "flows.yaml"])
                lines = [f"{fn.name}:", f"  entry: {entry}", f"  service: {service}", "  steps:"]
                lines += [f'    - {{do: "TODO", uses: "{d}"}}' for d in ol.deps] or ['    - {do: "TODO", uses: "TODO"}']
                lines.append("  outcomes:")
                branch = {code: _guess_test(tests, fn.name, code, words=words, value=values.get(code)) for code in ol.codes}
                taken = {v[0] for v in branch.values() if v[0] != "TODO"}
                for name, code, (test, hint) in [("ok", None, _guess_test(tests, fn.name, None, taken)),
                                                 *[(c.lower(), c, branch[c]) for c in ol.codes]]:
                    if hint and name == "ok":
                        lines.append(f"    # ok test adayları: {hint} (birden çok ise biri büyük olasılıkla sessiz dal: returns ile ayrı yaz)")
                    elif hint:
                        lines.append(f"    # {name} test adayları: {hint}")
                    lines.append(f"    {name}: {{{'error: ' + code + ', ' if code else ''}test: {test}}}")
                groups.setdefault(where, []).extend(lines)
    if not groups:
        return f"# {feature}: taslak çıkacak yeni servis metodu yok\n"
    out = [f"# TASLAK ({feature}): koddan üretildi. TODO'ları doldur, dalları ve testleri doğrula, sessiz dalları ekle;",
           "# flows.yaml'a koymak insan onayı ister. Sonra: crew layout verify " + feature]
    for where, lines in groups.items():
        out += ["", f"# ── {where}", *lines]
    return "\n".join(out) + "\n"


def _guess_entry(p: Project, meth: str, others: list[str]) -> str:
    hits = [r for r in p.routes if meth in r["calls"]]
    if len(hits) == 1:
        r = hits[0]
        return f"{r['method']} {(r['prefix'] or '') + r['path']}"
    for mod in p.idx.mods.values():
        if mod.path.startswith("worker/"):
            for node in ast.walk(mod.tree):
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


def _code_values(idx: Index, feature: str) -> dict[str, str]:
    """Hata kodu adı -> değeri (ör. not_found -> download_not_found)."""
    out = {}
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        for n in ast.walk(mod.tree) if mod else ():
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and \
                    isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                out[n.targets[0].id] = n.value.value
    return out


def _guess_test(tests: dict, meth: str, code: str | None, taken: set[str] = frozenset(),
                words: dict | None = None, value: str | None = None) -> tuple[str, str]:
    names = sorted(n for n in tests if f"_{meth}_" in f"{n}_" and n not in taken)
    if code:
        body = [n for n in names if words and ({code, code.lower(), value} - {None}) & words.get(n, set())]
        names = body or [n for n in names if code.lower() in n or code.lower().split("_")[0] in n]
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
            need("servis", f"{f['file']}#{f['name']}: şema hatası, önce düzelt", f["id"])
            continue
        spec = f["spec"]
        for s in spec["steps"]:
            layer, pkg, detail = USES.match(s["uses"]).groups()
            base = p.cfg.src / layer / pkg
            if not base.exists() and not (p.cfg.src / layer / f"{pkg}.py").exists():
                need(layer, f"{layer}/{pkg} paketi yok", f["id"])
            elif detail and not any((base / d / f"{detail}.py").exists() for d in DATA_DIRS):
                need("infra", f"{layer}/{pkg}: '{detail}' veri modülü yok", f["id"])
        d = p.derive(f)
        if d["service"] is None:
            need("servis", f"{spec['service']} yok", f["id"])
        else:
            for u in spec["steps"]:
                if not present(u["uses"], d["deps"]):
                    need("adım", f"{spec['service']}: '{u['do']}' ({u['uses']}) kodda yok", f["id"])
            errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
            for e in errors:
                if e not in d["codes"]:
                    need("dal", f"{spec['service']}: {e} dalı kodda yok", f["id"])
        known = error_codes(p.idx, f["feature"])
        for oc in spec["outcomes"].values():
            if oc.get("error") and (known is None or oc["error"] not in known):
                need("servis", f"features/{f['feature']}/errors.py: {oc['error']} hata kodu yok", f["id"])
        ok, detail = p.entry_status(f)
        if ok is False:
            need("giriş", detail, f["id"])
        if p.entry_kind(str(spec.get("entry") or "")) in set(p.cfg.core.get("http_borne") or []):
            status = p.http_status() or {}
            values = _code_values(p.idx, f["feature"])
            for oc in spec["outcomes"].values():
                if oc.get("error") and values.get(str(oc["error"]), str(oc["error"])) not in status:
                    need("giriş", f"interface/http/errors.py STATUS: {oc['error']} -> HTTP durumu", f["id"])
        for name, oc in spec["outcomes"].items():
            if not p.tests.get(str(oc["test"])):
                need("test", f"{oc['test']} ({name})", f["id"])
    rows = [(ORDER.get(k, 9), k, w, ", ".join(sorted(fl))) for (k, w), fl in items.items()]
    return sorted(rows)


def changed_files(cfg, base: str) -> list[str]:
    res = subprocess.run(["git", "diff", "--name-only", "--no-renames", base], cwd=cfg.project, capture_output=True, text=True)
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
            out[name] = ast.unparse(node.args) + "->" + (ast.unparse(node.returns) if node.returns else "")
        elif isinstance(node, ast.ClassDef):
            meths = sorted(f"{f.name}({ast.unparse(f.args)})" for f in node.body
                           if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_") or
                           isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == "__init__")
            fields = sorted(ast.unparse(f) for f in node.body if isinstance(f, ast.AnnAssign))
            out[name] = "|".join(meths + fields)
        else:
            out[name] = "?"
    return out


def base_reader(cfg, base: str):
    prefix = cfg.src.relative_to(cfg.project).as_posix()

    def read(rel: str) -> str:
        res = subprocess.run(["git", "show", f"{base}:{prefix}/{rel}"], cwd=cfg.project, capture_output=True, text=True)
        if res.returncode != 0:
            raise OSError(rel)
        return res.stdout
    return read


def base_rels(cfg, base: str) -> list[str]:
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    res = subprocess.run(["git", "ls-tree", "-r", "--name-only", base, prefix + "/"], cwd=cfg.project, capture_output=True, text=True)
    return [line[len(prefix) + 1:] for line in res.stdout.splitlines() if line.endswith(".py")]


def impact(p: Project, files: list[str], base: str | None) -> dict:
    cfg = p.cfg
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_pkgs: set[str] = set()
    tests: set[str] = set()
    notes: list[str] = []
    for f in files:
        if f.startswith(src_prefix):
            key = pkg_key(f[len(src_prefix):].removesuffix(".py"))
            if key:
                changed_pkgs.add(key)
        elif f.startswith(troot) and Path(f).name.startswith("test_") and (cfg.project / f).exists():
            tests.add(f)
        elif f.endswith("flows.yaml"):
            parts = f[len(src_prefix):].split("/") if f.startswith(src_prefix) else []
            if len(parts) > 1:
                changed_pkgs.add(f"features/{parts[1]}")
    uses, used = p.graph()
    surface_changed: set[str] = set()
    base_idx = None
    if base:  # tabanda yalnız değişen paketlerin dosyaları okunur (yüzey karşılaştırması için yeter)
        rels = [r for r in base_rels(cfg, base) if pkg_key(r.removesuffix(".py").removesuffix("/__init__")) in changed_pkgs]
        base_idx = Index(cfg, base_reader(cfg, base)).load(rels)
    for pkg in changed_pkgs:
        if base_idx is None or _signatures(base_idx, pkg) != _signatures(p.idx, pkg):
            surface_changed.add(pkg)
    if not base:
        notes.append("taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)")
    affected = set(changed_pkgs)
    for pkg in surface_changed:
        affected |= used.get(pkg, set())
    for pkg in affected:
        tests |= set(mirror_dirs(cfg, pkg))
    flows = []
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        targets = {str(s.get("uses", "")).split(":")[0] for s in spec.get("steps") or [] if isinstance(s, dict)}
        if f"features/{f['feature']}" in changed_pkgs or targets & changed_pkgs or (targets & surface_changed):
            flows.append(f["id"])
            for oc in (spec.get("outcomes") or {}).values():
                hits = p.tests.get(str((oc or {}).get("test"))) if isinstance(oc, dict) else None
                if hits:
                    tests.add(node_id(hits[0], str(oc["test"])))
    return {"changed": sorted(changed_pkgs), "surface_changed": sorted(surface_changed),
            "affected": sorted(affected), "flows": sorted(flows), "tests": _dedupe(tests), "notes": notes}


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
def load_baseline(cfg) -> set[tuple[str, str, str]]:
    path = cfg.project / BASELINE
    if not path.exists():
        return set()
    return {tuple(x) for x in json.loads(path.read_text(encoding="utf-8"))}


def write_baseline(cfg, errors: list[tuple[str, str, str]]) -> Path:
    path = cfg.project / BASELINE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted({tuple(e) for e in errors}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def contract_changes(cfg, p: Project, base: str) -> list[str]:
    """Onay gerektiren değişiklikler: flows.yaml, taban listesinin büyümesi, akış testinin değişmesi ya da silinmesi."""
    out = []
    files = changed_files(cfg, base)
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    for f in files:
        if f.startswith(src_prefix) and f.endswith("/flows.yaml"):
            out.append(f"akış sözleşmesi değişti: {f}")
    if BASELINE in files:
        old = subprocess.run(["git", "show", f"{base}:{BASELINE}"], cwd=cfg.project, capture_output=True, text=True)
        before = {tuple(x) for x in json.loads(old.stdout)} if old.returncode == 0 and old.stdout.strip() else set()
        grown = load_baseline(cfg) - before
        if grown:
            out.append(f"taban listesi {len(grown)} ihlal büyüdü")
    # Tabandaki akışların sonuç testleri değişti ya da silindi mi
    old_flows = []
    for path in subprocess.run(["git", "ls-tree", "-r", "--name-only", base, src_prefix + "features/"], cwd=cfg.project,
                               capture_output=True, text=True).stdout.split():
        if path.endswith("/flows.yaml"):
            text = subprocess.run(["git", "show", f"{base}:{path}"], cwd=cfg.project, capture_output=True, text=True).stdout
            try:
                data = cfg.parse_yaml(text) or {}
            except ValueError:
                continue
            for spec in data.values():
                if isinstance(spec, dict):
                    for oc in (spec.get("outcomes") or {}).values():
                        if isinstance(oc, dict) and oc.get("test"):
                            old_flows.append(str(oc["test"]))
    if not old_flows:
        return out
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_tests = [f for f in files if f.startswith(troot) and f.endswith(".py")]
    for f in changed_tests:
        old = subprocess.run(["git", "show", f"{base}:{f}"], cwd=cfg.project, capture_output=True, text=True)
        if old.returncode != 0:
            continue
        before = _test_bodies(old.stdout)
        after = _test_bodies((cfg.project / f).read_text(encoding="utf-8")) if (cfg.project / f).exists() else {}
        for name in old_flows:
            if name in before and before[name] != after.get(name):
                out.append(f"akış testi {'silindi' if name not in after else 'değişti'}: {f}::{name}")
    return out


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


def api(p: Project, pkg: str) -> list[str]:
    """Paketin dışa açık yüzeyi (__all__) imzalarıyla: kullanmak için dosyasını açmak gerekmez."""
    pkg = pkg.rstrip("/")
    mod = p.idx.by_path.get(pkg)
    if mod is None:
        near = sorted(k for k, m in p.idx.by_path.items() if m.is_pkg and k.count("/") == 1 and pkg.split("/")[-1][:4] in k)
        return [f"{pkg}: paket yok" + (f"; yakın: {', '.join(near[:5])}" if near else "; liste: crew layout anchor")]
    out = [f"{pkg}  {mod.doc or '(amaç yok)'}"]
    if not mod.all:
        # __all__ bildirmeyen paket (core gibi): alt modüllerin açık adları
        for sub in sorted((m for k, m in p.idx.by_path.items() if k.startswith(pkg + "/") and not m.is_pkg), key=lambda m: m.rel):
            for node in [*sub.classes.values(), *sub.funcs.values()]:
                if not node.name.startswith("_"):
                    out += _class_lines(node, sub.rel) if isinstance(node, ast.ClassDef) else [f"{_named(node, False)}  {sub.rel}:{node.lineno}"]
        return out[:CAP] if len(out) > 1 else out + ["  __all__ yok ve açık ad yok"]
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
        if f["id"] == name or f["id"].startswith(name + "."):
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
    for name, value in values.items():
        http = status.get(value)
        out.append(f"{name} = {value} → {http if http is not None else 'HTTP yok (STATUS dışı)'}" + (f"; atan {', '.join(raised[name][:3])}" if raised.get(name) else "; atılmıyor"))
        for f in (f for f in p.flows if f["id"].startswith(feature + ".")):
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            for branch, oc in (spec.get("outcomes") or {}).items():
                if isinstance(oc, dict) and str(oc.get("error")) in (name, value):
                    rows = p.tests.get(str(oc.get("test")))
                    out.append(f"    {f['id']}#{branch} → {oc.get('test')}" + (f"  {rows[0][0]}:{rows[0][2]}" if rows else "  (test yok)"))
    return out
