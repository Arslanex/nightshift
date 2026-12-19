"""Türetilmiş dosyalar: paket kartları.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import re
import hashlib
import sys


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── paket kartları ──────────────────────────────────────────────────────────────────────────────
PKG_DIR = "arch/packages"
CARD_LAYERS = ("infra", "lib", "features")     # okuma sırası: önce alttakiler
HUMAN = ("contracts", "notes")                 # insanın yazdığı: yeniden üretimde korunur
OPS_CAP = 60



def card_path(pkg: str) -> str:
    return f"{PKG_DIR}/{pkg.replace('/', '.')}.yaml"


def packages(p) -> list[str]:
    """Kartı tutulan paketler, okuma sırasıyla: infra, lib, sonra feature'lar (kullanılan, kullanandan önce)."""
    inv = p.cfg.inventory
    return ([f"infra/{n}" for n in inv.get("infra", [])] + [f"lib/{n}" for n in inv.get("lib", [])]
            + [f"features/{n}" for n in reversed(inv.get("features", []))])


def _pkg_mods(p, pkg: str) -> list:
    return sorted((m for k, m in p.idx.by_path.items() if k == pkg or k.startswith(pkg + "/")), key=lambda m: m.rel)


def package_hash(p, pkg: str) -> str:
    """Paketin sınırının özeti: onay açıklamayı değil sınırı onaylar. Genel işlemlerin ve dışa açılan tiplerin imzaları
    (portlar dahil), projedeki diğer paketlere ve dış paketlere bağımlılık adları; feature'da akış dosyaları. Gövde değişikliği kartı
    bayatlatmaz; yeni ya da değişen işlem, yeni bağımlılık bayatlatır."""
    import hashlib
    sigs = p.boundary(pkg)
    deps = sorted(p.graph()[0].get(pkg, set())) + sorted(_externals(p, pkg))
    return hashlib.sha1(json.dumps([sorted(sigs.items()), deps], ensure_ascii=False).encode() + _flow_bytes(p, pkg)).hexdigest()[:12]


def _flow_bytes(p, pkg: str) -> bytes:
    """Feature'ın akış dosyaları: akış niyeti de onayın parçası (akış dosyası değişirse kart bayatlar)."""
    flows = p.cfg.project / "arch" / "flows" / pkg.split('/', 1)[1] if pkg.startswith("features/") else None
    return b"".join(b"flows\0" + f.relative_to(flows).as_posix().replace("/", ".").encode() + b"\0" + f.read_bytes()
                    for f in (sorted(flows.rglob("*.yaml")) if flows and flows.is_dir() else []))


def _legacy_package_hash(p, pkg: str) -> str:
    """0.x özeti (bütün kodun sözdizim ağacı): bununla onaylanmış kart bayat görünmez; yeni onay yeni özeti yazar."""
    import ast
    import hashlib
    h = hashlib.sha1()
    for m in _pkg_mods(p, pkg):
        try:
            tree = ast.parse(m.text)
            for node in ast.walk(tree):
                body = getattr(node, "body", None)
                if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and \
                        isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                    node.body = body[1:] or [ast.Pass()]
            text = ast.dump(tree)
        except SyntaxError:
            text = m.text
        h.update(m.rel.encode() + b"\0" + text.encode() + b"\0")
    h.update(_flow_bytes(p, pkg))
    return h.hexdigest()[:12]


def _stdlib() -> set[str]:
    import sys
    return set(getattr(sys, "stdlib_module_names", ())) | {"__future__", "typing_extensions"}


