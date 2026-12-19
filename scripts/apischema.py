"""API şema alanları ve kırıcı sözleşme değişiklikleri.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import subprocess

_TYPING_LOWER = {"List": "list", "Dict": "dict", "Set": "set", "FrozenSet": "frozenset", "Tuple": "tuple", "Type": "type"}


def _type_members(node: ast.expr | None) -> list[str]:
    """Tip notunu karşılaştırılabilir biçime çevirir: birleşim üyeleri sıralı liste. Optional[X] = X | None,
    Union[..] = |, typing.List = list, tırnaklı not çözülür, Annotated[T, ..] yalnız T'dir."""
    if node is None:
        return []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return _type_members(ast.parse(node.value, mode="eval").body)
        except SyntaxError:
            return [node.value]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return sorted(set(_type_members(node.left)) | set(_type_members(node.right)))
    if isinstance(node, ast.Subscript):
        head = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", None)
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if head == "Optional":
            return sorted(set(_type_members(args[0])) | {"None"})
        if head == "Union":
            return sorted(set().union(*(_type_members(a) for a in args)))
        if head == "Annotated":
            return _type_members(args[0])
        inner = ", ".join(" | ".join(_type_members(a)) for a in args)
        return [f"{_TYPING_LOWER.get(head, head)}[{inner}]"]
    if isinstance(node, ast.Attribute):
        return [_TYPING_LOWER.get(node.attr, node.attr) if getattr(node.value, "id", "") == "typing" else ast.unparse(node)]
    if isinstance(node, ast.Name):
        return [_TYPING_LOWER.get(node.id, node.id)]
    if isinstance(node, ast.Constant) and node.value is None:
        return ["None"]
    return [ast.unparse(node)]


def _field_call(stmt: ast.AnnAssign) -> ast.Call | None:
    """Alanın Field/field çağrısı: atanan değer ya da Annotated[..] içindeki."""
    is_field = lambda c: isinstance(c, ast.Call) and (getattr(c.func, "id", None) or getattr(c.func, "attr", None)) in ("Field", "field")
    if is_field(stmt.value):
        return stmt.value
    a = stmt.annotation
    if isinstance(a, ast.Subscript) and (getattr(a.value, "id", None) or getattr(a.value, "attr", None)) == "Annotated" \
            and isinstance(a.slice, ast.Tuple):
        return next((x for x in a.slice.elts[1:] if is_field(x)), None)
    return None


def _has_default(stmt: ast.AnnAssign) -> bool:
    """Alanın varsayılanı var mı. pydantic `Field(...)`, `Field()`, `Field(default=...)`, `Field(min_length=1)` zorunludur;
    `Field(<değer>)`, `default=<değer>`, `default_factory=` ve düz atama varsayılandır (Annotated içindeki Field de)."""
    call = _field_call(stmt)
    if call is None:
        return stmt.value is not None
    if stmt.value is not None and stmt.value is not call:
        return True
    ell = lambda x: isinstance(x, ast.Constant) and x.value is Ellipsis
    for k in call.keywords:
        if k.arg == "default":
            return not ell(k.value)
        if k.arg == "default_factory":
            return True
    return bool(call.args) and not ell(call.args[0])


def _wire_name(stmt: ast.AnnAssign, side: str) -> str:
    """Alanın teldeki adı: Out için serialization_alias, In için validation_alias, ikisi için alias; yoksa alan adı."""
    call = _field_call(stmt)
    kws = {k.arg: k.value for k in (call.keywords if call else []) if isinstance(k.value, ast.Constant) and isinstance(k.value.value, str)}
    key = "serialization_alias" if side == "Out" else "validation_alias"
    return (kws.get(key) or kws.get("alias") or ast.Constant(stmt.target.id)).value


