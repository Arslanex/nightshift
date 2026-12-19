"""Türetilmiş dosyalar: akış gözden geçirmesi.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import re
import hashlib
import copy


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


# ── akış gözden geçirmeleri (/nightshift:health) ─────────────────────────────────────────────────────
REVIEWS = "arch/reviews.yaml"
FLOW_STATES = ("doğru", "yanlış", "bilmiyorum")


HASH_SKIP = {"test", "note"}   # 0.6.1 öncesi özet: dal testi ve not çıkarılırdı (eski kayıtlar bununla karşılaştırılır)
# İnsan dilindeki açıklama alanları: yeri belli, davranış değildir; değişmesi gözden geçirmeyi bayatlatmaz.
DESCRIBE = {"flow": ("summary",), "step": ("do", "note"), "outcome": ("summary", "test")}


def _behaviour_legacy(spec):
    if isinstance(spec, dict):
        return {k: _behaviour_legacy(v) for k, v in spec.items() if k not in HASH_SKIP}
    if isinstance(spec, list):
        return [_behaviour_legacy(v) for v in spec]
    return spec


def _behaviour(spec):
    """Akış tanımının davranışı belirleyen kısmı: açıklamalar (summary, adım do/note) ve dal test bağları çıkar
    (audit --write-tests ve /nightshift:describe bayatlatmaz). Yalnız kendi yerlerindeki alanlar çıkar: 'summary' adlı bir dal kalır."""
    if not isinstance(spec, dict):
        return spec
    out = {k: v for k, v in spec.items() if k not in DESCRIBE["flow"]}
    if isinstance(out.get("steps"), list):
        out["steps"] = [{k: v for k, v in s.items() if k not in DESCRIBE["step"]} if isinstance(s, dict) else s
                        for s in out["steps"]]
    if isinstance(out.get("outcomes"), dict):
        out["outcomes"] = {n: ({k: v for k, v in oc.items() if k not in DESCRIBE["outcome"]} if isinstance(oc, dict) else oc)
                           for n, oc in out["outcomes"].items()}
    return out


def change_kind(old, new) -> str:
    """Akış tanımındaki değişikliğin türü: 'describe' (yalnız açıklama), 'sync' (yalnız adımlar koda eşitlendi: giriş,
    servis, dallar, hata kodları, testler ve paketler aynı; adımlar eski kodları yine atar, yeni kod dalda zaten bildirilmiş)
    ya da 'intent'."""
    if described_only(old, new):
        return "describe"
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return "intent"
    rest = lambda d: {k: v for k, v in _behaviour(d).items() if k != "steps"}
    if json.dumps(rest(old), sort_keys=True, default=str) != json.dumps(rest(new), sort_keys=True, default=str):
        return "intent"
    steps = lambda d: [x for x in d.get("steps") or [] if isinstance(x, dict)]
    pkgs = lambda d: sorted({str(x.get("uses", "")).split(":")[0] for x in steps(d) if x.get("uses")})
    codes = lambda d: {str(x["raises"]) for x in steps(d) if x.get("raises")}
    outs = new.get("outcomes")
    declared = {str(oc["error"]) for oc in (outs.values() if isinstance(outs, dict) else ()) if isinstance(oc, dict) and oc.get("error")}
    kept = codes(old) <= codes(new)                      # atılan kodu kaldırmak niyettir
    added = codes(new) - codes(old)                      # dalın zaten bildirdiği kodu atan adım eşitlemedir
    return "sync" if pkgs(old) == pkgs(new) and kept and added <= declared else "intent"


UNBOUND = ("", "eksik", "TODO", "None")


def _bound(oc) -> str:
    """Dalın test bağı; boş, 'eksik' ve 'TODO' bağsız sayılır."""
    t = str(oc.get("test") or "").strip() if isinstance(oc, dict) else ""
    return "" if t in UNBOUND else t


def rebound_tests(old, new) -> list[str]:
    """Dolu test bağı değişen ya da boşaltılan dallar. Boş bağı doldurmak (dalı teste bağlamak) açıklamadır; var olan bağı
    başka teste çevirmek dalın kanıtını değiştirir ve onay ister."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return []
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    out = []
    for name, oc in (was.items() if isinstance(was, dict) else []):
        after = now.get(name) if isinstance(now, dict) else None
        if _bound(oc) and isinstance(after, dict) and _bound(after) != _bound(oc):
            out.append(f"{name}: {_bound(oc)} → {_bound(after) or 'boş'}")
    return out


