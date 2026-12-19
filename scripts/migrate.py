"""layout migrate: eski kaynak, dağıtım, yüzey, göç ve owns yerlerini taşır.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import re
from pathlib import Path

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("migrate.bind(layout) çağrılmadı")
    return LAYOUT


def migrate(project: Path, dry: bool) -> list[str]:
    """layout migrate: (1) resources.yaml ve deploy bloğu system.yaml'a; (2) kimliği olmayan kararlara kimlik;
    (3) kaynak satırındaki decision bağı kararın resources alanına (bağ tek yön). Her şey önce bellekte hesaplanır ve
    doğrulanır, sonra yazılır; bir adım hata verirse hiçbir dosya değişmez."""
    sy, dc, parse = _lay().system(), _lay().decisions(), _lay().NIGHTSHIFT.parse_yaml
    out, writes = sy.plan(project, parse, _lay().deploymap())
    dpath, sy_path = project / dc.FILE, project / sy.FILE
    text = dpath.read_bytes().decode("utf-8-sig") if dpath.is_file() else ""   # CRLF korunur
    try:
        rows = dc.rows_of(text, parse)
    except ValueError as exc:
        raise ValueError(f"{dc.FILE} okunamadı ({exc}); hiçbir şey yazılmadı: düzelt, sonra yeniden nightshift layout migrate") from None
    new, assigned = dc.assign_ids(text, parse)
    rows = dc.rows_of(new, parse) if assigned else rows
    dicts = [d for d in rows if isinstance(d, dict)]
    base = writes.get(sy_path) or (sy.raw(sy_path) if sy_path.is_file() else None)
    sy_text = base
    res = ((parse(sy.body(sy_text)) or {}).get("resources") if sy_text else None) or {}
    links = [(n, spec["decision"]) for n, spec in (res.items() if isinstance(res, dict) else ()) if isinstance(spec, dict) and spec.get("decision")]
    moved, manual = [], [f"{i + 1}. öğe karar eşlemesi değil; elle düzelt" for i, d in enumerate(rows) if not isinstance(d, dict)]
    if links and dc.problems(dicts, None)[0]:
        manual.append(f"{', '.join(n for n, _ in links)}: karar kimlikleri bozuk ya da yinelenmiş (DC); önce onları düzelt, sonra yeniden migrate")
        links = []
    for name, ref in links:
        index, why = dc.resolve(rows, ref)
        if index is None:
            manual.append(f"{name}: {why}; kaynağı bağlayan karara resources: [{name}] yaz, satırdaki decision alanını sil")
            continue
        target = rows[index]
        try:
            n2 = dc.add_resource(new, index, name, parse)
            s2 = sy.drop_decision(sy_text, name, parse, _lay().deploymap(), dc)
        except ValueError as exc:
            manual.append(str(exc))
            continue
        new, sy_text = n2, s2
        note = "" if dc.status(target) not in ("superseded", "open") else f" (uyarı: {dc.label(target)} açık ya da yerine geçilmiş; geçerli karara bağla)"
        moved.append(f"{name} -> {dc.label(target)}{note}")
    if assigned:
        out.append(f"{dc.FILE}: kimlik: " + ", ".join(assigned))
    if moved:
        out.append("kaynak bağı karara (resources): " + "; ".join(moved))
    out += [f"elle: {m}" for m in manual]
    if new != text:
        writes[dpath] = new
    if sy_text != base:
        writes[sy_path] = sy_text
    move, mnotes = migration_move(project, writes)
    smove, snotes = surface_move(project, writes)
    move = smove + move
    out += snotes + mnotes + owns_move(project, writes)
    if not writes and not move:
        return out or [f"taşınacak bir şey yok ({sy.OLD_RESOURCES}, {sy.MANIFEST} deploy bloğu, kimliksiz karar, kaynak satırında karar, paket içinde göç ya da data.yaml varken owns yok)"]
    if dry:
        return ["--dry-run: aşağıdakiler yapılacak, hiçbir şey yazılmadı"] + out
    apply_writes(writes, move)
    done = sorted(str(p.relative_to(project)) for p in writes) + [f"{a.relative_to(project).as_posix()} -> {b.relative_to(project).as_posix()}" for a, b in move]
    return out + ["yazıldı: " + ", ".join(done) + "; sonra nightshift layout check"]


def surface_move(project: Path, writes: dict) -> tuple[list[tuple[Path, Path]], list[str]]:
    """layout migrate: HTTP kapılarını interface/<kapı> altından interface/http/<kapı> altına taşır.
    cli, events ve http çekirdeği yerinde kalır. İki yerde birden duran kapı varsa hiçbir kapı taşınmaz."""
    if not _lay().has_manifest(project):
        return [], []
    try:
        cfg = _lay().load(project)
    except _lay().LayoutError:
        return [], []
    if cfg.ts or not cfg.src.is_dir():
        return [], []
    both, moves = [], []
    for name in sorted(_lay().HTTP_DOORS):
        src, dst = cfg.src / "interface" / name, cfg.src / "interface" / "http" / name
        if not src.is_dir():
            continue
        if dst.exists():
            both.append(name)
        else:
            moves.append((src, dst))
    if both:
        return [], [f"elle: interface/{{{', '.join(both)}}} hem eski yerde hem interface/http altında; yüzey taşınmadı"]
    if not moves:
        return [], []
    pat = re.compile(r"\bapp\.interface\.(%s)\b" % "|".join(src.name for src, _ in moves))
    for path in sorted(cfg.src.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        old = path.read_text(encoding="utf-8")
        new = pat.sub(r"app.interface.http.\1", old)
        if new != old:
            writes[path] = new
    return moves, ["HTTP kapıları interface/http/<kapı> altına: " + ", ".join(src.name for src, _ in moves)]


def owns_move(project: Path, writes: dict) -> list[str]:
    """layout migrate (5): arch/data.yaml varsa architecture.yaml owns'u oraya taşınır (sahipliğin tek yeri); her anahtar
    kendi varlığı olur (`{feature: <ad>}`; alanı olmadığı için kıyasa girmez). Yazılacak metinler yeniden okunup
    doğrulanır: owns dışında bir şey değişecekse ya da sahibi belirsiz anahtar varsa hiçbir şey yazılmaz ("elle")."""
    dmod, parse = _lay().datamodel(), _lay().NIGHTSHIFT.parse_yaml
    dpath, mpath = project / dmod.FILE, _lay().manifest_path(project)
    if not dpath.is_file() or not mpath.is_file():
        return []
    mtext = writes.get(mpath) or mpath.read_text(encoding="utf-8")
    dtext = writes.get(dpath) or dpath.read_text(encoding="utf-8")
    try:
        mdata, data = parse(mtext) or {}, parse(dtext) or {}
    except ValueError as exc:
        return [f"elle: {_lay().MANIFEST} ya da {dmod.FILE} okunamadı ({exc}); owns taşınmadı"]
    owns = mdata.get("owns")
    if not owns or not isinstance(owns, dict):
        return []
    have = {k: (n, s.get("feature")) for n, s in dmod.entities(data).items() for k in dmod.keys_of(n, s)}
    new: dict[str, str] = {}
    notes = []
    for feat, keys in owns.items():
        if not isinstance(keys or [], list):
            notes.append(f"elle: owns.{feat} liste olmalı ([tablo, ...])")
            continue
        for key in map(str, keys or []):
            if not dmod.NAME.match(key):
                notes.append(f"elle: '{key}' varlık ve modül adı olamaz (küçük harf, rakam ve _): modülü ve owns'taki adını yeniden adlandır, sonra yeniden migrate")
                continue
            if key in have and not have[key][1]:
                notes.append(f"elle: '{key}' {dmod.FILE}'da {have[key][0]} varlığında ama feature yok; feature: {feat} yaz")
                continue
            owner = have[key][1] if key in have else new.get(key)
            if owner is None:
                new[key] = str(feat)
            elif owner != str(feat):
                notes.append(f"elle: '{key}' iki sahipli ({owner} ve {feat}); sahibi seç")
    if notes:
        return notes + ["owns taşınmadı: önce yukarıdakileri düzelt, sonra yeniden nightshift layout migrate"]
    body = dtext if dtext.endswith("\n") or not dtext else dtext + "\n"
    head = re.compile(r"(?m)^entities:[ \t]*(?:\{\})?[ \t]*(?:#[^\n]*)?$")
    if len(re.findall(r"(?m)^entities\s*:", body)) > 1:
        return [f"elle: {dmod.FILE}'da entities iki kez yazılmış; owns taşınmadı"]
    body = head.sub("entities:", body, count=1) if head.search(body) else body + "entities:\n"
    dnew = body + "".join(f"  {k}: {{feature: {f}}}\n" for k, f in new.items())
    mt = mtext if mtext.endswith("\n") else mtext + "\n"
    block = re.compile(r"(?m)^(?:# Veri sahipliği[^\n]*\n)?owns:[^\n]*\n(?:[ \t]+[^\n]*\n|[ \t]*\n(?=[ \t]))*")
    mnew = block.sub("", mt, count=1)
    def same(text: str, want) -> bool:
        try:
            return want(parse(text) or {})
        except ValueError:
            return False
    m_ok = same(mnew, lambda d: d == {k: v for k, v in mdata.items() if k != "owns"})
    d_ok = same(dnew, lambda d: dmod.entities(d) == {**dmod.entities(data), **{k: {"feature": f} for k, f in new.items()}})
    feats = list((mdata.get("inventory") or {}).get("features") or []) + list((mdata.get("planned") or {}).get("features") or [])
    if d_ok and len(dmod.problems(parse(dnew) or {}, feats)) > len(dmod.problems(data, feats)):
        return [f"elle: owns taşınırsa {dmod.FILE} yeni biçim hatası verir (ör. aynı tablo iki varlıkta); nightshift layout check'e bak, owns'u elle taşı"]
    if not (m_ok and d_ok):
        bad = " ve ".join(x for x, ok in ((f"{_lay().MANIFEST} owns bloğu", m_ok), (f"{dmod.FILE} entities", d_ok)) if not ok)
        return [f"elle: owns güvenle taşınamadı ({bad} beklenmedik biçimde yazılmış); anahtarları {dmod.FILE}'a "
                "elle taşı ({feature: <sahip>}), sonra owns'u sil"]
    writes[mpath] = mnew
    if dnew != dtext:
        writes[dpath] = dnew
    return [f"sahiplik: {_lay().MANIFEST} owns -> {dmod.FILE} ({len(new)} yeni varlık; alanlarını yaz, alanı olmayan varlık kıyasa girmez; "
            "repo modülünü modelin varlığına bağlamak istersen onun modules'una taşı)"]


def apply_writes(writes: dict, move: list[tuple[Path, Path]]) -> None:
    """migrate'in yazımları ve göç klasörü taşıması; yarıda kalırsa (herhangi bir hata) yazılanlar eski hâline, klasör
    yerine döner ve ValueError atılır."""
    old = {path: path.read_bytes() if path.is_file() else None for path in writes}
    moved: list[tuple[Path, Path]] = []
    done: list[Path] = []
    try:
        for path, body in writes.items():   # önce yazılır, sonra taşınır, en son silinir
            if body is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                done.append(path)   # yarıda kesilen yazım da geri alınır
                path.write_text(body, encoding="utf-8")
        for src_dir, dst_dir in move:
            src_dir.rename(dst_dir)
            moved.append((src_dir, dst_dir))
        for path, body in writes.items():
            if body is None:
                path.unlink()
                done.append(path)
    except Exception as exc:
        for src_dir, dst_dir in reversed(moved):
            dst_dir.rename(src_dir)
        left = []
        for path in done:
            try:
                if old[path] is None:
                    path.unlink(missing_ok=True)
                elif path.read_bytes() != old[path]:   # açılamayan dosya zaten değişmedi
                    path.write_bytes(old[path])
            except OSError:
                left.append(path.name)
        raise ValueError(f"taşıma yarıda kaldı ({exc}); " + (f"geri alınamayan: {', '.join(left)}; elle düzelt" if left else
                         "her şey eski hâline döndü, hiçbir dosya değişmedi")) from None
    for _, dst_dir in move:   # eski iskeletin boş paket dosyası: göç klasörü paket değildir
        init = dst_dir / "__init__.py"
        if init.is_file() and not init.read_text(encoding="utf-8").strip():
            init.unlink()


def migration_move(project: Path, writes: dict) -> tuple[list[tuple[Path, Path]], list[str]]:
    """layout migrate (4): paket içindeki göç klasörü (infra/<paket>/migrations) src ve tests ile aynı seviyeye
    (migrations/) taşınır; geçerli alembic.ini (migration_root'un bulduğu, yoksa uygulama klasöründe yeni) yeni yeri
    gösterir. Yalnız tek göç klasörü varsa ve hedef boşsa taşınır; değilse elle notu döner. ini metni writes'a girer."""
    if not _lay().has_manifest(project):
        return [], []
    try:
        cfg = _lay().load(project)
    except _lay().LayoutError:
        return [], []
    found = _lay().inner_migration_dirs(cfg)
    if not found:
        return [], []
    rel = lambda p: p.relative_to(project.resolve()).as_posix()
    dst = _lay().app_home(cfg) / "migrations"
    if len(found) > 1:
        return [], [f"elle: birden çok göç klasörü var ({', '.join(rel(f) for f in found)}); birini {rel(dst)}/ yap, alembic.ini'yi ona göster"]
    if dst.exists():
        return [], [f"elle: {rel(dst)} zaten var; {rel(found[0])} içeriğini oraya birleştir"]
    ini = _lay().alembic_ini(cfg) or _lay().app_home(cfg) / "alembic.ini"
    if not ini.is_file():
        writes[ini] = _lay().alembic_ini_text(cfg, ini.parent)
        return [(found[0], dst)], [f"göçler: {rel(found[0])} -> {rel(dst)}; {rel(ini)} şablondan yazılır"]
    here = lambda target: "%(here)s" + ("" if target == "." else "/" + target)
    text = ini.read_text(encoding="utf-8")
    new = ini_set(text, "script_location", here(os.path.relpath(dst, ini.parent)))
    if new is None:
        return [], [f"elle: {rel(ini)} [alembic] bölümü yok; göçleri {rel(dst)}/'a taşı, script_location'ı ona göster"]
    srcdir = os.path.relpath(cfg.src.resolve().parent, ini.parent.resolve())
    pre, notes = ini_get(new, "prepend_sys_path"), []
    if pre is None or pre in ("", ".", srcdir, f"./{srcdir}"):   # yok ya da çalışma klasörüne göre: ini'ye göre yaz
        new = ini_set(new, "prepend_sys_path", here(srcdir))
    elif srcdir not in pre:
        notes.append(f"elle: {rel(ini)} prepend_sys_path ({pre}) kaynak klasörünü ({srcdir}) içermiyor; env.py uygulamayı içe alamazsa ekle")
    ver = ini_get(new, "version_locations")
    if ver is not None and ver.replace("%(here)s/", "") == os.path.relpath(found[0] / "versions", ini.parent.resolve()):
        new = ini_set(new, "version_locations", here(os.path.relpath(dst / "versions", ini.parent)))   # tek eski yol: yeniye
    elif ver is not None:   # birden çok yol: alembic yanlış yerde arar, sessizce göç görmez
        notes.append(f"elle: {rel(ini)} version_locations ({ver}) içinde eski yolu {rel(dst)}/versions yap, yoksa alembic göçleri görmez")
    writes[ini] = new
    return [(found[0], dst)], [f"göçler: {rel(found[0])} -> {rel(dst)}; {rel(ini)} yeni yeri gösterir"] + notes


def _alembic_span(text: str) -> tuple[int, int] | None:
    """alembic.ini [alembic] bölümünün gövdesi (başlıktan sonra, sonraki bölüme dek)."""
    head = re.search(r"(?m)^\[alembic\][ \t]*$", text)
    if head is None:
        return None
    nxt = re.search(r"(?m)^\[", text[head.end():])
    return head.end(), head.end() + (nxt.start() if nxt else len(text) - head.end())


def ini_get(text: str, key: str) -> str | None:
    """[alembic] bölümünde anahtarın değeri; yoksa None."""
    span = _alembic_span(text)
    m = re.search(rf"(?m)^{re.escape(key)}[ \t]*=[ \t]*(.*?)[ \t]*$", text[span[0]:span[1]]) if span else None
    return m.group(1) if m else None


def ini_set(text: str | None, key: str, value: str) -> str | None:
    """alembic.ini [alembic] bölümünde anahtarı yazar (varsa değiştirir, yoksa bölüm başlığının altına ekler); bölüm
    yoksa None. Öteki bölümlere dokunmaz."""
    span = _alembic_span(text) if text is not None else None
    if span is None:
        return None
    body, line = text[span[0]:span[1]], f"{key} = {value}"
    body, n = re.subn(rf"(?m)^{re.escape(key)}[ \t]*=.*$", lambda _: line, body, count=1)
    if not n:
        body = "\n" + line + body
    return text[:span[0]] + body + text[span[1]:]

