"""Plan dağıtımı: sıra, tahta ve iz.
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


class PlanBoard:
    def next_planned(self) -> str | None:
        rows = [pid for pid, r in self.index().items() if not r.get("archive") and r.get("status") == "planned"]
        return min(rows, key=_pl().phase_no) if rows else None

    # ── dağıtım ──
    def busy(self, phases: dict) -> dict[str, str]:
        """Paket -> onu tutan görev (alınmış, engelli ya da bekleyen)."""
        out: dict[str, str] = {}
        for ph in phases.values():
            for tid, t in ph["tasks"].items():
                if t.get("status") in _pl().HELD:
                    for p in t.get("touches") or []:
                        out[p] = f"{tid}" + (f" {t['work']}" if t.get("work") else "")
        return out

    def stuck_merges(self) -> list[str]:
        if not hasattr(self, "_stuck"):
            self._stuck = self.c.unmerged_failures(self.project)
        return self._stuck

    def blockers(self, ph: dict, tid: str, t: dict, busy: dict[str, str]) -> list[str]:
        reasons = []
        if self.stuck_merges():
            reasons.append(f"ana dala birleşmeyen iş: {', '.join(self.stuck_merges())} (her yeni iş onu birleştirmeye çalışır; kullanıcı çözer)")
        ap = _pl().approval(ph)
        pid = _pl().TASK.match(tid).group(1)
        if ap and tid not in (ap.get("tasks") or []) and not self.completes(pid, ph, tid, t):
            why = self.out_of_scope(pid, ph, tid) if ap.get("scope") else ""
            if why is not None:   # None: kapsam içi
                reasons.append("plan onayından sonra eklendi" + (f" (kapsam dışı: {why})" if why else "")
                               + f"; kullanıcı onaylayınca başlar (nightshift plan approve {tid} ya da faz)")
        below = self.below(pid, ph, tid, t)
        lower = sorted(uid for uid, u in below if u.get("status") not in _pl().FINISHED)
        if lower:
            reasons.append("katman sırası: alt katman bitmedi (" + ", ".join(lower) + ")")
        else:
            gate = self.tier_gate_block(pid, ph, t, below)
            reasons += [gate] if gate else []
        waits = [a for a in t.get("after") or [] if self.status_of(a) != "done"]
        if waits:
            reasons.append("after: " + ", ".join(waits))
        for p in t.get("touches") or []:
            if p in busy and not busy[p].startswith(tid + " ") and busy[p] != tid and not self.waits_for(busy[p].split()[0], tid):
                reasons.append(f"paket meşgul: {p} ({busy[p]})")
        return reasons

    def waits_for(self, holder: str, tid: str) -> bool:
        """holder görevi tid'i bekliyor (nightshift flag): yazmıyor, sürdüğünde tid'in dalını birleştirir; çakışma sayılmaz."""
        try:
            _, _, h = self.find(holder)
        except self.c.Refuse:
            return False
        return h.get("status") == "waiting" and h.get("on") == tid

    def schedule(self, only: str | None = None) -> dict:
        phases = self.live()
        busy = self.busy(phases)
        out = {"ready": [], "resume": [], "waiting": [], "proposed": [], "running": []}
        claimed: dict[str, str] = {}
        held: list[tuple[str, list[str], list[str]]] = []  # (görev, dosyalar, ortak dosyalar): aynı turda çakışmasın
        for ph in phases.values():
            held += [(tid, *self.task_files(t, tid)) for tid, t in ph["tasks"].items() if t.get("status") in _pl().HELD]
        for pid, ph in sorted(phases.items(), key=lambda kv: kv[0] == _pl().LANE):   # şerit faz görevlerinden sonra
            if only and pid != only:
                continue
            for tid, t in ph["tasks"].items():
                st = t.get("status")
                dep = self.status_of(t["on"]) if st == "waiting" and t.get("on") and t.get("work") else ""
                if dep == "done":
                    out["resume"].append((tid, t, [f"{t['on']} bitti: nightshift claim {t['work']} (bağımlılık dalı birleşir), sonra writer"]))
                elif dep in ("dropped", None):
                    out["resume"].append((tid, t, [f"{t['on']} düşürüldü: nightshift claim {t['work']} (bağ kalkar; gereken dosya için nightshift rescope), sonra writer"]))
                elif st in _pl().HELD:
                    out["running"].append((tid, t, [f"{st}" + (f" {t['work']}" if t.get("work") else "") + (f" → {t['on']}" if t.get("on") else "")]))
                elif st == "proposed" and not self.startable(pid, ph, tid, t):
                    out["proposed"].append((tid, t, [f"onay bekliyor (from {t['from']})" if t.get("from") else "onay bekliyor",
                                                     *filter(None, [self.reviewed_behavior(t)])]))
            if ph.get("status") not in ("active", "lane"):
                continue
            todo = sorted(((tid, t) for tid, t in ph["tasks"].items() if self.startable(pid, ph, tid, t)),
                          key=lambda x: (self.tiers(x[1])[0], x[0]))
            for tid, t in todo:
                reasons = self.blockers(ph, tid, t, busy)
                reasons += [f"aynı turda {claimed[p]} ile aynı paket: {p}" for p in t.get("touches") or [] if p in claimed]
                dirty = self.c.uncommitted(self.project, sorted({f.split("#")[0] for f in t.get("flows") or []}))
                reasons += [f"akış commit'lenmemiş: {', '.join(dirty)} (faz hazırlığını commit'le; iş son commit'ten açılır)"] if dirty else []
                files, shared = self.task_files(t, tid)
                for other, ofiles, oshared in held:
                    hit = next((f"{a} ↔ {b}" for a in files for b in ofiles
                                if self.c.paths_overlap(a, b) and not (a == b and a in shared and b in oshared)), None)
                    if hit and other != tid and not self.waits_for(other, tid) and not any(other in r for r in reasons):
                        reasons.append(f"dosya çakışması: {other} ({hit})")
                if reasons:
                    out["waiting"].append((tid, t, reasons))
                else:
                    out["ready"].append((tid, t, []))
                    held.append((tid, files, shared))
                    for p in t.get("touches") or []:
                        claimed[p] = tid
        return out

    # ── okuma araçları (kısa çıktı) ──
    def task_line(self, tid: str, t: dict) -> str:
        extra = (f" [{t['work']}]" if t.get("work") else "") + (f" → {t['on']}" if t.get("on") else "")
        return f"{tid:8} {t.get('status', '?'):8} {t.get('kind', '?'):5} {', '.join(t.get('touches') or []):26} {t.get('title', '')}{extra}"

    def board(self) -> list[str]:
        lines = []
        names = self.tier_names()
        for pid, row in self.index().items():
            if row.get("archive"):
                lines.append(f"{pid:4} done     {row.get('title', '')}  ({row.get('tasks', 0)} görev, {row['archive']})")
                continue
            ph = self.load(pid)
            tasks = ph["tasks"]
            if pid == _pl().LANE:
                open_ = [tid for tid, t in tasks.items() if t.get("status") not in _pl().FINISHED]
                lines.append(f"{pid:4} şerit    {ph.get('title', '')}: {len(open_)} açık, {len(tasks) - len(open_)} bitmiş"
                             + (f" ({', '.join(open_[:6])}{', …' if len(open_) > 6 else ''})" if open_ else ""))
                continue
            lines.append(f"{pid:4} {ph.get('status', 'planned'):8} {ph.get('title', '')}" + (f" — {ph['goal']}" if ph.get("goal") else "")
                         + ((" (kapsam düştü: yeniden onay)" if self.scope_dropped(pid, ph) else " (kapsam onaylı)")
                            if _pl().approval(ph).get("scope") else ""))
            frs = self.fr_progress(pid)
            if not tasks:
                lines.append("     görev yok" + (f" · {frs}" if frs else ""))
                continue
            by_tier: dict[int, list[dict]] = {}
            for t in tasks.values():
                by_tier.setdefault(self.tiers(t)[0], []).append(t)
            parts = []
            for n in sorted(by_tier):
                ts = [t for t in by_tier[n] if t.get("status") != "dropped"]
                if ts:
                    label = ", ".join(names.get(n, [])) or f"sıra {n}"
                    parts.append(f"{label}: {sum(t.get('status') == 'done' for t in ts)}/{len(ts)}")
            exit_flows = [_pl().flow_id(f) for f in self.exits(pid, ph)]
            done_flows = self.verified(pid, ph)
            if exit_flows:
                parts.append(f"çıkış akışı {sum(f in done_flows for f in exit_flows)}/{len(exit_flows)}")
            if frs:
                parts.append(frs)
            gap = self.data_gap(pid) if ph.get("status") == "active" else None
            if gap:
                parts.append(gap)
            lines.append("     " + " · ".join(parts))
            counts: dict[str, int] = {}
            for t in tasks.values():
                counts[t.get("status", "?")] = counts.get(t.get("status", "?"), 0) + 1
            lines.append("     " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
            if ph.get("status") == "active":
                lines += self.feature_board(pid)
        bad = self.reqs()[2]
        applied = "" if bad else self.decisions_applied()   # okunamayan FR dosyasında sayı yanlış güvence olur
        if lines and applied:
            lines.append(applied)
        if lines and bad:   # FR satırları ve türeyen çıkış düşer; sessiz kalmasın
            lines.append(f"{self.std()[0].requirements().FILE} okunamadı ({bad}): FR sayıları gösterilmiyor; nightshift plan check")
        drafts = self.drafts()
        if lines and drafts:
            lines.append(f"onaysız taslak: {', '.join(drafts)} commit'lenmemiş (onay commit'lenmiş hâle dayanır: önce commit'le, sonra onayla)")
        if lines and lines != ["faz yok: nightshift plan phase P1 --title \"...\" --activate"]:
            held = [it for it in _pl().backlog_items(self.c, self) if it.get("status") == "open" and it.get("severity") in _pl().GATED]
            bits = [f"{sev} {sum(it.get('severity') == sev for it in held)}" for sev in _pl().GATED if any(it.get("severity") == sev for it in held)]
            if bits:
                lines.append("birikim: " + ", ".join(bits))
        return lines or ["faz yok: nightshift plan phase P1 --title \"...\" --activate"]

    def decisions_applied(self) -> str:
        """Tahta satırı: FR'ye bağlı geçerli kararların kaçının bütün FR'leri karşılandı (ölçüt fr_done). Açık ve yerine
        geçilmiş karar sayılmaz; FR'ye bağlı karar yoksa boş."""
        dec = self.std()[0].decisions()
        bound = [d for d in dec.valid(self.decisions()) if dec.as_list(d.get("requirements"))]
        if not bound:
            return ""
        done = sum(all(self.fr_done(x) for x in dec.as_list(d.get("requirements"))) for d in bound)
        return f"karar {done}/{len(bound)} uygulandı"

    def fr_progress(self, pid: str) -> str:
        """Tahta satırı: fazın karşılanan FR'leri ("FR 3/5"; ölçüt fr_done); FR'siz fazda boş."""
        frs = self.fr_cover(pid)[0]
        return f"FR {sum(map(self.fr_done, frs))}/{len(frs)}" if frs else ""

    def data_gap(self, pid: str) -> str | None:
        """Tahta parçası: etkin fazın veri kıyasındaki hata sayısı (data-diff --phase). Kod kıyası yapılamayan projede
        (nosql, eşlemeli) sıfır yazılmaz: yanlış güvence olur. data.yaml yoksa None."""
        lay, cfg, _ = self.std()
        if cfg is None or cfg.ts or cfg.data is None:
            return None
        try:
            n = lay.data_diff(self.arch_root, pid)[1]
        except (lay.LayoutError, ValueError, OSError) as exc:
            return f"veri kıyası koşmadı ({exc})"
        if str(cfg.manifest.get("profile") or "") != "sql" or cfg.mapped:
            return "veri: kod kıyası yok" + (f", {n} plan hatası" if n else "")
        return f"veri farkı {n}"

    def drafts(self) -> list[str]:
        """Commit'lenmemiş gereksinim, veri modeli ve lib ağacı: onaylı plan bunların commit'lenmiş hâline dayanır."""
        lay = self.std()[0]
        files = [lay.requirements().FILE, lay.datamodel().FILE, lay.libtree().FILE]
        out = self.c.git(["status", "--porcelain", "--", *[self.prefix + f for f in files]], self.project.root)[1]
        dirty = {ln.split(None, 1)[-1] for ln in out.splitlines() if ln.strip()}   # git çıktısı baştan kırpılmış olabilir; yollar depo köküne göre
        return [f for f in files if self.prefix + f in dirty]

    def role_lines(self) -> list[str]:
        """digest: rol başına kullanıcının gözünden durum, faz sırasıyla; karşılanan FR ✓, öteki planlı fazıyla."""
        data, _, bad = self.reqs()
        if data is None or bad:
            return []
        rq = self.std()[0].requirements()
        roles: dict[str, list[str]] = {}
        for r in sorted(rq.rows(data), key=lambda r: (_pl().phase_no(r["phase"]) if _pl().PHASE.match(str(r.get("phase"))) else 1 << 30, r["id"])):
            mark = "✓" if self.fr_done(r["id"]) else f"({r.get('phase') or '?'})"
            roles.setdefault(str(r.get("actor") or "?"), []).append(f"{r.get('does')} {mark}")
        return [f"{a}: " + " · ".join(roles[a]) for a in sorted(roles, key=lambda a: (a == rq.SYSTEM, a))]

    def taslak_report(self) -> list[str]:
        """taslak kipinde faz sonu ya da kesilince: yazılan akışlar, notlar, tek soru."""
        if self.stop() != "taslak" or not self.ready():
            return []
        pid = next((p for p, r in self.index().items() if r.get("status") == "active" and not r.get("archive")), None)
        if pid is None:
            archived = [p for p, r in self.index().items() if r.get("archive") and p != _pl().LANE]
            pid = max(archived, key=_pl().phase_no) if archived else None
        out = ["taslak rapor:"]
        out.append("akışlar:")
        specs = self._flow_specs()
        flows = []
        if pid:
            ph = self.load(pid)
            flows = self.fr_cover(pid)[1] if self.fr_cover(pid)[0] else [_pl().flow_id(f) for f in self.exits(pid, ph)]
        if not flows:
            out.append("  yok")
        for fid in flows:
            spec = specs.get(fid) or {}
            entry = str(spec.get("entry") or "giriş yok")
            branches = ", ".join(str(n) for n in (spec.get("outcomes") or {})) if isinstance(spec.get("outcomes"), dict) else ""
            out.append(f"  {fid}  {entry}" + (f"  dallar: {branches}" if branches else ""))
        out.append("notlar:")
        notes = [(p, i, x) for p, i, x in self.open_assumptions() if pid is None or p == pid]
        if not notes:
            out.append("  yok")
        for p, i, x in notes:
            out.append(f"  {p} {i}. {x.get('text')} → {', '.join(x.get('on') or []) or '-'}")
        out.append("bunlardan değiştirmek istediğin var mı?")
        return out

    def flow_tasks(self) -> dict[str, list[tuple[str, str]]]:
        """Akış -> onu yazan görevler (kimlik, durum), arşivlenmiş fazlar ve şerit dahil, düşürülenler hariç; okunamayan faz atlanır."""
        out: dict[str, list[tuple[str, str]]] = {}
        for qid in self.index():
            try:
                tasks = self.load(qid)["tasks"]
            except self.c.Refuse:
                continue
            for tid, t in tasks.items():
                if t.get("status") == "dropped":   # düşürülen görev akışı görevli göstermez
                    continue
                for f in t.get("flows") or []:
                    out.setdefault(_pl().flow_id(f), []).append((tid, str(t.get("status"))))
        return out

    def trace(self, phase: str | None, open_only: bool) -> list[str]:
        """plan trace: özellik -> FR -> akış -> görev ağacı, ✓ (ölçüt fr_done, tahtayla aynı) ve FR'ye bağlı kararlar.
        Süzgeçsiz özellik başına tek satır; --phase ya da --open FR ayrıntısını verir (--open yalnız karşılanmayanlar)."""
        data, sat, bad = self.reqs()
        lay = self.std()[0]
        rq, dec = lay.requirements(), lay.decisions()
        if bad:
            raise self.c.Refuse(f"{rq.FILE} okunamadı: {bad}")
        if data is None:
            return [f"{rq.FILE} yok: gereksinim listesi kapalı"]
        if phase and phase not in self.index():
            raise self.c.Refuse(f"faz yok: {phase}")
        finished = set().union(*(self.phase_done(q) for q in self.index() if q != _pl().LANE))   # fr_done ile aynı ölçüt
        flows = {r["id"]: self.fr_flows(r["id"]) for r in rq.rows(data)}
        ok = lambda fr: any(f in finished for f in flows.get(fr) or self.fr_flows(fr))
        rows = sorted((r for r in rq.rows(data) if not phase or r.get("phase") == phase),   # erken faz önce
                      key=lambda r: _pl().phase_no(str(r.get("phase"))) if _pl().PHASE.match(str(r.get("phase"))) else 1 << 30)
        tasks = self.flow_tasks()
        feats: dict[str, list[dict]] = {}
        for r in rows:
            feats.setdefault(str(r.get("feature") or "?"), []).append(r)
        out = []
        for f, frs in feats.items():
            n = sum(map(ok, (r["id"] for r in frs)))
            if open_only and n == len(frs):
                continue
            out.append(f"{f}  {n}/{len(frs)} ✓")
            for r in frs if phase or open_only else []:
                if open_only and ok(r["id"]):
                    continue
                how = "; ".join(f"{fl}: " + (", ".join(f"{t} {st}" for t, st in tasks.get(fl, [])) or "görev yok")
                                for fl in flows[r["id"]]) or "akış yok"
                out.append(f"  {r['id']} {r.get('phase') or '?':3} {r.get('actor') or '?'}: {r.get('does')} — {how}" + (" ✓" if ok(r["id"]) else ""))
        ids = {r["id"] for r in rows}
        bound = [d for d in self.decisions() if dec.status(d) != "superseded" and dec.as_list(d.get("requirements"))
                 and (not phase or {str(x) for x in dec.as_list(d.get("requirements"))} & ids)]
        lines, applied, opened = [], 0, 0
        for d in bound:
            frs = [str(x) for x in dec.as_list(d.get("requirements"))]
            miss = [x for x in frs if not ok(x)]
            is_open = dec.status(d) == "open"
            opened += is_open
            applied += not miss and not is_open
            if open_only and not miss and not is_open:
                continue
            lines.append(f"  {dec.label(d)}: {d.get('choice')}  {len(frs) - len(miss)}/{len(frs)} FR ✓"
                         + (" (açık karar)" if is_open else "") + (f" (eksik: {', '.join(miss)})" if miss else ""))
        if lines:
            out += ["kararlar (FR'ye bağlı):"] + lines
        by_phase: dict[str, list[bool]] = {}
        for r in rows:
            by_phase.setdefault(str(r.get("phase") or "?"), []).append(ok(r["id"]))
        split = " · ".join(f"{p} {sum(v)}/{len(v)}" for p, v in by_phase.items()) if len(by_phase) > 1 else ""
        bare = sum(not flows[r["id"]] for r in rows)
        out.append(f"özet: FR {sum(map(ok, ids))}/{len(rows)} ✓" + (f" ({split})" if split else "")
                   + (f" · karar {applied}/{len(bound) - opened} uygulandı" if bound else "") + (f", {opened} açık" if opened else "")
                   + (f" · akışı olmayan FR {bare}" if bare else ""))
        return out

    def feature_board(self, pid: str) -> list[str]:
        """Aktif fazın tahta ayrıntısı: feature, FR, akış ve görevin durumu. Karşılanmayan FR kendi satırındadır."""
        data, _, bad = self.reqs()
        if data is None or bad:
            return []
        rows = [r for r in self.std()[0].requirements().rows(data) if r.get("phase") == pid]
        if not rows:
            return []
        tasks = self.flow_tasks()
        feats: dict[str, list[dict]] = {}
        for r in rows:
            feats.setdefault(str(r.get("feature") or "?"), []).append(r)
        out = []
        for feat, frs in sorted(feats.items()):
            out.append(f"     {feat}")
            for r in frs:
                flows = self.fr_flows(r["id"])
                if not flows:
                    out.append(f"       {r['id']} karşılanmıyor")
                    continue
                for fl in flows:
                    who = ", ".join(f"{tid} {st}" for tid, st in tasks.get(fl, [])) or "görev yok"
                    out.append(f"       {r['id']} {fl} {who}")
        return out
