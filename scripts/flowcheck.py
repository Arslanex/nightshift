"""Akış yerleşimi ve şema denetimi.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import json

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


# ── Akışlar ──────────────────────────────────────────────────────────────────────────────────


def flow_place_warnings(p: "Project") -> list[tuple[str, str, str]]:
    """FP: akış dosyasının yolu, servis metodunun koddaki alt paketiyle aynı değil (kod henüz yoksa sessiz)."""
    out = []
    for f in p.flows:
        spec = f["spec"] if isinstance(f["spec"], dict) else {}
        try:
            mod, _, fn = _am().find_method(p.idx, f["feature"], str(spec.get("service", "")), _am().flow_code_concept(f))
        except (KeyError, AttributeError, ValueError):
            continue
        if fn is None or mod is None:
            continue
        want = _am().flow_file_of(".".join([f["feature"], *(_am()._concept(mod, f["feature"]) or [f["feature"]]), f["key"]]))
        if want != f["file"]:
            out.append(("FP", f"{f['file']}#{f['key']}",
                        f"servis {mod.rel} içinde; akış {want} dosyasında olmalı (dosya yolu kodun alt paketini izler) (uyarı)"))
    return out


def _no_descriptions(spec):
    if not isinstance(spec, dict):
        return spec
    out = {k: v for k, v in spec.items() if k != "summary"}
    if isinstance(out.get("steps"), list):
        out["steps"] = [{k: v for k, v in s.items() if k not in ("do", "note")} if isinstance(s, dict) else s for s in out["steps"]]
    if isinstance(out.get("outcomes"), dict):
        out["outcomes"] = {n: ({k: v for k, v in o.items() if k != "summary"} if isinstance(o, dict) else o)
                           for n, o in out["outcomes"].items()}
    return out


def schema_problems(cfg, flow: dict) -> list[str]:
    spec, feat = flow["spec"], flow["feature"]
    if not isinstance(spec, dict):
        return ["tanım bir eşleme olmalı"]
    out = []
    if "TODO" in _am().json.dumps(_no_descriptions(spec), ensure_ascii=False):   # açıklama cümlesinde "TODO" serbest metindir
        out.append("taslakta doldurulmamış TODO var (do, uses, entry ya da test)")
    extra = set(spec) - {"entry", "service", "steps", "outcomes", "intent", "summary", "satisfies"}
    if extra:
        out.append(f"bilinmeyen alan: {', '.join(sorted(extra))}")
    sat = spec.get("satisfies", [])
    if not (isinstance(sat, list) and all(isinstance(x, str) and _am().re.fullmatch(r"FR-\d{4}", x) for x in sat)):
        out.append("satisfies karşıladığı gereksinimlerin listesi olmalı ([FR-0001])")
    if "summary" in spec and not (isinstance(spec["summary"], str) and spec["summary"].strip()):
        out.append("summary akışı anlatan bir cümle olmalı")
    if "intent" in spec:      # şekillendirmede yazılan niyet: sorun, kim, ölçü, kapsam dışı (koda karşı denetlenmez)
        it = spec["intent"]
        bad = set(it) - _am().INTENT if isinstance(it, dict) else {"eşleme değil"}
        if bad or not isinstance(it, dict) or not all(isinstance(v, str) and v.strip() for v in it.values()):
            out.append(f"intent yalnız {', '.join(sorted(_am().INTENT))} alanlarını metin olarak taşır")
    if not isinstance(spec.get("entry"), str) or not _am().ENTRY.match(spec["entry"]):
        out.append("entry 'POST /yol', 'webhook <sağlayıcı> <olay>', 'job|schedule|ws|tool|event|cli <ad>' ya da 'call' olmalı")
    if not isinstance(spec.get("service"), str) or not _am().re.fullmatch(r"[A-Z]\w*\.[a-z_]\w*", spec["service"]):
        out.append("service 'Sınıf.metot' olmalı")
    own = _am().owners(cfg)
    mine = None if own is None else {t for t, o in own.items() if o in (feat, "shared")}
    inv = cfg.inventory
    steps = spec.get("steps")
    if not isinstance(steps, list):   # boş liste geçerli: servis başka pakete gitmiyor (yalnız kendi mantığı)
        out.append("steps liste olmalı")
        steps = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or set(step) - set(_am().STEP_KEYS) or not ({"uses", "call", "check"} & set(step)):
            out.append(f"adım {i}: alanlar {', '.join(_am().STEP_KEYS)}; uses, call ya da check zorunlu")
            continue
        if "do" in step and not (isinstance(step["do"], str) and step["do"].strip()):
            out.append(f"adım {i}: do adımı anlatan bir cümle olmalı")
        if "check" in step and not step.get("raises"):
            out.append(f"adım {i}: check bir hata kodu atar (raises)")
        if "uses" not in step:
            continue
        m = _am().USES.match(str(step["uses"]))
        if not m:
            out.append(f"adım {i}: uses 'katman/paket[:veri]' olmalı: {step['uses']}")
            continue
        layer, pkg, detail = m.groups()
        if pkg not in inv.get(layer, []) + cfg.planned.get(layer, []):   # planlı paket yazılabilir; verify kodu arar
            out.append(f"adım {i}: {layer}/{pkg} envanterde yok")
        if layer == "features":
            order = inv.get("features", [])
            if pkg == feat:
                out.append(f"adım {i}: feature kendi adımını uses olarak yazmaz")
            elif feat in order and pkg in order and order.index(pkg) < order.index(feat):
                out.append(f"adım {i}: {feat}, solundaki {pkg}'i kullanamaz")
        if detail and layer != "infra":
            out.append(f"adım {i}: ':veri' yalnız infra için")
        if detail and mine is not None and detail not in mine:
            out.append(f"adım {i}: '{detail}' bu feature'ın verisi değil (owns)")
    outcomes = spec.get("outcomes")
    if not isinstance(outcomes, dict) or "ok" not in outcomes:
        out.append("outcomes içinde ok dalı zorunlu")
        outcomes = outcomes if isinstance(outcomes, dict) else {}
    known = None
    for name, oc in outcomes.items():
        if not isinstance(oc, dict):
            out.append(f"dal {name}: eşleme olmalı")
            continue
        bad = set(oc) - {"returns", "error", "writes", "test", "summary", "from"}
        if bad:
            out.append(f"dal {name}: bilinmeyen alan {', '.join(sorted(bad))}")
        if "summary" in oc and not (isinstance(oc["summary"], str) and oc["summary"].strip()):
            out.append(f"dal {name}: summary dalı anlatan bir cümle olmalı")
        if not oc.get("test"):
            out.append(f"dal {name}: test zorunlu")
        if name == "ok" and oc.get("error"):
            out.append("ok dalında error olmaz")
        kind = str(spec.get("entry") or "").partition(" ")[0]
        http = kind.lower() in _am().METHODS or kind in (cfg.core.get("http_borne") or [])
        if "from" in oc and (oc["from"] != "entry" or not oc.get("error") or oc.get("writes") or not http):   # issue #5
            out.append(f"dal {name}: from yalnız 'entry' olur ve yalnız HTTP girişli akışta (hatayı servis değil girişin "
                       "bağımlılığı atar, ör. kimlik); error ister, writes almaz")
        if name != "ok" and not oc.get("error") and not oc.get("returns"):
            out.append(f"dal {name}: error ya da returns zorunlu (sessiz dal aynı yanıtı döner)")
        writes = oc.get("writes") or []
        if not isinstance(writes, list):
            out.append(f"dal {name}: writes liste olmalı")
        elif mine is not None:
            for t in writes:
                if t not in mine:
                    out.append(f"dal {name}: '{t}' bu feature'ın verisi değil (owns)")
    return out


def covered(derived: str, declared: list[str]) -> bool:
    dp, _, dd = derived.partition(":")
    for u in declared:
        up, _, ud = u.partition(":")
        if up == dp and (not ud or not dd or ud == dd):
            return True
    return False


def present(declared: str, derived: list[str]) -> bool:
    up, _, ud = declared.partition(":")
    return any(d.partition(":")[0] == up and (not ud or d.partition(":")[2] == ud) for d in derived)


def full_entry_owned(flows: list[dict], r: dict) -> bool:
    """Rota herhangi bir feature'ın akış girişi mi."""
    for f in flows:
        entry = f["spec"].get("entry") if isinstance(f["spec"], dict) else None
        if isinstance(entry, str) and _am().match_route([r], entry) is r:
            return True
    return False

