"""Girişler ve akış taslağı.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import json

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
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
        if not isinstance(node, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) or (dmod.path, node.name) in seen:
            continue
        seen.add((dmod.path, node.name))
        ol.walk_function(dmod, node, None)
        _follow_depends(idx, dmod, node, ol, depth + 1, seen)


def _depends_names(node) -> list[str]:
    """Bir ifadedeki Depends(f) / Security(f) çağrılarının f adları."""
    out = []
    for c in _am().ast.walk(node) if node is not None else ():
        if isinstance(c, _am().ast.Call) and isinstance(c.func, (_am().ast.Name, _am().ast.Attribute)) and \
                (c.func.id if isinstance(c.func, _am().ast.Name) else c.func.attr) in ("Depends", "Security") and c.args:
            f = c.args[0]
            name = f.id if isinstance(f, _am().ast.Name) else f.attr if isinstance(f, _am().ast.Attribute) else None
            if name:
                out.append(name)
    return out


def _alias_depends(idx: "Index", mod: "Module", name: str, depth: int = 0) -> list[str]:
    """X = Annotated[T, Depends(f)] takma adının f'i (başka modülde tanımlı olabilir)."""
    if depth > 3:
        return []
    for n in mod.tree.body:
        if isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) and n.value is not None and any(
                isinstance(t, _am().ast.Name) and t.id == name for t in (n.targets if isinstance(n, _am().ast.Assign) else [n.target])):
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
        if isinstance(ann, _am().ast.Name):
            out += _alias_depends(idx, mod, ann.id)
    for d in defaults:
        out += _depends_names(d)
    for kw in dec.keywords:
        if kw.arg == "dependencies":
            out += _depends_names(kw.value)
    router = dec.func.value.id if isinstance(dec.func.value, _am().ast.Name) else None
    for n in mod.tree.body:
        if router and isinstance(n, _am().ast.Assign) and any(isinstance(t, _am().ast.Name) and t.id == router for t in n.targets) \
                and isinstance(n.value, _am().ast.Call):
            for kw in n.value.keywords:
                if kw.arg == "dependencies":
                    out += _depends_names(kw.value)
    return list(dict.fromkeys(out))


def _targets(p: "Project", mod: "Module", fn, cls=None) -> dict[str, str]:
    """Fonksiyonun çağırdığı Sınıf.metot'lar -> tanım modülü."""
    ol = _am().Outline(p.idx, "")
    ol.targets, ol.where = set(), {}
    ol.walk_function(mod, fn, cls)
    return dict(ol.where)


