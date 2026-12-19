"""İskelet: test komutu, scaffold ve init.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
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


LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


# ── Test komutu ──────────────────────────────────────────────────────────────────────────────
def test_command(project: Path, src: str | None = None) -> str:
    """Projenin test komutu. Araç kilit dosyasından çıkar; kaynak kökünden proje köküne doğru aranır
    (monorepo'da backend/uv.lock gibi). Komut proje kökünden koşar; {ids} proje köküne göre yollardır."""
    d = project / src if src and (project / src).is_dir() else project
    while True:
        rel = d.relative_to(project).as_posix()
        if (d / "uv.lock").exists():
            return "uv run" + ("" if rel == "." else f" --project {rel}") + " pytest -q {ids}"
        if (d / "poetry.lock").exists() and rel == ".":
            return "poetry run pytest -q {ids}"
        if d == project:
            break
        d = d.parent
    return ("python" if shutil.which("python") else "python3") + " -m pytest -q {ids}"

def check_test_command(cfg: "Cfg", template: str) -> None:
    """Komutun ilk programı yoksa testler 'kaldı' diye görünür ve kod suçlanır; koşmadan önce söyle."""
    import shlex
    try:
        words = [w for w in shlex.split(template) if "=" not in w.split("/")[0] or w.startswith("{")]
    except ValueError:
        words = []
    first = words[0] if words else ""
    if not first or "/" in first or first in ("cd", "env", "exec", "sh", "bash"):
        return
    if not shutil.which(first):
        hint = test_command(cfg.project, cfg.manifest.get("root"))
        raise _lay().LayoutError(f"test komutu çalışmıyor: '{first}' bu makinede yok. {_lay().MANIFEST} içindeki tests.run satırını düzelt"
                          + (f' (öneri: "{hint}")' if hint != template else ""))

def scaffold(project: Path, layer: str, name: str, kind: str, position: str, purpose: str | None = None,
             traits: tuple[str, ...] = ()) -> list[str]:
    cfg = _lay().load(project)
    spec = cfg.layers.get(layer)
    if spec is None:
        raise _lay().LayoutError(f"katman yok: {layer} (katmanlar: {', '.join(cfg.layers)})")
    pattern = r"[a-z][a-z0-9-]*" if cfg.ts else r"[a-z][a-z0-9_]*"
    if not re.fullmatch(pattern, name):
        raise _lay().LayoutError(f"ad geçersiz: {name!r} (kalıp {pattern})")
    bad = _lay().name_violations(cfg, f"{layer}/{name}{cfg.exts[0]}") + _lay().name_violations(cfg, f"{layer}/{name}/__init__{cfg.exts[0]}")
    if bad:
        raise _lay().LayoutError(f"'{name}' yasak ad: {bad[0][2]}")
    _lay().unplanned_text(cfg, layer, name)   # bildirim düzenlenemiyorsa hiçbir şey yazılmadan dur
    if cfg.mapped:  # dosyalar projenin kendi düzeninde açılır; burada yalnız envantere yazılır
        if traits:
            raise _lay().LayoutError("eşlemeli yerleşimde --traits yok: rol dosyalarını projenin düzeninde aç (docs/backend/infra.md \"İstemci şekli\")")
        if name in cfg.inventory.get(layer, []):
            raise _lay().LayoutError(f"zaten envanterde: {layer}/{name}")
        if not spec.get("inventory"):
            raise _lay().LayoutError(f"{layer} envanter taşımaz")
        _lay().register(cfg, layer, name, position if layer in (cfg.core.get("ordered") or []) else "last")
        _lay().unplan(cfg, layer, name)
        where = sorted({r.split()[0] for r in cfg.manifest.get("map") or [] if f"{layer}/{{name}}" in str(r)})
        return [f"{_lay().MANIFEST} (envanter: {layer}/{name}; yapısal değişiklik, insan onayı ister)",
                "eşlemeli yerleşim: dosyaları projenin düzeninde aç" + (f" ({', '.join(w.replace('{name}', name) for w in where)})" if where else "")]
    target = _lay().surface_home(cfg, layer, name)
    if target.exists():
        raise _lay().LayoutError(f"zaten var: {target.relative_to(project)}")
    files = _lay().templates(cfg, layer, kind, name, traits)
    if layer not in (cfg.core.get("ordered") or []):
        position = "last"  # sırasız katmanda ekleme sırası korunur
    changed = _lay().register(cfg, layer, name, position) if spec.get("inventory") else False
    _lay().unplan(cfg, layer, name)
    made = []
    for rel, body in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if purpose:
            body = body.replace(_lay().PURPOSE, " ".join(purpose.split()).replace('"' * 3, "'" * 3))
        out.write_text(body, encoding="utf-8")
        made.append(out.relative_to(project).as_posix())
    ctx = cfg.src / "core" / "context.py"
    if kind == "telemetry" and not ctx.exists():   # kayıt filtresi bağlamı okur; eski projede core/context.py yok
        ctx.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_lay().STANDARDS / "backend" / "template" / "src" / "core" / "context.py", ctx)
        made.append(ctx.relative_to(project).as_posix())
    client = cfg.std == "backend" and _lay().is_client(layer, kind, name)
    retry = cfg.src / "core" / "retry.py"
    if client and not retry.exists():   # istemci Retry-After'ı core'dan okur; eski projede core/retry.py yok
        retry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_lay().STANDARDS / "backend" / "template" / "src" / "core" / "retry.py", retry)
        made.append(retry.relative_to(project).as_posix())
    errs = cfg.src / "core" / "errors.py"
    if client and "class ProviderError" not in (errs.read_text(encoding="utf-8") if errs.exists() else ""):
        made.append("not: core/errors.py'de sağlayıcı hata ailesi (ProviderError) yok; standards/backend/template/src/core/errors.py'den ekle (docs/backend/core.md \"Sağlayıcı hata ailesi\")")
    if kind == "telemetry":
        made.append("sonra: bootstrap'ta süreç başında bir kez configure_logging() çağır; düzey ayardan gelecekse Settings'e "
                    "log_level ekle (docs/backend/core.md \"Kayıt\")")
    if not purpose and any(_lay().PURPOSE in b for b in files.values()):
        made.append(f"not: {layer}/{name}/__init__ amaç satırı yer tutucu; doldurulana kadar check D1 der (--purpose \"<tek cümle>\")")
    flows = project / _lay().FLOWS_DIR / name / f"{name}.yaml"
    if layer == "features" and not cfg.ts and not flows.parent.exists():  # akışlar arch/flows/<feature>/<kavram>.yaml'da
        flows.parent.mkdir(parents=True, exist_ok=True)
        flows.write_text(_lay().FLOWS_TEMPLATE, encoding="utf-8")
        made.append(flows.relative_to(project).as_posix())
    if changed:
        made.append(f"{_lay().MANIFEST} (envanter güncellendi: yapısal değişiklik, insan onayı ister)")
    if cfg.std == "backend" and layer == "features" and name == "identity":
        made += _wire_identity(project, _lay().load(project))
    return made


