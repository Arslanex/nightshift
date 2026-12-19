"""layout sözleşme, kapı ve sır kuralları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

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


SENSITIVE_LIBS = {"credentials", "passwords", "pricing", "tenancy", "money"}


def sensitive_lib_contract_errors(cfg: "Cfg", files: dict[str, str]) -> list[Violation]:
    """CT hata: credentials/passwords/pricing/tenancy/money lib paketi varken arch/contracts/<ad>.yaml yok."""
    libs = set(cfg.inventory.get("lib") or [])
    present = libs & SENSITIVE_LIBS
    if not present:
        return []
    rules, _, _ = contract_rules(cfg.project)
    out: list[Violation] = []
    for name in sorted(present):
        if any(rid.startswith(name + ".") for rid in rules):
            continue
        if not any(rel.startswith(f"lib/{name}/") for rel in files):
            continue
        out.append(("CT", CONTRACT_DIR, f"lib/{name} için {CONTRACT_DIR}/{name}.yaml yok; parola, para veya kiracı kuralı "
                    "değerli sözleşme ister"))
    return out


def api_schema_violations(files: dict[str, str]) -> list[Violation]:
    """U12: shared/api yanıtı `as T` ile doğrulamadan kabul ediyor ve .parse yok."""
    return _lay().uimap().schema_cast_violations(files)


CONTRACT_DIR = "arch/contracts"
CONTRACT_BIND = re.compile(r"(?:#|//)\s*contract:\s*([A-Za-z][\w-]*(?:\.[\w-]+)+)")   # kimlik en az bir noktalı: <ad>.<kural>
_ASSIGN = re.compile(r"^\s*(?:export\s+)?(?:const\s+|let\s+|var\s+)?[A-Za-z_][\w.]*\s*(?::[^=]+)?=\s*(.+?)\s*;?\s*$")


def git_toplevel(path: Path) -> Path | None:
    """path'in git kökü; git yoksa ya da depo değilse None."""
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path, capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    return Path(top) if top else None


def contract_rules(project: Path) -> tuple[dict[str, object], set[str], list[str]]:
    """arch/contracts/<ad>.yaml -> ({<ad>.<kural>: değer}, uygulamanın kendi klasöründekilerin kimlikleri, hatalar).
    Klasörler: projenin kendisi ve (uygulama klasöründeyse) depo kökü; aynı kimlik ikisinde varsa hata. Dosya `rules:
    {<kural>: <değer>}` taşır; `contract:` adı isteğe bağlıdır, yazılmışsa dosya adıyla aynı olmalı."""
    rules: dict[str, object] = {}
    own: set[str] = set()
    bad: list[str] = []
    top = git_toplevel(project)
    for d in dict.fromkeys([project, *([top] if top and top.resolve() != project.resolve() else [])]):
        mine = d == project
        for path in sorted((d / CONTRACT_DIR).glob("*.yaml")) if (d / CONTRACT_DIR).is_dir() else []:
            where = path.relative_to(top or project).as_posix() if (top or project) in path.parents else path.name
            try:
                data = _lay().NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError) as exc:
                bad.append(f"{where}: okunamadı ({exc})")
                continue
            got = data.get("rules") if isinstance(data, dict) else None
            if not isinstance(got, dict):
                bad.append(f"{where}: rules bir eşleme olmalı (kural: değer)")
            elif str(data.get("contract") or path.stem) != path.stem:
                bad.append(f"{where}: contract adı dosya adıyla aynı olmalı ({path.stem})")
            else:
                for k, v in got.items():
                    rid = f"{path.stem}.{k}"
                    if rid in rules:
                        bad.append(f"{where}: {rid} iki sözleşme dosyasında (uygulamada ve kökte): birini sil ya da kuralı yeniden adlandır")
                    rules[rid] = v
                    if mine:
                        own.add(rid)
    return rules, own, bad


def _same_value(rule, code) -> bool:
    """Sözleşme değeri (YAML) koddaki sabitle (Python/TS literal) aynı mı: sayılar sayı olarak (2000, 2_000, 2000.0), mantıksal
    değerler true/True aynı, kalanı metin olarak."""
    def number(v):
        if isinstance(v, bool):
            return None
        try:
            return float(str(v).replace("_", ""))
        except ValueError:
            return None
    a, b = number(rule), number(code)
    if a is not None and b is not None:
        return a == b
    if isinstance(rule, bool) or isinstance(code, bool):
        return str(rule).lower() == str(code).lower()
    return str(rule) == str(code)


def _bound_code_value(prefix: str):
    """Bağ yorumunun solundaki `NAME = <literal>` atamasının değeri; atama ya da literal okunamazsa None."""
    m = _ASSIGN.match(prefix)
    if not m:
        return None
    try:
        return ast.literal_eval(m.group(1))
    except (ValueError, SyntaxError):
        return None


