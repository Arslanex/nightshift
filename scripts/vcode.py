"""Verify: kod komutları ve flow-diff.
Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """verify kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _host():
    if HOST is None:
        raise RuntimeError("bind(verify) çağrılmadı")
    return HOST


def code_command(project: Path, args) -> int:
    cfg = _host()._lay().load(project)
    if cfg.ts:
        return _host().ui_command(cfg, args)
    am = _host()._lay().archmap()
    proj = am.Project(cfg, _host()._lay().list_files(cfg))

    def say(text="", end="\n"):
        print(cfg.show(str(text)), end=end)
    try:
        if args.cmd == "anchor":
            say("\n".join(am.anchor(proj, args.target, args.concept, args.files)))
            return 0
        if args.cmd == "flow":
            say("\n".join(am.flow_view(proj, args.target, args.part)))
            return 0
        if args.cmd == "system":   # issue #15: dış kaynaklar
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in _host()._lay().list_files(cfg)}
            inputs = _host()._lay().resource_inputs(cfg, files)
            rows, bad, code, example, _ = inputs
            file = _host()._lay().resource_file(cfg.project)
            if bad:
                raise _host()._lay().LayoutError(f"{file}: {bad}")
            if rows is None and file == _host()._lay().system().FILE:   # dosya var, bölüm yok
                file += " resources bölümü"
            af, used = _host()._lay().archfacts(), proj.graph()[1]
            try:
                say("\n".join(_host()._lay().resources().view(rows, args.resource, cfg.inventory.get("infra", []), used,
                                                lambda pkg: [af.with_version(proj, e) for e in af._externals(proj, pkg)],
                                                code, example, _host()._lay().compose_services(cfg.project), _host()._lay().resource_warnings(cfg, files, inputs),
                                                file, cfg.planned.get("infra", []))))
            except ValueError as exc:
                raise _host()._lay().LayoutError(str(exc)) from None
            return 0
        if args.cmd in ("api", "find", "errors"):
            feats = cfg.inventory.get("features", [])
            if args.cmd == "errors" and args.target.removeprefix("features/") not in feats:
                raise _host()._lay().LayoutError(f"feature envanterde yok: {args.target} (envanter: {', '.join(feats) or 'boş'})")
            fn = {"api": am.api, "find": am.find, "errors": am.errors_of}[args.cmd]
            say("\n".join(fn(proj, args.target, args.name) if args.cmd == "api" else fn(proj, args.target)))
            return 0
        if args.cmd == "plan":
            if args.target and not proj.select(args.target):
                raise _host()._lay().LayoutError(f"akış ya da feature yok: {args.target} (akışlar: nightshift layout anchor; ad: nightshift layout find <ad>)")
            rows = am.plan(proj, args.target)
            if not rows:
                say("plan: eksik yok (akışlar kodda ve testte karşılıklı)")
            for i, (_, kind, what, flows) in enumerate(rows, 1):
                say(f"{i:2}. [{kind}] {what}  ← {flows}")
            return 0
        if args.cmd == "impact":
            files = args.files or am.changed_files(cfg, args.base or "HEAD")
            res = am.impact(proj, files, args.base, behavior=args.behavior)
            if args.json:
                say(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                for key, label in (("changed", "değişen"), ("surface_changed", "yüzeyi değişen"), ("affected", "etkilenen"),
                                   ("flows", "akışlar"), ("tests", "koşulacak testler")):
                    say(f"{label}: {', '.join(res[key]) or '-'}")
                for n in res["notes"]:
                    say(f"not: {n}")
            return 0
        flows = []
        named: set[str] = set()   # açıkça istenen akışlar: --base'in eklediği etkilenen akışlardan ayrı tutulur
        for target in args.target or ([] if args.base else [None]):
            got = proj.select(target)
            if not got:
                raise _host()._lay().LayoutError(f"akış yok: {target or '(proje)'}; arch/flows/<feature>/<kavram>.yaml yaz")
            flows += [f for f in got if f not in flows]
            named |= {f["id"] for f in got}
        if args.base:
            for ident in am.impact(proj, am.changed_files(cfg, args.base), args.base, behavior=args.behavior)["flows"]:
                f = proj.flow(ident)
                if f and f not in flows:
                    flows.append(f)
        run = None
        if args.run:
            here = (cfg.manifest.get("tests") or {}).get("run")
            main_run = _host()._lay().main_tests_run(cfg)
            run = str(main_run or here or _host()._lay().test_command(project, cfg.manifest.get("root")))
            if main_run and here and str(here) != main_run:
                say("not: tests.run ana dizindeki güncel hâliyle koşuluyor (iş dalındaki kopya eski)")
            _host()._lay().check_test_command(cfg, run)
        evaluated = [(f, proj.evaluate(f, run)) for f in flows]
        defer = _host().gate_defer()   # nightshift gate: bu görevin eksiğini başka açık görev teslim eder (close da saymaz)

        def held(ident: str, row: tuple) -> tuple:
            label, ok, detail = row
            owner = _host().defer_owner(ident, label, defer) if ok is False else None
            return (label, None, f"ertelendi → {owner}: {detail}") if owner else row

        evaluated = [(f, [held(f["id"], row) for row in rows]) for f, rows in evaluated]
        # --base'in eklediği (istenmemiş) akışta base'de de aynı biçimde olan eksik bu değişikliğin değil: kapıyı kırmaz,
        # "önceden" diye ayrı gösterilir. İstenen akışlar her zaman tam olmalı. Karşılaştırma base'in ayrık worktree'sinde
        # (run varsa yalnız eksiği olan akışların testleri orada da koşulur).
        old: set[tuple[str, str, str]] = set()
        suspects = sorted({f["id"] for f, rows in evaluated if f["id"] not in named and any(r[1] is False for r in rows)})
        if args.base and suspects:
            old = _host()._flow_problems_at(cfg, args.base, suspects, run)
        report, failed, blocked, preexisting = [], 0, 0, 0
        for f, rows in evaluated:
            if f["id"] not in named and old:
                marked = [(a, "önceden" if b is False and _host().was_before(f["id"], a, c, old) else b, c) for a, b, c in rows]
                preexisting += any(b == "önceden" for _, b, _ in marked) and not any(b is False for _, b, _ in marked)
                rows = [(a, None if b == "önceden" else b, f"önceden de böyleydi ({args.base[:10]}): {c}" if b == "önceden" else c)
                        for a, b, c in marked]
            bad = any(r[1] is False for r in rows)
            stuck = run is not None and any(r[1] is None and r[0].startswith("dal ") and not r[2].startswith(("önceden de böyleydi", "ertelendi"))
                                            for r in rows)
            failed += bad
            blocked += stuck and not bad
            ok = None if stuck and not bad else not bad
            if ok and any(r[2].startswith(("önceden de böyleydi", "ertelendi")) for r in rows):
                ok = None   # tam değil ama bu değişiklik kırmadı ya da eksiği başka görev teslim eder
            report.append({"flow": f["id"], "ok": ok, "rows": [{"check": a, "ok": b, "detail": c} for a, b, c in rows]})
        if args.json:
            say(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            for r in report:  # varsayılan: yalnız eksik akışlar ve eksik satırları (--all: her satır)
                if r["ok"] and not args.all:
                    continue
                say(f"{_host().MARK[r['ok']]} {r['flow']}")
                for row in r["rows"]:
                    if args.all or row["ok"] is not True:
                        say(f"   {_host().MARK[row['ok']]} {row['check']:12} {row['detail']}")
            say(f"verify: {len(flows) - failed - blocked - preexisting}/{len(flows)} akış tam"
                + (f"; {blocked} akışın testi koşulamadı" if blocked else "")
                + (f"; {preexisting} etkilenen akışın eksiği {args.base[:10]}'de de vardı (bu değişikliğin değil, kapıyı kırmaz)"
                   if preexisting else "")
                + ("" if args.all or not flows else "  (her satır: --all)"))
            if proj.run_note:
                say(f"test komutu test koşamadı: {proj.run_note}. Kod değil komut ya da ortam (yorumlayıcı, bağımlılık): "
                    f"{_host()._lay().MANIFEST} tests.run satırını projenin yorumlayıcısıyla (bağımlılıkların kurulu olduğu) koşacak biçimde düzelt; bu dallar ne geçti ne kaldı.")
            if proj.env_note:
                say("ortam hazır değil: testler bağlanamadı; bu dallar ne geçti ne kaldı, servisleri başlatıp --run'ı yeniden koş.")
                for line in env_hint(project, proj.env_hosts):
                    say(line)
                say(f"  ilk hata: {proj.env_note}")
        return 1 if failed or blocked else 0
    except ValueError as exc:
        raise _host()._lay().LayoutError(str(exc))

def env_hint(project: Path, hosts: list[str]) -> list[str]:
    """verify --run ortam notu: bağlanılamayan adresi projenin kendi servisine bağlar (CI iş servisleri,
    development compose), başlatma betiğini söyler. Projede karşılığı yoksa yalnız adres ve bilinen varsayılan port."""
    if not hosts:
        return ["  bağlanılamayan adres: çıktıda adres yok; hangi servis olduğu bilinmiyor"]
    dm = _host()._lay().deploymap()
    services, scripts = dm.test_services(project)
    out, names = [], []
    for h in hosts:
        port = re.search(r":(\d+)", h).group(1)
        hit = dm.services_for_port(services, port)
        if hit:
            names += [s["name"] for s in hit if s["name"] not in names]
            out.append(f"  bağlanılamayan adres: {h.split(' ')[0]} -> " + ", ".join(
                f"{s['name']} ({s['sources'][0]})" for s in hit))
        else:
            out.append(f"  bağlanılamayan adres: {h} (projede bu portu yayımlayan servis bulunamadı)")
    starts = [s["script"] for s in scripts if set(names) & set(s["starts"])] or [s["script"] for s in scripts]
    if starts:
        out.append("  başlatmak için: " + " ya da ".join(starts))
    return out

def sync_flow(project: Path, ident: str) -> list[str]:
    """nightshift layout draft --sync: tek akışın adımlarını kodun bugünkü sırasıyla yeniden yazar. Giriş, servis, dallar ve
    testler değişmez; eşleşen adımın do/note/writes alanı korunur. Sonuç flow-diff'te 'koda eşitleme' sayılır."""
    cfg = _host()._lay().load(project)
    if cfg.ts:
        raise _host()._lay().LayoutError("--sync yalnız backend akışları için")
    am = _host()._lay().archmap()
    proj = am.Project(cfg, _host()._lay().list_files(cfg))
    f = proj.flow(ident)
    if f is None:
        raise _host()._lay().LayoutError(f"akış yok: {ident} (kimlik: <feature>.<kavram>.<ad>; liste: nightshift layout audit)")
    spec = f["spec"]
    mod, cls, fn = am.find_method(proj.idx, f["feature"], spec["service"], am.flow_code_concept(f))
    if fn is None:
        raise _host()._lay().LayoutError(f"{ident}: servis metodu kodda yok ({spec['service']}); adımlar eşitlenemez")
    derived = am.Steps(proj.idx, f["feature"]).run(mod, fn, cls)
    old = [s for s in spec.get("steps") or [] if isinstance(s, dict)]
    rows = am.synced_steps(old, derived)
    path = project / f["file"] if not Path(f["file"]).is_absolute() else Path(f["file"])
    text = path.read_text(encoding="utf-8")
    try:
        new = am.sync_flow_text(text, f["key"], rows)
    except ValueError as exc:
        raise _host()._lay().LayoutError(str(exc))
    if new == text:
        return [f"{ident}: adımlar zaten kodla aynı"]
    path.write_text(new, encoding="utf-8")
    kept = sum(1 for r in rows if "do" in r)
    return [f"{ident}: {len(old)} adım → {len(rows)} adım (açıklaması korunan {kept}); yazıldı: {f['file']}",
            "dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)"]

def flow_diff(project: Path, base: str) -> tuple[list[str], bool]:
    """Akış dosyalarını base ile karşılaştırır: her akış için 'yalnız açıklama', 'adımlar koda eşitlendi' ya da 'niyet değişti'.
    /nightshift:describe sonrası denetim: açıklama yazarken niyet değişmemeli."""
    af = _host()._lay().archfacts()
    if base.startswith("-") or not re.fullmatch(r"[\w./@^~{}-]+", base):
        raise _host()._lay().LayoutError(f"--base bir git ref'i olmalı (ör. HEAD, main, HEAD~1): {base!r}")
    try:
        names = subprocess.run(["git", "-C", str(project), "diff", "--name-only", "--relative", base, "--", "arch/flows"],
                               capture_output=True, text=True, check=True).stdout.split()
        names += subprocess.run(["git", "-C", str(project), "ls-files", "-o", "--exclude-standard", "--", "arch/flows"],
                                capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise _host()._lay().LayoutError(f"git diff okunamadı ({base}): {getattr(exc, 'stderr', '') or exc}")
    lines, changed, synced = [], False, False
    for rel in sorted(set(n for n in names if n.endswith(".yaml"))):
        try:
            old_text = subprocess.run(["git", "-C", str(project), "show", f"{base}:./{rel}"], capture_output=True, text=True,
                                      check=True).stdout
            old = _host()._lay().NIGHTSHIFT.parse_yaml(old_text) or {}
        except subprocess.CalledProcessError:
            old = {}
        except ValueError as exc:
            raise _host()._lay().LayoutError(f"{rel} ({base}) okunamadı: {exc}")
        path = project / rel
        try:
            new = _host()._lay().NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {} if path.exists() else {}
        except ValueError as exc:
            lines.append(f"✗ {rel}: okunamadı: {exc}")
            changed = True
            continue
        old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                lines.append(f"✗ {rel} {key}: akış {'eklendi' if key in new else 'silindi'}")
                changed = True
            elif old[key] != new[key]:
                kind = af.change_kind(old[key], new[key])
                moved = af.rebound_tests(old[key], new[key]) if kind != "intent" else []
                if moved:
                    lines.append(f"✗ {rel} {key}: test bağı değişti ({'; '.join(moved)})")
                    changed = True
                    continue
                synced = synced or kind == "sync"
                changed = changed or kind == "intent"
                lines.append({"describe": f"✓ {rel} {key}: yalnız açıklama",
                              "sync": f"✓ {rel} {key}: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)",
                              "intent": f"✗ {rel} {key}: niyet değişti"}[kind])
    lines.append("flow-diff: " + ("niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)" if changed else
                                  "adımlar koda eşitlendi, niyet aynı" if synced else
                                  "yalnız açıklama değişti" if lines else "akış dosyası değişmedi"))
    return lines, changed
