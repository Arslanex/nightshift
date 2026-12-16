"""Karar kaydı (arch/decisions.yaml) yardımcıları: karar kimliği (id: D-0001) ve kararın bağladığı yerler.

Bağ tek yöndedir: karar `requirements` (FR), `packages`, `flows` ve `resources` alanlarıyla bağladığı yerleri sayar; bağlanan öğe kararı yazmaz,
ters yön hesaplanır. Kimlik isteğe bağlıdır; yazılmışsa biçimi D-<dört rakam> ve dosyada tektir. Bir karara başvuru
(superseded_by, eski kaynak satırının decision alanı) kimlikle ya da konuyla (subject) yapılabilir. Yalnız stdlib."""
import re

FILE = "arch/decisions.yaml"
ID = re.compile(r"D-\d{4}")
FIXED_SCOPES = ("product", "deploy")   # öbür kapsamlar uygulama adı ya da klasörüdür (arch/system.yaml apps)


def word(v) -> str:
    """YAML değeri küçük harfli düz söz: True/"True"/yes -> "true"/"yes"."""
    return str(v).strip().lower() if v is not None else ""


def yes(v) -> bool:
    """Karar alanında evet (true/yes); plan onayı ve layout reqs aynı okur."""
    return word(v) in ("true", "yes")


def no(v) -> bool:
    return word(v) in ("false", "no")


def status(d: dict) -> str:
    return str(d.get("status") or "").strip().lower()


def valid(rows: list[dict]) -> list[dict]:
    """Uygulanan kararlar: açık (open) ve yerine geçilmiş (superseded) olanlar sayılmaz."""
    return [d for d in rows if status(d) not in ("superseded", "open")]


def as_list(v) -> list[str]:
    return [str(v)] if isinstance(v, (str, int)) else [str(x) for x in v or [] if x is not None]


def find(rows: list[dict], ref) -> dict | None:
    """Başvurunun kararı: önce kimlik, sonra konu."""
    ref = str(ref or "").strip()
    if not ref:
        return None
    return next((d for d in rows if str(d.get("id") or "") == ref), None) or \
        next((d for d in rows if str(d.get("subject") or "") == ref), None)


def label(d: dict) -> str:
    return f"{d['id']} {d.get('subject')}" if d.get("id") else str(d.get("subject"))


def next_id(rows: list[dict], skip: int = 0) -> str:
    """Sıradaki kimlik (skip: bundan sonra kaçıncısı)."""
    nums = [int(str(d["id"])[2:]) for d in rows if isinstance(d, dict) and ID.fullmatch(str(d.get("id") or ""))]
    n = max(nums, default=0) + 1 + skip
    if n > 9999:
        raise ValueError(f"{FILE}: kimlikler D-9999'u aştı; elle yaz")
    return f"D-{n:04d}"


def scope_of(d: dict) -> str:
    """Kararın kapsamı: yazılmış `scope`, yoksa kararın durduğu uygulamanın klasörü (nightshift read_decisions `_scope` yazar);
    ikisi de yoksa boş (kökteki kapsamsız karar)."""
    return str(d.get("scope") or d.get("_scope") or "").strip()


def problems(rows: list[dict], resources: set[str] | None, frs: set[str] | None = None,
             scopes: set[str] | None = None, contracts: set[str] | None = None) -> tuple[list[str], list[str]]:
    """(hatalar, uyarılar). Hata: kimlik biçimi bozuk ya da aynı kimlik iki kararda (başvurular belirsizleşir).
    Uyarı: superseded_by bilinmeyen karara gidiyor; resources kayıtta olmayan kaynağı anıyor (resources None: kayıt yok);
    requirements gereksinim dosyasında olmayan FR'yi anıyor (frs None: dosya yok); scope ne product/deploy ne de bilinen
    bir uygulama (scopes None: uygulama listesi bilinmiyor, yalnız biçim denetlenir)."""
    errors, warns = [], []
    known_scopes = set(FIXED_SCOPES) | (scopes or set())
    seen: dict[str, str] = {}
    for d in rows:
        if "id" not in d:
            continue
        i = "" if d["id"] is None else str(d["id"])
        if not ID.fullmatch(i):
            errors.append(f"{d.get('subject')}: id {i!r} geçersiz; biçim D-0001")
        elif i in seen:
            errors.append(f"{i} iki kararda: {seen[i]} ve {d.get('subject')}; birine yeni kimlik ver (sıradaki: {next_id(rows)})")
        else:
            seen[i] = str(d.get("subject"))
    for d in rows:
        nxt = d.get("superseded_by")
        if nxt and find(rows, nxt) is None:
            warns.append(f"{label(d)}: superseded_by {nxt} kayıtta yok (kimlik ya da konu)")
        for name in as_list(d.get("resources")):
            if resources is not None and name not in resources:
                warns.append(f"{label(d)}: resources {name} kaynak kaydında yok")
        for fr in as_list(d.get("requirements")):
            if frs is not None and fr not in frs:
                warns.append(f"{label(d)}: requirements {fr} arch/requirements.yaml'da yok")
        for rid in as_list(d.get("contract")):
            if contracts is not None and rid not in contracts:
                warns.append(f"{label(d)}: contract {rid} sözleşme kurallarında yok (arch/contracts/<ad>.yaml)")
        if "scope" in d:
            sc = d["scope"].strip() if isinstance(d["scope"], str) else ""
            if not sc:
                errors.append(f"{label(d)}: scope bir ad olmalı ({', '.join(FIXED_SCOPES)} ya da uygulama adı)")
            elif scopes is not None and sc not in known_scopes:
                warns.append(f"{label(d)}: scope {sc} bilinmiyor ({', '.join(FIXED_SCOPES)} ya da bir uygulama: {', '.join(sorted(scopes)) or 'uygulama yok'})")
    return errors, warns


