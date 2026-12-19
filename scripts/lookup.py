"""Yüzey, arama ve hata kodu okuma.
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


# ── Ajan okuma araçları: dosya açmadan imza, yer ve hata kodu ──────────────────────────────────
def _sig(fn, drop_self: bool) -> str:
    args = fn.args
    if drop_self and args.args and args.args[0].arg in ("self", "cls"):
        args = _am().ast.arguments(posonlyargs=args.posonlyargs, args=args.args[1:], vararg=args.vararg, kwonlyargs=args.kwonlyargs,
                             kw_defaults=args.kw_defaults, kwarg=args.kwarg, defaults=args.defaults[-(len(args.args) - 1):] if len(args.defaults) >= len(args.args) else args.defaults)
    ret = f" -> {_am().ast.unparse(fn.returns)}" if fn.returns and _am().ast.unparse(fn.returns) != "None" or fn.name != "__init__" and fn.returns else ""
    return f"({_am().ast.unparse(args)}){ret}"


def _named(fn, drop_self: bool, prefix: str = "") -> str:
    return ("async " if isinstance(fn, _am().ast.AsyncFunctionDef) else "") + prefix + fn.name + _sig(fn, drop_self)


def _class_lines(cls: _am().ast.ClassDef, rel: str) -> list[str]:
    bases = [_am().ast.unparse(b) for b in cls.bases]
    if any(b.endswith("Enum") for b in bases):
        members = [t.id for n in cls.body if isinstance(n, _am().ast.Assign) for t in n.targets if isinstance(t, _am().ast.Name)]
        return [f"{cls.name} (enum): {', '.join(members)}  {rel}:{cls.lineno}"]
    methods = [n for n in cls.body if isinstance(n, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef))]
    fields = [f"{n.target.id}: {_am().ast.unparse(n.annotation)}" for n in cls.body if isinstance(n, _am().ast.AnnAssign) and isinstance(n.target, _am().ast.Name)]
    init = next((m for m in methods if m.name == "__init__"), None)
    head = f"{cls.name}{_sig(init, True) if init else ''}" + (f" ({', '.join(bases)})" if bases and not init else "")
    out = [f"{head}  {rel}:{cls.lineno}"]
    if fields:
        out.append("  alanlar: " + ", ".join(fields))
    for m in methods:
        if not m.name.startswith("_"):
            out.append(f"  {_named(m, True, '.')}  :{m.lineno}")
    return out


CAP = 40


def api(p: _am().Project, pkg: str, name: str | None = None) -> list[str]:
    """Paketin dışa açık yüzeyi (__all__) imzalarıyla: kullanmak için dosyasını açmak gerekmez.
    Yüzey CAP satırı aşarsa yalnız adlar döner; ayrıntı ad verilerek istenir."""
    out = _api(p, pkg)
    if name:
        block, on = [], False
        for line in out[1:]:
            if not line.startswith("  "):
                on = _am().re.split(r"[ (]", line.removeprefix("async "), 1)[0] == name
            if on:
                block.append(line)
        return block or [f"{pkg}: '{name}' yüzeyde yok; adlar: nightshift layout api {pkg}"]
    if len(out) > CAP:
        heads = [_am().re.split(r"[ (]", line.removeprefix("async "), 1)[0] for line in out[1:] if not line.startswith("  ")]
        return [out[0], f"  yüzey {len(heads)} ad, {len(out) - 1} satır; imzalar: nightshift layout api {pkg} <Ad>",
                "  " + ", ".join(heads)]
    return out


def _api(p: _am().Project, pkg: str) -> list[str]:
    pkg = pkg.rstrip("/")
    mod = p.idx.by_path.get(pkg)
    if mod is None and _am()._mapped(p.cfg) and any(k.startswith(pkg + "/") for k in p.idx.by_path):
        from types import SimpleNamespace  # eşlemede paket __init__'i yok: modüllerinin açık adları
        mod = SimpleNamespace(doc=p.purpose(pkg), all=None)
    if mod is None:
        near = sorted(k for k, m in p.idx.by_path.items() if m.is_pkg and k.count("/") == 1 and pkg.split("/")[-1][:4] in k)
        return [f"{pkg}: paket yok" + (f"; yakın: {', '.join(near[:5])}" if near else "; liste: nightshift layout anchor")]
    out = [f"{pkg}  {mod.doc or '(amaç yok)'}"]
    if not mod.all:
        # __all__ bildirmeyen paket (core gibi): alt modüllerin açık adları
        for sub in sorted((m for k, m in p.idx.by_path.items() if k.startswith(pkg + "/") and not m.is_pkg), key=lambda m: m.rel):
            for node in [*sub.classes.values(), *sub.funcs.values()]:
                if not node.name.startswith("_"):
                    out += _class_lines(node, sub.rel) if isinstance(node, _am().ast.ClassDef) else [f"{_named(node, False)}  {sub.rel}:{node.lineno}"]
        return out if len(out) > 1 else out + ["  __all__ yok ve açık ad yok"]
    for name in mod.all:
        path, sym = p.idx.resolve(pkg, name)
        target = p.idx.by_path.get(path)
        node = (target.classes.get(sym) or target.funcs.get(sym)) if target and sym else None
        if isinstance(node, _am().ast.ClassDef):
            out += _class_lines(node, target.rel)
        elif node is not None:
            out.append(f"{_named(node, False)}  {target.rel}:{node.lineno}")
        else:
            out.append(f"{name}  ({path})")
    return out


def find(p: _am().Project, name: str, limit: int = 20) -> list[str]:
    """Bir ad nerede: sınıf, fonksiyon, metot, rota, akış, hata kodu, kayıt tablosu anahtarı -> dosya:satır."""
    cls_name, _, meth = name.partition(".")
    hits: list[str] = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if name in mod.classes:
            hits.append(f"sınıf     {mod.rel}:{mod.classes[name].lineno}")
        if name in mod.funcs:
            hits.append(f"fonksiyon {mod.rel}:{mod.funcs[name].lineno}")
        if meth and cls_name in mod.classes:
            for m in mod.classes[cls_name].body:
                if isinstance(m, (_am().ast.FunctionDef, _am().ast.AsyncFunctionDef)) and m.name == meth:
                    hits.append(f"metot     {mod.rel}:{m.lineno}")
        for n in mod.tree.body:
            targets = n.targets if isinstance(n, _am().ast.Assign) else [n.target] if isinstance(n, _am().ast.AnnAssign) else []
            tname = next((t.id for t in targets if isinstance(t, _am().ast.Name)), None)
            if tname and tname.isupper() and isinstance(n.value, _am().ast.Dict):
                for k in n.value.keys:
                    if isinstance(k, _am().ast.Constant) and k.value == name:
                        hits.append(f"kayıt     {mod.rel}:{k.lineno}  {tname}")
            if isinstance(n, _am().ast.ClassDef) and any(_am().ast.unparse(b).endswith("Enum") for b in n.bases):
                for m in n.body:
                    if isinstance(m, _am().ast.Assign) and (any(isinstance(t, _am().ast.Name) and t.id == name for t in m.targets)
                                                      or (isinstance(m.value, _am().ast.Constant) and m.value.value == name)):
                        hits.append(f"hata kodu {mod.rel}:{m.lineno}  {n.name}")
    for r in p.routes:
        full = (r["prefix"] or "") + r["path"]
        if name in (full, f"{r['method']} {full}") or (name.startswith("/") and full.startswith(name)):
            hits.append(f"uç        {r['file']}:{r['line']}  {r['method']} {full}")
    for f in p.flows:
        if f["id"] == name or f["id"].startswith(name + ".") or name in (f["key"], f["name"]):
            hits.append(f"akış      {f['file']}  {f['id']}")
    for test, rows in p.tests.items():
        if test == name:
            hits += [f"test      {rel}:{line}" for rel, _, line in rows]
    hits = list(dict.fromkeys(hits))
    if not hits:
        return [f"{name}: bulunamadı"]
    return hits[:limit] + ([f"... {len(hits) - limit} sonuç daha"] if len(hits) > limit else [])


def errors_of(p: _am().Project, feature: str) -> list[str]:
    """Feature'ın hata kodları: değer, HTTP durumu, atıldığı satır, hangi akış dalı ve testi."""
    feature = feature.removeprefix("features/")
    values = _am()._code_values(p.idx, feature)
    if not values:
        return [f"features/{feature}: hata kodu yok (errors.py)"]
    status = p.http_status() or {}
    raised: dict[str, list[str]] = {}
    for mod in p.idx.mods.values():
        if mod.path.startswith(f"features/{feature}/"):
            for i, line in enumerate(mod.text.splitlines(), 1):
                for name in values:
                    if _am().re.search(rf"\b(Code|\w*ErrorCode)\.{_am().re.escape(name)}\b", line):
                        raised.setdefault(name, []).append(f"{mod.rel}:{i}")
    out = [f"features/{feature} hata kodları (ad = değer → HTTP; atan; akış dalı → test)"]
    own = {n for n, _, _ in _am()._code_entries(p.idx.by_path[f"features/{feature}/errors"])} if f"features/{feature}/errors" in p.idx.by_path else set(values)
    used = {str(oc.get("error")) for f in p.flows if f["id"].startswith(feature + ".") and isinstance(f["spec"], dict)
            for oc in (f["spec"].get("outcomes") or {}).values() if isinstance(oc, dict)}
    for name, value in values.items():
        if name not in own and not raised.get(name) and name not in used and value not in used:
            continue   # çekirdeğin ortak kodu bu feature'da geçmiyor: listeyi doldurmaz
        http = status.get(value)
        out.append(f"{name} = {value} → {http if http is not None else 'HTTP yok (STATUS dışı)'}" + (f"; atan {', '.join(raised[name][:3])}" if raised.get(name) else "; atılmıyor"))
        for f in (f for f in p.flows if f["id"].startswith(feature + ".")):
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            for branch, oc in (spec.get("outcomes") or {}).items():
                if isinstance(oc, dict) and str(oc.get("error")) in (name, value):
                    hit = p.test_hit(f, str(oc.get("test")))
                    out.append(f"    {f['id']}#{branch} → {oc.get('test')}" + (f"  {hit[0]}:{hit[2]}" if hit else "  (test yok)"))
    return out
