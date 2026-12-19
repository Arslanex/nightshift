"""Türetilmiş dosyalar: girişler.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations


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


# ── girişler ────────────────────────────────────────────────────────────────────────────────────
def auth_of(e: dict, mw: list[dict]) -> str:
    guards = [g for g in e.get("guards", []) if _af().is_guard(g)]
    path = e["name"].split(" ", 1)[1] if e["kind"] == "http" else ""
    gates = [m["name"] for m in mw if any(path.startswith(pref) for pref in m["prefixes"])]
    if not guards and not gates:
        return "public"
    return " + ".join(guards + [f"mw:{g}" for g in gates])


def flow_of(p, e: dict) -> str:
    entry = e["name"] if e["kind"] == "http" else f"{e['kind']} {e['name']}"
    ids = [f["id"] for f in p.flows if isinstance(f["spec"], dict) and f["spec"].get("entry") == entry]
    return ", ".join(ids) if ids else "-"


def entries_doc(p, am) -> str:
    es = am.entries(p)
    files = _af().test_files(p.cfg, am)
    mw = _af().middleware(p)
    groups: dict[str, dict[str, list[str]]] = {}
    counts: dict[str, int] = {}
    with_flow = untested = 0
    for e in sorted(es, key=lambda e: (e["kind"], e["name"])):
        feats = sorted(set(am.entry_feature(e).values())) or ["-"]
        flow = flow_of(p, e)
        tests = _af().entry_tests(e, files)
        with_flow += flow != "-"
        untested += not tests
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
        parts = [f"at: {_af().q(e['name'])}", f"code: {_af().q(_af().loc(p, e['file']) + ':' + str(e['line']))}"]
        if e["kind"] == "http":
            parts.append(f"auth: {_af().q(auth_of(e, mw))}")
        if e["kind"] != "http" and e["where"]:
            parts.append(f"calls: {_af().q(', '.join(sorted(e['where'])))}")
        parts.append(f"flow: {_af().q(flow)}")
        parts.append("tests: {" + ", ".join(f"{k}: {v}" for k, v in sorted(tests.items())) + "}")
        groups.setdefault(e["kind"], {}).setdefault(",".join(feats), []).append("    - {" + ", ".join(parts) + "}")
    head = ["# Girişler: dışarı açılan her şey, koddan türetilir (nightshift layout facts). Elle düzenleme: check kodla karşılaştırır.",
            "# özet: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
            + f" · akışı olan {with_flow}, akışsız {len(es) - with_flow} · testi bulunmayan {untested}",
            "# tests: girişe dokunan test dosyası sayısı, türe göre (HTTP: yol eşleşmesi; CLI: komut; iş: iş adı/runner)"]
    out = head
    for kind in ["http", "cli", "job", "schedule", *sorted(k for k in groups if k not in ("http", "cli", "job", "schedule"))]:
        if kind not in groups:
            continue
        out.append(f"{kind}:")
        for feat in sorted(groups[kind], key=lambda f: (f == "-", f)):
            out.append(f"  {_af().q(feat) if feat == '-' else feat}:")
            out += groups[kind][feat]
    return "\n".join(out) + "\n"

