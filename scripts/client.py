"""layout istemci şekli kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import copy

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


def _ann_names(node: ast.AST | None, plain: frozenset = frozenset(), typed_ok: bool = False) -> set[str] | None:
    """Tip notundaki adlar (None = not yok). Literal[...] içi ve düz değerli dict[...] atlanır; tırnaklı not çözülür.
    typed_ok: parametreli dict/Mapping[...] kabın kendisi ham sayılmaz, yalnız içindeki tipler bakılır (C2L)."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return {node.value}
    out: set[str] = set()
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name):
            if n.value.id == "Literal":
                continue
            if n.value.id in ("dict", "Dict", "Mapping") and plain and (_ann_names(n.slice, plain, typed_ok) or set()) <= plain:
                continue  # dict[str, int] gibi sayım/özet: ham veri değil
            if typed_ok and n.value.id in ("dict", "Dict", "Mapping", "Sequence", "list", "tuple", "set", "frozenset", "Iterable"):
                stack.append(n.slice)
                continue  # Mapping[str, MeterRights]: kap tipli, içerik bakılır
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
            continue
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out |= _ann_names(n, plain, typed_ok) or set()
        stack += list(ast.iter_child_nodes(n))
    return out - {"None"}


def _bases(cls: ast.ClassDef) -> set[str]:
    return set().union(*(_ann_names(b) or set() for b in cls.bases)) if cls.bases else set()


PLAIN_ERRORS = {"Exception", "BaseException", "RuntimeError", "ValueError", "OSError", "IOError", "ConnectionError",
                "TimeoutError", "PermissionError"}   # LookupError/KeyError değil: önbellek ıskası arıza sayılmaz
# Veri paketi işareti (içerik): depo, göç ya da işlem birimi taşıyan infra paketinde istemci şekli ve boy bakılmaz, CR
# bakılır. DATA_PKGS ise ad: yalnız scaffold'un türsüz açılışta hangi iskeleti seçeceğini söyler.
DATA_MARKERS = {"repos", "migrations", "engine.py", "uow.py"}
HELPER_MIN_STMTS = 3   # bundan kısa özel yardımcı tekrar sayılmaz


def client_roles(cfg: Cfg) -> dict[str, str]:
    """İstemci paketinin dosya rolleri (core.yaml client_shape.files)."""
    return (cfg.core.get("client_shape") or {}).get("files") or {}


DATA_PKGS = {"store", "database", "db", "storage"}


def is_client(layer: str, kind: str | None, name: str) -> bool:
    """scaffold: açık --kind client ya da türsüz ve veri adı (store, database…) olmayan infra paketi."""
    return layer == "infra" and (kind == "client" or kind is None and name not in DATA_PKGS)


