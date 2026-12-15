"""
arch/ altındaki türetilmiş dosyalar: koddan üretilir, elle yazılmaz; `nightshift layout check` her koşuda yeniden türetip
karşılaştırır (uyuşmazsa AR uyarısı). Görev dallarında yazılmaz (paralel dallar aynı dosyayı yazıp birleşmede çakışır):
ana dalda, birleşmeden sonra `nightshift layout facts` ile yenilenir; okuyan ajan önce check'teki AR uyarısına bakar.

  arch/entries.yaml   dışarı açılan her giriş (HTTP, CLI, iş, zamanlanmış iş): kod yeri, auth, akış, test sayısı
  arch/auth.yaml      kimlik doğrulama: mekanizma kanıtları, koruyucular, ara katmanlar, açık uçlar
  arch/tests.yaml     test takımı: türler (unit, integration, e2e, smoke, özel), testi olmayan girişler,
                      verified: yalnız testler gerçekten koşunca yazılır (nightshift layout facts --run)
  arch/runtime.yaml   süreçler, kuyruk (db / redis / kütüphane / özel) ve uyandırma, işler ve zamanlanmış işler

Kimse tahmini "doğru" diye yazmaz: kanıtı olmayan alan boş kalır, her kanıt dosya:satır taşır.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from datetime import date
from pathlib import Path

FILES = ("arch/entries.yaml", "arch/auth.yaml", "arch/tests.yaml", "arch/runtime.yaml")
KNOWN_KINDS = ("unit", "integration", "e2e", "smoke")
AUTH_NAME = re.compile(r"user|admin|auth|actor|session|token|login|principal|account|member|owner|scope|permission|role|staff", re.I)
NOT_GUARD = re.compile(r"_(service|services|repo|client|uow|db|store|limiter|settings|deps)$", re.I)   # servis kurucuları koruyucu değil


def is_guard(name: str) -> bool:
    return bool(AUTH_NAME.search(name)) and not NOT_GUARD.search(name)


def loc(p, rel: str) -> str:
    """Mantıksal yol -> proje köküne göre gerçek yol (okuyan doğrudan açsın)."""
    root = p.cfg.src.relative_to(p.cfg.project).as_posix()
    real = p.cfg.real(rel)
    return f"{root}/{real}" if root not in ("", ".") else real


def q(text) -> str:
    return json.dumps(str(text), ensure_ascii=False)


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


# ── girişler ────────────────────────────────────────────────────────────────────────────────────
def auth_of(e: dict, mw: list[dict]) -> str:
    guards = [g for g in e.get("guards", []) if is_guard(g)]
    path = e["name"].split(" ", 1)[1] if e["kind"] == "http" else ""
    gates = [m["name"] for m in mw if any(path.startswith(pref) for pref in m["prefixes"])]
    if not guards and not gates:
        return "public"
    return " + ".join(guards + [f"mw:{g}" for g in gates])


def flow_of(p, e: dict) -> str:
    entry = e["name"] if e["kind"] == "http" else f"{e['kind']} {e['name']}"
    ids = [f["id"] for f in p.flows if isinstance(f["spec"], dict) and f["spec"].get("entry") == entry]
    return ", ".join(ids) if ids else "-"


def entries_doc(p, am) -> str:
    es = am.entries(p)
    files = test_files(p.cfg, am)
    mw = middleware(p)
    groups: dict[str, dict[str, list[str]]] = {}
    counts: dict[str, int] = {}
    with_flow = untested = 0
    for e in sorted(es, key=lambda e: (e["kind"], e["name"])):
        feats = sorted(set(am.entry_feature(e).values())) or ["-"]
        flow = flow_of(p, e)
        tests = entry_tests(e, files)
        with_flow += flow != "-"
        untested += not tests
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
        parts = [f"at: {q(e['name'])}", f"code: {q(loc(p, e['file']) + ':' + str(e['line']))}"]
        if e["kind"] == "http":
            parts.append(f"auth: {q(auth_of(e, mw))}")
        if e["kind"] != "http" and e["where"]:
            parts.append(f"calls: {q(', '.join(sorted(e['where'])))}")
        parts.append(f"flow: {q(flow)}")
        parts.append("tests: {" + ", ".join(f"{k}: {v}" for k, v in sorted(tests.items())) + "}")
        groups.setdefault(e["kind"], {}).setdefault(",".join(feats), []).append("    - {" + ", ".join(parts) + "}")
    head = ["# Girişler: dışarı açılan her şey, koddan türetilir (nightshift layout facts). Elle düzenleme: check kodla karşılaştırır.",
            "# özet: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
            + f" · akışı olan {with_flow}, akışsız {len(es) - with_flow} · testi bulunmayan {untested}",
            "# tests: girişe dokunan test dosyası sayısı, türe göre (HTTP: yol eşleşmesi; CLI: komut; iş: iş adı/runner)"]
    out = head
    for kind in ["http", "cli", "job", "schedule", *sorted(k for k in groups if k not in ("http", "cli", "job", "schedule"))]:
        if kind not in groups:
            continue
        out.append(f"{kind}:")
        for feat in sorted(groups[kind], key=lambda f: (f == "-", f)):
            out.append(f"  {q(feat) if feat == '-' else feat}:")
            out += groups[kind][feat]
    return "\n".join(out) + "\n"


# ── auth ────────────────────────────────────────────────────────────────────────────────────────
EVIDENCE = (  # (tür, ad/dizge deseni) — kanıt dosya:satır ile yazılır
    ("cookie-session", re.compile(r"^(set_cookie|delete_cookie)$")),
    ("bearer-header", re.compile(r"^(Authorization|Bearer|HTTPBearer|OAuth2PasswordBearer)$")),
    ("jwt", re.compile(r"^(jwt|jose|PyJWT)$")),
    ("api-key", re.compile(r"^(APIKeyHeader|x-api-key|X-API-Key)$", re.I)),
    ("totp", re.compile(r"^(pyotp|totp|TOTP)$")),
    ("oauth", re.compile(r"^(authlib|oauthlib|OAuth)$")),
    ("password-hash", re.compile(r"^(argon2|bcrypt|passlib|PasswordHasher)$")),
)


def middleware(p) -> list[dict]:
    """interface/**/middleware modülleri ve içlerindeki yol önekleri (/v1/admin gibi)."""
    out = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("interface/") or "middleware" not in mod.path.split("/"):
            continue
        if mod.is_pkg:
            continue
        prefixes = set()
        for n in ast.walk(mod.tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "startswith" and n.args:
                a = n.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    prefixes.add(a.value)
                elif isinstance(a, ast.Name):
                    hit = p.idx.lookup(mod, a.id)
                    val = _const(p, hit[0], hit[1] or a.id) if hit else None
                    val = val if val is not None else _const(p, mod.path, a.id)
                    if isinstance(val, str):
                        prefixes.add(val)
        out.append({"name": mod.path.rsplit("/", 1)[1], "at": f"{loc(p, mod.rel)}:1",
                    "prefixes": sorted(x for x in prefixes if x.startswith("/"))})
    return out


def _const(p, path: str, name: str):
    mod = p.idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Constant) and any(
                isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
            return n.value.value
    return None


def auth_doc(p, am) -> str:
    http = [e for e in am.entries(p) if e["kind"] == "http"]
    mw = middleware(p)
    evidence: dict[str, list[str]] = {}
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        for n in ast.walk(mod.tree):
            word = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else \
                n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 40 else \
                n.names[0].name.split(".")[0] if isinstance(n, (ast.Import, ast.ImportFrom)) and n.names and isinstance(n, ast.Import) else \
                (n.module or "").split(".")[0] if isinstance(n, ast.ImportFrom) else None
            if not word:
                continue
            for kind, pat in EVIDENCE:
                if pat.match(word):
                    where = f"{loc(p, mod.rel)}:{getattr(n, 'lineno', 1)}"
                    lst = evidence.setdefault(kind, [])
                    if len(lst) < 3 and not any(x.split(":")[0] == where.split(":")[0] for x in lst):
                        lst.append(where)
    guards: dict[str, int] = {}
    public, optional = [], []
    for e in http:
        a = auth_of(e, mw)
        if a == "public":
            public.append(e["name"])
        for g in e.get("guards", []):
            if is_guard(g):
                guards[g] = guards.get(g, 0) + 1
                if g.startswith("optional"):
                    optional.append(e["name"])
    out = ["# Kimlik doğrulama, koddan türetilir (nightshift layout facts). mechanism yalnız kanıttır; hangi stratejinin",
           "# geçerli olduğu insan kararıdır ve arch/decisions.yaml'a yazılır.",
           f"# özet: {len(http)} HTTP ucu · koruyuculu {len(http) - len(public)} · açık {len(public)} · isteğe bağlı oturum {len(set(optional))}",
           "mechanism:"]
    if evidence:
        for kind in sorted(evidence):
            out.append(f"  {kind}: [{', '.join(q(x) for x in evidence[kind])}]")
    else:
        out[-1] = "mechanism: {}"
    out.append("guards:" if guards else "guards: {}")
    for g in sorted(guards, key=lambda g: (-guards[g], g)):
        out.append(f"  {g}: {guards[g]}")
    out.append("middleware:" if mw else "middleware: []")
    for m in mw:
        out.append(f"  - {{name: {m['name']}, at: {q(m['at'])}, prefixes: [{', '.join(q(x) for x in m['prefixes'])}]}}")
    out.append("public:" if public else "public: []")
    out += [f"  - {q(x)}" for x in sorted(public)]
    return "\n".join(out) + "\n"


# ── testler (takım) ─────────────────────────────────────────────────────────────────────────────
def tests_doc(p, am, verified: str = "") -> str:
    files = test_files(p.cfg, am)
    kinds: dict[str, list[int]] = {}
    for f in files:
        k = kinds.setdefault(f["kind"], [0, 0])
        k[0] += 1
        k[1] += f["count"]
    es = am.entries(p)
    untested = sorted(f"{e['name'] if e['kind'] == 'http' else e['kind'] + ' ' + e['name']}" for e in es if not entry_tests(e, files))
    branches = missing = 0
    for fl in p.flows:
        spec = fl["spec"] if isinstance(fl["spec"], dict) else {}
        for oc in (spec.get("outcomes") or {}).values():
            if isinstance(oc, dict):
                branches += 1
                missing += str(oc.get("test")) in ("eksik", "TODO", "None") or not p.tests.get(str(oc.get("test")))
    out = ["# Test takımı, koddan türetilir (nightshift layout facts). verified yalnız testler koşunca yazılır (nightshift layout facts --run).",
           f"# özet: {sum(v[0] for v in kinds.values())} dosya, {sum(v[1] for v in kinds.values())} test · "
           f"testi bulunmayan giriş {len(untested)}/{len(es)} · testi bulunmayan akış dalı {missing}/{branches}",
           f"root: {q(am.tests_root(p.cfg).relative_to(p.cfg.project).as_posix())}",
           "kinds:"]
    for k in [*[k for k in KNOWN_KINDS if k in kinds], *sorted(k for k in kinds if k not in KNOWN_KINDS)]:
        files_n, tests_n = kinds[k]
        out.append(f"  {k}: {{files: {files_n}, tests: {tests_n}}}" + ("" if k in KNOWN_KINDS else "   # özel"))
    out.append("untested_entries:" if untested else "untested_entries: []")
    out += [f"  - {q(x)}" for x in untested]
    out.append(verified.rstrip() if verified.strip() else "verified: {}   # testler bu araçla henüz koşulmadı: hiçbir şey doğrulanmış sayılmaz")
    return "\n".join(out) + "\n"


def split_verified(text: str) -> tuple[str, str]:
    """tests.yaml'ı türetilmiş kısım ve verified bloğu olarak ayırır (verified karşılaştırılmaz, korunur)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("verified:"):
            return "\n".join(lines[:i]), "\n".join(lines[i:])
    return text, ""


