"""İskelet: envanter, planned ve sahiplik.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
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


LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


def unplanned_text(cfg: Cfg, layer: str, name: str) -> str | None:
    """Paket planned'dan çıkınca bildirimin yeni metni; planlı değilse None. Düzenlenemiyorsa (tek satır {...} biçimi)
    LayoutError: scaffold bunu bir şey yazmadan önce sorar, bildirim yarım kalmaz."""
    if name not in cfg.planned.get(layer, []):
        return None
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    text = _lay().edit_list(path.read_text(encoding="utf-8"), "planned", layer, lambda items: [i for i in items if i != name])
    if text is None:
        raise _lay().LayoutError(f"{_lay().MANIFEST} içinde 'planned.{layer}: [...]' satırı bulunamadı (planned blok biçiminde olmalı: "
                          f"'planned:' altında '  {layer}: [{name}]'; tek satır {{...}} biçimi düzenlenemez); hiçbir şey yazılmadı")
    return text

def unplan(cfg: Cfg, layer: str, name: str) -> bool:
    """Kodu açılan paketi planned bloğundan çıkarır."""
    text = unplanned_text(cfg, layer, name)
    if text is None:
        return False
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    path.write_text(text, encoding="utf-8")
    cfg.planned[layer].remove(name)
    return True

def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    text = path.read_text(encoding="utf-8")
    if name in (cfg.inventory.get(layer) or []):
        return False
    new = _lay().edit_list(text, "inventory", layer, lambda items: items if name in items else [name, *items] if position == "first" else [*items, name])
    if new is None:
        raise _lay().LayoutError(f"{_lay().MANIFEST} içinde 'inventory.{layer}: [...]' satırı bulunamadı; adı elle ekle")
    if new == text:
        return False
    path.write_text(new, encoding="utf-8")
    return True

DRAFT_MARK = "nightshift layout ownership ile haritadan üretilen taslak"


def ownership_home(project: Path) -> Path:
    """Sahiplik ve kurallar depo kökündedir. Uygulama klasöründen çağrılınca git köküne çıkar."""
    project = project.resolve()
    top = _lay().git_toplevel(project)
    if top is not None:
        top = top.resolve()
        if project == top or top in project.parents:
            return top
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        root = Path(env).resolve()
        if project == root or root in project.parents:
            return root
    return project


def _arch_home(home: Path, project: Path) -> Path:
    """Taslağın okuyacağı mimari klasör: kök bildirimi, yoksa plan uygulaması, yoksa ilk haritalı uygulama."""
    if _lay().has_manifest(home):
        return home
    planned = _lay().plan_root(home)
    if planned != home and _lay().has_manifest(planned):
        return planned
    mapped = _lay().mapped_apps(home)
    if mapped:
        return mapped[0]
    if _lay().has_manifest(project):
        return project
    apps = _lay().app_roots(home)
    if apps:
        return apps[0]
    raise _lay().LayoutError(f"{_lay().MANIFEST} yok ({home}); nightshift layout init <backend|frontend> ile kur")


def ownership_draft(project: Path) -> tuple[str, list[str], str]:
    """Haritadan risk alanları taslağı: (ownership.yaml metni, hassas paketler ve nedenleri, kural dosyası metni).
    Tahmin: ad, katman ve arch/data.yaml'da pii taşıyan varlığın sahibi özellik; insan gözden geçirir.
    Yollar depo köküne göredir; `.claude/` kökte tek kalır."""
    home = ownership_home(project)
    arch = _arch_home(home, project.resolve())
    cfg = _lay().load(arch)
    files = _lay().list_files(cfg)
    src = cfg.src.relative_to(home).as_posix()
    why: dict[str, str] = {}
    for layer, names in cfg.inventory.items():
        for pkg in names:
            if layer == "infra" and pkg in _lay().DATA_PKGS:
                why[f"{layer}/{pkg}"] = "veri modeli"
            elif _lay().SENSITIVE.search(pkg):
                why[f"{layer}/{pkg}"] = "kimlik, yetki ya da para"
    feats = cfg.inventory.get("features", []) + cfg.planned.get("features", [])
    for spec in _lay().datamodel().entities(cfg.data).values():   # kişisel veri taşıyan varlığın sahibi özellik (planlı dahil)
        fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
        if spec.get("feature") in feats and any(isinstance(x, dict) and x.get("pii") is True for x in fields.values()):
            why.setdefault(f"features/{spec['feature']}", "kişisel veri")
    paths: list[str] = []
    trees = [(cfg, src, files)]
    if arch != home:
        for other in _lay().mapped_apps(home):
            if other.resolve() == arch.resolve():
                continue
            oc = _lay().load(other)
            trees.append((oc, oc.src.relative_to(home).as_posix(), _lay().list_files(oc)))
            for layer, names in oc.inventory.items():
                for pkg in names:
                    if layer == "infra" and pkg in _lay().DATA_PKGS:
                        why.setdefault(f"{other.relative_to(home).as_posix()}:{layer}/{pkg}", "veri modeli")
                    elif _lay().SENSITIVE.search(pkg):
                        why.setdefault(f"{other.relative_to(home).as_posix()}:{layer}/{pkg}", "kimlik, yetki ya da para")
    for oc, osrc, ofiles in trees:
        keys = [k.split(":", 1)[-1] for k in why]
        for key in dict.fromkeys(keys):
            if not oc.mapped:   # eşlenmiş projede yol gerçek dosyalardan gelir; kodu olmayan paket yazılmaz
                paths.append(f"{osrc}/{key}/**")
                continue
            mine = {oc.real(r) for r in ofiles if r.startswith(key + "/") or _lay().strip_ext(r) == key}
            rest = {oc.real(r) for r in ofiles} - mine
            for d in sorted({os.path.dirname(r) for r in mine}):   # klasörün tamamı bu paketinse klasörü, değilse dosyaları yaz
                inside = {r for r in mine if os.path.dirname(r) == d}
                shared = any(r.startswith(d + "/") for r in rest)
                paths += [f"{osrc}/{d}/**"] if d and not shared else sorted(f"{osrc}/{r}" for r in inside)
    locks = []
    ini = (_lay().app_home(cfg) / "alembic.ini").is_file()   # göç kökü henüz açılmamış olabilir (init yalnız alembic.ini yazar)
    for name in ("migrations", "alembic"):
        if (name == "migrations" and ini) or any(name in dirs for _, dirs, _ in _lay().walk_own(home)):
            paths.append(f"**/{name}/**")
            locks = ["migrations"]
    paths = list(dict.fromkeys(paths))
    tests = cfg.manifest.get("tests") or {}
    troot = _lay().NIGHTSHIFT.tests_root(cfg.manifest)   # frontend testleri widget klasöründe (kaynak ağacında)
    if arch != home:
        prefix = arch.relative_to(home).as_posix()
        if troot != prefix and not troot.startswith(prefix + "/"):
            troot = f"{prefix}/{troot}"
    run = _lay().NIGHTSHIFT.app_test_command(home)   # kapı komutu; sahiplik dosyası onu `test: app` ile anar
    top = src.split("/")[0]
    q = lambda xs: "[" + ", ".join(f'"{x}"' for x in xs) + "]"
    side = _side_areas(home, {top, troot.split("/")[0]}, q, declared_apps(home))
    deps = ["pyproject.toml", "*.lock", "requirements*.txt", "alembic.ini", "package.json", "package-lock.json", "pnpm-lock.yaml",
            "tsconfig*.json"]
    config = deps + [".gitignore", "seed/**"]
    apps = [_lay().app_folder(src), *(ln.split(":")[0].strip() for ln in side if re.match(r"  \S", ln))]
    for d in filter(None, apps):   # çok uygulamalı depo (issue #4): uygulama klasöründeki bağımlılık dosyası da yapılandırmadır
        config += [f"{d}/{x}" for x in deps]
    lint_cmds = ["nightshift layout check"]
    if cfg.ts:
        pkg_home = arch if arch != home else home
        pkg = pkg_home / "package.json"
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {} if pkg.is_file() else {}
        except (OSError, ValueError):
            scripts = {}
        prefix = "" if pkg_home == home else f"cd {pkg_home.relative_to(home).as_posix()} && "
        if scripts.get("typecheck"):
            lint_cmds.append(f"{prefix}npm run typecheck")
        elif (pkg_home / "tsconfig.json").is_file():
            lint_cmds.append(f"{prefix}npx tsc --noEmit")
    common = [f"    rules: {_lay().RULES_FILE}", f"    lint: {q(lint_cmds)}"] + ([f"    test: {_lay().NIGHTSHIFT.APP_TEST}   # komut architecture.yaml tests.run'dan gelir"] if run else [])
    out = [f"# {DRAFT_MARK}. Hassas alan ad ve katmandan tahmin edildi: gözden geçir.",
           "version: 1", "max_rounds: 2", "budget_minutes: 60", "gate_timeout_minutes: 20", "areas:"]
    if paths:
        out += ["  sensitive:            # " + "; ".join(f"{k}: {v}" for k, v in why.items()),
                f"    paths: {q(paths)}", "    risk: C3", *common] + ([f"    locks: {q(locks)}"] if locks else [])
    out += ["  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik",
            f'    paths: {q(list(dict.fromkeys((["arch/**"] if arch == home else [f"{arch.relative_to(home).as_posix()}/arch/**", "arch/**"]) + [".claude/ownership.yaml", ".claude/rules/**"])))}',
            "    risk: C3", f"    rules: {_lay().RULES_FILE}",
            "  code:", f"    paths: {q(list(dict.fromkeys([top + '/**', troot + '/**', *(d.relative_to(home).as_posix() + '/**' for d in _lay().app_roots(home))])))}"]
    if paths:
        out.append(f"    exclude: {q(paths)}")
    out += ["    risk: C2", *common,
            "  deploy:               # dağıtım dosyaları (nightshift:deployer yazar); container ve nginx -t kullanıcının ya da test komutunun",
            '    paths: ["deploy/**", ".github/**", "**/Dockerfile*", "**/.dockerignore", "**/.env.example"]', "    risk: C3", f"    rules: {_lay().RULES_FILE}",
            '    lint: ["nightshift layout check"]',
            *side,
            "  config:               # kök ve uygulama klasörü yapılandırması: bağımlılık ve araç ayarı",
            f'    paths: {q(config)}', "    risk: C3", f"    rules: {_lay().RULES_FILE}",
            "  docs:", '    paths: ["docs/**", "*.md"]', '    exclude: ["arch/**", ".claude/**"]', "    risk: C0", f"    rules: {_lay().RULES_FILE}",
            "# Hiçbir alana girmeyen dosyalar: nightshift unowned listeler; alana ekle ya da buraya yaz.",
            "unowned: []",
            "risk:",
            '  C0: {review: false, approval: false, note: "belge, yorum"}',
            '  C2: {review: true, approval: false, note: "uygulama kodu"}',
            '  C3: {review: true, approval: true, note: "veri modeli, kimlik, yetki, para, mimari"}', ""]
    rules = "\n".join([
        "# Proje kuralları", "",
        f"- Yerleşim ve import yönü: `nightshift layout check` (standart: {cfg.std}" + (f", profil: {cfg.manifest['profile']}" if cfg.manifest.get("profile") else "") + "). Temiz olmadan teslim yok.",
        "- Mimari haritası `arch/` altındadır; türetilen dosyalar elle düzenlenmez.",
        "- Akışın niyeti `arch/flows/<feature>/<kavram>.yaml`'dadır; kod ona uyar, her dalın testi vardır (`nightshift layout verify`). Akışı dosyayı açmadan oku: `nightshift layout flow <kimlik>`.",
        "- Test: `arch/architecture.yaml` `tests.run` (kapı, faz çıkışı ve `nightshift layout verify --run` aynı komutu koşar)." if run
        else "- Test komutu `arch/architecture.yaml` `tests.run` alanına yazılmalı.",
        "- Para, yetki, silme ve veri bütünlüğü mantığı aynı işte test alır.", ""])
    return "\n".join(out), [f"{k}: {v}" for k, v in why.items()], rules

def declared_apps(project: Path) -> list[str]:
    """arch/system.yaml apps'teki bu depodaki uygulama klasörleri (repo'lu satır hariç); klasör henüz olmayabilir
    (kodu ilk göreviyle gelecek frontend). Dosya yoksa ya da okunamazsa boş: hatasını nightshift layout check söyler."""
    sy = _lay().system()
    data, _ = sy.read(project, _lay().NIGHTSHIFT.parse_yaml)
    out: list[str] = []
    for spec in sy.section(data or {}, "apps").values():
        d = local_app_dir(spec)
        if d and d not in out:
            out.append(d)
    return out

def app_scopes(project: Path) -> dict[str, str]:
    """Karar kapsamı olarak yazılabilen uygulama adları ve klasörleri -> klasör (arch/system.yaml apps ve kendi bildirimi olan klasörler)."""
    out: dict[str, str] = {}
    data, _ = _lay().system().read(project, _lay().NIGHTSHIFT.parse_yaml)
    for name, spec in _lay().system().section(data or {}, "apps").items():
        d = local_app_dir(spec)
        if d:
            out[str(name)] = out[d] = d
    for d in _lay().app_roots(project):
        rel = d.relative_to(project).as_posix()
        out.setdefault(rel, rel)
    return out

def local_app_dir(spec) -> str:
    """apps satırının bu depodaki klasörü; repo'lu, geçersiz ya da kök (boş/".") satır için boş."""
    d = str(spec.get("dir") or "").strip().strip("/") if isinstance(spec, dict) and not spec.get("repo") else ""
    return d if d and _lay().deploymap().app_dir_ok(d) else ""

