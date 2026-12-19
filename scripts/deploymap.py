"""nightshift deploy standardı: deploy/ klasörünün kapalı yerleşimi, senaryoya göre zorunlu dosyalar ve taşıma önerileri.

Senaryo deploy: bloğundan okunur (arch/system.yaml varsa orada, yoksa arch/architecture.yaml içinde) (insan kararı; /nightshift:shape sorar):
  deploy:
    scenario: staged            # single | local-prod | staged
    environments: [development, staging, production]   # isteğe bağlı; staged'de qa eklenebilir
    edge: [nginx, cloudflare]   # isteğe bağlı
    monitoring: true            # isteğe bağlı
    apps: [backend, frontend]   # Dockerfile'ı olan uygulama klasörleri
Dosya adları her senaryoda aynıdır; senaryo yalnız hangilerinin var olacağını söyler. Yalnız stdlib.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
from pathlib import Path

ROOT = "deploy"
SCENARIOS = {
    "single": ("development", "production"),         # tek compose.yaml: yerelde ve sunucuda aynı dosya
    "local-prod": ("development", "production"),     # yerelde uygulama doğrudan, docker yalnız servisler
    "staged": ("development", "staging", "production"),
}
OPTIONAL_ENVS = {"staged": ("qa",)}
KNOWN_ENVS = ("development", "qa", "staging", "production")
EDGES = ("nginx", "cloudflare")
SCRIPT_GROUPS = ("dev", "ci", "server", "setup", "checks", "load", "lib", "monitoring")
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+)*$")
JUNK = {".DS_Store", ".gitkeep", "Thumbs.db"}
SECRET = re.compile(r"^\.env(\..+)?$")
SECRET_OK = (".example", ".sample", ".template")
TODO = "nightshift:todo"
TODO_OLD = "crew:todo"   # 1.1 öncesi iskeletler
SKIP_PARTS = {"__pycache__", "node_modules", ".pytest_cache"}

# Zorunlu dosyaların amacı: iskelet bu cümleyle açılır, nightshift layout deploy haritada gösterir.
PURPOSE = {
    "README.md": "Bu projenin ortamları, nasıl başlatıldığı ve nasıl kurulduğu",
    "docker/compose.yaml": "Bütün servisler tek dosyada; yerelde ve sunucuda aynı, fark yalnız .env değerlerinde",
    "docker/compose.base.yaml": "Ortak servis tanımları; ortam dosyaları servisleri extends ile buradan alır",
    "docker/compose.development.yaml": "Yerel geliştirme ve testlerin servisleri (veritabanı, önbellek)",
    "docker/compose.qa.yaml": "QA ortamı: servisler extends ile base'ten, yalnız QA farkları burada",
    "docker/compose.staging.yaml": "Staging: servisler extends ile base'ten; canlının kopyası, sahte ödeme kipinde",
    "docker/compose.production.yaml": "Canlı ortamın servisleri ve ayarları",
    "docker/compose.monitoring.yaml": "İzleme servisleri (metrik, log, panolar)",
    "scripts/dev/start-services.sh": "Yerel geliştirme ve testlerin bağımlı servislerini docker'la başlatır",
    "scripts/dev/start-dev.sh": "Uygulamayı yerelde çalıştırır",
    "scripts/server/deploy-release.sh": "Sunucuda yeni sürümü kurar ve servisleri yeniden başlatır",
    "edge/nginx/nginx.conf": "nginx ana yapılandırması; site dosyaları conf.d/ altında",
    "edge/nginx/conf.d/{env}.conf": "{env} sitesinin nginx yapılandırması",
    "edge/cloudflare/tunnel.{env}.yaml": "{env} için Cloudflare Tunnel giriş kuralları",
    ".github/workflows/test.yml": "Her push'ta lint ve testler",
    ".github/workflows/deploy.yml": "Ortak kurulum adımları (ortam workflow'ları çağırır)",
    ".github/workflows/{env}.yml": "Elle tetiklenir: {env} ortamına kurar",
    "{app}/Dockerfile": "{app} imajının tarifi (ortam farkı build target ile)",
}

# SQL projesinde iki veritabanı rolü (standards/deploy "Veritabanı rolleri"): konteynerin ilk açılışında bir kez koşar.
ROLES = f"{ROOT}/data/postgres/initdb/01-roles.sh"
ROLES_SCRIPT = """#!/usr/bin/env bash
# İki veritabanı rolü. Göç rolü tabloların sahibidir; yalnız göç adımı kullanır (MIGRATION_DATABASE_URL).
# Uygulama rolü yalnız veri yetkisi alır (DATABASE_URL): sahip, superuser ya da BYPASSRLS değildir.
# Postgres konteyneri ilk açılışta (boş veri klasöründe) bir kez koşar: compose'da bu klasörü /docker-entrypoint-initdb.d'ye
# bağla. Yeniden koşturulabilir: var olan veritabanında bir kez elle koş (docker compose exec db bash /docker-entrypoint-initdb.d/01-roles.sh);
# public'teki var olan tablolar, görünümler, bağımsız diziler ve enum tipleri göç rolüne geçer (alembic_version dahil);
# uygulama rolü tablolarda da veri yetkisi alır.
# Ad ve parolalar .env'den gelir: MIGRATION_DB_USER, MIGRATION_DB_PASSWORD, APP_DB_USER, APP_DB_PASSWORD.
# Sonraki göçlerin açtığı tablolar da uygulama rolüne varsayılan yetkiyle açılır (ALTER DEFAULT PRIVILEGES).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \\
  -v db="$POSTGRES_DB" \\
  -v owner="$MIGRATION_DB_USER" -v owner_pw="$MIGRATION_DB_PASSWORD" \\
  -v app="$APP_DB_USER" -v app_pw="$APP_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS', :'owner', :'owner_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'owner') \\gexec
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE', :'app', :'app_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app') \\gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"owner", :"app";
GRANT CREATE ON DATABASE :"db" TO :"owner";
ALTER SCHEMA public OWNER TO :"owner";
SELECT format('ALTER %s %I.%I OWNER TO %I', CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
    WHEN 'f' THEN 'FOREIGN TABLE' WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, n.nspname, c.relname, :'owner')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND pg_get_userbyid(c.relowner) <> :'owner'
    AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i'))) \\gexec
