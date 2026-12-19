"""İş açma, üstlenme ve kapsam yenileme.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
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


def cmd_open(project: _ns().Project, a) -> int:
    shared = [_ns().clean_file(f) for f in (getattr(a, "shared", None) or [])]
    files = list(dict.fromkeys([_ns().clean_file(f) + ("/" if (project.root / _ns().clean_file(f)).is_dir() and not _ns().clean_file(f).endswith("/") else "")
                                for f in (a.file or [])] + shared))   # var olan klasör: kapsam ve sınıf klasör olarak
    if not files:
        raise _ns().Refuse("en az bir --file gerekli", 2)
    if not getattr(a, "task", None) and not getattr(a, "new_dirs", False):   # plan görevinin dosyaları planda onaylandı
        wrong = _ns().missing_path_problems(project, files)
        if wrong:
            raise _ns().Refuse("iş açılmadı, yol büyük olasılıkla yanlış:\n  " + "\n  ".join(wrong)
                         + "\nYolu düzelt; yol gerçekten yeniyse --new-dirs ekle.", 2)
    own = project.ownership()
    area = a.area
    risk = _ns().file_risk(project, files, area, a.risk)
    req = _ns().requires_for(project, risk)
    req["review"] = req["review"] or a.review
    req["approval"] = req["approval"] or a.approval
    # kapı komutları: dosyaların düştüğü bütün alanlardan (görev akış dosyası taşıyınca alan "arch" olur, kodun
    # lint ve test komutu yine koşmalı); verilen --area da katılır
    all_areas = own.get("areas") or {}
    hit = list(dict.fromkeys([*([area] if area in all_areas else []), *(n for f in files for n in _ns().path_areas(all_areas, f))])) if all_areas else []
    _ns().require_test(all_areas, hit)
    commands: dict[str, list[str]] = {}
    for g in ("lint", "test"):
        commands[g] = list(dict.fromkeys(c for n in hit for c in (all_areas[n].get(g) or [])))
    gates = a.gate or [g for g in ("lint", "test") if commands[g]]
    flows = list(dict.fromkeys(a.flow or []))
    for f in flows:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+", f) or (not f.startswith("widgets.") and f.count(".") < 2):
            raise _ns().Refuse(f"geçersiz akış kimliği: {f} (backend <feature>.<kavram>.<ad>, ör. identity.identity.register, "
                         f"identity.password.request_reset; frontend widgets.<ad>)", 2)
    if flows and "flows" not in gates:
        gates = [*gates, "flows"]
    # kilitler de dosyaların düştüğü bütün alanlardan: akış dosyası kod işinde kalınca kod alanının kilidi (ör. migration) kaybolmasın
    locks = sorted({l for n in hit for l in (all_areas[n].get("locks") or [])} | set(a.lock or []))
    with project.mutex():
        hits = _ns().active_overlap(project, files, locks=locks, shared=shared, task=getattr(a, "task", None))
        if hits:
            raise _ns().Refuse("yol kesişimi, iş açılmadı:\n  " + "\n  ".join(hits), _ns().EXIT_CONFLICT)
        ident = a.id or project.next_id()
        if not _ns().ID.match(ident):
            raise _ns().Refuse(f"geçersiz iş kimliği: {ident}", 2)
        try:
            _ns().create_lock(project, ident, files)
        except FileExistsError:
            raise _ns().Refuse(f"kilit zaten alınmış: {ident}", _ns().EXIT_CONFLICT)
        wt = project.root.parent / f"{project.root.name}-wt" / ident
        branch = f"nightshift/{ident}"
        try:
            _, base = _ns().git(["rev-parse", a.base or "HEAD"], project.root, check=True)
            wt.parent.mkdir(parents=True, exist_ok=True)
            _ns().git(["worktree", "add", "-b", branch, str(wt), base], project.root, check=True)
        except _ns().Refuse:
            project.lock_path(ident).unlink(missing_ok=True)
            raise
        linked = _ns().link_dependencies(project.root, wt)
        rec = {
            "id": ident, "title": a.title, "status": "in_progress", "owner": a.owner or _ns().who_default(),
            "area": area, "risk": risk, "files": files, "locks": locks, "gates": gates, "requires": req,
            "rounds": 0, "max_rounds": project.setting("max_rounds"), "branch": branch, "base": base,
            "worktree": str(wt), "opened": _ns().stamp(),
            "deadline": (datetime.now() + timedelta(minutes=project.setting("budget_minutes"))).strftime("%Y-%m-%dT%H:%M:%S"),
            "next": "writer", "updated": _ns().stamp(),
            **({"flows": flows} if flows else {}),
            **({"gate_commands": {g: commands[g] for g in gates if commands.get(g)}} if any(commands.get(g) for g in gates) else {}),
            **({"shared": shared} if shared else {}),
            **({"task": a.task} if getattr(a, "task", None) else {}),
            "_file": f"{ident}-{_ns().slugify(a.title)}.yaml",
        }
        project.save(rec)
        project.event(a.who, ident, "created", why=a.title, data={"files": files, "area": area, "risk": risk, "requires": req, "gates": gates})
    if linked:
        print(f"  bağımlılık: {', '.join(linked)} ana kopyadan bağlandı (git'e girmez; kurulum gerekirse ana kopyada yapılır)")
    loose = [f for f in files if (own.get("areas") or {}) and not _ns().path_areas(own["areas"], f)]
    if loose:
        print("uyarı: alansız dosya, kapı yok ve sınıf bilinmiyor (.claude/ownership.yaml'a alan ekle; "
              "nightshift layout ownership taslak verir): " + ", ".join(loose), file=sys.stderr)
    holes = sorted({m for g in gates for c in commands.get(g) or [] for m in re.findall(r"\{(?:report|ids)\}", c)})
    if holes:   # verify --run şablonu kapıya kopyalanmış: tester komutu değiştiremez, yer tutucu ağaçta dosya olur
        print(f"uyarı: kapı komutunda doldurulmamış yer tutucu ({', '.join(holes)}): tester onu olduğu gibi koşar ve "
              "ağaçta o adla dosya kalır, kapanış reddedilir. .claude/ownership.yaml'daki komuttan çıkar, sonra nightshift rescope "
              f"{ident}", file=sys.stderr)
    shown = [f"{g} ({' && '.join(commands[g])})" if commands.get(g) else g for g in gates]
    print(f"{ident} açıldı\n  worktree: {wt}\n  branch: {branch}\n  risk: {risk or '?'} (inceleme: {req['review']}, onay: {req['approval']})\n  kapılar: {', '.join(shown) or '-'}" + (f"\n  akışlar: {', '.join(flows)}" if flows else "")
          + f"\n  inceleyici: {_ns().reviewer_model(rec) or 'yok'}")
    return 0


def cmd_claim(project: _ns().Project, a) -> int:
    with project.mutex():
        rec = project.record(a.id)
        if rec.get("status") not in ("stalled", "blocked"):
            raise _ns().Refuse(f"{a.id} devralınamaz, durum: {rec.get('status')}")
        hits = _ns().active_overlap(project, rec.get("files") or [], skip=a.id, locks=rec.get("locks") or [], shared=rec.get("shared") or [],
                              task=rec.get("task"))
        if hits:
            raise _ns().Refuse("yol kesişimi:\n  " + "\n  ".join(hits), _ns().EXIT_CONFLICT)
        if (rec.get("block") or {}).get("state") == "bagimlilik-bekliyor":
            _ns().resume_dependency(project, rec)
        if rec.get("status") == "blocked" and project.lock_path(a.id).exists():
            os.utime(project.lock_path(a.id))  # engelli iş kilidini tutar; yalnız canlandır
        else:
            try:
                _ns().create_lock(project, a.id, rec.get("files") or [])
            except FileExistsError:
                raise _ns().Refuse(f"kilit zaten alınmış: {a.id}", _ns().EXIT_CONFLICT)
        previous = rec["status"]
        if previous == "blocked" and (rec.get("block") or {}).get("state") != "bagimlilik-bekliyor":
            rec["rounds"] = 0   # kullanıcı engeli cevapladı: düzeltme turları yeniden başlar
        rec["status"], rec["block"] = "in_progress", None
        rec.pop("waiting_on", None)
        # süre bütçesi çalışma süresidir: kenarda ya da kesik geçen saatler sayılmaz; devralan bugünkü bütçeyle başlar
        rec["deadline"] = (datetime.now() + timedelta(minutes=project.setting("budget_minutes"))).strftime("%Y-%m-%dT%H:%M:%S")
        project.save(rec)
        project.event(a.who, a.id, "status", **{"from": previous, "to": "in_progress", "why": a.why or "devralındı"})
        _ns().plan_sync(project)
    print(f"{a.id} devralındı")
    relink(project, rec)
    return 0


def relink(project: _ns().Project, rec: dict) -> None:
    """İş açıldıktan sonra ana kopyaya kurulan bağımlılıklar (node_modules) worktree'ye de bağlanır."""
    wt = rec.get("worktree")
    if wt and Path(wt).is_dir():
        for rel in _ns().link_dependencies(project.root, Path(wt)):
            print(f"  bağımlılık: {rel} ana kopyadan bağlandı")


