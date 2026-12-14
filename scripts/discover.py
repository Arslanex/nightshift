#!/usr/bin/env python3
"""nightshift discover: var olan projenin mimarisini script'le çıkarır. LLM dosya okumaz; yalnız açık soruları cevaplar.

Aşamalar (her biri bir önceki aşamanın notunu okur, kodu yeniden okumaz):
  S0 kök      roots.json     manifestlerden uygulamalar, çatılar, kaynak/test/göç kökleri
  S1 envanter files.jsonl    her dosya bir kez ast ile okunur: tanımlar, import'lar, sinyaller (özetle önbelleklenir)
  S2 graf     graph.json     dosya import grafı (yeniden dışa aktarım izlenir), tablolar, uçlar, servis çağrıları, testler
  S3 rol      files.jsonl    her dosyaya kanıtlı rol (giriş, servis, depo, model, istemci, şema, ...)
  S4 grup     groups.json    alanlar (dikey) ve bileşenler (yatay); çelişen sinyal tahmin edilmez, soru olur
  S5 mimari   asis.json      projenin kendi mimarisi: katmanlar, yön, döngüler, sızıntılar, veri sahipliği, akışlar
  S6 eşleme   mapping.json   nightshift standardına göre fark ve taslak arch/architecture.yaml

Geçici: <proje>/.claude/discover/ (gitignore; finalize siler). Kalıcı (finalize, açık soru kalmayınca): arch/ altında
architecture.yaml, flows/<feature>/<kavram>.yaml, decisions.yaml (cevaplar ve gerekçeleri), baseline.json ve koddan türetilen
entries.yaml, auth.yaml, tests.yaml, runtime.yaml. Yeniden keşif decisions.yaml'ı önceki cevaplar olarak okur.
Yalnız stdlib."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

WORK = Path(".claude") / "discover"
PARSER = 2   # ayrıştırıcı değişince önbellek geçersiz
SKIP = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".mypy_cache", ".ruff_cache",
        ".pytest_cache", ".tox", ".idea", ".vscode", "site-packages", ".next", "coverage", ".claude"}
DATA_DIRS = {"repos", "models", "collections"}   # archmap.dep_key ile aynı: nightshift sahiplik anahtarı
WEB = {"fastapi", "django", "flask", "starlette", "aiohttp", "litestar", "sanic", "tornado", "falcon", "quart"}
PY_FRAMEWORKS = WEB | {"sqlalchemy", "alembic", "celery", "arq", "dramatiq", "rq", "typer", "click", "pydantic",
                       "asyncpg", "psycopg", "psycopg2", "redis", "pymongo", "motor", "beanie", "tortoise"}
UI = {"react", "vue", "svelte", "next", "nuxt", "@angular/core", "solid-js", "preact"}
SDK = {"stripe", "boto3", "botocore", "openai", "anthropic", "redis", "httpx", "requests", "aiohttp", "google",
       "googleapiclient", "sendgrid", "twilio", "pymongo", "motor", "elasticsearch", "minio", "jwt", "argon2",
       "prometheus_client", "sentry_sdk", "pika", "kafka", "aiokafka", "smtplib", "aiosmtplib", "qdrant_client",
       "pinecone", "weaviate", "chromadb", "tiktoken", "defusedxml"}
DB = {"sqlalchemy", "asyncpg", "psycopg", "psycopg2", "pymongo", "motor", "sqlite3", "tortoise", "peewee", "beanie"}
VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "websocket", "api_route", "route"}
# Ad parçası olarak alan anlamı taşımayan sözcükler (alan sözlüğüne girmez)
GENERIC = {"init", "base", "main", "app", "api", "core", "common", "shared", "utils", "util", "helpers", "helper",
           "models", "model", "schema", "schemas", "service", "services", "errors", "error", "deps", "routes",
           "router", "routers", "repos", "repo", "repositories", "repository", "config", "settings", "types",
           "constants", "enums", "tests", "test", "conftest", "interface", "infra", "lib", "features", "worker",
           "http", "cli", "commands", "middleware", "database", "db", "migrations", "fake", "runner", "wiring",
           "adapters", "engine", "client", "clients", "manage", "server", "lifespan", "logging", "logger", "jobs",
           "tasks", "kinds", "schedule", "schedules", "loop", "v1", "v2", "internal", "public", "views", "urls",
           "src", "pkg", "domain", "modules", "apps", "endpoints", "controllers", "handlers", "dto", "entities"}
SUFFIX = {"engine", "service", "services", "client", "api", "core", "lib", "admin", "repo", "routes", "router"}
ROLE_TR = {"facade": "yüzey (__init__)", "entry-http": "HTTP girişi", "entry-cli": "komut girişi",
           "entry-job": "iş/zamanlama girişi", "model": "tablo modeli", "config": "ayar", "repo": "veri erişimi",
           "client": "dış servis istemcisi", "errors": "hata tanımı", "schema": "veri şekli", "service": "servis",
           "wiring": "bağlama", "middleware": "ara katman", "logic": "saf mantık", "other": "diğer",
           "test": "test", "migration": "göç"}


# ── yardımcılar ──────────────────────────────────────────────────────────────────────────────────
def wdir(project: Path) -> Path:
    d = project / WORK
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(project: Path, name: str, data) -> None:
    path = wdir(project) / name
    tmp = path.with_suffix(path.suffix + ".tmp")
    if name.endswith(".jsonl"):
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    else:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load(project: Path, name: str):
    path = project / WORK / name
    if not path.exists():
        raise SystemExit(f"discover: {name} yok; önce önceki aşamayı koş (nightshift discover run)")
    text = path.read_text(encoding="utf-8")
    if name.endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return json.loads(text)


def repo_files(project: Path) -> list[str]:
    if (project / ".git").exists():
        res = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=project, capture_output=True, text=True)
        if res.returncode == 0:
            return sorted(f for f in res.stdout.splitlines() if not any(p in SKIP for p in f.split("/")[:-1]))
    out = []
    for dirpath, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP]
        rel = Path(dirpath).relative_to(project)
        out += [(rel / f).as_posix() for f in files]
    return sorted(out)


def norm(token: str) -> str:
    """Alan adı biçimi: küçük harf, yaygın son ekler atılır, basit çoğul tekile iner."""
    t = token.lower().strip("_")
    parts = t.split("_")
    while len(parts) > 1 and parts[-1] in SUFFIX:
        parts = parts[:-1]
    t = "_".join(parts)
    if len(t) > 4 and t.endswith("ies"):
        t = t[:-3] + "y"
    elif len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def first_line(doc: str | None) -> str:
    if not doc:
        return ""
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            return line[:200]
    return ""


DECISIONS = "arch/decisions.yaml"
JSTR = r'"(?:[^"\\]|\\.)*"'   # JSON dizgesi


WARNED: set[str] = set()


def _layout():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import importlib
    return importlib.import_module("layout")


def decision_rows(project: Path) -> list[dict]:
    """Kalıcı karar satırları, yazım biçiminden bağımsız (nightshift'in okuyucusuyla). Okunamazsa bir kez uyarır, boş döner."""
    rows, bad = _layout().NIGHTSHIFT.read_decisions_file(project / DECISIONS)
    if bad and bad not in WARNED:
        WARNED.add(bad)
        print(f"discover: uyarı: {DECISIONS} okunamadı ({bad}); önceki kararlar cevap sayılmadı", file=sys.stderr)
    return rows


def load_answers(project: Path) -> dict:
    """Cevaplar: kalıcı kararlar (arch/decisions.yaml; yerine geçen ve seçimi olmayan açık kararlar sayılmaz)
    + bu keşifte verilenler (answers.json, önceliklidir)."""
    out = {}
    for d in decision_rows(project):
        if d.get("subject") is None or d.get("choice") is None or str(d.get("status") or "").strip().lower() in ("superseded", "open"):
            continue
        out[str(d["subject"])] = {"choice": d.get("choice"), "why": d.get("why"), "kept": True}
    if (project / WORK / "answers.json").exists():
        out.update(load(project, "answers.json"))
    return out


class DecisionsError(Exception):
    pass


def write_decisions(project: Path, answers: dict, today: str) -> tuple[Path, int, list[str]]:
    """Bu keşfin yeni cevaplarını kalıcı karar dosyasına ekler; dönüş: yol, yazılan satır, uyarılar. Var olan satırlara
    dokunmaz; yalnız bu keşfin daha önce yazdığı (source: discover) aynı konulu etkin satırı yeniler. Listeye güvenle
    eklenemiyorsa (tek satırlık dolu liste) dosyaya dokunmadan DecisionsError verir."""
    path = project / DECISIONS
    new = {subject: (f"{{subject: {json.dumps(subject, ensure_ascii=False)}, choice: {json.dumps(a['choice'], ensure_ascii=False)}, "
                     f"why: {json.dumps(a['why'], ensure_ascii=False)}, date: \"{today}\", by: \"kullanıcı\", source: \"discover\"}}")
           for subject, a in sorted(answers.items()) if not a.get("kept")}
    count = len(new)
    lay = _layout()
    ids = lay.decisions().next_id

    def keep(row: str, line: str) -> str:
        """Yenilenen satır eski satırın kimliğini ve bağlarını (requirements, packages, flows, resources) korur."""
        old = (lay.NIGHTSHIFT.parse_yaml("decisions:\n" + line.rstrip()) or {}).get("decisions") or [{}]
        old = old[0] if isinstance(old[0], dict) else {}
        extra = "".join(f", {k}: {json.dumps(old[k], ensure_ascii=False)}" for k in ("requirements", "packages", "flows", "resources", "id") if k in old)
        return row[:-1] + extra + "}"

    if not path.exists():
        head = ["# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe). nightshift discover yeniden koşunca",
                "# bunları önceki cevap sayar; mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.",
                "decisions:" if new else "decisions: []"]
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [row[:-1] + f", id: \"{ids([], i)}\"}}" for i, row in enumerate(new.values())]
        path.write_text("\n".join(head + [f"  - {row}" for row in rows]) + "\n", encoding="utf-8")
        return path, count, []
    if not new:
        return path, 0, []
    lines = path.read_text(encoding="utf-8").splitlines()
    key = next((k for k, line in enumerate(lines) if re.match(r"^decisions\s*:", line)), None)
    if key is not None and not re.match(r"^decisions\s*:\s*(\[\s*\])?\s*(#.*)?$", lines[key]):
        raise DecisionsError(f"{DECISIONS}: decisions listesi tek satırda yazılmış; her kararı ayrı '  - {{...}}' satırına aç, sonra yeniden koş")
    for k, line in enumerate(lines):   # bu keşfin önceki etkin satırı yenilenir
        m = re.match(rf"^(\s*)- \{{subject: ({JSTR}),", line)
        if m and 'source: "discover"' in line and not re.search(r"\bstatus:\s*\"?superseded", line, re.I) \
                and json.loads(m.group(2)) in new:
            lines[k] = m.group(1) + "- " + keep(new.pop(json.loads(m.group(2))), line)
    rows_now = decision_rows(project)
    new = {subject: row[:-1] + f", id: \"{ids(rows_now, i)}\"}}" for i, (subject, row) in enumerate(new.items())}
    active = {str(d.get("subject")) for d in decision_rows(project) if str(d.get("status") or "").strip().lower() != "superseded"}
    warnings = [f"aynı konuda başka bir etkin karar var: {s}; eskisini status: superseded yap (açıksa kapat)" for s in new if s in active]
    if new:
        if key is None:
            lines += ["decisions:"]
            key = len(lines) - 1
        lines[key] = "decisions:"
        end = next((k for k in range(key + 1, len(lines))
                    if lines[k].strip() and not lines[k][0].isspace() and not lines[k].startswith(("#", "-"))), len(lines))
        while end > key + 1 and not lines[end - 1].strip():
            end -= 1
        indent = next((re.match(r"^(\s*)- ", lines[k]).group(1) for k in range(key + 1, end) if re.match(r"^\s*- ", lines[k])), "  ")
        lines[end:end] = [f"{indent}- {row}" for row in new.values()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, count, warnings


# ── S0 kök ───────────────────────────────────────────────────────────────────────────────────────
def deps_of(project: Path, d: str, names: set[str]) -> tuple[set[str], set[str]]:
    py, js = set(), set()
    for n in names:
        p = project / d / n if d else project / n
        try:
            text = p.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if n == "package.json":
            try:
                data = json.loads(text)
            except ValueError:
                data = {}
            js |= set((data.get("dependencies") or {})) | set((data.get("devdependencies") or {}))
        else:
            py |= {m for m in PY_FRAMEWORKS if re.search(rf"(?m)(^|[\s\"'\[,]){re.escape(m)}(\[|[\s<>=~!;\"',]|$)", text)}
    return py, js


def stage_roots(project: Path) -> dict:
    files = repo_files(project)
    manifests: dict[str, set[str]] = defaultdict(set)
    for f in files:
        name = f.rsplit("/", 1)[-1]
        if name in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "go.mod", "Cargo.toml", "manage.py",
                    "alembic.ini") or re.fullmatch(r"requirements.*\.txt", name):
            manifests[f.rsplit("/", 1)[0] if "/" in f else ""].add(name)
    for d in list(manifests):
        if manifests[d] <= {"setup.py", "manage.py"} and any(o != d and (o == "" or d.startswith(o + "/")) for o in manifests):
            del manifests[d]   # uygulamanın içindeki setup.py/manage.py ayrı uygulama değildir
    cands = []
    for d, names in sorted(manifests.items()):
        under = [f for f in files if not d or f.startswith(d + "/")]
        py_deps, js_deps = deps_of(project, d, names)
        pyfiles = [f for f in under if f.endswith(".py")]
        tsfiles = [f for f in under if re.search(r"\.(tsx?|jsx?|vue|svelte)$", f) and "/node_modules/" not in f]
        if pyfiles and (names - {"package.json"}):
            src = python_source_root(project, d, pyfiles)
            tests = next((f"{d}/{t}".strip("/") for t in ("tests", "test") if (project / d / t).is_dir()), None)
            mig = sorted({f.split("/versions/")[0] for f in pyfiles if "/versions/" in f and ("alembic" in f or "migrations" in f)})
            web = sorted(py_deps & WEB)
            cands.append({"path": d, "kind": "backend" if web else "python", "language": "python",
                          "frameworks": sorted(py_deps), "source": src, "tests": tests, "migrations": mig,
                          "files": len(pyfiles), "evidence": f"{', '.join(sorted(names))}; çatı: {', '.join(web) or 'web yok'}"})
        if "package.json" in names and tsfiles:
            ui = sorted(js_deps & UI)
            cands.append({"path": d, "kind": "frontend" if ui else "node", "language": "typescript",
                          "frameworks": ui, "source": f"{d}/src".strip("/") if (project / d / "src").is_dir() else d,
                          "tests": None, "migrations": [], "files": len(tsfiles), "evidence": f"package.json; ui: {', '.join(ui) or 'yok'}"})
    weak = {d for d, names in manifests.items() if names == {"manage.py"}}   # yalnız manage.py paket tanımı değildir
    if not any(c["language"] == "python" and c["path"] not in weak for c in cands):
        extra = code_only_roots(project, files)
        covered = lambda p: any(e["path"] == "" or p == e["path"] or p.startswith(e["path"] + "/") for e in extra)
        cands = [c for c in cands if not (c["language"] == "python" and c["path"] in weak and covered(c["path"]))] + extra
    backends = [c for c in cands if c["kind"] == "backend"]
    try:
        chosen = (load(project, "roots.json") or {}).get("selected")   # kullanıcının nightshift discover root seçimi korunur
    except (OSError, ValueError, KeyError, SystemExit):
        chosen = None
    keep = chosen if any(c["path"] == chosen for c in cands) else None
    data = {"candidates": cands, "selected": keep if keep is not None else backends[0]["path"] if len(backends) == 1 else None}
    save(project, "roots.json", data)
    return data


def code_only_roots(project: Path, files: list[str]) -> list[dict]:
    """Paket tanımı (pyproject.toml, requirements.txt) olmayan Python kodu: üst klasör başına aday; çatı importlardan."""
    skip = {"tests", "test", "scripts", "docs", "deploy", "migrations", "alembic", ".venv", "venv", "node_modules", "arch", ".claude"}
    groups: dict[str, list[str]] = defaultdict(list)
    for f in files:
        if f.endswith(".py") and not skip & set(f.split("/")[:-1]):
            groups[f.split("/")[0] if "/" in f else ""].append(f)
    out = []
    for d, pyfiles in sorted(groups.items()):
        web = set()
        for f in pyfiles[:400]:
            try:
                text = (project / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            web |= {w for w in WEB if re.search(rf"^\s*(?:from|import)\s+{re.escape(w)}\b", text, re.M)}
        tests = next((f"{d}/{t}".strip("/") for t in ("tests", "test") if (project / d / t).is_dir()), None)
        out.append({"path": d, "kind": "backend" if web else "python", "language": "python", "frameworks": sorted(web),
                    "source": python_source_root(project, d, pyfiles), "tests": tests, "migrations": [],
                    "files": len(pyfiles), "evidence": f"paket tanımı yok (pyproject.toml, requirements.txt); "
                                                      f"çatı importlardan: {', '.join(sorted(web)) or 'web yok'}"})
    return out


def python_source_root(project: Path, d: str, pyfiles: list[str]) -> str | None:
    """Uygulama paketi: test/göç/script dışındaki .py dosyalarının en çoğunu taşıyan en üst paket klasörü."""
    count: Counter = Counter()
    base = (d + "/") if d else ""
    for f in pyfiles:
        rest = f[len(base):].split("/")
        if rest[0] in ("tests", "test", "migrations", "alembic", "scripts", "docs") or len(rest) < 2:
            continue
        cur = base.rstrip("/")
        for i, part in enumerate(rest[:-1]):
            cur = f"{cur}/{part}".strip("/")
            if (project / cur / "__init__.py").exists():
                count[cur] += 1
                break
    return count.most_common(1)[0][0] if count else None


# ── S1 envanter ──────────────────────────────────────────────────────────────────────────────────
def ann(node) -> str:
    return ast.unparse(node) if node is not None else ""


def params(fn) -> list[list[str]]:
    a = fn.args
    return [[x.arg, ann(x.annotation)] for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg not in ("self", "cls")]


def body_facts(fn, self_name: str = "self") -> dict:
    """Metot/fonksiyon gövdesi: self.<alan>.<metot>() çağrıları, parametre.<metot>() çağrıları, raise edilenler."""
    calls, pcalls, raises, names = [], [], [], set()
    pnames = {p for p, _ in params(fn)}
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            v = n.func.value
            if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == self_name:
                calls.append(f"{v.attr}.{n.func.attr}")
            elif isinstance(v, ast.Name) and v.id in pnames:
                pcalls.append(f"{v.id}.{n.func.attr}")
            elif isinstance(v, ast.Name) and v.id == self_name:
                calls.append(f".{n.func.attr}")
        elif isinstance(n, ast.Raise) and n.exc is not None:
            e = n.exc.value if isinstance(n.exc, ast.Await) else n.exc
            if isinstance(e, ast.Call) and isinstance(n.exc, ast.Await):
                raises.append(f"{ann(e.func)}(…)")
            elif isinstance(e, ast.Call):
                head = ann(e.func)
                arg = next((ann(a) for a in e.args[:1]), "")
                raises.append(f"{head}({arg})" if arg else head)
            else:
                raises.append(ann(e))
        elif isinstance(n, ast.Name):
            names.add(n.id)
    return {"calls": sorted(set(calls)), "pcalls": sorted(set(pcalls)), "raises": sorted(set(raises))[:20],
            "names": sorted(names)[:80]}


def module_name(path: str, base: str) -> str:
    rel = path[len(base):].lstrip("/") if base else path
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def parse_file(project: Path, path: str, base: str, area: str) -> dict:
    text = (project / path).read_text(encoding="utf-8", errors="replace")
    rec = {"path": path, "mod": module_name(path, base), "area": area, "lines": text.count("\n") + 1,
           "init": path.endswith("__init__.py")}
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        rec["error"] = f"ayrıştırılamadı: {exc.msg} ({exc.lineno})"
        return rec
    rec["doc"] = first_line(ast.get_docstring(tree))
    pkg = rec["mod"] if rec["init"] else rec["mod"].rpartition(".")[0]
    imports, external = [], set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imports.append([a.name, None])
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            if n.level:
                up = pkg.split(".")
                up = up[: len(up) - (n.level - 1)] if n.level > 1 else up
                mod = ".".join([*up, mod] if mod else up)
            for a in n.names:
                imports.append([mod, a.name])
    rec["imports"] = imports
    classes, funcs, assigns, routers, routes, tables, codes = [], [], {}, {}, [], [], []
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            bases = [ann(b) for b in n.bases]
            methods, fields, tablename = [], [], None
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append({"name": m.name, "line": m.lineno, "async": isinstance(m, ast.AsyncFunctionDef),
                                    "params": params(m), "returns": ann(m.returns), **body_facts(m)})
                elif isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
                    fields.append([m.target.id, ann(m.annotation)])
                elif isinstance(m, ast.Assign):
                    for t in m.targets:
                        if isinstance(t, ast.Name) and t.id == "__tablename__" and isinstance(m.value, ast.Constant):
                            tablename = str(m.value.value)
                        elif isinstance(t, ast.Name) and isinstance(m.value, ast.Constant) and isinstance(m.value.value, str):
                            fields.append([t.id, f"={m.value.value}"])
            init = next((m for m in methods if m["name"] == "__init__"), None)
            if init:
                fields += [[p, a] for p, a in init["params"]]
            classes.append({"name": n.name, "line": n.lineno, "bases": bases, "decorators": [ann(d) for d in n.decorator_list],
                            "methods": methods, "fields": fields, "table": tablename})
            if tablename:
                tables.append([tablename, n.name])
            if any(b.endswith("Enum") for b in bases) and re.search(r"(Error|Code)", n.name):
                codes += [f"{n.name}.{f[0]}" for f in fields if f[1].startswith("=")]
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decs = [ann(d) for d in n.decorator_list]
            funcs.append({"name": n.name, "line": n.lineno, "async": isinstance(n, ast.AsyncFunctionDef),
                          "decorators": decs, "params": params(n), "returns": ann(n.returns), **body_facts(n, "-")})
            for d in n.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in VERBS:
                    obj = ann(d.func.value)
                    path_arg = next((a.value for a in d.args[:1] if isinstance(a, ast.Constant)), None)
                    if path_arg is None:
                        path_arg = next((k.value.value for k in d.keywords if k.arg == "path" and isinstance(k.value, ast.Constant)), "")
                    methods = [d.func.attr.upper()]
                    if d.func.attr in ("route", "api_route"):
                        mk = next((k.value for k in d.keywords if k.arg == "methods"), None)
                        methods = [str(e.value).upper() for e in getattr(mk, "elts", [])] or ["GET"]
                    op = next((k.value.value for k in d.keywords if k.arg == "operation_id" and isinstance(k.value, ast.Constant)), None)
                    for meth in methods:
                        routes.append({"method": "WS" if meth == "WEBSOCKET" else meth, "path": str(path_arg), "router": obj,
                                       "func": n.name, "line": n.lineno, "op": op})
        elif isinstance(n, (ast.Assign, ast.AnnAssign)) or type(n).__name__ == "TypeAlias":
            targets = n.targets if isinstance(n, ast.Assign) else [n.target if not type(n).__name__ == "TypeAlias" else n.name]
            value = n.value
            for t in targets:
                if not isinstance(t, ast.Name):
                    continue
                if isinstance(value, ast.Subscript) and ann(value.value).endswith("Annotated"):
                    first = value.slice.elts[0] if isinstance(value.slice, ast.Tuple) else value.slice
                    assigns[t.id] = ann(first)
                elif isinstance(value, ast.Call):
                    pre = next((k.value.value for k in value.keywords if k.arg == "prefix" and isinstance(k.value, ast.Constant)), None)
                    if pre is not None:
                        routers[t.id] = str(pre)
                    elif re.search(r"Router$|Blueprint$", ann(value.func)):
                        routers[t.id] = ""
                    if ann(value.func).endswith("Table") and value.args and isinstance(value.args[0], ast.Constant):
                        tables.append([str(value.args[0].value), t.id])
                    if t.id.isupper():
                        codes.append(t.id)
                elif t.id == "__all__" and isinstance(value, (ast.List, ast.Tuple)):
                    rec["all"] = [e.value for e in value.elts if isinstance(e, ast.Constant)]
                elif t.id == "urlpatterns" and isinstance(value, (ast.List, ast.Tuple)):
                    for e in value.elts:
                        if isinstance(e, ast.Call) and e.args and isinstance(e.args[0], ast.Constant):
                            routes.append({"method": "ANY", "path": str(e.args[0].value), "router": "urlpatterns",
                                           "func": ann(e.args[1]) if len(e.args) > 1 else "", "line": e.lineno, "op": None})
    rec.update(classes=classes, funcs=funcs, aliases=assigns, routers=routers, routes=routes, tables=tables,
               codes=codes[:60])
    tops = {i[0].split(".")[0] for i in imports if i[0]}
    rec["sdk"] = sorted(tops & SDK)
    rec["db"] = sorted(tops & DB)
    rec["external"] = sorted(t for t in tops if t)
    rec["env"] = bool(re.search(r"os\.environ|os\.getenv|BaseSettings", text))
    rec["cli"] = bool(tops & {"typer", "click", "argparse"})
    if area == "test":
        rec["paths"] = sorted(set(re.findall(r"[\"'](/[a-z0-9_\-/{}.]+)[\"'?]", text)))[:80]
        rec["tests"] = [f["name"] for f in funcs if f["name"].startswith("test")] + \
                       [f"{c['name']}.{m['name']}" for c in classes for m in c["methods"] if m["name"].startswith("test")]
        rec["attrs"] = sorted(set(re.findall(r"\.([a-z_][a-z0-9_]{2,})\(", text)))[:200]
    return rec


def stage_inventory(project: Path) -> dict:
    roots = load(project, "roots.json")
    root = next((c for c in roots["candidates"] if c["path"] == roots.get("selected")), None)
    if root is None:
        raise SystemExit("discover: kök seçilmedi (nightshift discover questions)")
    if not root.get("source"):
        raise SystemExit(f"discover: {root['path']} altında uygulama paketi bulunamadı")
    src = root["source"]
    base = src.rpartition("/")[0]                       # import kökü: paket klasörünün ebeveyni
    test_base = root["path"]
    cache_path = wdir(project) / "cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    files = repo_files(project)
    out, fresh = [], 0
    areas = [(src, base, "src")]
    if root.get("tests"):
        areas.append((root["tests"], test_base, "test"))
    for prefix, b, area in areas:
        for f in files:
            if not f.startswith(prefix + "/") or not f.endswith(".py"):
                continue
            if any(f.startswith(m + "/") for m in root.get("migrations") or []):
                continue
            digest = hashlib.sha1((project / f).read_bytes()).hexdigest()
            hit = cache.get(f)
            if hit and hit.get("sha") == digest and hit.get("area") == area and hit.get("v") == PARSER:
                out.append(hit["rec"])
                continue
            rec = parse_file(project, f, b, area)
            cache[f] = {"sha": digest, "area": area, "rec": rec, "v": PARSER}
            out.append(rec)
            fresh += 1
    mig = sum(1 for f in files for m in root.get("migrations") or [] if f.startswith(m + "/") and f.endswith(".py"))
    save(project, "files.jsonl", out)
    live = {r["path"] for r in out}
    cache_path.write_text(json.dumps({k: v for k, v in cache.items() if k in live}), encoding="utf-8")
    meta = {"root": root, "files": len(out), "parsed": fresh, "cached": len(out) - fresh, "migrations": mig,
            "errors": [r["path"] for r in out if r.get("error")]}
    save(project, "inventory.json", meta)
    return meta


# ── S2 graf ──────────────────────────────────────────────────────────────────────────────────────
class Index:
    def __init__(self, recs: list[dict]):
        self.recs = {r["path"]: r for r in recs}
        self.by_mod = {r["mod"]: r for r in recs}
        self.classes: dict[str, list[str]] = defaultdict(list)
        for r in recs:
            for c in r.get("classes") or []:
                self.classes[c["name"]].append(r["path"])

    def resolve(self, mod: str, name: str | None, depth: int = 0) -> tuple[str | None, str | None]:
        """(modül, ad) -> (tanımın dosyası, ad). Paket __init__ yeniden dışa aktarımları izlenir."""
        if name and f"{mod}.{name}" in self.by_mod:
            return self.by_mod[f"{mod}.{name}"]["path"], None
        r = self.by_mod.get(mod)
        if r is None:
            return None, None
        if not name or depth > 6:
            return r["path"], name
        if any(c["name"] == name for c in r.get("classes") or []) or any(f["name"] == name for f in r.get("funcs") or []):
            return r["path"], name
        for m, n in r.get("imports") or []:
            if n == name:
                return self.resolve(m, n, depth + 1)
        return r["path"], name

    def symbol(self, path: str, name: str) -> tuple[str | None, str]:
        """Bir dosyada kullanılan adın tanımı: yerel mi, import mu."""
        r = self.recs.get(path) or {}
        if any(c["name"] == name for c in r.get("classes") or []):
            return path, name
        for m, n in r.get("imports") or []:
            if n == name:
                p, s = self.resolve(m, n)
                return p, s or name
        hits = self.classes.get(name) or []
        return (hits[0], name) if len(hits) == 1 else (None, name)

    def cls(self, path: str | None, name: str) -> dict | None:
        r = self.recs.get(path or "") or {}
        return next((c for c in r.get("classes") or [] if c["name"] == name), None)


def type_name(text: str) -> str:
    """'Annotated[X, ...]', 'X | None', 'Optional[X]' -> X."""
    text = re.sub(r"^(typing\.)?(Optional|Annotated)\[", "", text)
    text = text.split("|")[0].split(",")[0].strip(" []'\"")
    return text.rsplit(".", 1)[-1]


def stage_graph(project: Path) -> dict:
    recs = load(project, "files.jsonl")
    idx = Index(recs)
    pkg = load(project, "inventory.json")["root"]["source"].rpartition("/")[2]
    edges: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    used_names: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in recs:
        for m, n in r.get("imports") or []:
            if not (m == pkg or m.startswith(pkg + ".")):
                continue
            target, sym = idx.resolve(m, n)
            if target and target != r["path"]:
                edges[r["path"]][target] += 1
                if sym:
                    used_names[r["path"]][target].add(sym)
    tables = {}
    model_class = {}
    for r in recs:
        if r["area"] != "src":
            continue  # testlerin kurduğu tablolar projenin verisi değildir
        for t, c in r.get("tables") or []:
            tables[t] = {"file": r["path"], "class": c}
            model_class[(r["path"], c)] = t
    table_users: dict[str, set] = defaultdict(set)
    for src, targets in used_names.items():
        for target, names in targets.items():
            for n in names:
                t = model_class.get((target, n))
                if t:
                    table_users[t].add(src)
    # Uçlar: yönlendirici öneki + yol; işleyici parametresinin tipi -> servis sınıfı -> çağrılan metot
    alias = {}
    for r in recs:
        for a, target in (r.get("aliases") or {}).items():
            alias[(r["path"], a)] = target
    routes = []
    for r in recs:
        if r["area"] != "src":
            continue  # testlerin kurduğu uçlar projenin uçları değildir
        for rt in r.get("routes") or []:
            prefix = (r.get("routers") or {}).get(rt["router"], "")
            fn = next((f for f in r.get("funcs") or [] if f["name"] == rt["func"] and f["line"] == rt["line"]), None)
            services = []
            for pname, ptext in (fn or {}).get("params") or []:
                calls = [c.split(".", 1)[1] for c in (fn or {}).get("pcalls") or [] if c.startswith(pname + ".")]
                if not calls or not ptext:
                    continue
                tname = type_name(ptext)
                where, _ = idx.symbol(r["path"], tname)
                target = alias.get((where, tname)) if where else None
                if target:
                    tname = type_name(target)
                    where, _ = idx.symbol(where, tname)
                c = idx.cls(where, tname)
                if c is None:
                    continue
                services.append({"param": pname, "class": tname, "file": where, "methods": calls})
            routes.append({"method": rt["method"], "path": (prefix + rt["path"]) or "/", "file": r["path"],
                           "line": rt["line"], "func": rt["func"], "op": rt.get("op"), "services": services})
    tests = {}
    for r in recs:
        if r["area"] != "test":
            continue
        tests[r["path"]] = {"targets": sorted(edges.get(r["path"], {})), "paths": r.get("paths") or [],
                            "count": len(r.get("tests") or []), "attrs": r.get("attrs") or []}
    data = {"edges": {k: dict(v) for k, v in edges.items()}, "tables": tables,
            "table_users": {k: sorted(v) for k, v in table_users.items()}, "routes": routes, "tests": tests}
    save(project, "graph.json", data)
    return {"edges": sum(len(v) for v in edges.values()), "tables": len(tables), "routes": len(routes), "tests": len(tests)}


# ── S3 rol ───────────────────────────────────────────────────────────────────────────────────────
DATA_BASES = r"(BaseModel|TypedDict|NamedTuple|Enum|StrEnum|IntEnum|Schema|Struct)$"


def data_classes(recs: list[dict]) -> set[str]:
    """Veri sınıfı adları (projede türetilmiş tabanlar dahil: class FeatureIn(BaseModel) -> class LoginIn(FeatureIn))."""
    out: set[str] = set()
    changed = True
    while changed:
        changed = False
        for r in recs:
            for c in r.get("classes") or []:
                if c["name"] in out:
                    continue
                plain = any("dataclass" in d for d in c["decorators"]) and not [m for m in c["methods"] if not m["name"].startswith("_")]
                if plain or any(re.search(DATA_BASES, b) or b.rsplit(".", 1)[-1] in out for b in c["bases"]):
                    out.add(c["name"])
                    changed = True
    return out


def role_of(r: dict, rel: str, graph: dict, roles_so_far: dict, data: set[str] = frozenset()) -> tuple[str, str]:
    """İlk eşleşen kural; kanıtıyla."""
    if r["area"] == "test":
        return "test", "test kökünde"
    if r.get("error"):
        return "other", r["error"]
    parts = rel.split("/")
    stem = parts[-1][:-3]
    classes = r.get("classes") or []
    funcs = r.get("funcs") or []
    if r["init"] and not classes and not funcs:
        return "facade", f"yalnız import/__all__ ({len(r.get('all') or [])} ad)"
    if r.get("routes"):
        return "entry-http", f"{len(r['routes'])} uç dekoratörü"
    if r.get("routers") and not classes:
        return "entry-http", "yönlendirici tanımı"
    if "commands" in parts or (r.get("cli") and funcs and stem not in ("config", "settings")):
        return "entry-cli", "komut klasörü" if "commands" in parts else "typer/click/argparse"
    if stem in ("kinds", "schedule", "schedules", "tasks", "jobs", "loop") or any(c["name"].endswith("Runner") for c in classes) \
            or stem == "runner":
        return "entry-job", "iş/zamanlama adı" if stem != "runner" else "runner"
    if r.get("tables"):
        return "model", f"tablo: {', '.join(t for t, _ in r['tables'][:4])}"
    if any(re.search(r"(BaseSettings|Settings)$", b) for c in classes for b in c["bases"]) or stem in ("config", "settings"):
        return "config", "ayar sınıfı" if classes else "ayar dosyası"
    if "middleware" in parts or any("Middleware" in b for c in classes for b in c["bases"]):
        return "middleware", "ara katman"
    if stem in ("bootstrap", "main", "app", "container", "wiring", "lifespan", "server", "manage", "deps") or "deps" in parts:
        return "wiring", f"bağlama adı: {stem}"
    if stem in ("service", "services") or any(c["name"].endswith("Service") for c in classes):
        named = next((c["name"] for c in classes if c["name"].endswith("Service")), stem)
        return "service", f"servis adı: {named}"
    if any(re.search(r"(Repo|Repository|Store|Dao|Queries)$", c["name"]) for c in classes) or "repos" in parts or "repositories" in parts:
        return "repo", "depo adı/klasörü"
    if r.get("db") and classes and not any(c["name"].endswith("Service") for c in classes):
        return "repo", f"veritabanı import'u: {', '.join(r['db'])}"
    if r.get("sdk") and set(r["sdk"]) - {"jwt", "argon2", "defusedxml", "prometheus_client", "tiktoken"}:
        return "client", f"dış SDK: {', '.join(r['sdk'])}"
    errs = [c for c in classes if any(re.search(r"(Error|Exception)$", b) for b in c["bases"]) or re.search(r"(ErrorCode|Error)$", c["name"])]
    if classes and len(errs) == len(classes) or (stem in ("errors", "exceptions") and (errs or r.get("codes"))):
        return "errors", f"{len(errs)} hata sınıfı/kodu"
    datas = [c for c in classes if c["name"] in data]
    if datas and (len(datas) >= 0.7 * len(classes) and len(funcs) <= len(datas) or stem in ("schema", "schemas", "dto", "types")):
        return "schema", f"{len(datas)}/{len(classes)} veri sınıfı"
    svc = [c for c in classes if c["name"].endswith("Service") or [m for m in c["methods"] if not m["name"].startswith("_") and m["calls"]]]
    if svc:
        return "service", f"servis sınıfı: {svc[0]['name']}"
    targets = graph["edges"].get(r["path"], {})
    io_targets = [t for t in targets if roles_so_far.get(t) in ("repo", "client", "model")]
    if io_targets:
        return "service", f"veri/istemci kullanıyor: {io_targets[0].rsplit('/', 1)[-1]}"
    if r.get("sdk") or r.get("db") or r.get("env"):
        return "other", "I/O var ama sınıflanamadı"
    if classes or funcs:
        return "logic", "I/O yok (SDK, veritabanı, ortam yok)"
    return "other", "tanım yok"


def stage_roles(project: Path) -> dict:
    recs = load(project, "files.jsonl")
    graph = load(project, "graph.json")
    src = load(project, "inventory.json")["root"]["source"]
    roles: dict[str, str] = {}
    data = data_classes(recs)
    for _ in range(2):  # ikinci tur: servis kuralı ilk turun depo/istemci etiketlerini görür
        for r in recs:
            rel = r["path"][len(src) + 1:] if r["path"].startswith(src + "/") else r["path"]
            role, why = role_of(r, rel, graph, roles, data)
            r["role"], r["why"] = role, why
            roles[r["path"]] = role
    save(project, "files.jsonl", recs)
    return dict(Counter(roles.values()).most_common())


# ── S4 grup ──────────────────────────────────────────────────────────────────────────────────────
def stage_groups(project: Path) -> dict:
    recs = load(project, "files.jsonl")
    graph = load(project, "graph.json")
    inv = load(project, "inventory.json")
    answers = load_answers(project)
    src = inv["root"]["source"]
    tests_root = inv["root"].get("tests") or ""

    def rel(path: str) -> list[str]:
        return path[len(src) + 1:].split("/") if path.startswith(src + "/") else path.split("/")

    srcs = [r for r in recs if r["area"] == "src"]
    by_top: dict[str, list[dict]] = defaultdict(list)
    for r in srcs:
        p = rel(r["path"])
        by_top[p[0] if len(p) > 1 else "(kök)"].append(r)
    # Alan kabı: çocuklarının çoğu servis ya da giriş taşıyan üst klasör (features/, apps/, modules/ ...)
    containers, top_info = [], {}
    for top, rs in by_top.items():
        children: dict[str, set] = defaultdict(set)
        for r in rs:
            p = rel(r["path"])
            if len(p) > 2:
                children[p[1]].add(r["role"])
        dom_like = [c for c, roles in children.items() if roles & {"service", "entry-http", "entry-job"} and norm(c) not in GENERIC]
        top_info[top] = {"files": len(rs), "children": sorted(children), "roles": dict(Counter(r["role"] for r in rs).most_common())}
        count = Counter(r["role"] for r in rs)
        active = count["service"] + count["entry-http"] + count["entry-job"]
        if len(children) >= 2 and len(dom_like) >= max(2, len(children) * 0.5) and active > count["logic"] \
                and count["service"] >= count["client"] + count["repo"]:
            containers.append(top)
    vocab: dict[str, str] = {}   # norm(token) -> alan adı
    if containers:
        for top in containers:
            for child in top_info[top]["children"]:
                vocab.setdefault(norm(child), child)
    else:  # katman klasörlü düz yapı: birden çok üst klasörde tekrar eden dosya adı kökleri alandır
        seen: dict[str, set] = defaultdict(set)
        for r in srcs:
            p = rel(r["path"])
            if len(p) >= 2:
                stem = p[-1][:-3] if p[-1] != "__init__.py" else (p[-2] if len(p) > 2 else "")
                if stem and norm(stem) not in GENERIC:
                    seen[norm(stem)].add(p[0])
        for t, tops in seen.items():
            if len(tops) >= 2:
                vocab[t] = t
    domains = sorted(set(vocab.values()))

    def token_domain(token: str) -> str | None:
        if token.lower() in GENERIC or norm(token) in GENERIC:
            return None
        t = norm(token)
        if t in vocab:
            return vocab[t]
        head = t.split("_")[0]
        hit = vocab.get(head) or vocab.get(norm(head))
        if hit or len(head) < 4 or head in GENERIC:
            return hit
        near = {v for k, v in vocab.items() if k.startswith(head) or (len(k) >= 4 and head.startswith(k))}
        return near.pop() if len(near) == 1 else None   # eval -> evaluation, tek aday varsa

    assign: dict[str, dict] = {}
    questions = []
    file_dom: dict[str, str] = {}
    for r in srcs:
        p = rel(r["path"])
        if p[0] in containers and len(p) > 2:
            d = vocab.get(norm(p[1]), p[1])
            sub = p[2] if len(p) > 3 else None
            assign[r["path"]] = {"domain": d, "sub": sub, "why": f"{p[0]}/{p[1]} klasörü", "sure": True}
            file_dom[r["path"]] = d
    core_dom = dict(file_dom)
    if not containers:   # düz yapı: adı alanı olan dosya (routers/users.py, services/users.py) alanın kendi dosyasıdır
        for r in srcs:
            p = rel(r["path"])
            stem = p[-1][:-3] if p[-1] != "__init__.py" else ""
            if stem and norm(stem) in vocab:
                core_dom[r["path"]] = vocab[norm(stem)]
    for r in srcs:
        if r["path"] in assign:
            continue
        p = rel(r["path"])
        votes: Counter = Counter()
        why: dict[str, list[str]] = defaultdict(list)
        stem = p[-1][:-3] if p[-1] != "__init__.py" else ""     # __init__'in adı klasörüdür; klasör oyu zaten sayılır
        d = token_domain(stem) if stem else None
        if d:
            votes[d] += 3
            why[d].append(f"ad: {stem}")
        for i, seg in enumerate(p[1:-1]):
            d = token_domain(seg)
            if d:
                votes[d] += 3 if i == 0 else 1      # üst klasörün hemen altındaki ad (bileşen adı) derindekinden ağır basar
                why[d].append(f"klasör: {seg}")
        for t, _ in r.get("tables") or []:
            d = token_domain(t)
            if d:
                votes[d] += 1
                why[d].append(f"tablo: {t}")
        imp: Counter = Counter()
        for target, n in (graph["edges"].get(r["path"]) or {}).items():
            d = core_dom.get(target)   # yalnız alan klasöründeki dosyalar oy verir; tahmin tahmini doğurmasın
            if d:
                imp[d] += n
        total = sum(imp.values())
        weight = 4 if r["role"] in ("entry-http", "entry-cli", "entry-job") else 2
        for d, n in imp.items():
            votes[d] += weight * n / total
            why[d].append(f"import {n}/{total}")
        manual = answers.get(r["path"])
        if manual:
            assign[r["path"]] = {"domain": manual["choice"] if manual["choice"] != "-" else None, "sub": None,
                                 "why": f"cevap: {manual.get('why', '')}", "sure": True}
            continue
        if not votes:
            assign[r["path"]] = {"domain": None, "sub": None, "why": "alan sinyali yok: bileşen", "sure": True}
            continue
        ranked = votes.most_common()
        top_d, top_v = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0
        multi = [d for d, v in ranked if v >= top_v * 0.5]
        named = any(w.startswith(("ad:", "klasör:")) for ws in why.values() for w in ws)
        if not named and (len(imp) >= 3 and r["role"] in ("entry-job", "entry-cli", "facade") or len(imp) >= 2 and r["role"] == "wiring"):
            assign[r["path"]] = {"domain": None, "sub": None, "why": f"çok alanlı bağlama ({len(imp)} alan)", "sure": True, "multi": sorted(imp)}
            continue
        if top_v >= 2 and top_v >= 1.5 * second:
            assign[r["path"]] = {"domain": top_d, "sub": None, "why": "; ".join(why[top_d])[:120], "sure": True}
        else:
            qid = f"Q{len(questions) + 1}"
            options = [d for d in multi[:3]] + ["-"]
            questions.append({"id": qid, "kind": "file-domain", "path": r["path"], "role": r["role"],
                              "options": options, "evidence": {d: "; ".join(why[d])[:100] for d in multi[:3]}})
            assign[r["path"]] = {"domain": None, "sub": None, "why": f"belirsiz → {qid}", "sure": False, "q": qid}
        if assign[r["path"]]["domain"]:
            file_dom[r["path"]] = assign[r["path"]]["domain"]
    # Testler: aynalı yol ya da hedef dosyaların alanı
    for r in recs:
        if r["area"] != "test":
            continue
        parts = r["path"][len(tests_root) + 1:].split("/") if tests_root else r["path"].split("/")
        d = next((token_domain(s) for s in parts[1:-1] if token_domain(s)), None)
        if d is None:
            c = Counter(file_dom.get(t) for t in (graph["tests"].get(r["path"]) or {}).get("targets", []) if file_dom.get(t))
            d = c.most_common(1)[0][0] if c else None
        assign[r["path"]] = {"domain": d, "sub": None, "why": "test", "sure": True}
    # Tablo sahipliği: tabloyu tanımlayan dosyanın alanı; tablo adından da bak
    owners, table_q = {}, []
    for t, info in sorted(graph["tables"].items()):
        d = assign.get(info["file"], {}).get("domain") or token_domain(t)
        users = sorted({assign.get(u, {}).get("domain") for u in graph["table_users"].get(t, [])} - {None})
        manual = answers.get(f"table:{t}")
        if manual:
            d = manual["choice"] if manual["choice"] != "-" else None
        if d is None and len(users) == 1:
            d = users[0]
        if d is None and users and not manual:   # "-" (ortak) cevabı da cevaptır: soru yeniden açılmaz
            qid = f"Q{len(questions) + 1}"
            questions.append({"id": qid, "kind": "table-owner", "path": f"table:{t}", "role": "model",
                              "options": users[:3] + ["-"], "evidence": {u: "kullanıyor" for u in users[:3]}})
        owners[t] = {"owner": d, "users": users, "file": info["file"]}
    # Veri modülleri: nightshift'in sahiplik anahtarı (infra/<x>/{models,repos,...}/<ad>) — aynı adlı model ve depo dosyası tek modüldür
    data_mods: dict[str, dict] = {}
    for r in srcs:
        p = rel(r["path"])
        if len(p) >= 4 and p[0] == "infra" and p[2] in DATA_DIRS and p[-1] != "__init__.py":
            key = p[3][:-3] if p[3].endswith(".py") else p[3]
            m = data_mods.setdefault(key, {"files": [], "domains": Counter(), "tables": []})
            m["files"].append(r["path"])
            if assign.get(r["path"], {}).get("domain"):
                m["domains"][assign[r["path"]]["domain"]] += 1
            m["tables"] += [t for t, _ in r.get("tables") or []]
    for key, m in data_mods.items():
        for t in m["tables"]:
            if owners.get(t, {}).get("owner"):
                m["domains"][owners[t]["owner"]] += 1
        manual = answers.get(f"data:{key}")
        top = m["domains"].most_common(2)
        table_owners = {owners[t]["owner"] for t in m["tables"] if t in owners}
        if manual:
            m["owner"] = manual["choice"] if manual["choice"] != "-" else None
        elif table_owners:  # tablo taşıyan modül: tabloların hepsi tek alanınsa o, biri ortak ya da sahipler farklıysa ortak
            m["owner"] = next(iter(table_owners)) if len(table_owners) == 1 else None
        elif top and (len(top) == 1 or top[0][1] > top[1][1]):
            m["owner"] = top[0][0]
        else:
            m["owner"] = None
        m["domains"] = dict(m["domains"])
    # Bileşenler: alan kabı dışındaki üst/alt klasörler (infra/stripe, lib/auth, core, ...)
    components: dict[str, list[str]] = defaultdict(list)
    for r in srcs:
        p = rel(r["path"])
        if p[0] in containers and len(p) > 2:
            continue
        comp = "/".join(p[:2]) if len(p) > 2 else (p[0] if len(p) > 1 else "(kök)")
        components[comp].append(r["path"])
    data = {"containers": containers, "domains": domains, "vocab": vocab, "tops": top_info, "assign": assign,
            "owners": owners, "data_modules": data_mods, "components": {k: sorted(v) for k, v in sorted(components.items())}}
    save(project, "groups.json", data)
    save(project, "questions.json", questions)
    answered = load_answers(project)
    return {"kaplar": containers, "alanlar": len(domains), "bileşenler": len(components), "sorular": len(questions),
            "açık": sum(1 for q in questions if q["path"] not in answered)}


# ── S5 mevcut mimari ─────────────────────────────────────────────────────────────────────────────
def scc(nodes: list[str], adj: dict[str, set]) -> list[list[str]]:
    index, low, stack, on, out, i = {}, {}, [], set(), [], [0]

    def visit(v):
        index[v] = low[v] = i[0]
        i[0] += 1
        stack.append(v)
        on.add(v)
        for w in adj.get(v, ()):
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
            if len(comp) > 1:
                out.append(sorted(comp))
    sys.setrecursionlimit(10000)
    for v in nodes:
        if v not in index:
            visit(v)
    return out


def stage_asis(project: Path) -> dict:
    recs = {r["path"]: r for r in load(project, "files.jsonl")}
    graph = load(project, "graph.json")
    groups = load(project, "groups.json")
    inv = load(project, "inventory.json")
    src = inv["root"]["source"]
    assign = groups["assign"]

    def top(path: str) -> str:
        p = path[len(src) + 1:].split("/") if path.startswith(src + "/") else ["(dış)"]
        return p[0] if len(p) > 1 else "(kök)"

    # Katmanlar arası yön
    lay: dict[tuple, int] = Counter()
    for s, ts in graph["edges"].items():
        if recs[s]["area"] != "src":
            continue
        for t, n in ts.items():
            if recs.get(t, {}).get("area") == "src" and top(s) != top(t):
                lay[(top(s), top(t))] += 1
    tops = sorted(groups["tops"])
    back = []
    for (a, b), n in lay.items():
        rev = lay.get((b, a), 0)
        if rev and n < rev:
            back.append({"from": a, "to": b, "count": n, "against": rev,
                         "examples": sorted({f"{s} → {t}" for s, ts in graph["edges"].items() if top(s) == a
                                             for t in ts if top(t) == b and recs[s]["area"] == "src"})[:5]})
    # Katman sırası: aşağı (bağımlı olunan) önce
    order, rest = [], set(tops)
    while rest:
        free = sorted(x for x in rest if not any(lay.get((x, y), 0) > lay.get((y, x), 0) for y in rest if y != x))
        if not free:
            free = [min(rest, key=lambda x: sum(lay.get((x, y), 0) for y in rest))]
        order += free
        rest -= set(free)
    memo: dict[str, set] = {}

    def reach_sdk(path: str, seen: frozenset = frozenset()) -> set:
        """Alan dışı (bileşen) dosyalar içinde geçişli dış SDK'lar; aynı bileşenin dışına çıkmaz."""
        if path in memo:
            return memo[path]
        comp = "/".join(path[len(src) + 1:].split("/")[:2])
        out = set(recs.get(path, {}).get("sdk") or []) - {"prometheus_client"}
        for t in graph["edges"].get(path) or {}:
            if t not in seen and not assign.get(t, {}).get("domain") and "/".join(t[len(src) + 1:].split("/")[:2]) == comp:
                out |= reach_sdk(t, seen | {path})
        memo[path] = out
        return out

    # Alanlar
    doms: dict[str, dict] = {d: {"files": [], "subs": Counter(), "by_top": Counter(), "roles": Counter(), "routes": [],
                                 "tables": [], "sdk": Counter(), "uses": Counter(), "used_by": Counter(), "tests": 0,
                                 "test_cases": 0, "doc": "", "leaks": []} for d in groups["domains"]}
    for path, a in assign.items():
        d = a.get("domain")
        if not d or d not in doms:
            continue
        r = recs[path]
        if r["area"] == "test":
            doms[d]["tests"] += 1
            doms[d]["test_cases"] += len(r.get("tests") or [])
            continue
        dd = doms[d]
        dd["files"].append(path)
        dd["by_top"][top(path)] += 1
        dd["roles"][r["role"]] += 1
        if a.get("sub"):
            dd["subs"][a["sub"]] += 1
        for s in r.get("sdk") or []:
            dd["sdk"][s] += 1
        for t in graph["edges"].get(path) or {}:   # bileşen üzerinden ulaşılan dış servis (billing -> infra/stripe -> stripe)
            if not assign.get(t, {}).get("domain"):
                for s in reach_sdk(t):
                    dd["sdk"][f"{s} (bileşenle)"] += 1
        rel = path[len(src) + 1:].split("/")
        if r["init"] and len(rel) == 3 and r.get("doc") and rel[0] in groups["containers"]:
            dd["doc"] = r["doc"]
        for t, n in (graph["edges"].get(path) or {}).items():
            od = assign.get(t, {}).get("domain")
            in_feat = not groups["containers"] or (top(path) in groups["containers"] and top(t) in groups["containers"])
            if od and od != d and in_feat:   # alan bağı = alan kodundan alan koduna; ortak giriş/veri katmanı bağ sayılmaz
                dd["uses"][od] += n
                doms[od]["used_by"][d] += n
                trel = t[len(src) + 1:].split("/")
                if trel[0] in groups["containers"] and not (len(trel) == 3 and trel[2] == "__init__.py") \
                        and top(path) in groups["containers"]:
                    dd["leaks"].append(f"{path} → {t}")
    for rt in graph["routes"]:
        d = assign.get(rt["file"], {}).get("domain")
        sd = next((assign.get(s["file"], {}).get("domain") for s in rt["services"] if assign.get(s["file"], {}).get("domain")), None)
        target = sd or d
        if target in doms:
            doms[target]["routes"].append(rt)
    for t, o in groups["owners"].items():
        if o["owner"] in doms:
            doms[o["owner"]]["tables"].append(t)
    cycles = scc(sorted(doms), {d: set(v["uses"]) for d, v in doms.items()})
    # Veri: sahibi dışında doğrudan kullanan
    data_leaks = []
    for t, o in groups["owners"].items():
        others = [u for u in o["users"] if u != o["owner"]]
        if o["owner"] and others:
            data_leaks.append({"table": t, "owner": o["owner"], "others": others})
    # Stil
    if groups["containers"]:
        style = f"katman önce, alan içeride: alanlar {', '.join(groups['containers'])}/ altında; giriş, veri ve istemci katmanları alanlar arası ortak"
    elif groups["domains"]:
        style = "katman klasörlü (yatay): alanlar dosya adlarıyla katmanlara dağılmış"
    else:
        style = "alan ayrımı bulunamadı: tek parça ya da teknik bölümlü"
    comps = {}
    for comp, files in groups["components"].items():
        init = next((recs[f] for f in files if f.endswith(f"{comp}/__init__.py")), None)
        users = Counter()
        for s, ts in graph["edges"].items():
            if recs[s]["area"] != "src":
                continue
            for t in ts:
                if t in files and s not in files:
                    users[assign.get(s, {}).get("domain") or top(s)] += 1
        comps[comp] = {"files": len(files), "doc": (init or {}).get("doc") or next((recs[f].get("doc") for f in files if recs[f].get("doc")), ""),
                       "roles": dict(Counter(recs[f]["role"] for f in files).most_common(4)),
                       "sdk": sorted({s for f in files for s in recs[f].get("sdk") or []}),
                       "users": dict(users.most_common(6)), "surface": (init or {}).get("all") or []}
    out = {"style": style, "order": order, "layers": {t: groups["tops"][t] for t in tops},
           "layer_edges": [[a, b, n] for (a, b), n in sorted(lay.items())], "back_edges": back,
           "domains": {d: {**{k: (dict(v.most_common()) if isinstance(v, Counter) else v) for k, v in dd.items() if k != "files"},
                           "files": len(dd["files"]), "lines": sum(recs[f]["lines"] for f in dd["files"])} for d, dd in doms.items()},
           "cycles": cycles, "data_leaks": data_leaks, "components": comps}
    save(project, "asis.json", out)
    return {"stil": style, "geri_kenar": len(back), "döngü": len(cycles), "veri_sızıntısı": len(data_leaks)}


# ── S6 eşleme ────────────────────────────────────────────────────────────────────────────────────
ALIASES = {"routers": "interface", "api": "interface", "endpoints": "interface", "views": "interface",
           "controllers": "interface", "routes": "interface", "web": "interface", "handlers": "interface",
           "services": "features", "domain": "features", "usecases": "features", "modules": "features", "apps": "features",
           "models": "infra", "db": "infra", "database": "infra", "repositories": "infra", "repos": "infra",
           "persistence": "infra", "adapters": "infra", "clients": "infra", "integrations": "infra",
           "utils": "lib", "helpers": "lib", "common": "lib", "shared": "lib", "settings": "config", "conf": "config",
           "tasks": "worker", "jobs": "worker", "workers": "worker", "celery": "worker", "schemas": "features"}


ROLE_PLACE = {  # rol -> mantıksal yer ({d}: alan, {s}: dosya kökü, {db}: veri paketi); None: eşlenmez
    "service": "features/{d}/service.py", "schema": "features/{d}/schema.py", "errors": "features/{d}/errors.py",
    "wiring": "features/{d}/wiring.py", "logic": "features/{d}/helpers.py",
    "repo": "infra/{db}/repos/{d}.py", "model": "infra/{db}/models/{d}.py", "client": "infra/{s}/client.py",
    "entry-http": "interface/api/routes/{d}.py", "entry-cli": "interface/cli/commands/{d}.py",
    "middleware": "interface/api/middleware/{s}.py", "config": "config/{s}.py",
}
NO_DOMAIN = {"errors": "core/{s}.py", "repo": "infra/{db}/{s}.py", "entry-http": "interface/api/routes/{s}.py",
             "entry-cli": "interface/cli/commands/{s}.py"}   # alansız dosyalar: ortak yer


def build_map(project: Path, src: str, profile: str) -> tuple[list[str], dict, dict]:
    """Standart dışı yerleşim: gerçek dosya -> mantıksal yer. (map satırları, envanter, owns).
    Klasördeki her dosya aynı kurala uyuyorsa tek kalıp ({name}) yazılır; uymayanlar kalıptan önce tek tek."""
    recs = [r for r in load(project, "files.jsonl") if r["path"].startswith(src + "/") and r.get("role") not in ("test", "migration")]
    assign = load(project, "groups.json")["assign"]
    db = "database" if profile == "sql" else "store"
    placed: dict[str, str | None] = {}
    taken: dict[str, str] = {}
    for r in sorted(recs, key=lambda r: r["path"]):
        rel = r["path"][len(src) + 1:]
        stem = Path(rel).stem
        dom = (assign.get(r["path"]) or {}).get("domain")
        role = r.get("role")
        if "/" not in rel:
            continue                                   # kök dosyaları olduğu gibi
        if role == "facade" and stem == "__init__":
            placed[rel] = "-"                          # katman klasörünün __init__'i: mantıksal karşılığı yok
            continue
        tpl = ROLE_PLACE.get(role) if dom else NO_DOMAIN.get(role)
        if not tpl:
            continue                                   # eşlenmez: gerçek yoluyla kalır, uyum sayısında görünür
        target = tpl.format(d=dom, s=stem, db=db)
        if target in taken and dom and target.startswith("features/"):
            target = f"features/{dom}/{stem}/{Path(target).name}"   # aynı alanda ikinci servis: alt kavram
        if target in taken:
            continue
        taken[target] = rel
        placed[rel] = target
    by_dir: dict[str, list[str]] = defaultdict(list)
    for rel in placed:
        by_dir[str(Path(rel).parent)].append(rel)
    explicit, patterns = [], []
    for d, rels in sorted(by_dir.items()):
        roles = {next(r["role"] for r in recs if r["path"] == f"{src}/{x}") for x in rels if placed[x] != "-"}
        for x in sorted(rels):
            if placed[x] == "-":
                explicit.append(f"{x} -")
        body = [x for x in rels if placed[x] != "-"]
        if len(roles) == 1 and body:
            role = roles.pop()
            tpl = ROLE_PLACE.get(role) or NO_DOMAIN.get(role)
            pat_real, pat_log = f"{d}/{{name}}.py", tpl.format(d="{name}", s="{name}", db=db)
            fits = [x for x in body if placed[x] == pat_log.replace("{name}", Path(x).stem)]
            explicit += [f"{x} {placed[x]}" for x in sorted(body) if x not in fits]
            patterns.append(f"{pat_real} {pat_log}")      # yeni dosyalar da bu kalıba düşer
        else:
            explicit += [f"{x} {placed[x]}" for x in sorted(body)]
    inventory: dict[str, set[str]] = defaultdict(set)
    owns: dict[str, set[str]] = defaultdict(set)
    for rel, target in placed.items():
        if target == "-":
            continue
        parts = target.split("/")
        if parts[0] in ("features", "infra", "lib", "interface"):
            inventory[parts[0]].add(parts[1])
        if parts[0] == "infra" and len(parts) == 4 and parts[2] in DATA_DIRS:
            dom = (assign.get(f"{src}/{rel}") or {}).get("domain")
            owns[dom or "shared"].add(Path(parts[3]).stem)
    return explicit + patterns, {k: sorted(v) for k, v in inventory.items()}, {k: sorted(v) for k, v in owns.items()}


def _test_command(project: Path, src: str) -> str:
    """Test komutu layout ile aynı yerden çıkar (kilit dosyasından araç)."""
    import importlib
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    return importlib.import_module("layout").test_command(project, src)


def stage_mapping(project: Path, nightshift_root: Path) -> dict:
    groups = load(project, "groups.json")
    asis = load(project, "asis.json")
    inv = load(project, "inventory.json")
    core = nightshift_root / "standards" / "backend" / "core.yaml"
    layers = re.findall(r"(?m)^  (\w+):\s+\{imports:", core.read_text(encoding="utf-8")) if core.exists() else []
    rows = []
    for top in asis["order"]:
        if top in layers:
            rows.append({"from": top, "to": top, "how": "aynı ad"})
        elif top in ALIASES:
            rows.append({"from": top, "to": ALIASES[top], "how": "eş anlamlı ad"})
        elif top == "(kök)":
            rows.append({"from": top, "to": "(kök)", "how": "kök dosyaları"})
        else:
            rows.append({"from": top, "to": None, "how": "karşılığı yok: insan karar verir"})
    same = all(r["to"] == r["from"] for r in rows if r["from"] != "(kök)")
    src = inv["root"]["source"]
    inventory = {}
    singles: dict[str, set[str]] = defaultdict(set)  # katman kökündeki tek dosyalık paketler (infra/pwned.py)
    for r in load(project, "files.jsonl"):
        parts = r["path"][len(src) + 1:].split("/") if r["path"].startswith(src + "/") else []
        if len(parts) == 2 and parts[1].endswith(".py") and parts[1] != "__init__.py":
            singles[parts[0]].add(parts[1][:-3])
    for top in ("infra", "lib", "features", "interface"):
        if top in groups["tops"]:
            kids = groups["tops"][top]["children"]
            inventory[top] = kids + sorted(singles[top] - set(kids))
    if "features" in inventory:  # feature sırası: kullanan solda
        uses = {d: set(v["uses"]) for d, v in asis["domains"].items()}
        feats, order = list(inventory["features"]), []
        rest = set(feats)
        while rest:
            free = sorted(f for f in rest if not any(f in uses.get(g, ()) for g in rest if g != f))
            if not free:
                order += sorted(rest)
                break
            order += free
            rest -= set(free)
        inventory["features"] = order
    owns: dict[str, list[str]] = defaultdict(list)
    for key, m in (groups.get("data_modules") or {}).items():
        owns[m["owner"] or "shared"].append(key)
    if not groups.get("data_modules"):   # veri modülü klasörü yoksa (nosql/tek dosya) tablo adları
        for t, o in groups["owners"].items():
            owns[o["owner"] or "shared"].append(t)
    profile = "sql" if (inv["root"].get("migrations") or {"sqlalchemy", "asyncpg", "psycopg"} & set(inv["root"]["frameworks"])) else "nosql"
    tests = inv["root"].get("tests")
    groups_found = sorted({p.name for p in (project / tests).iterdir() if p.is_dir() and not p.name.startswith("_")}) if tests else []
    layout_lines: list[str] = []
    if not same:  # proje olduğu gibi anlatılır: gerçek dosyalar mantıksal katman/paketlere eşlenir
        lines, inv_m, owns_m = build_map(project, src, profile)
        inventory = {k: inv_m[k] for k in ("infra", "lib", "features", "interface") if k in inv_m}
        if "features" in inventory:
            uses = {d: set(v["uses"]) for d, v in asis["domains"].items()}
            feats, order, rest = inventory["features"], [], set(inventory["features"])
            while rest:
                free = sorted(f for f in rest if not any(f in uses.get(g, ()) for g in rest if g != f))
                if not free:
                    order += sorted(rest)
                    break
                order += free
                rest -= set(free)
            inventory["features"] = order
        owns = defaultdict(list, {k: v for k, v in owns_m.items() if k == "shared" or k in inventory.get("features", [])})
        layout_lines = ["layout: mapped        # standarda uymuyor: dosyalar yerinde, map onları nightshift katmanlarına bağlar",
                        "map:                  # '<gerçek yol> <mantıksal yer>'; ilk eşleşen kazanır; '-' yok say"]
        layout_lines += [f"  - {line}" for line in lines]
    else:
        layout_lines = ["layout: standard      # dosyalar standart yerlerinde"]
    yaml = ["# nightshift discover: projenin bugünkü mimarisi. Gözden geçir, insan onayıyla commit'le", "version: 1", "standard: backend",
            f"profile: {profile}", f"root: {src}", *layout_lines, "inventory:"]
    yaml += [f"  {k}: [{', '.join(v)}]" for k, v in inventory.items()]
    if owns and (project / "arch/data.yaml").is_file():   # sahiplik data.yaml'da: buraya yazılırsa iki yer olur (DM)
        yaml.append("# sahiplik arch/data.yaml'da; koddan önerilen: " + "; ".join(f"{k}: {', '.join(sorted(v))}" for k, v in sorted(owns.items())))
        owns = {}
    yaml.append("owns:" if owns else "owns: {}")
    yaml += [f"  {k}: [{', '.join(sorted(v))}]" for k, v in sorted(owns.items())]
    yaml += ["tests:", f"  root: {tests or 'tests'}", f"  groups: [{', '.join(groups_found)}]",
             f'  run: "{_test_command(project, src)}"', "exceptions: []", "allow_files: []", "confine: {}"]
    data = {"same_layers": same, "rows": rows, "architecture_yaml": "\n".join(yaml) + "\n", "check": None}
    save(project, "mapping.json", data)
    return {"aynı_katmanlar": same, "eşlenmeyen": [r["from"] for r in rows if r["to"] is None]}


def layout_check(project: Path, nightshift_root: Path) -> dict:
    """Taslak architecture.yaml ile nightshift layout check'i geçici kopyada koşar; kural başına sayı ve örnek."""
    mapping = load(project, "mapping.json")
    tmp = project / WORK / "check"
    if tmp.exists():
        shutil.rmtree(tmp)
    inv = load(project, "inventory.json")
    root_dir = inv["root"]["path"]
    src = Path(project / root_dir) if root_dir else project
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(*SKIP, "data", "logs"))
    yaml = mapping["architecture_yaml"]
    if root_dir:
        yaml = re.sub(r"(?m)^root: (.*)$", lambda m: f"root: {m.group(1)[len(root_dir) + 1:]}", yaml)
        yaml = re.sub(r"(?m)^  root: (.*)$", lambda m: f"  root: {m.group(1)[len(root_dir) + 1:]}", yaml)
    shutil.rmtree(tmp / "arch", ignore_errors=True)   # taslak tek başına denetlenir: eski arch/ dosyaları kopyalanmaz
    (tmp / "arch").mkdir()
    (tmp / "arch" / "architecture.yaml").write_text(yaml, encoding="utf-8")
    sys.path.insert(0, str(nightshift_root / "scripts"))
    import importlib
    lay = importlib.import_module("layout")
    try:
        errors, warns = lay.check(tmp)
    except Exception as exc:  # noqa: BLE001
        mapping["check"] = {"error": str(exc)}
        save(project, "mapping.json", mapping)
        return mapping["check"]
    by_rule: dict[str, list] = defaultdict(list)
    for r, path, msg in errors:
        by_rule[r].append(f"{path}: {msg}")
    w_rule: dict[str, list] = defaultdict(list)
    for r, path, msg in warns:
        w_rule[r].append(f"{path}: {msg}")
    mapping["check"] = {"errors": len(errors), "warnings": len(warns),
                        "by_rule": {r: {"count": len(v), "examples": v[:6]} for r, v in sorted(by_rule.items(), key=lambda x: -len(x[1]))},
                        "warn_rule": {r: {"count": len(v), "examples": v[:3]} for r, v in sorted(w_rule.items(), key=lambda x: -len(x[1]))}}
    save(project, "mapping.json", mapping)
    shutil.rmtree(tmp, ignore_errors=True)
    return {"hata": len(errors), "uyarı": len(warns), "kural": {r: len(v) for r, v in by_rule.items()}}


def write_flows(lay, project: Path) -> tuple[list[str], int]:
    """Her feature için arch/flows/<feature>/<kavram yolu>.yaml: girişten aşağı akışlar (nightshift layout draft).
    Dosya yolu feature'ın koddaki alt paket yolunu izler. Var olan dosyaya dokunmaz.
    Testi bulunamayan dal 'test: eksik' olur (uydurulmaz)."""
    cfg = lay.load(project)
    am = lay.archmap()
    proj = am.Project(cfg, lay.list_files(cfg))
    written, flows = [], 0
    head = ["# Akışlar: nightshift discover koddan çıkardı (bugünkü davranış). 'test: eksik' = bu dalın testi bulunamadı.",
            "# Niyet değişirse önce burası değişir (insan onayı); nightshift layout verify kod ve testle karşılaştırır."]
    for feat in cfg.inventory.get("features", []):
        for rel, text in am.draft_files(proj, feat).items():
            dest = project / rel
            if dest.exists():
                continue
            lines = [line.replace("test: TODO", "test: eksik") for line in text.splitlines()]
            flows += sum(1 for line in lines if re.match(r"^[a-z_]", line))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(head + lines) + "\n", encoding="utf-8")
            written.append(rel)
    if written:   # bir test birkaç dalı sınayabilir: taslağın bağlayamadığı dalı sınayan tek test varsa yazılır
        try:      # yalnız yeni yazılan dosyalar; bağlama başarısız olursa taslak olduğu gibi kalır
            proj = am.Project(cfg, lay.list_files(cfg))
            aud = lay.archaudit()
            aud.write_tests(proj, aud.audit(proj, am, lay.archfacts(), ([], []), files=written))
        except Exception as exc:   # noqa: BLE001
            print(f"uyarı: akış taslaklarına test bağlanamadı ({exc}); nightshift layout audit --details", file=sys.stderr)
    return written, flows


