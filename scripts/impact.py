"""Plan, etki ve yüzey imzaları.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import subprocess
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


ORDER = {"lib": 1, "infra": 2, "features": 3, "servis": 4, "adım": 5, "dal": 5, "giriş": 6, "test": 7}


def plan(p: _am().Project, target: str | None) -> list[tuple[int, str, str, str]]:
    items: dict[tuple[str, str], set[str]] = {}

    def need(kind: str, what: str, flow: str) -> None:
        items.setdefault((kind, what), set()).add(flow)

    for f in p.select(target):
        if _am().schema_problems(p.cfg, f):
            need("servis", f"{f['file']}#{f['key']}: şema hatası, önce düzelt", f["id"])
            continue
        spec = f["spec"]
        for s in [s for s in spec["steps"] if s.get("uses")]:
            layer, pkg, detail = _am().USES.match(s["uses"]).groups()
            if not any(r.startswith(f"{layer}/{pkg}/") or r == f"{layer}/{pkg}.py" for r in p.rels):
                need(layer, f"{layer}/{pkg} paketi yok", f["id"])
            elif detail and not any(f"{layer}/{pkg}/{d}/{detail}.py" in p.rels for d in _am().DATA_DIRS):
                need("infra", f"{layer}/{pkg}: '{detail}' veri modülü yok", f["id"])
        d = p.derive(f)
        if d["service"] is None:
            parts = _am().flow_file_parts(f["file"]) or (f["feature"], [f["feature"]])
            where = "/".join(["features", f["feature"], *([] if parts[1] == [f["feature"]] else parts[1])])
            need("servis", f"{spec['service']} yok ({where}/service.py; yer akış dosyasının yolundan)", f["id"])
        else:
            for u in [u for u in spec["steps"] if u.get("uses")]:
                if not _am().present(u["uses"], d["deps"]):
                    need("adım", f"{spec['service']}: '{u.get('do') or u.get('call') or ''}' ({u['uses']}) kodda yok", f["id"])
            for e in _am().served_errors(spec):   # from: entry dalını girişin bağımlılığı atar; çağrılan feature'dan geçen dal da atılmıştır
                if e not in d["codes"] and e not in (d.get("via") or []):
                    need("dal", f"{spec['service']}: {e} dalı kodda yok", f["id"])
        known = _am().error_codes(p.idx, f["feature"])
        anywhere = set(_am()._code_values(p.idx, f["feature"], anywhere=True)) if _am().entry_errors(spec) else set()
        for oc in spec["outcomes"].values():
            if oc.get("from") == "entry" and oc.get("error") in anywhere:
                continue   # kod kimlik feature'ında ya da core'da
            if oc.get("error") and (known is None or oc["error"] not in known):
                need("servis", f"features/{f['feature']}/errors.py: {oc['error']} hata kodu yok", f["id"])
        ok, detail = p.entry_status(f)
        if ok is False:
            need("giriş", detail, f["id"])
        if p.entry_kind(str(spec.get("entry") or "")) in set(p.cfg.core.get("http_borne") or []):
            status = p.http_status() or {}
            values: dict = {}
            for oc in spec["outcomes"].values():
                if oc.get("error") and _am().branch_values(p.idx, f["feature"], oc, values).get(str(oc["error"]), str(oc["error"])) not in status:
                    need("giriş", f"interface/http/errors.py STATUS: {oc['error']} -> HTTP durumu", f["id"])
        for name, oc in spec["outcomes"].items():
            if not p.tests.get(str(oc["test"])):
                need("test", f"{oc['test']} ({name})", f["id"])
    rows = [(ORDER.get(k, 9), k, w, ", ".join(sorted(fl))) for (k, w), fl in items.items()]
    return sorted(rows)


def changed_files(cfg, base: str) -> list[str]:
    res = _am().subprocess.run(["git", "diff", "--name-only", "--relative", "--no-renames", base], cwd=cfg.project, capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError(f"git diff başarısız: {res.stderr.strip()}")
    extra = _am().subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=cfg.project, capture_output=True, text=True).stdout
    return sorted({*res.stdout.split(), *extra.split()})


def _signatures(idx: _am().Index, pkg: str) -> dict[str, str]:
    mod = idx.by_path.get(pkg)
    if mod is None:
        return {}
    out = {}
    for name in mod.all or []:
        d_mod, node = idx.definition(*idx.resolve(pkg, name))
        if isinstance(node, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)):
            out[name] = _arrow(node)
        elif isinstance(node, _am().ast.ClassDef):
            out[name] = _class_shape(node)
        else:
            out[name] = "?"
    return out


def _class_shape(node: _am().ast.ClassDef) -> str:
    """Sınıfın dışa görünen biçimi: genel yöntemler ve kurucu imzaları, alanlar, sınıf düzeyi adlar (Enum üyeleri; değerleri değil)."""
    meths = sorted(f"{f.name}({_arrow(f)})" for f in node.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))
                   and (not f.name.startswith("_") or f.name == "__init__"))
    fields = sorted(_am().ast.unparse(f) for f in node.body if isinstance(f, _am().ast.AnnAssign))
    names = sorted(t.id for f in node.body if isinstance(f, _am().ast.Assign) for t in f.targets if isinstance(t, _am().ast.Name))
    return "|".join(meths + fields + names)


def _arrow(f) -> str:
    return _am().ast.unparse(f.args) + "->" + (_am().ast.unparse(f.returns) if f.returns else "")


def base_index(cfg, base: str, pkgs: set[str]) -> _am().Index:
    """Tabandaki yalnız verilen paketlerin dosyaları (yüzey karşılaştırması için yeter)."""
    rels = [r for r in base_rels(cfg, base) if _am().pkg_key(r.removesuffix(".py").removesuffix("/__init__")) in pkgs]
    return _am().Index(cfg, base_reader(cfg, base)).load(rels)


def op_signatures(idx: _am().Index, pkg: str) -> dict[str, str]:
    """Paketin dışa açtığı işlemler tek tek (sınıfın her genel yöntemi ayrı): yeni yöntem eklemek var olanı değiştirmez.
    Kurucu ve alan değişikliği burada görünmez (sınıf bütün olarak _signatures'ta)."""
    mod = idx.by_path.get(pkg)
    nodes = [idx.definition(*idx.resolve(pkg, name))[1] for name in (mod.all or [])] if mod else []
    for m in idx.by_path.values():   # __all__ dışındaki genel sınıf ve işlevler de (depoya UnitOfWork'ten ulaşılsa da)
        if m.path == pkg or m.path.startswith(pkg + "/"):
            nodes += [n for n in [*m.classes.values(), *m.funcs.values()] if not n.name.startswith("_")]
    out = {}
    for node in nodes:
        name = getattr(node, "name", None)
        if isinstance(node, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)):
            out[name] = _arrow(node)
        elif isinstance(node, _am().ast.ClassDef):
            out |= {f"{name}.{f.name}": _arrow(f) for f in node.body
                    if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and not f.name.startswith("_")}
    return out