def run_kind(p, am, kind: str) -> str:
    """Bir test türünü koşar, verified satırını döner."""
    tpl = (p.cfg.manifest.get("tests") or {}).get("run")
    if not tpl:
        raise ValueError("architecture.yaml tests.run tanımlı değil")
    root = am.tests_root(p.cfg) / kind
    if not root.is_dir():
        raise ValueError(f"test türü yok: {kind}")
    target = root.relative_to(p.cfg.project).as_posix()
    res = subprocess.run(tpl.replace("{ids}", target), shell=True, cwd=p.cfg.project, capture_output=True, text=True)
    tail = [line for line in (res.stdout + res.stderr).splitlines() if line.strip()]
    summary = next((line.strip("= ") for line in reversed(tail) if re.search(r"\d+ (passed|failed|error)", line)), tail[-1] if tail else "")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=p.cfg.project, capture_output=True, text=True).stdout.strip() or "-"
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=p.cfg.project, capture_output=True, text=True).stdout.strip())
    result = "geçti" if res.returncode == 0 else "kaldı"
    return (f"  {kind}: {{result: {result}, summary: {q(summary[:120])}, commit: {q(commit + ('+değişiklik' if dirty else ''))}, "
            f"date: {q(date.today().isoformat())}}}")


# ── çalışma zamanı ──────────────────────────────────────────────────────────────────────────────
QUEUE = (  # (arka uç, desen) — kuyruk kanıtı
    ("db", re.compile(r"^(skip_locked|with_for_update|FOR UPDATE SKIP LOCKED)$", re.I)),
    ("redis", re.compile(r"^(lpush|rpush|brpop|blpop|xadd|xreadgroup|blmove)$")),
    ("library", re.compile(r"^(celery|rq|arq|dramatiq|kombu|aio_pika|aiokafka|taskiq|huey)$")),
)
WAKE = (
    ("pg-notify", re.compile(r"(^|\W)(LISTEN|NOTIFY|pg_notify|add_listener)(\W|$)")),
    ("redis-pubsub", re.compile(r"^(publish|subscribe|pubsub)$")),
)