def _externals(p, pkg: str) -> list[str]:
    std, own = _stdlib(), p.cfg.pkgname
    out = set()
    for m in _pkg_mods(p, pkg):
        for n in ast.walk(m.tree):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else \
                [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
            for name in names:
                top = name.split(".")[0]
                if top not in std and top != own:
                    out.add(top)
    return sorted(out)


LOCKS = ("uv.lock", "poetry.lock", "requirements.txt")
IMPORT_AS = {"yaml": "pyyaml", "jwt": "pyjwt", "PIL": "pillow", "dateutil": "python-dateutil", "dotenv": "python-dotenv",
             "bs4": "beautifulsoup4", "attr": "attrs", "magic": "python-magic", "multipart": "python-multipart",
             "argon2": "argon2-cffi"}


def versions(p) -> dict[str, str]:
    """Kurulu sürümler kilit dosyasından (kaynak kökünden proje köküne ilk bulunan): dağıtım adı -> sürüm.
    Kütüphane API'si model bilgisinden değil bu sürümden okunur."""
    cached = getattr(p, "_versions", None)
    if cached is not None:
        return cached
    out: dict[str, str] = {}
    here = p.cfg.src
    while True:
        for name in LOCKS:
            f = here / name
            if f.exists() and not out:
                text = f.read_text(encoding="utf-8", errors="replace")
                if name == "requirements.txt":
                    pairs = re.findall(r"(?m)^([A-Za-z0-9_.\-]+)\s*==\s*([^\s;#]+)", text)
                else:
                    pairs = re.findall(r'(?m)^name = "([^"]+)"\nversion = "([^"]+)"', text)
                out = {re.sub(r"[_.]+", "-", k).lower(): v for k, v in pairs}
        if out or here == p.cfg.project or here.parent == here:
            break
        here = here.parent
    p._versions = out
    return out


def with_version(p, name: str) -> str:
    v = versions(p).get(re.sub(r"[_.]+", "-", IMPORT_AS.get(name, name)).lower())
    return f"{name} {v}" if v else name


def _raises(fn) -> list[str]:
    out = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Raise) and n.exc is not None:
            exc = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
            name = exc.id if isinstance(exc, ast.Name) else exc.attr if isinstance(exc, ast.Attribute) else None
            code = None
            if isinstance(n.exc, ast.Call) and n.exc.args and isinstance(n.exc.args[0], ast.Attribute):
                code = n.exc.args[0].attr
            label = code or name
            if label and label not in out:
                out.append(label)
    return out


def users_of(p, pkg: str, op: str) -> list[str]:
    """İşlemi adıyla kullanan paket dışı paketler (ada göre, yaklaşık)."""
    short = op.rpartition(".")[2]
    return sorted(k for k, names in _outside_refs(p, pkg).items() if short in names)


def _outside_refs(p, pkg: str) -> dict[str, set[str]]:
    """Paket dışındaki modüller: paketten bir şey import eden her modülün kullandığı adlar -> o modülün paketi."""
    cache = p.__dict__.setdefault("_outside_refs", {})
    if pkg in cache:
        return cache[pkg]
    out: dict[str, set[str]] = {}
    for m in p.idx.mods.values():
        if m.path == pkg or m.path.startswith(pkg + "/"):
            continue
        if not any(t[0] == pkg or t[0].startswith(pkg + "/") for t in m.imports.values()):
            continue
        key = "/".join(m.path.split("/")[:2])
        names = out.setdefault(key, set())
        for n in ast.walk(m.tree):
            if isinstance(n, ast.Name):
                names.add(n.id)
            elif isinstance(n, ast.Attribute):
                names.add(n.attr)
    cache[pkg] = out
    return out


def _flow_calls(p) -> dict[str, list[str]]:
    """İşlem adı (Sınıf.metot ya da fonksiyon) -> adımlarında geçtiği akışlar."""
    cache = p.__dict__.get("_flow_calls")
    if cache is None:
        cache = {}
        for f in p.flows:
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            for st in spec.get("steps") or []:
                for name in str(st.get("call", "")).split(", ") if isinstance(st, dict) else []:
                    if name and f["id"] not in cache.setdefault(name, []):
                        cache[name].append(f["id"])
            svc = str(spec.get("service", ""))
            if svc and f["id"] not in cache.setdefault(svc, []):
                cache[svc].append(f["id"])
        p.__dict__["_flow_calls"] = cache
    return cache


def _kind(p, pkg: str, ports: dict, externals: list[str]) -> str:
    layer = pkg.split("/")[0]
    if layer == "features":
        return "feature"
    if layer == "lib":
        return _af().libmap().kind(p.idx, pkg)
    if ports:
        return "engine"
    if layer == "infra":
        data = any(len(m.path.split("/")) >= 4 and m.path.split("/")[2] in ("repos", "models", "collections") for m in _pkg_mods(p, pkg))
        return "data" if data else "adapter"
    return "pure"


