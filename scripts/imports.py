"""layout import kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import os
import re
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


# ── B: import kuralları ──────────────────────────────────────────────────────────────────────
def exact_exists(path: Path) -> bool:
    """Büyük/küçük harf duyarlı varlık (macOS dosya sistemi Entitlements ile entitlements'ı aynı sayar)."""
    return path.exists() and path.name in os.listdir(path.parent)


def _root_all(cfg: Cfg, pkg: str) -> set[str]:
    """lib paket kökünün __all__ adları: kökün bilerek açtığı alt modül (`from app.lib.x import evals`) L3 değildir."""
    cache = cfg.__dict__.setdefault("_root_all", {})
    if pkg not in cache:
        names: set[str] = set()
        try:
            tree = ast.parse((cfg.src / "lib" / pkg / "__init__.py").read_text(encoding="utf-8"))
            for n in tree.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and any(isinstance(x, ast.Name) and x.id == "__all__"
                                                                      for x in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                    if isinstance(n.value, (ast.List, ast.Tuple)):
                        names |= {e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        except (OSError, SyntaxError):
            pass
        cache[pkg] = names
    return cache[pkg]


def py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    """İç importlar mantıksal yollarla döner (eşlemeli yerleşimde gerçek modül yolu çevrilir)."""
    found = _py_imports(cfg, cfg.real(rel), text)
    return [(k, cfg.view.module(t)) if k == "int" else (k, t) for k, t in found] if cfg.mapped else found


def _py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    tree = ast.parse(text)
    here = _lay().strip_ext(rel).split("/")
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
    return any(_lay().prefix_match(str(e["from"]), rel) and _lay().prefix_match(str(e["to"]), target) for e in cfg.exceptions)


def import_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    errors: list[Violation] = []
    warns: list[Violation] = []
    core = cfg.core
    ignore = core.get("import_ignore") or []
    isolated, ordered = core.get("isolated") or [], core.get("ordered") or []
    users: dict[tuple[str, str], set[str]] = {}
    for rel, text in files.items():
        if any(_lay().glob_match(g, rel) for g in ignore):
            continue
        s_layer, s_pkg = _lay().layer_of(cfg, rel), _lay().pkg_of(rel)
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
                if allowed is not None and not any(_lay().prefix_match(p, rel) for p in allowed):
                    msg = f"'{target}' yalnız {', '.join(allowed)} içinde import edilir" if allowed else f"'{target}' bu standartta yasak"
                    errors.append(("B4", rel, msg))
                continue
            t_layer, t_pkg = _lay().layer_of(cfg, target), _lay().pkg_of(target)
            if t_layer is None:
                continue
            if (t_layer, t_pkg) != (s_layer, s_pkg) and t_pkg:
                users.setdefault((t_layer, t_pkg), set()).add(s_layer)
            # LK ve L3 import YÖNÜ değil biçim kuralıdır: exceptions (izin verilen yön) onları susturmaz
            if t_layer == "lib" and core.get("lib_rules") and t_pkg:
                own = rel.startswith(f"lib/{t_pkg}/testing.py") or rel.startswith(f"lib/{t_pkg}/testing/")
                if target.split("/")[2:3] == ["testing"] and not own:
                    errors.append(("LK", rel, f"testing.py yalnız testlerindir; üretim kodu import etmez: {target}"))
                    continue
                if s_layer != "lib" and target.count("/") > 1 and not cfg.mapped \
                        and not (target.count("/") == 2 and target.split("/")[2] in _root_all(cfg, t_pkg)):
                    errors.append(("L3", rel, f"lib/{t_pkg} yalnız paket kökünden import edilir: {target}"))
            if excepted(cfg, rel, target):
                continue
            if t_layer != s_layer:
                if t_layer not in ((cfg.layers[s_layer] or {}).get("imports") or []):
                    errors.append(("B1", rel, f"{s_layer} -> {t_layer} import edemez: {target}"))
                elif t_layer == "features" and s_pkg and s_pkg == (core.get("kernel") or {}).get(s_layer):   # issue #11
                    warns.append(("B2", rel, f"çekirdek {s_layer}/{s_pkg} feature bilmez: {target}. Feature'a bağlı "
                                             f"bağımlılığı (caller gibi) yüzeyin deps.py'sine taşı (ör. {s_layer}/http/api/deps.py); "
                                             f"teknik parça {s_layer}/{s_pkg}/security/'de (uyarı)"))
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
                    elif target.count("/") > 1 and not cfg.mapped:  # eşlemede paket kökü yok
                        errors.append(("B3", rel, f"{t_pkg} yalnız paket kökünden import edilir: {target}"))
    present = {_lay().layer_of(cfg, r) for r in files}
    for layer, allowed_layers in (core.get("needs_user") or {}).items():
        if not any(l in present for l in allowed_layers if l != layer):
            continue  # kullanıcı katmanı henüz yok: kural erken
        for pkg in sorted({_lay().pkg_of(r) for r in files if _lay().layer_of(cfg, r) == layer and _lay().pkg_of(r)}):
            got = users.get((layer, pkg), set())
            if f"{layer}/{pkg}" in (core.get("process_setup") or []):
                continue   # süreç başında bir kez kurulan paket (kayıt yapılandırması): kullanıcısı bootstrap; çağrılmıyorsa CR der
            if not got:
                warns.append(("B5", f"{layer}/{pkg}", "kullanıcısı yok (silinebilir mi?)"))
            elif not got & set(allowed_layers):
                hint = (" (yüzeyin ihtiyacıysa, ör. belge/jeton doğrulama: bir features servisi bu paketi sarar,"
                        " bootstrap o servisi kurar, ara katman yalnız servisi çağırır; standards/backend/README.md"
                        " \"Yüzeyin dış sisteme ihtiyacı\")") if got <= {"bootstrap", "main"} else ""
                errors.append(("B5", f"{layer}/{pkg}", f"yalnız {', '.join(sorted(got))} kullanıyor; yeri o katman olmalı ya da {'/'.join(allowed_layers)} kullanmalı" + hint))
    return errors, warns

