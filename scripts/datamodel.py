"""Planlı veri modeli (arch/data.yaml) ve koddaki gerçeğiyle kıyası (layout data-diff, DM).

data.yaml isteğe bağlıdır. Varsa varlık sahipliğinin (eski architecture.yaml owns) tek yeridir. Kıyaslanan bilgi:
tablo, alan, kaba tip, null, unique, ref hedefi, on_delete, enum değerleri. Yalnız beyan: feature (O1 ile denetlenir),
pii. Gerçek şema AST ile, yalnız standardın tek yazım biçiminden okunur: sql'de Mapped + mapped_column, nosql'de
infra/store/collections/<ad>.py belgesi ve indexes.py INDEXES (code_collections; aynı kayıt biçimi, on_delete kodda yok);
okunamayan yer tahmin edilmez, "okunamadı" diye söylenir. Hiçbir şey dosyaya yazılmaz."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

FILE = "arch/data.yaml"
TYPES = ("id", "text", "int", "decimal", "bool", "date", "datetime", "enum", "json", "ref")
ON_DELETE = ("cascade", "restrict", "set_null", "no_action")
ENTITY_KEYS = {"feature", "table", "modules", "fields", "unique"}
FIELD_KEYS = {"type", "null", "unique", "to", "on_delete", "values", "pii"}
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
IMPLICIT = {"tenant_id"}   # kiracı kararından gelir; planda yazılmaz (RLS denetimi bekler)

# Python ek açıklaması ya da sütun tipi -> kaba tip
PY_TYPES = {"str": "text", "int": "int", "float": "decimal", "Decimal": "decimal", "bool": "bool", "date": "date",
            "datetime": "datetime", "UUID": "id", "dict": "json", "list": "json", "Any": "json"}
COL_TYPES = {"String": "text", "Text": "text", "Unicode": "text", "UnicodeText": "text", "VARCHAR": "text", "CHAR": "text",
             "Integer": "int", "BigInteger": "int", "SmallInteger": "int", "Numeric": "decimal", "Float": "decimal",
             "DECIMAL": "decimal", "Boolean": "bool", "Date": "date", "DateTime": "datetime", "TIMESTAMP": "datetime",
             "JSON": "json", "JSONB": "json", "ARRAY": "json", "Uuid": "id", "UUID": "id"}


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """(veri, okuma hatası); dosya yoksa (None, None)."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        text = path.read_text(encoding="utf-8")
        if len(re.findall(r"(?m)^entities\s*:", text)) > 1:   # okuyucu yalnız sonuncuyu görür
            return None, "entities anahtarı birden çok kez yazılmış"
        data = parse(text) or {}
    except (OSError, ValueError) as exc:
        return None, f"okunamadı: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("entities") or {}, dict):
        return None, "kökte 'entities: {<varlık>: {...}}' eşlemesi olmalı"
    return data, None


def entities(data: dict | None) -> dict[str, dict]:
    return {str(k): v for k, v in ((data or {}).get("entities") or {}).items() if isinstance(v, dict)}


def entity_line(spec: dict) -> str:
    """Varlığın planı tek satırda (show --for): alan tip[→hedef on_delete][değerler] null unique pii; unique grupları."""
    fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
    row = []
    for name, f in fields.items():
        f = f if isinstance(f, dict) else {}
        t = str(f.get("type") or "?")
        if t == "ref":
            t += f"→{f.get('to')}" + (f" on_delete {f['on_delete']}" if f.get("on_delete") else "")
        elif t == "enum":
            vals = f.get("values")
            t += f"[{'|'.join(map(str, vals if isinstance(vals, list) else []))}]"
        row.append(f"{name} {t}" + "".join(f" {k}" for k in ("null", "unique", "pii") if f.get(k) is True))
    raw = spec.get("unique")
    groups = [g for g in (raw if isinstance(raw, list) else []) if isinstance(g, list)]
    return ("; ".join(row) or "alan planlanmadı (yalnız sahiplik)") + ("; unique " + ", ".join(f"({', '.join(map(str, g))})" for g in groups) if groups else "")


def keys_of(name: str, spec: dict) -> list[str]:
    """Varlığın sahiplik anahtarları: adı ve modules diğer adları (archmap.dep_key kökleri)."""
    mods = spec.get("modules") or []
    return [name] + [str(m) for m in (mods if isinstance(mods, list) else []) if str(m) != name]


def owns(data: dict) -> dict[str, list[str]]:
    """architecture.yaml owns biçimi: feature -> [anahtar, ...]."""
    out: dict[str, list[str]] = {}
    for name, spec in entities(data).items():
        feat = spec.get("feature")
        if isinstance(feat, str) and feat:
            out.setdefault(feat, []).extend(keys_of(name, spec))
    return out


