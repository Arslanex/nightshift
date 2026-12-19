"""layout reqs, gereksinim denetimi ve kanıt haritası.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("reqs.bind(layout) çağrılmadı")
    return LAYOUT


def satisfies_map(project: Path) -> dict[str, list[str]]:
    """Akış kimliği -> `satisfies` ile andığı FR'ler (manifest gerekmez; okunamayan akışı F0 söyler)."""
    flows, _ = _lay().archmap().load_flows(project, _lay().NIGHTSHIFT.parse_yaml)
    return {f["id"]: [str(x) for x in f["spec"]["satisfies"]] for f in flows
            if isinstance(f["spec"], dict) and isinstance(f["spec"].get("satisfies"), list)}


def fr_errors(project: Path, cfg: "Cfg | None" = None) -> list[tuple[set[str], str]]:
    """Gereksinim hataları, andıkları FR kimlikleriyle ((kimlikler, mesaj); FR anmayanın kimliği boş)."""
    rq = _lay().requirements()
    return [(set(rq.fr_ids(m)), m) for _, _, m in requirement_problems(project, cfg)[0]]


def requirement_problems(project: Path, cfg: "Cfg | None" = None) -> tuple[list[Violation], list[Violation]]:
    """RQ: arch/requirements.yaml biçimi ve başvuruları (varlık, alan, enum değeri, aktör, kural, kaynak, akış).
    Manifest yokken de koşar (şekillendirme kurulumdan önce): o zaman özellik adı denetlenmez."""
    rq = _lay().requirements()
    data, bad = rq.read(project, _lay().NIGHTSHIFT.parse_yaml)
    if bad:
        return [("RQ", rq.FILE, bad)], []
    sat = satisfies_map(project)
    if data is None:
        return [("RQ", f"{_lay().archmap().FLOWS_DIR}/{f.split('.')[0]}", f"akış {f} satisfies anıyor ama {rq.FILE} yok") for f in sat if sat[f]], []
    dmod = _lay().datamodel()
    out: list[Violation] = []
    if cfg is not None:
        ddata = cfg.data
    else:   # manifest yok: data.yaml'ı burada oku; biçimini (özellik adı hariç) de söyle, yoksa varlık kuralları sessizce kapanır
        ddata, dbad = dmod.read(project, _lay().NIGHTSHIFT.parse_yaml)
        if dbad:
            out.append(("DM", dmod.FILE, dbad))
        elif ddata is not None:
            out += [("DM", dmod.FILE, m) for m in dmod.problems(ddata, None)]
    res, rbad = _lay().read_resources(project)
    rows, cbad = _lay().NIGHTSHIFT.read_decisions_file(project / _lay().decisions().FILE)
    if cbad:   # okunamayan karar dosyası saklama kararını sessizce yok saymasın
        out.append(("RQ", _lay().decisions().FILE, f"okunamadı: {cbad} (saklama kararları denetlenemez)"))
    retention = {str(d.get("subject"))[len("retention:"):] for d in ([] if cbad else _lay().decisions().valid(rows))
                 if str(d.get("subject") or "").startswith("retention:")}
    feats = None if cfg is None else cfg.inventory.get("features", []) + cfg.planned.get("features", [])
    errs, warns = rq.problems(data, entities=None if ddata is None else dmod.entities(ddata), features=feats,
                              resources=None if rbad or res is None else set(res), retention=retention, satisfies=sat)
    return out + [("RQ", rq.FILE, m) for m in errs], [("RQ", rq.FILE, m + " (uyarı)") for m in warns]


_MEANING_WORD = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]{4,}")


