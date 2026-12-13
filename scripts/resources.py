"""Dış kaynak kaydı (issue #15): arch/resources.yaml, insan onaylı niyet; kaynak başına tür, kullanan infra paketi (`via`)
ve bağlantı ortam anahtarları. Dosya yoksa denetim yok. Biçim: docs/arch-files.md#archresourcesyaml."""
import ast
import re
from pathlib import Path

FILE = "arch/resources.yaml"
KEYS = {"kind", "via", "env", "status", "decision", "note"}   # system.yaml'da ayrıca providers
STATUSES = ("active", "removed")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
SETTINGS = "config/settings.py"
PROCESS = {"telemetry"}   # süreç kurulumu (kayıt yapılandırması); dışarıya veri gönderiyorsa kaynak olarak yazılabilir


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """arch/resources.yaml kaydı ve okunamadıysa nedeni. Dosya yoksa (None, None): kayıt isteğe bağlıdır.
    system.yaml varken kayıt onun resources bölümüdür; onu layout.read_resources okur."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        raw = path.read_text(encoding="utf-8-sig")   # BOM soyulur
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"okunamadı: {exc}"
    text = re.sub(r"\A(\s*#[^\n]*\n)*\s*---[ \t]*\n", "", raw)   # belge işareti
    if len(re.findall(r"(?m)^resources\s*:", text)) > 1:   # okuyucu yalnız sonuncuyu görür
        return None, "resources anahtarı birden çok kez yazılmış; tek resources: altında birleştir"
    twice = duplicates(text)
    if twice:
        return None, f"aynı kaynak birden çok kez yazılmış: {', '.join(twice)}"
    try:
        data = parse(text)
    except Exception as exc:  # noqa: BLE001
        code = [ln.split(" #")[0] for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        broken = any(ln.count("{") > ln.count("}") for ln in code)   # satır kıran akış eşlemesi
        hint = " (akış eşlemesi {...} tek satırda yazılır)" if broken else ""
        return None, f"okunamadı: {exc}{hint}"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, "kök bir eşleme olmalı: resources: {ad: {kind, via, env}}"
    return rows_of(data.get("resources"))


def rows_of(rows) -> tuple[dict | None, str | None]:
    """resources bölümünün değeri -> kayıt."""
    if rows is None:
        return {}, None
    if not isinstance(rows, dict):
        return None, "resources bir eşleme olmalı (ad: {kind, via, env})"
    return {str(k): v for k, v in rows.items()}, None


def duplicates(text: str) -> list[str]:
    """resources: bloğunda birden çok yazılmış kaynak adları (okuyucu yinelenen anahtarda yalnız sonuncuyu tutar).
    Yalnız blok altındaki ilk girinti düzeyi sayılır; tırnaklı ad tırnaksız sayılır."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"resources\s*:\s*(#.*)?$", ln)), None)
    if start is None:
        return []
    block = []
    for ln in lines[start + 1:]:
        if ln.strip() and not ln.lstrip().startswith("#"):
            if not ln[0].isspace():
                break
            block.append(ln)
    if not block:
        return []
    ind = min(len(ln) - len(ln.lstrip()) for ln in block)
    names = [m.group(2) for ln in block if len(ln) - len(ln.lstrip()) == ind
             for m in [re.match(r"\s*(?!-\s)([\"']?)([^\s\"'#:][^\"':#]*?)\1\s*:", ln)] if m]
    return sorted({n for n in names if names.count(n) > 1})


def settings_keys(text: str) -> set[str]:
    """config/settings.py'deki Settings alanları: ortam anahtarı alan adının büyük harfli hâlidir."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    return {n.target.id.upper() for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Settings"
            for n in c.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}


def code_env(files: dict[str, str], env_reads) -> dict[str, str]:
    """Kodun bildiği ortam anahtarları -> ilk geçtiği dosya (Settings alanları ve doğrudan okumalar)."""
    out: dict[str, str] = {}
    if SETTINGS in files:
        for k in sorted(settings_keys(files[SETTINGS])):
            out.setdefault(k, SETTINGS)
    for rel, text in sorted(files.items()):
        for k in sorted(env_reads(text)):
            out.setdefault(k, rel)
    return out


def _envs(spec: dict) -> list[str]:
    env = spec.get("env")
    env = env if isinstance(env, list) else [] if env is None else [env]
    return [str(e) for e in env]


def _status(spec: dict) -> str:
    return str(spec.get("status") or "active").strip().lower()


def package_rows(pkg: str, rows: dict) -> list[str]:
    """Bir infra paketinin (infra/<ad>) kaynak satırları, paket eksenli kısa biçim (show --for dilimi):
    "<ad> <tür>, env A, B (kaldırıldı)". view kaynak eksenlidir; ikisi aynı alan okuyucularını kullanır."""
    name = pkg.split("/", 1)[-1]
    out = []
    for n, spec in rows.items():
        if not isinstance(spec, dict) or name not in via_names(spec):
            continue
        envs = _envs(spec)
        out.append(f"{n} {spec.get('kind') or '?'}" + (f", env {', '.join(envs)}" if envs else "")
                   + (" (kaldırıldı)" if _status(spec) == "removed" else ""))
    return out


def _via_name(v) -> str:
    v = str(v or "").strip()
    return v[len("infra/"):] if v.startswith("infra/") else v


def via_names(spec: dict) -> set[str]:
    """Kaynağı kullanan infra paketleri: tek ad ya da liste; "infra/" öneki yazılabilir."""
    via = spec.get("via")
    return {_via_name(v) for v in via} - {""} if isinstance(via, list) else {_via_name(via)} - {""}


def warnings(rows: dict, infra: list[str], code: dict[str, str], example: set[str], has_example: bool,
             decisions: tuple[set[str], set[str], set[str]] | None, file: str = FILE, planned=()) -> list[tuple[str, str, str]]:
    """RS (uyarı): kayıt ile kod, örnek ortam dosyası ve karar kaydı uyuşmuyor. decisions: (geçerli kararların kimlik ve
    konuları, geçerli kararların resources alanında anılan kaynaklar, bütün kararlarınkiler); None: karar kaydı
    okunamadı, bağ denetlenmez."""
    out: list[tuple[str, str, str]] = []

    def warn(msg: str) -> None:
        out.append(("RS", file, msg + " (uyarı)"))
    specs = {n: s for n, s in rows.items() if isinstance(s, dict)}
    live = [s for s in specs.values() if _status(s) == "active"]
    live_via = {v for s in live for v in via_names(s)}
    live_env = {e for s in live for e in _envs(s)}
    bound = {v for s in specs.values() for v in via_names(s)}   # geçersiz satır da paketini bağlar: tek uyarı yeter
    for name, spec in rows.items():
        if name not in specs:
            warn(f"{name}: kaynak bir eşleme olmalı ({{kind, via, env}})")
            continue
        keys = KEYS if file == FILE else KEYS | {"providers"}
        extra = sorted(map(str, set(spec) - keys))
        if extra:
            warn(f"{name}: bilinmeyen alan {', '.join(extra)}; alanlar: {', '.join(sorted(keys))}"
                 + (" (providers yalnız arch/system.yaml'da)" if "providers" in extra else ""))
        if file != FILE and spec.get("decision"):   # system.yaml'da bağ tek yönlü: karar kaynağı sayar
            warn(f"{name}: kaynak satırı karar taşımaz; {spec['decision']} kararının resources alanına {name} yaz (nightshift layout migrate taşır; karar kayıtta yoksa elle)")
        status = _status(spec)
        if status not in STATUSES:
            warn(f"{name}: status {status!r} geçersiz; {' ya da '.join(STATUSES)}")
            continue
        raw = spec.get("via")
        if not (raw is None or isinstance(raw, str) or (isinstance(raw, list) and all(isinstance(v, str) for v in raw))):
            warn(f"{name}: via paket adı ya da paket adları listesi olmalı (ör. via: mailer, via: [infra/mailer])")
            continue
        envs = _envs(spec)
        bad = [e for e in envs if not ENV_NAME.fullmatch(e)]
        if bad:
            warn(f"{name}: env büyük harfli ortam anahtarları listesi olmalı: {', '.join(bad)}")
        envs = [e for e in envs if ENV_NAME.fullmatch(e)]
        vias = sorted(via_names(spec))
        if status == "removed":   # etkin bir kaynağın da kullandığı paket ve anahtar sayılmaz (sağlayıcı değişimi)
            for via in vias:
                if via in infra and via not in live_via:
                    warn(f"{name} kaldırıldı ama infra/{via} paketi duruyor: paketi ve kullanımlarını sil")
            left = [e for e in envs if e in code and e not in live_env]
            if left:
                warn(f"{name} kaldırıldı ama kod hâlâ okuyor: {', '.join(f'{e} ({code[e]})' for e in left)}")
            left = [e for e in envs if e in example and e not in live_env]
            if left:
                warn(f"{name} kaldırıldı ama örnek ortam dosyasında duruyor: {', '.join(left)}")
            ref = str(spec.get("decision") or "")
            refs, linked, named = decisions if decisions is not None else (None, set(), set())
            if name in linked:
                continue
            if name in named:
                warn(f"{name}: bağlayan karar geçerli değil (açık ya da yerine geçilmiş); kaldırmayı geçerli bir karara bağla")
            elif not ref:
                warn(f"{name} kaldırıldı ama kararı bağlı değil: kaldırma kararının resources alanına {name} yaz (arch/decisions.yaml)")
            elif refs is not None and ref not in refs:
                warn(f"{name}: kararı arch/decisions.yaml'da yok ya da geçerli değil (açık, yerine geçilmiş): {ref}")
            continue
        if not vias:
            warn(f"{name}: via yok; kaynağı kullanan infra paketinin adını yaz")
        for via in vias:
            if via not in infra and via not in planned:
                warn(f"{name}: via infra/{via} envanterde ya da planned'da yok; paketi aç (nightshift layout scaffold infra {via}) ya da adı düzelt")
        missing = [e for e in envs if e not in code]
        if missing:
            warn(f"{name}: kayıttaki ortam anahtarını kod okumuyor: {', '.join(missing)}; Settings'e alan ekle ya da kayıttan çıkar")
        missing = [e for e in envs if e not in example]
        if missing:
            where = "örnek ortam dosyasında yok" if has_example else "için örnek ortam dosyası (.env.example) hiç yok"
            warn(f"{name}: bağlantı anahtarı {where}: {', '.join(missing)}")
    for pkg in infra:
        if pkg not in bound and pkg not in PROCESS:
            out.append(("RS", f"infra/{pkg}", f"hiçbir kaynağa bağlı değil: {file}'a kaynağını yaz (via: {pkg}) (uyarı)"))
    return out


def compose_match(name: str, spec: dict, services: list[tuple[str, dict]]) -> list[str]:
    """Kaynağa denk gelen compose servisleri: adı kaynağın adı, paketi ya da türü; ya da imaj adı türüyle aynı (postgres:16)."""
    keys = ({name, str(spec.get("kind") or "")} | via_names(spec)) - {""}
    out = []
    for rel, sv in services:
        image = str(sv.get("image") or "").split("@")[0].rsplit("/", 1)[-1].split(":")[0]
        if sv["name"] in keys or image in keys:
            ports = ", ".join(f"{p[0]}:{p[1]}" for p in sv.get("ports") or [] if p)   # dış:iç
            out.append(f"{sv['name']} ({rel}{': ' + ports if ports else ''})")
    return out


def view(rows: dict | None, only: str | None, infra: list[str], used: dict[str, set[str]], externals,
         code: dict[str, str], example: set[str], services: list[tuple[str, dict]], warns: list, file: str = FILE, planned=()) -> list[str]:
    """nightshift layout system: kaynak → infra paketi → kullanan paketler → ortam anahtarı → compose servisi; sapmalar."""
    if rows is None:
        if only:
            raise ValueError(f"{file} yok; --resource kayıttaki kaynağı arar")
        lines = [f"{file} yok. Kaynak olabilecek infra paketleri (türü ve anahtarları sen yaz):"]
        for pkg in infra:
            if pkg not in PROCESS:
                ext = externals(f"infra/{pkg}")
                lines.append(f"  {pkg}" + (f"   dış kütüphane: {', '.join(ext)}" if ext else ""))
        if code:
            lines.append(f"koddaki ortam anahtarları: {', '.join(sorted(code))}")
        return lines
    if only and only not in rows:
        raise ValueError(f"kaynak yok: {only} (kayıtta: {', '.join(rows) or 'boş'})")
    lines = []
    claimed = set()
    for name, spec in rows.items():
        if not isinstance(spec, dict):
            continue
        claimed |= set(_envs(spec))
        if only and name != only:
            continue
        head = f"{name}  {spec.get('kind') or '?'}"
        if _status(spec) == "removed":
            head += f"  KALDIRILDI (karar: {spec.get('decision') or '?'})"
        lines.append(head)
        for via in sorted(via_names(spec)) if isinstance(spec.get("via"), (str, list)) else []:
            ext = externals(f"infra/{via}") if via in infra else []
            lines.append(f"  paket    infra/{via}" + ("" if via in infra else " (planned)" if via in planned else " (envanterde yok)")
                         + (f"; dış kütüphane: {', '.join(ext)}" if ext else ""))
            users = sorted(used.get(f"infra/{via}", ()))
            if users:
                lines.append(f"  kullanan {', '.join(users)}")
        for e in _envs(spec):
            lines.append(f"  ortam    {e}: kod {code.get(e, 'okumuyor')}; örnek ortam {'var' if e in example else 'yok'}")
        if isinstance(spec.get("providers"), dict):
            lines.append("  sağlayıcı " + ", ".join(f"{k}: {v}" for k, v in spec["providers"].items()))
        if spec.get("note"):
            lines.append(f"  not      {spec['note']}")
        for c in compose_match(name, spec, services):
            lines.append(f"  compose  {c}")
    if not only:
        loose = sorted(set(code) - claimed)
        if loose:
            lines.append(f"kaynağa bağlı olmayan ortam anahtarları (ayar olabilir): {', '.join(loose)}")
    mine = [w for w in warns if not only or w[2].startswith(f"{only}:") or w[2].startswith(f"{only} ")]
    lines.append(f"sapma: {len(mine)}" if mine else "sapma yok")
    lines += [f"  [{r}] {where}: {msg}" for r, where, msg in mine]
    return lines
