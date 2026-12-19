#!/usr/bin/env python3
"""nightshift layout: kapalı yerleşim ve katman denetçisi (backend ve frontend için tek motor).

Projenin arch/architecture.yaml dosyası + standards/<standart>/core.yaml (+ profil) okunur.
  check              yerleşim, ad ve import kurallarını denetler (hata varsa çıkış 1)
  scaffold K A       K katmanında A paketini doğru yerde ve doğru dosyalarla açar, envantere yazar
  init STANDART      architecture.yaml ve (varsa) çalışma zamanı dosyalarını kurar
Yalnız stdlib. Test: python3 -m unittest tests.test_layout
"""
from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import os
import re
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"
MANIFEST = "arch/architecture.yaml"   # kalıcı mimari: arch/ (architecture.yaml, flows/, decisions.yaml, baseline.json)
LEGACY_MANIFEST = "architecture.yaml"  # eski konum: yalnız okunur
FLOWS_DIR = "arch/flows"


def manifest_path(project: Path) -> Path:
    new, old = project / MANIFEST, project / LEGACY_MANIFEST
    return old if not new.exists() and old.exists() else new


def has_manifest(project: Path) -> bool:
    return (project / MANIFEST).exists() or (project / LEGACY_MANIFEST).exists()


class LayoutError(Exception):
    pass


def load_nightshift():
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(PKG / "bin" / "nightshift"))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


NIGHTSHIFT = load_nightshift()
glob_match = NIGHTSHIFT.glob_match


def read_yaml(path: Path) -> dict:
    try:
        return NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as exc:
        raise LayoutError(f"{path}: okunamadı: {exc}")


# ── Yapılandırma ─────────────────────────────────────────────────────────────────────────────
class Cfg:
    def __init__(self, project: Path, manifest: dict, core: dict, profile: dict):
        self.project, self.manifest, self.core, self.profile = project, manifest, core, profile
        self.std = manifest["standard"]
        self.src = project / manifest["root"]
        self.pkgname = self.src.name
        self.layers = core.get("layers") or {}
        self.inventory = {k: list(v or []) for k, v in (manifest.get("inventory") or {}).items()}
        # planlı paket: tasarımda öngörülen, kodu henüz açılmamış (tahmin; scaffold envantere taşır)
        self.planned = {k: list(v or []) for k, v in (manifest.get("planned") or {}).items()}
        self.confine = {**(core.get("confine") or {}), **(profile.get("confine") or {}), **(manifest.get("confine") or {})}
        self.units = core.get("units") or {}
        self.shapes = {**unit_shapes(self.units), **(core.get("shapes") or {}), **(profile.get("shapes") or {})}
        self.forbid_paths = list(core.get("forbid_paths") or []) + list(profile.get("forbid_paths") or [])
        self.allow_files = list(manifest.get("allow_files") or [])
        self.exceptions = list(manifest.get("exceptions") or [])
        self.exts = tuple(core.get("exts") or [])
        self.ts = core.get("language") == "ts"
        self.parse_yaml = NIGHTSHIFT.parse_yaml
        self.view = View(manifest.get("map"), manifest.get("layout"))
        self.mapped = self.view.mapped
        self.clashes: list[str] = []
        self.owns = manifest.get("owns") or {}   # data.yaml varsa load onun varlıklarından kurar
        self.data: dict | None = None             # arch/data.yaml (varsa; load okur)

    def real(self, rel: str) -> str:
        """Mantıksal yol -> diskteki yol (standart yerleşimde aynı). HTTP kapısı interface/http/<kapı> altındaysa orasıdır."""
        rel = self.view.real(rel)
        parts = rel.split("/")
        if (not self.mapped and len(parts) >= 2 and parts[0] == "interface" and parts[1] in HTTP_DOORS
                and (self.src / "interface" / "http" / parts[1]).exists()
                and not (self.src / "interface" / parts[1]).exists()):
            return "/".join(["interface", "http", *parts[1:]])
        return rel

    def show(self, text: str) -> str:
        """Çıktıdaki mantıksal dosya yollarını gerçek yollara çevirir (ajan doğru dosyayı açsın)."""
        return self.view.show(text, self.src.relative_to(self.project).as_posix())


