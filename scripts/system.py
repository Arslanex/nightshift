"""Kök mimari: arch/system.yaml, insan onaylı niyet. Dört bölüm taşır: apps (uygulamalar), processes (süreçler),
resources (dış kaynaklar, eski arch/resources.yaml) ve deploy (dağıtım senaryosu, eski architecture.yaml deploy bloğu). Dosya isteğe bağlıdır; varsa
bu bilgilerin tek yeridir. Biçim: docs/arch-files.md#archsystemyaml. Satır işleri deploymap'in blok yardımcılarıyla
yapılır (dm parametresi)."""
import re
from pathlib import Path

FILE = "arch/system.yaml"
OLD_RESOURCES = "arch/resources.yaml"
MANIFEST = "arch/architecture.yaml"
SECTIONS = ("apps", "processes", "resources", "deploy")
STANDARDS = ("backend", "frontend")
DB_KIND = {"postgres": "sql", "postgresql": "sql", "mysql": "sql", "mariadb": "sql", "sqlite": "sql",
           "mongo": "nosql", "mongodb": "nosql", "dynamodb": "nosql", "firestore": "nosql"}
HEAD = "# Kök mimari: insan onaylı niyet. Uygulamalar, süreçler, dış kaynaklar ve dağıtım senaryosu burada durur (docs/arch-files.md#archsystemyaml).\n"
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


def plan(project: Path, parse, dm) -> tuple[list[str], dict[Path, str | None]]:
    """resources.yaml'ın (bütün dosya, yorumlarıyla) ve architecture.yaml deploy bloğunun (hemen üstündeki yorumlarla)
    system.yaml'a taşınması: (iletiler, yazılacaklar: yol -> yeni metin, None silinir). Hiçbir şey yazmaz;
    taşınamayan içerik varsa ValueError."""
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
    moves, out, writes = [], [], {}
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
        writes[old_res] = None
    man_text = raw(manifest) if manifest.is_file() else None
    lines = man_text.splitlines(keepends=True) if man_text is not None else []
    span = dm.block_span(lines, "deploy", lead=True) if lines else None
    if span:
        if "deploy" in have:
            raise ValueError(f"deploy iki yerde: {MANIFEST} ve {FILE}; birini elle sil")
        dep = "".join(lines[span[0]:span[1]])
        moves.append(dep if dep.endswith("\n") else dep + "\n")
        out.append(f"{MANIFEST} deploy -> {FILE} deploy (üstündeki yorumlarla)")
        writes[manifest] = "".join(lines[:span[0]]) + "".join(lines[span[1]:]).lstrip("\n")
    if not out:
        return [], {}
    new = current + ("" if current.endswith("\n") else "\n") + "".join(moves)
    data = parse(body(new))
    if not isinstance(data, dict) or set(data) - set(SECTIONS):
        raise ValueError(f"taşıma sonrası {FILE} okunamadı; elle bak")
    writes[target] = new
    return out, writes


def drop_decision(text: str, name: str, parse, dm, dc) -> str:
    """resources bölümünde name kaynağının satırından decision alanını siler (akış eşlemesi ya da girintili blok).
    Sonuç yeniden okunur: yalnız o alan gitmiş olmalı; değilse ya da satır tanınmazsa ValueError."""
    before = (parse(body(text)) or {}).get("resources") or {}
    lines = text.splitlines(keepends=True)
    span = dm.block_span(lines, "resources")
    if span is None or not isinstance(before.get(name), dict):
        raise ValueError(f"{FILE}: {name} kaynağı bulunamadı")
    child = next((len(ln) - len(ln.lstrip()) for ln in lines[span[0] + 1:span[1]]
                  if ln.strip() and not ln.lstrip().startswith("#")), None)
    head = re.compile(rf"^ {{{child}}}[\"']?{re.escape(name)}[\"']?\s*:(.*)$") if child else None
    new = None
    for k in range(span[0] + 1, span[1]):
        m = head.match(lines[k].rstrip("\r\n")) if head else None
        if not m:
            continue
        code, _ = dc.split_comment(m.group(1))
        if "{" in code:
            val = r"(\"[^\"]*\"|'[^']*'|[^,}#]+?)"
            cand = re.sub(rf"(\{{\s*|,\s*)decision\s*:\s*{val}\s*(,\s*|(?=\}}))",
                          lambda mm: mm.group(1) if mm.group(1).startswith("{") else (", " if mm.group(3) else ""), lines[k], count=1)
            new = lines[:k] + [cand] + lines[k + 1:]
        else:
            for j in range(k + 1, span[1]):
                ln = lines[j]
                if ln.strip() and not ln.lstrip().startswith("#") and len(ln) - len(ln.lstrip()) <= child:
                    break
                if re.match(r"^\s+decision\s*:", ln):
                    new = lines[:j] + lines[j + 1:]
                    break
        break
    if new is None:
        raise ValueError(f"{FILE}: {name} satırında decision alanı tanınmadı; elle sil")
    out = "".join(new)
    after = (parse(body(out)) or {}).get("resources") or {}
    want = {n: ({k: v for k, v in spec.items() if k != "decision"} if n == name else spec) for n, spec in before.items()}
    if after != want:
        raise ValueError(f"{FILE}: {name} satırında decision alanı güvenle silinemedi; elle sil")
    return out




