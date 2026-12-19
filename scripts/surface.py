"""layout sözleşme yüzeyi, lib, paket ve docstring kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re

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


# Bağlantı açan çağrılar (MetaData(), text() gibi bildirimler değil)
CLIENT_CALL = re.compile(r"(Client|Pool|Redis|Session|Connection|Stripe|OpenAI|Anthropic)$|^(create_(async_)?engine|connect|from_url|(async_)?sessionmaker)$")


def _bases(cls: ast.ClassDef) -> set[str]:
    return set().union(*(_ann_names(b) or set() for b in cls.bases)) if cls.bases else set()


def _callables(tree: ast.AST, only_suffix: str | None = None):
    """Açık yüzey: (ad, fonksiyon, parametreler). Sınıf metotları ve (only_suffix yoksa) modül fonksiyonları."""
    for n in getattr(tree, "body", []):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_") and only_suffix is None:
            yield n.name, n, [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]
        if not isinstance(n, ast.ClassDef) or n.name.startswith("_") or (only_suffix and not n.name.endswith(only_suffix)):
            continue
        if any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(n)):
            continue
        for fn in n.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("_"):
                args = [a for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs] if a.arg not in ("self", "cls")]
                yield f"{n.name}.{fn.name}", fn, args


def contract_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    """C2 servis In alır Out döner; C3 şema yalnız In/Out; C4 depo model alır model döner; C5 feature'da port yok;
    C6 modül düzeyinde istemci ve global durum yok. Uyarı: HP tek kullanıcılı yardımcı, SZ büyüyen servis."""
    c = cfg.core.get("contract") or {}
    if not c:
        return [], []
    errors: list[Violation] = []
    warns: list[Violation] = []
    trees: dict[str, ast.AST] = {}
    for rel, text in files.items():
        try:
            trees[rel] = ast.parse(text)
        except SyntaxError:
            pass  # D0 ayrıca bildirir
    enums = {n.name for tr in trees.values() for n in ast.walk(tr) if isinstance(n, ast.ClassDef) and any(x.endswith("Enum") for x in _bases(n))}
    raw, boxes = set(c.get("raw") or []), set(c.get("containers") or [])
    scalars = frozenset(c.get("scalars") or []) | enums
    sch, svc, repo, hlp = (c.get(k) or {} for k in ("schema", "service", "repo", "helpers"))
    ctx = [*(svc.get("context") or []), *((cfg.profile.get("contract") or {}).get("context") or []), *(cfg.manifest.get("context") or [])]
    sdks = {k.split(".")[0] for k in cfg.confine}
    for rel, tree in sorted(trees.items()):
        text = files[rel]
        if rel.startswith(("features/", "infra/")):
            mine = set()
            for n in tree.body:
                if isinstance(n, ast.Import):
                    mine |= {(a.asname or a.name).split(".")[0] for a in n.names if a.name.split(".")[0] in sdks}
                elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in sdks and not n.level:
                    mine |= {a.asname or a.name for a in n.names}
            for n in tree.body:
                val = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) else None
                root = val.func if isinstance(val, ast.Call) else None
                leaf = getattr(root, "attr", getattr(root, "id", ""))
                while isinstance(root, ast.Attribute):
                    root = root.value
                if isinstance(root, ast.Name) and root.id in mine and CLIENT_CALL.search(leaf):
                    errors.append(("C6", rel, f"satır {n.lineno}: modül düzeyinde istemci kuruluyor; süreç ömürlü nesneyi bootstrap kurar, sınıf constructor'dan alır"))
            for n in ast.walk(tree):
                if isinstance(n, ast.Global):
                    errors.append(("C6", rel, f"satır {n.lineno}: global durum; nesneyi bootstrap kurar, constructor'dan verilir"))
                elif isinstance(n, ast.ClassDef) and "SingletonMeta" in _bases(n) | {getattr(k.value, "id", "") for k in n.keywords}:
                    errors.append(("C6", rel, f"{n.name}:{n.lineno} tekil (singleton) kalıbı; nesneyi bootstrap bir kez kurar"))
        if rel.startswith("features/"):
            for n in ast.walk(tree):
                if isinstance(n, ast.ClassDef) and "Protocol" in _bases(n):
                    errors.append(("C5", rel, f"{n.name}:{n.lineno} feature içinde port (Protocol) tanımlanmaz: port motorundur (lib/<ad>/ports.py), "
                                   "feature onu adapters.py'de uygular; feature içinde soyutlama açılmaz"))
        kinds = [k for k, r in (("schema", sch), ("service", svc), ("repo", repo), ("helpers", hlp)) if r and _lay().glob_match(r["glob"], rel)]
        if not kinds:
            continue
        kind = kinds[0]
        if kind == "schema":
            sfx = tuple(sch["suffixes"])
            for n in tree.body:
                if isinstance(n, ast.ClassDef) and not n.name.startswith("_") and not n.name.endswith(sfx) and n.name not in enums:
                    errors.append(("C3", rel, f"{n.name}:{n.lineno} şema sınıfı {' ya da '.join('*' + s for s in sfx)} olmalı (girdi ya da çıktı; ara nesne yok)"))
        elif kind == "service":
            code = svc.get("count") == "code"
            lines = _lay().archmap().code_lines(text, tree) if code else text.count("\n")
            if svc.get("max_lines") and lines > svc["max_lines"]:
                warns.append(("SZ", rel, f"{lines} {'kod satırı' if code else 'satır'} (sınır {svc['max_lines']}): saf kararı lib'e taşı, "
                              "dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma (uyarı)"))
            for name, fn, args in _callables(tree):
                at = f"{name}:{fn.lineno}"
                ret = _ann_names(fn.returns, scalars)
                if ret is None:
                    errors.append(("C2", rel, f"{at} dönüş tipi yazılmamış (servis *Out, düz değer ya da None döner)"))
                else:
                    bad = sorted(n for n in ret if n not in scalars and n not in boxes and not n.endswith("Out"))
                    if bad:
                        errors.append(("C2", rel, f"{at} {', '.join(bad)} dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)"))
                plain = 0
                for a in args:
                    names = _ann_names(a.annotation, scalars)
                    if names is None:
                        errors.append(("C2", rel, f"{at} '{a.arg}' parametresinin tipi yazılmamış"))
                        continue
                    bad = sorted(n for n in names if n not in scalars and n not in boxes and not n.endswith("In")
                                 and not any(_lay().glob_match(g, n) for g in ctx))
                    if bad:
                        errors.append(("C2", rel, f"{at} '{a.arg}': {', '.join(bad)} alıyor: servis girdisi *In nesnesidir (ya da düz kimlik, bağlam)"))
                    elif names <= scalars | boxes:
                        plain += 1
                if fn.args.vararg or fn.args.kwarg:
                    errors.append(("C2", rel, f"{at} *args/**kwargs alıyor: girdi bir *In nesnesinde adlandırılır"))
                if plain > svc.get("max_scalars", 99):
                    errors.append(("C2", rel, f"{at} {plain} düz değer alıyor (en çok {svc['max_scalars']}): bunları bir *In nesnesinde topla"))
        elif kind == "repo":
            for name, fn, args in _callables(tree, repo["class_suffix"]):
                at = f"{name}:{fn.lineno}"
                notes = [_ann_names(fn.returns, scalars), *(_ann_names(a.annotation, scalars) for a in args)]
                if any(n is None for n in notes):
                    errors.append(("C4", rel, f"{at} tipleri eksik (depo imzası tam yazılır: model alır, model döner)"))
                    continue
                bad = sorted(set().union(*notes) & raw)
                if bad or fn.args.kwarg or fn.args.vararg:
                    errors.append(("C4", rel, f"{at} {', '.join(bad) or '**kwargs'} kullanıyor: depo dict değil model alır ve model döner"))
                elif any(fn.name == w or fn.name.startswith(w + "_") for w in repo.get("writes") or []):
                    if len(args) != 1 or not (notes[1] - scalars - boxes):
                        errors.append(("C4", rel, f"{at} yazma metodu tek bir model alır (servis modeli kurar, depo yalnız kaydeder)"))
        elif kind == "helpers":
            pkg = rel.rsplit("/", 1)[0] + "/"
            others = [t for r, t in files.items() if r.startswith(pkg) and r != rel and not r.endswith("__init__.py")]
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
                    users = sum(1 for t in others if re.search(rf"\b{re.escape(n.name)}\b", t))
                    if users < hlp.get("min_users", 2):
                        warns.append(("HP", rel, f"{n.name}: {users} kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)"))
    return errors, warns


def lib_violations(cfg: Cfg, idx) -> tuple[list[Violation], list[Violation]]:
    """lib katmanı: L1–L4, LK, LY, LS, LD, LP, C2L hata; LT tip yolu, SZ boyut uyarı.
    L3 ve LK import_violations içindedir."""
    r = cfg.core.get("lib_rules")
    if not r:
        return [], []
    lm, am = _lay().libmap(), _lay().archmap()
    errors: list[Violation] = []
    warns: list[Violation] = []
    c = cfg.core.get("contract") or {}
    raw = set(c.get("raw") or [])
    scalars = frozenset(c.get("scalars") or [])
    limit = int(r.get("max_lines") or 400)
    for pkg in lm.packages(idx):
        for m in lm._mods(idx, pkg):
            for qual, kind, line in lm.impurities(cfg, m):
                errors.append(("L1", m.rel, f"{qual}:{line} ({kind}): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al "
                               "(gerekçeli istisna: architecture.yaml exceptions)"))
            for top, line in lm.foreign(cfg, m):
                errors.append(("L2", m.rel, f"{top}:{line}: lib'in izin listesinde değil; saf bir paketse architecture.yaml "
                               "lib.external'a gerekçesiyle ekle, değilse kullanımı feature ya da infra'ya taşı"))
            n = am.code_lines(m.text, m.tree)
            if n > limit:
                warns.append(("SZ", m.rel, f"{n} kod satırı (sınır {limit}): konu modülüne ya da aşamaya böl (uyarı)"))
        for rel, target, why in lm.layering(idx, am, pkg):
            errors.append(("L4", rel, f"{target}: {why}"))
        for container, path in lm.cycles(idx, am, pkg):
            first = idx.by_path.get(f"{container}/{path[0]}")
            errors.append(("LY", first.rel if first else container, f"döngü ({container}): {' → '.join(path)}; ortak kısım alta (köke) "
                           "iner, bağımlılık tek yönde olmalı"))
        for rel, fn, line in lm.state_assigns(idx, pkg):
            errors.append(("LS", rel, f"{fn}:{line} motor durumsuzdur; çağrı verisi self alanına yazılmaz, dönüş değerinde taşınır"))
        for rel, msg in lm.degraded_gaps(idx, pkg):
            errors.append(("LD", rel, msg))
        for rel, line in lm.port_swallows(idx, pkg):
            errors.append(("LP", rel, f"satır {line}: motor geniş yakalama asıl portu yutamaz; dar except (port istisnası) "
                           "ve raise, ProgressSink yutması dar istisna"))
        root = idx.by_path.get(pkg)
        for name in (root.all or []) if root else []:
            path, sym = idx.resolve(pkg, name)
            mod = idx.by_path.get(path)
            node = (mod.classes.get(sym) or mod.funcs.get(sym)) if mod and sym else None
            if node is None:
                continue
            fns = [(name, node, [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs])] \
                if not isinstance(node, ast.ClassDef) else [
                    (f"{name}.{f.name}", f, [a for a in [*f.args.posonlyargs, *f.args.args, *f.args.kwonlyargs] if a.arg not in ("self", "cls")])
                    for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")
                    and not any("validator" in ast.unparse(d) or "computed_field" in ast.unparse(d) for d in f.decorator_list)]
            if isinstance(node, ast.ClassDef) and any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(node)):
                continue
            for fname, fn, args in fns:
                bad = []
                for label, ann in [*((a.arg, a.annotation) for a in args), ("dönüş", fn.returns)]:
                    names = _ann_names(ann, scalars, typed_ok=True)
                    if names is None:
                        bad.append(f"{label} tipsiz")
                    elif names & raw:
                        bad.append(f"{label}: {', '.join(sorted(names & raw))}")
                if bad:
                    errors.append(("C2L", mod.rel, f"{fname}:{fn.lineno} açık imza tipli olmalı ({'; '.join(bad)}): lib tipi kullan"))
    for x in lm.crossings(idx, am):
        names = ", ".join(x["names"][:6]) + (" …" if len(x["names"]) > 6 else "")
        if x["kind"] == "interface":
            msg = f"{x['lib']} tipi interface'e ulaşıyor ({names}, {x['via']} üzerinden): dış sözleşme feature'ın *Out'udur (uyarı)"
        elif x["kind"] == "reexport":
            msg = f"{x['lib']} tiplerini yeniden dışa açıyor ({names}): kanonik yol lib'in paket köküdür; kullananlar oradan alır (uyarı)"
        else:
            msg = f"{x['lib']} tipleri {x['via']} üzerinden alınıyor ({names}): kanonik yol from app.{x['lib'].replace('/', '.')} import ... (uyarı)"
        warns.append(("LT", x["rel"], msg))
    return errors, warns


def package_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """Paket __init__.py: ilk satır amaç, __all__ dışa açık yüzey (çapa bunları okur)."""
    rule = cfg.core.get("package_init") or {}
    out: list[Violation] = []
    for rel, text in files.items():
        parts = rel.split("/")
        if len(parts) != 3 or parts[2] != "__init__.py" or parts[0] not in (rule.get("layers") or []):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            out.append(("D0", rel, f"sözdizimi hatası: {exc.msg}"))
            continue
        doc = (ast.get_docstring(tree) or "").strip()
        if rule.get("docstring") and (not doc or doc.startswith("<amaç")):
            out.append(("D1", rel, "paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)"))
        if rule.get("all") and not any(
                isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
                    isinstance(x, ast.Name) and x.id == "__all__" for x in (n.targets if isinstance(n, ast.Assign) else [n.target]))
                for n in tree.body):
            out.append(("D2", rel, "dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)"))
    return out


DOC_MESSAGES = {
    "tirnak": 'docstring üç çift tırnakla yazılır ("""metin""")',
    "tek": 'tek satırlık metnin docstring\'i tek satırda yazılır: """metin"""',
    "cok": 'çok satırlı docstring\'te açan ve kapayan """ kendi satırında olur, metin aralarındaki satırlardadır',
    "bosluk": "modül docstring'i ile ilk ifade (import) arasında tam bir boş satır olur (sınıf ya da fonksiyon başlıyorsa bir ya da iki)",
}


