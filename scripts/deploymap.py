"""crew deploy standardı: deploy/ klasörünün kapalı yerleşimi, senaryoya göre zorunlu dosyalar ve taşıma önerileri.

Senaryo arch/architecture.yaml içindeki deploy: bloğundan okunur (insan kararı; /crew:shape sorar):
  deploy:
    scenario: staged            # single | local-prod | staged
    environments: [development, staging, production]   # isteğe bağlı; staged'de qa eklenebilir
    edge: [nginx, cloudflare]   # isteğe bağlı
    monitoring: true            # isteğe bağlı
    apps: [backend, frontend]   # Dockerfile'ı olan uygulama klasörleri
Dosya adları her senaryoda aynıdır; senaryo yalnız hangilerinin var olacağını söyler. Yalnız stdlib.
"""
from __future__ import annotations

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
TODO = "crew:todo"
SKIP_PARTS = {"__pycache__", "node_modules", ".pytest_cache"}

# Zorunlu dosyaların amacı: iskelet bu cümleyle açılır, crew layout deploy haritada gösterir.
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


def parse_spec(block) -> Spec:
    """deploy: bloğunu doğrular; hata ValueError (check bunu P9 olarak basar)."""
    if not isinstance(block, dict):
        raise ValueError("deploy bir sözlük olmalı (scenario, environments, edge, monitoring, apps)")
    unknown = set(block) - {"scenario", "environments", "edge", "monitoring", "apps"}
    if unknown:
        raise ValueError(f"bilinmeyen alan: {', '.join(sorted(map(str, unknown)))}")
    scenario = block.get("scenario")
    if not isinstance(scenario, str) or scenario not in SCENARIOS:
        raise ValueError(f"scenario şunlardan biri olmalı: {', '.join(SCENARIOS)} (verilen: {scenario!r})")
    base = SCENARIOS[scenario]
    envs = block.get("environments")
    if envs is None:
        envs = list(base)
    if not isinstance(envs, list) or not all(isinstance(e, str) for e in envs):
        raise ValueError("environments bir liste olmalı")
    allowed = set(base) | set(OPTIONAL_ENVS.get(scenario, ()))
    missing, extra = [e for e in base if e not in envs], [e for e in envs if e not in allowed]
    if missing:
        raise ValueError(f"{scenario} senaryosunda şu ortamlar zorunlu: {', '.join(missing)}")
    if extra:
        hint = " (test ayrı ortam değil: testler development servislerini kullanır)" if "test" in extra else ""
        raise ValueError(f"{scenario} senaryosunda olamayan ortam: {', '.join(extra)}{hint}")
    edge = block.get("edge") or []
    if not isinstance(edge, list) or any(e not in EDGES for e in edge):
        raise ValueError(f"edge şunlardan oluşan bir liste olmalı: {', '.join(EDGES)}")
    monitoring = block.get("monitoring") or False
    if not isinstance(monitoring, bool):
        raise ValueError("monitoring true ya da false olmalı")
    apps = block.get("apps") or []
    if not isinstance(apps, list) or any(not isinstance(a, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*", a) or {".", ".."} & set(a.split("/")) or a.split("/")[0] in (ROOT, "arch", "seed") for a in apps):
        raise ValueError("apps proje köküne göre klasör adları listesi olmalı (ör. [backend, frontend])")
    order = [e for e in KNOWN_ENVS if e in envs]
    return Spec(scenario, tuple(order), tuple(e for e in EDGES if e in edge), monitoring, tuple(apps))


# ── Zorunlu ve izinli dosyalar ───────────────────────────────────────────────────────────────
def required(spec: Spec) -> list[str]:
    """Proje köküne göre zorunlu dosyalar, senaryo + ortam + kenar + izleme."""
    d = f"{ROOT}/"
    out = [d + "README.md", d + "scripts/dev/start-services.sh", d + "scripts/dev/start-dev.sh",
           d + "scripts/server/deploy-release.sh", ".github/workflows/test.yml"]
    if spec.scenario == "single":
        out.append(d + "docker/compose.yaml")
    else:
        out += [d + f"docker/compose.{e}.yaml" for e in spec.envs]
        out += [f".github/workflows/{e}.yml" for e in spec.deployed]
    if spec.scenario == "staged":
        out += [d + "docker/compose.base.yaml", ".github/workflows/deploy.yml"]
    if "nginx" in spec.edge:
        out.append(d + "edge/nginx/nginx.conf")
        out += [d + f"edge/nginx/conf.d/{e}.conf" for e in spec.deployed]
    if "cloudflare" in spec.edge:
        out += [d + f"edge/cloudflare/tunnel.{e}.yaml" for e in spec.deployed]
    if spec.monitoring:
        out.append(d + "docker/compose.monitoring.yaml")
    out += [f"{a}/Dockerfile" for a in spec.apps]
    return sorted(dict.fromkeys(out))


def purpose(rel: str) -> str:
    """Zorunlu dosyanın tek cümlelik amacı (bilinmiyorsa boş)."""
    inner = rel[len(ROOT) + 1:] if rel.startswith(ROOT + "/") else rel
    if inner in PURPOSE:
        return PURPOSE[inner]
    for pat, text in PURPOSE.items():
        rx = "^" + re.escape(pat).replace(r"\{env\}", "(?P<env>[a-z]+)").replace(r"\{app\}", "(?P<app>.+)") + "$"
        m = re.match(rx, inner)
        if m:
            return text.format(**m.groupdict())
    return ""


def is_deploy_file(rel: str) -> bool:
    """Deployer ajanının yazabileceği dosya türleri (proje köküne göre yol)."""
    name = rel.rsplit("/", 1)[-1]
    if SECRET.match(name.lower()) and rel != ".env.example":
        return False
    return (rel.startswith(ROOT + "/") or rel.startswith(".github/workflows/") or name in (".dockerignore", "Dockerfile")
            or rel == ".env.example")


def classify(rel: str, spec: Spec | None) -> list[tuple[str, str]]:
    """deploy/ altındaki tek bir dosyanın kural ihlalleri: [(kod, ileti)]. Yol proje köküne göre."""
    if not rel.startswith(ROOT + "/"):
        return []
    inner = rel[len(ROOT) + 1:]
    parts = inner.split("/")
    name = parts[-1]
    if SECRET.match(name) and not name.endswith(SECRET_OK):
        return [("P4", "sır dosyası depoda: gerçek .env sunucuda ya da CI sırlarında durur; depoda yalnız .env.example")]
    if "seed" in parts[:-1]:
        return [("P5", "seed verisi dağıtım dosyası değil: proje kökündeki seed/ klasörüne taşı")]
    hint = suggest(inner)
    move = f" → {ROOT}/{hint}" if hint and not hint.startswith("../") else (f" → {hint[3:]}" if hint else "")
    if spec is None:
        return []
    envs, top = spec.envs, parts[0]
    if name == "README.md":
        return []
    if top == "docker":
        if len(parts) != 2:
            return [("P2", f"docker/ altında yalnız compose dosyaları durur; servis yapılandırması edge/, data/ ya da monitoring/ altına{move}")]
        m = re.fullmatch(r"compose(?:\.([a-z]+))?\.yaml", name)
        if name.startswith("Dockerfile"):
            return [("P2", "Dockerfile uygulamanın yanında durur (<uygulama>/Dockerfile), deploy/docker/ altında değil")]
        if not m:
            return [("P2", "docker/ altında ad compose.yaml, compose.base.yaml, compose.<ortam>.yaml ya da compose.monitoring.yaml olmalı")]
        kind = m.group(1)
        if kind is None:
            return [] if spec.scenario == "single" else [("P2", f"compose.yaml yalnız single senaryosunda; {spec.scenario}'da compose.<ortam>.yaml dosyalarına böl")]
        if kind == "monitoring":
            return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
        if spec.scenario == "single":
            return [("P2", "single senaryosunda uygulama servisleri tek dosyadadır: compose.yaml (büyütmek mimari karardır: deploy bloğunu değiştir)")]
        if kind == "base":
            return [] if spec.scenario == "staged" else [("P2", "compose.base.yaml yalnız staged senaryosunda")]
        if kind in KNOWN_ENVS:
            return [] if kind in envs else [("P3", f"bildirilmemiş ortam: {kind} (deploy.environments: {', '.join(envs)})")]
        extra = " (test ayrı ortam değil: testler development servislerini kullanır)" if kind == "test" else ""
        return [("P2", f"bilinmeyen ortam adı: {kind}; ortamlar {', '.join(KNOWN_ENVS)}{extra}")]
    if top == "edge":
        if len(parts) < 3 or parts[1] not in EDGES:
            return [("P2", f"edge/ altında yalnız {', '.join(EDGES)} klasörleri durur")]
        if parts[1] not in spec.edge:
            return [("P3", f"kenar bildirilmemiş: {parts[1]} (deploy.edge: {', '.join(spec.edge) or 'boş'})")]
        if parts[1] == "nginx":
            if inner == "edge/nginx/nginx.conf":
                return []
            if len(parts) == 4 and parts[2] in ("conf.d", "snippets") and KEBAB.match(name) and name.endswith(".conf"):
                env = name[:-5]
                if parts[2] == "conf.d" and env in KNOWN_ENVS and env not in spec.deployed:
                    return [("P3", _not_deployed(env, spec, "sitesi"))]
                return []
            return [("P2", f"nginx dosyaları: edge/nginx/nginx.conf, conf.d/<ortam>.conf, snippets/<ad>.conf{move}")]
        m = re.fullmatch(r"tunnel\.([a-z]+)\.yaml", name)
        if len(parts) == 3 and m:
            return [] if m.group(1) in spec.deployed else [("P3", _not_deployed(m.group(1), spec, "tüneli"))]
        return [("P2", "cloudflare dosyaları: edge/cloudflare/tunnel.<ortam>.yaml")]
    if top == "data":
        return []
    if top == "monitoring":
        return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
    if top == "scripts":
        if len(parts) < 3 or parts[1] not in SCRIPT_GROUPS:
            return [("P2", f"betikler scripts/<grup>/ altında durur; gruplar: {', '.join(SCRIPT_GROUPS)}{move}")]
        if hint:
            return [("P2", f"standart ad farklı{move}")]
        bad = [p for p in parts[2:] if p != "README.md" and not (KEBAB.match(p) if p == name else re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p))]
        if bad:
            return [("P6", f"ad küçük harf ve tireyle yazılır (ör. start-services.sh): {bad[0]}")]
        return []
    return [("P2", f"deploy/ altında yalnız README.md, docker/, edge/, data/, monitoring/, scripts/ durur{move}")]


MONITORING_TOOLS = {"alloy", "prometheus", "grafana", "loki", "promtail", "tempo", "otel", "otel-collector", "cadvisor", "alertmanager"}
ENV_ALIASES = {"dev": "development", "prod": "production", "stage": "staging"}


def suggest(inner: str) -> str | None:
    """deploy/ köküne göre bir yolun standarttaki yeri (bilinen eski yerlerden); yoksa None. Doğru yerdeki dosyaya
    öneri yapılmaz; ad değişikliği (site-staging.conf -> staging.conf) yalnız eski yerden taşınırken önerilir."""
    new, moved = inner, False
    for old, dst in MOVES:
        if old.endswith("/") and new.startswith(old):
            new, moved = dst + new[len(old):], True
            break
        if new == old:
            new, moved = dst, True
            break
    parts = new.split("/")
    if parts[0] == "docker" and len(parts) > 2:
        if parts[1] in MONITORING_TOOLS:
            new, moved = "monitoring/" + "/".join(parts[1:]), True
        elif parts[1] in ("postgres", "db", "database"):
            new, moved = "data/" + "/".join(parts[2:]), True
        elif parts[1] in ("nginx", "cloudflare", "cloudflared"):
            new, moved = "edge/" + ("nginx" if parts[1] == "nginx" else "cloudflare") + "/" + "/".join(parts[2:]), True
    m = re.fullmatch(r"(?:docker/)?(?:docker-)?compose(?:[.-]([a-z]+))?\.(ya?ml)", new)
    if m:
        env = ENV_ALIASES.get(m.group(1) or "", m.group(1))
        target = f"docker/compose.{env}.yaml" if env else "docker/compose.yaml"
        if target != new:
            new = target
    m = re.fullmatch(r"edge/nginx/conf\.d/[a-z0-9-]*?-(staging|production|qa)\.conf", new)
    if m and moved:
        new = f"edge/nginx/conf.d/{m.group(1)}.conf"
    return new if new != inner else None


# ── Proje okuma ──────────────────────────────────────────────────────────────────────────────
def files(project: Path) -> list[str]:
    """deploy/ altındaki dosyalar (git'in yok saydıkları hariç), proje köküne göre."""
    base = project / ROOT
    if not base.is_dir():
        return []
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z", "-co", "--exclude-standard", "--", ROOT],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            rows = [r for r in out.stdout.split("\0") if r and (project / r).is_file()]
            return sorted(r for r in rows if not SKIP_PARTS & set(r.split("/")) and r.rsplit("/", 1)[-1] not in JUNK)
    except (OSError, subprocess.SubprocessError):
        pass
    return sorted(p.relative_to(project).as_posix() for p in base.rglob("*")
                  if p.is_file() and not SKIP_PARTS & set(p.relative_to(project).parts) and not p.name.endswith(".pyc")
                  and p.name not in JUNK)


def guess(project: Path) -> str | None:
    """deploy bloğu yokken var olan dosyalardan senaryo tahmini (yalnız öneri)."""
    names = {Path(r).name for r in files(project)}
    if "compose.staging.yaml" in names or "compose.staging.yml" in names:
        return "staged"
    if {"compose.production.yaml", "compose.production.yml"} & names:
        return "local-prod"
    if {"compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"} & names:
        return "single"
    return None


def check(project: Path, block) -> tuple[list, list]:
    """(hatalar, uyarılar): her biri (kod, yol, ileti). Blok yoksa yalnız P0 uyarısı."""
    errors, warns = [], []
    present = files(project)
    if block is None:
        if present:
            g = guess(project)
            warns.append(("P0", ROOT, "deploy/ var ama arch/architecture.yaml'da deploy: bloğu yok; senaryo kullanıcıyla seçilir "
                          f"(/crew:shape){f', dosyalardan tahmin: {g}' if g else ''}; taşıma önerileri: crew layout deploy (uyarı)"))
        for rel in present:   # bloksuz: sır dosyası hata; yanlış yerdeki seed yalnız uyarı (blok seçilince hata)
            for c, m in classify(rel, None):
                (errors if c == "P4" else warns).append((c, rel, m if c == "P4" else m + " (uyarı)"))
        return sorted(set(errors)), sorted(set(collapse_seed(warns)))
    try:
        spec = parse_spec(block)
    except ValueError as exc:
        return [("P9", "arch/architecture.yaml", f"deploy bloğu geçersiz: {exc}")], warns
    for rel in present:
        errors += [(c, rel, m) for c, m in classify(rel, spec)]
    errors = collapse_seed(errors)
    for rel in required(spec):
        p = project / rel
        if not p.is_file():
            why = purpose(rel)
            errors.append(("P1", rel, f"zorunlu dosya yok{': ' + why if why else ''} (iskelet: crew layout deploy-init)"))
        elif TODO in _head(p):
            warns.append(("P8", rel, "iskelet doldurulmamış (crew:todo işareti duruyor) (uyarı)"))
    for app in spec.apps:
        for p in sorted((project / app).glob("Dockerfile.*")) if (project / app).is_dir() else []:
            warns.append(("P7", p.relative_to(project).as_posix(), "tek Dockerfile kullan; ortam farkı build target ile (uyarı)"))
    return sorted(set(errors)), sorted(set(warns))


def collapse_seed(rows: list) -> list:
    """Yanlış yerdeki seed klasörü dosya dosya değil, klasör başına tek satır."""
    out, seen = [], {}
    for c, rel, m in rows:
        if c != "P5":
            out.append((c, rel, m))
            continue
        parts = rel.split("/")
        key = "/".join(parts[:parts.index("seed") + 1])
        seen[key] = (seen.get(key, (0, m))[0] + 1, m)
    tail = " (uyarı)"
    out += [("P5", key, (m[:-len(tail)] + f" ({n} dosya)" + tail) if m.endswith(tail) else f"{m} ({n} dosya)")
            for key, (n, m) in seen.items()]
    return out


def group_moves(rows: list[tuple[str, str]], present: list[str] | None = None) -> list[tuple[str, str, int]]:
    """Taşımaları klasör başına toplar: (eski, yeni, dosya sayısı); tek dosyalık ad değişikliği kendi satırında.
    Klasör satırı yalnız o klasörün bütün dosyaları aynı yere gidiyorsa yazılır (present: deploy/ dosyaları)."""
    moved = dict(rows)
    present = present if present is not None else list(moved)
    groups: dict[tuple[str, str], int] = {}
    for old, new in rows:
        o, n = old.split("/"), new.split("/")
        while len(o) > 1 and len(n) > 1 and o[-1] == n[-1]:
            o2, n2 = o[:-1], n[:-1]
            if o2 == n2[:len(o2)] or n2 == o2[:len(n2)]:
                break
            po, pn = "/".join(o2) + "/", "/".join(n2) + "/"
            if any(r.startswith(po) and moved.get(r) != pn + r[len(po):] for r in present):
                break   # klasörde yerinde kalan ya da başka yere giden dosya var
            o, n = o2, n2
        whole = "/".join(o) == old
        key = ("/".join(o) + ("" if whole else "/"), "/".join(n) + ("" if whole else "/"))
        groups[key] = groups.get(key, 0) + 1
    return [(o, n, c) for (o, n), c in sorted(groups.items())]


def _not_deployed(env: str, spec: Spec, what: str) -> str:
    if env == "development":
        return f"development yerelde çalışır, sunucuya kurulmaz: {env} {what} gerekmez"
    return f"bildirilmemiş ortamın {what}: {env} (deploy.environments: {', '.join(spec.envs)})"


def _head(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            return fh.read(4000)
    except OSError:
        return ""


def moves(project: Path) -> list[tuple[str, str]]:
    """Var olan deploy/ dosyalarından taşıma önerileri: (eski yol, yeni yol), proje köküne göre."""
    present = files(project)
    out = []
    for rel in present:
        hint = suggest(rel[len(ROOT) + 1:])
        if hint:
            out.append((rel, hint[3:] if hint.startswith("../") else f"{ROOT}/{hint}"))
    targets: dict[str, int] = {}
    for _, new in out:
        targets[new] = targets.get(new, 0) + 1
    return [(o, n) for o, n in out if targets[n] == 1 and not (project / n).exists()]


def move_conflicts(project: Path) -> list[str]:
    """Önerilemeyen taşımalar: hedef zaten var ya da iki dosya aynı hedefe gidiyor (insan karar verir)."""
    out, seen = [], {}
    for rel in files(project):
        hint = suggest(rel[len(ROOT) + 1:])
        if hint:
            seen.setdefault(hint[3:] if hint.startswith("../") else f"{ROOT}/{hint}", []).append(rel)
    for new, olds in sorted(seen.items()):
        if len(olds) > 1:
            out.append(f"{', '.join(olds)} -> {new}: aynı hedef, birini seç")
        elif (project / new).exists():
            out.append(f"{olds[0]} -> {new}: hedef zaten var, birleştir")
    return out


def commands(spec: Spec) -> list[tuple[str, str]]:
    """Ortam başına nasıl çalışır ve nasıl doğrulanır (ajan ve insan için)."""
    d = f"{ROOT}/docker"
    out = [("test servisleri", f"bash {ROOT}/scripts/dev/start-services.sh"),
           ("yerelde uygulama", f"bash {ROOT}/scripts/dev/start-dev.sh")]
    if spec.scenario == "single":
        out.append(("doğrula", f"docker compose --env-file .env.example -f {d}/compose.yaml config --quiet"))
        return out
    for e in spec.envs:   # ortam dosyası tek başına çalışır; staged'de servisleri extends ile base'ten alır (örnek değerlerle)
        out.append((f"doğrula ({e})", f"docker compose --env-file .env.example -f {d}/compose.{e}.yaml config --quiet"))
    if "nginx" in spec.edge:   # deployer koşmaz: yapılandırma include ile başka dosya okutabilir; tester ya da kullanıcı koşar
        out.append(("doğrula (nginx, tester ya da kullanıcı)", f"nginx -t -c <proje>/{ROOT}/edge/nginx/nginx.conf"))
    if "cloudflare" in spec.edge:
        out += [(f"doğrula (tünel {e})", f"cloudflared tunnel --config {ROOT}/edge/cloudflare/tunnel.{e}.yaml ingress validate") for e in spec.deployed]
    out.append(("betikler", f"shellcheck {ROOT}/scripts/<grup>/<betik>.sh; bash -n <betik>"))
    return out


# ── İskelet ──────────────────────────────────────────────────────────────────────────────────
def skeleton(rel: str, spec: Spec) -> str:
    """Zorunlu dosyanın iskeleti: amaç cümlesi ve crew:todo işareti (check doldurulana dek P8 uyarır)."""
    why = purpose(rel) or "Bu dosyanın amacı"
    name = rel.rsplit("/", 1)[-1]
    if rel.endswith(".sh"):
        return f"#!/usr/bin/env bash\n# {why}.\n# {TODO}: içeriği yaz; ortam değerleri .env'den okunur, sır yazılmaz.\nset -euo pipefail\n"
    if rel.endswith("README.md"):
        rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in commands(spec))
        envs = ", ".join(spec.envs)
        return (f"# Dağıtım\n\n<!-- {TODO}: her ortamın adresini ve kurulum adımlarını yaz -->\n\n"
                f"Senaryo: **{spec.scenario}** · ortamlar: {envs}\n\n| Ne | Komut |\n|---|---|\n{rows}\n")
    if name == "Dockerfile":
        return f"# {why}.\n# {TODO}: tek Dockerfile; geliştirme ve canlı farkı build target ile (FROM ... AS dev / AS prod).\n"
    if rel.endswith(".conf"):
        return f"# {why}.\n# {TODO}: yapılandırmayı yaz; doğrula: nginx -t\n"
    return f"# {why}.\n# {TODO}: içeriği yaz; resmi dokümana göre doğrula (crew layout deploy doğrulama komutlarını verir).\n"


def block_text(spec: Spec) -> str:
    lines = ["deploy:                       # dağıtım senaryosu (insan kararı; standart: crew standards/deploy)",
             f"  scenario: {spec.scenario}",
             f"  environments: [{', '.join(spec.envs)}]"]
    if spec.edge:
        lines.append(f"  edge: [{', '.join(spec.edge)}]")
    if spec.monitoring:
        lines.append("  monitoring: true")
    if spec.apps:
        lines.append(f"  apps: [{', '.join(spec.apps)}]")
    return "\n".join(lines) + "\n"


def set_block(text: str, spec: Spec) -> tuple[str, str | None]:
    """architecture.yaml metninde deploy: bloğunu yazar ya da değiştirir. (yeni metin, eski blok ya da None)."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines) if re.match(r"^[\"']?deploy[\"']?:(\s|$)", ln)), None)
    new = block_text(spec)
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return text + sep + new, None
    end = start + 1
    while end < len(lines):
        ln = lines[end]
        if ln.startswith((" ", "\t")) or not ln.strip():
            end += 1
            continue
        if ln.startswith("#"):   # sütun 0'daki yorum: ardından bloğun girintili satırı geliyorsa bloğun içindedir
            nxt = next((x for x in lines[end + 1:] if x.strip() and not x.startswith("#")), "")
            if nxt.startswith((" ", "\t")):
                end += 1
                continue
        break
    while end > start + 1 and not lines[end - 1].strip():   # bloğun ardındaki boş satırlar yerinde kalır
        end -= 1
    old = "".join(lines[start:end])
    return "".join(lines[:start]) + new + "".join(lines[end:]), old


def detect_apps(project: Path) -> list[str]:
    """Kökteki uygulama klasörleri: Dockerfile'ı (ya da Dockerfile.<x>) olanlar. Tahmindir; deploy-init gösterir."""
    return sorted(d.name for d in project.iterdir()
                  if d.is_dir() and not d.name.startswith(".") and d.name not in (ROOT, "arch", "seed", "node_modules")
                  and ((d / "Dockerfile").is_file() or any(d.glob("Dockerfile.*"))))
