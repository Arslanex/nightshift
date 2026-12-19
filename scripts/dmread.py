"""Dağıtım haritası: proje yürüyüşü, ortam ve sapma.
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
    """deploymap kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dm():
    if HOST is None:
        raise RuntimeError("bind(deploymap) çağrılmadı")
    return HOST


def _walk(project: Path) -> dict[str, list[Path]]:
    """Projenin dosyaları, bağımlılık ve yapı klasörlerine inmeden: kod (.py; testler ve kökteki deploy/ hariç),
    örnek ortam dosyaları (deploy/ dahil), arch/runtime.yaml ve göç dosyaları."""
    out: dict[str, list[Path]] = {"code": [], "env": [], "runtime": [], "migrations": []}
    for d, dirs, names in os.walk(project):
        dirs[:] = sorted(x for x in dirs if x not in _dm().DEP_SKIP and not (x.startswith(".") and x != ".github"))
        rel = Path(d).relative_to(project).parts
        test_dir = "tests" in rel
        for n in sorted(names):
            path = Path(d) / n
            if n == ".env.example":
                out["env"].append(path)
            elif n == "runtime.yaml" and rel[-1:] == ("arch",):
                out["runtime"].append(path)
            elif n.endswith(".py"):
                if "migrations" in rel:
                    out["migrations"].append(path)
                if not (test_dir or rel[:1] == (_dm().ROOT,) or n == "conftest.py" or n.startswith("test_") or n.endswith("_test.py")):
                    out["code"].append(path)
    return out

def app_role(text: str) -> bool:
    """RLS'yi aşmayan bir giriş rolü kuruluyor mu: CREATE USER ya da LOGIN'li CREATE ROLE deyimi (çok satırlı olabilir,
    sıra serbest; deyim noktalı virgülde, tırnakta, boş satırda, yorumda ya da sonraki deyimde biter), SUPERUSER ve
    BYPASSRLS yazılmamış (NOSUPERUSER ve NOBYPASSRLS Postgres'in varsayılanı). USER MAPPING rol değildir."""
    def stmt(m) -> str:
        rest = re.sub(r"(?i)\bPASSWORD\s+'[^'\n]*'", "PASSWORD x", m["rest"])
        rest = re.sub(r':?\\?"\$?\{?\w+\}?\\?"', "x", rest)   # tırnaklı ad: "app", :"app", \"$APP\"
        end = _dm().STMT_END.search(rest)
        return rest[:end.start()] if end else rest
    return any((m["kind"].upper() == "USER" or re.search(r"\bLOGIN\b", s, re.I))
               and not re.search(r"\b(SUPERUSER|BYPASSRLS)\b", s, re.I) for m in _dm().ROLE_STMT.finditer(text) for s in [stmt(m)])

def role_scripts(project: Path) -> list[Path]:
    """Dağıtımın veri klasöründe rol kuran betikler (.sh/.sql, 1 MB'a kadar; yedek ve dökümler okunmaz)."""
    data = project / _dm().ROOT / "data"
    return [p for p in sorted(data.rglob("*")) if p.is_file() and p.suffix in (".sh", ".sql") and p.stat().st_size <= 1 << 20
            and _dm().ROLE_LINE.search(_read(p))] if data.is_dir() else []

def roles_defined(project: Path) -> bool:
    """İki veritabanı rolü kuruluyor mu: betikte superuser olmayan bir giriş rolü (deploy-init'in 01-roles.sh'ı gibi)."""
    return any(app_role(_read(p)) for p in role_scripts(project))

def db_warnings(project: Path, present: list[str], walk: dict[str, list[Path]] | None = None) -> list[tuple[str, str, str]]:
    """P10 (SQL projesi): iki rol kurulmuyor ya da betik postgres servisine bağlanmamış, örnek ortamda göç adresi yok,
    göç adımı göç adresini kullanmıyor."""
    walk = walk or _walk(project)
    out = []
    data = project / _dm().ROOT / "data"
    scripts = role_scripts(project)
    if not scripts and not any(_dm().ROLE_LINE.search(_read(p)) for p in walk["migrations"]):
        out.append(("P10", _dm().ROLES, "veritabanı rolleri kurulmuyor: uygulama kurulum kullanıcısıyla (superuser, tablo sahibi) "
                                  "bağlanır ve RLS hiç uygulanmaz; iskelet: nightshift layout deploy-init (uyarı)"))
    composes = [rel for rel in present if re.search(r"(^|/)compose[\w.-]*\.ya?ml$", rel)]
    pg = [rel for rel in composes if any(re.search(r"postgres|postgis|pgvector", sv["image"]) for sv in _dm().services_in(_read(project / rel)))]
    if scripts and pg and not any("docker-entrypoint-initdb.d" in _read(project / rel) for rel in composes):
        out.append(("P10", pg[0], f"rol betiği ({scripts[0].relative_to(project).as_posix()}) postgres servisine bağlanmamış: "
                                  "klasörü /docker-entrypoint-initdb.d'ye bağla ve MIGRATION_DB_*/APP_DB_* değişkenlerini "
                                  "servise ver (uyarı)"))
    for path in walk["env"]:
        text = _read(path)
        if re.search(r"(?m)^\s*DATABASE_URL\s*=", text) and not re.search(r"(?m)^\s*MIGRATION_DATABASE_URL\s*=", text):
            out.append(("P10", path.relative_to(project).as_posix(),
                        "DATABASE_URL var, MIGRATION_DATABASE_URL yok: göç uygulamanın adresiyle koşar (uyarı)"))
    env_py = any(p.name == "env.py" and "MIGRATION_DATABASE_URL" in _read(p) for p in walk["migrations"])
    dockerfiles = sorted(p.relative_to(project).as_posix() for p in [*project.glob("Dockerfile*"), *project.glob("*/Dockerfile*")]
                         if p.is_file())
    for rel in [*present, *dockerfiles] if not env_py else []:   # göçün env.py'si göç adresini kendisi okuyorsa komut serbest
        text = _read(project / rel)
        if _dm().MIGRATE.search(text) and "MIGRATION_DATABASE_URL" not in text:
            out.append(("P10", rel, "göç adımı MIGRATION_DATABASE_URL kullanmıyor: tablolar uygulama rolüyle açılır, "
                                    "uygulama sahip olur (uyarı)"))
    return out