def problems(data: dict, features: list[str] | None) -> list[str]:
    """data.yaml biçim hataları (DM, hata); features None ise (manifest yok) özellik adı denetlenmez."""
    out: list[str] = []
    extra = sorted(set(data) - {"entities"})
    if extra:
        out.append(f"bilinmeyen kök anahtar: {', '.join(extra)} (yalnız entities)")
    ents = data.get("entities") or {}
    names = set(str(k) for k in ents)
    for name, spec in ents.items():
        name = str(name)
        if not NAME.match(name):
            out.append(f"{name}: varlık adı küçük harf, rakam ve _ olmalı")
        if not isinstance(spec, dict):
            out.append(f"{name}: eşleme olmalı (feature, fields, ...)")
            continue
        bad = sorted(set(spec) - ENTITY_KEYS)
        if bad:
            out.append(f"{name}: bilinmeyen anahtar: {', '.join(bad)} (olanlar: {', '.join(sorted(ENTITY_KEYS))})")
        feat = spec.get("feature")
        if not feat:
            out.append(f"{name}: feature yok (sahip özellik ya da shared)")
        elif feat != "shared" and features is not None and feat not in features:
            out.append(f"{name}: feature '{feat}' envanterde ya da planned'da yok (architecture.yaml planned.features'a ekle)")
        mods = spec.get("modules")
        if mods is not None and (not isinstance(mods, list) or not all(isinstance(m, str) and NAME.match(m) for m in mods)):
            out.append(f"{name}: modules modül adları listesi olmalı ([application_repo, ...])")
        if spec.get("table") is not None and not isinstance(spec.get("table"), str):
            out.append(f"{name}: table metin olmalı")
        fields = spec.get("fields")
        if fields is None:
            continue
        if not isinstance(fields, dict):
            out.append(f"{name}: fields 'alan: {{type: ..}}' eşlemesi olmalı")
            continue
        for fname, f in fields.items():
            where = f"{name}.{fname}"
            if not isinstance(f, dict):
                out.append(f"{where}: {{type: ..}} eşlemesi olmalı")
                continue
            bad = sorted(set(f) - FIELD_KEYS)
            if bad:
                out.append(f"{where}: bilinmeyen anahtar: {', '.join(bad)} (olanlar: {', '.join(sorted(FIELD_KEYS))})")
            t = f.get("type")
            if t not in TYPES:
                out.append(f"{where}: type {t!r} geçersiz (olanlar: {', '.join(TYPES)})")
            for b in ("null", "unique", "pii"):
                if b in f and not isinstance(f[b], bool):
                    out.append(f"{where}: {b} true ya da false olmalı")
            if t == "ref":
                if not isinstance(f.get("to"), str) or f["to"] not in names:
                    out.append(f"{where}: ref hedefi '{f.get('to')}' data.yaml'da varlık değil")
                if "on_delete" in f and f["on_delete"] not in ON_DELETE:
                    out.append(f"{where}: on_delete {f['on_delete']!r} geçersiz (olanlar: {', '.join(ON_DELETE)})")
            else:
                for k in ("to", "on_delete"):
                    if k in f:
                        out.append(f"{where}: {k} yalnız ref alanında")
            if t == "enum":
                vals = f.get("values")
                if not isinstance(vals, list) or not vals:
                    out.append(f"{where}: enum alanı values listesi ister")
            elif "values" in f:
                out.append(f"{where}: values yalnız enum alanında")
        uniq = spec.get("unique")
        if uniq is not None:
            if not isinstance(uniq, list) or not all(isinstance(g, list) and g for g in uniq):
                out.append(f"{name}: unique alan grupları listesi olmalı ([[a, b]])")
            else:
                for g in uniq:
                    miss = [str(x) for x in g if str(x) not in fields and str(x) not in IMPLICIT]   # kiracı kapsamlı unique
                    if miss:
                        out.append(f"{name}: unique içinde fields'ta olmayan alan: {', '.join(miss)}")
    seen: dict[str, str] = {}
    for name, spec in entities(data).items():
        for k in keys_of(name, spec):
            if k in seen and seen[k] != name:
                out.append(f"'{k}' iki varlıkta: {seen[k]} ve {name} (ad ya da modules)")
            seen.setdefault(k, name)
    tables: dict[str, str] = {}
    for name, spec in entities(data).items():   # aynı tabloya iki varlık bağlanmasın
        t = str(spec.get("table") or name)
        if t in tables:
            out.append(f"'{t}' tablosu iki varlıkta: {tables[t]} ve {name} (ad ya da table)")
        tables.setdefault(t, name)
    return out


# ── Koddan gerçek şema ─────────────────────────────────────────────────────────────────────────
ROOT_BASES = {"DeclarativeBase", "DeclarativeBaseNoMeta", "MappedAsDataclass", "AsyncAttrs", "object"}


def _name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Subscript):
        return _name(node.value)
    return ""


def _kw(call: ast.Call | None, key: str):
    for k in (call.keywords if call is not None else []):
        if k.arg == key:
            return k.value
    return None


def _const(node):
    return node.value if isinstance(node, ast.Constant) else None


