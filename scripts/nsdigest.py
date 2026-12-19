"""Sabah raporu.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

from datetime import datetime, timedelta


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


def cmd_digest(project: _ns().Project, a) -> int:
    """Sabah raporu: gece biten işler (birleşme durumu, onay türü), kenara alınanlar ve soruları, bekleyen görevler,
    onay bekleyen öneriler, sıradaki faz. Sonunda kullanıcıdan beklenen kararlar tek listede. Yalnız okur."""
    if a.hours is not None:
        since, since_label = datetime.now() - timedelta(hours=a.hours), f"son {a.hours} saat"
    else:   # son plan onayından ya da faz açılışından beri; yoksa son 24 saat
        marks = [e["t"] for e in project.all_events() if e.get("event") == "plan"
                 and str(e.get("why", "")).startswith(("plan onaylandı", "faz active"))]
        since = min(_ns().parse_stamp(marks[-1]), datetime.now() - timedelta(hours=24)) if marks else datetime.now() - timedelta(hours=24)
        since_label = "son plan onayından ya da 24 saatten beri"
    recs = project.records()
    asks: list[str] = []
    pl = _ns().plan_module().Plan(_ns(), project)
    if pl.ready():
        print("plan:")
        print("\n".join("  " + ln for ln in pl.board()))
        roles = pl.role_lines()
        if roles:   # kullanıcının gözünden: rol başına ne yapılabiliyor (✓) ve ne hangi fazda gelecek
            print("rollere göre (arch/requirements.yaml; ✓ doğrulandı, parantezde planlı faz):")
            print("\n".join("  " + ln for ln in roles))
    pm = _ns().plan_module()
    due = pm.backlog_due(_ns(), pl, [])
    if due:
        print(f"birikim (karar bekleyen {len(due)}; hepsi: nightshift plan backlog):")
        print("\n".join("  " + pm.backlog_line(it) for it in due[:5]))
    asks += [" ".join(ln.split()) for ln in (pl.gate_lines(asks=True) if pl.ready() else [])]   # faz kapısından dönen faz: kullanıcının kararı
    if pl.ready() and (merge := _ns().manual_merges(project, pl)):
        asks.append(merge)
    if pl.ready():   # kapsamı düşen faz: gece hazırlanmaz, yeniden onay kullanıcının
        asks += [f"{pid} kapsam onayı düştü (fazın FR satırları ya da kullandığı varlıklar değişti): "
                 f"{pl.reapprove_hint(pid, _ns().plan_module().approval(ph).get('scope'))}"
                 for pid, ph in pl.live().items() if ph.get("status") != "done" and pl.scope_dropped(pid, ph)]   # biten faz onay istemez
    for it in pm.backlog_due(_ns(), pl, pm.current_phases(pl)):   # sıradaki faz kapanışını tutacaklar
        if it.get("severity") in pm.GATED:
            asks.append(f"birikim {it['id']} ({it['severity']}): {it.get('title')} — plana al, ertele ya da bırak "
                        "(nightshift plan triage; açıkken faz kapanmaz)")
    done = [r for r in recs if r.get("status") == "done" and r.get("updated") and _ns().parse_stamp(r["updated"]) >= since]
    stuck = set(_ns().unmerged_failures(project))
    if done:
        print(f"biten işler ({since_label}):")
    for r in done:
        evs = project.all_events(r["id"])
        merge = next((e for e in reversed(evs) if (e.get("data") or {}).get("kind") in ("merged", "merge_failed")), None)
        closed = next((e for e in reversed(evs) if (e.get("data") or {}).get("kind") == "closed"), None)
        how = (closed.get("data") or {}).get("approval") if closed else None
        if merge and merge["data"]["kind"] == "merged":
            state = f"birleşti → {merge['data'].get('into')}"
        elif merge and r["id"] not in stuck:
            state = "birleşti (elle)"
        elif merge:
            state = f"BİRLEŞMEDİ: {merge.get('why')}"
            asks.append(f"{r['id']} dalı {r.get('branch')} birleşmedi ({merge.get('why')}): sen birleştir ya da benden çözmemi iste; "
                        "çözülene kadar yeni görev alınmaz")
        else:
            into = _ns().merged_elsewhere(project, r)
            state = f"birleşti (elle) → {', '.join(into)}" if into else "birleştirilmedi"
        print(f"  {r['id']} {r.get('task') or '':8} {state}" + (f"; onay: {how}" if how else "") + f"  {r.get('title') or ''}")
    limit = timedelta(seconds=int(project.setting("stale_after_seconds")))

    def silent(r: dict) -> timedelta | None:   # yaşam sinyali kesik mi (yalnız okur; durumu nightshift status düşürür)
        if r.get("status") == "stalled":
            lock = project.lock_path(r["id"])
            return timedelta(seconds=datetime.now().timestamp() - lock.stat().st_mtime) if lock.exists() else \
                datetime.now() - _ns().parse_stamp(r.get("updated") or _ns().stamp())
        if r.get("status") != "in_progress" or not r.get("worktree"):
            return None
        lock = project.lock_path(r["id"])
        age = timedelta(seconds=datetime.now().timestamp() - lock.stat().st_mtime) if lock.exists() else limit + timedelta(seconds=1)
        return age if age > limit else None
    cut = {r["id"]: age for r in recs if (age := silent(r)) is not None}
    if cut:
        print("kesik işler (ajan durmuş, iş yarım):")
    for r in recs:
        if r["id"] in cut:
            hours = int(cut[r["id"]].total_seconds() // 3600)
            ago = f"{hours // 24} gün" if hours >= 48 else f"{hours} saat" if hours else "az önce"
            print(f"  {r['id']} {r.get('task') or '':8} son sinyal {ago} önce; sıradaki: {r.get('next') or '?'}  {r.get('title') or ''}")
            asks.append(f"{r['id']} kesik ({ago}): devam için nightshift claim {r['id']}, gerekmiyorsa nightshift cancel {r['id']} \"<neden>\"")
    running = [r for r in recs if r.get("status") == "in_progress" and r["id"] not in cut]
    if running:
        print("açık işler:")
    for r in running:
        print(f"  {r['id']} {r.get('task') or '':8} sıradaki: {r.get('next') or '?'}  {r.get('title') or ''}")
    blocked = [r for r in recs if r.get("status") == "blocked"]
    if blocked:
        print("kenara alınan işler:")
    for r in blocked:
        b = r.get("block") or {}
        print(f"  {r['id']} {r.get('task') or '':8} ({b.get('state', '?')}): {b.get('question', '')}")
        if b.get("state") != "bagimlilik-bekliyor":
            asks.append(f"{r['id']}{' (' + r['task'] + ')' if r.get('task') else ''}: {b.get('question', '')}")
    awaiting = [r for r in recs if r.get("status") == "in_progress" and r["id"] not in cut and (r.get("requires") or {}).get("approval")
                and _ns().latest_report(project.all_events(r["id"]), "tester") and not _ns().plan_approval(project, r, [])]
    for r in awaiting:
        asks.append(f"{r['id']} insan onayı bekliyor: {r.get('title')} (risk {r.get('risk') or '?'}); onay için nightshift approve {r['id']}")
    if pl.ready():
        res = pl.schedule()
        if res["resume"]:
            print("devam ettirilebilir (beklediği görev bitti):")
            for tid, _, why in res["resume"]:
                print(f"  {tid:8} {'; '.join(why)}")
        if res["waiting"]:
            print("bekleyen görevler:")
            for tid, _, why in res["waiting"]:
                print(f"  {tid:8} {'; '.join(why)}")
        if res["proposed"]:
            print("onay bekleyen öneriler:")
        for tid, t, why in res["proposed"]:
            print(f"  {tid:8} {t.get('title')} ({'; '.join(why)})")
            asks.append(f"{tid} önerisi: {t.get('title')} — onaylarsan nightshift plan approve {tid}")
        nxt = pl.next_planned()
        if nxt:
            ph = pl.load(nxt)
            ok = bool(_ns().plan_module().approval(ph))
            gaps = pl.approval_gaps(nxt, ph) if ok else []
            errors = pl.check(nxt)[0] if ok and not gaps else []
            if errors:
                asks.append(f"{nxt} planında hata var, faz açılamaz: {errors[0]}" + (f" (+{len(errors) - 1})" if len(errors) > 1 else ""))
            state = "onaylı" if ok and not gaps else ("onaysız görev var: " + ", ".join(gaps) if gaps else "onaylı değil")
            print(f"sıradaki faz: {nxt} {ph.get('title') or ''} ({state})")
            if state != "onaylı":
                asks.append(f"{nxt} planı: gözden geçir ve onayla (nightshift plan check {nxt})")
    for pid, closing in pl.closings() if pl.ready() else []:   # bu rapor penceresinde kapanan fazın örneklemi (her sabah tekrar sorulmaz)
        fresh = bool(closing.get("at")) and _ns().parse_stamp(closing["at"]) >= since - timedelta(minutes=0 if a.hours is not None else 10)   # varsayılan pencere: kapanış açılış işaretinden saniyeler önce
        if closing.get("evidence") and fresh:
            print(f"kanıt örneklemi ({pid}; ayrıntı: nightshift layout reqs --evidence --phase {pid}):")
            print("\n".join(f"  {x}" for x in closing["evidence"]))
            asks.append(f"{pid} kanıt örneklemi: her FR'yi sınayan test doğru mu? yanlışsa söyle, düzeltme görevi açılır")
        if closing.get("mutation") and fresh:
            print(f"etkinlik ({pid}):")
            print("\n".join(f"  {x}" for x in closing["mutation"]))
            if any(x.startswith("  yaşadı  ") for x in closing["mutation"]):
                asks.append(f"{pid} yaşayan mutasyon: testler bu değişiklikleri fark etmedi; hangisi için test eklensin (eşdeğer olanı geç)?")
        if closing.get("docs") and fresh:
            print(f"gözden geçirilecek belgeler ({pid}):")
            print("\n".join(f"  {x}" for x in closing["docs"]))
    for pkg, card in pl.pending_cards() if pl.ready() else []:   # kapanmış fazın onaysız kartı: sınırı onaylanır (kullanıcının sözüyle)
        asks.append(_ns().card_ask(pkg, card))
    opened = pl.open_assumptions() if pl.ready() else []
    if opened:
        print("gece verilen kararlar (varsayım):")
        for pid, i, x in opened:
            print(f"  {pid} {i}. {x.get('text')} → {', '.join(x.get('on') or []) or '-'}")
            asks.append(f"{pid} {i}. varsayım: {x.get('text')} — uygunsa nightshift plan assume {pid} --settle {i} --why \"<sözün>\"")
    if pl.ready() and (report := pl.taslak_report()):
        print("\n".join(report))
        asks.append("taslak rapor: bunlardan değiştirmek istediğin var mı?")
    print("senden beklenen:" if asks else "senden beklenen: yok")
    for i, q in enumerate(asks, 1):
        print(f"  {i}. {q}")
    return 0

