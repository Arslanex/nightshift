"""Kök mimari: arch/system.yaml, insan onaylı niyet. Bugün iki bölüm taşır: resources (dış kaynaklar, eski
arch/resources.yaml) ve deploy (dağıtım senaryosu, eski architecture.yaml deploy bloğu). Dosya isteğe bağlıdır; varsa
bu iki bilginin tek yeridir. Biçim: docs/arch-files.md#archsystemyaml. Satır işleri deploymap'in blok yardımcılarıyla
yapılır (dm parametresi)."""
import re
from pathlib import Path

FILE = "arch/system.yaml"
OLD_RESOURCES = "arch/resources.yaml"
MANIFEST = "arch/architecture.yaml"
SECTIONS = ("resources", "deploy")
HEAD = "# Kök mimari: insan onaylı niyet. Dış kaynaklar ve dağıtım senaryosu burada durur (docs/arch-files.md#archsystemyaml).\n"
MARK = re.compile(r"\A(\s*#[^\n]*\n)*\s*---[ \t]*\n")   # yorumlar ve belge işareti
_TOP = re.compile(r"(?m)^[\"']?([A-Za-z_][\w-]*)[\"']?\s*:")


def raw(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")   # BOM soyulur


def body(text: str) -> str:
    """Okuyucuya verilecek metin: baştaki yorumlar ve belge işareti soyulur."""
    return MARK.sub("", text)


def tops(text: str) -> list[str]:
    return _TOP.findall(text)


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """Bölümler ve okunamadıysa nedeni. Dosya yoksa (None, None)."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        text = body(raw(path))
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"okunamadı: {exc}"
    keys = tops(text)
    twice = sorted({t for t in keys if keys.count(t) > 1})
    if twice:   # okuyucu yinelenen anahtarda yalnız sonuncuyu görür
        return None, f"bölüm birden çok kez yazılmış: {', '.join(twice)}"
    try:
        data = parse(text)
    except Exception as exc:  # noqa: BLE001
        return None, f"okunamadı: {exc}"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, f"kök bir eşleme olmalı ({', '.join(SECTIONS)})"
    extra = sorted(map(str, set(data) - set(SECTIONS)))
    if extra:
        return None, f"bilinmeyen bölüm: {', '.join(extra)}; bölümler: {', '.join(SECTIONS)}"
    return data, None


def manifest_has_deploy(project: Path, dm) -> bool:
    path = project / MANIFEST
    return path.is_file() and dm.block_span(body(raw(path)).splitlines(keepends=True), "deploy") is not None


def errors(project: Path, parse, dm) -> list[tuple[str, str, str]]:
    """SY (hata): system.yaml okunamıyor ya da bir bilgi iki yerde duruyor (tek kaynak)."""
    if not (project / FILE).is_file():
        return []
    data, bad = read(project, parse)
    if bad:
        return [("SY", FILE, bad)]
    out = []
    if (project / OLD_RESOURCES).is_file():
        out.append(("SY", OLD_RESOURCES, f"{FILE} varken dış kaynaklar orada durur; bu dosya iki kaynak demektir: nightshift layout migrate"))
    if manifest_has_deploy(project, dm):
        out.append(("SY", MANIFEST, f"{FILE} varken deploy bloğu orada durur; architecture.yaml'daki blok iki kaynak demektir: nightshift layout migrate"))
    envs = None
    if isinstance(data.get("deploy"), dict):
        try:
            envs = list(dm.parse_spec(data["deploy"]).envs)   # yazılmamışsa senaryonun ortamları
        except ValueError:
            envs = None   # blok bozuksa P9 söyler; ortam denetimi atlanır
    rows = data.get("resources")
    for name, spec in (rows.items() if isinstance(rows, dict) else ()):
        prov = spec.get("providers") if isinstance(spec, dict) else None
        if prov is None:
            continue
        if not isinstance(prov, dict) or not all(isinstance(v, str) and v for v in prov.values()):
            out.append(("SY", FILE, f"{name}: providers ortam başına sağlayıcı adı olmalı ({{development: mailtrap, production: ses}})"))
            continue
        if envs is None:   # dağıtım kararı yok ya da bozuk: karşılaştırılacak ortam yok
            continue
        unknown = sorted(str(k) for k in prov if str(k) not in envs)
        if unknown:
            out.append(("SY", FILE, f"{name}: providers ortamı bildirilmemiş: {', '.join(unknown)} (ortamlar: {', '.join(envs)})"))
    return out


def deploy_source(project: Path, parse) -> tuple[Path, object]:
    """Deploy bloğunun durduğu dosya ve değeri (None: blok yok). system.yaml'da deploy varsa orası; yoksa eski yer
    (system.yaml varken eski yerdeki blok SY hatasıdır ama okunur, iletiler doğru dosyayı göstersin diye)."""
    path = project / FILE
    if path.is_file():
        data, bad = read(project, parse)
        if bad:
            raise ValueError(f"{FILE} {bad}")
        if (data or {}).get("deploy") is not None:
            return path, data["deploy"]
    manifest = project / MANIFEST
    if manifest.is_file():
        data = parse(body(raw(manifest))) or {}
        block = data.get("deploy") if isinstance(data, dict) else None
        if block is not None or not path.is_file():
            return manifest, block
    return (path if path.is_file() else manifest), None


def migrate(project: Path, parse, dry: bool, dm) -> list[str]:
    """resources.yaml'ı (bütün dosya, yorumlarıyla) ve architecture.yaml deploy bloğunu (hemen üstündeki yorumlarla)
    system.yaml'a taşır. Taşınamayan içerik varsa hiçbir şey yazmaz."""
    target = project / FILE
    old_res = project / OLD_RESOURCES
    manifest = project / MANIFEST
    if target.is_file():
        data, bad = read(project, parse)
        if bad:
            raise ValueError(f"{FILE} {bad}; önce düzelt")
        current, have = raw(target), set(data or {})
    else:
        current, have = HEAD, set()
    moves, out = [], []
    res_text = raw(old_res) if old_res.is_file() else None
    if res_text is not None:
        text = re.sub(r"(?m)^---[ \t]*\n", "", res_text)   # belge işareti taşınmaz
        keys = set(tops(body(text)))
        if keys - {"resources"}:
            raise ValueError(f"{OLD_RESOURCES} resources dışında üst anahtar taşıyor ({', '.join(sorted(keys - {'resources'}))}); elle düzelt, sonra taşı")
        if not keys and any(ln.strip() and not ln.lstrip().startswith("#") for ln in text.splitlines()):
            raise ValueError(f"{OLD_RESOURCES} resources: anahtarı olmadan içerik taşıyor; elle düzelt, sonra taşı")
        if keys and "resources" in have:
            raise ValueError(f"resources iki yerde: {OLD_RESOURCES} ve {FILE}; birini elle sil")
        parse(body(text))   # bozuk kayıt taşınmaz
        if text.strip():
            moves.append(text if text.endswith("\n") else text + "\n")
        out.append(f"{OLD_RESOURCES} -> {FILE} resources (dosyanın tamamı, yorumlarıyla)" if keys else f"{OLD_RESOURCES} boş; silinir")
    man_text = raw(manifest) if manifest.is_file() else None
    lines = man_text.splitlines(keepends=True) if man_text is not None else []
    span = dm.block_span(lines, "deploy", lead=True) if lines else None
    if span:
        if "deploy" in have:
            raise ValueError(f"deploy iki yerde: {MANIFEST} ve {FILE}; birini elle sil")
        dep = "".join(lines[span[0]:span[1]])
        dep = dep if dep.endswith("\n") else dep + "\n"
        moves.append(dep)
        out.append(f"{MANIFEST} deploy -> {FILE} deploy (üstündeki yorumlarla)")
    if not out:
        return [f"taşınacak bir şey yok ({OLD_RESOURCES} ve {MANIFEST} deploy bloğu yok)"]
    new = current + ("" if current.endswith("\n") else "\n") + "".join(moves)
    data = parse(body(new))
    if not isinstance(data, dict) or set(data) - set(SECTIONS):
        raise ValueError(f"taşıma sonrası {FILE} okunamadı; elle bak")
    if dry:
        return out + ["(yazılmadı: --dry-run)"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new, encoding="utf-8")
    if res_text is not None:
        old_res.unlink()
    if span:
        rest = "".join(lines[:span[0]]) + "".join(lines[span[1]:]).lstrip("\n")
        manifest.write_text(rest, encoding="utf-8")
    return out + [f"yazıldı: {FILE}; sonra nightshift layout check"]
