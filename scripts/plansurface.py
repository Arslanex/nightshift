"""Plan yüzeyi: paket tanımı, çağrı ve giriş.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """plan.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _pl():
    if HOST is None:
        raise RuntimeError("bind(plan) çağrılmadı")
    return HOST


def package_defs(ap, pkg: str) -> dict:
    """Paketin modüllerinde üst düzeyde tanımlı sınıf ve işlevler: ad -> düğüm."""
    return {n: node for m in ap.idx.mods.values() if m.path == pkg or m.path.startswith(pkg + "/")
            for n, node in {**m.classes, **m.funcs}.items()}


def defines(found: dict, call: str) -> bool:
    """Akış adımının `Sınıf.metot` çağrısı paketin tanımlarında var mı. Denetlenemeyen her durum var sayılır (yanlış alarm
    üreticiyi durdurur): noktasız çağrı (işlev de kısa metot adı da olabilir), pakette olmayan taban, `__getattr__`."""
    head, _, meth = call.partition(".")
    if not meth or not head.isidentifier():
        return True
    seen: set[str] = set()
    todo = [found.get(head)]
    while todo:
        cls = todo.pop()
        if cls is None and not seen:
            return False   # sınıfın kendisi yok
        if not isinstance(cls, ast.ClassDef) or cls.name in seen:
            return True
        seen.add(cls.name)
        names = {getattr(x, "name", None) for x in ast.walk(cls)} | {   # if/try içindeki tanım ve `get = _get` ataması da
            getattr(tg, "id", None) for x in ast.walk(cls) if isinstance(x, (ast.Assign, ast.AnnAssign))
            for tg in (x.targets if isinstance(x, ast.Assign) else [x.target])}
        if meth in names or "__getattr__" in names:
            return True
        bases = [getattr(b, "id", None) for b in cls.bases if getattr(b, "id", None) != "object"]
        if any(b is None or b not in found for b in bases):
            return True   # pakette olmayan taban (Generic[...], dış sınıf): metot oradan gelebilir
        todo += [found[b] for b in bases]
    return False


def call_names(call: str, found: dict) -> list[str]:
    """Akış adımının (call) kullanan paketten isteyeceği adlar: çağrılan sınıf ya da işlev ve kullananın vermek
    zorunda olduğu parametrelerin bu paketteki tipleri (In şemaları). Kısa metot adı (call: add) ad istemez."""
    head, _, meth = call.split(",")[0].strip().partition(".")
    is_method = any(isinstance(c, ast.ClassDef) and any(getattr(x, "name", None) == head for x in c.body) for c in found.values())
    if not head.isidentifier() or (not meth and head not in found and is_method):
        return []
    node = found.get(head)
    if isinstance(node, ast.ClassDef):
        node = next((n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == meth), None)
    names = [head]
    if node is not None:
        pos = [*node.args.posonlyargs, *node.args.args]
        required = pos[:len(pos) - len(node.args.defaults)] + [a for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is None]
        for a in (x.annotation for x in required if x.annotation):
            if isinstance(a, ast.Constant) and isinstance(a.value, str):   # ileri başvuru: "MediaIn"
                try:
                    a = ast.parse(a.value, mode="eval")
                except SyntaxError:
                    continue
            names += [x.id for x in ast.walk(a) if isinstance(x, ast.Name) and x.id in found and not x.id.startswith("_")]
    return list(dict.fromkeys(names))


KIND_SURFACE = {
    "webhook": "interface/webhooks",
    "ws": "interface/realtime",
    "tool": "interface/mcp",
    "event": "interface/events",
    "cli": "interface/cli",
    "job": "worker",
    "schedule": "worker",
}
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


def flow_surface(entry: str) -> str | None:
    """Akış girişinin yüzey paketi. `call` yüzey açmaz. Tanınmayan giriş None döner."""
    entry = str(entry or "").strip()
    if not entry or entry == "call" or entry.startswith("call "):
        return None
    kind, _, rest = entry.partition(" ")
    if kind in HTTP_METHODS:
        path = rest.split("?", 1)[0]
        return "interface/admin" if path == "/admin" or path.startswith("/admin/") else "interface/api"
    return KIND_SURFACE.get(kind)


def entry_packages(ap, entry: str) -> list[str]:
    """Akış girişinin yazıldığı, projede var olan paketler (interface/api, worker ...); call girişi paket dışına çıkmaz."""
    kind = ap.entry_kind(str(entry))
    if kind in ("job", "schedule"):
        return ["worker"]
    return [d for d, u in (ap.cfg.units or {}).items() if u.get("kind") == kind
            and d.partition("/")[2] in (ap.cfg.inventory.get(d.partition("/")[0]) or [])]

