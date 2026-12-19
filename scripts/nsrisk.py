"""İş sınıfı, alan ve risk.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


# ── Komutlar ─────────────────────────────────────────────────────────────────────────────────
def strictest(project: _ns().Project, risks: list) -> str | None:
    """En sıkı sınıf: önce onay, sonra inceleme isteyen; eşitlikte risk tablosunda sonra yazılan."""
    order = list((project.ownership().get("risk") or {}).keys())

    def rank(r):
        req = _ns().requires_for(project, r)
        return (req["approval"], req["review"], order.index(r) if r in order else len(order))
    risks = [r for r in risks if r]
    return max(risks, key=rank) if risks else None


def app_prefix(project: _ns().Project) -> str:
    """Planlama uygulamasının depo içindeki klasörü ('backend/') ya da kökteyse boş (issue #5)."""
    app = _ns().layout_module().plan_root(project.root)
    return "" if app == project.root else app.relative_to(project.root).as_posix() + "/"


def is_flow_contract(f: str, prefix: str = "") -> bool:
    """Akış sözleşmesi dosyası mı (layout FLOWS_DIR altı; uygulamada `prefix` + arch/flows/). Önek gerçek uygulama klasörüdür:
    başka bir `arch/flows/` yolu (docs/arch/flows/...) kod sayılır."""
    return f.startswith("arch/flows/") or bool(prefix) and f.startswith(prefix + "arch/flows/")


def class_paths(files: list[str], prefix: str = "") -> list[str]:
    """Sınıfı belirleyen yollar: kodu yazan işte akış sözleşmesi (arch/flows/) sınıfa girmez; niyet değişikliği kapanışta
    sınıftan bağımsız onay ister (contract_changes). Yalnız akış dosyası taşıyan işte sınıf onlardan gelir."""
    code = [f for f in files if not is_flow_contract(f, prefix)]
    return code or files


def file_risk(project: _ns().Project, files: list[str], area: str | None, asked: str | None) -> str | None:
    """İşin sınıfı dosyalarından: alan ve --risk ancak yükseltir. unowned dosya işe girmez; alansız dosya sınıfsızdır.
    Kodu yazan işte akış sözleşmesi sınıfa girmez (class_paths)."""
    own = project.ownership()
    areas = own.get("areas") or {}
    declared = own.get("unowned") or []
    named = (areas.get(area) or {}).get("risk") if area else None
    if not areas:
        return asked or named
    found, unknown = [], False
    scored = set(class_paths(files, app_prefix(project)))
    for f in files:
        probe = f.split("*")[0].rstrip("/") if "*" in f else f.rstrip("/")
        if any(_ns().glob_match(d, probe) or _ns().glob_match(d, f) for d in declared):
            raise _ns().Refuse(f"{f} unowned listesinde: nightshift bu dosyada iş açmaz (elle yönetilir)", 2)
        if f not in scored:
            continue
        hits = path_areas(areas, f)   # klasör içindekilerin hepsini kapsar: içindeki dar (daha sıkı) alan da sayılır
        unknown = unknown or not hits or any(not areas[n].get("risk") for n in hits)
        found += [areas[n].get("risk") for n in hits]
    top = strictest(project, [*found, named, asked])
    if asked and top != asked:
        raise _ns().Refuse(f"--risk {asked} dosyaların sınıfından ({top}) düşük: sınıf düşürülemez", 2)
    return None if unknown and not asked else top


def path_areas(areas: dict, f: str) -> list[str]:
    """Yolun alanları; klasör yolu (sonu / ya da *) içindeki dar alanları da kapsar."""
    probe = f.split("*")[0].rstrip("/") if "*" in f else f.rstrip("/")
    hits = _ns().areas_of(areas, probe) or _ns().areas_of(areas, probe + "/x")
    if f.endswith("/") or "*" in f:   # klasör: içindeki dar alanlar da (çağıran var olan klasöre / ekler: open, area)
        hits = list(dict.fromkeys([*hits, *_ns().areas_of(areas, probe + "/x")]))
    if "*" in f:   # desenin kendisi bir alanın deseni (ör. **/Dockerfile*): o alandadır
        hits = list(dict.fromkeys([*hits, *(n for n, row in areas.items() if f in (row.get("paths") or []))]))
    return hits


def task_area(project: _ns().Project, paths: list[str]) -> str | None:
    """Plan görevinin alanı: eşleşen alanlardan en sıkı sınıflısı (kuralı ve kapıları ondan gelir); sahipsiz yol varsa yok."""
    areas = project.ownership().get("areas") or {}
    hits = [path_areas(areas, f) for f in class_paths(paths, app_prefix(project))]
    if not hits or any(not h for h in hits):
        return None
    matched = list(dict.fromkeys(n for h in hits for n in h))
    if len(matched) == 1:
        return matched[0]
    top = strictest(project, [areas[n].get("risk") for n in matched])
    return next((n for n in matched if areas[n].get("risk") == top), None)


def task_risk(project: _ns().Project, files: list[str], shared: list[str]) -> tuple[str | None, str | None]:
    """Plan görevinin alanı ve sınıfı (nightshift take ile aynı hesap)."""
    paths = list(dict.fromkeys(files + shared))
    return task_area(project, paths), file_risk(project, paths, task_area(project, paths), None)


def missing_path_problems(project: _ns().Project, files: list[str]) -> list[str]:
    """Var olmayan, iki ya da daha çok yeni klasör isteyen ve son iki parçası var olan bir yolla aynı olan yol büyük
    olasılıkla yanlış yazılmıştır (ör. backend/src/app yerine backend/app): yazar o dosyaya dokunamaz, plansız iş de kayda
    sonradan yol ekleyemez. Tek yeni klasör (yeni paket) ve benzeri olmayan yeni ağaç serbest."""
    tracked: list[str] | None = None
    problems = []
    for f in files:
        rel = f.rstrip("/")
        if not rel or (project.root / rel).exists():
            continue
        parts = rel.split("/")
        have = 0
        while have < len(parts) and (project.root / "/".join(parts[:have + 1])).is_dir():
            have += 1
        new_dirs = len(parts) - have - 1   # son parça dosya da olabilir
        if new_dirs < 2:
            continue
        if tracked is None:
            listed = _ns().git(["ls-files"], project.root)[1].splitlines()
            tracked = sorted({"/".join(x.split("/")[:i]) for x in listed for i in range(1, x.count("/") + 2)})
        tail = "/" + "/".join(parts[-2:])
        near = [x for x in tracked if x.endswith(tail)][:3]
        if near:   # benzeri yoksa yeni bir ağaçtır (ör. ilk dağıtım dosyaları): serbest
            problems.append(f"{f}: yok ve {new_dirs} yeni klasör ister ({'/'.join(parts[:have]) or '.'} sonrası); "
                            f"bunu mu demek istedin: {', '.join(near)}")
    return problems


def reviewer_model(rec: dict) -> str | None:
    """İnceleyici modeli: onay, akış ya da arch/ dosyası olan işte opus, inceleme isteyen öbür işte sonnet; incelemesizde None."""
    req, files = rec.get("requires") or {}, rec.get("files") or []
    if not (req.get("review") or req.get("approval")):
        return None
    risky = bool(req.get("approval")) or bool(rec.get("flows")) or any(f.startswith("arch/") or "/arch/" in f for f in files)
    return "opus" if risky else "sonnet"

