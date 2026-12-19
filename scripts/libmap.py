"""lib katmanının analizi (backend, Python): saflık (L1), dış paket (L2), motor katmanı (L4), iç döngü (LY), tip yolu (LT),
aşama/modül haritası, port uygulayıcıları ve yüzey. check (layout.py) ve paket kartı (archfacts.py) aynı sonucu kullanır.
Her fonksiyon archmap Index'i (idx) ve archmap modülünü (am) alır; dosya okumaz."""
import ast
import sys

FACADE, TESTING, ROOT_SKIP = "engine", "testing", ("engine", "testing")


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
                   and m.path.split("/")[2] != TESTING})


def helpers(idx, pkg: str) -> list[str]:
    """Kök yardımcısı: kökteki modül (engine, testing ve __init__ hariç)."""
    return sorted(m.path.split("/")[2] for m in _mods(idx, pkg)
                  if not m.is_pkg and m.path.count("/") == 2 and m.path.split("/")[2] not in ROOT_SKIP)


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


# ── L4 motor katmanı, LY döngü ──────────────────────────────────────────────────────────────
def _reached(idx, tpath: str, tname: str | None) -> str:
    """Import satırının gerçekten yüklediği modül: `from .a import b` b bir modülse a/b, değilse a."""
    if tname and f"{tpath}/{tname}" in idx.by_path:
        return f"{tpath}/{tname}"
    return tpath


def layering(idx, am, pkg: str) -> list[tuple[str, str, str]]:
    """L4: (dosya, hedef, neden). Yalnız aşaması olan paketlerde (motor düzeni)."""
    st = set(stages(idx, pkg))
    if not st:
        return []
    out = []
    for m in _mods(idx, pkg):
        rest = m.path[len(pkg) + 1:].split("/") if m.path != pkg else []
        if rest and rest[0] in st:
            role = "stage"
        elif rest == [FACADE]:
            role = "facade"
        elif rest == [TESTING] or not rest:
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
                elif t == [FACADE]:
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
    for c in sorted({m.path for m in _mods(idx, pkg) if m.is_pkg}):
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
    testing = idx.by_path.get(f"{pkg}/{TESTING}")
    for m in _mods(idx, pkg):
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
            elif name.endswith("Engine") or path == f"{pkg}/{FACADE}" and _meths(node):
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
    st = stages(idx, pkg)
    names, edges = graph(idx, am, pkg)

    def lines(prefix: str) -> int:
        return sum(am.code_lines(m.text, m.tree) for m in idx.mods.values() if m.path == prefix or m.path.startswith(prefix + "/"))

    if st:
        sub = {n: {d for d in edges.get(n, ()) if d in st} for n in st}
        lv, cyc = levels(am, st, sub)
        items = {}
        for s in st:
            gate = idx.by_path.get(f"{pkg}/{s}")
            item = {"lines": lines(f"{pkg}/{s}"), "modules": sum(1 for m in idx.mods.values() if m.path == f"{pkg}/{s}" or m.path.startswith(f"{pkg}/{s}/"))}
            if gate is not None and gate.all:
                item["gate"] = gate.all[:6] + (["…"] if len(gate.all) > 6 else [])
            items[s] = item
        help_ = {h: sorted(s for s in st if h in edges.get(s, ())) for h in helpers(idx, pkg)}
        out = {"levels": lv, "cycles": cyc, "items": items, "helpers": help_}
        if f"{pkg}/{FACADE}" in idx.by_path:
            inside = sorted({t for r, t, _ in layering(idx, am, pkg) if r.endswith(f"/{FACADE}.py")})
            out["facade"] = {"lines": lines(f"{pkg}/{FACADE}"), "reaches_inside": inside}
        return {"stages": out}
    mods = [n for n in names if n not in (TESTING,)]
    sub = {n: {d for d in edges.get(n, ()) if d in mods} for n in mods}
    lv, cyc = levels(am, mods, sub)
    return {"modules": {"levels": lv, "cycles": cyc, "items": {n: {"lines": lines(f"{pkg}/{n}")} for n in mods}}}


def kind(idx, pkg: str) -> str:
    return "engine" if stages(idx, pkg) or f"{pkg}/{FACADE}" in idx.by_path or ports(idx, pkg) else "pure"


_BROAD = frozenset({"Exception", "BaseException", ""})


def _engine_mod(idx, pkg):
    return idx.by_path.get(f"{pkg}/{FACADE}")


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
    for m in _mods(idx, pkg):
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
    if not ports(idx, pkg) or _engine_mod(idx, pkg) is None:
        return []
    mod = _engine_mod(idx, pkg)
    found: list[ast.ClassDef] = []
    for c in mod.classes.values():
        for f in c.body:
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) or f.name.startswith("_"):
                continue
            for name in _return_names(f):
                cls = _pkg_class(idx, pkg, name)
                if cls is not None and not _is_protocol(cls):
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
        rel = next((m.rel for m in _mods(idx, pkg) if cls.name in m.classes), mod.rel)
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
            if not (_handler_names(h) & _BROAD) or _has_raise(h.body):
                continue
            out.append((mod.rel, h.lineno))
    return out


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
