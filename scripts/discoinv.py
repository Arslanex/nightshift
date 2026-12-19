"""S1: dosya envanteri.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


# ── S1 envanter ──────────────────────────────────────────────────────────────────────────────────
def ann(node) -> str:
    return ast.unparse(node) if node is not None else ""


def params(fn) -> list[list[str]]:
    a = fn.args
    return [[x.arg, ann(x.annotation)] for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg not in ("self", "cls")]


def body_facts(fn, self_name: str = "self") -> dict:
    """Metot/fonksiyon gövdesi: self.<alan>.<metot>() çağrıları, parametre.<metot>() çağrıları, raise edilenler."""
    calls, pcalls, raises, names = [], [], [], set()
    pnames = {p for p, _ in params(fn)}
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            v = n.func.value
            if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == self_name:
                calls.append(f"{v.attr}.{n.func.attr}")
            elif isinstance(v, ast.Name) and v.id in pnames:
                pcalls.append(f"{v.id}.{n.func.attr}")
            elif isinstance(v, ast.Name) and v.id == self_name:
                calls.append(f".{n.func.attr}")
        elif isinstance(n, ast.Raise) and n.exc is not None:
            e = n.exc.value if isinstance(n.exc, ast.Await) else n.exc
            if isinstance(e, ast.Call) and isinstance(n.exc, ast.Await):
                raises.append(f"{ann(e.func)}(…)")
            elif isinstance(e, ast.Call):
                head = ann(e.func)
                arg = next((ann(a) for a in e.args[:1]), "")
                raises.append(f"{head}({arg})" if arg else head)
            else:
                raises.append(ann(e))
        elif isinstance(n, ast.Name):
            names.add(n.id)
    return {"calls": sorted(set(calls)), "pcalls": sorted(set(pcalls)), "raises": sorted(set(raises))[:20],
            "names": sorted(names)[:80]}


def module_name(path: str, base: str) -> str:
    rel = path[len(base):].lstrip("/") if base else path
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def parse_file(project: Path, path: str, base: str, area: str) -> dict:
    text = (project / path).read_text(encoding="utf-8", errors="replace")
    rec = {"path": path, "mod": module_name(path, base), "area": area, "lines": text.count("\n") + 1,
           "init": path.endswith("__init__.py")}
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        rec["error"] = f"ayrıştırılamadı: {exc.msg} ({exc.lineno})"
        return rec
    rec["doc"] = _dc().first_line(ast.get_docstring(tree))
    pkg = rec["mod"] if rec["init"] else rec["mod"].rpartition(".")[0]
    imports, external = [], set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imports.append([a.name, None])
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            if n.level:
                up = pkg.split(".")
                up = up[: len(up) - (n.level - 1)] if n.level > 1 else up
                mod = ".".join([*up, mod] if mod else up)
            for a in n.names:
                imports.append([mod, a.name])
    rec["imports"] = imports
    classes, funcs, assigns, routers, routes, tables, codes = [], [], {}, {}, [], [], []
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            bases = [ann(b) for b in n.bases]
            methods, fields, tablename = [], [], None
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append({"name": m.name, "line": m.lineno, "async": isinstance(m, ast.AsyncFunctionDef),
                                    "params": params(m), "returns": ann(m.returns), **body_facts(m)})
                elif isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
                    fields.append([m.target.id, ann(m.annotation)])
                elif isinstance(m, ast.Assign):
                    for t in m.targets:
                        if isinstance(t, ast.Name) and t.id == "__tablename__" and isinstance(m.value, ast.Constant):
                            tablename = str(m.value.value)
                        elif isinstance(t, ast.Name) and isinstance(m.value, ast.Constant) and isinstance(m.value.value, str):
                            fields.append([t.id, f"={m.value.value}"])
            init = next((m for m in methods if m["name"] == "__init__"), None)
            if init:
                fields += [[p, a] for p, a in init["params"]]
            classes.append({"name": n.name, "line": n.lineno, "bases": bases, "decorators": [ann(d) for d in n.decorator_list],
                            "methods": methods, "fields": fields, "table": tablename})
            if tablename:
                tables.append([tablename, n.name])
            if any(b.endswith("Enum") for b in bases) and re.search(r"(Error|Code)", n.name):
                codes += [f"{n.name}.{f[0]}" for f in fields if f[1].startswith("=")]
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decs = [ann(d) for d in n.decorator_list]
            funcs.append({"name": n.name, "line": n.lineno, "async": isinstance(n, ast.AsyncFunctionDef),
                          "decorators": decs, "params": params(n), "returns": ann(n.returns), **body_facts(n, "-")})
            for d in n.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _dc().VERBS:
                    obj = ann(d.func.value)
                    path_arg = next((a.value for a in d.args[:1] if isinstance(a, ast.Constant)), None)
                    if path_arg is None:
                        path_arg = next((k.value.value for k in d.keywords if k.arg == "path" and isinstance(k.value, ast.Constant)), "")
                    methods = [d.func.attr.upper()]
                    if d.func.attr in ("route", "api_route"):
                        mk = next((k.value for k in d.keywords if k.arg == "methods"), None)
                        methods = [str(e.value).upper() for e in getattr(mk, "elts", [])] or ["GET"]
                    op = next((k.value.value for k in d.keywords if k.arg == "operation_id" and isinstance(k.value, ast.Constant)), None)
                    for meth in methods:
                        routes.append({"method": "WS" if meth == "WEBSOCKET" else meth, "path": str(path_arg), "router": obj,
                                       "func": n.name, "line": n.lineno, "op": op})
        elif isinstance(n, (ast.Assign, ast.AnnAssign)) or type(n).__name__ == "TypeAlias":
            targets = n.targets if isinstance(n, ast.Assign) else [n.target if not type(n).__name__ == "TypeAlias" else n.name]
            value = n.value
            for t in targets:
                if not isinstance(t, ast.Name):
                    continue
                if isinstance(value, ast.Subscript) and ann(value.value).endswith("Annotated"):
                    first = value.slice.elts[0] if isinstance(value.slice, ast.Tuple) else value.slice
                    assigns[t.id] = ann(first)
                elif isinstance(value, ast.Call):
                    pre = next((k.value.value for k in value.keywords if k.arg == "prefix" and isinstance(k.value, ast.Constant)), None)
                    if pre is not None:
                        routers[t.id] = str(pre)
                    elif re.search(r"Router$|Blueprint$", ann(value.func)):
                        routers[t.id] = ""
                    if ann(value.func).endswith("Table") and value.args and isinstance(value.args[0], ast.Constant):
                        tables.append([str(value.args[0].value), t.id])
                    if t.id.isupper():
                        codes.append(t.id)
                elif t.id == "__all__" and isinstance(value, (ast.List, ast.Tuple)):
                    rec["all"] = [e.value for e in value.elts if isinstance(e, ast.Constant)]
                elif t.id == "urlpatterns" and isinstance(value, (ast.List, ast.Tuple)):
                    for e in value.elts:
                        if isinstance(e, ast.Call) and e.args and isinstance(e.args[0], ast.Constant):
                            routes.append({"method": "ANY", "path": str(e.args[0].value), "router": "urlpatterns",
                                           "func": ann(e.args[1]) if len(e.args) > 1 else "", "line": e.lineno, "op": None})
    rec.update(classes=classes, funcs=funcs, aliases=assigns, routers=routers, routes=routes, tables=tables,
               codes=codes[:60])
    tops = {i[0].split(".")[0] for i in imports if i[0]}
    rec["sdk"] = sorted(tops & _dc().SDK)
    rec["db"] = sorted(tops & _dc().DB)
    rec["external"] = sorted(t for t in tops if t)
    rec["env"] = bool(re.search(r"os\.environ|os\.getenv|BaseSettings", text))
    rec["cli"] = bool(tops & {"typer", "click", "argparse"})
    if area == "test":
        rec["paths"] = sorted(set(re.findall(r"[\"'](/[a-z0-9_\-/{}.]+)[\"'?]", text)))[:80]
        rec["tests"] = [f["name"] for f in funcs if f["name"].startswith("test")] + \
                       [f"{c['name']}.{m['name']}" for c in classes for m in c["methods"] if m["name"].startswith("test")]
        rec["attrs"] = sorted(set(re.findall(r"\.([a-z_][a-z0-9_]{2,})\(", text)))[:200]
    return rec


def stage_inventory(project: Path) -> dict:
    roots = _dc().load(project, "roots.json")
    root = next((c for c in roots["candidates"] if c["path"] == roots.get("selected")), None)
    if root is None:
        raise SystemExit("discover: kök seçilmedi (nightshift discover questions)")
    if not root.get("source"):
        raise SystemExit(f"discover: {root['path']} altında uygulama paketi bulunamadı")
    src = root["source"]
    base = src.rpartition("/")[0]                       # import kökü: paket klasörünün ebeveyni
    test_base = root["path"]
    cache_path = _dc().wdir(project) / "cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    files = _dc().repo_files(project)
    out, fresh = [], 0
    areas = [(src, base, "src")]
    if root.get("tests"):
        areas.append((root["tests"], test_base, "test"))
    for prefix, b, area in areas:
        for f in files:
            if not f.startswith(prefix + "/") or not f.endswith(".py"):
                continue
            if any(f.startswith(m + "/") for m in root.get("migrations") or []):
                continue
            digest = hashlib.sha1((project / f).read_bytes()).hexdigest()
            hit = cache.get(f)
            if hit and hit.get("sha") == digest and hit.get("area") == area and hit.get("v") == _dc().PARSER:
                out.append(hit["rec"])
                continue
            rec = parse_file(project, f, b, area)
            cache[f] = {"sha": digest, "area": area, "rec": rec, "v": _dc().PARSER}
            out.append(rec)
            fresh += 1
    mig = sum(1 for f in files for m in root.get("migrations") or [] if f.startswith(m + "/") and f.endswith(".py"))
    _dc().save(project, "files.jsonl", out)
    live = {r["path"] for r in out}
    cache_path.write_text(json.dumps({k: v for k, v in cache.items() if k in live}), encoding="utf-8")
    meta = {"root": root, "files": len(out), "parsed": fresh, "cached": len(out) - fresh, "migrations": mig,
            "errors": [r["path"] for r in out if r.get("error")]}
    _dc().save(project, "inventory.json", meta)
    return meta

