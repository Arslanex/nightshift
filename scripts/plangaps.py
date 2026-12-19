"""Plan boşlukları: lib, giriş, yüzey ve faz onayı.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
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


class PlanGaps:
    def decisions(self) -> list[dict]:
        return self.c.read_decisions(self.project)[0]

    def interface_inventory(self) -> list[str]:
        _, cfg, _ = self.std()
        return list((cfg.inventory.get("interface") if cfg is not None else None) or [])

    def lib_record(self) -> tuple[dict | None, str | None]:
        lay = self.std()[0]
        return lay.libtree().read(self.arch_root, self.c.parse_yaml)

    def lib_spec(self, pkg: str) -> dict | None:
        data, bad = self.lib_record()
        if bad or data is None:
            return None
        return self.std()[0].libtree().rows(data).get(pkg.split("/")[-1])

    def lib_gaps(self, pid: str) -> list[str]:
        """Lib görevi varsa ağaç kaydı ve kusurları. FR'siz faz da bu kapıya girer."""
        live = [t for t in self.load(pid)["tasks"].values() if t.get("status") != "dropped"]
        pkgs = list(dict.fromkeys(p for t in live for p in t.get("touches") or [] if self.layer_of(p) == "lib"))
        out = []
        if pkgs:
            data, bad = self.lib_record()
            lt = self.std()[0].libtree()
            if bad:
                out.append(f"{lt.FILE} okunamadı: {bad}")
            elif data is None:
                out += [f"{p}: ağaç yok" for p in pkgs]
            else:
                rows = lt.rows(data)
                for pkg in pkgs:
                    out += lt.plan_gaps(pkg, rows.get(pkg.split("/")[-1]))
        out += self.lib_place_gaps(pid)
        return list(dict.fromkeys(out))

    def lib_place_gaps(self, pid: str) -> list[str]:
        """Aynı feature'ın iki akışında check varsa karar lib'de durur."""
        specs = self._flow_specs()
        out = []
        for tid, t in self.load(pid)["tasks"].items():
            if t.get("status") == "dropped" or t.get("kind") in ("test", "arch"):
                continue
            if not any(self.layer_of(p) == "features" for p in t.get("touches") or []):
                continue
            checked, used_lib = [], False
            for f in t.get("flows") or []:
                spec = specs.get(_pl().flow_id(f)) or {}
                steps = spec.get("steps") or []
                if any(isinstance(s, dict) and s.get("check") for s in steps):
                    checked.append(_pl().flow_id(f))
                if any(isinstance(s, dict) and str(s.get("uses") or "").startswith("lib/") for s in steps):
                    used_lib = True
            libs = [p for u in self._after_tasks(list(t.get("after") or [])) for p in u.get("touches") or [] if self.layer_of(p) == "lib"]
            if len(dict.fromkeys(checked)) >= 2 and not used_lib and not libs:
                out.append(f"karar lib'de olmalı: {checked[0]}")
        return out

    def entry_gaps(self, fids: list[str], have: set[str]) -> list[str]:
        """FR akışının girişi: tanınmayan giriş, envanterde olmayan yüzey, açılmayan yüzey görevi."""
        specs = self._flow_specs()
        inv = self.interface_inventory()
        out = []
        for fid in fids:
            entry = str((specs.get(fid) or {}).get("entry") or "").strip()
            call = entry == "call" or entry.startswith("call ")
            pkg = _pl().flow_surface(entry)
            if not call and pkg is None:
                out.append(f"giriş tanınmadı: {fid} {entry or 'giriş yok'}")
                continue
            if not pkg:
                continue
            if pkg.startswith("interface/") and pkg.partition("/")[2] not in inv:
                out.append(f"yüzey envanterde yok: {pkg}")
                continue
            if pkg not in have:
                out.append(f"{pkg}: {fid} yüzey görevi yok")
        return list(dict.fromkeys(out))

    def surface_gaps(self, pid: str) -> list[str]:
        """FR'li fazda yüzey girişi kendi görevini ister; check adımı karar ister. FR'siz faz bu kapıya girmez."""
        frs, derived, _ = self.fr_cover(pid)
        if not frs:
            return []
        live = [t for t in self.load(pid)["tasks"].values() if t.get("status") != "dropped"]
        if not live:
            return []
        have = {p for t in live for p in t.get("touches") or []}
        out = self.entry_gaps(derived, have)
        _, warnings = self.check(pid)
        out += [w for w in warnings if "karar yok" in w]
        return out

    def unplanned(self, pid: str) -> list[str]:
        """FR'li fazın onayı plan bitmeden verilmez: akış, veri tasarımı, görev, yüzey görevi, karar. FR'siz faz bu kapıya girmez."""
        frs, derived, bare = self.fr_cover(pid)
        if not frs:
            return []
        out = []
        if bare:
            out.append("akışı olmayan FR: " + ", ".join(bare) + " (akışı yaz, satisfies ile bağla)")
        live = [t for t in self.load(pid)["tasks"].values() if t.get("status") != "dropped"]
        covered = {_pl().flow_id(f) for t in live for f in t.get("flows") or []}
        if not live:
            data, _, _ = self.reqs()
            feats = sorted({str(r.get("feature")) for r in self.std()[0].requirements().rows(data)
                            if r.get("phase") == pid and r.get("feature")})
            hint = ", ".join(f"nightshift plan slice {pid} {f}" for f in feats) or f"nightshift plan slice {pid} <feature>"
            out.append(f"görev yok: {hint}")
        else:
            missing = [f for f in derived if f not in covered]
            if missing:
                out.append("görevde olmayan akış: " + ", ".join(missing))
            out += self.surface_gaps(pid)
        data, _, bad = self.reqs()
        if data is None or bad:
            return out
        rq = self.std()[0].requirements()
        names = sorted({m.group(1) for r in rq.rows(data) if r.get("phase") == pid
                        for k in ("reads", "writes") for x in rq.targets(r, k) if (m := rq.TARGET.match(x))})
        out += self.lib_gaps(pid)
        if not names:
            return out
        lay, cfg, _ = self.std()
        dm = None if cfg is None else cfg.data
        if dm is None:
            dm, dbad = lay.datamodel().read(self.arch_root, self.c.parse_yaml)
            if dbad:
                out.append(f"{lay.datamodel().FILE} okunamadı: {dbad}")
                return out
        if dm is None:
            out.append(f"veri tasarımı yok: {lay.datamodel().FILE} (fazın FR'leri {', '.join(names)} okur ya da yazar)")
            return out
        ents = lay.datamodel().entities(dm)
        absent = [n for n in names if n not in ents]
        if absent:
            out.append("data.yaml'da olmayan varlık: " + ", ".join(absent))
        return out

    def unsettled(self) -> list[dict]:
        """Geri dönüşü zor ama kullanıcının onaylamadığı kararlar: varsayım ya da açık soru (issue #10)."""
        dec = self.std()[0].decisions()
        return [d for d in self.decisions() if dec.no(d.get("reversible")) and _pl().word(d.get("status")) != "superseded"
                and (dec.yes(d.get("assumption")) or _pl().word(d.get("status")) == "open")]

    def unsettled_refusal(self, what: str, hold: bool = True) -> None:
        bad = self.c.read_decisions(self.project)[1]
        if bad:   # okunamayan kayıt kapıyı açmaz; kullanıcıya sorulur
            raise self.c.Refuse(f"{what}: arch/decisions.yaml okunamadı ({bad}); kaydı düzelt ya da kullanıcıya göster", self.c.EXIT_LIMIT)
        open_ = self.unsettled()
        if open_ and hold:
            raise self.c.Refuse(f"{what}: geri dönüşü zor {len(open_)} karar kullanıcı onayı bekliyor (arch/decisions.yaml). "
                                "Kullanıcıya sor; onaylarsa kaydın assumption alanını kaldır ya da status: open yerine seçimi yaz\n  "
                                + "\n  ".join(f"{d.get('subject')}: {d.get('choice') or '?'}"
                                              + (" (varsayım)" if self.std()[0].decisions().yes(d.get("assumption")) else " (açık)") for d in open_), self.c.EXIT_LIMIT)

    def env_gate_missing(self) -> bool:
        """Ortam kapısı gereken ama yazılmamış proje; kullanıcının sözüyle ortamsız çalışma kararı (decisions.yaml subject
        test-env:none, varsayım değil) muaf tutar."""
        std, cfg, _ = self.std()
        if cfg is None or not _pl().gate_missing(cfg, self.project.root):
            return False
        dec = std.decisions()
        return not any(str(d.get("subject") or "").strip() == _pl().ENV_EXEMPT and _pl().word(d.get("status")) not in ("superseded", "open")
                       and not dec.yes(d.get("assumption")) for d in self.decisions())

    def env_gate_task(self, upto: str | None) -> str | None:
        """Ortam kapısını yazacak açık görev (başlığında tests.env), denetlenen fazda ya da öncesinde."""
        for pid, ph in self.live().items():
            if upto and pid != _pl().LANE and upto != _pl().LANE and _pl().phase_no(pid) > _pl().phase_no(upto):
                continue
            for tid, t in ph["tasks"].items():
                if t.get("status") not in _pl().FINISHED and "tests.env" in str(t.get("title") or "") and \
                        not (pid == _pl().LANE and t.get("status") == "proposed"):   # onaysız şerit görevi hiçbir fazı kapatmaz
                    return tid
        return None

    def superseded_leftovers(self) -> list[str]:
        """Yerine geçen kararın bağlı paketi kaynakta duruyor ve ona dokunan açık görev yok: temizlik önerisi."""
        _, cfg, _ = self.std()
        if cfg is None:
            return []
        root = cfg.src.relative_to(cfg.project).as_posix().strip("/") + "/"
        busy = [p for ph in self.live().values() for t in ph["tasks"].values() if t.get("status") not in _pl().FINISHED
                for p in t.get("touches") or []]
        out = []
        for d in self.decisions():
            if _pl().word(d.get("status")) != "superseded":
                continue
            raw = d.get("packages")
            pkgs = [raw] if isinstance(raw, str) else [x for x in raw if isinstance(x, str)] if isinstance(raw, list) else []
            known, shaped = [], False
            for x in pkgs:
                x = x.strip("/")
                x = x[len(root):] if x.startswith(root) else x
                parts = x.split("/")
                if len(parts) >= 2 and parts[0] in (cfg.inventory or {}):
                    shaped = True   # biçim doğru; klasör yoksa temizlik bitmiştir
                    if (cfg.src / cfg.real(f"{parts[0]}/{parts[1]}")).is_dir():
                        known.append(f"{parts[0]}/{parts[1]}")
            if raw not in (None, [], "") and not shaped:
                out.append(f"karar yerine geçti: {d.get('subject')}; packages alanı kaynakta bir paket göstermiyor ({raw}): "
                           "temizlik önerilemedi (biçim: packages: [\"features/<ad>\"])")
            for pkg in dict.fromkeys(known):
                if any(p == pkg or p.startswith(pkg + "/") or pkg.startswith(p + "/") for p in busy):
                    continue
                out.append(f"karar yerine geçti: {d.get('subject')}" + (f" → {d['superseded_by']}" if d.get("superseded_by") else "")
                           + f"; bağlı paket hâlâ var: {pkg}. Temizlik: nightshift plan add <faz> --title \"Temizlik: {d.get('subject')}\" "
                           f"--touch {pkg} (paket bilerek kalıyorsa kararın packages alanından çıkar)")
        return out

    def approve_phase(self, pid: str, why: str, who: str, classes: list[str] | None = None) -> tuple[dict, list[str], list[str]]:
        """Faz onayı; classes verilirse (boş liste de) kapsam onayı: görevsiz faz da onaylanır, kayıt onaylanan commit'i
        ve kullanıcının açıkça onayladığı alanları taşır (FR listesi ve satisfies commit'ten okunur, kopyalanmaz)."""
        scope = classes is not None
        errors, warnings = self.check(pid)
        if errors:
            raise self.c.Refuse(f"{pid} onaylanamaz, plan hataları:\n  " + "\n  ".join(errors) + f"\n(nightshift plan check {pid})")
        self.unsettled_refusal(f"{pid} onaylanamaz (plan bu kararların üstüne kurulur)")
        ph = self.load(pid)
        if ph.get("status") == "done":
            raise self.c.Refuse(f"{pid} zaten bitti")
        live = {tid: t for tid, t in ph["tasks"].items() if t.get("status") != "dropped"}
        stop = re.search(r"\(durak:[^)]*\)", str(ph.get("goal") or ""))
        before = [q for q, r in self.index().items() if q != _pl().LANE and _pl().phase_no(q) < _pl().phase_no(pid) and not r.get("archive")]
        if stop and before:   # durak: kullanıcı sırası gelince bakar; adıyla önceden onayladıysa etiket silinir
            raise self.c.Refuse(f"{pid} durak fazı {stop.group(0)}: önceden onaylanmaz ({', '.join(sorted(before, key=_pl().phase_no))} "
                                f"bitip arşivlenince kullanıcı onaylar). Kullanıcı bu fazı adıyla önceden onayladıysa etiketi sil: "
                                f"nightshift plan phase {pid} --goal \"<durak notu olmadan amaç>\"")
        if scope:
            self.scope_refusal(pid, classes)
        elif not live:
            raise self.c.Refuse(f"{pid} fazında görev yok; önce nightshift plan add (ya da FR'li fazı --scope ile onayla)")
        elif drafts := self.drafts():   # kullanıcı commit'lenmiş planı onaylar (kapsam onayıyla aynı kural)
            raise self.c.Refuse(f"{pid} onaylanamaz: {', '.join(drafts)} commit'lenmemiş; önce commit'le, sonra onayla")
        gaps = self.unplanned(pid)
        if not self.fr_cover(pid)[0]:   # FR'siz faz akış kapısına girmez; check adımı yine karar ister
            gaps += [w for w in warnings if "karar yok" in w]
            gaps += self.lib_gaps(pid)
        if gaps:
            raise self.c.Refuse(f"{pid} onaylanamaz, plan bitmedi:\n  " + "\n  ".join(gaps)
                                + f"\n(akış, veri ve görevler onaydan önce yazılır; nightshift plan check {pid})")
        risky = []
        ph["approved"] = rec = {"why": why, "by": who, "at": self.c.stamp(), "branch": self.c.root_branch(self.project)}
        reasons = {tid: self.risky(tid, t) for tid, t in live.items()}
        if scope:   # kullanıcı görevleri değil FR'leri ve alanları onaylar: var olan görev de kapsam kurallarıyla değerlendirilir
            rec.update(tasks=[], risky=[], scope={"commit": self.c.git(["rev-parse", "HEAD"], self.project.root)[1],
                                                  "classes": sorted(set(classes))})
            self._scope.clear()
            for tid in live:
                why_out, reason = self.out_of_scope(pid, ph, tid), reasons[tid]
                if why_out:
                    warnings.append(f"{tid} kapsam dışı, onaylanmadı ({why_out}): onay isterse nightshift plan approve {tid} "
                                    "ya da kapanışta kullanıcıya sorulur")
                elif reason:
                    risky.append(f"{tid}: {reason} (kapsam onayı)")
        else:
            for tid, t in live.items():
                if reasons[tid]:
                    risky.append(f"{tid}: {reasons[tid]}")
                if t.get("status") == "proposed":
                    t["status"] = "todo"
            rec.update(tasks=sorted(live), risky=[r.split(":")[0] for r in risky])
        self.save(pid, ph)
        return ph, risky, warnings

    def scope_refusal(self, pid: str, classes: list[str]) -> None:
        """Kapsam onayının ön koşulları (önizleme de bunları ister)."""
        if Path(self.arch_root).resolve() != self.main_arch.resolve():
            raise self.c.Refuse("kapsam onayı ana kopyada verilir (worktree'den değil)")
        bad = self.reqs()[2]
        if bad:
            raise self.c.Refuse(f"{pid} kapsamı onaylanamaz: {self.std()[0].requirements().FILE} okunamadı ({bad})")
        if not self.fr_cover(pid)[0]:
            raise self.c.Refuse(f"{pid} fazında FR yok: kapsam FR'lerle tanımlanır; görevleri yazıp nightshift plan approve {pid} ile onayla")
        drafts = self.drafts()
        if drafts:
            raise self.c.Refuse(f"{pid} kapsamı onaylanamaz: {', '.join(drafts)} commit'lenmemiş; kapsam kaydı commit'i anar, önce commit'le")
        lay, cfg, _ = self.std()
        mine = set(self.fr_cover(pid)[0])
        own = [m for ids, m in (lay.fr_errors(self.main_arch, cfg) if cfg is not None and not cfg.ts else []) if ids & mine]
        if own:   # kullanıcı hatalı FR'yi onaylamasın: hata yoksa faz kapısında yakalanırdı
            raise self.c.Refuse(f"{pid} kapsamı onaylanamaz, fazın FR'lerinde gereksinim hatası:\n  " + "\n  ".join(own)
                                + "\n(nightshift layout check; düzeltip commit'le, sonra onayla)")
        if gaps := self.unplanned(pid):
            raise self.c.Refuse(f"{pid} kapsamı onaylanamaz, plan bitmedi:\n  " + "\n  ".join(gaps)
                                + f"\n(akış, veri ve görevler onaydan önce yazılır; nightshift plan check {pid})")
        known = self.approval_areas()
        wrong = [x for x in classes if x not in known]
        if wrong:
            raise self.c.Refuse(f"bilinmeyen alan: {', '.join(wrong)}; onay isteyen alanlar: {', '.join(known) or 'yok'}")

    @staticmethod
    def reapprove_hint(pid: str, sc) -> str:
        """Yeniden onay komutu: kapsam onaylı fazda (sc: onay kaydının scope'u) kapsamı ve onaylı alanları korur."""
        if isinstance(sc, dict):
            return f"nightshift plan approve {pid} --scope" + "".join(f" --class {x}" for x in sc.get("classes") or [])
        return f"nightshift plan approve {pid}"
