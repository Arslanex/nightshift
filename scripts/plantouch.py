"""Plan dokunuşu: katman, dosya ve yan uygulama.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import re
import time


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """plan.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _pl():
    if HOST is None:
        raise RuntimeError("bind(plan) çağrılmadı")
    return HOST


class PlanTouch:
    def entry_branches(self, fid: str) -> list[str]:
        """Akıştaki from: entry dal adları. Dosya yoksa ya da okunamazsa boş."""
        if not hasattr(self, "_entry_branches"):
            lay, cfg, _ = self.std()
            specs: dict[str, dict] = {}
            if cfg is not None:
                try:
                    flows, _ = lay.archmap().load_flows(self.arch_root, self.c.parse_yaml)
                except Exception:  # noqa: BLE001 — akış okunamazsa erteleme eski haline döner
                    flows = []
                for f in flows:
                    spec = f.get("spec")
                    if isinstance(spec, dict):
                        specs[f["id"]] = spec
            self._entry_branches = specs
        spec = self._entry_branches.get(fid) or {}
        outcomes = spec.get("outcomes") if isinstance(spec, dict) else None
        if not isinstance(outcomes, dict):
            return []
        return [str(name) for name, oc in outcomes.items() if isinstance(oc, dict) and oc.get("from") == "entry"]

    def deferred(self, tid: str) -> dict[str, str]:
        """Bu görevin kapanışında ertelenebilecek eksikler -> onları teslim edecek açık görev.
        "giriş:<akış>": aynı akışı üst katmanda taşıyan açık görev girişi ve HTTP durumunu yazar.
        "dal:<akış>#<dal>": o dalı adıyla taşıyan başka açık görev testini yazar. from: entry dalı, dal adı yazılmamış olsa bile girişi yazan üst göreve ertelenir.
        O görevlerin kapanışı akışı tam ister; faz da onlar bitmeden bitmez, yani hiçbir şey kaybolmaz."""
        pid, ph, t = self.find(tid)
        top = self.tiers(t)[1]
        out: dict[str, str] = {}
        for oid, o in self.with_active(pid, ph).items():
            if oid == tid or o.get("status") in _pl().FINISHED:
                continue
            for f in o.get("flows") or []:
                fid, _, branch = f.partition("#")
                if branch:
                    out.setdefault(f"dal:{fid}#{branch}", oid)
                elif self.tiers(o)[1] > top:   # akışı taşımayan alt görevde de: F8 (HTTP durumu) bütün projeye bakar
                    out.setdefault(f"giriş:{fid}", oid)
                    for name in self.entry_branches(fid):
                        out.setdefault(f"dal:{fid}#{name}", oid)   # from: entry testi girişi yazan görevde
        return out

    def tiers(self, t: dict) -> tuple[int, int]:
        ts = [self.tier(p) for p in t.get("touches") or []] or [0]
        return min(ts), max(ts)

    def below(self, pid: str, ph: dict, tid: str, t: dict) -> list[tuple[str, dict]]:
        """Görevin katman sırasında beklediği alt katman görevleri (bitenler dahil). Yan uygulama (side/...) ve şerit katman
        sırasına girmez: sırası yalnız --after ile."""
        if self.side_only(t) or ph.get("status") == "lane":
            return []
        hi = self.tiers(t)[1]
        return [(uid, u) for uid, u in ph["tasks"].items()
                if uid != tid and u.get("status") != "dropped" and self.tiers(u)[0] < hi
                and (u.get("status") != "proposed" or self.completes(pid, ph, uid, u))   # sorusuz alınacak tamamlama alt katmandır
                and u.get("on") != tid and not self.side_only(u)]  # bu görevi bekleyen alt katman işi engel değil (yoksa karşılıklı kilit)

    def tier_gate_key(self, ph: dict, t: dict, below: list[tuple[str, dict]]) -> str | None:
        """Katman kapısının anahtarı (görevin üst katmanı): alt katmanı bitti ve en az biri birleşti; kapısızsa None.
        Düzeltme görevi kapıdan muaftır (kalan kapıyı o kapatır); tests.run'sız proje kapısızdır."""
        _, cfg, _ = self.std()
        if t.get("kind") == "fix" or not (cfg and (cfg.manifest.get("tests") or {}).get("run")):
            return None
        if not any(u.get("status") == "done" for _, u in below) or any(u.get("status") not in _pl().FINISHED for _, u in below):
            return None
        return str(self.tiers(t)[1])

    def tier_gate_block(self, pid: str, ph: dict, t: dict, below: list[tuple[str, dict]]) -> str | None:
        key = self.tier_gate_key(ph, t, below)
        if key is None:
            return None
        rec = (ph.get("tier_gates") or {}).get(key) or {}
        if rec.get("ok"):
            return None
        if rec.get("error"):
            same = rec.get("commit") == self.c.git(["rev-parse", "HEAD"], self.project.root)[1].strip()
            wait = max(0, int((float(rec.get("at") or 0) + _pl().GATE_RETRY - time.time() + 59) // 60)) if same else 0
            return (f"katman kapısı koşulamadı ({rec['error']}); " + (f"sonraki deneme {wait} dk sonra" if wait else
                    "sonraki nightshift next ya da take yeniden dener") + "; ortamı düzelt (nightshift plan check --env)")
        if rec and rec.get("commit") == self.c.git(["rev-parse", "HEAD"], self.project.root)[1].strip():
            return (f"katman kapısı: ana dalda testler kalıyor ({rec['commit'][:8]}: {rec.get('tail') or '?'}); düzeltme görevi "
                    f"ekle (nightshift plan add {pid} --kind fix …), birleşince kapı yeniden koşar")
        return "katman kapısı: alt katman birleşti, ana dalda bütün testler koşmadı (nightshift next ya da take koşar)"

    def code(self, touches: list[str]) -> str:
        _, _, pc = self.std()
        layers = {self.layer_of(p) for p in touches}
        if len(layers) != 1:
            return "X"
        if layers == {_pl().SIDE}:
            return "U"
        return str((pc.get("codes") or {}).get(layers.pop(), "X"))

    def tier_names(self) -> dict[int, list[str]]:
        _, _, pc = self.std()
        out: dict[int, list[str]] = {}
        for layer, n in (pc.get("tiers") or {}).items():
            out.setdefault(int(n), []).append(layer)
        return out

    def validate_touch(self, raw: str) -> None:
        lay, cfg, _ = self.std()
        app, pkg = self.split_touch(raw)
        if not re.fullmatch(r"[a-z][a-z0-9_-]*(/[a-z][a-z0-9_-]*)?", pkg):
            raise self.c.Refuse(f"geçersiz paket: {raw} (katman/ad ya da uygulama:katman/ad, ör. infra/store, api:infra/store)", 2)
        if app:
            roots = {p.name: p for p in lay.mapped_apps(self.project.root)}
            if app not in roots:
                names = ", ".join(sorted(roots)) or "yok"
                raise self.c.Refuse(f"{raw}: uygulama yok: {app} (kaynak haritalı: {names})", 2)
            try:
                cfg = lay.load(roots[app])
            except lay.LayoutError as exc:
                raise self.c.Refuse(f"{raw}: {exc}", 2)
        if self.layer_of(raw) == _pl().SIDE:
            name = pkg.partition("/")[2]
            areas = self.project.ownership().get("areas") or {}
            if not name or not (name in areas or (self.project.root / name).is_dir()):
                raise self.c.Refuse(f"{pkg}: ne sahiplik alanı ne kök klasör (side/<alan>, ör. side/frontend, side/deploy)", 2)
            return
        if cfg is not None and self.layer_of(raw) not in cfg.layers:
            raise self.c.Refuse(f"katman yok: {self.layer_of(raw)} (katmanlar: {', '.join(cfg.layers)})", 2)

    def touch_dir(self, raw: str) -> str | None:
        """Dokunuşun depo köküne göre paket klasörü. side ve dosya-katman klasör değildir."""
        lay, cfg, _ = self.std()
        app, pkg = self.split_touch(raw)
        if self.layer_of(raw) == _pl().SIDE or "/" not in pkg:
            return None
        use, pre = cfg, self.prefix
        if app:
            use = lay.load(self.project.root / app)
            pre = f"{app}/"
        if use is None:
            return None
        return f"{pre}{use.src.relative_to(use.project).as_posix()}/{use.real(pkg)}"

    def package_clashes(self) -> list[str]:
        """Aynı klasöre inen farklı adresler. İki yolu da söyler."""
        seen: dict[str, list[str]] = {}
        for ph in self.live().values():
            for t in ph["tasks"].values():
                for raw in t.get("touches") or []:
                    path = self.touch_dir(raw)
                    if path and raw not in seen.setdefault(path, []):
                        seen[path].append(raw)
        return [f"paket çakışması: {' ve '.join(names)} aynı yol {path}"
                for path, names in sorted(seen.items()) if len(names) > 1]

    # ── görevin dosyaları ──
    def task_files(self, t: dict, tid: str | None = None) -> tuple[list[str], list[str]]:
        """İş kaydının dosyaları ve ortak kayıt dosyaları (yalnız ekleme).
        Feature görevi girişini de yazar; aynı akışın girişini üst katmanda açık bir görev taşıyorsa yazmaz."""
        lay, cfg, pc = self.std()
        files: list[str] = []
        shared: list[str] = []
        kind = t.get("kind")
        if cfg is None:
            return [f"{p}/" for p in t.get("touches") or []], []
        pre = self.prefix
        root = pre + cfg.src.relative_to(cfg.project).as_posix()
        tests = cfg.manifest.get("tests") or {}
        troot, groups = pre + str(tests.get("root") or "tests"), list(tests.get("groups") or [])
        entry_later = bool(tid) and any(k.startswith("giriş:") for k in self.deferred(tid))
        for raw in t.get("touches") or []:
            app, pkg = self.split_touch(raw)
            use, pre_i, root_i = cfg, pre, root
            if app:
                use = lay.load(self.project.root / app)
                pre_i = f"{app}/"
                root_i = pre_i + use.src.relative_to(use.project).as_posix()
            layer, _, name = pkg.partition("/")
            if layer == _pl().SIDE:   # kaynak kökü dışındaki uygulama: aynı adlı sahiplik alanının yolları, yoksa klasörün tamamı
                files += self.side_files(name)
                continue
            if kind != "test":
                if name:
                    disk = use.real(pkg)
                    files.append(f"{root_i}/{disk}/")
                    if (use.src / f"{disk}.py").is_file():   # aynı adlı modül dosyası (config/settings.py)
                        files.append(f"{root_i}/{disk}.py")
                else:   # dosya-katman (bootstrap.py, main.py) klasör değildir
                    files.append(f"{root_i}/{layer}.py" if f"{layer}.py" in (use.core.get("root_files") or []) else f"{root_i}/{layer}/")
            if kind != "test" and name:
                files += self.migration_dirs(f"{root_i}/{pkg}/")
            if layer == "features" and name:
                files.append(f"{pre_i}{lay.FLOWS_DIR}/{name}/")   # akış sözleşmesi (değişikliği insan onayı ister)
                if kind != "test" and not entry_later:
                    for unit, u in (use.units or {}).items():
                        home = use.real(unit)
                        if u.get("handlers") and (use.src / home).is_dir():
                            files.append(f"{root_i}/{home}/{u['handlers']}/{name}.py")
            test_root = pre_i + str((use.manifest.get("tests") or {}).get("root") or "tests")
            files += [f"{test_root}/{g}/{pkg}/" for g in groups]
        if kind == "arch":
            files += [pre + lay.MANIFEST, pre + "arch/decisions.yaml"]
        if ".py" in cfg.exts:   # yeni paketin üst klasörlerindeki boş paket işaretleri (__init__.py): ortak, yalnız ekleme
            for f in files:
                if not f.endswith("/") or not (f.startswith(root + "/") or f.startswith(troot + "/")):
                    continue
                top = root if f.startswith(root + "/") else troot
                parts = f[len(top) + 1:].rstrip("/").split("/")
                for i in range(len(parts)):
                    marker = "/".join([top, *parts[:i], "__init__.py"])
                    if marker not in shared and marker not in files:
                        shared.append(marker)
        if kind != "test" and any(self.layer_of(p) != _pl().SIDE for p in t.get("touches") or []):
            for pattern in pc.get("registries") or []:
                if entry_later and pattern.startswith("interface/"):
                    continue  # giriş ve HTTP durumu üst katmandaki görevin
                for f in sorted(cfg.src.glob(pattern)):
                    rel = f"{root}/{f.relative_to(cfg.src).as_posix()}"
                    if f.is_file() and rel not in shared:
                        shared.append(rel)
        return list(dict.fromkeys(files)), shared

    def migration_dirs(self, pkg_dir: str) -> list[str]:
        """Paket, kilidi 'migrations' olan alandaysa (veri modeli) kaynak kökü dışındaki göç klasörleri de işindir:
        şema değişikliği modelle aynı işte yazılır."""
        areas = self.project.ownership().get("areas") or {}
        if not any("migrations" in (areas.get(n, {}).get("locks") or []) for n in self.c.areas_of(areas, pkg_dir + "x.py")):
            return []
        if not hasattr(self, "_migrations"):
            _, listing = self.c.git(["ls-files"], self.project.root)
            found: list[str] = []
            for rel in listing.splitlines():
                parts = rel.split("/")
                hit = next((i for i, x in enumerate(parts[:-1]) if x in ("migrations", "alembic")), None)
                if hit is not None and "node_modules" not in parts:
                    d = "/".join(parts[: hit + 1]) + "/"
                    if d not in found:
                        found.append(d)
            if not found:   # göç klasörü henüz açılmadı: alembic.ini'nin yanındaki migrations/ (src ve tests ile aynı seviye)
                found = [(os.path.dirname(rel) + "/" if "/" in rel else "") + "migrations/"
                         for rel in listing.splitlines() if rel.split("/")[-1] == "alembic.ini"]
            self._migrations = found
        return [d for d in self._migrations if not d.startswith(pkg_dir)]

    def side_files(self, name: str) -> list[str]:
        area = ((self.project.ownership().get("areas") or {}).get(name) or {})
        paths = [str(x) for x in area.get("paths") or []]
        return [x[:-2] if x.endswith("/**") else x for x in paths] or [f"{name}/"]

    def unready(self, live: dict) -> list[str]:
        """Kesintisiz koşuyu durduracak ortam eksikleri: yolu alansız, alanı kapısız, `test: app` ama tests.run yok, JavaScript
        kapısının bağımlılıkları kurulu değil (worktree node_modules'u ana kopyadan bağlar). Mimari görev kapı istemez."""
        own = self.project.ownership()
        areas, risk, root = own.get("areas") or {}, own.get("risk") or {}, self.project.root
        if not areas:
            return []
        rows: dict[str, list[str]] = {}
        def note(msg: str, tid: str) -> None:
            if tid not in rows.setdefault(msg, []):
                rows[msg].append(tid)
        for tid, t in live.items():
            if t.get("status") in _pl().FINISHED or t.get("kind") == "arch":
                continue
            files = sum(self.task_files(t, tid), [])
            hit = list(dict.fromkeys(n for f in files for n in self.c.path_areas(areas, f)))
            if not hit:
                note("yolu hiçbir alanda değil: iş kapısız açılır; .claude/ownership.yaml'da alana ekle", tid)
            elif not any(areas[n].get(g) for n in hit for g in ("lint", "test")) and \
                    any((risk.get(areas[n].get("risk")) or {}).get("review", True) for n in hit):
                note(f"{', '.join(hit)} alanında kapı yok (lint ve test): tester koşamaz, iş durur; uygulamayı kur "
                     f"(kullanıcı onayıyla), sonra nightshift layout ownership --gates", tid)
            for n in hit:
                if areas[n].get("test_missing"):
                    note(f"{n} alanında test: app yazılı ama architecture.yaml tests.run yok: tests.run'ı yaz", tid)
                if not any(re.search(r"\b(npm|pnpm|yarn|npx|vitest|jest|tsc|eslint)\b", str(c))
                           for g in ("lint", "test") for c in areas[n].get(g) or []):
                    continue
                for d in self.side_files(n):
                    home = root / d.split("*")[0].rstrip("/")
                    while home != root and not (home / "package.json").is_file():
                        home = home.parent
                    chain = [home, *home.parents][:len(home.relative_to(root).parts) + 1]   # uygulamadan köke
                    if not (home / "package.json").is_file() or (root / ".pnp.cjs").exists() or \
                            any((q / "node_modules").is_dir() for q in chain):
                        continue
                    rel = home.relative_to(root).as_posix()
                    pm = next((c for lock, c in (("pnpm-lock.yaml", "pnpm -C"), ("yarn.lock", "yarn --cwd"))
                               if (home / lock).exists() or (root / lock).exists()), "npm --prefix")
                    note(f"{rel}: bağımlılıklar kurulu değil (node_modules yok): kapı koşamaz; kullanıcı onayıyla {pm} {rel} install", tid)
        return [f"{', '.join(ts)}: {msg}" for msg, ts in rows.items()]

    def side_only(self, t: dict) -> bool:
        touches = t.get("touches") or []
        return bool(touches) and all(self.layer_of(p) == _pl().SIDE for p in touches)

    def union_attributes(self) -> list[str]:
        _, cfg, pc = self.std()
        if cfg is None:
            return []
        root = self.prefix + cfg.src.relative_to(cfg.project).as_posix()
        return [f"{root}/{p} merge=union" for p in pc.get("registries") or []]
