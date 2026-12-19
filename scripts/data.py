"""layout veri, kaynak ve karar yardımcıları: kayıt, sistem haritası, plan dilimi ve data-diff.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
from pathlib import Path

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("data.bind(layout) çağrılmadı")
    return LAYOUT


def deploy_source(project: Path) -> tuple[Path, object]:
    """Deploy bloğunun dosyası ve değeri (system.yaml varsa oradan); system.yaml okunamazsa LayoutError."""
    try:
        return _lay().system().deploy_source(project, _lay().NIGHTSHIFT.parse_yaml)
    except ValueError as exc:
        raise _lay().LayoutError(str(exc)) from None


def resource_file(project: Path) -> str:
    """Kaynak kaydının yeri: arch/system.yaml varsa orası (resources bölümü), yoksa arch/resources.yaml."""
    return _lay().system().FILE if (project / _lay().system().FILE).is_file() else _lay().resources().FILE


def read_resources(project: Path) -> tuple[dict | None, str | None]:
    """Kaynak kaydı ve okunamadıysa nedeni: system.yaml varsa resources bölümü (bölüm yoksa kayıt yok), yoksa resources.yaml."""
    rs, sy = _lay().resources(), _lay().system()
    if not (project / sy.FILE).is_file():
        return rs.read(project, _lay().NIGHTSHIFT.parse_yaml)
    data, bad = sy.read(project, _lay().NIGHTSHIFT.parse_yaml)
    if bad:
        return None, bad
    if "resources" not in data:
        return None, None
    twice = rs.duplicates(sy.body(sy.raw(project / sy.FILE)))
    if twice:
        return None, f"aynı kaynak birden çok kez yazılmış: {', '.join(twice)}"
    return rs.rows_of(data["resources"])


def resource_inputs(cfg: Cfg, files: dict[str, str]):
    """Kayıt ve karşılaştırılacak kanıt: (kayıt, okuma hatası, kodun ortam anahtarları, örnek ortam anahtarları, örnek var mı)."""
    rs, dm = _lay().resources(), _lay().deploymap()
    rows, bad = read_resources(cfg.project)
    env_files = dm._walk(cfg.project)["env"]
    return rows, bad, rs.code_env(files, dm.env_reads), dm.example_keys(env_files), bool(env_files)


def resource_warnings(cfg: Cfg, files: dict[str, str], inputs=None) -> list[Violation]:
    """RS (issue #15, uyarı): arch/resources.yaml varsa kodla, örnek ortam dosyasıyla ve karar kaydıyla karşılaştırılır."""
    rs, sy = _lay().resources(), _lay().system()
    file = resource_file(cfg.project)
    if inputs is None and not (cfg.project / file).is_file():
        return []
    rows, bad, code, example, has_example = inputs or resource_inputs(cfg, files)
    if bad:   # system.yaml'ın kendisi okunamıyorsa SY söyler; bölümün içeriği bozuksa RS
        return [] if file == sy.FILE and sy.read(cfg.project, _lay().NIGHTSHIFT.parse_yaml)[1] else [("RS", file, f"{bad} (uyarı)")]
    if rows is None:
        return []
    rows_d, dbad = _lay().NIGHTSHIFT.read_decisions_file(cfg.project / "arch/decisions.yaml")
    dc = _lay().decisions()
    live = None if dbad else ({str(d.get(k)) for d in dc.valid(rows_d) for k in ("id", "subject") if d.get(k)},
                              {n for d in dc.valid(rows_d) for n in dc.as_list(d.get("resources"))},
                              {n for d in rows_d for n in dc.as_list(d.get("resources"))})
    return rs.warnings(rows, cfg.inventory.get("infra", []), code, example, has_example, live, file, cfg.planned.get("infra", []))


RUNTIME = "arch/runtime.yaml"


def runtime_processes(project: Path) -> set[str] | None:
    """Koddan türetilen süreç adları (arch/runtime.yaml processes); dosya yoksa ya da okunamazsa None
    (okunamayan dosyayı system_map_violations ayrıca söyler)."""
    path = project / RUNTIME
    try:
        data = _lay().NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) if path.is_file() else None
    except ValueError:
        return None
    procs = data.get("processes") if isinstance(data, dict) else None
    return set(map(str, procs)) if isinstance(procs, dict) else None