def env_reads(text: str) -> set[str]:
    """Kodun okuduğu ortam değişkeni adları: os.environ["X"] (atama değil), environ.get / getenv("X"), "X" in os.environ.
    Yorum ve docstring sayılmaz (AST)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()

    from_os = {a.asname or a.name: a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "os"
               for a in n.names}   # yerel ad -> os'taki ad (from os import environ as env)
    os_names = {"os"} | {a.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
                         if a.name == "os" and a.asname}

    def os_attr(n, attr: str) -> bool:   # os.environ / os.getenv ya da os'tan içe aktarılan ad (request.environ değil)
        return (isinstance(n, ast.Attribute) and n.attr == attr and isinstance(n.value, ast.Name) and n.value.id in os_names) or \
               (isinstance(n, ast.Name) and from_os.get(n.id) == attr)

    def env_obj(n) -> bool:
        return os_attr(n, "environ")

    def name(n) -> str | None:
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", n.value) else None

    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and env_obj(n.value):
            out.add(name(n.slice))
        elif isinstance(n, ast.Call) and n.args:
            f = n.func
            if (isinstance(f, ast.Attribute) and f.attr in ("get", "pop") and env_obj(f.value)) or os_attr(f, "getenv"):
                out.add(name(n.args[0]))
        elif isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], (ast.In, ast.NotIn)) and env_obj(n.comparators[0]):
            out.add(name(n.left))
    return {x for x in out if x and x not in _dm().PLATFORM_ENV and not x.startswith(_dm().PLATFORM_PREFIX)}

def example_keys(paths: list[Path]) -> set[str]:
    """Örnek ortam dosyalarındaki anahtar adları (değer okunmaz)."""
    return {m for p in paths for m in re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", _read(p))}

def drift_warnings(project: Path, walk: dict[str, list[Path]] | None = None) -> list[tuple[str, str, str]]:
    """P11: kodda okunan ortam değişkeni hiçbir .env.example'da yok; kodda iş ya da zamanlanmış iş var (arch/runtime.yaml)
    ama dağıtımın compose dosyalarında worker süreci yok. Kod görevleri bunları ekler, dağıtım geride kalır."""
    walk = walk or _walk(project)
    out = []
    read: dict[str, str] = {}
    for path in walk["code"]:
        for n in sorted(env_reads(_read(path))):
            read.setdefault(n, path.relative_to(project).as_posix())
    known = example_keys(walk["env"])
    missing = sorted(set(read) - known)
    if missing:
        where = walk["env"][0].relative_to(project).as_posix() if walk["env"] else ".env.example (yok)"
        out.append(("P11", where, f"kodun okuduğu ortam değişkeni örnek ortam dosyasında yok: {', '.join(missing)} "
                                  f"(ilki {read[missing[0]]}); dağıtım bu değeri vermez (uyarı)"))
    has_jobs = any(re.search(r"(?m)^(jobs|schedules):\s*\n\s+- ", _read(p)) for p in walk["runtime"])
    compose = [p for p in sorted((project / _dm().ROOT / "docker").glob("compose*.y*ml")) if "development" not in p.name] \
        if (project / _dm().ROOT / "docker").is_dir() else []
    if has_jobs and compose and not any(_dm().WORKER.search("\n".join(_dm()._nocomment(ln) for ln in _read(p).splitlines()))
                                        or any("worker" in sv["name"] for sv in _dm().services_in(_read(p))) for p in compose):
        out.append(("P11", compose[0].relative_to(project).as_posix(),
                    "kodda iş ya da zamanlanmış iş var (arch/runtime.yaml) ama dağıtımda worker süreci yok: canlıda "
                    "koşmazlar; compose'a worker servisi ekle (uyarı)"))
    return out

def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