def _words(mod):
    for n in ast.walk(mod.tree):
        if isinstance(n, ast.Name):
            yield n.id, n
        elif isinstance(n, ast.Attribute):
            yield n.attr, n
        elif isinstance(n, ast.keyword) and n.arg:
            yield n.arg, n.value
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 200:
            yield n.value, n
        elif isinstance(n, ast.Import):
            for a in n.names:
                yield a.name.split(".")[0], n
        elif isinstance(n, ast.ImportFrom) and n.module:
            yield n.module.split(".")[0], n


def runtime_doc(p, am) -> str:
    found: dict[str, list[str]] = {}
    wake: dict[str, list[str]] = {}
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        for word, node in _words(mod):
            for table, pats in ((found, QUEUE), (wake, WAKE)):
                for kind, pat in pats:
                    if (pat.search(word) if table is wake else pat.match(word)):
                        where = f"{loc(p, mod.rel)}:{getattr(node, 'lineno', 1)}"
                        lst = table.setdefault(kind, [])
                        if len(lst) < 3 and not any(x.split(":")[0] == where.split(":")[0] for x in lst):
                            lst.append(where)
    procs = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        top = mod.path.split("/")[0]
        if top not in ("interface", "worker") or mod.is_pkg:
            continue
        main = any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test) for n in mod.tree.body)
        app = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("FastAPI", "Flask", "Starlette")
                  for n in ast.walk(mod.tree))
        if main or app:
            name = "api" if app else mod.path.split("/")[1] if top == "interface" and len(mod.path.split("/")) > 2 else top
            procs.append((name, loc(p, mod.rel)))
    jobs = [e for e in am.entries(p) if e["kind"] in ("job", "schedule")]
    out = ["# Çalışma zamanı, koddan türetilir (nightshift layout facts): süreçler, kuyruk, işler. Kanıtı olmayan alan boştur;",
           "# kuyruğun türü kanıtlardan okunur, karar değildir (değişiklik arch/decisions.yaml'a).",
           "processes:" if procs else "processes: {}"]
    seen = set()
    for name, rel in procs:
        key = name if name not in seen else f"{name}_{len(seen)}"
        seen.add(key)
        out.append(f"  {key}: {{entry: {q(rel)}}}")
    backends = sorted(found)
    out.append(f"queue:")
    out.append(f"  backend: {q(', '.join(backends) if backends else '-')}   # db: tablo + SKIP LOCKED talep; redis: liste/akış; library: kuyruk kütüphanesi")
    out.append("  evidence:" if found else "  evidence: {}")
    for k in backends:
        out.append(f"    {k}: [{', '.join(q(x) for x in found[k])}]")
    out.append("  wake:" if wake else "  wake: {}   # uyandırma kanıtı yok: yoklama")
    for k in sorted(wake):
        out.append(f"    {k}: [{', '.join(q(x) for x in wake[k])}]")
    for kind in ("job", "schedule"):
        rows = sorted((e for e in jobs if e["kind"] == kind), key=lambda e: e["name"])
        out.append(f"{kind}s:" if rows else f"{kind}s: []")
        for e in rows:
            feats = sorted(set(am.entry_feature(e).values())) or ["-"]
            out.append(f"  - {{name: {q(e['name'])}, runs: {q(', '.join(sorted(e['where'])))}, feature: {q(','.join(feats))}, "
                       f"code: {q(loc(p, e['file']) + ':' + str(e['line']))}, flow: {q(flow_of(p, e))}}}")
    services, scripts = _deploymap().test_services(p.cfg.project)
    services = [s for s in services if s["ports"]]
    out.append("services:   # makinede port yayımlayan test/geliştirme servisleri (CI iş servisleri, development compose)"
               if services else "services: {}   # CI'da ya da development compose'da port yayımlayan servis yok")
    for s in services:
        ports = ", ".join(q(f"{h}:{c}") for h, c in s["ports"])
        out.append(f"  {s['name']}: {{image: {q(s['image'] or '-')}, ports: [{ports}], from: [{', '.join(q(x) for x in s['sources'])}]}}")
    out.append("start:   # servisleri başlatan betikler" if scripts else "start: []")
    for s in scripts:
        out.append(f"  - {{script: {q(s['script'])}, starts: [{', '.join(q(x) for x in s['starts'])}]}}")
    return "\n".join(out) + "\n"


