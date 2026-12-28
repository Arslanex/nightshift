#!/usr/bin/env python3
"""nightshift durum aracı. Sıra, durum ve kapılar burada; modelin belleğinde değil.

  ns init <dizin> [--mode M] iskeleti ve mimariyi kopyalar, plan formunu açar (mode1 | mode2 | mode2-onprem | mode3 | ozel)
  ns arch-check              projenin mimarisini dener: denetimler yeşil mi, bilerek yapılan ihlal yakalanıyor mu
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
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
TEMPLATES = PLUGIN / "templates"
DEFAULT_MODE = "mode1"
MODES = ("mode1", "mode2", "mode2-onprem", "mode3", "ozel")
MAX_ATTEMPTS = 3
NIGHT_GRACE = 1800  # süre dolunca elindeki işi bitirmesi için; sonra oturum kapatılır
CARD_BYTES = 2048

# Mimariden bağımsız: plan, durum ve mimarinin kendisi gece hiçbir projede değiştirilemez.
ALWAYS_PROTECTED = (".nightshift/*",)
ENTRY_WITHOUT_PAGE = ("menü", "dış")  # sayfa kaydındaki `from`: menüden veya site dışından
SITE_NAME_PLACEHOLDER = "Site"  # iskeletteki ad; plan ürünün adını yazar

TOKEN_KEYS = {"color": ("bg", "surface", "text", "muted", "border", "primary", "primary-text", "danger"),
              "font": ("family", "size-base"), "space": ("1", "2", "3", "4"), "radius": ("base",),
              "width": ("content", "wide", "sidebar")}


# ---------------------------------------------------------------- yardımcılar

_LOCKS: list = []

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
        rc, out, err = run_group(cmd, cwd, timeout, stderr=subprocess.PIPE)
        return rc, (out + err).strip()
    except subprocess.TimeoutExpired:
        return 124, f"zaman aşımı: {cmd}"
    except FileNotFoundError as exc:
        return 127, f"komut bulunamadı: {exc}"


def run_group(cmd: list[str] | str, cwd: Path, timeout: float, stderr) -> tuple[int, str, str]:
    """Komutu kendi süreç grubunda koşar. Süre dolunca veya ns kesilince torunları da kapanır; sonraki işin ağacına yazamazlar."""
    p = subprocess.Popen(cmd, cwd=cwd, shell=isinstance(cmd, str), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=stderr, text=True, errors="replace", start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err or ""
    except BaseException:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(p.pid, sig)
                p.wait(10)
            except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
                pass
        raise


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


def lock(root: Path, name: str, wait: float) -> None:
    """Aynı anda iki ns durumu değiştirmesin. Kilit .git içindedir; süreç ölünce kendiliğinden düşer."""
    path = (root / git(root, "rev-parse", "--git-path", f"nightshift-{name}.lock")).resolve()
    if not path.parent.is_dir():
        die("HATA: burası bir git deposu değil", 1)
    held = path.open("a")
    end = time.time() + wait
    while True:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _LOCKS.append(held)  # süreç boyunca açık kalır
            return
        except OSError:
            if time.time() > end:
                die("HATA: bu projede başka bir ns komutu sürüyor; bitmesini bekleyip yeniden deneyin", 1)
            time.sleep(0.2)


def commit(root: Path, message: str, paths: tuple[str, ...] = (), verify: bool = False) -> None:
    """Hata RuntimeError olur. Plan ve durum commit'lerinde projenin commit kancası çalışmaz; işlerde çalışır."""
    rc, out = sh(["git", "add", "-A", *paths], root)
    if not rc and sh(["git", "diff", "--cached", "--quiet"], root)[0] == 0:
        return
    if not rc:
        rc, out = sh(["git", "commit", "-q", *([] if verify else ["--no-verify"]), "-m", message], root)
    if rc:
        raise RuntimeError(tail(out, 25) or f"git commit rc={rc}")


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
    return any(p in (".", "./") or path == p or path.startswith(p.rstrip("/") + "/") or fnmatch.fnmatch(path, p)
               for p in (q.removeprefix("./") or "." for q in patterns))


def changed_files(root: Path) -> list[str]:
    """Taşınan dosyanın eski yeri de listededir. Sonu `/` olan ad, içinde ayrı bir git deposu olan dizindir."""
    out = subprocess.run(["git", "status", "--porcelain", "-z", "-uall", "--no-renames"],
                         cwd=root, capture_output=True, text=True, errors="surrogateescape").stdout
    return [entry[3:] for entry in out.split("\0") if entry]


# ---------------------------------------------------------------- mimari

class ArchError(Exception):
    """Projenin arch.json dosyası okunamıyor."""


def arch_dir(root: Path) -> Path:
    """Projenin kendi mimarisi. Eski projelerde yoktur; onlar Mode 1 ile sürer."""
    own = root / ".nightshift" / "arch"
    return own if own.is_dir() else TEMPLATES / DEFAULT_MODE / ".nightshift" / "arch"


def load_arch(root: Path) -> dict:
    path = arch_dir(root) / "arch.json"
    try:
        arch = json.loads(path.read_text())
        if not isinstance(arch, dict):
            raise ValueError("nesne değil")
    except (OSError, ValueError) as exc:
        raise ArchError(f"{path} okunamadı: {exc}") from exc
    for key, empty in (("areas", {}), ("scenarios", {}), ("protected", []), ("generated", []), ("regenerate", {}),
                       ("ui", {}), ("env_prefixes", []), ("setup", []), ("view", []), ("probes", [])):
        arch.setdefault(key, empty)
    return arch


def cards(root: Path, areas: list[str]) -> list[str]:
    """Alanların kural kartları; varsa projenin kendi kuralları en sonda gelir ve öncekileri geçersiz kılar."""
    folder = arch_dir(root)
    paths = [*(folder / "rules" / f"{a}.md" for a in areas), folder / "proje.md"]
    return [p.read_text() for p in paths if p.exists()]


