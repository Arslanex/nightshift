"""layout check, baseline ve yol denetimi: kural sonuçlarını toplar, taban listesini uygular.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("check.bind(layout) çağrılmadı")
    return LAYOUT


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def norm(v: Violation) -> Violation:
    """Taban listesi anahtarı (archmap.baseline_key: kapanıştaki büyüme denetimi de aynı anahtarı kullanır)."""
    return _lay().archmap().baseline_key(v)


def raw_check(project: Path) -> tuple[Cfg, list[Violation], list[Violation]]:
    cfg = _lay().load(project)
    rels = _lay().list_files(cfg)
    placement = _lay().placement_violations(cfg, rels)
    warns = [v for v in placement if v[2].endswith("(uyarı)")]
    errors = [v for v in placement if v not in warns]
    files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in rels}
    e2, w2 = _lay().import_violations(cfg, files)
    if cfg.mapped:
        moved = sum(1 for r in rels if cfg.real(r) != r)
        loose = sum(1 for r in rels if cfg.real(r) == r and _lay().layer_of(cfg, r) is None and "/" in r)
        w2 = w2 + [("UY", _lay().MANIFEST, f"eşlemeli yerleşim: {moved} dosya standart dışı konumda, {loose} dosya eşlenmemiş (uyarı)")]
        w2 += [("UY", _lay().MANIFEST, f"{c} (uyarı)") for c in cfg.clashes]
    errors += e2 + _lay().content_violations(cfg, files)
    if cfg.ts:
        ui = _lay().ui_project(cfg)
        errors += ui.violations()
        errors += _lay().api_schema_violations(files)
        warns = warns + ui.warnings()
        te, tw = _lay().contract_binding_problems(cfg, files)
        errors += te
        errors += [] if cfg.mapped else _lay().ts_docstring_violations(files)
        warns = warns + tw
    else:
        errors += _lay().package_violations(cfg, files) + _lay().unit_violations(cfg, files)
        errors += [] if cfg.mapped else _lay().docstring_violations(cfg, files)
        w2 = w2 + _lay().meaning_warnings(cfg)
        ce, cw = _lay().contract_violations(cfg, files)
        errors += ce
        te, tw = _lay().contract_binding_problems(cfg, files)
        errors += te
        cw = cw + tw
        ten, ten_bad = _lay().tenancy(cfg.project)
        me, mw = _lay().migration_warnings(files, _lay().outside_migrations(cfg), ten, _lay().deploymap().roles_defined(cfg.project))
        errors += me
        mw = mw + [("MG", d.relative_to(cfg.project.resolve()).as_posix(), "göçler kaynak paketinin içinde: varsayılan yer src ve "
                    "tests ile aynı seviyedeki migrations/ klasörüdür (göç uygulamanın parçası değil, dağıtım adımıdır); "
                    "taşımak için: nightshift layout migrate (uyarı)") for d in _lay().inner_migration_dirs(cfg)]
        mroot = _lay().migration_root(cfg)
        if mroot and (cfg.project / mroot / "env.py").is_file():   # göçün motoru da (DB)
            mw = mw + _lay().engine_warnings({f"{mroot}/env.py": (cfg.project / mroot / "env.py").read_text(encoding="utf-8", errors="replace")}, any_path=True)
        ee, ew = _lay().except_violations(files)
        errors += ee + _lay().password_violations(files) + _lay().sql_concat_violations(files) + _lay().sensitive_lib_contract_errors(cfg, files)
        pg, dg = _lay().production_gate_warnings(cfg, files), _lay().debug_gate_warnings(cfg, files)
        if cfg.mapped:
            w2 = w2 + pg + dg
        else:
            errors += pg + dg
        w2 = w2 + cw + mw + _lay().engine_warnings(files) + _lay().core_warnings(cfg, files) + ew + _lay().client_warnings(cfg, files) + _lay().resource_warnings(cfg, files) + ([("MG", "arch/decisions.yaml", f"{ten_bad} (uyarı)")] if ten_bad else [])
        am = _lay().archmap()
        proj = am.Project(cfg, rels)
        errors += proj.contradictions() + am.owns_violations(cfg, proj.idx)
        le, lw = _lay().lib_violations(cfg, proj.idx)
        errors += le
        w2 = w2 + lw
        w2 = w2 + am.flow_file_warnings(proj.flows) + am.flow_place_warnings(proj)
        cy = (cfg.core.get("contract") or {}).get("cycles")
        for feat in cfg.inventory.get("features", []) if cy else []:   # CY: feature içindeki servisler döngü kurmaz
            for path in am.service_cycles(proj.idx, feat):
                short = " → ".join(r[len(f"features/{feat}/"):] for r in path)
                w2.append(("CY", path[0], f"servis döngüsü: {short}; bağımlılık tek yönde olmalı (uyarı)"))
        # uyarı: türetilmiş dosyalar görev dallarında yazılmaz (birleşmede çakışır). İş worktree'sinde bayatlık (AR) uyarı
        # değildir: kapanış ana dalda yeniler; her test raporunda aynı satırı tekrarlamak gerçek uyarıları gölgeler.
        in_wt = work_worktree(cfg)
        w2 = w2 + [w for w in _lay().archfacts().drift(proj, am) if not (in_wt and w[0] == "AR")]
        w2 = w2 + _queue_warnings(cfg)
    return cfg, errors, warns + w2


def _queue_warnings(cfg) -> list[Violation]:
    """OB: SQL kuyruk/outbox ve NoSQL outbox/leases iskelet dosyaları."""
    if cfg.std != "backend" or cfg.mapped:
        return []
    sql = str(cfg.manifest.get("profile") or "") == "sql"
    need = (("infra/database/queue.py", "infra/database/publisher.py", "infra/database/repos/outbox.py",
             "infra/database/repos/jobs.py", "infra/database/repos/processed.py")
            if sql else ("infra/store/outbox.py", "infra/store/leases.py"))
    pkg = "infra/database" if sql else "infra/store"
    if pkg.split("/")[1] not in cfg.inventory.get("infra", []):
        return []
    return [("OB", rel, "kuyruk/outbox iskeleti yok: nightshift layout init bunu yazar; var olan projede dosyayı standart şablondan ekle (uyarı)")
            for rel in need if not (cfg.src / rel).exists()]


def test_tree_warnings(cfg: Cfg) -> list[Violation]:
    """Aynalı test ağacında aynı adlı dosyalar (test_service.py) olur; pytest ancak her klasörde __init__.py varsa toplar."""
    root = cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
    out: list[Violation] = []
    if not root.is_dir():
        return out
    for d in sorted({p.parent for p in root.rglob("test_*.py") if "__pycache__" not in p.parts}):
        for q in [d, *d.parents]:
            if q == root.parent:
                break
            if not (q / "__init__.py").exists():
                out.append(("T1", q.relative_to(cfg.project).as_posix(), "__init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)"))
    return sorted(set(out))


def main_checkout(cfg: Cfg) -> Path | None:
    """İş worktree'sindeyse ana checkout'taki aynı proje klasörü; değilse None."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return None
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return None
    return main / cfg.project.resolve().relative_to(here.resolve())