def base_reader(cfg, base: str):
    prefix = cfg.src.relative_to(cfg.project).as_posix()

    def read(rel: str) -> str:
        res = _am().subprocess.run(["git", "show", f"{base}:./{prefix}/{_am()._real(cfg, rel)}"], cwd=cfg.project, capture_output=True, text=True)
        if res.returncode != 0:
            raise OSError(rel)
        return res.stdout
    return read


def base_rels(cfg, base: str) -> list[str]:
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    res = _am().subprocess.run(["git", "ls-tree", "-r", "--name-only", base, prefix + "/"], cwd=cfg.project, capture_output=True, text=True)
    reals = [line[len(prefix) + 1:] for line in res.stdout.splitlines() if line.endswith(".py")]
    if not _am()._mapped(cfg):
        return reals
    return [x for x in (cfg.view.logical(r) for r in reals) if x]


def src_pkgs(cfg, files: list[str]) -> set[str]:
    """Kaynak kökündeki değişen dosyaların paket anahtarları (infra/x, lib/y, ...)."""
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    src_prefix = "" if src_prefix == "./" else src_prefix
    out = set()
    for f in files:
        if f.startswith(src_prefix):
            rel = f[len(src_prefix):]
            rel = (cfg.view.logical(rel) or rel) if _am()._mapped(cfg) else rel
            if key := _am().pkg_key(rel.removesuffix(".py")):
                out.add(key)
    return out


