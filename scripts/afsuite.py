"""Türetilmiş dosyalar: test takımı.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import subprocess
from datetime import date


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── testler (takım) ─────────────────────────────────────────────────────────────────────────────
def tests_doc(p, am, verified: str = "") -> str:
    files = _af().test_files(p.cfg, am)
    kinds: dict[str, list[int]] = {}
    for f in files:
        k = kinds.setdefault(f["kind"], [0, 0])
        k[0] += 1
        k[1] += f["count"]
    es = am.entries(p)
    untested = sorted(f"{e['name'] if e['kind'] == 'http' else e['kind'] + ' ' + e['name']}" for e in es if not _af().entry_tests(e, files))
    branches = missing = 0
    for fl in p.flows:
        spec = fl["spec"] if isinstance(fl["spec"], dict) else {}
        for oc in (spec.get("outcomes") or {}).values():
            if isinstance(oc, dict):
                branches += 1
                missing += str(oc.get("test")) in ("eksik", "TODO", "None") or not p.tests.get(str(oc.get("test")))
    out = ["# Test takımı, koddan türetilir (nightshift layout facts). verified yalnız testler koşunca yazılır (nightshift layout facts --run).",
           f"# özet: {sum(v[0] for v in kinds.values())} dosya, {sum(v[1] for v in kinds.values())} test · "
           f"testi bulunmayan giriş {len(untested)}/{len(es)} · testi bulunmayan akış dalı {missing}/{branches}",
           f"root: {_af().q(am.tests_root(p.cfg).relative_to(p.cfg.project).as_posix())}",
           "kinds:"]
    for k in [*[k for k in _af().KNOWN_KINDS if k in kinds], *sorted(k for k in kinds if k not in _af().KNOWN_KINDS)]:
        files_n, tests_n = kinds[k]
        out.append(f"  {k}: {{files: {files_n}, tests: {tests_n}}}" + ("" if k in _af().KNOWN_KINDS else "   # özel"))
    out.append("untested_entries:" if untested else "untested_entries: []")
    out += [f"  - {_af().q(x)}" for x in untested]
    out.append(verified.rstrip() if verified.strip() else "verified: {}   # testler bu araçla henüz koşulmadı: hiçbir şey doğrulanmış sayılmaz")
    return "\n".join(out) + "\n"


def split_verified(text: str) -> tuple[str, str]:
    """tests.yaml'ı türetilmiş kısım ve verified bloğu olarak ayırır (verified karşılaştırılmaz, korunur)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("verified:"):
            return "\n".join(lines[:i]), "\n".join(lines[i:])
    return text, ""


def run_kind(p, am, kind: str) -> str:
    """Bir test türünü koşar, verified satırını döner."""
    tpl = (p.cfg.manifest.get("tests") or {}).get("run")
    if not tpl:
        raise ValueError("architecture.yaml tests.run tanımlı değil")
    root = am.tests_root(p.cfg) / kind
    if not root.is_dir():
        raise ValueError(f"test türü yok: {kind}")
    target = root.relative_to(p.cfg.project).as_posix()
    res = subprocess.run(tpl.replace("{ids}", target), shell=True, cwd=p.cfg.project, capture_output=True, text=True)
    tail = [line for line in (res.stdout + res.stderr).splitlines() if line.strip()]
    summary = next((line.strip("= ") for line in reversed(tail) if re.search(r"\d+ (passed|failed|error)", line)), tail[-1] if tail else "")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=p.cfg.project, capture_output=True, text=True).stdout.strip() or "-"
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=p.cfg.project, capture_output=True, text=True).stdout.strip())
    result = "geçti" if res.returncode == 0 else "kaldı"
    return (f"  {kind}: {{result: {result}, summary: {_af().q(summary[:120])}, commit: {_af().q(commit + ('+değişiklik' if dirty else ''))}, "
            f"date: {_af().q(date.today().isoformat())}}}")

