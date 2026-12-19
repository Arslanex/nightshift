"""Kapanış kapıları, birleştirme ve iptal.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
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


def contract_changes(changed: list[str], label: str = "") -> list[str]:
    """Değişen sözleşme dosyaları (`<label>arch/contracts/…`): değişikliği insan onayı ister."""
    prefix = f"{label}{_ns().layout_module().CONTRACT_DIR}/"
    return [f"{c} değişti" for c in changed if c.startswith(prefix)]


def docs_to_review(wt: Path, changed: list[str]) -> list[str]:
    """Değişen sözleşmeyi başlığında (ilk 15 satır) `source: <ad>` ile kaynak gösteren ama aynı işte değişmeyen insan belgeleri
    (docs/ klasörlerindeki *.md): bağlayıcı değildir, gözden geçirilmesi önerilir. `source: feed`, `feed.yaml` ve yol biçimi aynı sayılır."""
    cdir = _ns().layout_module().CONTRACT_DIR + "/"
    names = {Path(c).stem for c in changed if cdir in c and c.endswith(".yaml")}
    if not names:
        return []
    out = []
    for root, dirs, files in os.walk(wt):
        dirs[:] = [d for d in dirs if d not in {".git", ".venv", "venv", "node_modules", "__pycache__"}]
        if "docs" not in Path(root).relative_to(wt).parts:
            continue
        for fn in sorted(f for f in files if f.endswith(".md")):
            md = Path(root) / fn
            try:
                head = md.read_text(encoding="utf-8", errors="replace").splitlines()[:15]
            except OSError:
                continue
            sources = {Path(x.strip()).stem for line in head if (m := re.match(r"\s*source:\s*(.+)$", line)) for x in m.group(1).split(",")}
            rel = md.relative_to(wt).as_posix()
            if sources & names and rel not in changed:
                out.append(f"{rel} (source: {', '.join(sorted(sources & names))})")
    return out


def close_problems(project: _ns().Project, rec: dict, notes: dict | None = None, skip_approval: bool = False) -> list[str]:
    problems: list[str] = []
    ident = rec["id"]
    if rec.get("status") in _ns().CLOSED:
        return [f"{ident} zaten kapalı"]
    if rec.get("status") == "blocked":
        problems.append("iş engelli: " + str((rec.get("block") or {}).get("question", "")))
    try:
        head, dirty = _ns().head_and_dirty(project, rec)
    except _ns().Refuse as exc:
        return problems + [str(exc)]
    if dirty:
        problems.append(f"çalışma ağacı temiz değil ({dirty} dosya)")
    if rec.get("base") and head == rec["base"]:   # yazar hiçbir şey commit'lemedi: "done" + "birleşti" yanıltır
        problems.append("dalda commit yok (yazar değişiklik yapmadı); değişiklik gerekmiyorsa: "
                        f"nightshift close {ident} --abandon --why \"<neden gerekmedi>\"")
    try:
        stray = _ns().out_of_scope(project, rec, _ns().own_base(project, rec, project.worktree_of(rec)))
    except _ns().Refuse as exc:
        problems.append(str(exc))
        stray = []
    stray = [f for f in stray if not _ns().from_merged(_ns().wt_of(project, rec), rec, f)]
    derived = [f for f in stray if any(f == d or f.startswith(d + "/") for d in DERIVED)]
    stray = [f for f in stray if f not in derived]
    if derived:   # kapanış ana dalda yeniler; iş dalında kalırsa birleşmede çakışır
        wt = _ns().wt_of(project, rec)
        base = _ns().own_base(project, rec, wt)
        old = [f for f in derived if _ns().git(["cat-file", "-e", f"{base}:{f}"], wt)[0] == 0]
        new = [f for f in derived if f not in old]
        how = [*([f"git -C {shlex.quote(str(wt))} checkout {base} -- {shlex.join(old)}"] if old else []),
               *([f"git -C {shlex.quote(str(wt))} rm -q -- {shlex.join(new)}"] if new else [])]
        problems.append(f"türetilen dosya iş dalında: {', '.join(derived)}; kapanışta ana dalda yenilenir, iş dalından "
                        f"geri al: {' ; '.join(how)} ve commit'le")
    if stray:
        problems.append("iş kaydı dışında değişiklik: " + ", ".join(stray))
    problems += _ns().registry_problems(project, rec)
    events = project.all_events(ident)
    wt = project.worktree_of(rec)
    approval_why: list[str] = []
    defer = _ns().plan_deferred(project, rec)
    lay = _ns().layout_module()
    # Mimari bildirimleri: kökteki ve her uygulamanın kendi arch/'ı (issue #5). base'de olup ağaçta artık olmayan bildirim hata.
    base_names = _ns().git(["ls-tree", "-r", "-z", "--name-only", rec["base"]], wt)[1].split("\0") if rec.get("base") else []
    for name in base_names:
        hit = re.fullmatch(r"((?:[^/]+/){0,2})arch/architecture\.yaml|architecture\.yaml", name)   # uygulama bildirimi; kökte eski konum da
        if hit and not lay.has_manifest(wt / (hit.group(1) or "")):
            problems.append(f"{name} silinmiş: mimari bildirimi iş içinde kaldırılamaz (kapılar onunla çalışır)")
    targets = ([wt] if lay.has_manifest(wt) else []) + lay.app_roots(wt)
    own = _ns().own_base(project, rec, wt) if targets else None
    changed = _ns().git(["diff", "--name-only", "--no-renames", own, "HEAD"], wt)[1].splitlines() if own else []
    reasons: list[str] = []
    for tree in targets:
        app = "" if tree == wt else tree.relative_to(wt).as_posix()
        label, where = (app + "/", f" ({app})") if app else ("", "")
        try:
            errors, _ = lay.check(tree)
            errors = [e for e in errors if not (e[0] == "F8" and lay.deferred_flow(e[1], defer))]
            problems += [f"mimari [{r}] {label}{path}: {msg}" for r, path, msg in errors[:10]]
            if len(errors) > 10:
                problems.append(f"mimari{where}: {len(errors) - 10} ihlal daha")
        except lay.LayoutError as exc:
            problems.append(f"mimari bildirimi okunamadı{where}: {exc}")
        for name in (lay.MANIFEST, lay.LEGACY_MANIFEST, *_ns().PRODUCT_ARCH):
            if f"{label}{name}" in changed:
                reasons.append(f"{label}{name} değişti")
        reasons += contract_changes(changed, label)
        try:
            flow_problems, contract = lay.job_gate(tree, rec.get("flows") or [], own, defer,
                                                   strict=bool(_ns().requires_for(project, rec.get("risk"))["approval"]),
                                                   need=_ns().need_of(project, rec))   # onaylı sınıfta her akış değişikliği gerekçede görünür
            problems += [f"{app}: {x}" if app else x for x in flow_problems]
            reasons += [f"{app}: {x}" if app else x for x in contract]
        except lay.LayoutError as exc:
            problems.append(f"akış denetimi{where}: {exc}")
    if notes is not None and (stale := docs_to_review(wt, changed)):
        notes["docs_review"] = stale
    if targets and wt not in targets:   # yalnız uygulamaların bildirimi var: kökteki ürün düzeyi kayıtlar da sözleşmedir
        reasons += [f"{name} değişti" for name in _ns().PRODUCT_ARCH if name in changed]
        reasons += contract_changes(changed)
    if targets:
        proot = lay.plan_root(wt)
        try:
            problems += _ns().plan_task(project, rec, lambda pl, tid: pl.missing_exports(tid, proot) + pl.missing_calls(tid, proot), [])   # aynı fazdaki kullananın isteyeceği adlar ve çağrılar
        except lay.LayoutError as exc:
            problems.append(f"akış denetimi: {exc}")
    if reasons:
        rec = {**rec, "requires": {**(rec.get("requires") or _ns().requires_for(project, rec.get("risk"))), "approval": True}}
        approval_why = reasons
    req_mut = rec.get("requires") or _ns().requires_for(project, rec.get("risk"))
    limit = int(project.setting("mutation_limit"))
    changed_py = [f for f in changed if f.endswith(".py")]
    if req_mut.get("approval") and limit > 0 and changed_py:
        try:
            minutes = min(10.0, float(project.setting("gate_timeout_minutes")))
            result = lay.mutate(wt, changed_py, since=own, limit=min(10, limit), minutes=minutes)
            if result.get("survived"):
                shown = "; ".join(f"{s['loc']} {s['fn']}" for s in result["survived"][:5])
                extra = f" (+{len(result['survived']) - 5})" if len(result["survived"]) > 5 else ""
                problems.append(f"yaşayan mutasyon: {shown}{extra}; kapanış durur")
        except lay.LayoutError as exc:
            text = str(exc)
            if "tests.run" not in text and "mutasyon koşamaz" not in text and "mutasyon koşmadı" not in text:
                problems.append(f"mutasyon: {exc}")
    tester = _ns().latest_report(events, "tester")
    if not tester:
        problems.append("tester raporu yok")
    else:
        data = tester["data"]
        if data["commit"] != head:
            problems.append(f"tester raporu bayat (rapor {data['commit'][:10]}, HEAD {head[:10]})")
        if data.get("dirty"):
            problems.append(f"tester raporu kirli ağaçta alınmış ({data['dirty']} dosya): kapılar commit'i değil o hâli sınadı; temiz ağaçta yeniden koş")
        for gate in rec.get("gates") or []:
            got = (data.get("gates") or {}).get(gate)
            if not got or got["result"] != "pass":
                problems.append(f"kapı geçmedi: {gate} ({(got or {}).get('result', 'raporda yok')})")
    req = rec.get("requires") or _ns().requires_for(project, rec.get("risk"))

    def review_problems() -> list[str]:
        reviewer = _ns().latest_report(events, "reviewer")
        if not reviewer:
            return ["reviewer raporu yok"]
        if reviewer["data"]["commit"] != head:
            return [f"reviewer raporu bayat (rapor {reviewer['data']['commit'][:10]}, HEAD {head[:10]})"]
        if reviewer["data"].get("verdict") != "uygun":
            return [f"reviewer hükmü: {reviewer['data'].get('verdict')}"]
        return []
    if req.get("review"):
        problems += review_problems()
    if req.get("approval") and not skip_approval:
        verdicts = [e for e in events if e.get("event") in ("approved", "rejected")]
        last = verdicts[-1] if verdicts else None
        fresh = bool(last) and last["event"] == "approved" and (last.get("data") or {}).get("commit") == head
        planned = None if fresh or (last and last["event"] == "rejected") else _ns().plan_approval(project, rec, approval_why)
        if planned:
            if not req.get("review"):   # plan onayı insanın yerine geçer ama incelemenin yerine geçmez
                problems += review_problems()
            if notes is not None:
                notes["plan_approval"] = planned
        elif not last or last["event"] == "rejected":
            problems.append("insan onayı yok" + (" (son olay ret)" if last else "") + (f" — gerekçe: {'; '.join(approval_why)}" if approval_why else ""))
        elif not fresh:
            problems.append("insan onayı bayat (onaydan sonra commit değişti)")
    return problems


def cmd_close(project: _ns().Project, a) -> int:
    with project.mutex():
        rec = project.record(a.id)
        notes: dict = {}
        if rec.get("status") in _ns().CLOSED:
            raise _ns().Refuse(f"{a.id} zaten kapalı ({rec['status']})")
        if a.abandon:
            problems = []
        else:
            problems = close_problems(project, rec, notes)
        if problems:
            raise _ns().Refuse(f"{a.id} kapatılamaz, eksikler:\n" + "\n".join(f"  - {p}" for p in problems))
        final = "abandoned" if a.abandon else "done"
        previous = rec["status"]
        rec["status"] = final
        deferred = _ns().plan_deferred(project, rec) if final == "done" else {}
        if deferred:
            rec["deferred"] = [f"{owner} {key}" for key, owner in deferred.items()]
        project.save(rec)
        project.lock_path(a.id).unlink(missing_ok=True)
        closed = {"kind": "closed", **({"approval": f"plan {notes['plan_approval']}"} if notes.get("plan_approval") else {})}
        project.event(a.who, a.id, "status", **{"from": previous, "to": final, "why": a.why or "kapandı"}, data=closed)
        _ns().plan_sync(project)
        merge_note = merge_into_root(project, rec, a.who) if a.merge and final == "done" else None
        facts_note = refresh_derived(project, rec) if a.merge and final == "done" and not merge_note else None
        wt = rec.get("worktree")
        if a.remove_worktree and wt:
            _ns().git(["worktree", "remove", "--force", wt], project.root)
    print(f"{a.id} {final}; kilit bırakıldı" + (f" (onay: plan {notes['plan_approval']})" if notes.get("plan_approval") else ""))
    if notes.get("docs_review"):
        print("not: kaynak sözleşmesi değişen belgeler gözden geçirilmeli (bağlayıcı değil): " + "; ".join(notes["docs_review"]))
    carried = {f.split("#")[0] for f in rec.get("flows") or []}
    for key, owner in deferred.items():
        if key.startswith("giriş:") and key[6:] not in carried:   # işin borcu değil: girişin HTTP durumunu (F8) owner yazar
            print(f"  bekletildi: {key} → {owner} (işin akışı değil; F8 o görev yazana kadar sayılmadı)")
        else:
            print(f"  ertelendi: {key} → {owner}")
    if a.merge and final == "done":
        if merge_note:
            print(f"  birleşmedi: {merge_note} (iş kapandı; dal {rec.get('branch')} duruyor, sabah raporunda: nightshift digest)")
        else:
            print(f"  yerelde birleşti: {rec.get('branch')} → {root_branch(project) or '?'} (push yok)")
            if facts_note:
                print(f"  {facts_note}")
    if final == "done" and (note := migration_note(project, rec)):
        print(f"  uyarı: {note}")
    return 0


def migration_note(project: _ns().Project, rec: dict) -> str | None:
    """İşin dalında model değişip göç değişmediyse uyarı (layout.migration_gap; veri görevi göçsüz kapanmasın)."""
    lay = _ns().layout_module()
    if not rec.get("base") or not rec.get("branch"):
        return None
    try:
        cfg = lay.load(lay.plan_root(project.root))
    except lay.LayoutError:
        return None
    rc, out = _ns().git(["diff", "--name-only", "--relative", f"{rec['base']}...{rec['branch']}"], cfg.project)
    note = lay.migration_gap(cfg, out.split()) if rc == 0 else None
    m = _ns().plan_module().TASK.match(str(rec.get("task") or ""))
    if note and m:   # iş kapandı: göç ayrı düzeltme görevidir (aynı fazda, aynı paket)
        try:
            touches = _ns().the_plan(project).find(rec["task"])[2].get("touches") or []
        except (_ns().Refuse, OSError, ValueError):
            touches = []
        touch = next((t for t in touches if str(t).startswith("infra/")), "infra/<veri paketi>")
        note += f"; düzeltme görevi: nightshift plan add {m.group(1)} --kind fix --touch {touch} --title \"göç: {rec.get('title') or rec['id']}\""
    return note


DERIVED = ["arch/entries.yaml", "arch/auth.yaml", "arch/tests.yaml", "arch/runtime.yaml", "arch/packages"]


def refresh_derived(project: _ns().Project, rec: dict) -> str | None:
    """Birleşmeden sonra türetilen harita dosyalarını (nightshift layout facts) yeniler ve değişeni ayrı commit'ler.
    Yazar bunlara dokunmaz; kapanışta yenilenmezse bir sonraki işin haritası bayat kalır. Kullanıcının o dosyalarda
    commit'lenmemiş değişikliği varsa dokunmaz, söyler."""
    lay = _ns().layout_module()
    app = lay.plan_root(project.root)
    if not (app / "arch" / "architecture.yaml").exists():
        return None
    pre = "" if app == project.root else app.relative_to(project.root).as_posix() + "/"
    derived = [pre + d for d in DERIVED]   # git yolları depo köküne göre; `layout facts` uygulama klasöründe koşar
    dirty = _ns().git(["status", "--porcelain", "--", *derived], project.root)[1].strip()
    if dirty:
        return "türetilen dosyalar yenilenmedi: ana dizinde commit'lenmemiş değişiklik var (nightshift layout facts elle)"
    proc = subprocess.run([sys.executable, str(Path(_ns().__file__).resolve()), "layout", "facts"], cwd=str(app),
                          capture_output=True, text=True)
    if proc.returncode != 0:
        return "türetilen dosyalar yenilenemedi: " + ((proc.stderr or proc.stdout).strip().splitlines() or ["?"])[-1][:200]
    raw = subprocess.run(["git", "status", "--porcelain", "-z", "-uall", "--", *derived], cwd=str(project.root),
                         capture_output=True, text=True).stdout
    changed = [e[3:] for e in raw.split("\0") if len(e) > 3]   # ham çıktı: "XY yol" (baştaki boşluk korunur)
    if not changed:
        return None
    # yalnız değişen yollar: projede olmayan türetilen yol (frontend'de arch/packages) pathspec hatasıyla bütün add'i düşürürdü
    add = subprocess.run(["git", "add", "-A", "--", *changed], cwd=str(project.root), capture_output=True, text=True)
    proc = add if add.returncode != 0 else subprocess.run(
        ["git", "commit", "-q", "-m", f"chore(arch): türetilen dosyaları yenile [{rec['id']}]", "--", *changed],
        cwd=str(project.root), capture_output=True, text=True)
    if proc.returncode == 0:
        return f"türetilen dosyalar yenilendi ve commit'lendi: {', '.join(changed)}"
    why = (proc.stderr or proc.stdout).strip().splitlines() or ["git çıktı vermedi"]
    return f"türetilen dosyalar yenilendi ama commit'lenemedi: {why[-1][:200]}"


