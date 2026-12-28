#!/usr/bin/env python3
"""nightshift durum aracı. Sıra, durum ve kapılar burada; modelin belleğinde değil.

  ns init <dizin>            iskeleti kopyalar, bağımlılıkları kurar, plan formunu açar
  ns plan-check              planın eksiğini adıyla söyler
  ns approve                 kişinin onayını kaydeder (plan-check yeşilse)
  ns next                    sıradaki işi, faz sonunu veya bitişi söyler
  ns done <id>               iş sonu kapısı: üret, kapsam, hızlı denetim, ilgili testler, commit
  ns phase <faz>             faz sonu kapısı: tam denetim ve bütün testler
  ns review <faz> <yok|-|dosya>  inceleyicinin bulgularını tek düzeltme işine çevirir ("-": stdin)
  ns block <id> <neden>      işi engelli yapar, yarım değişikliği geri alır
  ns report                  sabah raporunu yazar
  ns night                   geceyi kişisiz başlatır

Yalnız Python standart kütüphanesi.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
TEMPLATE = PLUGIN / "templates" / "mode1"
AREAS = ("backend", "frontend", "deploy")
LAYOUTS = ("tek-sutun", "ust-gezinme", "yan-menu")
MAX_ATTEMPTS = 3

GENERATED = ("frontend/src/api/schema.d.ts", "frontend/src/styles/tokens.css")

# Gece ajanı bunlara yazamaz. Kişi, etkin iş yokken (plan aşamasında) değiştirebilir.
PROTECTED = (
    "backend/scripts/*", "frontend/scripts/*", "deploy/scripts/*",
    "backend/tests/api/test_contract.py", "backend/tests/conftest.py", "backend/alembic.ini",
    # ortak tabanlar: tek tablonun ihtiyacıyla büyütülmez
    "backend/src/app/infra/database/base.py",
    "frontend/tsconfig.json", "frontend/vite.config.ts", "frontend/tests/setup.ts",
    ".nightshift/*", *GENERATED,
)

# Senaryonun her zaman dokunduğu bağlantı dosyaları; iş kaydında ayrıca yazılmaz.
IMPLICIT = {
    "yeni sayfa": ("frontend/src/app/router.tsx",),
    "yeni ortak bileşen": ("frontend/src/ui/index.ts", "frontend/src/ui/ui.css"),
    "yeni feature": (
        "backend/src/app/main.py", "backend/src/app/infra/database/uow.py",
        "backend/migrations/versions/*",
    ),
    "yeni iş": (
        "backend/src/app/domain/*", "backend/src/app/interface/http/api/*",
        "backend/src/app/main.py",
    ),
    "yeni ayar": (".env.example", "backend/src/app/config/settings.py", "backend/src/app/main.py",
                  "backend/src/app/ports.py"),
}
# Koşucuların gerçekten topladığı test dosyaları; başka adla yazılan test hiç çalışmaz.
TEST_FILES = {"backend": r"backend/tests/(.*/)?test_[^/]*\.py", "frontend": r"frontend/tests/.*\.test\.tsx?"}
ENTRY_WITHOUT_PAGE = ("menü", "dış")  # sayfa kaydındaki `from`: menüden veya site dışından
SITE_NAME_PLACEHOLDER = "Site"  # iskeletteki ad; plan ürünün adını yazar
SHARED_BACKEND = ("domain", "core", "infra", "config", "main.py", "ports.py")
SHARED_FRONTEND = ("ui", "api", "app", "styles", "main.tsx")

TOKEN_KEYS = {"color": ("bg", "surface", "text", "muted", "border", "primary", "primary-text", "danger"),
              "font": ("family", "size-base"), "space": ("1", "2", "3", "4"), "radius": ("base",),
              "width": ("content", "wide", "sidebar")}


# ---------------------------------------------------------------- yardımcılar

def die(message: str, code: int = 2) -> None:
    print(message)
    sys.exit(code)


def find_root(start: Path | None = None) -> Path | None:
    path = (start or Path.cwd()).resolve()
    for candidate in (path, *path.parents):
        if (candidate / ".nightshift").is_dir():
            return candidate
    return None


def root_or_die() -> Path:
    root = find_root()
    if root is None:
        die("HATA: .nightshift bulunamadı. Proje dizininde çalıştırın veya önce: ns init <dizin>")
    return root


def sh(cmd: list[str] | str, cwd: Path, timeout: int = 1800) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"zaman aşımı: {cmd}"
    except FileNotFoundError as exc:
        return 127, f"komut bulunamadı: {exc}"


def free_port(start: int) -> int:
    """`start`tan başlayarak yerelde dinlenmeyen ilk port."""
    import socket
    for port in range(start, start + 200):
        with socket.socket() as s:
            s.settimeout(0.2)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def tail(text: str, lines: int = 60) -> str:
    rows = text.splitlines()
    return "\n".join(rows[-lines:])


def git(root: Path, *args: str) -> str:
    return sh(["git", *args], root)[1]


def load_state(root: Path) -> dict:
    path = root / ".nightshift" / "state.json"
    state = json.loads(path.read_text()) if path.exists() else {}
    state.setdefault("approved", False)
    state.setdefault("jobs", {})
    state.setdefault("phases", {})
    return state


def save_state(root: Path, state: dict) -> None:
    path = root / ".nightshift" / "state.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    tmp.replace(path)


def parse_record(path: Path) -> dict:
    """Üstte düz `anahtar: değer` satırları, ilk boş satırdan sonra Markdown gövde."""
    head, _, body = path.read_text().partition("\n\n")
    record = {"_path": path, "_body": body.strip()}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep and re.fullmatch(r"[a-z_]+", key.strip()):
            record[key.strip()] = value.strip()
    return record


def items(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip() and v.strip() != "yok"]


def load_jobs(root: Path) -> dict[str, dict]:
    jobs = {}
    for path in sorted((root / ".nightshift" / "jobs").glob("*.md")):
        job = parse_record(path)
        job["id"] = job.get("id") or path.name.split("-")[0]
        job["title"] = path.stem.split("-", 1)[-1].replace("-", " ")
        jobs[job["id"]] = job
    return jobs


def job_state(state: dict, job_id: str) -> dict:
    return state["jobs"].setdefault(job_id, {"status": "bekliyor", "attempts": 0})


def phases_in_order(jobs: dict[str, dict]) -> list[str]:
    order: list[str] = []
    for job in jobs.values():
        if job.get("phase") and job["phase"] not in order:
            order.append(job["phase"])
    return order


def section(text: str, heading: str) -> str | None:
    match = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else None


def filled(text: str | None) -> bool:
    return bool(text) and "TODO" not in text


def env_keys(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if re.match(r"^[A-Z][A-Z0-9_]*=", line))
    return {k: v.strip() for k, v in pairs}


def matches(path: str, patterns) -> bool:
    return any(path == p or path.startswith(p.rstrip("/") + "/") or fnmatch.fnmatch(path, p) for p in patterns)


def changed_files(root: Path) -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotepath=off", "status", "--porcelain", "-uall"],
                         cwd=root, capture_output=True, text=True).stdout  # baştaki boşluk anlamlıdır; kırpılmaz
    files = []
    for line in out.splitlines():
        name = line[3:].split(" -> ")[-1].strip().strip('"')
        if name:
            files.append(name)
    return files


# ---------------------------------------------------------------- init

FORMS = {
    "project.md": """# Proje