def _test_body(path: Path, line: int) -> str:
    """Test fonksiyonunun gövdesi: verilen satırdan, aynı girintideki sonraki tanıma kadar."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if line < 1 or line > len(lines):
        return ""
    indent = len(lines[line - 1]) - len(lines[line - 1].lstrip())
    chunk = [lines[line - 1]]
    for row in lines[line:]:
        if row.strip() and (len(row) - len(row.lstrip())) <= indent and re.match(r"(async\s+)?(def|class)\s", row.lstrip()):
            break
        chunk.append(row)
    return "\n".join(chunk)


def meaning_warnings(cfg: Cfg) -> list[Violation]:
    """MN (uyarı): akışın satisfies ettiği FR'nin `does` cümlesindeki bir sözcük, bağlı testin adında ya da gövdesinde geçmiyor.
    Testi bulunamayan dal verify'a kalır. Sözcük en az dört harftir. RQ `does` cümlesinden çıkarım yapmaz; bu ayrı uyarıdır."""
    rq = _lay().requirements()
    data, bad = rq.read(cfg.project, _lay().NIGHTSHIFT.parse_yaml)
    if bad or data is None:
        return []
    by_id = {r["id"]: r for r in rq.rows(data)}
    am = _lay().archmap()
    flows = [f for f in am.load_flows(cfg.project, _lay().NIGHTSHIFT.parse_yaml)[0] if isinstance(f.get("spec"), dict)]
    if not flows:
        return []
    proj = am.Project(cfg, _lay().list_files(cfg))
    out: list[Violation] = []
    seen: set[tuple[str, str]] = set()
    for flow in flows:
        ids = flow["spec"].get("satisfies")
        if not isinstance(ids, list):
            continue
        for name, oc in (flow["spec"].get("outcomes") or {}).items():
            if not isinstance(oc, dict):
                continue
            test, hits, gap = proj.branch_test(flow, oc)
            if gap or not hits:
                continue
            rel, _, line = hits[0]
            body = _test_body(cfg.project / rel, line)
            blob = f"{test}\n{body}".casefold()
            for fid in (str(x) for x in ids):
                fr = by_id.get(fid)
                if not fr or (fid, test) in seen:
                    continue
                words = {w.casefold() for w in _MEANING_WORD.findall(str(fr.get("does") or ""))}
                if not words or any(w in blob for w in words):
                    continue
                seen.add((fid, test))
                shown = ", ".join(sorted(words)[:4])
                out.append(("MN", rel, f"{fid} ({flow['id']} {name}): test {test} FR cümlesiyle örtüşmüyor ({shown}) (uyarı)"))
    return out


def _phase_key(ph) -> int:
    m = re.fullmatch(r"P(\d+)", str(ph or ""))
    return int(m.group(1)) if m else 1 << 30


def _reqs_roles(rq, data: dict, reqs: list[dict], phase: str | None) -> list[str]:
    out = [f"roller ({rq.FILE}" + (f", {phase}" if phase else "") + "):"]
    roles: dict[str, list[str]] = {}
    for r in sorted(reqs, key=lambda r: (_phase_key(r.get("phase")), r["id"])):
        bits = [str(b) for b in (r.get("scope"), r.get("trigger")) if b]
        bits += [f"{k}: {', '.join(rq.targets(r, k))}" for k in ("uses", "rules") if rq.targets(r, k)]
        roles.setdefault(str(r.get("actor") or "?"), []).append(
            f"    {r.get('phase') or 'fazsız'}: {r['id']} {r.get('does')}" + (f" [{'; '.join(bits)}]" if bits else ""))
    for actor in sorted(roles, key=lambda a: (a == rq.SYSTEM, a)):
        out += [f"  {actor}:"] + roles[actor]
    actors = [str(a) for a in data.get("actors") or []] if isinstance(data.get("actors"), list) else []
    idle = [a for a in actors if a not in roles]
    if idle and phase is None:
        out.append(f"  yeteneği olmayan rol: {', '.join(idle)}")
    if phase is not None and not reqs:
        out.append(f"  {phase}: FR yok")
    rules = [x for x in data.get("rules") or [] if isinstance(x, dict) and x.get("id")] if isinstance(data.get("rules"), list) else []
    lines = []
    for x in rules:
        users = [r["id"] for r in reqs if str(x["id"]) in rq.targets(r, "rules")]
        if phase is None or users:
            lines.append(f"  {x['id']} {x.get('does')}" + (f" ({', '.join(users)})" if users else " (kullanan FR yok)"))
    out += ["iş kuralları:"] + lines if lines else []
    count = Counter(str(r.get("phase") or "fazsız") for r in rq.rows(data))
    out.append("fazlar (bütün plan): " + " · ".join(f"{k} {v} FR" for k, v in sorted(count.items(), key=lambda kv: _phase_key(kv[0]))))
    raw = data.get("requirements")
    skipped = len(raw) - len(rq.rows(data)) if isinstance(raw, list) else (0 if raw is None else 1)
    if skipped:
        out.append(f"uyarı: {skipped} FR satırı okunamadı (kimlik ya da biçim; nightshift layout check RQ söyler)")
    return out


