"""Plan görünümü: önizleme, dilim ve süzgeç.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re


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


class PlanView:
    def preview(self, pid: str | None, depth: str | None = None) -> list[str]:
        """Onaydan önce fazın planı. Derinlik neyin gösterileceğini seçer. Eksik plan da basılır; onay yine kapıdadır."""
        depth = depth or self.review()
        if depth not in _pl().REVIEWS:
            raise self.c.Refuse(f"inceleme derinliği yok: {depth}; olanlar: {', '.join(_pl().REVIEWS)}", 2)
        if pid is None:
            pid = next((p for p, r in self.index().items() if r.get("status") == "active" and not r.get("archive")), None)
            if pid is None:
                raise self.c.Refuse("etkin faz yok: nightshift plan preview <faz>")
        if pid not in self.index() or self.index()[pid].get("archive"):
            raise self.c.Refuse(f"faz yok: {pid}")
        ph = self.load(pid)
        out = [f"{pid}  {ph.get('title', '')}" + (f" — {ph['goal']}" if ph.get("goal") else ""),
               f"inceleme: {depth}"]
        data, _, bad = self.reqs()
        rq = self.std()[0].requirements()
        rows = [r for r in rq.rows(data) if r.get("phase") == pid] if data is not None and not bad else []
        out.append("iş")
        if bad:
            out.append(f"  {rq.FILE} okunamadı: {bad}")
        elif not rows:
            exits = [_pl().flow_id(f) for f in self.exits(pid, ph)]
            out.append("  " + (ph.get("goal") or ph.get("title") or "FR yok"))
            if exits:
                out.append("  çıkış: " + ", ".join(exits))
        else:
            feats: dict[str, list[dict]] = {}
            for r in rows:
                feats.setdefault(str(r.get("feature") or "?"), []).append(r)
            for feat, frs in feats.items():
                out.append(f"  {feat}")
                for r in frs:
                    out.append(f"    {r['id']} {r.get('actor') or '?'}: {r.get('does')}")
        out.append("kararlar")
        dec = self.std()[0].decisions()
        ids = {r["id"] for r in rows}
        shown = 0
        for d in self.decisions():
            if dec.status(d) == "superseded":
                continue
            bound = {str(x) for x in dec.as_list(d.get("requirements"))}
            if bound and ids and not (bound & ids):
                continue
            if bound and not ids:
                continue
            mark = " (açık)" if dec.status(d) == "open" else " (varsayım)" if dec.yes(d.get("assumption")) else ""
            hard = " geri alınmaz" if dec.no(d.get("reversible")) else ""
            out.append(f"  {dec.label(d)}: {d.get('choice') or '?'}{hard}{mark}")
            shown += 1
        if not shown:
            out.append("  yok")
        out.append("akışlar")
        specs = self._flow_specs()
        tasks = self.flow_tasks()
        flows = self.fr_cover(pid)[1] if rows else [_pl().flow_id(f) for f in self.exits(pid, ph)]
        if rows:
            for fr in self.fr_cover(pid)[2]:
                out.append(f"  {fr} karşılanmıyor")
        if not flows and not (rows and self.fr_cover(pid)[2]):
            out.append("  yok")
        for fid in flows:
            spec = specs.get(fid) or {}
            entry = str(spec.get("entry") or "giriş yok")
            branches = ", ".join(str(n) for n in (spec.get("outcomes") or {})) if isinstance(spec.get("outcomes"), dict) else ""
            who = ", ".join(f"{tid} {st}" for tid, st in tasks.get(fid, []) if tid.startswith(pid + "-")) or "görev yok"
            out.append(f"  {fid}  {entry}" + (f"  dallar: {branches}" if branches else "") + f"  {who}")
        out.append("veri")
        names = sorted({m.group(1) for r in rows for k in ("reads", "writes") for x in rq.targets(r, k) if (m := rq.TARGET.match(x))})
        lay, cfg, _ = self.std()
        dm = None if cfg is None else cfg.data
        if dm is None:
            dm = lay.datamodel().read(self.arch_root, self.c.parse_yaml)[0]
        ents = lay.datamodel().entities(dm) if dm is not None else {}
        if not names:
            out.append("  yok")
        elif dm is None:
            out.append(f"  {lay.datamodel().FILE} yok")
        else:
            for name in names:
                spec = ents.get(name)
                out.append(f"  {name}: " + (lay.datamodel().entity_line(spec) if spec else "data.yaml'da yok"))
        out.append("modüller")
        live = [(tid, t) for tid, t in ph["tasks"].items() if t.get("status") != "dropped"]
        live.sort(key=lambda it: (self.tiers(it[1])[0], it[0]))
        if not live:
            out.append("  görev yok")
        for tid, t in live:
            after = ", ".join(t.get("after") or [])
            flows_ = ", ".join(_pl().flow_id(f) for f in t.get("flows") or [])
            out.append(f"  {tid}  {', '.join(t.get('touches') or []) or 'paket yok'}"
                       + (f"  after {after}" if after else "")
                       + (f"  {flows_}" if flows_ else ""))
            for pkg in t.get("touches") or []:
                if self.layer_of(pkg) == "lib":
                    out += self.std()[0].libtree().preview_lines(pkg, self.lib_spec(pkg))
        out.append("durak")
        stops = list(self.unplanned(pid))
        errors, warnings = self.check(pid)
        stops += errors
        stops += [w for w in warnings if "karar yok" in w or "karar onay bekliyor" in w or "karar lib'de olmalı" in w]
        have = {p for _, t in live for p in t.get("touches") or []}
        if self.fr_cover(pid)[0]:
            stops += self.entry_gaps(flows, have)
        if not self.fr_cover(pid)[0]:
            stops += self.lib_gaps(pid)
        if drafts := self.drafts():
            stops.append("commit'lenmemiş: " + ", ".join(drafts))
        if stop := re.search(r"\(durak:[^)]*\)", str(ph.get("goal") or "")):
            stops.append(stop.group(0))
        if not stops:
            out.append("  yok")
        else:
            out += [f"  {s}" for s in dict.fromkeys(stops)]
        ready = (bool(live) and not self.unplanned(pid) and not self.lib_gaps(pid) and not errors and not self.unsettled()
                 and not self.drafts()
                 and not any("karar yok" in s or "karar lib'de olmalı" in s or s.endswith("yüzey görevi yok")
                             or s.startswith("yüzey envanterde yok") or s.startswith("giriş tanınmadı")
                             or s.endswith(": ağaç yok") or "derin klasör" in s or "aynı kavram" in s for s in stops))
        out.append("onay: hazır" if ready else "onay: durur")
        return self._preview_depth(out, depth)

    def _preview_depth(self, lines: list[str], depth: str) -> list[str]:
        """İnceleme derinliği: hepsi bütün bölümler; akış yalnız akışlar; önemli açık ve geri alınmaz kararlar; doğrudan yalnız durak."""
        if depth == "hepsi":
            return lines
        keep = {"akış": {"akışlar", "durak"}, "önemli": {"kararlar", "durak"}, "doğrudan": {"durak"}}[depth]
        out, section = [], ""
        for line in lines:
            if line in ("iş", "kararlar", "akışlar", "veri", "modüller", "durak") or line.startswith("onay:"):
                section = line if not line.startswith("onay:") else "onay"
            if section in ("", "onay") or section in keep:
                if depth == "önemli" and section == "kararlar" and line.startswith("  ") and line != "  yok":
                    if not any(mark in line for mark in ("geri alınmaz", "(açık)", "(varsayım)")):
                        continue
                out.append(line)
        if depth == "önemli" and "kararlar" in out and out[out.index("kararlar") + 1:out.index("durak")] == []:
            out.insert(out.index("durak"), "  yok")
        return out

    def _flow_specs(self) -> dict[str, dict]:
        self.entry_branches("")
        return self._entry_branches

    def _task_touching(self, pid: str, touch: str, flows: list[str]) -> str | None:
        """Aynı pakete ve bu akışların hepsine dokunan düşmemiş görev."""
        want = set(flows)
        for tid, t in self.load(pid)["tasks"].items():
            if t.get("status") == "dropped" or touch not in (t.get("touches") or []):
                continue
            if want <= set(t.get("flows") or []):
                return tid
        return None

    def slice_feature(self, pid: str, feature: str) -> list[str]:
        """Feature diliminin görevlerini akışlardan kurar. Her FR için görev açmaz. Girişi olmayan cümle akış olmaz."""
        if pid not in self.index():
            raise self.c.Refuse(f"faz yok: {pid}")
        data, sat, bad = self.reqs()
        rq = self.std()[0].requirements()
        if bad:
            raise self.c.Refuse(f"{rq.FILE} okunamadı: {bad}")
        if data is None:
            raise self.c.Refuse(f"{rq.FILE} yok")
        rows = [r for r in rq.rows(data) if r.get("phase") == pid and r.get("feature") == feature]
        if not rows:
            raise self.c.Refuse(f"{pid}: {feature} FR'si yok")
        frs = [r["id"] for r in rows]
        flows = sorted(fid for fid, ids in sat.items() if set(ids) & set(frs))
        bare = [f for f in frs if f not in {x for ids in sat.values() for x in ids}]
        specs = self._flow_specs()
        infra, libs, checks = [], [], 0
        surfaces: dict[str, list[str]] = {}
        unknown = []
        for fid in flows:
            spec = specs.get(fid) or {}
            for step in spec.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                if step.get("check"):
                    checks += 1
                used = str(step.get("uses") or "").split(":")[0]
                if used.startswith("infra/"):
                    infra.append(used)
                elif used.startswith("lib/"):
                    libs.append(used)
            entry = str(spec.get("entry") or "").strip()
            pkg = _pl().flow_surface(entry)
            if pkg:
                surfaces.setdefault(pkg, []).append(fid)
            elif not (entry == "call" or entry.startswith("call ")):
                unknown.append(f"{fid} {entry or 'giriş yok'}")
        notes = [f"karşılanmıyor: {f}" for f in bare]
        made = []
        def ensure(touch: str, title: str, flow_ids: list[str], after: list[str], decision: str | None = None) -> str:
            have = self._task_touching(pid, touch, flow_ids)
            if have:
                made.append(f"duruyor {have} {touch}")
                return have
            extra = {"decision": decision} if decision else None
            tid = self.add(pid, "build", title, [touch], flow_ids, after, extra=extra)
            made.append(f"açıldı {tid} {touch}")
            return tid
        infra_ids = [ensure(p, f"Kayıt {p.split('/')[-1]}", [], []) for p in dict.fromkeys(infra)]
        lib_ids = [ensure(p, f"Karar {p.split('/')[-1]}", [], []) for p in dict.fromkeys(libs)]
        data, bad = self.lib_record()
        rows = self.std()[0].libtree().rows(data) if data is not None and not bad else {}
        for p in dict.fromkeys(libs):
            if p.split("/")[-1] not in rows:
                notes.append(f"{p}: ağaç yok")
        decision = None
        if checks and not libs:
            decision = "serviste: tek kontrol" if checks == 1 else "serviste: birden çok kontrol"
        feat = f"features/{feature}"
        have = self._task_touching(pid, feat, flows)
        if have:
            missing = [f for f in flows if f not in (self.find(have)[2].get("flows") or [])]
            if missing:
                self.edit(have, None, missing, [])
                made.append(f"akış eklendi {have}")
            else:
                made.append(f"duruyor {have} {feat}")
            if decision and not self.find(have)[2].get("decision"):
                self.set_task(have, decision=decision)
            fid = have
        else:
            fid = self.add(pid, "build", feature, [feat], flows, infra_ids + lib_ids, extra={"decision": decision} if decision else None)
            made.append(f"açıldı {fid} {feat}")
        inv = self.interface_inventory()
        for pkg, fids in surfaces.items():
            name = pkg.partition("/")[2] if pkg.startswith("interface/") else pkg
            if pkg.startswith("interface/") and name not in inv:
                notes.append(f"yüzey envanterde yok: {pkg}")
                continue
            ensure(pkg, f"Yüzey {name}", fids, [fid])
        notes += [f"giriş tanınmadı: {u}" for u in unknown]
        return made + notes

    def fr_rows(self, phase: str | None) -> list[str]:
        """plan tasks --reqs: FR başına faz, aktör, akış ve akışın görevi (durumuyla); hesaplanır, yazılmaz."""
        data, _, bad = self.reqs()
        rq = self.std()[0].requirements()
        if bad:
            raise self.c.Refuse(f"{rq.FILE} okunamadı: {bad}")
        if data is None:
            return [f"{rq.FILE} yok: gereksinim listesi kapalı"]
        by_flow = {f: [f"{tid} {st}" for tid, st in ts] for f, ts in self.flow_tasks().items()}
        out = []
        for r in rq.rows(data):
            if phase and r.get("phase") != phase:
                continue
            how = "; ".join(f"{f}: {', '.join(by_flow.get(f, [])) or 'görev yok'}" for f in self.fr_flows(r["id"])) or "akış yok (akışa satisfies yaz)"
            out.append(f"{r['id']} {r.get('phase') or '?':3} {r.get('actor') or '?'}: {r.get('does')} — {how}")
        return out or ["FR yok"]

    def select(self, phase: str | None, layer: str | None, kind: str | None, status: str | None, flow: str | None) -> list[str]:
        _, _, pc = self.std()
        codes = pc.get("codes") or {}
        index = self.index()
        pids = [phase] if phase else [p for p, r in index.items() if r.get("status") in ("active", "lane") and not r.get("archive")]
        statuses = set(status.split(",")) if status else None
        out = []
        for pid in pids:
            if pid not in index:
                raise self.c.Refuse(f"faz yok: {pid}")
            for tid, t in self.load(pid)["tasks"].items():
                if pid == _pl().LANE and not phase and not statuses and t.get("status") in _pl().FINISHED:
                    continue   # şeridin biten görevleri süzgeçsiz listeyi büyütmez
                layers = {self.layer_of(p) for p in t.get("touches") or []}
                if layer and layer not in layers and layer.upper() != _pl().TASK.match(tid).group(2) \
                        and not any(codes.get(x) == layer.upper() for x in layers):
                    continue
                if kind and t.get("kind") != kind:
                    continue
                if statuses and t.get("status") not in statuses:
                    continue
                if flow and not any(_pl().flow_id(f) == flow or _pl().flow_id(f).startswith(flow + ".") for f in t.get("flows") or []):
                    continue
                out.append(self.task_line(tid, t))
        return out
