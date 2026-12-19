"""S6: standarda eşleme ve akış yazımı.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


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
    recs = [r for r in _dc().load(project, "files.jsonl") if r["path"].startswith(src + "/") and r.get("role") not in ("test", "migration")]
    assign = _dc().load(project, "groups.json")["assign"]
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
        if parts[0] == "infra" and len(parts) == 4 and parts[2] in _dc().DATA_DIRS:
            dom = (assign.get(f"{src}/{rel}") or {}).get("domain")
            owns[dom or "shared"].add(Path(parts[3]).stem)
    return explicit + patterns, {k: sorted(v) for k, v in inventory.items()}, {k: sorted(v) for k, v in owns.items()}


def _test_command(project: Path, src: str) -> str:
    """Test komutu layout ile aynı yerden çıkar (kilit dosyasından araç)."""
    import importlib
    sys.path.insert(0, str(Path(_dc().__file__).resolve().parent))
    return importlib.import_module("layout").test_command(project, src)


def stage_mapping(project: Path, nightshift_root: Path) -> dict:
    groups = _dc().load(project, "groups.json")
    asis = _dc().load(project, "asis.json")
    inv = _dc().load(project, "inventory.json")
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
    for r in _dc().load(project, "files.jsonl"):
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
    _dc().save(project, "mapping.json", data)
    return {"aynı_katmanlar": same, "eşlenmeyen": [r["from"] for r in rows if r["to"] is None]}


def layout_check(project: Path, nightshift_root: Path) -> dict:
    """Taslak architecture.yaml ile nightshift layout check'i geçici kopyada koşar; kural başına sayı ve örnek."""
    mapping = _dc().load(project, "mapping.json")
    tmp = project / _dc().WORK / "check"
    if tmp.exists():
        shutil.rmtree(tmp)
    inv = _dc().load(project, "inventory.json")
    root_dir = inv["root"]["path"]
    src = Path(project / root_dir) if root_dir else project
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(*_dc().SKIP, "data", "logs"))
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
        _dc().save(project, "mapping.json", mapping)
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
    _dc().save(project, "mapping.json", mapping)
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