def names(v) -> list[str]:
    return [str(v)] if isinstance(v, str) else [str(x) for x in v] if isinstance(v, list) else []


def section(data: dict, key: str) -> dict:
    v = data.get(key)
    return v if isinstance(v, dict) else {}


def _apps(project: Path, apps, errors: list, warns: list) -> dict:
    """apps satırları; geçerli (eşleme olan) satırlar döner."""
    if apps is not None and not isinstance(apps, dict):
        errors.append("apps bir eşleme olmalı (ad: {standard, dir})")
        return {}
    good = {}
    for name, spec in (apps or {}).items():
        if not isinstance(spec, dict):
            errors.append(f"apps.{name}: {{standard: backend|frontend, dir: <klasör>}} olmalı")
            continue
        good[name] = spec
        if str(spec.get("standard") or "") not in STANDARDS:
            errors.append(f"apps.{name}: standard {spec.get('standard')!r} geçersiz ({', '.join(STANDARDS)})")
        unknown = sorted(set(map(str, spec)) - {"standard", "dir", "arch", "repo", "plan"})
        if unknown:
            errors.append(f"apps.{name}: bilinmeyen alan {', '.join(unknown)} (standard, dir, arch, repo, plan)")
        if "plan" in spec and spec["plan"] is not True:
            errors.append(f"apps.{name}: plan yalnız true olabilir (planın mimarisi olarak seçilen tek uygulama)")
        elif spec.get("plan") and spec.get("repo"):
            errors.append(f"apps.{name}: plan: true ayrı depodaki (repo) uygulamada olmaz")
        elif spec.get("plan") and str(spec.get("standard") or "") != "backend":
            errors.append(f"apps.{name}: plan: true yalnız kaynak haritalı (backend) uygulamada olur")
        d = str(spec.get("dir") or ".")
        if not spec.get("repo") and not (project / d).is_dir():
            warns.append(f"apps.{name}: klasör yok: {d}")
    warns += [rooted_warning(n) for n in rooted(good)]
    chosen = sorted(n for n, s in good.items() if s.get("plan") is True)
    if len(chosen) > 1:
        errors.append(f"apps: plan: true birden çok uygulamada ({', '.join(chosen)}); plan tek uygulamanın mimarisini kullanır")
    return good


def rooted(apps: dict) -> list[str]:
    """Aynı depoda başka uygulama varken kökte (dir ".") duran uygulamalar: dağıtım her uygulamaya bir klasör ister
    (deploy apps), kökteki uygulama listeye giremez."""
    local = {n: str(s.get("dir") or ".").strip("/") or "." for n, s in apps.items() if isinstance(s, dict) and not s.get("repo")}
    return [n for n, d in local.items() if d == "."] if len(local) > 1 else []


def rooted_warning(name: str) -> str:
    return (f"apps.{name}: kökteki uygulama aynı depodaki başka uygulamayla dağıtılamaz (dağıtım her uygulamaya bir klasör "
            "ister). Kod yazılmadıysa iskeleti silip kendi klasörüne yeniden kur (backend: nightshift layout init backend --root "
            "backend/src/app); "
            "kod varsa uygulamayı kendi klasörüne taşı ve architecture.yaml root'unu güncelle")


