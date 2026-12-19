"""Plan kapısı: mutasyon, katman ve faz geçişi.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """plan.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _pl():
    if HOST is None:
        raise RuntimeError("bind(plan) çağrılmadı")
    return HOST


def mutation_lines(c, pl: _pl().Plan, project, pid: str, ph: dict, hold: bool) -> list[str]:
    """Faz kapanışının mutasyon satırları. Yaşayan mutasyon kapıyı tutar; ortam yoksa eski 'koşmadı' notu kalır."""
    try:
        return _pl().phase_mutation(c, pl, project, pid, ph)
    except c.Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 — mutasyon aracı düşerse fazın kapanışı buna bağlıdır
        text = " ".join(str(exc).split())[:200]
        if hold:
            raise c.Refuse(f"faz kapanışında mutasyon koşmadı; faz arşivlenmedi: {text}", c.EXIT_LIMIT)
        return [f"mutasyon koşmadı: {text}"]


def exit_tests(c, pl: _pl().Plan, project, exiting: list[str], shutdown: bool = True) -> str | None:
    """Faz çıkışı: bütün test takımı ana dalda bir kez. Kalan test ya da kabul edilmemiş atlanan test hatadır (atlanan
    test, ortamı olmadığı için hiç koşmamış testtir). tests.run yoksa koşmaz."""
    res = _pl().run_suite(c, pl, project, "faz çıkış testleri", "faz arşivlenmedi", shutdown=shutdown)
    if isinstance(res, str):
        return res
    rc, out, _ = res
    if rc != 0:
        tail = "\n  ".join([ln for ln in out.splitlines() if ln.strip()][-15:])
        raise c.Refuse(f"faz çıkışında testler kalıyor (çıkış {rc}); faz arşivlenmedi:\n  {tail}", c.EXIT_LIMIT)
    count, names = _pl().skipped_tests(out)
    accepted = {x.get("test") for pid in exiting for x in (pl.load(pid).get("accepted_skips") or []) if isinstance(x, dict)}
    open_ = [n for n in names if n not in accepted]
    if open_:
        pid = exiting[0] if exiting else "<faz>"
        raise c.Refuse(f"faz çıkışında {count} atlanan test var, {len(open_)} anahtar kabul edilmedi; faz arşivlenmedi. "
                       "Atlanan test hiç koşmamış testtir: ortamı kur ve yeniden koş, ya da kullanıcıya göster; kabul ederse "
                       f"nightshift plan accept-skip {pid} \"<anahtar>\" --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(open_), c.EXIT_LIMIT)
    return f"faz çıkış testleri geçti ({count} atlanan, hepsi kabul edildi)" if count else "faz çıkış testleri geçti, atlanan yok"


GATE_FIX = ("düzelt: satırda çare varsa uygula, düzeltme görevi ekle (nightshift plan add {pid} --kind fix …) ya da planı değiştir "
            "(FR'nin phase'i, data.yaml kararla; FR'nin taşındığı kapsam onaylı faz yeniden kapsam onayı ister); değişiklikten sonra kapı yeniden koşar (nightshift plan advance; elle yürütülen "
            "fazda nightshift archive). Değişiklik olmadan aynı farkı bulur: dur, kullanıcıya sor")


def gap_text(gaps: list) -> str:
    return "; ".join(map(str, gaps[:3])) + (f" (+{len(gaps) - 3})" if len(gaps) > 3 else "")


def flow_gaps(c, arch: Path, flows: list[str]) -> list[str]:
    """Akışların verify eksikleri (ana dalda, testler koşulmadan: testler faz çıkışında bütün takımla koştu). `arch`: mimari klasörü."""
    proc = subprocess.run([sys.executable, str(Path(c.__file__).resolve()), "layout", "verify", *flows, "--json"],
                          cwd=arch, capture_output=True, text=True)
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise c.Refuse(f"faz kapısı koşulamadı (layout verify): {(proc.stderr or proc.stdout).strip()[-200:]}; faz arşivlenmedi", c.EXIT_LIMIT)
    return [f"{r['flow']}: {row['check']} {row['detail']}" for r in report if r.get("ok") is False
            for row in r.get("rows") or [] if row.get("ok") is False]


def tier_gates(c, pl: _pl().Plan, project, who: str) -> None:
    """Bekleyen katman kapılarını koşar (bütün takım ana dalda bir kez) ve sonucu fazın tier_gates alanına yazar. Yalnız kalan
    testler commit'e bağlanır (düzeltme birleşince commit değişir, kapı yeniden koşar); ortam, süre ya da bildirim sorunu
    commit'iyle hata olarak yazılır; yeni commit'te ya da GATE_RETRY dolunca yeniden denenir. Çıktı stderr'e gider (next --json bozulmasın). Aynı anda tek kapı koşar."""
    import contextlib
    head = c.git(["rev-parse", "HEAD"], project.root)[1].strip()
    pending = set()
    for pid, ph in pl.live().items():
        for tid, t in ph["tasks"].items():
            if ph.get("status") != "active" or not pl.startable(pid, ph, tid, t):
                continue
            below = pl.below(pid, ph, tid, t)
            key = pl.tier_gate_key(ph, t, below)
            rec = ((ph.get("tier_gates") or {}).get(key) or {}) if key else {}
            if not key or rec.get("ok"):
                continue
            # bozuk ortam her çağrıyı tutmasın: koşulamayan kapı yeni commit'te (ör. ortam düzeltmesi) ya da GATE_RETRY sonra
            if rec.get("commit") != head or (rec.get("error") and time.time() - float(rec.get("at") or 0) >= _pl().GATE_RETRY):
                pending.add((pid, key))
    if not pending:
        return
    lock = project.locks / "tier-gate.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    limit = float(project.setting("gate_timeout_minutes")) * 60
    if lock.exists() and time.time() - lock.stat().st_mtime > limit + 300:
        lock.unlink(missing_ok=True)   # çöken koşunun kilidi
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return   # başka çağrı koşuyor: görevler beklemede kalır
    os.close(fd)
    rec = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            print(f"katman kapısı ({', '.join(f'{p} katman {k}' for p, k in sorted(pending))}): ana dalda bütün testler", flush=True)
            try:
                res = _pl().run_suite(c, pl, project, "katman kapısı testleri", "üst katman başlamaz")
            except c.Refuse as exc:   # ortam, süre ya da bildirim: commit'iyle hata kaydı, bekleme nedeni olur
                print(str(exc), flush=True)
                lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()] or ["?"]
                why = lines[0].removesuffix(":") + (f": {lines[-1]}" if len(lines) > 1 else "")   # asıl hata son satırda
                rec = {"error": why[:200], "at": int(time.time()), "commit": head}
                return
            if isinstance(res, str):
                return
            rc, out, _ = res
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            rec = {"commit": head, "ok": rc == 0}
            if rc:
                rec["tail"] = " | ".join(lines[-3:])[:300] or f"çıkış {rc}"
            print("katman kapısı geçti" if rc == 0 else f"katman kapısında testler kalıyor (çıkış {rc}):\n  " + "\n  ".join(lines[-15:]), flush=True)
    finally:
        lock.unlink(missing_ok=True)
        if rec:
            with project.mutex():
                for pid, key in pending:
                    ph = pl.load(pid)
                    ph.setdefault("tier_gates", {})[key] = rec
                    pl.save(pid, ph)
                    project.event(who, pid, "plan", why=f"katman kapısı {key}: " + ("koşulamadı" if rec.get("error") else
                                                                                   "geçti" if rec["ok"] else "kaldı"))