def widen(project: _ns().Project, rec: dict, added: list[str], new_shared: list[str], a, tid: str | None) -> None:
    """Açık işe dosya ekler: yol ve kaynak kilidi çakışması denetlenir (open gibi), sınıf ancak yükselir, kilit yeni
    dosyaları taşır. Çağıran mutex'i tutar."""
    areas = project.ownership().get("areas") or {}
    locks = {l for f in added for n in _ns().path_areas(areas, f) for l in (areas[n].get("locks") or [])} - set(rec.get("locks") or [])
    hits = _ns().active_overlap(project, added, skip=rec["id"], locks=sorted(locks), shared=[*(rec.get("shared") or []), *new_shared], task=tid)
    if hits:
        raise _ns().Refuse("yol kesişimi, kapsam genişlemedi:\n  " + "\n  ".join(hits), _ns().EXIT_CONFLICT)
    if locks:
        rec["locks"] = sorted(set(rec.get("locks") or []) | locks)
    rec["files"] = [*(rec.get("files") or []), *added]
    if new_shared:
        rec["shared"] = list(dict.fromkeys([*(rec.get("shared") or []), *new_shared]))
    risk = _ns().file_risk(project, rec["files"], rec.get("area"), None)   # yeni dosyalar sınıfı ancak yükseltir
    top = _ns().strictest(project, [risk, rec.get("risk")])
    if top != rec.get("risk"):
        req = _ns().requires_for(project, top)
        rec["risk"] = top
        rec["requires"] = {k: bool((rec.get("requires") or {}).get(k)) or bool(req.get(k)) for k in ("review", "approval")}
        print(f"  sınıf yükseldi: {top} (inceleme: {rec['requires']['review']}, onay: {rec['requires']['approval']})")
    project.save(rec)
    lock = project.lock_path(rec["id"])
    if lock.exists():
        data = json.loads(lock.read_text(encoding="utf-8") or "{}")
        data["files"] = rec["files"]
        lock.write_text(json.dumps(data), encoding="utf-8")
    why = f"kapsam genişledi ({tid}): " if tid else f"kapsam genişledi ({a.why}): "
    project.event(a.who, rec["id"], "note", why=why + ", ".join(added), data={"kind": "rescope", "files": added})


