"""Kavram haritası, çapa ve komut çıktıları.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


# ── Komut çıktıları ──────────────────────────────────────────────────────────────────────────
def chain_order(idx: _am().Index, path: str, var: str) -> list[str]:
    """Giriş dosyasındaki VAR = [a, b.c, "d"] listesinin sırası (ilk ad)."""
    mod = idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, _am().ast.Assign) and any(isinstance(t, _am().ast.Name) and t.id == var for t in n.targets) and isinstance(n.value, (_am().ast.List, _am().ast.Tuple)):
            out = []
            for e in n.value.elts:
                x = e
                while isinstance(x, (_am().ast.Attribute, _am().ast.Call)):
                    x = x.value if isinstance(x, _am().ast.Attribute) else x.func
                out.append(x.id if isinstance(x, _am().ast.Name) else str(x.value) if isinstance(x, _am().ast.Constant) else "?")
            return out
    return []


def entry_map(p: "Project") -> list[str]:
    """Girişler: her yüzeyin zinciri ve oradan giren akışlar (dışarı açılan her şey tek yerde)."""
    units = p.cfg.units or {}
    present = [d for d in units if any(m.path == d or m.path.startswith(d + "/") for m in p.idx.mods.values())]
    if not present:
        return []
    kernel = chain_order(p.idx, "interface/http/server", "MIDDLEWARE")
    by_unit: dict[str, list[str]] = {d: [] for d in present}
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        entry = str(spec.get("entry") or "")
        kind = p.entry_kind(entry) if entry else ""
        d = None
        if kind == "http":
            r = _am().match_route(p.routes, entry)
            d = "/".join(r["file"].split("/")[-4:-2]) if r else None
            d = d if d in by_unit else None
        elif kind in ("job", "schedule"):
            d = "worker"
        else:
            d = next((u for u, spec_u in units.items() if spec_u.get("kind") == kind), None)
        if d in by_unit:
            by_unit[d].append(f"{entry} → {f['id']}")
    out = ["girişler (dışarı açılan her şey):"]
    status = p.http_status()
    for d in present:
        u = units[d]
        var = "RUNTIME" if d == "worker" else "MIDDLEWARE"
        own = chain_order(p.idx, f"{d}/{u['entry'][:-3]}", var)
        if d == "interface/http":
            out.append(f"  {d:20} çekirdek zincir: {' → '.join(kernel) or '-'}" + (f" · hata tablosu: {len(status)} kod" if status is not None else " · hata tablosu YOK"))
            continue
        prefix = _am().module_const(p.idx, f"{d}/app", "PREFIX")
        head = (f"{prefix} " if prefix else "") + "zincir: " + " → ".join(
            (["(çekirdek)"] if u.get("kind") in (p.cfg.core.get("http_borne") or []) else []) + own) if (own or u.get("kind") in (p.cfg.core.get("http_borne") or [])) else "zincir: -"
        out.append(f"  {d:20} {head}")
        for e in sorted(by_unit[d]):
            out.append(f"      {e}")
    return out


FLOW_CAP = 12  # bundan çok akışı olan feature'da akışlar tek satır; ayrıntı kavram adıyla istenir


# ── kavram haritası ve servis döngüleri ──────────────────────────────────────────────────────────

def _infra_kinds(idx: _am().Index) -> dict[str, str]:
    if "_infra_kinds" in idx.__dict__:
        return idx.__dict__["_infra_kinds"]
    kinds: dict[str, str] = idx.__dict__.setdefault("_infra_kinds", {})
    for m in idx.mods.values():
        parts = m.path.split("/")
        if parts[0] == "infra" and len(parts) >= 2:
            if len(parts) >= 3 and parts[2] in _am().DATA_DIRS:
                kinds[parts[1]] = "data"
            else:
                kinds.setdefault(parts[1], "adapter")
    return kinds


def concept_map(idx: _am().Index, feature: str, max_lines: int = 400) -> dict:
    """Feature'ın kavram haritası (koddan): kavram = feature kökünün alt paketi. levels: her seviye yalnız alttakileri import
    eder (döngüdeki kavramlar aynı seviyede, cycles'ta listelenir); seviye içi alfabetik. Elle yazılmaz."""
    root = f"features/{feature}"
    mods = [m for m in idx.mods.values() if m.path.startswith(root + "/")]

    def concept_of(path: str) -> str | None:
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != "features" or parts[1] != feature:
            return None
        if len(parts) == 3 and not (path in idx.by_path and idx.by_path[path].is_pkg):
            return None   # kökteki modül (schema, helpers, errors…): kavram değil
        return parts[2]

    names = sorted({c for m in mods for c in [concept_of(m.path)] if c})
    if not names:
        return {}
    edges = _am()._internal_edges(idx, mods, concept_of)
    comps = _am()._sccs(names, edges)
    comp_of = {n: i for i, comp in enumerate(comps) for n in comp}
    level: dict[int, int] = {}

    def lvl(i: int) -> int:
        if i in level:
            return level[i]
        deps = {comp_of[d] for n in comps[i] for d in edges.get(n, ()) if comp_of[d] != i}
        level[i] = 1 + max((lvl(d) for d in deps), default=-1)
        return level[i]

    levels: list[list[str]] = []
    for i, comp in enumerate(comps):
        k = lvl(i)
        while len(levels) <= k:
            levels.append([])
        levels[k] += comp
    levels = [sorted(row) for row in levels]
    infra = _infra_kinds(idx)

    def adapters(ms: list[_am().Module]) -> set[str]:
        out = set()
        for m in ms:
            for tpath, tname in m.imports.values():
                parts = idx.resolve(tpath, tname)[0].split("/")
                if parts[0] == "infra" and len(parts) >= 2 and infra.get(parts[1]) == "adapter":
                    out.add(f"infra/{parts[1]}")
        return out

    scheduled = idx.__dict__.get("_scheduled")   # worker'ın (kuyruk, saat) ve runner'ların doğrudan kullandığı modüller
    if scheduled is None:
        scheduled = set()
        for m in idx.mods.values():
            if m.path.split("/")[0] == "worker" or m.path.endswith("/runner"):
                scheduled |= {p for tp, tn in m.imports.values() for p in (tp, idx.resolve(tp, tn)[0])}
        idx.__dict__["_scheduled"] = scheduled
    items: dict[str, dict] = {}
    for c in names:
        base = f"{root}/{c}"
        svc = idx.by_path.get(f"{base}/service")
        item: dict = {}
        if svc is not None:
            lines = _am().code_line_set(svc.text, svc.tree)
            item["lines"] = len(lines)
            item["classes"] = {k: _am()._span(lines, n) for k, n in svc.classes.items() if not k.startswith("_")}
            meths = [(f"{k}.{f.name}", _am()._span(lines, f)) for k, n in svc.classes.items()
                     for f in n.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))]
            meths += [(n.name, _am()._span(lines, n)) for n in svc.funcs.values()]
            top = sorted(meths, key=lambda x: (-x[1], x[0]))[:3]
            if top:
                item["longest"] = dict(top)
        if f"{base}/runner" in idx.by_path:
            item["runner"] = True
        parent = adapters([svc] if svc is not None else [])
        subs: dict[str, list[str]] = {}
        for s in sorted({m.path.split("/")[3] for m in mods if m.path.startswith(base + "/") and len(m.path.split("/")) >= 5}):
            sm = [m for m in mods if m.path.startswith(f"{base}/{s}/")]
            why = []
            if any(m.path.endswith("/runner") or m.path in scheduled for m in sm):
                why.append("schedule")
            why += sorted(adapters(sm) - parent)
            ssvc = idx.by_path.get(f"{base}/{s}/service")
            if ssvc is not None and item.get("lines", 0) + _am().code_lines(ssvc.text, ssvc.tree) > max_lines:
                why.append("size")   # üst kavramın servisine katılsa sınır aşılır
            subs[s] = why or ["?"]
        if subs:
            item["subs"] = subs
        items[c] = item
    return {"levels": levels, "cycles": [c for c in comps if len(c) > 1], "items": items}