def impact(p: _am().Project, files: list[str], base: str | None, behavior: bool = False) -> dict:
    """Değişikliğin seçtiği akışlar ve testler. Yüzeyi değişen paketin (ya da `behavior`: imzası aynı, davranışı değişen
    işin paketlerinin) kullanıcıları geçişli alınır: core → lib → feature zincirinde feature akışı da seçilir. Seçilen
    test dosyası bütün takımın (en az 20 dosya) yarısını geçerse bütün takım koşar."""
    cfg = p.cfg
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    troot = _am().tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_pkgs: set[str] = set()
    tests: set[str] = set()
    notes: list[str] = []
    for f in files:
        if f.startswith(_am().FLOWS_DIR + "/") and f.endswith(".yaml"):
            parts = _am().flow_file_parts(f)
            changed_pkgs.add(f"features/{parts[0] if parts else _am().Path(f).stem}")
        elif f.startswith(src_prefix):
            changed_pkgs |= src_pkgs(cfg, [f])
        elif f.startswith(troot) and _am().Path(f).name.startswith("test_") and (cfg.project / f).exists():
            tests.add(f)
    uses, used = p.graph()
    surface_changed: set[str] = set()
    base_idx = base_index(cfg, base, changed_pkgs) if base else None
    for pkg in changed_pkgs:
        if base_idx is None or _signatures(base_idx, pkg) != _signatures(p.idx, pkg):
            surface_changed.add(pkg)
    if not base:
        notes.append("taban verilmedi: dışa açık yüzey değişmiş sayıldı (fazla test koşar, eksik koşmaz)")
    affected = set(changed_pkgs)
    todo = list(surface_changed | (changed_pkgs if behavior else set()))
    reach: set[str] = set(todo)
    while todo:   # geçişli kullanıcılar
        for user in used.get(todo.pop(), set()) - reach:
            reach.add(user)
            todo.append(user)
    affected |= reach
    touched = changed_pkgs | reach
    for pkg in affected:
        tests |= set(_am().mirror_dirs(cfg, pkg))
    flows = []
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        targets = {str(s.get("uses", "")).split(":")[0] for s in spec.get("steps") or [] if isinstance(s, dict)}
        if f"features/{f['feature']}" in touched or targets & touched:
            flows.append(f["id"])
            for oc in (spec.get("outcomes") or {}).values():
                for h in p.test_hits(f, str(oc.get("test"))) if isinstance(oc, dict) else ():
                    tests.add(_am().node_id(h, str(oc["test"])))
    picked = _whole_suite(cfg, _dedupe(tests), notes)
    return {"changed": sorted(changed_pkgs), "surface_changed": sorted(surface_changed),
            "affected": sorted(affected), "flows": sorted(flows), "tests": picked, "notes": notes}


def _whole_suite(cfg, picked: list[str], notes: list[str]) -> list[str]:
    """Seçim bütün takımın (en az 20 dosya) yarısından çok dosyayı kapsıyorsa bütün takım: seçimin anlamı kalmaz.
    Küçük takımda seçim olduğu gibi kalır (okunur; bütünü zaten ucuz)."""
    root = _am().tests_root(cfg)
    every = [f.relative_to(cfg.project).as_posix() for f in root.rglob("test_*.py")] if root.is_dir() else []
    heads = {t.split("::")[0] for t in picked}
    covered = [f for f in every if f in heads or any(f.startswith(h + "/") for h in heads)]
    if len(every) < 20 or len(covered) * 2 <= len(every):
        return picked
    notes.append(f"seçim {len(covered)}/{len(every)} test dosyası: yarıdan çok, bütün takım koşar")
    return [root.relative_to(cfg.project).as_posix()]


def _dedupe(tests: set[str]) -> list[str]:
    """Klasörün kapsadığı dosya ve düğümleri ele."""
    dirs = sorted(t for t in tests if "::" not in t and not t.endswith(".py"))
    out = []
    for t in sorted(tests):
        if any(t != d and (t.startswith(d + "/")) for d in dirs):
            continue
        out.append(t)
    return out