def _deploymap():
    import importlib.util
    spec = importlib.util.spec_from_file_location("nightshift_deploymap_facts", Path(__file__).with_name("deploymap.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── paket kartları ──────────────────────────────────────────────────────────────────────────────
PKG_DIR = "arch/packages"
CARD_LAYERS = ("infra", "lib", "features")     # okuma sırası: önce alttakiler
HUMAN = ("contracts", "notes")                 # insanın yazdığı: yeniden üretimde korunur
OPS_CAP = 60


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


def card_path(pkg: str) -> str:
    return f"{PKG_DIR}/{pkg.replace('/', '.')}.yaml"


def packages(p) -> list[str]:
    """Kartı tutulan paketler, okuma sırasıyla: infra, lib, sonra feature'lar (kullanılan, kullanandan önce)."""
    inv = p.cfg.inventory
    return ([f"infra/{n}" for n in inv.get("infra", [])] + [f"lib/{n}" for n in inv.get("lib", [])]
            + [f"features/{n}" for n in reversed(inv.get("features", []))])


def _pkg_mods(p, pkg: str) -> list:
    return sorted((m for k, m in p.idx.by_path.items() if k == pkg or k.startswith(pkg + "/")), key=lambda m: m.rel)


def package_hash(p, pkg: str) -> str:
    """Paketin sınırının özeti: onay açıklamayı değil sınırı onaylar. Genel işlemlerin ve dışa açılan tiplerin imzaları
    (portlar dahil), projedeki diğer paketlere ve dış paketlere bağımlılık adları; feature'da akış dosyaları. Gövde değişikliği kartı
    bayatlatmaz; yeni ya da değişen işlem, yeni bağımlılık bayatlatır."""
    import hashlib
    sigs = p.boundary(pkg)
    deps = sorted(p.graph()[0].get(pkg, set())) + sorted(_externals(p, pkg))
    return hashlib.sha1(json.dumps([sorted(sigs.items()), deps], ensure_ascii=False).encode() + _flow_bytes(p, pkg)).hexdigest()[:12]


def _flow_bytes(p, pkg: str) -> bytes:
    """Feature'ın akış dosyaları: akış niyeti de onayın parçası (akış dosyası değişirse kart bayatlar)."""
    flows = p.cfg.project / "arch" / "flows" / pkg.split('/', 1)[1] if pkg.startswith("features/") else None
    return b"".join(b"flows\0" + f.relative_to(flows).as_posix().replace("/", ".").encode() + b"\0" + f.read_bytes()
                    for f in (sorted(flows.rglob("*.yaml")) if flows and flows.is_dir() else []))


def _legacy_package_hash(p, pkg: str) -> str:
    """0.x özeti (bütün kodun sözdizim ağacı): bununla onaylanmış kart bayat görünmez; yeni onay yeni özeti yazar."""
    import ast
    import hashlib
    h = hashlib.sha1()
    for m in _pkg_mods(p, pkg):
        try:
            tree = ast.parse(m.text)
            for node in ast.walk(tree):
                body = getattr(node, "body", None)
                if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and \
                        isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                    node.body = body[1:] or [ast.Pass()]
            text = ast.dump(tree)
        except SyntaxError:
            text = m.text
        h.update(m.rel.encode() + b"\0" + text.encode() + b"\0")
    h.update(_flow_bytes(p, pkg))
    return h.hexdigest()[:12]


def _stdlib() -> set[str]:
    import sys
    return set(getattr(sys, "stdlib_module_names", ())) | {"__future__", "typing_extensions"}


def _externals(p, pkg: str) -> list[str]:
    std, own = _stdlib(), p.cfg.pkgname
    out = set()
    for m in _pkg_mods(p, pkg):
        for n in ast.walk(m.tree):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else \
                [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
            for name in names:
                top = name.split(".")[0]
                if top not in std and top != own:
                    out.add(top)
    return sorted(out)


LOCKS = ("uv.lock", "poetry.lock", "requirements.txt")
IMPORT_AS = {"yaml": "pyyaml", "jwt": "pyjwt", "PIL": "pillow", "dateutil": "python-dateutil", "dotenv": "python-dotenv",
             "bs4": "beautifulsoup4", "attr": "attrs", "magic": "python-magic", "multipart": "python-multipart",
             "argon2": "argon2-cffi"}


def versions(p) -> dict[str, str]:
    """Kurulu sürümler kilit dosyasından (kaynak kökünden proje köküne ilk bulunan): dağıtım adı -> sürüm.
    Kütüphane API'si model bilgisinden değil bu sürümden okunur."""
    cached = getattr(p, "_versions", None)
    if cached is not None:
        return cached
    out: dict[str, str] = {}
    here = p.cfg.src
    while True:
        for name in LOCKS:
            f = here / name
            if f.exists() and not out:
                text = f.read_text(encoding="utf-8", errors="replace")
                if name == "requirements.txt":
                    pairs = re.findall(r"(?m)^([A-Za-z0-9_.\-]+)\s*==\s*([^\s;#]+)", text)
                else:
                    pairs = re.findall(r'(?m)^name = "([^"]+)"\nversion = "([^"]+)"', text)
                out = {re.sub(r"[_.]+", "-", k).lower(): v for k, v in pairs}
        if out or here == p.cfg.project or here.parent == here:
            break
        here = here.parent
    p._versions = out
    return out


def with_version(p, name: str) -> str:
    v = versions(p).get(re.sub(r"[_.]+", "-", IMPORT_AS.get(name, name)).lower())
    return f"{name} {v}" if v else name


def _raises(fn) -> list[str]:
    out = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Raise) and n.exc is not None:
            exc = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
            name = exc.id if isinstance(exc, ast.Name) else exc.attr if isinstance(exc, ast.Attribute) else None
            code = None
            if isinstance(n.exc, ast.Call) and n.exc.args and isinstance(n.exc.args[0], ast.Attribute):
                code = n.exc.args[0].attr
            label = code or name
            if label and label not in out:
                out.append(label)
    return out


def users_of(p, pkg: str, op: str) -> list[str]:
    """İşlemi adıyla kullanan paket dışı paketler (ada göre, yaklaşık)."""
    short = op.rpartition(".")[2]
    return sorted(k for k, names in _outside_refs(p, pkg).items() if short in names)


def _outside_refs(p, pkg: str) -> dict[str, set[str]]:
    """Paket dışındaki modüller: paketten bir şey import eden her modülün kullandığı adlar -> o modülün paketi."""
    cache = p.__dict__.setdefault("_outside_refs", {})
    if pkg in cache:
        return cache[pkg]
    out: dict[str, set[str]] = {}
    for m in p.idx.mods.values():
        if m.path == pkg or m.path.startswith(pkg + "/"):
            continue
        if not any(t[0] == pkg or t[0].startswith(pkg + "/") for t in m.imports.values()):
            continue
        key = "/".join(m.path.split("/")[:2])
        names = out.setdefault(key, set())
        for n in ast.walk(m.tree):
            if isinstance(n, ast.Name):
                names.add(n.id)
            elif isinstance(n, ast.Attribute):
                names.add(n.attr)
    cache[pkg] = out
    return out


def _flow_calls(p) -> dict[str, list[str]]:
    """İşlem adı (Sınıf.metot ya da fonksiyon) -> adımlarında geçtiği akışlar."""
    cache = p.__dict__.get("_flow_calls")
    if cache is None:
        cache = {}
        for f in p.flows:
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            for st in spec.get("steps") or []:
                for name in str(st.get("call", "")).split(", ") if isinstance(st, dict) else []:
                    if name and f["id"] not in cache.setdefault(name, []):
                        cache[name].append(f["id"])
            svc = str(spec.get("service", ""))
            if svc and f["id"] not in cache.setdefault(svc, []):
                cache[svc].append(f["id"])
        p.__dict__["_flow_calls"] = cache
    return cache


def _kind(p, pkg: str, ports: dict, externals: list[str]) -> str:
    layer = pkg.split("/")[0]
    if layer == "features":
        return "feature"
    if layer == "lib":
        return libmap().kind(p.idx, pkg)
    if ports:
        return "engine"
    if layer == "infra":
        data = any(len(m.path.split("/")) >= 4 and m.path.split("/")[2] in ("repos", "models", "collections") for m in _pkg_mods(p, pkg))
        return "data" if data else "adapter"
    return "pure"


def _ports(p, pkg: str) -> dict[str, list[str]]:
    """Paketin tanımladığı Protocol'ler -> aynı metotları taşıyan dış sınıflar (sağlayan aday)."""
    out = {}
    for m in _pkg_mods(p, pkg):
        for c in m.classes.values():
            if not any(ast.unparse(b).split("[")[0].endswith("Protocol") for b in c.bases):
                continue
            meths = {f.name for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}
            if not meths:
                continue
            prov = sorted(f"{'/'.join(o.path.split('/')[:2])}:{k.name}" for o in p.idx.mods.values()
                          if not (o.path == pkg or o.path.startswith(pkg + "/")) and o.path.split("/")[0] in ("features", "infra", "interface", "worker")
                          for k in o.classes.values()
                          if meths <= {f.name for f in k.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))})
            out[c.name] = prov[:4]
    return out