def _max_lines(cfg) -> int:
    svc = ((cfg.core.get("contract") or {}).get("service") or {})
    return int(svc.get("max_lines") or 400)


def concept_lines(cmap: dict, folders: int) -> list[str]:
    """Kavram haritasının kısa hali (çapa): seviye başına bir satır."""
    if not cmap:
        return []
    cyc = cmap["cycles"]
    head = f"  {len(cmap['items'])} kavram · {folders} klasör · " + (
        "döngü: " + "; ".join(" ↔ ".join(c) for c in cyc) if cyc else "döngü yok")
    out = [head]
    for i, row in enumerate(cmap["levels"]):
        bits = []
        for c in row:
            n = len(cmap["items"][c].get("subs") or {})
            bits.append(f"{c} ({n} alt)" if n else c)
        out.append(f"  {i:>2}  " + " · ".join(bits))
    return out


def anchor(p: _am().Project, target: str | None, concept: str | None = None, files: bool = False) -> list[str]:
    uses, used = p.graph()
    cfg = p.cfg
    own = cfg.owns
    if not target:
        lines = []
        for layer in ("infra", "lib", "features", "interface"):
            for pkg in cfg.inventory.get(layer, []):
                key = f"{layer}/{pkg}"
                bits = [f"{key:28} {p.purpose(key) or '(amaç yok: __init__ docstring)'}"]
                if layer == "features":
                    out_ = sorted(k for k in uses.get(key, ()) if k.startswith("features/"))
                    if out_:
                        bits.append("→ " + ", ".join(k.split("/")[1] for k in out_))
                    if own.get(pkg):
                        bits.append("veri: " + ", ".join(own[pkg]))
                    n = len([f for f in p.flows if f["feature"] == pkg])
                    if n:
                        bits.append(f"{n} akış")
                else:
                    if layer == "lib" and key in p.idx.by_path:
                        bits.append(f"{_am().libmap().kind(p.idx, key)} · {_am().libmap().purity(p.idx, key)['state']}")
                    by = sorted(k for k in used.get(key, ()) if not k.startswith("interface/"))
                    if by:
                        bits.append("← " + ", ".join(k.split("/")[1] if k.startswith("features/") else k for k in by))
                lines.append("  ·  ".join(bits))
            for pkg in cfg.planned.get(layer, []):   # tasarımda öngörülen, kodu yok: güvenme, görevi açınca kurulur
                bits = [f"{layer + '/' + pkg:28} (planlı: kodu yok)"]
                if layer == "features" and own.get(pkg):
                    bits.append("veri: " + ", ".join(own[pkg]))
                lines.append("  ·  ".join(bits))
        return lines + entry_map(p)
    key = target.strip("/")
    if key.count("/") != 1 or key.split("/")[0] not in ("infra", "lib", "features", "interface"):
        raise ValueError("hedef 'katman/paket' olmalı (ör. features/billing)")
    if key.startswith("lib/") and key in p.idx.by_path:
        return lib_anchor(p, key, concept, files)
    lines = [f"{key}  {p.purpose(key)}"]
    surf = p.surface(key)
    if surf:
        lines.append(f"  yüzey ({len(surf)}): " + ", ".join(surf[:25]) + (" ..." if len(surf) > 25 else ""))
    if used.get(key):
        lines.append("  kullanan: " + ", ".join(sorted(used[key])))
    if uses.get(key):
        lines.append("  kullandığı: " + ", ".join(sorted(uses[key])))
    tests = _am().mirror_dirs(cfg, key)
    if tests:
        lines.append("  testler: " + ", ".join(tests))
    mine = [m for m in sorted(p.idx.mods.values(), key=lambda m: m.rel)
            if (m.path == key or m.path.startswith(key + "/")) and not (m.is_pkg and m.path == key)]
    cmap = concept_map(p.idx, key.split("/")[1], _max_lines(cfg)) if key.startswith("features/") else {}
    if cmap:
        folders = len({m.rel.rsplit("/", 1)[0] for m in mine})
        lines.append("  kavramlar (seviye: yalnız alttakileri import eder):")
        lines += ["  " + x for x in concept_lines(cmap, folders)]
    if files or not cmap:
        lines.append("  dosyalar:")
        lines += [f"    {mod.rel:52} {mod.doc}" for mod in mine]
    elif not concept:
        lines.append(f"  dosyalar ({len(mine)}): nightshift layout anchor {key} --files")
    flows = [f for f in p.flows if f["feature"] == key.split("/")[1]] if key.startswith("features/") else []
    if concept:
        want = concept.replace("/", ".")
        flows = [f for f in flows if f["name"].startswith(want + ".") or f["id"] == want or f["name"] == want]
        if not flows:
            raise ValueError(f"{key}: '{concept}' kavramında akış yok")
        lines = [f"{key}  {concept}: {len(flows)} akış"]
    elif len(flows) > FLOW_CAP:
        groups: dict[str, list[str]] = {}
        for f in flows:
            groups.setdefault(f["name"].rsplit(".", 1)[0], []).append(f["key"])
        lines.append(f"  akışlar ({len(flows)}); ayrıntı: nightshift layout anchor {key} <kavram>")
        for name, ids in groups.items():
            lines.append(f"    {name:20} {', '.join(ids)}")
        return lines
    for f in flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        d = p.derive(f)
        try:
            ok, detail = p.entry_status(f)
        except (KeyError, AttributeError):
            ok, detail = False, ""
        lines.append(f"  akış {f['id']}")
        lines.append(f"    giriş   {detail if ok else str(spec.get('entry')) + '  (kodda yok)'}")
        lines.append(f"    servis  {spec.get('service')}  {d['service'] or '(kodda yok)'}")
        lines.append(f"    adımlar " + " → ".join(d["deps"] or [s.get('uses', '?') + '?' for s in spec.get('steps') or [] if isinstance(s, dict)]))
        for name, oc in (spec.get("outcomes") or {}).items():
            if not isinstance(oc, dict):
                continue
            hit = p.test_hit(f, str(oc.get("test")))
            where = f"{hit[0]}:{hit[2]}" if hit else "(test yok)"
            what = oc.get("error") or oc.get("returns") or ""
            lines.append(f"    {name:12} {what:28} {oc.get('test')}  {where}")
    return lines


