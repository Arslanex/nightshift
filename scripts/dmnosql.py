"""Veri modeli: belge koleksiyonları.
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
    """datamodel kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dmod():
    if HOST is None:
        raise RuntimeError("bind(datamodel) çağrılmadı")
    return HOST


def _ann_names(ann) -> set[str]:
    """Ek açıklamada geçen adlar; tırnaklı (ileri başvuru) parçalar iç içe de açılır."""
    out, todo = set(), [ann]
    while todo:
        for x in ast.walk(todo.pop()):
            if isinstance(x, ast.Constant) and isinstance(x.value, str):
                inner = _dmod()._expr(x)
                if inner is not None and inner is not x:
                    todo.append(inner)
            elif isinstance(x, (ast.Name, ast.Attribute)):
                out.add(_dmod()._name(x))
    return out

def _doc_unwrap(ann) -> tuple[ast.AST | None, bool, str | None]:
    """Belge alanı ek açıklaması: (tip, null mu, Ref hedefi). Optional/Union[.., None]/| None ve Annotated[X, Ref("c")]."""
    inner, optional, ref = _dmod()._expr(ann), False, None
    for _ in range(4):
        if inner is None:
            return None, False, None
        if isinstance(inner, ast.Subscript) and _dmod()._name(inner.value) == "Annotated" and isinstance(inner.slice, ast.Tuple):
            elts = inner.slice.elts
            mark = next((m for m in elts[1:] if isinstance(m, ast.Call) and _dmod()._name(m.func) == "Ref"), None)
            if mark is not None:
                ref = _dmod()._const(mark.args[0]) if mark.args else None
                if not isinstance(ref, str):
                    return None, False, None
            inner = _dmod()._expr(elts[0])
            continue
        if isinstance(inner, ast.Subscript) and _dmod()._name(inner.value) == "Optional":
            inner, optional = _dmod()._expr(inner.slice), True
            continue
        parts = (list(inner.slice.elts) if isinstance(inner, ast.Subscript) and _dmod()._name(inner.value) == "Union"
                 and isinstance(inner.slice, ast.Tuple) else [inner.left, inner.right]
                 if isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.BitOr) else None)
        if parts is None:
            break
        rest = [x for x in parts if not (isinstance(x, ast.Constant) and x.value is None)]
        if len(rest) == len(parts) or len(rest) != 1:
            return None, False, None
        inner, optional = _dmod()._expr(rest[0]), True
    return inner, optional, ref

