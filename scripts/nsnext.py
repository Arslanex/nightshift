"""Sıradaki görev, alma ve bayrak.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import argparse
import difflib
import json
import re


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


def cmd_plan(project: _ns().Project, a) -> int:
    return _ns().plan_module().main(_ns(), project, a.rest, a.who, _ns().arch_root(project))


def cmd_next(project: _ns().Project, a) -> int:
    pl = _ns().the_plan(project)
    pl.require()
    with project.mutex():
        _ns().drop_stale(project)
        pl.sync()   # FR'leri başka faza taşınan, görevleri bitmiş faz done olur: döngü onu geçişe götürür
    _ns().plan_module().tier_gates(_ns(), pl, project, a.who or _ns().who_default())
    res = pl.schedule(a.phase)
    if a.json:
        print(json.dumps({k: [{"id": tid, "touches": t.get("touches"), "title": t.get("title"), "why": why} for tid, t, why in v]
                          for k, v in res.items()}, ensure_ascii=False, indent=2))
        return 0
    titles = {"ready": "başlatılabilir (aynı anda):", "resume": "devam ettirilebilir (beklediği görev bitti):", "waiting": "bekliyor:",
              "proposed": "onay bekleyen öneri:", "running": "sürüyor:"}
    for key in ("ready", "resume", "running", "waiting", "proposed"):
        if res[key]:
            print(titles[key])
            for tid, t, why in res[key]:
                if key == "ready":   # buradaki "proposed" onay beklemez: faz içi tamamlama ya da kapsam içi mimari görev
                    note = ("" if t.get("status") != "proposed" else "  (faz içi tamamlama: plan onayıyla kapsanır, sormadan al)"
                            if t.get("from") else "  (kapsam onayıyla kapsanır, sormadan al)")
                    print(f"  {pl.task_line(tid, t)}{note}")
                else:
                    print(f"  {tid:8} {'; '.join(why)}")
    if not any(res.values()):
        print("dağıtılacak görev yok")
    stop = pl.stop()
    print(f"durma biçimi {stop}: {_ns().plan_module().STOPS[stop]}; karar verdiğinde: nightshift plan assume <faz> \"<varsayım>\" --on <akış>")
    lane = _ns().plan_module().LANE + "-"   # şerit görevi faz işini (hazırlık, geçiş) tutmaz
    phase_work = any(not tid.startswith(lane) for key in ("ready", "running", "resume") for tid, _, _ in res[key])
    if not phase_work:
        for pid, ph in pl.live().items():   # kapsam onaylı, görevsiz etkin faz: sıradaki iş hazırlıktır (bekleyen öneri olsa da)
            if ph.get("status") == "active" and _ns().plan_module().approval(ph).get("scope") and not any(
                    t.get("status") != "dropped" for t in ph["tasks"].values()):
                if pl.scope_dropped(pid, ph):   # hazırlığa girilirse her görev kapsam dışı çıkar
                    print(f"{pid} kapsam onayı düştü (fazın FR satırları ya da kullandığı varlıklar değişti): hazırlıktan önce "
                          f"kullanıcı yeniden onaylar ({pl.reapprove_hint(pid, _ns().plan_module().approval(ph).get('scope'))})")
                    continue
                print(f"{pid} kapsam onaylı ama görevi yok: fazın hazırlığı (/nightshift:shape faz hazırlığı; FR'li feature için "
                      f"nightshift plan slice {pid} <feature>; dilimin açmadığı iş nightshift plan add {pid} ...; kapsam içi görev yeniden onay istemez, nightshift plan check {pid})")
    if not phase_work:
        index = pl.index()
        for line in pl.gate_lines():   # kapıdan dönen faz: döngü açıklamasız durmaz
            print(line)
        gated = pl.gates()
        for pid, ph in pl.live().items():   # görevleri bitmiş ama kapanmayan faz: neden (kapıdan dönen faz yukarıda)
            tasks = [t for t in ph["tasks"].values() if t.get("status") != "dropped"]
            if ph.get("status") == "active" and pid not in gated and tasks and all(t.get("status") in _ns().plan_module().FINISHED for t in tasks):
                for why in pl.unclosed(pid, ph):
                    print(f"{pid} kapanmıyor: {why}")
        closing = pl.closing()
        active = [p for p, r in index.items() if not r.get("archive") and r.get("status") == "active" and p not in closing]
        ended = closing
        nxt = pl.next_planned()
        nph = pl.load(nxt) if nxt else None   # advance'in istediği gibi: onaylı ve onaysız görevi yok
        ready_next = bool(nph) and bool(_ns().plan_module().approval(nph)) and not pl.approval_gaps(nxt, nph)
        manual = _ns().manual_merges(project, pl)
        if manual and not active:   # döngü onaysız fazın dallarını kendiliğinden birleştirmez
            print(manual + "; dur, nightshift digest ile rapor ver")
        elif stop == "taslak" and not active and ended:
            print(f"faz geçişi: nightshift plan advance (biten: {', '.join(ended)}; sıradaki: dur, nightshift digest ile rapor ver)")
        elif stop == "taslak" and not active and nxt:
            print("durma biçimi taslak: dur, nightshift digest ile rapor ver")
        elif not active and (ended or ready_next):
            state = ((" onaylı, kapsamı düştü: geçişten sonra dur, kullanıcı yeniden onaylar" if pl.scope_dropped(nxt, nph) else " onaylı")
                     if ready_next else None)
            print(f"faz geçişi: nightshift plan advance (biten: {', '.join(ended) or 'yok'}; sıradaki: {nxt + state if state else 'yok ya da onaysız, geçişten sonra dur'})")
        elif not active and nxt:
            print(f"sıradaki faz {nxt} onaylı değil: dur, nightshift digest ile rapor ver")
    return 0


def cmd_take(project: _ns().Project, a) -> int:
    """Görevi işe çevirir: iş kaydı, kilit, worktree; tamamlanmış alt katman dallarını worktree'ye birleştirir."""
    pl = _ns().the_plan(project)
    pl.require()
    _ns().plan_module().tier_gates(_ns(), pl, project, a.who or _ns().who_default())
    with project.mutex():
        pid, ph, t = pl.find(a.task)
        if ph.get("status") not in ("active", "lane"):
            raise _ns().Refuse(f"{pid} aktif değil (durum {ph.get('status')}): nightshift plan phase {pid} --activate")
        if not pl.startable(pid, ph, a.task, t):
            raise _ns().Refuse(f"{a.task} alınamaz, durum: {t.get('status')}")
        dirty = uncommitted(project, sorted({f.split("#")[0] for f in t.get("flows") or []}))
        if dirty:   # worktree son commit'ten açılır: commit'lenmemiş akış işte görünmez, writer ve kapı onu bulamaz
            raise _ns().Refuse(f"{a.task}: akış dosyası commit'lenmemiş: {', '.join(dirty)} (iş son commit'ten açılır). Faz hazırlığını "
                         f"commit'le: git add {flows_dir(project)} && git commit -m \"plan({pid}): faz hazırlığı\"", 2)
        busy = pl.busy(pl.live())
        reasons = pl.blockers(ph, a.task, t, busy)
        if reasons:
            raise _ns().Refuse(f"{a.task} şimdi başlatılamaz:\n  " + "\n  ".join(reasons), _ns().EXIT_CONFLICT)
        files, shared = pl.task_files(t, a.task)
        area = _ns().task_area(project, list(dict.fromkeys(files + shared)))
        risk = None   # sınıfı cmd_open dosyalardan hesaplar (alan riski dahil); dar ve sıkı alt alan varsa onu alır
        branches = _ns().dependency_branches(pl, a.task)
    ns = argparse.Namespace(title=f"{a.task} {t.get('title', '')}", file=files, shared=shared, area=area, risk=risk, gate=None,
                            lock=None, flow=sorted({f.split("#")[0] for f in t.get("flows") or []}) or None, review=False,
                            approval=t.get("kind") == "arch", owner=None, base=None, id=None, who=a.who, task=a.task)
    _ns().cmd_open(project, ns)
    with project.mutex():
        rec = next(r for r in project.records() if r.get("task") == a.task and r.get("status") == "in_progress")
        wt = project.worktree_of(rec)
        try:
            tips = _ns().merge_branches(wt, branches)
        except _ns().Refuse:
            rec["status"] = "abandoned"
            project.save(rec)
            project.lock_path(rec["id"]).unlink(missing_ok=True)
            _ns().git(["worktree", "remove", "--force", str(wt)], project.root)
            project.event(a.who, rec["id"], "status", **{"to": "abandoned", "why": "bağımlılık dalı birleşmedi"}, data={"kind": "closed"})
            pl.set_task(a.task, work=rec["id"])
            _ns().plan_sync(project)
            raise
        if tips:
            rec["base"] = _ns().git(["rev-parse", "HEAD"], wt, check=True)[1]
            project.save(rec)
            print(f"  birleştirilen bağımlılık dalı: {len(tips)} (taban: {rec['base'][:10]})")
        pl.set_task(a.task, work=rec["id"])
        project.event(a.who, a.task, "plan", why=f"alındı: {rec['id']}")
        _ns().plan_sync(project)
    print(f"  kart: nightshift plan show {a.task}")
    return 0


