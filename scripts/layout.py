#!/usr/bin/env python3
"""crew layout: kapalı yerleşim ve katman denetçisi (backend ve frontend için tek motor).

Projenin kökündeki architecture.yaml + standards/<standart>/core.yaml (+ profil) okunur.
  check              yerleşim, ad ve import kurallarını denetler (hata varsa çıkış 1)
  scaffold K A       K katmanında A paketini doğru yerde ve doğru dosyalarla açar, envantere yazar
  init STANDART      architecture.yaml ve (varsa) çalışma zamanı dosyalarını kurar
Yalnız stdlib. Test: --self-test
"""
from __future__ import annotations

import argparse
import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"
MANIFEST = "architecture.yaml"


class LayoutError(Exception):
    pass


def load_crew():
    loader = importlib.machinery.SourceFileLoader("crew_lib", str(PKG / "bin" / "crew"))
    spec = importlib.util.spec_from_loader("crew_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


CREW = load_crew()
glob_match = CREW.glob_match


def read_yaml(path: Path) -> dict:
    try:
        return CREW.parse_yaml(path.read_text(encoding="utf-8")) or {}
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
        self.confine = {**(core.get("confine") or {}), **(profile.get("confine") or {}), **(manifest.get("confine") or {})}
        self.units = core.get("units") or {}
        self.shapes = {**unit_shapes(self.units), **(core.get("shapes") or {}), **(profile.get("shapes") or {})}
        self.forbid_paths = list(core.get("forbid_paths") or []) + list(profile.get("forbid_paths") or [])
        self.allow_files = list(manifest.get("allow_files") or [])
        self.exceptions = list(manifest.get("exceptions") or [])
        self.exts = tuple(core.get("exts") or [])
        self.ts = core.get("language") == "ts"
        self.parse_yaml = CREW.parse_yaml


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
        loader = importlib.machinery.SourceFileLoader("crew_archmap", str(PKG / "scripts" / "archmap.py"))
        spec = importlib.util.spec_from_loader("crew_archmap", loader)
        _ARCHMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHMAP)
    return _ARCHMAP


_UIMAP = None


def uimap():
    """Frontend sözleşme haritası (widget states.yaml <-> api.ts <-> backend akışları <-> testler)."""
    global _UIMAP
    if _UIMAP is None:
        loader = importlib.machinery.SourceFileLoader("crew_uimap", str(PKG / "scripts" / "uimap.py"))
        spec = importlib.util.spec_from_loader("crew_uimap", loader)
        _UIMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_UIMAP)
    return _UIMAP


def ui_project(cfg: "Cfg"):
    from types import SimpleNamespace
    lay = SimpleNamespace(load=load, list_files=list_files, archmap=archmap, LayoutError=LayoutError)
    return uimap().UiProject(lay, cfg)


def load(project: Path) -> Cfg:
    path = project / MANIFEST
    if not path.exists():
        raise LayoutError(f"{MANIFEST} yok ({project}); crew layout init <backend|frontend> ile kur")
    manifest = read_yaml(path)
    std = manifest.get("standard")
    if not std or not (STANDARDS / str(std) / "core.yaml").exists():
        raise LayoutError(f"{MANIFEST}: standard geçersiz: {std!r} (olanlar: {', '.join(sorted(p.name for p in STANDARDS.iterdir() if p.is_dir()))})")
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
    for layer in cfg.inventory:
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: inventory.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
    owns = manifest.get("owns") or {}
    if not isinstance(owns, dict):
        raise LayoutError(f"{MANIFEST}: owns 'feature: [veri, ...]' eşlemesi olmalı")
    seen: dict[str, str] = {}
    for feat, tables in owns.items():
        if feat != "shared" and feat not in cfg.inventory.get("features", []):
            raise LayoutError(f"{MANIFEST}: owns.{feat} envanterde yok")
        for tbl in tables or []:
            if tbl in seen:
                raise LayoutError(f"{MANIFEST}: '{tbl}' iki sahipli: {seen[tbl]} ve {feat} (tek sahip ya da shared)")
            seen[tbl] = feat
    tests = manifest.get("tests") or {}
    if not isinstance(tests, dict) or set(tests) - {"root", "groups", "mirror", "run"}:
        raise LayoutError(f"{MANIFEST}: tests yalnız root, groups, mirror, run alanlarını taşır")
    if tests.get("run") and "{ids}" not in str(tests["run"]):
        raise LayoutError(f"{MANIFEST}: tests.run komutu {{ids}} yer tutucusunu içermeli")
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


def pkg_of(rel: str) -> str | None:
    parts = rel.split("/")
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
            if not any(glob_match(g, rel) for g in cfg.core.get("ignore") or []):
                out.append(rel)
    return out


Violation = tuple[str, str, str]  # (kural, yol, ileti)


# ── A: yerleşim ve adlar ─────────────────────────────────────────────────────────────────────
def name_violations(cfg: Cfg, rel: str) -> list[Violation]:
    names = cfg.core.get("names") or {}
    parts = rel.split("/")
    out: list[Violation] = []
    for d in parts[:-1]:
        if d in (names.get("banned_dirs") or []):
            out.append(("A2", rel, f"yasak klasör adı '{d}': işini söyleyen bir ad ver"))
    stem = strip_ext(parts[-1])
    stem = stem[:-5] if stem.endswith(".test") else stem
    layer = layer_of(cfg, rel)
    if stem in (names.get("banned_files") or []) or stem in ((names.get("layer_banned_files") or {}).get(layer) or []):
        out.append(("A2", rel, f"yasak dosya adı '{stem}': torba ad"))
    for pat in names.get("banned_patterns") or []:
        if glob_match(pat, stem):
            out.append(("A2", rel, f"yasak ad kalıbı '{pat}': tek kavram, tek ad"))
    if stem in (names.get("category_files") or []) and not any(glob_match(g, rel) for g in names.get("category_exempt") or []):
        out.append(("A2", rel, f"dosya kategori adı taşıyamaz '{stem}': paket adı olabilir, dosya adı olamaz"))
    return out


