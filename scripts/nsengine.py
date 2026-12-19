"""layout, discover, env, issue ve shape komutları.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


def cmd_layout(project: _ns().Project, a) -> int:
    """
    Kapalı yerleşim denetçisi (scripts/layout.py): check, scaffold, init. Çok uygulamalı depoda (issue #5) uygulamanın kendi
    arch/'ı vardır: komut `--in <uygulama>` ile ya da cwd uygulama klasörünün içindeyse o uygulamada koşar; kökte `check`
    köke ve bütün uygulamalara bakar. Plan, iş kayıtları ve sahiplik (.claude) depo kökünde tek kalır.
    """
    lay = _ns().layout_module()
    rest, name = list(a.rest), None
    if "--in" in rest:
        i = rest.index("--in")
        name = rest[i + 1] if i + 1 < len(rest) else None
        if not name:
            raise _ns().Refuse("--in bir uygulama adı ya da klasörü ister", 2)
        del rest[i:i + 2]
    # İş worktree'sinden çağrıldıysa o ağacı denetle (yazarın değişiklikleri oradadır), değilse proje kökünü.
    here = _ns().git(["rev-parse", "--show-toplevel"], Path(os.getcwd()))[1].strip()
    tree = Path(here) if here and (lay.has_manifest(Path(here)) or lay.app_roots(Path(here))) else project.root
    if a.work:   # cd'siz: ajan klasör değiştirmeden işin ağacını denetler (cd && ... izin istemi açar)
        wt = project.record(a.work).get("worktree")
        if not wt or not Path(wt).is_dir():
            raise _ns().Refuse(f"{a.work} worktree'si yok")
        tree = Path(wt)
    apps = lay.app_roots(tree)
    try:
        target = lay.resolve_app(tree, Path(os.getcwd()), name, apps)
    except lay.LayoutError as exc:
        raise _ns().Refuse(str(exc), 2)
    if rest[:1] == ["feature"]:   # özellik iki uygulamayı birden gezer: depo kökünden çalışır, görevler plandan eklenir
        if len(rest) < 2:
            raise _ns().Refuse("özellik adı ister: nightshift layout feature <özellik>", 2)
        feature = rest[1]
        try:
            lines = lay.feature_view(tree, feature)
        except lay.LayoutError as exc:
            raise _ns().Refuse(str(exc), 2)
        print("\n".join(lines))
        rows: list[str] = []
        if (project.root / ".claude" / "plan").is_dir():   # plan kurulmamışsa görev yok; bozuk plan hata verir
            for _, ph in _ns().the_plan(project).live().items():
                for tid, t in ph["tasks"].items():
                    parts = [str(x).split("/") for x in t.get("touches") or []]
                    if any(p[:2] == ["features", feature] or p[:1] == [feature] for p in parts) or any(str(f).split(".")[0] == feature for f in t.get("flows") or []):
                        rows.append(f"  {tid} [{t.get('status')}] {t.get('title')}")
        print("görevler (plan):" + ("" if rows else " yok"))
        if rows:
            print("\n".join(rows))
        return 0
    if rest[:1] == ["init"] and name:
        given = next((rest[i + 1] for i, x in enumerate(rest[:-1]) if x == "--root"), "")
        folder = target.relative_to(tree.resolve()).as_posix()
        if folder != "." and given.strip("/").startswith(folder + "/"):
            raise _ns().Refuse(f"--root uygulama klasörüne göredir: {given} yerine {given.strip('/')[len(folder) + 1:]} ({folder} zaten --in ile verildi)", 2)
        target.mkdir(parents=True, exist_ok=True)
    if rest[:1] == ["check"] and not name and target == tree.resolve() and apps:   # kökte toplu denetim
        targets = [tree, *apps] if lay.has_manifest(tree) else apps
        label = lambda d: d.relative_to(tree).as_posix() if d != tree else "."
        errs, warns = lay.product_check(tree)   # kökte yalnız ürün düzeyi arch/system.yaml
        if "--json" in rest:   # tek geçerli belge: {"backend": {...}, "frontend": {...}}
            docs = {"arch": {"exit": 1 if errs else 0, "result": {"errors": [list(v) for v in errs],
                                                                 "warnings": [list(v) for v in warns]}}} if errs or warns else {}
            for d in targets:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = lay.main(rest, d)
                docs[label(d)] = {"exit": code, "result": json.loads(buf.getvalue() or "null")}
            print(json.dumps(docs, ensure_ascii=False, indent=2))
            return max(v["exit"] for v in docs.values())
        worst = 0
        if errs or warns:
            print("── arch (ürün) ──")
            print(*[f"hata: {f}: {m}" for _, f, m in errs], *[f"uyarı: {f}: {m}" for _, f, m in warns], sep="\n")
            worst = 1 if errs else 0
        for d in targets:
            print(f"── {label(d)} ──")
            worst = max(worst, lay.main(rest, d))
        return worst
    return lay.main(rest, target)


def cmd_discover(project: _ns().Project, a) -> int:
    """Var olan projenin mimarisini script'le keşfeder (scripts/discover.py). Notlar geçici: .claude/discover/."""
    mod = _ns().script_module("discover")
    return mod.main(["--project", str(project.root), *a.rest])


def cmd_env(project: _ns().Project, a) -> int:
    """.env ile değer görmeden çalışma (scripts/envfile.py): anahtarlar, eksik/fazla denetimi, tek anahtar yazma."""
    mod = _ns().script_module("envfile")
    return mod.main(a.rest, project.root)


def cmd_issue(project: _ns().Project, a) -> int:
    """nightshift'in kendisinden kaynaklanan engeli nightshift deposuna taşır (scripts/issue.py); göndermek kullanıcı onayıyla."""
    mod = _ns().script_module("issue")
    return mod.main(a.rest, project.root)


def cmd_shape(project: _ns().Project, a) -> int:
    """Şekillendirmenin araçları (scripts/shape.py): verify-sources."""
    mod = _ns().script_module("shape")
    return mod.main(a.rest, project.root)

