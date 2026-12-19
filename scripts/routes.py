"""Rotalar, test dizini, hata kodları ve sahiplik.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
from pathlib import Path

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


# ── Rotalar ve testler ───────────────────────────────────────────────────────────────────────
def module_const(idx: _am().Index, path: str, name: str):
    """Modüldeki NAME = <sabit> değeri (ör. interface/api/app PREFIX)."""
    mod = idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, _am().ast.Assign) and isinstance(n.value, _am().ast.Constant) and any(isinstance(t, _am().ast.Name) and t.id == name for t in n.targets):
            return n.value.value
    return None


def routes(idx: _am().Index, units: dict | None = None) -> list[dict]:
    """HTTP uçları: kind: http yüzeyler (api, admin), birim tanımı olmayan eski düzen ve öbür yüzeylerin (webhooks,
    realtime, mcp) giriş dosyasında elle tanımlanmış HTTP uçları. O yüzeylerin genel dağıtıcısı (HANDLERS'tan seçen
    POST /{provider}, GET /) bir uç değildir, girişleri kendi tablosundadır (EVENTS, CHANNELS, TOOLS)."""
    out = []
    for mod in idx.mods.values():
        if not mod.path.startswith("interface/"):
            continue
        parts = mod.path.split("/")
        unit = (units or {}).get("/".join(parts[:2]))
        entry_file = unit is not None and len(parts) == 3 and parts[2] == str(unit.get("entry") or "app.py").removesuffix(".py")
        other = unit is not None and unit.get("kind") not in (None, "http")
        if other and not entry_file:   # işleyici klasörü (providers/, channels/ …) tablodan okunur
            continue
        base = ""
        if len(parts) >= 3 and parts[2] == "routes":  # yüzey (interface/<yüzey>/app.py PREFIX) altına bağlanır
            base = str(module_const(idx, f"interface/{parts[1]}/app", "PREFIX") or "")
        elif entry_file:   # yüzeyin kendi dosyasındaki yönlendirici yüzeyin önekiyle bağlanır
            base = str(module_const(idx, mod.path, "PREFIX") or "")
        prefixes: dict[str, str] = {}
        for n in mod.tree.body:
            if isinstance(n, _am().ast.Assign) and isinstance(n.value, _am().ast.Call):
                for kw in n.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, _am().ast.Constant):
                        for t in n.targets:
                            if isinstance(t, _am().ast.Name):
                                prefixes[t.id] = base + kw.value.value
        for fn in mod.tree.body:
            if not isinstance(fn, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)):
                continue
            for dec in fn.decorator_list:
                if not (isinstance(dec, _am().ast.Call) and isinstance(dec.func, _am().ast.Attribute) and dec.func.attr in _am().METHODS):
                    continue
                if not dec.args or not isinstance(dec.args[0], _am().ast.Constant):
                    continue
                router = dec.func.value.id if isinstance(dec.func.value, _am().ast.Name) else ""
                if other and any(isinstance(n, _am().ast.Name) and n.id == "HANDLERS" for n in _am().ast.walk(fn)):
                    continue   # genel dağıtıcı (HANDLERS'tan seçer): girişleri yüzeyin tablosunda
                calls = {c.func.attr for stmt in fn.body for c in _am().ast.walk(stmt)  # süsleyici (router.get) sayılmaz
                         if isinstance(c, _am().ast.Call) and isinstance(c.func, _am().ast.Attribute)}
                ol = _am().Outline(idx, "")
                ol.targets, ol.where = set(), {}
                ol.walk_function(mod, fn, None)
                if not ol.targets:   # gövde servis çağırmıyor: işi parametredeki Depends(f) yapıyor (ör. /me -> caller)
                    _am()._follow_depends(idx, mod, fn, ol)
                out.append({"targets": ol.targets, "where": ol.where, "func": fn.name, "guards": _am()._guards(idx, mod, fn, dec), "targets_known": bool(ol.targets), "method": dec.func.attr.upper(), "path": str(dec.args[0].value), "prefix": prefixes.get(router, (base or None) if entry_file else None),
                            "file": mod.rel, "line": fn.lineno, "calls": calls})
    return out


def match_route(rts: list[dict], entry: str) -> dict | None:
    method, _, path = entry.partition(" ")
    for r in rts:
        if r["method"] != method:
            continue
        if r["prefix"] is not None and (r["prefix"] + r["path"]).rstrip("/") == path.rstrip("/"):
            return r
    for r in rts:  # önek çözülemediyse sonek eşleşmesi
        if r["method"] == method and r["prefix"] is None and r["path"] not in ("", "/") and path.endswith(r["path"]):
            return r
    return None


def test_index(cfg) -> dict[str, list[tuple[str, str | None, int]]]:
    root = tests_root(cfg)
    out: dict[str, list[tuple[str, str | None, int]]] = {}
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = _am().ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        rel = path.relative_to(cfg.project).as_posix()
        for n in tree.body:
            if isinstance(n, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and n.name.startswith("test_"):
                out.setdefault(n.name, []).append((rel, None, n.lineno))
            elif isinstance(n, _am().ast.ClassDef):
                for m in n.body:
                    if isinstance(m, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and m.name.startswith("test_"):
                        out.setdefault(m.name, []).append((rel, n.name, m.lineno))
    return out


def tests_root(cfg) -> _am().Path:
    return cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")


def node_id(hit: tuple[str, str | None, int], name: str) -> str:
    rel, cls, _ = hit
    return f"{rel}::{cls}::{name}" if cls else f"{rel}::{name}"


def mirror_dirs(cfg, pkg: str) -> list[str]:
    root = tests_root(cfg)
    groups = (cfg.manifest.get("tests") or {}).get("groups") or ["unit", "integration"]
    out = []
    for g in groups:
        d = root / g / pkg
        if d.is_dir():
            out.append(d.relative_to(cfg.project).as_posix())
    return out


# ── Hata kodları ve veri sahipliği ───────────────────────────────────────────────────────────
def error_codes(idx: _am().Index, feature: str) -> set[str] | None:
    names: set[str] = set()
    found = False
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        if mod is None:
            continue
        found = True
        for n in mod.tree.body:
            if isinstance(n, _am().ast.ClassDef) and n.name.endswith("ErrorCode"):
                for s in n.body:
                    t = s.targets[0] if isinstance(s, _am().ast.Assign) else s.target if isinstance(s, _am().ast.AnnAssign) else None
                    if isinstance(t, _am().ast.Name):
                        names.add(t.id)
            t = n.targets[0] if isinstance(n, _am().ast.Assign) else n.target if isinstance(n, _am().ast.AnnAssign) else None
            if isinstance(t, _am().ast.Name) and t.id.isupper():
                names.add(t.id)
    return names if found else None


def owners(cfg) -> dict[str, str] | None:
    owns = cfg.owns
    if not owns:
        return None
    out = {}
    for feat, tables in owns.items():
        for t in tables or []:
            out[str(t)] = str(feat)
    return out


def owns_violations(cfg, idx: _am().Index) -> list[tuple[str, str, str]]:
    own = owners(cfg)
    if own is None:
        return []
    out = []
    for mod in idx.mods.values():
        parts = mod.path.split("/")
        if parts[0] != "features" or len(parts) < 2:
            continue
        feat = parts[1]
        for local, (tpath, tname) in mod.imports.items():
            path, _ = idx.resolve(tpath, tname)
            key = _am().dep_key(path)
            if not key or ":" not in key:
                continue
            table = key.split(":")[1]
            owner = own.get(table)
            if owner is None:
                out.append(("O1", mod.rel, f"'{table}' hiçbir feature'a ait değil ({'arch/data.yaml' if cfg.data is not None else 'architecture.yaml owns'})"))
            elif owner not in (feat, "shared"):
                out.append(("O1", mod.rel, f"'{table}' {owner} feature'ının verisi; {feat} doğrudan kullanamaz ({local})"))
    return out

