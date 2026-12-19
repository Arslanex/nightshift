"""S2: import grafı, tablo ve uç.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
from collections import defaultdict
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


# ── S2 graf ──────────────────────────────────────────────────────────────────────────────────────
class Index:
    def __init__(self, recs: list[dict]):
        self.recs = {r["path"]: r for r in recs}
        self.by_mod = {r["mod"]: r for r in recs}
        self.classes: dict[str, list[str]] = defaultdict(list)
        for r in recs:
            for c in r.get("classes") or []:
                self.classes[c["name"]].append(r["path"])

    def resolve(self, mod: str, name: str | None, depth: int = 0) -> tuple[str | None, str | None]:
        """(modül, ad) -> (tanımın dosyası, ad). Paket __init__ yeniden dışa aktarımları izlenir."""
        if name and f"{mod}.{name}" in self.by_mod:
            return self.by_mod[f"{mod}.{name}"]["path"], None
        r = self.by_mod.get(mod)
        if r is None:
            return None, None
        if not name or depth > 6:
            return r["path"], name
        if any(c["name"] == name for c in r.get("classes") or []) or any(f["name"] == name for f in r.get("funcs") or []):
            return r["path"], name
        for m, n in r.get("imports") or []:
            if n == name:
                return self.resolve(m, n, depth + 1)
        return r["path"], name

    def symbol(self, path: str, name: str) -> tuple[str | None, str]:
        """Bir dosyada kullanılan adın tanımı: yerel mi, import mu."""
        r = self.recs.get(path) or {}
        if any(c["name"] == name for c in r.get("classes") or []):
            return path, name
        for m, n in r.get("imports") or []:
            if n == name:
                p, s = self.resolve(m, n)
                return p, s or name
        hits = self.classes.get(name) or []
        return (hits[0], name) if len(hits) == 1 else (None, name)

    def cls(self, path: str | None, name: str) -> dict | None:
        r = self.recs.get(path or "") or {}
        return next((c for c in r.get("classes") or [] if c["name"] == name), None)


def type_name(text: str) -> str:
    """'Annotated[X, ...]', 'X | None', 'Optional[X]' -> X."""
    text = re.sub(r"^(typing\.)?(Optional|Annotated)\[", "", text)
    text = text.split("|")[0].split(",")[0].strip(" []'\"")
    return text.rsplit(".", 1)[-1]


def stage_graph(project: Path) -> dict:
    recs = _dc().load(project, "files.jsonl")
    idx = Index(recs)
    pkg = _dc().load(project, "inventory.json")["root"]["source"].rpartition("/")[2]
    edges: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    used_names: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in recs:
        for m, n in r.get("imports") or []:
            if not (m == pkg or m.startswith(pkg + ".")):
                continue
            target, sym = idx.resolve(m, n)
            if target and target != r["path"]:
                edges[r["path"]][target] += 1
                if sym:
                    used_names[r["path"]][target].add(sym)
    tables = {}
    model_class = {}
    for r in recs:
        if r["area"] != "src":
            continue  # testlerin kurduğu tablolar projenin verisi değildir
        for t, c in r.get("tables") or []:
            tables[t] = {"file": r["path"], "class": c}
            model_class[(r["path"], c)] = t
    table_users: dict[str, set] = defaultdict(set)
    for src, targets in used_names.items():
        for target, names in targets.items():
            for n in names:
                t = model_class.get((target, n))
                if t:
                    table_users[t].add(src)
    # Uçlar: yönlendirici öneki + yol; işleyici parametresinin tipi -> servis sınıfı -> çağrılan metot
    alias = {}
    for r in recs:
        for a, target in (r.get("aliases") or {}).items():
            alias[(r["path"], a)] = target
    routes = []
    for r in recs:
        if r["area"] != "src":
            continue  # testlerin kurduğu uçlar projenin uçları değildir
        for rt in r.get("routes") or []:
            prefix = (r.get("routers") or {}).get(rt["router"], "")
            fn = next((f for f in r.get("funcs") or [] if f["name"] == rt["func"] and f["line"] == rt["line"]), None)
            services = []
            for pname, ptext in (fn or {}).get("params") or []:
                calls = [c.split(".", 1)[1] for c in (fn or {}).get("pcalls") or [] if c.startswith(pname + ".")]
                if not calls or not ptext:
                    continue
                tname = type_name(ptext)
                where, _ = idx.symbol(r["path"], tname)
                target = alias.get((where, tname)) if where else None
                if target:
                    tname = type_name(target)
                    where, _ = idx.symbol(where, tname)
                c = idx.cls(where, tname)
                if c is None:
                    continue
                services.append({"param": pname, "class": tname, "file": where, "methods": calls})
            routes.append({"method": rt["method"], "path": (prefix + rt["path"]) or "/", "file": r["path"],
                           "line": rt["line"], "func": rt["func"], "op": rt.get("op"), "services": services})
    tests = {}
    for r in recs:
        if r["area"] != "test":
            continue
        tests[r["path"]] = {"targets": sorted(edges.get(r["path"], {})), "paths": r.get("paths") or [],
                            "count": len(r.get("tests") or []), "attrs": r.get("attrs") or []}
    data = {"edges": {k: dict(v) for k, v in edges.items()}, "tables": tables,
            "table_users": {k: sorted(v) for k, v in table_users.items()}, "routes": routes, "tests": tests}
    _dc().save(project, "graph.json", data)
    return {"edges": sum(len(v) for v in edges.values()), "tables": len(tables), "routes": len(routes), "tests": len(tests)}