def _expr(node):
    """Tırnaklı ek açıklama ("str | None") açılır."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return None
    return node


def _unwrap(ann) -> tuple[ast.AST | None, bool]:
    """Mapped[X] içindeki tip ve Optional / Union[.., None] / | None var mı; Mapped değilse (None, False)."""
    ann = _expr(ann)
    if not (isinstance(ann, ast.Subscript) and _name(ann.value) == "Mapped"):
        return None, False
    inner, optional = _expr(ann.slice), False
    while inner is not None:
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Optional":
            inner, optional = _expr(inner.slice), True
            continue
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Union" and isinstance(inner.slice, ast.Tuple):
            parts = list(inner.slice.elts)
        elif isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.BitOr):
            parts = [inner.left, inner.right]
        else:
            break
        rest = [x for x in parts if not (isinstance(x, ast.Constant) and x.value is None)]
        if len(rest) == len(parts) or len(rest) != 1:
            return None, False   # gerçek birleşim: okunmaz
        inner, optional = _expr(rest[0]), True
    return inner, optional


def _tablename(cls: ast.ClassDef):
    """`__tablename__` değeri (metin değilse ''), yoksa None."""
    for s in cls.body:
        if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in s.targets):
            v = _const(s.value)
            return v if isinstance(v, str) else ""
    return None


def _classes(src: Path) -> tuple[dict, list[tuple[str, ast.ClassDef, str]], list[tuple[str, int, str]]]:
    """infra altındaki sınıflar (ad -> [(dosya, sınıf)]; taban ve mixin çözümü), models/ içindeki tablo sınıfları ve
    models/ içinde modül düzeyi X = Table("ad", ...) tabloları ((dosya, satır, ad); okunmaz, söylenir)."""
    index: dict[str, list] = {}
    tables, loose = [], []
    for path in sorted(src.glob("infra/*/**/*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        rel = path.relative_to(src).as_posix()
        for n in tree.body:
            if isinstance(n, ast.ClassDef):
                index.setdefault(n.name, []).append((rel, n))
                tname = _tablename(n) if path.parent.name == "models" else None
                if tname is not None:
                    tables.append((rel, n, tname))
            call = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) and path.parent.name == "models" else None
            if isinstance(call, ast.Call) and _name(call.func).split(".")[-1] == "Table":
                arg = call.args[0] if call.args else None
                loose.append((rel, n.lineno, arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else "?"))
    return index, tables, loose


def _enums(src: Path, by: str) -> dict[str, list[str] | None]:
    """Projedeki Enum sınıfları: ad -> üye adları (by="name"; SQLAlchemy Enum(PyEnum) adı saklar) ya da metin değerleri
    (by="value"; Mongo değeri saklar). Aynı ad iki yerde ya da değer metin değil: None."""
    out: dict[str, list[str] | None] = {}
    for path in sorted(src.rglob("*.py")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text) if "Enum" in text else None
        except (OSError, SyntaxError):
            continue
        for n in ast.walk(tree) if tree else []:
            if isinstance(n, ast.ClassDef) and any(_name(b).endswith("Enum") for b in n.bases):
                members = [st for st in n.body if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)]
                got = [st.targets[0].id if by == "name" else _const(st.value) for st in members]
                ok = all(isinstance(v, str) for v in got) and (bool(got) or by == "name")   # üyesiz değer listesi okunamadı
                out[n.name] = None if n.name in out or not ok else sorted(got)
    return out


def _base_chain(index: dict, cls: ast.ClassDef, rel: str, notes: list[str], skip, why_more=lambda _b, _d: "") -> tuple[list, bool]:
    """Taban ve mixin zinciri (önce en uzak): infra içinde tek tanımlı tabanlar; okunamayan taban (bulunamadı, birden çok
    yerde ya da why_more'un söylediği) not düşer ve kayıt `partial` olur."""
    chain, todo, seen, partial = [], [_name(b) for b in cls.bases], set(), False
    while todo:
        b = todo.pop(0)
        if b in seen or skip(b):
            continue
        seen.add(b)
        defs = index.get(b, [])
        why = "infra içinde bulunamadı" if not defs else "birden çok yerde tanımlı" if len(defs) > 1 else why_more(b, defs[0][1])
        if why:
            partial = True
            notes.append(f"{rel}:{cls.lineno}: {cls.name} tabanı {b} {why}: alanları okunmadı")
            continue
        chain.insert(0, defs[0])
        todo += [_name(x) for x in defs[0][1].bases]
    return chain, partial


def code_tables(src: Path) -> tuple[list[dict], list[str]]:
    """infra/*/models/*.py tabloları ve okunamayan yerler (dosya:satır: neden). Taban ve mixin sınıflarının alanları
    infra içinde tek tanımlıysa okunur; okunamayan tabanı olan tablo `partial` olur (planlı alanın ya da unique'in
    yokluğu söylenmez)."""
    index, found, loose = _classes(src)
    enums = _enums(src, "name")
    tables, notes = [], [f"{rel}:{line}: {name}: Table() ile tanımlı tablo okunmadı (ara tablo: data.yaml'a elle yaz ya da "
                         "Mapped sınıfı olarak tanımla)" for rel, line, name in loose]
    for rel, cls, tname in found:
        if not tname:
            notes.append(f"{rel}:{cls.lineno}: {cls.name}: __tablename__ metin değil")
            continue
        rec = {"module": Path(rel).stem, "table": tname, "file": rel, "fields": {}, "unique": set(), "partial": False}
        chain, rec["partial"] = _base_chain(index, cls, rel, notes,
                                            lambda b: b in ROOT_BASES or (b == "Base" and b not in index),   # tanımsız Base: henüz iskelet
                                            lambda b, d: "kendisi tablo (kalıtımlı tablo okunmaz)" if _tablename(d) is not None
                                            else "tablonun kendi adını taşıyor" if b == cls.name else "")
        for where, c in chain + [(rel, cls)]:
            _read_body(c, where, rec, notes, enums)
        tables.append(rec)
    return tables, notes


# ── nosql: infra/store/collections/<ad>.py (koleksiyon adı dosya adı), tekillik infra/store/indexes.py INDEXES ──────
DOC_SKIP = {"ClassVar", "InitVar"}
DOC_ROOTS = {"BaseModel", "object", "TypedDict", "Generic", "Protocol"}


def _ann_names(ann) -> set[str]:
    """Ek açıklamada geçen adlar; tırnaklı (ileri başvuru) parçalar iç içe de açılır."""
    out, todo = set(), [ann]
    while todo:
        for x in ast.walk(todo.pop()):
            if isinstance(x, ast.Constant) and isinstance(x.value, str):
                inner = _expr(x)
                if inner is not None and inner is not x:
                    todo.append(inner)
            elif isinstance(x, (ast.Name, ast.Attribute)):
                out.add(_name(x))
    return out


def _doc_unwrap(ann) -> tuple[ast.AST | None, bool, str | None]:
    """Belge alanı ek açıklaması: (tip, null mu, Ref hedefi). Optional/Union[.., None]/| None ve Annotated[X, Ref("c")]."""
    inner, optional, ref = _expr(ann), False, None
    for _ in range(4):
        if inner is None:
            return None, False, None
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Annotated" and isinstance(inner.slice, ast.Tuple):
            elts = inner.slice.elts
            mark = next((m for m in elts[1:] if isinstance(m, ast.Call) and _name(m.func) == "Ref"), None)
            if mark is not None:
                ref = _const(mark.args[0]) if mark.args else None
                if not isinstance(ref, str):
                    return None, False, None
            inner = _expr(elts[0])
            continue
        if isinstance(inner, ast.Subscript) and _name(inner.value) == "Optional":
            inner, optional = _expr(inner.slice), True
            continue
        parts = (list(inner.slice.elts) if isinstance(inner, ast.Subscript) and _name(inner.value) == "Union"
                 and isinstance(inner.slice, ast.Tuple) else [inner.left, inner.right]
                 if isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.BitOr) else None)
        if parts is None:
            break
        rest = [x for x in parts if not (isinstance(x, ast.Constant) and x.value is None)]
        if len(rest) == len(parts) or len(rest) != 1:
            return None, False, None
        inner, optional = _expr(rest[0]), True
    return inner, optional, ref


