"""nightshift plan: fazlar ve görevler (.claude/plan/), katman sıralı çakışmasız dağıtım, görev kartı, arşiv.

bin/nightshift yükler ve kendini (`c`) verir: mini YAML, iş kayıtları ve Refuse oradan gelir. Yalnız standart kütüphane.

Dosyalar:
  .claude/plan/index.yaml     fazlar, her biri tek satır
  .claude/plan/P<n>.yaml      faz: başlık, amaç, çıkış akışları, görevler (her görev tek satır)
  .claude/plan/backlog.yaml   birikim: fazsız bulgular, paket + konu başına tek madde (nightshift flag --backlog)
  .claude/plan/M.yaml         bakım şeridi: faz dışı küçük düzeltmeler (görev başına onay; faz geçişini tutmaz)
  .claude/plan/archive/       biten fazlar ve özetleri (P<n>.summary.md)
Görev durumunu (status, work, on) yalnız nightshift yazar; asıl kaynak iş kaydıdır (W-xxxx).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PHASE = re.compile(r"^P(\d+)$")
LANE = "M"            # bakım şeridi (issue #9): kalıcı, faz değil; durumu hep "lane"
TASK = re.compile(r"^(P\d+|M)-([A-Z])(\d+)$")
KINDS = ("build", "test", "fix", "arch")
FINISHED = {"done", "dropped"}
GATE_RETRY = 600       # saniye: aynı commit'te koşulamayan katman kapısı en erken bu kadar sonra yeniden denenir
HELD = {"taken", "blocked", "waiting"}          # paketi tutan görev durumları
SIDE = "side"   # side/<alan>: kaynak kökü dışındaki uygulama ya da dağıtım (ör. frontend, deploy); katman sırasına girmez, sırası --after ile
TASK_KEYS = ("kind", "title", "touches", "flows", "after", "from", "need", "op", "affects", "status", "on", "work", "note", "decision")
NEEDS = ("surface", "behavior")   # bayrağın ihtiyaç türü: yeni işlem | var olan işlemin davranışı
WAIT_STATE = "bagimlilik-bekliyor"
MAX_TASKS = 40
CARD_LINES = 40
UNKNOWN_TIER = 9


# ── Yazım: görev başına tek satır ────────────────────────────────────────────────────────────


def word(v) -> str:
    """YAML değeri küçük harfli düz söz: True/"True"/yes -> "true"/"yes" (karar evet/hayır okuması: decisions.yes/no)."""
    return str(v).strip().lower() if v is not None else ""


def emit(c, v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(emit(c, x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {emit(c, x)}" for k, x in v.items() if x not in (None, [], "")) + "}"
    if v is True or v is False:
        return "true" if v else "false"
    return c._emit_scalar(v) if v != "" else '""'


REVIEWS = {   # inceleme derinliği: onaydan önce ne gösterilir, ne sorulur (nightshift plan review)
    "hepsi": "planın tamamı gösterilir; davranış ve önemli sorular sorulur",
    "akış": "yalnız akışlar gösterilir; soru akışların davranışı üzerinedir",
    "önemli": "yalnız önemli sorular: geri alınmaz karar, durak ve onay",
    "doğrudan": "plan bitmişse soru sorulmadan onay istenir",
}
STOPS = {   # durma biçimi: döngü neyde durur (nightshift plan mode; nightshift next her çağrıda kuralı basar)
    "faz": "her faz geçişinden sonra dur (plan advance çıkış 3); faz içinde 'değişiklik' kuralı geçerli",
    "değişiklik": "büyük değişiklikte ya da geri alınmaz soruda dur: gereksinim, veri, karar ya da kaynak kaydı değişikliği, "
                  "yeni paket, risk sınıfının yükselmesi, kapsam dışı görev, durak fazı",
    "kesintisiz": "büyük değişiklik ya da geri alınmaz soru çıkan işi kenara al (nightshift block; faz hazırlığında soru "
                  "varsayım olur), bağımsız işlerle sür; yalnız iş kalmayınca, durak fazında ya da kapsamı düşen fazda dur",
    "taslak": "onaydan sonra faz bitene kadar soru sorulmaz; çıkan soruda önerilen seçenek uygulanır ve not düşülür; "
              "faz bitince ya da kullanıcı bölünce rapor verilir, sıradaki faz kendiliğinden başlamaz",
}


def render_index(c, phases: dict, stop: str | None = None, review: str | None = None) -> str:
    lines = ["# nightshift plan: fazlar (her faz .claude/plan/<P>.yaml; biten faz archive/ altında).",
             "# Yapıyı yalnız ana oturum nightshift plan komutlarıyla değiştirir; durum alanlarını nightshift yazar."]
    if stop:
        lines.append(f"stop: {stop}   # durma biçimi (nightshift plan mode)")
    if review:
        lines.append(f"review: {review}   # inceleme derinliği (nightshift plan review)")
    lines.append("phases:" if phases else "phases: {}")
    lines += [f"  {pid}: {emit(c, row)}" for pid, row in phases.items()]
    return "\n".join(lines) + "\n"


def render_phase(c, pid: str, ph: dict) -> str:
    lines = [f"# {pid} fazı. Görev satırlarının status, work ve on alanlarını yalnız nightshift yazar; elle düzenleme."]
    lines.append(f"title: {emit(c, ph.get('title') or '')}")
    lines.append(f"goal: {emit(c, ph.get('goal') or '')}")
    lines.append(f"exit: {emit(c, ph.get('exit') or [])}   # faz ancak bu akışlar tamamlanmış görevlerle verify edilince biter")
    lines.append(f"status: {ph.get('status') or 'planned'}")
    if ph.get("approved"):
        lines.append(f"approved: {emit(c, ph['approved'])}   # plan onayı: kullanıcının sözü, kapsadığı görevler, riskli olanlar")
    if ph.get("accepted_skips"):
        lines.append(f"accepted_skips: {emit(c, ph['accepted_skips'])}   # faz çıkışında kullanıcının sözüyle kabul edilen atlanan testler")
    if ph.get("gate"):
        lines.append(f"gate: {emit(c, ph['gate'])}   # faz kapısının son koşusundaki açık farklar: faz bunlar kapanmadan biter sayılmaz")
    if ph.get("tier_gates"):
        lines.append(f"tier_gates: {emit(c, ph['tier_gates'])}   # katman kapısı: ana dalda bütün testlerin son koşusu")
    if ph.get("assumptions"):
        lines.append(f"assumptions: {emit(c, ph['assumptions'])}   # gece verilen kararlar (nightshift plan assume); settled: kullanıcının sözü")
    if ph.get("closing"):
        lines.append(f"closing: {emit(c, ph['closing'])}   # faz kapısı geçtiğinde: veri kıyası ve testler (özetin kapanış bölümü)")
    tasks = ph.get("tasks") or {}
    lines.append("tasks:" if tasks else "tasks: {}")
    for tid, t in tasks.items():
        lines.append(f"  {tid}: {emit(c, {k: t.get(k) for k in TASK_KEYS})}")
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def approval(ph: dict) -> dict:
    """Fazın plan onayı: görev listesi ya da kapsam kaydı taşıyan eşleme; bozuk ya da elle yazılmış değer onay sayılmaz."""
    ap = ph.get("approved")
    if not isinstance(ap, dict):
        return {}
    if isinstance(ap.get("tasks"), list):
        return ap
    if isinstance(ap.get("scope"), dict):   # görevsiz kapsam onayı: yazıcı boş listeyi atlar; yerinde doldurulur (tek görev onayı ekler)
        ap["tasks"] = []
        return ap
    return {}


def phase_no(pid: str) -> int:
    m = PHASE.match(pid)
    return int(m.group(1)) if m else (10 ** 6 if pid == LANE else 0)   # şerit bütün fazlardan sonra gelir


def flow_id(f: str) -> str:
    return f.split("#", 1)[0]


def done_of(ph: dict) -> set[str]:
    """Fazın bitmiş görevlerinin akışları (dal eki atılır)."""
    return {flow_id(f) for t in ph["tasks"].values() if t.get("status") == "done" for f in t.get("flows") or []}


def package_defs(ap, pkg: str) -> dict:
    """Paketin modüllerinde üst düzeyde tanımlı sınıf ve işlevler: ad -> düğüm."""
    return {n: node for m in ap.idx.mods.values() if m.path == pkg or m.path.startswith(pkg + "/")
            for n, node in {**m.classes, **m.funcs}.items()}


def defines(found: dict, call: str) -> bool:
    """Akış adımının `Sınıf.metot` çağrısı paketin tanımlarında var mı. Denetlenemeyen her durum var sayılır (yanlış alarm
    üreticiyi durdurur): noktasız çağrı (işlev de kısa metot adı da olabilir), pakette olmayan taban, `__getattr__`."""
    head, _, meth = call.partition(".")
    if not meth or not head.isidentifier():
        return True
    seen: set[str] = set()
    todo = [found.get(head)]
    while todo:
        cls = todo.pop()
        if cls is None and not seen:
            return False   # sınıfın kendisi yok
        if not isinstance(cls, ast.ClassDef) or cls.name in seen:
            return True
        seen.add(cls.name)
        names = {getattr(x, "name", None) for x in ast.walk(cls)} | {   # if/try içindeki tanım ve `get = _get` ataması da
            getattr(tg, "id", None) for x in ast.walk(cls) if isinstance(x, (ast.Assign, ast.AnnAssign))
            for tg in (x.targets if isinstance(x, ast.Assign) else [x.target])}
        if meth in names or "__getattr__" in names:
            return True
        bases = [getattr(b, "id", None) for b in cls.bases if getattr(b, "id", None) != "object"]
        if any(b is None or b not in found for b in bases):
            return True   # pakette olmayan taban (Generic[...], dış sınıf): metot oradan gelebilir
        todo += [found[b] for b in bases]
    return False


def call_names(call: str, found: dict) -> list[str]:
    """Akış adımının (call) kullanan paketten isteyeceği adlar: çağrılan sınıf ya da işlev ve kullananın vermek
    zorunda olduğu parametrelerin bu paketteki tipleri (In şemaları). Kısa metot adı (call: add) ad istemez."""
    head, _, meth = call.split(",")[0].strip().partition(".")
    is_method = any(isinstance(c, ast.ClassDef) and any(getattr(x, "name", None) == head for x in c.body) for c in found.values())
    if not head.isidentifier() or (not meth and head not in found and is_method):
        return []
    node = found.get(head)
    if isinstance(node, ast.ClassDef):
        node = next((n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == meth), None)
    names = [head]
    if node is not None:
        pos = [*node.args.posonlyargs, *node.args.args]
        required = pos[:len(pos) - len(node.args.defaults)] + [a for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is None]
        for a in (x.annotation for x in required if x.annotation):
            if isinstance(a, ast.Constant) and isinstance(a.value, str):   # ileri başvuru: "MediaIn"
                try:
                    a = ast.parse(a.value, mode="eval")
                except SyntaxError:
                    continue
            names += [x.id for x in ast.walk(a) if isinstance(x, ast.Name) and x.id in found and not x.id.startswith("_")]
    return list(dict.fromkeys(names))


KIND_SURFACE = {
    "webhook": "interface/webhooks",
    "ws": "interface/realtime",
    "tool": "interface/mcp",
    "event": "interface/events",
    "cli": "interface/cli",
    "job": "worker",
    "schedule": "worker",
}
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


def flow_surface(entry: str) -> str | None:
    """Akış girişinin yüzey paketi. `call` yüzey açmaz. Tanınmayan giriş None döner."""
    entry = str(entry or "").strip()
    if not entry or entry == "call" or entry.startswith("call "):
        return None
    kind, _, rest = entry.partition(" ")
    if kind in HTTP_METHODS:
        path = rest.split("?", 1)[0]
        return "interface/admin" if path == "/admin" or path.startswith("/admin/") else "interface/api"
    return KIND_SURFACE.get(kind)


def entry_packages(ap, entry: str) -> list[str]:
    """Akış girişinin yazıldığı, projede var olan paketler (interface/api, worker ...); call girişi paket dışına çıkmaz."""
    kind = ap.entry_kind(str(entry))
    if kind in ("job", "schedule"):
        return ["worker"]
    return [d for d, u in (ap.cfg.units or {}).items() if u.get("kind") == kind
            and d.partition("/")[2] in (ap.cfg.inventory.get(d.partition("/")[0]) or [])]


class Plan:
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
        write_atomic(self.index_path, render_index(self.c, phases, stop or self._stop(), review or self._review()))

    def _stop(self) -> str | None:
        if not self.index_path.exists():
            return None
        stop = (self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}).get("stop")
        return stop if stop in STOPS else None

    def stop(self) -> str:
        """Durma biçimi; yazılmadıysa 'değişiklik' (büyük değişiklikte dur)."""
        return self._stop() or "değişiklik"

    def _review(self) -> str | None:
        if not self.index_path.exists():
            return None
        review = (self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}).get("review")
        return review if review in REVIEWS else None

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
        write_atomic(self.phase_path(pid), render_phase(self.c, pid, ph))

    def live(self) -> dict:
        """Arşivlenmemiş fazlar: pid -> faz."""
        return {pid: self.load(pid) for pid, row in self.index().items() if not row.get("archive")}

    def find(self, tid: str) -> tuple[str, dict, dict]:
        m = TASK.match(tid)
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
        return bool(ids) and all(phase_no(phase.get(i, "")) > phase_no(pid) for i in ids)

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
        out = done_of(ph)
        if self.fr_cover(pid)[0]:
            for qid in self.index():
                if qid != LANE and phase_no(qid) < phase_no(pid):
                    out |= self.phase_done(qid)
        return out

    def phase_done(self, qid: str) -> set[str]:
        """Fazın bitmiş görevlerinin akışları (önbellekli; save temizler). Okunamayan faz boş."""
        if qid not in self._done:
            try:
                self._done[qid] = done_of(self.load(qid))
            except self.c.Refuse:
                self._done[qid] = set()
        return self._done[qid]

    def fr_flows(self, fr: str) -> list[str]:
        """FR'yi satisfies eden akışlar."""
        return sorted(f for f, ids in self.reqs()[1].items() if fr in ids)

    def fr_done(self, fr: str) -> bool:
        """FR karşılandı: onu satisfies eden bir akış herhangi bir fazın bitmiş görevinde. Tahta ve digest bu ölçütü
        kullanır (kullanıcının gözünden: yapılabiliyor mu); faz kapanışı ise verified ile yalnız o fazı ve öncekileri sayar."""
        done = set().union(*(self.phase_done(q) for q in self.index() if q != LANE))   # phase_done önbellekli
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
        if self.layer_of(pkg) == SIDE:
            return max([int(v) for v in (pc.get("tiers") or {}).values()] or [0]) + 1
        return int((pc.get("tiers") or {}).get(self.layer_of(pkg), UNKNOWN_TIER))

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
            if oid == tid or o.get("status") in FINISHED:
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
        if not any(u.get("status") == "done" for _, u in below) or any(u.get("status") not in FINISHED for _, u in below):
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
            wait = max(0, int((float(rec.get("at") or 0) + GATE_RETRY - time.time() + 59) // 60)) if same else 0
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
        if layers == {SIDE}:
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
        if self.layer_of(raw) == SIDE:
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
        if self.layer_of(raw) == SIDE or "/" not in pkg:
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
            if layer == SIDE:   # kaynak kökü dışındaki uygulama: aynı adlı sahiplik alanının yolları, yoksa klasörün tamamı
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
        if kind != "test" and any(self.layer_of(p) != SIDE for p in t.get("touches") or []):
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
            if t.get("status") in FINISHED or t.get("kind") == "arch":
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
        return bool(touches) and all(self.layer_of(p) == SIDE for p in touches)

    def union_attributes(self) -> list[str]:
        _, cfg, pc = self.std()
        if cfg is None:
            return []
        root = self.prefix + cfg.src.relative_to(cfg.project).as_posix()
        return [f"{root}/{p} merge=union" for p in pc.get("registries") or []]

    # ── değişiklikler ──
    def next_task_id(self, pid: str, ph: dict, code: str) -> str:
        used = [int(m.group(3)) for tid in ph["tasks"] if (m := TASK.match(tid)) and m.group(2) == code]
        return f"{pid}-{code}{(max(used) + 1 if used else 1):02d}"

    def add(self, pid: str, kind: str, title: str, touches: list[str], flows: list[str], after: list[str],
            frm: str | None = None, status: str | None = None, extra: dict | None = None) -> str:
        if kind not in KINDS:
            raise self.c.Refuse(f"tür şunlardan biri: {', '.join(KINDS)}", 2)
        if not touches:
            raise self.c.Refuse("en az bir --touch (katman/paket) gerekli", 2)
        bad = self.manifest_error()
        if bad:   # katman ve dosyalar bildirimden gelir; okunamazsa görev katmansız ve yanlış yollarla açılırdı
            raise self.c.Refuse(f"mimari bildirimi okunamadı, görev eklenmedi: {bad}")
        for p in touches:
            self.validate_touch(p)
        if pid == LANE:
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
        if pid == LANE:
            for qid, q in self.live().items():
                if qid != LANE and q.get("status") == "active":
                    pool.update(q["tasks"])
        return pool

    def ensure_lane(self) -> None:
        """Bakım şeridini ilk görevde açar (dosyası silindiyse yeniden): faz dışı küçük düzeltmeler; faz geçişini tutmaz."""
        index = self.index()
        if LANE in index and (self.dir / f"{LANE}.yaml").exists():
            return
        if not (self.dir / f"{LANE}.yaml").exists():   # index satırı kaybolmuş ama dosya duruyorsa görevleri korunur
            self.save(LANE, {"title": "Bakım şeridi", "goal": "faz dışı küçük düzeltmeler", "exit": [], "status": "lane", "tasks": {}})
        index[LANE] = {"title": "Bakım şeridi", "status": "lane"}   # dosya önce: index'te olup dosyası olmayan şerit planı kilitlerdi
        self.write_index(index)

    def edit(self, tid: str, title: str | None, flows: list[str], after: list[str],
             touches: list[str] | None = None, drop_flows: list[str] | None = None,
             drop_after: list[str] | None = None) -> list[str]:
        """Bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştirir (akış dosyası görevden sonra yazıldı,
        akış yanlış göreve bağlandı, alt katman işi üst paketten tek satır istiyor). Onaylı fazda görevin onay
        gerekçesi (riski) değişirse görev onaydan çıkar: kullanıcı yeniden onaylar ya da kapanışta işi onaylar.
        Görev alınmışsa iş kaydı nightshift rescope ile görevin yeni hâline getirilir."""
        pid, ph, t = self.find(tid)
        if t.get("status") in FINISHED:
            raise self.c.Refuse(f"{tid} bitti ya da düşürüldü (durum {t.get('status')}): düzenlenemez")
        touches, drop_flows, drop_after = touches or [], drop_flows or [], drop_after or []
        for x in touches:
            self.validate_touch(x)
        if pid == LANE:   # yazmadan önce: reddedilen genişleme dosyada kalmasın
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
        if t.get("work") and t.get("status") in HELD:
            notes.append(f"görevde açık iş var: nightshift rescope {t['work']} iş kaydını görevin yeni hâline getirir")
        ap = approval(ph)
        now = self.risky(tid, t)
        if pid == LANE and widened:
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
                notes.append(f"{why}: {tid} onaydan çıktı; kullanıcı onaylarsa {self.reapprove_hint(pid, approval(ph).get('scope'))} --why \"<sözü>\""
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
            return "waiting" if (rec.get("block") or {}).get("state") == WAIT_STATE else "blocked"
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
                if not row.get("archive") and pid != LANE and (row.get("status") == "done" or pid in gated)]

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
            why = self.unclosed(pid, ph) if not ready and all(t.get("status") in FINISHED for t in ph["tasks"].values()) else []
            if asks and not ((ready and not fresh) or why):   # kapanmayan faz da kullanıcı/şekillendirme işidir
                continue
            head = f"{pid}: faz kapısında açık fark ({ph['gate'].get('at') or '?'}): {gap_text(ph['gate'].get('open') or [])}"
            if why:   # görevler bitti ama faz kapanmıyor: "sürüyor" yanıltır, nedeni söylenir
                out.append(f"{head}\n  görevler bitti ama faz kapanmıyor: " + "; ".join(why))
            elif not ready:
                out.append(f"{head}\n  düzeltme görevleri sürüyor; bitince kapı yeniden koşar")
            elif fresh:
                out.append(f"{head}\n  değişiklik var: kapıyı yeniden koş (nightshift plan advance; elle yürütülen fazda nightshift archive)")
            else:
                out.append(f"{head}\n  {GATE_FIX.format(pid=pid)}")
        return out

    def closable(self, ph: dict, pid: str) -> bool:
        return all(t.get("status") in FINISHED for t in ph["tasks"].values()) and not self.unclosed(pid, ph)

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
        missing = [f for f in self.exits(pid, ph) if flow_id(f) not in done]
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
                if key.startswith("giriş:") and key[6:] not in {flow_id(f) for f in t.get("flows") or []}:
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
        return sorted(tid for tid, t in ph["tasks"].items() if t.get("status") not in FINISHED and self.late(ph, tid)
                      and not self.completes(pid, ph, tid, t) and self.out_of_scope(pid, ph, tid) is not None)

    def late(self, ph: dict, tid: str) -> bool:
        """Görev onaydan sonra eklendi (onay kaydının görev listesinde yok)."""
        return tid not in (approval(ph).get("tasks") or [])

    def in_scope(self, pid: str, ph: dict, tid: str) -> bool:
        """Onaydan sonra eklenen görev kapsam onayıyla kapsanıyor (take, close ve plan check aynı yanıtı alır)."""
        return bool(approval(ph).get("scope")) and self.late(ph, tid) and self.out_of_scope(pid, ph, tid) is None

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
        ap = approval(ph)
        if not ap or pid == LANE or not t.get("from") or t.get("kind") != "build" or t.get("flows") or not t.get("touches"):
            return False
        planned = {p for uid, u in ph["tasks"].items() if uid != tid and u.get("status") != "dropped" and u.get("kind") != "test"
                   and (uid in ap["tasks"] or self.in_scope(pid, ph, uid)) for p in u.get("touches") or []}   # düşürülen paket sorusuz dönmez
        shown = {p for uid in ap.get("risky") or [] if ph["tasks"].get(uid, {}).get("status") != "dropped"
                 for p in ph["tasks"].get(uid, {}).get("touches") or []}   # onayda riskli diye gösterilen paket: kullanıcı onu gördü
        return set(t["touches"]) <= planned and (self.risky(tid, t) is None or set(t["touches"]) <= shown) and not self.reviewed_behavior(t)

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
        risky = {flow_id(f) for tid, t in ph["tasks"].items()   # alanın risk sınıfı (mimari görev değil)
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
        return bool(t.get("touches")) and all(self.layer_of(p) == SIDE for p in t["touches"])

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
        sc = approval(ph).get("scope")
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
        sc = approval(ph).get("scope")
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
        opened = [p.strip("/") for p in t.get("touches") or [] if self.layer_of(p) != SIDE   # side/<alan> paket değil sahiplik alanıdır
                  and self.c.git(["cat-file", "-e", f"{commit}:./{src}/{p.strip('/')}"], self.main_arch)[0] != 0]
        new = [p for p in opened if p not in planned]
        if new:
            return f"onaylı commit'in mimari bildiriminde olmayan yeni paket açıyor: {', '.join(new)}"
        if t.get("kind") == "arch" and (not opened or len(opened) != len(t.get("touches") or [])):
            return "mimari görev (yalnız onaylı commit'in bildirimindeki paketi açan mimari görev kapsam içidir)"
        frs = set(lay.requirements().of_phase(data, pid))
        flows = [flow_id(f) for f in t.get("flows") or []]
        if flows:
            sat = lay.satisfies_map(self.arch_root)
            off = [f for f in flows if not frs & set(sat.get(f, []))]
            if off:
                return f"akışı fazın onaylı FR'lerinden birini karşılamıyor (satisfies): {', '.join(off)}"
        elif not any(tid in (u.get("after") or []) and u.get("flows") and u.get("status") not in FINISHED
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

    def decisions(self) -> list[dict]:
        return self.c.read_decisions(self.project)[0]

    def interface_inventory(self) -> list[str]:
        _, cfg, _ = self.std()
        return list((cfg.inventory.get("interface") if cfg is not None else None) or [])

    def entry_gaps(self, fids: list[str], have: set[str]) -> list[str]:
        """FR akışının girişi: tanınmayan giriş, envanterde olmayan yüzey, açılmayan yüzey görevi."""
        specs = self._flow_specs()
        inv = self.interface_inventory()
        out = []
        for fid in fids:
            entry = str((specs.get(fid) or {}).get("entry") or "").strip()
            call = entry == "call" or entry.startswith("call ")
            pkg = flow_surface(entry)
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
        covered = {flow_id(f) for t in live for f in t.get("flows") or []}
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
        return [d for d in self.decisions() if dec.no(d.get("reversible")) and word(d.get("status")) != "superseded"
                and (dec.yes(d.get("assumption")) or word(d.get("status")) == "open")]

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
        if cfg is None or not gate_missing(cfg, self.project.root):
            return False
        dec = std.decisions()
        return not any(str(d.get("subject") or "").strip() == ENV_EXEMPT and word(d.get("status")) not in ("superseded", "open")
                       and not dec.yes(d.get("assumption")) for d in self.decisions())

    def env_gate_task(self, upto: str | None) -> str | None:
        """Ortam kapısını yazacak açık görev (başlığında tests.env), denetlenen fazda ya da öncesinde."""
        for pid, ph in self.live().items():
            if upto and pid != LANE and upto != LANE and phase_no(pid) > phase_no(upto):
                continue
            for tid, t in ph["tasks"].items():
                if t.get("status") not in FINISHED and "tests.env" in str(t.get("title") or "") and \
                        not (pid == LANE and t.get("status") == "proposed"):   # onaysız şerit görevi hiçbir fazı kapatmaz
                    return tid
        return None

    def superseded_leftovers(self) -> list[str]:
        """Yerine geçen kararın bağlı paketi kaynakta duruyor ve ona dokunan açık görev yok: temizlik önerisi."""
        _, cfg, _ = self.std()
        if cfg is None:
            return []
        root = cfg.src.relative_to(cfg.project).as_posix().strip("/") + "/"
        busy = [p for ph in self.live().values() for t in ph["tasks"].values() if t.get("status") not in FINISHED
                for p in t.get("touches") or []]
        out = []
        for d in self.decisions():
            if word(d.get("status")) != "superseded":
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
        before = [q for q, r in self.index().items() if q != LANE and phase_no(q) < phase_no(pid) and not r.get("archive")]
        if stop and before:   # durak: kullanıcı sırası gelince bakar; adıyla önceden onayladıysa etiket silinir
            raise self.c.Refuse(f"{pid} durak fazı {stop.group(0)}: önceden onaylanmaz ({', '.join(sorted(before, key=phase_no))} "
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

    def next_planned(self) -> str | None:
        rows = [pid for pid, r in self.index().items() if not r.get("archive") and r.get("status") == "planned"]
        return min(rows, key=phase_no) if rows else None

    # ── dağıtım ──
    def busy(self, phases: dict) -> dict[str, str]:
        """Paket -> onu tutan görev (alınmış, engelli ya da bekleyen)."""
        out: dict[str, str] = {}
        for ph in phases.values():
            for tid, t in ph["tasks"].items():
                if t.get("status") in HELD:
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
        ap = approval(ph)
        pid = TASK.match(tid).group(1)
        if ap and tid not in (ap.get("tasks") or []) and not self.completes(pid, ph, tid, t):
            why = self.out_of_scope(pid, ph, tid) if ap.get("scope") else ""
            if why is not None:   # None: kapsam içi
                reasons.append("plan onayından sonra eklendi" + (f" (kapsam dışı: {why})" if why else "")
                               + f"; kullanıcı onaylayınca başlar (nightshift plan approve {tid} ya da faz)")
        below = self.below(pid, ph, tid, t)
        lower = sorted(uid for uid, u in below if u.get("status") not in FINISHED)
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
            held += [(tid, *self.task_files(t, tid)) for tid, t in ph["tasks"].items() if t.get("status") in HELD]
        for pid, ph in sorted(phases.items(), key=lambda kv: kv[0] == LANE):   # şerit faz görevlerinden sonra
            if only and pid != only:
                continue
            for tid, t in ph["tasks"].items():
                st = t.get("status")
                dep = self.status_of(t["on"]) if st == "waiting" and t.get("on") and t.get("work") else ""
                if dep == "done":
                    out["resume"].append((tid, t, [f"{t['on']} bitti: nightshift claim {t['work']} (bağımlılık dalı birleşir), sonra writer"]))
                elif dep in ("dropped", None):
                    out["resume"].append((tid, t, [f"{t['on']} düşürüldü: nightshift claim {t['work']} (bağ kalkar; gereken dosya için nightshift rescope), sonra writer"]))
                elif st in HELD:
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
            if pid == LANE:
                open_ = [tid for tid, t in tasks.items() if t.get("status") not in FINISHED]
                lines.append(f"{pid:4} şerit    {ph.get('title', '')}: {len(open_)} açık, {len(tasks) - len(open_)} bitmiş"
                             + (f" ({', '.join(open_[:6])}{', …' if len(open_) > 6 else ''})" if open_ else ""))
                continue
            lines.append(f"{pid:4} {ph.get('status', 'planned'):8} {ph.get('title', '')}" + (f" — {ph['goal']}" if ph.get("goal") else "")
                         + ((" (kapsam düştü: yeniden onay)" if self.scope_dropped(pid, ph) else " (kapsam onaylı)")
                            if approval(ph).get("scope") else ""))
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
            exit_flows = [flow_id(f) for f in self.exits(pid, ph)]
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
            held = [it for it in backlog_items(self.c, self) if it.get("status") == "open" and it.get("severity") in GATED]
            bits = [f"{sev} {sum(it.get('severity') == sev for it in held)}" for sev in GATED if any(it.get("severity") == sev for it in held)]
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
        """Commit'lenmemiş gereksinim ve veri modeli dosyaları: onaylı plan bunların commit'lenmiş hâline dayanır."""
        lay = self.std()[0]
        files = [lay.requirements().FILE, lay.datamodel().FILE]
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
        for r in sorted(rq.rows(data), key=lambda r: (phase_no(r["phase"]) if PHASE.match(str(r.get("phase"))) else 1 << 30, r["id"])):
            mark = "✓" if self.fr_done(r["id"]) else f"({r.get('phase') or '?'})"
            roles.setdefault(str(r.get("actor") or "?"), []).append(f"{r.get('does')} {mark}")
        return [f"{a}: " + " · ".join(roles[a]) for a in sorted(roles, key=lambda a: (a == rq.SYSTEM, a))]

    def taslak_report(self) -> list[str]:
        """taslak kipinde faz sonu ya da kesilince: yazılan akışlar, notlar, tek soru."""
        if self.stop() != "taslak" or not self.ready():
            return []
        pid = next((p for p, r in self.index().items() if r.get("status") == "active" and not r.get("archive")), None)
        if pid is None:
            archived = [p for p, r in self.index().items() if r.get("archive") and p != LANE]
            pid = max(archived, key=phase_no) if archived else None
        out = ["taslak rapor:"]
        out.append("akışlar:")
        specs = self._flow_specs()
        flows = []
        if pid:
            ph = self.load(pid)
            flows = self.fr_cover(pid)[1] if self.fr_cover(pid)[0] else [flow_id(f) for f in self.exits(pid, ph)]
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
                    out.setdefault(flow_id(f), []).append((tid, str(t.get("status"))))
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
        finished = set().union(*(self.phase_done(q) for q in self.index() if q != LANE))   # fr_done ile aynı ölçüt
        flows = {r["id"]: self.fr_flows(r["id"]) for r in rq.rows(data)}
        ok = lambda fr: any(f in finished for f in flows.get(fr) or self.fr_flows(fr))
        rows = sorted((r for r in rq.rows(data) if not phase or r.get("phase") == phase),   # erken faz önce
                      key=lambda r: phase_no(str(r.get("phase"))) if PHASE.match(str(r.get("phase"))) else 1 << 30)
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

    def preview(self, pid: str | None, depth: str | None = None) -> list[str]:
        """Onaydan önce fazın planı. Derinlik neyin gösterileceğini seçer. Eksik plan da basılır; onay yine kapıdadır."""
        depth = depth or self.review()
        if depth not in REVIEWS:
            raise self.c.Refuse(f"inceleme derinliği yok: {depth}; olanlar: {', '.join(REVIEWS)}", 2)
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
            exits = [flow_id(f) for f in self.exits(pid, ph)]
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
        flows = self.fr_cover(pid)[1] if rows else [flow_id(f) for f in self.exits(pid, ph)]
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
            flows_ = ", ".join(flow_id(f) for f in t.get("flows") or [])
            out.append(f"  {tid}  {', '.join(t.get('touches') or []) or 'paket yok'}"
                       + (f"  after {after}" if after else "")
                       + (f"  {flows_}" if flows_ else ""))
        out.append("durak")
        stops = list(self.unplanned(pid))
        errors, warnings = self.check(pid)
        stops += errors
        stops += [w for w in warnings if "karar yok" in w or "karar onay bekliyor" in w]
        have = {p for _, t in live for p in t.get("touches") or []}
        if self.fr_cover(pid)[0]:
            stops += self.entry_gaps(flows, have)
        if drafts := self.drafts():
            stops.append("commit'lenmemiş: " + ", ".join(drafts))
        if stop := re.search(r"\(durak:[^)]*\)", str(ph.get("goal") or "")):
            stops.append(stop.group(0))
        if not stops:
            out.append("  yok")
        else:
            out += [f"  {s}" for s in dict.fromkeys(stops)]
        ready = (bool(live) and not self.unplanned(pid) and not errors and not self.unsettled() and not self.drafts()
                 and not any("karar yok" in s or s.endswith("yüzey görevi yok")
                             or s.startswith("yüzey envanterde yok") or s.startswith("giriş tanınmadı") for s in stops))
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
            pkg = flow_surface(entry)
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
                if pid == LANE and not phase and not statuses and t.get("status") in FINISHED:
                    continue   # şeridin biten görevleri süzgeçsiz listeyi büyütmez
                layers = {self.layer_of(p) for p in t.get("touches") or []}
                if layer and layer not in layers and layer.upper() != TASK.match(tid).group(2) \
                        and not any(codes.get(x) == layer.upper() for x in layers):
                    continue
                if kind and t.get("kind") != kind:
                    continue
                if statuses and t.get("status") not in statuses:
                    continue
                if flow and not any(flow_id(f) == flow or flow_id(f).startswith(flow + ".") for f in t.get("flows") or []):
                    continue
                out.append(self.task_line(tid, t))
        return out

    def card(self, tid: str) -> list[str]:
        """Görev kartı: writer'ın işe başlamak için okuyacağı tek çıktı."""
        pid, ph, t = self.find(tid)
        lay, cfg, _ = self.std()
        later = self.deferred(tid) if t.get("status") not in FINISHED else {}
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
                if self.layer_of(pkg) == SIDE else (ap.purpose(pkg) if ap else "") or "yeni paket"
            surface = ap.surface(pkg) if ap else []
            lines.append(f"paket   {pkg} — {purpose}" + (f"  yüzey: {', '.join(surface)}" if surface else ""))
            deps = sorted(uses.get(pkg, ()))
            if deps:
                lines.append("kullanır " + ", ".join(f"{d}" + (f" ({'; '.join(owners[d])})" if d in owners else "") for d in deps))
        need: dict[str, list[str]] = {}
        for pkg, name, oid, guess in self.unexposed(tid, ap) if t.get("status") not in FINISHED else []:
            need.setdefault(f"{pkg} {name}" + (" (işlevse; metotsa açılmaz)" if guess else ""), []).append(oid)
        lines += [f"açmalı  {k} (paket kökünden, __all__; {', '.join(v)} kullanacak)" for k, v in need.items()]
        calls: dict[str, list[str]] = {}
        for pkg, call, oid in self.uncalled(tid, ap) if t.get("status") not in FINISHED else []:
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
        feats = sorted({flow_id(f).split(".")[0] for f in t.get("flows") or []})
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
            lines.append(f"bitti   nightshift layout verify {' '.join(sorted({flow_id(f) for f in t['flows']}))} tam"
                         + (" (ertelenen: " + ", ".join(f"{o} {'/'.join(sorted(v))}" for o, v in sorted(rest.items()))
                            + "; nightshift close bunları beklemez)" if rest else "")
                         + ", nightshift layout check temiz")
        elif all(self.layer_of(p) == SIDE for p in t.get("touches") or []):
            lines.append("bitti   kapılar yeşil (alanın lint ve test komutları)")
        else:
            lines.append("bitti   nightshift layout check temiz, kapılar yeşil")
        if len(lines) > CARD_LINES:
            lines = lines[: CARD_LINES - 1] + [f"... {len(lines) - CARD_LINES + 1} satır daha (nightshift layout anchor <paket>)"]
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
        mine = {p for p in t.get("touches") or [] if "/" in p and (self.layer_of(p) in layers if layers else self.layer_of(p) != SIDE)}
        if not mine or t.get("kind") in ("test", "arch") or ap is None or ap.cfg.mapped or ap.cfg.ts:   # eşlemede paket kökü yok
            return
        for oid, o in ph["tasks"].items():
            if oid == tid or o.get("status") in FINISHED:
                continue
            for f in o.get("flows") or []:
                flow = ap.flow(flow_id(f))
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
            found = package_defs(ap, used)
            for name in call_names(call, found):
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
                if self.last_maker(ph, used, oid) == tid and not defines(package_defs(ap, used), part):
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
        makers = [uid for uid, u in ph["tasks"].items() if u.get("status") not in FINISHED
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
        pkgs = entry_packages(ap, entry) if isinstance(entry, str) else []
        touches = lambda o: any(p == x or p.startswith(x + "/") or x.startswith(p + "/") for p in o.get("touches") or [] for x in pkgs)
        if not pkgs or touches(t) or f"giriş:{flow['id']}" in self.deferred(tid) or ap.entry_status(flow)[0] is True:
            return []
        return [f"{tid}: {flow['id']} girişini kendisi yazar; aynı fazdaki {oid} girişin paketine dokunuyor ama akışı taşımıyor. "
                f"Girişi {oid} yazacaksa akışı ona da bağla: nightshift plan edit {oid} --flow {flow['id']} ({tid} girişi ona erteler)"
                for oid, o in live.items() if oid != tid and o.get("status") not in FINISHED and o.get("kind") != "test"
                and touches(o) and flow["id"] not in (o.get("flows") or [])]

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
                warnings.append(f"{GATE_MISSING}; {planned} yazınca kalkar (bitince nightshift plan check --env ile dene)")
            else:
                errors.append(f"{GATE_MISSING}; {GATE_FIX_HINT}")
        lock = lock_missing(cfg) if cfg is not None else None
        if lock:
            errors.append(lock)
        errors += self.package_clashes()
        all_ids = {tid: (pid, t) for pid, ph in self.live().items() for tid, t in ph["tasks"].items()}
        for pid, ph in self.live().items():
            if only and pid != only:
                continue
            tasks = ph["tasks"]
            live = {tid: t for tid, t in tasks.items() if t.get("status") not in (FINISHED if pid == LANE else {"dropped"})}
            if len(live) > MAX_TASKS:
                warnings.append(f"{pid}: {len(live)} görev (> {MAX_TASKS}): fazı böl")
            # paketi açan arch görevi bu fazda ya da önceki (önceden planlanmış) bir fazda olabilir
            arch_pkgs = {p for qid, q in self.live().items() if (phase_no(qid) <= phase_no(pid) if pid != LANE else q.get("status") != "planned")
                         for t in q["tasks"].values() if t.get("kind") == "arch" and t.get("status") != "dropped"
                         for p in t.get("touches") or []}
            covered = {flow_id(f) for t in live.values() for f in t.get("flows") or []}
            frs, _, uncovered = self.fr_cover(pid)   # şerit (M) FR'nin P<n> fazı olamaz: boş döner
            if frs:   # FR'li faz: görevleri yazılınca her FR bir akışta ve çıkış akışları bir görevde (8.5); görevsiz faz hazırlığı bekler
                if ph.get("exit"):
                    warnings.append(f"{pid}: elle yazılmış exit yok sayılır (fazın FR'si var, çıkış onlardan türer): "
                                    f"nightshift plan phase {pid} --clear-exit")
                if live:
                    covered |= self.verified(pid, ph)
                    errors += [f"{pid}: {fr} hiçbir akışın satisfies'ında yok (akışı yaz: satisfies: [{fr}])" for fr in uncovered]
            for f in (self.exits(pid, ph) if live or not frs else []):
                if flow_id(f) not in covered:
                    errors.append(f"{pid}: çıkış akışı {f} hiçbir görevde yok")
            errors += [f"{pid}: {o}" for o in self.orphaned(ph)]
            errors += [f"{pid}: {e}" for e in self.unready(live)]
            for tid, t in live.items():
                for p in t.get("touches") or []:
                    app_name, pkg = self.split_touch(p)
                    layer, _, name = pkg.partition("/")
                    if layer == SIDE:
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
                    checked = []
                    for f in t.get("flows") or []:
                        spec = flow_specs.get(flow_id(f)) or {}
                        if any(isinstance(s, dict) and s.get("check") for s in spec.get("steps") or []):
                            checked.append(flow_id(f))
                    if checked and not libs:
                        warnings.append(f"{tid}: karar yok: {checked[0]} check adımı var; --after ile lib görevi ya da "
                                        f"nightshift plan edit {tid} --decision \"serviste: <gerekçe>\"")
                for a in t.get("after") or []:
                    if a not in all_ids:
                        if self.status_of(a) is None:   # arşivlenmiş fazın görevi bitmiştir
                            errors.append(f"{tid}: after {a} yok")
                    elif all_ids[a][1].get("status") == "dropped" and t.get("status") not in FINISHED:
                        errors.append(f"{tid}: after {a} düşürülmüş; görev sonsuza kadar bekler (after'ı kaldır: nightshift plan edit {tid} --drop-after {a}; ya da görevi düşür)")
                    elif self.tiers(all_ids[a][1])[0] > self.tiers(t)[1] and not self.side_only(all_ids[a][1]) and not self.side_only(t):
                        warnings.append(f"{tid}: after {a} üst katmanda (katman sırası ters)")
                for f in t.get("flows") or []:
                    fid = flow_id(f)
                    feat = f"features/{fid.split('.')[0]}"
                    if flows_known is not None and fid not in flows_known and feat not in arch_pkgs and not fid.startswith("widgets."):
                        warnings.append(f"{tid}: akış {fid} arch/flows'ta yok (niyet önce yazılmalı)")
                    if fid in flow_specs and "#" not in f and t.get("kind") != "test" and t.get("status") not in FINISHED:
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


# ── Komut satırı: nightshift plan ... ─────────────────────────────────────────────────────────────
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift plan", description="fazlar ve görevler; okuma: (boş) | tasks | trace | show | preview | check")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("tasks", help="süzülmüş görev listesi, satır başına bir görev")
    s.add_argument("phase", nargs="?")
    s.add_argument("--layer", help="katman adı ya da kodu (F, infra ...)")
    s.add_argument("--kind", choices=KINDS)
    s.add_argument("--status", help="virgüllü: todo,taken,waiting,done ...")
    s.add_argument("--flow")
    s.add_argument("--reqs", action="store_true", help="görev yerine FR listesi: FR başına akış ve akışın görevi (arch/requirements.yaml)")
    s = sub.add_parser("trace", help="özellik -> FR -> akış -> görev ağacı ve FR'ye bağlı kararlar (hesaplanır)")
    s.add_argument("--phase")
    s.add_argument("--open", action="store_true", help="yalnız karşılanmayan FR'ler ve uygulanmayan kararlar")
    s = sub.add_parser("slice", help="feature diliminin görevlerini akışlardan kur (ana oturum)")
    s.add_argument("phase", help="faz (P1 ...)")
    s.add_argument("feature", help="FR'lerin feature alanı")
    s = sub.add_parser("show", help="görev kartı")
    s.add_argument("task")
    s = sub.add_parser("preview", help="onaydan önce fazın planı: iş, karar, akış, veri, modül, durak")
    s.add_argument("phase", nargs="?", help="faz (P1 ...); yoksa etkin faz")
    s.add_argument("--depth", choices=tuple(REVIEWS), help="bu görünüm için derinlik; yazılmazsa plan review")
    s = sub.add_parser("check", help="planı mimariye karşı doğrula")
    s.add_argument("phase", nargs="?")
    s.add_argument("--env", action="store_true", help="ortam kapısını bir kez dene (up, migrate, bütün testler, down); plan denetlenmez")
    sub.add_parser("init", help="plan klasörü ve union birleştirme kuralları (ana oturum)")
    s = sub.add_parser("phase", help="faz aç ya da güncelle (ana oturum)")
    s.add_argument("id")
    s.add_argument("--title")
    s.add_argument("--goal")
    s.add_argument("--clear-exit", action="store_true", help="çıkış akışlarını boşalt (yanlış girilen kimlik ya da düz cümle)")
    s.add_argument("--exit", action="append", help="fazın bitiş akışının kimliği, ör. teams.teams.create (yinelenebilir; düz cümle --goal'a)")
    s.add_argument("--activate", action="store_true")
    s = sub.add_parser("add", help="göreve ekle (ana oturum); kimliği yazar")
    s.add_argument("phase", help="faz (P1 ...) ya da M: bakım şeridi (faz dışı küçük düzeltme; görev tek tek onaylanır)")
    s.add_argument("--kind", choices=KINDS, default="build")
    s.add_argument("--title", required=True)
    s.add_argument("--touch", action="append", default=[], help="katman/paket (yinelenebilir); başka uygulama için uygulama:katman/paket, ör. api:infra/store; kaynak kökü dışında side/<alan>")
    s.add_argument("--flow", action="append", default=[], help="akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--after", action="append", default=[])
    s.add_argument("--decision", help="karar lib'de değilse gerekçe: serviste: <neden>")
    s = sub.add_parser("edit", help="bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştir (ana oturum)")
    s.add_argument("task")
    s.add_argument("--title")
    s.add_argument("--flow", action="append", default=[], help="eklenecek akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--drop-flow", action="append", default=[], help="görevden çıkarılacak akış (yanlış göreve bağlandıysa)")
    s.add_argument("--touch", action="append", default=[], help="eklenecek paket (alt katman işi üst paketten tek satır istiyorsa)")
    s.add_argument("--after", action="append", default=[])
    s.add_argument("--drop-after", action="append", default=[], help="kaldırılacak after bağı (beklenen görev gereksizleşti)")
    s.add_argument("--decision", help="karar lib'de değilse gerekçe: serviste: <neden>; boşaltmak için -")
    s = sub.add_parser("approve", help="önerilen görevi ya da fazın planını onayla (kullanıcının sözüyle)")
    s.add_argument("task", help="görev (P1-F01) ya da faz (P1): faz onayı tüm görevlerini ve riskli olanları kapsar")
    s.add_argument("--why", help="kullanıcının sözü (onayda gerekli)")
    s.add_argument("--scope", action="store_true", help="fazı FR kapsamıyla onayla; akış, veri ve görevler yazılmış olmalı; sonraki kapsam içi görev yeniden onay istemez")
    s.add_argument("--class", dest="cls", action="append", default=[], metavar="ALAN",
                   help="--scope ile: kullanıcının açıkça onayladığı onay isteyen alan, sahiplik tablosundaki adıyla (yinelenebilir)")
    s.add_argument("--preview", action="store_true", help="--scope ile: onaydan önce kullanıcıya gösterilecekleri bas, yazma")
    s = sub.add_parser("assume", help="gece verilen kararı (varsayım) kaydet ya da listele; --settle kullanıcının kararıyla kapatır (ana oturum)")
    s.add_argument("phase")
    s.add_argument("text", nargs="?", help="varsayım: ne seçildi ve neden (yoksa fazın varsayımlarını listeler)")
    s.add_argument("--on", action="append", default=[], help="etkilenen akış ya da görev (yinelenebilir)")
    s.add_argument("--settle", type=int, metavar="N", help="N. varsayımı kullanıcının kararıyla kapat")
    s.add_argument("--why", help="--settle ile: kullanıcının sözü")
    s = sub.add_parser("mode", help="durma biçimi: faz | değişiklik | kesintisiz | taslak (boşsa gösterir; ana oturum, kullanıcının sözüyle)")
    s.add_argument("stop", nargs="?", choices=tuple(STOPS))
    s = sub.add_parser("review", help="inceleme derinliği: hepsi | akış | önemli | doğrudan (boşsa gösterir; ana oturum, kullanıcının sözüyle)")
    s.add_argument("depth", nargs="?", choices=tuple(REVIEWS))
    sub.add_parser("advance", help="biten fazı birleştir, testleri koş, arşivle, sıradaki onaylı fazı etkinleştir (ana oturum)")
    s = sub.add_parser("accept-skip", help="faz çıkışında atlanan bir testi kullanıcının sözüyle kabul et (ana oturum)")
    s.add_argument("phase")
    s.add_argument("test", help="plan advance'in listelediği anahtar (dosya::test ya da dosya: neden)")
    s.add_argument("--why", required=True)
    s = sub.add_parser("backlog", help="birikim: karar bekleyen maddeler, önem ve tekrar sırasıyla (--all: hepsi)")
    s.add_argument("--all", action="store_true")
    s = sub.add_parser("triage", help="birikim maddesine kullanıcının kararı: plan (görevle), defer (sonraki faza), drop (ana oturum)")
    s.add_argument("item", help="B<n>")
    s.add_argument("decision", choices=("plan", "defer", "drop"))
    s.add_argument("--task", help="plan kararında maddeyi karşılayan görev; verilmezse bakım şeridinde (M) düzeltme görevi açılır")
    s.add_argument("--why", required=True)
    s = sub.add_parser("drop", help="görevi düşür")
    s.add_argument("task")
    s.add_argument("--why", required=True)
    return p


def main(c, project, argv: list[str], who: str, arch_root: Path | None = None) -> int:
    a = parser().parse_args(argv)
    pl = Plan(c, project, arch_root)
    if a.cmd == "init":
        return cmd_init(c, pl, who)
    if a.cmd == "backlog":   # birikim planı olmayan projede de tutulur
        items = backlog_due(c, pl, []) + ([it for it in backlog_items(c, pl) if it["status"] in ("planned", "dropped") and not plan_lost(pl, it)]
                                          if a.all else [])
        print("\n".join(backlog_line(it) for it in items) if items else "birikim boş")
        return 0
    if a.cmd == "triage":
        with project.mutex():
            return cmd_triage(c, pl, project, who, a)
    pl.require()
    if a.cmd is None:
        print("\n".join(pl.board()))
        return 0
    if a.cmd == "trace":
        print("\n".join(pl.trace(a.phase, a.open)))
        return 0
    if a.cmd == "tasks" and a.reqs:
        print("\n".join(pl.fr_rows(a.phase)))
        return 0
    if a.cmd == "tasks":
        rows = pl.select(a.phase, a.layer, a.kind, a.status, a.flow)
        print("\n".join(rows) if rows else "görev yok")
        return 0
    if a.cmd == "show":
        print("\n".join(pl.card(a.task)))
        return 0
    if a.cmd == "preview":
        print("\n".join(pl.preview(a.phase, a.depth)))
        return 0
    if a.cmd == "check" and a.env:
        return check_env(c, pl, project)
    if a.cmd == "check":
        errors, warnings = pl.check(a.phase)
        for e in errors:
            print(f"HATA   {e}")
        for w in warnings:
            print(f"uyarı  {w}")
        for pid, ph in pl.live().items():
            if a.phase and pid != a.phase:
                continue
            for tid, t in ph["tasks"].items():
                reason = pl.risky(tid, t) if t.get("status") not in FINISHED else None
                if reason:
                    ap = approval(ph)
                    if tid in (ap.get("tasks") or []) and tid in (ap.get("risky") or []):
                        print(f"onay   {tid}: {reason} — plan onayıyla sormadan kapanır (reviewer yine inceler)")
                    elif pl.in_scope(pid, ph, tid):
                        print(f"onay   {tid}: {reason} — kapsam onayı: sormadan kapanır (reviewer yine inceler)")
                    else:
                        print(f"onay   {tid}: {reason} — onay bekliyor: nightshift plan approve {tid if pid == LANE else pid} (onaysız kapanışta kullanıcıya sorulur)")
            ap = approval(ph)
            dropped = pl.scope_dropped(pid, ph)
            if dropped:
                print(f"onay   {pid}: kapsam onayı düştü: fazın FR satırları ya da kullandığı varlıklar onaydan sonra değişti; "
                      f"kullanıcı yeniden onaylar: {pl.reapprove_hint(pid, ap.get('scope'))}")
            gaps = pl.approval_gaps(pid, ph) if ap else []
            if gaps:
                hint = (f"{pl.reapprove_hint(pid, ap.get('scope'))} ile yeniden onaylat" if dropped or not ap.get("scope")
                        else "nightshift plan approve <görev> ile tek tek onaylat ya da aşağıdaki nedeni düzelt")
                print(f"onay   {pid}: onaydan sonra eklenen görevler onaysız: {', '.join(gaps)} ({hint})")
                if ap.get("scope"):
                    for tid in gaps:   # out_of_scope önbellekli: approval_gaps'in hesabı yeniden kullanılır
                        print(f"       {tid}: kapsam dışı: {pl.out_of_scope(pid, ph, tid)}")
            inside = [tid for tid, t in ph["tasks"].items() if t.get("status") not in FINISHED and pl.in_scope(pid, ph, tid)]
            if inside:
                print(f"onay   {pid}: kapsam onayı: {', '.join(inside)} (onaydan sonra eklendi, yeniden onay istemez)")
            filled = [tid for tid, t in ph["tasks"].items() if t.get("status") not in FINISHED and pl.completes(pid, ph, tid, t)]
            if filled:
                print(f"onay   {pid}: faz içi tamamlama: {', '.join(filled)} (bayraktan doğdu, fazın onaylı paketine dokunuyor; plan onayıyla kapsanır)")
        print(f"plan check: {len(errors)} hata, {len(warnings)} uyarı")
        return 1 if errors else 0
    with project.mutex():
        if a.cmd == "slice":
            print("\n".join(pl.slice_feature(a.phase, a.feature)))
            return 0
        if a.cmd == "phase":
            if a.id == LANE:
                raise c.Refuse("M bakım şeridi, faz değil: ilk görevle kendiliğinden açılır (nightshift plan add M ...)", 2)
            if not PHASE.match(a.id):
                raise c.Refuse(f"geçersiz faz kimliği: {a.id} (P1, P2 ...)", 2)
            index = pl.index()
            row = index.get(a.id)
            if row and row.get("archive"):
                raise c.Refuse(f"{a.id} arşivde")
            ph = pl.load(a.id) if row else {"title": "", "goal": "", "exit": [], "status": "planned", "tasks": {}}
            if not row and not a.title:
                raise c.Refuse("yeni faz --title ister", 2)
            ph["title"] = a.title or ph.get("title")
            ph["goal"] = a.goal if a.goal is not None else ph.get("goal")
            if a.clear_exit:
                ph["exit"] = []
            if a.exit:
                rfile, rbad = c.layout_module().requirements().FILE, pl.reqs()[2]
                if rbad:
                    raise c.Refuse(f"{rfile} okunamadı ({rbad}): önce düzelt", 2)
                if pl.fr_cover(a.id)[0]:
                    raise c.Refuse(f"{a.id} fazının FR'si var ({rfile}): çıkış akışları elle yazılmaz, FR'leri satisfies eden "
                                   "akışlardan türer (akışa satisfies: [FR-…] yaz)", 2)
                bad = [x for x in a.exit if not re.fullmatch(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+(#[a-z][a-z0-9_-]*)?", x)]
                if bad:
                    raise c.Refuse(f"--exit akış kimliği alır (<feature>.<kavram>.<akış>, ör. teams.teams.create): {bad[0]!r}. "
                                   "Düz cümleyle çıkış ölçütü --goal'a yazılır; akış dosyası yazılınca kimliği --exit ile ekle", 2)
                ph["exit"] = list(dict.fromkeys([*(ph.get("exit") or []), *a.exit]))
            if a.activate:
                open_ = [p for p, r in index.items() if p not in (a.id, LANE) and not r.get("archive") and r.get("status") != "planned"]
                if open_:
                    raise c.Refuse(f"{', '.join(open_)} arşivlenmedi; faz sırayla ilerler: çıkış ölçütünü doğrula, dalları birleştir, "
                                   f"nightshift archive çalıştır (vazgeçilen fazın görevlerini önce nightshift plan drop ile düşür)")
                ph["status"] = "active"
            index[a.id] = {"title": ph["title"], "status": ph["status"]}
            pl.write_index(index)
            pl.save(a.id, ph)
            project.event(who, a.id, "plan", why=f"faz {ph['status']}: {ph['title']}")
            print(f"{a.id} {ph['status']}: {ph['title']}")
            return 0
        if a.cmd == "add":
            tid = pl.add(a.phase, a.kind, a.title, a.touch, a.flow, a.after, extra={"decision": a.decision} if a.decision else None)
            project.event(who, tid, "plan", why=f"görev eklendi: {a.title}")
            print(pl.task_line(tid, pl.find(tid)[2]))
            return 0
        if a.cmd == "edit":
            notes = pl.edit(a.task, a.title, a.flow, a.after, a.touch, a.drop_flow, a.drop_after)
            if a.decision == "-":
                pl.set_task(a.task, decision=None)
            elif a.decision:
                pl.set_task(a.task, decision=a.decision)
            what = [*(f"+akış {f}" for f in a.flow), *(f"-akış {f}" for f in a.drop_flow), *(f"+paket {x}" for x in a.touch),
                    *(f"+after {x}" for x in a.after), *(f"-after {x}" for x in a.drop_after)]
            project.event(who, a.task, "plan", why="görev düzenlendi" + (f": {', '.join(what)}" if what else ""))
            print(pl.task_line(a.task, pl.find(a.task)[2]))
            for n in notes:
                print(f"  not: {n}")
            return 0
        if a.cmd == "approve" and a.task == LANE:
            raise c.Refuse("bakım şeridinin plan onayı yok: görevleri tek tek onaylanır (nightshift plan approve M-..)", 2)
        if a.cmd == "approve" and (a.cls or a.preview) and not a.scope:
            raise c.Refuse("--class ve --preview yalnız --scope ile", 2)
        if a.cmd == "approve" and a.scope and not PHASE.match(a.task):
            raise c.Refuse("--scope yalnız faz için (P<n>)", 2)
        if a.cmd == "approve" and a.preview:   # onaydan önce kullanıcıya gösterilir; kayıt yazmaz
            pl.scope_refusal(a.task, a.cls)
            print("\n".join(pl.scope_preview(a.task)))
            return 0
        if a.cmd == "approve" and not a.why:
            raise c.Refuse("--why gerekli: kullanıcının sözü", 2)
        if a.cmd == "approve" and PHASE.match(a.task):
            before = approval(pl.load(a.task)).get("scope")
            ph, risky, warnings = pl.approve_phase(a.task, a.why, who, a.cls if a.scope else None)
            sc = ph["approved"].get("scope")
            project.event(who, a.task, "plan", why=f"{'kapsam' if sc else 'plan'} onaylandı: {a.why}",
                          data={"kind": "plan_approved", "tasks": ph["approved"]["tasks"], **({"scope": sc} if sc else {})})
            if sc:
                frs = pl.fr_cover(a.task)[0]
                live = [tid for tid, t in ph["tasks"].items() if t.get("status") not in FINISHED]
                inside = sum(pl.in_scope(a.task, ph, tid) for tid in live)
                print(f"{a.task} kapsamı onaylandı: {len(frs)} FR ({', '.join(frs)}), commit {sc['commit'][:8]}, "
                      f"{len(live)} açık görev ({inside} kapsam içi, {len(live) - inside} kapsam dışı)")
                for name, risk in pl.approval_areas().items():   # her onay isteyen alan ayrı satır: kullanıcı neyi onayladığını görsün
                    print(f"  alan {name} ({risk}): " + ("onaylandı, hazırlıkta eklenen görev sormadan kapanır" if name in sc["classes"]
                                                        else "onaylanmadı, bu alana dokunan eklenen görev yeniden onay ister"))
            else:
                print(f"{a.task} planı onaylandı: {len(ph['approved']['tasks'])} görev")
                if before:
                    print(f"  not: kapsam onayı kalktı (yeniden: {pl.reapprove_hint(a.task, before)})")
            for r in risky:
                print(f"  onaylı riskli görev {r}")
            for w in warnings:   # onayı engellemez ama kullanıcı görmeden geçmesin
                print(f"  uyarı {w}")
            if TASK.match(a.task) is None:   # faz onayı: gece ne zaman durulacağı da kullanıcının sözüdür
                print(f"  durma biçimi {pl.stop()}: {STOPS[pl.stop()]}; kullanıcı \"her fazda dur\", \"hiç durma\" "
                      f"ya da \"soru sorma, önerinle yürü\" dediyse şimdi: nightshift plan mode faz|kesintisiz|taslak")
            return 0
        if a.cmd == "advance":
            return cmd_advance(c, pl, project, who)
        if a.cmd == "assume":
            return cmd_assume(c, pl, a, who)
        if a.cmd == "mode":
            if a.stop:
                pl.write_index(pl.index(), a.stop)
                project.event(who, "plan", "plan", why=f"durma biçimi: {a.stop}")
            stop = a.stop or pl.stop()
            print(f"durma biçimi: {stop}: {STOPS[stop]}")
            return 0
        if a.cmd == "review":
            if a.depth:
                pl.write_index(pl.index(), review=a.depth)
                project.event(who, "plan", "plan", why=f"inceleme derinliği: {a.depth}")
            depth = a.depth or pl.review()
            print(f"inceleme: {depth}: {REVIEWS[depth]}")
            return 0
        if a.cmd == "accept-skip":
            row = pl.index().get(a.phase)
            if not PHASE.match(a.phase) or not row or row.get("archive"):
                raise c.Refuse(f"{a.phase} arşivlenmemiş bir faz değil")
            ph = pl.load(a.phase)
            ph["accepted_skips"] = [x for x in (ph.get("accepted_skips") or []) if isinstance(x, dict) and x.get("test") != a.test]
            ph["accepted_skips"].append({"test": a.test, "why": a.why})
            pl.save(a.phase, ph)
            project.event(who, a.phase, "plan", why=f"atlanan test kabul edildi: {a.test}: {a.why}")
            print(f"{a.phase}: atlanan test kabul edildi: {a.test}")
            return 0
        if a.cmd == "approve":
            pid, ph, t = pl.find(a.task)
            ap = approval(ph)
            late = bool(ap) and a.task not in ap["tasks"] and t.get("status") not in FINISHED
            if t.get("status") != "proposed" and not late:
                raise c.Refuse(f"{a.task} önerilmiş değil ve onay bekleyen geç eklenmiş görev değil (durum {t.get('status')})")
            if t.get("status") == "proposed":
                pl.set_task(a.task, status="todo")
                pid, ph, _ = pl.find(a.task)
                ap = approval(ph)
            if ap and a.task not in ap["tasks"]:   # onaylı plana kullanıcının sözüyle eklenen görev (riskliler listesine girmez)
                ap["tasks"] = sorted([*ap["tasks"], a.task])
                pl.save(pid, ph)
            project.event(who, a.task, "plan", why=f"onaylandı: {a.why}")
            print(f"{a.task} todo")
            reason = pl.risky(a.task, pl.find(a.task)[2])
            if reason:   # faz onayından sonra eklenen riskli görev: plan onayı kapanıştaki insan onayının yerine geçmez
                print(f"  not: {reason}; bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)")
            return 0
        if a.cmd == "drop":
            _, _, t = pl.find(a.task)
            if t.get("status") in HELD:
                raise c.Refuse(f"{a.task} üzerinde iş var ({t.get('work')}); önce işi kapat ya da iptal et")
            waiting = [uid for ph in pl.live().values() for uid, u in ph["tasks"].items()
                       if a.task in (u.get("after") or []) and u.get("status") not in FINISHED]
            if waiting:
                raise c.Refuse(f"{a.task} düşürülemez: {', '.join(waiting)} onu bekliyor (after); önce onları düşür ya da after'ı kaldır: "
                           + "; ".join(f"nightshift plan edit {w} --drop-after {a.task}" for w in waiting))
            pl.set_task(a.task, status="dropped", note=a.why)
            project.event(who, a.task, "plan", why=f"düşürüldü: {a.why}")
            pl.sync()
            print(f"{a.task} dropped")
            return 0
    return 2


def cmd_triage(c, pl: Plan, project, who: str, a) -> int:
    items = backlog_items(c, pl)
    it = next((x for x in items if x["id"] == a.item), None)
    if it is None:
        raise c.Refuse(f"birikimde {a.item} yok (nightshift plan backlog --all)")
    prior = it.pop("task", None)
    it.pop("deferred", None)
    if a.decision == "plan":
        pl.require()
        if not a.task and prior and str(prior).startswith(LANE + "-") and pl.status_of(prior) not in FINISHED | {None}:
            a.task = prior   # aynı karar yinelendi: şeritteki görev yeniden açılmaz
        if not a.task:   # varsayılan: bakım şeridinde düzeltme görevi; triyaj kullanıcının kararıdır, görev onaylı açılır
            target = str(it.get("target") or "")
            touch = target if "/" in target else f"features/{flow_id(target).split('.')[0]}" if "." in target else ""
            if not touch:
                raise c.Refuse(f"{a.item} hedefi paket değil ({target or '?'}): görevi elle aç (nightshift plan add <faz|M> ...), sonra --task", 2)
            a.task = pl.add(LANE, "fix", str(it.get("title") or it.get("topic") or a.item), [touch], [], [], frm=a.item, status="todo")
            project.event(who, a.task, "plan", why=f"bakım görevi ({a.item}): {a.why}")
            print(pl.task_line(a.task, pl.find(a.task)[2]))
        pid, _, t = pl.find(a.task)
        if t.get("status") in FINISHED or pl.index()[pid].get("archive"):
            raise c.Refuse(f"{a.task} {t.get('status')}: madde ancak yapılacak göreve bağlanır (nightshift plan add)")
        it["task"] = a.task
        it["status"] = "planned"
    elif a.decision == "defer":
        now = current_phases(pl)
        it["deferred"] = now[0] if now else "-"
        it["status"] = "deferred"
    else:
        it["status"] = "dropped"
    it["why"] = a.why
    backlog_save(pl, c, items)
    project.event(who, a.item, "plan", why=f"birikim {a.decision}: {a.why}")
    print(backlog_line(it))
    return 0


SKIP_LINES = (   # atlanan testin adı: pytest -rs, unittest -v, düz "skip <kimlik> (neden)" koşucuları
    (re.compile(r"^SKIPPED \[(\d+)\] (.+?):\d+: (.*)$"), lambda m: f"{m.group(2)}: {m.group(3).strip()}"),
    (re.compile(r"^(\w+) \((.+?)\)(?: \S+)? \.\.\. skipped"), lambda m: m.group(2) if m.group(2).endswith("." + m.group(1)) else f"{m.group(2)}.{m.group(1)}"),
    (re.compile(r"^skip(?:ped)?:? (\S+::\S+)"), lambda m: m.group(1)),
)


def skipped_tests(output: str) -> tuple[int, list[str]]:
    """Test çıktısından atlanan sayısı ve adları. Ad okunamazsa sayı yine sayılır (anahtar '?')."""
    names, covered = [], 0   # covered: okunan satırların kapsadığı atlama sayısı (pytest [n] satırı n atlamadır)
    prev = ""
    for line in output.splitlines():
        head = re.match(r"^(\w+) \(([\w.]+)\)$", prev.strip())   # unittest -v docstring'li test: ad bir satırda, sonuç sonrakinde
        prev = line
        if head and re.search(r" \.\.\. skipped\b", line):
            names.append(head.group(2) if head.group(2).endswith("." + head.group(1)) else f"{head.group(2)}.{head.group(1)}")
            covered += 1
            continue
        for i, (pat, key) in enumerate(SKIP_LINES):
            m = pat.match(line.strip())
            if m:
                names.append(key(m))
                covered += int(m.group(1)) if i == 0 else 1
                break
    counts = [int(n) for n in re.findall(r"\b(\d+) skipped\b", output)] + [int(n) for n in re.findall(r"\bskipped=(\d+)", output)]
    count = max([covered, *counts])
    names = list(dict.fromkeys(names))
    if count > covered:   # adı okunamayan atlama da kabul ister; okunanlar kabul edilince sessizce geçmez
        names.append("?")
    return count, names


def exit_command(c, run: str, root: str) -> str:
    """Faz çıkış komutu: tests.run kabukta olduğu gibi koşar ({ids} test kökü). Rapor seçenekleri düşer; pytest'e -rs
    (atlananların adı ve nedeni) pytest sözcüğünün hemen arkasına eklenir, boru ya da && sonrasına değil."""
    line = c.gate_line(run, root)   # görev kapısıyla aynı yerleştirme ve ayıklama
    if not re.search(r"(?:^|\s)-r\w", line):
        line = re.sub(r"(?:^|(?<=[\s/]))pytest(?=\s|$)", "pytest -rs", line, count=1)   # komut olarak pytest (pytest-env klasörü değil)
    return line


GATE_MISSING = ("ortam kapısı tanımlı değil (architecture.yaml tests.env): faz çıkış testleri servisler kalkmadan koşar; veritabanı "
                "isteyen testler atlanır ya da sahte veritabanıyla geçer, göçler hiç koşmaz")


ENV_EXEMPT = "test-env:none"
GATE_FIX_HINT = ("önerilen: yazacak görevi ekle (nightshift plan add <faz> --kind arch --touch side/deploy --title "
                 "\"Faz çıkışı ortam kapısı (tests.env)\" --after <dağıtım görevi>) ve kullanıcıya gösterip onayı yeniden iste; "
                 "ya da tests.env'i yaz ve dene (nightshift plan check --env); ortamsız çalışma yalnız kullanıcının kararıyla "
                 f"(arch/decisions.yaml subject: {ENV_EXEMPT})")


def gate_missing(cfg, root: Path | None = None) -> bool:
    """Servisleri olan (dağıtım betiği ya da veritabanı paketi) ama ortam kapısı tanımlamamış proje."""
    services = any((d / "deploy/scripts/dev/start-services.sh").exists() for d in {cfg.project, root or cfg.project}) \
        or (cfg.src / "infra/database").exists()
    return not (cfg.manifest.get("tests") or {}).get("env") and services


def lock_missing(cfg) -> str | None:
    """`uv run` kilit dosyası commit'te yoksa her worktree'de onu yazar: tester ağacı kirli bulur, her iş durur."""
    m = re.match(r"\s*(?:env\s+)?(?:\w+=\S*\s+)*uv run\b(?:.*?--project[= ](\S+))?",
                 str((cfg.manifest.get("tests") or {}).get("run") or ""))
    if not m:
        return None
    proj = (m.group(1) or "").removeprefix("./").rstrip("/")
    lock = f"{proj}/uv.lock" if proj else "uv.lock"
    git = lambda *args: subprocess.run(["git", *args], cwd=cfg.project, capture_output=True).returncode == 0
    if git("cat-file", "-e", f"HEAD:{lock}") or git("check-ignore", "-q", lock):   # yok sayılan kilit ağacı kirletmez
        return None
    where = f" --project {proj}" if proj else ""
    return (f"kilit dosyası commit'te yok: {lock} (test kapısı `uv run` onu her worktree'de yazar, tester ağacı kirli bulur ve "
            f"her iş durur): `uv lock{where}`, sonra commit'le")


def gate_step(c, project, name: str, line: str, seconds: float) -> tuple[int | None, str]:
    """Ortam kapısı adımı: çıktı boruya değil dosyaya gider (arka plana bırakılan servis boruyu tutup kapıyı kilitlemesin)."""
    log = project.locks / f"env-gate-{name}.log"   # git dışı (çıktıda adres ya da parola olabilir)
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"ortam kapısı ({name}): {line}", flush=True)
    import shlex
    rc, _ = c.run_limited(f"(\n{line}\n) > {shlex.quote(str(log))} 2>&1", project.root, seconds)   # satır sonu: komuttaki # yorumu kapatır
    tail = "\n  ".join([ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()][-15:]) if log.exists() else ""
    return rc, tail


def env_down(c, pl: Plan, project) -> None:
    """tests.env down adımı. Kapı ortamı açık bırakmaz; başarısız kapanış uyarıdır."""
    _, cfg, _ = pl.std()
    env = ((cfg.manifest.get("tests") or {}).get("env") if cfg else None) or {}
    if not env.get("down"):
        return
    limit = float(project.setting("gate_timeout_minutes"))
    drc, dtail = gate_step(c, project, "down", c.in_app(pl.prefix, env["down"]), limit * 60)
    if drc != 0:
        print("uyarı: ortam kapısı (down) " + ("süre sınırını aştı" if drc is None else f"başarısız (çıkış {drc})")
              + "; servisler açık kalmış olabilir" + (f":\n  {dtail}" if dtail else ""), flush=True)


def run_suite(c, pl: Plan, project, label: str, stake: str, shutdown: bool = True) -> tuple[int, str, str] | str:
    """Bütün test takımını ana dalda bir kez koşar: (çıkış, çıktı, sınır) ya da tests.run yoksa açıklama. tests.env varsa
    önce ortamı kaldırır ve göçleri koşar, testleri env.run ile (servis adresleriyle) koşar, en sonda her durumda ortamı
    kapatır. Bildirim, ortam ya da süre sorunu ret olur (label: koşunun adı, stake: reddin sonu); kalan testler çıkış kodudur."""
    import signal
    _, cfg, _ = pl.std()
    bad = pl.manifest_error()
    if bad:   # bozuk bildirim testsiz geçiş olmaz
        raise c.Refuse(f"{label} koşulamadı, {stake}: {bad}", c.EXIT_LIMIT)
    tests = (cfg.manifest.get("tests") or {}) if cfg else {}
    if not tests.get("run"):
        return f"{label} koşulmadı: architecture.yaml tests.run tanımlı değil"
    root = c.tests_root(cfg.manifest)   # kapıdaki gibi göreli (uygulamada uygulama klasörüne göre)
    env = tests.get("env") or {}
    line = c.in_app(pl.prefix, exit_command(c, str(env.get("run") or tests["run"]), str(root)))
    limit = float(project.setting("gate_timeout_minutes"))
    if pl.env_gate_missing():   # onaydan sonra yazılan veritabanı paketi: koşu sürer, uyarı görünür
        print(f"uyarı: {GATE_MISSING}", flush=True)

    def stop(signum, _frame):   # SIGTERM/SIGHUP (ör. çağıranın süre aşımı): KeyboardInterrupt gibi; adım öldürülür, down koşar
        raise KeyboardInterrupt(f"sinyal {signum}")
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)} if env else {}
    try:
        for step in ("up", "migrate"):   # ortam kapısı: sistem gerçekten kalkar, göçler ileri ve geri koşar
            if env.get(step):
                rc, tail = gate_step(c, project, step, c.in_app(pl.prefix, env[step]), limit * 60)
                if rc != 0:
                    raise c.Refuse(f"ortam kapısı ({step}) " + ("süre sınırını aştı" if rc is None else f"başarısız (çıkış {rc})")
                                   + f"; {stake}:\n  {tail}", c.EXIT_LIMIT)
        print(f"{label}: {line}", flush=True)
        rc, out = c.run_limited(line, project.root, limit * 60, capture=True)
    finally:
        try:
            if shutdown and env.get("down"):   # mutasyon önce koşacaksa çağıran kapatır
                env_down(c, pl, project)
        finally:
            for s, h in old.items():
                signal.signal(s, h)
    if rc is None:
        raise c.Refuse(f"{label} süre sınırını aştı ({limit:g} dk); {stake}", c.EXIT_LIMIT)
    return rc, out, line


def check_env(c, pl: Plan, project) -> int:
    """Ortam kapısını faz çıkışı olmadan bir kez koşar: kurulumda tests.env'in gerçekten çalıştığı görülür."""
    _, cfg, _ = pl.std()
    if cfg is None or not (cfg.manifest.get("tests") or {}).get("env"):
        raise c.Refuse("tests.env tanımlı değil (architecture.yaml): up, migrate, run, down yaz, sonra yeniden dene", c.EXIT_LIMIT)
    res = run_suite(c, pl, project, "ortam kapısı denemesi", "ortam kapısı çalışmıyor")
    if isinstance(res, str):
        raise c.Refuse(res, c.EXIT_LIMIT)
    rc, out, _ = res
    env = cfg.manifest["tests"]["env"]
    done = ", ".join({"up": "ortam kalktı", "migrate": "göçler koştu"}[k] for k in ("up", "migrate") if env.get(k)) or "ortam adımı yok"
    tail = "\n  ".join([ln for ln in out.splitlines() if ln.strip()][-15:])
    if rc != 0:
        print(f"{done}; testler kalıyor (çıkış {rc}):\n  {tail}")
        return 1
    count, _ = skipped_tests(out)
    print(f"ortam kapısı çalışıyor: {done}, testler geçti"
          + (f" ({count} atlanan test: ortam eksik olabilir, nedenine bak)" if count else ", atlanan yok"))
    return 0


def phase_docs(c, project, ph: dict) -> list[str]:
    """Fazın değiştirdiği sözleşmeyi kaynak gösteren, aynı aralıkta değişmeyen belgeler. close notu ayrıca durur."""
    bases = [r["base"] for r in project.records() if r.get("task") in ph.get("tasks", {}) and r.get("base")]
    rc, start = c.git(["merge-base", "--octopus", *bases], project.root) if bases else (1, "")
    if rc != 0 or not start:
        return []
    changed = c.git(["diff", "--name-only", "--relative", start], project.root)[1].split()
    return c.docs_to_review(project.root, changed)


def mutation_lines(c, pl: Plan, project, pid: str, ph: dict, hold: bool) -> list[str]:
    """Faz kapanışının mutasyon satırları. Ortam hâlâ ayaktayken (hold) koşu düşerse faz kapanmaz."""
    try:
        return phase_mutation(c, pl, project, pid, ph)
    except Exception as exc:  # noqa: BLE001 — mutasyon aracı düşerse fazın kapanışı buna bağlıdır
        text = " ".join(str(exc).split())[:200]
        if hold:
            raise c.Refuse(f"faz kapanışında mutasyon koşmadı; faz arşivlenmedi: {text}", c.EXIT_LIMIT)
        return [f"mutasyon koşmadı: {text}"]


def exit_tests(c, pl: Plan, project, exiting: list[str], shutdown: bool = True) -> str | None:
    """Faz çıkışı: bütün test takımı ana dalda bir kez. Kalan test ya da kabul edilmemiş atlanan test hatadır (atlanan
    test, ortamı olmadığı için hiç koşmamış testtir). tests.run yoksa koşmaz."""
    res = run_suite(c, pl, project, "faz çıkış testleri", "faz arşivlenmedi", shutdown=shutdown)
    if isinstance(res, str):
        return res
    rc, out, _ = res
    if rc != 0:
        tail = "\n  ".join([ln for ln in out.splitlines() if ln.strip()][-15:])
        raise c.Refuse(f"faz çıkışında testler kalıyor (çıkış {rc}); faz arşivlenmedi:\n  {tail}", c.EXIT_LIMIT)
    count, names = skipped_tests(out)
    accepted = {x.get("test") for pid in exiting for x in (pl.load(pid).get("accepted_skips") or []) if isinstance(x, dict)}
    open_ = [n for n in names if n not in accepted]
    if open_:
        pid = exiting[0] if exiting else "<faz>"
        raise c.Refuse(f"faz çıkışında {count} atlanan test var, {len(open_)} anahtar kabul edilmedi; faz arşivlenmedi. "
                       "Atlanan test hiç koşmamış testtir: ortamı kur ve yeniden koş, ya da kullanıcıya göster; kabul ederse "
                       f"nightshift plan accept-skip {pid} \"<anahtar>\" --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(open_), c.EXIT_LIMIT)
    return f"faz çıkış testleri geçti ({count} atlanan, hepsi kabul edildi)" if count else "faz çıkış testleri geçti, atlanan yok"


GATE_FIX = ("düzelt: satırda çare varsa uygula, düzeltme görevi ekle (nightshift plan add {pid} --kind fix …) ya da planı değiştir "
            "(FR'nin phase'i, data.yaml kararla; FR'nin taşındığı kapsam onaylı faz yeniden kapsam onayı ister); değişiklikten sonra kapı yeniden koşar (nightshift plan advance; elle yürütülen "
            "fazda nightshift archive). Değişiklik olmadan aynı farkı bulur: dur, kullanıcıya sor")


def gap_text(gaps: list) -> str:
    return "; ".join(map(str, gaps[:3])) + (f" (+{len(gaps) - 3})" if len(gaps) > 3 else "")


def flow_gaps(c, arch: Path, flows: list[str]) -> list[str]:
    """Akışların verify eksikleri (ana dalda, testler koşulmadan: testler faz çıkışında bütün takımla koştu). `arch`: mimari klasörü."""
    proc = subprocess.run([sys.executable, str(Path(c.__file__).resolve()), "layout", "verify", *flows, "--json"],
                          cwd=arch, capture_output=True, text=True)
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise c.Refuse(f"faz kapısı koşulamadı (layout verify): {(proc.stderr or proc.stdout).strip()[-200:]}; faz arşivlenmedi", c.EXIT_LIMIT)
    return [f"{r['flow']}: {row['check']} {row['detail']}" for r in report if r.get("ok") is False
            for row in r.get("rows") or [] if row.get("ok") is False]


def tier_gates(c, pl: Plan, project, who: str) -> None:
    """Bekleyen katman kapılarını koşar (bütün takım ana dalda bir kez) ve sonucu fazın tier_gates alanına yazar. Yalnız kalan
    testler commit'e bağlanır (düzeltme birleşince commit değişir, kapı yeniden koşar); ortam, süre ya da bildirim sorunu
    commit'iyle hata olarak yazılır; yeni commit'te ya da GATE_RETRY dolunca yeniden denenir. Çıktı stderr'e gider (next --json bozulmasın). Aynı anda tek kapı koşar."""
    import contextlib
    head = c.git(["rev-parse", "HEAD"], project.root)[1].strip()
    pending = set()
    for pid, ph in pl.live().items():
        for tid, t in ph["tasks"].items():
            if ph.get("status") != "active" or not pl.startable(pid, ph, tid, t):
                continue
            below = pl.below(pid, ph, tid, t)
            key = pl.tier_gate_key(ph, t, below)
            rec = ((ph.get("tier_gates") or {}).get(key) or {}) if key else {}
            if not key or rec.get("ok"):
                continue
            # bozuk ortam her çağrıyı tutmasın: koşulamayan kapı yeni commit'te (ör. ortam düzeltmesi) ya da GATE_RETRY sonra
            if rec.get("commit") != head or (rec.get("error") and time.time() - float(rec.get("at") or 0) >= GATE_RETRY):
                pending.add((pid, key))
    if not pending:
        return
    lock = project.locks / "tier-gate.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    limit = float(project.setting("gate_timeout_minutes")) * 60
    if lock.exists() and time.time() - lock.stat().st_mtime > limit + 300:
        lock.unlink(missing_ok=True)   # çöken koşunun kilidi
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return   # başka çağrı koşuyor: görevler beklemede kalır
    os.close(fd)
    rec = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            print(f"katman kapısı ({', '.join(f'{p} katman {k}' for p, k in sorted(pending))}): ana dalda bütün testler", flush=True)
            try:
                res = run_suite(c, pl, project, "katman kapısı testleri", "üst katman başlamaz")
            except c.Refuse as exc:   # ortam, süre ya da bildirim: commit'iyle hata kaydı, bekleme nedeni olur
                print(str(exc), flush=True)
                lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()] or ["?"]
                why = lines[0].removesuffix(":") + (f": {lines[-1]}" if len(lines) > 1 else "")   # asıl hata son satırda
                rec = {"error": why[:200], "at": int(time.time()), "commit": head}
                return
            if isinstance(res, str):
                return
            rc, out, _ = res
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            rec = {"commit": head, "ok": rc == 0}
            if rc:
                rec["tail"] = " | ".join(lines[-3:])[:300] or f"çıkış {rc}"
            print("katman kapısı geçti" if rc == 0 else f"katman kapısında testler kalıyor (çıkış {rc}):\n  " + "\n  ".join(lines[-15:]), flush=True)
    finally:
        lock.unlink(missing_ok=True)
        if rec:
            with project.mutex():
                for pid, key in pending:
                    ph = pl.load(pid)
                    ph.setdefault("tier_gates", {})[key] = rec
                    pl.save(pid, ph)
                    project.event(who, pid, "plan", why=f"katman kapısı {key}: " + ("koşulamadı" if rec.get("error") else
                                                                                   "geçti" if rec["ok"] else "kaldı"))


def phase_mutation(c, pl: Plan, project, pid: str, ph: dict) -> list[str]:
    """Faz kapanışında etkinlik: fazın değiştirdiği, risk sınıfı onay isteyen alanlardaki fonksiyonlara mutasyon
    (layout mutate). Bilgidir, kapıyı tutmaz; yaşayan mutasyon sabah raporunda sorulur."""
    limit = int(project.setting("mutation_limit"))
    lay, std, _ = pl.std()
    if limit <= 0 or std is None or std.ts or not (std.manifest.get("tests") or {}).get("run"):
        return []
    cfg = lay.load(lay.plan_root(project.root))   # ana dal (advance iş worktree'sinden çağrılsa da)
    bases = [r["base"] for r in project.records() if r.get("task") in ph["tasks"] and r.get("base")]
    rc, start = c.git(["merge-base", "--octopus", *bases], cfg.project) if bases else (1, "")
    if rc != 0 or not start:
        return []
    src = cfg.src.relative_to(cfg.project).as_posix()
    areas = project.ownership().get("areas") or {}
    risky = lambda f: any(c.requires_for(project, areas[n].get("risk"))["approval"]
                          for n in c.path_areas(areas, (cfg.project / f).relative_to(project.root).as_posix()))
    files = [f for f in c.git(["diff", "--name-only", "--relative", start, "--", src], cfg.project)[1].split()
             if f.endswith(".py") and (cfg.project / f).is_file() and risky(f)]
    if not files:
        return []
    minutes = min(10.0, float(project.setting("gate_timeout_minutes")))
    return lay.mutate_lines(lay.mutate(cfg.project, files, since=start, limit=limit, minutes=minutes))


def close_gate(c, pl: Plan, project, exiting: list[str], who: str) -> None:
    """Faz kapısı (birleştirme ve çıkış testlerinden sonra, ana dalda): fazın veri kıyasında açık fark yok
    (layout data-diff --phase) ve fazın FR'lerini karşılayan akışlar verify'da tam. Düşen faz active'e döner ve açık
    farkları gate'e yazılır (plan add düzeltme görevini kabul eder, nightshift next söyler); geçen faz done olur ve
    kapanış kaydını (closing) alır. Testler burada bütün takımla koşar: FR akışlarının testleri oradadır."""
    dirty = [ln for ln in c.git(["status", "--porcelain", "--", ".", ":!.claude"], project.root)[1].splitlines()
             if ln.strip()]   # testlerden önce: testlerin bıraktığı dosyalar sayılmaz; kapı bu hâli sınar
    lay, cfg, _ = pl.std()
    env = ((cfg.manifest.get("tests") or {}).get("env") if cfg else None) or {}
    hold = bool(env.get("down"))
    try:
        tests = exit_tests(c, pl, project, exiting, shutdown=not hold)
        if tests:
            print(tests, flush=True)
        index, failed = pl.index(), []
        _mark_phases(c, pl, project, exiting, who, lay, cfg, dirty, hold, tests, index, failed)
    finally:
        if hold:
            env_down(c, pl, project)


def _mark_phases(c, pl, project, exiting, who, lay, cfg, dirty, hold, tests, index, failed) -> None:
    for pid in exiting:
        ph = pl.load(pid)
        if cfg is None or cfg.ts:
            data = ["veri kıyası koşmadı: " + ("frontend projesi" if cfg else "mimari bildirimi yok")]
        else:   # ana dalda (advance iş worktree'sinden çağrılsa da)
            data = [ln.strip() for ln in lay.data_diff(pl.main_arch, pid)[0]]
        gaps = [f"veri: {ln.removeprefix('hata: ')}" for ln in data if ln.startswith("hata:")]
        gaps += [f"gereksinim: {m}" for _, _, m in lay.requirement_problems(pl.main_arch, cfg)[0]
                 if not pl.later_only(m, pid)] if cfg is not None and not cfg.ts else []
        bare = pl.fr_cover(pid)[2]   # faz bittikten sonra eklenen akışsız FR kapıdan geçmez
        gaps += [f"akış: akışı olmayan FR: {', '.join(bare)}"] if bare else []
        flows = pl.exits(pid, ph)   # FR'li fazda FR'leri karşılayan akışlar, FR'sizde elle yazılan çıkış
        gaps += [f"akış: {g}" for g in flow_gaps(c, pl.main_arch, flows)] if flows else []
        frs = pl.fr_cover(pid)[0]
        if gaps:
            ph.update(status="active", gate={"at": c.stamp(), "open": gaps, "mark": pl.gate_mark(ph),
                                             "frs": sorted(set(frs) | set((ph.get("gate") or {}).get("frs") or []))})
            failed.append(pid)
            project.event(who, pid, "plan", why=f"faz kapısında açık fark: {gap_text(gaps)}")
        else:   # kapıdan döndükten sonra başka faza taşınan FR'ler kapanışta görünür
            moved = sorted(set((ph.pop("gate", None) or {}).get("frs") or []) - set(frs))
            cards = [p for p in pl.new_cards(pid) if not pl.approved(p)]
            try:   # örneklem bilgidir, kapıyı tutmaz
                sample = pl.evidence_sample(pid, ph)
            except Exception as exc:   # noqa: BLE001
                sample = [f"örneklem çıkarılamadı: {' '.join(str(exc).split())[:200]}"]
            mutation = mutation_lines(c, pl, project, pid, ph, hold)
            docs = phase_docs(c, project, ph)
            head = c.git(["rev-parse", "HEAD"], project.root)[1].strip()
            ph.update(status="done", closing={"at": c.stamp(), "data": data, "tests": tests or "-", **({"moved": moved} if moved else {}),
                                              **({"cards": cards} if cards else {}), **({"evidence": sample} if sample else {}),
                                              **({"mutation": mutation} if mutation else {}),
                                              **({"docs": docs} if docs else {}),
                                              **({"commit": head} if head else {}),
                                              **({"dirty": len(dirty)} if dirty else {})})   # kapı çalışma ağacını sınadı
        index[pid] = {**index[pid], "status": ph["status"]}
        pl.save(pid, ph)
    pl.write_index(index)
    if failed:
        lines = [f"  {pid}: {g}" for pid in failed for g in pl.load(pid)["gate"]["open"]]
        raise c.Refuse(f"faz kapısında açık fark; {', '.join(failed)} arşivlenmedi, active'e döndü:\n" + "\n".join(lines)
                       + "\n" + GATE_FIX.format(pid=failed[0]), c.EXIT_LIMIT)


def cmd_advance(c, pl: Plan, project, who: str) -> int:
    """Onaylı planda faz geçişi: biten fazın görev dallarını yerelde birleştir, fazı arşivle, sıradaki onaylı fazı etkinleştir.
    Sıradaki faz onaylı değilse (ya da onaydan sonra görev eklendiyse) durur: plan kullanıcının kararıdır."""
    pl.sync()   # görevleri biten ve FR'leri taşınan faz plan değişikliğinden beri done olmuş olabilir
    index = pl.index()
    exiting = pl.closing()
    running = [pid for pid, r in index.items() if not r.get("archive") and r.get("status") == "active" and pid not in exiting]
    gated = pl.gates() if running else {}
    if running and all(pid in gated for pid in running):   # kapıdan döndü, değişiklik yok ya da düzeltme sürüyor
        raise c.Refuse("faz kapısı yeniden koşulmadı:\n" + "\n".join(pl.gate_lines()), c.EXIT_LIMIT)
    if running:
        raise c.Refuse(f"{', '.join(running)} sürüyor; faz bitmeden geçilmez (nightshift next)")
    unmerged = []
    for pid in exiting:
        for tid, t in pl.load(pid)["tasks"].items():
            if t.get("status") == "done" and t.get("work"):
                reason = c.merge_into_root(project, project.record(t["work"]), who)
                if reason:
                    unmerged.append(f"{tid} {t['work']}: {reason}")
    if unmerged:
        raise c.Refuse("biten fazın dalları birleşmedi; faz arşivlenmedi:\n  " + "\n  ".join(unmerged), c.EXIT_CONFLICT)
    backlog_gate(c, pl, exiting)
    if exiting:
        close_gate(c, pl, project, exiting, who)
    moved = c.archive_phases(project, pl)
    if moved:
        print(f"arşivlenen faz: {', '.join(moved)}")
    if pl.stop() == "taslak" and moved:
        print("durma biçimi taslak: dur, nightshift digest ile rapor ver")
        return c.EXIT_LIMIT
    nxt = pl.next_planned()
    if not nxt:
        print("plan bitti: sıradaki planlı faz yok")
        return 0
    ph = pl.load(nxt)
    pl.unsettled_refusal(f"{nxt} etkinleşmedi (onaydan sonra yazılan karar; plan bu kararların üstüne kurulur)",
                         hold=pl.stop() != "taslak")
    if not approval(ph):
        raise c.Refuse(f"{nxt} onaylı değil: taslağı kullanıcıya göster; onaylarsa nightshift plan approve {nxt} --why \"<kullanıcının sözü>\"", c.EXIT_LIMIT)
    gaps = pl.approval_gaps(nxt, ph)
    if gaps:
        raise c.Refuse(f"{nxt} onayından sonra eklenen görevler onaysız: {', '.join(gaps)}; kullanıcıya sor, {pl.reapprove_hint(nxt, approval(ph).get('scope'))}", c.EXIT_LIMIT)
    errors, _ = pl.check(nxt)
    if errors:
        raise c.Refuse(f"{nxt} plan hataları var; etkinleşmedi:\n  " + "\n  ".join(errors), c.EXIT_LIMIT)
    ph["status"] = "active"
    index = pl.index()
    index[nxt] = {"title": ph.get("title"), "status": "active"}
    pl.write_index(index)
    pl.save(nxt, ph)
    project.event(who, nxt, "plan", why=f"faz active (onaylı plan): {ph.get('title')}")
    print(f"{nxt} active: {ph.get('title')}")
    if pl.stop() == "faz":
        print("durma biçimi faz: dur, nightshift digest ile rapor ver")
        return c.EXIT_LIMIT
    return 0


def cmd_assume(c, pl: Plan, a, who: str) -> int:
    ph = pl.load(a.phase)
    rows = ph.get("assumptions") or []
    if a.settle is not None:
        if not a.why:
            raise c.Refuse("--settle kullanıcının sözünü ister: --why \"<kullanıcının sözü>\"", 2)
        if not 1 <= a.settle <= len(rows):
            raise c.Refuse(f"{a.phase}: {a.settle}. varsayım yok ({len(rows)} varsayım)", 2)
        i, verb = a.settle, "kapandı"
        rows[i - 1]["settled"] = a.why
    elif a.text:
        same = next((k for k, x in enumerate(rows, 1) if x.get("text") == a.text), None)
        if same:   # aynı karar: yalnız yeni etkilenenler eklenir
            i, verb = same, "güncellendi"
            rows[i - 1]["on"] = list(dict.fromkeys([*(rows[i - 1].get("on") or []), *a.on]))
        else:
            rows.append({"text": a.text, "on": list(dict.fromkeys(a.on)), "at": c.stamp()})
            i, verb = len(rows), "kaydedildi"
    else:
        for k, x in enumerate(rows, 1):
            print(f"{k}. {x.get('text')} → {', '.join(x.get('on') or []) or '-'} ({'karar: ' + x['settled'] if x.get('settled') else 'açık'})")
        if not rows:
            print(f"{a.phase}: varsayım yok")
        return 0
    ph["assumptions"] = rows
    pl.save(a.phase, ph)
    pl.project.event(who, a.phase, "plan", why=f"varsayım {i}. {verb}: {rows[i - 1]['text']}")
    print(f"{a.phase}: {i}. varsayım {verb}")
    return 0


def cmd_init(c, pl: Plan, who: str) -> int:
    made = []
    if not pl.ready():
        pl.write_index({})
        made.append(".claude/plan/index.yaml")
    backlog = pl.dir / "backlog.yaml"
    if not backlog.exists():
        write_atomic(backlog, BACKLOG_HEAD + "items: []\n")
        made.append(".claude/plan/backlog.yaml")
    lines = pl.union_attributes()
    if lines:
        attrs = pl.project.root / ".gitattributes"
        have = attrs.read_text(encoding="utf-8").splitlines() if attrs.exists() else []
        new = [ln for ln in lines if ln not in have]
        if new:
            header = [] if any(ln.startswith("# nightshift") for ln in have) else ["# nightshift: ortak kayıt dosyaları yalnız satır ekler; iki dalın eklemeleri yan yana birleşir"]
            attrs.write_text("\n".join([*have, *header, *new]) + "\n", encoding="utf-8")
            made.append(f".gitattributes ({len(new)} union kuralı)")
    print("\n".join(made) if made else "plan zaten kurulu")
    if made:
        attrs_made = any(m.startswith(".gitattributes") for m in made)
        print("commit et: .gitattributes ve .claude/plan (worktree'ler birleştirme kurallarını tabandan alır)" if attrs_made
              else "commit et: .claude/plan")
    return 0


# ── Bayrak ve birikim ───────────────────────────────────────────────────────────────────────
SEVERITY = ("security", "data", "ops", "quality")   # güvenlik, veri bütünlüğü, işletim, kalite
GATED = ("security", "data")   # karar verilmeden faz kapanmaz (nightshift plan triage)
BACKLOG_HEAD = "# Birikim: paket + konu başına tek madde. Liste: nightshift plan backlog; karar: nightshift plan triage\n"


def next_backlog_id(items: list[dict]) -> str:
    nums = [int(m.group(1)) for x in items if (m := re.fullmatch(r"B(\d+)", str(x.get("id") or "")))]
    return f"B{max(nums or [0]) + 1}"


def backlog_items(c, pl: Plan) -> list[dict]:
    """Birikim maddeleri. Kimliksiz eski satırlar sırayla B<n> alır (dosya yalnız sona ekler, sıra kararlı)."""
    path = pl.dir / "backlog.yaml"
    data = c.parse_yaml(path.read_text(encoding="utf-8")) if path.exists() else {}
    items = [dict(x) for x in (data or {}).get("items") or [] if isinstance(x, dict)]
    for it in items:
        if not it.get("id"):
            it["id"] = next_backlog_id(items)
        it.setdefault("status", "open")
    return items


def backlog_save(pl: Plan, c, items: list[dict]) -> None:
    body = "".join(f"  - {emit(c, it)}\n" for it in items)
    write_atomic(pl.dir / "backlog.yaml", BACKLOG_HEAD + ("items:\n" + body if items else "items: []\n"))


def plan_lost(pl: Plan, it: dict) -> bool:
    """Plana alınan maddenin görevi düşürüldü ya da yok: madde yeniden karar bekler."""
    if it.get("status") != "planned" or not pl.ready():
        return False
    try:
        return pl.find(it.get("task") or "")[2].get("status") == "dropped"
    except pl.c.Refuse:
        return True


def heavier(a, b) -> bool:
    rank = lambda s: SEVERITY.index(s) if s in SEVERITY else len(SEVERITY)
    return rank(a) < rank(b)


def backlog_add(c, pl: Plan, row: dict) -> tuple[dict, list[str]]:
    """Aynı paket ve konu yeni madde açmaz. Döner: (madde, değişiklik notları; boşsa yeni madde). Önem ağırlaşırsa
    yükselir; görevi düşen ya da bitmiş plan maddesi, ağırlaşan bırakılmış madde yeniden açılır (bulgu hâlâ var)."""
    items = backlog_items(c, pl)
    same = next((it for it in items if it.get("target") == row["target"] and it.get("topic") == row["topic"]), None)
    if same is None:
        new = {"id": next_backlog_id(items), "target": row["target"], "topic": row["topic"], "severity": row["severity"],
               "title": row["title"], "from": row["from"], "works": [row["work"]], "seen": 1, "by": row["by"], "at": row["at"], "status": "open"}
        backlog_save(pl, c, [*items, new])
        return new, []
    notes = []
    if row["work"] not in (same.get("works") or []):   # tekrar sayısı: ayrı işte görülme
        same["works"] = [*(same.get("works") or []), row["work"]]
        same["seen"] = int(same.get("seen") or 1) + 1
    raised = heavier(row["severity"], same.get("severity"))
    if raised:
        notes.append(f"önem {same.get('severity') or '?'} → {row['severity']}")
        same["severity"] = row["severity"]
        same["title"] = row["title"]   # ağır önemin gerekçesi başlık olur
    done = same.get("status") == "planned" and pl.ready() and pl.status_of(same.get("task") or "") in FINISHED
    if plan_lost(pl, same) or done or (same.get("status") == "dropped" and raised):
        notes.append(f"yeniden açıldı (önceki karar: {same.get('status')}{' ' + same['task'] if same.get('task') else ''})")
        same["status"] = "open"
        for k in ("task", "deferred"):
            same.pop(k, None)
    backlog_save(pl, c, items)
    return same, notes or ["tekrar"]


def backlog_due(c, pl: Plan, exiting: list[str]) -> list[dict]:
    """Karar bekleyenler, önem ve tekrar sırasıyla: açık, görevi düşmüş plan maddesi ve kapanan fazlardan (exiting)
    önce ertelenmiş madde. Bu fazda ertelenen geçer, sonraki faz yeniden sorar."""
    due = [it for it in backlog_items(c, pl) if it["status"] == "open" or plan_lost(pl, it)
           or (it["status"] == "deferred" and it.get("deferred") not in exiting)]
    for it in due:
        it["lost"] = plan_lost(pl, it)   # yalnız gösterim; kaydedilmez
    rank = lambda it: (SEVERITY.index(it["severity"]) if it.get("severity") in SEVERITY else len(SEVERITY), -int(it.get("seen") or 1))
    return sorted(due, key=rank)


def backlog_line(it: dict) -> str:
    seen = int(it.get("seen") or 1)
    state = it.get("status") + (f" ({it['deferred']} sonrasına)" if it.get("status") == "deferred" else "") + \
        (f" → {it['task']}" if it.get("task") else "") + (" (görev düştü, karar bekliyor)" if it.get("lost") else "")
    return (f"{it['id']:4} {it.get('severity') or '?':8} {it.get('target') or '?'}  {it.get('topic') or '-'}  "
            f"{seen} iş{' (' + ', '.join(it.get('works') or []) + ')' if seen > 1 else ''}  {state} — {it.get('title') or ''}")


def current_phases(pl: Plan) -> list[str]:
    """Kapanışı yaklaşan fazlar: arşivlenmemiş, planlı olmayan (etkin ya da bitmiş)."""
    return [pid for pid, r in pl.index().items() if pid != LANE and not r.get("archive") and r.get("status") != "planned"] if pl.ready() else []


def backlog_gate(c, pl: Plan, exiting: list[str]) -> None:
    """Faz kapanışı birikime bakar: güvenlik ya da veri bütünlüğü maddesi kararsızken faz arşivlenmez."""
    if not exiting:
        return
    due = backlog_due(c, pl, exiting)
    hold = [it for it in due if it.get("severity") in GATED]
    rest = [it for it in due if it.get("severity") not in GATED]
    if rest:
        print(f"birikim: {len(rest)} madde karar bekliyor (faz kapanışını tutmaz; kullanıcıya göster):")
        print("\n".join("  " + backlog_line(it) for it in rest))
    if hold:
        raise c.Refuse(f"birikimde {len(hold)} güvenlik ya da veri bütünlüğü maddesi karar bekliyor; faz arşivlenmedi. Kullanıcıya göster; "
                       "kararı: nightshift plan triage <B..> plan [--task <görev>] | defer | drop --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(backlog_line(it) for it in hold), c.EXIT_LIMIT)


def flag_target(c, pl: Plan, pid: str, ph: dict, src: str, target: str, why: str, need: dict | None = None) -> tuple[str, bool]:
    """Bayrağın hedefini fazda bir göreve bağlar ya da önerilmiş görev açar. (görev, yeni mi). `need`: {need, op, affects};
    var olan göreve bağlanırken behavior baskındır, affects birleşir."""
    _, cfg, _ = pl.std()
    if TASK.match(target):   # bekleyeceği görev adıyla (aynı paketteki birden çok görevden biri)
        if need:
            raise c.Refuse("--need yalnız paket hedefli bayrakta (görev kimliğiyle bekleyişte tür zaten o görevindir)", 2)
        _, _, u = pl.find(target)
        if target == src or u.get("status") in FINISHED:
            raise c.Refuse(f"{target} beklenemez (durum {u.get('status')})")
        if src in (u.get("after") or []) or u.get("on") == src:
            raise c.Refuse(f"{target} zaten {src} görevini bekliyor: karşılıklı kilit olur")
        return target, False
    if "/" in target:
        pl.validate_touch(target)
        touches, flows = [target], []
        if pl.tier(target) > pl.tiers(ph["tasks"][src])[1]:
            raise c.Refuse(f"{target} {src} görevinin üst katmanında: bağımlılık aşağı akar, üst katman beklenmez "
                           f"(karşılıklı kilit olur). Beklemeyen not: nightshift flag <iş> {target} \"<neden>\" --backlog --topic <konu> --severity <önem>")
        layer, _, name = target.partition("/")
        inv = cfg.inventory.get(layer) if cfg is not None else None
        kind = "arch" if inv is not None and name and name not in inv else "build"
    elif "." in target:
        touches, flows, kind = [f"features/{flow_id(target).split('.')[0]}"], [target], "arch"
    else:
        raise c.Refuse(f"hedef katman/paket ya da akış olmalı: {target}", 2)
    if pid == LANE:
        kind = "fix" if kind == "build" else kind
    for uid, u in pl.with_active(pid, ph).items():   # src'yi bekleyen görev aday değildir (after ya da bayrakla): karşılıklı kilit olur
        if uid != src and u.get("status") not in FINISHED and set(touches) & set(u.get("touches") or []) \
                and (u.get("kind") == kind or (pid == LANE and {u.get("kind"), kind} <= {"build", "fix"})) \
                and src not in (u.get("after") or []) and u.get("on") != src:
            if need and not (u.get("status") == "proposed" and u.get("from")):
                continue   # alınmış ya da planlı göreve bağlanırsa davranış beyanı (ve onaylı kartın sorusu) kaybolur: yeni öneri
            if need:   # bayrak önerisine bağlanır: behavior baskın
                pl.set_task(uid, need="behavior", op=u.get("op") or need["op"],   # ilk işlem kalır, kullananlar birleşir
                            affects=sorted({*(u.get("affects") or []), *need["affects"]}))
            return uid, False
    return pl.add(pid, kind, why, touches, flows, [], frm=src, status="proposed", extra=need), True