def _reqs_data(rq, dmod, dec, ddata: dict, all_reqs: list[dict], reqs: list[dict], valid: list[dict], phase: str | None,
               app_rule: bool = False) -> list[str]:
    ents = dmod.entities(ddata)
    hit = lambda r, key: {(m.group(1), m.group(2)) for t in rq.targets(r, key) if (m := rq.TARGET.match(t))}
    touched = None if phase is None else {e for r in reqs for k in ("reads", "writes") for e, _ in hit(r, k)}
    by_subject = lambda prefix: {str(d.get("subject"))[len(prefix):]: d for d in valid if str(d.get("subject") or "").startswith(prefix)}
    retention, deletes = by_subject("retention:"), by_subject("delete:")
    out, pii_rows = [f"veri ({dmod.FILE}):"], []
    for name, spec in ents.items():
        if touched is not None and name not in touched:
            continue
        fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
        typed = lambda t: [(f, x) for f, x in fields.items() if isinstance(x, dict) and x.get("type") == t]
        pii = [f for f, x in fields.items() if isinstance(x, dict) and x.get("pii") is True]
        pii_rows += [(name, f) for f in pii]
        bits = [f"sahibi {spec.get('feature') or '?'}"] + ([] if fields else ["alan planlanmadı"])
        bits += [f"{f}→{x.get('to')} (silinince: {x.get('on_delete', 'no_action')}{'; uygulama kuralı' if app_rule else ''})" for f, x in typed("ref")]
        bits += [f"{f}: {'/'.join(map(str, x.get('values') or []))}" for f, x in typed("enum")]
        if pii:
            r = retention.get(name)
            bits += ["kişisel: " + ", ".join(pii), f"saklama: {dec.label(r)} = {r.get('choice')}" if r else "saklama kararı yok"]
        if name in deletes:
            bits.append(f"silme: {dec.label(deletes[name])} = {deletes[name].get('choice')}")
        out.append(f"  {name}: " + " · ".join(bits))
    if pii_rows:   # görünürlük bütün plandan (faz süzgeci yok): kişisel veriyi kim görür bütün ürünün gerçeğidir
        out.append("kişisel veriyi kim görür (bütün FR'ler; okur/yazar ve kapsam):")
        seen: dict[tuple[str, str], list[str]] = {}   # aynı varlıkta okuyanı-yazanı aynı alanlar tek satır
        for ent, f in pii_rows:
            who = ", ".join(f"{r.get('actor')} {verb} {r.get('scope') or 'kapsamsız'} ({r['id']}, {r.get('phase') or 'fazsız'})"
                            for r in all_reqs for key, verb in (("reads", "okur"), ("writes", "yazar"))
                            if any(e == ent and fld in (None, f) for e, fld in hit(r, key))) or "hiçbir FR okumuyor ya da yazmıyor"
            seen.setdefault((ent, who), []).append(f)
        for (ent, who), fs in seen.items():
            out.append(f"  {ent}.{', '.join(fs)}: {who}")
    return out


def _reqs_decisions(dec, rows: list[dict]) -> list[str]:
    live = [d for d in rows if dec.status(d) != "superseded"]
    show = lambda d: f"  {dec.label(d)} = {d.get('choice') if d.get('choice') not in (None, '') else '(seçilmedi)'}"
    groups = (("geri alınmaz kararlar", [d for d in live if dec.no(d.get("reversible")) and dec.status(d) != "open"]),
              ("açık kararlar (onaydan önce kullanıcıya sorulur)", [d for d in live if dec.status(d) == "open"]),
              ("varsayımlar (onayda listelenir)", [d for d in live if dec.yes(d.get("assumption")) and dec.status(d) != "open"]))
    out = []
    for title, group in groups:
        if group:
            out.append(f"{title}:")
            out += [show(d) + (" (varsayım)" if title.startswith("geri") and dec.yes(d.get("assumption")) else "") for d in group]
    return out


