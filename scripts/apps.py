"""layout uygulama kökü, plan klasörü, ürün denetimi ve koddan architecture.yaml.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("apps.bind(layout) çağrılmadı")
    return LAYOUT


def app_standard(app: Path) -> str:
    """Uygulamanın bildirimindeki standart (backend, frontend); okunamıyorsa boş."""
    try:
        data = _lay().NIGHTSHIFT.parse_yaml(_lay().manifest_path(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(data.get("standard") or "") if isinstance(data, dict) else ""


def mapped_apps(project: Path) -> list[Path]:
    """Kaynak haritalı (frontend olmayan) uygulamalar: planın seçebileceği ya da seçemeyeceği uygulamalar."""
    return [d for d in app_roots(project) if app_standard(d) != "frontend"]


def plan_root(project: Path) -> Path:
    """
    Planın, görev dosyalarının ve `test: app` komutunun dayandığı mimari klasörü (issue #5): kökte bildirim varsa kök;
    yoksa arch/system.yaml'da `plan: true` yazılı uygulama, o da yoksa kaynak haritası olan (frontend olmayan) tek uygulama.
    Seçim kullanılamıyorsa ya da birden çok kaynak haritalı uygulama seçimsizse kök döner (plan durur, nedeni plan_choice_problem söyler).
    """
    if _lay().has_manifest(project):
        return project
    mapped = mapped_apps(project)
    chosen = plan_choice(project)
    if chosen:
        return project / chosen[0] if len(chosen) == 1 and project / chosen[0] in mapped else project
    return mapped[0] if len(mapped) == 1 else project


def product_check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Yalnız uygulamaların bildirimi olan depoda kökteki ürün düzeyi kayıtların denetimi: arch/system.yaml (SY) ve
    arch/decisions.yaml (DC). (hatalar, uyarılar) (kod, dosya, ileti); kökte bildirim varsa boş."""
    if _lay().has_manifest(project):
        return [], []
    sy_errs, sy_warns = _lay().system().product_problems(project, _lay().NIGHTSHIFT.parse_yaml, _lay().deploymap())
    errs = [("SY", _lay().system().FILE, m) for m in sy_errs]
    warns = [("SY", _lay().system().FILE, m) for m in sy_warns]
    if (project / _lay().decisions().FILE).is_file():
        dc_errs, dc_warns = _lay().decision_problems(project)
        errs += dc_errs
        warns += [(c, f, m.removesuffix(" (uyarı)")) for c, f, m in dc_warns]
    return errs, warns


def plan_choice(project: Path) -> list[str]:
    """arch/system.yaml'da `plan: true` yazılı uygulama klasörleri (doğru yazılmışsa tek)."""
    data, _ = _lay().system().read(project, _lay().NIGHTSHIFT.parse_yaml)
    out: list[str] = []
    for spec in _lay().system().section(data or {}, "apps").values():
        d = _lay().local_app_dir(spec) if isinstance(spec, dict) and spec.get("plan") is True else ""
        if d and d not in out:
            out.append(d)
    return out


def plan_choice_problem(project: Path) -> str | None:
    """`plan: true` yazılı ama plan onu kullanamıyorsa nedeni: birden çok seçim ya da seçilen klasör kaynak haritalı uygulama değil."""
    chosen = plan_choice(project)
    if len(chosen) > 1:
        return f"plan: true birden çok uygulamada ({', '.join(chosen)}); yalnız birinde olabilir"
    if chosen and project / chosen[0] not in mapped_apps(project):
        return (f"plan: true yazılı uygulama ({chosen[0]}) kaynak haritalı bir uygulama değil "
                f"(klasörde {_lay().MANIFEST} yok ya da standardı frontend)")
    return None


APP_SKIP = {"node_modules", "dist", "build", "venv", "__pycache__"}


def app_roots(project: Path) -> list[Path]:
    """Kendi arch/architecture.yaml'ı olan uygulama klasörleri (issue #5): kökün altında en çok iki seviye
    (frontend, services/api); kökün kendisi, gizli ve derleme klasörleri hariç."""
    found: list[Path] = []
    for pattern in ("*/arch/architecture.yaml", "*/*/arch/architecture.yaml"):
        for manifest in sorted(project.glob(pattern)):
            d = manifest.parent.parent
            parts = d.relative_to(project).parts
            if not any(x.startswith(".") or x in APP_SKIP for x in parts) and d not in found:
                found.append(d)
    return found


def resolve_app(project: Path, cwd: Path, name: str | None = None, apps: list[Path] | None = None) -> Path:
    """
    Komutun çalışacağı proje klasörü. Ad (`--in`) verilmişse: system.yaml apps adı ya da kökten göreli klasör.
    Verilmemişse: cwd, kendi arch/architecture.yaml'ı olan bir uygulama klasörünün içindeyse o klasör; değilse proje kökü.
    """
    root = project.resolve()
    if name:
        data, _ = _lay().system().read(project, _lay().NIGHTSHIFT.parse_yaml)
        spec = _lay().system().section(data or {}, "apps").get(name)
        rel = str(spec.get("dir") or "").strip().strip("/") if isinstance(spec, dict) else ""
        target = (root / (rel or name)).resolve()
        if target != root and root not in target.parents:
            raise _lay().LayoutError(f"--in proje klasörünün dışında: {name}")
        return target
    known = {d.resolve() for d in (app_roots(project) if apps is None else apps)}
    here = cwd.resolve()
    inside = [d for d in (here, *here.parents) if root in d.parents or d == root]   # cwd proje dışındaysa köke döner
    return next((d for d in inside if d in known), root)


def app_folder(root: str | None) -> str:
    """Kaynak kökünün uygulama klasörü: 'backend/src/app' -> 'backend', 'services/api/src/app' -> 'services/api';
    kök projenin kendisindeyse ('src/app', './src/app') boş."""
    parts = [x for x in (root or "").strip("/").split("/") if x not in ("", ".")]
    if "src" in parts:
        parts = parts[:parts.index("src")]
    elif parts:
        parts = parts[:-1]
    return "/".join(parts)


def repo_path(cfg: Cfg, path: str) -> str:
    """Bulgu yolu proje köküne göre: kaynak köküne göre yazılmış kod yolu (api/routes.py) kök önekini alır
    (backend/src/app/api/routes.py); öbür bulgular zaten proje köküne göredir. Yalnız gösterim; taban listesi değişmez."""
    src = cfg.src.relative_to(cfg.project).as_posix()
    in_src = (cfg.src / path).exists() or (path.split("/")[0] in cfg.layers and not (cfg.project / path).exists())
    if not path or src in ("", ".") or path == src or path.startswith(src + "/") or not in_src:
        return path
    return f"{src}/{path}"


def existing_code(src_root: Path, exts=(".py", ".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")) -> list[str]:
    """Kökte zaten duran kaynak dosyaları (init'in şablonu bunların yanına açılmamalı). Proje kökü verilince
    yardımcı klasörler (testler, betikler, dağıtım, sanal ortamlar) sayılmaz."""
    if not src_root.is_dir():
        return []
    skip = {"__pycache__", "node_modules", ".venv", "venv", "env", ".git", ".claude", "dist", "build",
            "tests", "test", "scripts", "deploy", "docs", "arch", "seed"}
    return sorted(p.relative_to(src_root).as_posix() for p in src_root.rglob("*")
                  if p.is_file() and p.suffix in exts
                  and not skip & set(p.relative_to(src_root).parts) and p.name not in ("__init__.py", "conftest.py"))


def arch_skeleton(project: Path, cfg: Cfg) -> list[str]:
    """Sıfırdan kurulan proje de keşfedilen projeyle aynı arch/ yapısını alır: kararlar dosyası, akış klasörü, türetilenler."""
    made = []
    dec = project / "arch/decisions.yaml"
    if not dec.exists():
        dec.write_text("# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe).\n"
                       "# Mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.\n"
                       "decisions: []\n", encoding="utf-8")
        made.append("arch/decisions.yaml")
    (project / _lay().FLOWS_DIR).mkdir(parents=True, exist_ok=True)
    am = _lay().archmap()
    made += _lay().archfacts().write(am.Project(cfg, _lay().list_files(cfg)), am)
    if not cfg.ts:
        src_contracts = _lay().STANDARDS / "backend" / "template" / "arch" / "contracts"
        dest_contracts = project / _lay().CONTRACT_DIR
        if src_contracts.is_dir():
            dest_contracts.mkdir(parents=True, exist_ok=True)
            for src in sorted(src_contracts.glob("*.yaml")):
                dest = dest_contracts / src.name
                if not dest.exists():
                    shutil.copyfile(src, dest)
                    made.append(dest.relative_to(project).as_posix())
    return made


def discover(project: Path, root: str | None) -> list[str]:
    """Var olan backend: envanteri, feature sırasını, profili ve veri sahipliğini koddan çıkar, architecture.yaml yaz."""
    dest = project / _lay().MANIFEST
    if _lay().has_manifest(project):
        raise _lay().LayoutError(f"{_lay().MANIFEST} zaten var")
    core = _lay().read_yaml(_lay().STANDARDS / "backend" / "core.yaml")
    layers = core.get("layers") or {}
    if root is None:
        found = [p.parent for p in sorted(project.glob("*/*/__init__.py")) + sorted(project.glob("*/__init__.py"))
                 if any((p.parent / layer).is_dir() for layer in ("features", "infra", "interface"))]
        if not found:
            raise _lay().LayoutError("kaynak kökü bulunamadı (features/, infra/ ya da interface/ taşıyan paket); --root ver")
        root = found[0].relative_to(project).as_posix()
    src = project / root
    inventory: dict[str, list[str]] = {}
    for layer, spec in layers.items():
        if not (spec or {}).get("inventory") or not (src / layer).is_dir():
            continue
        dirs = sorted(d.name for d in (src / layer).iterdir() if d.is_dir() and d.name != "__pycache__" and any(d.rglob("*.py")))
        files = sorted(f.stem for f in (src / layer).glob("*.py") if f.stem != "__init__")
        inventory[layer] = dirs + [f for f in files if f not in dirs]
    texts = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in src.rglob("*.py") if "__pycache__" not in f.parts)
    sql = (project / "alembic.ini").exists() or any(project.rglob("migrations")) or re.search(r"(?m)^\s*(from|import) (sqlalchemy|asyncpg|psycopg)", texts)
    profile = "sql" if sql else "nosql"
    manifest = {"standard": "backend", "profile": profile, "root": root, "inventory": inventory}
    cfg = _lay().Cfg(project, manifest, core, _lay().read_yaml(_lay().STANDARDS / "backend" / "profiles" / f"{profile}.yaml"))
    am = _lay().archmap()
    proj = am.Project(cfg, _lay().list_files(cfg))
    uses, _ = proj.graph()
    feats = inventory.get("features", [])
    edges = {f: {k.split("/")[1] for k in uses.get(f"features/{f}", ()) if k.startswith("features/")} & set(feats) for f in feats}
    order, rest, notes = [], set(feats), []
    while rest:
        free = sorted(f for f in rest if not any(f in edges[g] for g in rest if g != f))
        if not free:
            notes.append(f"feature döngüsü (sıra kurulamadı): {', '.join(sorted(rest))}")
            order += sorted(rest)
            break
        order += free
        rest -= set(free)
    inventory["features"] = order
    data: dict[str, set[str]] = {}
    for mod in proj.idx.mods.values():
        parts = mod.path.split("/")
        if parts[0] != "features" or len(parts) < 2:
            continue
        for tpath, tname in mod.imports.values():
            key = am.dep_key(proj.idx.resolve(tpath, tname)[0])
            if key and ":" in key:
                data.setdefault(key.split(":")[1], set()).add(parts[1])
    owns: dict[str, list[str]] = {}
    for table, users in sorted(data.items()):
        named = [f for f in feats if table == f or table.startswith(f + "_") or f.startswith(table)]
        owner = next(iter(users)) if len(users) == 1 else (named[0] if len(named) == 1 else None)
        if owner is None:
            notes.append(f"'{table}' birden çok feature'ın verisi, adından sahip çıkmıyor: {', '.join(sorted(users))} "
                         "(ortak altyapıysa shared kalsın, değilse sahibini seç)")
            owns.setdefault("shared", []).append(table)
            continue
        owns.setdefault(owner, []).append(table)
        others = sorted(users - {owner})
        if others:
            notes.append(f"'{table}' sahibi {owner}; doğrudan kullanan diğerleri: {', '.join(others)} (O1 olarak görünür; baseline dondurur)")
    text = (_lay().STANDARDS / "backend" / "template" / "architecture.yaml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
    text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{_lay().test_command(project, root)}"')
    inv = "inventory:\n" + "".join(f"  {layer}: [{', '.join(names)}]\n" for layer, names in inventory.items())
    text = re.sub(r"(?m)^inventory:\n(?:  .*\n)+", lambda _: inv, text)
    if owns and (project / _lay().datamodel().FILE).is_file():   # sahiplik data.yaml'da: buraya yazılırsa iki yer olur (DM)
        notes.append(f"sahiplik {_lay().datamodel().FILE}'da: koddan önerilen sahipler " + "; ".join(f"{f}: {', '.join(t)}" for f, t in owns.items()))
        owns = {}
    own = "owns:\n" + "".join(f"  {f}: [{', '.join(tables)}]\n" for f, tables in owns.items()) if owns else "owns: {}\n"
    text = re.sub(r"(?m)^owns: \{\}\n", lambda _: own, text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return [f"{_lay().MANIFEST} yazıldı (profil {profile}, kök {root}): gözden geçir, insan onayıyla commit'le",
            *[f"not: {n}" for n in notes],
            "sonra: nightshift layout check, ardından nightshift layout baseline (eski ihlaller donar, yenileri engellenir)"]
