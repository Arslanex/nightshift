"""Taslak: kod girişleri.
Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """draft kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _host():
    if HOST is None:
        raise RuntimeError("bind(draft) çağrılmadı")
    return HOST


# ── Girişler: dışarı açılan her şey (HTTP, CLI, iş, zamanlanmış iş) ve ardındaki servis metotları ────────────
def _follow_depends(idx: "Index", mod: "Module", fn, ol: "Outline", depth: int = 0, seen: set | None = None) -> None:
    """Ucun parametrelerindeki Depends(f) fonksiyonlarını (başka modülde de olsa, ör. interface/http/deps.py) ve onların
    Depends'lerini yürür; servis çağrıları ucun hedefi sayılır. Yönlendirici ve süsleyici dependencies= koruyucudur, yürünmez."""
    seen = set() if seen is None else seen
    if depth > 3:
        return
    args = fn.args.args + fn.args.kwonlyargs
    names = [n for a in args for n in _depends_names(a.annotation)]
    names += [n for d in [*fn.args.defaults, *[k for k in fn.args.kw_defaults if k is not None]] for n in _depends_names(d)]
    for name in dict.fromkeys(names):
        hit = idx.lookup(mod, name)
        if hit is None:
            continue
        dmod, node = idx.definition(*hit)
        if not isinstance(node, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) or (dmod.path, node.name) in seen:
            continue
        seen.add((dmod.path, node.name))
        ol.walk_function(dmod, node, None)
        _follow_depends(idx, dmod, node, ol, depth + 1, seen)

def _depends_names(node) -> list[str]:
    """Bir ifadedeki Depends(f) / Security(f) çağrılarının f adları."""
    out = []
    for c in _host()._am().ast.walk(node) if node is not None else ():
        if isinstance(c, _host()._am().ast.Call) and isinstance(c.func, (_host()._am().ast.Name, _host()._am().ast.Attribute)) and \
                (c.func.id if isinstance(c.func, _host()._am().ast.Name) else c.func.attr) in ("Depends", "Security") and c.args:
            f = c.args[0]
            name = f.id if isinstance(f, _host()._am().ast.Name) else f.attr if isinstance(f, _host()._am().ast.Attribute) else None
            if name:
                out.append(name)
    return out

def _alias_depends(idx: "Index", mod: "Module", name: str, depth: int = 0) -> list[str]:
    """X = Annotated[T, Depends(f)] takma adının f'i (başka modülde tanımlı olabilir)."""
    if depth > 3:
        return []
    for n in mod.tree.body:
        if isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) and n.value is not None and any(
                isinstance(t, _host()._am().ast.Name) and t.id == name for t in (n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target])):
            return _depends_names(n.value)
    hit = idx.lookup(mod, name)
    if hit and hit[1]:
        d_mod = idx.by_path.get(hit[0])
        if d_mod is not None and d_mod is not mod:
            return _alias_depends(idx, d_mod, hit[1], depth + 1)
    return []

def _guards(idx: "Index", mod: "Module", fn, dec) -> list[str]:
    """Bir ucun bağımlılık koruyucuları: parametre tipleri, varsayılanlar, süsleyici ve yönlendirici dependencies=."""
    out: list[str] = []
    args = fn.args.args + fn.args.kwonlyargs
    defaults = list(fn.args.defaults) + [d for d in fn.args.kw_defaults if d is not None]
    for a in args:
        ann = a.annotation
        out += _depends_names(ann)
        if isinstance(ann, _host()._am().ast.Name):
            out += _alias_depends(idx, mod, ann.id)
    for d in defaults:
        out += _depends_names(d)
    for kw in dec.keywords:
        if kw.arg == "dependencies":
            out += _depends_names(kw.value)
    router = dec.func.value.id if isinstance(dec.func.value, _host()._am().ast.Name) else None
    for n in mod.tree.body:
        if router and isinstance(n, _host()._am().ast.Assign) and any(isinstance(t, _host()._am().ast.Name) and t.id == router for t in n.targets) \
                and isinstance(n.value, _host()._am().ast.Call):
            for kw in n.value.keywords:
                if kw.arg == "dependencies":
                    out += _depends_names(kw.value)
    return list(dict.fromkeys(out))

def _targets(p: "Project", mod: "Module", fn, cls=None) -> dict[str, str]:
    """Fonksiyonun çağırdığı Sınıf.metot'lar -> tanım modülü."""
    ol = _host()._am().Outline(p.idx, "")
    ol.targets, ol.where = set(), {}
    ol.walk_function(mod, fn, cls)
    return dict(ol.where)