class View:
    """Eşlemeli yerleşim (layout: mapped): projenin gerçek dosyaları nightshift'in mantıksal katman/paket yollarına bağlanır.
    map satırı: '<gerçek kalıp> <mantıksal kalıp>'; {name} bir yol parçasını yakalar, mantıksal '-' dosyayı yok sayar.
    İlk eşleşen satır kazanır; hiçbir satıra uymayan dosya gerçek yoluyla kalır (A1 olarak görünür)."""

    def __init__(self, rules, layout):
        self.mapped = layout == "mapped"
        if layout not in (None, "standard", "mapped"):
            raise LayoutError(f"{MANIFEST}: layout 'standard' ya da 'mapped' olmalı: {layout!r}")
        self.rules: list[tuple[re.Pattern, str, str]] = []
        for line in rules or []:
            bits = str(line).split()
            if len(bits) != 2:
                raise LayoutError(f"{MANIFEST}: map satırı '<gerçek> <mantıksal>' olmalı: {line!r}")
            src, dst = bits
            pat = "^" + re.escape(src).replace(r"\{name\}", r"(?P<name>[^/]+?)") + "$"
            self.rules.append((re.compile(pat), dst, src))
        self.to_real: dict[str, str] = {}
        self.to_logical: dict[str, str | None] = {}

    def logical(self, real: str) -> str | None:
        """Gerçek yol -> mantıksal yol; None: yok sayılan dosya."""
        if not self.mapped:
            return real
        if real in self.to_logical:
            return self.to_logical[real]
        for pat, dst, _ in self.rules:
            m = pat.match(real)
            if m:
                return None if dst == "-" else dst.replace("{name}", m.groupdict().get("name") or "")
        return real

    def real(self, rel: str) -> str:
        return self.to_real.get(rel, rel)

    def bind(self, reals: list[str]) -> tuple[list[str], list[str]]:
        """Var olan dosyaları eşler; (mantıksal yollar, çakışma notları)."""
        self.to_real.clear()
        self.to_logical.clear()
        out, clashes = [], []
        for real in reals:
            rel = self.logical(real)
            if rel is not None and rel in self.to_real and self.to_real[rel] != real:
                clashes.append(f"{real} ve {self.to_real[rel]} aynı yere eşleniyor: {rel}")
                rel = real
            self.to_logical[real] = rel
            if rel is not None:
                self.to_real[rel] = real
                out.append(rel)
        return out, clashes

    def module(self, path: str) -> str:
        """Gerçek modül yolu (services/orders) -> mantıksal modül yolu (features/order/service)."""
        if not self.mapped:
            return path
        for real, suffix in ((path + ".py", ".py"), (path + "/__init__.py", "/__init__.py")):
            rel = self.to_logical.get(real)
            if rel:
                return rel[: -len(suffix)] if rel.endswith(suffix) else rel.removesuffix(".py")
        return path

    def show(self, text: str, root: str) -> str:
        pairs = {k: v for k, v in self.to_real.items() if k != v}
        if not self.mapped or not pairs:
            return text
        alt = "|".join(re.escape(k) for k in sorted(pairs, key=len, reverse=True))
        return re.sub(rf"(?<![\w/])({re.escape(root)}/)?({alt})(?![\w.])", lambda m: (m.group(1) or "") + pairs[m.group(2)], text)


def unit_shapes(units: dict) -> dict:
    """Giriş birimlerinin (yüzeyler, worker) kapalı şekli: tek giriş dosyası + sabit klasörler, tek seviye."""
    out = {}
    for d, u in units.items():
        files = ["__init__.py", u["entry"], *(u.get("files") or [])]
        files += [f"{u[k]}/*.py" for k in ("chain", "handlers") if u.get(k)]
        out[d] = {"files": files, "required": [u["entry"], *(u.get("required") or [])]}
    return out


