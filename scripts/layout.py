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


def _hostbind():
    name = "nightshift_hostbind"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    path = Path(__file__).resolve().parent / "hostbind.py"
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


_HB = _hostbind()


def _load(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _MODULES:
        _MODULES[name] = _HB.load_module(PKG / "scripts" / f"{name}.py", f"nightshift_{name}")
    return _MODULES[name]


_HOST = _HB.LiveHost(globals(), writable=True, dunder=True)


def layout_host():
    """Bu layout modülü; testler sys.modules'e koymadan yüklediği için canlı konak."""
    host = sys.modules.get(__name__)
    return host if host is not None else _HOST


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


# ── Mutasyon (etkinlik seviyesi, D5) ──────────────────────────────────────────────────────────


def system():
    """Kök mimari (arch/system.yaml): dış kaynaklar ve dağıtım senaryosunun tek yeri."""
    return _load("system")


def data_engine():
    """Veri, kaynak ve karar yardımcıları (scripts/data.py)."""
    return _bind_engine("data")


def migrate_engine():
    """Taşıma (scripts/migrate.py)."""
    return _bind_engine("migrate")


RUNTIME = "arch/runtime.yaml"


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


def derive_openapi(files: dict[str, str]) -> dict:
    return _load("openapi").derive_openapi(files, archmap(), rules_engine().CONTRACT_BIND)


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def check_engine():
    """Check, baseline ve yol denetimi (scripts/check.py)."""
    return _bind_engine("check")


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    eng = check_engine()
    out = eng.check(project)
    check.hidden = getattr(eng.check, "hidden", 0)
    check.deploy_codes = getattr(eng.check, "deploy_codes", set())
    check.sy_source = getattr(eng.check, "sy_source", False)
    return out


# ── Scaffold ─────────────────────────────────────────────────────────────────────────────────
PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"
FLOWS_TEMPLATE = """\
# Bu feature'ın akışları (niyet). Kod yazılmadan önce doldurulur; nightshift layout verify kodla karşılaştırır.
# Feature başına tek klasör; dosya adı koddaki alt paketi izler: düz feature arch/flows/<feature>/<feature>.yaml,
# alt paket <feature>/<kavram>/ ise <kavram>.yaml, iç içe <feature>/<kavram>/<alt>/ ise <kavram>.<alt>.yaml (alt klasör yok).
# Bir dosyada en çok 12 akış. Kimlik = feature.dosya adı.ad (ör. billing.catalog.admin.create_plan ->
# arch/flows/billing/catalog.admin.yaml#create_plan). Ad noktasızdır. Okumak için: nightshift layout flow <kimlik>.
# <ad>:
#   entry: POST /yol              # ya da: cli <ad> | job <ad> | schedule <ad> | ws <ad>
#   service: Sınıf.metot
#   steps:                        # sırayla; uses: infra|lib|features/<paket>[:veri]
#     - {do: "e-postayı ara", uses: "infra/store:users"}
#   outcomes:                     # ok zorunlu; diğer dallar error kodu ya da (sessiz dal) returns taşır; her dalın testi var
#     ok:     {returns: Out, writes: [users], test: test_x_ok}
#     taken:  {error: email_taken, test: test_x_taken}
"""
RLS_TEMPLATE = (STANDARDS / "backend" / "profiles" / "sql" / "rls.py").read_text(encoding="utf-8")
SENSITIVE = re.compile(r"(auth|identity|session|permission|role|tenant|billing|payment|subscription|invoice|"
                       r"user|account|admin|secret|token|crypt|password|credential)", re.I)
DATA_PKGS = {"store", "database", "db", "storage"}
TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("features", "identity"),
                              ("lib", "engine"), ("lib", "pure"), ("lib", "credentials"), ("lib", "passwords"),
                              ("infra", "client"), ("infra", "store"), ("infra", "database"), ("infra", "telemetry"),
                              ("interface", "surface")]}


def camel(name: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_-]", name))


def sctpl_engine():
    """İskelet şablonları (scripts/sctpl.py)."""
    return _bind_engine("sctpl")


def scown_engine():
    """İskelet sahipliği (scripts/scown.py)."""
    return _bind_engine("scown")


def scinit_engine():
    """Scaffold ve init (scripts/scinit.py)."""
    return _bind_engine("scinit")


def apps_engine():
    """Uygulama kökü, plan klasörü ve koddan bildirim (scripts/apps.py)."""
    return _bind_engine("apps")


# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
DEFER_ENV = "NIGHTSHIFT_DEFER"
MARK = {True: "✓", False: "✗", None: "?"}


def vgate_engine():
    """İş kapısı (scripts/vgate.py)."""
    return _bind_engine("vgate")


def vsurf_engine():
    """Yüzey kapısı (scripts/vsurf.py)."""
    return _bind_engine("vsurf")


def vcode_engine():
    """Kod komutları (scripts/vcode.py)."""
    return _bind_engine("vcode")


# ── Dağıtım ──────────────────────────────────────────────────────────────────────────────────
def deploy_engine():
    """Dağıtım raporu ve iskelet (scripts/deploy.py)."""
    return _bind_engine("deploy")


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────
def cli_engine():
    """Komut satırı (scripts/cli.py)."""
    return _bind_engine("cli")


def _take_engine(loader, *attrs):
    mod = loader()
    g = globals()
    for attr in attrs:
        g[attr] = getattr(mod, attr)


def main(argv: list[str], project: Path) -> int:
    return cli_engine().main(argv, project)

_take_engine(reqs_engine, 'satisfies_map', 'fr_errors', 'requirement_problems', 'meaning_warnings', 'evidence', 'evidence_lines', 'reqs_summary')
_take_engine(mutate_engine, 'mutants', 'changed_lines', 'restore_mutation', 'mutate', 'mutate_lines')
_take_engine(data_engine, 'deploy_source', 'resource_file', 'read_resources', 'resource_inputs', 'resource_warnings', 'runtime_processes', 'system_map_violations', 'system_map', 'infra_brief', 'plan_brief', 'data_gaps', 'draft_data', 'edit_list', 'resource_add', 'decision_problems', 'phase_due', 'code_models', 'migration_gap', 'alembic_check_missing', 'data_problems', 'data_diff', 'compose_services')
_take_engine(migrate_engine, 'migrate', 'surface_move', 'owns_move', 'apply_writes', 'migration_move', 'ini_get', 'ini_set')
_take_engine(rules_engine, 'name_violations', 'placement_violations', 'exact_exists', 'py_imports', 'ts_imports', 'excepted', 'import_violations', 'migration_root', 'alembic_ini', 'walk_own', 'app_home', 'alembic_ini_text', 'inner_migration_dirs', 'outside_migrations', 'tenancy', 'migration_warnings', 'core_warnings', 'except_violations', 'except_warnings', 'password_violations', 'sql_concat_violations', 'sensitive_lib_contract_errors', 'api_schema_violations', 'git_toplevel', 'contract_rules', 'contract_binding_problems', 'production_gate_warnings', 'debug_gate_warnings', 'process_secret_warnings', 'client_roles', 'is_client', 'client_warnings', 'engine_warnings', 'code_only', 'content_violations', 'contract_violations', 'lib_violations', 'package_violations', 'docstring_violations', 'ts_docstring_violations')
_take_engine(check_engine, 'norm', 'raw_check', 'test_tree_warnings', 'main_checkout', 'work_worktree', 'main_tests_run', 'main_baseline', 'baseline', 'baseline_list', 'path_problems')
_take_engine(sctpl_engine, 'templates')
_take_engine(scown_engine, 'unplanned_text', 'unplan', 'register', 'ownership_home', 'ownership_draft', 'declared_apps', 'local_app_dir', 'app_scopes', 'fill_gates', 'write_ownership', 'ensure_ownership', 'surface_home')
_take_engine(scinit_engine, 'test_command', 'check_test_command', 'scaffold', 'init')
_take_engine(apps_engine, 'app_standard', 'mapped_apps', 'plan_root', 'product_check', 'plan_choice', 'plan_choice_problem', 'app_roots', 'resolve_app', 'app_folder', 'repo_path', 'existing_code', 'arch_skeleton', 'discover')
_take_engine(vgate_engine, '_flow_problems_at', 'gate_defer', 'defer_owner', 'deferred_flow', 'was_before', 'job_gate')
_take_engine(vsurf_engine, 'surface_breaks', 'untested_surface', 'ui_gate', 'ui_command')
_take_engine(vcode_engine, 'code_command', 'env_hint', 'sync_flow', 'flow_diff')
_take_engine(deploy_engine, 'deploy_report', 'deploy_init', 'deploy_detect', 'scenario_notes')
_take_engine(cli_engine, 'feature_view')


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