def _doc_field(name: str, s: ast.AnnAssign, embedded: set[str], enums: dict) -> tuple[dict, str | None]:
    """Tek belge alanı: (alan, okunamama nedeni)."""
    inner, optional, ref = _doc_unwrap(s.annotation)
    if inner is None:
        return {}, "tip okunamadı"
    call = s.value if isinstance(s.value, ast.Call) else None
    alias = _const(_kw(call, "alias")) if call is not None and _name(call.func) == "Field" else None
    t = _name(inner)
    f: dict = {"null": optional, "unique": False}
    if ref is not None:
        f.update(type="ref", to_table=ref, on_delete=None)   # nosql: silinince davranışı uygulamadadır, kıyaslanmaz
    elif name in ("id", "_id") or alias == "_id":
        f.update(type="id", pk=True, null=False)
    elif t == "Literal" and isinstance(inner, ast.Subscript):
        vals = [_const(x) for x in (inner.slice.elts if isinstance(inner.slice, ast.Tuple) else [inner.slice])]
        if not all(isinstance(v, str) for v in vals):
            return f, "Literal değerleri metin değil"
        f.update(type="enum", values=sorted(vals))
    elif t in ("list", "List", "dict", "Dict", "set", "Set", "tuple", "Tuple") or t in embedded:
        f["type"] = "json"   # gömülü belge ve liste (başvuru listesi de: data.yaml'da çoklu başvuru yok)
    elif t in ("ObjectId", "PydanticObjectId"):
        f["type"] = "id"
    elif t in PY_TYPES:
        f["type"] = PY_TYPES[t]
    elif t in enums:
        if enums[t] is None:
            return f, f"enum {t} değerleri okunamadı (metin değil ya da projede tek tanımlı değil)"
        f.update(type="enum", values=enums[t])
    else:
        return f, f"tip {ast.unparse(inner)} tanınmadı"
    return f, None


def _index_keys(src: Path, notes: list[str]) -> dict[str, set[frozenset]] | None:
    """indexes.py INDEXES: koleksiyon -> tam unique anahtar grupları (kısmi ve seyrek indeks sayılmaz); literal değilse None."""
    path = src / "infra" / "store" / "indexes.py"
    out: dict[str, set[frozenset]] = {}
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return out
    node = next((s.value for s in tree.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None
                 and any(_name(t) == "INDEXES" for t in (s.targets if isinstance(s, ast.Assign) else [s.target]))), None)
    rel = path.relative_to(src).as_posix()
    if node is None:
        return out
    try:
        reg = ast.literal_eval(node)
    except ValueError:
        notes.append(f"{rel}:{node.lineno}: INDEXES literal değil: tekillik okunmadı")
        return None
    for coll, idxs in (reg.items() if isinstance(reg, dict) else []):
        for ix in idxs if isinstance(idxs, list) else []:
            if not isinstance(ix, dict) or ix.get("unique") is not True:
                continue
            if ix.get("partialFilterExpression") is not None or ix.get("sparse"):
                continue   # kısmi ya da seyrek indeks tam tekillik değildir: tekillik sayılmaz
            keys = [k[0] if isinstance(k, (list, tuple)) and k else k for k in ix.get("keys") or []]
            if keys and all(isinstance(k, str) for k in keys):
                out.setdefault(str(coll), set()).add(frozenset(keys))
            else:
                notes.append(f"{rel}: {coll}: indeks anahtarları okunamadı")
    return out


