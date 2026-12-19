"""Kapı koşusu, kapsam ve alan sorgusu.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import signal
import time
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


def run_limited(line: str, cwd: Path, seconds: float, capture: bool = False, env: dict | None = None) -> tuple[int | None, str]:
    """Kabuk komutunu süre sınırıyla koşar (kapı ve faz çıkış testleri). Süre dolunca bütün süreç grubu durdurulur
    (uv run pytest gibi zincirlerin alt süreçleri dahil); çıkış kodu yerine None döner. capture yoksa çıktı akar."""
    proc = subprocess.Popen(line, shell=True, cwd=str(cwd), start_new_session=True, text=True, env=env,
                            **({"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT} if capture else {}))
    try:
        out, _ = proc.communicate(timeout=seconds)
        return proc.returncode, out or ""
    except subprocess.TimeoutExpired:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                proc.wait(timeout=10)
                break
            except subprocess.TimeoutExpired:
                continue
        if capture:
            proc.communicate()
        return None, ""
    except KeyboardInterrupt:
        os.killpg(proc.pid, signal.SIGKILL)
        raise


def record_gate(project: _ns().Project, rec: dict, gate: str, rc: int) -> None:
    """Kapı koşusunun kanıtı: tester raporu pass için aynı commit'te rc=0 olayı ister."""
    try:
        head, dirty = _ns().head_and_dirty(project, rec)
    except _ns().Refuse:
        return
    project.event("tester", rec["id"], "gate", data={"gate": gate, "commit": head, "rc": rc, "dirty": dirty})


def cmd_gate(project: _ns().Project, a) -> int:
    """İş kaydındaki kapı komutunu worktree'de süre sınırıyla koşar (tester bununla koşar). Asılı ya da sonsuz bekleyen
    komut süre dolunca bütün süreç grubuyla öldürülür; kapı "süre aşıldı" ile düşer (çıkış 124). Çıktı olduğu gibi akar."""
    rec = project.record(a.id)
    defer = _ns().plan_deferred(project, rec)   # close'un saymadığı eksikleri kapı da saymaz (girişi ya da dalı başka açık görev yazar)
    key = _ns().layout_module().DEFER_ENV   # erteleme yalnız plandan gelir: çağıranın ortamındaki değer atılır
    env = {k: v for k, v in os.environ.items() if k != key} | ({key: json.dumps(defer, ensure_ascii=False)} if defer else {})
    if defer:
        print(f"nightshift gate: ertelenen: " + ", ".join(f"{k} → {o}" for k, o in sorted(defer.items())), flush=True)
    if a.gate == "flows":   # akış kapısı: verify her dalı kendi süre sınırıyla koşar, kapı sınırı uygulanmaz
        if a.args:
            raise _ns().Refuse("flows kapısı ek argüman almaz: tek dalı görmek için nightshift layout flow <kimlik> --part outcomes", 2)
        flows = rec.get("flows") or []
        if not flows or not rec.get("base"):
            raise _ns().Refuse(f"{a.id} kaydında akış ya da base yok: flows kapısı yok")
        wt = project.worktree_of(rec)
        if not wt.exists():
            raise _ns().Refuse(f"çalışma klasörü yok: {wt}")
        behavior = ["--behavior"] if _ns().need_of(project, rec) == "behavior" else []
        base = _ns().own_base(project, rec, wt)   # kapanıştaki akış kapısıyla aynı taban
        cmd = [sys.executable, str(Path(_ns().__file__).resolve()), "layout", "verify", *flows, "--base", base, "--run", *behavior]
        print(f"nightshift gate flows: nightshift layout verify {' '.join([*flows, '--base', base, '--run', *behavior])}", flush=True)
        rc = subprocess.run(cmd, cwd=str(wt), env=env).returncode
        print(f"nightshift gate flows: çıkış {rc}", flush=True)
        record_gate(project, rec, "flows", rc)
        return rc
    cmds = (rec.get("gate_commands") or {}).get(a.gate)
    if not cmds:
        raise _ns().Refuse(f"{a.id} kaydında '{a.gate}' kapı komutu yok (kapılar: {', '.join((rec.get('gate_commands') or {}).keys()) or '-'})")
    wt = project.worktree_of(rec)
    if not wt.exists():
        raise _ns().Refuse(f"çalışma klasörü yok: {wt}")
    line = " && ".join(cmds) + ("" if not a.args else " " + " ".join(shlex.quote(x) for x in a.args))
    limit = float(project.setting("gate_timeout_minutes"))
    limit = int(limit) if limit == int(limit) else limit
    print(f"nightshift gate {a.gate}: {line}  (süre sınırı {limit} dk)", flush=True)
    started = time.monotonic()
    rc, _ = run_limited(line, wt, limit * 60, env=env)
    if rc is None:
        print(f"nightshift gate: {a.gate} süre sınırını aştı ({limit} dk; komut ve alt süreçleri durduruldu). "
              f"Rapor: --gate {a.gate}=fail:süre aşıldı ({limit} dk). Sınır .claude/ownership.yaml gate_timeout_minutes", flush=True)
        record_gate(project, rec, a.gate, 124)
        return 124
    print(f"nightshift gate {a.gate}: çıkış {rc}, {int(time.monotonic() - started)} sn", flush=True)
    record_gate(project, rec, a.gate, rc)
    return rc


