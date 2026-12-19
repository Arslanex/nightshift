"""Faz özeti ve arşiv.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import fcntl
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


def card_ask(pkg: str, card: dict) -> str:
    """Sabah raporunda kart onayı: sınır (amaç, işlemler, bağımlılık, kullanan), uzun listeler kısaltılır."""
    short = lambda xs: ", ".join(xs[:8]) + (f" +{len(xs) - 8}" if len(xs) > 8 else "") if xs else "-"
    dep = card.get("depends") if isinstance(card.get("depends"), dict) else {}
    ops = list(card["operations"]) if isinstance(card.get("operations"), dict) else []
    return (f"{pkg} kartı: {card.get('purpose') or '-'}; işlemler: {short(ops)}; "
            f"bağımlı: {short([str(x) if k == 'external' else f'{k}/{x}' for k, v in dep.items() for x in v or []])}; "
            f"kullanan: {short(list(card.get('used_by') or []))}; uygunsa nightshift layout review {pkg}")


def work_summary(rec: dict, events: list[dict]) -> str:
    """İşin tek satırlık özeti (faz özeti ve arşiv show): commit, risk, inceleme hükmü, tur, onay nedeni."""
    approved = [e for e in events if e.get("event") == "approved"]
    closed = [e for e in events if (e.get("data") or {}).get("kind") == "closed"]
    reports = [e for e in events if e.get("event") == "report" and (e.get("data") or {}).get("commit")]
    commit = ((approved[-1] if approved else reports[-1] if reports else {}).get("data") or {}).get("commit")
    review = _ns().latest_report(events, "reviewer")
    verdict = ((review or {}).get("data") or {}).get("verdict")
    plan_ok = ((closed[-1] if closed else {}).get("data") or {}).get("approval")
    why = approved[-1].get("why") if approved else plan_ok or "gerekmedi"
    reviews = sum(1 for e in events if e.get("event") == "report" and (e.get("data") or {}).get("role") == "reviewer")
    if rec.get("status") != "done":
        why = "-"
    return (f"{rec.get('status') or '?'}, commit {str(commit or '?')[:10]}, risk {rec.get('risk') or '?'}, hüküm {verdict or '-'}, "
            f"inceleme {reviews}, onay: {' '.join(str(why).split())}")


def phase_summary(project: _ns().Project, pl, pid: str) -> None:
    """Arşivlenen fazın özeti (.claude/plan/archive/<faz>.summary.md, git'te): iş başına tek satır."""
    ph = pl.load(pid)
    events = project.all_events()
    works = [(r, [e for e in events if e.get("item") == r.get("id")]) for r in project.records()]
    works += [(r, r.get("events") or []) for r in project.archived_rows()]
    ap = _ns().plan_module().approval(ph)
    cell = lambda x: " ".join(str(x or "").split()).replace("|", "/")
    lines = [f"# {pid} — {ph.get('title') or ''}", ""]
    if ap:
        sc = ap.get("scope") if isinstance(ap.get("scope"), dict) else None
        lines += [f"Plan onayı: {cell(ap.get('why'))} ({ap.get('by') or '?'}, {ap.get('at') or '?'})"
                  + (f"; kapsam onayı, commit {str(sc.get('commit'))[:8]}, onaylı alanlar: {', '.join(sc.get('classes') or []) or 'yok'}" if sc else ""), ""]
    lines += ["| görev | iş | başlık | özet |", "|---|---|---|---|"]
    for tid, t in ph["tasks"].items():   # görevin her işi (iptal edilip yeniden alınan dahil) ayrı satır
        mine = sorted((w for w in works if w[0].get("task") == tid), key=lambda w: w[0].get("id"))
        for rec, evs in mine:
            lines.append(f"| {tid} | {rec.get('id')} | {cell(t.get('title'))} | {cell(work_summary(rec, evs))} |")
        if not mine:
            text = f"düşürüldü: {t.get('note') or '-'}" if t.get("status") == "dropped" else t.get("status") or "?"
            lines.append(f"| {tid} | - | {cell(t.get('title'))} | {cell(text)} |")
    lines += closing_section(project, pl, pid, ph, events)
    _ns().plan_module().write_atomic(pl.dir / "archive" / f"{pid}.summary.md", "\n".join(lines) + "\n")


def closing_section(project: _ns().Project, pl, pid: str, ph: dict, events: list[dict]) -> list[str]:
    """Özetin kapanış bölümü (faz kapısı geçince): karşılanan FR'ler, veri kıyası, plan değişiklikleri, sonraki faza
    taşınanlar ve rol başına "kendin dene" adımları. Hepsi kayıttan türer; summary her yazılışta baştan üretilir."""
    closing = ph.get("closing") or {}
    if not closing:
        return []
    pm = _ns().plan_module()
    one = lambda x: " ".join(str(x or "").split())
    if closing.get("skipped"):   # elle yürütülen faz kapısız arşivlendi: sonraki faz bunu doğrulanmış sanmasın
        return ["", "## Kapanış", "", f"Faz kapısı atlandı ({closing.get('at') or '?'}): {one(closing['skipped'])}. Faz çıkış testleri, "
                "veri kıyası ve FR akışları sınanmadı; sonraki fazın hazırlığı bunları doğrulanmış saymaz "
                "(nightshift layout data-diff, nightshift layout verify --run)."]
    out = ["", "## Kapanış", "", f"Faz kapısı geçti: {closing.get('at') or '?'} · testler: {one(closing.get('tests'))}"
           + (f" · ana dal kirliydi: {closing['dirty']} commit'lenmemiş dosya (kapı o hâli sınadı; commit'lenen kod farklı olabilir)"
              if closing.get("dirty") else ""), ""]
    out += ["### Veri modeli", ""] + [f"- {one(x)}" for x in closing.get("data") or []]
    if closing.get("evidence"):   # insan gözüyle ucuz denetim: FR'nin gerçekten o testle sınandığı
        out += ["", "### Kanıt örneklemi", ""] + [f"- {one(x)}" for x in closing["evidence"]]
    if closing.get("mutation"):   # etkinlik: testlerin fark etmediği değişiklik (faz kapanışını tutmaz)
        out += ["", "### Etkinlik (mutasyon)", ""] + [f"- {one(x)}" for x in closing["mutation"]]
    if closing.get("docs"):   # sözleşme değişti, belge aynı işte değişmedi; bağlayıcı değil
        out += ["", "### Gözden geçirilecek belgeler", ""] + [f"- {one(x)}" for x in closing["docs"]]
    if closing.get("cards"):   # faz kapanışını tutmaz: sınır onayı sabah raporunda istenir
        card_path = pl.std()[0].archfacts().card_path
        out += ["", "### Onay bekleyen paket kartı", ""]
        out += [f"- {p} ({card_path(p)}; uygunsa nightshift layout review {p})" for p in closing["cards"]]
    lay = pl.std()[0]
    rq = lay.requirements()
    data, sat, _ = pl.reqs()
    frs = {r["id"]: r for r in rq.rows(data)}
    mine = pl.fr_cover(pid)[0]
    if mine:   # karşılanan gereksinimler, rol başına denenecek sırayla: FR, akışın girişi
        entry = {f["id"]: (f.get("spec") or {}).get("entry") for f in lay.archmap().load_flows(lay.plan_root(project.root), _ns().parse_yaml)[0]}
        roles: dict[str, list[str]] = {}
        for fid in mine:
            r = frs[fid]
            flows = sorted(f for f, ids in sat.items() if fid in ids)
            how = ", ".join(f"{f} ({entry[f]})" if entry.get(f) else f for f in flows) or "-"
            roles.setdefault(str(r.get("actor") or "?"), []).append(f"{one(r.get('does'))} — {fid}; akış: {how}")
        out += ["", "### Kendin dene (karşılanan gereksinimler)", ""]
        for actor, steps in roles.items():
            label = "system (kendiliğinden: tetikleyiciyi oluştur, sonucu gör)" if actor == rq.SYSTEM else f"{actor} olarak gir"
            out.append(f"- **{label}:**")
            out += [f"  {i}. {x}" for i, x in enumerate(steps, 1)]
    mine = lambda item: item == pid or str(item).startswith(pid + "-")   # fazın ve görevlerinin (eklendi, düşürüldü) olayları
    changes = [e for e in events if e.get("event") == "plan" and mine(e.get("item")) and not str(e.get("why", "")).startswith("faz active")]
    out += ["", "### Plan değişiklikleri", ""] + ([f"- {e.get('t') or '?'}: " + (f"{e['item']} " if e.get("item") != pid else "")
                                                   + one(e.get("why")) for e in changes] or ["- yok"])
    moved = [f"- {fid}: {one(frs.get(fid, {}).get('does'))} ({frs.get(fid, {}).get('phase') or 'plandan çıktı'})" for fid in closing.get("moved") or []]
    moved += [f"- {it.get('id')}: {one(it.get('title') or it.get('topic'))} (ertelendi: {one(it.get('why'))})"
              for it in pm.backlog_items(_ns(), pl) if it.get("status") == "deferred" and it.get("deferred") == pid]
    out += ["", "### Sonraki faza taşınanlar", ""] + (moved or ["- yok"])
    return out


def archive_phases(project: _ns().Project, pl) -> list[str]:
    """Biten fazları archive/ altına taşır (çağıran mutex'i tutar); taşınanları döner."""
    pm = _ns().plan_module()
    index = pl.index()
    moved = []
    for pid, row in list(index.items()):
        if row.get("archive") or row.get("status") != "done":
            continue
        ph = pl.load(pid)
        rel = f"archive/{pid}.yaml"
        pm.write_atomic(pl.dir / rel, pm.render_phase(_ns(), pid, ph))
        (pl.dir / f"{pid}.yaml").unlink(missing_ok=True)
        index[pid] = {"title": ph.get("title"), "status": "done", "tasks": len(ph["tasks"]), "archive": rel}
        moved.append(pid)
    pl.write_index(index)
    for pid in moved:   # advance yolunda işler henüz canlı: özet onlardan yazılır, archive işleri taşıyınca yeniler
        phase_summary(project, pl, pid)
    return moved


def manual_merges(project: _ns().Project, pl) -> str:
    """Biten onaysız (elle yürütülen) fazın birleşmemiş dalları: birleştirme kullanıcının kararı (next ve digest söyler)."""
    loose = {p: b for p in pl.closing() if not _ns().plan_module().approval(pl.load(p)) for b in [loose_branches(project, pl, p)] if b}
    if not loose:
        return ""
    return (f"elle yürütülen faz bitti, dalları ana dala girmedi: {'; '.join(f'{p}: ' + ', '.join(b) for p, b in loose.items())}. "
            "Birleştirmek kullanıcının kararı: nightshift plan advance birleştirir ve faz kapısını koşar; birleştirmeden "
            "nightshift archive kapıyı atlar")


def loose_branches(project: _ns().Project, pl, pid: str) -> list[str]:
    """Fazın biten işlerinden dalı ana dala girmemiş olanlar ("<görev> <iş> (<dal>)")."""
    out = []
    for tid, t in pl.load(pid)["tasks"].items():
        if t.get("status") != "done" or not t.get("work"):
            continue
        try:
            rec = project.record(t["work"])
        except _ns().Refuse:
            continue   # iş kaydı arşivde: dalı daha önce birleşti ya da silindi
        rc, tip = _ns().git(["rev-parse", "--verify", "--quiet", f"refs/heads/{rec.get('branch')}"], project.root)
        if rc == 0 and tip.strip() and _ns().git(["merge-base", "--is-ancestor", tip.strip(), "HEAD"], project.root)[0] != 0:
            out.append(f"{tid} {t['work']} ({rec.get('branch')})")
    return out


def cmd_archive(project: _ns().Project, a) -> int:
    """Biten fazları ve kapanmış iş kayıtlarını arşive taşır; hiçbir şey silinmez (tam geçmiş git'te)."""
    limit = timedelta(days=a.days)
    moved_phases, moved_work, branches = [], [], []
    with project.mutex():
        pl = _ns().plan_module().Plan(_ns(), project)
        live_tasks: set[str] = set()
        if pl.ready():
            done_phases = pl.closing()
            _ns().plan_module().backlog_gate(_ns(), pl, done_phases)
            if done_phases:   # faz çıkışı: advance ile aynı kapı; testler fazın kodu ana dala girmişken koşar
                loose, gated = [], False   # gated: dalı birleşmemiş fazlardan biri onaylı
                for pid in done_phases:
                    mine = loose_branches(project, pl, pid)
                    loose += mine
                    gated = gated or bool(mine and _ns().plan_module().approval(pl.load(pid)))
                if gated:   # onaylı planda dalları advance birleştirir ve testleri koşar; archive kapıyı atlatmaz
                    raise _ns().Refuse(f"onaylı fazın dalları ana dala girmedi ({', '.join(loose)}); faz arşivlenmedi: "
                                 "nightshift plan advance birleştirir ve faz çıkış testlerini koşar", _ns().EXIT_LIMIT)
                if loose:   # elle yürütülen faz: birleştirme kullanıcının kararı; fazın kodu olmadan koşan kapı bir şey kanıtlamaz
                    print("uyarı: faz kapısı atlandı (faz çıkış testleri koşulmadı, veri kıyası ve FR akışları sınanmadı; özetin "
                          "kapanış bölümü bunu yazar): biten fazın dalları ana dala girmedi (" + ", ".join(loose) + "). Kapı isteniyorsa "
                          "dallar arşivden önce birleşir; onaylı planda nightshift plan advance birleştirir ve kapıyı koşar",
                          file=sys.stderr)
                    for pid in done_phases:   # sonraki fazın hazırlığı kapanış bölümünü okur: kapının atlandığını orada görür
                        ph = pl.load(pid)
                        if ph.get("status") == "done" and not ph.get("closing"):   # yalnız arşivlenen faz; geçmiş kapının kaydı ezilmez
                            ph["closing"] = {"at": _ns().stamp(), "skipped": "dallar ana dala girmeden arşivlendi: " + ", ".join(loose)}
                            pl.save(pid, ph)
                else:   # advance ile aynı kapı: testler, veri kıyası, FR akışları; düşen faz active'e döner
                    me = _ns()
                    _ns().plan_module().close_gate(me, pl, project, done_phases, _ns().who_default())
            moved_phases = archive_phases(project, pl)
            live_tasks = {tid for pid, ph in pl.live().items() for tid, t in ph["tasks"].items()
                          if pid != _ns().plan_module().LANE or t.get("status") not in _ns().plan_module().FINISHED}   # şeridin biten işleri arşive gider
        now = datetime.now()
        summarize: set[str] = set()
        out_dir = project.work / "archive"
        events = project.all_events()
        for rec in project.records():
            old = rec.get("updated") and now - _ns().parse_stamp(rec["updated"]) >= limit
            if rec.get("status") not in _ns().CLOSED or not old or rec.get("task") in live_tasks:
                continue
            row = {"id": rec["id"], "title": rec.get("title"), "status": rec.get("status"), "task": rec.get("task"),
                   "branch": rec.get("branch"), "base": rec.get("base"), "flows": rec.get("flows") or [], "closed": rec.get("updated"),
                   "risk": rec.get("risk"), "rounds": rec.get("rounds", 0),
                   "events": [e for e in events if e.get("item") == rec["id"]]}
            m = _ns().plan_module().TASK.match(str(rec.get("task") or ""))
            phase = m.group(1) if m and m.group(1) != _ns().plan_module().LANE else None   # fazın işleri bir arada; şerit ve fazsız iş yıla
            if phase:
                summarize.add(phase)
            out_dir.mkdir(parents=True, exist_ok=True)
            with open(out_dir / f"{phase or str(rec.get('updated'))[:4]}.jsonl", "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            (project.work / rec["_file"]).unlink()
            moved_work.append(rec["id"])
            if rec.get("branch"):
                branches.append((rec["branch"], rec.get("worktree")))
        if moved_work and project.events.exists():
            gone = set(moved_work)
            with open(project.events, "r+", encoding="utf-8") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                try:
                    lines = [ln for ln in handle.read().splitlines() if _ns()._event_item(ln) not in gone]
                    handle.seek(0)
                    handle.truncate()
                    handle.write("\n".join(lines) + ("\n" if lines else ""))
                finally:
                    fcntl.flock(handle, fcntl.LOCK_UN)
        if pl.ready():   # özet işler arşive geçince kesinleşir (faz advance ile arşivlendiyse işleri burada gelir)
            index = pl.index()
            for pid in sorted(summarize):
                if (index.get(pid) or {}).get("archive"):
                    phase_summary(project, pl, pid)
    stale = pl.gate_lines(asks=True) if pl.ready() else []   # kapıdan dönmüş, kullanıcı kararı bekleyen: çıkış 3
    held = "yok (kapıda açık fark var, çıkış 3)" if stale and not moved_phases else "-"
    print(f"arşivlenen faz: {', '.join(moved_phases) or held}; arşivlenen iş: {len(moved_work)}" + (f" ({moved_work[0]} … {moved_work[-1]})" if moved_work else ""))
    # arşivlenen işin dalı: ana dala girmişse silinir (git branch -d yalnız birleşmişi siler); girmemişse durur, söylenir
    deleted, kept = [], []
    for branch, wt in branches:
        if _ns().git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], project.root)[0] != 0:
            continue
        if wt and Path(wt).exists():
            _ns().git(["worktree", "remove", wt], project.root)   # --force yok: kirli worktree durur, dal da silinemez
        rc, _ = _ns().git(["branch", "-d", branch], project.root)
        (deleted if rc == 0 else kept).append(branch)
    if deleted:
        print(f"silinen dal (ana dala birleşmiş): {len(deleted)}")
    if kept:
        print("duran dal (birleşmemiş ya da worktree'si kirli; elle bak): " + ", ".join(kept))
    if stale:   # kapıdan dönmüş, değişiklik yok: elle yürütmede de sessiz geçmez
        print("\n".join(stale), file=sys.stderr)
        return _ns().EXIT_LIMIT
    return 0