def system_map_violations(cfg: Cfg) -> tuple[list[Violation], list[Violation]]:
    """system.yaml apps ve processes denetimi, kaynak türü ile veritabanı profili (SY; uyarılar ayrı)."""
    sy = _lay().system()
    data, bad = sy.read(cfg.project, _lay().NIGHTSHIFT.parse_yaml)
    if bad or not data:
        return [], []
    packages = {f"{layer}/{p}" for src in (cfg.inventory, cfg.planned) for layer, names in src.items() for p in names}
    runtime = runtime_processes(cfg.project)
    errs, warns = sy.map_problems(cfg.project, cfg.src, data, packages, runtime, str(cfg.manifest.get("profile") or "") or None)
    if runtime is None and "processes" in data and (cfg.project / RUNTIME).is_file():
        warns.append(f"{RUNTIME} okunamadı; süreçler kodla karşılaştırılmadı (nightshift layout facts yeniden üretir)")
    return [("SY", sy.FILE, m) for m in errs], [("SY", sy.FILE, m + " (uyarı)") for m in warns]


def system_map(cfg: Cfg) -> list[str]:
    """layout map: Mermaid sistem haritası. processes yazılmamışsa koddaki süreçler (arch/runtime.yaml) bağsız çizilir;
    resources yazılmamışsa kaynak kaydı okunur."""
    sy, am = _lay().system(), _lay().archmap()
    data, bad = sy.read(cfg.project, _lay().NIGHTSHIFT.parse_yaml)
    if bad:
        raise _lay().LayoutError(f"{sy.FILE} {bad}")
    data = data or {}
    rows = data.get("resources") if "resources" in data else (read_resources(cfg.project)[0] or {})
    rows = {n: r for n, r in rows.items() if isinstance(r, dict)} if isinstance(rows, dict) else {}
    apps = {n: a for n, a in sy.section(data, "apps").items() if isinstance(a, dict)}
    procs = {n: p for n, p in sy.section(data, "processes").items() if isinstance(p, dict)}
    note = []
    if "processes" not in data:
        found = runtime_processes(cfg.project)
        procs = {n: {} for n in sorted(found or ())}
        note.append(f"%% processes {sy.FILE}'da yok: " + (f"koddaki süreçler ({RUNTIME}) bağsız gösterildi" if found
                    else f"koddan süreç türetilmedi ({RUNTIME} yok ya da boş; nightshift layout facts)"))
    proj = am.Project(cfg, _lay().list_files(cfg))
    uses = dict(proj.graph()[0])
    dirs = {r.strip("/") for sp in procs.values() for r in sy.names(sp.get("runs"))} - set(uses)
    for mod in proj.idx.mods.values():   # paket olmayan klasörler (worker, interface/http): içindeki modüllerin importları
        top = next((d for d in dirs if mod.path == d or mod.path.startswith(d + "/")), None)
        if top:
            for tpath, tname in mod.imports.values():
                dst = am.pkg_key(proj.idx.resolve(tpath, tname)[0])
                if dst:
                    uses.setdefault(top, set()).add(dst)
    out = sy.mermaid(apps, procs, rows, uses, _lay().resources().via_names)
    return out[:1] + note + out[1:]