def _reqs_map(rq, dmod, ddata: dict | None, reqs: list[dict]) -> list[str]:
    """Taslak harita, FR'lerden: özellikler envanter sırasıyla (soldaki sağdakine dayanabilir), döngüler kuran FR'leriyle,
    dış kaynak, arka plan işi ve lib adayı; her biri en erken fazıyla."""
    owner = {e: s.get("feature") for e, s in dmod.entities(ddata).items() if isinstance(s.get("feature"), str)}
    ph = lambda r: _phase_key(r.get("phase"))
    pname = lambda n: f"P{n}" if n < 1 << 30 else "?"
    reqs = [r for r in reqs if isinstance(r.get("feature"), str) and r["feature"]]
    first: dict[str, int] = {}
    deps: dict[str, dict[str, list[str]]] = {}   # özellik -> dayandığı özellik -> kenarı kuran FR'ler
    for r in reqs:
        f = r["feature"]
        first[f] = min(first.get(f, 1 << 30), ph(r))
        deps.setdefault(f, {})
        for t in rq.targets(r, "reads") + rq.targets(r, "writes"):
            o = owner.get(re.split(r"[.=]", t)[0])
            if o and o not in (f, "shared"):
                deps[f].setdefault(o, []).append(r["id"])
    if not first:
        return []
    feats = sorted(first, key=lambda f: (first[f], f))
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    comps: list[list[str]] = []

    def visit(v: str) -> None:   # Tarjan: güçlü bağlı bileşenler; yalnız gerçek döngüdekiler aynı bileşende
        index[v] = low[v] = len(index)
        stack.append(v)
        for w in deps[v]:
            if w not in first:
                continue
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                comp.append(w)
                if w == v:
                    break
            comps.append(sorted(comp))

    for f in feats:
        if f not in index:
            visit(f)
    order = [f for c in reversed(comps) for f in c]   # Tarjan bileşenleri bağımlılık önce verir; envanter tersini ister
    show = lambda f: f"{f} {pname(first[f])}" + (f" (dayanır: {', '.join(sorted(d for d in deps[f] if d in first))})"
                                                 if any(d in first for d in deps[f]) else "")
    out = ["taslak harita (FR'lerden; envanter sırası: soldaki sağdakine dayanabilir):",
           "  özellikler: " + " · ".join(map(show, order))]
    if ddata is None:
        out.append(f"  bağımlılık hesaplanamadı: {dmod.FILE} yok ya da okunamadı (varlık sahibi bilinmiyor)")
    for comp in (c for c in comps if len(c) > 1):
        edges = [f"{a}→{b} ({', '.join(sorted(set(deps[a][b])))})" for a in comp for b in sorted(deps[a]) if b in comp]
        out.append(f"  döngü: {', '.join(comp)} — {' · '.join(edges)}; bir kenarı kır (yazan FR'yi verinin sahibine taşı, "
                   f"okumayı olayla ya da ortak kısımla ayır); davranış değişirse onayda sor")
    phase_of = {r["id"]: ph(r) for r in reqs}
    late = [f"{f}→{d} {pname(first[d])} ({', '.join(early)})" for f in order for d in sorted(deps[f]) if d in first
            for early in [sorted({x for x in deps[f][d] if phase_of[x] < first[d]})] if early]
    if late:
        out.append("  erken faz geç faza dayanıyor (sahibin fazını öne al ya da FR'yi ertele): " + " · ".join(late))
    used: dict[str, tuple[int, set[str]]] = {}
    for r in reqs:
        for u in rq.targets(r, "uses"):
            n, fs = used.get(u, (1 << 30, set()))
            used[u] = (min(n, ph(r)), fs | {r["feature"]})
    if used:
        out.append("  dış kaynaklar: " + " · ".join(f"{u} {pname(n)} (kullanan: {', '.join(sorted(fs))})"
                                                    for u, (n, fs) in sorted(used.items())))
    jobs = [f"{r['id']} {r['feature']} {pname(ph(r))} ({r['trigger']})" for r in reqs
            if r.get("actor") == rq.SYSTEM and isinstance(r.get("trigger"), str)]
    if jobs:
        out.append("  arka plan işleri: " + " · ".join(jobs))
    by_rule: dict[str, set[str]] = {}
    for r in reqs:
        for rid in rq.targets(r, "rules"):
            by_rule.setdefault(rid, set()).add(r["feature"])
    libs = [f"{rid} ({', '.join(sorted(fs))})" for rid, fs in sorted(by_rule.items()) if len(fs) > 1]
    if libs:
        out.append("  lib adayı (birden çok özelliğin kuralı): " + " · ".join(libs))
    return out


