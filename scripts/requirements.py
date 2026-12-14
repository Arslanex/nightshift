"""arch/requirements.yaml: roller (actors), ortak iş kuralları (rules) ve gereksinim satırları (requirements, FR).

Dosya isteğe bağlıdır; yoksa RQ denetimleri kapalıdır. Kurallar yalnız yapısal alanlardan çıkar (serbest metinden çıkarım yok):
FR'nin reads/writes'ı data.yaml'daki varlık, alan ve enum değerini anar; aktör actors'ta, kural rules'ta, kaynak kaynak
kaydında olmalı. Bir FR'nin "karşılandı mı" durumu yazılmaz, akışların `satisfies` alanından ve iş kayıtlarından hesaplanır.
"""
from __future__ import annotations

import re
from pathlib import Path

FILE = "arch/requirements.yaml"
FR_ID = re.compile(r"^FR-\d{4}$")


def fr_ids(text: str) -> list[str]:
    """Metinde (ör. denetim mesajında) anılan FR kimlikleri."""
    return re.findall(FR_ID.pattern.strip("^$"), text)
RULE_ID = re.compile(r"^R-\d{4}$")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
PHASE = re.compile(r"^P\d+$")
SCOPES = ("own", "assigned", "all")
SYSTEM = "system"
KEYS = {"id", "feature", "actor", "scope", "does", "writes", "reads", "uses", "phase", "trigger", "rules"}
TARGET = re.compile(r"^([a-z][a-z0-9_]*)(?:\.([a-z][a-z0-9_]*)(?:=(.+))?)?$")   # varlık, varlık.alan, varlık.alan=değer


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """(veri, okuma hatası); dosya yoksa (None, None)."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        text = path.read_text(encoding="utf-8")
        for key in ("actors", "rules", "requirements"):
            if len(re.findall(rf"(?m)^{key}\s*:", text)) > 1:   # okuyucu yalnız sonuncuyu görür
                return None, f"{key} anahtarı birden çok kez yazılmış"
        data = parse(text) or {}
    except (OSError, ValueError) as exc:
        return None, f"okunamadı: {exc}"
    if not isinstance(data, dict):
        return None, "kök bir eşleme olmalı: actors, rules, requirements"
    return data, None


def rows(data: dict | None) -> list[dict]:
    """Biçimi geçerli FR satırları (kimliği olan eşlemeler)."""
    reqs = (data or {}).get("requirements") or []
    return [r for r in reqs if isinstance(r, dict) and isinstance(r.get("id"), str)] if isinstance(reqs, list) else []


def of_phase(data: dict | None, pid: str) -> list[str]:
    return [r["id"] for r in rows(data) if r.get("phase") == pid]


def targets(r: dict, key: str) -> list[str]:
    v = r.get(key) or []
    return [str(x) for x in v] if isinstance(v, list) else []


def _list(r: dict, key: str, where: str, out: list[str]) -> None:
    if key in r and not (isinstance(r[key], list) and all(isinstance(x, str) and x.strip() for x in r[key])):
        out.append(f"{where}: {key} metin listesi olmalı ([a, b])")


def problems(data: dict, *, entities: dict | None, features: list[str] | None, resources: set[str] | None,
             retention: set[str], satisfies: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """(hatalar, uyarılar). entities: data.yaml varlıkları (yoksa None: varlık kuralları kapalı); features: envanter ve
    planned özellikleri (manifest yoksa None); resources: kaynak adları (kayıt yoksa None); retention: `retention:<varlık>`
    kararlarının varlıkları; satisfies: akış kimliği -> andığı FR'ler."""
    errs, warns = [], []
    bad = sorted(set(data) - {"actors", "rules", "requirements"})
    if bad:
        errs.append(f"bilinmeyen anahtar: {', '.join(map(str, bad))} (olanlar: actors, rules, requirements)")
    actors = data.get("actors") or []
    if not (isinstance(actors, list) and all(isinstance(a, str) and NAME.match(a) for a in actors)):
        errs.append("actors küçük harfli rol adları listesi olmalı ([student, admin, system])")
        actors = None   # bozuk liste: her FR'de aktör hatası yinelenmez
    rules = data.get("rules") or []
    rule_ids: set[str] = set()
    if not isinstance(rules, list):
        errs.append("rules liste olmalı ([{id: R-0001, does: ...}])")
        rules = []
    for i, ru in enumerate(rules, 1):
        if not (isinstance(ru, dict) and isinstance(ru.get("id"), str) and RULE_ID.match(ru["id"])
                and isinstance(ru.get("does"), str) and ru["does"].strip() and not set(ru) - {"id", "does"}):
            errs.append(f"rules[{i}]: {{id: R-0001, does: <kural cümlesi>}} olmalı")
            continue
        if ru["id"] in rule_ids:
            errs.append(f"{ru['id']} iki kuralda")
        rule_ids.add(ru["id"])
    reqs = data.get("requirements") or []
    if not isinstance(reqs, list):
        errs.append("requirements liste olmalı")
        reqs = []
    seen: set[str] = set()
    for i, r in enumerate(reqs, 1):
        if not isinstance(r, dict):
            errs.append(f"requirements[{i}]: eşleme olmalı")
            continue
        fid = r.get("id")
        where = fid if isinstance(fid, str) and FR_ID.match(fid) else f"requirements[{i}]"
        if where != fid:
            errs.append(f"{where}: id FR-0001 biçiminde olmalı")
        elif fid in seen:
            errs.append(f"{fid} iki satırda")
        seen.add(str(fid))
        extra = sorted(set(r) - KEYS)
        if extra:
            errs.append(f"{where}: bilinmeyen anahtar: {', '.join(map(str, extra))} (olanlar: {', '.join(sorted(KEYS))})")
        for key in ("writes", "reads", "uses", "rules"):
            _list(r, key, where, errs)
        if not (isinstance(r.get("does"), str) and r["does"].strip()):
            errs.append(f"{where}: does (kullanıcının gördüğü düz cümle) yok")
        feat = r.get("feature")
        if not (isinstance(feat, str) and NAME.match(feat)):
            errs.append(f"{where}: feature özellik adı olmalı")
        elif features is not None and feat not in features:
            errs.append(f"{where}: feature '{feat}' envanterde ya da planned'da yok (architecture.yaml planned.features'a ekle)")
        actor = r.get("actor")
        if actors is not None and actor not in actors:
            errs.append(f"{where}: aktör '{actor}' actors'ta yok")
        if "scope" in r and r["scope"] not in SCOPES:
            errs.append(f"{where}: scope {', '.join(SCOPES)} olmalı")
        if not (isinstance(r.get("phase"), str) and PHASE.match(r["phase"])):
            errs.append(f"{where}: phase P<n> olmalı (MVP, v1 konuşma dilidir; faz başlığında yaşar)")
        if "trigger" in r:
            if actor != SYSTEM:
                errs.append(f"{where}: trigger yalnız {SYSTEM} aktörlü FR'de")
            elif not (isinstance(r["trigger"], str) and re.match(r"^(event|schedule):\S", r["trigger"])):
                errs.append(f"{where}: trigger 'event:<olay>' ya da 'schedule:<zaman>' olmalı")
        for rid in targets(r, "rules"):
            if rid not in rule_ids:
                errs.append(f"{where}: kural {rid} rules'ta yok")
        if resources is not None:
            for u in targets(r, "uses"):
                if u not in resources:
                    errs.append(f"{where}: kaynak '{u}' kaynak kaydında yok (nightshift layout resource add)")
        shaped = all(isinstance(r.get(k, []), list) for k in ("reads", "writes", "uses"))
        if shaped and not (targets(r, "reads") or targets(r, "writes") or targets(r, "uses")):
            errs.append(f"{where}: reads, writes ve uses üçü de boş (FR bir veriye ya da dış kaynağa dokunmalı)")
    used = {rid for r in reqs if isinstance(r, dict) for rid in targets(r, "rules")}
    for rid in sorted(rule_ids - used):   # hiçbir FR anmıyorsa hiçbir göreve ulaşmaz: uygulanmaz
        warns.append(f"kural {rid} hiçbir FR'nin rules'ında yok (göreve ulaşmaz; kullanan FR'ye ekle ya da sil)")
    for flow, ids in satisfies.items():
        for x in ids:
            if x not in seen:
                errs.append(f"akış {flow}: satisfies {x} requirements'ta yok")
    if entities is not None:
        e2, w2 = _data_rules(rows(data), actors or [], entities, retention)
        errs += e2
        warns += w2
    return list(dict.fromkeys(errs)), list(dict.fromkeys(warns))


