"""features/**/schema.py içindeki *In/*Out sınıflarından OpenAPI 3 bileşenleri.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast

_OAS_TYPE = {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}


def _oas_prop(members: list[str]) -> dict:
    """Python tip üyelerini OpenAPI 3 özelliğine çevirir. Onay hâlâ *In/*Out alan karşılaştırmasındadır."""
    nullable = "None" in members
    rest = [m for m in members if m != "None"]
    if len(rest) == 1 and rest[0].startswith("list[") and rest[0].endswith("]"):
        prop = {"type": "array", "items": _oas_prop([rest[0][5:-1]])}
    elif len(rest) == 1 and rest[0] in _OAS_TYPE:
        prop = {"type": _OAS_TYPE[rest[0]]}
    elif len(rest) == 1:
        prop = {"$ref": f"#/components/schemas/{rest[0]}"}
    elif len(rest) > 1:
        prop = {"oneOf": [_oas_prop([m]) for m in rest]}
    else:
        prop = {}
    if nullable:
        prop["nullable"] = True
    return prop


def derive_openapi(files: dict[str, str], archmap, contract_bind) -> dict:
    """features/**/schema.py içindeki *In/*Out sınıflarından OpenAPI bileşenleri. Alan satırındaki `# contract:` kimliği
    `x-contract` olur (CT ile aynı kimlik). paths boştur: uçlar çatının işidir. Kırıcı değişiklik `schema_breaks` ile onaylanır."""
    schemas: dict[str, dict] = {}
    for rel, text in sorted(files.items()):
        if not rel.endswith("schema.py") or "/features/" not in f"/{rel}":
            continue
        fields = archmap._schema_fields(text)
        lines = text.splitlines()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef) or node.name not in fields:
                continue
            props: dict[str, dict] = {}
            required: list[str] = []
            side = "Out" if node.name.endswith("Out") else "In"
            for st in node.body:
                if not (isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)):
                    continue
                wire = archmap._wire_name(st, side)
                if wire not in fields[node.name]:
                    continue
                members, has_default = fields[node.name][wire]
                prop = _oas_prop(members)
                line = lines[st.lineno - 1] if 0 < st.lineno <= len(lines) else ""
                bound = contract_bind.search(line)
                if bound:
                    prop["x-contract"] = bound.group(1)
                props[wire] = prop
                if not has_default:
                    required.append(wire)
            schema = {"type": "object", "properties": props}
            if required:
                schema["required"] = required
            schemas[node.name] = schema
    return {"openapi": "3.0.3", "info": {"title": "api", "version": "0"}, "paths": {},
            "components": {"schemas": schemas}}