def evidence(project: Path, phase: str | None = None, pkg: str | None = None, ops: bool = True) -> dict:
    """layout reqs --evidence: türetilmiş kanıt haritası (yazmaz). FR'ler: FR → satisfies eden akışlar → dallar → testleri
    (dosya:satır). İşlemler (lib, infra): işlem → kodu → onu adım olarak çağıran akışlar (niyet; `sıra` kodla eşler) → o
    akışların FR'leri ve dal testleri. Seviyeler: varlık (doğrudan test), kapsam (çağıran akışların dal testleri), etkinlik
    (layout mutate); koşma faz düzeyinde. --phase işlemleri de fazın akışlarının çağırdıklarına süzer."""
    cfg = _lay().load(project)
    am, af, rq = _lay().archmap(), _lay().archfacts(), _lay().requirements()
    p = am.Project(cfg, _lay().list_files(cfg))
    flows = {f["id"]: f for f in am.load_flows(project, _lay().NIGHTSHIFT.parse_yaml)[0] if isinstance(f["spec"], dict)}
    data, _ = rq.read(project, _lay().NIGHTSHIFT.parse_yaml)
    sat = {fid: ids for fid, ids in satisfies_map(project).items() if fid in flows}

    def branches(fid: str) -> list[dict]:
        out = []
        for name, oc in (flows[fid]["spec"].get("outcomes") or {}).items():
            test, hits, gap = p.branch_test(flows[fid], oc)
            out.append({"name": name, "test": test or None, "loc": f"{hits[0][0]}:{hits[0][2]}" if hits else None, "gap": gap})
        return out

    frs = [{"id": r["id"], "does": r.get("does"), "actor": r.get("actor"),
            "flows": [{"id": fid, "branches": branches(fid)} for fid in sorted(f for f, ids in sat.items() if r["id"] in ids)]}
           for r in (rq.rows(data) if data is not None else []) if not phase or r.get("phase") == phase]
    out = {"phase": phase, "run": _phase_closing(project, phase), "frs": frs, "ops": []}
    if not ops:
        return out
    scope = {fl["id"] for x in frs for fl in x["flows"]} if phase else set(flows)
    calls: dict[tuple[str, str], set[str]] = {}   # (paket, işlem) -> onu adım olarak çağıran akışlar (kapsamdakiler)
    for fid in scope:
        for st in flows[fid]["spec"].get("steps") or []:
            if isinstance(st, dict) and st.get("call") and st.get("uses"):   # ardışık çağrılar tek adımda: "A.get, A.save"
                for name in am._calls(st["call"]):
                    calls.setdefault((str(st["uses"]).partition(":")[0], name), set()).add(fid)
    if pkg and pkg not in [k for k in af.packages(p) if k.split("/")[0] in ("lib", "infra")]:
        raise _lay().LayoutError(f"{pkg}: envanterde lib ya da infra paketi değil (ör. infra/store)")
    pkgs = [pkg] if pkg else [k for k in af.packages(p) if not phase or any(c[0] == k for c in calls)]
    for k in (k for k in pkgs if k.split("/")[0] in ("lib", "infra")):
        for name, (n, path, first, _) in sorted(af.surface_tests(p, am, k).items()):
            by = sorted(calls.get((k, name), set()))
            if phase and not by:
                continue
            out["ops"].append({"pkg": k, "op": name, "loc": f"{path}:{first}", "direct": n, "flows": by,
                               "frs": sorted({x for fid in by for x in sat.get(fid, [])}),
                               "cover": sorted({b["loc"] for fid in by for b in branches(fid) if b["loc"]})})   # aynı adlı iki test ayrı
    return out


def _phase_closing(project: Path, phase: str | None) -> dict | None:
    """Koşma seviyesi faz düzeyinde: fazın kapanış kaydı (faz kapısı ne zaman, hangi commit'te geçti ya da atlandı)."""
    for path in (project / ".claude/plan" / f"{phase}.yaml", project / ".claude/plan/archive" / f"{phase}.yaml") if phase else ():
        if path.is_file():
            closing = (_lay().NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}).get("closing") or {}
            return {k: closing[k] for k in ("at", "commit", "tests", "skipped") if closing.get(k)} or None
    return None