def placement_violations(cfg: Cfg, rels: list[str], whole: bool = True) -> list[Violation]:
    out: list[Violation] = []
    files_spec = cfg.core.get("files") or {}
    root_files = cfg.core.get("root_files") or []
    for rel in rels:
        out += name_violations(cfg, rel)
        for pat in cfg.forbid_paths:
            if glob_match(pat, rel):
                out.append(("A4", rel, f"bu profilde yasak yol: {pat}"))
        if any(glob_match(g, rel) for g in cfg.allow_files):
            continue
        parts = rel.split("/")
        layer = layer_of(cfg, rel)
        if layer is None:
            if len(parts) == 1:
                if parts[0] not in root_files:
                    out.append(("A1", rel, f"kökte yalnız {', '.join(root_files)} olabilir"))
            else:
                out.append(("A1", rel, f"'{parts[0]}' bir katman değil (katmanlar: {', '.join(cfg.layers)})"))
            continue
        spec = cfg.layers[layer] or {}
        pkg = pkg_of(rel)
        if pkg is not None:
            if spec.get("inventory") and pkg not in cfg.inventory.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' envanterde yok: önce crew layout scaffold {layer} {pkg}, yapısal değişiklik insan onayı ister"))
            if spec.get("children") and pkg not in spec["children"]:
                out.append(("A1", rel, f"'{layer}/{pkg}' izinli değil (izinliler: {', '.join(spec['children'])})"))
        if layer in (cfg.core.get("packages") or []) and len(parts) == 2 and pkg is not None:
            out.append(("A3", rel, f"{layer} altında tek dosya olmaz, '{pkg}' bir paket (klasör) olmalı"))
        fs = files_spec.get(layer) or {}
        if len(parts) == 3 and fs.get("root"):
            if not any(glob_match(g, parts[2]) for g in fs["root"]):
                out.append(("A3", rel, f"{layer}/{pkg} kökünde bu dosya olmaz (izinliler: {', '.join(fs['root'])})"))
        elif len(parts) > 3:
            inner = "/".join(parts[2:])
            if fs.get("dirs") and parts[2] not in fs["dirs"]:
                out.append(("A3", rel, f"{layer}/{pkg} altında '{parts[2]}' klasörü olmaz (izinliler: {', '.join(fs['dirs'])})"))
            elif fs.get("sub") and not any(glob_match(g, parts[-1]) or glob_match(g, inner) for g in fs["sub"]):
                out.append(("A3", rel, f"alt pakette bu dosya olmaz (izinliler: {', '.join(fs['sub'])})"))
        for shape_dir, shape in cfg.shapes.items():
            if rel.startswith(shape_dir.rstrip("/") + "/"):
                sub = rel[len(shape_dir.rstrip("/")) + 1:]
                if not any(glob_match(g, sub) for g in shape.get("files") or []):
                    out.append(("A4", rel, f"{shape_dir} yalnız şunları taşır: {', '.join(shape.get('files') or [])}"))
    if not whole:
        return out
    present = set(rels)
    for layer, spec in cfg.layers.items():
        for pkg in cfg.inventory.get(layer, []) if (spec or {}).get("inventory") else []:
            if not any(r.startswith(f"{layer}/{pkg}/") or strip_ext(r) == f"{layer}/{pkg}" for r in rels):
                out.append(("A1", f"{layer}/{pkg}", "envanterde var ama klasör yok (uyarı)"))
        fs = (cfg.core.get("files") or {}).get(layer) or {}
        if fs.get("required"):
            pkgs = sorted({pkg_of(r) for r in rels if layer_of(cfg, r) == layer and pkg_of(r)})
            for pkg in pkgs:
                for need in fs["required"]:
                    if f"{layer}/{pkg}/{need}" not in present:
                        out.append(("A3", f"{layer}/{pkg}", f"zorunlu dosya yok: {need}"))
    for shape_dir, shape in cfg.shapes.items():
        if any(r.startswith(shape_dir.rstrip("/") + "/") for r in rels):
            for need in shape.get("required") or []:
                if f"{shape_dir.rstrip('/')}/{need}" not in present:
                    out.append(("A4", shape_dir, f"zorunlu dosya yok: {need}"))
    required = {**(cfg.core.get("require_inventory") or {}), **(cfg.profile.get("require_inventory") or {})}
    for layer, names in required.items():
        for n in names:
            if n not in cfg.inventory.get(layer, []):
                out.append(("A1", MANIFEST, f"inventory.{layer} içinde '{n}' olmalı (profil {cfg.manifest.get('profile')} ister)"))
    return out


# ── B: import kuralları ──────────────────────────────────────────────────────────────────────
def exact_exists(path: Path) -> bool:
    """Büyük/küçük harf duyarlı varlık (macOS dosya sistemi Entitlements ile entitlements'ı aynı sayar)."""
    return path.exists() and path.name in os.listdir(path.parent)


