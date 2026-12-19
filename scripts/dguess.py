"""Taslak: giriş ve test tahmini.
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
    """draft kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _host():
    if HOST is None:
        raise RuntimeError("bind(draft) çağrılmadı")
    return HOST


def _guess_entry(p: _am().Project, meth: str, others: list[str], cls: str = "") -> str:
    hits = [r for r in p.routes if f"{cls}.{meth}" in r["targets"] or not r["targets_known"] and meth in r["calls"]]
    if len(hits) == 1:
        r = hits[0]
        return f"{r['method']} {(r['prefix'] or '') + r['path']}"
    for mod in p.idx.mods.values():
        if mod.path == "worker/kinds":  # iş tablosu (KINDS = {anahtar: servis metodu})
            for node in (n.value for n in mod.tree.body if isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) and n.value is not None and any(
                    isinstance(t, _host()._am().ast.Name) and t.id == "KINDS" for t in (n.targets if isinstance(n, _host()._am().ast.Assign) else [n.target]))):
                if isinstance(node, _host()._am().ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        if isinstance(k, _host()._am().ast.Constant) and v is not None and any(
                                isinstance(x, _host()._am().ast.Attribute) and x.attr == meth for x in _host()._am().ast.walk(v)):
                            return f"job {k.value}"
    if hits:
        return "TODO\n  # birden çok rota: " + ", ".join(f"{r['method']} {(r['prefix'] or '') + r['path']}" for r in hits)
    return "call" if others else "TODO"

def _test_words(p: _am().Project, tests: dict) -> dict[str, set[str]]:
    """Test adı -> gövdesindeki dizgeler ve öznitelik adları (hata kodu eşlemesi için)."""
    out: dict[str, set[str]] = {}
    files = {h[0] for hits in tests.values() for h in hits}
    for rel in files:
        try:
            tree = _host()._am().ast.parse((p.cfg.project / rel).read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for fn in _host()._am().ast.walk(tree):
            if isinstance(fn, (_host()._am().ast.FunctionDef, _host()._am().ast.AsyncFunctionDef)) and fn.name in tests:
                out.setdefault(fn.name, set()).update(
                    {n.value for n in _host()._am().ast.walk(fn) if isinstance(n, _host()._am().ast.Constant) and isinstance(n.value, str)} |
                    {n.attr for n in _host()._am().ast.walk(fn) if isinstance(n, _host()._am().ast.Attribute)})
    return out

def _code_entries(mod) -> list[tuple[str, str, str | None]]:
    """Modüldeki hata kodları: (ad, değer, tür). İki biçim: düz sabit (NOT_FOUND = "x_not_found", modülde ya da
    adı Code/ErrorCode ile biten sınıfta) ve nesne (TICKET_NOT_FOUND = ErrorCode("ticket_not_found", ErrorKind.NOT_FOUND, ...)).
    Tür, HTTP durumu türe göre tutulan projede durumu bulmak içindir."""
    out: list[tuple[str, str, str | None]] = []

    def take(stmts) -> None:
        for n in stmts:
            t = n.targets[0] if isinstance(n, _host()._am().ast.Assign) and len(n.targets) == 1 else n.target if isinstance(n, _host()._am().ast.AnnAssign) else None
            v = n.value if isinstance(n, (_host()._am().ast.Assign, _host()._am().ast.AnnAssign)) else None
            if not isinstance(t, _host()._am().ast.Name) or v is None:
                continue
            if isinstance(v, _host()._am().ast.Constant) and isinstance(v.value, str):
                out.append((t.id, v.value, None))
            elif isinstance(v, _host()._am().ast.Call) and v.args and isinstance(v.args[0], _host()._am().ast.Constant) and isinstance(v.args[0].value, str):
                kind = v.args[1] if len(v.args) > 1 else next((k.value for k in v.keywords if k.arg == "kind"), None)
                out.append((t.id, v.args[0].value, kind.attr if isinstance(kind, _host()._am().ast.Attribute) else None))

    for n in mod.tree.body:
        if isinstance(n, _host()._am().ast.ClassDef):
            if n.name.endswith("Code"):
                take(n.body)
        else:
            take([n])
    return out

def entry_errors(spec: dict) -> set[str]:
    """Girişin bağımlılığının attığı dalların hata kodları (from: entry; ör. kimlik doğrulamanın 401/403'ü)."""
    return {str(oc["error"]) for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("from") == "entry" and oc.get("error")}

def served_errors(spec: dict) -> list[str]:
    """Servisin atması beklenen hata kodları (from: entry dalı hariç)."""
    return [oc["error"] for oc in (spec.get("outcomes") or {}).values()
            if isinstance(oc, dict) and oc.get("error") and oc.get("from") != "entry"]

def _code_values(idx: _am().Index, feature: str, anywhere: bool = False) -> dict[str, str]:
    """Hata kodu adı -> değeri (ör. not_found -> download_not_found). anywhere: girişin bağımlılığının kodu başka bir
    feature'ın (ör. identity) errors modülünde olabilir; önce akışın feature'ı ve core, sonra öteki feature'lar. Öteki
    feature'larda aynı ad farklı değerle birden çok kez geçerse ad belirsizdir ve alınmaz."""
    out = {}
    for path in (f"features/{feature}/errors", "core/errors"):
        mod = idx.by_path.get(path)
        for name, value, _ in _code_entries(mod) if mod else ():
            out.setdefault(name, value)
    if anywhere:
        seen: dict[str, set[str]] = {}
        for path in sorted(p for p in idx.by_path if _host()._am().re.fullmatch(r"features/[^/]+/errors", p)):
            for name, value, _ in _code_entries(idx.by_path[path]):
                seen.setdefault(name, set()).add(value)
        out.update({n: next(iter(v)) for n, v in seen.items() if n not in out and len(v) == 1})
    return out

def branch_values(idx: _am().Index, feature: str, oc, cache: dict) -> dict[str, str]:
    """Dalın hata kodu adı -> değeri tablosu: from: entry dalının kodu başka feature'da olabilir."""
    key = (feature, isinstance(oc, dict) and oc.get("from") == "entry")
    if key not in cache:
        cache[key] = _code_values(idx, *key)
    return cache[key]

def _guess_test(tests: dict, meth: str, code: str | None, taken: set[str] = frozenset(),
                words: dict | None = None, value: str | None = None) -> tuple[str, str]:
    names = sorted(n for n in tests if f"_{meth}_" in f"{n}_" and n not in taken)
    if not names and words:  # adı metodu söylemiyor: gövdesi metodu çağıran testler
        names = sorted(n for n in tests if n not in taken and meth in words.get(n, set()))
    if code:
        body = [n for n in names if words and ({code, code.lower(), value} - {None}) & words.get(n, set())]
        names = body or [n for n in names if code.lower() in n or code.lower().split("_")[0] in n]
    if len(names) > 1:  # daralt: adı metotla başlayan, sonra gövdesi metodu çağıran
        for narrow in ([n for n in names if n == f"test_{meth}" or n.startswith(f"test_{meth}_")],
                       [n for n in names if words and meth in words.get(n, set())]):
            if len(narrow) == 1:
                return narrow[0], ""
            if narrow:
                names = narrow
    if len(names) == 1:
        return names[0], ""
    return "TODO", ", ".join(names[:4])