def rescope_from_ownership(project: _ns().Project, rec: dict, a, quiet: bool = False) -> int:
    """Plan görevine bağlı olmayan açık iş: insan sahiplik dosyasında kapı komutunu ya da sınıfı değiştirdiyse iş kaydı
    onu izler (dosya rescope --file ile eklenir). Sınıf ancak yükselir. Çağıran mutex'i tutar."""
    areas = project.ownership().get("areas") or {}
    files = rec.get("files") or []
    _ns().require_test(areas, [n for f in files for n in _ns().path_areas(areas, f)])
    commands = {}
    for g in ("lint", "test"):
        cmds = [c for n in dict.fromkeys(n for f in files for n in _ns().path_areas(areas, f)) for c in (areas[n].get(g) or [])]
        if cmds:
            commands[g] = list(dict.fromkeys(cmds))
    changed = []
    if commands and commands != (rec.get("gate_commands") or {}):
        rec["gate_commands"] = commands
        rec["gates"] = list(dict.fromkeys([*(rec.get("gates") or []), *commands]))
        changed.append("kapı komutları: " + "; ".join(f"{g}: {', '.join(c)}" for g, c in commands.items()))
    top = _ns().strictest(project, [_ns().file_risk(project, files, rec.get("area"), None), rec.get("risk")])
    if top != rec.get("risk"):
        req = _ns().requires_for(project, top)
        rec["risk"] = top
        rec["requires"] = {k: bool((rec.get("requires") or {}).get(k)) or bool(req.get(k)) for k in ("review", "approval")}
        changed.append(f"sınıf yükseldi: {top} (inceleme: {rec['requires']['review']}, onay: {rec['requires']['approval']})")
    if not changed:
        if quiet:
            return 0
        print(f"{rec['id']}: kapılar ve sınıf güncel (dosya eklemek için --file <yol> --why '<neden>')")
        return 0
    project.save(rec)
    project.event(a.who, rec["id"], "note", why="iş kaydı sahiplik dosyasıyla eşitlendi", data={"kind": "rescope"})
    print(f"{rec['id']} " + "\n  ".join(changed) + "\n  kapıları yeniden koştur (eski tester raporu eski komutladır)")
    return 0


def cmd_rescope(project: _ns().Project, a) -> int:
    rc = rescope(project, a)
    print(f"  inceleyici: {_ns().reviewer_model(project.record(a.id)) or 'yok'}")   # kapsam ya da sınıf değiştiyse model de değişebilir
    return rc