def root_branch(project: _ns().Project) -> str | None:
    rc, out = _ns().git(["symbolic-ref", "--quiet", "--short", "HEAD"], project.root)
    return out.strip() if rc == 0 and out.strip() else None


def merge_state(project: _ns().Project, rec: dict) -> str | None:
    """İşin son yerel birleştirme olayı: "merged", "merge_failed" ya da None."""
    ev = next((e for e in reversed(project.all_events(rec["id"])) if (e.get("data") or {}).get("kind") in ("merged", "merge_failed")), None)
    return ev["data"]["kind"] if ev else None


def unmerged_failures(project: _ns().Project) -> list[str]:
    """Birleşemeyip hâlâ ana dala girmemiş kapalı işler. Bunlar çözülmeden yeni görev alınmaz: her yeni iş onların dalını birleştirmeye çalışır."""
    out = []
    for rec in project.records():
        if rec.get("status") != "done" or merge_state(project, rec) != "merge_failed":
            continue
        rc, tip = _ns().git(["rev-parse", "--verify", "--quiet", f"refs/heads/{rec.get('branch')}"], project.root)
        if rc == 0 and tip and _ns().git(["merge-base", "--is-ancestor", tip, "HEAD"], project.root)[0] != 0:
            out.append(rec["id"])
    return out