SELECT format('ALTER TYPE %I.%I OWNER TO %I', n.nspname, t.typname, :'owner')
  FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
  WHERE n.nspname = 'public' AND t.typtype = 'e' AND pg_get_userbyid(t.typowner) <> :'owner' \\gexec
GRANT USAGE ON SCHEMA public TO :"app";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO :"app";
SQL
"""
MIGRATE = re.compile(r"\balembic\b[^\n]*\b(upgrade|downgrade)\b")


DEP_SKIP = {".venv", "venv", "node_modules", "site-packages", ".git", "__pycache__", "build", "dist", ".tox"}
PLATFORM_ENV = {"HOME", "PATH", "USER", "PWD", "SHELL", "TERM", "LANG", "TZ", "TMPDIR", "HOSTNAME", "CI", "DEBUG",
                "VIRTUAL_ENV", "PYTHONPATH", "PYTHONUNBUFFERED"}
PLATFORM_PREFIX = ("PYTEST_", "GITHUB_", "RUNNER_", "XDG_", "LC_")




ROLE_LINE = re.compile(r"(?im)^(?![ \t]*(#|--)).*\bCREATE\s+(ROLE|USER)\b(?!\s+MAPPING\b)")   # yorum satırı sayılmaz
ROLE_STMT = re.compile(r"(?im)^(?![ \t]*(?:#|--))[^\n]*?\bCREATE\s+(?P<kind>ROLE|USER)\b(?!\s+MAPPING\b)(?=(?P<rest>[\s\S]{0,400}))")   # rest ileriye bakar: sonraki deyim ayrıca eşleşir
STMT_END = re.compile(r"""["';]|\n[ \t]*\n|\n[ \t]*(?:#|--)|\n[^\n]*\b(?:psql|CREATE|ALTER|GRANT|COMMENT)\b""", re.I)












WORKER = re.compile(r"(?<![-\w])worker(?![-\w])")   # app.main worker, app.worker; --worker-class değil