def code_collections(src: Path) -> tuple[list[dict], list[str]]:
    """infra/store/collections/*.py belgeleri sql okuyucusunun kayıt biçiminde (module=table=dosya adı) ve okunamayanlar."""
    index = _classes(src)[0]
    enums = _enums(src, "value")
    notes: list[str] = []
    uniques = _index_keys(src, notes)
    tables = []
    for path in sorted((src / "infra" / "store" / "collections").glob("*.py")):
        if path.name == "__init__.py":
            continue
        rel = path.relative_to(src).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            notes.append(f"{rel}: ayrıştırılamadı")
            continue
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and not any(_name(b).endswith("Enum") for b in n.bases)]
        used = {n for c in classes for st in c.body if isinstance(st, ast.AnnAssign) for n in _ann_names(st.annotation)}
        bases = {_name(b) for c in classes for b in c.bases}   # aynı dosyadaki taban ve mixin belge değildir
        docs = [c for c in classes if c.name not in used and c.name not in bases]
        if any(_name(b) == "Document" for c in docs for b in c.bases):
            notes.append(f"{rel}: beanie belge sınıfı (Document, Settings, Indexed, Link) okunmaz: belgeyi dataclass ya da pydantic BaseModel yaz")
            continue
        if len(docs) != 1:
            notes.append(f"{rel}: {'belge sınıfı yok' if not docs else 'birden çok belge sınıfı: ' + ', '.join(c.name for c in docs)}")
            continue
        cls, name = docs[0], path.stem
        embedded = {c.name for c in classes if c is not cls and c.name not in bases}
        rec = {"module": name, "table": name, "file": rel, "fields": {}, "unique": set((uniques or {}).get(name, set())), "partial": False,
               "unique_unread": uniques is None}
        chain, rec["partial"] = _base_chain(index, cls, rel, notes, lambda b: b in DOC_ROOTS)
        for where, c in chain + [(rel, cls)]:
            for s in c.body:
                if not (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)):
                    continue
                fname = s.target.id
                if fname.startswith("__") or fname == "model_config" or _name(_expr(s.annotation)) in DOC_SKIP:
                    continue
                field, why = _doc_field(fname, s, embedded, enums)
                if why:
                    notes.append(f"{where}:{s.lineno}: {fname}: {why}")
                    field = {"type": None, "pk": False}
                rec["fields"]["id" if field.get("pk") else fname] = field
        tables.append(rec)
    return tables, notes


def _read_body(cls: ast.ClassDef, where: str, rec: dict, notes: list[str], enums: dict) -> None:
    for s in cls.body:
        if isinstance(s, ast.Assign):
            tgt = s.targets[0] if len(s.targets) == 1 else None
            if isinstance(tgt, ast.Name) and tgt.id == "__table_args__":
                for c in ast.walk(s.value):
                    if not isinstance(c, ast.Call):
                        continue
                    if _name(c.func) == "UniqueConstraint":
                        cols = [_const(a) for a in c.args]
                    elif _name(c.func) == "Index" and _const(_kw(c, "unique")) is True:
                        cols = [_const(a) for a in c.args[1:]]
                    else:
                        continue
                    if cols and all(isinstance(x, str) for x in cols):
                        rec["unique"].add(frozenset(cols))
                    else:
                        notes.append(f"{where}:{s.lineno}: {_name(c.func)} sütunları metin değil: okunmadı")
            elif isinstance(tgt, ast.Name) and isinstance(s.value, ast.Call) and _name(s.value.func) == "Column":
                notes.append(f"{where}:{s.lineno}: {tgt.id}: klasik Column okunmaz (Mapped + mapped_column yaz)")
                _unread(rec, tgt.id, s.value)
            continue
        if not (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)):
            continue
        call = s.value if isinstance(s.value, ast.Call) else None
        if call is not None and _name(call.func) in ("relationship", "column_property", "synonym", "association_proxy"):
            continue
        inner, optional = _unwrap(s.annotation)
        name = s.target.id
        if inner is None:
            if _name(_expr(s.annotation)) == "Mapped":
                notes.append(f"{where}:{s.lineno}: {name}: tip okunamadı")
                _unread(rec, name, call)
            continue
        if call is None and _name(inner) in ("list", "List", "set", "Set"):
            notes.append(f"{where}:{s.lineno}: {name}: Mapped[{_name(inner)}[...]] çağrısız: ilişki mi sütun mu okunamadı")
            continue
        field, why = _field(inner, optional, call)
        if why == "enum?":
            field, why = _enum(field, inner, call, enums)
        if why:
            notes.append(f"{where}:{s.lineno}: {name}: {why}")
            _unread(rec, name, call)
            continue
        if field["unique"]:
            rec["unique"].add(frozenset([name]))
        rec["fields"][name] = field


def _unread(rec: dict, name: str, call) -> None:
    """Okunamayan alan: varlığı ve (yazılmışsa) unique'i sayılır, tipi kıyaslanmaz."""
    rec["fields"][name] = {"type": None, "pk": _const(_kw(call, "primary_key")) is True}
    if _const(_kw(call, "unique")) is True:
        rec["unique"].add(frozenset([name]))