def infra_brief(project: Path, files: list[str], work: str = "<iş>") -> list[str]:
    """show --for writer|reviewer: işin dokunduğu infra paketleri için kaynak satırı (tür, ortam anahtarları, durum),
    dış kütüphane ve kurulu sürümü, paketi kullananlar. Kaynakta olmayan SDK ya da anahtar gerekiyorsa yetki yoktur."""
    if not _lay().has_manifest(project):
        return []
    cfg = _lay().load(project)
    if cfg.ts:
        return []
    src = cfg.src.relative_to(cfg.project).as_posix() + "/"
    def key(rel: str) -> str | None:   # mapped projede gerçek yol mantıksal yola çevrilir
        rel = (cfg.view.logical(rel) or rel) if cfg.mapped else rel
        k = _lay().archmap().pkg_key(rel)
        part = k.split("/") if k else []
        return k if len(part) == 2 and part[0] == "infra" and part[1] and "." not in part[1] else None
    pkgs = list(dict.fromkeys(k for f in files if f.startswith(src) for k in [key(f[len(src):].rstrip("/"))] if k))
    if not pkgs:
        return []
    rows, bad = read_resources(project)
    file = resource_file(project)
    if bad:
        raise _lay().LayoutError(f"{file}: {bad}")
    rows = rows or {}
    proj = _lay().archmap().Project(cfg, _lay().list_files(cfg))
    used, af = proj.graph()[1], _lay().archfacts()
    out = [f"  dış kaynaklar ({file}; burada olmayan kaynak, SDK ya da ortam anahtarı gerekiyorsa: nightshift block {work} yetki-yok):"]
    for pkg in pkgs:
        out.append(f"    {pkg}: " + ("; ".join(_lay().resources().package_rows(pkg, rows)) or "kaynak kaydı yok"))
        libs = [af.with_version(proj, e) for e in af._externals(proj, pkg)]
        if libs:
            out.append(f"      kütüphane: {', '.join(libs)}")
        users = sorted(used.get(pkg, ()))
        if users:
            out.append(f"      kullananlar: {', '.join(users[:10])}" + (f" (+{len(users) - 10})" if len(users) > 10 else ""))
    return out