def _doc_field(name: str, s: ast.AnnAssign, embedded: set[str], enums: dict) -> tuple[dict, str | None]:
    """Tek belge alanı: (alan, okunamama nedeni)."""
    inner, optional, ref = _doc_unwrap(s.annotation)
    if inner is None:
        return {}, "tip okunamadı"
    call = s.value if isinstance(s.value, ast.Call) else None
    alias = _dmod()._const(_dmod()._kw(call, "alias")) if call is not None and _dmod()._name(call.func) == "Field" else None
    t = _dmod()._name(inner)
    f: dict = {"null": optional, "unique": False}
    if ref is not None:
        f.update(type="ref", to_table=ref, on_delete=None)   # nosql: silinince davranışı uygulamadadır, kıyaslanmaz
    elif name in ("id", "_id") or alias == "_id":
        f.update(type="id", pk=True, null=False)
    elif t == "Literal" and isinstance(inner, ast.Subscript):
        vals = [_dmod()._const(x) for x in (inner.slice.elts if isinstance(inner.slice, ast.Tuple) else [inner.slice])]
        if not all(isinstance(v, str) for v in vals):
            return f, "Literal değerleri metin değil"
        f.update(type="enum", values=sorted(vals))
    elif t in ("list", "List", "dict", "Dict", "set", "Set", "tuple", "Tuple") or t in embedded:
        f["type"] = "json"   # gömülü belge ve liste (başvuru listesi de: data.yaml'da çoklu başvuru yok)
    elif t in ("ObjectId", "PydanticObjectId"):
        f["type"] = "id"
    elif t in _dmod().PY_TYPES:
        f["type"] = _dmod().PY_TYPES[t]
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
                 and any(_dmod()._name(t) == "INDEXES" for t in (s.targets if isinstance(s, ast.Assign) else [s.target]))), None)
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
    index = _dmod()._classes(src)[0]
    enums = _dmod()._enums(src, "value")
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
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and not any(_dmod()._name(b).endswith("Enum") for b in n.bases)]
        used = {n for c in classes for st in c.body if isinstance(st, ast.AnnAssign) for n in _ann_names(st.annotation)}
        bases = {_dmod()._name(b) for c in classes for b in c.bases}   # aynı dosyadaki taban ve mixin belge değildir
        docs = [c for c in classes if c.name not in used and c.name not in bases]
        if any(_dmod()._name(b) == "Document" for c in docs for b in c.bases):
            notes.append(f"{rel}: beanie belge sınıfı (Document, Settings, Indexed, Link) okunmaz: belgeyi dataclass ya da pydantic BaseModel yaz")
            continue
        if len(docs) != 1:
            notes.append(f"{rel}: {'belge sınıfı yok' if not docs else 'birden çok belge sınıfı: ' + ', '.join(c.name for c in docs)}")
            continue
        cls, name = docs[0], path.stem
        embedded = {c.name for c in classes if c is not cls and c.name not in bases}
        rec = {"module": name, "table": name, "file": rel, "fields": {}, "unique": set((uniques or {}).get(name, set())), "partial": False,
               "unique_unread": uniques is None}
        chain, rec["partial"] = _dmod()._base_chain(index, cls, rel, notes, lambda b: b in _dmod().DOC_ROOTS)
        for where, c in chain + [(rel, cls)]:
            for s in c.body:
                if not (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)):
                    continue
                fname = s.target.id
                if fname.startswith("__") or fname == "model_config" or _dmod()._name(_dmod()._expr(s.annotation)) in _dmod().DOC_SKIP:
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
                    if _dmod()._name(c.func) == "UniqueConstraint":
                        cols = [_dmod()._const(a) for a in c.args]
                    elif _dmod()._name(c.func) == "Index" and _dmod()._const(_dmod()._kw(c, "unique")) is True:
                        cols = [_dmod()._const(a) for a in c.args[1:]]
                    else:
                        continue
                    if cols and all(isinstance(x, str) for x in cols):
                        rec["unique"].add(frozenset(cols))
                    else:
                        notes.append(f"{where}:{s.lineno}: {_dmod()._name(c.func)} sütunları metin değil: okunmadı")
            elif isinstance(tgt, ast.Name) and isinstance(s.value, ast.Call) and _dmod()._name(s.value.func) == "Column":
                notes.append(f"{where}:{s.lineno}: {tgt.id}: klasik Column okunmaz (Mapped + mapped_column yaz)")
                _unread(rec, tgt.id, s.value)
            continue
        if not (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)):
            continue
        call = s.value if isinstance(s.value, ast.Call) else None
        if call is not None and _dmod()._name(call.func) in ("relationship", "column_property", "synonym", "association_proxy"):
            continue
        inner, optional = _dmod()._unwrap(s.annotation)
        name = s.target.id
        if inner is None:
            if _dmod()._name(_dmod()._expr(s.annotation)) == "Mapped":
                notes.append(f"{where}:{s.lineno}: {name}: tip okunamadı")
                _unread(rec, name, call)
            continue
        if call is None and _dmod()._name(inner) in ("list", "List", "set", "Set"):
            notes.append(f"{where}:{s.lineno}: {name}: Mapped[{_dmod()._name(inner)}[...]] çağrısız: ilişki mi sütun mu okunamadı")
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
    rec["fields"][name] = {"type": None, "pk": _dmod()._const(_dmod()._kw(call, "primary_key")) is True}
    if _dmod()._const(_dmod()._kw(call, "unique")) is True:
        rec["unique"].add(frozenset([name]))