def _enum(field: dict, inner, call, enums: dict) -> tuple[dict, str | None]:
    e = next((a for a in (call.args if call is not None else []) if isinstance(a, ast.Call) and _name(a.func) == "Enum"), None)
    if e is not None and e.args and all(isinstance(_const(a), str) for a in e.args):
        field["values"] = sorted(_const(a) for a in e.args)   # Enum("a", "b", name=...): değerler doğrudan
        return field, None
    if e is not None and _kw(e, "values_callable") is not None:
        return field, "Enum(values_callable=...) değerleri okunmaz"
    cname = _name(e.args[0]) if e is not None and e.args else _name(inner)
    names = enums.get(cname)
    if names is None:
        return field, f"tip {cname or ast.unparse(inner)} tanınmadı (enum değil ya da projede tek tanımlı değil)"
    field["values"], field["by_name"] = names, True
    return field, None


SKIP_ARGS = {"ForeignKey", "Identity", "Sequence", "Computed", "FetchedValue"}


def _field(inner, optional: bool, call: ast.Call | None) -> tuple[dict, str | None]:
    """Tek sütun: (alan, okunamama nedeni ya da 'enum?')."""
    f: dict = {}
    if call is not None and _name(call.func) != "mapped_column":
        return f, f"{_name(call.func)}(...) okunmaz (mapped_column yaz)"
    args = call.args if call is not None else []
    pk = _const(_kw(call, "primary_key")) is True
    fk = next((a for a in args if _name(a) == "ForeignKey"), None)
    coltype = next((a for a in args if _name(a) and _name(a) not in SKIP_ARGS), None)
    if fk is not None:
        target = _const(fk.args[0]) if fk.args else None
        if not isinstance(target, str):
            return f, "ForeignKey hedefi metin değil"
        parts = target.split(".")
        f["type"], f["to_table"] = "ref", parts[-2] if len(parts) > 1 else parts[0]   # şema.tablo.sütun
        od = _const(_kw(fk, "ondelete"))
        f["on_delete"] = str(od).lower().replace(" ", "_") if od else "no_action"
    elif pk:
        f["type"] = "id"
    elif coltype is not None:
        if _name(coltype) == "Enum":
            f["type"] = "enum"
        elif _name(coltype) in COL_TYPES:
            f["type"] = COL_TYPES[_name(coltype)]
        else:
            return f, f"sütun tipi {_name(coltype)} tanınmadı"
    elif _name(inner) in PY_TYPES:
        f["type"] = PY_TYPES[_name(inner)]
    elif isinstance(inner, (ast.Name, ast.Attribute)) and _name(inner)[:1].isupper():
        f["type"] = "enum"   # Mapped[Durum]: proje Enum'u ise çözülür, değilse okunamadı
    else:
        return f, f"tip {ast.unparse(inner)} tanınmadı"
    nullable = _const(_kw(call, "nullable"))
    f["null"] = nullable if isinstance(nullable, bool) else (optional and not pk)
    f["unique"] = _const(_kw(call, "unique")) is True
    f["pk"] = pk
    return f, ("enum?" if f["type"] == "enum" else None)


# ── Taslak (layout draft --data) ──
RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~"}


def _word(v) -> str:
    v = str(v)
    plain = re.fullmatch(r"[A-Za-z0-9_.-]+", v) and v.lower() not in RESERVED and not re.fullmatch(r"[-+.\d]+", v)
    return v if plain else json.dumps(v, ensure_ascii=False)