def arch_problems(root: Path) -> list[str]:
    arch, folder, problems = load_arch(root), arch_dir(root), []
    if not filled(arch.get("summary")):
        problems.append("arch.json: 'summary' boş")
    if not arch["areas"]:
        problems.append("arch.json: 'areas' boş; en az bir alan gerekir")
    for name, area in arch["areas"].items():
        for key in ("dir", "paths", "tests_dir", "static", "full"):
            if not area.get(key):
                problems.append(f"arch.json: areas.{name}.{key} yok")
        inside, tests = (root / area.get("dir", ".")).resolve(), (root / area.get("tests_dir", ".")).resolve()
        if tests != inside and inside not in tests.parents:
            problems.append(f"arch.json: areas.{name}.tests_dir, 'dir' içinde olmalı")
        if bool(area.get("test")) != bool(area.get("test_files")):
            problems.append(f"arch.json: areas.{name}: 'test' ve 'test_files' birlikte verilir")
        if area.get("test") and "{tests}" not in area["test"]:
            problems.append(f"arch.json: areas.{name}.test içinde {{tests}} yok")
        for pattern in (area.get("test_files"), (area.get("names") or {}).get("pattern"),
                        *(rule.get("files") for rule in area.get("related", []))):
            try:
                re.compile(pattern or "")
            except re.error as exc:
                problems.append(f"arch.json: areas.{name}: düzenli ifade bozuk ({pattern}): {exc}")
        if not (folder / "rules" / f"{name}.md").exists():
            problems.append(f"arch/rules/{name}.md: '{name}' alanının kural kartı yok")
        if not any(probe.get("area") == name for probe in arch["probes"]):
            problems.append(f"arch.json: '{name}' alanı için ihlal denemesi (probes) yok")
        for script in command_files(root, area):
            if not matches(script, arch["protected"]):
                problems.append(f"arch.json: {script} denetimde çalışıyor ama 'protected' içinde değil; gece gevşetilebilir")
    for probe in arch["probes"]:
        missing = [k for k in ("rule", "area", "file", "append", "expect") if not probe.get(k)]
        if missing or probe.get("area") not in arch["areas"]:
            problems.append(f"arch.json: ihlal denemesi eksik ({probe.get('rule', '?')}): {', '.join(missing) or 'alan bilinmiyor'}")
    for path in (*sorted((folder / "rules").glob("*.md")), folder / "proje.md"):
        if path.exists() and len(path.read_bytes()) > CARD_BYTES:
            problems.append(f"arch/{path.relative_to(folder)}: {len(path.read_bytes())} bayt; en çok {CARD_BYTES}")
    if not filled((folder / "review.md").read_text() if (folder / "review.md").exists() else ""):
        problems.append("arch/review.md: inceleme listesi boş")
    return problems


def command_files(root: Path, area: dict) -> list[str]:
    """Alanın denetim komutlarında adı geçen proje dosyaları (kurulan paketler hariç)."""
    found = set()
    for key in ("static", "full", "test"):
        for word in shlex.split(area.get(key, "")):
            for base in (root, root / area.get("dir", ".")):
                path = (base / word).resolve()
                if path.is_file() and root in path.parents and not {"node_modules", ".venv"} & set(path.parts):
                    found.add(str(path.relative_to(root)))
    return sorted(found)


