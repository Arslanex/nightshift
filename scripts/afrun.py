"""Türetilmiş dosyalar: çalışma zamanı.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── çalışma zamanı ──────────────────────────────────────────────────────────────────────────────
QUEUE = (  # (arka uç, desen) — kuyruk kanıtı
    ("db", re.compile(r"^(skip_locked|with_for_update|FOR UPDATE SKIP LOCKED)$", re.I)),
    ("redis", re.compile(r"^(lpush|rpush|brpop|blpop|xadd|xreadgroup|blmove)$")),
    ("library", re.compile(r"^(celery|rq|arq|dramatiq|kombu|aio_pika|aiokafka|taskiq|huey)$")),
)
WAKE = (
    ("pg-notify", re.compile(r"(^|\W)(LISTEN|NOTIFY|pg_notify|add_listener)(\W|$)")),
    ("redis-pubsub", re.compile(r"^(publish|subscribe|pubsub)$")),
)


def _words(mod):
    for n in ast.walk(mod.tree):
        if isinstance(n, ast.Name):
            yield n.id, n
        elif isinstance(n, ast.Attribute):
            yield n.attr, n
        elif isinstance(n, ast.keyword) and n.arg:
            yield n.arg, n.value
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 200:
            yield n.value, n
        elif isinstance(n, ast.Import):
            for a in n.names:
                yield a.name.split(".")[0], n
        elif isinstance(n, ast.ImportFrom) and n.module:
            yield n.module.split(".")[0], n


def runtime_doc(p, am) -> str:
    found: dict[str, list[str]] = {}
    wake: dict[str, list[str]] = {}
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        for word, node in _words(mod):
            for table, pats in ((found, QUEUE), (wake, WAKE)):
                for kind, pat in pats:
                    if (pat.search(word) if table is wake else pat.match(word)):
                        where = f"{_af().loc(p, mod.rel)}:{getattr(node, 'lineno', 1)}"
                        lst = table.setdefault(kind, [])
                        if len(lst) < 3 and not any(x.split(":")[0] == where.split(":")[0] for x in lst):
                            lst.append(where)
    procs = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        top = mod.path.split("/")[0]
        if top not in ("interface", "worker") or mod.is_pkg:
            continue
        main = any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test) for n in mod.tree.body)
        app = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("FastAPI", "Flask", "Starlette")
                  for n in ast.walk(mod.tree))
        if main or app:
            name = "api" if app else mod.path.split("/")[1] if top == "interface" and len(mod.path.split("/")) > 2 else top
            procs.append((name, _af().loc(p, mod.rel)))
    jobs = [e for e in am.entries(p) if e["kind"] in ("job", "schedule")]
    out = ["# Çalışma zamanı, koddan türetilir (nightshift layout facts): süreçler, kuyruk, işler. Kanıtı olmayan alan boştur;",
           "# kuyruğun türü kanıtlardan okunur, karar değildir (değişiklik arch/decisions.yaml'a).",
           "processes:" if procs else "processes: {}"]
    seen = set()
    for name, rel in procs:
        key = name if name not in seen else f"{name}_{len(seen)}"
        seen.add(key)
        out.append(f"  {key}: {{entry: {_af().q(rel)}}}")
    backends = sorted(found)
    out.append(f"queue:")
    out.append(f"  backend: {_af().q(', '.join(backends) if backends else '-')}   # db: tablo + SKIP LOCKED talep; redis: liste/akış; library: kuyruk kütüphanesi")
    out.append("  evidence:" if found else "  evidence: {}")
    for k in backends:
        out.append(f"    {k}: [{', '.join(_af().q(x) for x in found[k])}]")
    out.append("  wake:" if wake else "  wake: {}   # uyandırma kanıtı yok: yoklama")
    for k in sorted(wake):
        out.append(f"    {k}: [{', '.join(_af().q(x) for x in wake[k])}]")
    for kind in ("job", "schedule"):
        rows = sorted((e for e in jobs if e["kind"] == kind), key=lambda e: e["name"])
        out.append(f"{kind}s:" if rows else f"{kind}s: []")
        for e in rows:
            feats = sorted(set(am.entry_feature(e).values())) or ["-"]
            out.append(f"  - {{name: {_af().q(e['name'])}, runs: {_af().q(', '.join(sorted(e['where'])))}, feature: {_af().q(','.join(feats))}, "
                       f"code: {_af().q(_af().loc(p, e['file']) + ':' + str(e['line']))}, flow: {_af().q(_af().flow_of(p, e))}}}")
    services, scripts = _af()._deploymap().test_services(p.cfg.project)
    services = [s for s in services if s["ports"]]
    out.append("services:   # makinede port yayımlayan test/geliştirme servisleri (CI iş servisleri, development compose)"
               if services else "services: {}   # CI'da ya da development compose'da port yayımlayan servis yok")
    for s in services:
        ports = ", ".join(_af().q(f"{h}:{c}") for h, c in s["ports"])
        out.append(f"  {s['name']}: {{image: {_af().q(s['image'] or '-')}, ports: [{ports}], from: [{', '.join(_af().q(x) for x in s['sources'])}]}}")
    out.append("start:   # servisleri başlatan betikler" if scripts else "start: []")
    for s in scripts:
        out.append(f"  - {{script: {_af().q(s['script'])}, starts: [{', '.join(_af().q(x) for x in s['starts'])}]}}")
    return "\n".join(out) + "\n"