def docstring_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """D3: docstring biçimi. Dosya başına her tür ihlalin ilki bildirilir (satır numarası taban anahtarına girmez)."""
    defs = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    out: list[Violation] = []
    for rel, text in files.items():
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue   # D0 ayrıştırılamayanı bildirir
        lines, first = text.splitlines(), {}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, *defs)):
                continue
            stmt = node.body[0] if node.body else None
            if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)):
                continue
            seg = (ast.get_source_segment(text, stmt) or "").lstrip("rRuU")
            kinds = []
            if not seg.startswith('"""'):
                kinds.append("tirnak")
            elif stmt.lineno != stmt.end_lineno:
                inner = seg[3:-3]
                if "\n" not in inner.strip():
                    kinds.append("tek")
                elif not inner.startswith("\n") or inner.rsplit("\n", 1)[-1].strip():
                    kinds.append("cok")
            if isinstance(node, ast.Module) and len(node.body) > 1:
                blanks = next((i for i, line in enumerate(lines[stmt.end_lineno:]) if line.strip()), 0)
                if blanks not in ((1, 2) if isinstance(node.body[1], defs) else (1,)):
                    kinds.append("bosluk")
            for kind in kinds:
                first.setdefault(kind, stmt.lineno)
        out += [("D3", rel, f"satır {line}: {DOC_MESSAGES[kind]}") for kind, line in first.items()]
    return out


