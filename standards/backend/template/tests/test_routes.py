"""Her HTTP rotası kimlik doğrulamasını açıkça belirtir: koruyucu Depends veya # auth: public."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "app"
if not SRC.is_dir():
    SRC = ROOT / "backend" / "src" / "app"

HTTP = {"get", "post", "put", "patch", "delete", "head", "options"}


def _routes(path: Path) -> list[tuple[str, int, bool]]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    lines = text.splitlines()
    out: list[tuple[str, int, bool]] = []
    for n in tree.body:
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        http = False
        guarded = False
        for d in n.decorator_list:
            if not isinstance(d, ast.Call):
                continue
            attr = d.func.attr if isinstance(d.func, ast.Attribute) else ""
            if attr.lower() in HTTP:
                http = True
            for kw in d.keywords:
                if kw.arg == "dependencies":
                    guarded = True
        if not http:
            continue
        comment = lines[n.lineno - 1] if n.lineno <= len(lines) else ""
        public = "auth: public" in comment or "auth:public" in comment
        for arg in n.args.args:
            if any(isinstance(x, ast.Name) and x.id in {"Depends", "Security"} for x in ast.walk(arg)):
                guarded = True
        out.append((n.name, n.lineno, guarded or public))
    return out


def test_every_route_declares_auth():
    missing: list[str] = []
    routes = SRC / "interface"
    for path in sorted(routes.rglob("*.py")) if routes.is_dir() else []:
        if "routes" not in path.as_posix():
            continue
        for name, lineno, ok in _routes(path):
            if not ok:
                missing.append(f"{path.relative_to(ROOT).as_posix()}:{lineno} {name}")
    assert missing == [], "rota kimlik doğrulamasını belirtmiyor (Depends/Security veya # auth: public): " + ", ".join(missing)