def _helper_key(fn: ast.AST) -> str | None:
    """Özel yardımcının ad bağımsız gövde özeti: parametre ve yerel adlar sıra numarasına çevrilir; self/cls düşer."""
    body = fn.body[1:] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else fn.body
    if sum(isinstance(s, ast.stmt) for b in body for s in ast.walk(b)) < HELPER_MIN_STMTS:
        return None
    if any(isinstance(n, ast.Attribute) and getattr(n.value, "id", None) == "self" for b in body for n in ast.walk(b)):
        return None   # nesnenin istemcisini kullanan metot ağ yapar: core'a taşınamaz
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs if a.arg not in ("self", "cls")]
    local = args + [n.id for b in body for n in ast.walk(b) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    names = {v: f"v{i}" for i, v in enumerate(dict.fromkeys(local))}

    class Rename(ast.NodeTransformer):
        def visit_Name(self, n):
            return ast.Name(id=names.get(n.id, n.id), ctx=n.ctx)

    return f"{len(args)}:" + "".join(ast.dump(Rename().visit(copy.deepcopy(b))) for b in body)


def _runtime_text(tree: ast.Module) -> str:
    """if TYPE_CHECKING blokları çıkarılmış kaynak: yalnız tip için yapılan import çalışma anında yön kurmaz."""
    tree = copy.deepcopy(tree)

    class Drop(ast.NodeTransformer):
        def visit_If(self, n):
            t = n.test
            if getattr(t, "id", None) == "TYPE_CHECKING" or getattr(t, "attr", None) == "TYPE_CHECKING":
                return n.orelse or ast.Pass()
            return self.generic_visit(n)

    return ast.unparse(Drop().visit(tree))


def client_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """İstemci şekli (issue #13, uyarı). Veri paketi (profil şekli ya da depo/model taşıyan paket) ve süreç kurulumu
    dışındaki infra paketi core.yaml client_shape'e uyar: dosya başına tek rol ve paket içi yön (A4; eşlemeli yerleşimde
    bakılmaz), modül boyu (SZ). Sağlayıcı hatası core.errors ailesinden türer, Retry-After core.retry'den okunur (CR).
    Bütün infra'da aynı gövdeli özel yardımcı iki pakette yazılmışsa core'a taşınır (CR)."""
    shape = cfg.core.get("client_shape")
    if not shape:
        return []
    roles, order, limit = client_roles(cfg), list(shape.get("order") or []), int(shape["max_lines"])
    skip = set(cfg.shapes) | set(cfg.core.get("process_setup") or [])
    data = {r.split("/")[1] for r in files if r.startswith("infra/") and r.count("/") >= 2 and r.split("/")[2] in DATA_MARKERS}
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    family = "class ProviderError" in files.get("core/errors.py", "")
    retry_users = {r.split("/")[1] for r, t in files.items() if r.startswith("infra/") and ("core.retry" in t or "core import retry" in t)}
    retry_hint = "" if "core/retry.py" in files else "; projede yok: nightshift layout scaffold infra <ad> yazar ya da şablondan kopyala"
    out: list[Violation] = []
    seen: dict[str, list[tuple[str, str, int]]] = {}
    pkgs: dict[str, set[str]] = {}
    am = _lay().archmap()
    for rel, text in sorted(files.items()):
        parts = rel.split("/")
        if parts[0] != "infra" or len(parts) < 3 or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        pkg = parts[1]
        for fn in ast.walk(tree):   # özel yardımcı (modül fonksiyonu ya da metot): aynı gövde iki pakette
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("_") and not fn.name.startswith("__"):
                key = _helper_key(fn)
                if key:
                    seen.setdefault(key, []).append((pkg, rel, fn.lineno))
        if f"infra/{pkg}" in skip:
            continue
        name = "/".join(parts[2:])
        if pkg not in data:
            pkgs.setdefault(pkg, set()).add(name)
        if name in order and not cfg.mapped and pkg not in data:
            mine = [t for k, t in _lay().py_imports(cfg, rel, _runtime_text(tree)) if k == "int" and
                    (t == f"infra/{pkg}" or t.startswith(f"infra/{pkg}/"))]
            hit = {"__init__.py" if t == f"infra/{pkg}" else _lay().strip_ext(t.split("/")[2]) + ".py" for t in mine}
            later = [f for f in order[order.index(name) + 1:] if f in hit] + (["__init__.py"] if "__init__.py" in hit else [])
            if later:
                out.append(("A4", rel, f"paket içi yön ters: {name} {', '.join(later)} dosyasını import ediyor "
                                       f"(sıra: {' → '.join(order)}; paket kökü client'ı taşır) (uyarı)"))
        n = am.code_lines(text, tree)
        if n > limit and pkg not in data:
            out.append(("SZ", rel, f"{n} kod satırı (sınır {limit}): rolüne göre böl (hatalar errors, tipler types, "
                                   "yanıt çevirme parse, kimlik doğrulama credentials) (uyarı)"))
        if name != "verify.py":   # gelen webhook imza hatası sağlayıcı hatası değildir
            for c in tree.body:
                if isinstance(c, ast.ClassDef) and not c.name.startswith("_") and _bases(c) & PLAIN_ERRORS:
                    hint = "" if family else "; projede yok: standards/backend/template/src/core/errors.py'den ekle"
                    out.append(("CR", rel, f"{c.name}:{c.lineno} sağlayıcı hatası core.errors ailesinden türer (ProviderError, "
                                           f"RateLimited, Unavailable, Rejected, Misconfigured{hint}); feature tek kuralla karar verir (uyarı)"))
        if any(isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.strip().lower() == "retry-after"
               for c in ast.walk(tree)) and pkg not in retry_users:
            out.append(("CR", rel, "Retry-After başlığı geçiyor ama paket core.retry kullanmıyor: retry_after(başlık, "
                                   f"clock.now()) sayı, tarih, negatif ve okunamayan değeri tek yerde çözer{retry_hint} (uyarı)"))
    if not cfg.mapped:
        for pkg, names in sorted(pkgs.items()):
            stray = sorted(f for f in names if f not in roles)
            if stray:
                out.append(("A4", f"infra/{pkg}", f"istemci paketinde şekil dışı dosya: {', '.join(stray)}; izinliler: "
                                                  f"{', '.join(roles)} (docs/backend/infra.md \"İstemci şekli\") (uyarı)"))
            for need in shape.get("required") or []:
                if need not in names:
                    out.append(("A4", f"infra/{pkg}", f"istemci paketinde zorunlu dosya yok: {need} (uyarı)"))
    for group in seen.values():
        if len({p for p, _, _ in group}) > 1:
            (_, rel, line), *rest = group
            out.append(("CR", rel, f"satır {line}: aynı gövdeli özel yardımcı şurada da var: "
                                   f"{', '.join(f'{prefix}/{r}:{ln}' for _, r, ln in rest)}; ortak teknik parçayı core'a taşı "
                                   "(Retry-After için core.retry) (uyarı)"))
    return out