def merge_into_root(project: _ns().Project, rec: dict, who: str | None) -> str | None:
    """Kapanan işin dalını ana çalışma dizininin o anki dalına yerelde birleştirir (push yok). Sorun varsa nedenini döner ve
    merge_failed olayı yazar; kendi başlattığı birleştirme çakışırsa geri alır. Zaten birleşmişse merged yazar (önceki hata
    kapanır). Plan onayı bir dal adı kaydettiyse yalnız o dala birleştirir. Çağıran mutex'i tutar."""
    who = who or _ns().who_default()

    def fail(reason: str, into: str | None = None) -> str:
        project.event(who, rec["id"], "note", why=f"yerel birleştirme olmadı: {reason}", data={"kind": "merge_failed", "into": into})
        return reason

    def done(into: str | None, how: str) -> None:
        if merge_state(project, rec) != "merged":
            head = _ns().git(["rev-parse", "HEAD"], project.root)[1].strip()
            project.event(who, rec["id"], "note", why=f"{how}: {rec.get('branch')} → {into or '?'}", data={"kind": "merged", "into": into, "commit": head})

    branch = rec.get("branch")
    target = root_branch(project)
    if not branch:
        return fail("iş kaydında dal yok", target)
    rc, tip = _ns().git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], project.root)
    if rc != 0 or not tip.strip():
        if merge_state(project, rec) == "merged":
            return None
        return fail(f"dal yok: {branch} (elle birleştirildiyse sorun yok; değilse iş kayboldu)", target)
    tip = tip.strip()
    if _ns().git(["merge-base", "--is-ancestor", tip, "HEAD"], project.root)[0] == 0:
        done(target, "zaten birleşmiş")
        return None
    if not target:
        return fail("ana çalışma dizini bir dalda değil (detached HEAD)")
    expected = None
    if rec.get("task") and (project.root / ".claude" / "plan" / "index.yaml").exists():
        try:
            expected = _ns().plan_module().approval(_ns().the_plan(project).find(rec["task"])[1]).get("branch")
        except _ns().Refuse:
            expected = None
    if expected and expected != target:
        return fail(f"ana dizin {target} dalında, plan {expected} dalı için onaylandı", target)
    if _ns().git(["rev-parse", "--verify", "--quiet", "MERGE_HEAD"], project.root)[0] == 0:
        return fail("ana dizinde yarım kalmış bir birleştirme var (kullanıcının); dokunulmadı", target)
    proc = subprocess.run(["git", "merge", "--no-ff", "--no-edit", "-m", f"chore(merge): {rec.get('title') or ''} [{rec['id']}]".replace(":  [", ": ["), tip],
                          cwd=str(project.root), capture_output=True, text=True)
    if proc.returncode != 0:
        if _ns().git(["rev-parse", "--verify", "--quiet", "MERGE_HEAD"], project.root)[0] == 0:
            _ns().git(["merge", "--abort"], project.root)   # bu birleştirmeyi biz başlattık
        lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
        conflict = [ln for ln in lines if ln.startswith("CONFLICT")]
        if conflict:
            return fail("çakışma: " + "; ".join(conflict)[:300], target)
        if any("would be overwritten" in ln for ln in lines):
            files = [ln for ln in lines if not ln.startswith(("error:", "Please", "Aborting", "hint:"))]
            return fail("ana dizinde commit'lenmemiş değişiklik aynı dosyalarda: " + ", ".join(files)[:300], target)
        return fail(next((ln for ln in lines if ln.startswith(("error:", "fatal:"))), lines[-1] if lines else "birleştirme başarısız")[:300], target)
    done(target, "yerelde birleşti")
    return None


def cmd_cancel(project: _ns().Project, a) -> int:
    """İşi iptal eder: kilidi bırakır, olay yazar. Yalnız insan çağırır."""
    with project.mutex():
        rec = project.record(a.id)
        if rec.get("status") in _ns().CLOSED:
            raise _ns().Refuse(f"{a.id} zaten kapalı ({rec.get('status')})")
        previous = rec["status"]
        rec["status"] = "cancelled"
        rec["cancelled"] = {"why": a.note, "at": _ns().stamp()}
        project.save(rec)
        project.lock_path(a.id).unlink(missing_ok=True)
        project.event(a.who, a.id, "status", **{"from": previous, "to": "cancelled", "why": a.note}, data={"kind": "cancelled"})
        _ns().plan_sync(project)
        wt = rec.get("worktree")
        if a.remove_worktree and wt:
            _ns().git(["worktree", "remove", "--force", wt], project.root)
    print(f"{a.id} iptal edildi; kilit bırakıldı" + ("" if a.remove_worktree else f"; worktree duruyor: {wt}"))
    return 0