def runs_known(src: Path, run: str, packages: set[str]) -> bool:
    """runs girdisi envanter ya da planned paketi, ya da kaynak kökünde duran bir klasör (worker, interface/http gibi)."""
    run = run.strip("/")
    return run in packages or (src / run).is_dir()


def _processes(src: Path, procs, apps: dict, raw_apps: dict, multi: bool, packages: set[str], errors: list, warns: list) -> dict:
    if procs is not None and not isinstance(procs, dict):
        errors.append("processes bir eşleme olmalı (ad: {app, runs, calls})")
        return {}
    good = {}
    for name, spec in (procs or {}).items():
        if not isinstance(spec, dict):
            errors.append(f"processes.{name}: {{app, runs: [<katman/paket>], calls: [<süreç>]}} olmalı")
            continue
        good[name] = spec
        unknown = sorted(set(map(str, spec)) - {"app", "runs", "calls", "secrets"})
        if unknown:
            errors.append(f"processes.{name}: bilinmeyen alan {', '.join(unknown)} (app, runs, calls, secrets)")
        got = spec.get("secrets")
        if got is not None and not (isinstance(got, list) and all(isinstance(x, str) for x in got)):
            errors.append(f"processes.{name}: secrets alan adlarının listesi olmalı")
        app = spec.get("app")
        if raw_apps and app is not None and str(app) not in raw_apps:
            errors.append(f"processes.{name}: app {app} apps'te yok")
        if multi and app is None:
            errors.append(f"processes.{name}: çok uygulamalı depoda app yazılmalı ({', '.join(apps)})")
        for c in names(spec.get("calls")):
            if c not in procs:
                errors.append(f"processes.{name}: calls {c} processes'te yok")
        if not multi:
            for r in names(spec.get("runs")):
                if not runs_known(src, r, packages):
                    warns.append(f"processes.{name}: runs {r} envanterde, planned'da ya da depoda yok")
    return good


def _evidence(procs: dict, apps: dict, multi: bool, runtime: set[str]) -> list[str]:
    """Bildirilen süreçler ile koddan türetilen süreç adları (arch/runtime.yaml). Kod yalnız backend'den türetilir."""
    def backend(spec: dict) -> bool:
        app = apps.get(str(spec.get("app")))
        return not multi or app is None or app.get("standard") == "backend"
    mine = {n for n, sp in procs.items() if backend(sp)}
    where = f"arch/runtime.yaml: {', '.join(sorted(runtime)) or 'süreç yok'}"
    out = [f"processes.{n}: kodda bu adla süreç yok ({where}); adı koddakiyle eşle ya da süreci aç "
           "(giriş dosyası, sonra nightshift layout facts)" for n in sorted(mine - runtime)]
    out += [f"kodda süreç var ama processes'te yok: {n} (arch/runtime.yaml); processes'e ekle" for n in sorted(runtime - set(procs))]
    return out


def product_problems(project: Path, parse, dm) -> tuple[list[str], list[str]]:
    """Kök arch/system.yaml'ın tek başına denetimi (kökte mimari bildirimi yok, yalnız uygulamalarda var): (hatalar, uyarılar)."""
    if not (project / FILE).is_file():
        return [], []
    errs, warns = [m for _, _, m in errors(project, parse, dm)], []
    data, bad = read(project, parse)
    if not bad and data:
        _apps(project, data.get("apps"), errs, warns)
    return errs, warns


def map_problems(project: Path, src: Path, data: dict, packages: set[str], runtime: set[str] | None,
                 profile: str | None) -> tuple[list[str], list[str]]:
    """apps, processes ve kaynak türü denetimi: (hatalar, uyarılar). src: kaynak kökü (runs klasörleri);
    runtime: koddan türetilen süreç adları (None: arch/runtime.yaml yok, karşılaştırma yapılmaz)."""
    errors, warns = [], []
    apps = _apps(project, data.get("apps"), errors, warns)
    multi = len(apps) > 1
    procs = _processes(src, data.get("processes"), apps, section(data, "apps"), multi, packages, errors, warns)
    if "processes" in data and runtime is not None:
        warns += _evidence(procs, apps, multi, runtime)
    if profile in ("sql", "nosql"):
        for name, spec in section(data, "resources").items():
            if not isinstance(spec, dict) or str(spec.get("status") or "active").lower() == "removed":
                continue
            kind = DB_KIND.get(str(spec.get("kind") or "").lower())
            if kind and kind != profile:
                errors.append(f"resources.{name}: kind {spec.get('kind')} veritabanı profiliyle ({profile}) uyuşmuyor")
    return errors, warns