def resolve(rows: list, ref) -> tuple[int | None, str | None]:
    """Başvurunun kararı, liste sırasıyla: (sıra, None) ya da (None, neden). Kimlik önce; konuda geçerli karar yeğlenir,
    konu birden çok geçerli kararda geçiyorsa belirsizdir."""
    ref = str(ref or "").strip()
    if not ref:
        return None, "başvuru boş"
    pairs = [(i, d) for i, d in enumerate(rows) if isinstance(d, dict)]
    by_id = [i for i, d in pairs if str(d.get("id") or "") == ref]
    if by_id:
        return by_id[0], None
    same = [(i, d) for i, d in pairs if str(d.get("subject") or "") == ref]
    good = [i for i, d in same if status(d) not in ("superseded", "open")]
    if len(good) > 1:
        return None, f"konu ({ref}) birden çok geçerli kararda; kimlikle bağla"
    if good or same:
        return (good[0] if good else same[0][0]), None
    return None, f"kararı ({ref}) kayıtta yok"


# ── Metin düzeyinde yazım (layout migrate): yorumlar ve satır düzeni korunur ─────────────────────────
# Hangi kararın neyi taşıdığı ayrıştırılmış satırlardan okunur; metin yalnız yazım yeri için taranır. Her yazımdan
# sonra dosya yeniden okunur ve yalnız beklenen alanın değiştiği doğrulanır; olmazsa ValueError (dosyaya dokunulmaz).
def split_comment(line: str) -> tuple[str, str]:
    """Satır sonu yorumunu ayırır (tırnak içindeki # yorum değildir): (kod, yorum). Tırnak yalnız değer başında açılır
    (Postgres'e gibi kesme işareti tırnak değildir)."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'" and line[:i].rstrip()[-1:] in ("", ":", ",", "{", "[", "-"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i], line[i:]
    return line, ""


def body(text: str) -> str:
    """Baş yorumları ve belge işaretini (---) atar; ayrıştırma için."""
    return re.sub(r"\A(\s*#[^\n]*\n)*\s*---[ \t]*\n", "", text)


def rows_of(text: str, parse) -> list:
    """decisions listesi olduğu gibi (sözlük olmayan öğeler dahil; sıra metindeki öğelerle eşlenir)."""
    data = parse(body(text)) if text.strip() else {}
    rows = (data or {}).get("decisions") if isinstance(data, dict) else None
    return rows if isinstance(rows, list) else []


def items(lines: list[str]) -> list[tuple[int, int]]:
    """decisions: listesinin öğeleri: [(ilk satır, bitiş)]; bitiş ardındaki boş ve yorum satırlarını içermez.
    Liste yoksa ya da tek satırda yazılmışsa boş."""
    key = next((k for k, ln in enumerate(lines) if re.match(r"^[\"']?decisions[\"']?\s*:\s*(#.*)?$", ln.rstrip("\r\n"))), None)
    if key is None:
        return []
    starts, ind, k = [], None, key + 1
    while k < len(lines):
        ln = lines[k]
        if ln.strip() and not ln[0].isspace() and not ln.startswith(("#", "-")):
            break
        m = re.match(r"^(\s*)- ", ln)
        if m and (ind is None or len(m.group(1)) == ind):
            ind = len(m.group(1))
            starts.append(k)
        k += 1
    out = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else k
        while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
            end -= 1
        out.append((start, end))
    return out


def _nl(lines: list[str]) -> str:
    return "\r\n" if lines and lines[0].endswith("\r\n") else "\n"


def _put(lines: list[str], span: tuple[int, int], field: str) -> None:
    """Öğenin sonuna alan ekler: akış eşlemesinde kapanan süslü parantezden önce, blokta son satır olarak."""
    start, end = span
    first = lines[start]
    code, comment = split_comment(first.rstrip("\r\n"))
    if code.split("- ", 1)[1].lstrip().startswith("{"):
        if end - start > 1:
            raise ValueError("çok satırlı akış eşlemesi; tek satıra aç")
        m = re.match(r"^(.*?)(\s*)\}(\s*)$", code)
        if not m:
            raise ValueError("karar satırı tanınmadı")
        sep = "" if m.group(1).rstrip().endswith("{") else ", "
        lines[start] = f"{m.group(1)}{sep}{field}}}{m.group(3)}{comment}" + first[len(first.rstrip("\r\n")):]
    else:
        ind = len(first) - len(first.lstrip()[1:].lstrip())   # tireden sonraki içeriğin sütunu
        if not lines[end - 1].endswith("\n"):   # dosya sonu yeni satırsız
            lines[end - 1] += _nl(lines)
        lines.insert(end, " " * ind + field + _nl(lines))


def _verify(text: str, want: list, parse) -> list:
    """Yazımdan sonra yeniden okur; yalnız beklenen alan değişmiş olmalı."""
    try:
        new = rows_of(text, parse)
    except ValueError:
        new = None
    if new != want:
        raise ValueError("yazım doğrulanamadı")
    return new


def assign_ids(text: str, parse) -> tuple[str, list[str]]:
    """Kimliği olmayan kararlara dosya sırasıyla kimlik yazar: (yeni metin, "D-xxxx konu" satırları)."""
    rows = rows_of(text, parse)
    lines = text.splitlines(keepends=True)
    spans = items(lines)
    if len(spans) != len(rows):
        raise ValueError(f"{FILE}: karar listesinin biçimi tanınmadı; kimlikleri elle yaz")
    empty = [str(d.get("subject")) for d in rows if isinstance(d, dict) and "id" in d and d["id"] in (None, "")]
    if empty:
        raise ValueError(f"{FILE}: id alanı boş ({', '.join(empty)}); kimliği elle yaz ya da alanı sil")
    missing = [i for i, d in enumerate(rows) if isinstance(d, dict) and "id" not in d]
    ids = {i: next_id(rows, k) for k, i in enumerate(missing)}
    for i in reversed(missing):   # sondan başa: eklenen satır öncekilerin yerini kaydırmaz
        try:
            _put(lines, spans[i], f"id: {ids[i]}")
        except ValueError as exc:
            raise ValueError(f"{FILE}: {rows[i].get('subject')}: {exc}; id'yi elle yaz") from None
    new = "".join(lines)
    try:
        _verify(new, [dict(d, id=ids[i]) if i in ids else d for i, d in enumerate(rows)], parse)
    except ValueError:
        raise ValueError(f"{FILE}: kimlik yazımı doğrulanamadı; kimlikleri elle yaz") from None
    return new, [f"{ids[i]} {rows[i].get('subject') or '(konusuz)'}" for i in missing]


def add_resource(text: str, index: int, name: str, parse) -> str:
    """index'inci kararın resources listesine name ekler (yoksa alanı açar). Tanınmayan biçimde ValueError."""
    rows = rows_of(text, parse)
    lines = text.splitlines(keepends=True)
    spans = items(lines)
    d = rows[index] if len(spans) == len(rows) and index < len(rows) else None
    if not isinstance(d, dict):
        raise ValueError(f"{FILE}: karar listesinin biçimi tanınmadı; resources: [{name}] alanını elle ekle")
    have = as_list(d.get("resources"))
    if name in have:
        return text
    hint = f"{FILE}: {label(d)}: resources: [{name}] alanını elle ekle"
    if "resources" in d:
        start, end = spans[index]
        k = next((k for k in range(start, end) if re.search(r"resources\s*:\s*\[[^\]]*\]", split_comment(lines[k])[0])), None)
        if k is None:
            raise ValueError(hint)
        code, comment = split_comment(lines[k].rstrip("\r\n"))
        m = re.search(r"(resources\s*:\s*\[)([^\]]*)\]", code)
        inner = (m.group(2).rstrip() + ", " if m.group(2).strip() else "") + name
        lines[k] = code[:m.start(2)] + inner + code[m.end(2):] + comment + lines[k][len(lines[k].rstrip("\r\n")):]
    else:
        try:
            _put(lines, spans[index], f"resources: [{name}]")
        except ValueError:
            raise ValueError(hint) from None
    new = "".join(lines)
    try:
        _verify(new, [dict(r, resources=have + [name]) if i == index else r for i, r in enumerate(rows)], parse)
    except ValueError:
        raise ValueError(hint) from None
    return new