def chain_names(text: str, var: str) -> set[str] | None:
    """Giriş dosyasındaki VAR = [...] listesinde geçen adlar (request_id, request_id.middleware, "request_id"); liste yoksa None."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == var for t in targets) and n.value is not None:
            names = set()
            for x in ast.walk(n.value):
                if isinstance(x, ast.Name):
                    names.add(x.id)
                elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                    names.add(x.value)
            return names
    return None


def unit_violations(cfg: "Cfg", files: dict[str, str]) -> list[Violation]:
    """S1 işleyici dosyası feature adı taşımalı; S2 zincir dosyası giriş dosyasındaki listede kayıtlı olmalı;
    S3 işleyici dosyası HANDLERS listesinde kayıtlı olmalı."""
    out: list[Violation] = []
    feats = set(cfg.inventory.get("features", []))
    for d, u in cfg.units.items():
        mine = {r[len(d) + 1:]: t for r, t in files.items() if r.startswith(d + "/")}
        if not mine:
            continue
        entry = mine.get(u["entry"])
        for kind, var in (("chain", "RUNTIME" if d == "worker" else "MIDDLEWARE"), ("handlers", "HANDLERS")):
            sub = u.get(kind)
            if not sub:
                continue
            if cfg.mapped and entry is None:  # projenin kendi kayıt düzeni var; yalnız ad kuralı (S1) işler
                stems = sorted(strip_ext(k.split("/")[1]) for k in mine if kind == "handlers" and k.startswith(sub + "/") and k.count("/") == 1)
                out += [("S1", f"{d}/{sub}/{st}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})")
                        for st in stems if st not in feats and st != "__init__" and u.get("named") != "provider"]
                continue
            stems = sorted(strip_ext(k.split("/")[1]) for k in mine if k.startswith(sub + "/") and k.count("/") == 1 and not k.endswith("/__init__.py"))
            if not stems:
                continue
            got = chain_names(entry or "", var)
            for stem in stems:
                if got is None or stem not in got:
                    rule = "S2" if kind == "chain" else "S3"
                    out.append((rule, f"{d}/{sub}/{stem}.py", f"{d}/{u['entry']} içindeki {var} listesinde kayıtlı değil "
                                + ("(sıra orada görünür; kayıtsız dosya ölü koddur)" if kind == "chain" else "(yüzeyin açtığı her şey orada listelenir)")))
            if kind == "handlers" and u.get("named") != "provider":
                for stem in stems:
                    if stem not in feats:
                        out.append(("S1", f"{d}/{sub}/{stem}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})"))
    return out


def thin_rules(cfg: "Cfg") -> list[dict]:
    return [{"glob": f"{d}/{u['handlers']}/*.py", "forbid": r"(?m)^\s*try\s*:",
             "why": "işleyici incedir: girdi -> servis -> çıktı; hata eşlemesi çekirdekte (interface/http/errors.py)"}
            for d, u in cfg.units.items() if u.get("handlers")]


_ARCHMAP = None


def archmap():
    """Kod zekâsı modülü (yalnız Python backend için)."""
    global _ARCHMAP
    if _ARCHMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archmap", str(PKG / "scripts" / "archmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_archmap", loader)
        _ARCHMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHMAP)
    return _ARCHMAP


_ARCHFACTS = None
_ARCHAUDIT = None
_LIBMAP = None
_LIBTREE = None


def libmap():
    """lib katmanı analizi (saflık, motor katmanı, döngü, tip yolu)."""
    global _LIBMAP
    if _LIBMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_libmap", str(PKG / "scripts" / "libmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_libmap", loader)
        _LIBMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_LIBMAP)
    return _LIBMAP


def libtree():
    """Planlı lib ağacı (arch/libs.yaml)."""
    global _LIBTREE
    if _LIBTREE is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_libtree", str(PKG / "scripts" / "libtree.py"))
        spec = importlib.util.spec_from_loader("nightshift_libtree", loader)
        _LIBTREE = importlib.util.module_from_spec(spec)
        loader.exec_module(_LIBTREE)
    return _LIBTREE


def libtree_problems(cfg: Cfg) -> tuple[list[Violation], list[Violation]]:
    """LA: arch/libs.yaml varsa plan kusuru ve kod ağacı sapması. Dosya yoksa susar (eski proje)."""
    if cfg.ts or cfg.mapped:
        return [], []
    lt = libtree()
    data, bad = lt.read(cfg.project, NIGHTSHIFT.parse_yaml)
    if bad:
        return [("LA", lt.FILE, bad)], []
    if data is None:
        return [], []
    errs: list[Violation] = []
    warns: list[Violation] = []
    known = lt.rows(data)
    names = list(dict.fromkeys([*(cfg.inventory.get("lib") or []), *(cfg.planned.get("lib") or []), *known]))
    for name in names:
        spec = known.get(name)
        if spec is None:
            if name in (cfg.inventory.get("lib") or []):
                warns.append(("LA", lt.FILE, f"lib/{name}: ağaç yok (uyarı)"))
            continue
        for gap in lt.plan_gaps(name, spec):
            errs.append(("LA", lt.FILE, gap))
        for gap in lt.code_gaps(cfg.project, cfg.src, name, spec):
            errs.append(("LA", f"lib/{name}", gap))
    return errs, warns


def archaudit():
    """Harita denetimi (yapı, kapsam, niyet = kod, test bağı, kartlar)."""
    global _ARCHAUDIT
    if _ARCHAUDIT is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archaudit", str(PKG / "scripts" / "archaudit.py"))
        spec = importlib.util.spec_from_loader("nightshift_archaudit", loader)
        _ARCHAUDIT = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHAUDIT)
    return _ARCHAUDIT


_DEPLOY = None


def deploymap():
    """Dağıtım standardı (deploy/ yerleşimi, senaryo, taşıma önerileri)."""
    global _DEPLOY
    if _DEPLOY is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(PKG / "scripts" / "deploymap.py"))
        spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
        _DEPLOY = importlib.util.module_from_spec(spec)
        loader.exec_module(_DEPLOY)
    return _DEPLOY


def archfacts():
    """arch/ altındaki türetilmiş dosyalar (entries, auth, tests, runtime)."""
    global _ARCHFACTS
    if _ARCHFACTS is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archfacts", str(PKG / "scripts" / "archfacts.py"))
        spec = importlib.util.spec_from_loader("nightshift_archfacts", loader)
        _ARCHFACTS = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHFACTS)
    return _ARCHFACTS


_MODULES: dict[str, object] = {}


def _load(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _MODULES:
        loader = importlib.machinery.SourceFileLoader(f"nightshift_{name}", str(PKG / "scripts" / f"{name}.py"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(f"nightshift_{name}", loader))
        loader.exec_module(mod)
        _MODULES[name] = mod
    return _MODULES[name]


def layout_host():
    """Bu layout modülü; testler sys.modules'e koymadan yüklediği için gerekirse globals kopyası."""
    host = sys.modules.get(__name__)
    if host is not None:
        return host
    host = type(sys)("nightshift_layout_host")
    host.__dict__.update(globals())
    return host


def _bind_engine(name: str):
    """scripts/<name>.py yüklenir ve layout konağı bağlanır."""
    mod = _load(name)
    if getattr(mod, "LAYOUT", None) is None:
        mod.bind(layout_host())
    return mod


def mutate_engine():
    """Mutasyon koşusu (scripts/mutate.py)."""
    return _bind_engine("mutate")


def resources():
    """Dış kaynak kaydı (arch/resources.yaml, issue #15)."""
    return _load("resources")


def decisions():
    """Karar kaydı yardımcıları (kimlik, bağlar, metin düzeyinde yazım)."""
    return _load("decisions")


def datamodel():
    """Planlı veri modeli (arch/data.yaml) ve koddaki gerçeğiyle kıyası."""
    return _load("datamodel")


def requirements():
    """Gereksinimler (arch/requirements.yaml): roller, iş kuralları, FR satırları."""
    return _load("requirements")


