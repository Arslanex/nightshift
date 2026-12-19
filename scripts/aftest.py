"""Türetilmiş dosyalar: test eşlemesi.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── testler ─────────────────────────────────────────────────────────────────────────────────────
def _segments(path: str) -> list[str]:
    return [s for s in path.split("?")[0].split("/") if s]


def _path_match(route: list[str], probe: list[str]) -> bool:
    return len(route) == len(probe) and all(
        a == b or a.startswith("{") or b.startswith("{") for a, b in zip(route, probe))


def test_files(cfg, am) -> list[dict]:
    """Test dosyaları: tür, test sayısı, dizgeler (f-string değişkenleri {} olur) ve adlar."""
    cache = cfg.__dict__.get("_test_files")
    if cache is not None:
        return cache
    root = am.tests_root(cfg)
    out, shared = [], {}   # conftest.py fixture'ları: her test dosyasına adıyla katılır
    for path in sorted(root.rglob("conftest.py")) if root.is_dir() else []:
        try:
            for k, v in _helpers(ast.parse(path.read_text(encoding="utf-8", errors="replace"))).items():
                shared[k] = shared.get(k, set()) | v
        except SyntaxError:
            pass
    for path in sorted(root.rglob("test_*.py")) if root.is_dir() else []:
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        sub = path.relative_to(root).parts
        kind = sub[0] if len(sub) > 1 else "kök"
        strings, names = set(), _names(tree)
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                strings.add(n.value)
            elif isinstance(n, ast.JoinedStr):
                strings.add("".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values))
        count = sum(1 for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"))
        out.append({"rel": path.relative_to(cfg.project).as_posix(), "kind": kind, "count": count,
                    "paths": [_segments(s) for s in strings if s.startswith("/")], "strings": strings, "names": names,
                    "funcs": _test_funcs(tree, shared)})
    cfg.__dict__["_test_files"] = out
    return out


def _names(node) -> set[str]:
    """Gövdedeki adlar; `uow.users.insert` için ayrıca alıcısıyla çift (`users.insert`)."""
    attrs = [n for n in ast.walk(node) if isinstance(n, ast.Attribute)]
    pairs = {f"{v.id if isinstance(v, ast.Name) else v.attr}.{n.attr}" for n in attrs if isinstance(v := n.value, (ast.Name, ast.Attribute))}
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {n.attr for n in attrs} | pairs


def attr_types(p) -> dict[str, set[str]]:
    """Sınıf adı -> örneğinin tutulduğu nitelik adları: yöntemlerde `self.users: UsersRepo = UsersRepo(...)`, sınıf
    gövdesinde `users: UsersRepo`. Yerel değişken sayılmaz; birden çok sınıfı tutan nitelik adı (`self.repo`) sınıfı
    göstermez. Belirsiz yöntem adında testin `uow.users.insert(...)` kullanımı sınıfı böyle gösterir."""
    held: dict[str, set[str]] = {}   # nitelik adı -> tuttuğu sınıflar
    for m in p.idx.by_path.values():
        for c in m.classes.values():
            nodes = [n for n in c.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
            nodes += [n for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(f)
                      if isinstance(n, (ast.Assign, ast.AnnAssign))]
            for n in nodes:
                target = n.target if isinstance(n, ast.AnnAssign) else n.targets[0] if len(n.targets) == 1 else None
                if isinstance(target, ast.Name) and n in c.body:
                    attr = target.id
                elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
                    attr = target.attr
                else:
                    continue
                for k in ([n.annotation] if isinstance(n, ast.AnnAssign) else []) + ([n.value.func] if isinstance(n.value, ast.Call) else []):
                    if isinstance(k, ast.Name):   # tip ya da kurucu çağrısı; düz değişken (`self.media = media`) sınıf değil
                        held.setdefault(attr, set()).add(k.id)
    out: dict[str, set[str]] = {}
    for attr, classes in held.items():
        if len(classes) == 1:
            out.setdefault(next(iter(classes)), set()).add(attr)
    return out


def _helpers(tree) -> dict[str, set[str]]:
    fn = (ast.FunctionDef, ast.AsyncFunctionDef)
    return {n.name: _names(n) for n in tree.body if isinstance(n, fn) and not n.name.startswith("test_")}


def _test_funcs(tree, conftest: dict[str, set[str]] | None = None) -> list[set[str]]:
    """Test işlevi başına gövdede geçen adlar. Aynı sınıfın test olmayan yöntemleri (setUp), testin adıyla andığı
    (çağırdığı ya da parametre olarak aldığı) aynı dosyadaki yardımcılar ve conftest fixture'ları teste katılır."""
    fn = (ast.FunctionDef, ast.AsyncFunctionDef)
    helpers = {**(conftest or {}), **_helpers(tree)}
    out = []

    def add(t, shared: set[str]) -> None:
        got, seen = _names(t) | shared | {a.arg for a in t.args.args}, set()
        while todo := [x for x in got if x in helpers and x not in seen]:   # fixture'ı isteyen fixture da katılır
            seen |= set(todo)
            got = got.union(*(helpers[x] for x in todo))
        out.append(got)
    for n in tree.body:
        if isinstance(n, fn) and n.name.startswith("test_"):
            add(n, set())
        elif isinstance(n, ast.ClassDef):
            shared = set().union(*[_names(m) for m in n.body if isinstance(m, fn) and not m.name.startswith("test_")])
            for m in n.body:
                if isinstance(m, fn) and m.name.startswith("test_"):
                    add(m, shared)
    return out


def op_tests(files: list[dict], name: str, ambiguous: bool = True, aliases: frozenset[str] | set[str] = frozenset()) -> dict[str, int]:
    """İşlemi adıyla kullanan test işlevleri, türe göre sayı. Yöntemin adı belirsizse (başka sınıfta ya da yerleşik
    tiplerde de var) sınıf adı ya da sınıfın tutulduğu nitelikle çağrı (`uow.users.insert`, aliases) aynı test işlevinde
    geçmeli; değilse `uow.media.newest(...)` gibi kullanım yeter.
    Dolaylı test (işlemi çağıran başka işlemin testi) sayılmaz."""
    cls, _, short = name.rpartition(".")
    out: dict[str, int] = {}
    for f in files:
        n = sum(1 for got in f["funcs"] if short in got and (not cls or not ambiguous or cls in got
                                                             or any(f"{a}.{short}" in got for a in aliases)))
        if n:
            out[f["kind"]] = out.get(f["kind"], 0) + n
    return out


def entry_tests(e: dict, files: list[dict]) -> dict[str, int]:
    """Girişe dokunan test dosyaları, türe göre sayı. HTTP: yol eşleşmesi; CLI: komut sözcükleri ya da işleyici adı;
    iş: iş adı dizgesi ya da runner metodu."""
    out: dict[str, int] = {}
    if e["kind"] == "http":
        route = _segments(e["name"].split(" ", 1)[1])
        hit = lambda f: any(_path_match(route, s) for s in f["paths"])
    elif e["kind"] == "cli":
        words = e["name"].split()
        hit = lambda f: e["func"] in f["names"] or (len(words) > 0 and all(w in f["strings"] for w in words))
    else:
        cls_meth = [k.split(".") for k in e["where"]]
        hit = lambda f: e["name"] in f["strings"] or any(c in f["names"] and m in f["names"] for c, m in cls_meth)
    for f in files:
        if f["count"] and hit(f):
            out[f["kind"]] = out.get(f["kind"], 0) + 1
    return out