def flows_dir(project: _ns().Project) -> str:
    """Akış sözleşmelerinin klasörü depo köküne göre (arch/flows/ ya da backend/arch/flows/)."""
    app = _ns().layout_module().plan_root(project.root)
    return ("" if app == project.root else app.relative_to(project.root).as_posix() + "/") + "arch/flows/"


def uncommitted(project: _ns().Project, flows: list[str]) -> list[str]:
    """Akış kimliklerinin dosyalarından son commit'ten farklı ya da izlenmeyen olanlar."""
    lay = _ns().layout_module()
    app = lay.plan_root(project.root)
    pre = "" if app == project.root else app.relative_to(project.root).as_posix() + "/"   # git yolları depo köküne göre
    files = sorted({pre + lay.archmap().flow_file_of(f) for f in flows})
    if not files:
        return []
    out = _ns().git(["status", "--porcelain", "--", *files], project.root)[1]
    return [ln.split(None, 1)[-1] for ln in out.splitlines() if ln.strip()]


def cmd_flag(project: _ns().Project, a) -> int:
    """Kendi paketinin dışında değişiklik gerekiyor: öneri görevi aç, işi beklet (ya da --backlog ile birikime yaz)."""
    pm = _ns().plan_module()
    pl = _ns().the_plan(project)
    if not a.backlog:   # birikim planı olmayan projede de tutulur (.claude/plan/backlog.yaml); plan init onu korur
        pl.require()
    with project.mutex():
        rec = project.record(a.id)
        if a.backlog:
            if not a.topic or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a.topic) or not a.severity:
                raise _ns().Refuse("birikim notu konu anahtarı ve önem ister: --topic <kisa-kebab> --severity "
                             f"{'|'.join(pm.SEVERITY)} (aynı paket ve konu tek madde olur; önce nightshift plan backlog --all ile bak)", 2)
            target = a.target.rstrip("/")
            others = [x for x in pm.backlog_items(_ns(), pl) if x.get("target") == target and x.get("topic") != a.topic]
            it, notes = pm.backlog_add(_ns(), pl, {"title": a.why, "target": target, "topic": a.topic, "severity": a.severity,
                                                                    "from": rec.get("task") or a.id, "work": a.id, "by": a.who, "at": _ns().stamp()})
            project.event(a.who, a.id, "note", why=f"birikime: {it['id']} {target} {a.topic}: {a.why}", data={"kind": "backlog", "item": it["id"]})
            if notes:
                print(f"birikimde zaten vardı: {it['id']} ({it['seen']} iş, durum {it['status']}; {', '.join(notes)}) — {it.get('title')}")
            else:
                print(f"birikime yazıldı: {it['id']} {target} {a.topic} ({a.severity}) — {a.why}")
                for x in others:   # farklı konu anahtarıyla aynı bulgu mu: yazar karar verir
                    print(f"  aynı pakette: {x['id']} {x.get('topic') or '-'} — {x.get('title')} (aynı bulguysa o konu anahtarıyla yaz)")
            return 0
        if a.topic or a.severity:
            raise _ns().Refuse("--topic ve --severity yalnız --backlog ile (birikim notu); bayrak işi bekletir", 2)
        need = flag_need(project, a)
        src = rec.get("task")
        if not src:
            raise _ns().Refuse(f"{a.id} bir plan görevine bağlı değil; nightshift block kullan")
        if rec.get("status") in _ns().CLOSED:
            raise _ns().Refuse(f"{a.id} kapalı")
        pid, ph, _ = pl.find(src)
        target, new = pm.flag_target(_ns(), pl, pid, ph, src, a.target, a.why, need)
        previous = rec.get("status")
        rec["status"] = "blocked"
        rec["block"] = {"state": "bagimlilik-bekliyor", "question": f"{target}: {a.why}", "at": _ns().stamp()}
        rec["waiting_on"] = target
        project.save(rec)
        project.event(a.who, a.id, "status", **{"from": previous, "to": "blocked", "why": f"{target}: {a.why}"},
                      data={"kind": "block", "state": "bagimlilik-bekliyor", "on": target})
        _ns().plan_sync(project)
    state = pl.status_of(target)
    print(f"{target} {'önerildi' if new else 'bağlandı'} ({state}); {a.id} bekliyor.")
    tpid, tph, tt = pl.find(target)
    if tt.get("affects"):
        print(f"  etkilenen: {', '.join(tt['affects'])} (kapanışta testleri koşar)")
    if state == "proposed" and (why := pl.reviewed_behavior(tt)):
        print(f"  {why}: kullanıcı onaylar (nightshift plan approve {target} --why \"<kullanıcının sözü>\"); gece sorma, sabah raporuna girer")
    elif state == "proposed" and pl.completes(tpid, tph, target, tt):
        print(f"  faz içi tamamlama: {target} fazın onaylı paketine dokunuyor, plan onayıyla kapsanır; sormadan alınır "
              f"(nightshift next). Karar, veri modeli ya da akış niyeti değiştirirse kapanışta kullanıcıya sorulur")
    elif state == "proposed":
        print(f"  ana oturum: kullanıcı onaylarsa nightshift plan approve {target} --why \"<kullanıcının sözü>\"; onaylı plan gece yürütülüyorsa "
              f"sorma, iş bekler ve sabah raporuna (nightshift digest) girer")
    return 0