def phase_mutation(c, pl: _pl().Plan, project, pid: str, ph: dict) -> list[str]:
    """Faz kapanışında etkinlik: fazın değiştirdiği, risk sınıfı onay isteyen alanlardaki fonksiyonlara mutasyon
    (layout mutate). Yaşayan mutasyon fazı tutar; ortam yoksa 'koşmadı' notu kapıyı tutmaz."""
    limit = int(project.setting("mutation_limit"))
    lay, std, _ = pl.std()
    if limit <= 0 or std is None or std.ts or not (std.manifest.get("tests") or {}).get("run"):
        return []
    cfg = lay.load(lay.plan_root(project.root))   # ana dal (advance iş worktree'sinden çağrılsa da)
    bases = [r["base"] for r in project.records() if r.get("task") in ph["tasks"] and r.get("base")]
    rc, start = c.git(["merge-base", "--octopus", *bases], cfg.project) if bases else (1, "")
    if rc != 0 or not start:
        return []
    src = cfg.src.relative_to(cfg.project).as_posix()
    areas = project.ownership().get("areas") or {}
    risky = lambda f: any(c.requires_for(project, areas[n].get("risk"))["approval"]
                          for n in c.path_areas(areas, (cfg.project / f).relative_to(project.root).as_posix()))
    files = [f for f in c.git(["diff", "--name-only", "--relative", start, "--", src], cfg.project)[1].split()
             if f.endswith(".py") and (cfg.project / f).is_file() and risky(f)]
    if not files:
        return []
    minutes = min(10.0, float(project.setting("gate_timeout_minutes")))
    result = lay.mutate(cfg.project, files, since=start, limit=limit, minutes=minutes)
    lines = lay.mutate_lines(result)
    if result.get("survived"):
        raise c.Refuse("faz kapanışında yaşayan mutasyon; faz arşivlenmedi:\n" + "\n".join(lines), c.EXIT_LIMIT)
    return lines