def cli_entries(p: "Project") -> list[dict]:
    """argparse (add_parser + set_defaults(handler=f)) ve click/typer (@x.command) komutları."""
    out = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("interface/"):
            continue
        funcs = {f.name: f for f in mod.tree.body if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef))}
        for fn in funcs.values():
            for dec in fn.decorator_list:  # @app.command("ad") / @click.command()
                call = dec if isinstance(dec, _host()._am().ast.Call) else None
                attr = (call.func if call else dec)
                if isinstance(attr, _host()._am().ast.Attribute) and attr.attr == "command":
                    name = call.args[0].value if call and call.args and isinstance(call.args[0], _host()._am().ast.Constant) else fn.name.replace("_", "-")
                    out.append({"kind": "cli", "name": str(name), "file": mod.rel, "line": fn.lineno, "func": fn.name,
                                "where": _targets(p, mod, fn)})
            parsers: dict[str, tuple[str | None, str]] = {}   # değişken -> (üst değişken, komut adı)
            subs: dict[str, str | None] = {}                  # add_subparsers değişkeni -> sahibi parser değişkeni
            for n in _host()._am().ast.walk(fn):
                if isinstance(n, _host()._am().ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], _host()._am().ast.Name) and isinstance(n.value, _host()._am().ast.Call):
                    f = n.value.func
                    if isinstance(f, _host()._am().ast.Attribute) and isinstance(f.value, _host()._am().ast.Name):
                        if f.attr == "add_parser" and n.value.args and isinstance(n.value.args[0], _host()._am().ast.Constant):
                            parsers[n.targets[0].id] = (f.value.id, str(n.value.args[0].value))
                        elif f.attr == "add_subparsers":
                            subs[n.targets[0].id] = f.value.id
            for n in _host()._am().ast.walk(fn):
                if not (isinstance(n, _host()._am().ast.Call) and isinstance(n.func, _host()._am().ast.Attribute) and n.func.attr == "set_defaults"
                        and isinstance(n.func.value, _host()._am().ast.Name) and n.func.value.id in parsers):
                    continue
                handler = next((k.value for k in n.keywords if k.arg in ("handler", "func", "run")), None)
                hname = handler.id if isinstance(handler, _host()._am().ast.Name) else None
                if hname not in funcs:
                    continue
                words, var = [], n.func.value.id
                for _ in range(6):
                    if var not in parsers:
                        break
                    parent, word = parsers[var]
                    words.insert(0, word)
                    var = subs.get(parent, parent)
                out.append({"kind": "cli", "name": " ".join(words), "file": mod.rel, "line": funcs[hname].lineno,
                            "func": hname, "where": _targets(p, mod, funcs[hname])})
    return out

def worker_entries(p: "Project") -> list[dict]:
    """worker/ kayıtları: Kind(name="x", run=r.run) ve Schedule("x", aralık, r.metot) biçimleri; standart KINDS/SCHEDULES
    tabloları ayrıca table_hit ile okunur. Adı dizge, hedefi Sınıf.metot olan her kayıt bir giriştir."""
    cache = p.__dict__.get("_worker_entries")
    if cache is not None:
        return cache
    out = []
    feats = set(p.cfg.inventory.get("features", []))
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("worker/"):
            continue
        for n in mod.tree.body:  # standart tablo: KINDS = {"ad": lambda c, r: c.<feature>.<metot>(r)}
            if not (isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) and isinstance(n.value, _host()._am().ast.Dict)):
                continue
            table = next((t.id for t in (n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target]) if isinstance(t, _host()._am().ast.Name)), "")
            kind = "schedule" if _host()._am().re.search(r"schedul|cron", table, _host()._am().re.I) else "job"
            for k, v in zip(n.value.keys, n.value.values):
                if not (isinstance(k, _host()._am().ast.Constant) and isinstance(k.value, str)) or v is None:
                    continue
                for c in _host()._am().ast.walk(v):
                    chain = _host()._am()._chain(c.func) if isinstance(c, _host()._am().ast.Call) else None
                    feat = next((x for x in (chain or [])[:-1] if x in feats), None)
                    if not feat:
                        continue
                    hit = find_service_method(p.idx, feat, chain[-1])
                    if hit:
                        out.append({"kind": kind, "name": k.value, "file": mod.rel, "line": k.lineno, "func": table,
                                    "where": {hit[1]: hit[0]}})
                        break
        for fn in [n for n in _host()._am().ast.walk(mod.tree) if isinstance(n, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef))]:
            ol = _host()._am().Outline(p.idx, "")
            fields, local = ol.scope(mod, fn, None)
            for c in _host()._am().ast.walk(fn):
                if not isinstance(c, _host()._am().ast.Call):
                    continue
                cname = c.func.id if isinstance(c.func, _host()._am().ast.Name) else c.func.attr if isinstance(c.func, _host()._am().ast.Attribute) else ""
                if not cname[:1].isupper():
                    continue
                kw = {k.arg: k.value for k in c.keywords if k.arg}
                label = kw.get("name") or (c.args[0] if c.args else None)
                if not (isinstance(label, _host()._am().ast.Constant) and isinstance(label.value, str)):
                    continue
                refs = ([kw["run"]] if "run" in kw else []) + [v for v in [*c.args[1:], *kw.values()] if isinstance(v, _host()._am().ast.Attribute)]
                for ref in refs:
                    t = ol._callee(mod, ref, fields, local)
                    if t and t[1] and "." in t[1]:
                        kind = "schedule" if _host()._am().re.search(r"schedul|cron|periodic", cname, _host()._am().re.I) else "job"
                        out.append({"kind": kind, "name": label.value, "file": mod.rel, "line": c.lineno,
                                    "func": cname, "where": {t[1]: t[0]}})
                        break
    p.__dict__["_worker_entries"] = out
    return out

