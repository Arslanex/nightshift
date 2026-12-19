"""Keşif kararları ve cevaplar.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


DECISIONS = "arch/decisions.yaml"
JSTR = r'"(?:[^"\\]|\\.)*"'   # JSON dizgesi




def _layout():
    sys.path.insert(0, str(Path(_dc().__file__).resolve().parent))
    import importlib
    return importlib.import_module("layout")


def decision_rows(project: Path) -> list[dict]:
    """Kalıcı karar satırları, yazım biçiminden bağımsız (nightshift'in okuyucusuyla). Okunamazsa bir kez uyarır, boş döner."""
    rows, bad = _layout().NIGHTSHIFT.read_decisions_file(project / DECISIONS)
    if bad and bad not in _dc().WARNED:
        _dc().WARNED.add(bad)
        print(f"discover: uyarı: {DECISIONS} okunamadı ({bad}); önceki kararlar cevap sayılmadı", file=sys.stderr)
    return rows


def load_answers(project: Path) -> dict:
    """Cevaplar: kalıcı kararlar (arch/decisions.yaml; yerine geçen ve seçimi olmayan açık kararlar sayılmaz)
    + bu keşifte verilenler (answers.json, önceliklidir)."""
    out = {}
    for d in decision_rows(project):
        if d.get("subject") is None or d.get("choice") is None or str(d.get("status") or "").strip().lower() in ("superseded", "open"):
            continue
        out[str(d["subject"])] = {"choice": d.get("choice"), "why": d.get("why"), "kept": True}
    if (project / _dc().WORK / "answers.json").exists():
        out.update(_dc().load(project, "answers.json"))
    return out


class DecisionsError(Exception):
    pass


def write_decisions(project: Path, answers: dict, today: str) -> tuple[Path, int, list[str]]:
    """Bu keşfin yeni cevaplarını kalıcı karar dosyasına ekler; dönüş: yol, yazılan satır, uyarılar. Var olan satırlara
    dokunmaz; yalnız bu keşfin daha önce yazdığı (source: discover) aynı konulu etkin satırı yeniler. Listeye güvenle
    eklenemiyorsa (tek satırlık dolu liste) dosyaya dokunmadan DecisionsError verir."""
    path = project / DECISIONS
    new = {subject: (f"{{subject: {json.dumps(subject, ensure_ascii=False)}, choice: {json.dumps(a['choice'], ensure_ascii=False)}, "
                     f"why: {json.dumps(a['why'], ensure_ascii=False)}, date: \"{today}\", by: \"kullanıcı\", source: \"discover\"}}")
           for subject, a in sorted(answers.items()) if not a.get("kept")}
    count = len(new)
    lay = _layout()
    ids = lay.decisions().next_id

    def keep(row: str, line: str) -> str:
        """Yenilenen satır eski satırın kimliğini ve bağlarını (requirements, packages, flows, resources) korur."""
        old = (lay.NIGHTSHIFT.parse_yaml("decisions:\n" + line.rstrip()) or {}).get("decisions") or [{}]
        old = old[0] if isinstance(old[0], dict) else {}
        extra = "".join(f", {k}: {json.dumps(old[k], ensure_ascii=False)}" for k in ("requirements", "packages", "flows", "resources", "id") if k in old)
        return row[:-1] + extra + "}"

    if not path.exists():
        head = ["# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe). nightshift discover yeniden koşunca",
                "# bunları önceki cevap sayar; mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.",
                "decisions:" if new else "decisions: []"]
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [row[:-1] + f", id: \"{ids([], i)}\"}}" for i, row in enumerate(new.values())]
        path.write_text("\n".join(head + [f"  - {row}" for row in rows]) + "\n", encoding="utf-8")
        return path, count, []
    if not new:
        return path, 0, []
    lines = path.read_text(encoding="utf-8").splitlines()
    key = next((k for k, line in enumerate(lines) if re.match(r"^decisions\s*:", line)), None)
    if key is not None and not re.match(r"^decisions\s*:\s*(\[\s*\])?\s*(#.*)?$", lines[key]):
        raise DecisionsError(f"{DECISIONS}: decisions listesi tek satırda yazılmış; her kararı ayrı '  - {{...}}' satırına aç, sonra yeniden koş")
    for k, line in enumerate(lines):   # bu keşfin önceki etkin satırı yenilenir
        m = re.match(rf"^(\s*)- \{{subject: ({JSTR}),", line)
        if m and 'source: "discover"' in line and not re.search(r"\bstatus:\s*\"?superseded", line, re.I) \
                and json.loads(m.group(2)) in new:
            lines[k] = m.group(1) + "- " + keep(new.pop(json.loads(m.group(2))), line)
    rows_now = decision_rows(project)
    new = {subject: row[:-1] + f", id: \"{ids(rows_now, i)}\"}}" for i, (subject, row) in enumerate(new.items())}
    active = {str(d.get("subject")) for d in decision_rows(project) if str(d.get("status") or "").strip().lower() != "superseded"}
    warnings = [f"aynı konuda başka bir etkin karar var: {s}; eskisini status: superseded yap (açıksa kapat)" for s in new if s in active]
    if new:
        if key is None:
            lines += ["decisions:"]
            key = len(lines) - 1
        lines[key] = "decisions:"
        end = next((k for k in range(key + 1, len(lines))
                    if lines[k].strip() and not lines[k][0].isspace() and not lines[k].startswith(("#", "-"))), len(lines))
        while end > key + 1 and not lines[end - 1].strip():
            end -= 1
        indent = next((re.match(r"^(\s*)- ", lines[k]).group(1) for k in range(key + 1, end) if re.match(r"^\s*- ", lines[k])), "  ")
        lines[end:end] = [f"{indent}- {row}" for row in new.values()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, count, warnings


