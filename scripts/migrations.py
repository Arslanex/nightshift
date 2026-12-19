"""layout göç ve RLS kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


_NAME = r'(?:"[^"]+"|(?:\w|\{[^}]*\})+)'
_TABLE = rf"((?:{_NAME}\.)?{_NAME})"
ALTER_RLS = re.compile(rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{_TABLE}([^;\"']*)", re.I)
POLICY_ON = re.compile(rf"\bCREATE\s+POLICY\s+{_NAME}\s+ON\s+{_TABLE}", re.I)


def _table_key(name: str) -> str:
    """'"public"."Notes"' -> 'notes'; 'audit.notes' -> 'audit.notes' (public şeması düşer, başka şema kalır)."""
    schema, _, table = name.replace('"', "").lower().rpartition(".")
    return table if schema in ("", "public") else f"{schema}.{table}"


def _upgrade_sql(text: str) -> str:
    """Göç dosyası downgrade() gövdesi olmadan (modül sabitleri ve yardımcılar dahil); yorum ve docstring'siz, Python
    kaçışlı tırnağı (\\") düz. Geri almadaki ENABLE sayılmaz."""
    code = _lay().code_only(text)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code.replace('\\"', '"')
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
    if fn:
        lines = code.splitlines()
        code = "\n".join(lines[:fn.lineno - 1] + lines[fn.end_lineno:])
    return code.replace('\\"', '"')


def migration_root(cfg: Cfg) -> str | None:
    """Kaynak kökü dışındaki göç kökü: alembic.ini'nin script_location'ı (ör. migrations). alembic.ini kaynak kökünden
    proje köküne doğru aranır (monorepo'da backend/alembic.ini); yol dosyanın klasörüne göre çözülür. Göç kökü
    çalışma zamanı paketinin dışında olabilir: göç tablo sahibi rolle dağıtım adımında koşar, uygulama göçü içe almaz."""
    import configparser
    project, src = cfg.project.resolve(), cfg.src.resolve()
    ini = alembic_ini(cfg)
    if ini is None:   # alembic.ini yoksa varsayılan yer: src ve tests ile aynı seviyedeki migrations/
        home = app_home(cfg)
        return (home / "migrations").relative_to(project).as_posix() if (home / "migrations" / "versions").is_dir() else None
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read(ini, encoding="utf-8")
        loc = parser.get("alembic", "script_location", fallback="").strip()
    except (configparser.Error, UnicodeDecodeError):
        return None
    loc = re.sub(r"^%\(here\)s[/\\]?", "", loc).strip()
    if not loc or ":" in loc:   # paket kaynağı (paket:yol) kaynak kökünün içindedir
        return None
    path = (ini.parent / loc).resolve()
    if path == src or src in path.parents or not path.is_dir():
        return None   # kaynak kökünün içinde: varsayılan yer
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return None


def alembic_ini(cfg: Cfg) -> Path | None:
    """Geçerli alembic.ini: kaynak kökünden proje köküne doğru ilk bulunan (monorepo'da backend/alembic.ini)."""
    project, d = cfg.project.resolve(), cfg.src.resolve()
    while True:
        if (d / "alembic.ini").is_file():
            return d / "alembic.ini"
        if d == project or project not in d.parents:
            return None
        d = d.parent


SKIP_DIRS = {"node_modules", "__pycache__", "site-packages", "venv", "dist", "build"}


def walk_own(project: Path):
    """os.walk, projenin kendi klasörleriyle: gizli klasörler (.git, .venv), bağımlılık ve üretim klasörleri budanır
    (sanal ortamdaki alembic paketi sahte göç alanı açmasın)."""
    for here, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        yield here, dirs, files


def app_home(cfg: Cfg) -> Path:
    """Uygulama klasörü: src ve tests'in durduğu yer (src/app -> proje kökü; backend/src/app -> backend). Göçler ve
    alembic.ini burada durur."""
    project = cfg.project.resolve()
    try:
        return project / (_lay().app_folder(cfg.src.resolve().relative_to(project).as_posix()) or ".")
    except ValueError:   # kaynak kökü proje dışında
        return project


MIGRATION_INI = STANDARDS / "backend/profiles/sql/alembic.ini"


def alembic_ini_text(cfg: Cfg, home: Path) -> str:
    """Şablon alembic.ini; prepend_sys_path kaynak klasörünü (src/app -> src; app -> uygulama klasörü) ini'ye göre gösterir."""
    srcdir = os.path.relpath(cfg.src.resolve().parent, home.resolve())
    return MIGRATION_INI.read_text(encoding="utf-8").replace("%(here)s/src", "%(here)s" + ("" if srcdir == "." else "/" + srcdir))


def inner_migration_dirs(cfg: Cfg) -> list[Path]:
    """Kaynak kökünün içindeki göç klasörleri (eski yer: infra/<paket>/migrations, .py taşıyan). Eşlenmiş (mapped)
    projede göçün yeri projenin kendi düzenidir: aranmaz."""
    if cfg.ts or cfg.mapped or str(cfg.manifest.get("profile") or "") != "sql" or not cfg.src.is_dir():   # nosql'de göç yasak yoldur (A4)
        return []
    return sorted(d.resolve() for d in cfg.src.glob("infra/*/migrations") if d.is_dir() and any(d.rglob("*.py")))


def outside_migrations(cfg: Cfg) -> dict[str, str]:
    """Kaynak kökü dışındaki göç kökünün sürüm dosyaları (proje köküne göre yol)."""
    root = migration_root(cfg)
    if not root:
        return {}
    return {f"{root}/versions/{p.name}": p.read_text(encoding="utf-8", errors="replace")
            for p in sorted((cfg.project / root / "versions").glob("*.py")) if p.name != "__init__.py"}


def tenancy(project: Path) -> tuple[str | None, str | None]:
    """Kiracı modeli kararı (arch/decisions.yaml'da subject: tenancy, choice: single|multi; yerine geçen sayılmaz).
    Dönüş: (single|multi|None, sorun)."""
    rows, bad = _lay().NIGHTSHIFT.read_decisions_file(project / "arch/decisions.yaml")
    if bad:
        return None, f"arch/decisions.yaml okunamadı ({bad}): kiracı modeli kararı okunamadı, RLS kuralları kararsız denetlenir"
    rows = [d for d in rows if str(d.get("subject") or "").strip().lower() == "tenancy"
            and str(d.get("status") or "").strip().lower() not in ("superseded", "open")]
    choices = [str(d.get("choice") or "").strip().lower() for d in rows]
    if not choices:
        return None, None
    if len(set(choices)) > 1:
        return None, f"iki etkin tenancy kararı çelişiyor ({', '.join(choices)}): eskisini status: superseded yap"
    return (choices[-1], None) if choices[-1] in ("single", "multi") else \
        (None, f"tenancy kararının seçimi single ya da multi olmalı: {choices[-1] or '-'}")


OWNER_ONLY = re.compile(r"(?m)#[ \t]*rls-owner-only:[ \t]*([\w.\"]+)[ \t]+\S[^\n]{2,}")   # gerekçe aynı satırda   # bilerek politikasız tablo: "# rls-owner-only: <tablo> <gerekçe>"


def migration_warnings(files: dict[str, str], outside: dict[str, str] | None = None, tenancy_choice: str | None = None,
                       roles: bool = False) -> tuple[list[Violation], list[Violation]]:
    """MG: göç sürümünde geri alma (downgrade) yok ya da boş. Sütun silme gibi tek yönlü göç bile gerekçesini
    downgrade gövdesinde yazar (raise NotImplementedError("...") boş sayılmaz).
    RLS: göçler downgrade() gövdesi olmadan okunur; bir göçte DISABLE edilen tablo sayılmaz (alembic dosya adları
    sırayı vermez). Politikası olan
    RLS tablosu FORCE ister (yoksa sahip aşar); politikası hiç olmayan RLS tablosunu sahibi olmayan uygulama rolü hiç
    göremez: hata vermeden boş sonuç (Postgres'te denendi). Bu durumda FORCE önerilmez, sahibi de kilitler. Tablo adı
    koddan gelirse ({t}) ad bilinmez: politika denetlenmez, FORCE sayıyla denetlenir.
    Kiracı modeli (issue #12): tek kiracılıda FORCE istenmez (RLS açılırsa uygulama rolüne politika yeter). Karar yazılıysa
    ve iki rol kuruluyorsa politikasız RLS tablosu hatadır: uygulama rolü o tabloyu hiç okuyamaz. Dönüş: (hatalar, uyarılar)."""
    out: list[Violation] = []
    errs: list[Violation] = []
    versions = {rel: text for rel, text in sorted(files.items())
                if _lay().glob_match("infra/*/migrations/versions/*.py", rel) and not rel.endswith("__init__.py")}
    versions.update(outside or {})   # paket dışı göç kökü (alembic.ini script_location)
    enabled: dict[str, str] = {}      # tablo -> RLS'yi açan göç
    disabled: set[str] = set()
    forced: set[str] = set()
    policies: set[str] = set()
    dynamic = {"enable": [], "force": 0, "policy": 0}
    unforced_later: set[str] = set()
    owner_only = {_table_key(m.group(1)) for text in versions.values() for m in OWNER_ONLY.finditer(text)}
    roles = roles or any(_lay().deploymap().app_role(_upgrade_sql(text)) for text in versions.values())   # yorum ve docstring'siz   # rolü göçle kuran proje
    for rel, text in versions.items():
        sql = _upgrade_sql(text)
        state: dict[str, str] = {}   # dosya içinde sıra bilinir: tablonun son ENABLE/DISABLE'ı
        force: dict[str, bool] = {}  # ve son FORCE/NO FORCE'u
        for m in ALTER_RLS.finditer(sql):
            key, clause = _table_key(m.group(1)), m.group(2).upper()
            for act in re.finditer(r"\b(ENABLE|DISABLE|(NO\s+)?FORCE)\s+ROW\s+LEVEL", clause):
                word = act.group(1).split()[0]
                if "{" in key:
                    if word == "ENABLE":
                        dynamic["enable"].append(rel)
                    elif word == "FORCE":
                        dynamic["force"] += 1
                elif word in ("ENABLE", "DISABLE"):
                    state[key] = word
                else:
                    force[key] = word == "FORCE"
        for key, word in state.items():   # dosyalar arası sıra bilinmez (alembic adları): son durumu DISABLE olan sayılmaz
            if word == "DISABLE":
                disabled.add(key)
            else:
                enabled[key] = rel
        for key, on in force.items():
            (forced if on else unforced_later).add(key)
        for m in POLICY_ON.finditer(sql):
            key = _table_key(m.group(1))
            if "{" in key:
                dynamic["policy"] += 1
            else:
                policies.add(key)
    by_file: dict[str, list[str]] = {}
    forced -= unforced_later   # bir göçte NO FORCE ile biten tablo FORCE'suz sayılır
    for t, rel in enabled.items():
        if t in disabled:
            continue
        by_file.setdefault(rel, []).append(t)
    for rel, tables in sorted(by_file.items()):
        bare = sorted(t for t in tables if t not in policies and t not in owner_only) if not dynamic["policy"] else []
        if bare and tenancy_choice and roles:
            errs.append(("MG", rel, f"uygulama bu tabloları okuyamaz: {', '.join(bare)} RLS açık, politikası yok ve uygulama "
                                    "sahibi olmayan rolle bağlanıyor (iki rol kurulu): hata vermeden boş sonuç. "
                                    + ("Tek kiracılı projede RLS'yi açma (koruma rol yetkileriyle) ya da uygulama rolüne politika yaz"
                                       if tenancy_choice == "single" else "Kiracı politikasını yaz (ENABLE + politika + FORCE)")
                                    + "; bilerek yalnız sahibin kullandığı tabloysa göçe '# rls-owner-only: <tablo> <gerekçe>' yaz"))
        elif bare:
            out.append(("MG", rel, f"RLS açılıyor ama politikası yok: {', '.join(bare)}. Sahibi olmayan uygulama rolü bu tabloda "
                                   "hiçbir satır görmez (hata vermeden). Uygulama rolüne politika yaz ya da RLS'yi açma; "
                                   "tek kiracılı projede koruma rol yetkileriyledir (uyarı)"))
        unforced = sorted(t for t in tables if t in policies and t not in forced) if not dynamic["force"] and tenancy_choice != "single" else []
        if unforced:
            out.append(("MG", rel, f"RLS politikalı tabloda FORCE ROW LEVEL SECURITY yok: {', '.join(unforced)}. "
                                   "FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)"))
    if len(dynamic["enable"]) > dynamic["force"] and tenancy_choice != "single":
        out.append(("MG", dynamic["enable"][0], "RLS koddan gelen tablo adıyla açılıyor ({...}) ama aynı biçimde FORCE ROW LEVEL "
                                                "SECURITY yok: politikalı tabloda tablo sahibi RLS'yi aşar (uyarı)"))
    for rel, text in versions.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
        body = [b for b in (fn.body if fn else []) if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
        if fn is None or all(isinstance(b, ast.Pass) for b in body):
            out.append(("MG", rel, "downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini "
                                   "raise NotImplementedError(\"...\") ile yaz (uyarı)"))
    if enabled and tenancy_choice is None:
        out.append(("MG", next(iter(enabled.values())), "göçler RLS açıyor ama kiracı modeli kararı yok: arch/decisions.yaml'a "
                                                        "{subject: tenancy, choice: single|multi} yaz; RLS kuralları ona göre "
                                                        "denetlenir (uyarı)"))
    return errs, out