def arch_hash(root: Path) -> str:
    """arch.json ve korunan denetim dosyalarının özeti. Yazılı kurallar (.md) girmez; onların denenecek bir şeyi yoktur."""
    arch, digest = load_arch(root), hashlib.sha256()
    for name in sorted(set(git(root, "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard").splitlines())):
        path = root / name
        if path.is_file() and (name == ".nightshift/arch/arch.json"
                               or matches(name, arch["protected"]) and name not in arch["generated"]):
            digest.update(name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def try_probe(root: Path, probe: dict) -> str | None:
    """İhlali yazar, denetimi koşar, dosyayı eski haline getirir. Yakalandıysa None, yoksa nedeni."""
    path = (root / probe["file"]).resolve()
    if root not in path.parents:
        return "dosya proje dışında"
    before = path.read_bytes() if path.exists() else None
    made = [p for p in path.parents if root in p.parents and not p.exists()]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((before or b"") + probe["append"].encode())
        rc, out = run_static(root, probe["area"])
    finally:
        if before is None:
            path.unlink(missing_ok=True)
            for folder in made:
                folder.rmdir()
        else:
            path.write_bytes(before)
    if rc == 0:
        return "denetim yeşil kaldı; kural yalnız yazıda"
    return None if probe["expect"] in out else f"denetim kırmızı ama beklenen satır yok: '{probe['expect']}'\n{tail(out, 8)}"


def cmd_arch_check(_) -> None:
    root = root_or_die()
    state = load_state(root)
    if state.get("active"):
        die("HATA: etkin iş varken mimari denenmez", 1)
    arch, red = load_arch(root), arch_problems(root)
    if not red:
        for area in arch["areas"]:
            rc, out = run_static(root, area)
            print(f"{area}: hızlı denetim {'yeşil' if rc == 0 else 'KIRMIZI'}")
            if rc:
                red.append(f"{area}: hızlı denetim temiz projede kırmızı\n{tail(out, 20)}")
    if not red:
        for probe in arch["probes"]:
            reason = try_probe(root, probe)
            print(f"{'yakalandı' if reason is None else 'YAKALANMADI'}: {probe['rule']}")
            if reason:
                red.append(f"{probe['rule']}: {reason}")
    before = set(changed_files(root))
    if not red:
        for area in arch["areas"]:
            rc, out = run_full(root, area)
            print(f"{area}: tam denetim {'yeşil' if rc == 0 else 'KIRMIZI'}")
            if rc:
                red.append(f"{area}: tam denetim kırmızı\n{tail(out, 20)}")
        left = sorted(set(changed_files(root)) - before - set(arch["generated"]))
        if left:
            red.append("denetim çalışma ağacında dosya bırakıyor; .gitignore'a ekleyin: " + ", ".join(left[:10]))
    if red:
        print(f"mimari hazır değil: {len(red)} sorun")
        die("\n".join(f"- {r}" for r in red), 1)
    state["arch_checked"] = arch_hash(root)
    save_state(root, state)
    print(f"mimari tamam: {len(arch['areas'])} alan, {len(arch['probes'])} ihlal denemesi yakalandı")


# ---------------------------------------------------------------- init

FORMS = {
    "project.md": """# Proje

## Ürün
TODO: ne yapar, kim kullanır, hangi işler var

## Mod
TODO: hangi mimari (mode1, mode2 veya ozel) ve neden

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
    target, mode = Path(args.dir).resolve(), args.mode
    if mode not in MODES:
        die(f"HATA: '{mode}' diye bir mod yok ({', '.join(MODES)})")
    own = mode == "ozel"  # kişinin kendi mimarisi: iskelet kopyalanmaz, var olan depoya da kurulabilir
    if (target / ".nightshift").exists() or (not own and (target / "backend").exists()):
        die(f"HATA: {target} içinde zaten backend/ veya .nightshift/ var. Üzerine yazılmaz.")
    target.mkdir(parents=True, exist_ok=True)
    if not (target / ".git").exists():
        sh(["git", "init", "-q", "-b", "main"], target)
    elif own and changed_files(target):
        die("HATA: depoda commit'lenmemiş değişiklik var; önce onları commit'leyin. Onay adımı çalışma ağacını commit'ler.")
    copy_template(mode, target)
    arch = load_arch(target)
    ns = target / ".nightshift"
    for name, text in FORMS.items():
        if name.startswith("design/") and not arch["ui"]:
            continue
        path = ns / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for folder in ("jobs", "design/pages"):
        (ns / folder).mkdir(parents=True, exist_ok=True)
        (ns / folder / ".gitkeep").touch()
    ignore_state_files(target)
    if (target / ".env.example").exists() and not (target / ".env").exists() and not own:
        write_env(target)
    print(f"{'mimari taslağı' if own else 'iskelet'} kopyalandı: {target} ({mode})")
    if not args.no_install:
        for label, cmd in arch["setup"]:
            rc, out = sh(cmd, target)
            print(f"{label}: {'tamam' if rc == 0 else 'OLMADI'}")
            if rc:
                print(tail(out, 15))
    if not own:  # hazır iskeletin denemeleri nightshift deposunda yapıldı; değişmedikçe yeniden istenmez
        state = load_state(target)
        state["arch_checked"] = arch_hash(target)
        save_state(target, state)
    try:
        commit(target, f"iskelet: nightshift {mode}", (".nightshift", ".gitignore") if own else ())
    except RuntimeError as exc:
        die(f"HATA: ilk commit atılamadı:\n{exc}", 1)
    print("sıradaki: bu dizinde /nightshift:plan")


def copy_template(mode: str, target: Path) -> None:
    """İskeletler üst üste biner: `overlay.json` varsa önce tabanı kopyalanır, istenmeyenler çıkarılır, üstüne yazılır."""
    source = TEMPLATES / mode
    overlay = json.loads((source / "overlay.json").read_text()) if (source / "overlay.json").exists() else {}
    if overlay:
        copy_template(overlay["base"], target)
        for name in overlay["remove"]:
            path = target / name
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
        "node_modules", ".venv", "dist", "__pycache__", ".pytest_cache", ".env", "overlay.json"))


def ignore_state_files(target: Path) -> None:
    path = target / ".gitignore"
    text = path.read_text() if path.exists() else ""
    missing = [n for n in (".env", ".nightshift/state.json", ".nightshift/report.md", ".nightshift/night.log") if n not in text.splitlines()]
    if missing:
        path.write_text(text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(missing) + "\n")


def write_env(target: Path) -> None:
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


# ---------------------------------------------------------------- plan-check

def plan_problems(root: Path) -> list[str]:
    ns, arch = root / ".nightshift", load_arch(root)
    ui, problems = arch["ui"], arch_problems(root) if (root / ".nightshift/arch").is_dir() else []

    def need(file: str, headings: tuple[str, ...]) -> str:
        path = ns / file
        text = path.read_text() if path.exists() else ""
        for heading in headings:
            if not filled(section(text, heading)):
                problems.append(f"{file}: '{heading}' bölümü boş")
        return text

    need("project.md", ("Ürün", "Mod", "Dil ve ton"))
    need("data.md", ("Kayıtlar",))
    shared: set[str] = set()
    if ui:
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
    source = lambda key: (root / ui[key]).read_text() if ui.get(key) and (root / ui[key]).exists() else ""  # noqa: E731
    exported = set(re.findall(r"\b([A-Z]\w+)\b", source("components")))
    known_paths = set(re.findall(r'^\s+"(/[^"]*)":', source("endpoints"), re.M))
    routed = source("router")
    job_text = {jid: (j["_path"].read_text()) for jid, j in jobs.items()}

    records = sorted((ns / "design" / "pages").glob("*.md"))
    page_routes = {parse_record(p).get("route") for p in records}
    for path in records:
        page, name = parse_record(path), f"design/pages/{path.name}"
        for key in ("route", "audience", "layout", "feature", "data", "from"):
            if not page.get(key):
                problems.append(f"{name}: '{key}' alanı yok")
        if page.get("layout") and page["layout"] not in ui.get("layouts", ()):
            problems.append(f"{name}: layout '{page['layout']}' geçersiz ({', '.join(ui.get('layouts', ()))})")
        for endpoint in items(page.get("data")):
            m = re.match(r"(GET|POST|PUT|PATCH|DELETE) (/\S*)", endpoint)
            if not m:
                problems.append(f"{name}: data '{endpoint}' biçimi 'GET /yol → Out' olmalı")
            elif m.group(2) not in known_paths and not any(
                    ui.get("area") not in items(j.get("area")) and f"{m.group(1)} {m.group(2)}" in job_text[jid] for jid, j in jobs.items()):
                problems.append(f"{name}: '{m.group(1)} {m.group(2)}' ucu ne iskelette var ne de bir arka uç işinde")
        for origin in items(page.get("from")):
            if origin in ENTRY_WITHOUT_PAGE:
                continue
            if origin == page.get("route") or (origin not in page_routes and f'"{origin}"' not in routed):
                problems.append(f"{name}: from '{origin}' başka bir sayfanın rotası, 'menü' veya 'dış' olmalı")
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
    ids = [parse_record(p).get("id") or p.name.split("-")[0] for p in sorted((ns / "jobs").glob("*.md"))]
    for jid in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"jobs/: '{jid}' numarası birden çok işte var")
    if git(root, "ls-files", "--", ".env"):
        problems.append(".env depoda izleniyor; değerler commit'lenir. Önce: git rm --cached .env")
    for jid, job in jobs.items():
        name = f"jobs/{job['_path'].name}"
        if job.get("phase") and not re.fullmatch(r"\w[\w .-]*", job["phase"]):
            problems.append(f"{name}: phase '{job['phase']}' yalnız harf, rakam, boşluk, nokta ve tire içerebilir")
        for key in ("area", "phase", "scenario", "touches", "tests"):
            if not job.get(key):
                problems.append(f"{name}: '{key}' alanı yok")
        for area in items(job.get("area")):
            if area not in arch["areas"]:
                problems.append(f"{name}: area '{area}' geçersiz ({', '.join(arch['areas'])})")
        if job.get("scenario") and job["scenario"] not in (*arch["scenarios"], "düzeltme", "diğer"):
            problems.append(f"{name}: scenario '{job['scenario']}' bilinmiyor ({', '.join((*arch['scenarios'], 'diğer'))})")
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

    # Faz, bağlı olduğu fazın kapanmasını bekler: işler döngüsüz olsa da fazlar birbirini kilitleyebilir.
    waits_for: dict[str, set[str]] = {}
    for job in jobs.values():
        waits_for.setdefault(job.get("phase", ""), set()).update(
            jobs[d].get("phase", "") for d in items(job.get("depends")) if d in jobs and jobs[d].get("phase") != job.get("phase"))
    open_phases = dict(waits_for)
    while free := [p for p, deps in open_phases.items() if not deps & set(open_phases)]:
        for phase in free:
            del open_phases[phase]
    if open_phases:
        problems.append(f"jobs/: fazlar birbirini bekliyor, hiçbiri başlayamaz: {', '.join(open_phases)}")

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
        if arch["env_prefixes"] and not key.startswith(tuple(arch["env_prefixes"])):
            problems.append(f".env.example: {key} öneksiz ({', '.join(arch['env_prefixes'])})")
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
    state, jobs = load_state(root), load_jobs(root)
    if (root / ".nightshift/arch").is_dir() and state.get("arch_checked") != arch_hash(root):
        die("HATA: mimari dosyaları değişti veya hiç denenmedi; önce: ns arch-check", 1)
    if state.get("active"):
        die(f"HATA: {state['active']} işi yarım; onay onu plan diye commit'lerdi. Sürdürmek için /nightshift:run, "
            f"bırakmak için: ns block {state['active']} <neden>", 1)
    rc, out = regenerate(root)  # planda değişen görünüm değerleri tokens.css'e işlenir
    if rc:
        die("HATA: üretilen dosyalar yenilenemedi:\n" + tail(out, 20), 1)
    sync_site_name(root)
    try:
        commit(root, "plan: onaylandı")  # plan aşamasında değişen her şey (.env.example dahil) gece başlamadan commit'lenir
    except RuntimeError as exc:
        die(f"HATA: plan commit'lenemedi, onay kaydedilmedi:\n{exc}", 1)
    again = reopen(state, jobs)
    for key in ("branch", "base", "base_sha", "started", "deadline", "night_error", "stashed"):
        state.pop(key, None)  # her onay yeni bir gecedir: yeni dal, yeni süre
    state.update(approved=True, approved_at=time.strftime("%Y-%m-%d %H:%M"))
    save_state(root, state)
    if again:
        print("yeniden denenecek: " + ", ".join(again))
    print("onay kaydedildi. Gece için: /nightshift:run  veya  ns night")


def reopen(state: dict, jobs: dict[str, dict]) -> list[str]:
    """Bir gece içinde durum yalnız ileri gider. Kişinin yeni onayı bitmeyen işleri ve kapanmış fazlarını yeniden açar."""
    again = [jid for jid in jobs if job_state(state, jid)["status"] in ("engelli", "atlandı", "kişiyi bekliyor")]
    for jid in again:
        state["jobs"][jid] = {"status": "bekliyor", "attempts": 0}
    for phase in phases_in_order(jobs):
        waiting = any(j.get("phase") == phase and job_state(state, j["id"])["status"] == "bekliyor" for j in jobs.values())
        if waiting or phase_state(state, phase)["status"] == "kırmızı":
            state["phases"][phase] = {"status": "açık", "round": 0}
    return again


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
        dirty = changed_files(root)
        if dirty:
            die("STOP: çalışma ağacı temiz değil; gece başlamaz:\n" + "\n".join(dirty[:10]), 1)
        name = branch = f"nightshift/{time.strftime('%Y-%m-%d-%H%M')}"
        for n in range(2, 100):  # aynı dakikada ikinci onay
            if not git(root, "branch", "--list", branch):
                break
            branch = f"{name}-{n}"
        base, sha = git(root, "branch", "--show-current"), git(root, "rev-parse", "HEAD")
        rc, out = sh(["git", "switch", "-c", branch], root)
        if rc:
            die(f"STOP: dal açılamadı: {out}", 1)
        state.update(branch=branch, base=base, base_sha=sha, started=time.time())
        save_state(root, state)
    on_branch(root, state)
    recover(root, state, jobs)
    if not state.get("active"):
        set_aside(root, state)

    settle(root, state, jobs)
    active = state.get("active")
    if active and job_state(state, active)["status"] == "yazılıyor":
        job_state(state, active).setdefault("start", git(root, "rev-parse", "HEAD"))
        save_state(root, state)
        return print_job(root, jobs[active], state)

    for phase in phases_in_order(jobs):
        ps = phase_state(state, phase)
        if ps["status"] != "açık":
            continue
        members = [j for j in jobs.values() if j.get("phase") == phase]
        for job in members:
            if job_state(state, job["id"])["status"] == "bekliyor" and runnable(state, jobs, job):
                job_state(state, job["id"]).update(status="yazılıyor", start=git(root, "rev-parse", "HEAD"))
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


def on_branch(root: Path, state: dict) -> None:
    now = git(root, "branch", "--show-current")
    if state.get("branch") and now != state["branch"]:
        die(f"STOP: iş dalı {state['branch']}, şu an {now or 'dal dışı'} açık; işler oraya yazılmaz.\n"
            f"Sürdürmek için: git switch {state['branch']}. O dal birleştirildiyse yeni gece için: ns approve", 1)


def recover(root: Path, state: dict, jobs: dict[str, dict]) -> None:
    """Commit atıldıktan sonra, durum yazılmadan kesilmişse iş bitmiş sayılır."""
    js = job_state(state, state["active"]) if state.get("active") in jobs else {}
    if js.get("status") == "yazılıyor" and js.get("tree") and js["tree"] == git(root, "rev-parse", "HEAD^{tree}") \
            and js.get("start") == git(root, "rev-parse", "HEAD~1"):
        close_job(root, state, js)


def close_job(root: Path, state: dict, js: dict) -> None:
    head = git(root, "rev-parse", "HEAD")
    js.update(status="bitti", commit="" if head == js.get("start") else git(root, "rev-parse", "--short", "HEAD"), finished=time.time())
    js.pop("tree", None)
    state.pop("active", None)
    save_state(root, state)


def set_aside(root: Path, state: dict) -> None:
    """Etkin iş yokken ağaçta duran değişiklik kimsenin işi değildir. Silinmez: gece stash'e konur, kişi başındayken durulur."""
    dirty = changed_files(root)
    if not dirty:
        return
    listed = "\n".join(dirty[:10])
    if not state.get("deadline"):
        die(f"STOP: çalışma ağacında hiçbir işe ait olmayan değişiklik var; commit'leyin veya kaldırın:\n{listed}", 1)
    rc, out = sh(["git", "stash", "push", "-q", "-u", "-m", "nightshift: sahipsiz değişiklik"], root)
    if rc or changed_files(root):
        die(f"STOP: sahipsiz değişiklik kenara konamadı ({tail(out, 5)}):\n{listed}", 1)
    state.setdefault("stashed", []).extend(dirty)
    save_state(root, state)


def print_job(root: Path, job: dict, state: dict) -> None:
    js = job_state(state, job["id"])
    print(f"JOB {job['id']}")
    print(f"dosya: {job['_path'].relative_to(root)}")
    print(f"alan: {job.get('area')}  faz: {job.get('phase')}  deneme: {js['attempts']}/{MAX_ATTEMPTS}")
    print(f"sıradaki: yazar ajanı bu işle başlat; iş bitince yazar `ns done {job['id']}` çalıştırır")


# ---------------------------------------------------------------- iş sonu kapısı

def scope_of(arch: dict, job: dict) -> tuple[str, ...]:
    areas = [arch["areas"][a] for a in items(job.get("area")) if a in arch["areas"]]
    if job.get("scenario") == "düzeltme":
        return (*(p for a in areas for p in a["paths"]), ".env.example")
    return (*items(job.get("touches")), *arch["scenarios"].get(job.get("scenario", ""), ()), *(a["tests_dir"] for a in areas))


def protected_reason(arch: dict, path: str) -> str | None:
    if path in arch["generated"]:
        return "üretilen dosya; elle yazılmaz, `ns done` yeniler"
    if matches(path, (*ALWAYS_PROTECTED, *arch["protected"])):
        return "korunan dosya; gece değiştirilmez"
    return None


def regenerate(root: Path) -> tuple[int, str]:
    step = load_arch(root)["regenerate"]
    if not step.get("run") or (step.get("needs") and not (root / step["needs"]).exists()):
        return 0, ""
    return sh(step["run"], root)


def related_tests(root: Path, area: str, files: list[str]) -> list[str] | None:
    """İlgili testler, alanın dizinine göre. None: alanın bütün testleri (eşlemesi olmayan dosya herkesi etkiler sayılır)."""
    spec = load_arch(root)["areas"][area]
    base, picked = root / spec["dir"], set()
    for f in files:
        if not matches(f, spec["paths"]):
            continue
        if spec.get("test_files") and re.fullmatch(spec["test_files"], f):
            picked.add(root / f)
            continue
        if matches(f, [spec["tests_dir"]]) and not (root / f).is_file():
            continue  # silinen yardımcı dosya
        for rule in spec.get("related", []):
            match = re.fullmatch(rule["files"], f)
            if match:
                found = set(root.glob(rule["tests"].format(*match.groups())))
                break
        else:
            return None
        if not found:
            return None
        picked |= found
    return sorted(str(p.relative_to(base)) for p in picked if p.exists())


def prepare(root: Path, area: str) -> None:
    command = load_arch(root)["areas"][area].get("prepare")
    if command:
        sh(command, root, 180)


def run_static(root: Path, area: str) -> tuple[int, str]:
    return sh(load_arch(root)["areas"][area]["static"], root)


def run_tests(root: Path, area: str, tests: list[str] | None) -> tuple[int, str]:
    command = load_arch(root)["areas"][area].get("test")
    if not command or tests == []:
        return 0, ""
    prepare(root, area)
    return sh(command.replace("{tests}", shlex.join(tests or [])), root)


def run_full(root: Path, area: str) -> tuple[int, str]:
    prepare(root, area)
    return sh(load_arch(root)["areas"][area]["full"], root)


def revert(root: Path, state: dict, js: dict) -> str:
    """İşin başladığı commit'e döner; ajanın attığı commit'ler de gider. Boş metin: ağaç temiz."""
    start, out = js.get("start") or "HEAD", ""
    if state.get("branch") and git(root, "branch", "--show-current") != state["branch"]:
        out += sh(["git", "switch", "-q", "--discard-changes", state["branch"]], root)[1]
    out += sh(["git", "reset", "-q", "--hard", start], root)[1]
    out += sh(["git", "clean", "-ffdq"], root)[1]
    left = changed_files(root)
    return f"GERİ ALINAMADI ({tail(out, 5)}): {', '.join(left[:10])}" if left or out else ""


def add_note(job: dict, title: str, text: str) -> None:
    with job["_path"].open("a") as f:
        f.write(f"\n\n## Not (ns): {title}\n\n{text}\n")


def new_job(root: Path, jobs: dict[str, dict], slug: str, head: dict, body: str) -> str:
    slug = re.sub(r"[^\w.-]+", "-", slug)
    jid = f"{max((int(j) for j in jobs if j.isdigit()), default=0) + 1:02d}"
    lines = [f"id: {jid}", *(f"{k}: {v}" for k, v in head.items())]
    (root / ".nightshift" / "jobs" / f"{jid}-{slug}.md").write_text("\n".join(lines) + "\n\n" + body.strip() + "\n")
    return jid


def cmd_done(args) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    job = jobs.get(args.id) or die(f"HATA: {args.id} diye bir iş yok")
    js = job_state(state, job["id"])
    if js["status"] != "yazılıyor" or state.get("active") != job["id"]:
        die(f"HATA: {job['id']} işi '{js['status']}' durumunda; önce ns next", 1)
    on_branch(root, state)
    start = js.setdefault("start", git(root, "rev-parse", "HEAD"))
    if git(root, "rev-parse", "HEAD") != start:  # ajanın kendi attığı commit'ler de denetlenir ve işin tek commit'ine girer
        rc, out = sh(["git", "reset", "-q", "--soft", start], root)
        if rc:
            die(f"STOP: işin başladığı commit'e dönülemedi: {out}", 1)

    arch, red = load_arch(root), []
    files = changed_files(root)  # ajanın değiştirdikleri; ns'in üretecekleri bundan sonra gelir
    scope = scope_of(arch, job)
    for f in files:
        reason = protected_reason(arch, f)
        if f.endswith("/"):
            red.append(f"KAPSAM: {f} → içinde ayrı bir git deposu var; dosyaları commit'e girmez. .git dizinini kaldır")
        elif reason:
            red.append(f"KAPSAM: {f} → {reason}")
        elif not matches(f, scope):
            red.append(f"KAPSAM: {f} → işin yazma alanı dışında (touches: {job.get('touches')})")
    areas = items(job.get("area"))
    tested = {name: a for name, a in arch["areas"].items() if a.get("test_files")}
    wants_tests = job.get("scenario") != "düzeltme" and items(job.get("tests")) and set(areas) & set(tested)
    collected = [f for f in files if any(re.fullmatch(a["test_files"], f) for a in tested.values())]
    for f in files:
        for a in tested.values():
            if (matches(f, [a["tests_dir"]]) and not re.fullmatch(a["test_files"], f)
                    and re.search(r"(_test\.\w+|\.spec\.\w+|\.test\.\w+)$", f)):
                red.append(f"TEST: {f} koşulmaz; doğru ad: {a.get('test_hint') or a['test_files']}")
    if wants_tests and not collected:
        red.append(f"TEST: bu iş test yazmadı. Beklenen: {job.get('tests')}")
    if not files and job.get("scenario") != "düzeltme":  # inceleyicinin bulgusu yersizse düzeltme işi boş kapanabilir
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
    consumer = arch["regenerate"].get("consumer")
    if (not red and consumer and consumer not in areas and set(arch["generated"]) & set(changed_files(root))):
        rc, out = sh(arch["regenerate"]["consumer_check"], root)
        if rc:
            notes.append(tail(out, 20))

    if not red and notes:  # yenilenen tipler ön yüzü kırdı: arka uç işi engellenmez, düzeltme ön yüze yazılır
        text = f"Üretilen tipler değişti ve {consumer} alanında şu dosyalar kırıldı; bu işte düzelt:\n\n```\n" + notes[0] + "\n```"
        target = next((j for j in jobs.values() if j.get("phase") == job.get("phase") and consumer in items(j.get("area"))
                       and job_state(state, j["id"])["status"] == "bekliyor"), None)
        if target:
            add_note(target, f"{job['id']} işinden", text)
            print(f"not: {consumer} tipleri kırıldı; düzeltme {target['id']} işine yazıldı")
        else:
            fix = new_job(root, jobs, f"{job['phase']}-tip-duzeltme",
                          {"area": consumer, "phase": job["phase"], "depends": job["id"], "scenario": "düzeltme",
                           "touches": ", ".join(arch["areas"][consumer]["paths"]), "tests": "yok"}, "## Amaç\n\n" + text)
            print(f"not: {consumer} tipleri kırıldı; düzeltme işi açıldı: {fix}")

    if not red and changed_files(root):
        try:
            sh(["git", "add", "-A"], root)
            js["tree"] = git(root, "write-tree")
            save_state(root, state)
            commit(root, f"{job['id']}: {job['title']}", verify=True)
        except RuntimeError as exc:
            red.append(f"COMMIT: atılamadı (projenin commit kancası olabilir)\n{exc}")
            js.pop("tree", None)
            sh(["git", "reset", "-q"], root)
            sh(["git", "checkout", "-q", "HEAD", "--", ".nightshift/jobs"], root)  # yukarıda yazılan not veya düzeltme işi
            sh(["git", "clean", "-fdq", "--", ".nightshift/jobs"], root)

    if red:
        if regenerated:  # ns'in yazdığı ağaçta kalırsa sonraki deneme onu yazarın değişikliği sanır
            for path in arch["generated"]:
                sh(["git", "checkout", "-q", "HEAD", "--", path], root)
        js["attempts"] += 1
        if js["attempts"] >= MAX_ATTEMPTS:
            left = revert(root, state, js)
            js.update(status="engelli", reason=f"{MAX_ATTEMPTS} denemede geçmedi: {red[0].splitlines()[0]}")
            state.pop("active", None)
            save_state(root, state)
            die(f"BLOCKED {job['id']}: {MAX_ATTEMPTS} denemede geçmedi; {left or 'değişiklik geri alındı'}. Raporunu ver ve dur.\n\n" + "\n\n".join(red), 1)
        save_state(root, state)
        die(f"RED {job['id']} (deneme {js['attempts']}/{MAX_ATTEMPTS}). Yalnız aşağıdakileri düzelt, sonra yeniden: ns done {job['id']}\n\n" + "\n\n".join(red), 1)

    close_job(root, state, js)
    print(f"GREEN {job['id']} {'commit ' + js['commit'] if js['commit'] else 'değişiklik gerekmedi'}. Beş satırlık raporunu ver ve dur.")


def cmd_block(args) -> None:
    root = root_or_die()
    state = load_state(root)
    if state.get("active") != args.id or job_state(state, args.id)["status"] != "yazılıyor":
        die(f"HATA: {args.id} etkin iş değil (etkin: {state.get('active', 'yok')}); hiçbir şey değiştirilmedi", 1)
    js = job_state(state, args.id)
    left = revert(root, state, js)
    js.update(status="engelli", reason=args.reason)
    state.pop("active", None)
    save_state(root, state)
    print(f"BLOCKED {args.id}: {left or 'değişiklik geri alındı'}. sıradaki: ns next")


# ---------------------------------------------------------------- faz sonu kapısı

def cmd_phase(args) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    phase = args.phase
    members = [j for j in jobs.values() if j.get("phase") == phase]
    if not members:
        die(f"HATA: {phase} diye bir faz yok")
    ps = phase_state(state, phase)
    on_branch(root, state)
    if ps["status"] != "açık":
        die(f"faz zaten kapalı: {ps['status']}", 0)
    if any(job_state(state, j["id"])["status"] in ("bekliyor", "yazılıyor") for j in members):
        die("HATA: fazın bitmemiş işi var; önce ns next", 1)

    areas = sorted({a for j in members for a in items(j.get("area")) if job_state(state, j["id"])["status"] == "bitti"})
    red = []
    for area in areas:
        rc, out = run_full(root, area)
        if rc:
            red.append(f"### {area}\n\n```\n{tail(out, 60)}\n```")
    incomplete = [f"{j['id']} ({job_state(state, j['id'])['status']})" for j in members
                  if job_state(state, j["id"])["status"] != "bitti"]
    ps["round"] += 1

    if red and ps["round"] == 1:
        fix = new_job(root, jobs, f"{phase}-duzeltme",
                      {"area": ", ".join(areas), "phase": phase, "scenario": "düzeltme",
                       "touches": ", ".join(p for a in areas for p in load_arch(root)["areas"][a]["paths"]), "tests": "yok"},
                      "## Amaç\n\nFaz sonu denetimi kırmızı. Yalnız aşağıdakileri düzelt; yeni özellik ekleme.\n\n" + "\n\n".join(red))
        ps["fix"] = fix
        commit(root, f"{phase}: düzeltme işi açıldı", (".nightshift",))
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
        base = state.get("base_sha") or git(root, "merge-base", "HEAD", state.get("base") or "main")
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
    phase, ps = args.phase, phase_state(state, args.phase)
    on_branch(root, state)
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
                   "touches": ", ".join(p for a in areas for p in load_arch(root)["areas"][a]["paths"]), "tests": "yok"},
                  "## Amaç\n\nİnceleyicinin bulguları. Her bulguyu düzelt veya neden düzeltmediğini raporla; yeni özellik ekleme.\n\n" + findings)
    ps.update(findings=findings, fix=fix)
    commit(root, f"{phase}: inceleme bulguları düzeltme işine verildi", (".nightshift",))
    save_state(root, state)
    print(f"FIX {fix}: bulgular tek düzeltme işine yazıldı. İkinci inceleme yapılmaz.\nsıradaki: ns next")