# ── Rapor (insan için, geçici) ───────────────────────────────────────────────────────────────────
def route_flow(rt: dict, recs: dict, idx: Index, graph: dict, assign: dict) -> list[str]:
    """Uç → servis metodu → kullandığı depo/istemci (→ tablo) → hata dalları → testler."""
    out = [f"### {rt['method']} {rt['path']}", f"- işleyici: `{rt['file']}:{rt['line']}` `{rt['func']}`" + (f" (op `{rt['op']}`)" if rt.get("op") else "")]
    table_of = {(v["file"]): k for k, v in graph["tables"].items()}
    for s in rt["services"]:
        c = idx.cls(s["file"], s["class"])
        for mname in s["methods"]:
            m = next((x for x in (c or {}).get("methods") or [] if x["name"] == mname), None)
            role = recs.get(s["file"], {}).get("role", "")
            label = "servis" if role == "service" else f"çağrı ({ROLE_TR.get(role, role)})"
            out.append(f"- {label}: `{s['class']}.{mname}` `{s['file']}:{m['line'] if m else '?'}`")
            if not m:
                continue
            fields = {f[0]: f[1] for f in (c or {}).get("fields") or []}
            uses = []
            for call in m["calls"]:
                attr, _, meth = call.partition(".")
                if not attr:
                    continue
                tname = type_name(fields.get(attr, "")) if fields.get(attr) else ""
                where, _ = idx.symbol(s["file"], tname) if tname else (None, "")
                role = recs.get(where or "", {}).get("role", "")
                tables = sorted({table_of[t] for t in (graph["edges"].get(where or "") or {}) if t in table_of})[:3]
                uses.append(f"`{attr}.{meth}`" + (f" ({ROLE_TR.get(role, role)}{': ' + ', '.join(tables) if tables else ''})" if role else ""))
            if uses:
                out.append(f"  - adımlar: {', '.join(uses[:10])}" + (f" … +{len(uses) - 10}" if len(uses) > 10 else ""))
            if m["raises"]:
                out.append(f"  - hata dalları: {', '.join(f'`{x}`' for x in m['raises'][:8])}")
    pat = re.sub(r"\{[^}]+\}", "[^/]+", re.escape(rt["path"]).replace(r"\{", "{").replace(r"\}", "}"))
    hits = []
    for tpath, t in graph["tests"].items():
        if any(re.fullmatch(pat, p.split("?")[0]) for p in t["paths"]):
            hits.append(tpath)
    if not hits:
        names = {m for s in rt["services"] for m in s["methods"]}
        files = {s["file"] for s in rt["services"]}
        hits = [tp for tp, t in graph["tests"].items() if set(t["targets"]) & files and names & set(t["attrs"])]
    if hits:
        kinds: dict[str, list[str]] = defaultdict(list)
        for h in sorted(hits):
            parts = h.split("/")
            kind = next((x for x in parts if x in ("unit", "integration", "e2e", "smoke", "functional", "api")), "diğer")
            kinds[kind].append(h)
        order = ["unit", "integration", "api", "functional", "e2e", "smoke", "diğer"]
        stem = rt["file"].rsplit("/", 1)[-1][:-3]
        def near(h: str) -> tuple:   # yol katalogu tutan testler (mimari, smoke listesi) en sona
            t = graph["tests"].get(h) or {}
            return (len(t.get("paths") or []) > 25, stem not in h, h)
        first = sorted(next(kinds[k] for k in order if kinds.get(k)), key=near)
        out.append("- testler: " + ", ".join(f"{k} {len(kinds[k])}" for k in order if kinds.get(k))
                   + f" — en yakın: `{first[0]}`" + (f", `{first[1]}`" if len(first) > 1 else ""))
    else:
        out.append("- testler: **bulunamadı**")
    return out


