"""layout komut satırı: alt komutlar, özellik görünümü ve çıkış kodları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("cli.bind(layout) çağrılmadı")
    return LAYOUT


def feature_view(root: Path, name: str) -> list[str]:
    """Bir özelliğin iki uygulamadaki görünümü (issue #5): backend'in FR'leri ve akışları, onları çağıran frontend widget'ları,
    eksikler. Bağlar türetilir: FR'nin `feature` alanı, akışın feature klasörü, widget'ın `calls.*.endpoint`'i akışın girişi.
    root: depo kökü (kökte bildirim yoksa planın uygulaması backend sayılır)."""
    arch = _lay().plan_root(root)
    parse = _lay().NIGHTSHIFT.parse_yaml
    flows = [f for f in _lay().archmap().load_flows(arch, parse)[0] if f["feature"] == name and isinstance(f["spec"], dict)]
    rq = _lay().requirements()
    data, bad = rq.read(arch, parse)
    if bad:
        raise _lay().LayoutError(f"arch/requirements.yaml okunamadı: {bad}")
    frs = [r for r in rq.rows(data) if str(r.get("feature")) == name]
    if not flows and not frs:
        known = sorted({f["feature"] for f in _lay().archmap().load_flows(arch, parse)[0]} | {str(r.get("feature")) for r in rq.rows(data) if r.get("feature")})
        raise _lay().LayoutError(f"özellik yok: {name}" + (f" (bilinen: {', '.join(known)})" if known else " (akış ve gereksinim yok)"))
    sat = _lay().satisfies_map(arch)
    satisfied = {fr: f["id"] for f in flows for fr in sat.get(f["id"], [])}
    um = _lay().uimap()
    entries = {um.norm_ep(str(f["spec"].get("entry"))): f for f in flows if um.ENDPOINT.match(str(f["spec"].get("entry") or ""))}
    out, gaps = [f"özellik {name}  (backend {arch.relative_to(root).as_posix() if arch != root else '.'})"], []
    out.append("gereksinimler:" + ("" if frs else " yok (arch/requirements.yaml'da feature: " + name + " satırı yok)"))
    for r in frs:
        flow = satisfied.get(str(r.get("id")))
        out.append(f"  {r.get('id')} [{r.get('phase') or '-'}] {r.get('does')}  — " + (f"akış {flow}" if flow else "karşılayan akış yok"))
        if not flow:
            gaps.append(f"{r.get('id')} henüz hiçbir akışça karşılanmıyor")
    out.append("akışlar:" + ("" if flows else " yok"))
    for f in flows:
        out.append(f"  {f['id']}  giriş {f['spec'].get('entry') or '-'}")
    out.append("frontend:")
    seen_widget = set()
    for d in [*_lay().app_roots(root), *([root] if _lay().has_manifest(root) else [])]:
        if _lay().app_standard(d) != "frontend":
            continue
        rel = d.relative_to(root).as_posix() or "."
        try:
            ui = _lay().ui_project(_lay().load(d))
        except _lay().LayoutError as exc:
            out.append(f"  {rel}: okunamadı ({exc})")
            continue
        for w in ui.widgets:
            calls = (ui.contract(w)[0] or {}).get("calls")
            for n, c in (calls.items() if isinstance(calls, dict) else ()):
                flow = entries.get(um.norm_ep(str(c.get("endpoint", "")))) if isinstance(c, dict) else None
                if flow:
                    out.append(f"  {rel}  widgets.{w}  {n}: {c.get('endpoint')} → {flow['id']}")
                    seen_widget.add(flow["id"])
    if not seen_widget:
        out.append("  hiçbir widget bu özelliğin ucunu çağırmıyor")
    gaps += [f"{f['id']} ({f['spec'].get('entry')}): hiçbir widget çağırmıyor (bilgi)" for f in flows
             if um.ENDPOINT.match(str(f["spec"].get("entry") or "")) and f["id"] not in seen_widget]
    out.append("eksikler:" + ("" if gaps else " yok"))
    out += [f"  {g}" for g in gaps]
    return out


def main(argv: list[str], project: Path) -> int:
    p = argparse.ArgumentParser(prog="nightshift layout", description=_lay().__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="yerleşim ve import kurallarını denetle")
    c.add_argument("--json", action="store_true")
    c.add_argument("--since", metavar="REF", help="ayrıca bu commit'ten beri değişen dosyalardaki hataları ayrı say (işin payı; çıkış kodu değişmez)")
    s = sub.add_parser("scaffold", help="paketi doğru yerde aç ve envantere yaz")
    s.add_argument("layer")
    s.add_argument("name")
    s.add_argument("--kind")
    s.add_argument("--traits", help="infra istemcisinin rol dosyaları, virgülle: errors,types,parse,credentials,verify (issue #13)")
    s.add_argument("--position", choices=["first", "last"], default="first", help="sıralı katmanda yer (first: diğerlerini kullanabilir)")
    s.add_argument("--purpose", help="paketin amacı, tek cümle (__init__ docstring'i; verilmezse yer tutucu kalır, D1)")
    a = sub.add_parser("anchor", help="çapa: proje haritası; hedef verilirse paketin ayrıntısı")
    a.add_argument("target", nargs="?", help="katman/paket (ör. features/billing)")
    a.add_argument("concept", nargs="?", help="yalnız bu kavramın akışları ayrıntılı (ör. orders); büyük feature'da")
    a.add_argument("--files", action="store_true", help="kavram haritası olan feature'da dosya listesini de göster")
    v = sub.add_parser("verify", help="akış kontrol listesi (niyet = kod = test)")
    v.add_argument("target", nargs="*", help="akış kimlikleri ya da feature'lar (ör. identity.identity.register identity.password billing); boşsa hepsi")
    v.add_argument("--run", action="store_true", help="her dalın testini koş (tests.run)")
    v.add_argument("--base", help="bu git ref'ten bu yana değişen paketleri kullanan akışları da ekle")
    v.add_argument("--behavior", action="store_true", help="imzası aynı, davranışı değişen iş: değişen paketin kullanıcıları geçişli eklenir")
    v.add_argument("--json", action="store_true")
    v.add_argument("--all", action="store_true", help="tam akışları ve ✓ satırlarını da göster (varsayılan: yalnız eksikler)")
    fl = sub.add_parser("flow", help="tek akış dosya açmadan: niyet, giriş (kodda nerede), servis, adımlar, dallar ve testleri")
    fl.add_argument("target", help="akış kimliği (ör. billing.catalog.admin.create_plan); sonu ya da başı tek akışa denk gelirse yeter")
    fl.add_argument("--part", choices=["intent", "entry", "steps", "outcomes"], help="yalnız bu bölüm (outcomes: dallar ve testleri)")
    au = sub.add_parser("audit", allow_abbrev=False, help="harita denetimi: yapı, kapsam, niyet = kod, test bağı ve kartlar tek raporda (script; token harcamaz)")
    au.add_argument("target", nargs="?", help="yalnız bu feature (ör. billing)")
    au.add_argument("--details", action="store_true", help="her bulguyu dosya:satır ile listele")
    au.add_argument("--write-tests", action="store_true", help="dalı sınayan tek test bulunan 'test: eksik' satırlarına o testi yaz")
    pl = sub.add_parser("plan", help="akışların kodda eksik kalanları, inşa sırasıyla")
    pl.add_argument("target", nargs="?")
    im = sub.add_parser("impact", help="değişen dosyaların etkilediği paketler, akışlar ve koşulacak testler")
    im.add_argument("files", nargs="*", help="proje-göreli yollar (boşsa git diff)")
    im.add_argument("--base", help="karşılaştırılacak git ref (yüzey değişimi için)")
    im.add_argument("--behavior", action="store_true", help="imzası aynı, davranışı değişen iş: değişen paketin kullanıcıları geçişli eklenir")
    im.add_argument("--json", action="store_true")
    o = sub.add_parser("ownership", help="haritadan risk alanları taslağı (.claude/ownership.yaml); --write yoksa yalnız basar")
    og = o.add_mutually_exclusive_group()
    og.add_argument("--write", action="store_true", help="dosya yoksa yaz (insan gözden geçirir)")
    og.add_argument("--gates", action="store_true", help="var olan dosyada kapısız alana taslağın lint ve test satırlarını ekle")
    og.add_argument("--refresh", action="store_true", help="üretilmiş taslağı haritadan yeniden yaz; elle düzenlenmiş dosyaya dokunmaz")
    b = sub.add_parser("baseline", help="mevcut ihlalleri taban listesine yaz (yalnız küçülür)")
    b.add_argument("--accept-growth", action="store_true", help="listeyi büyüt (insan kararı)")
    b.add_argument("--list", action="store_true", help="yazmadan listele: kural ve pakete göre sayılar")
    b.add_argument("--details", action="store_true", help="--list ile: her kaydı tek tek bas")
    sub.add_parser("map", help="sistem haritası (Mermaid): uygulamalar, süreçler, kaynaklar ve aralarındaki bağlar. Yazmaz")
    mu = sub.add_parser("mutate", help="etkinlik: fonksiyonlara küçük mutasyon uygula, testler fark etmezse yaşadı diye bas (dosya yerinde değişir, geri yazılır)")
    mu.add_argument("targets", nargs="+", help="proje-göreli dosyalar ya da katman/paket (ör. features/accounts)")
    mu.add_argument("--since", metavar="REF", help="yalnız bu commit'ten beri değişen satırlara değen fonksiyonlar")
    mu.add_argument("--limit", type=int, default=20, help="en çok bu kadar mutasyon (fonksiyonlar arasında sırayla)")
    mu.add_argument("--minutes", type=float, default=10, help="toplam süre sınırı")
    mu.add_argument("--json", action="store_true")
    rq = sub.add_parser("reqs", help="onay ekranının ham bilgisi: rol başına yetenekler (fazıyla), faz başına FR sayısı, veri özeti, "
                        "kişisel veriyi kim görür, geri alınmaz ve açık kararlar, varsayımlar. Yazmaz")
    rq.add_argument("--phase", help="yalnız bu fazın FR'leri ve dokundukları varlıklar")
    rq.add_argument("--evidence", action="store_true", help="kanıt haritası: FR → akış → dal → test (dosya:satır) ve lib/infra işlemi → "
                    "çağıran akışlar → FR'ler, dört seviye; boşlukları işaretler")
    rq.add_argument("package", nargs="?", help="--evidence ile: işlem bölümünü bu pakete süz (ör. infra/store)")
    rq.add_argument("--json", action="store_true", help="--evidence ile: JSON")
    dd = sub.add_parser("data-diff", help="planlı veri modeli (arch/data.yaml) ile koddaki tablolar: kodda olmayan, planda olmayan, farklı (tip, null, unique, ref, on_delete, enum). Yazmaz")
    dd.add_argument("--phase", help="faz kapısı: fazı bu faz ya da öncesi olan (requirements.yaml'dan) varlığın kodda olmaması da hata")
    ra = sub.add_parser("resource", help="kaynak kaydı: resource add <ad> --kind .. --via .. [--env ..] [--decision D-xxxx]")
    ra.add_argument("action", choices=["add"])
    ra.add_argument("name", help="kaynak adı (küçük harf; örnek db, mail)")
    ra.add_argument("--kind", required=True, help="kaynak türü, tek sözcük (postgres, redis, email-api)")
    ra.add_argument("--via", action="append", required=True, help="infra paketi (tekrarlanabilir)")
    ra.add_argument("--env", action="append", default=[], help="bağlantı ortam anahtarı (tekrarlanabilir)")
    ra.add_argument("--decision", help="kaynağı bağlayan kararın kimliği ya da konusu")
    ra.add_argument("--dry-run", action="store_true")
    mg = sub.add_parser("migrate", help="eski düzeni taşır: arch/resources.yaml ve deploy bloğu arch/system.yaml'a, kararlara kimlik, paket içindeki göçler src ile aynı seviyedeki migrations/'a")
    mg.add_argument("--dry-run", action="store_true")
    sy = sub.add_parser("system", help="dış kaynaklar (arch/system.yaml ya da arch/resources.yaml): kaynak → infra paketi → kullananlar → ortam anahtarı → compose; sapmalar. Yazmaz")
    sy.add_argument("--resource", metavar="AD", help="yalnız bu kaynak")
    i = sub.add_parser("init", help="architecture.yaml kur")
    i.add_argument("standard")
    i.add_argument("--profile")
    i.add_argument("--root")
    i.add_argument("--discover", action="store_true", help="var olan projeden envanter, sıra, profil ve sahiplik çıkar")
    sub.add_parser("openapi", help="*In/*Out sınıflarından OpenAPI bileşenleri (x-contract CT kimliği; paths boş, onay schema karşılaştırmasında)")
    ft = sub.add_parser("feature", help="özellik görünümü: FR'ler, akışlar, onları çağıran frontend widget'ları, eksikler (depo kökünden)")
    ft.add_argument("name")
    for name, helptext in (("api", "paketin dışa açık yüzeyi imzalarıyla (dosya açmadan kullanmak için)"),
                           ("find", "bir ad nerede: sınıf, metot, uç, akış, hata kodu, kayıt anahtarı, test -> dosya:satır"),
                           ("errors", "feature'ın hata kodları: değer, HTTP durumu, atıldığı yer, akış dalı ve testi")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("target")
        if name == "api":
            x.add_argument("name", nargs="?", help="yalnız bu sınıf ya da fonksiyon (büyük pakette)")
    f = sub.add_parser("facts", help="arch/entries, auth, tests, runtime dosyalarını koddan yeniden üret")
    f.add_argument("--run", nargs="*", metavar="TÜR", help="bu test türlerini koş ve tests.yaml verified'a yaz (boşsa hepsi)")
    sub.add_parser("packages", help="paket kartları okuma sırasıyla: durum (bekliyor, onaylandı, bayat) ve sıradaki")
    rv = sub.add_parser("review", help="paketi ya da akışı gözden geçirildi işaretle (insan kararı; tarih ve kaynak özeti yazılır)")
    rv.add_argument("package", help="katman/paket (ör. lib/auth) ya da akış kimliği (ör. billing.reconcile.run)")
    rv.add_argument("--state", choices=["doğru", "yanlış", "bilmiyorum"], help="akış için: kullanıcının cevabı (akışta zorunlu)")
    rv.add_argument("--note", default="", help="akış için: kullanıcının kararları, kısa (ör. \"rapor her koşuda gider: böyle kalsın\")")
    fd = sub.add_parser("flow-diff", help="akış dosyalarındaki değişiklik yalnız açıklama mı (summary, do, note): "
                                          "niyet değiştiyse (dal, hata kodu, giriş, test, paket) 1 ile çıkar")
    fd.add_argument("--base", default="HEAD", help="karşılaştırılacak git ref (varsayılan HEAD: commit'lenmemiş değişiklik)")
    rs = sub.add_parser("reviews", help="akışların gözden geçirme durumu: bakılmadı, doğru, yanlış, bilmiyorum, bayat")
    rs.add_argument("target", nargs="?", help="feature ya da akış (ör. billing)")
    rs.add_argument("--rehash", action="store_true", help="eski sürümün kayıtlarını yeni özete çevir (açıklama yazmadan önce; "
                                                          "yalnız bakıldığından beri değişmemiş akışlar)")
    sub.add_parser("flows-migrate", help="eski arch/flows/<feature>.yaml dosyalarını <feature>/<kavram>.yaml düzenine böl, "
                                         "iç içe klasörleri noktalı dosya adına (<kavram>.<alt>.yaml) taşı; "
                                         "değişen kimlikleri basar, taban listesini yeni yollara çevirir")
    sub.add_parser("deploy", help="dağıtım haritası: senaryo, ortamlar, dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri (yazmaz)")
    di = sub.add_parser("deploy-init", help="deploy: bloğunu yaz ve eksik zorunlu dosyaların iskeletini aç (insan kararı; var olan dosyaya dokunmaz)")
    di.add_argument("scenario", choices=["single", "local-prod", "staged"])
    di.add_argument("--env", action="append", default=[], help="isteğe bağlı ortam (staged: qa)")
    di.add_argument("--edge", action="append", choices=["nginx", "cloudflare", "none"], help="verilmezse eski bloktaki kalır; none: kenar yok")
    di.add_argument("--monitoring", action=argparse.BooleanOptionalAction, default=None, help="verilmezse eski bloktaki kalır")
    di.add_argument("--app", action="append", help="uygulama klasörü; verilmezse eski bloktan, yoksa kökte Dockerfile'ı olan klasörler ve kaynak kökünün klasörü (çok uygulamalı depoda paket tanımı olanlar da)")
    di.add_argument("--dry-run", action="store_true", help="yazmadan ne yazılacağını göster")
    d = sub.add_parser("draft", help="var olan koddan akış taslağı (arch/flows/<feature>/<kavram>.yaml) üret; yazmaz, ekrana basar")
    d.add_argument("feature", nargs="?", help="feature adı; --sync ile akış kimliği (<feature>.<kavram>.<ad>)")
    d.add_argument("--data", action="store_true", help="koddaki SQL modellerinden ya da nosql koleksiyonlarından arch/data.yaml taslağı (yazmaz; keşifle gelen projede)")
    d.add_argument("--sync", action="store_true",
                   help="tek akışın adımlarını koddan yeniden yazar (do/note/writes korunur; giriş, dallar, testler değişmez)")
    args = p.parse_args(argv)
    try:
        if args.cmd == "check":
            # manifest yokken (şekillendirme kurulumdan önce) yalnız gereksinimler denetlenir
            bare = not _lay().manifest_path(project).exists() and (project / _lay().requirements().FILE).is_file()
            errors, warns = _lay().requirement_problems(project) if bare else _lay().check(project)
            cfg = None if bare else _lay().load(project)
            defer = _lay().gate_defer()   # nightshift gate: girişi üst görevde yazılacak akışın HTTP durumu (F8) bu işin hatası değil
            held = [(e, o) for e in errors if e[0] == "F8" and (o := _lay().deferred_flow(e[1], defer))]
            errors = [e for e in errors if not any(e is h for h, _ in held)]
            if not args.json:
                for (r, path, msg), o in held:
                    print(f"ertelendi [{r}] {path} → {o}: {msg}")
            if bare and not args.json:
                for kind, rows in (("HATA  ", errors), ("uyarı ", warns)):
                    for r, path, msg in rows:
                        print(f"{kind} [{r}] {path}: {msg}")
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı ({_lay().MANIFEST} yok: yalnız gereksinimler denetlendi)")
            if bare:
                if args.json:
                    print(json.dumps({"root": None, "errors": errors, "warnings": warns, "baseline": 0}, ensure_ascii=False, indent=2))
                return 1 if errors else 0
            if args.json:
                src = cfg.src.relative_to(project).as_posix()   # kod yolları bu köke göredir
                print(json.dumps({"root": src, "errors": errors, "warnings": warns, "baseline": getattr(_lay().check, "hidden", 0)}, ensure_ascii=False, indent=2))
            else:
                if cfg.mapped:
                    _lay().list_files(cfg)
                # tek akış (stdout): hatalar önce, sonra uyarılar; '| grep' hiçbirini kaçırmaz
                # eşlemeli yerleşimde önce mantıksal yol gerçeğe çevrilir, sonra proje kökünün öneki eklenir
                for r, path, msg in errors:
                    print(f"HATA   [{r}] {_lay().repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                for r, path, msg in warns:
                    print(f"uyarı  [{r}] {_lay().repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                base = getattr(_lay().check, "hidden", 0) if not cfg.ts else 0
                tail = f" · tabanda {base} eski hata (nightshift layout baseline --list)" if base else ""
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı{tail}")
                if args.since:
                    proc = subprocess.run(["git", "diff", "--name-only", "--relative", "--no-renames", args.since], cwd=project, capture_output=True, text=True)
                    if proc.returncode != 0:
                        raise _lay().LayoutError(f"--since {args.since}: {proc.stderr.strip()[:200]}")
                    extra = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=project, capture_output=True, text=True).stdout
                    changed = set(proc.stdout.split()) | set(extra.split())
                    mine = [e for e in errors if _lay().repo_path(cfg, cfg.show(e[1])) in changed]
                    print(f"işin payı (--since {args.since}): değişen {len(changed)} dosyada {len(mine)} hata; kalan {len(errors) - len(mine)} hata bu dosyaların dışında (önceden kalma)")
                    for r, path, msg in mine:
                        print(f"  [{r}] {_lay().repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                if base and errors and not cfg.ts:
                    known = {r for r, _, _ in _lay().archmap().load_baseline(cfg)}
                    dep = getattr(_lay().check, "deploy_codes", set())
                    fresh = sorted({r for r, _, _ in errors} - known - dep - {"SY", "DC"})   # tabana hiç girmeyen kodlar
                    if fresh:   # sürüm yükseltmesi yeni kural getirdiyse kullanıcı ne yapacağını bilsin
                        print(f"not: {', '.join(fresh)} tabanda hiç yok; nightshift sürümü yeni kural getirdiyse bu eski kod demektir. "
                              "Tabana almak insan kararıdır: nightshift layout baseline --accept-growth (ya da önce düzelt)")
                if any(r == "SY" for r, _, _ in errors):
                    print("not: SY tabana girmez. Düzeltmek: " + ("nightshift layout migrate ya da kopyalardan birini elle sil (insan onayıyla)"
                          if getattr(_lay().check, "sy_source", False) else "arch/system.yaml'ı düzelt (insan onayıyla; docs/arch-files.md#archsystemyaml)"))
                if any(r == "DC" for r, _, _ in errors):
                    print("not: DC (karar kimliği) tabana girmez. Düzeltmek: arch/decisions.yaml'da kimliği düzelt (insan onayıyla)")
                if dep := sorted({r for r, _, _ in errors} & getattr(_lay().check, "deploy_codes", set())):
                    print(f"not: dağıtım kuralları ({', '.join(dep)}) tabana girmez (deploy bloğu bir tercihtir). Düzeltmek: "
                          "nightshift layout deploy taşıma önerilerini ayrı bir dağıtım işinde uygula (nightshift:deployer)")
            return 1 if errors else 0
        if args.cmd == "feature":
            print("\n".join(feature_view(project, args.name)))
            return 0
        if args.cmd == "openapi":
            cfg = _lay().load(project)
            if cfg.ts:
                raise _lay().LayoutError("openapi frontend için yok; sözleşme backend schema.py sınıflarındadır")
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in _lay().list_files(cfg)}
            print(json.dumps(_lay().derive_openapi(files), ensure_ascii=False, indent=2))
            return 0
        if args.cmd in ("anchor", "flow", "verify", "plan", "impact", "api", "find", "errors", "system"):
            return _lay().code_command(project, args)
        if args.cmd == "audit":
            cfg = _lay().load(project)
            if cfg.ts:
                raise _lay().LayoutError("audit frontend için yok; nightshift layout verify kullan")
            res_check = _lay().check(project)
            am, aud = _lay().archmap(), _lay().archaudit()
            proj = am.Project(cfg, _lay().list_files(cfg))
            try:
                res = aud.audit(proj, am, _lay().archfacts(), res_check, args.target)
            except ValueError as exc:
                raise _lay().LayoutError(f"audit: {exc}") from None
            if args.write_tests:
                done, skipped = aud.write_tests(proj, res)
                for line in done:
                    print(cfg.show(f"yazıldı  {line}"))
                for line in skipped:
                    print(cfg.show(f"yazılamadı  {line}  (dal satırı bulunamadı ya da test değeri eksik değil: elle yaz)"))
                print(f"audit: {len(done)} dal testine bağlandı (kapsam: {args.target or 'bütün proje'}); git diff ile gözden geçir, sonra nightshift layout facts")
                return 0
            print("\n".join(cfg.show(x) for x in aud.render(res, args.details)))
            return 0
        if args.cmd == "baseline":
            if args.details and not args.list:
                raise _lay().LayoutError("--details yalnız --list ile")
            print("\n".join(_lay().baseline_list(project, args.details)) if args.list else _lay().baseline(project, args.accept_growth))
            return 0
        if args.cmd == "flows-migrate":
            cfg = _lay().load(project)
            try:
                moved, renamed, refs = _lay().archmap().migrate_flows(cfg)
            except ValueError as exc:
                raise _lay().LayoutError(f"flows-migrate: {exc}") from None
            if not moved:
                print("flows-migrate: eski düzende akış dosyası yok")
                return 0
            for old, new in moved:
                print(f"{old} -> {', '.join(new)}")
            if renamed:
                print(f"kimliği değişen {len(renamed)} akış (düz feature: kavram = feature adı):")
                for o, n in renamed.items():
                    print(f"  {o} -> {n}")
            for rel in refs:
                print(f"uyarı: {rel} eski kimlik geçiriyor; elle güncelle")
            print("sonra: nightshift layout facts (türetilen dosyalar yeni kimlikleri alır), nightshift layout check")
            return 0
        if args.cmd == "ownership":
            if (args.gates and (args.write or args.refresh)) or (args.write and args.refresh):
                raise _lay().LayoutError("ownership: --write, --gates ve --refresh birlikte kullanılmaz")
            out = (_lay().fill_gates(project) if args.gates else _lay().write_ownership(project, refresh=True) if args.refresh
                   else _lay().write_ownership(project) if args.write else [_lay().ownership_draft(project)[0]])
            print("\n".join(out))
            return 0
        if args.cmd == "scaffold":
            traits = tuple(t.strip() for t in (args.traits or "").split(",") if t.strip())
            for line in _lay().scaffold(project, args.layer, args.name, args.kind, args.position, args.purpose, traits):
                print(line)
            return 0
        if args.cmd == "facts":
            cfg = _lay().load(project)
            am, af = _lay().archmap(), _lay().archfacts()
            proj = am.Project(cfg, _lay().list_files(cfg))
            if _lay().work_worktree(cfg):   # iş worktree'si: yazılırsa dal kapsam dışı dosya taşır, kapanış reddeder
                stale = [rel for rel, text in af.build(proj, am).items()
                         if not (project / rel).exists() or (project / rel).read_text(encoding="utf-8") != text]
                print("facts: iş worktree'sinde türetilen dosyalar yazılmaz; kapanışta ana dalda yenilenir"
                      + (f". Değişecekler: {', '.join(stale)}" if stale else ". Değişecek dosya yok"))
                if args.run is not None:
                    print("facts --run: testler koşulmadı (doğrulanmış test sayıları ana dalda yazılır)", file=sys.stderr)
                    return 1
                return 0
            if args.run is not None:
                root = am.tests_root(cfg)
                kinds = args.run or sorted(d.name for d in root.iterdir() if d.is_dir() and any(d.rglob("test_*.py")))
                path = project / "arch/tests.yaml"
                base, verified = af.split_verified(path.read_text(encoding="utf-8")) if path.exists() else ("", "")
                rows = {line.split(":")[0].strip(): line for line in verified.splitlines()[1:] if line.startswith("  ")}
                for k in kinds:
                    rows[k] = af.run_kind(proj, am, k)
                    print(rows[k].strip())
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(af.tests_doc(proj, am, "verified:\n" + "\n".join(rows[k] for k in sorted(rows))), encoding="utf-8")
            changed = af.write(proj, am)
            print("facts: " + (", ".join(changed) + " yenilendi" if changed else "hepsi güncel"))
            return 0
        if args.cmd == "flow-diff":
            lines, changed = _lay().flow_diff(project, args.base)
            for line in lines:
                print(line)
            return 1 if changed else 0
        if args.cmd in ("packages", "review", "reviews"):
            cfg = _lay().load(project)
            am, af = _lay().archmap(), _lay().archfacts()
            proj = am.Project(cfg, _lay().list_files(cfg))
            if args.cmd == "reviews" and args.rehash:
                try:
                    n = af.rehash_reviews(proj, am, args.target)
                except ValueError as exc:
                    raise _lay().LayoutError(str(exc))
                print(f"reviews: {n} kayıt yeni özete çevrildi" if n else "reviews: çevrilecek eski kayıt yok")
                return 0
            if args.cmd == "reviews":
                try:
                    rows = af.flow_review_states(proj, am, args.target)
                except ValueError as exc:
                    raise _lay().LayoutError(str(exc))
                if not rows:
                    raise _lay().LayoutError(f"akış yok: {args.target or '(proje)'}")
                count = {}
                for _, st, _, _ in rows:
                    count[st] = count.get(st, 0) + 1
                done = count.get("doğru", 0)
                print(f"akışlar: {len(rows)} · doğru {done} · " + " · ".join(
                    f"{k} {count[k]}" for k in ("yanlış", "bilmiyorum", "bayat", "bakılmadı") if count.get(k)))
                for ident, st, at, note in rows:
                    print(f"  {st:10} {ident}" + (f"  {at}" if at else "") + (f"  {note}" if note else ""))
                return 0
            if args.cmd == "review" and proj.flow(args.package):
                from datetime import date
                if not args.state:
                    raise _lay().LayoutError("akış için --state doğru|yanlış|bilmiyorum gerekir (kullanıcının cevabı)")
                try:
                    path = af.record_review(proj, am, args.package, args.state, args.note, date.today().isoformat())
                except ValueError as exc:
                    raise _lay().LayoutError(str(exc))
                print(f"{args.package}: {args.state} ({path})")
                return 0
            if args.cmd == "review":
                from datetime import date
                if args.state or args.note:
                    raise _lay().LayoutError(f"akış yok: {args.package} (--state ve --note yalnız akış içindir)")
                try:
                    print(f"onaylandı: {af.approve(proj, am, args.package.rstrip('/'), date.today().isoformat())}")
                except ValueError as exc:
                    raise _lay().LayoutError(str(exc))
                return 0
            states = af.review_states(proj)
            done = sum(1 for _, st, _ in states if st == "onaylandı")
            print(f"paketler: {len(states)} · onaylandı {done} · kalan {len(states) - done} (okuma sırası: infra, lib, feature'lar)")
            nxt = next((pkg for pkg, st, _ in states if st != "onaylandı"), None)
            for pkg, st, at in states:
                print(f"  {'→' if pkg == nxt else ' '} {pkg:32} {st}{' ' + at if at else ''}  {af.card_path(pkg)}")
            return 0
        if args.cmd == "deploy":
            print("\n".join(_lay().deploy_report(project)))
            return 0
        if args.cmd in ("map", "resource") and _lay().load(project).ts:
            raise _lay().LayoutError(f"{args.cmd} frontend için yok; sistem haritası ve kaynak kaydı backend projesinde tutulur")
        if args.cmd == "map":
            print("\n".join(_lay().system_map(_lay().load(project))))
            return 0
        if args.cmd == "reqs":
            if args.phase and not re.fullmatch(r"P\d+", args.phase):
                raise _lay().LayoutError(f"--phase P<n> olmalı: {args.phase}")
            if args.evidence:
                ev = _lay().evidence(project, args.phase, args.package)
                print(json.dumps(ev, ensure_ascii=False, indent=1) if args.json else "\n".join(_lay().evidence_lines(ev)))
                return 0
            if args.package or args.json:
                raise _lay().LayoutError("paket ve --json yalnız --evidence ile")
            print("\n".join(_lay().reqs_summary(project, args.phase)))
            return 0
        if args.cmd == "mutate":
            r = _lay().mutate(project, args.targets, args.since, args.limit, args.minutes)
            print(json.dumps(r, ensure_ascii=False, indent=1) if args.json else "\n".join(_lay().mutate_lines(r)))
            return 0
        if args.cmd == "data-diff":
            if args.phase and not re.fullmatch(r"P\d+", args.phase):
                raise _lay().LayoutError(f"--phase P<n> olmalı: {args.phase}")
            lines, n = _lay().data_diff(project, args.phase)
            print("\n".join(lines))
            return 1 if n else 0
        if args.cmd == "resource":
            for line in _lay().resource_add(project, args.name, args.kind, args.via, args.env, args.decision, args.dry_run):
                print(line)
            return 0
        if args.cmd == "migrate":
            try:
                print("\n".join(_lay().migrate(project, args.dry_run)))
            except ValueError as exc:
                raise _lay().LayoutError(str(exc)) from None
            return 0
        if args.cmd == "deploy-init":
            edge = None if args.edge is None else [e for e in args.edge if e != "none"]
            for line in _lay().deploy_init(project, args.scenario, args.env, edge, args.monitoring, args.app, args.dry_run):
                print(line)
            return 0
        if args.cmd == "draft" and args.data:
            if args.feature or args.sync:
                raise _lay().LayoutError("--data feature ve --sync almaz: bütün modellerden tek taslak")
            print(_lay().draft_data(project), end="")
            return 0
        if args.cmd == "draft" and not args.feature:
            raise _lay().LayoutError("draft: feature adı ya da --data gerekli")
        if args.cmd == "draft" and args.sync:
            for line in _lay().sync_flow(project, args.feature):
                print(line)
            return 0
        if args.cmd == "draft":
            cfg = _lay().load(project)
            try:
                text = _lay().archmap().draft(_lay().archmap().Project(cfg, _lay().list_files(cfg)), args.feature)
            except ValueError as exc:
                raise _lay().LayoutError(f"{exc} (envanter: {', '.join(cfg.inventory.get('features', [])) or 'boş'})") from None
            print(cfg.show(text), end="")
            return 0
        if args.discover:
            if args.standard != "backend":
                raise _lay().LayoutError("--discover yalnız backend için")
            for line in _lay().discover(project, args.root):
                print(line)
            return 0
        for line in _lay().init(project, args.standard, args.profile, args.root):
            print(line)
        return 0
    except _lay().LayoutError as exc:
        print(f"nightshift layout: {exc}", file=sys.stderr)
        return 2