# ---------------------------------------------------------------- rapor ve gece

def cmd_report(_) -> None:
    root = root_or_die()
    state, jobs = load_state(root), load_jobs(root)
    settle(root, state, jobs)
    count = lambda s: sum(1 for j in jobs if job_state(state, j)["status"] == s)  # noqa: E731
    lines = [f"# Gece raporu — {time.strftime('%Y-%m-%d %H:%M')}", "",
             *([f"**Gece yarıda kesildi:** {state['night_error']}", ""] if state.get("night_error") else []),
             f"Dal: `{state.get('branch', 'açılmadı')}`. Ana dala iş, uzak depoya hiçbir şey yazılmadı; dağıtım yapılmadı.", "",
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
    if state.get("stashed"):
        lines += ["", "## Kenara konan değişiklikler", "", "Hiçbir işe ait olmayan bu dosyalar silinmedi; `git stash list` içinde duruyor:",
                  "", *(f"- {f}" for f in state["stashed"][:20])]
    arch = load_arch(root)
    sources = [p for a in arch["areas"].values() for p in a.get("src", a["paths"])]
    shortcuts = sh("grep -rn --exclude-dir=node_modules --exclude-dir=.venv 'shortcut:' "
                   + shlex.join(sources) + " 2>/dev/null | head -30", root)[1]
    if shortcuts:
        lines += ["", "## Kısayollar", "", "```", shortcuts, "```"]
    if arch["view"]:
        lines += ["", "## Görmek için", "", "```", *arch["view"], "```"]
    lines += ["", "Birleştirme ve dağıtım kararı sizindir."]
    (root / ".nightshift" / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def cmd_night(args) -> None:
    root = root_or_die()
    state = load_state(root)
    if not state["approved"]:
        die("HATA: plan onaylanmadı. Önce /nightshift:plan", 1)
    if not shutil.which("claude"):
        die("HATA: `claude` komutu bulunamadı", 1)
    lock(root, "night", 0)
    if not state.get("active") and changed_files(root):
        die("HATA: çalışma ağacı temiz değil; önce commit'leyin:\n" + "\n".join(changed_files(root)[:10]), 1)
    state["deadline"] = time.time() + args.hours * 3600
    state.pop("night_error", None)
    save_state(root, state)
    cmd = ["claude", "-p", "/nightshift:run", "--plugin-dir", str(PLUGIN), "--permission-mode", "auto",
           "--output-format", "json", "--max-budget-usd", str(args.budget)]
    print(f"gece başladı: en çok {args.hours} saat, {args.budget} dolar. Günlük: .nightshift/night.log", flush=True)
    rc, out, error, result = 1, "", "", {}
    with (root / ".nightshift" / "night.log").open("w") as log:
        try:
            rc, out, _ = run_group(cmd, root, args.hours * 3600 + NIGHT_GRACE, stderr=log)
        except subprocess.TimeoutExpired:
            error = f"oturum süre tavanından {NIGHT_GRACE // 60} dakika sonra hâlâ sürüyordu; kapatıldı"
        except (KeyboardInterrupt, SystemExit):
            error = "dışarıdan durduruldu"
        log.write(out)
    try:
        parsed = json.loads(out)
        result = parsed if isinstance(parsed, dict) else {}
    except ValueError:
        pass
    if not error and (rc or not result or result.get("is_error") or result.get("subtype") != "success"):
        detail = str(result.get("result") or "").strip()[:300]
        error = f"{result.get('subtype') or 'çıktı okunamadı'} (rc={rc}). {detail or 'Ayrıntı: .nightshift/night.log'}"
    lock(root, "state", 60)
    state = load_state(root)
    state.pop("deadline", None)
    state.update(cost_usd=result.get("total_cost_usd"), turns=result.get("num_turns"), night_result=result.get("subtype"))
    if error:
        state["night_error"] = error
    save_state(root, state)
    cmd_report(args)
    if error:
        sys.exit(1)


def required_links(root: Path, job: dict) -> list[str]:
    """Bu işin yazdığı sayfalardan açılması gereken rotalar; diğer sayfa kayıtlarının `from` alanından çıkar."""
    records = [(p, parse_record(p)) for p in sorted((root / ".nightshift/design/pages").glob("*.md"))]
    reads = items(job.get("reads"))
    mine = {r.get("route") for p, r in records if f"design/pages/{p.name}" in reads}
    return [f"{source} sayfasında {r.get('route')} bağlantısı olmalı"
            for _, r in records for source in items(r.get("from")) if source in mine]


def shared_names(root: Path, area: str) -> list[str]:
    """Var olan ortak adlar, dosya başına bir satır. Yazar aynısını ikinci kez yazmasın."""
    spec = load_arch(root)["areas"].get(area, {}).get("names")
    if not spec:
        return []
    lines = []
    for path in sorted({p for g in spec["in"] for p in root.glob(g)}):
        if path.name in spec.get("skip", ()):
            continue
        names = re.findall(spec["pattern"], path.read_text(), re.M)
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
    p = sub.add_parser("init"); p.add_argument("dir"); p.add_argument("--mode", default=DEFAULT_MODE); p.add_argument("--no-install", action="store_true"); p.set_defaults(fn=cmd_init)
    sub.add_parser("arch-check").set_defaults(fn=cmd_arch_check)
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
    for sig in (signal.SIGTERM, signal.SIGHUP):  # koşan alt komutlar da kapansın
        if signal.getsignal(sig) != signal.SIG_IGN:
            signal.signal(sig, lambda *_: sys.exit(143))
    try:
        if args.cmd in ("arch-check", "approve", "next", "done", "phase", "review", "block"):
            lock(root_or_die(), "state", 60)
        args.fn(args)
    except ArchError as exc:
        die(f"HATA: {exc}")
    except RuntimeError as exc:
        die(f"STOP: commit atılamadı; gece süremez:\n{exc}", 1)


if __name__ == "__main__":
    main()
