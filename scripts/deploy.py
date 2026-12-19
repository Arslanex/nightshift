"""layout deploy ve deploy-init: dağıtım bloğu, iskelet ve senaryo notları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import shlex
from pathlib import Path

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("deploy.bind(layout) çağrılmadı")
    return LAYOUT


def deploy_report(project: Path) -> list[str]:
    """nightshift layout deploy: senaryo, zorunlu dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri."""
    dm = _lay().deploymap()
    where, block = _lay().deploy_source(project)
    lines: list[str] = []
    spec = None
    if block is None:
        g = dm.guess(project)
        lines.append("deploy: bloğu yok. Senaryo kullanıcıyla seçilir (single | local-prod | staged)"
                     + (f"; var olan dosyalardan tahmin: {g}" if g else "") + "; kurmak: nightshift layout deploy-init <senaryo>")
    else:
        try:
            spec = dm.parse_spec(block)
        except ValueError as exc:
            raise _lay().LayoutError(f"deploy bloğu geçersiz ({where.relative_to(project).as_posix()}): {exc}")
        lines.append(f"deploy: {spec.scenario} · ortamlar: {', '.join(spec.envs)} · kenar: {', '.join(spec.edge) or 'yok'} · "
                     f"izleme: {'var' if spec.monitoring else 'yok'} · uygulamalar: {', '.join(spec.apps) or 'bildirilmemiş'}")
        lines.append("dosyalar (✓ var, ✗ yok, … iskelet doldurulmamış):")
        for rel in dm.required(spec):
            p = project / rel
            mark = "✗" if not p.is_file() else ("…" if dm.TODO in dm._head(p) else "✓")
            why = dm.purpose(rel)
            lines.append(f"  {mark} {rel}" + (f"  {why}" if why else ""))
        lines.append("komutlar:")
        lines += [f"  {k}: {v}" for k, v in dm.commands(spec)]
    errors, _ = dm.check(project, block)
    other = [e for e in errors if e[0] != "P1"]
    if other:
        lines.append(f"kurala uymayan {len(other)} dosya:")
        lines += [f"  [{c}] {rel}: {m}" for c, rel, m in other]
    mv = dm.group_moves(dm.moves(project, spec), dm.files(project), project)
    if mv:
        lines.append("taşıma önerileri (klasör satırında içindeki dosyalar aynı alt yollarla taşınır; betik ve workflow içindeki yol atıfları ayrıca güncellenir):")
        lines += [f"  {o} -> {n}" + (f"  ({c} dosya)" if c > 1 else "") for o, n, c in mv]
        lines.append("uygulamak için (proje kökünde):")
        for o, n, _ in mv:
            parent = str(Path(n.rstrip("/")).parent)
            move = f"git mv {shlex.quote(o.rstrip('/'))} {shlex.quote(n.rstrip('/'))}"
            lines.append(f"  {move}" if parent == "." else f"  mkdir -p {shlex.quote(parent)} && {move}")
    clash = dm.move_conflicts(project, spec)
    if clash:
        lines.append("önerilemeyen taşımalar (insan karar verir):")
        lines += [f"  {c}" for c in clash]
    return lines


def deploy_init(project: Path, scenario: str, envs: list[str], edge: list[str] | None, monitoring: bool | None,
                apps: list[str] | None, dry: bool) -> list[str]:
    """deploy: bloğunu yazar (insan kararı) ve eksik zorunlu dosyaların iskeletini açar; var olan dosyaya dokunmaz."""
    dm = _lay().deploymap()
    manifest = _lay().manifest_path(project)
    if not manifest.exists():
        raise _lay().LayoutError(f"{_lay().MANIFEST} yok; önce nightshift layout init ya da /nightshift:discover")
    path, prev = _lay().deploy_source(project)   # system.yaml'da blok varsa ya da eski yerde yoksa system.yaml'a yazılır
    sy_path = project / _lay().system().FILE
    if sy_path.is_file() and path != sy_path:
        if prev is not None:   # ikinci blok açılmaz: önce taşı
            raise _lay().LayoutError(f"deploy bloğu {_lay().MANIFEST}'da, {_lay().system().FILE} varken; önce nightshift layout migrate")
        path = sy_path
    prev = prev if isinstance(prev, dict) else {}
    # verilmeyen seçenek eski bloktan gelir: yeniden koşmak önceki kararları silmez
    if not envs:
        envs = [e for e in (prev.get("environments") or []) if isinstance(e, str) and e not in dm.SCENARIOS[scenario]
                and e in dm.OPTIONAL_ENVS.get(scenario, ())]
    found_edge, found_mon = deploy_detect(project)
    if edge is None:
        edge = list(prev.get("edge") or []) if prev else found_edge
    if monitoring is None:
        monitoring = bool(prev.get("monitoring")) if prev else found_mon
    declared = _lay().declared_apps(project)
    if apps is None:
        root = str(_lay().read_yaml(manifest).get("root") or "")
        root_top = root.strip("./").split("/")[0]
        # paket tanımıyla tahmin (Dockerfile'ı henüz olmayan frontend) yalnız çok uygulamalı depoda ve ilk blokta (issue #4)
        apps = list(prev.get("apps") or []) or dm.detect_apps(project, manifests=not prev and bool(_lay().app_folder(root)))
        if not prev.get("apps") and root_top and root_top not in apps and (project / root_top).is_dir() and root_top not in ("src", dm.ROOT):
            apps.append(root_top)
        if not prev.get("apps"):   # system.yaml'da bildirilen, kodu henüz gelmemiş uygulama da (ör. frontend)
            apps += [d for d in declared if d not in apps]
    else:
        absent = [a for a in apps if not (project / a).is_dir() and a not in declared]
        if absent:   # bildirilmemiş ve olmayan klasör yazım hatasıdır
            raise _lay().LayoutError(f"uygulama klasörü yok: {', '.join(absent)} (--app var olan ya da {_lay().system().FILE} apps'te bildirilen "
                              "bir klasör olmalı; verilen liste eskisinin yerini alır)")
    new = sorted(a for a in apps if a in declared and not (project / a).is_dir())   # iskelet yazılmadan önce
    try:
        spec = dm.parse_spec({"scenario": scenario, "environments": list(dm.SCENARIOS[scenario]) + envs,
                              "edge": edge, "monitoring": monitoring, "apps": sorted(apps)})
    except ValueError as exc:
        raise _lay().LayoutError(str(exc))
    text, old = dm.set_block(path.read_text(encoding="utf-8"), spec)
    planned = dm.moves(project, spec)
    incoming = {new: old_ for old_, new in planned}   # taşınınca gelecek dosyaya iskelet açılmaz
    same = old is not None and old == dm.block_text(spec)
    head = "değişmiyor" if same else ("yazılacak" if dry else "yazıldı")
    out = [f"{path.relative_to(project)}: deploy bloğu {head}" + (" (eski blok değişti)" if old and not same else "")]
    if not same:
        out.append(("yeni blok:\n" if dry else "blok:\n") + "".join("  " + ln for ln in dm.block_text(spec).splitlines(keepends=True)).rstrip("\n"))
    missing = []
    for rel in dm.required(spec):
        if (project / rel).exists():
            continue
        if rel in incoming:
            out.append(f"taşınınca gelir: {incoming[rel]} -> {rel}")
            continue
        variants = sorted((project / rel).parent.glob("Dockerfile.*")) if rel.endswith("/Dockerfile") and (project / rel).parent.is_dir() else []
        if variants:
            out.append(f"iskelet açılmadı: {rel} (var olan {', '.join(v.name for v in variants)} tek Dockerfile'a çevrilir; P7)")
            continue
        missing.append(rel)
    if str(_lay().read_yaml(manifest).get("profile") or "") == "sql" and not (project / dm.ROLES).exists() \
            and not any("CREATE ROLE" in dm._read(project / r) for r in dm.files(project) if r.startswith(f"{dm.ROOT}/data/")):
        out.append(f"veritabanı rolleri{' (yazılacak)' if dry else ''}: {dm.ROLES} (göç rolü ve uygulama rolü; .env'e "
                   "MIGRATION_DB_USER, MIGRATION_DB_PASSWORD, APP_DB_USER, APP_DB_PASSWORD ve MIGRATION_DATABASE_URL ekle)")
        if not dry:
            target = project / dm.ROLES
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.ROLES_SCRIPT, encoding="utf-8")
            target.chmod(0o755)
    for rel in missing:
        out.append(f"iskelet{' (yazılacak)' if dry else ''}: {rel}")
        if not dry:
            target = project / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.skeleton(rel, spec), encoding="utf-8")
            if rel.endswith(".sh"):
                target.chmod(0o755)
    if not dry:
        path.write_text(text, encoding="utf-8")
    out += scenario_notes(project, prev.get("scenario"), spec, planned)
    if old and old != dm.block_text(spec):
        out.append("eski blok:\n" + "".join("  " + ln for ln in old.splitlines(keepends=True)).rstrip("\n"))
    out.append(f"uygulamalar (Dockerfile zorunlu): {', '.join(spec.apps) or 'yok'}; yanlışsa --app ile ver (liste eskisinin yerini alır)")
    if not spec.apps and (project / "Dockerfile").is_file():   # kökteki tek uygulama alt klasör değildir: apps boş kalır
        out.append("  kökteki tek uygulama: Dockerfile proje kökünde; apps alt klasör listesidir, boş kalması doğru")
    if new:
        out.append(f"klasörü henüz olmayan (arch/system.yaml'da bildirilen): {', '.join(new)}; Dockerfile iskeleti klasörü açar, "
                   "kodu o uygulamanın ilk görevi yazar")
    sy = _lay().system()
    sy_data, _ = sy.read(project, _lay().NIGHTSHIFT.parse_yaml)
    out += [f"uyarı: {sy.rooted_warning(n)}" for n in sy.rooted(sy.section(sy_data or {}, "apps"))]
    unlisted = [a for a in declared if a not in spec.apps]
    if unlisted:
        out.append(f"arch/system.yaml'da bildirilip listede olmayan: {', '.join(unlisted)} (dağıtılıyorsa --app ile ekle)")
    left = [a for a in dm.detect_apps(project) if a not in spec.apps]
    if left:
        out.append(f"Dockerfile'ı olup listede olmayan: {', '.join(left)} (dağıtılıyorsa --app ile ekle)")
    out.append("var olan dosyalara dokunulmadı" + (f"; {len(planned)} dosya için taşıma önerisi var: nightshift layout deploy" if planned else ""))
    out.append("sonra: nightshift layout check (P1 eksik, P8 doldurulmamış iskelet); içerik nightshift:deployer işidir")
    return out


def deploy_detect(project: Path) -> tuple[list[str], bool]:
    """Blok ilk kez yazılırken var olan dosyalardan kenar ve izleme (eski yerdekiler önerilen yerleriyle)."""
    dm = _lay().deploymap()
    edge, mon = [], False
    for rel in dm.files(project):
        if not rel.startswith(dm.ROOT + "/"):
            continue
        inner = rel[len(dm.ROOT) + 1:]
        target = dm.suggest(inner) or inner
        for e in dm.EDGES:
            if target.startswith(f"edge/{e}/") and e not in edge:
                edge.append(e)
        mon = mon or target.startswith("monitoring/") or target == "docker/compose.monitoring.yaml"
    return [e for e in dm.EDGES if e in edge], mon


def scenario_notes(project: Path, before, spec, planned: list[tuple[str, str]]) -> list[str]:
    """Yeni blokla yerinde kalmayacak dosyalar ve senaryo değişikliğinin elle yapılacak işi (yazmadan önce görünür)."""
    dm = _lay().deploymap()
    out = []
    moving = {o for o, _ in planned}
    bad = [(rel, m) for rel in dm.files(project) if rel not in moving
           for c, m in dm.classify(rel, spec) if c in ("P2", "P3")]
    if bad:
        out.append(f"yeni blokla yerinde olmayan {len(bad)} dosya (check hata sayar; taşıma ya da birleştirme deployer görevidir):")
        out += [f"  {rel}: {m}" for rel, m in bad[:12]] + ([f"  … {len(bad) - 12} dosya daha"] if len(bad) > 12 else [])
    single = project / dm.ROOT / "docker" / "compose.yaml"
    if spec.scenario != "single" and single.is_file():
        out.append("compose.yaml bölünecek: yerel servisler compose.development.yaml'a, sunucu servisleri compose.production.yaml'a"
                   + (" (ortak tanımlar compose.base.yaml'a; ortam dosyaları extends ile alır)" if spec.scenario == "staged" else ""))
    if spec.scenario == "staged" and before not in (None, "staged") and (project / dm.ROOT / "docker" / "compose.production.yaml").is_file():
        out.append("staged: var olan compose.production.yaml servisleri compose.base.yaml'dan extends ile alacak biçimde düzenlenir")
    return out