def close_gate(c, pl: _pl().Plan, project, exiting: list[str], who: str) -> None:
    """Faz kapısı (birleştirme ve çıkış testlerinden sonra, ana dalda): fazın veri kıyasında açık fark yok
    (layout data-diff --phase) ve fazın FR'lerini karşılayan akışlar verify'da tam. Düşen faz active'e döner ve açık
    farkları gate'e yazılır (plan add düzeltme görevini kabul eder, nightshift next söyler); geçen faz done olur ve
    kapanış kaydını (closing) alır. Testler burada bütün takımla koşar: FR akışlarının testleri oradadır."""
    dirty = [ln for ln in c.git(["status", "--porcelain", "--", ".", ":!.claude"], project.root)[1].splitlines()
             if ln.strip()]   # testlerden önce: testlerin bıraktığı dosyalar sayılmaz; kapı bu hâli sınar
    lay, cfg, _ = pl.std()
    env = ((cfg.manifest.get("tests") or {}).get("env") if cfg else None) or {}
    hold = bool(env.get("down"))
    try:
        tests = exit_tests(c, pl, project, exiting, shutdown=not hold)
        if tests:
            print(tests, flush=True)
        index, failed = pl.index(), []
        _mark_phases(c, pl, project, exiting, who, lay, cfg, dirty, hold, tests, index, failed)
    finally:
        if hold:
            _pl().env_down(c, pl, project)


def _mark_phases(c, pl, project, exiting, who, lay, cfg, dirty, hold, tests, index, failed) -> None:
    for pid in exiting:
        ph = pl.load(pid)
        if cfg is None or cfg.ts:
            data = ["veri kıyası koşmadı: " + ("frontend projesi" if cfg else "mimari bildirimi yok")]
        else:   # ana dalda (advance iş worktree'sinden çağrılsa da)
            data = [ln.strip() for ln in lay.data_diff(pl.main_arch, pid)[0]]
        gaps = [f"veri: {ln.removeprefix('hata: ')}" for ln in data if ln.startswith("hata:")]
        gaps += [f"gereksinim: {m}" for _, _, m in lay.requirement_problems(pl.main_arch, cfg)[0]
                 if not pl.later_only(m, pid)] if cfg is not None and not cfg.ts else []
        bare = pl.fr_cover(pid)[2]   # faz bittikten sonra eklenen akışsız FR kapıdan geçmez
        gaps += [f"akış: akışı olmayan FR: {', '.join(bare)}"] if bare else []
        flows = pl.exits(pid, ph)   # FR'li fazda FR'leri karşılayan akışlar, FR'sizde elle yazılan çıkış
        gaps += [f"akış: {g}" for g in flow_gaps(c, pl.main_arch, flows)] if flows else []
        frs = pl.fr_cover(pid)[0]
        if gaps:
            ph.update(status="active", gate={"at": c.stamp(), "open": gaps, "mark": pl.gate_mark(ph),
                                             "frs": sorted(set(frs) | set((ph.get("gate") or {}).get("frs") or []))})
            failed.append(pid)
            project.event(who, pid, "plan", why=f"faz kapısında açık fark: {gap_text(gaps)}")
        else:   # kapıdan döndükten sonra başka faza taşınan FR'ler kapanışta görünür
            moved = sorted(set((ph.pop("gate", None) or {}).get("frs") or []) - set(frs))
            cards = [p for p in pl.new_cards(pid) if not pl.approved(p)]
            try:   # örneklem bilgidir, kapıyı tutmaz
                sample = pl.evidence_sample(pid, ph)
            except Exception as exc:   # noqa: BLE001
                sample = [f"örneklem çıkarılamadı: {' '.join(str(exc).split())[:200]}"]
            mutation = mutation_lines(c, pl, project, pid, ph, hold)
            docs = _pl().phase_docs(c, project, ph)
            head = c.git(["rev-parse", "HEAD"], project.root)[1].strip()
            ph.update(status="done", closing={"at": c.stamp(), "data": data, "tests": tests or "-", **({"moved": moved} if moved else {}),
                                              **({"cards": cards} if cards else {}), **({"evidence": sample} if sample else {}),
                                              **({"mutation": mutation} if mutation else {}),
                                              **({"docs": docs} if docs else {}),
                                              **({"commit": head} if head else {}),
                                              **({"dirty": len(dirty)} if dirty else {})})   # kapı çalışma ağacını sınadı
        index[pid] = {**index[pid], "status": ph["status"]}
        pl.save(pid, ph)
    pl.write_index(index)
    if failed:
        lines = [f"  {pid}: {g}" for pid in failed for g in pl.load(pid)["gate"]["open"]]
        raise c.Refuse(f"faz kapısında açık fark; {', '.join(failed)} arşivlenmedi, active'e döndü:\n" + "\n".join(lines)
                       + "\n" + GATE_FIX.format(pid=failed[0]), c.EXIT_LIMIT)