# Bilinen eski yerler -> standarttaki yeri (deploy/ köküne göre; '../' proje kökü)
MOVES = [
    ("nginx/", "edge/nginx/"),
    ("cloudflare/", "edge/cloudflare/"),
    ("cloudflared/", "edge/cloudflare/"),
    ("postgres/", "data/"),
    ("db/", "data/"),
    ("database/", "data/"),
    ("seed/", "../seed/"),
    ("scripts/deploy/runner/", "scripts/ci/"),
    ("scripts/deploy/server/", "scripts/server/"),
    ("scripts/dev/start-test-services.sh", "scripts/dev/start-services.sh"),
]


class Spec:
    def __init__(self, scenario: str, envs: tuple[str, ...], edge: tuple[str, ...], monitoring: bool, apps: tuple[str, ...]):
        self.scenario, self.envs, self.edge, self.monitoring, self.apps = scenario, envs, edge, monitoring, apps

    @property
    def deployed(self) -> tuple[str, ...]:
        """Sunucuya kurulan ortamlar (development yerelde kalır)."""
        return tuple(e for e in self.envs if e != "development")










CODE_EXTS = {"py", "ts", "tsx", "js", "jsx", "mjs", "cjs", "go", "rs", "java", "kt", "rb", "php", "cs", "json", "md"}




MONITORING_TOOLS = {"alloy", "prometheus", "grafana", "loki", "promtail", "tempo", "otel", "otel-collector", "cadvisor", "alertmanager"}
ENV_ALIASES = {"dev": "development", "prod": "production", "stage": "staging"}


SCRIPT_HINTS = (("server", ("deploy", "release", "backup", "restore", "rollback", "migrate")),
                ("dev", ("start", "dev", "seed", "local")),
                ("ci", ("ci", "test", "lint", "build")),
                ("setup", ("setup", "install", "bootstrap")),
                ("checks", ("check", "health", "smoke")),
                ("load", ("load", "bench", "stress")))






WF = ".github/workflows/"














P4_TEXT = "sır dosyası depoda: gerçek .env sunucuda ya da CI sırlarında durur; depoda yalnız .env.example (.gitignore'a ekle)"


































APP_MANIFESTS = ("package.json", "pyproject.toml", "requirements.txt")
NOT_APPS = ("docs", "e2e", "scripts", "tools", "tests", "packages", "libs", "shared")   # paket tanımı olsa da uygulama sayılmayan yardımcı klasörler




# ── Test ve geliştirme servisleri (nightshift layout facts -> arch/runtime.yaml; verify --run ortam notu) ──
SERVICE_SOURCES = ("deploy/docker/compose.development.yaml", "deploy/docker/compose.yaml",
                   "compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
_VAR = re.compile(r"\$\{\w+:?-([^}]*)\}")

_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_deploymap_{name}", str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        mod.HOST = _HOST
        loader.exec_module(mod)
        _SUBS[name] = mod
    return _SUBS[name]


def _take(name: str, *attrs: str) -> None:
    mod = _sub(name)
    g = globals()
    for attr in attrs:
        g[attr] = getattr(mod, attr)


class _LiveHost:
    def __getattribute__(self, name: str):
        if name in {"__doc__", "__file__", "__name__"}:
            try:
                return globals()[name]
            except KeyError as exc:
                raise AttributeError(name) from exc
        return object.__getattribute__(self, name)

    def __getattr__(self, name: str):
        try:
            return globals()[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value) -> None:
        globals()[name] = value


_HOST = _LiveHost()
for _name in ('dmread', 'dmspec', 'dmsug', 'dmcheck', 'dmskel', 'dmsvc',):
    _sub(_name).bind(_HOST)
_take('dmread', '_walk', 'app_role', 'role_scripts', 'roles_defined', 'db_warnings', 'env_reads', 'example_keys', 'drift_warnings', '_read')
_take('dmspec', 'parse_spec', 'required', 'purpose', 'is_deploy_file', 'classify')
_take('dmsug', 'kebab', 'suggest', 'suggest_workflow', 'files', 'guess', 'tracked', 'p4_text', 'secret_files')
_take('dmcheck', 'check', 'collapse_seed', 'group_moves', '_not_deployed', '_head', '_hints', '_name_lone_site', 'moves', 'move_conflicts', 'commands')
_take('dmskel', 'skeleton', 'block_text', 'key_line', 'block_span', 'set_block', 'app_dir_ok', 'detect_apps')
_take('dmsvc', '_port', '_nocomment', 'services_in', 'test_services', 'services_for_port')
