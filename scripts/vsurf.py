"""Verify: yüzey kırılması ve UI kapısı.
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


def surface_breaks(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """`need: surface` (yeni işlem) beyanlı işte var olan ve başka paketin kullandığı işlemin imzası değiştiyse onay nedeni."""
    pkgs = am.src_pkgs(cfg, [f for f in files if f.endswith(".py")])
    old_idx = am.base_index(cfg, base, pkgs)
    out = []
    for pkg in sorted(pkgs):
        old, new = am.op_signatures(old_idx, pkg), am.op_signatures(proj.idx, pkg)
        for op in sorted(k for k in old if old[k] != new.get(k)):
            if who := _host()._lay().archfacts().users_of(proj, pkg, op):
                out.append(f"beyan yeni işlem, var olan {pkg}.{op} {'değişti' if op in new else 'silindi'} (kullanan: {', '.join(who)}); "
                           f"davranış değişikliğiyse bayrak --need behavior --op {op} olmalıydı")
    return out

def untested_surface(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """İşin eklediği ya da imzasını değiştirdiği lib ve infra işlemlerinden testi olmayanlar (yazar düzeltir).
    İmzası değişmeyen eski testsiz işlem bu işin borcu değildir."""
    pkgs = sorted(k for k in am.src_pkgs(cfg, [f for f in files if f.endswith(".py")]) if k.split("/")[0] in ("lib", "infra"))
    added: dict[str, set[int] | None] = {}
    run = lambda *a: subprocess.run(["git", *a], cwd=cfg.project, capture_output=True, text=True)
    moved = {p[2]: p[1] for p in (ln.split("\t") for ln in run("diff", "--name-status", "--relative", "-M", base).stdout.splitlines())
             if len(p) == 3 and p[0].startswith("R")}   # yeni yol -> tabandaki yol: taşınan dosya yeni değildir

    def lines(path: str) -> set[int] | None:   # tabanda olmayan dosya: hepsi yeni (None)
        if path not in added:
            old = moved.get(path, path)
            if run("cat-file", "-e", f"{base}:./{old}").returncode:
                added[path] = None
            else:
                got: set[int] = set()
                for m in re.finditer(r"(?m)^@@ -\S+ \+(\d+)(?:,(\d+))? @@", run("diff", "-U0", "-M", base, "--", old, path).stdout):
                    got |= set(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
                added[path] = got
        return added[path]
    out = []
    for pkg in pkgs:
        for name, (n, path, first, last) in _host()._lay().archfacts().surface_tests(proj, am, pkg).items():
            if n:
                continue
            got = lines(path)
            if got is None or any(first <= x <= last for x in got):
                out.append(f"{pkg}.{name}: yüzey işleminin testi yok ({path}:{first}); onu doğrudan çağıran test yaz")
    return out

def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    """Frontend işi: widgets.<ad> kimlikleri; sözleşme tam mı, sözleşme değişti mi."""
    ui = _host()._lay().ui_project(cfg)
    problems = []
    for ident in flows:
        kind, _, name = ident.partition(".")
        if kind != "widgets" or name not in ui.widgets:
            problems.append(f"widget yok: {ident} (widgets.<ad>)")
            continue
        for r in ui.evaluate([name], run=False)[0]["rows"]:
            if r["ok"] is False:
                problems.append(f"{ident} [{r['check']}] {r['detail']}")
    reasons = []
    if base:
        def git(args):
            return subprocess.run(["git", *args], cwd=cfg.project, capture_output=True, text=True).stdout
        reasons = _host()._lay().uimap().contract_changes(cfg, base, git)
    return problems, reasons

def ui_command(cfg: Cfg, args) -> int:
    ui = _host()._lay().ui_project(cfg)
    if args.cmd == "anchor":
        print("\n".join(ui.anchor()))
        return 0
    if args.cmd != "verify":
        raise _host()._lay().LayoutError(f"{args.cmd} frontend için yok; anchor ve verify var")
    names = []
    for t in args.target or ui.widgets:
        name = t.split(".", 1)[1] if t.startswith("widgets.") else t
        if name not in ui.widgets:
            raise _host()._lay().LayoutError(f"widget yok: {t}")
        names.append(name)
    report = [r for r in ui.evaluate(names, args.run) if r["rows"]]
    for pg in ui.pages:
        bad = ui.page_rows(pg)
        if bad:
            report.append({"widget": f"(sayfa {pg})", "ok": False, "rows": [{"check": r, "rule": r, "ok": False, "detail": m} for r, _, m in bad]})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if r["ok"] and not args.all:
                continue
            print(f"{'✓' if r['ok'] else '✗'} {r['widget']}")
            for row in r["rows"]:
                if args.all or row["ok"] is not True:
                    print(f"   {_host().MARK[row['ok']]} {row['check']:24} {row['detail']}")
        print(f"verify: {sum(r['ok'] for r in report)}/{len(report)} widget tam")
    return 0 if all(r["ok"] for r in report) else 1