def _write_missing(project: Path, rel: str, body: str, made: list[str]) -> None:
    out = project / rel
    if out.exists():
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    made.append(rel)


def _wire_identity(project: Path, cfg) -> list[str]:
    """Kimlik rotası, akış, test ve parola lib'i: init ve scaffold features identity sonrası."""
    made: list[str] = []
    sql = str(cfg.manifest.get("profile") or "") == "sql"
    kinds = _lay().STANDARDS / "backend" / "kinds"
    src = cfg.src.relative_to(project).as_posix()
    tests = str((cfg.manifest.get("tests") or {}).get("root") or "tests")
    libs = cfg.inventory.get("lib", [])
    if "credentials" not in libs and "passwords" not in libs:
        made += scaffold(project, "lib", "credentials", "credentials", "last",
                         "Kimlik bilgisi özeti: parola, jeton ve API anahtarı")
        cfg = _lay().load(project)
    lib_name = "credentials" if "credentials" in cfg.inventory.get("lib", []) else "passwords"
    api = _lay().surface_home(cfg, "interface", "api")
    route = api / "routes" / "identity.py"
    if api.is_dir():
        _write_missing(project, route.relative_to(project).as_posix(),
                       (kinds / "identity" / "routes.py").read_text(encoding="utf-8"), made)
        app = api / "app.py"
        if app.exists() and "identity" not in app.read_text(encoding="utf-8"):
            text = app.read_text(encoding="utf-8")
            if "from .routes import identity" not in text:
                text = text.replace("from app.interface.http import Surface\n",
                                    "from app.interface.http import Surface\n\nfrom .routes import identity\n")
            text = text.replace("HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)\n]",
                                "HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)\n    identity,\n]")
            app.write_text(text, encoding="utf-8")
            made.append(app.relative_to(project).as_posix() + " (HANDLERS: identity)")
        deps = api / "deps.py"
        if deps.exists() and "def caller" not in deps.read_text(encoding="utf-8"):
            deps.write_text((kinds / "identity" / "deps.py").read_text(encoding="utf-8"), encoding="utf-8")
            made.append(deps.relative_to(project).as_posix())
    flows = project / _lay().FLOWS_DIR / "identity" / "identity.yaml"
    flow_src = kinds / "identity" / ("flows_sql.yaml" if sql else "flows_nosql.yaml")
    flows.parent.mkdir(parents=True, exist_ok=True)
    if not flows.exists() or flows.read_text(encoding="utf-8") == _lay().FLOWS_TEMPLATE:
        flows.write_text(flow_src.read_text(encoding="utf-8"), encoding="utf-8")
        made.append(flows.relative_to(project).as_posix())
    for folder in (f"{tests}/unit", f"{tests}/unit/features", f"{tests}/unit/features/identity",
                   f"{tests}/unit/lib", f"{tests}/unit/lib/{lib_name}"):
        init = project / folder / "__init__.py"
        if not init.exists():
            init.parent.mkdir(parents=True, exist_ok=True)
            init.write_text("", encoding="utf-8")
            made.append(init.relative_to(project).as_posix())
    _write_missing(project, f"{tests}/unit/features/identity/test_service.py",
                   (kinds / "identity" / ("test_sql.py" if sql else "test_nosql.py")).read_text(encoding="utf-8"), made)
    _write_missing(project, f"{tests}/unit/lib/{lib_name}/test_hashing.py",
                   (kinds / lib_name / "test_hashing.py").read_text(encoding="utf-8"), made)
    return made