def _reach(uses: dict[str, set[str]], runs: list[str]) -> set[str]:
    seen, todo = set(), [r.strip("/") for r in runs]
    while todo:
        pkg = todo.pop()
        if pkg not in seen:
            seen.add(pkg)
            todo += sorted(uses.get(pkg, ()))
    return seen


def mermaid(apps: dict, procs: dict, rows: dict, uses: dict[str, set[str]], vias) -> list[str]:
    """Sistem haritası (Mermaid): uygulamalar, süreçler, kaynaklar; süreçler arası çağrı (niyet, düz ok) ve süreçten
    kaynağa türetilen bağ (kesik ok: runs paketlerinden import zinciri kaynağın infra paketine ulaşıyor)."""
    ids: dict[tuple[str, str], str] = {}
    def nid(kind: str, name: str) -> str:   # sıra numaralı kimlik: a-b ile a_b çakışmaz
        return ids.setdefault((kind, name), f"{kind}{len(ids)}")
    def label(text: str) -> str:
        return '"' + str(text).replace("&", "#amp;").replace('"', "#quot;").replace("<", "#lt;").replace(">", "#gt;") + '"'
    out = ["flowchart LR"]
    single = next(iter(apps)) if len(apps) == 1 else ""
    groups: dict[str, list[str]] = {}
    for n, sp in procs.items():
        groups.setdefault(str(sp.get("app") or single), []).append(n)
    for app in list(apps) + [a for a in groups if a not in apps]:
        pad = "    " if app else "  "
        if app:
            spec = apps.get(app) or {}
            head = "%s (%s, %s)" % (app, spec.get("standard", "?"), spec.get("dir", "."))
            out.append(f"  subgraph {nid('a', app)}[{label(head)}]")
        for n in groups.get(app, []):
            runs = ", ".join(names(procs[n].get("runs")))
            out.append(f"{pad}{nid('p', n)}[{label(n)[:-1]}" + (f"<br/>{label(runs)[1:-1]}" if runs else "") + '"]')
        if app:
            out.append("  end")
    for n, sp in rows.items():
        removed = str(sp.get("status") or "").lower() == "removed"
        text = "%s: %s" % (n, sp.get("kind", "?")) + (" (kaldırıldı)" if removed else "")
        out.append(f"  {nid('r', n)}[({label(text)})]")
    for n, sp in procs.items():
        for c in names(sp.get("calls")):
            if c in procs:
                out.append(f"  {nid('p', n)} --> {nid('p', c)}")
        seen = _reach(uses, names(sp.get("runs")))
        for r, rs in rows.items():
            if any(f"infra/{v}" in seen for v in vias(rs)):
                out.append(f"  {nid('p', n)} -.-> {nid('r', r)}")
    return out


def add_row(text: str, name: str, row: str, parse, dm) -> str:
    """resources bölümüne bir satır ekler (bölüm yoksa açar); bölüm tek satırda yazılmışsa ValueError."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    span = dm.block_span(lines, "resources")
    if span is None:
        lines += ["resources:\n", f"  {name}: {row}\n"]
    elif re.match(r"^resources\s*:\s*(\{\s*\}|\[\s*\]|null|~)?\s*(#.*)?$", lines[span[0]].rstrip("\r\n")):
        lines[span[0]] = "resources:\n"
        child = next((ln for ln in lines[span[0] + 1:span[1]] if ln.strip() and not ln.lstrip().startswith("#")), "  ")
        indent = child[:len(child) - len(child.lstrip())] or "  "
        end = span[1]
        while end > span[0] + 1 and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, f"{indent}{name}: {row}\n")
    else:
        raise ValueError(f"{FILE}: resources bölümü tek satırda yazılmış; satıra aç, sonra yeniden koş")
    return "".join(lines)