def evidence_lines(ev: dict) -> list[str]:
    """Kanıt haritasının metni; boşluklar `boşluk:` ile işaretli."""
    run = ev["run"] or {}
    out = [f"kanıt haritası{' (' + ev['phase'] + ')' if ev['phase'] else ''}",
           "seviyeler: varlık = doğrudan test, kapsam = çağıran akışların dal testleri, etkinlik = faz kapanışında mutasyon (nightshift layout mutate)"]
    if ev["phase"] and run.get("skipped"):
        out.append(f"koşma: faz kapısı atlandı: {run['skipped']}")
    elif ev["phase"] and run:
        out.append(f"koşma: faz kapısı geçti {run.get('at') or '?'}" + (f", commit {str(run['commit'])[:10]}" if run.get("commit") else "")
                   + f": {run.get('tests') or '-'}")
    elif ev["phase"]:
        out.append("koşma: faz kapısı henüz koşmadı")
    out.append("FR'ler:")
    for r in ev["frs"]:
        out.append(f"  {r['id']} {r.get('does') or ''} ({r.get('actor') or '?'})" + ("" if r["flows"] else "  boşluk: akışı yok"))
        for fl in r["flows"]:
            out.append(f"    akış {fl['id']}")
            out += [f"      dal {b['name']}: " + (f"boşluk: {b['gap']}" if b["gap"] else f"{b['test']}  {b['loc']}") for b in fl["branches"]]
    out.append("işlemler:" if ev["ops"] else "işlemler: yok")
    for o in ev["ops"]:
        gaps = (["boşluk: testsiz işlem"] if not o["direct"] else []) + ([] if o["flows"] else ["kullanıcısı yok (bilgi)"])
        out.append(f"  {o['pkg']}.{o['op']}  {o['loc']}  varlık {o['direct']} · kapsam {len(o['cover'])}"
                   + (f" · akış: {', '.join(o['flows'])}" if o["flows"] else "") + (f" ({', '.join(o['frs'])})" if o["frs"] else "")
                   + (f"  {'; '.join(gaps)}" if gaps else ""))
    return out


def reqs_summary(project: Path, phase: str | None = None) -> list[str]:
    """layout reqs: onay ekranının ve faz hazırlığının ham bilgisi (yazmaz; manifest istemez, git deposu ister). Rol başına
    yetenekler fazıyla (kapsam, tetikleyici, kaynak, kural), iş kuralları, faz başına FR sayısı, veri özeti (sahip, ref ve
    silinince ne olur, enum, kişisel alan, saklama ve silme kararı), kişisel veriyi kimin okuyup yazdığı, geri alınmaz ve
    açık kararlar, varsayımlar; --phase yokken taslak harita (_reqs_map). --phase rolleri, kuralları ve veriyi o faza süzer; görünürlük ve kararlar bütün plandandır.
    Ajan bunu düz dile çevirir; YAML'ı elle okumaz."""
    rq, dmod, dec = _lay().requirements(), _lay().datamodel(), _lay().decisions()
    data, bad = rq.read(project, _lay().NIGHTSHIFT.parse_yaml)
    if bad:
        raise _lay().LayoutError(f"{rq.FILE} {bad}")
    ddata, dbad = dmod.read(project, _lay().NIGHTSHIFT.parse_yaml)
    rows, cbad = _lay().NIGHTSHIFT.read_decisions_file(project / dec.FILE)
    rows = [] if cbad else [d for d in rows if isinstance(d, dict)]
    all_reqs = rq.rows(data)
    reqs = [r for r in all_reqs if phase is None or r.get("phase") == phase]
    out = [f"{rq.FILE} yok"] if data is None else _reqs_roles(rq, data, reqs, phase)
    if dbad:
        out.append(f"{dmod.FILE} {dbad}")
    elif ddata is None:
        out.append(f"{dmod.FILE} yok")
    else:
        try:
            man = _lay().read_yaml(project / _lay().MANIFEST) if (project / _lay().MANIFEST).is_file() else {}   # kurulumdan önce yok
        except _lay().LayoutError:
            man = {}
        out += _reqs_data(rq, dmod, dec, ddata, all_reqs, reqs, dec.valid(rows), phase, str(man.get("profile") or "") == "nosql")
    out += [f"{dec.FILE} okunamadı: {cbad}"] if cbad else _reqs_decisions(dec, rows)
    if phase is None and data is not None:
        out += _reqs_map(rq, dmod, None if dbad else ddata, all_reqs)
    return out

