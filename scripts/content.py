"""layout çekirdek, yakalama, parola, SQL ve içerik kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re

LAYOUT = None
Violation = tuple[str, str, str]


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


ENGINE_CALLS = ("create_engine", "create_async_engine", "engine_from_config", "async_engine_from_config")


LOG_SETUP = {"basicConfig", "dictConfig", "fileConfig", "configure_logging"}
CLOCK_CALLS, ID_CALLS = {"now", "utcnow", "today"}, {"uuid4", "uuid1"}
CORE_BASELINE = frozenset({"errors", "actor", "events", "clock", "ids", "context", "retry", "pagination", "schema"})
NET_MODULES = frozenset({"socket", "urllib", "http", "requests", "httpx", "aiohttp"})


def _leaf(n) -> tuple[str, str]:
    """Çağrı ya da başvuru adı ve sahibi: datetime.now -> (now, datetime); uuid4 -> (uuid4, "")."""
    if isinstance(n, ast.Attribute):
        owner = n.value
        return n.attr, owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
    return getattr(n, "id", ""), ""


def _core_choices(cfg: Cfg) -> dict[str, dict] | None:
    """core:<modül> kararları. Dosya okunamazsa None (üyelik o tur denetlenmez)."""
    rows, bad = _lay().NIGHTSHIFT.read_decisions_file(cfg.project / _lay().decisions().FILE)
    if bad:
        return None
    out: dict[str, dict] = {}
    for d in _lay().decisions().valid(rows):
        sub = str(d.get("subject") or "").strip()
        if sub.startswith("core:"):
            out[sub[len("core:"):]] = d
    return out


def _core_users(cfg: Cfg, files: dict[str, str]) -> dict[str, set[str]]:
    """core/<modül> dosyasını import eden katmanlar. Çekirdeğin kendi import'u sayılmaz."""
    users: dict[str, set[str]] = {}
    for rel, text in files.items():
        layer = _lay().layer_of(cfg, rel)
        if layer in (None, "core") or cfg.ts:
            continue
        try:
            found = _lay().py_imports(cfg, rel, text)
        except SyntaxError:
            continue
        for kind, target in found:
            parts = target.split("/")
            if kind == "int" and parts[0] == "core" and len(parts) >= 2:
                users.setdefault(_lay().strip_ext(parts[1]), set()).add(layer)
    return users


