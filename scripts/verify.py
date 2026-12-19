"""layout verify, iş kapısı ve kod zekâsı komutları: akış denetimi, erteleme ve flow-diff.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("verify.bind(layout) çağrılmadı")
    return LAYOUT


def _flow_problems_at(cfg: Cfg, base: str, idents: list[str], run: str | None = None) -> set[tuple[str, str, str]]:
    """Akışların base commit'teki eksikleri: geçici, ayrık bir worktree'de değerlendirilir, sonra silinir.
    run verilirse dal testleri de orada koşulur (yalnız çağıranın verdiği akışlar için)."""
    tmp = Path(tempfile.mkdtemp(prefix="nightshift-base-"))
    root = cfg.project
    top = str(_lay().git_toplevel(root) or "")
    sub = root.resolve().relative_to(Path(top).resolve()) if top else Path(".")
    out: set[tuple[str, str, str]] = set()
    try:
        if subprocess.run(["git", "worktree", "add", "--detach", "-q", str(tmp / "b"), base], cwd=root, capture_output=True).returncode != 0:
            return out
        bcfg = _lay().load(tmp / "b" / sub)
        bproj = _lay().archmap().Project(bcfg, _lay().list_files(bcfg))
        for ident in idents:
            f = bproj.flow(ident)
            if f is None:
                continue
            for label, ok, detail in bproj.evaluate(f, run):
                if ok is False:
                    out.add((ident, label, re.sub(r":\d+\b", "", detail)))
    except (_lay().LayoutError, OSError, ValueError):
        pass
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp / "b")], cwd=root, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return out


DEFER_ENV = "NIGHTSHIFT_DEFER"


def gate_defer() -> dict[str, str]:
    """nightshift gate'in kapı komutuna verdiği ertelemeler: görevin eksiği -> onu teslim edecek görev (close aynısını uygular)."""
    try:
        got = json.loads(os.environ.get(DEFER_ENV) or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def defer_owner(ident: str, label: str, defer: dict[str, str]) -> str | None:
    """Akış satırının (verify etiketi: giriş, dal <ad>) eksiğini teslim edecek görev."""
    key = f"giriş:{ident}" if label == "giriş" else f"dal:{ident}#{label[4:]}" if label.startswith("dal ") else None
    return defer.get(key) if key else None


def deferred_flow(path: str, defer: dict[str, str]) -> str | None:
    """F8 ihlali (arch/flows/<feature>/<kavram>.yaml#<ad>) girişi ertelenmiş bir akışa aitse girişi yazacak görev."""
    file, _, name = path.rpartition("#")
    return defer_owner(".".join([*file.removeprefix(f"{_lay().FLOWS_DIR}/").removesuffix(".yaml").split("/"), name]), "giriş", defer)


def was_before(ident: str, label: str, detail: str, old: set[tuple[str, str, str]]) -> bool:
    """Etkilenen akışın eksiği base'de de var mıydı. Satır sayıları yok sayılır; ad listeli satırda ("…: a, b (…)")
    yeni liste eskinin alt kümesiyse de eskidir: iş eksiği azalttı, kırmadı."""
    d = re.sub(r":\d+\b", "", detail)
    if (ident, label, d) in old:
        return True

    def listed(text: str) -> tuple[str, set[str]] | None:   # "ön ek: a, b (açıklama)" -> ("ön ek", {a, b})
        m = re.fullmatch(r"(.*?): ([\w, ]+?)(?: \(.*\))?", text)
        return (m.group(1), {n.strip() for n in m.group(2).split(",")}) if m else None

    got = listed(d)
    if got is None:
        return False
    for i, lb, od in old:
        was = listed(od) if (i, lb) == (ident, label) else None
        if was and was[0] == got[0] and got[1] <= was[1]:
            return True
    return False


def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None,
             strict: bool = False, need: str | None = None) -> tuple[list[str], list[str]]:
    """nightshift close için: işin akışları tam mı (niyet = kod = test), hangi sözleşme değişiklikleri onay ister.
    `need`: işin bağlı olduğu bayrak önerisinin türü (surface beyanı koddan denetlenir)."""
    cfg = _lay().load(project)
    if cfg.ts:
        return ui_gate(cfg, flows, base)
    am = _lay().archmap()
    proj = am.Project(cfg, _lay().list_files(cfg))
    problems = []
    affected: list[str] = []
    files: list[str] = []
    if base:  # işin değiştirdiği paketleri adım olarak kullanan her akış da tam olmalı (başka feature'ın akışı bozulmasın)
        try:
            files = am.changed_files(cfg, base)
            affected = am.impact(proj, files, base, behavior=need == "behavior")["flows"]
        except ValueError as exc:
            problems.append(str(exc))
    others: list[tuple[str, str, str]] = []   # etkilenen (işin olmayan) akışların eksikleri: base'de de varsa bu iş kırmadı
    for ident in [*flows, *[a for a in affected if a not in flows]]:
        f = proj.flow(ident)
        if f is None:
            problems.append(f"akış yok: {ident} (arch/flows/<feature>/<kavram>.yaml)")
            continue
        for label, ok, detail in proj.evaluate(f):
            if ok is False and defer and defer_owner(ident, label, defer):
                continue
            if ok is False and ident not in flows and label.startswith("dal ") and detail == "testi yazılmamış":
                continue  # başkasının akışında beyan edilmiş test borcu: bu iş kırmadı (test silmek contract_changes'te onay ister)
            if ok is False and ident not in flows:
                others.append((ident, label, detail))
            elif ok is False:
                problems.append(f"akış {ident} [{label}] {detail}")
    if others and base:
        before = _flow_problems_at(cfg, base, sorted({i for i, _, _ in others}))
        others = [x for x in others if not was_before(*x, before)]
    problems += [f"akış {i} (değişiklikten etkilenen akış) [{lb}] {d}" for i, lb, d in others]
    try:
        reasons = am.contract_changes(cfg, proj, base, strict) if base else []
        if base:   # testlerin silinmesi ya da zayıflaması onay ister, iddiasız ve yüzeyi testsiz iş yazara döner
            problems += untested_surface(cfg, proj, am, base, files)
            reasons += surface_breaks(cfg, proj, am, base, files) if need == "surface" else []
            weak, why = am.test_changes(cfg, base, files)
            problems += weak
            reasons += why
    except ValueError as exc:
        problems.append(str(exc))
        reasons = []
    return problems, reasons