def _side_areas(project: Path, taken: set[str], q, declared: list[str]) -> list[str]:
    """Haritanın dışındaki uygulama klasörleri (ör. aynı depodaki frontend/): kökte kendi package.json'u olan her klasör ve
    arch/system.yaml apps'te bildirilen her klasör (henüz yoksa da) bir alan olur. Alansız dosyanın işi kapısız açılır;
    test ve lint komutu package.json betiklerinden okunur."""
    found = {p.name for p in project.iterdir() if p.is_dir() and not p.name.startswith(".") and (p / "package.json").is_file()}
    out: list[str] = []
    for name in sorted(found | set(declared)):
        if name.split("/")[0] in taken or name in {"deploy", "docs", "arch", "seed", "node_modules"}:
            continue
        pkg = project / name / "package.json"
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {} if pkg.is_file() else {}
        except (OSError, ValueError):
            scripts = {}
        why = ("komutlar package.json betiklerinden" if pkg.is_file()
               else "arch/system.yaml'da bildirildi, package.json henüz yok: gelince: nightshift layout ownership --gates")
        out += [f"  {name}:" + " " * max(1, 21 - len(name)) + f"# haritanın dışında (nightshift layout check bakmaz); {why}",
                f'    paths: ["{name}/**"]',
                "    risk: C2", f"    rules: {_lay().RULES_FILE}"]
        home = project / name
        lint_cmds: list[str] = []
        if scripts.get("lint"):
            lint_cmds.append(f"cd {name} && npm run lint")
        if scripts.get("typecheck"):
            lint_cmds.append(f"cd {name} && npm run typecheck")
        elif (home / "tsconfig.json").is_file() and "tsc --noEmit" not in " ".join(lint_cmds):
            lint_cmds.append(f"cd {name} && npx tsc --noEmit")
        if lint_cmds:
            out.append(f"    lint: {q(lint_cmds)}")
        if scripts.get("test"):
            out.append(f"    test: {q([f'cd {name} && npm test'])}")
    return out