def reqs_engine():
    """Gereksinim, kanıt ve reqs özeti (scripts/reqs.py)."""
    return _bind_engine("reqs")


def satisfies_map(project: Path) -> dict[str, list[str]]:
    return reqs_engine().satisfies_map(project)


def fr_errors(project: Path, cfg: "Cfg | None" = None) -> list[tuple[set[str], str]]:
    return reqs_engine().fr_errors(project, cfg)


def requirement_problems(project: Path, cfg: "Cfg | None" = None) -> tuple[list[Violation], list[Violation]]:
    return reqs_engine().requirement_problems(project, cfg)


def meaning_warnings(cfg: Cfg) -> list[Violation]:
    return reqs_engine().meaning_warnings(cfg)


def evidence(project: Path, phase: str | None = None, pkg: str | None = None, ops: bool = True) -> dict:
    return reqs_engine().evidence(project, phase, pkg, ops)


def evidence_lines(ev: dict) -> list[str]:
    return reqs_engine().evidence_lines(ev)


# ── Mutasyon (etkinlik seviyesi, D5) ──────────────────────────────────────────────────────────
def mutants(src: str, lines: set[int] | None = None) -> list[dict]:
    return mutate_engine().mutants(src, lines)


def changed_lines(cfg: Cfg, rel: str, since: str) -> set[int] | None:
    return mutate_engine().changed_lines(cfg, rel, since)


def restore_mutation(cfg: Cfg) -> str | None:
    return mutate_engine().restore_mutation(cfg)


def mutate(project: Path, targets: list[str], since: str | None = None, limit: int = 20, minutes: float = 10) -> dict:
    return mutate_engine().mutate(project, targets, since, limit, minutes)


def mutate_lines(r: dict) -> list[str]:
    return mutate_engine().mutate_lines(r)


def reqs_summary(project: Path, phase: str | None = None) -> list[str]:
    return reqs_engine().reqs_summary(project, phase)


def system():
    """Kök mimari (arch/system.yaml): dış kaynaklar ve dağıtım senaryosunun tek yeri."""
    return _load("system")


def data_engine():
    """Veri, kaynak ve karar yardımcıları (scripts/data.py)."""
    return _bind_engine("data")


def deploy_source(project: Path) -> tuple[Path, object]:
    return data_engine().deploy_source(project)


def resource_file(project: Path) -> str:
    return data_engine().resource_file(project)


def read_resources(project: Path) -> tuple[dict | None, str | None]:
    return data_engine().read_resources(project)


def resource_inputs(cfg: Cfg, files: dict[str, str]):
    return data_engine().resource_inputs(cfg, files)


def resource_warnings(cfg: Cfg, files: dict[str, str], inputs=None) -> list[Violation]:
    return data_engine().resource_warnings(cfg, files, inputs)


def migrate_engine():
    """Taşıma (scripts/migrate.py)."""
    return _bind_engine("migrate")


def migrate(project: Path, dry: bool) -> list[str]:
    return migrate_engine().migrate(project, dry)


def surface_move(project: Path, writes: dict) -> tuple[list[tuple[Path, Path]], list[str]]:
    return migrate_engine().surface_move(project, writes)


def owns_move(project: Path, writes: dict) -> list[str]:
    return migrate_engine().owns_move(project, writes)


def apply_writes(writes: dict, move: list[tuple[Path, Path]]) -> None:
    migrate_engine().apply_writes(writes, move)


def migration_move(project: Path, writes: dict) -> tuple[list[tuple[Path, Path]], list[str]]:
    return migrate_engine().migration_move(project, writes)


def ini_get(text: str, key: str) -> str | None:
    return migrate_engine().ini_get(text, key)


def ini_set(text: str | None, key: str, value: str) -> str | None:
    return migrate_engine().ini_set(text, key, value)


RUNTIME = "arch/runtime.yaml"


def runtime_processes(project: Path) -> set[str] | None:
    return data_engine().runtime_processes(project)


def system_map_violations(cfg: Cfg) -> tuple[list[Violation], list[Violation]]:
    return data_engine().system_map_violations(cfg)


def system_map(cfg: Cfg) -> list[str]:
    return data_engine().system_map(cfg)


def infra_brief(project: Path, files: list[str], work: str = "<iş>") -> list[str]:
    return data_engine().infra_brief(project, files, work)


def plan_brief(project: Path, files: list[str], flows: list[str], work: str = "<iş>") -> list[str]:
    return data_engine().plan_brief(project, files, flows, work)


def data_gaps(project: Path, data: dict) -> tuple[list[str], list[str], list[str]]:
    return data_engine().data_gaps(project, data)


def draft_data(project: Path) -> str:
    return data_engine().draft_data(project)


def edit_list(text: str, block: str, layer: str, change) -> str | None:
    return data_engine().edit_list(text, block, layer, change)


def resource_add(project: Path, name: str, kind: str, vias: list[str], envs: list[str], decision: str | None,
                 dry: bool) -> list[str]:
    return data_engine().resource_add(project, name, kind, vias, envs, decision, dry)


def decision_problems(project: Path) -> tuple[list[Violation], list[Violation]]:
    return data_engine().decision_problems(project)


def phase_due(project: Path, pid: str):
    return data_engine().phase_due(project, pid)