def stage_report(project: Path, out_dir: Path) -> list[str]:
    recs_list = load(project, "files.jsonl")
    recs = {r["path"]: r for r in recs_list}
    idx = Index(recs_list)
    graph = load(project, "graph.json")
    groups = load(project, "groups.json")
    asis = load(project, "asis.json")
    mapping = load(project, "mapping.json")
    inv = load(project, "inventory.json")
    roots = load(project, "roots.json")
    questions = load(project, "questions.json")
    assign = groups["assign"]
    src = inv["root"]["source"]
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "alanlar").mkdir(parents=True)
    (out_dir / "akislar").mkdir()
    srcs = [r for r in recs_list if r["area"] == "src"]
    tests = [r for r in recs_list if r["area"] == "test"]
    written = []

    def write(name: str, lines: list[str]):
        (out_dir / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(name)

    unassigned = [p for p, a in assign.items() if recs[p]["area"] == "src" and not a.get("domain")]
    doms = asis["domains"]
    # README
    lines = [f"# Keşif raporu: {project.name}", "",
             "> Script'in koddan çıkardığı tablo. Hiçbir satır LLM tahmini değildir; her bulgu bir kanıta (dosya:satır, import, dekoratör) dayanır.",
             "> Bu klasör geçicidir: kararlar verilince kalıcı olan `arch/` klasörüdür (architecture, flows, decisions, entries, auth, tests, runtime).", "",
             "## Kök", ""]
    for c in roots["candidates"]:
        mark = "**seçildi**" if c["path"] == roots.get("selected") else ""
        lines.append(f"- `{c['path'] or '.'}` {c['kind']} ({c['language']}, {c['files']} dosya) — {c['evidence']} {mark}")
    lines += ["", f"Kaynak kökü `{src}` · test kökü `{inv['root'].get('tests')}` · göç: {', '.join(inv['root'].get('migrations') or []) or '-'} ({inv['migrations']} dosya)", "",
              "## Sayılar", "",
              f"| kaynak dosya | satır | test dosyası | test | uç | tablo | alan | bileşen | açık soru |",
              "|---|---|---|---|---|---|---|---|---|",
              f"| {len(srcs)} | {sum(r['lines'] for r in srcs)} | {len(tests)} | {sum(len(r.get('tests') or []) for r in tests)} | "
              f"{len(graph['routes'])} | {len(graph['tables'])} | {len(groups['domains'])} | {len(groups['components'])} | {len(questions)} |", "",
              "## Mimari özeti", "", f"- **Stil:** {asis['style']}",
              f"- **Katman sırası (aşağıdan yukarı):** {' → '.join(asis['order'])}",
              f"- **Ters yönlü katman bağımlılığı:** {len(asis['back_edges'])}" + (" — bkz. [katmanlar.md](katmanlar.md)" if asis["back_edges"] else ""),
              f"- **Alanlar arası döngü:** {len(asis['cycles'])}" + (": " + "; ".join(" ↔ ".join(c) for c in asis["cycles"]) if asis["cycles"] else ""),
              f"- **Sahibi dışında kullanılan tablo:** {len(asis['data_leaks'])} — bkz. [veri.md](veri.md)",
              f"- **Alana atanmayan kaynak dosyası:** {len(unassigned)} (teknik bileşenler; bkz. [bilesenler.md](bilesenler.md))", "",
              "## Alanlar", "", "| alan | amaç | dosya | satır | uç | tablo | test | kullandığı alanlar |", "|---|---|---|---|---|---|---|---|"]
    for d in sorted(doms, key=lambda x: -doms[x]["lines"]):
        v = doms[d]
        lines.append(f"| [{d}](alanlar/{d}.md) | {v['doc'][:70]} | {v['files']} | {v['lines']} | {len(v['routes'])} | {len(v['tables'])} | "
                     f"{v['tests']} dosya / {v['test_cases']} | {', '.join(list(v['uses'])[:4])} |")
    roles = Counter(r["role"] for r in srcs)
    lines += ["", "## Dosya rolleri", "", "| rol | dosya |", "|---|---|"] + [f"| {ROLE_TR.get(k, k)} | {n} |" for k, n in roles.most_common()]
    chk = mapping.get("check") or {}
    lines += ["", "## nightshift standardına göre", "",
              f"- Katman adları {'birebir aynı' if mapping['same_layers'] else 'farklı'}: bkz. [standart-farki.md](standart-farki.md)",
              (f"- `nightshift layout check` koşulmadı: {chk['skipped']}" if chk.get("skipped") else
               f"- Taslak `architecture.yaml` ile `nightshift layout check`: **{chk.get('errors', '?')} hata, {chk.get('warnings', '?')} uyarı**"
               + (" — " + ", ".join(f"{r} {v['count']}" for r, v in list((chk.get("by_rule") or {}).items())[:8]) if chk.get("by_rule") else "")),
              "", "## Dosyalar", "", "- [katmanlar.md](katmanlar.md) — üst klasörler, rol dağılımı, aralarındaki yön",
              "- [alanlar/](alanlar/) — alan başına kart: alt alanlar, katmanlara dağılım, uçlar, tablolar, bağımlılıklar",
              "- [akislar/](akislar/) — alan başına uç akışları: uç → servis → adımlar → hata dalları → testler",
              "- [veri.md](veri.md) — tablolar, sahipleri, başka alanlardan erişim",
              "- [bilesenler.md](bilesenler.md) — alan dışı teknik bileşenler (infra, lib, core ...)",
              "- [standart-farki.md](standart-farki.md) — eşleme, taslak architecture.yaml, check sonucu",
              f"- [sorular.md](sorular.md) — script'in karar veremediği {len(questions)} nokta"]
    write("README.md", lines)
    # katmanlar
    lines = ["# Katmanlar (üst klasörler)", "", "| klasör | dosya | alt klasör | rol dağılımı |", "|---|---|---|---|"]
    for t in asis["order"]:
        info = asis["layers"][t]
        lines.append(f"| `{t}` | {info['files']} | {len(info['children'])} | " + ", ".join(f"{ROLE_TR.get(k, k)} {n}" for k, n in list(info["roles"].items())[:5]) + " |")
    lines += ["", "## Bağımlılık matrisi (satır → sütun import sayısı)", ""]
    order = asis["order"]
    m = {(a, b): n for a, b, n in asis["layer_edges"]}
    lines += ["| → | " + " | ".join(order) + " |", "|---|" + "---|" * len(order)]
    lines += [f"| **{a}** | " + " | ".join(str(m.get((a, b), "")) for b in order) + " |" for a in order]
    if asis["back_edges"]:
        lines += ["", "## Ters yönlü bağımlılıklar", "", "Çoğunluk yönüne aykırı import'lar:", ""]
        for b in asis["back_edges"]:
            lines.append(f"- `{b['from']}` → `{b['to']}`: {b['count']} (ters yönde {b['against']})")
            lines += [f"  - `{e}`" for e in b["examples"]]
    write("katmanlar.md", lines)
    # alanlar ve akışlar
    for d, v in doms.items():
        files = sorted(p for p, a in assign.items() if a.get("domain") == d and recs[p]["area"] == "src")
        lines = [f"# Alan: {d}", "", f"> {v['doc']}" if v["doc"] else "> (amaç satırı yok)", "",
                 f"- **Dosya:** {v['files']} ({v['lines']} satır) · **uç:** {len(v['routes'])} · **tablo:** {', '.join(v['tables']) or '-'}",
                 f"- **Test:** {v['tests']} dosya, {v['test_cases']} test",
                 f"- **Dış servis:** {', '.join(v['sdk']) or '-'}",
                 f"- **Kullandığı alanlar:** {', '.join(f'{k} ({n})' for k, n in v['uses'].items()) or '-'}",
                 f"- **Kullanan alanlar:** {', '.join(f'{k} ({n})' for k, n in v['used_by'].items()) or '-'}"]
        if v["subs"]:
            lines += ["", "## Alt alanlar", ""]
            for sub, n in v["subs"].items():
                init = recs.get(f"{src}/{groups['containers'][0]}/{d}/{sub}/__init__.py") if groups["containers"] else None
                lines.append(f"- `{sub}` ({n} dosya)" + (f" — {init['doc']}" if init and init.get("doc") else ""))
        lines += ["", "## Katmanlara dağılım", ""]
        by: dict[str, list[str]] = defaultdict(list)
        for p in files:
            by[p[len(src) + 1:].split("/")[0]].append(p)
        for t, ps in sorted(by.items(), key=lambda x: order.index(x[0]) if x[0] in order else 99):
            lines.append(f"### `{t}/` ({len(ps)})")
            for p in ps[:40]:
                r = recs[p]
                lines.append(f"- `{p[len(src) + 1:]}` — {ROLE_TR.get(r['role'], r['role'])}" + (f": {r['doc'][:90]}" if r.get("doc") else ""))
            if len(ps) > 40:
                lines.append(f"- … {len(ps) - 40} dosya daha")
        if v["leaks"]:
            lines += ["", "## Başka alanın iç dosyasına doğrudan erişim", ""] + [f"- `{x}`" for x in v["leaks"][:15]]
        write(f"alanlar/{d}.md", lines)
        if v["routes"]:
            fl = [f"# Akışlar: {d}", "", f"{len(v['routes'])} uç. Taslaktır: adımlar servis metodunun `self.<alan>.<metot>()` çağrılarından, "
                  "hata dalları `raise` ifadelerinden, testler yol metninden ya da servis çağrısından bulundu.", ""]
            for rt in sorted(v["routes"], key=lambda x: (x["path"], x["method"])):
                fl += route_flow(rt, recs, idx, graph, assign) + [""]
            write(f"akislar/{d}.md", fl)
    # veri
    lines = ["# Veri: tablolar ve sahipleri", "", "| tablo | sahip (alan) | model dosyası | doğrudan kullanan diğer alanlar |", "|---|---|---|---|"]
    for t, o in sorted(groups["owners"].items(), key=lambda x: (x[1]["owner"] or "~", x[0])):
        others = [u for u in o["users"] if u != o["owner"]]
        lines.append(f"| `{t}` | {o['owner'] or '**belirsiz**'} | `{o['file'][len(src) + 1:]}` | {', '.join(others) or '-'} |")
    write("veri.md", lines)
    # bileşenler
    lines = ["# Teknik bileşenler (alan dışı)", "", "| bileşen | dosya | amaç | roller | dış servis | kullananlar | yüzey (__all__) |", "|---|---|---|---|---|---|---|"]
    for comp, c in sorted(asis["components"].items()):
        lines.append(f"| `{comp}` | {c['files']} | {(c['doc'] or '')[:80]} | " + ", ".join(f"{ROLE_TR.get(k, k)} {n}" for k, n in c["roles"].items())
                     + f" | {', '.join(c['sdk']) or '-'} | {', '.join(f'{k} {n}' for k, n in c['users'].items()) or '-'} | {len(c['surface'])} |")
    write("bilesenler.md", lines)
    # standart farkı
    lines = ["# nightshift standardına göre", "", "## Katman eşlemesi", "", "| proje | nightshift | nasıl |", "|---|---|---|"]
    lines += [f"| `{r['from']}` | `{r['to'] or '?'}` | {r['how']} |" for r in mapping["rows"]]
    lines += ["", "## Taslak architecture.yaml", "", "```yaml", mapping["architecture_yaml"].rstrip(), "```", "", "## `nightshift layout check` (taslakla, geçici kopyada)", ""]
    if chk.get("skipped"):
        lines.append(f"Koşulmadı: {chk['skipped']}.")
    elif chk.get("error"):
        lines.append(f"Koşulamadı: {chk['error']}")
    else:
        lines.append(f"**{chk.get('errors')} hata, {chk.get('warnings')} uyarı.** Kural başına:")
        for r, v in (chk.get("by_rule") or {}).items():
            lines += ["", f"### {r} — {v['count']}"] + [f"- {e}" for e in v["examples"]]
        if chk.get("warn_rule"):
            lines += ["", "### Uyarılar"] + [f"- {r}: {v['count']} (ör. {v['examples'][0]})" for r, v in chk["warn_rule"].items()]
    write("standart-farki.md", lines)
    # sorular
    lines = ["# Açık sorular", "", "Script'in sinyalleri çelişti; tahmin etmedi. Cevap: `nightshift discover answer <Q> <seçenek> --why \"..\"` (`-` = alan dışı).", ""]
    for q in questions:
        ev = " · ".join(f"{k}: {v}" for k, v in q["evidence"].items())
        lines.append(f"- **{q['id']}** `{q['path']}` ({ROLE_TR.get(q['role'], q['role'])}) → {' / '.join(q['options'])}  — {ev}")
    if not questions:
        lines.append("Açık soru yok.")
    write("sorular.md", lines)
    return written


# ── komutlar ─────────────────────────────────────────────────────────────────────────────────────
STAGES = ["S0", "S1", "S2", "S3", "S4", "S5", "S6"]


def run(project: Path, nightshift_root: Path, upto: str | None, only: str | None) -> list[str]:
    steps = {"S0": lambda: stage_roots(project), "S1": lambda: stage_inventory(project), "S2": lambda: stage_graph(project),
             "S3": lambda: stage_roles(project), "S4": lambda: stage_groups(project), "S5": lambda: stage_asis(project),
             "S6": lambda: {**stage_mapping(project, nightshift_root), **layout_check(project, nightshift_root)}}
    names = [only] if only else STAGES[: STAGES.index(upto) + 1] if upto else STAGES
    out = []
    for s in names:
        res = steps[s]()
        if s == "S0":
            res = {"aday": [f"{c['path'] or '.'} {c['kind']}" for c in res["candidates"]], "seçilen": res["selected"]}
            if res["seçilen"] is None:
                cands = ", ".join(f"{c['path'] or '.'} ({c['kind']})" for c in (load(project, "roots.json") or {}).get("candidates", []))
                out.append("S0 kök seçilemedi: " + (f"adaylar {cands}; birini seç: nightshift discover root <yol>, sonra nightshift discover run"
                                                     if cands else "Python ya da TypeScript kodu bulunamadı"))
                break
        elif s == "S1":
            res = {k: res[k] for k in ("files", "parsed", "cached", "migrations")} | {"ayrıştırılamayan": len(res["errors"])}
        out.append(f"{s} " + json.dumps(res, ensure_ascii=False))
    return out


def status(project: Path) -> list[str]:
    d = project / WORK
    if not d.exists():
        return ["discover: başlamadı (nightshift discover run)"]
    out = []
    marks = {"S0": "roots.json", "S1": "inventory.json", "S2": "graph.json", "S3": "files.jsonl", "S4": "groups.json",
             "S5": "asis.json", "S6": "mapping.json"}
    for s, f in marks.items():
        out.append(f"{s} {'✓' if (d / f).exists() else '·'} {f}")
    if (d / "questions.json").exists():
        qs = load(project, "questions.json")
        ans = load_answers(project)
        open_q = [q for q in qs if q["path"] not in ans]
        out.append(f"sorular: {len(qs)}, açık {len(open_q)}")
    if stale_after_answers(project):
        out.append("bayat: cevaplar son koşudan yeni; nightshift discover run")
    return out


def stale_after_answers(project: Path) -> bool:
    """Cevap son tam koşudan (S6) sonra verildiyse eşleme ve taban eski cevaplarla kalmıştır."""
    d = project / WORK
    answers, mapping = d / "answers.json", d / "mapping.json"
    return answers.exists() and mapping.exists() and answers.stat().st_mtime > mapping.stat().st_mtime


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="nightshift discover")
    ap.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="aşamaları koş (varsayılan hepsi)")
    r.add_argument("stage", nargs="?", choices=STAGES, help="bu aşamaya kadar koş (S0'dan başlar; sonrakiler koşmaz)")
    r.add_argument("--only", action="store_true", help="yalnız bu aşama")
    x = sub.add_parser("root", help="S0'da birden çok aday varsa kökü seç")
    x.add_argument("path")
    sub.add_parser("questions", help="açık sorular, satır başına bir")
    a = sub.add_parser("answer", help="soruyu cevapla")
    a.add_argument("qid")
    a.add_argument("choice")
    a.add_argument("--why", required=True)
    g = sub.add_parser("group", help="alan kartı")
    g.add_argument("name")
    f = sub.add_parser("files", help="dosya notları (süzgeçli)")
    f.add_argument("--role")
    f.add_argument("--domain")
    f.add_argument("--limit", type=int, default=40)
    rp = sub.add_parser("report", help="insan için markdown rapor klasörü")
    rp.add_argument("--out")
    fz = sub.add_parser("finalize", help="arch/ dosyalarını yaz (mimari, akışlar, kararlar, türetilenler), geçici klasörü sil")
    fz.add_argument("--keep", action="store_true")
    sub.add_parser("clean", help="geçici klasörü sil")
    args = ap.parse_args(argv)
    project = Path(args.project).resolve()
    nightshift_root = Path(__file__).resolve().parent.parent
    if args.cmd is None:
        print("\n".join(status(project)))
        return 0
    if args.cmd == "run":
        print("\n".join(run(project, nightshift_root, None if args.only else args.stage, args.stage if args.only else None)))
        return 0
    if args.cmd == "root":
        roots = load(project, "roots.json")
        if not any(c["path"] == args.path for c in roots["candidates"]):
            names = ", ".join(c["path"] or "." for c in roots["candidates"]) or "yok"
            print(f"discover: aday değil: {args.path} (adaylar: {names}; aday uygulama klasörüdür, kaynak kökü değil)", file=sys.stderr)
            return 2
        cand = next(c for c in roots["candidates"] if c["path"] == args.path)
        if cand.get("kind") != "backend":   # keşif Python kaynağını okur; frontend için standart: nightshift layout init frontend
            print(f"discover: {args.path} {cand.get('kind')} kökü; keşif yalnız Python (backend) kökünü okur. "
                  f"Frontend için: nightshift layout init frontend --root <kaynak kökü>", file=sys.stderr)
            return 2
        roots["selected"] = args.path
        save(project, "roots.json", roots)
        print(f"kök: {args.path}")
        return 0
    if args.cmd == "questions":
        qs = load(project, "questions.json")
        ans = load_answers(project)
        for q in qs:
            if q["path"] in ans:
                continue
            ev = " · ".join(f"{k}: {v}" for k, v in q["evidence"].items())
            print(f"{q['id']} {q['path']} [{q['role']}] → {' / '.join(q['options'])} — {ev}")
        return 0
    if args.cmd == "answer":
        qs = {q["id"]: q for q in load(project, "questions.json")}
        q = qs.get(args.qid)
        if q is None or args.choice not in q["options"]:
            print(f"discover: geçersiz soru ya da seçenek ({', '.join(q['options']) if q else 'soru yok'})", file=sys.stderr)
            return 2
        ans = load(project, "answers.json") if (project / WORK / "answers.json").exists() else {}
        ans[q["path"]] = {"choice": args.choice, "why": args.why}
        save(project, "answers.json", ans)
        print(f"{args.qid} → {args.choice}; cevaplar bitince yeniden koş: nightshift discover run (önbellekli, birkaç saniye)")
        return 0
    if args.cmd == "group":
        asis = load(project, "asis.json")
        v = asis["domains"].get(args.name)
        if v is None:
            print(f"alan yok: {args.name}; alanlar: {', '.join(asis['domains'])}")
            return 1
        print(f"{args.name}: {v['doc']}")
        print(f"dosya {v['files']} ({v['lines']} satır) · uç {len(v['routes'])} · tablo {', '.join(v['tables']) or '-'} · test {v['tests']}")
        print("katman: " + ", ".join(f"{k} {n}" for k, n in v["by_top"].items()))
        print("roller: " + ", ".join(f"{k} {n}" for k, n in v["roles"].items()))
        print("alt alan: " + (", ".join(v["subs"]) or "-"))
        print("kullanır: " + (", ".join(v["uses"]) or "-") + " · kullanan: " + (", ".join(v["used_by"]) or "-"))
        print("dış servis: " + (", ".join(v["sdk"]) or "-"))
        return 0
    if args.cmd == "files":
        groups = load(project, "groups.json")
        n = 0
        for rec in load(project, "files.jsonl"):
            if args.role and rec.get("role") != args.role:
                continue
            if args.domain and groups["assign"].get(rec["path"], {}).get("domain") != args.domain:
                continue
            print(f"{rec['path']}  {rec.get('role')}  {rec.get('why', '')}")
            n += 1
            if n >= args.limit:
                print("… (--limit)")
                break
        return 0
    if args.cmd == "report":
        out = Path(args.out).resolve() if args.out else project / WORK / "rapor"
        files = stage_report(project, out)
        print(f"rapor: {out} ({len(files)} dosya)")
        return 0
    if args.cmd == "finalize":
        qs = load(project, "questions.json")
        ans = load_answers(project)
        open_q = [q["id"] for q in qs if q["path"] not in ans]
        if open_q:
            print(f"discover: açık soru var: {', '.join(open_q[:10])}", file=sys.stderr)
            return 1
        if stale_after_answers(project):
            print("discover: cevaplar son koşudan yeni; önce nightshift discover run (eşleme eski cevaplarla yazılmasın)", file=sys.stderr)
            return 1
        mapping = load(project, "mapping.json")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import importlib
        from datetime import date
        lay = importlib.import_module("layout")
        if lay.has_manifest(project):
            print("discover: arch/architecture.yaml (ya da eski kökteki architecture.yaml) zaten var; elle birleştir", file=sys.stderr)
            return 1
        try:   # önce kararlar: listeye eklenemiyorsa hiçbir şey yazılmaz
            dec, added, dec_warn = write_decisions(project, ans, date.today().isoformat())
        except DecisionsError as exc:
            print(f"discover: {exc}", file=sys.stderr)
            return 1
        for w in dec_warn:   # sonraki adım düşse de görünsün
            print(f"uyarı: {w}")
        dest = project / lay.MANIFEST
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(mapping["architecture_yaml"], encoding="utf-8")
        try:
            written, n = write_flows(lay, project)
            base = lay.baseline(project, False)
            cfg = lay.load(project)
            facts = lay.archfacts().write(lay.archmap().Project(cfg, lay.list_files(cfg)), lay.archmap())
        except lay.LayoutError as exc:
            print(f"discover: {lay.MANIFEST} yazıldı ama akış/taban üretilemedi: {exc}", file=sys.stderr)
            return 1
        if not args.keep:
            shutil.rmtree(project / WORK)
        print(f"{lay.MANIFEST} yazıldı (katmanlar, envanter, " + ("map, " if "layout: mapped" in mapping["architecture_yaml"] else "") + "veri sahipliği)")
        print(f"{dec.relative_to(project).as_posix()}: bu keşifte {added} karar yazıldı (gerekçeleriyle)")
        print(f"akışlar: {n} akış, {len(written)} dosya (arch/flows/)")
        print(f"türetilenler: {', '.join(facts) or '-'}")
        print(f"taban: {base} (bugünkü ihlaller dondu; yenileri engellenir)")
        if not (project / lay.OWNERSHIP).exists():
            try:
                print("risk alanları (taslak): " + "; ".join(lay.write_ownership(project)))
            except lay.LayoutError as exc:
                print(f"discover: risk alanları taslağı yazılamadı: {exc}", file=sys.stderr)
        print("gözden geçir, insan onayıyla commit'le. Sonra: nightshift layout anchor, nightshift layout verify")
        return 0
    if args.cmd == "clean":
        shutil.rmtree(project / WORK, ignore_errors=True)
        print("geçici keşif klasörü silindi")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