def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    base = _lay().STANDARDS / std
    if not (base / "core.yaml").exists():
        raise _lay().LayoutError(f"standart yok: {std}")
    dest = project / _lay().MANIFEST
    if _lay().has_manifest(project):
        raise _lay().LayoutError(f"{_lay().MANIFEST} zaten var: proje zaten bağlı, init hiçbir şey yazmadı. "
                          "Haritayı denetlemek için: nightshift layout check; özellik tasarlamak için: /nightshift:shape")
    text = (base / "template" / "architecture.yaml").read_text(encoding="utf-8")
    want_root = root or re.search(r"(?m)^root:\s*(\S+)", text).group(1)
    code = _lay().existing_code(project / want_root)
    where = f"{want_root} altında"
    if not code:   # kök başka yerde verilmemiş olabilir: projede kaynak kodu varsa (monorepo: backend/src/app) yine dur
        code = _lay().existing_code(project, exts=(".py",) if std == "backend" else (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"))
        where = "projede"
    if code:
        raise _lay().LayoutError(
            f"{where} kod var ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}): init yalnız boş proje içindir "
            "(çalışsaydı kodun yanına ikinci bir şablon açardı); hiçbir şey yazılmadı. Kodu olan proje keşifle bağlanır: /nightshift:discover")
    profiles = sorted(p.stem for p in (base / "profiles").glob("*.yaml")) if (base / "profiles").is_dir() else []
    if profiles and not profile:
        raise _lay().LayoutError(f"profil seçilmeli: --profile {' | '.join(profiles)} (veri katmanı; sonradan değiştirmek pahalıdır)")
    if profile and profiles and profile not in profiles:
        raise _lay().LayoutError(f"bilinmeyen profil: {profile} ({', '.join(profiles)})")
    if profile:
        text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
        need = (_lay().read_yaml(base / "profiles" / f"{profile}.yaml").get("require_inventory") or {}) if profiles else {}
        for layer, names in need.items():   # profilin istediği paket envantere girer (sql: infra/database, nosql: infra/store)
            keep = ["telemetry"] if layer == "infra" else []   # süreç kurulumu her projede kalır (issue #14)
            text = re.sub(rf"(?m)^(  {layer}:\s*)\[[^\]]*\]", lambda m: m.group(1) + "[" + ", ".join(keep + list(names)) + "]", text)
    if root:
        text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    if std == "backend":
        text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
        app_dir = _lay().app_folder(root)
        if app_dir:   # monorepo: backend/src/app -> testler backend/tests; services/api/src/app -> services/api/tests
            text = re.sub(r"(?m)^(tests:\n  root:)\s*\S+", rf"\1 {app_dir}/tests", text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [_lay().MANIFEST]
    src_root = project / (root or _lay().read_yaml(dest)["root"])
    runtime = base / "template" / "src"
    if runtime.is_dir():
        for f in sorted(p for p in runtime.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")):
            out = src_root / f.relative_to(runtime)
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
                made.append(out.relative_to(project).as_posix())
    cfg = _lay().load(project)
    if std == "backend":  # envanterin varsayılan paketleri de açılır; check boş projede temiz başlar
        defaults = {("infra", "store"): "store", ("infra", "database"): "database" if str(cfg.manifest.get("profile") or "") == "sql" else None,
                    ("infra", "telemetry"): "telemetry", ("lib", "credentials"): "credentials",
                    ("lib", "passwords"): "passwords", ("features", "identity"): "identity"}
        for layer, names in cfg.inventory.items():
            for name in names:
                target = _lay().surface_home(cfg, layer, name)
                if target.exists():
                    continue
                kinds = {k for (la, k) in _lay().TEMPLATE_KINDS.get(cfg.std, ()) if la == layer}
                kind = defaults.get((layer, name)) if (layer, name) in defaults else None
                if kind is None and (layer, name) in defaults or not kinds:
                    continue
                for rel, body in _lay().templates(cfg, layer, kind, name).items():
                    out = target / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(body, encoding="utf-8")
                    made.append(out.relative_to(project).as_posix())
        tests = project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
        if not tests.exists():
            tests.mkdir(parents=True)
            (tests / "__init__.py").write_text("", encoding="utf-8")
            src_parent = os.path.relpath(cfg.src.parent, tests.parent)   # tests/ yanındaki klasöre göre (monorepo: src)
            (tests / "conftest.py").write_text(
                f"import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / {Path(src_parent).as_posix()!r}))\n",
                encoding="utf-8")
            tr = tests.relative_to(project).as_posix()
            made.append(f"{tr}/conftest.py (testler kaynak ağacının aynası: {tr}/<grup>/<katman>/<paket>/)")
        rls_test = tests / "integration/infra/database/test_rls.py"
        if (cfg.src / "infra/database/rls.py").exists() and not rls_test.exists():   # sql profili: RLS ön koşulları uygulama rolüyle
            for d in (tests / "integration", tests / "integration/infra", rls_test.parent):   # T1: ayna klasörleri paket
                d.mkdir(parents=True, exist_ok=True)
                (d / "__init__.py").touch()
            rls_test.write_text((_lay().STANDARDS / "backend/profiles/sql/test_rls.py").read_text(encoding="utf-8")
                                .replace("__PKG__", cfg.src.name), encoding="utf-8")
            made.append(rls_test.relative_to(project).as_posix() + " (uygulama rolüyle RLS ön koşulları; adresi ortam kapısı verir)")
        routes_src = _lay().STANDARDS / "backend" / "template" / "tests" / "test_routes.py"
        routes_dest = tests / "test_routes.py"
        if routes_src.is_file() and not routes_dest.exists():
            routes_dest.write_text(routes_src.read_text(encoding="utf-8"), encoding="utf-8")
            made.append(routes_dest.relative_to(project).as_posix())
        made += _wire_identity(project, cfg)
        ini = _lay().app_home(cfg) / "alembic.ini"
        if str(cfg.manifest.get("profile") or "") == "sql" and not ini.exists():   # göçler src ve tests ile aynı seviyede
            ini.write_text(_lay().alembic_ini_text(cfg, ini.parent), encoding="utf-8")
            here = ini.parent.relative_to(project.resolve()).as_posix()
            made.append(f"{ini.relative_to(project.resolve()).as_posix()} (göç kökü {'' if here == '.' else here + '/'}migrations/, src ve tests ile aynı seviye; "
                        "klasörü ilk veri görevi `alembic init migrations` ile açar, bu dosya korunur)")
        made += _lay().arch_skeleton(project, cfg)
        for layer, names in cfg.inventory.items():
            for name in names:
                if not _lay().surface_home(cfg, layer, name).exists():
                    made.append(f"not: {layer}/{name} envanterde, klasörü yok (şablonu yok; ilk veri görevi açar, o zamana dek check uyarır)")
    if std == "backend":
        home = project / (_lay().app_folder(root) or ".")
        if not any((home / f).exists() for f in ("pyproject.toml", "requirements.txt", "setup.cfg")):
            made.append(f"not: bağımlılık dosyası yok ({(Path(_lay().app_folder(root) or '.') / 'pyproject.toml').as_posix()}): onaylanan yığını ve test "
                        "aracını (pytest) yaz, kurulumu kullanıcı onayıyla yap, tests.run'ı o araçla düzelt; yoksa hiçbir görevin testi koşmaz")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (sanal ortam, önbellek ve .env dışarıda kalmalı)")
        made.append("not: kimlik iskeleti argon2-cffi ister; bağımlılık dosyasına yaz, kurulumu kullanıcı onayıyla yap")
    else:
        home = project / (_lay().app_folder(root) or ".")
        missing = [f for f in ("package.json", "tsconfig.json") if not (home / f).exists()]
        if missing:
            made.append(f"not: {', '.join(missing)} yok: onaylanan yığını (React, test aracı vitest, tip denetimi tsc), "
                        "lint ve test betiklerini yaz; kurulum kullanıcı onayıyla; sahiplik dosyasının lint/test komutları bunlara bağlanır")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (node_modules, dist ve .env dışarıda kalmalı)")
    made += _lay().ensure_ownership(project)
    made.append("sonra: nightshift layout check; özellikleri tasarlamak için /nightshift:shape")
    return made
