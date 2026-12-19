"""Plan birikimi ve bayrak hedefi.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re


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


# ── Bayrak ve birikim ───────────────────────────────────────────────────────────────────────
SEVERITY = ("security", "data", "ops", "quality")   # güvenlik, veri bütünlüğü, işletim, kalite
GATED = ("security", "data")   # karar verilmeden faz kapanmaz (nightshift plan triage)
BACKLOG_HEAD = "# Birikim: paket + konu başına tek madde. Liste: nightshift plan backlog; karar: nightshift plan triage\n"


def next_backlog_id(items: list[dict]) -> str:
    nums = [int(m.group(1)) for x in items if (m := re.fullmatch(r"B(\d+)", str(x.get("id") or "")))]
    return f"B{max(nums or [0]) + 1}"


def backlog_items(c, pl: _pl().Plan) -> list[dict]:
    """Birikim maddeleri. Kimliksiz eski satırlar sırayla B<n> alır (dosya yalnız sona ekler, sıra kararlı)."""
    path = pl.dir / "backlog.yaml"
    data = c.parse_yaml(path.read_text(encoding="utf-8")) if path.exists() else {}
    items = [dict(x) for x in (data or {}).get("items") or [] if isinstance(x, dict)]
    for it in items:
        if not it.get("id"):
            it["id"] = next_backlog_id(items)
        it.setdefault("status", "open")
    return items


def backlog_save(pl: _pl().Plan, c, items: list[dict]) -> None:
    body = "".join(f"  - {_pl().emit(c, it)}\n" for it in items)
    _pl().write_atomic(pl.dir / "backlog.yaml", BACKLOG_HEAD + ("items:\n" + body if items else "items: []\n"))


def plan_lost(pl: _pl().Plan, it: dict) -> bool:
    """Plana alınan maddenin görevi düşürüldü ya da yok: madde yeniden karar bekler."""
    if it.get("status") != "planned" or not pl.ready():
        return False
    try:
        return pl.find(it.get("task") or "")[2].get("status") == "dropped"
    except pl.c.Refuse:
        return True


def heavier(a, b) -> bool:
    rank = lambda s: SEVERITY.index(s) if s in SEVERITY else len(SEVERITY)
    return rank(a) < rank(b)


def backlog_add(c, pl: _pl().Plan, row: dict) -> tuple[dict, list[str]]:
    """Aynı paket ve konu yeni madde açmaz. Döner: (madde, değişiklik notları; boşsa yeni madde). Önem ağırlaşırsa
    yükselir; görevi düşen ya da bitmiş plan maddesi, ağırlaşan bırakılmış madde yeniden açılır (bulgu hâlâ var)."""
    items = backlog_items(c, pl)
    same = next((it for it in items if it.get("target") == row["target"] and it.get("topic") == row["topic"]), None)
    if same is None:
        new = {"id": next_backlog_id(items), "target": row["target"], "topic": row["topic"], "severity": row["severity"],
               "title": row["title"], "from": row["from"], "works": [row["work"]], "seen": 1, "by": row["by"], "at": row["at"], "status": "open"}
        backlog_save(pl, c, [*items, new])
        return new, []
    notes = []
    if row["work"] not in (same.get("works") or []):   # tekrar sayısı: ayrı işte görülme
        same["works"] = [*(same.get("works") or []), row["work"]]
        same["seen"] = int(same.get("seen") or 1) + 1
    raised = heavier(row["severity"], same.get("severity"))
    if raised:
        notes.append(f"önem {same.get('severity') or '?'} → {row['severity']}")
        same["severity"] = row["severity"]
        same["title"] = row["title"]   # ağır önemin gerekçesi başlık olur
    done = same.get("status") == "planned" and pl.ready() and pl.status_of(same.get("task") or "") in _pl().FINISHED
    if plan_lost(pl, same) or done or (same.get("status") == "dropped" and raised):
        notes.append(f"yeniden açıldı (önceki karar: {same.get('status')}{' ' + same['task'] if same.get('task') else ''})")
        same["status"] = "open"
        for k in ("task", "deferred"):
            same.pop(k, None)
    backlog_save(pl, c, items)
    return same, notes or ["tekrar"]


def backlog_due(c, pl: _pl().Plan, exiting: list[str]) -> list[dict]:
    """Karar bekleyenler, önem ve tekrar sırasıyla: açık, görevi düşmüş plan maddesi ve kapanan fazlardan (exiting)
    önce ertelenmiş madde. Bu fazda ertelenen geçer, sonraki faz yeniden sorar."""
    due = [it for it in backlog_items(c, pl) if it["status"] == "open" or plan_lost(pl, it)
           or (it["status"] == "deferred" and it.get("deferred") not in exiting)]
    for it in due:
        it["lost"] = plan_lost(pl, it)   # yalnız gösterim; kaydedilmez
    rank = lambda it: (SEVERITY.index(it["severity"]) if it.get("severity") in SEVERITY else len(SEVERITY), -int(it.get("seen") or 1))
    return sorted(due, key=rank)


def backlog_line(it: dict) -> str:
    seen = int(it.get("seen") or 1)
    state = it.get("status") + (f" ({it['deferred']} sonrasına)" if it.get("status") == "deferred" else "") + \
        (f" → {it['task']}" if it.get("task") else "") + (" (görev düştü, karar bekliyor)" if it.get("lost") else "")
    return (f"{it['id']:4} {it.get('severity') or '?':8} {it.get('target') or '?'}  {it.get('topic') or '-'}  "
            f"{seen} iş{' (' + ', '.join(it.get('works') or []) + ')' if seen > 1 else ''}  {state} — {it.get('title') or ''}")


def current_phases(pl: _pl().Plan) -> list[str]:
    """Kapanışı yaklaşan fazlar: arşivlenmemiş, planlı olmayan (etkin ya da bitmiş)."""
    return [pid for pid, r in pl.index().items() if pid != _pl().LANE and not r.get("archive") and r.get("status") != "planned"] if pl.ready() else []


def backlog_gate(c, pl: _pl().Plan, exiting: list[str]) -> None:
    """Faz kapanışı birikime bakar: güvenlik ya da veri bütünlüğü maddesi kararsızken faz arşivlenmez."""
    if not exiting:
        return
    due = backlog_due(c, pl, exiting)
    hold = [it for it in due if it.get("severity") in GATED]
    rest = [it for it in due if it.get("severity") not in GATED]
    if rest:
        print(f"birikim: {len(rest)} madde karar bekliyor (faz kapanışını tutmaz; kullanıcıya göster):")
        print("\n".join("  " + backlog_line(it) for it in rest))
    if hold:
        raise c.Refuse(f"birikimde {len(hold)} güvenlik ya da veri bütünlüğü maddesi karar bekliyor; faz arşivlenmedi. Kullanıcıya göster; "
                       "kararı: nightshift plan triage <B..> plan [--task <görev>] | defer | drop --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(backlog_line(it) for it in hold), c.EXIT_LIMIT)


def flag_target(c, pl: _pl().Plan, pid: str, ph: dict, src: str, target: str, why: str, need: dict | None = None) -> tuple[str, bool]:
    """Bayrağın hedefini fazda bir göreve bağlar ya da önerilmiş görev açar. (görev, yeni mi). `need`: {need, op, affects};
    var olan göreve bağlanırken behavior baskındır, affects birleşir."""
    _, cfg, _ = pl.std()
    if _pl().TASK.match(target):   # bekleyeceği görev adıyla (aynı paketteki birden çok görevden biri)
        if need:
            raise c.Refuse("--need yalnız paket hedefli bayrakta (görev kimliğiyle bekleyişte tür zaten o görevindir)", 2)
        _, _, u = pl.find(target)
        if target == src or u.get("status") in _pl().FINISHED:
            raise c.Refuse(f"{target} beklenemez (durum {u.get('status')})")
        if src in (u.get("after") or []) or u.get("on") == src:
            raise c.Refuse(f"{target} zaten {src} görevini bekliyor: karşılıklı kilit olur")
        return target, False
    if "/" in target:
        pl.validate_touch(target)
        touches, flows = [target], []
        if pl.tier(target) > pl.tiers(ph["tasks"][src])[1]:
            raise c.Refuse(f"{target} {src} görevinin üst katmanında: bağımlılık aşağı akar, üst katman beklenmez "
                           f"(karşılıklı kilit olur). Beklemeyen not: nightshift flag <iş> {target} \"<neden>\" --backlog --topic <konu> --severity <önem>")
        layer, _, name = target.partition("/")
        inv = cfg.inventory.get(layer) if cfg is not None else None
        kind = "arch" if inv is not None and name and name not in inv else "build"
    elif "." in target:
        touches, flows, kind = [f"features/{_pl().flow_id(target).split('.')[0]}"], [target], "arch"
    else:
        raise c.Refuse(f"hedef katman/paket ya da akış olmalı: {target}", 2)
    if pid == _pl().LANE:
        kind = "fix" if kind == "build" else kind
    for uid, u in pl.with_active(pid, ph).items():   # src'yi bekleyen görev aday değildir (after ya da bayrakla): karşılıklı kilit olur
        if uid != src and u.get("status") not in _pl().FINISHED and set(touches) & set(u.get("touches") or []) \
                and (u.get("kind") == kind or (pid == _pl().LANE and {u.get("kind"), kind} <= {"build", "fix"})) \
                and src not in (u.get("after") or []) and u.get("on") != src:
            if need and not (u.get("status") == "proposed" and u.get("from")):
                continue   # alınmış ya da planlı göreve bağlanırsa davranış beyanı (ve onaylı kartın sorusu) kaybolur: yeni öneri
            if need:   # bayrak önerisine bağlanır: behavior baskın
                pl.set_task(uid, need="behavior", op=u.get("op") or need["op"],   # ilk işlem kalır, kullananlar birleşir
                            affects=sorted({*(u.get("affects") or []), *need["affects"]}))
            return uid, False
    return pl.add(pid, kind, why, touches, flows, [], frm=src, status="proposed", extra=need), True