def tests_only(old, new) -> bool:
    """Tek fark dalların test bağları mı: eski tanımda her dalın test değeri yenisiyle değiştirilince iki tanım aynı."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    if not (isinstance(was, dict) and isinstance(now, dict)) or set(was) != set(now):
        return False
    patched = json.loads(json.dumps(old, default=str))
    for k, oc in now.items():
        if isinstance(oc, dict) and isinstance(patched["outcomes"].get(k), dict):
            if "test" in oc:
                patched["outcomes"][k]["test"] = oc["test"]
            else:
                patched["outcomes"][k].pop("test", None)
    return json.dumps(patched, sort_keys=True, default=str) == json.dumps(json.loads(json.dumps(new, default=str)), sort_keys=True)


def bound_only(old, new) -> bool:
    """Tek fark bağsız dalların teste bağlanması mı (test görevinin olağan işi): eski tanımda bağsız dalların test
    değeri yenisiyle değiştirilince iki tanım aynı oluyor ve en az bir dal bağlandı."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    if not (isinstance(was, dict) and isinstance(now, dict)) or set(was) != set(now):
        return False
    filled = {k for k, oc in was.items() if isinstance(oc, dict) and not _bound(oc) and _bound(now.get(k))}
    if not filled:
        return False
    patched = json.loads(json.dumps(old, default=str))
    for k in filled:
        patched["outcomes"][k]["test"] = now[k]["test"]
    return json.dumps(patched, sort_keys=True, default=str) == json.dumps(json.loads(json.dumps(new, default=str)), sort_keys=True)


def described_only(old, new) -> bool:
    """İki akış tanımı yalnız açıklama alanlarında mı ayrılıyor (davranış aynı)."""
    return json.dumps(_behaviour(old), sort_keys=True, default=str) == json.dumps(_behaviour(new), sort_keys=True, default=str)