def code_models(cfg: Cfg) -> tuple[list[dict], list[str]]:
    return data_engine().code_models(cfg)


def migration_gap(cfg: Cfg, files: list[str]) -> str | None:
    return data_engine().migration_gap(cfg, files)


def alembic_check_missing(cfg: Cfg) -> str | None:
    return data_engine().alembic_check_missing(cfg)


def data_problems(cfg: Cfg, phase: str | None = None) -> tuple[list[Violation], list[Violation]]:
    return data_engine().data_problems(cfg, phase)


def data_diff(project: Path, phase: str | None = None) -> tuple[list[str], int]:
    return data_engine().data_diff(project, phase)


def compose_services(project: Path) -> list[tuple[str, dict]]:
    return data_engine().compose_services(project)


_UIMAP = None


def uimap():
    """Frontend sözleşme haritası (widget states.yaml <-> api.ts <-> backend akışları <-> testler)."""
    global _UIMAP
    if _UIMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_uimap", str(PKG / "scripts" / "uimap.py"))
        spec = importlib.util.spec_from_loader("nightshift_uimap", loader)
        _UIMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_UIMAP)
    return _UIMAP


def ui_project(cfg: "Cfg"):
    from types import SimpleNamespace
    lay = SimpleNamespace(load=load, list_files=list_files, archmap=archmap, LayoutError=LayoutError,
                          main_checkout=main_checkout, has_manifest=has_manifest)
    return uimap().UiProject(lay, cfg)


def load(project: Path) -> Cfg:
    path = manifest_path(project)
    if not path.exists():
        raise LayoutError(f"{MANIFEST} yok ({project}); nightshift layout init <backend|frontend> ile kur")
    manifest = read_yaml(path)
    std = manifest.get("standard")
    if not std or not (STANDARDS / str(std) / "core.yaml").exists():
        raise LayoutError(f"{MANIFEST}: standard geçersiz: {std!r} (olanlar: {', '.join(sorted(p.name for p in STANDARDS.iterdir() if (p / 'core.yaml').exists()))})")
    if not manifest.get("root"):
        raise LayoutError(f"{MANIFEST}: root yok")
    core = read_yaml(STANDARDS / std / "core.yaml")
    profile: dict = {}
    if manifest.get("profile"):
        ppath = STANDARDS / std / "profiles" / f"{manifest['profile']}.yaml"
        if not ppath.exists():
            raise LayoutError(f"{MANIFEST}: profil yok: {manifest['profile']}")
        profile = read_yaml(ppath)
    cfg = Cfg(project, manifest, core, profile)
    cfg.manifest_file = path
    for layer in cfg.inventory:
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: inventory.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
    for layer, names in cfg.planned.items():
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: planned.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
        both = sorted(set(names) & set(cfg.inventory.get(layer, [])))
        if both:
            raise LayoutError(f"{MANIFEST}: {layer}/{both[0]} hem inventory hem planned içinde; kodu açılan paket planned'dan çıkar")
    owns = manifest.get("owns") or {}
    if not isinstance(owns, dict):
        raise LayoutError(f"{MANIFEST}: owns 'feature: [veri, ...]' eşlemesi olmalı")
    data, bad = datamodel().read(project, NIGHTSHIFT.parse_yaml)
    if bad:
        raise LayoutError(f"{datamodel().FILE}: {bad}")
    if data is not None:   # sahipliğin tek yeri; owns iki yerde durursa DM hatası (check), migrate taşır
        cfg.data, cfg.owns = data, datamodel().owns(data)
    else:
        seen: dict[str, str] = {}
        for feat, tables in owns.items():
            if feat != "shared" and feat not in cfg.inventory.get("features", []) + cfg.planned.get("features", []):
                raise LayoutError(f"{MANIFEST}: owns.{feat} envanterde yok")
            if not isinstance(tables or [], list):
                raise LayoutError(f"{MANIFEST}: owns.{feat} liste olmalı ([tablo, ...])")
            for tbl in tables or []:
                if tbl in seen:
                    raise LayoutError(f"{MANIFEST}: '{tbl}' iki sahipli: {seen[tbl]} ve {feat} (tek sahip ya da shared)")
                seen[tbl] = feat
    tests = manifest.get("tests") or {}
    if not isinstance(tests, dict) or set(tests) - {"root", "groups", "mirror", "run", "env"}:
        raise LayoutError(f"{MANIFEST}: tests yalnız root, groups, mirror, run, env alanlarını taşır")
    env = tests.get("env")
    if env is not None:
        if not isinstance(env, dict) or set(env) - {"up", "migrate", "run", "down"} or not env.get("up") \
                or not all(isinstance(v, str) and v.strip() for v in env.values()):
            raise LayoutError(f"{MANIFEST}: tests.env faz çıkışı ortam kapısıdır: up (zorunlu), migrate, run, down; her biri kabuk komutu")
        if not tests.get("run"):
            raise LayoutError(f"{MANIFEST}: tests.env tests.run ister (kapı test takımını koşar)")
        if env.get("run") and "{ids}" not in env["run"]:
            raise LayoutError(f"{MANIFEST}: tests.env.run komutu {{ids}} yer tutucusunu içermeli")
    if tests.get("run") and "{ids}" not in str(tests["run"]):
        raise LayoutError(f"{MANIFEST}: tests.run komutu {{ids}} yer tutucusunu içermeli")
    lib = manifest.get("lib") or {}
    if not isinstance(lib, dict) or set(lib) - {"external"}:
        raise LayoutError(f"{MANIFEST}: lib yalnız external alanını taşır")
    for e in lib.get("external") or []:
        if not isinstance(e, dict) or not e.get("module") or not e.get("why"):
            raise LayoutError(f"{MANIFEST}: lib.external her satırı module ve why ister: {e!r}")
    for exc in cfg.exceptions:
        if not isinstance(exc, dict) or not exc.get("from") or not exc.get("to") or not exc.get("why"):
            raise LayoutError(f"{MANIFEST}: her istisna from, to ve why ister: {exc!r}")
    return cfg