def _core_io(tree: ast.AST) -> str | None:
    """Çekirdek dosyasında ağ, dosya ya da kayıt kurulumu. Ortam okuma ayrı CR satırındadır."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _leaf(n.func)[0] == "open":
            return "dosya"
        if isinstance(n, ast.Call) and (_leaf(n.func)[0] in LOG_SETUP or _leaf(n.func) == ("configure", "structlog")):
            return "kayıt kurulumu"
        if isinstance(n, ast.Import):
            roots = {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            roots = {(n.module or "").split(".")[0]}
        else:
            continue
        if roots & NET_MODULES:
            return "ağ"
    return None


def core_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """CR (issue #14, uyarı): core'un küçük standartları atlanıyor. Ortam yalnız config'te (bootstrap ve main hariç)
    okunur; core/clock.py ya da core/ids.py varken başka yerde doğrudan saat ya da uuid4 çağrılmaz ve model varsayılanı
    olarak verilmez; bir süreç girişi varken kayıt hiç yapılandırılmamışsa uyarır. İskelet dışı core/<modül>.py
    core:<modül> kararı ister; katman import'u, giriş-çıkış ve tek katman kullanımı uyarır. lib L1'dir, burada sayılmaz."""
    out: list[Violation] = []
    has_clock, has_ids = "core/clock.py" in files, "core/ids.py" in files
    env_reads = _lay().deploymap().env_reads
    logged = False
    for rel, text in sorted(files.items()):
        layer = _lay().layer_of(cfg, rel)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        logged = logged or any(_leaf(c.func)[0] in LOG_SETUP or _leaf(c.func) == ("configure", "structlog") for c in calls)
        if layer == "lib":
            continue
        if layer != "config" and rel not in ("bootstrap.py", "main.py") and env_reads(text):
            out.append(("CR", rel, "ortam değişkeni config dışında okunuyor; Settings'e alan ekle, bootstrap değeri verir (uyarı)"))
        refs = [c.func for c in calls] + [k.value for c in calls for k in c.keywords
                                          if k.arg in ("default", "default_factory", "onupdate")]   # model varsayılanı
        clock = next((r.lineno for r in refs if has_clock and rel != "core/clock.py" and _leaf(r)[0] in CLOCK_CALLS
                      and _leaf(r)[1] in ("datetime", "date")), None)
        ids = next((r.lineno for r in refs if has_ids and rel != "core/ids.py" and _leaf(r)[0] in ID_CALLS), None)
        if clock:
            out.append(("CR", rel, f"satır {clock}: doğrudan sistem saati; zamanı core.clock Clock'tan al (bootstrap verir) (uyarı)"))
        if ids:
            out.append(("CR", rel, f"satır {ids}: rastgele uuid; kimliği core.ids.new_id üretir (zaman sıralı) (uyarı)"))
    entry = next((f for f in ("bootstrap.py", "main.py") if f in files), None)
    if entry and not logged:
        out.append(("CR", entry, "kayıt hiç yapılandırılmıyor (düzey ve bağlam yok); bootstrap süreç başında bir kez "
                    "configure_logging çağırır. Paket yoksa: nightshift layout scaffold infra telemetry --kind telemetry (uyarı)"))
    choices = _core_choices(cfg)
    if choices is None:
        out.append(("CR", _lay().decisions().FILE, "arch/decisions.yaml okunamadı; çekirdek üyeliği bu tur denetlenmedi (uyarı)"))
        return out
    users = _core_users(cfg, files)
    for rel, text in sorted(files.items()):
        parts = rel.split("/")
        if len(parts) != 2 or parts[0] != "core" or not rel.endswith(".py"):
            continue
        name = _lay().strip_ext(parts[1])
        if name in CORE_BASELINE or name == "__init__":
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        got = _lay().py_imports(cfg, rel, text)
        layer_hit = next((t for k, t in got if k == "int" and _lay().layer_of(cfg, t) not in (None, "core")), None)
        if layer_hit:
            out.append(("CR", rel, f"çekirdek uygulama katmanı import ediyor: {layer_hit} (uyarı)"))
        io = _core_io(tree)
        if io:
            out.append(("CR", rel, f"çekirdek giriş-çıkış yapıyor: {io} (uyarı)"))
        choice = choices.get(name)
        if choice is None:
            out.append(("CR", rel, f"çekirdekte ama core:{name} kararı yok: arch/decisions.yaml'a "
                        f"{{subject: core:{name}, choice: ...}} yaz (uyarı)"))
        layers = users.get(name, set())
        if len(layers) < 2 and not (choice and "her projede" in str(choice.get("choice") or "").lower()):
            who = ", ".join(sorted(layers)) if layers else "kimse"
            out.append(("CR", rel, f"tek katman kullanıyor ({who}); yer feature ya da lib, "
                        "ya da choice içine 'her projede' yaz (uyarı)"))
    return out


BROAD_EXCEPT = {"Exception", "BaseException"}
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}


def except_violations(files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    """EX (uyarı) / EW (hata, worker): geniş yakalama hatayı yutuyor. Worker'da noqa muaf değil."""
    errors: list[Violation] = []
    warns: list[Violation] = []
    for rel, text in sorted(files.items()):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue   # D0 bildirir
        lines = text.splitlines()
        worker = rel.startswith("worker/")
        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
            names = {getattr(e, "id", "") for e in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])} if h.type else {""}
            if not names & (BROAD_EXCEPT | {""}):
                continue
            body = [n for s in h.body for n in ast.walk(s)]
            if any(isinstance(n, ast.Raise) for n in body) or any(
                    isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in LOG_METHODS for n in body):
                continue
            noqa = "noqa: BLE001" in (lines[h.lineno - 1] if h.lineno <= len(lines) else "")
            if worker:
                errors.append(("EW", rel, f"satır {h.lineno}: worker geniş yakalama hatayı yutamaz; kaydet ve yeniden fırlat "
                               "ya da iş kaydını failed yap (noqa muaf değil)"))
            elif noqa:
                continue
            else:
                warns.append(("EX", rel, f"satır {h.lineno}: geniş yakalama hatayı yutuyor; kaydet, yeniden fırlat ya da satıra "
                              "`# noqa: BLE001 — <gerekçe>` yaz (uyarı)"))
    return errors, warns


def except_warnings(files: dict[str, str]) -> list[Violation]:
    """EX uyarıları (worker EW hariç). test_layout except_warnings çağrıları buna bakar."""
    return except_violations(files)[1]


WEAK_HASH = {"md5", "sha1", "sha256"}
PASSWORD_FNS = {"hash_password", "verify_password"}


def _weak_password_digest(node: ast.AST) -> bool:
    """Gövde hashlib.md5/sha1/sha256 çağırıyor veya tuzsuz hexdigest üretiyor."""
    for n in ast.walk(node):
        if isinstance(n, ast.Attribute) and n.attr in WEAK_HASH:
            base = n.value
            if isinstance(base, ast.Name) and base.id == "hashlib":
                return True
            if isinstance(base, ast.Attribute) and base.attr == "hashlib":
                return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "hexdigest":
            inner = n.func.value
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute) and inner.func.attr in WEAK_HASH:
                return True
    return False


