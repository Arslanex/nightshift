"""Plan dosyaları, dizin, gereksinim ve katman.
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


class PlanStore:
    def __init__(self, c, project, arch_root: Path | None = None):
        self.c, self.project = c, project
        self.dir = project.root / ".claude" / "plan"
        self.arch_root = arch_root or c.layout_module().plan_root(project.root)
        self._std = None
        self._reqs = None
        self._done: dict[str, set[str]] = {}   # faz -> bitmiş görevlerinin akışları (save boşaltır)
        self._scope: dict = {}   # kapsam onayı: commit -> (FR'ler, satisfies), (commit, "drift"), (faz, görev) -> neden

    @property
    def prefix(self) -> str:
        """Mimari klasörünün depo içindeki yolu ('backend/' ya da boş): görev dosyaları depo köküne göredir (issue #5)."""
        if not hasattr(self, "_prefix"):
            rc, out = self.c.git(["rev-parse", "--show-prefix"], self.arch_root)
            self._prefix = out.strip() if rc == 0 else ""
        return self._prefix

    @property
    def main_arch(self) -> Path:
        """Ana kopyadaki mimari klasörü (plan ve kapı verisi oradan okunur; worktree'den çağrılsa da)."""
        return self.project.root / self.prefix

    # ── dosyalar ──
    @property
    def index_path(self) -> Path:
        return self.dir / "index.yaml"

    def ready(self) -> bool:
        return self.index_path.exists()

    def require(self) -> None:
        if not self.ready():
            raise self.c.Refuse("plan yok: önce nightshift plan init")
        if (why := self.ambiguous_apps()):
            raise self.c.Refuse(why)

    def ambiguous_apps(self) -> str | None:
        """Kökte bildirim yok ve kaynak haritalı birden çok uygulama var: plan hangisini seçeceğini bilemez (issue #5)."""
        lay = self.c.layout_module()
        if lay.has_manifest(self.project.root):
            return None
        problem = lay.plan_choice_problem(self.project.root)
        if problem:
            return f"plan uygulamayı seçemiyor: {problem}"
        if lay.plan_root(self.project.root) != self.project.root:
            return None
        apps = [d.relative_to(self.project.root).as_posix() for d in lay.mapped_apps(self.project.root)]
        return (f"plan uygulamayı seçemiyor: kaynak haritalı birden çok uygulama var ({', '.join(apps)}) ve kökte "
                f"{lay.MANIFEST} yok; arch/system.yaml'da planın uygulamasına `plan: true` yaz (öbürleri side/<uygulama> görevi olur)") \
            if len(apps) > 1 else None

    def index(self) -> dict:
        data = self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}
        return dict(data.get("phases") or {})

    def write_index(self, phases: dict, stop: str | None = None, review: str | None = None) -> None:
        _pl().write_atomic(self.index_path, _pl().render_index(self.c, phases, stop or self._stop(), review or self._review()))

    def _stop(self) -> str | None:
        if not self.index_path.exists():
            return None
        stop = (self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}).get("stop")
        return stop if stop in _pl().STOPS else None

    def stop(self) -> str:
        """Durma biçimi; yazılmadıysa 'değişiklik' (büyük değişiklikte dur)."""
        return self._stop() or "değişiklik"

    def _review(self) -> str | None:
        if not self.index_path.exists():
            return None
        review = (self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}).get("review")
        return review if review in _pl().REVIEWS else None

    def review(self) -> str:
        """İnceleme derinliği; yazılmadıysa 'önemli' (bugünkü shape)."""
        return self._review() or "önemli"

    def open_assumptions(self) -> list[tuple[str, int, dict]]:
        """Kullanıcının henüz karar vermediği varsayımlar, arşivlenen fazlar dahil: (faz, sıra, kayıt)."""
        return [(pid, i, a) for pid in self.index() for i, a in enumerate(self.load(pid).get("assumptions") or [], 1)
                if not a.get("settled")]

    def phase_path(self, pid: str) -> Path:
        row = self.index().get(pid) or {}
        return self.dir / row["archive"] if row.get("archive") else self.dir / f"{pid}.yaml"

    def load(self, pid: str) -> dict:
        path = self.phase_path(pid)
        if not path.exists():
            raise self.c.Refuse(f"faz yok: {pid}")
        ph = self.c.parse_yaml(path.read_text(encoding="utf-8")) or {}
        ph["tasks"] = dict(ph.get("tasks") or {})
        for tid, t in ph["tasks"].items():
            if not isinstance(t, dict):
                raise self.c.Refuse(f"{path.name}: {tid} satırı bozuk (görev bir eşleme olmalı); dosyayı git'ten geri al")
            for key in ("touches", "flows", "after"):
                t[key] = list(t.get(key) or [])
        return ph

    def save(self, pid: str, ph: dict) -> None:
        self._done.pop(pid, None)
        self._scope.clear()
        _pl().write_atomic(self.phase_path(pid), _pl().render_phase(self.c, pid, ph))

    def live(self) -> dict:
        """Arşivlenmemiş fazlar: pid -> faz."""
        return {pid: self.load(pid) for pid, row in self.index().items() if not row.get("archive")}

    def find(self, tid: str) -> tuple[str, dict, dict]:
        m = _pl().TASK.match(tid)
        if not m:
            raise self.c.Refuse(f"geçersiz görev kimliği: {tid} (ör. P1-F01)", 2)
        pid = m.group(1)
        if pid not in self.index():
            raise self.c.Refuse(f"faz yok: {pid}")
        ph = self.load(pid)
        if tid not in ph["tasks"]:
            raise self.c.Refuse(f"görev yok: {tid}")
        return pid, ph, ph["tasks"][tid]

    def status_of(self, tid: str) -> str | None:
        try:
            return self.find(tid)[2].get("status")
        except self.c.Refuse:
            return None

    # ── standart: katman kodu, sırası, kayıt dosyaları ──
    def std(self):
        if self._std is None:
            lay = self.c.layout_module()
            try:
                cfg = lay.load(self.arch_root)
            except lay.LayoutError:
                cfg = None
            self._std = (lay, cfg, ((cfg.core.get("plan") if cfg else None) or {}))
        return self._std

    # ── gereksinimler: FR'si olan fazın çıkışı FR'lerden türer ──
    def reqs(self) -> tuple[dict | None, dict[str, list[str]], str | None]:
        """(arch/requirements.yaml verisi, akış -> satisfies FR'leri, okuma hatası); dosya yoksa (None, {}, None)."""
        if self._reqs is None:
            lay = self.std()[0]
            data, bad = lay.requirements().read(self.arch_root, self.c.parse_yaml)
            self._reqs = (data, lay.satisfies_map(self.arch_root) if data is not None else {}, bad)
        return self._reqs

    def later_only(self, message: str, pid: str) -> bool:
        """Gereksinim hatası yalnız sonraki fazların FR'lerini anıyor: bu fazın kapısını tutmaz (o fazın hazırlığında düzelir)."""
        ids = self.std()[0].requirements().fr_ids(message)
        phase = {r["id"]: str(r.get("phase") or "") for r in self.std()[0].requirements().rows(self.reqs()[0])}
        return bool(ids) and all(_pl().phase_no(phase.get(i, "")) > _pl().phase_no(pid) for i in ids)

    def fr_cover(self, pid: str) -> tuple[list[str], list[str], list[str]]:
        """(fazın FR'leri, onları satisfies eden akışlar = çıkış, hiçbir akışın karşılamadığı FR'ler)."""
        data, sat, _ = self.reqs()
        frs = self.std()[0].requirements().of_phase(data, pid) if data is not None else []
        have = {x for ids in sat.values() for x in ids}
        return frs, sorted(f for f, ids in sat.items() if set(frs) & set(ids)), [f for f in frs if f not in have]

    def exits(self, pid: str, ph: dict) -> list[str]:
        """Çıkış akışları: fazın FR'si varsa FR'lerden türer (elle yazılmaz); FR'siz fazda (ör. P0 iskelet) ph.exit."""
        frs, derived, _ = self.fr_cover(pid)
        return derived if frs else list(ph.get("exit") or [])

    def verified(self, pid: str, ph: dict) -> set[str]:
        """Fazın bitmiş görevlerinin akışları; FR'li fazda önceki fazlarınkiler de (FR'yi önceden doğrulanmış akış karşılar)."""
        out = _pl().done_of(ph)
        if self.fr_cover(pid)[0]:
            for qid in self.index():
                if qid != _pl().LANE and _pl().phase_no(qid) < _pl().phase_no(pid):
                    out |= self.phase_done(qid)
        return out

    def phase_done(self, qid: str) -> set[str]:
        """Fazın bitmiş görevlerinin akışları (önbellekli; save temizler). Okunamayan faz boş."""
        if qid not in self._done:
            try:
                self._done[qid] = _pl().done_of(self.load(qid))
            except self.c.Refuse:
                self._done[qid] = set()
        return self._done[qid]

    def fr_flows(self, fr: str) -> list[str]:
        """FR'yi satisfies eden akışlar."""
        return sorted(f for f, ids in self.reqs()[1].items() if fr in ids)

    def fr_done(self, fr: str) -> bool:
        """FR karşılandı: onu satisfies eden bir akış herhangi bir fazın bitmiş görevinde. Tahta ve digest bu ölçütü
        kullanır (kullanıcının gözünden: yapılabiliyor mu); faz kapanışı ise verified ile yalnız o fazı ve öncekileri sayar."""
        done = set().union(*(self.phase_done(q) for q in self.index() if q != _pl().LANE))   # phase_done önbellekli
        return any(f in done for f in self.fr_flows(fr))

    def manifest_error(self) -> str | None:
        """Mimari bildirimi var ama okunamıyorsa nedeni (yoksa None: bildirimsiz proje de plan kurabilir)."""
        lay, cfg, _ = self.std()
        if (why := self.ambiguous_apps()):
            return why
        if cfg is not None or not (self.arch_root / lay.MANIFEST).exists():
            return None
        try:
            lay.load(self.arch_root)
        except lay.LayoutError as exc:
            return str(exc)
        return None

    def split_touch(self, raw: str) -> tuple[str | None, str]:
        """`app:katman/paket` adresini ayırır. İki nokta yoksa adres planın uygulamasındadır."""
        app, sep, pkg = raw.partition(":")
        if sep and "/" in pkg and re.fullmatch(r"[a-z][a-z0-9_-]*", app):
            return app, pkg
        return None, raw

    def layer_of(self, pkg: str) -> str:
        return self.split_touch(pkg)[1].split("/", 1)[0]

    def tier(self, pkg: str) -> int:
        _, cfg, pc = self.std()
        if cfg is None:
            return 0
        if self.layer_of(pkg) == _pl().SIDE:
            return max([int(v) for v in (pc.get("tiers") or {}).values()] or [0]) + 1
        return int((pc.get("tiers") or {}).get(self.layer_of(pkg), _pl().UNKNOWN_TIER))