def draft(tables: list[dict], notes: list[str], data: dict | None, owner: dict[str, str]) -> str:
    """Koddaki tablolardan data.yaml taslağı. Varlık adı model modülüdür (sahiplik anahtarının kökü); var olan
    alansız varlığın adı, sahibi, modules ve table'ı korunur; birincil anahtar ve IMPLICIT alanlar yazılmaz; ref hedefi
    varlık adına çevrilir, modellerde olmayan hedef alansız varlık olarak eklenir; pii türetilmez. owner: anahtar ->
    özellik (manifest owns). Okunamayan alan, taban ve on_delete yorum satırı olur: elle tamamlanınca kıyas eşit çıkar."""
    known = entities(data)
    by_key = {k: n for n, sp in known.items() for k in keys_of(n, sp)}
    # varlık adı: var olan varlık, yoksa modül (sahiplik anahtarı); aynı modülün sonraki tablosu tablo adını alır, o ad
    # bir modülün ya da var olan anahtarın adıysa <modül>_<tablo> (bir anahtar tek varlıkta kalır)
    taken = set(by_key) | {t["module"] for t in tables}
    rows, used = [], set()
    for t in tables:
        hit = next((n for n, sp in known.items() if sp.get("table") == t["table"]), None) or by_key.get(t["module"])
        if hit and hit not in used:
            name = hit
        elif t["module"] not in used and t["module"] not in by_key:
            name = t["module"]
        else:
            name = t["table"] if t["table"] not in taken else f"{t['module']}_{t['table']}"
        taken.add(name)
        used.add(name)
        rows.append((name, t))
    by_table = {t["table"]: n for n, t in rows}
    out = [f"# {FILE} taslağı: koddan çıkarıldı, yazılmadı. Kullanıcıya düz dille göster; onaylananı dosyaya yaz",
           f"# (çıktıyı doğrudan {FILE}'a yönlendirme: kabuk dosyayı önce boşaltır, sahipler kaybolur).",
           "# Birincil anahtar ve tenant_id yazılmaz; pii alanlarını elle işaretle (pii: true).",
           "# Yorumlu satırlar elle tamamlanmazsa layout data-diff onları fark sayar."]
    out += [f"# okunamadı: {n}" for n in notes]
    if not tables:
        out.append("# modellerde tablo bulunamadı (infra/*/models/*.py)")
    out.append("entities:")
    missing: dict[str, str] = {}   # modellerde olmayan ref hedefi -> onu anan varlığın sahibi
    for name, t in rows:
        spec = known.get(name) or {}
        kin = known.get(by_key.get(t["module"], "")) or {}   # aynı modülün var olan varlığı
        feat = spec.get("feature") or owner.get(t["module"]) or owner.get(name) or kin.get("feature") or ""
        out.append(f"  {name}:")
        out.append("    feature: " + (_word(feat) if feat else '""   # sahibi bulunamadı: feature adını yaz'))
        mods = [m for m in (spec.get("modules") or []) if isinstance(m, str)]   # diğer ad yalnız var olan kayıttan
        if mods:
            out.append(f"    modules: [{', '.join(map(_word, mods))}]")
        if t["table"] != name:
            out.append(f"    table: {_word(t['table'])}")
        lines, unread = [], []
        pks = {n for n, f in t["fields"].items() if f.get("pk")} | {"_id"}
        uniq = {g - IMPLICIT for g in t["unique"] if g - IMPLICIT and not g - IMPLICIT <= pks}   # kiracı kapsamlı unique kiracısız yazılır (kıyas da öyle)
        singles = {next(iter(g)) for g in uniq if len(g) == 1}
        for fname, f in t["fields"].items():
            if f.get("pk") or fname in IMPLICIT:
                continue
            if f.get("type") is None:
                unread.append(fname)
                continue
            bits, comments = [f"type: {f['type']}"], []
            if f["type"] == "ref":
                to = by_table.get(f.get("to_table"))
                if to is None:
                    to = f.get("to_table") or "?"
                    missing.setdefault(to, feat)
                    comments.append("hedef tablo modellerde yok: alansız varlık olarak eklendi")
                od = f.get("on_delete") or "no_action"
                if "on_delete" in f and f["on_delete"] is None:
                    comments.append("nosql: silinince davranışı uygulama kuralıdır, on_delete'i seç")
                bits += [f"to: {_word(to)}", f"on_delete: {od if od in ON_DELETE else 'no_action'}"]
                if od not in ON_DELETE:
                    comments.append(f"kodda on_delete {od} desteklenmiyor: kodu {', '.join(ON_DELETE)} değerlerinden birine çevir")
            if f["type"] == "enum" and f.get("values"):
                bits.append("values: [" + ", ".join(map(_word, f["values"])) + "]")
            if f.get("null"):
                bits.append("null: true")
            if f.get("unique") or fname in singles:
                bits.append("unique: true")
            lines.append(f"      {fname}: {{{', '.join(bits)}}}" + (f"   # {'; '.join(comments)}" if comments else ""))
        if lines or unread:
            out.append("    fields:")
            out += lines
            out += [f"      # {x}: tipi okunamadı; koda bakıp elle yaz ({{type: …}})" for x in unread]
        groups = sorted(sorted(g) for g in uniq if len(g) > 1)
        if groups:
            out.append("    unique: [" + ", ".join("[" + ", ".join(map(_word, g)) + "]" for g in groups) + "]")
        if t.get("partial"):
            out.append("    # tabanı okunamadı: alanlar eksik olabilir, koda bakıp tamamla")
    named = used   # satır adları; bare() tekrar yazmaz

    def bare(name: str, feat: str, why: str, spec: dict | None = None) -> None:   # alansız varlık satırı
        if name in named:
            return
        named.add(name)
        extra = ""
        if spec and spec.get("modules"):
            extra += ", modules: [" + ", ".join(map(_word, spec["modules"])) + "]"
        if spec and spec.get("table"):
            extra += f", table: {_word(spec['table'])}"
        shown = _word(feat) if feat else '""'
        out.append(f"  {name}: {{feature: {shown}{extra}}}   # {why}")

    for name, spec in known.items():
        bare(name, str(spec.get("feature") or ""), "kodda tablosu yok", spec)
    for key, feat in owner.items():
        if key not in by_key:
            bare(key, feat, "yalnız sahiplik (tablosu yok)")
    for to, feat in missing.items():
        bare(to, feat, "ref hedefi, modellerde yok: sahibini doğrula")
    return "\n".join(out) + "\n"


# ── Kıyas ──────────────────────────────────────────────────────────────────────────────────────
def match(data: dict, tables: list[dict]) -> tuple[dict[str, dict | None], list[str]]:
    """Varlık -> kod tablosu; eşlenemeyen (birden çok aday) alanlı varlıklar."""
    out, ambiguous = {}, []
    for name, spec in entities(data).items():
        if spec.get("table"):
            hit = [t for t in tables if t["table"] == spec["table"]]
        else:
            keys = set(keys_of(name, spec))
            hit = [t for t in tables if t["module"] in keys]
            if len(hit) > 1:
                hit = [t for t in hit if t["table"] == name] or hit
            if not hit:
                hit = [t for t in tables if t["table"] == name]
        if len(hit) > 1 and spec.get("fields"):
            ambiguous.append(name)
        out[name] = hit[0] if len(hit) == 1 else None
    return out, ambiguous