def contract_binding_problems(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    """CT: koddaki `# contract: <ad>.<kural>` (TS'te `//`) bağı sözleşmedeki kuralla uyuşmalı. Hata: sözleşme dosyası bozuk ya da iki
    yerde aynı kimlik, bağdaki kimlik sözleşmede yok, aynı satırdaki sabitin değeri kuraldan farklı. Uyarı: uygulamanın kendi
    sözleşmesindeki kuralın kodda bağı yok. Sözleşme yoksa denetim yoktur."""
    rules, own, bad = contract_rules(cfg.project)
    errors: list[Violation] = [("CT", CONTRACT_DIR, m) for m in bad]
    if not rules:
        return errors, []
    bound: set[str] = set()
    for rel, text in sorted(files.items()):
        for no, line in enumerate(text.splitlines(), 1):
            m = CONTRACT_BIND.search(line)
            if not m:
                continue
            rid = m.group(1)
            if rid not in rules:
                errors.append(("CT", rel, f"satır {no}: sözleşme kuralı yok: {rid} ({CONTRACT_DIR}/<ad>.yaml `rules`)"))
                continue
            bound.add(rid)
            code = _bound_code_value(line[:m.start()])
            if code is not None and not _same_value(rules[rid], code):
                errors.append(("CT", rel, f"satır {no}: {rid} kodda {code!r}, sözleşmede {rules[rid]!r}: sözleşmeyi (insan onayıyla) "
                               "ya da kodu düzelt"))
    warns = [("CT", CONTRACT_DIR, f"{rid}: sözleşme kuralının kodda bağı yok (sabitin satırına `# contract: {rid}` yaz) (uyarı)")
             for rid in sorted(own - bound)]
    return errors, warns


SECRET_FIELD = re.compile(r"(_secret|_key|_keys|_token|_password)$")   # standards/backend/template config/checks.py ile aynı ad kuralı


def production_gate_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """PG (uyarı): config/settings.py `Settings`'inde sır alanı (`*_secret`, `*_key(s)`, `*_token`, `*_password`) varken üretim
    açılış denetimi eksik: Settings'te app_env, config/checks.py'de production_problems, bootstrap ya da main'de
    ensure_production çağrısı. Yalnız bu dosyadaki Settings izlenir. İletide yalnız alan adları yazılır."""
    try:
        tree = ast.parse(files.get("config/settings.py", ""))
    except SyntaxError:
        return []   # D0 bildirir
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings"), None)
    fields = [n.target.id for n in (cls.body if cls else []) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
    secrets = [f for f in fields if SECRET_FIELD.search(f)]
    if not secrets:
        return []
    extra = process_secret_warnings(cfg, secrets)
    boot = files.get("bootstrap.py", "") + files.get("main.py", "")
    if "app_env" in fields and "def production_problems" in files.get("config/checks.py", "") and "ensure_production(" in boot:
        return extra
    shown = ", ".join(secrets[:5]) + (f" (+{len(secrets) - 5})" if len(secrets) > 5 else "")
    return [("PG", "config/settings.py", f"sır alanları ({shown}) var ama üretim açılış denetimi eksik: Settings.app_env, "
             "config/checks.py production_problems ve bootstrap ya da main'de ensure_production çağrısı gerekir. "
             "Şablon: standards/backend/template/src/config/checks.py (uyarı)")] + extra


def debug_gate_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """DG (uyarı): Settings.debug varken production_problems bu ada bakmıyor. Alan yoksa denetim yoktur.
    Eşlemeli yerleşimde bakılmaz. PG sır alanlarında kalır."""
    if cfg.mapped:
        return []
    try:
        tree = ast.parse(files.get("config/settings.py", ""))
    except SyntaxError:
        return []
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings"), None)
    names = [n.target.id for n in (cls.body if cls else []) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
    if "debug" not in names:
        return []
    try:
        checks = ast.parse(files.get("config/checks.py", ""))
    except SyntaxError:
        checks = None
    fn = next((n for n in (checks.body if checks else []) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "production_problems"), None)
    body = ast.get_source_segment(files.get("config/checks.py", ""), fn) if fn else ""
    if body and re.search(r"\bdebug\b", body):
        return []
    return [("DG", "config/settings.py", "Settings.debug var ama config/checks.py production_problems bu ada bakmıyor. "
             "Şablon: standards/backend/template/src/config/checks.py (uyarı)")]


def process_secret_warnings(cfg: Cfg, secrets: list[str]) -> list[Violation]:
    """PG: arch/system.yaml süreçleri sır alanını `secrets` ile seçer. Liste yoksa her süreç bütün sırlara bakar.
    DEBUG gibi sır olmayan ayar denetlenmez."""
    if not secrets:
        return []
    sy = _lay().system()
    data, _ = sy.read(cfg.project, _lay().NIGHTSHIFT.parse_yaml)
    procs = sy.section(data or {}, "processes")
    if not procs:
        return []
    out: list[Violation] = []
    covered: set[str] = set()
    any_list = False
    for name, spec in procs.items():
        got = spec.get("secrets") if isinstance(spec, dict) else None
        if not isinstance(got, list):
            continue
        any_list = True
        bad = [str(x) for x in got if str(x) not in secrets]
        if bad:
            out.append(("PG", sy.FILE, f"süreç {name}: secrets Settings sır alanı değil: {', '.join(bad)} (uyarı)"))
        covered.update(str(x) for x in got if str(x) in secrets)
    if not any_list:
        shown = ", ".join(secrets[:5]) + (f" (+{len(secrets) - 5})" if len(secrets) > 5 else "")
        return [("PG", sy.FILE, f"süreçler ({', '.join(procs)}) secrets listesi taşımıyor; her süreç bütün sırları denetler "
                 f"({shown}). processes.<ad>.secrets ile bu sürecin sırlarını yaz (uyarı)")]
    missing = [s for s in secrets if s not in covered]
    if missing:
        out.append(("PG", sy.FILE, f"sır alanları hiçbir süreçte yok: {', '.join(missing)}. processes.<ad>.secrets listesine ekle (uyarı)"))
    return out