def _schema_fields(text: str) -> dict[str, dict[str, tuple[list[str], bool]]]:
    """schema.py: *In/*Out sınıfı -> teldeki alan adı -> (tip üyeleri, varsayılanı var mı). Aynı dosyadaki taban
    sınıfların alanları kalıtılır; ClassVar, model_config ve field(init=False) alan değildir."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}

    def own(cls: ast.ClassDef, side: str, seen: frozenset) -> dict:
        got: dict = {}
        for b in cls.bases:
            name = getattr(b, "id", None)
            if name in classes and name not in seen:
                got.update(own(classes[name], side, seen | {name}))
        for st in cls.body:
            if not (isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)) or st.target.id == "model_config":
                continue
            if "ClassVar" in ast.unparse(st.annotation).split("[")[0]:
                continue
            call = _field_call(st)
            if call is not None and any(k.arg == "init" and isinstance(k.value, ast.Constant) and k.value.value is False
                                        for k in call.keywords):
                continue
            got[_wire_name(st, side)] = (_type_members(st.annotation), _has_default(st))
        return got

    return {name: own(c, "Out" if name.endswith("Out") else "In", frozenset({name}))
            for name, c in classes.items() if name.endswith(("In", "Out"))}


def published(cfg, base: str, schema: str, cls: str) -> bool:
    """Şema sınıfı base'de kendi tanımı dışında kaynakta geçiyor mu (başka dosyada ya da aynı dosyada başka sınıfın alanı
    veya tabanı olarak). Hiçbir yerde geçmeyen sınıf (scaffold'un yer tutucusu, henüz bağlanmamış çıktı) hiçbir yanıtta
    yoktur; değişmesi istemciyi kırmaz (issue #7)."""
    src = cfg.src.relative_to(cfg.project).as_posix()
    hit = subprocess.run(["git", "grep", "-n", "-w", "-F", "-e", cls, base, "--", src], cwd=cfg.project, capture_output=True, text=True)
    if hit.returncode > 1:   # okunamadı: yayınlanmış say
        return True
    own = re.compile(rf"^\s*class\s+{re.escape(cls)}\b")
    for line in hit.stdout.splitlines():
        _, path, rest = line.split(":", 2)
        if path != schema or not own.match(rest.partition(":")[2]):
            return True
    return False


def schema_breaks(old_text: str, new_text: str) -> list[str]:
    """İstemciyi kıran şema değişiklikleri (teldeki adla). Serbest: Out'a alan, In'e varsayılanlı alan eklemek,
    In tipini genişletmek. Kırıcı: Out'tan alan ya da sınıf çıkarmak, Out alan tipini değiştirmek, In'e varsayılansız
    alan eklemek, In'den alan çıkarmak (pydantic fazla alanı sessizce yok sayar: eski istemcinin değeri kaybolur),
    In alanının varsayılanını kaldırmak, In alan tipini daraltmak (yeni sürüm: /v2)."""
    old, new = _schema_fields(old_text), _schema_fields(new_text)
    show = lambda m: " | ".join(m)
    out = []
    for cls, fields in old.items():
        if cls.endswith("Out"):
            if cls not in new:
                out.append(f"{cls} kaldırıldı")
                continue
            for name, (typ, _) in fields.items():
                if name not in new[cls]:
                    out.append(f"{cls}.{name} kaldırıldı")
                elif new[cls][name][0] != typ:
                    out.append(f"{cls}.{name} tipi değişti ({show(typ)} → {show(new[cls][name][0])})")
        elif cls in new:
            out += [f"{cls}.{name} kaldırıldı (eski istemcinin gönderdiği değer sessizce yok sayılır)"
                    for name in fields if name not in new[cls]]
            for name, (typ, dflt) in new[cls].items():
                if name not in fields:
                    if not dflt:
                        out.append(f"{cls}.{name} zorunlu alan eklendi")
                    continue
                if fields[name][1] and not dflt:
                    out.append(f"{cls}.{name} zorunlu oldu (varsayılanı kaldırıldı)")
                if not set(fields[name][0]) <= set(typ):
                    out.append(f"{cls}.{name} tipi daraldı ({show(fields[name][0])} → {show(typ)})")
    return out