def load_card(cfg, pkg: str) -> dict:
    """Paket kartı; yoksa, bozuksa ya da eşleme değilse boş."""
    path = cfg.project / card_path(pkg)
    if not path.exists():
        return {}
    try:
        data = cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _flow(v) -> str:
    """Kısa akış biçimi (tek satır YAML): sayı ve true çıplak, ad gerekirse tırnaklı."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_flow_key(k)}: {_flow(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_flow(x) for x in v) + "]"
    return _flow_key(str(v))


def _flow_key(k: str) -> str:
    plain = re.fullmatch(r"[A-Za-z_][\w]*", k) and k.lower() not in ("null", "true", "false", "yes", "no", "on", "off")
    return k if plain else q(k)


def concepts_block(p, am, pkg: str) -> list[str]:
    """Kavram haritası (yalnız feature): koddan; elle yazılmaz, onay (review) bunu kapsamaz."""
    if not pkg.startswith("features/"):
        return []
    cmap = am.concept_map(p.idx, pkg.split("/", 1)[1], am._max_lines(p.cfg))
    if not cmap:
        return []   # alt paketi olmayan (düz) feature: harita yok, kart değişmez
    out = ["concepts:   # koddan (nightshift layout facts). levels: her seviye yalnız alttakileri import eder; lines: kod satırı",
           f"  levels: {_flow(cmap['levels'])}",
           f"  cycles: {_flow(cmap['cycles'])}",
           "  items:"]
    out += [f"    {_flow_key(c)}: {_flow(item)}" for c, item in cmap["items"].items()]
    return out


def lib_block(p, am, pkg: str) -> list[str]:
    """lib bölümü (yalnız lib): yüzey, saflık, aşama/modül haritası, tip dolaşımı. Koddan; onay kapsamaz."""
    if not pkg.startswith("lib/"):
        return []
    lm = libmap()
    surf = {k: v for k, v in lm.surface(p.idx, pkg).items() if v}
    cross = [x for x in lm.crossings(p.idx, am) if x["lib"] == pkg or pkg in x["lib"].split(", ")]
    consumers = sorted({am.pkg_key(m.path) for m in p.idx.mods.values() if not m.path.startswith("lib/") and am.pkg_key(m.path)
                        and any(idx_hit.startswith(pkg + "/") or idx_hit == pkg
                                for idx_hit in (p.idx.resolve(t, n)[0] for t, n in m.imports.values()))})
    out = ["lib:   # koddan (nightshift layout facts). lines: kod satırı; levels: her seviye yalnız alttakileri import eder",
           f"  surface: {_flow(surf)}",
           f"  purity: {_flow(lm.purity(p.idx, pkg))}"]
    for key, val in lm.stage_map(p.idx, am, pkg).items():
        out.append(f"  {key}:")
        out += [f"    {k}: {_flow(v)}" for k, v in val.items()]
    out.append("  types_crossing: " + _flow({
        "consumers": consumers,
        "off_path": sorted({x["via"] for x in cross if x["kind"] == "via"}),
        "reexported_by": sorted({x["via"] for x in cross if x["kind"] == "reexport"}),
        "interface": sorted({x["rel"] for x in cross if x["kind"] == "interface"})}))
    return out


def package_card(p, am, pkg: str) -> str:
    """Bir paketin kartı: amaç, tür, bağımlılıklar, portlar, dışarıdan kullanılan işlemler (girdi, çıktı, hata, etki, kullanan
    akışlar ve paketler, test) ve gözden geçirme durumu. İnsan alanları (contracts, notes, review) korunur."""
    old = load_card(p.cfg, pkg)
    uses, used = p.graph()
    deps = sorted(uses.get(pkg, ()))
    externals = _externals(p, pkg)
    ports = _ports(p, pkg)
    refs = _outside_refs(p, pkg)
    flows = _flow_calls(p)
    files = test_files(p.cfg, am)
    review = old.get("review") if isinstance(old.get("review"), dict) else {}
    state = str(review.get("state") or "bekliyor")
    out = [f"# {pkg}: paket kartı. operations, depends, ports koddan türetilir (nightshift layout facts); contracts ve notes insanındır,",
           "# review onayla yazılır (nightshift layout review). Onaydan sonra sınır (işlem, imza, bağımlılık) değişirse check 'bayat' uyarısı verir.",
           f"package: {pkg}",
           f"kind: {_kind(p, pkg, ports, externals)}",
           f"purpose: {q(p.purpose(pkg) or '')}",
           f"review: {{state: {q(state)}, at: {q(review.get('at') or '')}, hash: {q(review.get('hash') or '')}}}"]
    for key in HUMAN:
        vals = old.get(key) if isinstance(old.get(key), list) else []
        out.append(f"{key}:" if vals else f"{key}: []")
        out += [f"  - {q(v)}" for v in vals]
    out.append("depends: {" + ", ".join(f"{layer}: [{', '.join(d.split('/')[1] for d in deps if d.startswith(layer + '/'))}]"
                                        for layer in ("lib", "infra", "features")) + f", external: [{', '.join(with_version(p, e) for e in externals)}]}}")
    out.append(f"used_by: [{', '.join(sorted(used.get(pkg, ())))}]")
    if pkg.startswith("lib/"):
        lports = libmap().ports(p.idx, pkg)
        out.append("ports:" if lports else "ports: {}")
        for name in sorted(lports):
            out.append(f"  {name}: {_flow(lports[name])}")
    else:
        out.append("ports:" if ports else "ports: {}")
        for name in sorted(ports):
            out.append(f"  {name}: [{', '.join(q(x) for x in ports[name])}]")
    out += concepts_block(p, am, pkg) + lib_block(p, am, pkg)
    ops, types = surface_ops(p, pkg)
    rows = []
    for name, mod, fn, cls in ops:
        short = name.rpartition(".")[2]
        by_pkg = sorted(k for k, names in refs.items() if short in names)   # ada göre (yaklaşık): paketi import eden ve adı kullanan
        by_flow = flows.get(name, [])
        if not by_pkg and not by_flow and pkg.split("/")[0] != "features":
            continue  # paket dışından kullanılmıyor: işlem değil, iç ayrıntı
        ol = am.Outline(p.idx, pkg.split("/")[1] if pkg.startswith("features/") else "")
        ol.walk_function(mod, fn, cls)
        effects = [d for d in ol.deps if not d.startswith(pkg) and d.split(":")[0] != pkg]
        tests = op_tests(files, name)
        rows.append((name, mod, fn, effects, by_pkg, by_flow, tests))
    out.append("operations:" if rows else "operations: {}")
    for name, mod, fn, effects, by_pkg, by_flow, tests in rows[:OPS_CAP]:
        sig = am._sig(fn, True)
        args, _, ret = sig.partition(" -> ")
        parts = [f"in: {q(args[1:-1] if args.endswith(')') else args)}", f"out: {q(ret)}"]
        r = _raises(fn)
        if r:
            parts.append(f"raises: [{', '.join(r)}]")
        if effects:
            parts.append(f"effects: [{', '.join(q(e) for e in effects)}]")
        if by_flow:
            parts.append(f"flows: [{', '.join(by_flow[:6])}{', …' if len(by_flow) > 6 else ''}]")
        if by_pkg:
            parts.append(f"used_by: [{', '.join(by_pkg[:6])}{', …' if len(by_pkg) > 6 else ''}]")
        parts.append("tests: {" + ", ".join(f"{k}: {v}" for k, v in sorted(tests.items())) + "}")
        parts.append(f"code: {q(loc(p, mod.rel) + ':' + str(fn.lineno))}")
        out.append(f"  {q(name)}: {{{', '.join(parts)}}}")
    if len(rows) > OPS_CAP:
        out.append(f"  # +{len(rows) - OPS_CAP} işlem daha: nightshift layout api {pkg}")
    out.append(f"types: [{', '.join(sorted(set(types))[:40])}]")
    return "\n".join(out) + "\n"


def surface_ops(p, pkg: str, every: bool = False) -> tuple[list[tuple], list[str]]:
    """Paketin genel işlemleri (ad, modül, işlev düğümü, sınıf düğümü) ve yalnız alan taşıyan tipleri. Paketin dışa açtığı
    yüzey varsa (__all__) o, yoksa modüllerin `_`'sız sınıf ve işlevleri; `every` ikisinin birleşimi (kapanış: depoya
    yalnız UnitOfWork gibi bir yüzey sınıfından ulaşılsa da). Soyut port (Protocol, ABC, abstractmethod) işlem değildir."""
    ops, types, nodes = [], [], []
    surface = p.surface(pkg)
    if surface:
        for name in surface:
            path, sym = p.idx.resolve(pkg, name)
            target = p.idx.by_path.get(path)
            node = (target.classes.get(sym) or target.funcs.get(sym)) if target and sym else None
            if node is not None:
                nodes.append((target, node))
            else:
                types.append(name)
    if every or not surface:
        seen = {id(n) for _, n in nodes}
        for m in _pkg_mods(p, pkg):
            nodes += [(m, n) for n in [*m.classes.values(), *m.funcs.values()] if not n.name.startswith("_") and id(n) not in seen]
    for mod, node in nodes:
        if isinstance(node, ast.ClassDef):
            meths = [f for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")]
            if not meths or _abstract(node):
                types.append(node.name)
            if _abstract(node):
                continue
            for f in meths:
                ops.append((f"{node.name}.{f.name}", mod, f, node))
        else:
            ops.append((node.name, mod, node, None))
    return ops, types


def _abstract(cls) -> bool:
    return any(_base(b) in ("Protocol", "ABC") for b in cls.bases) or any(
        isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(_base(d) == "abstractmethod" for d in f.decorator_list)
        for f in cls.body)


def _base(b) -> str:   # Protocol, typing.Protocol, Protocol[T]
    b = b.value if isinstance(b, ast.Subscript) else b
    return b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""


def surface_tests(p, am, pkg: str) -> dict[str, tuple[int, str, int, int]]:
    """Kapanış için: paketin bütün genel işlemleri (kartın kullanım süzgeci ve kırpması olmadan) -> (doğrudan test
    işlevi sayısı, gerçek dosya yolu, imzanın ilk ve son satırı)."""
    files = test_files(p.cfg, am)
    owners: dict[str, int] = {}   # yöntem adı -> onu tanımlayan sınıf sayısı (projede)
    for m in p.idx.by_path.values():
        for c in m.classes.values():
            for f in c.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners[f.name] = owners.get(f.name, 0) + 1
    common = {x for t in (dict, list, set, str, bytes) for x in dir(t)}
    amb = lambda name: owners.get(name.rpartition(".")[2], 0) > 1 or name.rpartition(".")[2] in common
    held = attr_types(p)
    return {name: (sum(op_tests(files, name, amb(name), held.get(name.rpartition(".")[0], set())).values()), loc(p, mod.rel), min([fn.lineno, *(d.lineno for d in fn.decorator_list)]),
                   max(fn.lineno, fn.body[0].lineno - 1))
            for name, mod, fn, _ in surface_ops(p, pkg, every=True)[0]}


def review_states(p) -> list[tuple[str, str, str]]:
    """(paket, durum, ayrıntı): bekliyor | onaylandı | bayat (onaydan sonra kod değişti) | kart yok."""
    out = []
    for pkg in packages(p):
        card = load_card(p.cfg, pkg)
        if not card:
            out.append((pkg, "kart yok", ""))
            continue
        rev = card.get("review") if isinstance(card.get("review"), dict) else {}
        state = str(rev.get("state") or "bekliyor")
        stored = str(rev.get("hash") or "")
        if state == "onaylandı" and stored != package_hash(p, pkg) and stored != _legacy_package_hash(p, pkg):
            state = "bayat"   # eski özetle onaylı kart toplu bayatlamaz (pahalı eski özet yalnız gerekirse)
        out.append((pkg, state, str(rev.get("at") or "")))
    return out


# ── akış gözden geçirmeleri (/nightshift:health) ─────────────────────────────────────────────────────
REVIEWS = "arch/reviews.yaml"
FLOW_STATES = ("doğru", "yanlış", "bilmiyorum")


HASH_SKIP = {"test", "note"}   # 0.6.1 öncesi özet: dal testi ve not çıkarılırdı (eski kayıtlar bununla karşılaştırılır)
# İnsan dilindeki açıklama alanları: yeri belli, davranış değildir; değişmesi gözden geçirmeyi bayatlatmaz.
DESCRIBE = {"flow": ("summary",), "step": ("do", "note"), "outcome": ("summary", "test")}


def _behaviour_legacy(spec):
    if isinstance(spec, dict):
        return {k: _behaviour_legacy(v) for k, v in spec.items() if k not in HASH_SKIP}
    if isinstance(spec, list):
        return [_behaviour_legacy(v) for v in spec]
    return spec


def _behaviour(spec):
    """Akış tanımının davranışı belirleyen kısmı: açıklamalar (summary, adım do/note) ve dal test bağları çıkar
    (audit --write-tests ve /nightshift:describe bayatlatmaz). Yalnız kendi yerlerindeki alanlar çıkar: 'summary' adlı bir dal kalır."""
    if not isinstance(spec, dict):
        return spec
    out = {k: v for k, v in spec.items() if k not in DESCRIBE["flow"]}
    if isinstance(out.get("steps"), list):
        out["steps"] = [{k: v for k, v in s.items() if k not in DESCRIBE["step"]} if isinstance(s, dict) else s
                        for s in out["steps"]]
    if isinstance(out.get("outcomes"), dict):
        out["outcomes"] = {n: ({k: v for k, v in oc.items() if k not in DESCRIBE["outcome"]} if isinstance(oc, dict) else oc)
                           for n, oc in out["outcomes"].items()}
    return out


def change_kind(old, new) -> str:
    """Akış tanımındaki değişikliğin türü: 'describe' (yalnız açıklama), 'sync' (yalnız adımlar koda eşitlendi: giriş,
    servis, dallar, hata kodları, testler ve paketler aynı; adımlar eski kodları yine atar, yeni kod dalda zaten bildirilmiş)
    ya da 'intent'."""
    if described_only(old, new):
        return "describe"
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return "intent"
    rest = lambda d: {k: v for k, v in _behaviour(d).items() if k != "steps"}
    if json.dumps(rest(old), sort_keys=True, default=str) != json.dumps(rest(new), sort_keys=True, default=str):
        return "intent"
    steps = lambda d: [x for x in d.get("steps") or [] if isinstance(x, dict)]
    pkgs = lambda d: sorted({str(x.get("uses", "")).split(":")[0] for x in steps(d) if x.get("uses")})
    codes = lambda d: {str(x["raises"]) for x in steps(d) if x.get("raises")}
    outs = new.get("outcomes")
    declared = {str(oc["error"]) for oc in (outs.values() if isinstance(outs, dict) else ()) if isinstance(oc, dict) and oc.get("error")}
    kept = codes(old) <= codes(new)                      # atılan kodu kaldırmak niyettir
    added = codes(new) - codes(old)                      # dalın zaten bildirdiği kodu atan adım eşitlemedir
    return "sync" if pkgs(old) == pkgs(new) and kept and added <= declared else "intent"


UNBOUND = ("", "eksik", "TODO", "None")


def _bound(oc) -> str:
    """Dalın test bağı; boş, 'eksik' ve 'TODO' bağsız sayılır."""
    t = str(oc.get("test") or "").strip() if isinstance(oc, dict) else ""
    return "" if t in UNBOUND else t


def rebound_tests(old, new) -> list[str]:
    """Dolu test bağı değişen ya da boşaltılan dallar. Boş bağı doldurmak (dalı teste bağlamak) açıklamadır; var olan bağı
    başka teste çevirmek dalın kanıtını değiştirir ve onay ister."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return []
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    out = []
    for name, oc in (was.items() if isinstance(was, dict) else []):
        after = now.get(name) if isinstance(now, dict) else None
        if _bound(oc) and isinstance(after, dict) and _bound(after) != _bound(oc):
            out.append(f"{name}: {_bound(oc)} → {_bound(after) or 'boş'}")
    return out


