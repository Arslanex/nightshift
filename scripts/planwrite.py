"""Plan yazımı: satır, dizin ve faz dosyası.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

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
        lines.append(f"  {tid}: {emit(c, {k: t.get(k) for k in _pl().TASK_KEYS})}")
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
    m = _pl().PHASE.match(pid)
    return int(m.group(1)) if m else (10 ** 6 if pid == _pl().LANE else 0)   # şerit bütün fazlardan sonra gelir


def flow_id(f: str) -> str:
    return f.split("#", 1)[0]


def done_of(ph: dict) -> set[str]:
    """Fazın bitmiş görevlerinin akışları (dal eki atılır)."""
    return {flow_id(f) for t in ph["tasks"].values() if t.get("status") == "done" for f in t.get("flows") or []}