def plan_brief(project: Path, files: list[str], flows: list[str], work: str = "<iş>") -> list[str]:
    """show --for writer|reviewer: işin akışlarını karşılayan FR satırları (kurallarıyla) ve işin dokunduğu varlıkların
    arch/data.yaml dilimi, kayıttan olduğu gibi. Varlık: FR'nin okuduğu ya da yazdığı, akış adımının kullandığı
    (infra/<paket>:<ad>) ya da işin model, repo ve koleksiyon dosyası. Planda olmayan alan, tablo ya da kural yetki dışıdır."""
    rq, dmod, am = _lay().requirements(), _lay().datamodel(), _lay().archmap()
    reqs, rbad = rq.read(project, _lay().NIGHTSHIFT.parse_yaml)
    data, dbad = dmod.read(project, _lay().NIGHTSHIFT.parse_yaml)
    out = [f"  uyarı: {f} okunamadı ({b}); plan dilimi eksik: tahmin etme" for f, b in ((rq.FILE, rbad), (dmod.FILE, dbad)) if b]
    ids = {f.split("#")[0] for f in flows}   # dal eki (#not_found) akışın kendisi
    sat = _lay().satisfies_map(project) if reqs is not None and not rbad else {}
    mine = [r for r in rq.rows(reqs) if any(r["id"] in sat.get(f, []) for f in ids)] if sat else []
    keys: set[str] = set()
    for r in mine:
        keys |= {t.split(".")[0].split("=")[0] for k in ("reads", "writes") for t in rq.targets(r, k)}
    loaded, fbad = am.load_flows(project, _lay().NIGHTSHIFT.parse_yaml)
    specs = {f["id"]: f.get("spec") for f in loaded}
    feats = {f"{am.FLOWS_DIR}/{f.split('.')[0]}/" for f in ids}   # yalnız işin akışlarının dosyaları
    out += [f"  uyarı: {rel}: {msg}; akış adımlarının varlıkları eksik olabilir: tahmin etme"
            for _, rel, msg in fbad if any(rel.startswith(x) for x in feats)]
    for f in ids:   # bozuk akış RQ ve F0 denetimine takılır; dilim yalnız okunabileni alır
        spec = specs.get(f) if isinstance(specs.get(f), dict) else {}
        steps = spec.get("steps") if isinstance(spec.get("steps"), list) else []
        if f in specs and (not isinstance(specs[f], dict) or spec.get("steps") not in (None, steps)):
            out.append(f"  uyarı: akış {f} okunamadı (eşleme ya da steps listesi değil); adımlarının varlıkları eksik: tahmin etme")
        for step in steps:
            use = str(step.get("uses") or "") if isinstance(step, dict) else ""
            if ":" in use:
                keys.add(use.split(":", 1)[1])
    for rel in files:   # işin model, repo ya da koleksiyon dosyası (klasörse içindekiler): sahiplik anahtarı (archmap.dep_key)
        paths = [rel]
        if rel.endswith("/") or (project / rel).is_dir():
            here = Path(rel.rstrip("/")).name in am.DATA_DIRS   # klasör models/ repos/ collections/ ise içi
            paths = [p.relative_to(project).as_posix() for d in am.DATA_DIRS
                     for p in sorted((project / rel).glob("*.py" if here else f"**/{d}/*.py"))]
            paths = list(dict.fromkeys(paths))
        for path in paths:
            parts = path.split("/")
            k = am.dep_key("/".join(parts[parts.index("infra"):]).removesuffix(".py")) if "infra" in parts else None
            if k and ":" in k:
                keys.add(k.split(":", 1)[1])
    if mine:   # işin FR'sindeki hata (ör. olmayan alan): writer satırı plan sanmasın
        ids = {r["id"] for r in mine}
        try:
            bad_rq = [m for fr, m in _lay().fr_errors(project) if ids & fr]
        except _lay().LayoutError as exc:   # show --for çökmez
            bad_rq = [f"denetlenemedi ({exc})"]
        out += [f"  uyarı: gereksinim hatası: {m}; bu satırı plan sayma, nightshift block {work} karar-celiskisi \"<soru>\"" for m in bad_rq]
        raw = reqs.get("rules")
        rules = {str(x.get("id")): x.get("does") for x in (raw if isinstance(raw, list) else []) if isinstance(x, dict)}
        out.append(f"  gereksinimler ({rq.FILE}; işin akışlarını karşılayanlar, olduğu gibi):")
        for r in mine:
            bits = [f"{k}: {', '.join(rq.targets(r, k))}" for k in ("reads", "writes", "uses") if rq.targets(r, k)]
            who = f"{r.get('actor')}" + (f", {r['scope']}" if r.get("scope") else "") + (f", {r['trigger']}" if r.get("trigger") else "")
            out.append(f"    {r['id']} ({who}): {r.get('does')}" + (f"  [{'; '.join(bits)}]" if bits else ""))
            for rid in rq.targets(r, "rules"):
                out.append(f"      kural {rid}: {rules.get(rid, '?')}")
    gaps: list[str] = []
    data_job = any(f"/{d}/" in f"/{rel}" or (project / rel / d).is_dir() for rel in files for d in am.DATA_DIRS)
    if not ids and data_job and data is not None and not dbad:   # veri görevi: kodda henüz olmayan tablo dosyadan çıkmaz
        gaps, names, warn = data_gaps(project, data)
        out += warn
        for n in names:
            keys |= set(dmod.keys_of(n, dmod.entities(data)[n]))
    ents = {n: sp for n, sp in dmod.entities(data).items() if keys & set(dmod.keys_of(n, sp))}
    if gaps:
        out.append("  planla kodun farkı (nightshift layout data-diff; veri görevi bunları kapatır, işine düşeni yaz):")
        out += [f"    {m}" for m in gaps]
    if ents:
        out.append(f"  veri modeli ({dmod.FILE}; planda olmayan alan, tablo ya da kural gerekiyorsa: nightshift block {work} yetki-yok, "
                   "notta 'mimari öneri: …'):")
        out += [f"    {n} ({sp.get('feature')}): {dmod.entity_line(sp)}" for n, sp in ents.items()]
    return out


