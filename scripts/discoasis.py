"""S5: mevcut mimari.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import sys
from collections import Counter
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


# ── S5 mevcut mimari ─────────────────────────────────────────────────────────────────────────────
def scc(nodes: list[str], adj: dict[str, set]) -> list[list[str]]:
    index, low, stack, on, out, i = {}, {}, [], set(), [], [0]

    def visit(v):
        index[v] = low[v] = i[0]
        i[0] += 1
        stack.append(v)
        on.add(v)
        for w in adj.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))
    sys.setrecursionlimit(10000)
    for v in nodes:
        if v not in index:
            visit(v)
    return out


def stage_asis(project: Path) -> dict:
    recs = {r["path"]: r for r in _dc().load(project, "files.jsonl")}
    graph = _dc().load(project, "graph.json")
    groups = _dc().load(project, "groups.json")
    inv = _dc().load(project, "inventory.json")
    src = inv["root"]["source"]
    assign = groups["assign"]

    def top(path: str) -> str:
        p = path[len(src) + 1:].split("/") if path.startswith(src + "/") else ["(dış)"]
        return p[0] if len(p) > 1 else "(kök)"

    # Katmanlar arası yön
    lay: dict[tuple, int] = Counter()
    for s, ts in graph["edges"].items():
        if recs[s]["area"] != "src":
            continue
        for t, n in ts.items():
            if recs.get(t, {}).get("area") == "src" and top(s) != top(t):
                lay[(top(s), top(t))] += 1
    tops = sorted(groups["tops"])
    back = []
    for (a, b), n in lay.items():
        rev = lay.get((b, a), 0)
        if rev and n < rev:
            back.append({"from": a, "to": b, "count": n, "against": rev,
                         "examples": sorted({f"{s} → {t}" for s, ts in graph["edges"].items() if top(s) == a
                                             for t in ts if top(t) == b and recs[s]["area"] == "src"})[:5]})
    # Katman sırası: aşağı (bağımlı olunan) önce
    order, rest = [], set(tops)
    while rest:
        free = sorted(x for x in rest if not any(lay.get((x, y), 0) > lay.get((y, x), 0) for y in rest if y != x))
        if not free:
            free = [min(rest, key=lambda x: sum(lay.get((x, y), 0) for y in rest))]
        order += free
        rest -= set(free)
    memo: dict[str, set] = {}

    def reach_sdk(path: str, seen: frozenset = frozenset()) -> set:
        """Alan dışı (bileşen) dosyalar içinde geçişli dış SDK'lar; aynı bileşenin dışına çıkmaz."""
        if path in memo:
            return memo[path]
        comp = "/".join(path[len(src) + 1:].split("/")[:2])
        out = set(recs.get(path, {}).get("sdk") or []) - {"prometheus_client"}
        for t in graph["edges"].get(path) or {}:
            if t not in seen and not assign.get(t, {}).get("domain") and "/".join(t[len(src) + 1:].split("/")[:2]) == comp:
                out |= reach_sdk(t, seen | {path})
        memo[path] = out
        return out

    # Alanlar
    doms: dict[str, dict] = {d: {"files": [], "subs": Counter(), "by_top": Counter(), "roles": Counter(), "routes": [],
                                 "tables": [], "sdk": Counter(), "uses": Counter(), "used_by": Counter(), "tests": 0,
                                 "test_cases": 0, "doc": "", "leaks": []} for d in groups["domains"]}
    for path, a in assign.items():
        d = a.get("domain")
        if not d or d not in doms:
            continue
        r = recs[path]
        if r["area"] == "test":
            doms[d]["tests"] += 1
            doms[d]["test_cases"] += len(r.get("tests") or [])
            continue
        dd = doms[d]
        dd["files"].append(path)
        dd["by_top"][top(path)] += 1
        dd["roles"][r["role"]] += 1
        if a.get("sub"):
            dd["subs"][a["sub"]] += 1
        for s in r.get("sdk") or []:
            dd["sdk"][s] += 1
        for t in graph["edges"].get(path) or {}:   # bileşen üzerinden ulaşılan dış servis (billing -> infra/stripe -> stripe)
            if not assign.get(t, {}).get("domain"):
                for s in reach_sdk(t):
                    dd["sdk"][f"{s} (bileşenle)"] += 1
        rel = path[len(src) + 1:].split("/")
        if r["init"] and len(rel) == 3 and r.get("doc") and rel[0] in groups["containers"]:
            dd["doc"] = r["doc"]
        for t, n in (graph["edges"].get(path) or {}).items():
            od = assign.get(t, {}).get("domain")
            in_feat = not groups["containers"] or (top(path) in groups["containers"] and top(t) in groups["containers"])
            if od and od != d and in_feat:   # alan bağı = alan kodundan alan koduna; ortak giriş/veri katmanı bağ sayılmaz
                dd["uses"][od] += n
                doms[od]["used_by"][d] += n
                trel = t[len(src) + 1:].split("/")
                if trel[0] in groups["containers"] and not (len(trel) == 3 and trel[2] == "__init__.py") \
                        and top(path) in groups["containers"]:
                    dd["leaks"].append(f"{path} → {t}")
    for rt in graph["routes"]:
        d = assign.get(rt["file"], {}).get("domain")
        sd = next((assign.get(s["file"], {}).get("domain") for s in rt["services"] if assign.get(s["file"], {}).get("domain")), None)
        target = sd or d
        if target in doms:
            doms[target]["routes"].append(rt)
    for t, o in groups["owners"].items():
        if o["owner"] in doms:
            doms[o["owner"]]["tables"].append(t)
    cycles = scc(sorted(doms), {d: set(v["uses"]) for d, v in doms.items()})
    # Veri: sahibi dışında doğrudan kullanan
    data_leaks = []
    for t, o in groups["owners"].items():
        others = [u for u in o["users"] if u != o["owner"]]
        if o["owner"] and others:
            data_leaks.append({"table": t, "owner": o["owner"], "others": others})
    # Stil
    if groups["containers"]:
        style = f"katman önce, alan içeride: alanlar {', '.join(groups['containers'])}/ altında; giriş, veri ve istemci katmanları alanlar arası ortak"
    elif groups["domains"]:
        style = "katman klasörlü (yatay): alanlar dosya adlarıyla katmanlara dağılmış"
    else:
        style = "alan ayrımı bulunamadı: tek parça ya da teknik bölümlü"
    comps = {}
    for comp, files in groups["components"].items():
        init = next((recs[f] for f in files if f.endswith(f"{comp}/__init__.py")), None)
        users = Counter()
        for s, ts in graph["edges"].items():
            if recs[s]["area"] != "src":
                continue
            for t in ts:
                if t in files and s not in files:
                    users[assign.get(s, {}).get("domain") or top(s)] += 1
        comps[comp] = {"files": len(files), "doc": (init or {}).get("doc") or next((recs[f].get("doc") for f in files if recs[f].get("doc")), ""),
                       "roles": dict(Counter(recs[f]["role"] for f in files).most_common(4)),
                       "sdk": sorted({s for f in files for s in recs[f].get("sdk") or []}),
                       "users": dict(users.most_common(6)), "surface": (init or {}).get("all") or []}
    out = {"style": style, "order": order, "layers": {t: groups["tops"][t] for t in tops},
           "layer_edges": [[a, b, n] for (a, b), n in sorted(lay.items())], "back_edges": back,
           "domains": {d: {**{k: (dict(v.most_common()) if isinstance(v, Counter) else v) for k, v in dd.items() if k != "files"},
                           "files": len(dd["files"]), "lines": sum(recs[f]["lines"] for f in dd["files"])} for d, dd in doms.items()},
           "cycles": cycles, "data_leaks": data_leaks, "components": comps}
    _dc().save(project, "asis.json", out)
    return {"stil": style, "geri_kenar": len(back), "döngü": len(cycles), "veri_sızıntısı": len(data_leaks)}