def cmd_advance(c, pl: _pl().Plan, project, who: str) -> int:
    """Onaylı planda faz geçişi: biten fazın görev dallarını yerelde birleştir, fazı arşivle, sıradaki onaylı fazı etkinleştir.
    Sıradaki faz onaylı değilse (ya da onaydan sonra görev eklendiyse) durur: plan kullanıcının kararıdır."""
    pl.sync()   # görevleri biten ve FR'leri taşınan faz plan değişikliğinden beri done olmuş olabilir
    index = pl.index()
    exiting = pl.closing()
    running = [pid for pid, r in index.items() if not r.get("archive") and r.get("status") == "active" and pid not in exiting]
    gated = pl.gates() if running else {}
    if running and all(pid in gated for pid in running):   # kapıdan döndü, değişiklik yok ya da düzeltme sürüyor
        raise c.Refuse("faz kapısı yeniden koşulmadı:\n" + "\n".join(pl.gate_lines()), c.EXIT_LIMIT)
    if running:
        raise c.Refuse(f"{', '.join(running)} sürüyor; faz bitmeden geçilmez (nightshift next)")
    unmerged = []
    for pid in exiting:
        for tid, t in pl.load(pid)["tasks"].items():
            if t.get("status") == "done" and t.get("work"):
                reason = c.merge_into_root(project, project.record(t["work"]), who)
                if reason:
                    unmerged.append(f"{tid} {t['work']}: {reason}")
    if unmerged:
        raise c.Refuse("biten fazın dalları birleşmedi; faz arşivlenmedi:\n  " + "\n  ".join(unmerged), c.EXIT_CONFLICT)
    _pl().backlog_gate(c, pl, exiting)
    if exiting:
        close_gate(c, pl, project, exiting, who)
    moved = c.archive_phases(project, pl)
    if moved:
        print(f"arşivlenen faz: {', '.join(moved)}")
    if pl.stop() == "taslak" and moved:
        print("durma biçimi taslak: dur, nightshift digest ile rapor ver")
        return c.EXIT_LIMIT
    nxt = pl.next_planned()
    if not nxt:
        print("plan bitti: sıradaki planlı faz yok")
        return 0
    ph = pl.load(nxt)
    pl.unsettled_refusal(f"{nxt} etkinleşmedi (onaydan sonra yazılan karar; plan bu kararların üstüne kurulur)",
                         hold=pl.stop() != "taslak")
    if not _pl().approval(ph):
        raise c.Refuse(f"{nxt} onaylı değil: taslağı kullanıcıya göster; onaylarsa nightshift plan approve {nxt} --why \"<kullanıcının sözü>\"", c.EXIT_LIMIT)
    gaps = pl.approval_gaps(nxt, ph)
    if gaps:
        raise c.Refuse(f"{nxt} onayından sonra eklenen görevler onaysız: {', '.join(gaps)}; kullanıcıya sor, {pl.reapprove_hint(nxt, _pl().approval(ph).get('scope'))}", c.EXIT_LIMIT)
    errors, _ = pl.check(nxt)
    if errors:
        raise c.Refuse(f"{nxt} plan hataları var; etkinleşmedi:\n  " + "\n  ".join(errors), c.EXIT_LIMIT)
    ph["status"] = "active"
    index = pl.index()
    index[nxt] = {"title": ph.get("title"), "status": "active"}
    pl.write_index(index)
    pl.save(nxt, ph)
    project.event(who, nxt, "plan", why=f"faz active (onaylı plan): {ph.get('title')}")
    print(f"{nxt} active: {ph.get('title')}")
    if pl.stop() == "faz":
        print("durma biçimi faz: dur, nightshift digest ile rapor ver")
        return c.EXIT_LIMIT
    return 0