def py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    tree = ast.parse(text)
    here = strip_ext(rel).split("/")
    pkg_parts = here[:-1]
    out: list[tuple[str, str]] = []

    def absolute(mod: str) -> tuple[str, str]:
        parts = mod.split(".")
        return ("int", "/".join(parts[1:])) if parts[0] == cfg.pkgname else ("ext", parts[0])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [absolute(a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: max(len(pkg_parts) - (node.level - 1), 0)]
                kind, mod = "int", "/".join(base + (node.module.split(".") if node.module else []))
            else:
                kind, mod = absolute(node.module or "")
            if kind == "ext":
                out.append((kind, mod))
                continue
            subs = [f"{mod}/{a.name}".strip("/") for a in node.names if a.name != "*"]
            real = [s for s in subs if exact_exists(cfg.src / s) or exact_exists(cfg.src / (s + ".py"))]
            if len(real) < len(node.names) or not node.names:
                out.append((kind, mod))
            out += [("int", s) for s in real]
    return out


_TS_FROM = re.compile(r"""(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\sfrom\s+)?['"]([^'"]+)['"]""")
_TS_DYN = re.compile(r"""(?:import|require)\(\s*['"]([^'"]+)['"]\s*\)""")


def ts_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    specs = _TS_FROM.findall(text) + _TS_DYN.findall(text)
    out = []
    for spec in specs:
        if spec.startswith("@/"):
            path = spec[2:]
        elif spec.startswith("."):
            path = os.path.normpath(os.path.join(os.path.dirname(rel), spec)).replace(os.sep, "/")
            if path.startswith(".."):
                continue
        else:
            bits = spec.split("/")
            out.append(("ext", "/".join(bits[:2]) if spec.startswith("@") else bits[0]))
            continue
        path = re.sub(r"\.(tsx?|jsx?)$", "", path.split("?")[0])
        path = re.sub(r"/index$", "", path)
        out.append(("int", path))
    return out


def excepted(cfg: Cfg, rel: str, target: str) -> bool:
    return any(prefix_match(str(e["from"]), rel) and prefix_match(str(e["to"]), target) for e in cfg.exceptions)


def import_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    errors: list[Violation] = []
    warns: list[Violation] = []
    core = cfg.core
    ignore = core.get("import_ignore") or []
    isolated, ordered = core.get("isolated") or [], core.get("ordered") or []
    users: dict[tuple[str, str], set[str]] = {}
    for rel, text in files.items():
        if any(glob_match(g, rel) for g in ignore):
            continue
        s_layer, s_pkg = layer_of(cfg, rel), pkg_of(rel)
        if s_layer is None:
            continue
        try:
            found = ts_imports(cfg, rel, text) if cfg.ts else py_imports(cfg, rel, text)
        except SyntaxError as exc:
            errors.append(("B0", rel, f"ayrıştırılamadı: {exc.msg} (satır {exc.lineno})"))
            continue
        for kind, target in dict.fromkeys(found):
            if kind == "ext":
                allowed = cfg.confine.get(target)
                if allowed is not None and not any(prefix_match(p, rel) for p in allowed):
                    msg = f"'{target}' yalnız {', '.join(allowed)} içinde import edilir" if allowed else f"'{target}' bu standartta yasak"
                    errors.append(("B4", rel, msg))
                continue
            t_layer, t_pkg = layer_of(cfg, target), pkg_of(target)
            if t_layer is None:
                continue
            if (t_layer, t_pkg) != (s_layer, s_pkg) and t_pkg:
                users.setdefault((t_layer, t_pkg), set()).add(s_layer)
            if excepted(cfg, rel, target):
                continue
            if t_layer != s_layer:
                if t_layer not in ((cfg.layers[s_layer] or {}).get("imports") or []):
                    errors.append(("B1", rel, f"{s_layer} -> {t_layer} import edemez: {target}"))
                continue
            if t_pkg is None or t_pkg == s_pkg:
                continue
            kernel = (core.get("kernel") or {}).get(s_layer)
            if s_layer in isolated and kernel and t_pkg == kernel and s_pkg != kernel:
                continue  # yüzey çekirdeği kullanabilir
            if s_layer in isolated and kernel and s_pkg == kernel:
                errors.append(("B2", rel, f"çekirdek {kernel} yüzeyleri bilmez: {t_pkg} (birleştirme main.py'de)"))
                continue
            if s_layer in isolated:
                errors.append(("B2", rel, f"{s_layer} paketleri birbirini import etmez: {s_pkg} -> {t_pkg}"))
            elif s_layer in ordered:
                inv = cfg.inventory.get(s_layer, [])
                if s_pkg in inv and t_pkg in inv:
                    if inv.index(t_pkg) < inv.index(s_pkg):
                        errors.append(("B3", rel, f"{s_pkg} solundaki {t_pkg}'i import edemez (envanter sırası)"))
                    elif target.count("/") > 1:
                        errors.append(("B3", rel, f"{t_pkg} yalnız paket kökünden import edilir: {target}"))
    present = {layer_of(cfg, r) for r in files}
    for layer, allowed_layers in (core.get("needs_user") or {}).items():
        if not any(l in present for l in allowed_layers if l != layer):
            continue  # kullanıcı katmanı henüz yok: kural erken
        for pkg in sorted({pkg_of(r) for r in files if layer_of(cfg, r) == layer and pkg_of(r)}):
            got = users.get((layer, pkg), set())
            if not got:
                warns.append(("B5", f"{layer}/{pkg}", "kullanıcısı yok (silinebilir mi?)"))
            elif not got & set(allowed_layers):
                errors.append(("B5", f"{layer}/{pkg}", f"yalnız {', '.join(sorted(got))} kullanıyor; yeri o katman olmalı ya da {'/'.join(allowed_layers)} kullanmalı"))
    return errors, warns


def content_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    out: list[Violation] = []
    for rule in [*(cfg.core.get("content") or []), *thin_rules(cfg)]:
        for rel, text in files.items():
            if not glob_match(rule["glob"], rel):
                continue
            if rule.get("require") and not re.search(rule["require"], text):
                out.append(("C1", rel, rule["why"]))
            if rule.get("forbid") and re.search(rule["forbid"], text):
                out.append(("C1", rel, rule["why"]))
    return out


def package_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """Paket __init__.py: ilk satır amaç, __all__ dışa açık yüzey (çapa bunları okur)."""
    rule = cfg.core.get("package_init") or {}
    out: list[Violation] = []
    for rel, text in files.items():
        parts = rel.split("/")
        if len(parts) != 3 or parts[2] != "__init__.py" or parts[0] not in (rule.get("layers") or []):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            out.append(("D0", rel, f"sözdizimi hatası: {exc.msg}"))
            continue
        doc = (ast.get_docstring(tree) or "").strip()
        if rule.get("docstring") and (not doc or doc.startswith("<amaç")):
            out.append(("D1", rel, "paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)"))
        if rule.get("all") and not any(
                isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
                    isinstance(x, ast.Name) and x.id == "__all__" for x in (n.targets if isinstance(n, ast.Assign) else [n.target]))
                for n in tree.body):
            out.append(("D2", rel, "dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)"))
    return out


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def norm(v: Violation) -> Violation:
    """Taban listesi anahtarı: satır numaraları kaymasın diye atılır."""
    return (v[0], v[1], re.sub(r":\d+\b", "", v[2]))