def cli_entries(p: "Project") -> list[dict]:
    """argparse (add_parser + set_defaults(handler=f)) ve click/typer (@x.command) komutları."""
    out = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("interface/"):
            continue
        funcs = {f.name: f for f in mod.tree.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))}
        for fn in funcs.values():
            for dec in fn.decorator_list:  # @app.command("ad") / @click.command()
                call = dec if isinstance(dec, _am().ast.Call) else None
                attr = (call.func if call else dec)
                if isinstance(attr, _am().ast.Attribute) and attr.attr == "command":
                    name = call.args[0].value if call and call.args and isinstance(call.args[0], _am().ast.Constant) else fn.name.replace("_", "-")
                    out.append({"kind": "cli", "name": str(name), "file": mod.rel, "line": fn.lineno, "func": fn.name,
                                "where": _targets(p, mod, fn)})
            parsers: dict[str, tuple[str | None, str]] = {}   # değişken -> (üst değişken, komut adı)
            subs: dict[str, str | None] = {}                  # add_subparsers değişkeni -> sahibi parser değişkeni
            for n in _am().ast.walk(fn):
                if isinstance(n, _am().ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], _am().ast.Name) and isinstance(n.value, _am().ast.Call):
                    f = n.value.func
                    if isinstance(f, _am().ast.Attribute) and isinstance(f.value, _am().ast.Name):
                        if f.attr == "add_parser" and n.value.args and isinstance(n.value.args[0], _am().ast.Constant):
                            parsers[n.targets[0].id] = (f.value.id, str(n.value.args[0].value))
                        elif f.attr == "add_subparsers":
                            subs[n.targets[0].id] = f.value.id
            for n in _am().ast.walk(fn):
                if not (isinstance(n, _am().ast.Call) and isinstance(n.func, _am().ast.Attribute) and n.func.attr == "set_defaults"
                        and isinstance(n.func.value, _am().ast.Name) and n.func.value.id in parsers):
                    continue
                handler = next((k.value for k in n.keywords if k.arg in ("handler", "func", "run")), None)
                hname = handler.id if isinstance(handler, _am().ast.Name) else None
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
            if not (isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) and isinstance(n.value, _am().ast.Dict)):
                continue
            table = next((t.id for t in (n.targets if isinstance(n, _am().ast.Assign) else [n.target]) if isinstance(t, _am().ast.Name)), "")
            kind = "schedule" if _am().re.search(r"schedul|cron", table, _am().re.I) else "job"
            for k, v in zip(n.value.keys, n.value.values):
                if not (isinstance(k, _am().ast.Constant) and isinstance(k.value, str)) or v is None:
                    continue
                for c in _am().ast.walk(v):
                    chain = _am()._chain(c.func) if isinstance(c, _am().ast.Call) else None
                    feat = next((x for x in (chain or [])[:-1] if x in feats), None)
                    if not feat:
                        continue
                    hit = find_service_method(p.idx, feat, chain[-1])
                    if hit:
                        out.append({"kind": kind, "name": k.value, "file": mod.rel, "line": k.lineno, "func": table,
                                    "where": {hit[1]: hit[0]}})
                        break
        for fn in [n for n in _am().ast.walk(mod.tree) if isinstance(n, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))]:
            ol = _am().Outline(p.idx, "")
            fields, local = ol.scope(mod, fn, None)
            for c in _am().ast.walk(fn):
                if not isinstance(c, _am().ast.Call):
                    continue
                cname = c.func.id if isinstance(c.func, _am().ast.Name) else c.func.attr if isinstance(c.func, _am().ast.Attribute) else ""
                if not cname[:1].isupper():
                    continue
                kw = {k.arg: k.value for k in c.keywords if k.arg}
                label = kw.get("name") or (c.args[0] if c.args else None)
                if not (isinstance(label, _am().ast.Constant) and isinstance(label.value, str)):
                    continue
                refs = ([kw["run"]] if "run" in kw else []) + [v for v in [*c.args[1:], *kw.values()] if isinstance(v, _am().ast.Attribute)]
                for ref in refs:
                    t = ol._callee(mod, ref, fields, local)
                    if t and t[1] and "." in t[1]:
                        kind = "schedule" if _am().re.search(r"schedul|cron|periodic", cname, _am().re.I) else "job"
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
                if not (isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) and isinstance(n.value, _am().ast.Dict) and any(
                        isinstance(t, _am().ast.Name) and t.id == u["table"] for t in (n.targets if isinstance(n, _am().ast.Assign) else [n.target]))):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if not (isinstance(k, _am().ast.Constant) and isinstance(k.value, str)) or v is None:
                        continue
                    for c in _am().ast.walk(v):
                        chain = _am()._chain(c.func) if isinstance(c, _am().ast.Call) else None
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
            for c in m.classes.values() if any(isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and f.name == meth for f in c.body)]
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


