"""Plan görevi: ekleme, düzenleme, eşitleme ve kapı.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import hashlib
import json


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


class PlanTask:
    # ── değişiklikler ──
    def next_task_id(self, pid: str, ph: dict, code: str) -> str:
        used = [int(m.group(3)) for tid in ph["tasks"] if (m := _pl().TASK.match(tid)) and m.group(2) == code]
        return f"{pid}-{code}{(max(used) + 1 if used else 1):02d}"

    def add(self, pid: str, kind: str, title: str, touches: list[str], flows: list[str], after: list[str],
            frm: str | None = None, status: str | None = None, extra: dict | None = None) -> str:
        if kind not in _pl().KINDS:
            raise self.c.Refuse(f"tür şunlardan biri: {', '.join(_pl().KINDS)}", 2)
        if not touches:
            raise self.c.Refuse("en az bir --touch (katman/paket) gerekli", 2)
        bad = self.manifest_error()
        if bad:   # katman ve dosyalar bildirimden gelir; okunamazsa görev katmansız ve yanlış yollarla açılırdı
            raise self.c.Refuse(f"mimari bildirimi okunamadı, görev eklenmedi: {bad}")
        for p in touches:
            self.validate_touch(p)
        if pid == _pl().LANE:
            self.lane_fits(kind, touches)
            for a in after:
                if self.status_of(a) is None:
                    raise self.c.Refuse(f"after: görev yok: {a}", 2)
            self.ensure_lane()
            status = status or "proposed"   # şerit görevi tek tek onaylanır (nightshift plan approve M-..)
        ph = self.load(pid)
        if self.index()[pid].get("archive"):
            raise self.c.Refuse(f"{pid} arşivde; görev eklenemez")
        if ph.get("status") == "done":
            raise self.c.Refuse(f"{pid} bitti; yeni işi sıradaki fazda planla")
        for a in after:
            if self.status_of(a) is None:
                raise self.c.Refuse(f"after: görev yok: {a}", 2)
        tid = self.next_task_id(pid, ph, self.code(touches))
        ph["tasks"][tid] = {"kind": kind, "title": title, "touches": touches, "flows": flows, "after": after,
                            "from": frm, **(extra or {}), "status": status or ("proposed" if kind == "arch" else "todo")}
        self.save(pid, ph)
        return tid

    def lane_fits(self, kind: str, touches: list[str]) -> None:
        """Şerit küçük düzeltme taşır: mimari görev ve envanterde olmayan paket bir fazın arch görevidir."""
        if kind == "arch":
            raise self.c.Refuse("mimari görev bakım şeridine girmez: bir faza --kind arch ile ekle (ajan: nightshift flag <iş> ... --backlog)", 2)
        _, cfg, _ = self.std()
        for p in touches:
            app, pkg = self.split_touch(p)
            layer, _, name = pkg.partition("/")
            use = cfg
            if app and cfg is not None:
                use = self.std()[0].load(self.project.root / app)
            inv = use.inventory.get(layer) if use is not None else None
            if inv is not None and name and name not in inv:
                raise self.c.Refuse(f"{p} envanterde yok: yeni paket bakım düzeltmesi değil; bir faza --kind arch görevi olarak ekle "
                                   "(ajan: nightshift flag <iş> ... --backlog)", 2)

    def with_active(self, pid: str, ph: dict) -> dict:
        """Fazın görevleri; şeritte ayrıca etkin fazınkiler (şerit işi borcunu ve bayrağını oraya bırakabilir)."""
        pool = dict(ph["tasks"])
        if pid == _pl().LANE:
            for qid, q in self.live().items():
                if qid != _pl().LANE and q.get("status") == "active":
                    pool.update(q["tasks"])
        return pool

    def ensure_lane(self) -> None:
        """Bakım şeridini ilk görevde açar (dosyası silindiyse yeniden): faz dışı küçük düzeltmeler; faz geçişini tutmaz."""
        index = self.index()
        if _pl().LANE in index and (self.dir / f"{_pl().LANE}.yaml").exists():
            return
        if not (self.dir / f"{_pl().LANE}.yaml").exists():   # index satırı kaybolmuş ama dosya duruyorsa görevleri korunur
            self.save(_pl().LANE, {"title": "Bakım şeridi", "goal": "faz dışı küçük düzeltmeler", "exit": [], "status": "lane", "tasks": {}})
        index[_pl().LANE] = {"title": "Bakım şeridi", "status": "lane"}   # dosya önce: index'te olup dosyası olmayan şerit planı kilitlerdi
        self.write_index(index)

    def edit(self, tid: str, title: str | None, flows: list[str], after: list[str],
             touches: list[str] | None = None, drop_flows: list[str] | None = None,
             drop_after: list[str] | None = None) -> list[str]:
        """Bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştirir (akış dosyası görevden sonra yazıldı,
        akış yanlış göreve bağlandı, alt katman işi üst paketten tek satır istiyor). Onaylı fazda görevin onay
        gerekçesi (riski) değişirse görev onaydan çıkar: kullanıcı yeniden onaylar ya da kapanışta işi onaylar.
        Görev alınmışsa iş kaydı nightshift rescope ile görevin yeni hâline getirilir."""
        pid, ph, t = self.find(tid)
        if t.get("status") in _pl().FINISHED:
            raise self.c.Refuse(f"{tid} bitti ya da düşürüldü (durum {t.get('status')}): düzenlenemez")
        touches, drop_flows, drop_after = touches or [], drop_flows or [], drop_after or []
        for x in touches:
            self.validate_touch(x)
        if pid == _pl().LANE:   # yazmadan önce: reddedilen genişleme dosyada kalmasın
            self.lane_fits(t.get("kind") or "fix", [x for x in touches if x not in (t.get("touches") or [])])
        unknown = [f for f in drop_flows if f not in (t.get("flows") or [])]
        if unknown:
            raise self.c.Refuse(f"{tid} bu akışı taşımıyor: {unknown[0]} (akışları: {', '.join(t.get('flows') or []) or 'yok'})", 2)
        stray = [x for x in drop_after if x not in (t.get("after") or [])]
        if stray:
            raise self.c.Refuse(f"{tid} bu görevi beklemiyor: {stray[0]} (after: {', '.join(t.get('after') or []) or 'yok'})", 2)
        for a in after:
            if self.status_of(a) is None:
                raise self.c.Refuse(f"after: görev yok: {a}", 2)
            if a == tid:
                raise self.c.Refuse("görev kendini bekleyemez", 2)
        before = self.risky(tid, t)
        widened = [x for x in touches if x not in (t.get("touches") or [])]
        self.set_task(tid, title=title or t.get("title"),
                      flows=[f for f in dict.fromkeys([*(t.get("flows") or []), *flows]) if f not in drop_flows],
                      after=[x for x in dict.fromkeys([*(t.get("after") or []), *after]) if x not in drop_after],
                      touches=list(dict.fromkeys([*(t.get("touches") or []), *touches])))
        pid, ph, t = self.find(tid)
        notes = []
        if t.get("work") and t.get("status") in _pl().HELD:
            notes.append(f"görevde açık iş var: nightshift rescope {t['work']} iş kaydını görevin yeni hâline getirir")
        ap = _pl().approval(ph)
        now = self.risky(tid, t)
        if pid == _pl().LANE and widened:
            if t.get("status") in ("todo", "failed"):   # şerit onayı görev başına: kapsam genişleyince yeniden onay
                self.set_task(tid, status="proposed")
                notes.append(f"kapsam genişledi: {tid} yeniden onay bekliyor (nightshift plan approve {tid})")
        if ap and tid in (ap.get("tasks") or []) and (now != before or (widened and now)):
            ap["tasks"] = [x for x in ap["tasks"] if x != tid]
            ap["risky"] = [x for x in ap.get("risky") or [] if x != tid]
            self.save(pid, ph)
            why = (f"onay gerekçesi değişti ({before or 'yok'} → {now or 'yok'})" if now != before
                   else f"onaylı kapsam genişledi (+{', '.join(widened)}; {now})")
            if self.in_scope(pid, ph, tid):   # kapsam onaylı fazda yeni hâli de kapsam içiyse yeniden onay gerekmez
                notes.append(f"{why}: {tid} görev listesinden çıktı ama kapsam onayının içinde kalıyor (nightshift plan check {pid})")
            else:
                notes.append(f"{why}: {tid} onaydan çıktı; kullanıcı onaylarsa {self.reapprove_hint(pid, _pl().approval(ph).get('scope'))} --why \"<sözü>\""
                             + (f" ya da kapanışta nightshift approve {t['work']}" if t.get("work") else ""))
        return notes

    def set_task(self, tid: str, **fields) -> None:
        pid, ph, t = self.find(tid)
        for k, v in fields.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        self.save(pid, ph)

    # ── durum aynası ──
    def task_status(self, rec: dict) -> str:
        s = rec.get("status")
        if s == "done":
            return "done"
        if s in ("abandoned", "cancelled"):
            return "failed"
        if s == "blocked":
            return "waiting" if (rec.get("block") or {}).get("state") == _pl().WAIT_STATE else "blocked"
        return "taken"

    def sync(self) -> list[str]:
        """İş kayıtlarından görev durumlarını yazar; bitmiş fazı kapatır. Değişenleri döner."""
        if not self.ready():
            return []
        recs = {r.get("id"): r for r in self.project.records()}
        changed: list[str] = []
        index = self.index()
        for pid, row in index.items():
            if row.get("archive"):
                continue
            ph = self.load(pid)
            dirty = False
            for tid, t in ph["tasks"].items():
                rec = recs.get(t.get("work"))
                if rec is None or t.get("status") == "dropped":  # düşürülen görev iş kaydından geri dirilmez
                    continue
                st = self.task_status(rec)
                on = rec.get("waiting_on") if st == "waiting" else None
                if t.get("status") != st or t.get("on") != on:
                    t["status"] = st
                    if on:
                        t["on"] = on
                    else:
                        t.pop("on", None)
                    dirty = True
                    changed.append(f"{tid} {st}")
            if ph.get("status") == "active" and ph["tasks"] and self.phase_complete(ph, pid):
                ph["status"] = "done"
                row["status"] = "done"
                dirty = True
                changed.append(f"{pid} done")
            if dirty:
                self.save(pid, ph)
        self.write_index(index)
        return changed

    def phase_complete(self, ph: dict, pid: str) -> bool:
        """Görevleri ve çıkış akışları bitmiş, kapısında açık fark yok: sync fazı done yapar."""
        return not ph.get("gate") and self.closable(ph, pid)

    def closing(self) -> list[str]:
        """Kapıya girecek fazlar: done olanlar ve kapıdan dönmüş, görevleri bitmiş ve o zamandan beri ana dalı ya da arch/'ı
        değişmiş etkin fazlar (değişiklik yokken kapı aynı farkı bulur; döngü boşa dönmez)."""
        gated = {pid for pid, (ph, ready, fresh) in self.gates().items() if ready and fresh}
        return [pid for pid, row in self.index().items()
                if not row.get("archive") and pid != _pl().LANE and (row.get("status") == "done" or pid in gated)]

    def gates(self) -> dict[str, tuple[dict, bool, bool]]:
        """Kapıdan dönen etkin fazlar: faz -> (faz, görevleri bitti mi, kapıdan beri değişiklik var mı)."""
        out = {}
        for pid, row in self.index().items():
            if not row.get("archive") and row.get("status") == "active":
                ph = self.load(pid)
                if ph.get("gate"):
                    out[pid] = (ph, self.closable(ph, pid), ph["gate"].get("mark") != self.gate_mark(ph))
        return out

    def gate_mark(self, ph: dict) -> str:
        """Ana dalın ucu, arch/ dosyalarının içeriği ve fazın kaydı (görevler, durumları, işleri, çıkışı): kapı bunlardan
        biri değişmeden yeniden koşmaz. Eklenen ya da düşürülen görev, birleşmemiş düzeltme işi de değişikliktir."""
        root, git = self.project.root, self.c.git
        tree = git(["ls-tree", "-r", "HEAD"], root)[1]   # .claude/ (plan durumu) commit'i değişiklik değil
        h = hashlib.sha1("\n".join(ln for ln in tree.splitlines() if "\t.claude/" not in ln).encode())
        # kapı çalışma ağacını okur: commit'lenmemiş düzeltme de değişikliktir
        h.update(git(["diff", "HEAD", "--", ".", ":(exclude).claude"], root)[1].encode())
        for rel in filter(None, git(["ls-files", "-z", "--others", "--exclude-standard", "--", ".", ":(exclude).claude"], root)[1].split("\0")):
            h.update(rel.encode() + (root / rel).read_bytes() if (root / rel).is_file() else rel.encode())
        h.update(json.dumps([ph.get("exit"), {tid: [t.get("status"), t.get("work")] for tid, t in ph["tasks"].items()}],
                            sort_keys=True).encode())
        for p in sorted((self.main_arch / "arch").rglob("*.y*ml")):
            h.update(p.relative_to(self.project.root).as_posix().encode() + p.read_bytes())
        return h.hexdigest()[:12]

    def gate_lines(self, asks: bool = False) -> list[str]:
        """Kapıdan dönen fazlar için ne yapılacağı (nightshift next); asks: yalnız kullanıcı kararı bekleyenler (digest, archive)."""
        out = []
        for pid, (ph, ready, fresh) in self.gates().items():
            why = self.unclosed(pid, ph) if not ready and all(t.get("status") in _pl().FINISHED for t in ph["tasks"].values()) else []
            if asks and not ((ready and not fresh) or why):   # kapanmayan faz da kullanıcı/şekillendirme işidir
                continue
            head = f"{pid}: faz kapısında açık fark ({ph['gate'].get('at') or '?'}): {_pl().gap_text(ph['gate'].get('open') or [])}"
            if why:   # görevler bitti ama faz kapanmıyor: "sürüyor" yanıltır, nedeni söylenir
                out.append(f"{head}\n  görevler bitti ama faz kapanmıyor: " + "; ".join(why))
            elif not ready:
                out.append(f"{head}\n  düzeltme görevleri sürüyor; bitince kapı yeniden koşar")
            elif fresh:
                out.append(f"{head}\n  değişiklik var: kapıyı yeniden koş (nightshift plan advance; elle yürütülen fazda nightshift archive)")
            else:
                out.append(f"{head}\n  {_pl().GATE_FIX.format(pid=pid)}")
        return out

    def closable(self, ph: dict, pid: str) -> bool:
        return all(t.get("status") in _pl().FINISHED for t in ph["tasks"].values()) and not self.unclosed(pid, ph)

    def unclosed(self, pid: str, ph: dict) -> list[str]:
        """Görevleri bitmiş fazı kapanıştan alıkoyan nedenler (closable bunlara bakar; nightshift next onları yazar,
        döngü açıklamasız durmaz)."""
        out = [f"ertelenen eksiğin sahibi düşürüldü: {x} (nightshift plan check {pid})" for x in self.orphaned(ph)]
        bad = self.reqs()[2]
        if bad:
            return out + [f"{self.std()[0].requirements().FILE} okunamıyor ({bad})"]
        bare = self.fr_cover(pid)[2]
        if bare:
            out.append(f"akışı olmayan FR: {', '.join(bare)} (akışı yaz, satisfies ile bağla ve onu taşıyan görev ekle; "
                       f"nightshift plan tasks {pid} --reqs)")
        done = self.verified(pid, ph)
        missing = [f for f in self.exits(pid, ph) if _pl().flow_id(f) not in done]
        if missing:
            out.append(f"çıkış akışı bitmiş bir görevde doğrulanmadı: {', '.join(missing)} (onu taşıyan görev ekle)")
        return out

    def orphaned(self, ph: dict) -> list[str]:
        """Kapanışta ertelenen eksiklerden teslim edecek görevi düşürülmüş olanlar: faz bunlarla bitmiş sayılmaz.
        Düşürülen görevin yerine aynı akışı (dal ertelemesinde aynı dalı ya da akışın tamamını) taşıyan, düşürülmemiş
        başka bir görev varsa eksik ona geçer: o görevin kapanışı akışı tam ister (issue #3)."""
        recs = {r.get("id"): r for r in self.project.records()}
        out = []
        for tid, t in ph["tasks"].items():
            for owner, _, key in (row.partition(" ") for row in (recs.get(t.get("work")) or {}).get("deferred") or []):
                if key.startswith("giriş:") and key[6:] not in {_pl().flow_id(f) for f in t.get("flows") or []}:
                    continue   # akışı taşımayan görev girişi yazmayacaktı, yalnız F8'i bekletti: teslim borcu yok
                st = (ph["tasks"].get(owner) or {}).get("status") if owner in ph["tasks"] else self.status_of(owner)
                if st not in (None, "dropped"):   # teslim edecek görev yok: açık (todo, taken) görev ileride teslim eder
                    continue
                kind, _, flow = key.partition(":")
                if any(self.inherits(oid, o, tid, kind, flow, recs) for oid, o in ph["tasks"].items()):
                    continue
                where = "girişin paketi (üst katman)" if kind == "giriş" else "dalın paketi"
                out.append(f"{tid}: {key} ertelenmişti, {owner} {st} (aynı akışı taşıyan görev ekle: nightshift plan add "
                           f"{tid.partition('-')[0]} --title … --touch <{where}> --flow {flow})")
        return out

    @staticmethod
    def inherits(oid: str, o: dict, tid: str, kind: str, flow: str, recs: dict) -> bool:
        """o görevi, tid'in ertelediği eksiği (giriş ya da dal) teslim eder mi: aynı akışı (dal için aynı dalı ya da
        akışın tamamını) taşır, düşürülmemiştir; bitmişse iş kaydı vardır ve kapanışta aynı eksiği kendisi de ertelememiştir.
        Test görevi giriş yazmaz, girişi devralmaz."""
        if oid == tid or o.get("status") == "dropped" or (kind == "giriş" and o.get("kind") == "test"):
            return False
        if not {flow, flow.partition("#")[0]} & set(o.get("flows") or []):
            return False
        if o.get("status") == "done":   # teslimin kanıtı iş kaydıdır: kaydı yoksa ya da aynı eksiği ertelediyse teslim etmemiştir
            rec = recs.get(o.get("work"))
            return rec is not None and not any(row.partition(" ")[2] == f"{kind}:{flow}" for row in rec.get("deferred") or [])
        return True

    # ── plan onayı ──
    def risky(self, tid: str, t: dict) -> str | None:
        """Görev kapanışta insan onayı isterdi: mimari görev ya da onay isteyen risk sınıfı. Plan onayında açıkça gösterilir."""
        if t.get("kind") == "arch":
            return "mimari görev (akış/paket/karar yazar)"
        files, shared = self.task_files(t, tid)
        try:
            area, risk = self.c.task_risk(self.project, files, shared)
        except self.c.Refuse as exc:
            return f"sınıf hesaplanamadı: {exc}"
        if self.c.requires_for(self.project, risk).get("approval"):
            return f"risk {risk or 'bilinmiyor'}" + (f" ({area})" if area else " (alan belirsiz)")
        return None

    def approval_gaps(self, pid: str, ph: dict) -> list[str]:
        """Plan onayının kapsamadığı canlı görevler: onaydan sonra eklenen ve kapsam onayının koşullarını sağlamayanlar."""
        return sorted(tid for tid, t in ph["tasks"].items() if t.get("status") not in _pl().FINISHED and self.late(ph, tid)
                      and not self.completes(pid, ph, tid, t) and self.out_of_scope(pid, ph, tid) is not None)

    def late(self, ph: dict, tid: str) -> bool:
        """Görev onaydan sonra eklendi (onay kaydının görev listesinde yok)."""
        return tid not in (_pl().approval(ph).get("tasks") or [])

    def in_scope(self, pid: str, ph: dict, tid: str) -> bool:
        """Onaydan sonra eklenen görev kapsam onayıyla kapsanıyor (take, close ve plan check aynı yanıtı alır)."""
        return bool(_pl().approval(ph).get("scope")) and self.late(ph, tid) and self.out_of_scope(pid, ph, tid) is None

    def startable(self, pid: str, ph: dict, tid: str, t: dict) -> bool:
        """Görev alınabilir durumda: todo ya da failed; ya da kapsam onaylı fazın hazırlığında eklenen, kapsam içi mimari görev
        (öneri doğar ama kapsam onayı onu kapsar; bayraktan gelen öneri yine tek tek onay ister)."""
        st = t.get("status")
        return st in ("todo", "failed") or (st == "proposed" and (
            (t.get("kind") == "arch" and not t.get("from") and self.in_scope(pid, ph, tid)) or self.completes(pid, ph, tid, t)))

    def completes(self, pid: str, ph: dict, tid: str, t: dict) -> bool:
        """Faz içi tamamlama: bayraktan doğan yapım önerisi, fazın onaylı bir görevinin zaten açtığı pakete dokunuyorsa
        (akışsız, yeni paket yok; onay isteyen risk sınıfındaysa paket onayda riskli diye gösterildi) plan onayıyla kapsanır;
        insan beklemez. Karar, veri modeli, gereksinim ya da akış niyeti değiştirirse kapanış onu yine kullanıcıya sorar
        (plan_approval bu gerekçeleri yalnız mimari görevde kapsar)."""
        ap = _pl().approval(ph)
        if not ap or pid == _pl().LANE or not t.get("from") or t.get("kind") != "build" or t.get("flows") or not t.get("touches"):
            return False
        planned = {p for uid, u in ph["tasks"].items() if uid != tid and u.get("status") != "dropped" and u.get("kind") != "test"
                   and (uid in ap["tasks"] or self.in_scope(pid, ph, uid)) for p in u.get("touches") or []}   # düşürülen paket sorusuz dönmez
        shown = {p for uid in ap.get("risky") or [] if ph["tasks"].get(uid, {}).get("status") != "dropped"
                 for p in ph["tasks"].get(uid, {}).get("touches") or []}   # onayda riskli diye gösterilen paket: kullanıcı onu gördü
        return set(t["touches"]) <= planned and (self.risky(tid, t) is None or set(t["touches"]) <= shown) and not self.reviewed_behavior(t)
