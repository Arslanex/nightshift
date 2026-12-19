"""Eski akış yerleşimini yeni klasör düzenine taşır.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re
from pathlib import Path

FLOWS_DIR = "arch/flows"
BASELINE = "arch/baseline.json"

_TOP_KEY = re.compile(r"""^(["']?)([A-Za-z_][\w.-]*)\1\s*:""")
_OLD_ID_END = r"(?!\w|\.\w)"   # kimlik burada biter: ardından harf ya da '.harf' gelmez (cümle sonu noktası serbest)


def _split_old_flows(feature: str, text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Eski tek dosyayı böl: (dosya başlığı, [(anahtar, satırlar)]). Bir anahtarın hemen üstündeki sütun-0 yorumları
    (aradaki boş satırlar dahil) o anahtara gider; içerden girintili yorum önceki bloğun parçasıdır. Dosyanın en üstünde,
    ilk anahtara boş satırla ayrılan yorum grubu başlıktır ve her yeni dosyaya yazılır. '──' ayraçları atılır."""
    lines = text.splitlines()
    keys = [(n, m.group(2)) for n, line in enumerate(lines) if (m := _TOP_KEY.match(line))]
    if not keys:
        raise ValueError(f"{FLOWS_DIR}/{feature}.yaml: akış anahtarı bulunamadı; elle taşı")
    for n, line in enumerate(lines):
        if line and not line[0].isspace() and not line.startswith("#") and not _TOP_KEY.match(line):
            raise ValueError(f"{FLOWS_DIR}/{feature}.yaml:{n + 1}: anlaşılmayan üst düzey satır; elle taşı")

    def lead_start(s: int, floor: int, cross_blank: bool) -> int:
        k = s
        while k > floor and (lines[k - 1].startswith("#") or (cross_blank and not lines[k - 1].strip())):
            k -= 1
        while k < s and not lines[k].strip():
            k += 1
        return k

    starts = [lead_start(s, keys[n - 1][0] + 1 if n else 0, n > 0) for n, (s, _) in enumerate(keys)]
    head = [x for x in lines[:starts[0]] if "──" not in x]
    while head and not head[-1].strip():
        head.pop()
    blocks = []
    for n, (s, key) in enumerate(keys):
        b = starts[n + 1] if n + 1 < len(keys) else len(lines)
        block = [x for x in lines[starts[n]:b] if "──" not in x]
        while block and not block[0].strip():
            block.pop(0)
        while block and not block[-1].strip():
            block.pop()
        blocks.append((key, block))
    return head, blocks


def migrate_flows(cfg) -> tuple[list[tuple[str, list[str]]], dict[str, str], list[str]]:
    """Eski düzen arch/flows/<feature>.yaml -> arch/flows/<feature>/<kavram>.yaml. Metin ve yorumlar korunur;
    anahtar 'kavram.ad' ise dosya <kavram>.yaml ve anahtar 'ad'; noktasız anahtar <feature>/<feature>.yaml'a gider
    (kimliği <feature>.<feature>.<ad> olur). Ara düzendeki alt klasörler (<feature>/<a>/<b>.yaml) <feature>/<a.b>.yaml
    olur; kimlikler değişmez. Önce bütün hedefler denetlenir, sonra yazılır (yarım kalmaz).
    Taban listesindeki eski yollar ve kimlikler çevrilir.
    Döner: [(eski dosya, [yeni dosyalar])], {eski kimlik: yeni kimlik} (yalnız değişenler), eski kimlik geçen dosyalar."""
    base = cfg.project / FLOWS_DIR
    plan: list[tuple[Path, dict[str, list[str]]]] = []
    renamed, paths = {}, {}
    for path in sorted(base.glob("*.yaml")) if base.is_dir() else []:
        feature = path.stem
        head, blocks = _split_old_flows(feature, path.read_text(encoding="utf-8"))
        files: dict[str, list[str]] = {}
        taken: set[tuple[str, str]] = set()
        for key, block in blocks:
            *concept, short = key.split(".")
            concept = concept or [feature]
            rel = f"{FLOWS_DIR}/{feature}/{'.'.join(concept)}.yaml"
            k = next(n for n, x in enumerate(block) if _TOP_KEY.match(x))
            m = _TOP_KEY.match(block[k])
            block[k] = short + block[k][m.end() - 1:]      # ':' ve sonrası korunur
            if (rel, short) in taken:
                raise ValueError(f"{path.relative_to(cfg.project).as_posix()}: '{key}' ve başka bir anahtar {rel} içinde "
                                 f"aynı ada ({short}) düşüyor; birini yeniden adlandır (hiçbir şey yazılmadı)")
            taken.add((rel, short))
            files.setdefault(rel, []).extend(([""] if files.get(rel) else []) + block)
            old_id, new_id = f"{feature}.{key}", f"{feature}.{'.'.join(concept)}.{short}"
            if old_id != new_id:
                renamed[old_id] = new_id
            paths[f"{path.relative_to(cfg.project).as_posix()}#{key}"] = f"{rel}#{short}"
        plan.append((path, {rel: head + ([""] if head else []) + body for rel, body in files.items()}))
    # Ara düzen (0.3.0): arch/flows/<feature>/<a>/<b>.yaml -> arch/flows/<feature>/<a.b>.yaml; içerik ve kimlik aynı.
    for path in sorted(base.glob("*/*/**/*.yaml")) if base.is_dir() else []:
        parts = path.relative_to(base).as_posix()[:-len(".yaml")].split("/")
        rel = f"{FLOWS_DIR}/{parts[0]}/{'.'.join(parts[1:])}.yaml"
        old = path.relative_to(cfg.project).as_posix()
        plan.append((path, {rel: path.read_text(encoding="utf-8").splitlines()}))
        paths[old] = rel
    targets = [rel for _, files in plan for rel in files]
    twice = sorted({rel for rel in targets if targets.count(rel) > 1})
    if twice:
        raise ValueError(f"iki eski dosya aynı yere düşüyor: {', '.join(twice)}; birini elle birleştir (hiçbir şey yazılmadı)")
    clash = sorted(rel for _, files in plan for rel in files if (cfg.project / rel).exists())
    if clash:
        raise ValueError(f"hedef dosya zaten var: {', '.join(clash)}; eski ve yeni düzen birlikte, önce birini kaldır (hiçbir şey yazılmadı)")
    moved = []
    for path, files in plan:
        for rel, body in files.items():
            dest = cfg.project / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(body).rstrip("\n") + "\n", encoding="utf-8")
        path.unlink()
        moved.append((path.relative_to(cfg.project).as_posix(), list(files)))
    for d in sorted((x for x in base.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True) if base.is_dir() else []:
        if d.parent != base and not any(d.iterdir()):
            d.rmdir()               # boşalan alt kavram klasörü
    if not moved:
        return [], {}, []
    pat = re.compile("|".join(rf"(?<![\w.]){re.escape(o)}{_OLD_ID_END}" for o in sorted(renamed, key=len, reverse=True))) \
        if renamed else None
    bl = cfg.project / BASELINE
    if bl.exists():
        rows = json.loads(bl.read_text(encoding="utf-8") or "[]")
        out = []
        for rule, where, msg in rows:
            file, sep, key = where.partition("#")
            where = paths.get(where) or (paths[file] + sep + key if file in paths else where)
            out.append((rule, where, pat.sub(lambda m: renamed[m.group(0)], msg) if pat else msg))
        bl.write_text(json.dumps(sorted(set(out)), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    refs = []
    if pat:
        for d in (cfg.project / "arch", cfg.project / ".claude" / "plan", cfg.project / ".claude" / "work"):
            for f in sorted(d.rglob("*")) if d.is_dir() else []:
                rel = f.relative_to(cfg.project).as_posix()
                derived = rel in ("arch/entries.yaml", "arch/auth.yaml", "arch/tests.yaml", "arch/runtime.yaml", BASELINE) \
                    or rel.startswith(("arch/packages/", FLOWS_DIR + "/"))
                if f.is_file() and f.suffix in (".yaml", ".md", ".json") and not derived \
                        and pat.search(f.read_text(encoding="utf-8", errors="ignore")):
                    refs.append(rel)
    return moved, renamed, refs