# ── Yol çözümü ───────────────────────────────────────────────────────────────────────────────
def strip_ext(name: str) -> str:
    return os.path.splitext(name)[0]


def layer_of(cfg: Cfg, rel: str) -> str | None:
    parts = rel.split("/")
    first = strip_ext(parts[0]) if len(parts) == 1 else parts[0]
    return first if first in cfg.layers else None


HTTP_DOORS = frozenset({"api", "admin", "webhooks", "realtime", "mcp"})


def logical_rel(rel: str) -> str:
    """HTTP kapısı diskte interface/http/<kapı>/ altındadır. Paket anahtarı interface/<kapı> kalır.
    cli ve events tek kapıdır, yerinde durur. Çekirdek dosyalar interface/http paketidir."""
    parts = rel.split("/")
    if len(parts) >= 3 and parts[0] == "interface" and parts[1] == "http" and strip_ext(parts[2]) in HTTP_DOORS:
        return "/".join(["interface", *parts[2:]])
    return rel


def pkg_of(rel: str) -> str | None:
    parts = logical_rel(rel).split("/")
    if len(parts) < 2:
        return None
    name = strip_ext(parts[1]) if len(parts) == 2 else parts[1]
    return None if name in ("__init__", "index") else name


def prefix_match(prefix: str, rel: str) -> bool:
    prefix = prefix.rstrip("/")
    bare = strip_ext(rel)
    return rel == prefix or bare == prefix or rel.startswith(prefix + "/") or bare.startswith(prefix + "/")


def list_files(cfg: Cfg) -> list[str]:
    out = []
    if not cfg.src.is_dir():
        raise LayoutError(f"kaynak kökü yok: {cfg.src}")
    for dirpath, dirnames, filenames in os.walk(cfg.src):
        dirnames[:] = sorted(d for d in dirnames if d not in ("node_modules", ".git", "__pycache__", ".venv"))
        for name in sorted(filenames):
            if not name.endswith(cfg.exts) or (cfg.ts and name.endswith(".d.ts")):
                continue
            rel = Path(dirpath, name).relative_to(cfg.src).as_posix()
            if not cfg.mapped:
                alt = logical_rel(rel)
                door = alt.split("/")[1] if alt != rel else ""
                if door and not (cfg.src / "interface" / door).exists():
                    rel = alt
            if not any(glob_match(g, rel) for g in cfg.core.get("ignore") or []):
                out.append(rel)
    if cfg.mapped:  # araçlar mantıksal yollarla çalışır; okuma cfg.real ile gerçek dosyaya gider
        out, cfg.clashes = cfg.view.bind(out)
    return out


Violation = tuple[str, str, str]  # (kural, yol, ileti)


# ── A: yerleşim ve adlar ─────────────────────────────────────────────────────────────────────
CONTRACT_DIR = "arch/contracts"


def rules_engine():
    """Yerleşim, import ve içerik kuralları (scripts/rules.py cephesi)."""
    return _bind_engine("rules")


def name_violations(cfg: Cfg, rel: str) -> list[Violation]:
    return rules_engine().name_violations(cfg, rel)


def placement_violations(cfg: Cfg, rels: list[str], whole: bool = True) -> list[Violation]:
    return rules_engine().placement_violations(cfg, rels, whole)


def exact_exists(path: Path) -> bool:
    return rules_engine().exact_exists(path)


def py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    return rules_engine().py_imports(cfg, rel, text)


def ts_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    return rules_engine().ts_imports(cfg, rel, text)


def excepted(cfg: Cfg, rel: str, target: str) -> bool:
    return rules_engine().excepted(cfg, rel, target)


def import_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().import_violations(cfg, files)


def migration_root(cfg: Cfg) -> str | None:
    return rules_engine().migration_root(cfg)


def alembic_ini(cfg: Cfg) -> Path | None:
    return rules_engine().alembic_ini(cfg)


def walk_own(project: Path):
    return rules_engine().walk_own(project)


def app_home(cfg: Cfg) -> Path:
    return rules_engine().app_home(cfg)


def alembic_ini_text(cfg: Cfg, home: Path) -> str:
    return rules_engine().alembic_ini_text(cfg, home)


def inner_migration_dirs(cfg: Cfg) -> list[Path]:
    return rules_engine().inner_migration_dirs(cfg)


def outside_migrations(cfg: Cfg) -> dict[str, str]:
    return rules_engine().outside_migrations(cfg)


def tenancy(project: Path) -> tuple[str | None, str | None]:
    return rules_engine().tenancy(project)