def lib_anchor(p: _am().Project, key: str, stage: str | None = None, files: bool = False) -> list[str]:
    """lib paketinin tek ekranlık özeti: tür, saflık, cephe, portlar, aşamalar (ya da konu modülleri), kullananlar.
    stage verilirse yalnız o aşamanın modülleri."""
    lm, idx = _am().libmap(), p.idx
    mine = [m for m in sorted(idx.mods.values(), key=lambda m: m.rel) if m.path.startswith(key + "/")]
    if stage:
        base = f"{key}/{stage.strip('/')}"
        rows = [m for m in mine if m.path == base or m.path.startswith(base + "/")]
        if not rows:
            raise ValueError(f"{key}: '{stage}' aşaması ya da modülü yok (olanlar: {', '.join(lm.stages(idx, key) or lm.helpers(idx, key))})")
        out = [f"{key}  {stage}: {len(rows)} modül"]
        out += [f"    {m.rel:52} {_am().code_lines(m.text, m.tree):>4}  {m.doc}" for m in rows]
        return out
    pur = lm.purity(idx, key)
    out = [f"{key}  {p.purpose(key)} · {lm.kind(idx, key)} · {pur['state']}"]
    surf = lm.surface(idx, key)
    for name in surf["facade"]:
        path, sym = idx.resolve(key, name)
        mod = idx.by_path.get(path)
        cls = mod.classes.get(sym) if mod and sym else None
        init = next((f for f in cls.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == "__init__"), None) if cls else None
        args = ", ".join(a.arg for a in init.args.args[1:] + init.args.kwonlyargs) if init else ""
        out.append(f"  cephe: {name}({args})")
    if surf["functions"]:
        out.append(f"  kararlar ({len(surf['functions'])}): " + ", ".join(surf["functions"][:12]) + (" ..." if len(surf["functions"]) > 12 else ""))
    ports = lm.ports(idx, key)
    for i, (name, v) in enumerate(sorted(ports.items())):
        impl = ", ".join(x.rsplit(":", 1)[-1] + (f" ({_am().pkg_key(x.split(':')[0][:-3]) or ''})" if x != "bilinmiyor" else "") for x in v["implemented_by"])
        out.append(f"  {'portlar: ' if i == 0 else '         '}{name} ← {impl}" + (f" · test: {', '.join(v['test_double'])}" if v["test_double"] else ""))
    for e in pur["exceptions"]:
        out.append(f"  istisna: {e}")
    if pur.get("violations"):
        out.append("  saflık ihlali (L1): " + ", ".join(pur["violations"]))
    smap = lm.stage_map(idx, am_self(), key)
    if "stages" in smap:
        s = smap["stages"]
        cyc = "; ".join(" ↔ ".join(c) for c in s["cycles"]) or "döngü yok"
        out.append(f"  aşamalar (seviye: yalnız alttakileri kullanır): {len(s['items'])} aşama · {cyc}")
        out += [f"    {i:>2}  " + " · ".join(row) for i, row in enumerate(s["levels"])]
        if s.get("facade"):
            out.append(f"  cephe: {s['facade']['lines']} kod satırı" + (f" · kapıyı atlıyor: {', '.join(s['facade']['reaches_inside'])}" if s["facade"]["reaches_inside"] else ""))
    else:
        s = smap["modules"]
        out.append(f"  konu modülleri: " + " · ".join(f"{n} ({v['lines']})" for n, v in s["items"].items())
                   + (" · döngü: " + "; ".join(" ↔ ".join(c) for c in s["cycles"]) if s["cycles"] else ""))
    _, used = p.graph()
    if used.get(key):
        out.append("  kullanan: " + ", ".join(sorted(used[key])))
    if files:
        out.append("  dosyalar:")
        out += [f"    {m.rel:52} {m.doc}" for m in mine]
    else:
        out.append(f"  ayrıntı: nightshift layout anchor {key} <aşama> · dosyalar ({len(mine)}): --files")
    return out


def am_self():
    """libmap'in kullandığı archmap fonksiyonları (modül sys.modules'a kaydedilmeden yüklenir)."""
    from types import SimpleNamespace
    return SimpleNamespace(_type_only=_am()._type_only, _internal_edges=_am()._internal_edges, _sccs=_am()._sccs, _cycle_path=_am()._cycle_path,
                           code_lines=_am().code_lines, pkg_key=_am().pkg_key)
