"""Veri modeli: taslak, eşleme ve kıyas.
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


def draft(tables: list[dict], notes: list[str], data: dict | None, owner: dict[str, str]) -> str:
    """Koddaki tablolardan data.yaml taslağı. Varlık adı model modülüdür (sahiplik anahtarının kökü); var olan
    alansız varlığın adı, sahibi, modules ve table'ı korunur; birincil anahtar ve IMPLICIT alanlar yazılmaz; ref hedefi
    varlık adına çevrilir, modellerde olmayan hedef alansız varlık olarak eklenir; pii türetilmez. owner: anahtar ->
    özellik (manifest owns). Okunamayan alan, taban ve on_delete yorum satırı olur: elle tamamlanınca kıyas eşit çıkar."""
    known = _dmod().entities(data)
    by_key = {k: n for n, sp in known.items() for k in _dmod().keys_of(n, sp)}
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
    out = [f"# {_dmod().FILE} taslağı: koddan çıkarıldı, yazılmadı. Kullanıcıya düz dille göster; onaylananı dosyaya yaz",
           f"# (çıktıyı doğrudan {_dmod().FILE}'a yönlendirme: kabuk dosyayı önce boşaltır, sahipler kaybolur).",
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
        out.append("    feature: " + (_dmod()._word(feat) if feat else '""   # sahibi bulunamadı: feature adını yaz'))
        mods = [m for m in (spec.get("modules") or []) if isinstance(m, str)]   # diğer ad yalnız var olan kayıttan
        if mods:
            out.append(f"    modules: [{', '.join(map(_dmod()._word, mods))}]")
        if t["table"] != name:
            out.append(f"    table: {_dmod()._word(t['table'])}")
        lines, unread = [], []
        pks = {n for n, f in t["fields"].items() if f.get("pk")} | {"_id"}
        uniq = {g - _dmod().IMPLICIT for g in t["unique"] if g - _dmod().IMPLICIT and not g - _dmod().IMPLICIT <= pks}   # kiracı kapsamlı unique kiracısız yazılır (kıyas da öyle)
        singles = {next(iter(g)) for g in uniq if len(g) == 1}
        for fname, f in t["fields"].items():
            if f.get("pk") or fname in _dmod().IMPLICIT:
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
                bits += [f"to: {_dmod()._word(to)}", f"on_delete: {od if od in _dmod().ON_DELETE else 'no_action'}"]
                if od not in _dmod().ON_DELETE:
                    comments.append(f"kodda on_delete {od} desteklenmiyor: kodu {', '.join(_dmod().ON_DELETE)} değerlerinden birine çevir")
            if f["type"] == "enum" and f.get("values"):
                bits.append("values: [" + ", ".join(map(_dmod()._word, f["values"])) + "]")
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
            out.append("    unique: [" + ", ".join("[" + ", ".join(map(_dmod()._word, g)) + "]" for g in groups) + "]")
        if t.get("partial"):
            out.append("    # tabanı okunamadı: alanlar eksik olabilir, koda bakıp tamamla")
    named = used   # satır adları; bare() tekrar yazmaz

    def bare(name: str, feat: str, why: str, spec: dict | None = None) -> None:   # alansız varlık satırı
        if name in named:
            return
        named.add(name)
        extra = ""
        if spec and spec.get("modules"):
            extra += ", modules: [" + ", ".join(map(_dmod()._word, spec["modules"])) + "]"
        if spec and spec.get("table"):
            extra += f", table: {_dmod()._word(spec['table'])}"
        shown = _dmod()._word(feat) if feat else '""'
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
    for name, spec in _dmod().entities(data).items():
        if spec.get("table"):
            hit = [t for t in tables if t["table"] == spec["table"]]
        else:
            keys = set(_dmod().keys_of(name, spec))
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
    ents = _dmod().entities(data)
    found, ambiguous = match(data, tables)
    warns += [f"{n}: birden çok tablo eşleşiyor; varlığa table: yaz" for n in ambiguous]
    by_table = {s.get("table") or n: n for n, s in ents.items()} | {t["table"]: n for n, t in found.items() if t}
    covered = {id(t) for t in found.values() if t}
    keys = {k for n, s in ents.items() if not s.get("table") for k in _dmod().keys_of(n, s)} | {s["table"] for s in ents.values() if s.get("table")}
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
                to_keys = _dmod().keys_of(to, ents[to]) if isinstance(ents.get(to), dict) else []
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
        strip = lambda gs: {g - _dmod().IMPLICIT for g in gs if g - _dmod().IMPLICIT}   # kiracı kapsamlı unique planda kiracısız yazılır
        planned = strip(planned)
        pks = {n for n, c in code.items() if c.get("pk")} | {"_id"}   # Mongo kimliği
        for g in sorted(planned ^ {g for g in strip(t["unique"]) if not g <= pks}, key=lambda s: sorted(s)):   # kimlik zaten tekil
            if g in planned and (t["partial"] or t.get("unique_unread")):   # unique okunmayan tabanda ya da kayıtta olabilir
                continue
            side = "planda var, kodda yok" if g in planned else "kodda var, planda yok"
            errs.append(f"{name}: unique ({', '.join(sorted(g))}) {side}")
        for cname, c in code.items():
            if cname not in fields and not c.get("pk") and cname not in _dmod().IMPLICIT:
                errs.append(f"{name}.{cname}: kodda var, planda yok ({t['file']}): data.yaml'a ekle (kararla) ya da koddan çıkar")
    return errs, warns