def tests_only(old, new) -> bool:
    """Tek fark dalların test bağları mı: eski tanımda her dalın test değeri yenisiyle değiştirilince iki tanım aynı."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    if not (isinstance(was, dict) and isinstance(now, dict)) or set(was) != set(now):
        return False
    patched = json.loads(json.dumps(old, default=str))
    for k, oc in now.items():
        if isinstance(oc, dict) and isinstance(patched["outcomes"].get(k), dict):
            if "test" in oc:
                patched["outcomes"][k]["test"] = oc["test"]
            else:
                patched["outcomes"][k].pop("test", None)
    return json.dumps(patched, sort_keys=True, default=str) == json.dumps(json.loads(json.dumps(new, default=str)), sort_keys=True)


def bound_only(old, new) -> bool:
    """Tek fark bağsız dalların teste bağlanması mı (test görevinin olağan işi): eski tanımda bağsız dalların test
    değeri yenisiyle değiştirilince iki tanım aynı oluyor ve en az bir dal bağlandı."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    if not (isinstance(was, dict) and isinstance(now, dict)) or set(was) != set(now):
        return False
    filled = {k for k, oc in was.items() if isinstance(oc, dict) and not _bound(oc) and _bound(now.get(k))}
    if not filled:
        return False
    patched = json.loads(json.dumps(old, default=str))
    for k in filled:
        patched["outcomes"][k]["test"] = now[k]["test"]
    return json.dumps(patched, sort_keys=True, default=str) == json.dumps(json.loads(json.dumps(new, default=str)), sort_keys=True)