def migration_warnings(files: dict[str, str], outside: dict[str, str] | None = None, tenancy_choice: str | None = None, roles: bool = False) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().migration_warnings(files, outside, tenancy_choice, roles)


def core_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().core_warnings(cfg, files)


def except_violations(files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().except_violations(files)


def except_warnings(files: dict[str, str]) -> list[Violation]:
    return rules_engine().except_warnings(files)


def password_violations(files: dict[str, str]) -> list[Violation]:
    return rules_engine().password_violations(files)


def sql_concat_violations(files: dict[str, str]) -> list[Violation]:
    return rules_engine().sql_concat_violations(files)


def sensitive_lib_contract_errors(cfg: 'Cfg', files: dict[str, str]) -> list[Violation]:
    return rules_engine().sensitive_lib_contract_errors(cfg, files)


def api_schema_violations(files: dict[str, str]) -> list[Violation]:
    return rules_engine().api_schema_violations(files)


def git_toplevel(path: Path) -> Path | None:
    return rules_engine().git_toplevel(path)


def contract_rules(project: Path) -> tuple[dict[str, object], set[str], list[str]]:
    return rules_engine().contract_rules(project)


def contract_binding_problems(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().contract_binding_problems(cfg, files)


def production_gate_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().production_gate_warnings(cfg, files)


def debug_gate_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().debug_gate_warnings(cfg, files)


def process_secret_warnings(cfg: Cfg, secrets: list[str]) -> list[Violation]:
    return rules_engine().process_secret_warnings(cfg, secrets)


def client_roles(cfg: Cfg) -> dict[str, str]:
    return rules_engine().client_roles(cfg)


def is_client(layer: str, kind: str | None, name: str) -> bool:
    return rules_engine().is_client(layer, kind, name)


def client_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().client_warnings(cfg, files)


def engine_warnings(files: dict[str, str], any_path: bool = False) -> list[Violation]:
    return rules_engine().engine_warnings(files, any_path)


def code_only(text: str) -> str:
    return rules_engine().code_only(text)


def content_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().content_violations(cfg, files)


def contract_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().contract_violations(cfg, files)


def lib_violations(cfg: Cfg, idx) -> tuple[list[Violation], list[Violation]]:
    return rules_engine().lib_violations(cfg, idx)


def package_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().package_violations(cfg, files)


def docstring_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    return rules_engine().docstring_violations(cfg, files)


def ts_docstring_violations(files: dict[str, str]) -> list[Violation]:
    return rules_engine().ts_docstring_violations(files)


def derive_openapi(files: dict[str, str]) -> dict:
    return _load("openapi").derive_openapi(files, archmap(), rules_engine().CONTRACT_BIND)


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def check_engine():
    """Check, baseline ve yol denetimi (scripts/check.py)."""
    return _bind_engine("check")


def norm(v: Violation) -> Violation:
    return check_engine().norm(v)


def raw_check(project: Path) -> tuple[Cfg, list[Violation], list[Violation]]:
    return check_engine().raw_check(project)


def test_tree_warnings(cfg: Cfg) -> list[Violation]:
    return check_engine().test_tree_warnings(cfg)


def main_checkout(cfg: Cfg) -> Path | None:
    return check_engine().main_checkout(cfg)


def work_worktree(cfg: Cfg) -> bool:
    return check_engine().work_worktree(cfg)


def main_tests_run(cfg: Cfg) -> str | None:
    return check_engine().main_tests_run(cfg)


def main_baseline(cfg: Cfg) -> set[Violation]:
    return check_engine().main_baseline(cfg)


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    eng = check_engine()
    out = eng.check(project)
    check.hidden = getattr(eng.check, "hidden", 0)
    check.deploy_codes = getattr(eng.check, "deploy_codes", set())
    check.sy_source = getattr(eng.check, "sy_source", False)
    return out


def baseline(project: Path, accept_growth: bool) -> str:
    return check_engine().baseline(project, accept_growth)


def baseline_list(project: Path, details: bool = False) -> list[str]:
    return check_engine().baseline_list(project, details)


def path_problems(project: Path, abs_path: Path) -> list[str]:
    return check_engine().path_problems(project, abs_path)


# ── Scaffold ─────────────────────────────────────────────────────────────────────────────────
PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"


def scaffold_engine():
    """İskelet, init ve sahiplik taslağı (scripts/scaffold.py)."""
    return _bind_engine("scaffold")


def camel(name: str) -> str:
    return scaffold_engine().camel(name)


def templates(cfg: Cfg, layer: str, kind: str, name: str, traits: tuple[str, ...] = ()) -> dict[str, str]:
    return scaffold_engine().templates(cfg, layer, kind, name, traits)


def unplanned_text(cfg: Cfg, layer: str, name: str) -> str | None:
    return scaffold_engine().unplanned_text(cfg, layer, name)


def unplan(cfg: Cfg, layer: str, name: str) -> bool:
    return scaffold_engine().unplan(cfg, layer, name)


def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    return scaffold_engine().register(cfg, layer, name, position)


def test_command(project: Path, src: str | None = None) -> str:
    return scaffold_engine().test_command(project, src)


def check_test_command(cfg: "Cfg", template: str) -> None:
    scaffold_engine().check_test_command(cfg, template)


def ownership_draft(project: Path) -> tuple[str, list[str], str]:
    return scaffold_engine().ownership_draft(project)


def declared_apps(project: Path) -> list[str]:
    return scaffold_engine().declared_apps(project)


def local_app_dir(spec) -> str:
    return scaffold_engine().local_app_dir(spec)


def app_scopes(project: Path) -> dict[str, str]:
    return scaffold_engine().app_scopes(project)


def fill_gates(project: Path) -> list[str]:
    return scaffold_engine().fill_gates(project)


def write_ownership(project: Path) -> list[str]:
    return scaffold_engine().write_ownership(project)


def surface_home(cfg: Cfg, layer: str, name: str) -> Path:
    return scaffold_engine().surface_home(cfg, layer, name)


def scaffold(project: Path, layer: str, name: str, kind: str, position: str, purpose: str | None = None,
             traits: tuple[str, ...] = ()) -> list[str]:
    return scaffold_engine().scaffold(project, layer, name, kind, position, purpose, traits)


def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    return scaffold_engine().init(project, std, profile, root)


def apps_engine():
    """Uygulama kökü, plan klasörü ve koddan bildirim (scripts/apps.py)."""
    return _bind_engine("apps")


def app_standard(app: Path) -> str:
    return apps_engine().app_standard(app)


def mapped_apps(project: Path) -> list[Path]:
    return apps_engine().mapped_apps(project)


def plan_root(project: Path) -> Path:
    return apps_engine().plan_root(project)


def product_check(project: Path) -> tuple[list[Violation], list[Violation]]:
    return apps_engine().product_check(project)


def plan_choice(project: Path) -> list[str]:
    return apps_engine().plan_choice(project)


def plan_choice_problem(project: Path) -> str | None:
    return apps_engine().plan_choice_problem(project)


def app_roots(project: Path) -> list[Path]:
    return apps_engine().app_roots(project)


def resolve_app(project: Path, cwd: Path, name: str | None = None, apps: list[Path] | None = None) -> Path:
    return apps_engine().resolve_app(project, cwd, name, apps)


def app_folder(root: str | None) -> str:
    return apps_engine().app_folder(root)


def repo_path(cfg: Cfg, path: str) -> str:
    return apps_engine().repo_path(cfg, path)


def existing_code(src_root: Path, exts=(".py", ".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")) -> list[str]:
    return apps_engine().existing_code(src_root, exts)


def arch_skeleton(project: Path, cfg: Cfg) -> list[str]:
    return apps_engine().arch_skeleton(project, cfg)


def discover(project: Path, root: str | None) -> list[str]:
    return apps_engine().discover(project, root)



# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
DEFER_ENV = "NIGHTSHIFT_DEFER"


def verify_engine():
    """Verify, iş kapısı ve kod komutları (scripts/verify.py)."""
    return _bind_engine("verify")


def gate_defer() -> dict[str, str]:
    return verify_engine().gate_defer()


def defer_owner(ident: str, label: str, defer: dict[str, str]) -> str | None:
    return verify_engine().defer_owner(ident, label, defer)


def deferred_flow(path: str, defer: dict[str, str]) -> str | None:
    return verify_engine().deferred_flow(path, defer)


def was_before(ident: str, label: str, detail: str, old: set[tuple[str, str, str]]) -> bool:
    return verify_engine().was_before(ident, label, detail, old)


def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None, strict: bool = False, need: str | None = None) -> tuple[list[str], list[str]]:
    return verify_engine().job_gate(project, flows, base, defer, strict, need)


def surface_breaks(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    return verify_engine().surface_breaks(cfg, proj, am, base, files)


def untested_surface(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    return verify_engine().untested_surface(cfg, proj, am, base, files)


def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    return verify_engine().ui_gate(cfg, flows, base)


def ui_command(cfg: Cfg, args) -> int:
    return verify_engine().ui_command(cfg, args)


def code_command(project: Path, args) -> int:
    return verify_engine().code_command(project, args)


def env_hint(project: Path, hosts: list[str]) -> list[str]:
    return verify_engine().env_hint(project, hosts)


def sync_flow(project: Path, ident: str) -> list[str]:
    return verify_engine().sync_flow(project, ident)


def flow_diff(project: Path, base: str) -> tuple[list[str], bool]:
    return verify_engine().flow_diff(project, base)


# ── Dağıtım ──────────────────────────────────────────────────────────────────────────────────
def deploy_engine():
    """Dağıtım raporu ve iskelet (scripts/deploy.py)."""
    return _bind_engine("deploy")


def deploy_report(project: Path) -> list[str]:
    return deploy_engine().deploy_report(project)


def deploy_init(project: Path, scenario: str, envs: list[str], edge: list[str] | None, monitoring: bool | None,
                apps: list[str] | None, dry: bool) -> list[str]:
    return deploy_engine().deploy_init(project, scenario, envs, edge, monitoring, apps, dry)


def deploy_detect(project: Path) -> tuple[list[str], bool]:
    return deploy_engine().deploy_detect(project)


def scenario_notes(project: Path, before, spec, planned: list[tuple[str, str]]) -> list[str]:
    return deploy_engine().scenario_notes(project, before, spec, planned)


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────
def cli_engine():
    """Komut satırı (scripts/cli.py)."""
    return _bind_engine("cli")


def feature_view(root: Path, name: str) -> list[str]:
    return cli_engine().feature_view(root, name)


def main(argv: list[str], project: Path) -> int:
    return cli_engine().main(argv, project)



if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