def _ts_doc_blocks(text: str):
    """Satır başındaki /* */ blokları: (başlangıç, bitiş, metin). Satırın ortasındaki blok yorum sayılmaz."""
    i = 0
    while True:
        j = text.find("/*", i)
        if j < 0:
            return
        line_start = text.rfind("\n", 0, j) + 1
        if text[line_start:j].strip():
            i = j + 2
            continue
        k = text.find("*/", j + 2)
        if k < 0:
            return
        end = k + 2
        yield j, end, text[j:end]
        i = end


TS_DOC_MESSAGES = {
    "tirnak": "docstring /** */ ile yazılır (/** metin */)",
    "tek": "tek satırlık metnin docstring'i tek satırda yazılır: /** metin */",
    "cok": "çok satırlı docstring'te açan /** ve kapayan */ kendi satırında olur, metin aralarındaki satırlardadır",
    "bosluk": "modül docstring'i ile ilk ifade arasında tam bir boş satır olur (fonksiyon ya da sınıf başlıyorsa bir ya da iki)",
}
_TS_DECL = re.compile(r"^(export\s+)?(default\s+)?(async\s+)?(function|class)\b")


def ts_docstring_violations(files: dict[str, str]) -> list[Violation]:
    """D3, TypeScript: /** */ biçimi Python docstring kurallarıyla aynıdır. // yorumu docstring değildir.
    Dosya başına her tür ihlalin ilki bildirilir. Eşlemeli yerleşim bu denetimi çağırmaz."""
    out: list[Violation] = []
    for rel, text in files.items():
        if not rel.endswith((".ts", ".tsx")) or rel.endswith(".d.ts"):
            continue
        lines, first = text.splitlines(), {}
        for start, end, seg in _ts_doc_blocks(text):
            line = text.count("\n", 0, start) + 1
            inner = seg[3:-2] if seg.startswith("/**") else seg[2:-2]
            kinds = []
            if not seg.startswith("/**"):
                kinds.append("tirnak")
            elif "\n" not in inner.strip():
                if "\n" in seg:
                    kinds.append("tek")
            elif not seg.startswith("/**\n") or seg.rsplit("\n", 1)[-1].strip() != "*/":
                kinds.append("cok")
            if not text[:start].strip():
                after = lines[text.count("\n", 0, end) + 1:]
                blanks = next((i for i, row in enumerate(after) if row.strip()), 0)
                nxt = next((row.strip() for row in after if row.strip()), "")
                allowed = (1, 2) if _TS_DECL.match(nxt) else (1,)
                if blanks not in allowed and (text[end:].strip() or blanks):
                    kinds.append("bosluk")
            for kind in kinds:
                first.setdefault(kind, line)
        out += [("D3", rel, f"satır {line}: {TS_DOC_MESSAGES[kind]}") for kind, line in first.items()]
    return out