def data_gaps(project: Path, data: dict) -> tuple[list[str], list[str], list[str]]:
    """Planla kodun farkı (data_problems satırları), farkın andığı varlıklar (mesaj '<varlık>:' ya da '<varlık>.<alan>:' ile
    başlar) ve okuma uyarısı."""
    try:
        cfg = _lay().load(project)
        errs, warns = data_problems(cfg) if not cfg.ts else ([], [])
    except Exception as exc:   # show --for çökmez: rol eksik bağlamı bilir
        return [], [], [f"  uyarı: veri kıyası okunamadı ({exc}); veri görevinin varlıkları eksik: tahmin etme"]
    gaps = [m.removesuffix(" (uyarı)") for _, _, m in errs + warns]
    names = [n for n in _lay().datamodel().entities(data) if any(m.startswith((f"{n}:", f"{n}.")) for m in gaps)]
    return gaps, names, []


def draft_data(project: Path) -> str:
    """layout draft --data: koddaki SQL modellerinden ya da nosql koleksiyonlarından arch/data.yaml taslağı (yazmaz; datamodel.draft). Planlı alanı olan
    data.yaml varsa reddeder: kıyas layout data-diff'in işidir."""
    cfg = _lay().load(project)
    if cfg.ts or str(cfg.manifest.get("profile") or "") not in ("sql", "nosql") or cfg.mapped:
        raise _lay().LayoutError("draft --data yalnız sql ya da nosql profilinde ve standart yerleşimde (koddan model okunur)")
    dmod = _lay().datamodel()
    planned = [n for n, sp in dmod.entities(cfg.data).items() if sp.get("fields")]
    if planned:
        raise _lay().LayoutError(f"{dmod.FILE} planlı alan taşıyor ({', '.join(planned[:5])}): taslak yalnız alansız ya da yokken; "
                          "kodla farkı nightshift layout data-diff verir")
    tables, notes = code_models(cfg)
    manifest_owns = {k: feat for feat, keys in (cfg.manifest.get("owns") or {}).items() for k in keys or []}
    return dmod.draft(tables, notes, cfg.data, manifest_owns)


def edit_list(text: str, block: str, layer: str, change) -> str | None:
    """architecture.yaml '<block>:' altındaki '<layer>: [a, b]' satırını change(öğeler) ile yeniden yazar; satır o blokta
    yoksa None. unplan, register ve resource add ortak kullanır."""
    lines = text.splitlines(keepends=True)
    span = _lay().deploymap().block_span(lines, block)   # bloğun içindeki sütun 0 yorumları da blokta sayılır
    if span is None:
        return None
    begin, end = (sum(len(ln) for ln in lines[:i]) for i in span)
    m = re.compile(rf"(?m)^(\s+{re.escape(layer)}:\s*)\[(.*)\](\s*(?:#.*)?)$").search(text, begin, end)
    if not m:
        return None
    items = change([i.strip() for i in m.group(2).split(",") if i.strip()])
    return text[:m.start()] + f"{m.group(1)}[{', '.join(items)}]{m.group(3)}" + text[m.end():]


VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]*")


