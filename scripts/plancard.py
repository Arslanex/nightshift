"""Plan kartı: dosya, çağrı ve eksik yüzey.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations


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


class PlanCard:
    def card(self, tid: str) -> list[str]:
        """Görev kartı: writer'ın işe başlamak için okuyacağı tek çıktı."""
        pid, ph, t = self.find(tid)
        lay, cfg, _ = self.std()
        later = self.deferred(tid) if t.get("status") not in _pl().FINISHED else {}
        lines = [f"{tid} {t.get('kind')}  {t.get('title', '')}" + (f"   (faz {pid}: {ph['goal']})" if ph.get("goal") else "")]
        lines.append(f"durum   {t.get('status')}" + (f"  iş {t['work']}" if t.get("work") else "") + (f"  bekliyor → {t['on']}" if t.get("on") else "")
                     + (f"  kaynak {t['from']}" if t.get("from") else ""))
        lines += self.bindings(t)
        if t.get("need") == "behavior":   # yazar ve inceleyici: etki geçişli (layout impact --behavior)
            lines.append(f"need: behavior  işlem {t.get('op')}; etkilenen: {', '.join(t.get('affects') or []) or '-'}")
        ap = None
        if cfg is not None and cfg.std == "backend":
            try:
                ap = lay.archmap().Project(cfg, lay.list_files(cfg))
            except Exception:  # noqa: BLE001 — harita kurulamazsa kart yine verilir
                ap = None
        owners = {}
        for opid, oph in self.live().items():
            for uid, u in oph["tasks"].items():
                for p in u.get("touches") or []:
                    owners.setdefault(p, []).append(f"{uid} {u.get('status')}")
        uses = ap.graph()[0] if ap else {}
        for pkg in t.get("touches") or []:
            purpose = f"kaynak kökü dışında ({', '.join(self.side_files(pkg.partition('/')[2]))}); harita bakmaz, kapılar alanından" \
                if self.layer_of(pkg) == _pl().SIDE else (ap.purpose(pkg) if ap else "") or "yeni paket"
            surface = ap.surface(pkg) if ap else []
            lines.append(f"paket   {pkg} — {purpose}" + (f"  yüzey: {', '.join(surface)}" if surface else ""))
            if self.layer_of(pkg) == "lib":
                spec = self.lib_spec(pkg)
                if spec is None:
                    lines.append("ağaç    yok")
                else:
                    files = [f for f in (spec.get("files") or []) if f != "__init__.py"]
                    lines.append(f"tür     {spec.get('kind') or '?'}")
                    lines.append("ağaç    " + (", ".join(str(f) for f in files) or "yok"))
            deps = sorted(uses.get(pkg, ()))
            if deps:
                lines.append("kullanır " + ", ".join(f"{d}" + (f" ({'; '.join(owners[d])})" if d in owners else "") for d in deps))
        need: dict[str, list[str]] = {}
        for pkg, name, oid, guess in self.unexposed(tid, ap) if t.get("status") not in _pl().FINISHED else []:
            need.setdefault(f"{pkg} {name}" + (" (işlevse; metotsa açılmaz)" if guess else ""), []).append(oid)
        lines += [f"açmalı  {k} (paket kökünden, __all__; {', '.join(v)} kullanacak)" for k, v in need.items()]
        calls: dict[str, list[str]] = {}
        for pkg, call, oid in self.uncalled(tid, ap) if t.get("status") not in _pl().FINISHED else []:
            calls.setdefault(f"{pkg} {call}", []).append(oid)
        lines += [f"yazmalı {k} ({', '.join(v)} akışı çağıracak; kapanış bunu ister)" for k, v in calls.items()]
        if t.get("after"):
            lines.append("sonra   " + ", ".join(f"{a} {self.status_of(a)}" for a in t["after"]))
        for f in t.get("flows") or []:
            fid, _, branch = f.partition("#")
            flow = ap.flow(fid) if ap else None
            if flow is None:
                lines.append(f"akış    {fid}: arch/flows'ta yok (önce arch görevi ya da niyeti yaz)" if ap else f"akış    {fid}")
                continue
            spec = flow["spec"] if isinstance(flow["spec"], dict) else {}
            lines.append(f"akış    {fid}  {spec.get('entry', '?')} → {spec.get('service', '?')}")
            if branch:
                oc = (spec.get("outcomes") or {}).get(branch) or {}
                lines.append(f"dal     {branch}: " + (f"hata {oc['error']}, " if oc.get("error") else "") + f"test {oc.get('test', '?')}")
            for _, kind, what, _ in lay.archmap().plan(ap, fid)[:8]:
                owner = later.get(f"giriş:{fid}") if kind == "giriş" else \
                    next((o for k, o in later.items() if k.startswith(f"dal:{fid}#") and f"({k.rpartition('#')[2]})" in what), None)
                lines.append(f"eksik   {kind}: {what}" + (f"  → {owner} yazar, sen yazma" if owner else ""))
        deps = sorted({d for pkg in t.get("touches") or [] for d in uses.get(pkg, ())})
        feats = sorted({_pl().flow_id(f).split(".")[0] for f in t.get("flows") or []})
        tools = ([f"imza nightshift layout api {' '.join(deps[:3])}"] if deps else []) + \
                [f"hata kodları nightshift layout errors {x}" for x in feats[:1]] + ["yer nightshift layout find <ad>"]
        lines.append("araç    " + "; ".join(tools))
        files, shared = self.task_files(t, tid)
        linked, general = self.c.related_decisions(self.project, {"files": t.get("touches") or [], "flows": t.get("flows") or [],
                                                                   "scope_files": files})
        lines += [f"karar   {d.get('subject')}: {d.get('choice')}" + ("  [varsayım]" if d.get("assumption") is True else "")
                  + "  (arch/decisions.yaml, olduğu gibi)" for d in linked]
        if general:
            lines.append(f"karar   genel {len(general)} karar: nightshift show {t.get('work') or '<W-xxxx>'} --for writer")
        lines += [f"dosya   {f}" for f in files]
        markers = [f for f in shared if f.endswith("/__init__.py")]
        lines += [f"kayıt   {f}  (yalnız satır ekle)" for f in shared if f not in markers]
        if markers:
            lines.append(f"işaret  üst klasörlerin __init__.py dosyaları ({len(markers)}): yoksa boş aç, varsa dokunma")
        rule = {"test": "yalnız test yaz; kodda değişiklik gerekirse nightshift flag",
                "arch": "mimari değişiklik: kapanışta insan onayı",
                "fix": "hatayı önce kırmızı bir testle göster, sonra düzelt"}.get(str(t.get("kind")), "")
        work = t.get("work") or "<W-xxxx>"
        lines.append(f"kural   başka pakete dokunma; gerekirse: nightshift flag {work} <paket|akış> \"<neden>\"" + (f"; {rule}" if rule else ""))
        if t.get("flows"):
            rest: dict[str, set] = {}
            for k, o in later.items():
                rest.setdefault(o, set()).add(k.split(":")[0])
            lines.append(f"bitti   nightshift layout verify {' '.join(sorted({_pl().flow_id(f) for f in t['flows']}))} tam"
                         + (" (ertelenen: " + ", ".join(f"{o} {'/'.join(sorted(v))}" for o, v in sorted(rest.items()))
                            + "; nightshift close bunları beklemez)" if rest else "")
                         + ", nightshift layout check temiz")
        elif all(self.layer_of(p) == _pl().SIDE for p in t.get("touches") or []):
            lines.append("bitti   kapılar yeşil (alanın lint ve test komutları)")
        else:
            lines.append("bitti   nightshift layout check temiz, kapılar yeşil")
        if len(lines) > _pl().CARD_LINES:
            lines = lines[: _pl().CARD_LINES - 1] + [f"... {len(lines) - _pl().CARD_LINES + 1} satır daha (nightshift layout anchor <paket>)"]
        return lines

    def _after_tasks(self, after: list[str]) -> list[dict]:
        out = []
        for a in after:
            try:
                _, _, u = self.find(a)
            except self.c.Refuse:
                continue
            out.append(u)
        return out

    def bindings(self, t: dict) -> list[str]:
        """Feature görevinin üç bağı: akış kendi paketi, karar lib, kayıt infra. Lib after yoksa decision gerekçesi ya da 'karar yok'."""
        touches = t.get("touches") or []
        feats = [p for p in touches if self.layer_of(p) == "features"]
        if not feats:
            return []
        libs, stores = [], []
        for u in self._after_tasks(list(t.get("after") or [])):
            for p in u.get("touches") or []:
                layer = self.layer_of(p)
                if layer == "lib":
                    libs.append(p)
                elif layer == "infra":
                    stores.append(p)
        decision = str(t.get("decision") or "").strip()
        karar = ", ".join(dict.fromkeys(libs)) if libs else (decision if decision else "karar yok")
        kayit = ", ".join(dict.fromkeys(stores)) if stores else "yok"
        return [f"bağ     akış {', '.join(feats)}", f"bağ     karar {karar}", f"bağ     kayıt {kayit}"]

    def calls_into(self, tid: str, ap, layers: tuple[str, ...] | None):
        """(paket, çağrı, kullanan görev, faz): aynı fazda açık başka bir görevin akış adımı bu görevin paketini (`uses`)
        çağırıyor. layers None: yan uygulama dışındaki her katman."""
        pid, ph, t = self.find(tid)
        mine = {p for p in t.get("touches") or [] if "/" in p and (self.layer_of(p) in layers if layers else self.layer_of(p) != _pl().SIDE)}
        if not mine or t.get("kind") in ("test", "arch") or ap is None or ap.cfg.mapped or ap.cfg.ts:   # eşlemede paket kökü yok
            return
        for oid, o in ph["tasks"].items():
            if oid == tid or o.get("status") in _pl().FINISHED:
                continue
            for f in o.get("flows") or []:
                flow = ap.flow(_pl().flow_id(f))
                for step in (flow["spec"] if flow and isinstance(flow["spec"], dict) else {}).get("steps") or []:
                    if not isinstance(step, dict) or not step.get("call"):
                        continue
                    used = str(step.get("uses", "")).split(":")[0]
                    if used in mine and used not in (o.get("touches") or []):
                        yield used, str(step["call"]), oid, ph

    def unexposed(self, tid: str, ap) -> list[tuple[str, str, str, bool]]:
        """(paket, ad, kullanan görev, tahmin): aynı fazda açık başka bir görevin akışı bu görevin paketinden bu adı
        çağırıyor (ya da çağrılanın zorunlu parametresi bu paketin şeması) ve ad paket kökünün __all__'ında yok. Kullanan
        paket adı yalnız kökten import eder, başka paketin köküne yazamaz; adı açmak üreten görevin işidir (issue #7).
        tahmin: ad henüz kodda yok ve noktasız (kısa metot adı da olabilir)."""
        out: dict[tuple[str, str, str], bool] = {}
        for used, call, oid, ph in self.calls_into(tid, ap, ("lib", "features")):   # kök yüzeyi yalnız lib ve features'ta
            found = _pl().package_defs(ap, used)
            for name in _pl().call_names(call, found):
                if name not in ap.surface(used) and (name in found or self.last_maker(ph, used, oid) == tid):
                    guess = name not in found and "." not in call
                    out[(used, name, oid)] = out.get((used, name, oid), True) and guess   # bir kez kesinse kesin
        return [(*k, g) for k, g in out.items()]

    def uncalled(self, tid: str, ap) -> list[tuple[str, str, str]]:
        """(paket, çağrı, kullanan görev): aynı fazda açık başka bir görevin akışı bu görevin paketinden `Sınıf.metot`
        çağırıyor, paket onu tanımlamıyor ve bu görev paketin son üreticisi. Eksik metot faz ortasında bayrak olup insan
        beklemesin: üretici görev kapanmadan yazar."""
        out: dict[tuple[str, str, str], None] = {}
        for used, call, oid, ph in self.calls_into(tid, ap, None):
            for part in (x.strip() for x in call.split(",")):
                if self.last_maker(ph, used, oid) == tid and not _pl().defines(_pl().package_defs(ap, used), part):
                    out[(used, part, oid)] = None
        return list(out)

    def missing_calls(self, tid: str, root) -> list[str]:
        """Kapanış: aynı fazın akışlarının bu görevin paketinden çağıracağı sınıf, metot ve işlevler yazılmış mı."""
        lay = self.std()[0]
        cfg = lay.load(root)
        if cfg.std != "backend" or cfg.ts:
            return []
        return [f"akış çağrısı yok: {pkg} {call} tanımlamıyor; {oid} akışı onu çağıracak (bu görev paketin son üreticisi, "
                f"yazmazsan {oid} faz ortasında durur; akış yanlışsa ana oturum akışı düzeltir)"
                for pkg, call, oid in self.uncalled(tid, lay.archmap().Project(cfg, lay.list_files(cfg)))]

    def last_maker(self, ph: dict, pkg: str, oid: str) -> str | None:
        """Henüz yazılmamış adı yazacak görev: pakete dokunan açık görevlerden kullananın (oid) after zincirinde
        beklediği son üretici. Aralarında sıra olmayan birden çok son üretici varsa None: adı yazan kendi ağacında
        onu tanımlı bulur ve açar."""
        def before(uid: str) -> set[str]:
            seen: set[str] = set()
            todo = list((ph["tasks"].get(uid) or {}).get("after") or [])
            while todo:
                x = todo.pop()
                if x not in seen and x in ph["tasks"]:
                    seen.add(x)
                    todo += ph["tasks"][x].get("after") or []
            return seen
        makers = [uid for uid, u in ph["tasks"].items() if u.get("status") not in _pl().FINISHED
                  and u.get("kind") not in ("test", "arch") and pkg in (u.get("touches") or [])]
        waited = before(oid)
        makers = [u for u in makers if u in waited] or makers
        lasts = [u for u in makers if not any(u in before(v) for v in makers if v != u)]
        return lasts[0] if len(lasts) == 1 else None

    def missing_exports(self, tid: str, root) -> list[str]:
        """Kapanış: kullanan görevlerin isteyeceği adlar işin ağacında paket kökünden açılmış mı."""
        lay = self.std()[0]
        cfg = lay.load(root)
        if cfg.std != "backend" or cfg.ts:
            return []
        return [f"yüzey: {pkg} {name} adını paket kökünden açmıyor (__init__.py __all__); {oid} onu kökten import edecek"
                for pkg, name, oid, _ in self.unexposed(tid, lay.archmap().Project(cfg, lay.list_files(cfg)))]

    def split_entry(self, tid: str, t: dict, flow: dict, ap, live: dict) -> list[str]:
        """Akışı taşıyan görev girişi de yazar, meğer ki akışı üst katmanda başka açık görev taşısın (o zaman erteler).
        Girişi henüz kodda olmayan akışta, girişin paketine dokunan ama akışı taşımayan görev varsa plan belirsizdir:
        girişi kim yazacak (issue #7)."""
        entry = flow["spec"].get("entry")
        pkgs = _pl().entry_packages(ap, entry) if isinstance(entry, str) else []
        touches = lambda o: any(p == x or p.startswith(x + "/") or x.startswith(p + "/") for p in o.get("touches") or [] for x in pkgs)
        if not pkgs or touches(t) or f"giriş:{flow['id']}" in self.deferred(tid) or ap.entry_status(flow)[0] is True:
            return []
        return [f"{tid}: {flow['id']} girişini kendisi yazar; aynı fazdaki {oid} girişin paketine dokunuyor ama akışı taşımıyor. "
                f"Girişi {oid} yazacaksa akışı ona da bağla: nightshift plan edit {oid} --flow {flow['id']} ({tid} girişi ona erteler)"
                for oid, o in live.items() if oid != tid and o.get("status") not in _pl().FINISHED and o.get("kind") != "test"
                and touches(o) and flow["id"] not in (o.get("flows") or [])]
