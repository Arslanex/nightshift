"""S0: uygulama kökleri.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


# ── S0 kök ───────────────────────────────────────────────────────────────────────────────────────
def deps_of(project: Path, d: str, names: set[str]) -> tuple[set[str], set[str]]:
    py, js = set(), set()
    for n in names:
        p = project / d / n if d else project / n
        try:
            text = p.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if n == "package.json":
            try:
                data = json.loads(text)
            except ValueError:
                data = {}
            js |= set((data.get("dependencies") or {})) | set((data.get("devdependencies") or {}))
        else:
            py |= {m for m in _dc().PY_FRAMEWORKS if re.search(rf"(?m)(^|[\s\"'\[,]){re.escape(m)}(\[|[\s<>=~!;\"',]|$)", text)}
    return py, js


def stage_roots(project: Path) -> dict:
    files = _dc().repo_files(project)
    manifests: dict[str, set[str]] = defaultdict(set)
    for f in files:
        name = f.rsplit("/", 1)[-1]
        if name in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "go.mod", "Cargo.toml", "manage.py",
                    "alembic.ini") or re.fullmatch(r"requirements.*\.txt", name):
            manifests[f.rsplit("/", 1)[0] if "/" in f else ""].add(name)
    for d in list(manifests):
        if manifests[d] <= {"setup.py", "manage.py"} and any(o != d and (o == "" or d.startswith(o + "/")) for o in manifests):
            del manifests[d]   # uygulamanın içindeki setup.py/manage.py ayrı uygulama değildir
    cands = []
    for d, names in sorted(manifests.items()):
        under = [f for f in files if not d or f.startswith(d + "/")]
        py_deps, js_deps = deps_of(project, d, names)
        pyfiles = [f for f in under if f.endswith(".py")]
        tsfiles = [f for f in under if re.search(r"\.(tsx?|jsx?|vue|svelte)$", f) and "/node_modules/" not in f]
        if pyfiles and (names - {"package.json"}):
            src = python_source_root(project, d, pyfiles)
            tests = next((f"{d}/{t}".strip("/") for t in ("tests", "test") if (project / d / t).is_dir()), None)
            mig = sorted({f.split("/versions/")[0] for f in pyfiles if "/versions/" in f and ("alembic" in f or "migrations" in f)})
            web = sorted(py_deps & _dc().WEB)
            cands.append({"path": d, "kind": "backend" if web else "python", "language": "python",
                          "frameworks": sorted(py_deps), "source": src, "tests": tests, "migrations": mig,
                          "files": len(pyfiles), "evidence": f"{', '.join(sorted(names))}; çatı: {', '.join(web) or 'web yok'}"})
        if "package.json" in names and tsfiles:
            ui = sorted(js_deps & _dc().UI)
            cands.append({"path": d, "kind": "frontend" if ui else "node", "language": "typescript",
                          "frameworks": ui, "source": f"{d}/src".strip("/") if (project / d / "src").is_dir() else d,
                          "tests": None, "migrations": [], "files": len(tsfiles), "evidence": f"package.json; ui: {', '.join(ui) or 'yok'}"})
    weak = {d for d, names in manifests.items() if names == {"manage.py"}}   # yalnız manage.py paket tanımı değildir
    if not any(c["language"] == "python" and c["path"] not in weak for c in cands):
        extra = code_only_roots(project, files)
        covered = lambda p: any(e["path"] == "" or p == e["path"] or p.startswith(e["path"] + "/") for e in extra)
        cands = [c for c in cands if not (c["language"] == "python" and c["path"] in weak and covered(c["path"]))] + extra
    backends = [c for c in cands if c["kind"] == "backend"]
    try:
        chosen = (_dc().load(project, "roots.json") or {}).get("selected")   # kullanıcının nightshift discover root seçimi korunur
    except (OSError, ValueError, KeyError, SystemExit):
        chosen = None
    keep = chosen if any(c["path"] == chosen for c in cands) else None
    data = {"candidates": cands, "selected": keep if keep is not None else backends[0]["path"] if len(backends) == 1 else None}
    _dc().save(project, "roots.json", data)
    return data


def code_only_roots(project: Path, files: list[str]) -> list[dict]:
    """Paket tanımı (pyproject.toml, requirements.txt) olmayan Python kodu: üst klasör başına aday; çatı importlardan."""
    skip = {"tests", "test", "scripts", "docs", "deploy", "migrations", "alembic", ".venv", "venv", "node_modules", "arch", ".claude"}
    groups: dict[str, list[str]] = defaultdict(list)
    for f in files:
        if f.endswith(".py") and not skip & set(f.split("/")[:-1]):
            groups[f.split("/")[0] if "/" in f else ""].append(f)
    out = []
    for d, pyfiles in sorted(groups.items()):
        web = set()
        for f in pyfiles[:400]:
            try:
                text = (project / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            web |= {w for w in _dc().WEB if re.search(rf"^\s*(?:from|import)\s+{re.escape(w)}\b", text, re.M)}
        tests = next((f"{d}/{t}".strip("/") for t in ("tests", "test") if (project / d / t).is_dir()), None)
        out.append({"path": d, "kind": "backend" if web else "python", "language": "python", "frameworks": sorted(web),
                    "source": python_source_root(project, d, pyfiles), "tests": tests, "migrations": [],
                    "files": len(pyfiles), "evidence": f"paket tanımı yok (pyproject.toml, requirements.txt); "
                                                      f"çatı importlardan: {', '.join(sorted(web)) or 'web yok'}"})
    return out


def python_source_root(project: Path, d: str, pyfiles: list[str]) -> str | None:
    """Uygulama paketi: test/göç/script dışındaki .py dosyalarının en çoğunu taşıyan en üst paket klasörü."""
    count: Counter = Counter()
    base = (d + "/") if d else ""
    for f in pyfiles:
        rest = f[len(base):].split("/")
        if rest[0] in ("tests", "test", "migrations", "alembic", "scripts", "docs") or len(rest) < 2:
            continue
        cur = base.rstrip("/")
        for i, part in enumerate(rest[:-1]):
            cur = f"{cur}/{part}".strip("/")
            if (project / cur / "__init__.py").exists():
                count[cur] += 1
                break
    return count.most_common(1)[0][0] if count else None

