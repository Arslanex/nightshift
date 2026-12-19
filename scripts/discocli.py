"""Keşif komut satırı.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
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


# ── komutlar ─────────────────────────────────────────────────────────────────────────────────────
STAGES = ["S0", "S1", "S2", "S3", "S4", "S5", "S6"]


def run(project: Path, nightshift_root: Path, upto: str | None, only: str | None) -> list[str]:
    steps = {"S0": lambda: _dc().stage_roots(project), "S1": lambda: _dc().stage_inventory(project), "S2": lambda: _dc().stage_graph(project),
             "S3": lambda: _dc().stage_roles(project), "S4": lambda: _dc().stage_groups(project), "S5": lambda: _dc().stage_asis(project),
             "S6": lambda: {**_dc().stage_mapping(project, nightshift_root), **_dc().layout_check(project, nightshift_root)}}
    names = [only] if only else STAGES[: STAGES.index(upto) + 1] if upto else STAGES
    out = []
    for s in names:
        res = steps[s]()
        if s == "S0":
            res = {"aday": [f"{c['path'] or '.'} {c['kind']}" for c in res["candidates"]], "seçilen": res["selected"]}
            if res["seçilen"] is None:
                cands = ", ".join(f"{c['path'] or '.'} ({c['kind']})" for c in (_dc().load(project, "roots.json") or {}).get("candidates", []))
                out.append("S0 kök seçilemedi: " + (f"adaylar {cands}; birini seç: nightshift discover root <yol>, sonra nightshift discover run"
                                                     if cands else "Python ya da TypeScript kodu bulunamadı"))
                break
        elif s == "S1":
            res = {k: res[k] for k in ("files", "parsed", "cached", "migrations")} | {"ayrıştırılamayan": len(res["errors"])}
        out.append(f"{s} " + json.dumps(res, ensure_ascii=False))
    return out


def status(project: Path) -> list[str]:
    d = project / _dc().WORK
    if not d.exists():
        return ["discover: başlamadı (nightshift discover run)"]
    out = []
    marks = {"S0": "roots.json", "S1": "inventory.json", "S2": "graph.json", "S3": "files.jsonl", "S4": "groups.json",
             "S5": "asis.json", "S6": "mapping.json"}
    for s, f in marks.items():
        out.append(f"{s} {'✓' if (d / f).exists() else '·'} {f}")
    if (d / "questions.json").exists():
        qs = _dc().load(project, "questions.json")
        ans = _dc().load_answers(project)
        open_q = [q for q in qs if q["path"] not in ans]
        out.append(f"sorular: {len(qs)}, açık {len(open_q)}")
    if stale_after_answers(project):
        out.append("bayat: cevaplar son koşudan yeni; nightshift discover run")
    return out


def stale_after_answers(project: Path) -> bool:
    """Cevap son tam koşudan (S6) sonra verildiyse eşleme ve taban eski cevaplarla kalmıştır."""
    d = project / _dc().WORK
    answers, mapping = d / "answers.json", d / "mapping.json"
    return answers.exists() and mapping.exists() and answers.stat().st_mtime > mapping.stat().st_mtime


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="nightshift discover")
    ap.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="aşamaları koş (varsayılan hepsi)")
    r.add_argument("stage", nargs="?", choices=STAGES, help="bu aşamaya kadar koş (S0'dan başlar; sonrakiler koşmaz)")
    r.add_argument("--only", action="store_true", help="yalnız bu aşama")
    x = sub.add_parser("root", help="S0'da birden çok aday varsa kökü seç")
    x.add_argument("path")
    sub.add_parser("questions", help="açık sorular, satır başına bir")
    a = sub.add_parser("answer", help="soruyu cevapla")
    a.add_argument("qid")
    a.add_argument("choice")
    a.add_argument("--why", required=True)
    g = sub.add_parser("group", help="alan kartı")
    g.add_argument("name")
    f = sub.add_parser("files", help="dosya notları (süzgeçli)")
    f.add_argument("--role")
    f.add_argument("--domain")
    f.add_argument("--limit", type=int, default=40)
    rp = sub.add_parser("report", help="insan için markdown rapor klasörü")
    rp.add_argument("--out")
    fz = sub.add_parser("finalize", help="arch/ dosyalarını yaz (mimari, akışlar, kararlar, türetilenler), geçici klasörü sil")
    fz.add_argument("--keep", action="store_true")
    sub.add_parser("clean", help="geçici klasörü sil")
    args = ap.parse_args(argv)
    project = Path(args.project).resolve()
    nightshift_root = Path(_dc().__file__).resolve().parent.parent
    if args.cmd is None:
        print("\n".join(status(project)))
        return 0
    if args.cmd == "run":
        print("\n".join(run(project, nightshift_root, None if args.only else args.stage, args.stage if args.only else None)))
        return 0
    if args.cmd == "root":
        roots = _dc().load(project, "roots.json")
        if not any(c["path"] == args.path for c in roots["candidates"]):
            names = ", ".join(c["path"] or "." for c in roots["candidates"]) or "yok"
            print(f"discover: aday değil: {args.path} (adaylar: {names}; aday uygulama klasörüdür, kaynak kökü değil)", file=sys.stderr)
            return 2
        cand = next(c for c in roots["candidates"] if c["path"] == args.path)
        if cand.get("kind") != "backend":   # keşif Python kaynağını okur; frontend için standart: nightshift layout init frontend
            print(f"discover: {args.path} {cand.get('kind')} kökü; keşif yalnız Python (backend) kökünü okur. "
                  f"Frontend için: nightshift layout init frontend --root <kaynak kökü>", file=sys.stderr)
            return 2
        roots["selected"] = args.path
        _dc().save(project, "roots.json", roots)
        print(f"kök: {args.path}")
        return 0
    if args.cmd == "questions":
        qs = _dc().load(project, "questions.json")
        ans = _dc().load_answers(project)
        for q in qs:
            if q["path"] in ans:
                continue
            ev = " · ".join(f"{k}: {v}" for k, v in q["evidence"].items())
            print(f"{q['id']} {q['path']} [{q['role']}] → {' / '.join(q['options'])} — {ev}")
        return 0
    if args.cmd == "answer":
        qs = {q["id"]: q for q in _dc().load(project, "questions.json")}
        q = qs.get(args.qid)
        if q is None or args.choice not in q["options"]:
            print(f"discover: geçersiz soru ya da seçenek ({', '.join(q['options']) if q else 'soru yok'})", file=sys.stderr)
            return 2
        ans = _dc().load(project, "answers.json") if (project / _dc().WORK / "answers.json").exists() else {}
        ans[q["path"]] = {"choice": args.choice, "why": args.why}
        _dc().save(project, "answers.json", ans)
        print(f"{args.qid} → {args.choice}; cevaplar bitince yeniden koş: nightshift discover run (önbellekli, birkaç saniye)")
        return 0
    if args.cmd == "group":
        asis = _dc().load(project, "asis.json")
        v = asis["domains"].get(args.name)
        if v is None:
            print(f"alan yok: {args.name}; alanlar: {', '.join(asis['domains'])}")
            return 1
        print(f"{args.name}: {v['doc']}")
        print(f"dosya {v['files']} ({v['lines']} satır) · uç {len(v['routes'])} · tablo {', '.join(v['tables']) or '-'} · test {v['tests']}")
        print("katman: " + ", ".join(f"{k} {n}" for k, n in v["by_top"].items()))
        print("roller: " + ", ".join(f"{k} {n}" for k, n in v["roles"].items()))
        print("alt alan: " + (", ".join(v["subs"]) or "-"))
        print("kullanır: " + (", ".join(v["uses"]) or "-") + " · kullanan: " + (", ".join(v["used_by"]) or "-"))
        print("dış servis: " + (", ".join(v["sdk"]) or "-"))
        return 0
    if args.cmd == "files":
        groups = _dc().load(project, "groups.json")
        n = 0
        for rec in _dc().load(project, "files.jsonl"):
            if args.role and rec.get("role") != args.role:
                continue
            if args.domain and groups["assign"].get(rec["path"], {}).get("domain") != args.domain:
                continue
            print(f"{rec['path']}  {rec.get('role')}  {rec.get('why', '')}")
            n += 1
            if n >= args.limit:
                print("… (--limit)")
                break
        return 0
    if args.cmd == "report":
        out = Path(args.out).resolve() if args.out else project / _dc().WORK / "rapor"
        files = _dc().stage_report(project, out)
        print(f"rapor: {out} ({len(files)} dosya)")
        return 0
    if args.cmd == "finalize":
        qs = _dc().load(project, "questions.json")
        ans = _dc().load_answers(project)
        open_q = [q["id"] for q in qs if q["path"] not in ans]
        if open_q:
            print(f"discover: açık soru var: {', '.join(open_q[:10])}", file=sys.stderr)
            return 1
        if stale_after_answers(project):
            print("discover: cevaplar son koşudan yeni; önce nightshift discover run (eşleme eski cevaplarla yazılmasın)", file=sys.stderr)
            return 1
        mapping = _dc().load(project, "mapping.json")
        sys.path.insert(0, str(Path(_dc().__file__).resolve().parent))
        import importlib
        from datetime import date
        lay = importlib.import_module("layout")
        if lay.has_manifest(project):
            print("discover: arch/architecture.yaml (ya da eski kökteki architecture.yaml) zaten var; elle birleştir", file=sys.stderr)
            return 1
        try:   # önce kararlar: listeye eklenemiyorsa hiçbir şey yazılmaz
            dec, added, dec_warn = _dc().write_decisions(project, ans, date.today().isoformat())
        except _dc().DecisionsError as exc:
            print(f"discover: {exc}", file=sys.stderr)
            return 1
        for w in dec_warn:   # sonraki adım düşse de görünsün
            print(f"uyarı: {w}")
        dest = project / lay.MANIFEST
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(mapping["architecture_yaml"], encoding="utf-8")
        try:
            written, n = _dc().write_flows(lay, project)
            base = lay.baseline(project, False)
            cfg = lay.load(project)
            facts = lay.archfacts().write(lay.archmap().Project(cfg, lay.list_files(cfg)), lay.archmap())
        except lay.LayoutError as exc:
            print(f"discover: {lay.MANIFEST} yazıldı ama akış/taban üretilemedi: {exc}", file=sys.stderr)
            return 1
        if not args.keep:
            shutil.rmtree(project / _dc().WORK)
        print(f"{lay.MANIFEST} yazıldı (katmanlar, envanter, " + ("map, " if "layout: mapped" in mapping["architecture_yaml"] else "") + "veri sahipliği)")
        print(f"{dec.relative_to(project).as_posix()}: bu keşifte {added} karar yazıldı (gerekçeleriyle)")
        print(f"akışlar: {n} akış, {len(written)} dosya (arch/flows/)")
        print(f"türetilenler: {', '.join(facts) or '-'}")
        print(f"taban: {base} (bugünkü ihlaller dondu; yenileri engellenir)")
        if not (project / lay.OWNERSHIP).exists():
            try:
                print("risk alanları (taslak): " + "; ".join(lay.write_ownership(project)))
            except lay.LayoutError as exc:
                print(f"discover: risk alanları taslağı yazılamadı: {exc}", file=sys.stderr)
        print("gözden geçir, insan onayıyla commit'le. Sonra: nightshift layout anchor, nightshift layout verify")
        return 0
    if args.cmd == "clean":
        shutil.rmtree(project / _dc().WORK, ignore_errors=True)
        print("geçici keşif klasörü silindi")
        return 0
    return 2