## Ürün
TODO: ne yapar, kim kullanır, hangi işler var

## Mod
TODO: giriş yapan kullanıcı, rol veya birden fazla kurum var mı? Varsa Mode 1'e sığmaz.

## Dil ve ton
TODO: arayüz dili ve hitap biçimi

## Kararlar
Kişinin verdiği kararlar ve "varsayılan" diye işaretlenen her varsayım buraya yazılır.

## Bekleyenler
Kişinin cevabını bekleyen sorular. Yoksa: yok
""",
    "data.md": """# Kayıtlar

## Kayıtlar
TODO: her kayıt için alanlar, durumlar ve kurallar
""",
    "env.md": """# Ortam anahtarları

Her anahtar kök `.env.example` içinde de bulunur. Değeri olmayan anahtara bağlı iş `waits:` alanıyla işaretlenir.

| Anahtar | Sahibi | Secret | Değer | Açıklama |
|---|---|---|---|---|
""",
    "deploy.md": """# Dağıtım

## Hedef
varsayılan: tek sunucu, Docker Compose, önünde nginx

## Bekleyenler
Alan adı, sertifika ve sunucu bilgisi verilmediyse burada durur. Gece dağıtım yapılmaz.
""",
    "design/design.md": """# Görünüm

## Yerleşim
TODO: tek-sutun, ust-gezinme veya yan-menu; ziyaretçi ve yönetim için ayrı olabilir

## İlkeler
TODO: en çok beş madde; örnek ekranlardan alınanlar dahil

## Ortak bileşenler
İki veya daha fazla sayfanın kullandığı her yapı. Biçim: `- Ad: ne işe yarar`

- PageHeader: sayfa başlığı ve kısa açıklama
- Button: birincil eylem
- Field: etiketli girdi ve hata metni
- Card: çerçeveli içerik kutusu
- LoadingState: yükleniyor durumu
- EmptyState: boş durumu
- ErrorState: hata durumu
""",
    "design/refs/refs.md": """# Örnek ekranlar

Her görüntü için: hangi sayfa, ne alınacak, ne alınmayacak, yazılı tarif.
Marka, görsel ve metin kopyalanmaz; yerleşim ve yoğunluk örnek alınır.