def _enum(field: dict, inner, call, enums: dict) -> tuple[dict, str | None]:
    e = next((a for a in (call.args if call is not None else []) if isinstance(a, ast.Call) and _dmod()._name(a.func) == "Enum"), None)
    if e is not None and e.args and all(isinstance(_dmod()._const(a), str) for a in e.args):
        field["values"] = sorted(_dmod()._const(a) for a in e.args)   # Enum("a", "b", name=...): değerler doğrudan
        return field, None
    if e is not None and _dmod()._kw(e, "values_callable") is not None:
        return field, "Enum(values_callable=...) değerleri okunmaz"
    cname = _dmod()._name(e.args[0]) if e is not None and e.args else _dmod()._name(inner)
    names = enums.get(cname)
    if names is None:
        return field, f"tip {cname or ast.unparse(inner)} tanınmadı (enum değil ya da projede tek tanımlı değil)"
    field["values"], field["by_name"] = names, True
    return field, None

def _field(inner, optional: bool, call: ast.Call | None) -> tuple[dict, str | None]:
    """Tek sütun: (alan, okunamama nedeni ya da 'enum?')."""
    f: dict = {}
    if call is not None and _dmod()._name(call.func) != "mapped_column":
        return f, f"{_dmod()._name(call.func)}(...) okunmaz (mapped_column yaz)"
    args = call.args if call is not None else []
    pk = _dmod()._const(_dmod()._kw(call, "primary_key")) is True
    fk = next((a for a in args if _dmod()._name(a) == "ForeignKey"), None)
    coltype = next((a for a in args if _dmod()._name(a) and _dmod()._name(a) not in _dmod().SKIP_ARGS), None)
    if fk is not None:
        target = _dmod()._const(fk.args[0]) if fk.args else None
        if not isinstance(target, str):
            return f, "ForeignKey hedefi metin değil"
        parts = target.split(".")
        f["type"], f["to_table"] = "ref", parts[-2] if len(parts) > 1 else parts[0]   # şema.tablo.sütun
        od = _dmod()._const(_dmod()._kw(fk, "ondelete"))
        f["on_delete"] = str(od).lower().replace(" ", "_") if od else "no_action"
    elif pk:
        f["type"] = "id"
    elif coltype is not None:
        if _dmod()._name(coltype) == "Enum":
            f["type"] = "enum"
        elif _dmod()._name(coltype) in _dmod().COL_TYPES:
            f["type"] = _dmod().COL_TYPES[_dmod()._name(coltype)]
        else:
            return f, f"sütun tipi {_dmod()._name(coltype)} tanınmadı"
    elif _dmod()._name(inner) in _dmod().PY_TYPES:
        f["type"] = _dmod().PY_TYPES[_dmod()._name(inner)]
    elif isinstance(inner, (ast.Name, ast.Attribute)) and _dmod()._name(inner)[:1].isupper():
        f["type"] = "enum"   # Mapped[Durum]: proje Enum'u ise çözülür, değilse okunamadı
    else:
        return f, f"tip {ast.unparse(inner)} tanınmadı"
    nullable = _dmod()._const(_dmod()._kw(call, "nullable"))
    f["null"] = nullable if isinstance(nullable, bool) else (optional and not pk)
    f["unique"] = _dmod()._const(_dmod()._kw(call, "unique")) is True
    f["pk"] = pk
    return f, ("enum?" if f["type"] == "enum" else None)

def _word(v) -> str:
    v = str(v)
    plain = re.fullmatch(r"[A-Za-z0-9_.-]+", v) and v.lower() not in _dmod().RESERVED and not re.fullmatch(r"[-+.\d]+", v)
    return v if plain else json.dumps(v, ensure_ascii=False)