WRITE_VERBS = ("add", "create", "insert", "save", "update", "delete", "remove", "upsert", "put", "set", "mark",
               "record", "store", "append", "write", "bump", "increment", "touch", "revoke", "replace", "clear", "purge")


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
    if _am()._mapped(p.cfg):  # testler aynalı değil: feature'ın gerçek modüllerini import eden test dosyaları
        tests = {name: hits for name, hits in usable.items() if any(_tests_feature(p, h[0], feature) for h in hits)}
    words = _test_words(p, tests)
    values = _code_values(p.idx, feature)
    own = _am().owners(p.cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feature, "shared")}
    blocks: dict[str, list[str]] = {}   # kavram yolu + kısa ad (noktalı) -> satırlar
    served: set[str] = set()
    assigned: dict[str, str] = {}   # test -> akış anahtarı (aynı test iki akışa verilmez)
    for e in entries(p):
        for service, feat in entry_feature(e).items():
            if feat != feature:
                continue
            served.add(service)
            entry = e["name"] if e["kind"] == "http" else f"{e['kind']} {e['name']}"
            if (entry, service) in known:
                continue
            home = p.idx.by_path.get(e["where"].get(service, ""))
            mod, cls, fn = _am().find_method(p.idx, feature, service, _concept(home, feature) if home else None)
            if fn is None:
                continue
            concept = _concept(mod, feature)
            where = concept or [feature]
            short, n = fn.name, 2
            while ".".join([*where, short]) in blocks:
                short, n = f"{fn.name}_{n}", n + 1
            key = ".".join([*where, short])
            ol = _am().Outline(p.idx, feature)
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
                     for f in c.body if isinstance(f, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))
                     and not f.name.startswith("_") and f"{c.name}.{f.name}" not in served)
    if not blocks:
        return {}
    by_file: dict[str, list[str]] = {}
    for key in sorted(blocks):
        by_file.setdefault(_am().flow_file_of(f"{feature}.{key}"), []).append(key)
    out = {}
    for rel, keys in by_file.items():
        missing = sum(line.count("test: TODO") for k in keys for line in blocks[k])
        lines = [f"# {feature}/{rel[len(_am().FLOWS_DIR) + len(feature) + 2:-5]}: {len(keys)} akış (her biri bir girişten), "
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
        cache = p.__dict__["_all_test_words"] = _test_words(p, p.tests)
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


NEGATIVE = re.compile(r"(^|_)(rejects?|rejected|errors?|fails?|failed|invalid|denied|denies|forbidden|unauthori[sz]ed|conflicts?|"
                      r"missing|not_found|unknown|raises|refuses?|blocked|expired|too_|"
                      r"flood(ed|s)?|throttled?|rate_limit(ed)?|limited|locked|exceed(s|ed)?|[45]\d\d)(_|$)")

# Çalışan sunucu ya da yük isteyen test grupları: akış dalının testi olamaz (olağan koşuda çalışmazlar).
LIVE_GROUPS = {"smoke", "load", "perf", "performance", "bench", "benchmark", "stress"}


def _branch_tests(tests: dict) -> dict:
    """Dal testi adayı olabilecek testler: canlı ortam isteyen gruplardaki dosyalar düşer."""
    out = {}
    for name, hits in tests.items():
        keep = [h for h in hits if not (set(str(h[0]).split("/")[:-1]) & LIVE_GROUPS)]
        if keep:
            out[name] = keep
    return out


SILENT = re.compile(r"(^|_)(skips?|skipped|ignores?|noop|nothing|without|already|existing|unchanged|idempotent|again|twice)(_|$)")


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
    mod, cls, _ = _am().find_method(p.idx, ol.feature, service)
    rows = _am().Steps(p.idx, ol.feature).run(mod, fn, cls)
    writes = []
    for r in rows:
        data = str(r.get("uses", "")).partition(":")[2]
        if data and (mine is None or data in mine) and any(
                c.strip().rpartition(".")[2].split("_")[0] in WRITE_VERBS for c in str(r.get("call", "")).split(",")):
            r["writes"] = [data]
            writes.append(data)
    writes = list(dict.fromkeys(writes))
    lines = [f"{key}:", f"  entry: {entry}", f"  service: {service}"]
    doc = _am()._doc(fn)
    if doc:
        lines.append(f"  # {doc}")
    lines += ["  steps:", *[f"    - {_am().step_text(r)}" for r in rows]] if rows else ["  steps: []"]
    ret = _am().ast.unparse(fn.returns) if fn.returns is not None else ""
    ret = "" if ret in ("None", "'None'") else ret
    lines.append("  outcomes:")
    code_words = {w for c in ol.codes for w in (c, c.lower(), values.get(c)) if w}
    branch = {}
    by_path = {t: w for t, w in (by_path or {}).items() if t not in assigned}
    for code in ol.codes:
        test, hint = _guess_test(tests, meth, code, set(assigned), words=words, value=values.get(code))
        if test == "TODO" and by_path:  # uç yolunu çağıran ve bu hata kodunu söyleyen test
            marks = {code, code.lower(), values.get(code)} - {None}
            test, more = _pick([t for t, w in by_path.items() if w & marks], meth)
            hint = more or hint
        branch[code] = (test, hint)
    taken = set(assigned) | {v[0] for v in branch.values() if v[0] != "TODO"} | \
        {t for t in tests if words.get(t, set()) & code_words}   # hata kodu geçen test ok dalının testi olamaz
    taken |= {t for t in set(tests) | set(by_path) if NEGATIVE.search(t)}   # adı hata söyleyen test ok dalının testi değil
    ok = _guess_test(tests, meth, None, taken, words=words)
    if ok[0] == "TODO" and by_path:  # uç yolunu çağıran ve hiçbir hata kodu söylemeyen test
        ok = _pick([t for t, w in by_path.items() if t not in taken and not (w & code_words)], meth)
    if ok[0] == "TODO" and ok[1]:  # birden çok olumlu aday: hepsi ok davranışını sınar; ilki yazılır, diğerleri not olur
        names = sorted(ok[1].split(", "), key=lambda n: bool(SILENT.search(n)))   # sessiz dal adayları sona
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
            parts.append(f"returns: {_am().json.dumps(ret)}")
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
            tree = _am().ast.parse((p.cfg.project / rel).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            tree = None
        mods = set()
        for n in _am().ast.walk(tree) if tree else ():
            if isinstance(n, _am().ast.ImportFrom) and n.module and not n.level:
                mods.add(n.module)
            elif isinstance(n, _am().ast.Import):
                mods |= {a.name for a in n.names}
        pkg = p.cfg.pkgname
        cache[rel] = {_am()._module(p.cfg, "/".join(m.split(".")[1:])) for m in mods if m.split(".")[0] == pkg}
    return any(m == f"features/{feature}" or m.startswith(f"features/{feature}/") for m in cache[rel])


def _guess_entry(p: _am().Project, meth: str, others: list[str], cls: str = "") -> str:
    hits = [r for r in p.routes if f"{cls}.{meth}" in r["targets"] or not r["targets_known"] and meth in r["calls"]]
    if len(hits) == 1:
        r = hits[0]
        return f"{r['method']} {(r['prefix'] or '') + r['path']}"
    for mod in p.idx.mods.values():
        if mod.path == "worker/kinds":  # iş tablosu (KINDS = {anahtar: servis metodu})
            for node in (n.value for n in mod.tree.body if isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) and n.value is not None and any(
                    isinstance(t, _am().ast.Name) and t.id == "KINDS" for t in (n.targets if isinstance(n, _am().ast.Assign) else [n.target]))):
                if isinstance(node, _am().ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        if isinstance(k, _am().ast.Constant) and v is not None and any(
                                isinstance(x, _am().ast.Attribute) and x.attr == meth for x in _am().ast.walk(v)):
                            return f"job {k.value}"
    if hits:
        return "TODO\n  # birden çok rota: " + ", ".join(f"{r['method']} {(r['prefix'] or '') + r['path']}" for r in hits)
    return "call" if others else "TODO"


def _test_words(p: _am().Project, tests: dict) -> dict[str, set[str]]:
    """Test adı -> gövdesindeki dizgeler ve öznitelik adları (hata kodu eşlemesi için)."""
    out: dict[str, set[str]] = {}
    files = {h[0] for hits in tests.values() for h in hits}
    for rel in files:
        try:
            tree = _am().ast.parse((p.cfg.project / rel).read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for fn in _am().ast.walk(tree):
            if isinstance(fn, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and fn.name in tests:
                out.setdefault(fn.name, set()).update(
                    {n.value for n in _am().ast.walk(fn) if isinstance(n, _am().ast.Constant) and isinstance(n.value, str)} |
                    {n.attr for n in _am().ast.walk(fn) if isinstance(n, _am().ast.Attribute)})
    return out


def _code_entries(mod) -> list[tuple[str, str, str | None]]:
    """Modüldeki hata kodları: (ad, değer, tür). İki biçim: düz sabit (NOT_FOUND = "x_not_found", modülde ya da
    adı Code/ErrorCode ile biten sınıfta) ve nesne (TICKET_NOT_FOUND = ErrorCode("ticket_not_found", ErrorKind.NOT_FOUND, ...)).
    Tür, HTTP durumu türe göre tutulan projede durumu bulmak içindir."""
    out: list[tuple[str, str, str | None]] = []

    def take(stmts) -> None:
        for n in stmts:
            t = n.targets[0] if isinstance(n, _am().ast.Assign) and len(n.targets) == 1 else n.target if isinstance(n, _am().ast.AnnAssign) else None
            v = n.value if isinstance(n, (_am().ast.Assign, _am().ast.AnnAssign)) else None
            if not isinstance(t, _am().ast.Name) or v is None:
                continue
            if isinstance(v, _am().ast.Constant) and isinstance(v.value, str):
                out.append((t.id, v.value, None))
            elif isinstance(v, _am().ast.Call) and v.args and isinstance(v.args[0], _am().ast.Constant) and isinstance(v.args[0].value, str):
                kind = v.args[1] if len(v.args) > 1 else next((k.value for k in v.keywords if k.arg == "kind"), None)
                out.append((t.id, v.args[0].value, kind.attr if isinstance(kind, _am().ast.Attribute) else None))

    for n in mod.tree.body:
        if isinstance(n, _am().ast.ClassDef):
            if n.name.endswith("Code"):
                take(n.body)
        else:
            take([n])
    return out


def entry_errors(spec: dict) -> set[str]:
    """Girişin bağımlılığının attığı dalların hata kodları (from: entry; ör. kimlik doğrulamanın 401/403'ü)."""
    return {str(oc["error"]) for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("from") == "entry" and oc.get("error")}


def served_errors(spec: dict) -> list[str]:
    """Servisin atması beklenen hata kodları (from: entry dalı hariç)."""
    return [oc["error"] for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("error") and oc.get("from") != "entry"]


def _code_values(idx: _am().Index, feature: str, anywhere: bool = False) -> dict[str, str]:
    """Hata kodu adı -> değeri (ör. not_found -> download_not_found). anywhere: girişin bağımlılığının kodu başka bir
    feature'ın (ör. identity) errors modülünde olabilir; önce akışın feature'ı ve core, sonra öteki feature'lar. Öteki
    feature'larda aynı ad farklı değerle birden çok kez geçerse ad belirsizdir ve alınmaz."""
    out = {}
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        for name, value, _ in _code_entries(mod) if mod else ():
            out.setdefault(name, value)
    if anywhere:
        seen: dict[str, set[str]] = {}
        for path in sorted(p for p in idx.by_path if _am().re.fullmatch(r"features/[^/]+/errors", p)):
            for name, value, _ in _code_entries(idx.by_path[path]):
                seen.setdefault(name, set()).add(value)
        out.update({n: next(iter(v)) for n, v in seen.items() if n not in out and len(v) == 1})
    return out


def branch_values(idx: _am().Index, feature: str, oc, cache: dict) -> dict[str, str]:
    """Dalın hata kodu adı -> değeri tablosu: from: entry dalının kodu başka feature'da olabilir."""
    key = (feature, isinstance(oc, dict) and oc.get("from") == "entry")
    if key not in cache:
        cache[key] = _code_values(idx, *key)
    return cache[key]


def _guess_test(tests: dict, meth: str, code: str | None, taken: set[str] = frozenset(),
                words: dict | None = None, value: str | None = None) -> tuple[str, str]:
    names = sorted(n for n in tests if f"_{meth}_" in f"{n}_" and n not in taken)
    if not names and words:  # adı metodu söylemiyor: gövdesi metodu çağıran testler
        names = sorted(n for n in tests if n not in taken and meth in words.get(n, set()))
    if code:
        body = [n for n in names if words and ({code, code.lower(), value} - {None}) & words.get(n, set())]
        names = body or [n for n in names if code.lower() in n or code.lower().split("_")[0] in n]
    if len(names) > 1:  # daralt: adı metotla başlayan, sonra gövdesi metodu çağıran
        for narrow in ([n for n in names if n == f"test_{meth}" or n.startswith(f"test_{meth}_")],
                       [n for n in names if words and meth in words.get(n, set())]):
            if len(narrow) == 1:
                return narrow[0], ""
            if narrow:
                names = narrow
    if len(names) == 1:
        return names[0], ""
    return "TODO", ", ".join(names[:4])