def cmd_assume(c, pl: _pl().Plan, a, who: str) -> int:
    ph = pl.load(a.phase)
    rows = ph.get("assumptions") or []
    if a.settle is not None:
        if not a.why:
            raise c.Refuse("--settle kullanıcının sözünü ister: --why \"<kullanıcının sözü>\"", 2)
        if not 1 <= a.settle <= len(rows):
            raise c.Refuse(f"{a.phase}: {a.settle}. varsayım yok ({len(rows)} varsayım)", 2)
        i, verb = a.settle, "kapandı"
        rows[i - 1]["settled"] = a.why
    elif a.text:
        same = next((k for k, x in enumerate(rows, 1) if x.get("text") == a.text), None)
        if same:   # aynı karar: yalnız yeni etkilenenler eklenir
            i, verb = same, "güncellendi"
            rows[i - 1]["on"] = list(dict.fromkeys([*(rows[i - 1].get("on") or []), *a.on]))
        else:
            rows.append({"text": a.text, "on": list(dict.fromkeys(a.on)), "at": c.stamp()})
            i, verb = len(rows), "kaydedildi"
    else:
        for k, x in enumerate(rows, 1):
            print(f"{k}. {x.get('text')} → {', '.join(x.get('on') or []) or '-'} ({'karar: ' + x['settled'] if x.get('settled') else 'açık'})")
        if not rows:
            print(f"{a.phase}: varsayım yok")
        return 0
    ph["assumptions"] = rows
    pl.save(a.phase, ph)
    pl.project.event(who, a.phase, "plan", why=f"varsayım {i}. {verb}: {rows[i - 1]['text']}")
    print(f"{a.phase}: {i}. varsayım {verb}")
    return 0


def cmd_init(c, pl: _pl().Plan, who: str) -> int:
    made = []
    if not pl.ready():
        pl.write_index({})
        made.append(".claude/plan/index.yaml")
    backlog = pl.dir / "backlog.yaml"
    if not backlog.exists():
        _pl().write_atomic(backlog, _pl().BACKLOG_HEAD + "items: []\n")
        made.append(".claude/plan/backlog.yaml")
    lines = pl.union_attributes()
    if lines:
        attrs = pl.project.root / ".gitattributes"
        have = attrs.read_text(encoding="utf-8").splitlines() if attrs.exists() else []
        new = [ln for ln in lines if ln not in have]
        if new:
            header = [] if any(ln.startswith("# nightshift") for ln in have) else ["# nightshift: ortak kayıt dosyaları yalnız satır ekler; iki dalın eklemeleri yan yana birleşir"]
            attrs.write_text("\n".join([*have, *header, *new]) + "\n", encoding="utf-8")
            made.append(f".gitattributes ({len(new)} union kuralı)")
    print("\n".join(made) if made else "plan zaten kurulu")
    if made:
        attrs_made = any(m.startswith(".gitattributes") for m in made)
        print("commit et: .gitattributes ve .claude/plan (worktree'ler birleştirme kurallarını tabandan alır)" if attrs_made
              else "commit et: .claude/plan")
    return 0

