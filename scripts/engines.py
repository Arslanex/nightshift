#!/usr/bin/env python3
"""Motor haritası: scripts/*.py türü, yükleyen cephe, alınan adlar ve konak hop sayısı.

Harita docs/architecture/engines.md dosyasına yazılır. Elle kopya tutulmaz.
  python3 scripts/engines.py           haritayı basar
  python3 scripts/engines.py --write   belgeyi üretir
  python3 scripts/engines.py --check   belge kodla aynı mı
Yalnız stdlib. Çıkış 0 tamam, 1 sapma ya da eksik ad.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DOC = ROOT / "docs" / "architecture" / "engines.md"
NIGHTSHIFT = ROOT / "bin" / "nightshift"

BODY = {"_take", "_take_engine", "_sub", "_bind_engine", "_engine"}
WHOLE = {"_load", "script_module"}
HOPS = (
    "_host()._lay()",
    "_host()._am()",
    "_lay()",
    "_am()",
    "_ns()",
    "_host()",
    "_gb()",
    "_af()",
    "_pl()",
    "_lm()",
    "_dm()",
)
PATH_LOAD = re.compile(r'["\']scripts["\']\s*/\s*["\']([a-z0-9_]+)\.py["\']')
ENGINE_RET = re.compile(
    r"^def ([A-Za-z_][A-Za-z0-9_]*)\(\):\n(?:    .*\n)*?    return (_bind_engine|_load)\(\"([a-z0-9_]+)\"\)",
    re.M,
)


def sources() -> dict[str, Path]:
    out = {p.name: p for p in sorted(SCRIPTS.glob("*.py"))}
    out["bin/nightshift"] = NIGHTSHIFT
    return out


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def module_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                names |= target_names(t)
        elif isinstance(node, ast.AnnAssign) and node.target is not None:
            names |= target_names(node.target)
    return names


def target_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, (ast.Tuple, ast.List)):
        out: set[str] = set()
        for elt in node.elts:
            out |= target_names(elt)
        return out
    return set()


def const_str(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def engine_aliases(text: str) -> dict[str, str]:
    return {m.group(1): m.group(3) for m in ENGINE_RET.finditer(text)}


def loop_children(tree: ast.Module) -> set[str]:
    kids: set[str] = set()
    for node in tree.body:
        if not isinstance(node, ast.For):
            continue
        names = []
        if isinstance(node.iter, (ast.Tuple, ast.List)):
            names = [const_str(elt) for elt in node.iter.elts]
        for stmt in node.body:
            for call in ast.walk(stmt):
                if isinstance(call, ast.Call) and call_name(call) == "_sub":
                    kids.update(n for n in names if n)
    return kids


def loads_of(path: Path, tree: ast.Module, text: str, known: set[str]) -> tuple[set[str], set[str], list[tuple[str, str, tuple[str, ...]]]]:
    """Gövde yükleri (_take/_sub/_bind_engine) ve bütün dosya yükleri (_load, SourceFileLoader)."""
    body: set[str] = set()
    whole: set[str] = set()
    taken: list[tuple[str, str, tuple[str, ...]]] = []
    aliases = engine_aliases(text)
    body |= loop_children(tree)
    facade = "bin/nightshift" if path.name == "nightshift" else path.name
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = call_name(node)
        if fn in BODY | WHOLE and node.args:
            first = node.args[0]
            name = const_str(first)
            if name is None and isinstance(first, ast.Name):
                name = aliases.get(first.id)
            if name and (name in known or f"{name}.py" in known):
                stem = name[:-3] if name.endswith(".py") else name
                if fn in BODY:
                    body.add(stem)
                else:
                    whole.add(stem)
                if fn in {"_take", "_take_engine"}:
                    attrs = tuple(a for a in (const_str(x) for x in node.args[1:]) if a)
                    taken.append((facade, stem, attrs))
    for match in PATH_LOAD.finditer(text):
        whole.add(match.group(1))
    if path.name == "nightshift":
        whole.update({"layout", "plan"})
    body.discard(path.stem)
    whole.discard(path.stem)
    body.discard("hostbind")
    whole.discard("hostbind")
    return body, whole, taken


def hop_counts(files: dict[str, Path]) -> dict[str, int]:
    counts = {hop: 0 for hop in HOPS}
    for name, path in files.items():
        if name in {"engines.py", "hostbind.py", "bin/nightshift"}:
            continue
        text = path.read_text(encoding="utf-8")
        for hop in HOPS:
            counts[hop] += text.count(hop)
    # iki hop, tek hop sayımına da girer; tek hop net kalsın
    counts["_lay()"] -= counts["_host()._lay()"]
    counts["_am()"] -= counts["_host()._am()"]
    counts["_host()"] -= counts["_host()._lay()"] + counts["_host()._am()"]
    return counts


def inventory() -> dict:
    files = sources()
    known = set(files)
    trees = {name: parse(path) for name, path in files.items()}
    texts = {name: path.read_text(encoding="utf-8") for name, path in files.items()}
    defined = {name: module_names(tree) for name, tree in trees.items()}
    body: dict[str, set[str]] = {}
    whole: dict[str, set[str]] = {}
    taken: list[tuple[str, str, tuple[str, ...]]] = []
    body_by: dict[str, set[str]] = {name: set() for name in files}
    whole_by: dict[str, set[str]] = {name: set() for name in files}
    known_stems = {n[:-3] if n.endswith(".py") else n for n in known} | known

    def as_file(stem: str) -> str | None:
        if stem in files:
            return stem
        if f"{stem}.py" in files:
            return f"{stem}.py"
        return None

    for name, path in files.items():
        raw_body, raw_whole, takes = loads_of(path, trees[name], texts[name], known_stems)
        body[name] = {f for k in raw_body if (f := as_file(k))}
        whole[name] = {f for k in raw_whole if (f := as_file(k))}
        taken.extend(takes)
        for kid in body[name]:
            body_by.setdefault(kid, set()).add(name)
        for kid in whole[name]:
            whole_by.setdefault(kid, set()).add(name)

    def file_of(stem: str) -> str:
        if stem in files:
            return stem
        if f"{stem}.py" in files:
            return f"{stem}.py"
        return stem

    def defines(stem: str, attr: str, seen: set[str] | None = None) -> str | None:
        key = file_of(stem)
        seen = seen or set()
        if key in seen or key not in files:
            return None
        seen.add(key)
        if attr in defined[key]:
            return key
        for child in sorted(body.get(key, ())):
            found = defines(child, attr, seen)
            if found:
                return found
        return None

    names = []
    missing = []
    for facade, child, attrs in taken:
        child_file = file_of(child)
        for attr in attrs:
            where = defines(child_file, attr)
            row = (attr, where or "YOK", child_file, facade if facade != "nightshift" else "bin/nightshift")
            names.append(row)
            if where is None:
                missing.append(f"{facade} ← {child_file} `{attr}`")

    rows = []
    for name, path in files.items():
        if name == "bin/nightshift":
            continue
        text = texts[name]
        tree = trees[name]
        bind = any(isinstance(n, ast.FunctionDef) and n.name == "bind" for n in tree.body)
        take = any(isinstance(n, ast.FunctionDef) and n.name in {"_take", "_take_engine"} for n in tree.body)
        live = "class _LiveHost" in text or ".attach(" in text
        kids = sorted(body[name] | whole[name])
        parents = sorted(body_by.get(name, ()) or whole_by.get(name, ()))
        rows.append({
            "file": name,
            "lines": len(text.splitlines()),
            "bind": bind,
            "take": take,
            "live": live,
            "loads": kids,
            "body": sorted(body[name]),
            "loaded_by": parents,
            "kind": kind_of(name, sorted(body[name]), sorted(body_by.get(name, ())), bind, take, live),
        })
    rows.sort(key=lambda r: r["file"])
    return {
        "rows": rows,
        "names": names,
        "missing": missing,
        "hops": hop_counts({k: v for k, v in files.items() if k != "bin/nightshift"}),
        "nightshift_loads": sorted(body.get("bin/nightshift", ()) | whole.get("bin/nightshift", ())),
    }


def kind_of(name: str, body_kids: list[str], body_parents: list[str], bind: bool, take: bool, live: bool) -> str:
    if name == "engines.py":
        return "envanter"
    if name == "hostbind.py":
        return "bağımsız"
    if body_kids and (bind or body_parents):
        return "iç içe cephe"
    if body_kids or take or live:
        return "üst cephe"
    if body_parents:
        return "extract"
    return "bağımsız"


def render(data: dict) -> str:
    rows = data["rows"]
    kinds: dict[str, list[dict]] = {}
    for row in rows:
        kinds.setdefault(row["kind"], []).append(row)
    hops = data["hops"]
    two = hops["_host()._lay()"] + hops["_host()._am()"]
    lines = [
        "# Motor haritası",
        "",
        "Bu belge `scripts/` altındaki her dosyanın türünü, yükleyen cepheyi ve cepheye alınan adın tanım yerini verir.",
        "Kaynak `scripts/engines.py` tarar; elle satır eklenmez. Güncellemek: `python3 scripts/engines.py --write`.",
        "Denetim: `python3 scripts/engines.py --check`. İç yapı özeti [internals.md](internals.md) belgesindedir.",
        "",
        "Yeni extract bu harita güncellenmeden açılmaz. İz sürmek için önce tanım dosyasına bakılır; cephe komut yüzeyidir.",
        "",
        "## Özet",
        "",
        f"- Script: {len(rows)}",
        f"- Üst cephe: {len(kinds.get('üst cephe', []))}",
        f"- İç içe cephe: {len(kinds.get('iç içe cephe', []))}",
        f"- Extract: {len(kinds.get('extract', []))}",
        f"- Bağımsız: {len(kinds.get('bağımsız', []))}",
        f"- Envanter: {len(kinds.get('envanter', []))}",
        f"- İki hop (`_host()._lay()` + `_host()._am()`): {two}",
        "",
        "## Konak hop",
        "",
        "| Çağrı | Adet |",
        "|---|---|",
    ]
    for hop in HOPS:
        lines.append(f"| `{hop}` | {hops[hop]} |")
    lines += [
        "",
        "## Türler",
        "",
        "| Tür | Anlamı |",
        "|---|---|",
        "| üst cephe | Komut ya da motor yüzeyi; gövde dosyalarını yükler, aynı adları verir |",
        "| iç içe cephe | Bir cephenin extract'i; kendisi de gövde yükler. Çağrı iki hop sürebilir |",
        "| extract | Cephe `_take` / `bind` ile yükler; tanım buradadır |",
        "| bağımsız | Tek dosya motor, koruma ya da araç; cephe bütün olarak yükleyebilir |",
        "| envanter | Bu haritayı üretir |",
        "",
        "## Dosyalar",
        "",
        "| Dosya | Tür | Satır | Yükleyen | Yüklediği |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        parents = ", ".join(f"`{p}`" for p in row["loaded_by"]) or "—"
        kids = ", ".join(f"`{k}`" for k in row["loads"]) or "—"
        lines.append(f"| `{row['file']}` | {row['kind']} | {row['lines']} | {parents} | {kids} |")

    lines += ["", "## Cepheler", ""]
    facades = [r for r in rows if r["kind"] in {"üst cephe", "iç içe cephe"}]
    by_facade: dict[str, list[tuple[str, str, str, str]]] = {}
    for attr, where, child, facade in data["names"]:
        by_facade.setdefault(facade, []).append((attr, where, child, facade))
    for row in facades:
        lines.append(f"### `{row['file']}`")
        lines.append("")
        lines.append(f"Tür: {row['kind']}. Satır: {row['lines']}.")
        if row["loaded_by"]:
            lines.append("Yükleyen: " + ", ".join(f"`{p}`" for p in row["loaded_by"]) + ".")
        if row["loads"]:
            lines.append("Gövde: " + ", ".join(f"`{k}`" for k in row["loads"]) + ".")
        taken = by_facade.get(row["file"], [])
        if taken:
            lines += ["", "| Ad | Tanım | Alındığı dosya |", "|---|---|---|"]
            for attr, where, child, _facade in taken:
                lines.append(f"| `{attr}` | `{where}` | `{child}` |")
        lines.append("")

    ns_taken = by_facade.get("bin/nightshift", [])
    lines += [
        "### `bin/nightshift`",
        "",
        "Komut cephesi. Gövde: " + ", ".join(f"`{k}`" for k in data["nightshift_loads"]) + ".",
        "",
    ]
    if ns_taken:
        lines += ["| Ad | Tanım | Alındığı dosya |", "|---|---|---|"]
        for attr, where, child, _facade in ns_taken:
            lines.append(f"| `{attr}` | `{where}` | `{child}` |")
        lines.append("")

    lines += [
        "## Ad dizini",
        "",
        "Cepheye alınan her ad. Tanım sütunu gövde dosyasıdır; iç içe cephe adı çocuktan almışsa tanım çocuktadır.",
        "",
        "| Ad | Tanım | Cephe |",
        "|---|---|---|",
    ]
    for attr, where, _child, facade in sorted(data["names"], key=lambda r: (r[0], r[3], r[1])):
        lines.append(f"| `{attr}` | `{where}` | `{facade}` |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    data = inventory()
    text = render(data)
    if data["missing"]:
        print("engines: alınan ad tanım dosyasında yok", file=sys.stderr)
        for item in data["missing"]:
            print(f"  {item}", file=sys.stderr)
        return 1
    listed = {row["file"] for row in data["rows"]}
    actual = {p.name for p in SCRIPTS.glob("*.py")}
    if listed != actual:
        print("engines: harita scripts/ ile örtüşmüyor", file=sys.stderr)
        for name in sorted(actual - listed):
            print(f"  eksik {name}", file=sys.stderr)
        for name in sorted(listed - actual):
            print(f"  fazla {name}", file=sys.stderr)
        return 1
    if "--write" in argv:
        DOC.write_text(text, encoding="utf-8")
        print(f"engines: {DOC.relative_to(ROOT)} yazıldı ({len(data['rows'])} script)")
        return 0
    if "--check" in argv:
        if not DOC.exists():
            print(f"engines: {DOC.relative_to(ROOT)} yok", file=sys.stderr)
            return 1
        current = DOC.read_text(encoding="utf-8")
        if current != text:
            print("engines: docs/architecture/engines.md kodla aynı değil; python3 scripts/engines.py --write", file=sys.stderr)
            return 1
        print(f"engines: {len(data['rows'])} script, harita güncel")
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
