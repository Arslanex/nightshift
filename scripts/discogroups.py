"""S4: alan ve bileşen grupları.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

from collections import Counter, defaultdict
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


# ── S4 grup ──────────────────────────────────────────────────────────────────────────────────────
def stage_groups(project: Path) -> dict:
    recs = _dc().load(project, "files.jsonl")
    graph = _dc().load(project, "graph.json")
    inv = _dc().load(project, "inventory.json")
    answers = _dc().load_answers(project)
    src = inv["root"]["source"]
    tests_root = inv["root"].get("tests") or ""

    def rel(path: str) -> list[str]:
        return path[len(src) + 1:].split("/") if path.startswith(src + "/") else path.split("/")

    srcs = [r for r in recs if r["area"] == "src"]
    by_top: dict[str, list[dict]] = defaultdict(list)
    for r in srcs:
        p = rel(r["path"])
        by_top[p[0] if len(p) > 1 else "(kök)"].append(r)
    # Alan kabı: çocuklarının çoğu servis ya da giriş taşıyan üst klasör (features/, apps/, modules/ ...)
    containers, top_info = [], {}
    for top, rs in by_top.items():
        children: dict[str, set] = defaultdict(set)
        for r in rs:
            p = rel(r["path"])
            if len(p) > 2:
                children[p[1]].add(r["role"])
        dom_like = [c for c, roles in children.items() if roles & {"service", "entry-http", "entry-job"} and _dc().norm(c) not in _dc().GENERIC]
        top_info[top] = {"files": len(rs), "children": sorted(children), "roles": dict(Counter(r["role"] for r in rs).most_common())}
        count = Counter(r["role"] for r in rs)
        active = count["service"] + count["entry-http"] + count["entry-job"]
        if len(children) >= 2 and len(dom_like) >= max(2, len(children) * 0.5) and active > count["logic"] \
                and count["service"] >= count["client"] + count["repo"]:
            containers.append(top)
    vocab: dict[str, str] = {}   # norm(token) -> alan adı
    if containers:
        for top in containers:
            for child in top_info[top]["children"]:
                vocab.setdefault(_dc().norm(child), child)
    else:  # katman klasörlü düz yapı: birden çok üst klasörde tekrar eden dosya adı kökleri alandır
        seen: dict[str, set] = defaultdict(set)
        for r in srcs:
            p = rel(r["path"])
            if len(p) >= 2:
                stem = p[-1][:-3] if p[-1] != "__init__.py" else (p[-2] if len(p) > 2 else "")
                if stem and _dc().norm(stem) not in _dc().GENERIC:
                    seen[_dc().norm(stem)].add(p[0])
        for t, tops in seen.items():
            if len(tops) >= 2:
                vocab[t] = t
    domains = sorted(set(vocab.values()))

    def token_domain(token: str) -> str | None:
        if token.lower() in _dc().GENERIC or _dc().norm(token) in _dc().GENERIC:
            return None
        t = _dc().norm(token)
        if t in vocab:
            return vocab[t]
        head = t.split("_")[0]
        hit = vocab.get(head) or vocab.get(_dc().norm(head))
        if hit or len(head) < 4 or head in _dc().GENERIC:
            return hit
        near = {v for k, v in vocab.items() if k.startswith(head) or (len(k) >= 4 and head.startswith(k))}
        return near.pop() if len(near) == 1 else None   # eval -> evaluation, tek aday varsa

    assign: dict[str, dict] = {}
    questions = []
    file_dom: dict[str, str] = {}
    for r in srcs:
        p = rel(r["path"])
        if p[0] in containers and len(p) > 2:
            d = vocab.get(_dc().norm(p[1]), p[1])
            sub = p[2] if len(p) > 3 else None
            assign[r["path"]] = {"domain": d, "sub": sub, "why": f"{p[0]}/{p[1]} klasörü", "sure": True}
            file_dom[r["path"]] = d
    core_dom = dict(file_dom)
    if not containers:   # düz yapı: adı alanı olan dosya (routers/users.py, services/users.py) alanın kendi dosyasıdır
        for r in srcs:
            p = rel(r["path"])
            stem = p[-1][:-3] if p[-1] != "__init__.py" else ""
            if stem and _dc().norm(stem) in vocab:
                core_dom[r["path"]] = vocab[_dc().norm(stem)]
    for r in srcs:
        if r["path"] in assign:
            continue
        p = rel(r["path"])
        votes: Counter = Counter()
        why: dict[str, list[str]] = defaultdict(list)
        stem = p[-1][:-3] if p[-1] != "__init__.py" else ""     # __init__'in adı klasörüdür; klasör oyu zaten sayılır
        d = token_domain(stem) if stem else None
        if d:
            votes[d] += 3
            why[d].append(f"ad: {stem}")
        for i, seg in enumerate(p[1:-1]):
            d = token_domain(seg)
            if d:
                votes[d] += 3 if i == 0 else 1      # üst klasörün hemen altındaki ad (bileşen adı) derindekinden ağır basar
                why[d].append(f"klasör: {seg}")
        for t, _ in r.get("tables") or []:
            d = token_domain(t)
            if d:
                votes[d] += 1
                why[d].append(f"tablo: {t}")
        imp: Counter = Counter()
        for target, n in (graph["edges"].get(r["path"]) or {}).items():
            d = core_dom.get(target)   # yalnız alan klasöründeki dosyalar oy verir; tahmin tahmini doğurmasın
            if d:
                imp[d] += n
        total = sum(imp.values())
        weight = 4 if r["role"] in ("entry-http", "entry-cli", "entry-job") else 2
        for d, n in imp.items():
            votes[d] += weight * n / total
            why[d].append(f"import {n}/{total}")
        manual = answers.get(r["path"])
        if manual:
            assign[r["path"]] = {"domain": manual["choice"] if manual["choice"] != "-" else None, "sub": None,
                                 "why": f"cevap: {manual.get('why', '')}", "sure": True}
            continue
        if not votes:
            assign[r["path"]] = {"domain": None, "sub": None, "why": "alan sinyali yok: bileşen", "sure": True}
            continue
        ranked = votes.most_common()
        top_d, top_v = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0
        multi = [d for d, v in ranked if v >= top_v * 0.5]
        named = any(w.startswith(("ad:", "klasör:")) for ws in why.values() for w in ws)
        if not named and (len(imp) >= 3 and r["role"] in ("entry-job", "entry-cli", "facade") or len(imp) >= 2 and r["role"] == "wiring"):
            assign[r["path"]] = {"domain": None, "sub": None, "why": f"çok alanlı bağlama ({len(imp)} alan)", "sure": True, "multi": sorted(imp)}
            continue
        if top_v >= 2 and top_v >= 1.5 * second:
            assign[r["path"]] = {"domain": top_d, "sub": None, "why": "; ".join(why[top_d])[:120], "sure": True}
        else:
            qid = f"Q{len(questions) + 1}"
            options = [d for d in multi[:3]] + ["-"]
            questions.append({"id": qid, "kind": "file-domain", "path": r["path"], "role": r["role"],
                              "options": options, "evidence": {d: "; ".join(why[d])[:100] for d in multi[:3]}})
            assign[r["path"]] = {"domain": None, "sub": None, "why": f"belirsiz → {qid}", "sure": False, "q": qid}
        if assign[r["path"]]["domain"]:
            file_dom[r["path"]] = assign[r["path"]]["domain"]
    # Testler: aynalı yol ya da hedef dosyaların alanı
    for r in recs:
        if r["area"] != "test":
            continue
        parts = r["path"][len(tests_root) + 1:].split("/") if tests_root else r["path"].split("/")
        d = next((token_domain(s) for s in parts[1:-1] if token_domain(s)), None)
        if d is None:
            c = Counter(file_dom.get(t) for t in (graph["tests"].get(r["path"]) or {}).get("targets", []) if file_dom.get(t))
            d = c.most_common(1)[0][0] if c else None
        assign[r["path"]] = {"domain": d, "sub": None, "why": "test", "sure": True}
    # Tablo sahipliği: tabloyu tanımlayan dosyanın alanı; tablo adından da bak
    owners, table_q = {}, []
    for t, info in sorted(graph["tables"].items()):
        d = assign.get(info["file"], {}).get("domain") or token_domain(t)
        users = sorted({assign.get(u, {}).get("domain") for u in graph["table_users"].get(t, [])} - {None})
        manual = answers.get(f"table:{t}")
        if manual:
            d = manual["choice"] if manual["choice"] != "-" else None
        if d is None and len(users) == 1:
            d = users[0]
        if d is None and users and not manual:   # "-" (ortak) cevabı da cevaptır: soru yeniden açılmaz
            qid = f"Q{len(questions) + 1}"
            questions.append({"id": qid, "kind": "table-owner", "path": f"table:{t}", "role": "model",
                              "options": users[:3] + ["-"], "evidence": {u: "kullanıyor" for u in users[:3]}})
        owners[t] = {"owner": d, "users": users, "file": info["file"]}
    # Veri modülleri: nightshift'in sahiplik anahtarı (infra/<x>/{models,repos,...}/<ad>) — aynı adlı model ve depo dosyası tek modüldür
    data_mods: dict[str, dict] = {}
    for r in srcs:
        p = rel(r["path"])
        if len(p) >= 4 and p[0] == "infra" and p[2] in _dc().DATA_DIRS and p[-1] != "__init__.py":
            key = p[3][:-3] if p[3].endswith(".py") else p[3]
            m = data_mods.setdefault(key, {"files": [], "domains": Counter(), "tables": []})
            m["files"].append(r["path"])
            if assign.get(r["path"], {}).get("domain"):
                m["domains"][assign[r["path"]]["domain"]] += 1
            m["tables"] += [t for t, _ in r.get("tables") or []]
    for key, m in data_mods.items():
        for t in m["tables"]:
            if owners.get(t, {}).get("owner"):
                m["domains"][owners[t]["owner"]] += 1
        manual = answers.get(f"data:{key}")
        top = m["domains"].most_common(2)
        table_owners = {owners[t]["owner"] for t in m["tables"] if t in owners}
        if manual:
            m["owner"] = manual["choice"] if manual["choice"] != "-" else None
        elif table_owners:  # tablo taşıyan modül: tabloların hepsi tek alanınsa o, biri ortak ya da sahipler farklıysa ortak
            m["owner"] = next(iter(table_owners)) if len(table_owners) == 1 else None
        elif top and (len(top) == 1 or top[0][1] > top[1][1]):
            m["owner"] = top[0][0]
        else:
            m["owner"] = None
        m["domains"] = dict(m["domains"])
    # Bileşenler: alan kabı dışındaki üst/alt klasörler (infra/stripe, lib/auth, core, ...)
    components: dict[str, list[str]] = defaultdict(list)
    for r in srcs:
        p = rel(r["path"])
        if p[0] in containers and len(p) > 2:
            continue
        comp = "/".join(p[:2]) if len(p) > 2 else (p[0] if len(p) > 1 else "(kök)")
        components[comp].append(r["path"])
    data = {"containers": containers, "domains": domains, "vocab": vocab, "tops": top_info, "assign": assign,
            "owners": owners, "data_modules": data_mods, "components": {k: sorted(v) for k, v in sorted(components.items())}}
    _dc().save(project, "groups.json", data)
    _dc().save(project, "questions.json", questions)
    answered = _dc().load_answers(project)
    return {"kaplar": containers, "alanlar": len(domains), "bileşenler": len(components), "sorular": len(questions),
            "açık": sum(1 for q in questions if q["path"] not in answered)}