Görüntü verilmedi: hazır tema kullanılır (varsayılan).
""",
}


def cmd_init(args) -> None:
    target = Path(args.dir).resolve()
    if (target / "backend").exists() or (target / ".nightshift").exists():
        die(f"HATA: {target} içinde zaten backend/ veya .nightshift/ var. Üzerine yazılmaz.")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("node_modules", ".venv", "dist", "__pycache__", ".pytest_cache", ".env"))
    ns = target / ".nightshift"
    for name, text in FORMS.items():
        path = ns / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for folder in ("jobs", "design/pages"):
        (ns / folder).mkdir(parents=True, exist_ok=True)
        (ns / folder / ".gitkeep").touch()
    slug = re.sub(r"[^a-z0-9]+", "-", target.name.lower()).strip("-") or "app"
    env = (target / ".env.example").read_text().replace("DEPLOY_PROJECT=app", f"DEPLOY_PROJECT={slug}")
    # Varsayılan portlar başka bir projede kullanılıyorsa boş olan ilk porta geçilir; .env.example değişmez.
    db, smtp, ui = free_port(5432), free_port(1025), free_port(8025)
    for old, new in ((":5432/", f":{db}/"), ("DEPLOY_DB_PORT=5432", f"DEPLOY_DB_PORT={db}"),
                     ("APP_SMTP_PORT=1025", f"APP_SMTP_PORT={smtp}"), ("DEPLOY_MAIL_PORT=1025", f"DEPLOY_MAIL_PORT={smtp}"),
                     ("DEPLOY_MAIL_UI_PORT=8025", f"DEPLOY_MAIL_UI_PORT={ui}")):
        env = env.replace(old, new)
    if (db, smtp, ui) != (5432, 1025, 8025):
        print(f"varsayılan port dolu; .env içinde şunlar kullanıldı: veritabanı {db}, posta {smtp}, posta arayüzü {ui}")
    (target / ".env").write_text(env)  # kapsayıcı adları projeye özgü olur; iki proje birbirinin veritabanını görmez
    if not (target / ".git").exists():
        sh(["git", "init", "-q", "-b", "main"], target)
    print(f"iskelet kopyalandı: {target}")
    if not args.no_install:
        for label, cmd, cwd in (
            ("arka uç bağımlılıkları", ["uv", "sync", "--quiet"], target / "backend"),
            ("ön yüz bağımlılıkları", ["npm", "ci", "--silent"], target / "frontend"),
            ("veritabanı", ["docker", "compose", "--env-file", ".env", "-f", "deploy/compose.dev.yml", "up", "-d", "--wait"], target),
        ):
            rc, out = sh(cmd, cwd)
            print(f"{label}: {'tamam' if rc == 0 else 'OLMADI'}")
            if rc:
                print(tail(out, 15))
    sh(["git", "add", "-A"], target)
    sh(["git", "commit", "-q", "-m", "iskelet: nightshift mode 1"], target)
    print("sıradaki: bu dizinde /nightshift:plan")


# ---------------------------------------------------------------- plan-check

def plan_problems(root: Path) -> list[str]:
    ns = root / ".nightshift"
    problems: list[str] = []

    def need(file: str, headings: tuple[str, ...]) -> str:
        path = ns / file
        text = path.read_text() if path.exists() else ""
        for heading in headings:
            if not filled(section(text, heading)):
                problems.append(f"{file}: '{heading}' bölümü boş")
        return text

    need("project.md", ("Ürün", "Mod", "Dil ve ton"))
    need("data.md", ("Kayıtlar",))
    design = need("design/design.md", ("Yerleşim", "İlkeler", "Ortak bileşenler"))
    shared = set(re.findall(r"^- (\w+):", section(design, "Ortak bileşenler") or "", re.M))

    try:
        tokens = json.loads((ns / "design" / "tokens.json").read_text())
        for group, keys in TOKEN_KEYS.items():
            for key in keys:
                if not str(tokens.get(group, {}).get(key, "")).strip():
                    problems.append(f"design/tokens.json: {group}.{key} yok")
    except (OSError, ValueError) as exc:
        problems.append(f"design/tokens.json okunamadı: {exc}")

    jobs = load_jobs(root)
    ui_index = root / "frontend/src/ui/index.ts"
    exported = set(re.findall(r"\b([A-Z]\w+)\b", ui_index.read_text())) if ui_index.exists() else set()
    schema = root / "frontend/src/api/schema.d.ts"
    known_paths = set(re.findall(r'^\s+"(/[^"]*)":', schema.read_text(), re.M)) if schema.exists() else set()
    router = root / "frontend/src/app/router.tsx"
    routed = router.read_text() if router.exists() else ""
    job_text = {jid: (j["_path"].read_text()) for jid, j in jobs.items()}

    records = sorted((ns / "design" / "pages").glob("*.md"))
    page_routes = {parse_record(p).get("route") for p in records}
    for path in records:
        page, name = parse_record(path), f"design/pages/{path.name}"
        for key in ("route", "audience", "layout", "feature", "data", "from"):
            if not page.get(key):
                problems.append(f"{name}: '{key}' alanı yok")
        if page.get("layout") and page["layout"] not in LAYOUTS:
            problems.append(f"{name}: layout '{page['layout']}' geçersiz ({', '.join(LAYOUTS)})")
        for endpoint in items(page.get("data")):
            m = re.match(r"(GET|POST|PUT|PATCH|DELETE) (/\S*)", endpoint)
            if not m:
                problems.append(f"{name}: data '{endpoint}' biçimi 'GET /yol → Out' olmalı")
            elif m.group(2) not in known_paths and not any(
                    j.get("area") == "backend" and f"{m.group(1)} {m.group(2)}" in job_text[jid] for jid, j in jobs.items()):
                problems.append(f"{name}: '{m.group(1)} {m.group(2)}' ucu ne iskelette var ne de bir arka uç işinde")
        for source in items(page.get("from")):
            if source in ENTRY_WITHOUT_PAGE:
                continue
            if source == page.get("route") or (source not in page_routes and f'"{source}"' not in routed):
                problems.append(f"{name}: from '{source}' başka bir sayfanın rotası, 'menü' veya 'dış' olmalı")
        for component in items(page.get("shared")):
            if component not in shared:
                problems.append(f"{name}: '{component}' ortak bileşen listesinde (design.md) yok")
        if page.get("ref") and page["ref"] != "yok" and not (ns / "design" / page["ref"]).exists():
            problems.append(f"{name}: ref '{page['ref']}' dosyası yok")
        if page.get("route") and f'"{page["route"]}"' not in routed and not any(
                f"design/pages/{path.name}" in items(j.get("reads")) for j in jobs.values()):
            problems.append(f"{name}: bu sayfayı yazan bir iş yok (bir ön yüz işinin reads alanında olmalı)")

    for component in sorted(shared - exported):
        if not any(j.get("scenario") == "yeni ortak bileşen" and component in job_text[jid] for jid, j in jobs.items()):
            problems.append(f"design.md: '{component}' ortak bileşeni ne iskelette var ne de bir işe bağlı")

    if not jobs:
        problems.append("jobs/: hiç iş yok")
    for jid, job in jobs.items():
        name = f"jobs/{job['_path'].name}"
        for key in ("area", "phase", "scenario", "touches", "tests"):
            if not job.get(key):
                problems.append(f"{name}: '{key}' alanı yok")
        for area in items(job.get("area")):
            if area not in AREAS:
                problems.append(f"{name}: area '{area}' geçersiz ({', '.join(AREAS)})")
        if job.get("scenario") and job["scenario"] not in (*IMPLICIT, "düzeltme", "diğer"):
            problems.append(f"{name}: scenario '{job['scenario']}' bilinmiyor ({', '.join((*IMPLICIT, 'diğer'))})")
        for dep in items(job.get("depends")):
            if dep not in jobs:
                problems.append(f"{name}: depends '{dep}' diye bir iş yok")
        for read in items(job.get("reads")):
            if not (ns / read).exists() and not (root / read).exists():
                problems.append(f"{name}: reads '{read}' dosyası yok")
        if not filled(job["_body"]):
            problems.append(f"{name}: iş tanımı boş")

    def cyclic(jid: str, seen: tuple[str, ...]) -> bool:
        return jid in seen or any(cyclic(d, (*seen, jid)) for d in items(jobs.get(jid, {}).get("depends")) if d in jobs)

    for jid in jobs:
        if cyclic(jid, ()):
            problems.append(f"jobs/{jobs[jid]['_path'].name}: bağımlılık döngüsü")

    example = env_keys(root / ".env.example")
    env_md = (ns / "env.md").read_text() if (ns / "env.md").exists() else ""
    for key in re.findall(r"^\| `?([A-Z][A-Z0-9_]+)`? \|", env_md, re.M):
        if key not in example:
            problems.append(f"env.md: {key}, .env.example içinde yok")
    for jid, job in jobs.items():
        for key in items(job.get("waits")):
            if key not in example:
                problems.append(f"jobs/{job['_path'].name}: waits '{key}', .env.example içinde yok")
    for key in example:
        if not key.startswith(("APP_", "VITE_", "DEPLOY_")):
            problems.append(f".env.example: {key} öneksiz (APP_, VITE_ veya DEPLOY_)")
    if example.get("VITE_SITE_NAME") == SITE_NAME_PLACEHOLDER:
        problems.append(".env.example: VITE_SITE_NAME hâlâ iskelet değeri; ürünün adını yaz")
    return problems


def cmd_plan_check(_) -> None:
    root = root_or_die()
    problems = plan_problems(root)
    if problems:
        print(f"plan eksik: {len(problems)} sorun")
        for problem in problems:
            print(f"- {problem}")
        sys.exit(1)
    jobs = load_jobs(root)
    print(f"plan tamam: {len(jobs)} iş, {len(phases_in_order(jobs))} faz")


def sync_site_name(root: Path) -> None:
    """.env kurulumda kopyalanır; kişi adı elle değiştirmediyse planda seçilen ad oraya da yazılır."""
    path, name = root / ".env", env_keys(root / ".env.example").get("VITE_SITE_NAME")
    if name and path.exists() and env_keys(path).get("VITE_SITE_NAME") == SITE_NAME_PLACEHOLDER:
        path.write_text(re.sub(r"(?m)^VITE_SITE_NAME=.*$", lambda _: f"VITE_SITE_NAME={name}", path.read_text()))


def cmd_approve(_) -> None:
    root = root_or_die()
    if plan_problems(root):
        die("HATA: plan eksik; önce ns plan-check yeşil olmalı", 1)
    state = load_state(root)
    state["approved"] = True
    state["approved_at"] = time.strftime("%Y-%m-%d %H:%M")
    save_state(root, state)
    rc, out = regenerate(root)  # planda değişen görünüm değerleri tokens.css'e işlenir
    if rc:
        die("HATA: üretilen dosyalar yenilenemedi:\n" + tail(out, 20), 1)
    sync_site_name(root)
    sh(["git", "add", "-A"], root)  # plan aşamasında değişen her şey (.env.example dahil) gece başlamadan commit'lenir
    sh(["git", "commit", "-q", "-m", "plan: onaylandı"], root)
    print("onay kaydedildi. Gece için: /nightshift:run  veya  ns night")


# ---------------------------------------------------------------- sıra

def phase_state(state: dict, phase: str) -> dict:
    return state["phases"].setdefault(phase, {"status": "açık", "round": 0})


def missing_env(root: Path, job: dict) -> list[str]:
    env = env_keys(root / ".env")
    return [key for key in items(job.get("waits")) if not env.get(key)]


def settle(root: Path, state: dict, jobs: dict[str, dict]) -> None:
    """Koşamayacak işleri işaretler: bağımlılığı düşmüş veya kişiyi bekleyen."""
    changed = True
    while changed:
        changed = False
        for jid, job in jobs.items():
            js = job_state(state, jid)
            if js["status"] != "bekliyor":
                continue
            waiting = missing_env(root, job)
            if waiting:
                js.update(status="kişiyi bekliyor", reason=f"değeri yok: {', '.join(waiting)}")
                changed = True
                continue
            for dep in items(job.get("depends")):
                dep_status = job_state(state, dep)["status"]
                dep_phase = jobs[dep].get("phase")
                phase_red = dep_phase != job.get("phase") and phase_state(state, dep_phase)["status"] == "kırmızı"
                if dep_status in ("engelli", "atlandı", "kişiyi bekliyor") or phase_red:
                    why = f"{dep_phase} fazı kırmızı kapandı" if phase_red else f"{dep} işi {dep_status}"
                    js.update(status="atlandı", reason=f"bağlı olduğu {why}")
                    changed = True
                    break


def runnable(state: dict, jobs: dict[str, dict], job: dict) -> bool:
    for dep in items(job.get("depends")):
        if job_state(state, dep)["status"] != "bitti":
            return False
        dep_phase = jobs[dep].get("phase")
        if dep_phase != job.get("phase") and phase_state(state, dep_phase)["status"] not in ("yeşil", "yeşil, açık bulgu"):
            return False
    return True


def cmd_next(_) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    if not state["approved"]:
        die("NOT_APPROVED: plan onaylanmadı. Önce /nightshift:plan", 1)
    if state.get("deadline") and time.time() > state["deadline"]:
        die("STOP: süre tavanı doldu. Rapor için: ns report", 0)

    if not state.get("branch"):
        dirty = [f for f in changed_files(root)]
        if dirty:
            die("STOP: çalışma ağacı temiz değil; gece başlamaz:\n" + "\n".join(dirty[:10]), 1)
        branch = f"nightshift/{time.strftime('%Y-%m-%d-%H%M')}"
        rc, out = sh(["git", "switch", "-c", branch], root)
        if rc:
            die(f"STOP: dal açılamadı: {out}", 1)
        state.update(branch=branch, started=time.time())

    settle(root, state, jobs)
    active = state.get("active")
    if active and job_state(state, active)["status"] == "yazılıyor":
        save_state(root, state)
        return print_job(root, jobs[active], state)

    for phase in phases_in_order(jobs):
        ps = phase_state(state, phase)
        if ps["status"] != "açık":
            continue
        members = [j for j in jobs.values() if j.get("phase") == phase]
        for job in members:
            if job_state(state, job["id"])["status"] == "bekliyor" and runnable(state, jobs, job):
                job_state(state, job["id"])["status"] = "yazılıyor"
                state["active"] = job["id"]
                save_state(root, state)
                return print_job(root, job, state)
        statuses = [job_state(state, j["id"])["status"] for j in members]
        if "bekliyor" in statuses:
            continue  # başka fazın kapanmasını bekliyor
        if "bitti" in statuses:
            save_state(root, state)
            return print(f"PHASE_END {phase}\nsıradaki: ns phase {phase}")
        ps.update(status="kırmızı", reason="hiçbir işi bitmedi")

    state.pop("active", None)
    save_state(root, state)
    print("DONE: koşacak iş kalmadı.\nsıradaki: ns report")


def print_job(root: Path, job: dict, state: dict) -> None:
    js = job_state(state, job["id"])
    print(f"JOB {job['id']}")
    print(f"dosya: {job['_path'].relative_to(root)}")
    print(f"alan: {job.get('area')}  faz: {job.get('phase')}  deneme: {js['attempts']}/{MAX_ATTEMPTS}")
    print(f"sıradaki: yazar ajanı bu işle başlat; iş bitince yazar `ns done {job['id']}` çalıştırır")


# ---------------------------------------------------------------- iş sonu kapısı

def scope_of(job: dict) -> tuple[str, ...]:
    areas = items(job.get("area"))
    if job.get("scenario") == "düzeltme":
        return tuple(f"{a}/" for a in areas) + (".env.example",)
    return (*items(job.get("touches")), *IMPLICIT.get(job.get("scenario", ""), ()), *(f"{a}/tests/" for a in areas))


def protected_reason(path: str) -> str | None:
    if path in GENERATED:
        return "üretilen dosya; elle yazılmaz, `ns done` yeniler"
    if matches(path, PROTECTED):
        return "korunan dosya; gece değiştirilmez"
    return None


def regenerate(root: Path) -> tuple[int, str]:
    front = root / "frontend"
    if not (front / "node_modules").exists():
        return 0, ""
    rc, out = sh(["node", "scripts/gen-tokens.mjs"], front)
    if rc == 0:
        rc, out = sh(["./scripts/gen-api.sh"], front)
    return rc, out


def related_tests(root: Path, area: str, files: list[str]) -> list[str] | None:
    """İlgili testler. None: alanın bütün testleri."""
    base = root / area
    picked: set[str] = set()
    for f in files:
        if not f.startswith(f"{area}/"):
            continue
        rel = f[len(area) + 1:]
        parts = rel.split("/")
        if parts[0] == "tests":
            if re.search(r"(test_\w+\.py|\.test\.tsx?)$", rel):
                picked.add(rel)
            elif (base / rel).is_file():
                return None  # conftest, helpers: herkesi etkiler
            continue
        if area == "backend":
            inner = rel.removeprefix("src/app/").split("/")
            if inner[0] in SHARED_BACKEND:
                return None
            name = inner[1] if inner[0] == "features" and len(inner) > 1 else Path(rel).stem
            found = [str(p.relative_to(base)) for p in (base / "tests").rglob(f"test_{name}*.py")]
        else:
            inner = rel.removeprefix("src/").split("/")
            if inner[0] in SHARED_FRONTEND:
                return None
            if inner[0] == "features" and len(inner) > 1:
                folder = base / "tests" / "features" / inner[1]
                found = [str(p.relative_to(base)) for p in folder.rglob("*.test.ts*")] if folder.exists() else []
            else:
                found = [str(p.relative_to(base)) for p in (base / "tests").rglob(f"{Path(rel).stem}.test.ts*")]
        if not found:
            return None  # eşlemesi bulunamadı
        picked.update(found)
    return sorted(p for p in picked if (base / p).exists())


def ensure_db(root: Path) -> None:
    sh(["docker", "compose", "--env-file", ".env", "-f", "deploy/compose.dev.yml", "up", "-d", "--wait"], root, 180)


def run_static(root: Path, area: str) -> tuple[int, str]:
    return sh([f"./{area}/scripts/check.sh", "--static"], root)


def run_tests(root: Path, area: str, tests: list[str] | None) -> tuple[int, str]:
    if area == "deploy" or tests == []:
        return 0, ""
    if area == "backend":
        ensure_db(root)
        return sh(["uv", "run", "--quiet", "pytest", "-q", "--no-header", *(tests or [])], root / "backend")
    return sh(["./node_modules/.bin/vitest", "run", "--reporter=dot", *(tests or [])], root / "frontend")


def run_full(root: Path, area: str, smoke: bool) -> tuple[int, str]:
    if area == "backend":
        ensure_db(root)
    cmd = [f"./{area}/scripts/check.sh"] + (["--static"] if area == "deploy" and not smoke else [])
    return sh(cmd, root)


def revert(root: Path) -> None:
    sh(["git", "reset", "-q", "--hard", "HEAD"], root)
    sh(["git", "clean", "-fdq"], root)


def add_note(job: dict, title: str, text: str) -> None:
    with job["_path"].open("a") as f:
        f.write(f"\n\n## Not (ns): {title}\n\n{text}\n")


def new_job(root: Path, jobs: dict[str, dict], slug: str, head: dict, body: str) -> str:
    jid = f"{max((int(j) for j in jobs if j.isdigit()), default=0) + 1:02d}"
    lines = [f"id: {jid}", *(f"{k}: {v}" for k, v in head.items())]
    (root / ".nightshift" / "jobs" / f"{jid}-{slug}.md").write_text("\n".join(lines) + "\n\n" + body.strip() + "\n")
    return jid


def cmd_done(args) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    job = jobs.get(args.id) or die(f"HATA: {args.id} diye bir iş yok")
    js = job_state(state, job["id"])
    if js["status"] != "yazılıyor":
        die(f"HATA: {job['id']} işi '{js['status']}' durumunda; önce ns next", 1)

    red: list[str] = []
    files = changed_files(root)  # ajanın değiştirdikleri; ns'in üretecekleri bundan sonra gelir
    scope = scope_of(job)
    for f in files:
        reason = protected_reason(f)
        if reason:
            red.append(f"KAPSAM: {f} → {reason}")
        elif not matches(f, scope):
            red.append(f"KAPSAM: {f} → işin yazma alanı dışında (touches: {job.get('touches')})")
    areas = items(job.get("area"))
    wants_tests = job.get("scenario") != "düzeltme" and items(job.get("tests")) and set(areas) & {"backend", "frontend"}
    collected = [f for f in files if any(re.fullmatch(p, f) for p in TEST_FILES.values())]
    for f in files:
        if re.match(r"(backend|frontend)/tests/", f) and re.search(r"(_test\.py|\.spec\.[jt]sx?|\.test\.jsx?)$", f):
            red.append(f"TEST: {f} koşulmaz; arka uçta test_<ad>.py, ön yüzde <ad>.test.ts(x) olmalı")
    if wants_tests and not collected:
        red.append(f"TEST: bu iş test yazmadı. Beklenen: {job.get('tests')}")
    if not files:
        red.append("BOŞ: hiçbir dosya değişmedi")

    notes: list[str] = []
    regenerated = not red
    if not red:
        rc, out = regenerate(root)
        if rc:
            red.append("ÜRETİM: üretilen dosyalar yenilenemedi\n" + tail(out, 25))
    if not red:
        for area in areas:
            rc, out = run_static(root, area)
            if rc:
                red.append(f"DENETİM ({area}):\n" + tail(out, 40))
        for area in areas:
            if any(r.startswith("DENETİM") for r in red):
                break
            rc, out = run_tests(root, area, related_tests(root, area, files))
            if rc:
                red.append(f"TEST ({area}):\n" + tail(out, 60))
    if not red and "backend" in areas and "frontend" not in areas and GENERATED[0] in changed_files(root):
        rc, out = sh(["./node_modules/.bin/tsc", "--noEmit"], root / "frontend")
        if rc:
            notes.append(tail(out, 20))

    if red:
        if regenerated:  # ns'in yazdığı ağaçta kalırsa sonraki deneme onu yazarın değişikliği sanır
            for path in GENERATED:
                sh(["git", "checkout", "-q", "HEAD", "--", path], root)
        js["attempts"] += 1
        if js["attempts"] >= MAX_ATTEMPTS:
            revert(root)
            js.update(status="engelli", reason=f"{MAX_ATTEMPTS} denemede geçmedi: {red[0].splitlines()[0]}")
            state.pop("active", None)
            save_state(root, state)
            die(f"BLOCKED {job['id']}: {MAX_ATTEMPTS} denemede geçmedi; değişiklik geri alındı. Raporunu ver ve dur.\n\n" + "\n\n".join(red), 1)
        save_state(root, state)
        die(f"RED {job['id']} (deneme {js['attempts']}/{MAX_ATTEMPTS}). Yalnız aşağıdakileri düzelt, sonra yeniden: ns done {job['id']}\n\n" + "\n\n".join(red), 1)

    if notes:  # yenilenen tipler ön yüzü kırdı: arka uç işi engellenmez, düzeltme ön yüze yazılır
        text = "Arka uç sözleşmesi değişti ve şu ön yüz dosyaları kırıldı; bu işte düzelt:\n\n```\n" + notes[0] + "\n```"
        target = next((j for j in jobs.values() if j.get("phase") == job.get("phase") and "frontend" in items(j.get("area"))
                       and job_state(state, j["id"])["status"] == "bekliyor"), None)
        if target:
            add_note(target, f"{job['id']} işinden", text)
            print(f"not: ön yüz tipleri kırıldı; düzeltme {target['id']} işine yazıldı")
        else:
            fix = new_job(root, jobs, f"{job['phase']}-tip-duzeltme",
                          {"area": "frontend", "phase": job["phase"], "depends": job["id"], "scenario": "düzeltme",
                           "touches": "frontend/", "tests": "yok"}, "## Amaç\n\n" + text)
            print(f"not: ön yüz tipleri kırıldı; düzeltme işi açıldı: {fix}")

    sh(["git", "add", "-A"], root)
    rc, out = sh(["git", "commit", "-q", "-m", f"{job['id']}: {job['title']}"], root)
    if rc:
        die(f"HATA: commit atılamadı:\n{out}", 1)
    js.update(status="bitti", commit=git(root, "rev-parse", "--short", "HEAD"), finished=time.time())
    state.pop("active", None)
    save_state(root, state)
    print(f"GREEN {job['id']} commit {js['commit']}. Beş satırlık raporunu ver ve dur.")


def cmd_block(args) -> None:
    root = root_or_die()
    state = load_state(root)
    js = job_state(state, args.id)
    revert(root)
    js.update(status="engelli", reason=args.reason)
    state.pop("active", None)
    save_state(root, state)
    print(f"BLOCKED {args.id}: değişiklik geri alındı. sıradaki: ns next")


# ---------------------------------------------------------------- faz sonu kapısı

def cmd_phase(args) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    phase = args.phase
    members = [j for j in jobs.values() if j.get("phase") == phase]
    if not members:
        die(f"HATA: {phase} diye bir faz yok")
    ps = phase_state(state, phase)
    if ps["status"] != "açık":
        die(f"faz zaten kapalı: {ps['status']}", 0)
    if any(job_state(state, j["id"])["status"] in ("bekliyor", "yazılıyor") for j in members):
        die("HATA: fazın bitmemiş işi var; önce ns next", 1)

    areas = sorted({a for j in members for a in items(j.get("area")) if job_state(state, j["id"])["status"] == "bitti"})
    red = []
    for area in areas:
        rc, out = run_full(root, area, smoke=(area == "deploy"))
        if rc:
            red.append(f"### {area}\n\n```\n{tail(out, 60)}\n```")
    incomplete = [f"{j['id']} ({job_state(state, j['id'])['status']})" for j in members
                  if job_state(state, j["id"])["status"] != "bitti"]
    ps["round"] += 1

    if red and ps["round"] == 1:
        fix = new_job(root, jobs, f"{phase}-duzeltme",
                      {"area": ", ".join(areas), "phase": phase, "scenario": "düzeltme",
                       "touches": ", ".join(f"{a}/" for a in areas), "tests": "yok"},
                      "## Amaç\n\nFaz sonu denetimi kırmızı. Yalnız aşağıdakileri düzelt; yeni özellik ekleme.\n\n" + "\n\n".join(red))
        ps["fix"] = fix
        sh(["git", "add", "-A", ".nightshift"], root)
        sh(["git", "commit", "-q", "-m", f"{phase}: düzeltme işi açıldı"], root)
        save_state(root, state)
        return print(f"FIX {fix}: faz sonu denetimi kırmızı; tek düzeltme işi açıldı.\nsıradaki: ns next")

    if red or incomplete:
        reason = "makine denetimi kırmızı" if red else "bitmeyen iş: " + ", ".join(incomplete)
        ps.update(status="kırmızı", reason=reason, detail="\n\n".join(red))
        save_state(root, state)
        return print(f"CLOSED {phase}: kırmızı ({reason}). Buna bağlı fazlar başlamaz.\nsıradaki: ns next")

    if "findings" not in ps and not args.no_review:
        ps["awaiting_review"] = True
        save_state(root, state)
        base = git(root, "merge-base", "HEAD", "main") or "HEAD~1"
        commits = " ".join(job_state(state, j["id"]).get("commit", "") for j in members)
        return print(f"REVIEW {phase}: makine denetimi yeşil.\ncommit'ler: {commits}\ntaban: {base}\n"
                     f"sıradaki: inceleyici ajanı bu fazla başlat; sonra bulgu yoksa `ns review {phase} yok`, varsa bulguları stdin ile `ns review {phase} -`")

    fixed = ps.get("fix") and job_state(state, ps["fix"])["status"] == "bitti"
    ps.update(status="yeşil, açık bulgu" if ps.get("findings") and not fixed else "yeşil")
    ps.pop("awaiting_review", None)
    save_state(root, state)
    print(f"CLOSED {phase}: {ps['status']}.\nsıradaki: ns next")


def cmd_review(args) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    phase, ps = args.phase, phase_state(load_state(root), args.phase)
    ps = phase_state(state, phase)
    if not ps.get("awaiting_review"):
        die(f"HATA: {phase} fazı inceleme beklemiyor", 1)
    ps.pop("awaiting_review", None)
    findings = "" if args.findings == "yok" else (sys.stdin.read() if args.findings == "-" else Path(args.findings).read_text()).strip()
    if not findings:
        ps["status"] = "yeşil"
        save_state(root, state)
        return print(f"CLOSED {phase}: yeşil, bulgu yok.\nsıradaki: ns next")
    members = [j for j in jobs.values() if j.get("phase") == phase]
    areas = sorted({a for j in members for a in items(j.get("area"))})
    fix = new_job(root, jobs, f"{phase}-duzeltme",
                  {"area": ", ".join(areas), "phase": phase, "scenario": "düzeltme",
                   "touches": ", ".join(f"{a}/" for a in areas), "tests": "yok"},
                  "## Amaç\n\nİnceleyicinin bulguları. Her bulguyu düzelt veya neden düzeltmediğini raporla; yeni özellik ekleme.\n\n" + findings)
    ps.update(findings=findings, fix=fix)
    sh(["git", "add", "-A", ".nightshift"], root)
    sh(["git", "commit", "-q", "-m", f"{phase}: inceleme bulguları düzeltme işine verildi"], root)
    save_state(root, state)
    print(f"FIX {fix}: bulgular tek düzeltme işine yazıldı. İkinci inceleme yapılmaz.\nsıradaki: ns next")


# ---------------------------------------------------------------- rapor ve gece

def cmd_report(_) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    settle(root, state, jobs)
    count = lambda s: sum(1 for j in jobs if job_state(state, j)["status"] == s)  # noqa: E731
    lines = [f"# Gece raporu — {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Dal: `{state.get('branch', 'açılmadı')}`. Ana dala ve uzak depoya hiçbir şey yazılmadı; dağıtım yapılmadı.", "",
             f"**{count('bitti')} iş bitti, {count('engelli')} engelli, {count('atlandı')} atlandı, "
             f"{count('kişiyi bekliyor')} sizi bekliyor, {count('bekliyor') + count('yazılıyor')} başlamadı.**"]
    if state.get("started"):
        seconds = int(max([js.get("finished", 0) for js in state["jobs"].values()] + [state["started"]]) - state["started"])
        lines.append(f"Süre: {seconds // 60} dakika {seconds % 60} saniye." + (f" Maliyet: {state['cost_usd']:.2f} dolar, {state.get('turns', '?')} tur." if state.get("cost_usd") else ""))
    for phase in phases_in_order(jobs):
        ps = phase_state(state, phase)
        lines += ["", f"## {phase} — {ps['status']}" + (f" ({ps['reason']})" if ps.get("reason") else ""), "",
                  "| İş | Durum | Deneme | Commit | Not |", "|---|---|---|---|---|"]
        for job in (j for j in jobs.values() if j.get("phase") == phase):
            js = job_state(state, job["id"])
            lines.append(f"| {job['id']} {job['title']} | {js['status']} | {js['attempts']} | {js.get('commit', '')} | {js.get('reason', '')} |")
        if ps.get("findings"):
            lines += ["", f"İnceleyici bulguları ({'düzeltme işi: ' + ps['fix'] if ps.get('fix') else ''}):", "", ps["findings"]]
        if ps.get("detail"):
            lines += ["", "Faz sonu denetiminin kırmızıları:", "", ps["detail"]]
    waiting = [(j, job_state(state, j["id"])) for j in jobs.values() if job_state(state, j["id"])["status"] == "kişiyi bekliyor"]
    if waiting:
        lines += ["", "## Sizi bekleyenler", ""] + [f"- {j['id']} {j['title']}: {js['reason']} (kök `.env`)" for j, js in waiting]
    shortcuts = sh("grep -rn 'shortcut:' backend/src frontend/src deploy 2>/dev/null | head -30", root)[1]
    if shortcuts:
        lines += ["", "## Kısayollar", "", "```", shortcuts, "```"]
    lines += ["", "## Görmek için", "", "```", "docker compose --env-file .env -f deploy/compose.dev.yml up -d",
              "(cd backend && uv run alembic upgrade head && PYTHONPATH=src uv run uvicorn app.main:create_app --factory --port 8000) &",
              "(cd frontend && npm run dev)", "```", "", "Birleştirme ve dağıtım kararı sizindir."]
    (root / ".nightshift" / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def cmd_night(args) -> None:
    root = root_or_die()
    state = load_state(root)
    if not state["approved"]:
        die("HATA: plan onaylanmadı. Önce /nightshift:plan", 1)
    state["deadline"] = time.time() + args.hours * 3600
    save_state(root, state)
    cmd = ["claude", "-p", "/nightshift:run", "--plugin-dir", str(PLUGIN), "--permission-mode", "auto",
           "--output-format", "json", "--max-budget-usd", str(args.budget)]
    print(f"gece başladı: en çok {args.hours} saat, {args.budget} dolar. Günlük: .nightshift/night.log")
    with (root / ".nightshift" / "night.log").open("w") as log:
        p = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, text=True)
        log.write(p.stdout)
    state = load_state(root)
    try:
        result = json.loads(p.stdout)
        state.update(cost_usd=result.get("total_cost_usd"), turns=result.get("num_turns"), night_result=result.get("subtype"))
    except ValueError:
        state["night_result"] = f"çıktı okunamadı (rc={p.returncode})"
    save_state(root, state)
    cmd_report(args)


def required_links(root: Path, job: dict) -> list[str]:
    """Bu işin yazdığı sayfalardan açılması gereken rotalar; diğer sayfa kayıtlarının `from` alanından çıkar."""
    records = [(p, parse_record(p)) for p in sorted((root / ".nightshift/design/pages").glob("*.md"))]
    reads = items(job.get("reads"))
    mine = {r.get("route") for p, r in records if f"design/pages/{p.name}" in reads}
    return [f"{source} sayfasında {r.get('route')} bağlantısı olmalı"
            for _, r in records for source in items(r.get("from")) if source in mine]


def shared_names(root: Path, area: str) -> list[str]:
    """Var olan ortak adlar, dosya başına bir satır. Yazar aynısını ikinci kez yazmasın."""
    patterns = {
        "frontend": (("frontend/src/ui", "frontend/src/features"), ("*.ts", "*.tsx"),
                     r"^export (?:async )?(?:function|const|type|class) (\w+)"),
        "backend": (("backend/src/app/core", "backend/src/app/features"), ("*.py",),
                    r"^(?:(?:async )?def |class )?([A-Z]\w+|(?<=def )[a-z]\w+)(?=\s*[=(:])"),
    }
    if area not in patterns:
        return []
    folders, globs, pattern = patterns[area]
    lines = []
    for folder in folders:
        for path in sorted(p for g in globs for p in (root / folder).rglob(g)):
            if path.name in ("service.py", "__init__.py"):
                continue
            names = re.findall(pattern, path.read_text(), re.M)
            if names:
                lines.append(f"{path.relative_to(root)}: {', '.join(names)}")
    return lines


def cmd_brief(args) -> None:
    root = root_or_die()
    job = load_jobs(root).get(args.id)
    if not job:
        die(f"HATA: {args.id} diye bir iş yok")
    for title, lines in (("Gerekli bağlantılar", required_links(root, job)),
                         ("Var olan ortak adlar", [x for a in items(job.get("area")) for x in shared_names(root, a)])):
        if lines:
            print(f"## {title}", *lines, sep="\n")


def cmd_current(_) -> None:
    root = find_root()
    if root:
        active = load_state(root).get("active")
        if active:
            print(active)


def main() -> None:
    parser = argparse.ArgumentParser(prog="ns", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("dir"); p.add_argument("--no-install", action="store_true"); p.set_defaults(fn=cmd_init)
    sub.add_parser("plan-check").set_defaults(fn=cmd_plan_check)
    sub.add_parser("approve").set_defaults(fn=cmd_approve)
    sub.add_parser("next").set_defaults(fn=cmd_next)
    p = sub.add_parser("done"); p.add_argument("id"); p.set_defaults(fn=cmd_done)
    p = sub.add_parser("phase"); p.add_argument("phase"); p.add_argument("--no-review", action="store_true"); p.set_defaults(fn=cmd_phase)
    p = sub.add_parser("review"); p.add_argument("phase"); p.add_argument("findings"); p.set_defaults(fn=cmd_review)
    p = sub.add_parser("block"); p.add_argument("id"); p.add_argument("reason"); p.set_defaults(fn=cmd_block)
    sub.add_parser("report").set_defaults(fn=cmd_report)
    p = sub.add_parser("night"); p.add_argument("--hours", type=float, default=8); p.add_argument("--budget", type=float, default=25); p.set_defaults(fn=cmd_night)
    p = sub.add_parser("brief"); p.add_argument("id"); p.set_defaults(fn=cmd_brief)
    sub.add_parser("current").set_defaults(fn=cmd_current)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