def diff(data: dict, tables: list[dict], due=None) -> tuple[list[str], list[str]]:
    """(hatalar, uyarılar). Alanı olmayan varlık yalnız sahiplik içindir, kıyasa girmez.
    due(varlık, alan|None) True ise (fazı kapanan varlık ya da alan) kodda olmaması uyarı değil hatadır."""
    errs, warns = [], []
    due = due or (lambda _e, _f: False)
    ents = entities(data)
    found, ambiguous = match(data, tables)
    warns += [f"{n}: birden çok tablo eşleşiyor; varlığa table: yaz" for n in ambiguous]
    by_table = {s.get("table") or n: n for n, s in ents.items()} | {t["table"]: n for n, t in found.items() if t}
    covered = {id(t) for t in found.values() if t}
    keys = {k for n, s in ents.items() if not s.get("table") for k in keys_of(n, s)} | {s["table"] for s in ents.values() if s.get("table")}
    for t in tables:   # table: veren varlık modülünün öteki tablolarını örtmez
        if id(t) not in covered and t["module"] not in keys and t["table"] not in keys:
            errs.append(f"tablo {t['table']} ({t['file']}) kodda var, planda yok: data.yaml'a ekle (kararla) ya da koddan çıkar")
    for name, spec in ents.items():
        fields = spec.get("fields")
        if not isinstance(fields, dict) or not fields:
            continue
        t = found.get(name)
        if t is None:
            if name not in ambiguous:
                (errs if due(name, None) else warns).append(f"{name}: planlı, kodda tablo yok")
            continue
        code = t["fields"]
        for fname, f in fields.items():
            if not isinstance(f, dict):
                continue
            c = code.get(fname)
            where = f"{name}.{fname}"
            if c is None:
                if not t["partial"]:   # tabanı okunamadıysa alan orada olabilir: tahmin yok
                    (errs if due(name, fname) else warns).append(f"{where}: planlı, kodda alan yok ({t['file']})")
                continue
            want, got = f.get("type"), c.get("type")
            if got is None:   # okunamadı (not düşüldü): yalnız varlığı sayılır
                continue
            if want != got:
                errs.append(f"{where}: tip planda {want}, kodda {got}")
                continue
            if bool(f.get("null", False)) != c["null"]:
                errs.append(f"{where}: null planda {bool(f.get('null', False))}, kodda {c['null']}")
            if want == "ref":
                tgt, to = by_table.get(c.get("to_table"), c.get("to_table")), f.get("to")
                to_keys = keys_of(to, ents[to]) if isinstance(ents.get(to), dict) else []
                if tgt != to and not any(x["table"] == c.get("to_table") and x["module"] in to_keys for x in tables):
                    errs.append(f"{where}: ref hedefi planda {f.get('to')}, kodda {tgt}")
                if c.get("on_delete") is not None and f.get("on_delete", "no_action") != c.get("on_delete"):   # nosql: kodda yok
                    errs.append(f"{where}: on_delete planda {f.get('on_delete', 'no_action')}, kodda {c.get('on_delete')}")
            if want == "enum" and "values" in c:
                plan_v, code_v = set(map(str, f.get("values") or [])), set(c["values"])
                if plan_v != code_v:
                    bits = [f"planda fazla: {', '.join(sorted(plan_v - code_v))}" if plan_v - code_v else "",
                            f"kodda fazla: {', '.join(sorted(code_v - plan_v))}" if code_v - plan_v else ""]
                    errs.append(f"{where}: enum değerleri farklı ({'; '.join(b for b in bits if b)})"
                                + (" (kodda üye adları kıyaslanır: SQLAlchemy Enum adı saklar)" if c.get("by_name") else ""))
        planned = {frozenset([n]) for n, f in fields.items() if isinstance(f, dict) and f.get("unique")}
        planned |= {frozenset(map(str, g)) for g in (spec.get("unique") or []) if isinstance(g, list)}
        strip = lambda gs: {g - IMPLICIT for g in gs if g - IMPLICIT}   # kiracı kapsamlı unique planda kiracısız yazılır
        planned = strip(planned)
        pks = {n for n, c in code.items() if c.get("pk")} | {"_id"}   # Mongo kimliği
        for g in sorted(planned ^ {g for g in strip(t["unique"]) if not g <= pks}, key=lambda s: sorted(s)):   # kimlik zaten tekil
            if g in planned and (t["partial"] or t.get("unique_unread")):   # unique okunmayan tabanda ya da kayıtta olabilir
                continue
            side = "planda var, kodda yok" if g in planned else "kodda var, planda yok"
            errs.append(f"{name}: unique ({', '.join(sorted(g))}) {side}")
        for cname, c in code.items():
            if cname not in fields and not c.get("pk") and cname not in IMPLICIT:
                errs.append(f"{name}.{cname}: kodda var, planda yok ({t['file']}): data.yaml'a ekle (kararla) ya da koddan çıkar")
    return errs, warns
