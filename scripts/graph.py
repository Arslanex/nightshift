"""Kod satırı, import grafiği ve servis döngüleri.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast

def _doc_lines(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return out


def code_line_set(text: str, tree: ast.AST | None = None) -> set[int]:
    """Kod satırları: boş satır, yalnız yorum taşıyan satır ve docstring hariç (belgelemek boyutu büyütmez)."""
    if tree is None:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
    docs = _doc_lines(tree) if tree is not None else set()
    return {i for i, line in enumerate(text.splitlines(), 1)
            if line.strip() and not line.lstrip().startswith("#") and i not in docs}


def code_lines(text: str, tree: ast.AST | None = None) -> int:
    return len(code_line_set(text, tree))


def _span(lines: set[int], node) -> int:
    return sum(1 for i in range(node.lineno, (node.end_lineno or node.lineno) + 1) if i in lines)


def _sccs(nodes: list[str], edges: dict[str, set[str]]) -> list[list[str]]:
    """Güçlü bağlı bileşenler (Tarjan); her bileşen sıralı, liste deterministik."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[list[str]] = []
    counter = [0]

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in sorted(edges.get(v, ())):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            out.append(sorted(comp))

    for v in sorted(nodes):
        if v not in index:
            visit(v)
    return sorted(out)


def _cycle_path(comp: list[str], edges: dict[str, set[str]]) -> list[str]:
    """Bileşen içinde ilk düğümden kendine dönen en kısa yol (gösterim için)."""
    start = comp[0]
    inside = set(comp)
    prev: dict[str, str] = {}
    queue = [start]
    seen = {start}
    while queue:
        v = queue.pop(0)
        for w in sorted(edges.get(v, ())):
            if w == start:
                path = [v]
                while path[-1] != start:
                    path.append(prev[path[-1]])
                return list(reversed(path)) + [start]
            if w in inside and w not in seen:
                seen.add(w)
                prev[w] = v
                queue.append(w)
    return comp + [start]


def _type_only(mod: Module) -> set[str]:
    """Yalnız `if TYPE_CHECKING:` altında import edilen yerel adlar: çalışma anında bağımlılık değil (döngü kırmanın olağan yolu)."""
    cache = mod.__dict__.get("_type_only")
    if cache is not None:
        return cache
    typed, real = set(), set()
    def visit(nodes, guarded: bool) -> None:
        for n in nodes:
            if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test):
                visit(n.body, True)
                visit(n.orelse, guarded)
                continue
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                names = {(a.asname or a.name).split(".")[0] if isinstance(n, ast.Import) else (a.asname or a.name) for a in n.names}
                (typed if guarded else real).update(names)
            for field in ("body", "orelse", "finalbody", "handlers"):
                sub = getattr(n, field, None)
                if isinstance(sub, list):
                    visit(sub, guarded)
    visit(mod.tree.body, False)
    mod.__dict__["_type_only"] = typed - real
    return mod.__dict__["_type_only"]


def _internal_edges(idx: Index, mods: list[Module], key) -> dict[str, set[str]]:
    """Modüller arası import kenarları, key(modül yolu) düğüme çevirir (None: düğüm değil). Hem doğrudan import edilen modül
    (çalışma anında yüklenir) hem adın tanımlandığı modül (yeniden dışa aktarım izlenerek) kenar sayılır. Yalnız tip için
    (`TYPE_CHECKING`) yapılan importlar sayılmaz."""
    edges: dict[str, set[str]] = {}
    for m in mods:
        src = key(m.path)
        if src is None:
            continue
        skip = _type_only(m)
        for local, (tpath, tname) in m.imports.items():
            if local in skip:
                continue
            for path in {tpath, idx.resolve(tpath, tname)[0]}:
                dst = key(path)
                if dst is not None and dst != src:
                    edges.setdefault(src, set()).add(dst)
    return edges


def service_cycles(idx: Index, feature: str) -> list[list[str]]:
    """Feature içindeki service.py dosyalarının import grafiğindeki döngüler: her biri gösterim yolu (proje-göreli rel)."""
    root = f"features/{feature}"
    mods = [m for m in idx.mods.values() if m.path.startswith(root + "/") or m.path == root]
    services = {m.path: m.rel for m in mods if m.path.endswith("/service")}
    if len(services) < 2:
        return []
    edges = _internal_edges(idx, [m for m in mods if m.path in services], lambda path: path if path in services else None)
    out = []
    for comp in _sccs(list(services), edges):
        if len(comp) > 1:
            out.append([services[n] for n in _cycle_path(comp, edges)])
    return out