def work_worktree(cfg: Cfg) -> bool:
    """nightshift'in iş worktree'si mi (<proje>-wt/W-xxxx)? Kullanıcının kendi worktree'si, submodule ya da ayrı git
    dizinli klon değildir: oralarda türetilen dosyalar yazılır ve bayatlık uyarılır."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    return proc.returncode == 0 and re.search(r"-wt/W-\d{4}$", proc.stdout.strip()) is not None and main_checkout(cfg) is not None


def main_tests_run(cfg: Cfg) -> str | None:
    """tests.run ortam ayarıdır (yorumlayıcı, veritabanı adresi), kod değil: insan onu ana dizinde düzeltir ve açık işin
    eski dalı da bugünkü komutla koşar (kapı komutlarının sahiplik dosyasından gelmesi gibi)."""
    root = main_checkout(cfg)
    if not root:
        return None
    try:
        man = _lay().NIGHTSHIFT.parse_yaml((root / _lay().MANIFEST).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return None
    run = (man.get("tests") or {}).get("run") if isinstance(man, dict) else None
    return str(run) if run else None


def main_baseline(cfg: Cfg) -> set[Violation]:
    """İş worktree'sindeyken ana checkout'un taban listesi de geçerlidir: tabanı büyütmek insan kararıdır ve ana
    dizinde verilir; iş dalındaki eski kopya onu görmezden gelmesin. Yazar ana dizine yazamaz (guard)."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return set()
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return set()
    path = main / cfg.project.resolve().relative_to(here.resolve()) / _lay().archmap().BASELINE
    try:
        return {norm(tuple(x)) for x in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return set()


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Taban listesindeki (bilinen, eski) ihlaller düşülür; yenileri hata."""
    check.hidden = 0   # taban listesinin gizlediği, hâlâ duran eski hata sayısı (özet satırı için)
    cfg, errors, warns = raw_check(project)
    sy = _lay().system().errors(cfg.project, _lay().NIGHTSHIFT.parse_yaml, _lay().deploymap())   # tek kaynak: taban listesine girmez
    try:
        where, block = _lay().system().deploy_source(cfg.project, _lay().NIGHTSHIFT.parse_yaml)
    except ValueError:
        where, block = cfg.project / _lay().system().FILE, None   # SY zaten söyler
    d_errors, d_warns = _lay().deploymap().check(cfg.project, block, str(cfg.manifest.get("profile") or "") == "sql",
                                          where.relative_to(cfg.project).as_posix())  # taban listesine girmez: blok bir tercihtir
    check.deploy_codes = {r for r, _, _ in d_errors}
    dc_errors, dc_warns = _lay().decision_problems(cfg.project)   # taban listesine girmez
    dm_errors, dm_warns = _lay().data_problems(cfg)   # taban listesine girmez: plan gerçeğe eşit tutulur
    lt_errors, lt_warns = _lay().libtree_problems(cfg)   # taban listesine girmez: planlı lib ağacı
    # gereksinimler backend'in arch/'ıyla birlikte denetlenir; frontend projesinde ikinci kez basılmaz
    rq_errors, rq_warns = _lay().requirement_problems(cfg.project, cfg) if not cfg.ts else ([], [])
    check.sy_source = bool(sy)
    sm_errors, sm_warns = _lay().system_map_violations(cfg) if not sy else ([], [])
    d_errors, d_warns = sy + sm_errors + dc_errors + rq_errors + dm_errors + lt_errors + d_errors, sm_warns + dc_warns + rq_warns + dm_warns + lt_warns + d_warns
    for layer, names in cfg.planned.items():   # tek satır {…} biçimi: scaffold gece durur, kurulumda söylenir
        try:
            if names:
                _lay().unplanned_text(cfg, layer, names[0])
        except _lay().LayoutError as exc:
            d_warns.append(("M", _lay().MANIFEST, f"{exc}".replace("; hiçbir şey yazılmadı", "; scaffold bu paketi açamaz")))
    if cfg.ts:
        return errors + d_errors, warns + d_warns
    warns += test_tree_warnings(cfg)
    base = {norm(x) for x in _lay().archmap().load_baseline(cfg)} | main_baseline(cfg)
    if base:
        now = {norm(e) for e in errors}
        check.hidden = len(base & now)
        errors = [e for e in errors if norm(e) not in base]
        gone = len(base - now)
        if gone:
            warns.append(("BL", _lay().archmap().BASELINE, f"{gone} eski ihlal düzelmiş: nightshift layout baseline ile listeyi küçült (uyarı)"))
    return errors + d_errors, warns + d_warns


def baseline(project: Path, accept_growth: bool) -> str:
    cfg, errors, _ = raw_check(project)
    if cfg.ts:
        raise _lay().LayoutError("taban listesi yalnız backend için")
    am = _lay().archmap()
    old = {norm(x) for x in am.load_baseline(cfg)}
    now = {norm(e) for e in errors}
    grown = now - old
    if old and grown and not accept_growth:
        raise _lay().LayoutError(f"taban listesi yalnız küçülür; {len(grown)} yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth")
    path = am.write_baseline(cfg, sorted(now))
    return f"{path.relative_to(cfg.project)}: {len(now)} ihlal (önce {len(old)})"


def baseline_list(project: Path, details: bool = False) -> list[str]:
    """Taban listesini yazmadan gösterir: check'in saymadığı eski hatalar nerede toplanıyor."""
    cfg = _lay().load(project)
    base = sorted(_lay().archmap().load_baseline(cfg))
    if not base:
        return ["taban listesi boş"]
    out = [f"{_lay().archmap().BASELINE}: {len(base)} eski hata (check bunları saymaz; düzeldikçe liste küçülür)"]
    rules: dict[str, int] = {}
    pkgs: dict[str, int] = {}
    for rule, path, _ in base:
        rules[rule] = rules.get(rule, 0) + 1
        key = "/".join(path.split("/")[:2]) if "/" in path else path
        pkgs[key] = pkgs.get(key, 0) + 1
    out.append("  kural: " + ", ".join(f"{r} {n}" for r, n in sorted(rules.items(), key=lambda x: (-x[1], x[0]))))
    out.append("  paket:")
    out += [f"    {k:32} {n}" for k, n in sorted(pkgs.items(), key=lambda x: (-x[1], x[0]))]
    if details:
        out.append("  kayıtlar:")
        out += [f"    [{r}] {_lay().repo_path(cfg, cfg.show(p))}: {cfg.show(m)}" for r, p, m in base]
    return out


def path_problems(project: Path, abs_path: Path) -> list[str]:
    """Tek bir (henüz var olmayabilen) dosya yolunun yerleşim ve ad kuralları; guard_scope kullanır."""
    cfg = _lay().load(project)
    try:
        top = abs_path.relative_to(cfg.project).as_posix()
    except ValueError:
        top = ""
    dm = _lay().deploymap()
    if top.startswith(dm.ROOT + "/"):   # dağıtım dosyası: deploy standardının kapalı yerleşimi
        try:
            block = _lay().deploy_source(cfg.project)[1]
        except _lay().LayoutError as exc:
            return [f"[SY] {exc}"]
        try:
            spec = dm.parse_spec(block) if block is not None else None
        except ValueError as exc:
            return [f"[P9] deploy bloğu geçersiz: {exc}"]
        return [f"[{c}] {top}: {m}" for c, m in dm.classify(top, spec)]
    try:
        rel = abs_path.relative_to(cfg.src).as_posix()
    except ValueError:
        return []
    if not rel.endswith(cfg.exts):
        return []
    if cfg.mapped:  # yeni dosya projenin kendi düzenine (map) uymalı
        logical = cfg.view.logical(rel)
        if logical is None:
            return []
        if logical == rel and _lay().layer_of(cfg, rel) is None:
            return [f"[A1] {rel}: architecture.yaml map'indeki hiçbir kalıba uymuyor; projenin kendi düzeninde bir yere koy"]
        rel = logical
    found = _lay().placement_violations(cfg, [rel], whole=False)
    if found and abs_path.exists():   # tabandaki (kabul edilmiş) eski ihlalin dosyası düzenlenebilir; yeni yanlış yer yine kapalı
        base = {(str(b[0]), str(b[1])) for b in _lay().archmap().load_baseline(cfg)}
        found = [v for v in found if not any(r == v[0] and (bp == v[1] or bp.endswith("/" + v[1]) or v[1].endswith("/" + bp)) for r, bp in base)]
    return [f"[{r}] {m}" for r, _, m in found]

