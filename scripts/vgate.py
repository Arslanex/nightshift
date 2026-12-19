"""Verify: erteleme ve iş kapısı.
Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """verify kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _host():
    if HOST is None:
        raise RuntimeError("bind(verify) çağrılmadı")
    return HOST


def _flow_problems_at(cfg: Cfg, base: str, idents: list[str], run: str | None = None) -> set[tuple[str, str, str]]:
    """Akışların base commit'teki eksikleri: geçici, ayrık bir worktree'de değerlendirilir, sonra silinir.
    run verilirse dal testleri de orada koşulur (yalnız çağıranın verdiği akışlar için)."""
    tmp = Path(tempfile.mkdtemp(prefix="nightshift-base-"))
    root = cfg.project
    top = str(_host()._lay().git_toplevel(root) or "")
    sub = root.resolve().relative_to(Path(top).resolve()) if top else Path(".")
    out: set[tuple[str, str, str]] = set()
    try:
        if subprocess.run(["git", "worktree", "add", "--detach", "-q", str(tmp / "b"), base], cwd=root, capture_output=True).returncode != 0:
            return out
        bcfg = _host()._lay().load(tmp / "b" / sub)
        bproj = _host()._lay().archmap().Project(bcfg, _host()._lay().list_files(bcfg))
        for ident in idents:
            f = bproj.flow(ident)
            if f is None:
                continue
            for label, ok, detail in bproj.evaluate(f, run):
                if ok is False:
                    out.add((ident, label, re.sub(r":\d+\b", "", detail)))
    except (_host()._lay().LayoutError, OSError, ValueError):
        pass
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp / "b")], cwd=root, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return out

def gate_defer() -> dict[str, str]:
    """nightshift gate'in kapı komutuna verdiği ertelemeler: görevin eksiği -> onu teslim edecek görev (close aynısını uygular)."""
    try:
        got = json.loads(os.environ.get(_host().DEFER_ENV) or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}

def defer_owner(ident: str, label: str, defer: dict[str, str]) -> str | None:
    """Akış satırının (verify etiketi: giriş, dal <ad>) eksiğini teslim edecek görev."""
    key = f"giriş:{ident}" if label == "giriş" else f"dal:{ident}#{label[4:]}" if label.startswith("dal ") else None
    return defer.get(key) if key else None

def deferred_flow(path: str, defer: dict[str, str]) -> str | None:
    """F8 ihlali (arch/flows/<feature>/<kavram>.yaml#<ad>) girişi ertelenmiş bir akışa aitse girişi yazacak görev."""
    file, _, name = path.rpartition("#")
    return defer_owner(".".join([*file.removeprefix(f"{_host()._lay().FLOWS_DIR}/").removesuffix(".yaml").split("/"), name]), "giriş", defer)

def was_before(ident: str, label: str, detail: str, old: set[tuple[str, str, str]]) -> bool:
    """Etkilenen akışın eksiği base'de de var mıydı. Satır sayıları yok sayılır; ad listeli satırda ("…: a, b (…)")
    yeni liste eskinin alt kümesiyse de eskidir: iş eksiği azalttı, kırmadı."""
    d = re.sub(r":\d+\b", "", detail)
    if (ident, label, d) in old:
        return True

    def listed(text: str) -> tuple[str, set[str]] | None:   # "ön ek: a, b (açıklama)" -> ("ön ek", {a, b})
        m = re.fullmatch(r"(.*?): ([\w, ]+?)(?: \(.*\))?", text)
        return (m.group(1), {n.strip() for n in m.group(2).split(",")}) if m else None

    got = listed(d)
    if got is None:
        return False
    for i, lb, od in old:
        was = listed(od) if (i, lb) == (ident, label) else None
        if was and was[0] == got[0] and got[1] <= was[1]:
            return True
    return False

def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None,
             strict: bool = False, need: str | None = None) -> tuple[list[str], list[str]]:
    """nightshift close için: işin akışları tam mı (niyet = kod = test), hangi sözleşme değişiklikleri onay ister.
    `need`: işin bağlı olduğu bayrak önerisinin türü (surface beyanı koddan denetlenir)."""
    cfg = _host()._lay().load(project)
    if cfg.ts:
        return _host().ui_gate(cfg, flows, base)
    am = _host()._lay().archmap()
    proj = am.Project(cfg, _host()._lay().list_files(cfg))
    problems = []
    affected: list[str] = []
    files: list[str] = []
    if base:  # işin değiştirdiği paketleri adım olarak kullanan her akış da tam olmalı (başka feature'ın akışı bozulmasın)
        try:
            files = am.changed_files(cfg, base)
            affected = am.impact(proj, files, base, behavior=need == "behavior")["flows"]
        except ValueError as exc:
            problems.append(str(exc))
    others: list[tuple[str, str, str]] = []   # etkilenen (işin olmayan) akışların eksikleri: base'de de varsa bu iş kırmadı
    for ident in [*flows, *[a for a in affected if a not in flows]]:
        f = proj.flow(ident)
        if f is None:
            problems.append(f"akış yok: {ident} (arch/flows/<feature>/<kavram>.yaml)")
            continue
        for label, ok, detail in proj.evaluate(f):
            if ok is False and defer and defer_owner(ident, label, defer):
                continue
            if ok is False and ident not in flows and label.startswith("dal ") and detail == "testi yazılmamış":
                continue  # başkasının akışında beyan edilmiş test borcu: bu iş kırmadı (test silmek contract_changes'te onay ister)
            if ok is False and ident not in flows:
                others.append((ident, label, detail))
            elif ok is False:
                problems.append(f"akış {ident} [{label}] {detail}")
    if others and base:
        before = _flow_problems_at(cfg, base, sorted({i for i, _, _ in others}))
        others = [x for x in others if not was_before(*x, before)]
    problems += [f"akış {i} (değişiklikten etkilenen akış) [{lb}] {d}" for i, lb, d in others]
    try:
        reasons = am.contract_changes(cfg, proj, base, strict) if base else []
        if base:   # testlerin silinmesi ya da zayıflaması onay ister, iddiasız ve yüzeyi testsiz iş yazara döner
            problems += _host().untested_surface(cfg, proj, am, base, files)
            reasons += _host().surface_breaks(cfg, proj, am, base, files) if need == "surface" else []
            weak, why = am.test_changes(cfg, base, files)
            problems += weak
            reasons += why
    except ValueError as exc:
        problems.append(str(exc))
        reasons = []
    return problems, reasons
