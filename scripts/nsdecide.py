"""Karar kaydı, gösterim ve durum.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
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


def drop_stale(project: _ns().Project) -> list[str]:
    dropped = []
    limit = timedelta(seconds=int(project.setting("stale_after_seconds")))
    for rec in project.records():
        if rec.get("status") != "in_progress" or not rec.get("worktree"):
            continue
        lock = project.lock_path(rec["id"])
        age = timedelta(seconds=datetime.now().timestamp() - lock.stat().st_mtime) if lock.exists() else limit + timedelta(seconds=1)
        if age > limit:
            lock.unlink(missing_ok=True)
            rec["status"] = "stalled"
            project.save(rec)
            project.event("nightshift", rec["id"], "status", **{"from": "in_progress", "to": "stalled", "why": f"yaşam sinyali {int(age.total_seconds())} sn kesik; kilit düştü"}, data={"kind": "lock_dropped"})
            dropped.append(rec["id"])
    if dropped:
        _ns().plan_sync(project)
    return dropped


def read_decisions(project: _ns().Project, everything: bool = False) -> tuple[list[dict], str | None]:
    """Karar kaydı (issue #5): kökün ve planlama uygulamasının arch/decisions.yaml dosyaları (plan kapısı bunları okur);
    everything=True öbür uygulamaların dosyalarını da katar (görev kartı ve `nightshift decisions`). Uygulama dosyasındaki karar
    `_scope` olarak uygulamanın klasörünü taşır (decisions.scope_of: yazılı `scope` bunu geçer); kökteki satırda `_scope` boştur."""
    lay, root = _ns().layout_module(), project.root
    rows: list[dict] = []
    bad: list[str] = []
    for tree in dict.fromkeys([root, lay.plan_root(root), *(lay.app_roots(root) if everything else [])]):
        where = tree.relative_to(root).as_posix() if tree != root else ""
        got, why = read_decisions_file(tree / "arch/decisions.yaml")
        if why:
            bad.append(f"{where + '/' if where else ''}arch/decisions.yaml: {why}")
        rows += [{**d, "_scope": where} for d in got]
    if not everything:   # plan kapısı: kökte başka uygulamaya kapsamlı satır planın uygulamasının kararı değildir
        scopes, mine = lay.app_scopes(root), lay.plan_root(root).relative_to(root).as_posix()
        rows = [d for d in rows if scopes.get(lay.decisions().scope_of(d)) in (None, mine, ".")]
    return rows, "; ".join(bad) or None


def decision_applies(project: _ns().Project, job: dict, decision: dict, scopes: dict[str, str]) -> bool:
    """Kapsamı olan karar yalnız kapsamındaki işe uyar: product her işe, deploy dağıtım dosyalarına (deploymap.is_deploy_file),
    uygulama kapsamı o klasördeki dosyalara. Kökteki kapsamsız ya da tanınmayan kapsamlı karar gizlenmez; uygulama dosyasındaki
    kapsamsız karar kendi uygulamasını kapsam sayar. İşin dosyaları `scope_files`, yoksa `files`."""
    scope = _ns().layout_module().decisions().scope_of(decision)
    files = [f.strip("/") for f in job.get("scope_files") or job.get("files") or []]
    if not scope or scope == "product":
        return True
    if scope == "deploy":
        dm = _ns().layout_module().deploymap()
        return any(f in ("deploy", ".github") or dm.is_deploy_file(f) for f in files)
    folder = scopes.get(scope)
    return folder is None or any(f == folder or f.startswith(folder + "/") for f in files)


def read_decisions_file(path: Path) -> tuple[list[dict], str | None]:
    """Karar kaydının satırları ve okunamadıysa nedeni (bozuk kayıt sessizce boş sayılmaz)."""
    if not path.exists():
        return [], None
    try:
        text = re.sub(r"\A(\s*#[^\n]*\n)*\s*---[ \t]*\n", "", path.read_text(encoding="utf-8"))   # belge işareti
        if len(re.findall(r"(?m)^decisions\s*:", text)) > 1:   # yinelenen anahtarda okuyucu yalnız sonuncuyu görür
            return [], "decisions anahtarı birden çok kez yazılmış; listeleri tek decisions: altında birleştir"
        data = _ns().parse_yaml(text) or {}
    except Exception as exc:  # noqa: BLE001
        return [], str(exc)
    rows = data.get("decisions") if isinstance(data, dict) else "?"
    if rows is None:   # anahtar yok ya da değersiz: karar yok
        return [], None
    if not isinstance(rows, list):
        return [], "decisions bir liste olmalı (boşsa decisions: [])"
    return [d for d in rows if isinstance(d, dict)], None


def related_decisions(project: _ns().Project, rec: dict) -> tuple[list[dict], list[dict]]:
    """arch/decisions.yaml'dan işe bağlı kararlar: kararın requirements'ındaki bir FR'yi işin bir akışı karşılar
    (satisfies), packages'ı işin bir dosyasının yolunda geçer, flows'u işin akışıdır (feature ya da feature.kavram öneki
    de olur) ya da resources'ındaki kaynağın infra paketine iş dokunur. Bağı olmayan kararlar ayrıca döner (her işe uyabilir);
    yalnız FR'ye bağlı karar da akışı olmayan işe ve FR'lerinden biri henüz hiçbir akışça karşılanmıyorken genel döner."""
    rows, bad = read_decisions(project, everything=True)
    scopes = _ns().layout_module().app_scopes(project.root)
    vias: dict[str, list[str]] = {}   # kaynak -> infra paketleri; paketi çıkmayan kaynak bağı kararı genel bırakır
    if any(d.get("resources") for d in rows):
        lay = _ns().layout_module()
        res, rbad = lay.read_resources(lay.plan_root(project.root))
        vias = {} if rbad else {n: [f"infra/{v}" for v in sorted(lay.resources().via_names(spec))]
                                for n, spec in (res or {}).items() if isinstance(spec, dict)}
    if bad:
        print(f"  uyarı: arch/decisions.yaml okunamadı ({bad}); kararlar alıntılanmadı", file=sys.stderr)
    files = ["/" + f.strip("/") + "/" for f in rec.get("files") or []]
    flows = [str(f).split("#")[0] for f in rec.get("flows") or []]
    def as_list(v) -> list:
        return [v] if isinstance(v, str) else list(v or [])

    mine: set[str] = set()      # işin akışlarının karşıladığı FR'ler
    covered: set[str] = set()   # herhangi bir akışın karşıladığı FR'ler
    if any(isinstance(d, dict) and d.get("requirements") for d in rows):
        wt = Path(rec.get("worktree") or "")   # plan dilimiyle aynı ağaç: işin dalı
        sat = _ns().layout_module().satisfies_map(wt if wt.name and wt.is_dir() else project.root)
        mine = {x for w in flows for x in sat.get(w, [])}
        covered = {x for ids in sat.values() for x in ids}
    hits, unlinked = [], []
    for d in rows:
        if not isinstance(d, dict) or str(d.get("status") or "").strip().lower() == "superseded":   # yerine geçen karar uygulanmaz
            continue
        if not decision_applies(project, rec, d, scopes):   # başka uygulamanın ya da alanın kararı bu işe sızmaz (bağlı olsa da)
            continue
        pkgs = [str(x).strip("/") for x in as_list(d.get("packages")) if str(x).strip("/")]
        dflows = [str(x) for x in as_list(d.get("flows")) if x]
        dreqs = {str(x) for x in as_list(d.get("requirements")) if x}
        pkgs += [p for n in as_list(d.get("resources")) if n for p in vias.get(str(n), [])]
        if not pkgs and not dflows and not dreqs:
            unlinked.append(d)
            continue
        if (any(f"/{pkg}/" in f for pkg in pkgs for f in files) or any(w == x or w.startswith(x + ".") for x in dflows for w in flows)
                or dreqs & mine):
            hits.append(d)
        elif dreqs and not pkgs and not dflows and (not flows or not dreqs <= covered):
            unlinked.append(d)   # FR yoluyla daraltılamıyor (akışsız iş ya da FR'yi karşılayan akış yok): kaybolmasın
    return hits, unlinked


def job_apps(project: _ns().Project, rec: dict) -> list[str]:
    """İşin dosyalarının dokunduğu uygulama klasörleri (kendi arch/architecture.yaml'ı olanlar)."""
    lay = _ns().layout_module()
    wt = Path(rec.get("worktree") or project.root)
    tree = wt if wt.is_dir() else project.root
    folders = [d.relative_to(tree).as_posix() for d in lay.app_roots(tree)]
    return [a for a in folders if any(f == a or f.startswith(a + "/") for f in rec.get("files") or [])]


def show_for(project: _ns().Project, rec: dict, role: str) -> None:
    """Rol başına görev bağlamı: ana oturum ajana yalnız iş kimliğini ve isteği verir, gerisi buradan gelir."""
    areas = project.ownership().get("areas") or {}
    names = []
    for f in rec.get("files") or []:
        for n in _ns().areas_of(areas, f):
            if n not in names:
                names.append(n)
    rules = list(dict.fromkeys(areas[n]["rules"] for n in names if areas[n].get("rules")))
    checks = list(dict.fromkeys(c for n in names for c in areas[n].get("checks") or []))
    print(f"{rec['id']} [{rec.get('status')}] {rec.get('title')}  (bağlam: {role})")
    print(f"  proje kökü {project.root}")
    print(f"  worktree {rec.get('worktree')}  dal {rec.get('branch')}  base {rec.get('base')}")
    if rec.get("task"):
        print(f"  plan görevi {rec['task']}: nightshift plan show {rec['task']}")
    touched = job_apps(project, rec)
    if touched:
        lay = _ns().layout_module()
        print("  uygulamalar: " + "; ".join(f"{a} (mimari {a}/{lay.MANIFEST}, komutlar {a}/ klasöründen)" for a in touched))
    if role != "tester":
        print("  kural dosyaları: " + (", ".join(rules) or "yok"))
    if role == "reviewer":
        print("  kontrol dosyaları: " + (", ".join(checks) or "yok"))
    for key, label in (("files", "dosyalar"), ("shared", "ortak kayıt dosyaları (yalnız satır eklenir)"), ("flows", "akışlar")):
        if rec.get(key):
            print(f"  {label}: " + ", ".join(rec[key]))
    for gate in (rec.get("gate_commands") or {}):
        print(f"  kapı {gate}: nightshift gate {rec['id']} {gate}")
    if "flows" in (rec.get("gates") or []):
        print(f"  kapı flows: nightshift gate {rec['id']} flows")
    events = project.all_events(rec["id"])
    if role == "reviewer":
        ev = _ns().latest_report(events, "tester")
        print(f"  tester raporu commit {((ev or {}).get('data') or {}).get('commit') or 'yok'}"
              + ("" if ev else " (tester raporu yok: inceleme başlamaz)"))
        print(f"  inceleyici modeli {_ns().reviewer_model(rec) or 'yok'}")
        prev = _ns().latest_report(events, "reviewer")
        if prev:
            d = prev.get("data") or {}
            print(f"  önceki inceleme commit {d.get('commit') or '?'} hüküm {d.get('verdict') or '?'}")
            print(f"  önceki incelemenin notu (kapatılacak bulgular): {prev.get('why') or '-'}")
    if role == "tester":
        prev = _ns().latest_report(events, "tester")
        if prev:
            d = prev.get("data") or {}
            gates = ", ".join(f"{g}={v.get('result')}" + (f": {v['reason']}" if v.get("reason") else "") for g, v in (d.get("gates") or {}).items())
            print(f"  önceki tester raporu commit {d.get('commit') or '?'}: {gates or '-'}" + (f"; not: {prev['why']}" if prev.get("why") else ""))
    if role in ("writer", "deployer"):
        prev = _ns().latest_report(events, "reviewer")
        if prev and (prev.get("data") or {}).get("verdict") == "düzeltilmeli":
            print(f"  düzeltme turu {rec.get('rounds', 0)}/{rec.get('max_rounds', '?')}; kapatılacak bulgular (son inceleme): {prev.get('why') or '-'}")
    if role in ("writer", "reviewer"):
        lay = _ns().layout_module()
        try:
            app = lay.plan_root(project.root)
            pre = "" if app == project.root else app.relative_to(project.root).as_posix() + "/"   # dosyalar depo köküne göre, harita uygulamaya göre
            for line_ in lay.infra_brief(app, [f[len(pre):] for f in rec.get("files") or [] if f.startswith(pre)], rec["id"]):
                print(line_)
        except (lay.LayoutError, ValueError, OSError) as exc:   # bozuk bildirim ya da kayıt: rol görsün (stdout)
            print(f"  uyarı: dış kaynak dilimi okunamadı ({exc}); dış kaynak bağlamı eksik: tahmin etme")
        wt = Path(rec.get("worktree") or "")
        try:   # planlı gereksinim ve veri, işin dalından (commit'lenmiş plan; ana ağaçtaki taslak değil): writer planlandığı gibi yazar
            for line_ in lay.plan_brief(wt if wt.name and wt.is_dir() else project.root, rec.get("files") or [], rec.get("flows") or [], rec["id"]):
                print(line_)
        except (ValueError, OSError) as exc:
            print(f"  uyarı: plan dilimi okunamadı ({exc}); gereksinim ve veri bağlamı eksik: tahmin etme")
    if role != "tester":
        hits, unlinked = related_decisions(project, rec)

        def line(d: dict) -> str:
            return (f"    - {d.get('subject')}: {d.get('choice')}" + (f"  (neden: {d['why']})" if d.get("why") else "")
                    + ("  [varsayım: kullanıcı doğrulamadı]" if d.get("assumption") is True else ""))
        if hits:
            print("  ilgili kararlar (arch/decisions.yaml, olduğu gibi; aktarma, kaydı uygula):")
            for d in hits:
                print(line(d))
        if unlinked:
            print("  genel kararlar (işe bağı yok; işine dokunanı uygula):")
            for d in unlinked:
                print(line(d))


def cmd_decisions(project: _ns().Project, a) -> int:
    """Karar kaydını kapsama göre okur (salt okuma): --scope product|deploy|<uygulama>, --feature <özellik>. Kapsamı yazılmamış karar
    uygulamanın klasörüne göre sayılır; kökteki kapsamsız ve product kapsamlı kararlar her kapsamda görünür
    (görev kartıyla aynı kural; tek fark: tanınmayan bir kapsam adı burada süzülür)."""
    lay = _ns().layout_module()
    rows, bad = read_decisions(project, everything=True)
    if bad:
        print(f"uyarı: {bad}", file=sys.stderr)
    dec, scopes = lay.decisions(), lay.app_scopes(project.root)
    want = scopes.get(a.scope.strip("/"), a.scope.strip("/")) if a.scope else ""
    shown = 0
    for d in rows:
        status = dec.status(d)
        if (status in ("superseded", "open") and not a.all) or (a.feature and str(d.get("feature") or "") != a.feature):
            continue
        scope = dec.scope_of(d)
        if want and scope not in ("", "product") and scopes.get(scope, scope) != want:   # kapsamsız ve product her kapsamda
            continue
        tag = f"[{scope or 'kapsamsız'}]" + (f" ({d['feature']})" if d.get("feature") else "") + (f" <{status}>" if status else "")
        print(f"{d.get('id') or '-':7} {tag} {d.get('subject')}: {d.get('choice')}" + (f"  (neden: {d['why']})" if d.get("why") else ""))
        shown += 1
    if not shown:
        print("karar yok" + (f" (kapsam {a.scope})" if a.scope else "") + (f" (özellik {a.feature})" if a.feature else ""))
    return 0


def cmd_show(project: _ns().Project, a) -> int:
    """Tek işin özeti (salt okuma): durum, risk, base, worktree, dosyalar, akışlar, kapı komutları, son raporlar."""
    try:
        rec = project.record(a.id)
    except _ns().Refuse:
        row = next((r for r in project.archived_rows() if r["id"] == a.id), None)
        if row is None:
            raise
        print(f"{row['id']} [{row.get('status')}] {row.get('title')}  (arşivde)")   # arşiv satırı ve olayları (salt okuma)
        print("  " + _ns().work_summary(row, row.get("events") or []))
        print(f"  base {row.get('base')}  dal {row.get('branch')}  kapandı {row.get('closed')}")
        for f in row.get("flows") or []:
            print(f"    akış {f}")
        return 0
    if getattr(a, "role", None):
        show_for(project, rec, a.role)
        return 0
    req = rec.get("requires") or {}
    print(f"{rec['id']} [{rec.get('status')}] {rec.get('title')}")
    print(f"  risk {rec.get('risk')} (inceleme: {bool(req.get('review'))}, onay: {bool(req.get('approval'))})  tur {rec.get('rounds', 0)}/{rec.get('max_rounds', '?')}"
          + (f"  görev {rec['task']}" if rec.get("task") else ""))
    print(f"  inceleyici: {_ns().reviewer_model(rec) or 'yok'}")
    print(f"  base {rec.get('base')}  dal {rec.get('branch')}")
    print(f"  worktree {rec.get('worktree')}")
    for key, label in (("files", "dosyalar"), ("flows", "akışlar")):
        if rec.get(key):
            print(f"  {label}:")
            for x in rec[key]:
                print(f"    {x}")
    for gate, cmds in (rec.get("gate_commands") or {}).items():
        print(f"  kapı {gate}: nightshift gate {rec['id']} {gate}  ({' && '.join(cmds)})")
    if "flows" in (rec.get("gates") or []):
        print(f"  kapı flows: nightshift layout verify {' '.join(rec.get('flows') or [])} --base {rec.get('base')} --run")
    if rec.get("status") == "blocked" and rec.get("block"):
        print(f"  engel ({rec['block'].get('state')}): {rec['block'].get('question')}")
    events = project.all_events(rec["id"])
    for role in ("writer", "tester", "reviewer"):
        ev = _ns().latest_report(events, role)
        if ev:
            d = ev.get("data") or {}
            verdict = f" hüküm {d['verdict']}" if d.get("verdict") else ""
            note = ev.get("why") or ""   # inceleyici notu kesilmez: "N bulgu daha, yazılmadı" sonda olur, yeniden inceleme ona bakar
            print(f"  son {role} raporu ({ev.get('t')}) commit {str(d.get('commit') or '?')[:10]}{verdict}: {note if role == 'reviewer' else note[:300]}")
    return 0


def cmd_status(project: _ns().Project, a) -> int:
    with project.mutex():
        dropped = drop_stale(project)
    recs = project.records()
    events = project.all_events()
    open_recs = [r for r in recs if r.get("status") not in _ns().CLOSED]
    info = {"open": [], "blocked": [], "stalled": [], "awaiting_approval": [], "dropped": dropped, "block_counts": {}}
    for ev in events:
        if (ev.get("data") or {}).get("kind") == "block":
            state = ev["data"]["state"]
            info["block_counts"][state] = info["block_counts"].get(state, 0) + 1
    for rec in open_recs:
        row = {"id": rec["id"], "title": rec.get("title"), "status": rec.get("status"), "rounds": rec.get("rounds", 0),
               "lock": project.lock_path(rec["id"]).exists(), "files": rec.get("files") or []}
        info["open"].append(row)
        if rec.get("status") == "blocked":
            info["blocked"].append({**row, **(rec.get("block") or {"state": "eski-kayıt", "question": f"{rec.get('waiting_on') or '?'}: {rec.get('next') or ''}"})})
        if rec.get("status") == "stalled":
            info["stalled"].append(row)
        if (rec.get("requires") or {}).get("approval") and rec.get("worktree") and rec.get("status") == "in_progress":
            tester, reviewer = _ns().latest_report(project.all_events(rec["id"]), "tester"), _ns().latest_report(project.all_events(rec["id"]), "reviewer")
            if tester and (not (rec.get("requires") or {}).get("review") or reviewer):
                info["awaiting_approval"].append(row)
    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print(f"açık iş: {len(open_recs)}")
    for row in info["open"]:
        print(f"  {row['id']} [{row['status']}] kilit={'var' if row['lock'] else 'yok'} tur={row['rounds']} {row['title']}")
    for row in info["blocked"]:
        print(f"ENGEL {row['id']} ({row.get('state', '?')}): {row.get('question', '')}")
    for row in info["stalled"]:
        print(f"KESİK {row['id']}: kilit düşmüş; nightshift claim {row['id']}")
    for row in info["awaiting_approval"]:
        print(f"ONAY BEKLİYOR {row['id']}: nightshift approve {row['id']} --why \"...\"")
    for ident in dropped:
        print(f"kilit düşürüldü: {ident}")
    if info["block_counts"]:
        print("engel sayıları: " + ", ".join(f"{k}={v}" for k, v in sorted(info["block_counts"].items())))
    return 0