def fill_gates(project: Path) -> list[str]:
    """Var olan ownership.yaml'da lint ve test satırı olmayan alana taslağın kapı satırlarını ekler (ör. ön yüzün package.json'u
    sonradan geldi). Başka satıra dokunmaz; elle yazılmış kapı korunur."""
    home = ownership_home(project)
    dest = home / _lay().OWNERSHIP
    if not dest.exists():
        raise _lay().LayoutError(f"{_lay().OWNERSHIP} yok: nightshift layout ownership --write")
    def blocks(lines: list[str]) -> dict[str, list[int]]:   # areas altındaki alan adı -> [başlık satırı, blok sonu]
        out: dict[str, list[int]] = {}
        name, inside = None, False
        for i, ln in enumerate(lines):
            if ln.strip() and not ln.startswith((" ", "#")):
                inside, name = ln.startswith("areas:"), None
            elif inside and (m := re.match(r"  ([\w-]+):", ln)):
                name, out[m.group(1)] = m.group(1), [i, i + 1]
            elif name and ln.startswith("    "):
                out[name][1] = i + 1
        return out
    draft = ownership_draft(home)[0].splitlines()
    lines = dest.read_text(encoding="utf-8").splitlines()
    have, want = blocks(lines), blocks(draft)
    added: list[str] = []
    for name, (i, j) in sorted(have.items(), key=lambda kv: kv[1][0], reverse=True):   # sondan: önceki konumlar kaymaz
        if name not in want or any(re.match(r"    (lint|test):", ln) for ln in lines[i:j]):
            continue
        new = [ln for ln in draft[want[name][0]:want[name][1]] if re.match(r"    (lint|test):", ln)]
        if new:
            lines[j:j] = new
            lines[i] = re.sub(r"arch/system\.yaml'da bildirildi, package\.json henüz yok.*$", "komutlar package.json betiklerinden", lines[i])
            added.append(f"{name}: " + "; ".join(ln.strip() for ln in new))
    if added:
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [f"kapı eklendi: {x}" for x in sorted(added)] or ["eklenecek kapı yok (kapısız alanın taslakta da komutu yok)"]