def need_of(project: _ns().Project, rec: dict) -> str | None:
    return _ns().plan_task(project, rec, lambda pl, tid: task_need(pl.find(tid)[2]), None)


def task_need(t: dict) -> str | None:
    """Bayraktan doğan önerinin türü: alanı yoksa yeni işlem (surface); planlı görevde beyan yok."""
    return (t.get("need") or "surface") if t.get("from") else None


def flag_need(project: _ns().Project, a) -> dict | None:
    """Paket hedefli bayrak: hedef paketin canlı koddaki işlemleri (kart değil: kart kırpılır ve kullanıcısız işlemi taşımaz).
    Benzer adları bilgi olarak basar; --need behavior için --op'u doğrular ve onu kullanan paketleri (affects) bulur."""
    pm = _ns().plan_module()
    if a.need and a.need not in pm.NEEDS:
        raise _ns().Refuse(f"--need şunlardan biri: {', '.join(pm.NEEDS)}", 2)
    if a.op and a.need != "behavior":
        raise _ns().Refuse("--op yalnız --need behavior ile (var olan işlemin davranışı değişiyor)", 2)
    if "/" not in a.target or pm.TASK.match(a.target):
        if a.need:
            raise _ns().Refuse("--need yalnız paket hedefli bayrakta (katman/paket)", 2)
        return None
    lay = _ns().layout_module()
    try:
        cfg = lay.load(_ns().arch_root(project))
    except lay.LayoutError:
        if a.need == "behavior":
            raise _ns().Refuse("mimari bildirimi okunamadı: --op doğrulanamaz", 2)
        return None
    pkg = a.target.rstrip("/")
    proj = lay.archmap().Project(cfg, lay.list_files(cfg))
    ops = [name for name, *_ in lay.archfacts().surface_ops(proj, pkg, every=True)[0]]
    words = [a.op] if a.op else re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", a.why)
    similar = sorted({n for w in words for n in ops if difflib.get_close_matches(w.rpartition(".")[2], [n.rpartition(".")[2]], 1, 0.6)})
    if similar and not (a.op and a.op in ops):
        print(f"{pkg} içinde benzer işlemler: {', '.join(similar)} (var olanı kullanabiliyorsan bayrağa gerek yok: nightshift layout api {pkg})")
    if a.need != "behavior":
        return None   # yeni işlem: alanı yazılmaz (bayrak önerisinde varsayılan surface)
    if not a.op:
        raise _ns().Refuse("--need behavior hangi işlemin değiştiğini ister: --op <işlem> (Sınıf.yöntem ya da işlev)", 2)
    if a.op not in ops:
        raise _ns().Refuse(f"{pkg} içinde {a.op} işlemi yok" + (f"; benzerleri: {', '.join(similar)}" if similar else "")
                     + f" (yeni işlemse --need surface; liste: nightshift layout api {pkg})", 2)
    return {"need": "behavior", "op": a.op, "affects": lay.archfacts().users_of(proj, pkg, a.op)}


def _event_item(line: str) -> str | None:
    try:
        return json.loads(line).get("item")
    except ValueError:
        return None


def merged_elsewhere(project: _ns().Project, rec: dict) -> list[str]:
    """nightshift'in kaydetmediği birleşme: işin dal ucunu içeren nightshift dışı yerel dallar (git merge ile elle birleştirilmiş)."""
    branch = rec.get("branch")
    if not branch:
        return []
    code, tip = _ns().git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], project.root)
    if code != 0 or not tip or tip == rec.get("base"):
        return []
    _, out = _ns().git(["for-each-ref", "--contains", tip, "--format=%(refname:short)", "refs/heads/"], project.root)
    return [b for b in out.split() if not b.startswith(tuple(f"{pre}/" for pre in _ns().BRANCH_PREFIXES))]

