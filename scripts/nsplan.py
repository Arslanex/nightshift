"""Plan bağları ve görev worktree'si.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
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


def arch_root(project: _ns().Project) -> Path:
    """İş worktree'sinden çağrıldıysa mimari orada okunur (yazarın değişiklikleri oradadır)."""
    lay = _ns().layout_module()
    here = _ns().git(["rev-parse", "--show-toplevel"], Path(os.getcwd()))[1].strip()
    tree = Path(here) if here and (lay.has_manifest(Path(here)) or lay.app_roots(Path(here))) else project.root
    return lay.plan_root(tree)


def the_plan(project: _ns().Project):
    return _ns().plan_module().Plan(_ns(), project, arch_root(project))


def plan_sync(project: _ns().Project) -> None:
    """İş kaydı durumu değişince görev satırlarını yazar (plan yoksa hiçbir şey yapmaz)."""
    if (project.root / ".claude" / "plan" / "index.yaml").exists():
        _ns().plan_module().Plan(_ns(), project).sync()


def plan_task(project: _ns().Project, rec: dict, ask, empty):
    """İşin plan görevine sorulan soru; iş plan görevine bağlı değilse ya da plan yoksa boş."""
    if not rec.get("task") or not (project.root / ".claude" / "plan" / "index.yaml").exists():
        return empty
    try:
        return ask(the_plan(project), rec["task"])
    except _ns().Refuse:
        return empty


def plan_deferred(project: _ns().Project, rec: dict) -> dict[str, str]:
    """Plan görevi kapanırken, aynı fazda onu teslim edecek açık görevi olan eksikler (giriş, HTTP durumu, dal testi)."""
    return plan_task(project, rec, lambda pl, tid: pl.deferred(tid), {})


def wt_of(project: _ns().Project, rec: dict) -> Path:
    return project.worktree_of(rec)


def own_base(project: _ns().Project, rec: dict, wt: Path) -> str | None:
    """
    İşin kendi değişikliğini ölçen taban (issue #17): kayıttaki base; iş dalına hedef dal (ana kökün HEAD'i) birleşmişse
    ortak ata. İş dalı hedefe zaten birleşmişse ya da ortak ata base'in torunu değilse base kalır.
    """
    base = rec.get("base")
    rc, target = _ns().git(["rev-parse", "HEAD"], project.root)
    if not base or rc != 0:
        return base
    rc, common = _ns().git(["merge-base", target.strip(), "HEAD"], wt)
    common = common.strip()
    if rc == 0 and common != _ns().git(["rev-parse", "HEAD"], wt)[1].strip() and _ns().git(["merge-base", "--is-ancestor", base, common], wt)[0] == 0:
        return common
    return base


def from_merged(wt: Path, rec: dict, path: str) -> bool:
    """Dosya, işin ortasında birleştirilen bir bağımlılık dalından mı geldi (HEAD'deki hali o dalın ucuyla aynı)?"""
    return any(_ns().git(["diff", "--quiet", tip, "HEAD", "--", path], wt)[0] == 0 for tip in rec.get("merged") or [])


def registry_problems(project: _ns().Project, rec: dict) -> list[str]:
    """Ortak kayıt dosyasında yalnız satır eklenir; var olan satır değişirse ya da silinirse birleştirme bozulur."""
    out = []
    wt = project.worktree_of(rec)
    base = own_base(project, rec, wt)
    if not base:
        return out
    for f in rec.get("shared") or []:
        _, diff = _ns().git(["diff", "-U0", "--no-renames", base, "HEAD", "--", f], wt)
        removed = [ln[1:].strip() for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
        if removed:
            out.append(f"kayıt dosyasında yalnız ekleme yapılır: {f} ({len(removed)} satır değişti/silindi, ilki: {removed[0][:60]!r})")
    return out


def merge_branches(wt: Path, branches: list[str]) -> list[str]:
    """Bağımlılık dallarını worktree'ye birleştirir; birleşen uçları döner. Çakışmada geri alır ve reddeder."""
    tips = []
    for b in branches:
        rc, tip = _ns().git(["rev-parse", "--verify", "--quiet", f"refs/heads/{b}"], wt)
        if rc != 0 or not tip:
            continue
        if _ns().git(["merge-base", "--is-ancestor", tip, "HEAD"], wt)[0] == 0:
            continue
        rc, out = _ns().git(["merge", "--no-edit", "-m", f"nightshift: bağımlılık {b}", tip], wt)
        if rc != 0:
            _ns().git(["merge", "--abort"], wt)
            raise _ns().Refuse(f"bağımlılık dalı {b} birleşmedi (çakışma):\n{out[-400:]}", _ns().EXIT_CONFLICT)
        tips.append(tip)
    return tips


def dependency_branches(pl, skip: str) -> list[str]:
    rows = []
    lane = _ns().plan_module().LANE + "-"   # şeridin arşivlenmiş işi artık dal getirmez (şerit hiç kapanmaz)
    open_ids = {r.get("id") for r in pl.project.records()}
    for ph in pl.live().values():
        for tid, t in ph["tasks"].items():
            if tid != skip and t.get("status") == "done" and t.get("work") and (not tid.startswith(lane) or t["work"] in open_ids):
                rows += [(pl.tiers(t)[0], tid, f"{pre}/{t['work']}") for pre in _ns().BRANCH_PREFIXES]
    return [b for _, _, b in sorted(rows)]


def resume_dependency(project: _ns().Project, rec: dict) -> None:
    dep = rec.get("waiting_on")
    pl = _ns().plan_module().Plan(_ns(), project)
    state = pl.status_of(dep) if dep else None
    if state in ("dropped", None):   # beklenen görev düşürüldü ya da yok: bağ çözülür, iş kendi kapsamıyla sürer
        rec.pop("waiting_on", None)
        print(f"{dep or 'beklenen görev'} {'düşürüldü' if state else 'planda yok'}: bekleme bağı kaldırıldı, {rec['id']} kendi kapsamıyla sürer"
              " (gereken dosya kapsamda değilse: nightshift rescope)")
        return
    if state != "done":
        raise _ns().Refuse(f"{rec['id']} hâlâ {dep} görevini bekliyor (durum: {state})")
    _, _, t = pl.find(dep)
    tips = merge_branches(project.worktree_of(rec), [f"{pre}/{t['work']}" for pre in _ns().BRANCH_PREFIXES]) if t.get("work") else []
    if tips:
        rec["merged"] = [*(rec.get("merged") or []), *tips]
        print(f"{dep} dalı birleştirildi ({len(tips)} uç)")

