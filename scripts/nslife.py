"""Tur, engel, rapor ve onay.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime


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


def cmd_beat(project: _ns().Project, a) -> int:
    rec = project.record(a.id)
    lock = project.lock_path(a.id)
    if not lock.exists():
        raise _ns().Refuse(f"{a.id} kilidi yok (düşmüş olabilir); nightshift claim {a.id}")
    data = json.loads(lock.read_text(encoding="utf-8") or "{}")
    data["beat"] = _ns().stamp()
    lock.write_text(json.dumps(data), encoding="utf-8")
    os.utime(lock)
    deadline = rec.get("deadline")
    if deadline and datetime.now() > _ns().parse_stamp(deadline):
        raise _ns().Refuse(f"süre bütçesi aşıldı ({deadline}); dur ve nightshift block ile bildir", _ns().EXIT_BUDGET)
    print("ok")
    return 0


def needless_round(project: _ns().Project, rec: dict) -> str | None:
    """Güncel commit'te inceleyici "uygun" dediyse ve kapanışı onay dışında bir şey engellemiyorsa düzeltme turu gereksizdir:
    should fix ve nice to have kapanışı engellemez, tur yazar + tester + inceleyiciyi baştan koşturur."""
    events = project.all_events(rec["id"])
    reviewer = _ns().latest_report(events, "reviewer")
    if not reviewer or reviewer["data"].get("verdict") != "uygun":
        return None
    try:
        head = _ns().head_and_dirty(project, rec)[0]
    except _ns().Refuse:
        return None
    if reviewer["data"].get("commit") != head or any(e.get("event") == "rejected" for e in events[events.index(reviewer) + 1:]):
        return None
    if _ns().close_problems(project, rec, skip_approval=True):   # kapı, kapsam, kayıt, yerleşim, akış eksiği: yazar yeni commit atmalı
        return None
    return (f"commit {head[:10]} kapıları geçti ve inceleyici hükmü uygun: düzeltme turu gerekmez. should fix ve nice to have "
            "bulgularını kullanıcıya özetle; kullanıcı yine de düzeltilmesini isterse onun sözüyle --why \"<kullanıcı sözü>\" ver")


def cmd_round(project: _ns().Project, a) -> int:
    with project.mutex():
        rec = _ns().open_record(project, a.id)
        asked = (a.why or "").strip()
        needless = None if asked else needless_round(project, rec)
        if needless:
            raise _ns().Refuse(needless, 2)
        limit = int(rec.get("max_rounds") or project.setting("max_rounds"))
        count = int(rec.get("rounds") or 0) + 1
        if count > limit and not asked:   # sınırdan sonra yalnız kullanıcının sözüyle
            project.event(a.who, a.id, "note", why=f"tur sınırı aşıldı ({limit})", data={"kind": "round_limit"})
            raise _ns().Refuse(f"tur sınırı aşıldı: {limit} tur yapıldı; dur ve kullanıcıya sor "
                         f"(evet derse: nightshift round {a.id} --why \"<kullanıcının sözü>\")", _ns().EXIT_LIMIT)
        rec["rounds"], rec["status"] = count, "in_progress"
        rec.pop("block", None)   # düzeltme turu engeli kaldırır: eski soru durum ve digest'te kalmasın
        project.save(rec)
        project.event(a.who, a.id, "status", **{"to": "in_progress", "why": f"düzeltme turu {count}/{limit}"},
                      data={"kind": "round", "n": count, **({"asked": asked} if asked else {})})
    print(f"tur {count}/{limit}")
    return 0


def cmd_block(project: _ns().Project, a) -> int:
    if a.state not in _ns().BLOCK_STATES:
        raise _ns().Refuse(f"engel durumu şunlardan biri olmalı: {', '.join(_ns().BLOCK_STATES)}", 2)
    with project.mutex():
        rec = _ns().open_record(project, a.id)
        previous = rec.get("status")
        rec["status"] = "blocked"
        rec["block"] = {"state": a.state, "question": a.question, "at": _ns().stamp()}
        project.save(rec)
        project.event(a.who, a.id, "status", **{"from": previous, "to": "blocked", "why": a.question}, data={"kind": "block", "state": a.state})
        _ns().plan_sync(project)
    print(f"{a.id} engellendi ({a.state}): {a.question}")
    return 0


def cmd_report(project: _ns().Project, a) -> int:
    rec = _ns().open_record(project, a.id)
    if a.role not in _ns().ROLES:
        raise _ns().Refuse(f"rol şunlardan biri olmalı: {', '.join(_ns().ROLES)}", 2)
    if a.verdict and a.verdict not in _ns().VERDICTS:
        raise _ns().Refuse(f"hüküm şunlardan biri olmalı: {', '.join(_ns().VERDICTS)}", 2)
    if a.role == "reviewer" and not a.verdict:
        raise _ns().Refuse("reviewer raporu --verdict ister", 2)
    head, dirty = _ns().head_and_dirty(project, rec)
    commit = a.commit or head
    rc, full = _ns().git(["rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"], project.worktree_of(rec))
    if rc != 0 or not full.strip():
        raise _ns().Refuse(f"commit bulunamadı: {commit}")
    commit = full.strip()   # HEAD ya da kısa kimlik tam kimliğe: kapanış tam kimlikle karşılaştırır
    gates = {}
    for spec in a.gate or []:
        name, _, rest = spec.partition("=")
        result, _, reason = rest.partition(":")
        if result not in ("pass", "fail", "skip"):
            raise _ns().Refuse(f"kapı biçimi ad=pass|fail|skip[:neden]: {spec}", 2)
        gates[name] = {"result": result, **({"reason": reason} if reason else {})}
    if a.role == "tester":
        events = project.all_events(a.id)
        for name, g in gates.items():
            if g["result"] != "pass":
                continue
            ok = any(e.get("event") == "gate" and (e.get("data") or {}).get("gate") == name
                     and (e.get("data") or {}).get("commit") == commit and (e.get("data") or {}).get("rc") == 0
                     for e in events)
            if not ok:
                raise _ns().Refuse(f"{name}=pass yazılamaz: aynı commit'te rc=0 gate olayı yok (nightshift gate {a.id} {name})", 2)
    data = {"role": a.role, "commit": commit, "dirty": dirty, "gates": gates}
    if a.verdict:
        data["verdict"] = a.verdict
    project.event(a.who or a.role, a.id, "report", why=a.note, data=data)
    state = "güncel" if commit == head else "BAYAT"
    print(f"rapor bağlandı: {a.role} commit {commit[:10]} ({state}), kirli dosya {dirty}")
    return 0


def cmd_approve(project: _ns().Project, a) -> int:
    rec = _ns().open_record(project, a.id)
    head, _ = _ns().head_and_dirty(project, rec)
    project.event(a.who or "human", a.id, "approved", why=a.why or "onay", data={"commit": head})
    print(f"onay yazıldı: {a.id} @ {head[:10]}")
    return 0


def cmd_reject(project: _ns().Project, a) -> int:
    with project.mutex():
        rec = _ns().open_record(project, a.id)
        rec["status"] = "in_progress"
        project.save(rec)
        project.event(a.who or "human", a.id, "rejected", why=a.why)
        _ns().plan_sync(project)
    print(f"ret yazıldı: {a.id}")
    return 0


def plan_approval(project: _ns().Project, rec: dict, reasons: list[str]) -> str | None:
    """İşin görevi onaylı bir planın kapsamındaysa o fazın kimliği: plan onayı insan onayının yerine geçer.
    Mimari bildirimi, karar ya da akış sözleşmesi değiştiren iş ancak görevi mimari (arch) türdeyse kapsanır:
    plan dışı mimari değişiklik yine kullanıcıya sorulur. Test görevi yalnız kendi akışlarının testini değiştirdiyse
    (silmeden) bu görevin işidir ve plan onayıyla kapsanır; başka akışın testi yine sorulur."""
    task = rec.get("task")
    if not task or not (project.root / ".claude" / "plan" / "index.yaml").exists():
        return None
    try:
        pid, ph, t = _ns().the_plan(project).find(task)
    except _ns().Refuse:
        return None
    ap = _ns().plan_module().approval(ph)
    # yalnız onayda açıkça gösterilen riskli görevler ya da kapsam onayının alanını onayladığı, sonradan eklenen kapsam içi
    # görev: sonradan riskli çıkan onaylı görev ve kapsam dışı görev kullanıcıya sorulur
    shown = task in (ap.get("tasks") or []) and task in (ap.get("risky") or [])
    scoped = _ns().the_plan(project).in_scope(pid, ph, task) or _ns().the_plan(project).completes(pid, ph, task, t)   # faz içi tamamlama da
    if not (shown or scoped):
        return None
    own_flows = set(rec.get("flows") or [])

    def own(reason: str, pattern: str) -> bool:   # "<gerekçe>: <dosya> (<akış>, ...)": yalnız işin kendi akışları
        m = re.fullmatch(pattern + r": \S+ \(([^)]*)\)", reason)
        return bool(m) and set(x.strip() for x in m.group(1).split(",")) <= own_flows
    def covered(r: str) -> bool:   # plan onayı kapsar: işin kendi akışlarında adım eşitlemesi (yüksek risk), test türünde test bağı
        return own(r, "akış adımları koda eşitlendi") or (t.get("kind") == "test" and own(r, r"akış testi (?:değişti|bağı değişti|bağlandı)"))
    if any(r.startswith(("testler zayıfladı", "akış testi silindi")) for r in reasons):   # test kaybı hiçbir görevde plan onayıyla geçmez
        return None
    if reasons and t.get("kind") != "arch" and not all(covered(r) for r in reasons):
        return None
    return pid

