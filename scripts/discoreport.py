"""Keşif raporu.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import shutil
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


# ── Rapor (insan için, geçici) ───────────────────────────────────────────────────────────────────
def route_flow(rt: dict, recs: dict, idx: _dc().Index, graph: dict, assign: dict) -> list[str]:
    """Uç → servis metodu → kullandığı depo/istemci (→ tablo) → hata dalları → testler."""
    out = [f"### {rt['method']} {rt['path']}", f"- işleyici: `{rt['file']}:{rt['line']}` `{rt['func']}`" + (f" (op `{rt['op']}`)" if rt.get("op") else "")]
    table_of = {(v["file"]): k for k, v in graph["tables"].items()}
    for s in rt["services"]:
        c = idx.cls(s["file"], s["class"])
        for mname in s["methods"]:
            m = next((x for x in (c or {}).get("methods") or [] if x["name"] == mname), None)
            role = recs.get(s["file"], {}).get("role", "")
            label = "servis" if role == "service" else f"çağrı ({_dc().ROLE_TR.get(role, role)})"
            out.append(f"- {label}: `{s['class']}.{mname}` `{s['file']}:{m['line'] if m else '?'}`")
            if not m:
                continue
            fields = {f[0]: f[1] for f in (c or {}).get("fields") or []}
            uses = []
            for call in m["calls"]:
                attr, _, meth = call.partition(".")
                if not attr:
                    continue
                tname = _dc().type_name(fields.get(attr, "")) if fields.get(attr) else ""
                where, _ = idx.symbol(s["file"], tname) if tname else (None, "")
                role = recs.get(where or "", {}).get("role", "")
                tables = sorted({table_of[t] for t in (graph["edges"].get(where or "") or {}) if t in table_of})[:3]
                uses.append(f"`{attr}.{meth}`" + (f" ({_dc().ROLE_TR.get(role, role)}{': ' + ', '.join(tables) if tables else ''})" if role else ""))
            if uses:
                out.append(f"  - adımlar: {', '.join(uses[:10])}" + (f" … +{len(uses) - 10}" if len(uses) > 10 else ""))
            if m["raises"]:
                out.append(f"  - hata dalları: {', '.join(f'`{x}`' for x in m['raises'][:8])}")
    pat = re.sub(r"\{[^}]+\}", "[^/]+", re.escape(rt["path"]).replace(r"\{", "{").replace(r"\}", "}"))
    hits = []
    for tpath, t in graph["tests"].items():
        if any(re.fullmatch(pat, p.split("?")[0]) for p in t["paths"]):
            hits.append(tpath)
    if not hits:
        names = {m for s in rt["services"] for m in s["methods"]}
        files = {s["file"] for s in rt["services"]}
        hits = [tp for tp, t in graph["tests"].items() if set(t["targets"]) & files and names & set(t["attrs"])]
    if hits:
        kinds: dict[str, list[str]] = defaultdict(list)
        for h in sorted(hits):
            parts = h.split("/")
            kind = next((x for x in parts if x in ("unit", "integration", "e2e", "smoke", "functional", "api")), "diğer")
            kinds[kind].append(h)
        order = ["unit", "integration", "api", "functional", "e2e", "smoke", "diğer"]
        stem = rt["file"].rsplit("/", 1)[-1][:-3]
        def near(h: str) -> tuple:   # yol katalogu tutan testler (mimari, smoke listesi) en sona
            t = graph["tests"].get(h) or {}
            return (len(t.get("paths") or []) > 25, stem not in h, h)
        first = sorted(next(kinds[k] for k in order if kinds.get(k)), key=near)
        out.append("- testler: " + ", ".join(f"{k} {len(kinds[k])}" for k in order if kinds.get(k))
                   + f" — en yakın: `{first[0]}`" + (f", `{first[1]}`" if len(first) > 1 else ""))
    else:
        out.append("- testler: **bulunamadı**")
    return out


def stage_report(project: Path, out_dir: Path) -> list[str]:
    recs_list = _dc().load(project, "files.jsonl")
    recs = {r["path"]: r for r in recs_list}
    idx = _dc().Index(recs_list)
    graph = _dc().load(project, "graph.json")
    groups = _dc().load(project, "groups.json")
    asis = _dc().load(project, "asis.json")
    mapping = _dc().load(project, "mapping.json")
    inv = _dc().load(project, "inventory.json")
    roots = _dc().load(project, "roots.json")
    questions = _dc().load(project, "questions.json")
    assign = groups["assign"]
    src = inv["root"]["source"]
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "alanlar").mkdir(parents=True)
    (out_dir / "akislar").mkdir()
    srcs = [r for r in recs_list if r["area"] == "src"]
    tests = [r for r in recs_list if r["area"] == "test"]
    written = []

    def write(name: str, lines: list[str]):
        (out_dir / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(name)

    unassigned = [p for p, a in assign.items() if recs[p]["area"] == "src" and not a.get("domain")]
    doms = asis["domains"]
    # README
    lines = [f"# Keşif raporu: {project.name}", "",
             "> Script'in koddan çıkardığı tablo. Hiçbir satır LLM tahmini değildir; her bulgu bir kanıta (dosya:satır, import, dekoratör) dayanır.",
             "> Bu klasör geçicidir: kararlar verilince kalıcı olan `arch/` klasörüdür (architecture, flows, decisions, entries, auth, tests, runtime).", "",
             "## Kök", ""]
    for c in roots["candidates"]:
        mark = "**seçildi**" if c["path"] == roots.get("selected") else ""
        lines.append(f"- `{c['path'] or '.'}` {c['kind']} ({c['language']}, {c['files']} dosya) — {c['evidence']} {mark}")
    lines += ["", f"Kaynak kökü `{src}` · test kökü `{inv['root'].get('tests')}` · göç: {', '.join(inv['root'].get('migrations') or []) or '-'} ({inv['migrations']} dosya)", "",
              "## Sayılar", "",
              f"| kaynak dosya | satır | test dosyası | test | uç | tablo | alan | bileşen | açık soru |",
              "|---|---|---|---|---|---|---|---|---|",
              f"| {len(srcs)} | {sum(r['lines'] for r in srcs)} | {len(tests)} | {sum(len(r.get('tests') or []) for r in tests)} | "
              f"{len(graph['routes'])} | {len(graph['tables'])} | {len(groups['domains'])} | {len(groups['components'])} | {len(questions)} |", "",
              "## Mimari özeti", "", f"- **Stil:** {asis['style']}",
              f"- **Katman sırası (aşağıdan yukarı):** {' → '.join(asis['order'])}",
              f"- **Ters yönlü katman bağımlılığı:** {len(asis['back_edges'])}" + (" — bkz. [katmanlar.md](katmanlar.md)" if asis["back_edges"] else ""),
              f"- **Alanlar arası döngü:** {len(asis['cycles'])}" + (": " + "; ".join(" ↔ ".join(c) for c in asis["cycles"]) if asis["cycles"] else ""),
              f"- **Sahibi dışında kullanılan tablo:** {len(asis['data_leaks'])} — bkz. [veri.md](veri.md)",
              f"- **Alana atanmayan kaynak dosyası:** {len(unassigned)} (teknik bileşenler; bkz. [bilesenler.md](bilesenler.md))", "",
              "## Alanlar", "", "| alan | amaç | dosya | satır | uç | tablo | test | kullandığı alanlar |", "|---|---|---|---|---|---|---|---|"]
    for d in sorted(doms, key=lambda x: -doms[x]["lines"]):
        v = doms[d]
        lines.append(f"| [{d}](alanlar/{d}.md) | {v['doc'][:70]} | {v['files']} | {v['lines']} | {len(v['routes'])} | {len(v['tables'])} | "
                     f"{v['tests']} dosya / {v['test_cases']} | {', '.join(list(v['uses'])[:4])} |")
    roles = Counter(r["role"] for r in srcs)
    lines += ["", "## Dosya rolleri", "", "| rol | dosya |", "|---|---|"] + [f"| {_dc().ROLE_TR.get(k, k)} | {n} |" for k, n in roles.most_common()]
    chk = mapping.get("check") or {}
    lines += ["", "## nightshift standardına göre", "",
              f"- Katman adları {'birebir aynı' if mapping['same_layers'] else 'farklı'}: bkz. [standart-farki.md](standart-farki.md)",
              (f"- `nightshift layout check` koşulmadı: {chk['skipped']}" if chk.get("skipped") else
               f"- Taslak `architecture.yaml` ile `nightshift layout check`: **{chk.get('errors', '?')} hata, {chk.get('warnings', '?')} uyarı**"
               + (" — " + ", ".join(f"{r} {v['count']}" for r, v in list((chk.get("by_rule") or {}).items())[:8]) if chk.get("by_rule") else "")),
              "", "## Dosyalar", "", "- [katmanlar.md](katmanlar.md) — üst klasörler, rol dağılımı, aralarındaki yön",
              "- [alanlar/](alanlar/) — alan başına kart: alt alanlar, katmanlara dağılım, uçlar, tablolar, bağımlılıklar",
              "- [akislar/](akislar/) — alan başına uç akışları: uç → servis → adımlar → hata dalları → testler",
              "- [veri.md](veri.md) — tablolar, sahipleri, başka alanlardan erişim",
              "- [bilesenler.md](bilesenler.md) — alan dışı teknik bileşenler (infra, lib, core ...)",
              "- [standart-farki.md](standart-farki.md) — eşleme, taslak architecture.yaml, check sonucu",
              f"- [sorular.md](sorular.md) — script'in karar veremediği {len(questions)} nokta"]
    write("README.md", lines)
    # katmanlar
    lines = ["# Katmanlar (üst klasörler)", "", "| klasör | dosya | alt klasör | rol dağılımı |", "|---|---|---|---|"]
    for t in asis["order"]:
        info = asis["layers"][t]
        lines.append(f"| `{t}` | {info['files']} | {len(info['children'])} | " + ", ".join(f"{_dc().ROLE_TR.get(k, k)} {n}" for k, n in list(info["roles"].items())[:5]) + " |")
    lines += ["", "## Bağımlılık matrisi (satır → sütun import sayısı)", ""]
    order = asis["order"]
    m = {(a, b): n for a, b, n in asis["layer_edges"]}
    lines += ["| → | " + " | ".join(order) + " |", "|---|" + "---|" * len(order)]
    lines += [f"| **{a}** | " + " | ".join(str(m.get((a, b), "")) for b in order) + " |" for a in order]
    if asis["back_edges"]:
        lines += ["", "## Ters yönlü bağımlılıklar", "", "Çoğunluk yönüne aykırı import'lar:", ""]
        for b in asis["back_edges"]:
            lines.append(f"- `{b['from']}` → `{b['to']}`: {b['count']} (ters yönde {b['against']})")
            lines += [f"  - `{e}`" for e in b["examples"]]
    write("katmanlar.md", lines)
    # alanlar ve akışlar
    for d, v in doms.items():
        files = sorted(p for p, a in assign.items() if a.get("domain") == d and recs[p]["area"] == "src")
        lines = [f"# Alan: {d}", "", f"> {v['doc']}" if v["doc"] else "> (amaç satırı yok)", "",
                 f"- **Dosya:** {v['files']} ({v['lines']} satır) · **uç:** {len(v['routes'])} · **tablo:** {', '.join(v['tables']) or '-'}",
                 f"- **Test:** {v['tests']} dosya, {v['test_cases']} test",
                 f"- **Dış servis:** {', '.join(v['sdk']) or '-'}",
                 f"- **Kullandığı alanlar:** {', '.join(f'{k} ({n})' for k, n in v['uses'].items()) or '-'}",
                 f"- **Kullanan alanlar:** {', '.join(f'{k} ({n})' for k, n in v['used_by'].items()) or '-'}"]
        if v["subs"]:
            lines += ["", "## Alt alanlar", ""]
            for sub, n in v["subs"].items():
                init = recs.get(f"{src}/{groups['containers'][0]}/{d}/{sub}/__init__.py") if groups["containers"] else None
                lines.append(f"- `{sub}` ({n} dosya)" + (f" — {init['doc']}" if init and init.get("doc") else ""))
        lines += ["", "## Katmanlara dağılım", ""]
        by: dict[str, list[str]] = defaultdict(list)
        for p in files:
            by[p[len(src) + 1:].split("/")[0]].append(p)
        for t, ps in sorted(by.items(), key=lambda x: order.index(x[0]) if x[0] in order else 99):
            lines.append(f"### `{t}/` ({len(ps)})")
            for p in ps[:40]:
                r = recs[p]
                lines.append(f"- `{p[len(src) + 1:]}` — {_dc().ROLE_TR.get(r['role'], r['role'])}" + (f": {r['doc'][:90]}" if r.get("doc") else ""))
            if len(ps) > 40:
                lines.append(f"- … {len(ps) - 40} dosya daha")
        if v["leaks"]:
            lines += ["", "## Başka alanın iç dosyasına doğrudan erişim", ""] + [f"- `{x}`" for x in v["leaks"][:15]]
        write(f"alanlar/{d}.md", lines)
        if v["routes"]:
            fl = [f"# Akışlar: {d}", "", f"{len(v['routes'])} uç. Taslaktır: adımlar servis metodunun `self.<alan>.<metot>()` çağrılarından, "
                  "hata dalları `raise` ifadelerinden, testler yol metninden ya da servis çağrısından bulundu.", ""]
            for rt in sorted(v["routes"], key=lambda x: (x["path"], x["method"])):
                fl += route_flow(rt, recs, idx, graph, assign) + [""]
            write(f"akislar/{d}.md", fl)
    # veri
    lines = ["# Veri: tablolar ve sahipleri", "", "| tablo | sahip (alan) | model dosyası | doğrudan kullanan diğer alanlar |", "|---|---|---|---|"]
    for t, o in sorted(groups["owners"].items(), key=lambda x: (x[1]["owner"] or "~", x[0])):
        others = [u for u in o["users"] if u != o["owner"]]
        lines.append(f"| `{t}` | {o['owner'] or '**belirsiz**'} | `{o['file'][len(src) + 1:]}` | {', '.join(others) or '-'} |")
    write("veri.md", lines)
    # bileşenler
    lines = ["# Teknik bileşenler (alan dışı)", "", "| bileşen | dosya | amaç | roller | dış servis | kullananlar | yüzey (__all__) |", "|---|---|---|---|---|---|---|"]
    for comp, c in sorted(asis["components"].items()):
        lines.append(f"| `{comp}` | {c['files']} | {(c['doc'] or '')[:80]} | " + ", ".join(f"{_dc().ROLE_TR.get(k, k)} {n}" for k, n in c["roles"].items())
                     + f" | {', '.join(c['sdk']) or '-'} | {', '.join(f'{k} {n}' for k, n in c['users'].items()) or '-'} | {len(c['surface'])} |")
    write("bilesenler.md", lines)
    # standart farkı
    lines = ["# nightshift standardına göre", "", "## Katman eşlemesi", "", "| proje | nightshift | nasıl |", "|---|---|---|"]
    lines += [f"| `{r['from']}` | `{r['to'] or '?'}` | {r['how']} |" for r in mapping["rows"]]
    lines += ["", "## Taslak architecture.yaml", "", "```yaml", mapping["architecture_yaml"].rstrip(), "```", "", "## `nightshift layout check` (taslakla, geçici kopyada)", ""]
    if chk.get("skipped"):
        lines.append(f"Koşulmadı: {chk['skipped']}.")
    elif chk.get("error"):
        lines.append(f"Koşulamadı: {chk['error']}")
    else:
        lines.append(f"**{chk.get('errors')} hata, {chk.get('warnings')} uyarı.** Kural başına:")
        for r, v in (chk.get("by_rule") or {}).items():
            lines += ["", f"### {r} — {v['count']}"] + [f"- {e}" for e in v["examples"]]
        if chk.get("warn_rule"):
            lines += ["", "### Uyarılar"] + [f"- {r}: {v['count']} (ör. {v['examples'][0]})" for r, v in chk["warn_rule"].items()]
    write("standart-farki.md", lines)
    # sorular
    lines = ["# Açık sorular", "", "Script'in sinyalleri çelişti; tahmin etmedi. Cevap: `nightshift discover answer <Q> <seçenek> --why \"..\"` (`-` = alan dışı).", ""]
    for q in questions:
        ev = " · ".join(f"{k}: {v}" for k, v in q["evidence"].items())
        lines.append(f"- **{q['id']}** `{q['path']}` ({_dc().ROLE_TR.get(q['role'], q['role'])}) → {' / '.join(q['options'])}  — {ev}")
    if not questions:
        lines.append("Açık soru yok.")
    write("sorular.md", lines)
    return written

