"""Taslak: akış dosyaları.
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


def _do_text(dep: str, calls: list[str]) -> str:
    calls = [c for c in calls if "." in c and not c.rpartition(".")[2][:1].isupper()] or calls   # kurucu değil, çağrılan metot
    if calls:
        return ", ".join(calls[:2]) + (f" (+{len(calls) - 2})" if len(calls) > 2 else "")
    layer, _, rest = dep.partition("/")
    return f"{rest} kullan"

def _concept(mod: "Module", feature: str) -> list[str]:
    parts = mod.path.split("/")[2:]
    return parts if mod.is_pkg else parts[:-1]

def draft(p: _am().Project, feature: str) -> str:
    """Taslağın tek metin hâli (ekrana basmak için): dosya başına bölüm."""
    files = draft_files(p, feature)
    if not files:
        return f"# {feature.removeprefix('features/')}: taslak çıkacak yeni giriş yok\n"
    return "\n".join(f"# ═══ {rel}\n{text}" for rel, text in files.items())

def draft_files(p: _am().Project, feature: str) -> dict[str, str]:
    """Akış taslağı, kavram dosyası başına: {arch/flows/<feature>/<kavram yolu>.yaml: metin}.
    Akış taslağı, girişten aşağı: her giriş (HTTP, CLI, iş, zamanlanmış iş) -> bu feature'da çağırdığı servis metodu ->
    adımlar (çağrılan Sınıf.metot ve veri) -> dallar (dönen değer, yazılan veri, hata kodları) -> tahmini testler.
    Girişi olmayan metot akış değildir (başka akışın adımıdır); başlıkta sayılır. İnsan gözden geçirir."""
    feature = feature.removeprefix("features/")
    if feature not in p.cfg.inventory.get("features", []):
        raise ValueError(f"feature envanterde yok: {feature}")
    known = {(str(f["spec"].get("entry")), str(f["spec"].get("service"))) for f in p.flows if isinstance(f["spec"], dict)}
    usable = _branch_tests(p.tests)
    tests = {name: hits for name, hits in usable.items() if any(f"/features/{feature}/" in "/" + h[0] for h in hits)}
    if _host()._am()._mapped(p.cfg):  # testler aynalı değil: feature'ın gerçek modüllerini import eden test dosyaları
        tests = {name: hits for name, hits in usable.items() if any(_tests_feature(p, h[0], feature) for h in hits)}
    words = _host()._test_words(p, tests)
    values = _host()._code_values(p.idx, feature)
    own = _host()._am().owners(p.cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feature, "shared")}
    blocks: dict[str, list[str]] = {}   # kavram yolu + kısa ad (noktalı) -> satırlar
    served: set[str] = set()
    assigned: dict[str, str] = {}   # test -> akış anahtarı (aynı test iki akışa verilmez)
    for e in _host().entries(p):
        for service, feat in _host().entry_feature(e).items():
            if feat != feature:
                continue
            served.add(service)
            entry = e["name"] if e["kind"] == "http" else f"{e['kind']} {e['name']}"
            if (entry, service) in known:
                continue
            home = p.idx.by_path.get(e["where"].get(service, ""))
            mod, cls, fn = _host()._am().find_method(p.idx, feature, service, _concept(home, feature) if home else None)
            if fn is None:
                continue
            concept = _concept(mod, feature)
            where = concept or [feature]
            short, n = fn.name, 2
            while ".".join([*where, short]) in blocks:
                short, n = f"{fn.name}_{n}", n + 1
            key = ".".join([*where, short])
            ol = _host()._am().Outline(p.idx, feature)
            ol.walk_function(mod, fn, cls)
            near = tests
            if concept:  # önce servisin kendi alt kavramının aynası
                mark = "/" + "/".join(["features", feature, *concept]) + "/"
                near = {t: h for t, h in tests.items() if any(mark in "/" + x[0] for x in h)} or tests
            by_path = _path_tests(p, entry) if e["kind"] == "http" else {}
            blocks[key] = _draft_flow(p, near, words, values, ol, fn, short, entry, service, mine, assigned, by_path)
    skipped = sorted(f"{c.name}.{f.name}" for mod in p.idx.mods.values()
                     if mod.path == f"features/{feature}" or mod.path.startswith(f"features/{feature}/")
                     for c in mod.classes.values() if c.name.endswith(("Service", "Runner"))
                     for f in c.body if isinstance(f, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef))
                     and not f.name.startswith("_") and f"{c.name}.{f.name}" not in served)
    if not blocks:
        return {}
    by_file: dict[str, list[str]] = {}
    for key in sorted(blocks):
        by_file.setdefault(_host()._am().flow_file_of(f"{feature}.{key}"), []).append(key)
    out = {}
    for rel, keys in by_file.items():
        missing = sum(line.count("test: TODO") for k in keys for line in blocks[k])
        lines = [f"# {feature}/{rel[len(_host()._am().FLOWS_DIR) + len(feature) + 2:-5]}: {len(keys)} akış (her biri bir girişten), "
                 f"testi bulunamayan dal: {missing}",
                 "# writes: depo metodunun adından tahmin (add/create/update/delete...); returns: servis imzasından."]
        if rel == next(iter(by_file)):
            lines.append(f"# girişsiz servis metodu (akış değil, başka akışların adımı): {len(skipped)}"
                         + (f" — {', '.join(skipped[:8])}{' …' if len(skipped) > 8 else ''}" if skipped else ""))
        for k in keys:
            lines += [""] + blocks[k]
        out[rel] = "\n".join(lines) + "\n"
    return out

def _all_test_words(p: _am().Project) -> dict[str, set[str]]:
    cache = p.__dict__.get("_all_test_words")
    if cache is None:
        cache = p.__dict__["_all_test_words"] = _host()._test_words(p, p.tests)
    return cache

def _path_tests(p: _am().Project, entry: str) -> dict[str, set[str]]:
    """Gövdesinde bu ucun yolu geçen testler (f-string değişkenleri ve yol parametreleri joker) -> sözcükleri."""
    method, _, path = entry.partition(" ")
    route = [x for x in path.split("/") if x]
    out = {}
    usable = _branch_tests(p.tests)
    for name, ws in _all_test_words(p).items():
        if name not in usable:
            continue
        for w in ws:
            if not w.startswith("/"):
                continue
            seg = [x for x in w.split("?")[0].split("/") if x]
            if len(seg) == len(route) and all(a == b or a.startswith("{") or b.startswith("{") for a, b in zip(route, seg)):
                out[name] = ws
                break
    return out

def _branch_tests(tests: dict) -> dict:
    """Dal testi adayı olabilecek testler: canlı ortam isteyen gruplardaki dosyalar düşer."""
    out = {}
    for name, hits in tests.items():
        keep = [h for h in hits if not (set(str(h[0]).split("/")[:-1]) & _host().LIVE_GROUPS)]
        if keep:
            out[name] = keep
    return out

def _pick(names: list[str], meth: str) -> tuple[str, str]:
    """Adaylardan tek test: tekse o; değilse adı metodu söyleyen tek aday; yoksa eksik + ipucu."""
    if len(names) == 1:
        return names[0], ""
    narrow = [n for n in names if f"_{meth}" in n]
    if len(narrow) == 1:
        return narrow[0], ""
    return "TODO", ", ".join(sorted(names)[:4])

def _draft_flow(p, tests, words, values, ol, fn, key, entry, service, mine, assigned, by_path=None) -> list[str]:
    """Tek akış bloğu: giriş, servis, adımlar ve dallar (tahmini testlerle)."""
    meth = fn.name
    mod, cls, _ = _host()._am().find_method(p.idx, ol.feature, service)
    rows = _host()._am().Steps(p.idx, ol.feature).run(mod, fn, cls)
    writes = []
    for r in rows:
        data = str(r.get("uses", "")).partition(":")[2]
        if data and (mine is None or data in mine) and any(
                c.strip().rpartition(".")[2].split("_")[0] in _host().WRITE_VERBS for c in str(r.get("call", "")).split(",")):
            r["writes"] = [data]
            writes.append(data)
    writes = list(dict.fromkeys(writes))
    lines = [f"{key}:", f"  entry: {entry}", f"  service: {service}"]
    doc = _host()._am()._doc(fn)
    if doc:
        lines.append(f"  # {doc}")
    lines += ["  steps:", *[f"    - {_host()._am().step_text(r)}" for r in rows]] if rows else ["  steps: []"]
    ret = _host()._am().ast.unparse(fn.returns) if fn.returns is not None else ""
    ret = "" if ret in ("None", "'None'") else ret
    lines.append("  outcomes:")
    code_words = {w for c in ol.codes for w in (c, c.lower(), values.get(c)) if w}
    branch = {}
    by_path = {t: w for t, w in (by_path or {}).items() if t not in assigned}
    for code in ol.codes:
        test, hint = _host()._guess_test(tests, meth, code, set(assigned), words=words, value=values.get(code))
        if test == "TODO" and by_path:  # uç yolunu çağıran ve bu hata kodunu söyleyen test
            marks = {code, code.lower(), values.get(code)} - {None}
            test, more = _pick([t for t, w in by_path.items() if w & marks], meth)
            hint = more or hint
        branch[code] = (test, hint)
    taken = set(assigned) | {v[0] for v in branch.values() if v[0] != "TODO"} | \
        {t for t in tests if words.get(t, set()) & code_words}   # hata kodu geçen test ok dalının testi olamaz
    taken |= {t for t in set(tests) | set(by_path) if _host().NEGATIVE.search(t)}   # adı hata söyleyen test ok dalının testi değil
    ok = _host()._guess_test(tests, meth, None, taken, words=words)
    if ok[0] == "TODO" and by_path:  # uç yolunu çağıran ve hiçbir hata kodu söylemeyen test
        ok = _pick([t for t, w in by_path.items() if t not in taken and not (w & code_words)], meth)
    if ok[0] == "TODO" and ok[1]:  # birden çok olumlu aday: hepsi ok davranışını sınar; ilki yazılır, diğerleri not olur
        names = sorted(ok[1].split(", "), key=lambda n: bool(_host().SILENT.search(n)))   # sessiz dal adayları sona
        ok = (names[0], "diğer ok adayları: " + ", ".join(names[1:]) if names[1:] else "")
    for bname, code, (test, hint) in [("ok", None, ok), *[(c.lower(), c, branch[c]) for c in ol.codes]]:
        if test != "TODO":
            assigned[test] = key
        if hint:
            lines.append(f"    # {hint} (biri sessiz dal olabilir: returns ile ayrı yaz)" if bname == "ok" and hint.startswith("diğer")
                         else f"    # {bname} test adayları: {hint}" + (" (birden çoksa biri büyük olasılıkla sessiz dal: returns ile ayrı yaz)" if bname == "ok" else ""))
        parts = []
        if code:
            parts.append(f"error: {code}")
        if bname == "ok" and ret:
            parts.append(f"returns: {_host()._am().json.dumps(ret)}")
        if bname == "ok" and writes:
            parts.append(f"writes: [{', '.join(writes)}]")
        parts.append(f"test: {test}")
        lines.append(f"    {bname}: {{{', '.join(parts)}}}")
    kind = str(entry).partition(" ")[0].lower()
    if kind in {"post", "put", "patch", "delete", "job", "schedule"} and not ol.codes:
        lines.append("    # yazan giriş (F9): kod atınca gerçek hata kodunu yaz")
        lines.append("    unspecified: {error: unspecified, test: TODO}")
    return lines

def _tests_feature(p: _am().Project, rel: str, feature: str) -> bool:
    cache = p.__dict__.setdefault("_test_imports", {})
    if rel not in cache:
        try:
            tree = _host()._am().ast.parse((p.cfg.project / rel).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            tree = None
        mods = set()
        for n in _host()._am().ast.walk(tree) if tree else ():
            if isinstance(n, _host()._am().ast.ImportFrom) and n.module and not n.level:
                mods.add(n.module)
            elif isinstance(n, _host()._am().ast.Import):
                mods |= {a.name for a in n.names}
        pkg = p.cfg.pkgname
        cache[rel] = {_host()._am()._module(p.cfg, "/".join(m.split(".")[1:])) for m in mods if m.split(".")[0] == pkg}
    return any(m == f"features/{feature}" or m.startswith(f"features/{feature}/") for m in cache[rel])
