"""Plan denetimi.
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


class PlanCheck:
    def check(self, only: str | None = None) -> tuple[list[str], list[str]]:
        lay, cfg, _ = self.std()
        errors, warnings = [], []
        bad = self.manifest_error()
        if bad:
            errors.append(f"mimari bildirimi okunamadı: {bad}")
        flows_known = None
        flow_specs = {}
        ap = None
        if cfg is not None and cfg.std == "backend":
            try:
                ap = lay.archmap().Project(cfg, lay.list_files(cfg))
                flows_known = {f["id"] for f in ap.flows}
                flow_specs = {f["id"]: f["spec"] for f in ap.flows if isinstance(f["spec"], dict)}
            except Exception:  # noqa: BLE001
                flows_known = None
        rdata, _, rbad = self.reqs()
        rfile = lay.requirements().FILE
        if rbad:
            errors.append(f"{rfile} okunamadı: {rbad} (faz çıkışı ve FR kapsamı denetlenemez; faz kapanmaz)")
        rq = lay.requirements()
        if not rbad and rdata is not None and cfg is not None and not cfg.ts:   # FR hatası iş kapanırken değil burada görünsün
            frs = {r["id"]: str(r.get("phase") or "") for r in rq.rows(rdata)}
            for ids, m in lay.fr_errors(self.main_arch, cfg):
                if not ids:
                    warnings.append(f"gereksinim: {m} (nightshift layout check)")
                elif not only or any(frs.get(i) == only for i in ids):
                    errors.append(f"{rfile}: {m} (nightshift layout check)")
        stray = sorted({r["phase"] for r in rq.rows(rdata) if isinstance(r.get("phase"), str) and rq.PHASE.match(r["phase"])}
                       - set(self.index()))   # bozuk phase RQ'da söylenir
        if stray:
            warnings.append(f"{rfile}: FR'lerin andığı faz planda yok: {', '.join(stray)} (nightshift plan phase <faz> --title …)")
        bad = self.c.read_decisions(self.project)[1]
        if bad:   # hata değil: onaylı planı kilitlemez; faz onayı ve geçişi okunana kadar durur
            warnings.append(f"arch/decisions.yaml okunamadı: {bad} (faz onayı ve geçişi kayıt düzelene kadar durur)")
        warnings += [f"karar onay bekliyor (geri dönüşü zor): {d.get('subject')}: {d.get('choice') or '?'}; faz onayı ve geçişi bunu ister"
                     for d in self.unsettled()] + self.superseded_leftovers()
        if self.env_gate_missing():   # gece fark edilmesi geç: göçler ve erişim kuralları hiç koşmadan faz kapanır
            planned = self.env_gate_task(only)
            if planned:
                warnings.append(f"{_pl().GATE_MISSING}; {planned} yazınca kalkar (bitince nightshift plan check --env ile dene)")
            else:
                errors.append(f"{_pl().GATE_MISSING}; {_pl().GATE_FIX_HINT}")
        lock = _pl().lock_missing(cfg) if cfg is not None else None
        if lock:
            errors.append(lock)
        errors += self.package_clashes()
        all_ids = {tid: (pid, t) for pid, ph in self.live().items() for tid, t in ph["tasks"].items()}
        for pid, ph in self.live().items():
            if only and pid != only:
                continue
            tasks = ph["tasks"]
            live = {tid: t for tid, t in tasks.items() if t.get("status") not in (_pl().FINISHED if pid == _pl().LANE else {"dropped"})}
            if len(live) > _pl().MAX_TASKS:
                warnings.append(f"{pid}: {len(live)} görev (> {_pl().MAX_TASKS}): fazı böl")
            # paketi açan arch görevi bu fazda ya da önceki (önceden planlanmış) bir fazda olabilir
            arch_pkgs = {p for qid, q in self.live().items() if (_pl().phase_no(qid) <= _pl().phase_no(pid) if pid != _pl().LANE else q.get("status") != "planned")
                         for t in q["tasks"].values() if t.get("kind") == "arch" and t.get("status") != "dropped"
                         for p in t.get("touches") or []}
            covered = {_pl().flow_id(f) for t in live.values() for f in t.get("flows") or []}
            frs, _, uncovered = self.fr_cover(pid)   # şerit (M) FR'nin P<n> fazı olamaz: boş döner
            if frs:   # FR'li faz: görevleri yazılınca her FR bir akışta ve çıkış akışları bir görevde (8.5); görevsiz faz hazırlığı bekler
                if ph.get("exit"):
                    warnings.append(f"{pid}: elle yazılmış exit yok sayılır (fazın FR'si var, çıkış onlardan türer): "
                                    f"nightshift plan phase {pid} --clear-exit")
                if live:
                    covered |= self.verified(pid, ph)
                    errors += [f"{pid}: {fr} hiçbir akışın satisfies'ında yok (akışı yaz: satisfies: [{fr}])" for fr in uncovered]
            for f in (self.exits(pid, ph) if live or not frs else []):
                if _pl().flow_id(f) not in covered:
                    errors.append(f"{pid}: çıkış akışı {f} hiçbir görevde yok")
            errors += [f"{pid}: {o}" for o in self.orphaned(ph)]
            errors += [f"{pid}: {e}" for e in self.unready(live)]
            warnings += [f"{pid}: {g}" for g in self.lib_gaps(pid)]
            for tid, t in live.items():
                for p in t.get("touches") or []:
                    app_name, pkg = self.split_touch(p)
                    layer, _, name = pkg.partition("/")
                    if layer == _pl().SIDE:
                        continue
                    use = cfg
                    if app_name:
                        try:
                            use = lay.load(self.project.root / app_name)
                        except lay.LayoutError:
                            use = None
                    if use is not None and layer not in use.layers:
                        errors.append(f"{tid}: katman yok: {layer}")
                        continue
                    inv = (use.inventory.get(layer) if use is not None else None)
                    if inv is not None and name and name not in inv and p not in arch_pkgs:
                        errors.append(f"{tid}: {p} envanterde yok ve fazda onu açan arch görevi yok")
                if len({self.layer_of(p) for p in t.get("touches") or []}) > 1:
                    warnings.append(f"{tid}: birden çok katmana dokunuyor; paralellik düşer, bölmeyi düşün")
                if (t.get("kind") not in ("test", "arch") and any(self.layer_of(p) == "features" for p in t.get("touches") or [])
                        and not t.get("decision")):
                    libs = [p for u in self._after_tasks(list(t.get("after") or [])) for p in u.get("touches") or [] if self.layer_of(p) == "lib"]
                    checked, used_lib = [], False
                    for f in t.get("flows") or []:
                        spec = flow_specs.get(_pl().flow_id(f)) or {}
                        steps = spec.get("steps") or []
                        if any(isinstance(s, dict) and s.get("check") for s in steps):
                            checked.append(_pl().flow_id(f))
                        if any(isinstance(s, dict) and str(s.get("uses") or "").startswith("lib/") for s in steps):
                            used_lib = True
                    if checked and not libs:
                        warnings.append(f"{tid}: karar yok: {checked[0]} check adımı var; --after ile lib görevi ya da "
                                        f"nightshift plan edit {tid} --decision \"serviste: <gerekçe>\"")
                    elif len(dict.fromkeys(checked)) >= 2 and not used_lib and not libs:
                        warnings.append(f"{tid}: karar lib'de olmalı: {checked[0]}")
                elif (t.get("kind") not in ("test", "arch") and any(self.layer_of(p) == "features" for p in t.get("touches") or [])
                      and str(t.get("decision") or "").startswith("serviste")):
                    libs = [p for u in self._after_tasks(list(t.get("after") or [])) for p in u.get("touches") or [] if self.layer_of(p) == "lib"]
                    checked, used_lib = [], False
                    for f in t.get("flows") or []:
                        spec = flow_specs.get(_pl().flow_id(f)) or {}
                        steps = spec.get("steps") or []
                        if any(isinstance(s, dict) and s.get("check") for s in steps):
                            checked.append(_pl().flow_id(f))
                        if any(isinstance(s, dict) and str(s.get("uses") or "").startswith("lib/") for s in steps):
                            used_lib = True
                    if len(dict.fromkeys(checked)) >= 2 and not used_lib and not libs:
                        warnings.append(f"{tid}: karar lib'de olmalı: {checked[0]}")
                for a in t.get("after") or []:
                    if a not in all_ids:
                        if self.status_of(a) is None:   # arşivlenmiş fazın görevi bitmiştir
                            errors.append(f"{tid}: after {a} yok")
                    elif all_ids[a][1].get("status") == "dropped" and t.get("status") not in _pl().FINISHED:
                        errors.append(f"{tid}: after {a} düşürülmüş; görev sonsuza kadar bekler (after'ı kaldır: nightshift plan edit {tid} --drop-after {a}; ya da görevi düşür)")
                    elif self.tiers(all_ids[a][1])[0] > self.tiers(t)[1] and not self.side_only(all_ids[a][1]) and not self.side_only(t):
                        warnings.append(f"{tid}: after {a} üst katmanda (katman sırası ters)")
                for f in t.get("flows") or []:
                    fid = _pl().flow_id(f)
                    feat = f"features/{fid.split('.')[0]}"
                    if flows_known is not None and fid not in flows_known and feat not in arch_pkgs and not fid.startswith("widgets."):
                        warnings.append(f"{tid}: akış {fid} arch/flows'ta yok (niyet önce yazılmalı)")
                    if fid in flow_specs and "#" not in f and t.get("kind") != "test" and t.get("status") not in _pl().FINISHED:
                        warnings += self.split_entry(tid, t, ap.flow(fid), ap, live)
                    for step in (flow_specs.get(fid) or {}).get("steps") or []:
                        used = str(step.get("uses", "")).split(":")[0] if isinstance(step, dict) else ""
                        if used.startswith("features/") and used != feat:
                            others = [uid for uid, u in live.items() if uid != tid and used in (u.get("touches") or [])]
                            missing = [o for o in others if o not in (t.get("after") or [])]
                            if missing:
                                warnings.append(f"{tid}: {fid} {used} kullanıyor; aynı fazdaki {', '.join(missing)} için after yok")
            seen: set[str] = set()

            def visit(tid: str, path: tuple[str, ...]) -> None:
                if tid in path:
                    errors.append("after döngüsü: " + " → ".join((*path, tid)))
                    return
                if tid in seen or tid not in all_ids:
                    return
                seen.add(tid)
                for a in all_ids[tid][1].get("after") or []:
                    visit(a, (*path, tid))
            for tid in live:
                visit(tid, ())
        return sorted(set(errors)), sorted(set(warnings))