def unit_entries(p: "Project") -> list[dict]:
    """Standart giriş yüzeylerinin tabloları (EVENTS, CHANNELS, TOOLS, TOPICS, COMMANDS): {"ad": lambda c, x: c.<feature>.<metot>(...)}."""
    out = []
    feats = set(p.cfg.inventory.get("features", []))
    for d, u in (p.cfg.units or {}).items():
        if not u.get("table") or not u.get("handlers") or u.get("kind") in (None, "http", "job", "schedule"):
            continue
        for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
            if not mod.path.startswith(f"{d}/{u['handlers']}/") or mod.is_pkg:
                continue
            provider = mod.path.rsplit("/", 1)[1]
            for n in mod.tree.body:
                if not (isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) and isinstance(n.value, _host()._am().ast.Dict) and any(
                        isinstance(t, _host()._am().ast.Name) and t.id == u["table"] for t in (n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target]))):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if not (isinstance(k, _host()._am().ast.Constant) and isinstance(k.value, str)) or v is None:
                        continue
                    for c in _host()._am().ast.walk(v):
                        chain = _host()._am()._chain(c.func) if isinstance(c, _host()._am().ast.Call) else None
                        feat = next((x for x in (chain or [])[:-1] if x in feats), None)
                        hit = find_service_method(p.idx, feat, chain[-1]) if feat else None
                        if hit:
                            name = f"{provider} {k.value}" if u.get("named") == "provider" else k.value
                            out.append({"kind": u["kind"], "name": name, "file": mod.rel, "line": k.lineno,
                                        "func": u["table"], "where": {hit[1]: hit[0]}})
                            break
    return out

def find_service_method(idx: "Index", feature: str, meth: str) -> tuple[str, str] | None:
    """Feature'da bu adlı metodu olan tek sınıf (önce *Service): (modül, Sınıf.metot)."""
    hits = [(m.path, f"{c.name}.{meth}") for m in idx.mods.values()
            if m.path == f"features/{feature}" or m.path.startswith(f"features/{feature}/")
            for c in m.classes.values() if any(isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and f.name == meth for f in c.body)]
    hits = sorted(set(hits))
    svc = [h for h in hits if h[1].split(".")[0].endswith("Service")]
    return (svc or hits)[0] if len(svc or hits) == 1 else None

def entries(p: "Project") -> list[dict]:
    """Projenin bütün girişleri tek listede: {kind, name, file, line, func, where{Sınıf.metot: modül}, guards?}."""
    cache = p.__dict__.get("_entries")
    if cache is not None:
        return cache
    out = [{"kind": "http", "name": f"{r['method']} {(r['prefix'] or '') + r['path']}", "file": r["file"], "line": r["line"],
            "func": r.get("func", ""), "where": r.get("where", {}), "guards": r.get("guards", [])} for r in p.routes]
    out += cli_entries(p) + worker_entries(p) + unit_entries(p)
    p.__dict__["_entries"] = out
    return out

def entry_feature(e: dict) -> dict[str, str]:
    """Girişin hedeflerinden feature'dakiler: Sınıf.metot -> feature."""
    out = {}
    for name, path in e["where"].items():
        parts = path.split("/")
        if parts[0] == "features" and len(parts) >= 2:
            out[name] = parts[1]
    return out