def described_only(old, new) -> bool:
    """İki akış tanımı yalnız açıklama alanlarında mı ayrılıyor (davranış aynı)."""
    return json.dumps(_behaviour(old), sort_keys=True, default=str) == json.dumps(_behaviour(new), sort_keys=True, default=str)


def _code_dump(fn) -> str:
    """Fonksiyonun sözdizim ağacı, docstring'ler hariç; Python sürümünden bağımsız (3.13 boş alanları yazmıyor)."""
    import ast
    import copy
    node = copy.deepcopy(fn)
    for n in ast.walk(node):
        body = getattr(n, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and \
                isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            n.body = body[1:] or [ast.Pass()]
    try:
        return ast.dump(node, show_empty=True)
    except TypeError:   # 3.12 ve öncesi: boş alanlar zaten yazılır
        return ast.dump(node)


def flow_hash(p, am, flow: dict, legacy: bool = False) -> str:
    """Akışın niyeti ve kodunun özeti: gözden geçirmeden sonra biri değişti mi. Niyet: akış tanımı (test bağları ve notlar
    hariç). Kod: servis metodu ve onun çağırdığı feature içi her yardımcının sözdizim ağacı (docstring hariç); dış
    bağımlılıklar çağrı olarak bunların içindedir. Yalnız açıklama değişikliği bayatlatmaz."""
    import hashlib
    spec = flow.get("spec") if isinstance(flow.get("spec"), dict) else {}
    h = hashlib.sha1(json.dumps((_behaviour_legacy if legacy else _behaviour)(flow.get("spec")), sort_keys=True, ensure_ascii=False, default=str).encode())
    try:
        mod, cls, fn = am.find_method(p.idx, flow["feature"], str(spec.get("service", "")), am.flow_code_concept(flow))
    except (KeyError, AttributeError, TypeError, ValueError):
        mod = fn = None
    if fn is None:
        return h.hexdigest()[:12]
    st = am.Steps(p.idx, flow["feature"])
    try:
        st.run(mod, fn, cls)
    except (KeyError, AttributeError, TypeError, ValueError, RecursionError):
        st.seen = {(mod.path, f"{cls.name if cls else ''}.{fn.name}")}
    for path, name in sorted(st.seen):
        m = p.idx.by_path.get(path)
        cname, _, meth = name.partition(".")
        owner = m.classes.get(cname) if m and cname else None
        node = next((f for f in owner.body if getattr(f, "name", None) == meth), None) if owner else \
            (m.funcs.get(meth) if m else None)
        if node is not None:
            h.update(f"\0{path}:{name}\0".encode() + _code_dump(node).encode())
    return h.hexdigest()[:12]


LINE_BREAKS = re.compile(r"[\r\n\u0085\u2028\u2029]+")


def load_reviews(p) -> dict[str, dict]:
    """Kayıtlı gözden geçirmeler. Dosya bozuksa ValueError: sessizce boş sayılırsa sonraki kayıt hepsini siler."""
    path = p.cfg.project / REVIEWS
    if not path.exists():
        return {}
    try:
        data = p.cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except ValueError as exc:
        raise ValueError(f"{REVIEWS} okunamadı ({exc}); düzeltilmeden yeni kayıt yazılmaz") from None
    flows = data.get("flows") if isinstance(data, dict) else None
    return {str(k): v for k, v in flows.items() if isinstance(v, dict)} if isinstance(flows, dict) else {}


def record_review(p, am, ident: str, state: str, note: str, today: str) -> str:
    """Akışın gözden geçirme sonucunu yazar (kullanıcının cevabı; elle düzenlenmez). note: kullanıcının kararları."""
    flow = p.flow(ident)
    if flow is None:
        raise ValueError(f"akış yok: {ident}")
    if state not in FLOW_STATES:
        raise ValueError(f"sonuç {', '.join(FLOW_STATES)} olmalı: {state}")
    rows = load_reviews(p)
    rows[ident] = {"state": state, "at": today, "hash": flow_hash(p, am, flow), "note": LINE_BREAKS.sub(" ", note).strip()}
    return _write_reviews(p, rows)


def rehash_reviews(p, am, target: str | None = None) -> int:
    """0.6.0 ve öncesinin kayıtlarını yeni özete çevirir: eski özet bugünkü tanımla tutuyorsa (akış bakıldığından beri
    değişmedi) yeni özet yazılır. Böylece sonradan yalnız açıklama eklemek kaydı bayatlatmaz. Bayat kayda dokunulmaz."""
    rows = load_reviews(p)
    n = 0
    for f in p.select(target):
        r = rows.get(f["id"])
        if r is None:
            continue
        new = flow_hash(p, am, f)
        if str(r.get("hash") or "") != new and str(r.get("hash") or "") == flow_hash(p, am, f, legacy=True):
            r["hash"] = new
            n += 1
    if n:
        _write_reviews(p, rows)
    return n


def _write_reviews(p, rows: dict) -> str:
    lines = ["# Akış gözden geçirmeleri (/nightshift:health): kullanıcının cevabı. Elle düzenlenmez; nightshift layout review <akış> yazar.",
             "# hash: o anki niyet ve kod özeti; biri değişirse akış bayat sayılır ve yeniden sorulur.", "flows:"]
    for k in sorted(rows):
        r = rows[k]
        lines.append(f"  {q(k)}: {{state: {q(r.get('state', ''))}, at: {q(r.get('at', ''))}, hash: {q(r.get('hash', ''))}, "
                     f"note: {q(LINE_BREAKS.sub(' ', str(r.get('note', ''))))}}}")
    path = p.cfg.project / REVIEWS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return REVIEWS


def flow_review_states(p, am, target: str | None = None) -> list[tuple[str, str, str, str]]:
    """(akış, durum, tarih, not): bakılmadı | doğru | yanlış | bilmiyorum | bayat (bakıldıktan sonra niyet ya da kod değişti)."""
    rows = load_reviews(p)
    out = []
    for f in p.select(target):
        r = rows.get(f["id"])
        if r is None:
            out.append((f["id"], "bakılmadı", "", ""))
            continue
        state = str(r.get("state") or "bakılmadı")
        stored = str(r.get("hash") or "")
        if stored != flow_hash(p, am, f) and stored != flow_hash(p, am, f, legacy=True):
            state = "bayat"   # eski sürümün özeti de kabul: yükseltme tek başına kaydı bayatlatmaz
        out.append((f["id"], state, str(r.get("at") or ""), str(r.get("note") or "")))
    return out


def approve(p, am, pkg: str, today: str) -> str:
    """Paketi gözden geçirildi işaretler (insan kararı): tarih ve o anki kaynak özeti karta yazılır."""
    if pkg not in packages(p):
        raise ValueError(f"paket envanterde yok: {pkg}")
    path = p.cfg.project / card_path(pkg)
    text = path.read_text(encoding="utf-8") if path.exists() else package_card(p, am, pkg)
    line = f"review: {{state: {q('onaylandı')}, at: {q(today)}, hash: {q(package_hash(p, pkg))}}}"
    text = re.sub(r"(?m)^review: .*$", lambda m: line, text, count=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return card_path(pkg)


# ── hepsi ───────────────────────────────────────────────────────────────────────────────────────
def build(p, am) -> dict[str, str]:
    existing = p.cfg.project / "arch/tests.yaml"
    verified = split_verified(existing.read_text(encoding="utf-8"))[1] if existing.exists() else ""
    out = {"arch/entries.yaml": entries_doc(p, am), "arch/auth.yaml": auth_doc(p, am),
           "arch/tests.yaml": tests_doc(p, am, verified), "arch/runtime.yaml": runtime_doc(p, am)}
    for pkg in packages(p):
        out[card_path(pkg)] = package_card(p, am, pkg)
    return out


def write(p, am) -> list[str]:
    out = []
    for rel, text in build(p, am).items():
        path = p.cfg.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            out.append(rel)
    keep = {card_path(pkg) for pkg in packages(p)}
    cards = p.cfg.project / PKG_DIR
    for old in sorted(cards.glob("*.yaml")) if cards.is_dir() else []:   # envanterden çıkan paketin kartı kalmaz
        rel = old.relative_to(p.cfg.project).as_posix()
        if rel not in keep:
            old.unlink()
            out.append(f"{rel} (silindi)")
    return out


_CODE_LINE = re.compile(r'(code: "[^"]*?):\d+"')


_CONCEPTS = re.compile(r"(?ms)^(?:concepts|lib):.*?(?=^\S|\Z)")


def _concepts_shape(block: str) -> str:
    """Kavram haritasının satır sayısına bağlı kısımları kıyasa girmez: sayılar, en uzun metotlar ve 'size' nedeni."""
    block = re.sub(r'longest: \{[^{}]*\}(, )?', "", block)
    block = re.sub(r", size(?=[\],])", "", block)
    block = re.sub(r"\[size(, )?", "[", block).replace('["?"]', "[]")   # size gidince '?' kalır: aynı şey sayılır
    return re.sub(r": \d+", ": #", block)


def _no_lines(text: str) -> str:
    """Kıyas için satır numaralarını at: kod yukarıda büyüyünce yalnız satırı kayan kayıt değişmiş sayılmaz.
    Asıl referans sembol ve dosyadır; satır atlamak içindir ve facts ile tazelenir. Kavram haritasında yalnız satır
    sayısına bağlı olanlar da kıyasa girmez (her düzenlemede kart bayatlamasın); kavram, sıra, sınıf ve alt paket girer."""
    text = _CONCEPTS.sub(lambda m: _concepts_shape(m.group(0)), text)
    return _CODE_LINE.sub(r'\1"', text)


def drift(p, am) -> list[tuple[str, str, str]]:
    """Var olan türetilmiş dosyalar kodla uyuşuyor mu (verified bloğu hariç)."""
    if not any((p.cfg.project / rel).exists() for rel in FILES):
        return []
    out = [("PK", card_path(pkg), f"{pkg} gözden geçirildikten sonra değişti (bayat): yeniden oku, nightshift layout review {pkg} (uyarı)")
           for pkg, state, _ in review_states(p) if state == "bayat"]
    for rel, text in build(p, am).items():
        path = p.cfg.project / rel
        if not path.exists():
            out.append(("AR", rel, "türetilmiş dosya yok: nightshift layout facts ile üret (uyarı)"))
            continue
        have = _no_lines(split_verified(path.read_text(encoding="utf-8"))[0]).splitlines()
        want = _no_lines(split_verified(text)[0]).splitlines()
        if have != want:
            diff = len(set(have) ^ set(want))
            out.append(("AR", rel, f"kodla uyuşmuyor ({diff} satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)"))
    return out