def resource_add(project: Path, name: str, kind: str, vias: list[str], envs: list[str], decision: str | None,
                 dry: bool) -> list[str]:
    """layout resource add: kaynak satırı (system.yaml resources), envanterde olmayan via için planned.infra ve kararın
    resources bağı birlikte yazılır. Önce hepsi hesaplanır ve yeniden okunarak doğrulanır; biri olmazsa hiçbir şey yazılmaz."""
    sy, dc, parse = _lay().system(), _lay().decisions(), _lay().NIGHTSHIFT.parse_yaml
    cfg = _lay().load(project)
    if (project / sy.OLD_RESOURCES).is_file() or (not (project / sy.FILE).is_file() and sy.manifest_has_deploy(project, _lay().deploymap())):
        raise _lay().LayoutError(f"kaynak kaydı ya da deploy bloğu eski yerinde ({sy.OLD_RESOURCES}, {_lay().MANIFEST} deploy:); "
                          f"önce nightshift layout migrate (ikisi de {sy.FILE}'a taşınır)")
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise _lay().LayoutError(f"kaynak adı geçersiz: {name} (küçük harf, rakam, - ve _)")
    if not VALUE.fullmatch(kind):
        raise _lay().LayoutError(f"--kind geçersiz: {kind!r} (tek sözcük: harf, rakam, . _ -; örnek postgres, redis, email-api)")
    bad_env = [e for e in envs if not ENV_KEY.fullmatch(e)]
    if bad_env:
        raise _lay().LayoutError(f"--env geçersiz: {', '.join(bad_env)} (büyük harf ortam anahtarı, örnek DATABASE_URL)")
    vias = list(dict.fromkeys(v.strip().removeprefix("infra/").strip("/") for v in vias if v.strip()))
    if not vias:
        raise _lay().LayoutError("--via gerekli: kaynağı kullanan infra paketinin adı")
    for v in vias:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", v):
            raise _lay().LayoutError(f"infra paket adı geçersiz: {v}")
    envs = list(dict.fromkeys(envs))
    path = project / sy.FILE
    data, bad = sy.read(project, parse)
    if bad:
        raise _lay().LayoutError(f"{sy.FILE} {bad}")
    if name in sy.section(data or {}, "resources"):
        raise _lay().LayoutError(f"{name} kaynak kaydında zaten var ({sy.FILE}); satırı elle düzelt")
    want = {"kind": kind, "via": [f"infra/{v}" for v in vias], **({"env": envs} if envs else {})}
    row = "{" + ", ".join(f"{k}: [{', '.join(v)}]" if isinstance(v, list) else f"{k}: {v}" for k, v in want.items()) + "}"
    try:
        new_sy = sy.add_row(sy.raw(path) if path.is_file() else sy.HEAD, name, row, parse, _lay().deploymap())
        after = sy.section(parse(sy.body(new_sy)) or {}, "resources").get(name)
    except ValueError as exc:
        raise _lay().LayoutError(f"{sy.FILE}: kaynak satırı yazılamadı ({exc}); elle ekle") from None
    if not isinstance(after, dict) or {k: ([str(x) for x in v] if isinstance(v, list) else str(v)) for k, v in after.items()} != want:
        raise _lay().LayoutError(f"{sy.FILE}: kaynak satırı güvenle yazılamadı; elle ekle")
    out = [f"{sy.FILE}: resources.{name}" + ("" if path.is_file() else " (dosya açılır)")]
    writes = {path: new_sy}
    plan = [v for v in vias if v not in cfg.inventory.get("infra", []) + cfg.planned.get("infra", [])]
    if plan:
        mpath = getattr(cfg, "manifest_file", None) or _lay().manifest_path(project)
        mtext = mpath.read_text(encoding="utf-8")
        if re.search(r"(?m)^planned:", mtext):
            mtext = edit_list(mtext, "planned", "infra", lambda items: items + plan)
            if mtext is None:
                raise _lay().LayoutError(f"{_lay().MANIFEST}: planned bloğunda 'infra: [...]' satırı yok; ekle ya da paketi önce aç "
                                  f"(nightshift layout scaffold infra {plan[0]})")
        else:
            mtext = mtext.rstrip("\n") + f"\nplanned:\n  infra: [{', '.join(plan)}]\n"
        try:
            got = sy.section(parse(mtext) or {}, "planned")
        except ValueError:
            got = {}
        if not all(v in (got.get("infra") or []) for v in plan):
            raise _lay().LayoutError(f"{_lay().MANIFEST}: planned.infra güvenle yazılamadı; elle ekle")
        writes[mpath] = mtext
        out.append(f"{_lay().MANIFEST}: planned.infra += {', '.join(plan)} (paket kodda açılınca scaffold planned'dan çıkarır)")
    if decision:
        dpath = project / dc.FILE
        dtext = dpath.read_bytes().decode("utf-8-sig") if dpath.is_file() else ""
        try:
            rows = dc.rows_of(dtext, parse)
        except ValueError as exc:
            raise _lay().LayoutError(f"{dc.FILE} okunamadı ({exc})") from None
        index, why = dc.resolve(rows, decision)
        if index is None:
            raise _lay().LayoutError(f"--decision {decision}: {why}; önce kararı yaz (insan onayıyla)")
        try:
            writes[dpath] = dc.add_resource(dtext, index, name, parse)
        except ValueError as exc:
            raise _lay().LayoutError(str(exc)) from None
        out.append(f"{dc.FILE}: {dc.label(rows[index])} resources += {name}")
        if not dc.valid([rows[index]]):
            out.append(f"uyarı: {dc.label(rows[index])} geçerli değil ({dc.status(rows[index])}); kaynak geçerli bir kararla bağlanmalı")
    if dry:
        return ["--dry-run: aşağıdakiler yazılacak, hiçbir şey yazılmadı"] + out
    for p_, body in writes.items():
        p_.parent.mkdir(parents=True, exist_ok=True)
        p_.write_text(body, encoding="utf-8")
    return out + ["yazıldı; sonra nightshift layout check (kod okumuyorsa ortam anahtarı uyarısı beklenir)"]


