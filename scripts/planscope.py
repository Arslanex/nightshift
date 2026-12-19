"""Plan kapsamı: onay, kart ve sapma.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path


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


class PlanScope:
    def approved(self, pkg: str) -> bool:
        """Paket kartı onaylı mı (bayat da olsa: kayıttaki durum)."""
        lay, cfg, _ = self.std()
        rev = lay.archfacts().load_card(cfg, pkg).get("review") if cfg is not None else None
        return isinstance(rev, dict) and rev.get("state") == "onaylandı"

    def new_cards(self, pid: str) -> list[str]:
        """Fazda ilk kez görünen lib ve infra paketleri (fazın görevlerinin touches'u; önceki fazların dokunmadığı)."""
        num = lambda q: int(q[1:]) if q[1:].isdigit() else None   # faz sırası numaradan (index ekleme sırası değil; şerit faz değil)
        before = {p for q in self.index() if num(q) is not None and num(q) < num(pid)
                  for t in self.load(q)["tasks"].values() if t.get("status") != "dropped" for p in t.get("touches") or []}
        return sorted({p for t in self.load(pid)["tasks"].values() if t.get("status") != "dropped" for p in t.get("touches") or []
                       if p.split("/")[0] in ("lib", "infra") and p not in before})

    def evidence_sample(self, pid: str, ph: dict) -> list[str]:
        """Kapanan fazın kanıt örneklemi: en çok 3 FR → akış → ok dalının testi (dosya:satır). Onay isteyen risk sınıfındaki
        görevlerin akışları önce; FR başına ona en özgü akış (az FR'ye hizmet eden, çok dallı)."""
        lay, cfg, _ = self.std()
        if cfg is None or cfg.ts:
            return []
        frs = lay.evidence(self.main_arch, pid, ops=False)["frs"]
        risky = {_pl().flow_id(f) for tid, t in ph["tasks"].items()   # alanın risk sınıfı (mimari görev değil)
                 if t.get("status") != "dropped" and t.get("kind") != "arch" and self.risky(tid, t) for f in t.get("flows") or []}
        uses: dict[str, int] = {}
        for r in frs:
            for fl in r["flows"]:
                uses[fl["id"]] = uses.get(fl["id"], 0) + 1
        lines = []
        for r in sorted(frs, key=lambda r: (not any(fl["id"] in risky for fl in r["flows"]), r["id"]))[:3]:
            mine = [fl for fl in r["flows"] if fl["id"] in risky] or r["flows"]
            fl = min(mine, key=lambda fl: (uses[fl["id"]], -len(fl["branches"]), fl["id"])) if mine else None
            b = next((b for b in fl["branches"] if b["name"] == "ok"), fl["branches"][0] if fl["branches"] else None) if fl else None
            tail = ("boşluk: akışı yok" if not fl else f"akış {fl['id']} → boşluk: dalı yok" if not b else
                    f"akış {fl['id']} → dal {b['name']}: " + (f"boşluk: {b['gap']}" if b["gap"] else f"{b['test']} {b['loc']}"))
            lines.append(f"{r['id']} {' '.join(str(r.get('does') or '').split())} → {tail}")
        return lines

    def closings(self) -> list[tuple[str, dict]]:
        """Kapanmış fazlar ve kapanış kayıtları (index sırasıyla; atlanan kapı dahil)."""
        return [(pid, c) for pid in self.index() for c in [self.load(pid).get("closing") or {}] if c]

    def pending_cards(self) -> list[tuple[str, dict]]:
        """Kapanmış fazların onay bekleyen paket kartları: (paket, kart). Onaylanınca düşer."""
        lay, cfg, _ = self.std()
        if cfg is None:
            return []
        pkgs = dict.fromkeys(pkg for _, c in self.closings() for pkg in c.get("cards") or [])
        return [(pkg, lay.archfacts().load_card(cfg, pkg)) for pkg in pkgs if not self.approved(pkg)]

    def reviewed_behavior(self, t: dict) -> str | None:
        """`need: behavior` önerisi onaylı (bayat da olsa) karta dokunuyorsa neden: onaylı sınırın davranışı değişiyor, insan karar verir."""
        if t.get("need") != "behavior":
            return None
        return next((f"onaylı kartın işlemi değişiyor: {p}.{t.get('op') or '?'}" for p in t.get("touches") or [] if self.approved(p)), None)

    def side(self, t: dict) -> bool:
        return bool(t.get("touches")) and all(self.layer_of(p) == _pl().SIDE for p in t["touches"])

    def side_follows_scope(self, pid: str, ph: dict, t: dict) -> bool:
        """Akışsız side görevi (aynı depodaki ön yüz ekranı, dağıtım) kapsam içi akışlı görevden sonra geliyorsa kapsam içidir:
        onaylı FR'ye o görevin akışıyla bağlanır."""
        return self.side(t) and any(a in ph["tasks"] and ph["tasks"][a].get("flows") and self.out_of_scope(pid, ph, a) is None
                                    for a in t.get("after") or [])

    def approval_areas(self) -> dict[str, str]:
        """Onay isteyen alanlar (sahiplik tablosu): alan -> sınıf. Kapsam onayında kullanıcı bunları tek tek onaylar."""
        areas = self.project.ownership().get("areas") or {}
        return {n: str(a.get("risk") or "sınıfsız") for n, a in areas.items()
                if isinstance(a, dict) and self.c.requires_for(self.project, a.get("risk")).get("approval")}

    def scope_snapshot(self, commit: str) -> tuple[dict | None, set[str], dict | None]:
        """Onaylanan commit'teki gereksinimler (fazın FR listesi oradan okunur; dosya sonradan değişirse kapsam düşer)
        ve o commit'te mimari bildirimde duran paketler (`inventory` ve `planned:`; klasörü henüz yoksa da onları açan görev
        yeni paket sayılmaz) ve o commit'teki veri modeli. Okunamazsa (None, set(), None)."""
        if commit not in self._scope:
            lay = self.std()[0]
            with tempfile.TemporaryDirectory() as tmp:
                arch = subprocess.run(["git", "archive", commit, "arch"], cwd=self.main_arch, capture_output=True)
                ok = arch.returncode == 0 and subprocess.run(["tar", "-x", "-C", tmp], input=arch.stdout, capture_output=True).returncode == 0
                data, bad = lay.requirements().read(Path(tmp), self.c.parse_yaml) if ok else (None, "okunamadı")
                dm = lay.datamodel().read(Path(tmp), self.c.parse_yaml)[0] if ok else None
                planned: set[str] = set()
                man = Path(tmp) / lay.MANIFEST
                try:
                    pl = (self.c.parse_yaml(man.read_text(encoding="utf-8")) or {}).get("planned") if ok and man.is_file() else None
                    inv = (self.c.parse_yaml(man.read_text(encoding="utf-8")) or {}).get("inventory") if ok and man.is_file() else None
                except Exception:   # bozuk bildirim: hiçbir paket onaylı sayılmaz (plan check çökmez)
                    pl = inv = None
                for block in (pl, inv):
                    if isinstance(block, dict):
                        planned |= {f"{layer}/{n}" for layer, names in block.items() if isinstance(names, list) for n in names}
                self._scope[commit] = (None, set(), None) if bad or data is None else (data, planned, dm)
        return self._scope[commit]

    def phase_view(self, req: dict | None, dm: dict | None, pid: str) -> str:
        """Fazın kapsamını belirleyen dilim: FR satırları, andıkları kurallar, okuyup yazdıkları varlıkların ve onların ref hedeflerinin planı
        (karşılaştırma için sıralı JSON). Başka fazın satırı ya da varlığı değişince bu dilim değişmez."""
        lay = self.std()[0]
        R, D = lay.requirements(), lay.datamodel()
        frs = [r for r in R.rows(req) if r.get("phase") == pid]
        used = {x for r in frs for x in R.targets(r, "rules")}
        names = {m.group(1) for r in frs for k in ("reads", "writes") for x in R.targets(r, k) if (m := R.TARGET.match(x))}
        rules = [x for x in ((req or {}).get("rules") or []) if isinstance(x, dict) and x.get("id") in used]
        ents = D.entities(dm)
        names |= {str(f.get("to")) for e in list(names) for f in ((ents.get(e) or {}).get("fields") or {}).values()
                  if isinstance(f, dict) and f.get("type") == "ref" and f.get("to")}   # bağlandıkları varlıklar da
        return json.dumps({"frs": frs, "rules": rules, "entities": {e: ents.get(e) for e in sorted(names)}},
                          sort_keys=True, ensure_ascii=False, default=str)

    def scope_drift(self, commit: str, pid: str) -> bool:
        """Fazın kapsam dilimi (phase_view) onaylanan commit'ten beri değişti (commit'lenmemiş ve izlenmeyen dahil)."""
        key = (commit, "drift", pid)
        if key not in self._scope:
            lay = self.std()[0]
            then, _, then_dm = self.scope_snapshot(commit)
            req = lay.requirements().read(self.main_arch, self.c.parse_yaml)[0]
            dm = lay.datamodel().read(self.main_arch, self.c.parse_yaml)[0]
            self._scope[key] = self.phase_view(then, then_dm, pid) != self.phase_view(req, dm, pid)
        return self._scope[key]

    def scope_dropped(self, pid: str, ph: dict) -> bool:
        """Kapsam onaylı fazın kapsam dilimi onaydan sonra değişti: kapsam onayı bu fazda artık hiçbir görevi kapsamaz."""
        sc = _pl().approval(ph).get("scope")
        return isinstance(sc, dict) and bool(sc.get("commit")) and self.scope_drift(str(sc["commit"]), pid)

    def out_of_scope(self, pid: str, ph: dict, tid: str) -> str | None:
        """Onaydan sonra eklenen görev kapsam onayıyla kapsanıyor mu; kapsanmıyorsa nedeni, kapsanıyorsa None.
        Koşullar (hepsi): gereksinim ve veri modeli onaylı commit'ten beri değişmedi; görevin akışları fazın onaylı
        FR'lerinden birini karşılıyor (akışlar hazırlıkta yazılır; FR listesi onaylı commit'ten); akışsız görevi kapsam içi
        açık bir görev bekliyor; açtığı paket onaylı commit'te ya var ya bildirimde (`inventory`, `planned:`); mimari görev
        yalnız bildirimdeki paketi açar; onay isteyen her alanı (dokunduğu her yolun) kapsam onayında ayrıca onaylandı."""
        key = (pid, tid)
        if key not in self._scope:
            self._scope[key] = "after zincirinde döngü"   # hesap sürerken kendine dönen zincir kapsam dışıdır
            self._scope[key] = self._out_of_scope(pid, ph, tid)
        return self._scope[key]

    def _out_of_scope(self, pid: str, ph: dict, tid: str) -> str | None:
        sc = _pl().approval(ph).get("scope")
        if not isinstance(sc, dict) or not sc.get("commit"):
            return "kapsam onayı yok"
        commit, t = str(sc["commit"]), ph["tasks"][tid]
        lay, cfg, _ = self.std()
        if self.scope_drift(commit, pid):
            return (f"fazın FR satırları ya da kullandığı varlıklar ({lay.requirements().FILE}, {lay.datamodel().FILE}) "
                    f"kapsam onayından ({commit[:8]}) sonra değişti")
        data, planned, _ = self.scope_snapshot(commit)
        if data is None:
            return f"onaylı commit {commit[:8]} okunamadı"
        if cfg is None:
            return "mimari bildirimi yok: yeni paket denetlenemez"
        src = cfg.src.relative_to(cfg.project).as_posix()
        opened = [p.strip("/") for p in t.get("touches") or [] if self.layer_of(p) != _pl().SIDE   # side/<alan> paket değil sahiplik alanıdır
                  and self.c.git(["cat-file", "-e", f"{commit}:./{src}/{p.strip('/')}"], self.main_arch)[0] != 0]
        new = [p for p in opened if p not in planned]
        if new:
            return f"onaylı commit'in mimari bildiriminde olmayan yeni paket açıyor: {', '.join(new)}"
        if t.get("kind") == "arch" and (not opened or len(opened) != len(t.get("touches") or [])):
            return "mimari görev (yalnız onaylı commit'in bildirimindeki paketi açan mimari görev kapsam içidir)"
        frs = set(lay.requirements().of_phase(data, pid))
        flows = [_pl().flow_id(f) for f in t.get("flows") or []]
        if flows:
            sat = lay.satisfies_map(self.arch_root)
            off = [f for f in flows if not frs & set(sat.get(f, []))]
            if off:
                return f"akışı fazın onaylı FR'lerinden birini karşılamıyor (satisfies): {', '.join(off)}"
        elif not any(tid in (u.get("after") or []) and u.get("flows") and u.get("status") not in _pl().FINISHED
                     and self.out_of_scope(pid, ph, uid) is None for uid, u in ph["tasks"].items() if uid != tid) \
                and not self.side_follows_scope(pid, ph, t):
            return ("akışı yok ve kapsam içi açık bir görev onu beklemiyor" if not self.side(t) else
                    "akışı yok ve kapsam içi akışlı bir görevden sonra gelmiyor (ekran görevini API görevine --after ile bağla)")
        if self.risky(tid, t):
            try:
                files, shared = self.task_files(t, tid)
            except self.c.Refuse as exc:
                return f"alan hesaplanamadı: {exc}"
            areas, need = self.project.ownership().get("areas") or {}, self.approval_areas()
            for f in dict.fromkeys(self.c.class_paths(files + shared, self.prefix)):   # sınıfla aynı: kod işinde akış yolu alan onayı istemez
                hits = self.c.path_areas(areas, f)
                if not hits:
                    return f"alansız yol {f}: onay isteyen alan belirlenemedi"
                missing = [n for n in hits if n in need and n not in (sc.get("classes") or [])]
                if missing:
                    return f"onay isteyen alan {', '.join(missing)} kapsam onayında onaylanmadı"
        return None

    def scope_preview(self, pid: str) -> list[str]:
        """Kapsam onayından önce kullanıcıya gösterilecekler: fazın FR'leri (cümlesiyle), onay isteyen alanlar, takas."""
        data, _, _ = self.reqs()
        rq = self.std()[0].requirements()
        rows = {r["id"]: r for r in rq.rows(data)} if data is not None else {}
        out = [f"{pid} kapsamı (onaylanırsa bu FR'lerin hazırlığında eklenen görev yeniden onay istemez):"]
        out += [f"  {fr} ({rows[fr].get('actor')}): {rows[fr].get('does')}" for fr in self.fr_cover(pid)[0] if fr in rows]
        areas, own = self.approval_areas(), self.project.ownership().get("areas") or {}

        def where(n: str) -> str:   # alanın kapsadığı yollar: ajan ownership.yaml'ı okumadan kullanıcıya anlatır
            paths = [str(x) for x in (own.get(n) or {}).get("paths") or []]
            return ", ".join(paths[:3]) + (f" (+{len(paths) - 3})" if len(paths) > 3 else "") if paths else "yol yok"
        # özellik görevinin akış klasörü sınıfa girmez (class_paths): akış klasörünü kapsayan, kod yolu taşımayan alan için not
        flow_areas = {n for n in self.c.path_areas(own, self.prefix + "arch/flows/")
                      if all(str(x).startswith((self.prefix + "arch/", ".claude/")) for x in (own.get(n) or {}).get("paths") or [])}
        note = " (özellik görevinin akış dosyası bunu istemez; mimari görev ya da başka arch/ dosyası içindir)"
        out += [f"  alan {n} ({risk}; {where(n)}): bu alana dokunan görev ancak --class {n} verilirse sormadan kapanır{note if n in flow_areas else ''}"
                for n, risk in areas.items()]
        out.append("  takas: gece hazırlanan görevlerde davranış ayrıntısını ajan varsayar; sabah değiştirirsen ilgili akışlar yeniden yazılır")
        out.append("  sormadan kapanır: fazın FR'lerini karşılayan akış görevleri ve bildirimdeki (inventory, planned) paketi açan "
                   "mimari görev (iskelet ve architecture.yaml değişikliği; onay isteyen alanı --class ile onaylandıysa)")
        out.append("  her zaman durur: kapsam dışı görev, bildirimde olmayan yeni paket, onaylanmamış alan, geri dönüşü zor soru; "
                   "requirements.yaml ya da data.yaml değişirse kapsam düşer")
        return out