def _code_dump(fn) -> str:
    """Fonksiyonun sözdizim ağacı, docstring'ler hariç; Python sürümünden bağımsız (3.13 boş alanları yazmıyor)."""
    import ast
    import copy
    node = copy.deepcopy(fn)
    for n in ast.walk(node):
        body = getattr(n, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and \
                isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            n.body = body[1:] or [ast.Pass()]
    try:
        return ast.dump(node, show_empty=True)
    except TypeError:   # 3.12 ve öncesi: boş alanlar zaten yazılır
        return ast.dump(node)


def flow_hash(p, am, flow: dict, legacy: bool = False) -> str:
    """Akışın niyeti ve kodunun özeti: gözden geçirmeden sonra biri değişti mi. Niyet: akış tanımı (test bağları ve notlar
    hariç). Kod: servis metodu ve onun çağırdığı feature içi her yardımcının sözdizim ağacı (docstring hariç); dış
    bağımlılıklar çağrı olarak bunların içindedir. Yalnız açıklama değişikliği bayatlatmaz."""
    import hashlib
    spec = flow.get("spec") if isinstance(flow.get("spec"), dict) else {}
    h = hashlib.sha1(json.dumps((_behaviour_legacy if legacy else _behaviour)(flow.get("spec")), sort_keys=True, ensure_ascii=False, default=str).encode())
    try:
        mod, cls, fn = am.find_method(p.idx, flow["feature"], str(spec.get("service", "")), am.flow_code_concept(flow))
    except (KeyError, AttributeError, TypeError, ValueError):
        mod = fn = None
    if fn is None:
        return h.hexdigest()[:12]
    st = am.Steps(p.idx, flow["feature"])
    try:
        st.run(mod, fn, cls)
    except (KeyError, AttributeError, TypeError, ValueError, RecursionError):
        st.seen = {(mod.path, f"{cls.name if cls else ''}.{fn.name}")}
    for path, name in sorted(st.seen):
        m = p.idx.by_path.get(path)
        cname, _, meth = name.partition(".")
        owner = m.classes.get(cname) if m and cname else None
        node = next((f for f in owner.body if getattr(f, "name", None) == meth), None) if owner else \
            (m.funcs.get(meth) if m else None)
        if node is not None:
            h.update(f"\0{path}:{name}\0".encode() + _code_dump(node).encode())
    return h.hexdigest()[:12]


LINE_BREAKS = re.compile(r"[\r\n\u0085\u2028\u2029]+")


def load_reviews(p) -> dict[str, dict]:
    """Kayıtlı gözden geçirmeler. Dosya bozuksa ValueError: sessizce boş sayılırsa sonraki kayıt hepsini siler."""
    path = p.cfg.project / REVIEWS
    if not path.exists():
        return {}
    try:
        data = p.cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except ValueError as exc:
        raise ValueError(f"{REVIEWS} okunamadı ({exc}); düzeltilmeden yeni kayıt yazılmaz") from None
    flows = data.get("flows") if isinstance(data, dict) else None
    return {str(k): v for k, v in flows.items() if isinstance(v, dict)} if isinstance(flows, dict) else {}


def record_review(p, am, ident: str, state: str, note: str, today: str) -> str:
    """Akışın gözden geçirme sonucunu yazar (kullanıcının cevabı; elle düzenlenmez). note: kullanıcının kararları."""
    flow = p.flow(ident)
    if flow is None:
        raise ValueError(f"akış yok: {ident}")
    if state not in FLOW_STATES:
        raise ValueError(f"sonuç {', '.join(FLOW_STATES)} olmalı: {state}")
    rows = load_reviews(p)
    rows[ident] = {"state": state, "at": today, "hash": flow_hash(p, am, flow), "note": LINE_BREAKS.sub(" ", note).strip()}
    return _write_reviews(p, rows)


def rehash_reviews(p, am, target: str | None = None) -> int:
    """0.6.0 ve öncesinin kayıtlarını yeni özete çevirir: eski özet bugünkü tanımla tutuyorsa (akış bakıldığından beri
    değişmedi) yeni özet yazılır. Böylece sonradan yalnız açıklama eklemek kaydı bayatlatmaz. Bayat kayda dokunulmaz."""
    rows = load_reviews(p)
    n = 0
    for f in p.select(target):
        r = rows.get(f["id"])
        if r is None:
            continue
        new = flow_hash(p, am, f)
        if str(r.get("hash") or "") != new and str(r.get("hash") or "") == flow_hash(p, am, f, legacy=True):
            r["hash"] = new
            n += 1
    if n:
        _write_reviews(p, rows)
    return n


def _write_reviews(p, rows: dict) -> str:
    lines = ["# Akış gözden geçirmeleri (/nightshift:health): kullanıcının cevabı. Elle düzenlenmez; nightshift layout review <akış> yazar.",
             "# hash: o anki niyet ve kod özeti; biri değişirse akış bayat sayılır ve yeniden sorulur.", "flows:"]
    for k in sorted(rows):
        r = rows[k]
        lines.append(f"  {_af().q(k)}: {{state: {_af().q(r.get('state', ''))}, at: {_af().q(r.get('at', ''))}, hash: {_af().q(r.get('hash', ''))}, "
                     f"note: {_af().q(LINE_BREAKS.sub(' ', str(r.get('note', ''))))}}}")
    path = p.cfg.project / REVIEWS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return REVIEWS


def flow_review_states(p, am, target: str | None = None) -> list[tuple[str, str, str, str]]:
    """(akış, durum, tarih, not): bakılmadı | doğru | yanlış | bilmiyorum | bayat (bakıldıktan sonra niyet ya da kod değişti)."""
    rows = load_reviews(p)
    out = []
    for f in p.select(target):
        r = rows.get(f["id"])
        if r is None:
            out.append((f["id"], "bakılmadı", "", ""))
            continue
        state = str(r.get("state") or "bakılmadı")
        stored = str(r.get("hash") or "")
        if stored != flow_hash(p, am, f) and stored != flow_hash(p, am, f, legacy=True):
            state = "bayat"   # eski sürümün özeti de kabul: yükseltme tek başına kaydı bayatlatmaz
        out.append((f["id"], state, str(r.get("at") or ""), str(r.get("note") or "")))
    return out


def approve(p, am, pkg: str, today: str) -> str:
    """Paketi gözden geçirildi işaretler (insan kararı): tarih ve o anki kaynak özeti karta yazılır."""
    if pkg not in _af().packages(p):
        raise ValueError(f"paket envanterde yok: {pkg}")
    path = p.cfg.project / _af().card_path(pkg)
    text = path.read_text(encoding="utf-8") if path.exists() else _af().package_card(p, am, pkg)
    line = f"review: {{state: {_af().q('onaylandı')}, at: {_af().q(today)}, hash: {_af().q(_af().package_hash(p, pkg))}}}"
    text = re.sub(r"(?m)^review: .*$", lambda m: line, text, count=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return _af().card_path(pkg)

