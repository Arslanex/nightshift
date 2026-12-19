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














# ── Koddan gerçek şema ─────────────────────────────────────────────────────────────────────────
ROOT_BASES = {"DeclarativeBase", "DeclarativeBaseNoMeta", "MappedAsDataclass", "AsyncAttrs", "object"}






















# ── nosql: infra/store/collections/<ad>.py (koleksiyon adı dosya adı), tekillik infra/store/indexes.py INDEXES ──────
DOC_SKIP = {"ClassVar", "InitVar"}
DOC_ROOTS = {"BaseModel", "object", "TypedDict", "Generic", "Protocol"}


















SKIP_ARGS = {"ForeignKey", "Identity", "Sequence", "Computed", "FetchedValue"}




# ── Taslak (layout draft --data) ──
RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~"}

def _hostbind():
    import importlib.machinery
    import importlib.util
    import sys
    name = "nightshift_hostbind"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    path = Path(__file__).with_name("hostbind.py")
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


_BIND = _hostbind().attach(__file__, globals(), "nightshift_datamodel", preset=True, writable=True)
_HOST = _BIND.host


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    return _BIND.sub(name)


def _take(name: str, *attrs: str) -> None:
    _BIND.take(name, *attrs)


for _name in ('dmyaml', 'dmsql', 'dmnosql', 'dmdiff',):
    _sub(_name).bind(_HOST)
_take('dmyaml', 'read', 'entities', 'entity_line', 'keys_of', 'owns', 'problems')
_take('dmsql', '_name', '_kw', '_const', '_expr', '_unwrap', '_tablename', '_classes', '_enums', '_base_chain', 'code_tables')
_take('dmnosql', '_ann_names', '_doc_unwrap', '_doc_field', '_index_keys', 'code_collections', '_read_body', '_unread', '_enum', '_field', '_word')
_take('dmdiff', 'draft', 'match', 'diff')