def decision_problems(project: Path) -> tuple[list[Violation], list[Violation]]:
    """DC: karar kimliği bozuk ya da iki kararda (hata); superseded_by, resources ya da requirements bilinmeyen yere gidiyor (uyarı)."""
    rows, bad = _lay().NIGHTSHIFT.read_decisions_file(project / _lay().decisions().FILE)
    if bad or not rows:
        return [], []
    res, rbad = read_resources(project)
    data, qbad = _lay().requirements().read(project, _lay().NIGHTSHIFT.parse_yaml)
    frs = None if qbad or data is None else {str(r.get("id")) for r in _lay().requirements().rows(data)}
    scopes = set(_lay().app_scopes(project))   # uygulama klasörünün kendi dosyasında kapsam listesi bilinmez (apps kökte yazılı): yalnız biçim denetlenir
    ctr = _lay().contract_rules(project)[0]
    errs, warns = _lay().decisions().problems(rows, None if rbad or res is None else set(res), frs, scopes or None, set(ctr) or None)
    return [("DC", _lay().decisions().FILE, m) for m in errs], [("DC", _lay().decisions().FILE, m + " (uyarı)") for m in warns]


def phase_due(project: Path, pid: str):
    """Faz P<n> kapanırken kodda olması gereken varlık ve alanlar: fazı (onu ilk yazan FR'nin fazı) n ya da öncesi olanlar;
    boş bırakılabilen alanı açıkça sonraki fazda yazılan alan sayılmaz. requirements.yaml yoksa hiçbiri."""
    rq = _lay().requirements()
    data, bad = rq.read(project, _lay().NIGHTSHIFT.parse_yaml)
    if data is None or bad:
        return lambda _e, _f: False
    n, (first, field_first, _) = int(pid[1:]), rq.first_phases(rq.rows(data))
    return lambda e, f: first.get(e, n + 1) <= n and (f is None or field_first.get((e, f), first[e]) <= n)


def code_models(cfg: Cfg) -> tuple[list[dict], list[str]]:
    """Koddaki veri modelleri, profilin okuyucusuyla: sql modeller, nosql koleksiyonlar (aynı kayıt biçimi)."""
    dmod = _lay().datamodel()
    return dmod.code_collections(cfg.src) if str(cfg.manifest.get("profile") or "") == "nosql" else dmod.code_tables(cfg.src)


def migration_gap(cfg: Cfg, files: list[str]) -> str | None:
    """sql: değişen dosyalarda model (models/ klasörü, datamodel'in tanıdığı yer) var ama göç (alembic klasörü:
    migrations/ ya da versions/) yok. Uyarıdır: göçsüz model değişikliği de olur."""
    if cfg.ts or str(cfg.manifest.get("profile") or "") != "sql":
        return None
    models = sorted((f for f in files if f.endswith(".py") and Path(f).parent.name == "models"), key=lambda f: f.endswith("__init__.py"))
    if not models or any({"migrations", "versions"} & set(Path(f).parts) for f in files):
        return None
    return (f"model değişti ({', '.join(models[:3])}) ama göç dosyası yok: yeni tablo ya da alan göçsüz canlıya çıkmaz "
            "(alembic revision --autogenerate; ortam kapısının migrate adımı alembic check ile biterse faz kapısı yakalar)")