def cmd_scope(project: _ns().Project, a) -> int:
    """Değişen dosyalar iş kaydının dosyalarının dışına çıkıyor mu? Kimlik: argüman, dal/dizin adındaki W-xxxx ya da kaydın `branch` alanı."""
    branch = os.environ.get("GITHUB_HEAD_REF") or _ns().git(["rev-parse", "--abbrev-ref", "HEAD"], os.getcwd())[1]
    ident = a.id
    if not ident:
        for source in (branch, Path(os.getcwd()).name):
            m = re.search(r"W-\d{4}", source)
            if m:
                ident = m.group(0)
                break
    if not ident:
        found = [r["id"] for r in project.records() if r.get("branch") == branch]
        ident = found[0] if found else None
    if not ident:
        raise _ns().Refuse(f"'{branch}' dalının iş kaydı yok: nightshift open ile iş açın ya da kaydın `branch` alanına bu dalı yazın", 1)
    rec = project.record(ident)
    wt = Path(rec["worktree"]) if rec.get("worktree") and Path(rec["worktree"]).exists() else Path(os.getcwd())
    base = a.base or rec.get("base")
    if not base:
        raise _ns().Refuse("karşılaştırma tabanı yok; --base verin", 2)
    if a.base:
        rc, merge_base = _ns().git(["merge-base", a.base, "HEAD"], wt)
        base = merge_base if rc == 0 else a.base
    _, diff = _ns().git(["diff", "--name-only", "--no-renames", base, "HEAD"], wt, check=True)
    files = rec.get("files") or []
    stray = [f for f in diff.splitlines() if f and not f.startswith(".claude/work/") and not any(_ns().in_scope(f, x) for x in files)]
    if stray:
        print(f"{ident}: iş kaydı dışında {len(stray)} dosya:\n  " + "\n  ".join(stray), file=sys.stderr)
        return 1
    print(f"{ident}: değişen dosyaların hepsi iş kaydı kapsamında")
    return 0


def areas_of(areas: dict, path: str) -> list[str]:
    return [n for n, row in areas.items()
            if any(_ns().glob_match(p, path) for p in (row.get("paths") or [])) and not any(_ns().glob_match(x, path) for x in (row.get("exclude") or []))]


def cmd_unowned(project: _ns().Project, a) -> int:
    """Git'te izlenen, hiçbir alana girmeyen ve `unowned:` listesinde de bildirilmemiş dosyalar."""
    own = project.ownership()
    areas, declared = own.get("areas") or {}, own.get("unowned") or []
    _, listing = _ns().git(["ls-files"], project.root, check=True)
    stray = [f for f in listing.splitlines() if not areas_of(areas, f) and not any(_ns().glob_match(d, f) for d in declared)]
    if stray:
        print(f"{len(stray)} dosya ne alanda ne de unowned listesinde:", file=sys.stderr)
        print("\n".join(stray[: a.limit]), file=sys.stderr)
        return 1
    print("her izlenen dosya bir alanda ya da unowned listesinde")
    return 0


def cmd_area(project: _ns().Project, a) -> int:
    own = project.ownership()
    areas = own.get("areas") or {}
    matched: dict[str, list[str]] = {}
    unowned = []
    for raw in a.paths:
        path = _ns().clean_file(raw)
        if (project.root / path).is_dir() and not path.endswith("/"):
            path += "/"   # var olan klasör: içindeki dar alanlar da (open ile aynı hesap)
        hit = _ns().path_areas(areas, path) if path.endswith("/") else areas_of(areas, path)
        for name in hit:
            matched.setdefault(name, []).append(path)
        if not hit:
            unowned.append(path)
    scored = set(_ns().class_paths([p for ps in matched.values() for p in ps] + unowned, _ns().app_prefix(project)))   # open ile aynı: kod işinde akış sınıfa girmez
    graded = [n for n, ps in matched.items() if any(p in scored for p in ps)]   # sınıf için süzülmüş alanlar; areas çıktısı tam kalır
    risks = [areas[n].get("risk") for n in graded if areas[n].get("risk")]
    risk = _ns().strictest(project, risks)
    if unowned or (risks and len(risks) < len(graded)):
        risk = None  # sahipsiz ya da sınıfsız yol varsa etki hesaplanamaz
    # akış sözleşmesi (arch/flows/) kodu yazan işte kalır, bölme sayılmaz: ayrı akış işinin flows kapısı kod işinin
    # testleri olmadan geçemez, kod işi de akış dosyasına dokunamaz, iki iş birbirini bekler. Sınıfı kod alanları verir;
    # akış niyeti değişirse kapanış sınıftan bağımsız onay ister. Plan kipi akış klasörünü özellik görevinin dosyalarına koyar.
    own_split = [n for n, ps in matched.items() if not all(_ns().is_flow_contract(p, _ns().app_prefix(project)) for p in ps)]
    split = len(own_split if own_split else matched) > 1
    result = {
        "areas": {n: {"paths": ps, "rules": areas[n].get("rules"), "checks": areas[n].get("checks") or [], "risk": areas[n].get("risk")} for n, ps in matched.items()},
        "unowned": unowned, "risk": risk, "requires": _ns().requires_for(project, risk),
        "split": split,
        **({"area": _ns().task_area(project, [p for ps in matched.values() for p in ps])} if len(matched) > 1 and not split and not unowned else {}),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