def rescope(project: _ns().Project, a) -> int:
    """Plan görevine bağlı açık işin kapsamını görevin bugünkü dosyalarıyla genişletir (yalnız ekler): görev sonradan
    akış aldıysa ya da nightshift görev dosyalarını genişlettiyse iş iptal edilmeden sürer. Çakışma denetlenir."""
    pl = _ns().the_plan(project)
    with project.mutex():
        rec = _ns().open_record(project, a.id)
        relink(project, rec)
        tid = rec.get("task")
        if not tid and a.file:   # plan dışı işe dosya: yazar kapsam dışı dosyaya takıldıysa iş iptal edilmeden sürer
            have = set(rec.get("files") or [])
            asked = [_ns().clean_file(f) for f in a.file]
            added = [f for f in dict.fromkeys(f + ("/" if (project.root / f).is_dir() and not f.endswith("/") else "") for f in asked)
                     if f not in have]   # var olan klasör, open'daki gibi klasör olarak
            if not (a.why or "").strip():
                raise _ns().Refuse("plan dışı işe dosya eklemek --why \"<neden>\" ister", 2)
            wrong = [] if a.new_dirs else _ns().missing_path_problems(project, added)
            if wrong:
                raise _ns().Refuse("kapsam genişlemedi, yol büyük olasılıkla yanlış:\n  " + "\n  ".join(wrong)
                             + "\nYolu düzelt; yol gerçekten yeniyse --new-dirs ekle.", 2)
            areas = project.ownership().get("areas") or {}
            _ns().require_test(areas, [n for f in [*have, *added] for n in _ns().path_areas(areas, f)])   # ret kayda dokunmadan önce
            if added:
                widen(project, rec, added, [], a, None)
            rescope_from_ownership(project, rec, a, quiet=True)   # yeni dosyanın alanı kapı komutu getirebilir
            print(f"{a.id} kapsamı genişledi: " + (", ".join(added) or "yok (dosyalar zaten kayıtta)"))
            return 0
        if not tid:   # plan dışı iş: dosyalar aynı kalır, kapı komutları ve sınıf sahiplik dosyasının bugünkü hâlinden
            return rescope_from_ownership(project, rec, a)
        if a.file:
            raise _ns().Refuse("plan görevine bağlı işin kapsamı plandan gelir: dosyayı göreve ekle (nightshift plan), sonra rescope", 2)
        pl.require()
        _, _, t = pl.find(tid)
        files, shared = pl.task_files(t, tid)
        have = set(rec.get("files") or [])
        added = [f for f in dict.fromkeys(files + shared) if f not in have]
        flows = sorted({f.split("#")[0] for f in t.get("flows") or []})
        flow_change = flows != sorted(rec.get("flows") or [])
        if flow_change:   # akış kapısı görevin akışlarını izler (akış yanlış göreve bağlandıysa çıkar, sonradan geldiyse girer)
            rec["flows"] = flows
            if not flows:
                rec.pop("flows", None)
            gates = [g for g in rec.get("gates") or [] if g != "flows"]
            rec["gates"] = gates + (["flows"] if flows else [])
            print(f"{a.id} akışları: {', '.join(flows) or 'yok'}")
        areas = project.ownership().get("areas") or {}
        _ns().require_test(areas, [n for f in [*(rec.get("files") or []), *added] for n in _ns().path_areas(areas, f)])
        commands = {}   # kapı komutları sahiplik dosyasının bugünkü hâlinden (insan test komutunu değiştirdiyse açık iş izler)
        for g in ("lint", "test"):
            cmds = [c for n in dict.fromkeys(n for f in [*(rec.get("files") or []), *added] for n in _ns().path_areas(areas, f))
                    for c in (areas[n].get(g) or [])]
            if cmds:
                commands[g] = list(dict.fromkeys(cmds))
        cmd_change = bool(commands) and commands != (rec.get("gate_commands") or {})
        if cmd_change:
            rec["gate_commands"] = commands
            rec["gates"] = list(dict.fromkeys([*(rec.get("gates") or []), *commands]))
            print(f"{a.id} kapı komutları: " + "; ".join(f"{g}: {', '.join(c)}" for g, c in commands.items()))
        if not added:
            if flow_change or cmd_change:
                project.save(rec)
                project.event(a.who, a.id, "note", why=f"iş kaydı görevle ve sahiplik dosyasıyla eşitlendi ({tid})", data={"kind": "rescope"})
            else:
                print(f"{a.id}: kapsam güncel")
            return 0
        widen(project, rec, added, [f for f in shared if f in added], a, tid)
    print(f"{a.id} kapsamı genişledi: " + ", ".join(added))
    return 0