def alembic_check_missing(cfg: Cfg) -> str | None:
    """sql: ortam kapısı göç adımı alembic check koşmuyorsa model ile göç ayrışması kapıda yakalanmaz (uyarı)."""
    migrate = str(((cfg.manifest.get("tests") or {}).get("env") or {}).get("migrate") or "")
    if (str(cfg.manifest.get("profile") or "") != "sql" or not migrate
            or re.search(r"\balembic(\s+-\S+(\s+[^-\s]\S*)?)*\s+check(?![\w./-])", migrate)   # alt komuttan önce yalnız seçenek (-c x.ini)
            or _lay().alembic_ini(cfg) is None):
        return None
    return ("model değişip göç yazılmadıysa faz kapısı fark etmez: architecture.yaml tests.env.migrate adımının sonuna "
            "`&& alembic check` ekle")


def data_problems(cfg: Cfg, phase: str | None = None) -> tuple[list[Violation], list[Violation]]:
    """DM: arch/data.yaml biçimi, owns'un iki yerde durması ve (sql, standart yerleşim) koddaki tablolarla kıyas.
    Planlı ama kodda olmayan uyarıdır (phase verilirse o faza kadar planlanmış olan hatadır); kodda olup planda olmayan
    ve farklı olan hatadır."""
    dmod, data = _lay().datamodel(), cfg.data
    if data is None or cfg.ts:
        return [], []
    errs = dmod.problems(data, cfg.inventory.get("features", []) + cfg.planned.get("features", []))
    if cfg.manifest.get("owns"):
        errs.append(f"sahiplik iki yerde: {_lay().MANIFEST} owns ve {dmod.FILE}; nightshift layout migrate owns'u data.yaml'a taşır")
    warns: list[str] = []
    if str(cfg.manifest.get("profile") or "") not in ("sql", "nosql") or cfg.mapped:
        warns.append("kod kıyası yalnız sql ya da nosql profilinde ve standart yerleşimde (eşlemeli proje okunmaz)")
    elif not errs:
        tables, notes = code_models(cfg)
        e2, w2 = dmod.diff(data, tables, phase_due(cfg.project, phase) if phase else None)
        errs += e2
        warns += w2 + [f"okunamadı: {n}" for n in notes]
    gap = alembic_check_missing(cfg)
    if gap:
        warns.append(gap)
    return [("DM", dmod.FILE, m) for m in errs], [("DM", dmod.FILE, m + " (uyarı)") for m in warns]


def data_diff(project: Path, phase: str | None = None) -> tuple[list[str], int]:
    """layout data-diff: planlı veri modeli ile koddaki tablolar; (satırlar, hata sayısı). phase: faz kapısı kıyası."""
    cfg = _lay().load(project)
    dmod, data = _lay().datamodel(), cfg.data
    if data is None:
        return [f"{dmod.FILE} yok: veri kıyası kapalı (isteğe bağlı; planlı veri modeli yazılınca açılır)"], 0
    if cfg.ts:
        raise _lay().LayoutError("data-diff yalnız backend için")
    errs, warns = data_problems(cfg, phase)
    ents = dmod.entities(data)
    planned = sum(1 for s in ents.values() if s.get("fields"))
    out = [f"{dmod.FILE}: {len(ents)} varlık ({planned} alanlı, kıyasa giren) · {len(errs)} hata · {len(warns)} uyarı"
           + ("; dosya boş: her tablo için önce {feature: <sahip>} satırı yaz, alanları sonra ekle" if not ents and not dmod.problems(data, []) else "")]
    out += [f"  hata: {m}" for _, _, m in errs]
    out += [f"  uyarı: {m.removesuffix(' (uyarı)')}" for _, _, m in warns]
    if not errs and not warns:
        out.append("  plan ve kod eşit")
    return out, len(errs)


def compose_services(project: Path) -> list[tuple[str, dict]]:
    dm = _lay().deploymap()
    paths = sorted((project / dm.ROOT / "docker").glob("compose*.y*ml")) + sorted(project.glob("*compose*.y*ml"))
    return [(p.relative_to(project).as_posix(), sv) for p in paths for sv in dm.services_in(p.read_text(encoding="utf-8", errors="replace"))]