def first_phases(reqs: list[dict]) -> tuple[dict[str, int], dict[tuple[str, str], int], dict[tuple[str, str, str], int]]:
    """(varlığı, alanı ve alanın değerini (ent.alan=değer) ilk yazan FR'nin faz no'su): varlığın, alanın ve durumun fazı."""
    first: dict[str, int] = {}
    field_first: dict[tuple[str, str], int] = {}
    value_first: dict[tuple[str, str, str], int] = {}
    for r in reqs:
        ph = r.get("phase")
        if not (isinstance(ph, str) and PHASE.match(ph)):
            continue
        n = int(ph[1:])
        for t in targets(r, "writes"):
            m = TARGET.match(t)
            if m:
                ent, field, value = m.groups()
                first[ent] = min(first.get(ent, n), n)
                if field:
                    field_first[(ent, field)] = min(field_first.get((ent, field), n), n)
                if field and value:
                    value_first[(ent, field, value)] = min(value_first.get((ent, field, value), n), n)
    return first, field_first, value_first


def _data_rules(reqs: list[dict], actors: list[str], ents: dict, retention: set[str]) -> tuple[list[str], list[str]]:
    errs, warns = [], []
    fields = {n: (s.get("fields") if isinstance(s.get("fields"), dict) else {}) for n, s in ents.items() if isinstance(s, dict)}
    pii = {n: {f for f, x in fs.items() if isinstance(x, dict) and x.get("pii") is True} for n, fs in fields.items()}
    written: set[str] = set()
    created: set[str] = set()                   # varlığın kendisini (alan değil) yazan FR'si olanlar
    first, first_field, value_first = first_phases(reqs)
    reached: dict[tuple[str, str], set[str]] = {}
    for r in reqs:
        where = r["id"]
        for key in ("reads", "writes"):
            for t in targets(r, key):
                m = TARGET.match(t)
                if not m:
                    errs.append(f"{where}: {key} '{t}' varlık, varlık.alan ya da varlık.alan=değer olmalı")
                    continue
                ent, field, value = m.groups()
                if ent not in fields:
                    errs.append(f"{where}: {key} '{t}': {ent} data.yaml'da varlık değil")
                    continue
                if field is not None and field not in fields[ent]:
                    errs.append(f"{where}: {key} '{t}': {ent}.{field} data.yaml'da alan değil")
                    continue
                spec = fields[ent].get(field) if field else None
                if value is not None:
                    vals = [str(v) for v in (spec or {}).get("values") or []] if isinstance(spec, dict) else []
                    if not (isinstance(spec, dict) and spec.get("type") == "enum"):
                        errs.append(f"{where}: {key} '{t}': {ent}.{field} enum değil (=değer yalnız enum alanda: writes'ta durum geçişi, reads'te o durumdaki kayıtlar)")
                    elif value not in vals:
                        errs.append(f"{where}: {key} '{t}': '{value}' {ent}.{field} değerlerinde yok ({', '.join(vals)})")
                    elif key == "writes":
                        reached.setdefault((ent, field), set()).add(value)
                if key == "writes":
                    written.add(ent)
                    if field is None:
                        created.add(ent)
                    owner = (ents.get(ent) or {}).get("feature")
                    if owner not in (r.get("feature"), "shared", None):
                        warns.append(f"{where}: {r.get('feature')} özelliği {ent}'i yazıyor ama sahibi {owner} "
                                     "(sahibin servisiyle yazar; FR doğru özellikte mi?)")
                touches_pii = (field in pii[ent]) if field else bool(pii[ent])
                if touches_pii and "scope" not in r:
                    errs.append(f"{where}: kişisel veri ({ent}{'.' + field if field else ''}) okuyan ya da yazan FR'de scope "
                                f"({', '.join(SCOPES)}) yok")
    # reads: [varlık.alan=değer] okuyan FR'nin fazında ya da önce doğmuş olmalı (varlık düzeyi denetlenmez: kayıt kodda zaten olabilir)
    for r in reqs:
        ph = r.get("phase")
        if not (isinstance(ph, str) and PHASE.match(ph)):
            continue
        for t in targets(r, "reads"):
            m = TARGET.match(t)
            if not (m and m.group(3)):
                continue
            ent, field, value = m.groups()
            if (ent, field) == ("user", "role") and value == r.get("actor"):
                continue   # aktörün kendi rolü: "rolü açan önce gelmeli" söyler
            born = value_first.get((ent, field, value))
            vals = (fields.get(ent, {}).get(field) or {}).get("values") if isinstance(fields.get(ent, {}).get(field), dict) else None
            if isinstance(vals, list) and vals and str(vals[0]) == value and ent in first:   # varsayılan değer kayıtla doğar
                born = min(born if born is not None else first[ent], first[ent])
            if born is not None and born > int(ph[1:]):
                errs.append(f"{r['id']}: reads '{t}' P{born}'de doğuyor, FR {ph} fazında: yaratan FR önce gelmeli ya da bu FR ertelenmeli")
    for ent, fs in fields.items():
        if ent in written:
            continue
        shared = (ents.get(ent) or {}).get("feature") == "shared"
        if fs and not shared:   # alanı planlı varlık: onu yaratan yetenek yazılmalı
            errs.append(f"{ent}: hiçbir FR yazmıyor (veriyi yaratan yetenek yok)")
        else:   # yalnız sahiplik (migrate) ya da paylaşılan tohum tablosu: kademeli benimseme
            warns.append(f"{ent}: hiçbir FR yazmıyor")
    for ent, fs in fields.items():
        for fname, f in fs.items():
            if not isinstance(f, dict):
                continue
            to = f.get("to")
            # zorunlu ref varlıkla doğar; boş bırakılabilen ref onu açıkça yazan FR'nin fazında dolar
            at = first_field.get((ent, fname)) if f.get("null") is True else first.get(ent)
            if f.get("type") == "ref" and isinstance(to, str) and to in first and at is not None and first[to] > at:
                errs.append(f"{ent}.{fname}: ref hedefi {to} P{first[to]}'de yazılıyor, {ent}.{fname} P{at}'de: hedef önce gelmeli")
            if f.get("type") == "enum" and isinstance(f.get("values"), list):
                rest = [str(v) for v in f["values"][1:] if str(v) not in reached.get((ent, fname), set())]
                if rest:
                    warns.append(f"{ent}.{fname}: hiçbir FR'nin ulaşmadığı değer: {', '.join(rest)} (ilk değer varsayılan sayılır)")
    for ent in sorted(e for e, p in pii.items() if p and e not in retention):
        errs.append(f"{ent}: kişisel veri var ama onaylı saklama kararı yok (arch/decisions.yaml subject: retention:{ent})")
    role = fields.get("user", {}).get("role")
    if isinstance(role, dict) and role.get("type") == "enum":
        opened = set(reached.get(("user", "role"), set()))
        values = [str(v) for v in role.get("values") or []]
        if values and "user" in created:
            opened.add(values[0])   # varsayılan rol: user'ı yaratan (kayıt) FR açar
        for a in actors:
            if a != SYSTEM and a not in opened:
                errs.append(f"rol {a}: hiçbir FR writes'ında user.role={a} yok (hesabı açan yol yok; ilk yönetici tohumlanıyorsa "
                            f"system aktörlü bir FR yazar)")
        # rolü açan ilk faz: ref hedefi gibi rol de onu kullanan FR'den önce açılır
        opens_at = {v: n for (e, f, v), n in value_first.items() if (e, f) == ("user", "role")}
        if values and "user" in first:
            opens_at[values[0]] = min(opens_at.get(values[0], first["user"]), first["user"])
        for r in reqs:
            ph, a = r.get("phase"), r.get("actor")
            if isinstance(ph, str) and PHASE.match(ph) and a in opens_at and opens_at[a] > int(ph[1:]):
                errs.append(f"{r['id']}: aktör {a} {ph} fazında, rolü açan FR (user.role={a}) P{opens_at[a]} fazında: rolü açan önce gelmeli")
    return errs, warns