def password_violations(files: dict[str, str]) -> list[Violation]:
    """PH: lib parola özeti tuzsuz hashlib.md5/sha1/sha256 kullanamaz; argon2 veya bcrypt gerekir."""
    out: list[Violation] = []
    for rel, text in sorted(files.items()):
        if not rel.startswith("lib/") or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in PASSWORD_FNS and _weak_password_digest(n):
                out.append(("PH", rel, f"{n.name}: tuzsuz hashlib.md5/sha1/sha256 parola özeti; argon2 veya bcrypt kullan"))
            if isinstance(n, ast.ClassDef) and n.name == "PasswordHasher" and _weak_password_digest(n):
                out.append(("PH", rel, f"{n.name}: tuzsuz hashlib.md5/sha1/sha256 parola özeti; argon2 veya bcrypt kullan"))
    return out


def sql_concat_violations(files: dict[str, str]) -> list[Violation]:
    """C1: execute/text/executemany ilk argümanı f-string veya % / + ile birleştirilmiş SQL olamaz."""
    out: list[Violation] = []
    for rel, text in sorted(files.items()):
        if not (rel.startswith("features/") or rel.startswith("infra/database/")) or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = getattr(n.func, "attr", getattr(n.func, "id", ""))
            if name not in {"execute", "executemany", "text"} or not n.args:
                continue
            arg = n.args[0]
            joined = isinstance(arg, ast.JoinedStr)
            concat = isinstance(arg, ast.BinOp) and isinstance(arg.op, (ast.Add, ast.Mod))
            if joined or concat:
                out.append(("C1", rel, f"satır {n.lineno}: SQL metni birleştirilmez; parametreli sorgu kullan"))
    return out

def engine_warnings(files: dict[str, str], any_path: bool = False) -> list[Violation]:
    """DB: infra'da veritabanı motoru hide_parameters=True olmadan kuruluyor. SQLAlchemy hata metnine ve INFO kaydına
    SQL parametrelerini yazar: tekil anahtar çakışması e-posta gibi kişisel veriyi kayda taşır."""
    out: list[Violation] = []
    for rel, text in files.items():
        if not (any_path or rel.startswith("infra/")) or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else ""
            if name not in ENGINE_CALLS:
                continue
            kw = {k.arg: k.value for k in n.keywords}
            hidden = kw.get("hide_parameters")
            if isinstance(hidden, ast.Constant) and hidden.value is True:
                continue
            if hidden is not None or None not in kw:   # **seçenekler (açık anahtar yoksa): içeriği bilinmez, uyarılmaz
                out.append(("DB", rel, f"{name} hide_parameters=True olmadan: hata ve kayıt SQL parametrelerini (kişisel veri) "
                                       f"taşır, satır {n.lineno} (uyarı)"))
    return out


def code_only(text: str) -> str:
    """Python metninden yorumlar ve docstring'ler boşlukla silinir (satırlar ve konumlar korunur): içerik kuralı
    kuralı anlatan yorumu değil, kodu yakalar. Ayrıştırılamayan metin olduğu gibi döner."""
    import io
    import tokenize
    try:
        tree = ast.parse(text)
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, tokenize.TokenError):
        return text
    doc_lines = {n.body[0].lineno for n in ast.walk(tree)
                 if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                 and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
                 and isinstance(n.body[0].value.value, str)}
    lines = text.splitlines(keepends=True)
    for t in toks:
        if t.type == tokenize.COMMENT or (t.type == tokenize.STRING and t.start[0] in doc_lines):
            (l1, c1), (l2, c2) = t.start, t.end
            for ln in range(l1, l2 + 1):
                row = lines[ln - 1]
                body = row.rstrip("\r\n")
                a, b = (c1 if ln == l1 else 0), (c2 if ln == l2 else len(body))
                lines[ln - 1] = body[:a] + " " * (b - a) + body[b:] + row[len(body):]
    return "".join(lines)


def content_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    out: list[Violation] = []
    code = {rel: code_only(text) if rel.endswith(".py") else text for rel, text in files.items()}
    for rule in [*(cfg.core.get("content") or []), *(cfg.profile.get("content") or []), *_lay().thin_rules(cfg)]:
        for rel, text in code.items():
            if not _lay().glob_match(rule["glob"], rel):
                continue
            if rule.get("require") and not re.search(rule["require"], text):
                out.append(("C1", rel, rule["why"]))
            if rule.get("forbid") and re.search(rule["forbid"], text):
                out.append(("C1", rel, rule["why"]))
    return out