def surface_breaks(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """`need: surface` (yeni işlem) beyanlı işte var olan ve başka paketin kullandığı işlemin imzası değiştiyse onay nedeni."""
    pkgs = am.src_pkgs(cfg, [f for f in files if f.endswith(".py")])
    old_idx = am.base_index(cfg, base, pkgs)
    out = []
    for pkg in sorted(pkgs):
        old, new = am.op_signatures(old_idx, pkg), am.op_signatures(proj.idx, pkg)
        for op in sorted(k for k in old if old[k] != new.get(k)):
            if who := _lay().archfacts().users_of(proj, pkg, op):
                out.append(f"beyan yeni işlem, var olan {pkg}.{op} {'değişti' if op in new else 'silindi'} (kullanan: {', '.join(who)}); "
                           f"davranış değişikliğiyse bayrak --need behavior --op {op} olmalıydı")
    return out


def untested_surface(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """İşin eklediği ya da imzasını değiştirdiği lib ve infra işlemlerinden testi olmayanlar (yazar düzeltir).
    İmzası değişmeyen eski testsiz işlem bu işin borcu değildir."""
    pkgs = sorted(k for k in am.src_pkgs(cfg, [f for f in files if f.endswith(".py")]) if k.split("/")[0] in ("lib", "infra"))
    added: dict[str, set[int] | None] = {}
    run = lambda *a: subprocess.run(["git", *a], cwd=cfg.project, capture_output=True, text=True)
    moved = {p[2]: p[1] for p in (ln.split("\t") for ln in run("diff", "--name-status", "--relative", "-M", base).stdout.splitlines())
             if len(p) == 3 and p[0].startswith("R")}   # yeni yol -> tabandaki yol: taşınan dosya yeni değildir

    def lines(path: str) -> set[int] | None:   # tabanda olmayan dosya: hepsi yeni (None)
        if path not in added:
            old = moved.get(path, path)
            if run("cat-file", "-e", f"{base}:./{old}").returncode:
                added[path] = None
            else:
                got: set[int] = set()
                for m in re.finditer(r"(?m)^@@ -\S+ \+(\d+)(?:,(\d+))? @@", run("diff", "-U0", "-M", base, "--", old, path).stdout):
                    got |= set(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
                added[path] = got
        return added[path]
    out = []
    for pkg in pkgs:
        for name, (n, path, first, last) in _lay().archfacts().surface_tests(proj, am, pkg).items():
            if n:
                continue
            got = lines(path)
            if got is None or any(first <= x <= last for x in got):
                out.append(f"{pkg}.{name}: yüzey işleminin testi yok ({path}:{first}); onu doğrudan çağıran test yaz")
    return out


def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    """Frontend işi: widgets.<ad> kimlikleri; sözleşme tam mı, sözleşme değişti mi."""
    ui = _lay().ui_project(cfg)
    problems = []
    for ident in flows:
        kind, _, name = ident.partition(".")
        if kind != "widgets" or name not in ui.widgets:
            problems.append(f"widget yok: {ident} (widgets.<ad>)")
            continue
        for r in ui.evaluate([name], run=False)[0]["rows"]:
            if r["ok"] is False:
                problems.append(f"{ident} [{r['check']}] {r['detail']}")
    reasons = []
    if base:
        def git(args):
            return subprocess.run(["git", *args], cwd=cfg.project, capture_output=True, text=True).stdout
        reasons = _lay().uimap().contract_changes(cfg, base, git)
    return problems, reasons


def ui_command(cfg: Cfg, args) -> int:
    ui = _lay().ui_project(cfg)
    if args.cmd == "anchor":
        print("\n".join(ui.anchor()))
        return 0
    if args.cmd != "verify":
        raise _lay().LayoutError(f"{args.cmd} frontend için yok; anchor ve verify var")
    names = []
    for t in args.target or ui.widgets:
        name = t.split(".", 1)[1] if t.startswith("widgets.") else t
        if name not in ui.widgets:
            raise _lay().LayoutError(f"widget yok: {t}")
        names.append(name)
    report = [r for r in ui.evaluate(names, args.run) if r["rows"]]
    for pg in ui.pages:
        bad = ui.page_rows(pg)
        if bad:
            report.append({"widget": f"(sayfa {pg})", "ok": False, "rows": [{"check": r, "rule": r, "ok": False, "detail": m} for r, _, m in bad]})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if r["ok"] and not args.all:
                continue
            print(f"{'✓' if r['ok'] else '✗'} {r['widget']}")
            for row in r["rows"]:
                if args.all or row["ok"] is not True:
                    print(f"   {MARK[row['ok']]} {row['check']:24} {row['detail']}")
        print(f"verify: {sum(r['ok'] for r in report)}/{len(report)} widget tam")
    return 0 if all(r["ok"] for r in report) else 1


# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
MARK = {True: "✓", False: "✗", None: "?"}


def code_command(project: Path, args) -> int:
    cfg = _lay().load(project)
    if cfg.ts:
        return ui_command(cfg, args)
    am = _lay().archmap()
    proj = am.Project(cfg, _lay().list_files(cfg))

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
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in _lay().list_files(cfg)}
            inputs = _lay().resource_inputs(cfg, files)
            rows, bad, code, example, _ = inputs
            file = _lay().resource_file(cfg.project)
            if bad:
                raise _lay().LayoutError(f"{file}: {bad}")
            if rows is None and file == _lay().system().FILE:   # dosya var, bölüm yok
                file += " resources bölümü"
            af, used = _lay().archfacts(), proj.graph()[1]
            try:
                say("\n".join(_lay().resources().view(rows, args.resource, cfg.inventory.get("infra", []), used,
                                                lambda pkg: [af.with_version(proj, e) for e in af._externals(proj, pkg)],
                                                code, example, _lay().compose_services(cfg.project), _lay().resource_warnings(cfg, files, inputs),
                                                file, cfg.planned.get("infra", []))))
            except ValueError as exc:
                raise _lay().LayoutError(str(exc)) from None
            return 0
        if args.cmd in ("api", "find", "errors"):
            feats = cfg.inventory.get("features", [])
            if args.cmd == "errors" and args.target.removeprefix("features/") not in feats:
                raise _lay().LayoutError(f"feature envanterde yok: {args.target} (envanter: {', '.join(feats) or 'boş'})")
            fn = {"api": am.api, "find": am.find, "errors": am.errors_of}[args.cmd]
            say("\n".join(fn(proj, args.target, args.name) if args.cmd == "api" else fn(proj, args.target)))
            return 0
        if args.cmd == "plan":
            if args.target and not proj.select(args.target):
                raise _lay().LayoutError(f"akış ya da feature yok: {args.target} (akışlar: nightshift layout anchor; ad: nightshift layout find <ad>)")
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
                raise _lay().LayoutError(f"akış yok: {target or '(proje)'}; arch/flows/<feature>/<kavram>.yaml yaz")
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
            main_run = _lay().main_tests_run(cfg)
            run = str(main_run or here or _lay().test_command(project, cfg.manifest.get("root")))
            if main_run and here and str(here) != main_run:
                say("not: tests.run ana dizindeki güncel hâliyle koşuluyor (iş dalındaki kopya eski)")
            _lay().check_test_command(cfg, run)
        evaluated = [(f, proj.evaluate(f, run)) for f in flows]
        defer = gate_defer()   # nightshift gate: bu görevin eksiğini başka açık görev teslim eder (close da saymaz)

        def held(ident: str, row: tuple) -> tuple:
            label, ok, detail = row
            owner = defer_owner(ident, label, defer) if ok is False else None
            return (label, None, f"ertelendi → {owner}: {detail}") if owner else row

        evaluated = [(f, [held(f["id"], row) for row in rows]) for f, rows in evaluated]
        # --base'in eklediği (istenmemiş) akışta base'de de aynı biçimde olan eksik bu değişikliğin değil: kapıyı kırmaz,
        # "önceden" diye ayrı gösterilir. İstenen akışlar her zaman tam olmalı. Karşılaştırma base'in ayrık worktree'sinde
        # (run varsa yalnız eksiği olan akışların testleri orada da koşulur).
        old: set[tuple[str, str, str]] = set()
        suspects = sorted({f["id"] for f, rows in evaluated if f["id"] not in named and any(r[1] is False for r in rows)})
        if args.base and suspects:
            old = _flow_problems_at(cfg, args.base, suspects, run)
        report, failed, blocked, preexisting = [], 0, 0, 0
        for f, rows in evaluated:
            if f["id"] not in named and old:
                marked = [(a, "önceden" if b is False and was_before(f["id"], a, c, old) else b, c) for a, b, c in rows]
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
                say(f"{MARK[r['ok']]} {r['flow']}")
                for row in r["rows"]:
                    if args.all or row["ok"] is not True:
                        say(f"   {MARK[row['ok']]} {row['check']:12} {row['detail']}")
            say(f"verify: {len(flows) - failed - blocked - preexisting}/{len(flows)} akış tam"
                + (f"; {blocked} akışın testi koşulamadı" if blocked else "")
                + (f"; {preexisting} etkilenen akışın eksiği {args.base[:10]}'de de vardı (bu değişikliğin değil, kapıyı kırmaz)"
                   if preexisting else "")
                + ("" if args.all or not flows else "  (her satır: --all)"))
            if proj.run_note:
                say(f"test komutu test koşamadı: {proj.run_note}. Kod değil komut ya da ortam (yorumlayıcı, bağımlılık): "
                    f"{_lay().MANIFEST} tests.run satırını projenin yorumlayıcısıyla (bağımlılıkların kurulu olduğu) koşacak biçimde düzelt; bu dallar ne geçti ne kaldı.")
            if proj.env_note:
                say("ortam hazır değil: testler bağlanamadı; bu dallar ne geçti ne kaldı, servisleri başlatıp --run'ı yeniden koş.")
                for line in env_hint(project, proj.env_hosts):
                    say(line)
                say(f"  ilk hata: {proj.env_note}")
        return 1 if failed or blocked else 0
    except ValueError as exc:
        raise _lay().LayoutError(str(exc))


def env_hint(project: Path, hosts: list[str]) -> list[str]:
    """verify --run ortam notu: bağlanılamayan adresi projenin kendi servisine bağlar (CI iş servisleri,
    development compose), başlatma betiğini söyler. Projede karşılığı yoksa yalnız adres ve bilinen varsayılan port."""
    if not hosts:
        return ["  bağlanılamayan adres: çıktıda adres yok; hangi servis olduğu bilinmiyor"]
    dm = _lay().deploymap()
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
    cfg = _lay().load(project)
    if cfg.ts:
        raise _lay().LayoutError("--sync yalnız backend akışları için")
    am = _lay().archmap()
    proj = am.Project(cfg, _lay().list_files(cfg))
    f = proj.flow(ident)
    if f is None:
        raise _lay().LayoutError(f"akış yok: {ident} (kimlik: <feature>.<kavram>.<ad>; liste: nightshift layout audit)")
    spec = f["spec"]
    mod, cls, fn = am.find_method(proj.idx, f["feature"], spec["service"], am.flow_code_concept(f))
    if fn is None:
        raise _lay().LayoutError(f"{ident}: servis metodu kodda yok ({spec['service']}); adımlar eşitlenemez")
    derived = am.Steps(proj.idx, f["feature"]).run(mod, fn, cls)
    old = [s for s in spec.get("steps") or [] if isinstance(s, dict)]
    rows = am.synced_steps(old, derived)
    path = project / f["file"] if not Path(f["file"]).is_absolute() else Path(f["file"])
    text = path.read_text(encoding="utf-8")
    try:
        new = am.sync_flow_text(text, f["key"], rows)
    except ValueError as exc:
        raise _lay().LayoutError(str(exc))
    if new == text:
        return [f"{ident}: adımlar zaten kodla aynı"]
    path.write_text(new, encoding="utf-8")
    kept = sum(1 for r in rows if "do" in r)
    return [f"{ident}: {len(old)} adım → {len(rows)} adım (açıklaması korunan {kept}); yazıldı: {f['file']}",
            "dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)"]


def flow_diff(project: Path, base: str) -> tuple[list[str], bool]:
    """Akış dosyalarını base ile karşılaştırır: her akış için 'yalnız açıklama', 'adımlar koda eşitlendi' ya da 'niyet değişti'.
    /nightshift:describe sonrası denetim: açıklama yazarken niyet değişmemeli."""
    af = _lay().archfacts()
    if base.startswith("-") or not re.fullmatch(r"[\w./@^~{}-]+", base):
        raise _lay().LayoutError(f"--base bir git ref'i olmalı (ör. HEAD, main, HEAD~1): {base!r}")
    try:
        names = subprocess.run(["git", "-C", str(project), "diff", "--name-only", "--relative", base, "--", "arch/flows"],
                               capture_output=True, text=True, check=True).stdout.split()
        names += subprocess.run(["git", "-C", str(project), "ls-files", "-o", "--exclude-standard", "--", "arch/flows"],
                                capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise _lay().LayoutError(f"git diff okunamadı ({base}): {getattr(exc, 'stderr', '') or exc}")
    lines, changed, synced = [], False, False
    for rel in sorted(set(n for n in names if n.endswith(".yaml"))):
        try:
            old_text = subprocess.run(["git", "-C", str(project), "show", f"{base}:./{rel}"], capture_output=True, text=True,
                                      check=True).stdout
            old = _lay().NIGHTSHIFT.parse_yaml(old_text) or {}
        except subprocess.CalledProcessError:
            old = {}
        except ValueError as exc:
            raise _lay().LayoutError(f"{rel} ({base}) okunamadı: {exc}")
        path = project / rel
        try:
            new = _lay().NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {} if path.exists() else {}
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