def write_ownership(project: Path, refresh: bool = False) -> list[str]:
    home = ownership_home(project)
    dest = home / _lay().OWNERSHIP
    if dest.exists() and not refresh:
        raise _lay().LayoutError(f"{_lay().OWNERSHIP} zaten var; taslağı görmek için: nightshift layout ownership")
    if dest.exists() and DRAFT_MARK not in dest.read_text(encoding="utf-8"):
        raise _lay().LayoutError(f"{_lay().OWNERSHIP} elle düzenlenmiş; yenilemek için dosyayı gözden geçir")
    text, why, rules = ownership_draft(home)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [_lay().OWNERSHIP]
    rf = home / _lay().RULES_FILE
    if not rf.exists() or (refresh and rf.read_text(encoding="utf-8").startswith("# Proje kuralları")):
        rf.parent.mkdir(parents=True, exist_ok=True)
        rf.write_text(rules, encoding="utf-8")
        made.append(_lay().RULES_FILE)
    return made + [f"hassas (inceleme + onay): {', '.join(why) or 'yok: elle işaretle'}"]


def ensure_ownership(project: Path) -> list[str]:
    """İlk kurulum: yoksa taslağı yazar; üretilmiş taslaksa haritaya göre yeniler; elle yazılmışsa dokunmaz."""
    home = ownership_home(project)
    dest = home / _lay().OWNERSHIP
    if not dest.exists():
        return write_ownership(home)
    if DRAFT_MARK in dest.read_text(encoding="utf-8"):
        return write_ownership(home, refresh=True)
    return [f"not: {_lay().OWNERSHIP} zaten var; gözden geçir"]

def surface_home(cfg: Cfg, layer: str, name: str) -> Path:
    """HTTP kapısı çekirdeğin altında açılır. cli, events ve çekirdeğin kendisi interface/<ad> kalır."""
    if layer == "interface" and name in _lay().HTTP_DOORS:
        return cfg.src / "interface" / "http" / name
    return cfg.src / layer / name