def raw_check(project: Path) -> tuple[Cfg, list[Violation], list[Violation]]:
    cfg = load(project)
    rels = list_files(cfg)
    placement = placement_violations(cfg, rels)
    warns = [v for v in placement if v[2].endswith("(uyarı)")]
    errors = [v for v in placement if v not in warns]
    files = {r: (cfg.src / r).read_text(encoding="utf-8", errors="replace") for r in rels}
    e2, w2 = import_violations(cfg, files)
    errors += e2 + content_violations(cfg, files)
    if cfg.ts:
        ui = ui_project(cfg)
        errors += ui.violations()
        warns = warns + ui.warnings()
    else:
        errors += package_violations(cfg, files) + unit_violations(cfg, files)
        am = archmap()
        proj = am.Project(cfg, rels)
        errors += proj.contradictions() + am.owns_violations(cfg, proj.idx)
    return cfg, errors, warns + w2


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


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Taban listesindeki (bilinen, eski) ihlaller düşülür; yenileri hata."""
    cfg, errors, warns = raw_check(project)
    if cfg.ts:
        return errors, warns
    warns += test_tree_warnings(cfg)
    base = archmap().load_baseline(cfg)
    if base:
        now = {norm(e) for e in errors}
        errors = [e for e in errors if norm(e) not in base]
        gone = len(base - now)
        if gone:
            warns.append(("BL", archmap().BASELINE, f"{gone} eski ihlal düzelmiş: crew layout baseline ile listeyi küçült (uyarı)"))
    return errors, warns


def baseline(project: Path, accept_growth: bool) -> str:
    cfg, errors, _ = raw_check(project)
    if cfg.ts:
        raise LayoutError("taban listesi yalnız backend için")
    am = archmap()
    old = am.load_baseline(cfg)
    now = {norm(e) for e in errors}
    grown = now - old
    if old and grown and not accept_growth:
        raise LayoutError(f"taban listesi yalnız küçülür; {len(grown)} yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth")
    path = am.write_baseline(cfg, sorted(now))
    return f"{path.relative_to(cfg.project)}: {len(now)} ihlal (önce {len(old)})"


def path_problems(project: Path, abs_path: Path) -> list[str]:
    """Tek bir (henüz var olmayabilen) dosya yolunun yerleşim ve ad kuralları; guard_scope kullanır."""
    cfg = load(project)
    try:
        rel = abs_path.relative_to(cfg.src).as_posix()
    except ValueError:
        return []
    if not rel.endswith(cfg.exts):
        return []
    return [f"[{r}] {m}" for r, _, m in placement_violations(cfg, [rel], whole=False)]


# ── Scaffold ─────────────────────────────────────────────────────────────────────────────────
def camel(name: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_-]", name))


PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
FLOWS_TEMPLATE = """\
# Bu feature'ın akışları (niyet). Kod yazılmadan önce doldurulur; crew layout verify kodla karşılaştırır.
# <akış>:
#   entry: POST /yol              # ya da: cli <ad> | job <ad> | schedule <ad> | ws <ad>
#   service: Sınıf.metot
#   steps:                        # sırayla; uses: infra|lib|features/<paket>[:veri]
#     - {do: "e-postayı ara", uses: "infra/store:users"}
#   outcomes:                     # ok zorunlu; diğer dallar error kodu ya da (sessiz dal) returns taşır; her dalın testi var
#     ok:     {returns: Out, writes: [users], test: test_x_ok}
#     taken:  {error: email_taken, test: test_x_taken}
"""


def templates(cfg: Cfg, layer: str, kind: str, name: str) -> dict[str, str]:
    N, C = name, camel(name)
    if cfg.std == "backend" and layer == "interface":  # yüzey adları kapalı; şablon standards/backend/surfaces/<ad>/
        base = STANDARDS / "backend" / "surfaces" / name
        if not base.is_dir():
            raise LayoutError(f"yüzey yok: {name} (olanlar: {', '.join(sorted(d.name for d in base.parent.iterdir() if d.is_dir()))})")
        return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8")
                for f in sorted(base.rglob("*.py")) if "__pycache__" not in f.parts}
    if cfg.std == "backend":
        table = {
            ("features", "flat"): {
                "__init__.py": f'"""{PURPOSE}"""\nfrom .service import {C}Service\n\n__all__ = ["{C}Service"]\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    not_found = \"{N}_not_found\"\n",
                "schema.py": f"from pydantic import BaseModel\n\n\nclass {C}Out(BaseModel):\n    id: str\n",
                "service.py": f"class {C}Service:\n    \"\"\"Akış: yükle, karar ver, kaydet. Tek servis sınıfı.\"\"\"\n",
                "flows.yaml": FLOWS_TEMPLATE,
            },
            ("features", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\n__all__: list[str] = []\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    unavailable = \"{N}_unavailable\"\n",
                "wiring.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Deps:\n    \"\"\"Süreç ömürlü istemciler (bootstrap kurar).\"\"\"\n",
                "adapters.py": "# Motor portlarının gerçek uygulamaları\n",
                f"{N}/__init__.py": "",
                f"{N}/service.py": f"class {C}Service:\n    \"\"\"kilit, UoW-1 yükle, motor, UoW-2 kaydet: akış bu metotta görünür.\"\"\"\n",
                f"{N}/schema.py": "from pydantic import BaseModel\n",
            },
            ("lib", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\nfrom .engine import {C}Engine\n\n__all__ = ["{C}Engine"]\n',
                "engine.py": f"class {C}Engine:\n    \"\"\"Cephe: feature'ın kurduğu tek sınıf.\"\"\"\n",
                "ports.py": "from typing import Protocol\n\n# Yalnız çalışmanın ortasında gereken veri ya da yan etki için\n",
                "config.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Config:\n    pass\n",
                "types.py": "from pydantic import BaseModel\n",
                "testing.py": "# Port test çiftleri\n",
            },
            ("lib", "pure"): {
                "__init__.py": f'"""{PURPOSE} (saf kurallar, I/O yok)"""\n__all__: list[str] = []\n',
                "types.py": "from pydantic import BaseModel\n",
            },
            ("infra", "client"): {
                "__init__.py": f'"""{PURPOSE}"""\nfrom .client import {C}Client\n\n__all__ = ["{C}Client"]\n',
                "client.py": f"class {C}Client:\n    \"\"\"İş kuralı yok: yalnız dış sisteme açılan istemci.\"\"\"\n",
            },
            ("infra", "store"): {
                "__init__.py": '"""Tek belge deposu: bağlantı, indeks kaydı, kiracı tabanı."""\nfrom .client import StoreClient\nfrom .tenant import TenantRepo\n\n__all__ = ["StoreClient", "TenantRepo"]\n',
                "client.py": "class StoreClient:\n    \"\"\"Veritabanı bağlantısı; iş kuralı yok.\"\"\"\n",
                "indexes.py": "# Bütün indeksler burada tek kayıttır (göç yerine)\nINDEXES: dict[str, list[dict]] = {}\n",
                "tenant.py": "class TenantRepo:\n    \"\"\"Her sorguya kiracı anahtarını zorlayan taban sınıf.\"\"\"\n",
                "collections/__init__.py": "",
                "repos/__init__.py": "",
            },
        }
    else:
        table = {
            ("widgets", "widget"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "View.tsx": f"export default function {C}(props: Record<string, unknown>) {{\n  return <section data-widget=\"{N}\" {{...props}} />\n}}\n",
            },
            ("widgets", "data"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "api.ts": "// Bu widget'ın backend çağrıları; yalnız shared/api yardımcıları. Her çağrı states.yaml calls'ta bildirilir.\nimport { get } from '@/shared/api'\n\nexport const load = () => get<unknown>('/TODO')\n",
                "labels.ts": "// Kullanıcıya görünen metinler; hata kodları anahtar olarak burada karşılanır.\nexport const labels: Record<string, string> = {\n  error: 'Bir şeyler ters gitti',\n}\n",
                "states.yaml": (
                    "# Widget sözleşmesi: çağırdığı uçlar, gösterdiği hâller, karşıladığı hata kodları. Her madde bir teste bağlı.\n"
                    "calls:\n"
                    "  load:\n"
                    "    endpoint: GET /TODO        # backend akışının entry'si (crew layout anchor backend'de görünür)\n"
                    "    errors: {}                 # backend bu uç için kod bildiriyorsa: <kod>: {label: <labels.ts anahtarı>, test: \"<test başlığı>\"}\n"
                    "states:\n"
                    "  loading: {test: TODO}\n"
                    "  ok:      {test: TODO}\n"
                    "  error:   {test: TODO}\n"),
                "View.tsx": f"import {{ useLoad }} from '@/shared/hooks/useLoad'\nimport {{ errorText }} from '@/shared/api'\nimport {{ load }} from './api'\nimport {{ labels }} from './labels'\n\nexport default function {C}() {{\n  const res = useLoad(load, [])\n  if (res.state === 'loading') return <section data-widget=\"{N}\" aria-busy=\"true\" />\n  if (res.state === 'error') return <section data-widget=\"{N}\" role=\"alert\">{{errorText(res.error, labels)}}</section>\n  return <section data-widget=\"{N}\">{{JSON.stringify(res.data)}}</section>\n}}\n",
            },
            ("templates", "template"): {
                "meta.ts": "import { defineTemplate } from '@/shared/page'\n\nexport default defineTemplate({ slots: ['main'] })\n",
                "Template.tsx": f"import type {{ ReactNode }} from 'react'\n\nexport default function {C}({{ slots }}: {{ slots: Record<string, ReactNode> }}) {{\n  return <main>{{slots.main}}</main>\n}}\n",
            },
            ("pages", "page"): {
                "page.ts": f"import {{ definePage }} from '@/shared/page'\n\nexport default definePage({{\n  route: '/{N}',\n  template: 'app-shell',\n  slots: {{ main: [] }},\n}})\n",
            },
        }
    kinds = {k: v for (la, k), v in table.items() if la == layer}
    if not kinds:
        raise LayoutError(f"{layer} katmanında scaffold yok (olanlar: {', '.join(sorted({la for la, _ in table}))})")
    kind = kind or next(iter(kinds))
    if kind not in kinds:
        raise LayoutError(f"{layer} için tür geçersiz: {kind} (olanlar: {', '.join(kinds)})")
    return kinds[kind]


def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    path = cfg.project / MANIFEST
    text = path.read_text(encoding="utf-8")
    pat = re.compile(rf"(?m)^(\s+{re.escape(layer)}:\s*)\[(.*)\](\s*(?:#.*)?)$")
    m = pat.search(text)
    if not m:
        raise LayoutError(f"{MANIFEST} içinde 'inventory.{layer}: [...]' satırı bulunamadı; adı elle ekle")
    items = [i.strip() for i in m.group(2).split(",") if i.strip()]
    if name in items:
        return False
    items = [name, *items] if position == "first" else [*items, name]
    path.write_text(text[: m.start()] + f"{m.group(1)}[{', '.join(items)}]{m.group(3)}" + text[m.end():], encoding="utf-8")
    return True


def scaffold(project: Path, layer: str, name: str, kind: str, position: str) -> list[str]:
    cfg = load(project)
    spec = cfg.layers.get(layer)
    if spec is None:
        raise LayoutError(f"katman yok: {layer} (katmanlar: {', '.join(cfg.layers)})")
    pattern = r"[a-z][a-z0-9-]*" if cfg.ts else r"[a-z][a-z0-9_]*"
    if not re.fullmatch(pattern, name):
        raise LayoutError(f"ad geçersiz: {name!r} (kalıp {pattern})")
    bad = name_violations(cfg, f"{layer}/{name}{cfg.exts[0]}") + name_violations(cfg, f"{layer}/{name}/__init__{cfg.exts[0]}")
    if bad:
        raise LayoutError(f"'{name}' yasak ad: {bad[0][2]}")
    target = cfg.src / layer / name
    if target.exists():
        raise LayoutError(f"zaten var: {target.relative_to(project)}")
    files = templates(cfg, layer, kind, name)
    if layer not in (cfg.core.get("ordered") or []):
        position = "last"  # sırasız katmanda ekleme sırası korunur
    changed = register(cfg, layer, name, position) if spec.get("inventory") else False
    made = []
    for rel, body in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")
        made.append(out.relative_to(project).as_posix())
    if changed:
        made.append(f"{MANIFEST} (envanter güncellendi: yapısal değişiklik, insan onayı ister)")
    return made


def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    base = STANDARDS / std
    if not (base / "core.yaml").exists():
        raise LayoutError(f"standart yok: {std}")
    dest = project / MANIFEST
    if dest.exists():
        raise LayoutError(f"{MANIFEST} zaten var")
    text = (base / "template" / MANIFEST).read_text(encoding="utf-8")
    if profile:
        text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
    if root:
        text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    dest.write_text(text, encoding="utf-8")
    made = [MANIFEST]
    src_root = project / (root or read_yaml(dest)["root"])
    runtime = base / "template" / "src"
    if runtime.is_dir():
        for f in sorted(p for p in runtime.rglob("*") if p.is_file()):
            out = src_root / f.relative_to(runtime)
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
                made.append(out.relative_to(project).as_posix())
    cfg = load(project)
    if std == "backend":  # envanterin varsayılan paketleri de açılır; check boş projede temiz başlar
        defaults = {("infra", "store"): "store", ("infra", "database"): None}
        for layer, names in cfg.inventory.items():
            for name in names:
                target = cfg.src / layer / name
                if target.exists():
                    continue
                kinds = {k for (la, k) in TEMPLATE_KINDS.get(cfg.std, ()) if la == layer}
                kind = defaults.get((layer, name)) if (layer, name) in defaults else None
                if kind is None and (layer, name) in defaults or not kinds:
                    continue
                for rel, body in templates(cfg, layer, kind, name).items():
                    out = target / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(body, encoding="utf-8")
                    made.append(out.relative_to(project).as_posix())
        tests = project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
        if not tests.exists():
            tests.mkdir()
            (tests / "__init__.py").write_text("", encoding="utf-8")
            (tests / "conftest.py").write_text(
                f"import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / {str(Path(cfg.manifest['root']).parent)!r}))\n",
                encoding="utf-8")
            made.append(f"{tests.relative_to(project).as_posix()}/conftest.py (testler kaynak ağacının aynası: tests/<grup>/<katman>/<paket>/)")
    return made


def discover(project: Path, root: str | None) -> list[str]:
    """Var olan backend: envanteri, feature sırasını, profili ve veri sahipliğini koddan çıkar, architecture.yaml yaz."""
    dest = project / MANIFEST
    if dest.exists():
        raise LayoutError(f"{MANIFEST} zaten var")
    core = read_yaml(STANDARDS / "backend" / "core.yaml")
    layers = core.get("layers") or {}
    if root is None:
        found = [p.parent for p in sorted(project.glob("*/*/__init__.py")) + sorted(project.glob("*/__init__.py"))
                 if any((p.parent / layer).is_dir() for layer in ("features", "infra", "interface"))]
        if not found:
            raise LayoutError("kaynak kökü bulunamadı (features/, infra/ ya da interface/ taşıyan paket); --root ver")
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
    cfg = Cfg(project, manifest, core, read_yaml(STANDARDS / "backend" / "profiles" / f"{profile}.yaml"))
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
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
    text = (STANDARDS / "backend" / "template" / MANIFEST).read_text(encoding="utf-8")
    text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
    text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    inv = "inventory:\n" + "".join(f"  {layer}: [{', '.join(names)}]\n" for layer, names in inventory.items())
    text = re.sub(r"(?m)^inventory:\n(?:  .*\n)+", lambda _: inv, text)
    own = "owns:\n" + "".join(f"  {f}: [{', '.join(tables)}]\n" for f, tables in owns.items()) if owns else "owns: {}\n"
    text = re.sub(r"(?m)^owns: \{\}\n", lambda _: own, text)
    dest.write_text(text, encoding="utf-8")
    return [f"{MANIFEST} yazıldı (profil {profile}, kök {root}): gözden geçir, insan onayıyla commit'le",
            *[f"not: {n}" for n in notes],
            "sonra: crew layout check, ardından crew layout baseline (eski ihlaller donar, yenileri engellenir)"]


TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"),
                              ("infra", "client"), ("infra", "store"), ("interface", "surface")]}


def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """crew close için: işin akışları tam mı (niyet = kod = test), hangi sözleşme değişiklikleri onay ister."""
    cfg = load(project)
    if cfg.ts:
        return ui_gate(cfg, flows, base)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    problems = []
    affected: list[str] = []
    if base:  # işin değiştirdiği paketleri adım olarak kullanan her akış da tam olmalı (başka feature'ın akışı bozulmasın)
        try:
            affected = am.impact(proj, am.changed_files(cfg, base), base)["flows"]
        except ValueError as exc:
            problems.append(str(exc))
    for ident in [*flows, *[a for a in affected if a not in flows]]:
        f = proj.flow(ident)
        if f is None:
            problems.append(f"akış yok: {ident} (features/<x>/flows.yaml)")
            continue
        for label, ok, detail in proj.evaluate(f):
            if ok is False and defer and (label == "giriş" and f"giriş:{ident}" in defer
                                          or label.startswith("dal ") and f"dal:{ident}#{label[4:]}" in defer):
                continue
            if ok is False:
                why = "" if ident in flows else " (değişiklikten etkilenen akış)"
                problems.append(f"akış {ident}{why} [{label}] {detail}")
    try:
        reasons = am.contract_changes(cfg, proj, base) if base else []
    except ValueError as exc:
        problems.append(str(exc))
        reasons = []
    return problems, reasons


def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    """Frontend işi: widgets.<ad> kimlikleri; sözleşme tam mı, sözleşme değişti mi."""
    ui = ui_project(cfg)
    problems = []
    for ident in flows:
        kind, _, name = ident.partition(".")
        if kind != "widgets" or name not in ui.widgets:
            problems.append(f"widget yok: {ident} (widgets.<ad>)")
            continue
        for r in ui.evaluate([name], run=False)[0]["rows"]:
            if r["ok"] is False:
                problems.append(f"{ident} [{r['check']}] {r['detail']}")
    reasons = []
    if base:
        def git(args):
            return subprocess.run(["git", *args], cwd=cfg.project, capture_output=True, text=True).stdout
        reasons = uimap().contract_changes(cfg, base, git)
    return problems, reasons


def ui_command(cfg: Cfg, args) -> int:
    ui = ui_project(cfg)
    if args.cmd == "anchor":
        print("\n".join(ui.anchor()))
        return 0
    if args.cmd != "verify":
        raise LayoutError(f"{args.cmd} frontend için yok; anchor ve verify var")
    names = []
    for t in args.target or ui.widgets:
        name = t.split(".", 1)[1] if t.startswith("widgets.") else t
        if name not in ui.widgets:
            raise LayoutError(f"widget yok: {t}")
        names.append(name)
    report = [r for r in ui.evaluate(names, args.run) if r["rows"]]
    for pg in ui.pages:
        bad = ui.page_rows(pg)
        if bad:
            report.append({"widget": f"(sayfa {pg})", "ok": False, "rows": [{"check": r, "rule": r, "ok": False, "detail": m} for r, _, m in bad]})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            print(f"{'✓' if r['ok'] else '✗'} {r['widget']}")
            for row in r["rows"]:
                print(f"   {MARK[row['ok']]} {row['check']:24} {row['detail']}")
        print(f"verify: {sum(r['ok'] for r in report)}/{len(report)} widget tam")
    return 0 if all(r["ok"] for r in report) else 1


# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
MARK = {True: "✓", False: "✗", None: "?"}


def code_command(project: Path, args) -> int:
    cfg = load(project)
    if cfg.ts:
        return ui_command(cfg, args)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    try:
        if args.cmd == "anchor":
            print("\n".join(am.anchor(proj, args.target)))
            return 0
        if args.cmd in ("api", "find", "errors"):
            fn = {"api": am.api, "find": am.find, "errors": am.errors_of}[args.cmd]
            print("\n".join(fn(proj, args.target)))
            return 0
        if args.cmd == "plan":
            rows = am.plan(proj, args.target)
            if not rows:
                print("plan: eksik yok (akışlar kodda ve testte karşılıklı)")
            for i, (_, kind, what, flows) in enumerate(rows, 1):
                print(f"{i:2}. [{kind}] {what}  ← {flows}")
            return 0
        if args.cmd == "impact":
            files = args.files or am.changed_files(cfg, args.base or "HEAD")
            res = am.impact(proj, files, args.base)
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                for key, label in (("changed", "değişen"), ("surface_changed", "yüzeyi değişen"), ("affected", "etkilenen"),
                                   ("flows", "akışlar"), ("tests", "koşulacak testler")):
                    print(f"{label}: {', '.join(res[key]) or '-'}")
                for n in res["notes"]:
                    print(f"not: {n}")
            return 0
        flows = []
        for target in args.target or ([] if args.base else [None]):
            got = proj.select(target)
            if not got:
                raise LayoutError(f"akış yok: {target or '(proje)'}; features/<x>/flows.yaml yaz")
            flows += [f for f in got if f not in flows]
        if args.base:
            for ident in am.impact(proj, am.changed_files(cfg, args.base), args.base)["flows"]:
                f = proj.flow(ident)
                if f and f not in flows:
                    flows.append(f)
        run = None
        if args.run:
            run = str((cfg.manifest.get("tests") or {}).get("run") or "python -m pytest -q {ids}")
        report, failed = [], 0
        for f in flows:
            rows = proj.evaluate(f, run)
            bad = any(r[1] is False for r in rows)
            failed += bad
            report.append({"flow": f["id"], "ok": not bad, "rows": [{"check": a, "ok": b, "detail": c} for a, b, c in rows]})
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            for r in report:
                print(f"{'✓' if r['ok'] else '✗'} {r['flow']}")
                for row in r["rows"]:
                    print(f"   {MARK[row['ok']]} {row['check']:12} {row['detail']}")
            print(f"verify: {len(flows) - failed}/{len(flows)} akış tam")
        return 1 if failed else 0
    except ValueError as exc:
        raise LayoutError(str(exc))


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────
def main(argv: list[str], project: Path) -> int:
    p = argparse.ArgumentParser(prog="crew layout", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="yerleşim ve import kurallarını denetle")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("scaffold", help="paketi doğru yerde aç ve envantere yaz")
    s.add_argument("layer")
    s.add_argument("name")
    s.add_argument("--kind")
    s.add_argument("--position", choices=["first", "last"], default="first", help="sıralı katmanda yer (first: diğerlerini kullanabilir)")
    a = sub.add_parser("anchor", help="çapa: proje haritası; hedef verilirse paketin ayrıntısı")
    a.add_argument("target", nargs="?", help="katman/paket (ör. features/billing)")
    v = sub.add_parser("verify", help="akış kontrol listesi (niyet = kod = test)")
    v.add_argument("target", nargs="*", help="akış kimlikleri ya da feature'lar (ör. identity.register billing); boşsa hepsi")
    v.add_argument("--run", action="store_true", help="her dalın testini koş (tests.run)")
    v.add_argument("--base", help="bu git ref'ten bu yana değişen paketleri kullanan akışları da ekle")
    v.add_argument("--json", action="store_true")
    pl = sub.add_parser("plan", help="akışların kodda eksik kalanları, inşa sırasıyla")
    pl.add_argument("target", nargs="?")
    im = sub.add_parser("impact", help="değişen dosyaların etkilediği paketler, akışlar ve koşulacak testler")
    im.add_argument("files", nargs="*", help="proje-göreli yollar (boşsa git diff)")
    im.add_argument("--base", help="karşılaştırılacak git ref (yüzey değişimi için)")
    im.add_argument("--json", action="store_true")
    b = sub.add_parser("baseline", help="mevcut ihlalleri taban listesine yaz (yalnız küçülür)")
    b.add_argument("--accept-growth", action="store_true", help="listeyi büyüt (insan kararı)")
    i = sub.add_parser("init", help="architecture.yaml kur")
    i.add_argument("standard")
    i.add_argument("--profile")
    i.add_argument("--root")
    i.add_argument("--discover", action="store_true", help="var olan projeden envanter, sıra, profil ve sahiplik çıkar")
    for name, helptext in (("api", "paketin dışa açık yüzeyi imzalarıyla (dosya açmadan kullanmak için)"),
                           ("find", "bir ad nerede: sınıf, metot, uç, akış, hata kodu, kayıt anahtarı, test -> dosya:satır"),
                           ("errors", "feature'ın hata kodları: değer, HTTP durumu, atıldığı yer, akış dalı ve testi")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("target")
    d = sub.add_parser("draft", help="var olan koddan akış taslağı (flows.yaml) üret; yazmaz, ekrana basar")
    d.add_argument("feature")
    args = p.parse_args(argv)
    try:
        if args.cmd == "check":
            errors, warns = check(project)
            if args.json:
                print(json.dumps({"errors": errors, "warnings": warns}, ensure_ascii=False, indent=2))
            else:
                for r, path, msg in warns:
                    print(f"uyarı  [{r}] {path}: {msg}")
                for r, path, msg in errors:
                    print(f"HATA   [{r}] {path}: {msg}", file=sys.stderr)
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı")
            return 1 if errors else 0
        if args.cmd in ("anchor", "verify", "plan", "impact", "api", "find", "errors"):
            return code_command(project, args)
        if args.cmd == "baseline":
            print(baseline(project, args.accept_growth))
            return 0
        if args.cmd == "scaffold":
            for line in scaffold(project, args.layer, args.name, args.kind, args.position):
                print(line)
            return 0
        if args.cmd == "draft":
            cfg = load(project)
            print(archmap().draft(archmap().Project(cfg, list_files(cfg)), args.feature), end="")
            return 0
        if args.discover:
            if args.standard != "backend":
                raise LayoutError("--discover yalnız backend için")
            for line in discover(project, args.root):
                print(line)
            return 0
        for line in init(project, args.standard, args.profile, args.root):
            print(line)
        return 0
    except LayoutError as exc:
        print(f"crew layout: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
