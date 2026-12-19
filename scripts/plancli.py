"""Plan komut satırı.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import argparse
import re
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


# ── Komut satırı: nightshift plan ... ─────────────────────────────────────────────────────────────
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift plan", description="fazlar ve görevler; okuma: (boş) | tasks | trace | show | preview | check")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("tasks", help="süzülmüş görev listesi, satır başına bir görev")
    s.add_argument("phase", nargs="?")
    s.add_argument("--layer", help="katman adı ya da kodu (F, infra ...)")
    s.add_argument("--kind", choices=_pl().KINDS)
    s.add_argument("--status", help="virgüllü: todo,taken,waiting,done ...")
    s.add_argument("--flow")
    s.add_argument("--reqs", action="store_true", help="görev yerine FR listesi: FR başına akış ve akışın görevi (arch/requirements.yaml)")
    s = sub.add_parser("trace", help="özellik -> FR -> akış -> görev ağacı ve FR'ye bağlı kararlar (hesaplanır)")
    s.add_argument("--phase")
    s.add_argument("--open", action="store_true", help="yalnız karşılanmayan FR'ler ve uygulanmayan kararlar")
    s = sub.add_parser("slice", help="feature diliminin görevlerini akışlardan kur (ana oturum)")
    s.add_argument("phase", help="faz (P1 ...)")
    s.add_argument("feature", help="FR'lerin feature alanı")
    s = sub.add_parser("show", help="görev kartı")
    s.add_argument("task")
    s = sub.add_parser("preview", help="onaydan önce fazın planı: iş, karar, akış, veri, modül, durak")
    s.add_argument("phase", nargs="?", help="faz (P1 ...); yoksa etkin faz")
    s.add_argument("--depth", choices=tuple(_pl().REVIEWS), help="bu görünüm için derinlik; yazılmazsa plan review")
    s = sub.add_parser("check", help="planı mimariye karşı doğrula")
    s.add_argument("phase", nargs="?")
    s.add_argument("--env", action="store_true", help="ortam kapısını bir kez dene (up, migrate, bütün testler, down); plan denetlenmez")
    sub.add_parser("init", help="plan klasörü ve union birleştirme kuralları (ana oturum)")
    s = sub.add_parser("phase", help="faz aç ya da güncelle (ana oturum)")
    s.add_argument("id")
    s.add_argument("--title")
    s.add_argument("--goal")
    s.add_argument("--clear-exit", action="store_true", help="çıkış akışlarını boşalt (yanlış girilen kimlik ya da düz cümle)")
    s.add_argument("--exit", action="append", help="fazın bitiş akışının kimliği, ör. teams.teams.create (yinelenebilir; düz cümle --goal'a)")
    s.add_argument("--activate", action="store_true")
    s = sub.add_parser("add", help="göreve ekle (ana oturum); kimliği yazar")
    s.add_argument("phase", help="faz (P1 ...) ya da M: bakım şeridi (faz dışı küçük düzeltme; görev tek tek onaylanır)")
    s.add_argument("--kind", choices=_pl().KINDS, default="build")
    s.add_argument("--title", required=True)
    s.add_argument("--touch", action="append", default=[], help="katman/paket (yinelenebilir); başka uygulama için uygulama:katman/paket, ör. api:infra/store; kaynak kökü dışında side/<alan>")
    s.add_argument("--flow", action="append", default=[], help="akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--after", action="append", default=[])
    s.add_argument("--decision", help="karar lib'de değilse gerekçe: serviste: <neden>")
    s = sub.add_parser("edit", help="bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştir (ana oturum)")
    s.add_argument("task")
    s.add_argument("--title")
    s.add_argument("--flow", action="append", default=[], help="eklenecek akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--drop-flow", action="append", default=[], help="görevden çıkarılacak akış (yanlış göreve bağlandıysa)")
    s.add_argument("--touch", action="append", default=[], help="eklenecek paket (alt katman işi üst paketten tek satır istiyorsa)")
    s.add_argument("--after", action="append", default=[])
    s.add_argument("--drop-after", action="append", default=[], help="kaldırılacak after bağı (beklenen görev gereksizleşti)")
    s.add_argument("--decision", help="karar lib'de değilse gerekçe: serviste: <neden>; boşaltmak için -")
    s = sub.add_parser("approve", help="önerilen görevi ya da fazın planını onayla (kullanıcının sözüyle)")
    s.add_argument("task", help="görev (P1-F01) ya da faz (P1): faz onayı tüm görevlerini ve riskli olanları kapsar")
    s.add_argument("--why", help="kullanıcının sözü (onayda gerekli)")
    s.add_argument("--scope", action="store_true", help="fazı FR kapsamıyla onayla; akış, veri ve görevler yazılmış olmalı; sonraki kapsam içi görev yeniden onay istemez")
    s.add_argument("--class", dest="cls", action="append", default=[], metavar="ALAN",
                   help="--scope ile: kullanıcının açıkça onayladığı onay isteyen alan, sahiplik tablosundaki adıyla (yinelenebilir)")
    s.add_argument("--preview", action="store_true", help="--scope ile: onaydan önce kullanıcıya gösterilecekleri bas, yazma")
    s = sub.add_parser("assume", help="gece verilen kararı (varsayım) kaydet ya da listele; --settle kullanıcının kararıyla kapatır (ana oturum)")
    s.add_argument("phase")
    s.add_argument("text", nargs="?", help="varsayım: ne seçildi ve neden (yoksa fazın varsayımlarını listeler)")
    s.add_argument("--on", action="append", default=[], help="etkilenen akış ya da görev (yinelenebilir)")
    s.add_argument("--settle", type=int, metavar="N", help="N. varsayımı kullanıcının kararıyla kapat")
    s.add_argument("--why", help="--settle ile: kullanıcının sözü")
    s = sub.add_parser("mode", help="durma biçimi: faz | değişiklik | kesintisiz | taslak (boşsa gösterir; ana oturum, kullanıcının sözüyle)")
    s.add_argument("stop", nargs="?", choices=tuple(_pl().STOPS))
    s = sub.add_parser("review", help="inceleme derinliği: hepsi | akış | önemli | doğrudan (boşsa gösterir; ana oturum, kullanıcının sözüyle)")
    s.add_argument("depth", nargs="?", choices=tuple(_pl().REVIEWS))
    sub.add_parser("advance", help="biten fazı birleştir, testleri koş, arşivle, sıradaki onaylı fazı etkinleştir (ana oturum)")
    s = sub.add_parser("accept-skip", help="faz çıkışında atlanan bir testi kullanıcının sözüyle kabul et (ana oturum)")
    s.add_argument("phase")
    s.add_argument("test", help="plan advance'in listelediği anahtar (dosya::test ya da dosya: neden)")
    s.add_argument("--why", required=True)
    s = sub.add_parser("backlog", help="birikim: karar bekleyen maddeler, önem ve tekrar sırasıyla (--all: hepsi)")
    s.add_argument("--all", action="store_true")
    s = sub.add_parser("triage", help="birikim maddesine kullanıcının kararı: plan (görevle), defer (sonraki faza), drop (ana oturum)")
    s.add_argument("item", help="B<n>")
    s.add_argument("decision", choices=("plan", "defer", "drop"))
    s.add_argument("--task", help="plan kararında maddeyi karşılayan görev; verilmezse bakım şeridinde (M) düzeltme görevi açılır")
    s.add_argument("--why", required=True)
    s = sub.add_parser("drop", help="görevi düşür")
    s.add_argument("task")
    s.add_argument("--why", required=True)
    return p


def main(c, project, argv: list[str], who: str, arch_root: Path | None = None) -> int:
    a = parser().parse_args(argv)
    pl = _pl().Plan(c, project, arch_root)
    if a.cmd == "init":
        return _pl().cmd_init(c, pl, who)
    if a.cmd == "backlog":   # birikim planı olmayan projede de tutulur
        items = _pl().backlog_due(c, pl, []) + ([it for it in _pl().backlog_items(c, pl) if it["status"] in ("planned", "dropped") and not _pl().plan_lost(pl, it)]
                                          if a.all else [])
        print("\n".join(_pl().backlog_line(it) for it in items) if items else "birikim boş")
        return 0
    if a.cmd == "triage":
        with project.mutex():
            return cmd_triage(c, pl, project, who, a)
    pl.require()
    if a.cmd is None:
        print("\n".join(pl.board()))
        return 0
    if a.cmd == "trace":
        print("\n".join(pl.trace(a.phase, a.open)))
        return 0
    if a.cmd == "tasks" and a.reqs:
        print("\n".join(pl.fr_rows(a.phase)))
        return 0
    if a.cmd == "tasks":
        rows = pl.select(a.phase, a.layer, a.kind, a.status, a.flow)
        print("\n".join(rows) if rows else "görev yok")
        return 0
    if a.cmd == "show":
        print("\n".join(pl.card(a.task)))
        return 0
    if a.cmd == "preview":
        print("\n".join(pl.preview(a.phase, a.depth)))
        return 0
    if a.cmd == "check" and a.env:
        return _pl().check_env(c, pl, project)
    if a.cmd == "check":
        errors, warnings = pl.check(a.phase)
        for e in errors:
            print(f"HATA   {e}")
        for w in warnings:
            print(f"uyarı  {w}")
        for pid, ph in pl.live().items():
            if a.phase and pid != a.phase:
                continue
            for tid, t in ph["tasks"].items():
                reason = pl.risky(tid, t) if t.get("status") not in _pl().FINISHED else None
                if reason:
                    ap = _pl().approval(ph)
                    if tid in (ap.get("tasks") or []) and tid in (ap.get("risky") or []):
                        print(f"onay   {tid}: {reason} — plan onayıyla sormadan kapanır (reviewer yine inceler)")
                    elif pl.in_scope(pid, ph, tid):
                        print(f"onay   {tid}: {reason} — kapsam onayı: sormadan kapanır (reviewer yine inceler)")
                    else:
                        print(f"onay   {tid}: {reason} — onay bekliyor: nightshift plan approve {tid if pid == _pl().LANE else pid} (onaysız kapanışta kullanıcıya sorulur)")
            ap = _pl().approval(ph)
            dropped = pl.scope_dropped(pid, ph)
            if dropped:
                print(f"onay   {pid}: kapsam onayı düştü: fazın FR satırları ya da kullandığı varlıklar onaydan sonra değişti; "
                      f"kullanıcı yeniden onaylar: {pl.reapprove_hint(pid, ap.get('scope'))}")
            gaps = pl.approval_gaps(pid, ph) if ap else []
            if gaps:
                hint = (f"{pl.reapprove_hint(pid, ap.get('scope'))} ile yeniden onaylat" if dropped or not ap.get("scope")
                        else "nightshift plan approve <görev> ile tek tek onaylat ya da aşağıdaki nedeni düzelt")
                print(f"onay   {pid}: onaydan sonra eklenen görevler onaysız: {', '.join(gaps)} ({hint})")
                if ap.get("scope"):
                    for tid in gaps:   # out_of_scope önbellekli: approval_gaps'in hesabı yeniden kullanılır
                        print(f"       {tid}: kapsam dışı: {pl.out_of_scope(pid, ph, tid)}")
            inside = [tid for tid, t in ph["tasks"].items() if t.get("status") not in _pl().FINISHED and pl.in_scope(pid, ph, tid)]
            if inside:
                print(f"onay   {pid}: kapsam onayı: {', '.join(inside)} (onaydan sonra eklendi, yeniden onay istemez)")
            filled = [tid for tid, t in ph["tasks"].items() if t.get("status") not in _pl().FINISHED and pl.completes(pid, ph, tid, t)]
            if filled:
                print(f"onay   {pid}: faz içi tamamlama: {', '.join(filled)} (bayraktan doğdu, fazın onaylı paketine dokunuyor; plan onayıyla kapsanır)")
        print(f"plan check: {len(errors)} hata, {len(warnings)} uyarı")
        return 1 if errors else 0
    with project.mutex():
        if a.cmd == "slice":
            print("\n".join(pl.slice_feature(a.phase, a.feature)))
            return 0
        if a.cmd == "phase":
            if a.id == _pl().LANE:
                raise c.Refuse("M bakım şeridi, faz değil: ilk görevle kendiliğinden açılır (nightshift plan add M ...)", 2)
            if not _pl().PHASE.match(a.id):
                raise c.Refuse(f"geçersiz faz kimliği: {a.id} (P1, P2 ...)", 2)
            index = pl.index()
            row = index.get(a.id)
            if row and row.get("archive"):
                raise c.Refuse(f"{a.id} arşivde")
            ph = pl.load(a.id) if row else {"title": "", "goal": "", "exit": [], "status": "planned", "tasks": {}}
            if not row and not a.title:
                raise c.Refuse("yeni faz --title ister", 2)
            ph["title"] = a.title or ph.get("title")
            ph["goal"] = a.goal if a.goal is not None else ph.get("goal")
            if a.clear_exit:
                ph["exit"] = []
            if a.exit:
                rfile, rbad = c.layout_module().requirements().FILE, pl.reqs()[2]
                if rbad:
                    raise c.Refuse(f"{rfile} okunamadı ({rbad}): önce düzelt", 2)
                if pl.fr_cover(a.id)[0]:
                    raise c.Refuse(f"{a.id} fazının FR'si var ({rfile}): çıkış akışları elle yazılmaz, FR'leri satisfies eden "
                                   "akışlardan türer (akışa satisfies: [FR-…] yaz)", 2)
                bad = [x for x in a.exit if not re.fullmatch(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+(#[a-z][a-z0-9_-]*)?", x)]
                if bad:
                    raise c.Refuse(f"--exit akış kimliği alır (<feature>.<kavram>.<akış>, ör. teams.teams.create): {bad[0]!r}. "
                                   "Düz cümleyle çıkış ölçütü --goal'a yazılır; akış dosyası yazılınca kimliği --exit ile ekle", 2)
                ph["exit"] = list(dict.fromkeys([*(ph.get("exit") or []), *a.exit]))
            if a.activate:
                open_ = [p for p, r in index.items() if p not in (a.id, _pl().LANE) and not r.get("archive") and r.get("status") != "planned"]
                if open_:
                    raise c.Refuse(f"{', '.join(open_)} arşivlenmedi; faz sırayla ilerler: çıkış ölçütünü doğrula, dalları birleştir, "
                                   f"nightshift archive çalıştır (vazgeçilen fazın görevlerini önce nightshift plan drop ile düşür)")
                ph["status"] = "active"
            index[a.id] = {"title": ph["title"], "status": ph["status"]}
            pl.write_index(index)
            pl.save(a.id, ph)
            project.event(who, a.id, "plan", why=f"faz {ph['status']}: {ph['title']}")
            print(f"{a.id} {ph['status']}: {ph['title']}")
            return 0
        if a.cmd == "add":
            tid = pl.add(a.phase, a.kind, a.title, a.touch, a.flow, a.after, extra={"decision": a.decision} if a.decision else None)
            project.event(who, tid, "plan", why=f"görev eklendi: {a.title}")
            print(pl.task_line(tid, pl.find(tid)[2]))
            return 0
        if a.cmd == "edit":
            notes = pl.edit(a.task, a.title, a.flow, a.after, a.touch, a.drop_flow, a.drop_after)
            if a.decision == "-":
                pl.set_task(a.task, decision=None)
            elif a.decision:
                pl.set_task(a.task, decision=a.decision)
            what = [*(f"+akış {f}" for f in a.flow), *(f"-akış {f}" for f in a.drop_flow), *(f"+paket {x}" for x in a.touch),
                    *(f"+after {x}" for x in a.after), *(f"-after {x}" for x in a.drop_after)]
            project.event(who, a.task, "plan", why="görev düzenlendi" + (f": {', '.join(what)}" if what else ""))
            print(pl.task_line(a.task, pl.find(a.task)[2]))
            for n in notes:
                print(f"  not: {n}")
            return 0
        if a.cmd == "approve" and a.task == _pl().LANE:
            raise c.Refuse("bakım şeridinin plan onayı yok: görevleri tek tek onaylanır (nightshift plan approve M-..)", 2)
        if a.cmd == "approve" and (a.cls or a.preview) and not a.scope:
            raise c.Refuse("--class ve --preview yalnız --scope ile", 2)
        if a.cmd == "approve" and a.scope and not _pl().PHASE.match(a.task):
            raise c.Refuse("--scope yalnız faz için (P<n>)", 2)
        if a.cmd == "approve" and a.preview:   # onaydan önce kullanıcıya gösterilir; kayıt yazmaz
            pl.scope_refusal(a.task, a.cls)
            print("\n".join(pl.scope_preview(a.task)))
            return 0
        if a.cmd == "approve" and not a.why:
            raise c.Refuse("--why gerekli: kullanıcının sözü", 2)
        if a.cmd == "approve" and _pl().PHASE.match(a.task):
            before = _pl().approval(pl.load(a.task)).get("scope")
            ph, risky, warnings = pl.approve_phase(a.task, a.why, who, a.cls if a.scope else None)
            sc = ph["approved"].get("scope")
            project.event(who, a.task, "plan", why=f"{'kapsam' if sc else 'plan'} onaylandı: {a.why}",
                          data={"kind": "plan_approved", "tasks": ph["approved"]["tasks"], **({"scope": sc} if sc else {})})
            if sc:
                frs = pl.fr_cover(a.task)[0]
                live = [tid for tid, t in ph["tasks"].items() if t.get("status") not in _pl().FINISHED]
                inside = sum(pl.in_scope(a.task, ph, tid) for tid in live)
                print(f"{a.task} kapsamı onaylandı: {len(frs)} FR ({', '.join(frs)}), commit {sc['commit'][:8]}, "
                      f"{len(live)} açık görev ({inside} kapsam içi, {len(live) - inside} kapsam dışı)")
                for name, risk in pl.approval_areas().items():   # her onay isteyen alan ayrı satır: kullanıcı neyi onayladığını görsün
                    print(f"  alan {name} ({risk}): " + ("onaylandı, hazırlıkta eklenen görev sormadan kapanır" if name in sc["classes"]
                                                        else "onaylanmadı, bu alana dokunan eklenen görev yeniden onay ister"))
            else:
                print(f"{a.task} planı onaylandı: {len(ph['approved']['tasks'])} görev")
                if before:
                    print(f"  not: kapsam onayı kalktı (yeniden: {pl.reapprove_hint(a.task, before)})")
            for r in risky:
                print(f"  onaylı riskli görev {r}")
            for w in warnings:   # onayı engellemez ama kullanıcı görmeden geçmesin
                print(f"  uyarı {w}")
            if _pl().TASK.match(a.task) is None:   # faz onayı: gece ne zaman durulacağı da kullanıcının sözüdür
                print(f"  durma biçimi {pl.stop()}: {_pl().STOPS[pl.stop()]}; kullanıcı \"her fazda dur\", \"hiç durma\" "
                      f"ya da \"soru sorma, önerinle yürü\" dediyse şimdi: nightshift plan mode faz|kesintisiz|taslak")
            return 0
        if a.cmd == "advance":
            return _pl().cmd_advance(c, pl, project, who)
        if a.cmd == "assume":
            return _pl().cmd_assume(c, pl, a, who)
        if a.cmd == "mode":
            if a.stop:
                pl.write_index(pl.index(), a.stop)
                project.event(who, "plan", "plan", why=f"durma biçimi: {a.stop}")
            stop = a.stop or pl.stop()
            print(f"durma biçimi: {stop}: {_pl().STOPS[stop]}")
            return 0
        if a.cmd == "review":
            if a.depth:
                pl.write_index(pl.index(), review=a.depth)
                project.event(who, "plan", "plan", why=f"inceleme derinliği: {a.depth}")
            depth = a.depth or pl.review()
            print(f"inceleme: {depth}: {_pl().REVIEWS[depth]}")
            return 0
        if a.cmd == "accept-skip":
            row = pl.index().get(a.phase)
            if not _pl().PHASE.match(a.phase) or not row or row.get("archive"):
                raise c.Refuse(f"{a.phase} arşivlenmemiş bir faz değil")
            ph = pl.load(a.phase)
            ph["accepted_skips"] = [x for x in (ph.get("accepted_skips") or []) if isinstance(x, dict) and x.get("test") != a.test]
            ph["accepted_skips"].append({"test": a.test, "why": a.why})
            pl.save(a.phase, ph)
            project.event(who, a.phase, "plan", why=f"atlanan test kabul edildi: {a.test}: {a.why}")
            print(f"{a.phase}: atlanan test kabul edildi: {a.test}")
            return 0
        if a.cmd == "approve":
            pid, ph, t = pl.find(a.task)
            ap = _pl().approval(ph)
            late = bool(ap) and a.task not in ap["tasks"] and t.get("status") not in _pl().FINISHED
            if t.get("status") != "proposed" and not late:
                raise c.Refuse(f"{a.task} önerilmiş değil ve onay bekleyen geç eklenmiş görev değil (durum {t.get('status')})")
            if t.get("status") == "proposed":
                pl.set_task(a.task, status="todo")
                pid, ph, _ = pl.find(a.task)
                ap = _pl().approval(ph)
            if ap and a.task not in ap["tasks"]:   # onaylı plana kullanıcının sözüyle eklenen görev (riskliler listesine girmez)
                ap["tasks"] = sorted([*ap["tasks"], a.task])
                pl.save(pid, ph)
            project.event(who, a.task, "plan", why=f"onaylandı: {a.why}")
            print(f"{a.task} todo")
            reason = pl.risky(a.task, pl.find(a.task)[2])
            if reason:   # faz onayından sonra eklenen riskli görev: plan onayı kapanıştaki insan onayının yerine geçmez
                print(f"  not: {reason}; bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)")
            return 0
        if a.cmd == "drop":
            _, _, t = pl.find(a.task)
            if t.get("status") in _pl().HELD:
                raise c.Refuse(f"{a.task} üzerinde iş var ({t.get('work')}); önce işi kapat ya da iptal et")
            waiting = [uid for ph in pl.live().values() for uid, u in ph["tasks"].items()
                       if a.task in (u.get("after") or []) and u.get("status") not in _pl().FINISHED]
            if waiting:
                raise c.Refuse(f"{a.task} düşürülemez: {', '.join(waiting)} onu bekliyor (after); önce onları düşür ya da after'ı kaldır: "
                           + "; ".join(f"nightshift plan edit {w} --drop-after {a.task}" for w in waiting))
            pl.set_task(a.task, status="dropped", note=a.why)
            project.event(who, a.task, "plan", why=f"düşürüldü: {a.why}")
            pl.sync()
            print(f"{a.task} dropped")
            return 0
    return 2


def cmd_triage(c, pl: _pl().Plan, project, who: str, a) -> int:
    items = _pl().backlog_items(c, pl)
    it = next((x for x in items if x["id"] == a.item), None)
    if it is None:
        raise c.Refuse(f"birikimde {a.item} yok (nightshift plan backlog --all)")
    prior = it.pop("task", None)
    it.pop("deferred", None)
    if a.decision == "plan":
        pl.require()
        if not a.task and prior and str(prior).startswith(_pl().LANE + "-") and pl.status_of(prior) not in _pl().FINISHED | {None}:
            a.task = prior   # aynı karar yinelendi: şeritteki görev yeniden açılmaz
        if not a.task:   # varsayılan: bakım şeridinde düzeltme görevi; triyaj kullanıcının kararıdır, görev onaylı açılır
            target = str(it.get("target") or "")
            touch = target if "/" in target else f"features/{_pl().flow_id(target).split('.')[0]}" if "." in target else ""
            if not touch:
                raise c.Refuse(f"{a.item} hedefi paket değil ({target or '?'}): görevi elle aç (nightshift plan add <faz|M> ...), sonra --task", 2)
            a.task = pl.add(_pl().LANE, "fix", str(it.get("title") or it.get("topic") or a.item), [touch], [], [], frm=a.item, status="todo")
            project.event(who, a.task, "plan", why=f"bakım görevi ({a.item}): {a.why}")
            print(pl.task_line(a.task, pl.find(a.task)[2]))
        pid, _, t = pl.find(a.task)
        if t.get("status") in _pl().FINISHED or pl.index()[pid].get("archive"):
            raise c.Refuse(f"{a.task} {t.get('status')}: madde ancak yapılacak göreve bağlanır (nightshift plan add)")
        it["task"] = a.task
        it["status"] = "planned"
    elif a.decision == "defer":
        now = _pl().current_phases(pl)
        it["deferred"] = now[0] if now else "-"
        it["status"] = "deferred"
    else:
        it["status"] = "dropped"
    it["why"] = a.why
    _pl().backlog_save(pl, c, items)
    project.event(who, a.item, "plan", why=f"birikim {a.decision}: {a.why}")
    print(_pl().backlog_line(it))
    return 0