def _ports(p, pkg: str) -> dict[str, list[str]]:
    """Paketin tanımladığı Protocol'ler -> aynı metotları taşıyan dış sınıflar (sağlayan aday)."""
    out = {}
    for m in _pkg_mods(p, pkg):
        for c in m.classes.values():
            if not any(ast.unparse(b).split("[")[0].endswith("Protocol") for b in c.bases):
                continue
            meths = {f.name for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}
            if not meths:
                continue
            prov = sorted(f"{'/'.join(o.path.split('/')[:2])}:{k.name}" for o in p.idx.mods.values()
                          if not (o.path == pkg or o.path.startswith(pkg + "/")) and o.path.split("/")[0] in ("features", "infra", "interface", "worker")
                          for k in o.classes.values()
                          if meths <= {f.name for f in k.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))})
            out[c.name] = prov[:4]
    return out


def load_card(cfg, pkg: str) -> dict:
    """Paket kartı; yoksa, bozuksa ya da eşleme değilse boş."""
    path = cfg.project / card_path(pkg)
    if not path.exists():
        return {}
    try:
        data = cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _flow(v) -> str:
    """Kısa akış biçimi (tek satır YAML): sayı ve true çıplak, ad gerekirse tırnaklı."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_flow_key(k)}: {_flow(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_flow(x) for x in v) + "]"
    return _flow_key(str(v))


def _flow_key(k: str) -> str:
    plain = re.fullmatch(r"[A-Za-z_][\w]*", k) and k.lower() not in ("null", "true", "false", "yes", "no", "on", "off")
    return k if plain else _af().q(k)


def concepts_block(p, am, pkg: str) -> list[str]:
    """Kavram haritası (yalnız feature): koddan; elle yazılmaz, onay (review) bunu kapsamaz."""
    if not pkg.startswith("features/"):
        return []
    cmap = am.concept_map(p.idx, pkg.split("/", 1)[1], am._max_lines(p.cfg))
    if not cmap:
        return []   # alt paketi olmayan (düz) feature: harita yok, kart değişmez
    out = ["concepts:   # koddan (nightshift layout facts). levels: her seviye yalnız alttakileri import eder; lines: kod satırı",
           f"  levels: {_flow(cmap['levels'])}",
           f"  cycles: {_flow(cmap['cycles'])}",
           "  items:"]
    out += [f"    {_flow_key(c)}: {_flow(item)}" for c, item in cmap["items"].items()]
    return out


def lib_block(p, am, pkg: str) -> list[str]:
    """lib bölümü (yalnız lib): yüzey, saflık, aşama/modül haritası, tip dolaşımı. Koddan; onay kapsamaz."""
    if not pkg.startswith("lib/"):
        return []
    lm = _af().libmap()
    surf = {k: v for k, v in lm.surface(p.idx, pkg).items() if v}
    cross = [x for x in lm.crossings(p.idx, am) if x["lib"] == pkg or pkg in x["lib"].split(", ")]
    consumers = sorted({am.pkg_key(m.path) for m in p.idx.mods.values() if not m.path.startswith("lib/") and am.pkg_key(m.path)
                        and any(idx_hit.startswith(pkg + "/") or idx_hit == pkg
                                for idx_hit in (p.idx.resolve(t, n)[0] for t, n in m.imports.values()))})
    out = ["lib:   # koddan (nightshift layout facts). lines: kod satırı; levels: her seviye yalnız alttakileri import eder",
           f"  surface: {_flow(surf)}",
           f"  purity: {_flow(lm.purity(p.idx, pkg))}"]
    for key, val in lm.stage_map(p.idx, am, pkg).items():
        out.append(f"  {key}:")
        out += [f"    {k}: {_flow(v)}" for k, v in val.items()]
    out.append("  types_crossing: " + _flow({
        "consumers": consumers,
        "off_path": sorted({x["via"] for x in cross if x["kind"] == "via"}),
        "reexported_by": sorted({x["via"] for x in cross if x["kind"] == "reexport"}),
        "interface": sorted({x["rel"] for x in cross if x["kind"] == "interface"})}))
    return out


def package_card(p, am, pkg: str) -> str:
    """Bir paketin kartı: amaç, tür, bağımlılıklar, portlar, dışarıdan kullanılan işlemler (girdi, çıktı, hata, etki, kullanan
    akışlar ve paketler, test) ve gözden geçirme durumu. İnsan alanları (contracts, notes, review) korunur."""
    old = load_card(p.cfg, pkg)
    uses, used = p.graph()
    deps = sorted(uses.get(pkg, ()))
    externals = _externals(p, pkg)
    ports = _ports(p, pkg)
    refs = _outside_refs(p, pkg)
    flows = _flow_calls(p)
    files = _af().test_files(p.cfg, am)
    review = old.get("review") if isinstance(old.get("review"), dict) else {}
    state = str(review.get("state") or "bekliyor")
    out = [f"# {pkg}: paket kartı. operations, depends, ports koddan türetilir (nightshift layout facts); contracts ve notes insanındır,",
           "# review onayla yazılır (nightshift layout review). Onaydan sonra sınır (işlem, imza, bağımlılık) değişirse check 'bayat' uyarısı verir.",
           f"package: {pkg}",
           f"kind: {_kind(p, pkg, ports, externals)}",
           f"purpose: {_af().q(p.purpose(pkg) or '')}",
           f"review: {{state: {_af().q(state)}, at: {_af().q(review.get('at') or '')}, hash: {_af().q(review.get('hash') or '')}}}"]
    for key in HUMAN:
        vals = old.get(key) if isinstance(old.get(key), list) else []
        out.append(f"{key}:" if vals else f"{key}: []")
        out += [f"  - {_af().q(v)}" for v in vals]
    out.append("depends: {" + ", ".join(f"{layer}: [{', '.join(d.split('/')[1] for d in deps if d.startswith(layer + '/'))}]"
                                        for layer in ("lib", "infra", "features")) + f", external: [{', '.join(with_version(p, e) for e in externals)}]}}")
    out.append(f"used_by: [{', '.join(sorted(used.get(pkg, ())))}]")
    if pkg.startswith("lib/"):
        lports = _af().libmap().ports(p.idx, pkg)
        out.append("ports:" if lports else "ports: {}")
        for name in sorted(lports):
            out.append(f"  {name}: {_flow(lports[name])}")
    else:
        out.append("ports:" if ports else "ports: {}")
        for name in sorted(ports):
            out.append(f"  {name}: [{', '.join(_af().q(x) for x in ports[name])}]")
    out += concepts_block(p, am, pkg) + lib_block(p, am, pkg)
    ops, types = surface_ops(p, pkg)
    rows = []
    for name, mod, fn, cls in ops:
        short = name.rpartition(".")[2]
        by_pkg = sorted(k for k, names in refs.items() if short in names)   # ada göre (yaklaşık): paketi import eden ve adı kullanan
        by_flow = flows.get(name, [])
        if not by_pkg and not by_flow and pkg.split("/")[0] != "features":
            continue  # paket dışından kullanılmıyor: işlem değil, iç ayrıntı
        ol = am.Outline(p.idx, pkg.split("/")[1] if pkg.startswith("features/") else "")
        ol.walk_function(mod, fn, cls)
        effects = [d for d in ol.deps if not d.startswith(pkg) and d.split(":")[0] != pkg]
        tests = _af().op_tests(files, name)
        rows.append((name, mod, fn, effects, by_pkg, by_flow, tests))
    out.append("operations:" if rows else "operations: {}")
    for name, mod, fn, effects, by_pkg, by_flow, tests in rows[:OPS_CAP]:
        sig = am._sig(fn, True)
        args, _, ret = sig.partition(" -> ")
        parts = [f"in: {_af().q(args[1:-1] if args.endswith(')') else args)}", f"out: {_af().q(ret)}"]
        r = _raises(fn)
        if r:
            parts.append(f"raises: [{', '.join(r)}]")
        if effects:
            parts.append(f"effects: [{', '.join(_af().q(e) for e in effects)}]")
        if by_flow:
            parts.append(f"flows: [{', '.join(by_flow[:6])}{', …' if len(by_flow) > 6 else ''}]")
        if by_pkg:
            parts.append(f"used_by: [{', '.join(by_pkg[:6])}{', …' if len(by_pkg) > 6 else ''}]")
        parts.append("tests: {" + ", ".join(f"{k}: {v}" for k, v in sorted(tests.items())) + "}")
        parts.append(f"code: {_af().q(_af().loc(p, mod.rel) + ':' + str(fn.lineno))}")
        out.append(f"  {_af().q(name)}: {{{', '.join(parts)}}}")
    if len(rows) > OPS_CAP:
        out.append(f"  # +{len(rows) - OPS_CAP} işlem daha: nightshift layout api {pkg}")
    out.append(f"types: [{', '.join(sorted(set(types))[:40])}]")
    return "\n".join(out) + "\n"


def surface_ops(p, pkg: str, every: bool = False) -> tuple[list[tuple], list[str]]:
    """Paketin genel işlemleri (ad, modül, işlev düğümü, sınıf düğümü) ve yalnız alan taşıyan tipleri. Paketin dışa açtığı
    yüzey varsa (__all__) o, yoksa modüllerin `_`'sız sınıf ve işlevleri; `every` ikisinin birleşimi (kapanış: depoya
    yalnız UnitOfWork gibi bir yüzey sınıfından ulaşılsa da). Soyut port (Protocol, ABC, abstractmethod) işlem değildir."""
    ops, types, nodes = [], [], []
    surface = p.surface(pkg)
    if surface:
        for name in surface:
            path, sym = p.idx.resolve(pkg, name)
            target = p.idx.by_path.get(path)
            node = (target.classes.get(sym) or target.funcs.get(sym)) if target and sym else None
            if node is not None:
                nodes.append((target, node))
            else:
                types.append(name)
    if every or not surface:
        seen = {id(n) for _, n in nodes}
        for m in _pkg_mods(p, pkg):
            nodes += [(m, n) for n in [*m.classes.values(), *m.funcs.values()] if not n.name.startswith("_") and id(n) not in seen]
    for mod, node in nodes:
        if isinstance(node, ast.ClassDef):
            meths = [f for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")]
            if not meths or _abstract(node):
                types.append(node.name)
            if _abstract(node):
                continue
            for f in meths:
                ops.append((f"{node.name}.{f.name}", mod, f, node))
        else:
            ops.append((node.name, mod, node, None))
    return ops, types


def _abstract(cls) -> bool:
    return any(_base(b) in ("Protocol", "ABC") for b in cls.bases) or any(
        isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(_base(d) == "abstractmethod" for d in f.decorator_list)
        for f in cls.body)


def _base(b) -> str:   # Protocol, typing.Protocol, Protocol[T]
    b = b.value if isinstance(b, ast.Subscript) else b
    return b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""


def surface_tests(p, am, pkg: str) -> dict[str, tuple[int, str, int, int]]:
    """Kapanış için: paketin bütün genel işlemleri (kartın kullanım süzgeci ve kırpması olmadan) -> (doğrudan test
    işlevi sayısı, gerçek dosya yolu, imzanın ilk ve son satırı)."""
    files = _af().test_files(p.cfg, am)
    owners: dict[str, int] = {}   # yöntem adı -> onu tanımlayan sınıf sayısı (projede)
    for m in p.idx.by_path.values():
        for c in m.classes.values():
            for f in c.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners[f.name] = owners.get(f.name, 0) + 1
    common = {x for t in (dict, list, set, str, bytes) for x in dir(t)}
    amb = lambda name: owners.get(name.rpartition(".")[2], 0) > 1 or name.rpartition(".")[2] in common
    held = _af().attr_types(p)
    return {name: (sum(_af().op_tests(files, name, amb(name), held.get(name.rpartition(".")[0], set())).values()), _af().loc(p, mod.rel), min([fn.lineno, *(d.lineno for d in fn.decorator_list)]),
                   max(fn.lineno, fn.body[0].lineno - 1))
            for name, mod, fn, _ in surface_ops(p, pkg, every=True)[0]}


def review_states(p) -> list[tuple[str, str, str]]:
    """(paket, durum, ayrıntı): bekliyor | onaylandı | bayat (onaydan sonra kod değişti) | kart yok."""
    out = []
    for pkg in packages(p):
        card = load_card(p.cfg, pkg)
        if not card:
            out.append((pkg, "kart yok", ""))
            continue
        rev = card.get("review") if isinstance(card.get("review"), dict) else {}
        state = str(rev.get("state") or "bekliyor")
        stored = str(rev.get("hash") or "")
        if state == "onaylandı" and stored != package_hash(p, pkg) and stored != _legacy_package_hash(p, pkg):
            state = "bayat"   # eski özetle onaylı kart toplu bayatlamaz (pahalı eski özet yalnız gerekirse)
        out.append((pkg, state, str(rev.get("at") or "")))
    return out

