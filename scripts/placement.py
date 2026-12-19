"""layout yerleşim ve ad kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

from pathlib import Path

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


# ── A: yerleşim ve adlar ─────────────────────────────────────────────────────────────────────
def name_violations(cfg: Cfg, rel: str) -> list[Violation]:
    names = cfg.core.get("names") or {}
    parts = rel.split("/")
    out: list[Violation] = []
    for d in parts[:-1]:
        if d in (names.get("banned_dirs") or []):
            out.append(("A2", rel, f"yasak klasör adı '{d}': işini söyleyen bir ad ver"))
    stem = _lay().strip_ext(parts[-1])
    stem = stem[:-5] if stem.endswith(".test") else stem
    layer = _lay().layer_of(cfg, rel)
    if stem in (names.get("banned_files") or []) or stem in ((names.get("layer_banned_files") or {}).get(layer) or []):
        out.append(("A2", rel, f"yasak dosya adı '{stem}': torba ad"))
    for pat in names.get("banned_patterns") or []:
        if _lay().glob_match(pat, stem):
            out.append(("A2", rel, f"yasak ad kalıbı '{pat}': tek kavram, tek ad"))
    if stem in (names.get("category_files") or []) and not any(_lay().glob_match(g, rel) for g in names.get("category_exempt") or []):
        out.append(("A2", rel, f"dosya kategori adı taşıyamaz '{stem}': paket adı olabilir, dosya adı olamaz"))
    return out


def placement_violations(cfg: Cfg, rels: list[str], whole: bool = True) -> list[Violation]:
    out: list[Violation] = []
    files_spec = cfg.core.get("files") or {}
    root_files = cfg.core.get("root_files") or []
    for rel in rels:
        out += name_violations(cfg, rel)
        for pat in cfg.forbid_paths:
            if _lay().glob_match(pat, rel):
                out.append(("A4", rel, f"bu profilde yasak yol: {pat}"))
        if any(_lay().glob_match(g, rel) for g in cfg.allow_files):
            continue
        parts = rel.split("/")
        layer = _lay().layer_of(cfg, rel)
        if layer is None:
            if len(parts) == 1:
                if parts[0] not in root_files:
                    out.append(("A1", rel, f"kökte yalnız {', '.join(root_files)} olabilir"))
            else:
                out.append(("A1", rel, f"'{parts[0]}' bir katman değil (katmanlar: {', '.join(cfg.layers)})"))
            continue
        spec = cfg.layers[layer] or {}
        pkg = _lay().pkg_of(rel)
        if pkg is not None:
            if spec.get("inventory") and pkg in cfg.planned.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' planlı paket, kodu henüz açılmadı: nightshift layout scaffold {layer} {pkg} envantere taşır"))
            elif spec.get("inventory") and pkg not in cfg.inventory.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' envanterde yok: önce nightshift layout scaffold {layer} {pkg}, yapısal değişiklik insan onayı ister"))
            if spec.get("children") and pkg not in spec["children"]:
                out.append(("A1", rel, f"'{layer}/{pkg}' izinli değil (izinliler: {', '.join(spec['children'])})"))
        if layer in (cfg.core.get("packages") or []) and len(parts) == 2 and pkg is not None:
            out.append(("A3", rel, f"{layer} altında tek dosya olmaz, '{pkg}' bir paket (klasör) olmalı"))
        fs = files_spec.get(layer) or {}
        if len(parts) == 3 and fs.get("root"):
            if not any(_lay().glob_match(g, parts[2]) for g in fs["root"]):
                out.append(("A3", rel, f"{layer}/{pkg} kökünde bu dosya olmaz (izinliler: {', '.join(fs['root'])})"))
        elif len(parts) > 3:
            inner = "/".join(parts[2:])
            if fs.get("dirs") and parts[2] not in fs["dirs"]:
                out.append(("A3", rel, f"{layer}/{pkg} altında '{parts[2]}' klasörü olmaz (izinliler: {', '.join(fs['dirs'])})"))
            elif fs.get("sub") and not any(_lay().glob_match(g, parts[-1]) or _lay().glob_match(g, inner) for g in fs["sub"]):
                out.append(("A3", rel, f"alt pakette bu dosya olmaz (izinliler: {', '.join(fs['sub'])})"))
        for shape_dir, shape in cfg.shapes.items():
            if rel.startswith(shape_dir.rstrip("/") + "/"):
                sub = rel[len(shape_dir.rstrip("/")) + 1:]
                if not any(_lay().glob_match(g, sub) for g in shape.get("files") or []):
                    out.append(("A4", rel, f"{shape_dir} yalnız şunları taşır: {', '.join(shape.get('files') or [])}"))
    if not whole:
        return out
    present = set(rels)
    for layer, spec in cfg.layers.items():
        for pkg in cfg.inventory.get(layer, []) if (spec or {}).get("inventory") else []:
            if not any(r.startswith(f"{layer}/{pkg}/") or _lay().strip_ext(r) == f"{layer}/{pkg}" for r in rels):
                out.append(("A1", f"{layer}/{pkg}", "envanterde var ama klasör yok (uyarı)"))
        fs = (cfg.core.get("files") or {}).get(layer) or {}
        if fs.get("required") and not cfg.mapped:  # eşlemeli yerleşimde paket dosyaları gerçekte yok: uyum sayısında görünür
            pkgs = sorted({_lay().pkg_of(r) for r in rels if _lay().layer_of(cfg, r) == layer and _lay().pkg_of(r)})
            for pkg in pkgs:
                for need in fs["required"]:
                    if f"{layer}/{pkg}/{need}" not in present:
                        out.append(("A3", f"{layer}/{pkg}", f"zorunlu dosya yok: {need}"))
    for shape_dir, shape in ({} if cfg.mapped else cfg.shapes).items():
        if any(r.startswith(shape_dir.rstrip("/") + "/") for r in rels):
            for need in shape.get("required") or []:
                if f"{shape_dir.rstrip('/')}/{need}" not in present:
                    out.append(("A4", shape_dir, f"zorunlu dosya yok: {need}"))
    required = {**(cfg.core.get("require_inventory") or {}), **(cfg.profile.get("require_inventory") or {})}
    for layer, names in required.items():
        for n in names:
            if n not in cfg.inventory.get(layer, []):
                out.append(("A1", _lay().MANIFEST, f"inventory.{layer} içinde '{n}' olmalı (profil {cfg.manifest.get('profile')} ister)"))
    return out

