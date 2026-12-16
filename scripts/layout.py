#!/usr/bin/env python3
"""nightshift layout: kapalı yerleşim ve katman denetçisi (backend ve frontend için tek motor).

Projenin arch/architecture.yaml dosyası + standards/<standart>/core.yaml (+ profil) okunur.
  check              yerleşim, ad ve import kurallarını denetler (hata varsa çıkış 1)
  scaffold K A       K katmanında A paketini doğru yerde ve doğru dosyalarla açar, envantere yazar
  init STANDART      architecture.yaml ve (varsa) çalışma zamanı dosyalarını kurar
Yalnız stdlib. Test: --self-test
"""
from __future__ import annotations

import argparse
import ast
import base64
import copy
import hashlib
import importlib.machinery
import importlib.util
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"
MANIFEST = "arch/architecture.yaml"   # kalıcı mimari: arch/ (architecture.yaml, flows/, decisions.yaml, baseline.json)
LEGACY_MANIFEST = "architecture.yaml"  # eski konum: yalnız okunur
FLOWS_DIR = "arch/flows"


def manifest_path(project: Path) -> Path:
    new, old = project / MANIFEST, project / LEGACY_MANIFEST
    return old if not new.exists() and old.exists() else new


def has_manifest(project: Path) -> bool:
    return (project / MANIFEST).exists() or (project / LEGACY_MANIFEST).exists()


class LayoutError(Exception):
    pass


def load_nightshift():
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(PKG / "bin" / "nightshift"))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


NIGHTSHIFT = load_nightshift()
glob_match = NIGHTSHIFT.glob_match


def read_yaml(path: Path) -> dict:
    try:
        return NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as exc:
        raise LayoutError(f"{path}: okunamadı: {exc}")


# ── Yapılandırma ─────────────────────────────────────────────────────────────────────────────
class Cfg:
    def __init__(self, project: Path, manifest: dict, core: dict, profile: dict):
        self.project, self.manifest, self.core, self.profile = project, manifest, core, profile
        self.std = manifest["standard"]
        self.src = project / manifest["root"]
        self.pkgname = self.src.name
        self.layers = core.get("layers") or {}
        self.inventory = {k: list(v or []) for k, v in (manifest.get("inventory") or {}).items()}
        # planlı paket: tasarımda öngörülen, kodu henüz açılmamış (tahmin; scaffold envantere taşır)
        self.planned = {k: list(v or []) for k, v in (manifest.get("planned") or {}).items()}
        self.confine = {**(core.get("confine") or {}), **(profile.get("confine") or {}), **(manifest.get("confine") or {})}
        self.units = core.get("units") or {}
        self.shapes = {**unit_shapes(self.units), **(core.get("shapes") or {}), **(profile.get("shapes") or {})}
        self.forbid_paths = list(core.get("forbid_paths") or []) + list(profile.get("forbid_paths") or [])
        self.allow_files = list(manifest.get("allow_files") or [])
        self.exceptions = list(manifest.get("exceptions") or [])
        self.exts = tuple(core.get("exts") or [])
        self.ts = core.get("language") == "ts"
        self.parse_yaml = NIGHTSHIFT.parse_yaml
        self.view = View(manifest.get("map"), manifest.get("layout"))
        self.mapped = self.view.mapped
        self.clashes: list[str] = []
        self.owns = manifest.get("owns") or {}   # data.yaml varsa load onun varlıklarından kurar
        self.data: dict | None = None             # arch/data.yaml (varsa; load okur)

    def real(self, rel: str) -> str:
        """Mantıksal yol -> diskteki yol (standart yerleşimde aynı). HTTP kapısı interface/http/<kapı> altındaysa orasıdır."""
        rel = self.view.real(rel)
        parts = rel.split("/")
        if (not self.mapped and len(parts) >= 2 and parts[0] == "interface" and parts[1] in HTTP_DOORS
                and (self.src / "interface" / "http" / parts[1]).exists()
                and not (self.src / "interface" / parts[1]).exists()):
            return "/".join(["interface", "http", *parts[1:]])
        return rel

    def show(self, text: str) -> str:
        """Çıktıdaki mantıksal dosya yollarını gerçek yollara çevirir (ajan doğru dosyayı açsın)."""
        return self.view.show(text, self.src.relative_to(self.project).as_posix())


class View:
    """Eşlemeli yerleşim (layout: mapped): projenin gerçek dosyaları nightshift'in mantıksal katman/paket yollarına bağlanır.
    map satırı: '<gerçek kalıp> <mantıksal kalıp>'; {name} bir yol parçasını yakalar, mantıksal '-' dosyayı yok sayar.
    İlk eşleşen satır kazanır; hiçbir satıra uymayan dosya gerçek yoluyla kalır (A1 olarak görünür)."""

    def __init__(self, rules, layout):
        self.mapped = layout == "mapped"
        if layout not in (None, "standard", "mapped"):
            raise LayoutError(f"{MANIFEST}: layout 'standard' ya da 'mapped' olmalı: {layout!r}")
        self.rules: list[tuple[re.Pattern, str, str]] = []
        for line in rules or []:
            bits = str(line).split()
            if len(bits) != 2:
                raise LayoutError(f"{MANIFEST}: map satırı '<gerçek> <mantıksal>' olmalı: {line!r}")
            src, dst = bits
            pat = "^" + re.escape(src).replace(r"\{name\}", r"(?P<name>[^/]+?)") + "$"
            self.rules.append((re.compile(pat), dst, src))
        self.to_real: dict[str, str] = {}
        self.to_logical: dict[str, str | None] = {}

    def logical(self, real: str) -> str | None:
        """Gerçek yol -> mantıksal yol; None: yok sayılan dosya."""
        if not self.mapped:
            return real
        if real in self.to_logical:
            return self.to_logical[real]
        for pat, dst, _ in self.rules:
            m = pat.match(real)
            if m:
                return None if dst == "-" else dst.replace("{name}", m.groupdict().get("name") or "")
        return real

    def real(self, rel: str) -> str:
        return self.to_real.get(rel, rel)

    def bind(self, reals: list[str]) -> tuple[list[str], list[str]]:
        """Var olan dosyaları eşler; (mantıksal yollar, çakışma notları)."""
        self.to_real.clear()
        self.to_logical.clear()
        out, clashes = [], []
        for real in reals:
            rel = self.logical(real)
            if rel is not None and rel in self.to_real and self.to_real[rel] != real:
                clashes.append(f"{real} ve {self.to_real[rel]} aynı yere eşleniyor: {rel}")
                rel = real
            self.to_logical[real] = rel
            if rel is not None:
                self.to_real[rel] = real
                out.append(rel)
        return out, clashes

    def module(self, path: str) -> str:
        """Gerçek modül yolu (services/orders) -> mantıksal modül yolu (features/order/service)."""
        if not self.mapped:
            return path
        for real, suffix in ((path + ".py", ".py"), (path + "/__init__.py", "/__init__.py")):
            rel = self.to_logical.get(real)
            if rel:
                return rel[: -len(suffix)] if rel.endswith(suffix) else rel.removesuffix(".py")
        return path

    def show(self, text: str, root: str) -> str:
        pairs = {k: v for k, v in self.to_real.items() if k != v}
        if not self.mapped or not pairs:
            return text
        alt = "|".join(re.escape(k) for k in sorted(pairs, key=len, reverse=True))
        return re.sub(rf"(?<![\w/])({re.escape(root)}/)?({alt})(?![\w.])", lambda m: (m.group(1) or "") + pairs[m.group(2)], text)


def unit_shapes(units: dict) -> dict:
    """Giriş birimlerinin (yüzeyler, worker) kapalı şekli: tek giriş dosyası + sabit klasörler, tek seviye."""
    out = {}
    for d, u in units.items():
        files = ["__init__.py", u["entry"], *(u.get("files") or [])]
        files += [f"{u[k]}/*.py" for k in ("chain", "handlers") if u.get(k)]
        out[d] = {"files": files, "required": [u["entry"], *(u.get("required") or [])]}
    return out


def chain_names(text: str, var: str) -> set[str] | None:
    """Giriş dosyasındaki VAR = [...] listesinde geçen adlar (request_id, request_id.middleware, "request_id"); liste yoksa None."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == var for t in targets) and n.value is not None:
            names = set()
            for x in ast.walk(n.value):
                if isinstance(x, ast.Name):
                    names.add(x.id)
                elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                    names.add(x.value)
            return names
    return None


def unit_violations(cfg: "Cfg", files: dict[str, str]) -> list[Violation]:
    """S1 işleyici dosyası feature adı taşımalı; S2 zincir dosyası giriş dosyasındaki listede kayıtlı olmalı;
    S3 işleyici dosyası HANDLERS listesinde kayıtlı olmalı."""
    out: list[Violation] = []
    feats = set(cfg.inventory.get("features", []))
    for d, u in cfg.units.items():
        mine = {r[len(d) + 1:]: t for r, t in files.items() if r.startswith(d + "/")}
        if not mine:
            continue
        entry = mine.get(u["entry"])
        for kind, var in (("chain", "RUNTIME" if d == "worker" else "MIDDLEWARE"), ("handlers", "HANDLERS")):
            sub = u.get(kind)
            if not sub:
                continue
            if cfg.mapped and entry is None:  # projenin kendi kayıt düzeni var; yalnız ad kuralı (S1) işler
                stems = sorted(strip_ext(k.split("/")[1]) for k in mine if kind == "handlers" and k.startswith(sub + "/") and k.count("/") == 1)
                out += [("S1", f"{d}/{sub}/{st}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})")
                        for st in stems if st not in feats and st != "__init__" and u.get("named") != "provider"]
                continue
            stems = sorted(strip_ext(k.split("/")[1]) for k in mine if k.startswith(sub + "/") and k.count("/") == 1 and not k.endswith("/__init__.py"))
            if not stems:
                continue
            got = chain_names(entry or "", var)
            for stem in stems:
                if got is None or stem not in got:
                    rule = "S2" if kind == "chain" else "S3"
                    out.append((rule, f"{d}/{sub}/{stem}.py", f"{d}/{u['entry']} içindeki {var} listesinde kayıtlı değil "
                                + ("(sıra orada görünür; kayıtsız dosya ölü koddur)" if kind == "chain" else "(yüzeyin açtığı her şey orada listelenir)")))
            if kind == "handlers" and u.get("named") != "provider":
                for stem in stems:
                    if stem not in feats:
                        out.append(("S1", f"{d}/{sub}/{stem}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})"))
    return out


def thin_rules(cfg: "Cfg") -> list[dict]:
    return [{"glob": f"{d}/{u['handlers']}/*.py", "forbid": r"(?m)^\s*try\s*:",
             "why": "işleyici incedir: girdi -> servis -> çıktı; hata eşlemesi çekirdekte (interface/http/errors.py)"}
            for d, u in cfg.units.items() if u.get("handlers")]


_ARCHMAP = None


def archmap():
    """Kod zekâsı modülü (yalnız Python backend için)."""
    global _ARCHMAP
    if _ARCHMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archmap", str(PKG / "scripts" / "archmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_archmap", loader)
        _ARCHMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHMAP)
    return _ARCHMAP


_ARCHFACTS = None
_ARCHAUDIT = None
_LIBMAP = None


def libmap():
    """lib katmanı analizi (saflık, motor katmanı, döngü, tip yolu)."""
    global _LIBMAP
    if _LIBMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_libmap", str(PKG / "scripts" / "libmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_libmap", loader)
        _LIBMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_LIBMAP)
    return _LIBMAP


def archaudit():
    """Harita denetimi (yapı, kapsam, niyet = kod, test bağı, kartlar)."""
    global _ARCHAUDIT
    if _ARCHAUDIT is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archaudit", str(PKG / "scripts" / "archaudit.py"))
        spec = importlib.util.spec_from_loader("nightshift_archaudit", loader)
        _ARCHAUDIT = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHAUDIT)
    return _ARCHAUDIT


_DEPLOY = None


def deploymap():
    """Dağıtım standardı (deploy/ yerleşimi, senaryo, taşıma önerileri)."""
    global _DEPLOY
    if _DEPLOY is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(PKG / "scripts" / "deploymap.py"))
        spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
        _DEPLOY = importlib.util.module_from_spec(spec)
        loader.exec_module(_DEPLOY)
    return _DEPLOY


def archfacts():
    """arch/ altındaki türetilmiş dosyalar (entries, auth, tests, runtime)."""
    global _ARCHFACTS
    if _ARCHFACTS is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archfacts", str(PKG / "scripts" / "archfacts.py"))
        spec = importlib.util.spec_from_loader("nightshift_archfacts", loader)
        _ARCHFACTS = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHFACTS)
    return _ARCHFACTS


_MODULES: dict[str, object] = {}


def _load(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _MODULES:
        loader = importlib.machinery.SourceFileLoader(f"nightshift_{name}", str(PKG / "scripts" / f"{name}.py"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(f"nightshift_{name}", loader))
        loader.exec_module(mod)
        _MODULES[name] = mod
    return _MODULES[name]


def resources():
    """Dış kaynak kaydı (arch/resources.yaml, issue #15)."""
    return _load("resources")


def decisions():
    """Karar kaydı yardımcıları (kimlik, bağlar, metin düzeyinde yazım)."""
    return _load("decisions")


def datamodel():
    """Planlı veri modeli (arch/data.yaml) ve koddaki gerçeğiyle kıyası."""
    return _load("datamodel")


def requirements():
    """Gereksinimler (arch/requirements.yaml): roller, iş kuralları, FR satırları."""
    return _load("requirements")


def satisfies_map(project: Path) -> dict[str, list[str]]:
    """Akış kimliği -> `satisfies` ile andığı FR'ler (manifest gerekmez; okunamayan akışı F0 söyler)."""
    flows, _ = archmap().load_flows(project, NIGHTSHIFT.parse_yaml)
    return {f["id"]: [str(x) for x in f["spec"]["satisfies"]] for f in flows
            if isinstance(f["spec"], dict) and isinstance(f["spec"].get("satisfies"), list)}


def fr_errors(project: Path, cfg: "Cfg | None" = None) -> list[tuple[set[str], str]]:
    """Gereksinim hataları, andıkları FR kimlikleriyle ((kimlikler, mesaj); FR anmayanın kimliği boş)."""
    rq = requirements()
    return [(set(rq.fr_ids(m)), m) for _, _, m in requirement_problems(project, cfg)[0]]


def requirement_problems(project: Path, cfg: "Cfg | None" = None) -> tuple[list[Violation], list[Violation]]:
    """RQ: arch/requirements.yaml biçimi ve başvuruları (varlık, alan, enum değeri, aktör, kural, kaynak, akış).
    Manifest yokken de koşar (şekillendirme kurulumdan önce): o zaman özellik adı denetlenmez."""
    rq = requirements()
    data, bad = rq.read(project, NIGHTSHIFT.parse_yaml)
    if bad:
        return [("RQ", rq.FILE, bad)], []
    sat = satisfies_map(project)
    if data is None:
        return [("RQ", f"{archmap().FLOWS_DIR}/{f.split('.')[0]}", f"akış {f} satisfies anıyor ama {rq.FILE} yok") for f in sat if sat[f]], []
    dmod = datamodel()
    out: list[Violation] = []
    if cfg is not None:
        ddata = cfg.data
    else:   # manifest yok: data.yaml'ı burada oku; biçimini (özellik adı hariç) de söyle, yoksa varlık kuralları sessizce kapanır
        ddata, dbad = dmod.read(project, NIGHTSHIFT.parse_yaml)
        if dbad:
            out.append(("DM", dmod.FILE, dbad))
        elif ddata is not None:
            out += [("DM", dmod.FILE, m) for m in dmod.problems(ddata, None)]
    res, rbad = read_resources(project)
    rows, cbad = NIGHTSHIFT.read_decisions_file(project / decisions().FILE)
    if cbad:   # okunamayan karar dosyası saklama kararını sessizce yok saymasın
        out.append(("RQ", decisions().FILE, f"okunamadı: {cbad} (saklama kararları denetlenemez)"))
    retention = {str(d.get("subject"))[len("retention:"):] for d in ([] if cbad else decisions().valid(rows))
                 if str(d.get("subject") or "").startswith("retention:")}
    feats = None if cfg is None else cfg.inventory.get("features", []) + cfg.planned.get("features", [])
    errs, warns = rq.problems(data, entities=None if ddata is None else dmod.entities(ddata), features=feats,
                              resources=None if rbad or res is None else set(res), retention=retention, satisfies=sat)
    return out + [("RQ", rq.FILE, m) for m in errs], [("RQ", rq.FILE, m + " (uyarı)") for m in warns]


_MEANING_WORD = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]{4,}")


def _test_body(path: Path, line: int) -> str:
    """Test fonksiyonunun gövdesi: verilen satırdan, aynı girintideki sonraki tanıma kadar."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if line < 1 or line > len(lines):
        return ""
    indent = len(lines[line - 1]) - len(lines[line - 1].lstrip())
    chunk = [lines[line - 1]]
    for row in lines[line:]:
        if row.strip() and (len(row) - len(row.lstrip())) <= indent and re.match(r"(async\s+)?(def|class)\s", row.lstrip()):
            break
        chunk.append(row)
    return "\n".join(chunk)


def meaning_warnings(cfg: Cfg) -> list[Violation]:
    """MN (uyarı): akışın satisfies ettiği FR'nin `does` cümlesindeki bir sözcük, bağlı testin adında ya da gövdesinde geçmiyor.
    Testi bulunamayan dal verify'a kalır. Sözcük en az dört harftir. RQ `does` cümlesinden çıkarım yapmaz; bu ayrı uyarıdır."""
    rq = requirements()
    data, bad = rq.read(cfg.project, NIGHTSHIFT.parse_yaml)
    if bad or data is None:
        return []
    by_id = {r["id"]: r for r in rq.rows(data)}
    am = archmap()
    flows = [f for f in am.load_flows(cfg.project, NIGHTSHIFT.parse_yaml)[0] if isinstance(f.get("spec"), dict)]
    if not flows:
        return []
    proj = am.Project(cfg, list_files(cfg))
    out: list[Violation] = []
    seen: set[tuple[str, str]] = set()
    for flow in flows:
        ids = flow["spec"].get("satisfies")
        if not isinstance(ids, list):
            continue
        for name, oc in (flow["spec"].get("outcomes") or {}).items():
            if not isinstance(oc, dict):
                continue
            test, hits, gap = proj.branch_test(flow, oc)
            if gap or not hits:
                continue
            rel, _, line = hits[0]
            body = _test_body(cfg.project / rel, line)
            blob = f"{test}\n{body}".casefold()
            for fid in (str(x) for x in ids):
                fr = by_id.get(fid)
                if not fr or (fid, test) in seen:
                    continue
                words = {w.casefold() for w in _MEANING_WORD.findall(str(fr.get("does") or ""))}
                if not words or any(w in blob for w in words):
                    continue
                seen.add((fid, test))
                shown = ", ".join(sorted(words)[:4])
                out.append(("MN", rel, f"{fid} ({flow['id']} {name}): test {test} FR cümlesiyle örtüşmüyor ({shown}) (uyarı)"))
    return out


def _phase_key(ph) -> int:
    m = re.fullmatch(r"P(\d+)", str(ph or ""))
    return int(m.group(1)) if m else 1 << 30


def _reqs_roles(rq, data: dict, reqs: list[dict], phase: str | None) -> list[str]:
    out = [f"roller ({rq.FILE}" + (f", {phase}" if phase else "") + "):"]
    roles: dict[str, list[str]] = {}
    for r in sorted(reqs, key=lambda r: (_phase_key(r.get("phase")), r["id"])):
        bits = [str(b) for b in (r.get("scope"), r.get("trigger")) if b]
        bits += [f"{k}: {', '.join(rq.targets(r, k))}" for k in ("uses", "rules") if rq.targets(r, k)]
        roles.setdefault(str(r.get("actor") or "?"), []).append(
            f"    {r.get('phase') or 'fazsız'}: {r['id']} {r.get('does')}" + (f" [{'; '.join(bits)}]" if bits else ""))
    for actor in sorted(roles, key=lambda a: (a == rq.SYSTEM, a)):
        out += [f"  {actor}:"] + roles[actor]
    actors = [str(a) for a in data.get("actors") or []] if isinstance(data.get("actors"), list) else []
    idle = [a for a in actors if a not in roles]
    if idle and phase is None:
        out.append(f"  yeteneği olmayan rol: {', '.join(idle)}")
    if phase is not None and not reqs:
        out.append(f"  {phase}: FR yok")
    rules = [x for x in data.get("rules") or [] if isinstance(x, dict) and x.get("id")] if isinstance(data.get("rules"), list) else []
    lines = []
    for x in rules:
        users = [r["id"] for r in reqs if str(x["id"]) in rq.targets(r, "rules")]
        if phase is None or users:
            lines.append(f"  {x['id']} {x.get('does')}" + (f" ({', '.join(users)})" if users else " (kullanan FR yok)"))
    out += ["iş kuralları:"] + lines if lines else []
    count = Counter(str(r.get("phase") or "fazsız") for r in rq.rows(data))
    out.append("fazlar (bütün plan): " + " · ".join(f"{k} {v} FR" for k, v in sorted(count.items(), key=lambda kv: _phase_key(kv[0]))))
    raw = data.get("requirements")
    skipped = len(raw) - len(rq.rows(data)) if isinstance(raw, list) else (0 if raw is None else 1)
    if skipped:
        out.append(f"uyarı: {skipped} FR satırı okunamadı (kimlik ya da biçim; nightshift layout check RQ söyler)")
    return out


def _reqs_data(rq, dmod, dec, ddata: dict, all_reqs: list[dict], reqs: list[dict], valid: list[dict], phase: str | None,
               app_rule: bool = False) -> list[str]:
    ents = dmod.entities(ddata)
    hit = lambda r, key: {(m.group(1), m.group(2)) for t in rq.targets(r, key) if (m := rq.TARGET.match(t))}
    touched = None if phase is None else {e for r in reqs for k in ("reads", "writes") for e, _ in hit(r, k)}
    by_subject = lambda prefix: {str(d.get("subject"))[len(prefix):]: d for d in valid if str(d.get("subject") or "").startswith(prefix)}
    retention, deletes = by_subject("retention:"), by_subject("delete:")
    out, pii_rows = [f"veri ({dmod.FILE}):"], []
    for name, spec in ents.items():
        if touched is not None and name not in touched:
            continue
        fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
        typed = lambda t: [(f, x) for f, x in fields.items() if isinstance(x, dict) and x.get("type") == t]
        pii = [f for f, x in fields.items() if isinstance(x, dict) and x.get("pii") is True]
        pii_rows += [(name, f) for f in pii]
        bits = [f"sahibi {spec.get('feature') or '?'}"] + ([] if fields else ["alan planlanmadı"])
        bits += [f"{f}→{x.get('to')} (silinince: {x.get('on_delete', 'no_action')}{'; uygulama kuralı' if app_rule else ''})" for f, x in typed("ref")]
        bits += [f"{f}: {'/'.join(map(str, x.get('values') or []))}" for f, x in typed("enum")]
        if pii:
            r = retention.get(name)
            bits += ["kişisel: " + ", ".join(pii), f"saklama: {dec.label(r)} = {r.get('choice')}" if r else "saklama kararı yok"]
        if name in deletes:
            bits.append(f"silme: {dec.label(deletes[name])} = {deletes[name].get('choice')}")
        out.append(f"  {name}: " + " · ".join(bits))
    if pii_rows:   # görünürlük bütün plandan (faz süzgeci yok): kişisel veriyi kim görür bütün ürünün gerçeğidir
        out.append("kişisel veriyi kim görür (bütün FR'ler; okur/yazar ve kapsam):")
        seen: dict[tuple[str, str], list[str]] = {}   # aynı varlıkta okuyanı-yazanı aynı alanlar tek satır
        for ent, f in pii_rows:
            who = ", ".join(f"{r.get('actor')} {verb} {r.get('scope') or 'kapsamsız'} ({r['id']}, {r.get('phase') or 'fazsız'})"
                            for r in all_reqs for key, verb in (("reads", "okur"), ("writes", "yazar"))
                            if any(e == ent and fld in (None, f) for e, fld in hit(r, key))) or "hiçbir FR okumuyor ya da yazmıyor"
            seen.setdefault((ent, who), []).append(f)
        for (ent, who), fs in seen.items():
            out.append(f"  {ent}.{', '.join(fs)}: {who}")
    return out


def _reqs_decisions(dec, rows: list[dict]) -> list[str]:
    live = [d for d in rows if dec.status(d) != "superseded"]
    show = lambda d: f"  {dec.label(d)} = {d.get('choice') if d.get('choice') not in (None, '') else '(seçilmedi)'}"
    groups = (("geri alınmaz kararlar", [d for d in live if dec.no(d.get("reversible")) and dec.status(d) != "open"]),
              ("açık kararlar (onaydan önce kullanıcıya sorulur)", [d for d in live if dec.status(d) == "open"]),
              ("varsayımlar (onayda listelenir)", [d for d in live if dec.yes(d.get("assumption")) and dec.status(d) != "open"]))
    out = []
    for title, group in groups:
        if group:
            out.append(f"{title}:")
            out += [show(d) + (" (varsayım)" if title.startswith("geri") and dec.yes(d.get("assumption")) else "") for d in group]
    return out


def _reqs_map(rq, dmod, ddata: dict | None, reqs: list[dict]) -> list[str]:
    """Taslak harita, FR'lerden: özellikler envanter sırasıyla (soldaki sağdakine dayanabilir), döngüler kuran FR'leriyle,
    dış kaynak, arka plan işi ve lib adayı; her biri en erken fazıyla."""
    owner = {e: s.get("feature") for e, s in dmod.entities(ddata).items() if isinstance(s.get("feature"), str)}
    ph = lambda r: _phase_key(r.get("phase"))
    pname = lambda n: f"P{n}" if n < 1 << 30 else "?"
    reqs = [r for r in reqs if isinstance(r.get("feature"), str) and r["feature"]]
    first: dict[str, int] = {}
    deps: dict[str, dict[str, list[str]]] = {}   # özellik -> dayandığı özellik -> kenarı kuran FR'ler
    for r in reqs:
        f = r["feature"]
        first[f] = min(first.get(f, 1 << 30), ph(r))
        deps.setdefault(f, {})
        for t in rq.targets(r, "reads") + rq.targets(r, "writes"):
            o = owner.get(re.split(r"[.=]", t)[0])
            if o and o not in (f, "shared"):
                deps[f].setdefault(o, []).append(r["id"])
    if not first:
        return []
    feats = sorted(first, key=lambda f: (first[f], f))
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    comps: list[list[str]] = []

    def visit(v: str) -> None:   # Tarjan: güçlü bağlı bileşenler; yalnız gerçek döngüdekiler aynı bileşende
        index[v] = low[v] = len(index)
        stack.append(v)
        for w in deps[v]:
            if w not in first:
                continue
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                comp.append(w)
                if w == v:
                    break
            comps.append(sorted(comp))

    for f in feats:
        if f not in index:
            visit(f)
    order = [f for c in reversed(comps) for f in c]   # Tarjan bileşenleri bağımlılık önce verir; envanter tersini ister
    show = lambda f: f"{f} {pname(first[f])}" + (f" (dayanır: {', '.join(sorted(d for d in deps[f] if d in first))})"
                                                 if any(d in first for d in deps[f]) else "")
    out = ["taslak harita (FR'lerden; envanter sırası: soldaki sağdakine dayanabilir):",
           "  özellikler: " + " · ".join(map(show, order))]
    if ddata is None:
        out.append(f"  bağımlılık hesaplanamadı: {dmod.FILE} yok ya da okunamadı (varlık sahibi bilinmiyor)")
    for comp in (c for c in comps if len(c) > 1):
        edges = [f"{a}→{b} ({', '.join(sorted(set(deps[a][b])))})" for a in comp for b in sorted(deps[a]) if b in comp]
        out.append(f"  döngü: {', '.join(comp)} — {' · '.join(edges)}; bir kenarı kır (yazan FR'yi verinin sahibine taşı, "
                   f"okumayı olayla ya da ortak kısımla ayır); davranış değişirse onayda sor")
    phase_of = {r["id"]: ph(r) for r in reqs}
    late = [f"{f}→{d} {pname(first[d])} ({', '.join(early)})" for f in order for d in sorted(deps[f]) if d in first
            for early in [sorted({x for x in deps[f][d] if phase_of[x] < first[d]})] if early]
    if late:
        out.append("  erken faz geç faza dayanıyor (sahibin fazını öne al ya da FR'yi ertele): " + " · ".join(late))
    used: dict[str, tuple[int, set[str]]] = {}
    for r in reqs:
        for u in rq.targets(r, "uses"):
            n, fs = used.get(u, (1 << 30, set()))
            used[u] = (min(n, ph(r)), fs | {r["feature"]})
    if used:
        out.append("  dış kaynaklar: " + " · ".join(f"{u} {pname(n)} (kullanan: {', '.join(sorted(fs))})"
                                                    for u, (n, fs) in sorted(used.items())))
    jobs = [f"{r['id']} {r['feature']} {pname(ph(r))} ({r['trigger']})" for r in reqs
            if r.get("actor") == rq.SYSTEM and isinstance(r.get("trigger"), str)]
    if jobs:
        out.append("  arka plan işleri: " + " · ".join(jobs))
    by_rule: dict[str, set[str]] = {}
    for r in reqs:
        for rid in rq.targets(r, "rules"):
            by_rule.setdefault(rid, set()).add(r["feature"])
    libs = [f"{rid} ({', '.join(sorted(fs))})" for rid, fs in sorted(by_rule.items()) if len(fs) > 1]
    if libs:
        out.append("  lib adayı (birden çok özelliğin kuralı): " + " · ".join(libs))
    return out


def evidence(project: Path, phase: str | None = None, pkg: str | None = None, ops: bool = True) -> dict:
    """layout reqs --evidence: türetilmiş kanıt haritası (yazmaz). FR'ler: FR → satisfies eden akışlar → dallar → testleri
    (dosya:satır). İşlemler (lib, infra): işlem → kodu → onu adım olarak çağıran akışlar (niyet; `sıra` kodla eşler) → o
    akışların FR'leri ve dal testleri. Seviyeler: varlık (doğrudan test), kapsam (çağıran akışların dal testleri), etkinlik
    (layout mutate); koşma faz düzeyinde. --phase işlemleri de fazın akışlarının çağırdıklarına süzer."""
    cfg = load(project)
    am, af, rq = archmap(), archfacts(), requirements()
    p = am.Project(cfg, list_files(cfg))
    flows = {f["id"]: f for f in am.load_flows(project, NIGHTSHIFT.parse_yaml)[0] if isinstance(f["spec"], dict)}
    data, _ = rq.read(project, NIGHTSHIFT.parse_yaml)
    sat = {fid: ids for fid, ids in satisfies_map(project).items() if fid in flows}

    def branches(fid: str) -> list[dict]:
        out = []
        for name, oc in (flows[fid]["spec"].get("outcomes") or {}).items():
            test, hits, gap = p.branch_test(flows[fid], oc)
            out.append({"name": name, "test": test or None, "loc": f"{hits[0][0]}:{hits[0][2]}" if hits else None, "gap": gap})
        return out

    frs = [{"id": r["id"], "does": r.get("does"), "actor": r.get("actor"),
            "flows": [{"id": fid, "branches": branches(fid)} for fid in sorted(f for f, ids in sat.items() if r["id"] in ids)]}
           for r in (rq.rows(data) if data is not None else []) if not phase or r.get("phase") == phase]
    out = {"phase": phase, "run": _phase_closing(project, phase), "frs": frs, "ops": []}
    if not ops:
        return out
    scope = {fl["id"] for x in frs for fl in x["flows"]} if phase else set(flows)
    calls: dict[tuple[str, str], set[str]] = {}   # (paket, işlem) -> onu adım olarak çağıran akışlar (kapsamdakiler)
    for fid in scope:
        for st in flows[fid]["spec"].get("steps") or []:
            if isinstance(st, dict) and st.get("call") and st.get("uses"):   # ardışık çağrılar tek adımda: "A.get, A.save"
                for name in am._calls(st["call"]):
                    calls.setdefault((str(st["uses"]).partition(":")[0], name), set()).add(fid)
    if pkg and pkg not in [k for k in af.packages(p) if k.split("/")[0] in ("lib", "infra")]:
        raise LayoutError(f"{pkg}: envanterde lib ya da infra paketi değil (ör. infra/store)")
    pkgs = [pkg] if pkg else [k for k in af.packages(p) if not phase or any(c[0] == k for c in calls)]
    for k in (k for k in pkgs if k.split("/")[0] in ("lib", "infra")):
        for name, (n, path, first, _) in sorted(af.surface_tests(p, am, k).items()):
            by = sorted(calls.get((k, name), set()))
            if phase and not by:
                continue
            out["ops"].append({"pkg": k, "op": name, "loc": f"{path}:{first}", "direct": n, "flows": by,
                               "frs": sorted({x for fid in by for x in sat.get(fid, [])}),
                               "cover": sorted({b["loc"] for fid in by for b in branches(fid) if b["loc"]})})   # aynı adlı iki test ayrı
    return out


def _phase_closing(project: Path, phase: str | None) -> dict | None:
    """Koşma seviyesi faz düzeyinde: fazın kapanış kaydı (faz kapısı ne zaman, hangi commit'te geçti ya da atlandı)."""
    for path in (project / ".claude/plan" / f"{phase}.yaml", project / ".claude/plan/archive" / f"{phase}.yaml") if phase else ():
        if path.is_file():
            closing = (NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}).get("closing") or {}
            return {k: closing[k] for k in ("at", "commit", "tests", "skipped") if closing.get(k)} or None
    return None


def evidence_lines(ev: dict) -> list[str]:
    """Kanıt haritasının metni; boşluklar `boşluk:` ile işaretli."""
    run = ev["run"] or {}
    out = [f"kanıt haritası{' (' + ev['phase'] + ')' if ev['phase'] else ''}",
           "seviyeler: varlık = doğrudan test, kapsam = çağıran akışların dal testleri, etkinlik = faz kapanışında mutasyon (nightshift layout mutate)"]
    if ev["phase"] and run.get("skipped"):
        out.append(f"koşma: faz kapısı atlandı: {run['skipped']}")
    elif ev["phase"] and run:
        out.append(f"koşma: faz kapısı geçti {run.get('at') or '?'}" + (f", commit {str(run['commit'])[:10]}" if run.get("commit") else "")
                   + f": {run.get('tests') or '-'}")
    elif ev["phase"]:
        out.append("koşma: faz kapısı henüz koşmadı")
    out.append("FR'ler:")
    for r in ev["frs"]:
        out.append(f"  {r['id']} {r.get('does') or ''} ({r.get('actor') or '?'})" + ("" if r["flows"] else "  boşluk: akışı yok"))
        for fl in r["flows"]:
            out.append(f"    akış {fl['id']}")
            out += [f"      dal {b['name']}: " + (f"boşluk: {b['gap']}" if b["gap"] else f"{b['test']}  {b['loc']}") for b in fl["branches"]]
    out.append("işlemler:" if ev["ops"] else "işlemler: yok")
    for o in ev["ops"]:
        gaps = (["boşluk: testsiz işlem"] if not o["direct"] else []) + ([] if o["flows"] else ["kullanıcısı yok (bilgi)"])
        out.append(f"  {o['pkg']}.{o['op']}  {o['loc']}  varlık {o['direct']} · kapsam {len(o['cover'])}"
                   + (f" · akış: {', '.join(o['flows'])}" if o["flows"] else "") + (f" ({', '.join(o['frs'])})" if o["frs"] else "")
                   + (f"  {'; '.join(gaps)}" if gaps else ""))
    return out


# ── Mutasyon (etkinlik seviyesi, D5) ──────────────────────────────────────────────────────────
FLIP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
        ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}
LOG_CALLS = {"debug", "info", "warning", "error", "exception", "critical", "print"}   # silinmesi davranış değildir
NORMALIZERS = {"strip", "lower"}


def mutants(src: str, lines: set[int] | None = None) -> list[dict]:
    """Kaynaktaki küçük mutasyonlar (stdlib ast): karşılaştırma sınırı ve yönü, sayı sabiti, `and`/`or` teriminin düşmesi,
    `not`'un düşmesi, `raise` ve çağrı deyiminin silinmesi, metin normalleştirmenin (strip, lower) düşmesi.
    lines verilirse yalnız o satırlara değen fonksiyonlarda. Konumlar UTF-8 bayttır (ast kolonları gibi)."""
    raw = src.encode()
    starts = [0]
    for ln in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(ln))
    pos = lambda n: (starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset)
    seg = lambda n: raw[slice(*pos(n))].decode()
    out, seen = [], set()

    def add(fn, node, new):
        a, b = pos(node)
        out.append({"fn": fn, "line": node.lineno, "start": a, "end": b, "old": seg(node), "new": new})

    for fn in (n for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        if lines is not None and not lines & set(range(fn.lineno, fn.end_lineno + 1)):
            continue
        doc = fn.body[0] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else None
        for node in ast.walk(fn):
            if id(node) in seen or node is doc or node in fn.decorator_list:
                continue
            seen.add(id(node))
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in FLIP:
                add(fn.name, node, ast.unparse(ast.Compare(node.left, [FLIP[type(node.ops[0])]()], node.comparators)))
                for k in node.comparators:
                    if isinstance(k, ast.Constant) and type(k.value) is int:
                        add(fn.name, k, str(k.value + 1))
            elif isinstance(node, ast.BoolOp):
                for i in range(len(node.values)):
                    rest = node.values[:i] + node.values[i + 1:]
                    add(fn.name, node, "(" + ast.unparse(rest[0] if len(rest) == 1 else ast.BoolOp(node.op, rest)) + ")")
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                add(fn.name, node, "(" + seg(node.operand) + ")")
            elif isinstance(node, ast.Raise):
                add(fn.name, node, "pass")
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                f = node.value.func
                if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) not in LOG_CALLS:
                    add(fn.name, node, "pass")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in NORMALIZERS \
                    and not node.args and not node.keywords:
                add(fn.name, node, "(" + seg(node.func.value) + ")")
    return out


def changed_lines(cfg: Cfg, rel: str, since: str) -> set[int] | None:
    """since'ten bu yana değişen satırlar (git diff -U0); dosya o commit'te yoksa None (hepsi)."""
    res = subprocess.run(["git", "diff", "-U0", since, "--", rel], cwd=cfg.project, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    tracked = subprocess.run(["git", "cat-file", "-e", f"{since}:./{rel}"], cwd=cfg.project, capture_output=True).returncode == 0
    if not tracked:   # o commit'te yoktu (yeni ya da izlenmeyen dosya): hepsi değişmiş sayılır
        return None
    got = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", res.stdout, re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        got.update(range(start, start + max(count, 1)))   # yalnız silinen satır: komşusu
    return got


def restore_mutation(cfg: Cfg) -> str | None:
    """Yarıda öldürülen mutasyon koşusunun dosyasını geri yazar; yalnız dosya hâlâ mutasyonlu metinse (kullanıcı o arada
    değiştirdiyse ezmez, uyarır). Yedek: .claude/mutate-backup.json."""
    backup = cfg.project / ".claude" / "mutate-backup.json"
    if not backup.is_file():
        return None
    b = json.loads(backup.read_text(encoding="utf-8"))
    path = cfg.project / b["file"]
    now, original = path.read_bytes() if path.is_file() else b"", base64.b64decode(b["original"])
    if now == original:   # geri yazma bitmişti, yalnız yedek kalmış
        backup.unlink()
        return None
    if hashlib.sha256(now).hexdigest() != b["mutated"]:
        backup.unlink()
        return f"uyarı: yarıda kalan mutasyon yedeği atıldı: {b['file']} o arada değişmiş, geri yazılmadı"
    path.write_bytes(original)
    backup.unlink()   # önce yaz, sonra sil: yazma kesilirse yedek kalır
    return f"yarıda kalan mutasyon geri alındı: {b['file']}"


def mutate(project: Path, targets: list[str], since: str | None = None, limit: int = 20, minutes: float = 10) -> dict:
    """layout mutate: hedef dosyalardaki (ya da paketlerdeki) fonksiyonlara mutasyon uygular ve bütün takımı (tests.run)
    koşar. Takım geçerse mutasyon yaşadı: o değişikliği fark eden test yok (ya da mutasyon eşdeğer; insan karar verir).
    Dosya yerinde değişir, bayt olarak geri yazılır; yarıda öldürülen koşunun yedeği bir sonraki koşuda geri alınır.
    since verilirse yalnız o commit'ten beri değişen satırlara değen fonksiyonlar."""
    import signal
    import time
    cfg = load(project)
    tpl = (cfg.manifest.get("tests") or {}).get("run")
    if cfg.ts or not tpl:
        raise LayoutError("mutasyon koşamaz: " + ("frontend projesi" if cfg.ts else f"{MANIFEST} tests.run tanımlı değil"))
    notes = [n for n in [restore_mutation(cfg)] if n]
    backup = cfg.project / ".claude" / "mutate-backup.json"
    src = cfg.src.relative_to(cfg.project).as_posix()
    files: list[str] = []
    for t in targets:
        t = t.strip("/")
        path = cfg.project / t if (cfg.project / t).exists() else cfg.src / t
        found = [path] if path.is_file() else sorted(path.rglob("*.py")) if path.is_dir() else []
        if not found:
            raise LayoutError(f"hedef yok: {t} (proje-göreli dosya ya da katman/paket)")
        files += [f.relative_to(cfg.project).as_posix() for f in found]
    files = [f for f in dict.fromkeys(files) if f.endswith(".py") and f.startswith(src + "/")]
    full = archmap().tests_root(cfg).relative_to(cfg.project).as_posix()
    line = tpl.replace("{ids}", shlex.quote(full))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    budget, began = minutes * 60, time.monotonic()
    rc, _ = NIGHTSHIFT.run_limited(line, cfg.project, budget, capture=True, env=env)
    if rc != 0:
        raise LayoutError(f"mutasyon koşmadı: takım mutasyonsuz hâlde geçmiyor ({line})")
    each = max(10.0, 3 * (time.monotonic() - began))
    queues: dict[str, list[dict]] = {}
    for rel in files:
        raw = (cfg.project / rel).read_bytes()
        try:
            found = mutants(raw.decode("utf-8"), changed_lines(cfg, rel, since) if since else None)
        except (SyntaxError, UnicodeDecodeError, ValueError):   # BOM, bozuk kodlama: dosya atlanır
            notes.append(f"atlandı (okunamadı): {rel}")
            continue
        for m in found:
            queues.setdefault(f"{rel}:{m['fn']}", []).append({**m, "file": rel, "raw": raw})
    order = [m for batch in itertools.zip_longest(*queues.values()) for m in batch if m]   # fonksiyonlar arasında sırayla
    result = {"since": since, "tried": 0, "killed": 0, "survived": [], "untried": 0, "notes": notes}

    def stop(signum, _frame):
        raise KeyboardInterrupt(f"sinyal {signum}")
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        for m in order:
            left = budget - (time.monotonic() - began)
            if result["tried"] >= limit or left <= 0:
                result["untried"] += 1
                continue
            path, raw = cfg.project / m["file"], m["raw"]
            new = raw[:m["start"]] + m["new"].encode() + raw[m["end"]:]
            try:
                ast.parse(new)
            except SyntaxError:
                continue
            backup.parent.mkdir(exist_ok=True)
            backup.write_text(json.dumps({"file": m["file"], "original": base64.b64encode(raw).decode(),
                                          "mutated": hashlib.sha256(new).hexdigest()}), encoding="utf-8")
            try:
                path.write_bytes(new)
                for pyc in (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"):
                    pyc.unlink()
                result["tried"] += 1
                rc, _ = NIGHTSHIFT.run_limited(line, cfg.project, min(each, left), capture=True, env=env)
            finally:
                blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP, signal.SIGINT})   # geri yazma yarıda kesilmesin
                try:
                    path.write_bytes(raw)
                    backup.unlink(missing_ok=True)
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
            if rc == 0:
                result["survived"].append({"loc": f"{m['file']}:{m['line']}", "fn": m["fn"], "old": " ".join(m["old"].split())[:80],
                                           "new": " ".join(m["new"].split())[:80]})
            else:   # kalan test ya da süre aşımı (sonsuz döngü)
                result["killed"] += 1
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    return result


def mutate_lines(r: dict) -> list[str]:
    head = (f"mutasyon: {r['tried']} denendi, {r['killed']} öldü, {len(r['survived'])} yaşadı"
            + (f", {r['untried']} denenmedi (sınır ya da süre)" if r["untried"] else "")
            + (f" · {r['since'][:10]}'den beri değişen fonksiyonlar" if r["since"] else ""))
    out = [head] + [f"  {n}" for n in r["notes"]]
    out += [f"  yaşadı  {s['loc']}  {s['fn']}: `{s['old']}` → `{s['new']}`" for s in r["survived"]]
    if r["survived"]:
        out.append("yaşayan mutasyon: testler bu değişikliği fark etmedi; davranışı sınayan testi ekle ya da mutasyon eşdeğerse geç")
    return out


def reqs_summary(project: Path, phase: str | None = None) -> list[str]:
    """layout reqs: onay ekranının ve faz hazırlığının ham bilgisi (yazmaz; manifest istemez, git deposu ister). Rol başına
    yetenekler fazıyla (kapsam, tetikleyici, kaynak, kural), iş kuralları, faz başına FR sayısı, veri özeti (sahip, ref ve
    silinince ne olur, enum, kişisel alan, saklama ve silme kararı), kişisel veriyi kimin okuyup yazdığı, geri alınmaz ve
    açık kararlar, varsayımlar; --phase yokken taslak harita (_reqs_map). --phase rolleri, kuralları ve veriyi o faza süzer; görünürlük ve kararlar bütün plandandır.
    Ajan bunu düz dile çevirir; YAML'ı elle okumaz."""
    rq, dmod, dec = requirements(), datamodel(), decisions()
    data, bad = rq.read(project, NIGHTSHIFT.parse_yaml)
    if bad:
        raise LayoutError(f"{rq.FILE} {bad}")
    ddata, dbad = dmod.read(project, NIGHTSHIFT.parse_yaml)
    rows, cbad = NIGHTSHIFT.read_decisions_file(project / dec.FILE)
    rows = [] if cbad else [d for d in rows if isinstance(d, dict)]
    all_reqs = rq.rows(data)
    reqs = [r for r in all_reqs if phase is None or r.get("phase") == phase]
    out = [f"{rq.FILE} yok"] if data is None else _reqs_roles(rq, data, reqs, phase)
    if dbad:
        out.append(f"{dmod.FILE} {dbad}")
    elif ddata is None:
        out.append(f"{dmod.FILE} yok")
    else:
        try:
            man = read_yaml(project / MANIFEST) if (project / MANIFEST).is_file() else {}   # kurulumdan önce yok
        except LayoutError:
            man = {}
        out += _reqs_data(rq, dmod, dec, ddata, all_reqs, reqs, dec.valid(rows), phase, str(man.get("profile") or "") == "nosql")
    out += [f"{dec.FILE} okunamadı: {cbad}"] if cbad else _reqs_decisions(dec, rows)
    if phase is None and data is not None:
        out += _reqs_map(rq, dmod, None if dbad else ddata, all_reqs)
    return out


def system():
    """Kök mimari (arch/system.yaml): dış kaynaklar ve dağıtım senaryosunun tek yeri."""
    return _load("system")


def deploy_source(project: Path) -> tuple[Path, object]:
    """Deploy bloğunun dosyası ve değeri (system.yaml varsa oradan); system.yaml okunamazsa LayoutError."""
    try:
        return system().deploy_source(project, NIGHTSHIFT.parse_yaml)
    except ValueError as exc:
        raise LayoutError(str(exc)) from None


def resource_file(project: Path) -> str:
    """Kaynak kaydının yeri: arch/system.yaml varsa orası (resources bölümü), yoksa arch/resources.yaml."""
    return system().FILE if (project / system().FILE).is_file() else resources().FILE


def read_resources(project: Path) -> tuple[dict | None, str | None]:
    """Kaynak kaydı ve okunamadıysa nedeni: system.yaml varsa resources bölümü (bölüm yoksa kayıt yok), yoksa resources.yaml."""
    rs, sy = resources(), system()
    if not (project / sy.FILE).is_file():
        return rs.read(project, NIGHTSHIFT.parse_yaml)
    data, bad = sy.read(project, NIGHTSHIFT.parse_yaml)
    if bad:
        return None, bad
    if "resources" not in data:
        return None, None
    twice = rs.duplicates(sy.body(sy.raw(project / sy.FILE)))
    if twice:
        return None, f"aynı kaynak birden çok kez yazılmış: {', '.join(twice)}"
    return rs.rows_of(data["resources"])


def resource_inputs(cfg: Cfg, files: dict[str, str]):
    """Kayıt ve karşılaştırılacak kanıt: (kayıt, okuma hatası, kodun ortam anahtarları, örnek ortam anahtarları, örnek var mı)."""
    rs, dm = resources(), deploymap()
    rows, bad = read_resources(cfg.project)
    env_files = dm._walk(cfg.project)["env"]
    return rows, bad, rs.code_env(files, dm.env_reads), dm.example_keys(env_files), bool(env_files)


def resource_warnings(cfg: Cfg, files: dict[str, str], inputs=None) -> list[Violation]:
    """RS (issue #15, uyarı): arch/resources.yaml varsa kodla, örnek ortam dosyasıyla ve karar kaydıyla karşılaştırılır."""
    rs, sy = resources(), system()
    file = resource_file(cfg.project)
    if inputs is None and not (cfg.project / file).is_file():
        return []
    rows, bad, code, example, has_example = inputs or resource_inputs(cfg, files)
    if bad:   # system.yaml'ın kendisi okunamıyorsa SY söyler; bölümün içeriği bozuksa RS
        return [] if file == sy.FILE and sy.read(cfg.project, NIGHTSHIFT.parse_yaml)[1] else [("RS", file, f"{bad} (uyarı)")]
    if rows is None:
        return []
    rows_d, dbad = NIGHTSHIFT.read_decisions_file(cfg.project / "arch/decisions.yaml")
    dc = decisions()
    live = None if dbad else ({str(d.get(k)) for d in dc.valid(rows_d) for k in ("id", "subject") if d.get(k)},
                              {n for d in dc.valid(rows_d) for n in dc.as_list(d.get("resources"))},
                              {n for d in rows_d for n in dc.as_list(d.get("resources"))})
    return rs.warnings(rows, cfg.inventory.get("infra", []), code, example, has_example, live, file, cfg.planned.get("infra", []))


def migrate(project: Path, dry: bool) -> list[str]:
    """layout migrate: (1) resources.yaml ve deploy bloğu system.yaml'a; (2) kimliği olmayan kararlara kimlik;
    (3) kaynak satırındaki decision bağı kararın resources alanına (bağ tek yön). Her şey önce bellekte hesaplanır ve
    doğrulanır, sonra yazılır; bir adım hata verirse hiçbir dosya değişmez."""
    sy, dc, parse = system(), decisions(), NIGHTSHIFT.parse_yaml
    out, writes = sy.plan(project, parse, deploymap())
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
            s2 = sy.drop_decision(sy_text, name, parse, deploymap(), dc)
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
    if not has_manifest(project):
        return [], []
    try:
        cfg = load(project)
    except LayoutError:
        return [], []
    if cfg.ts or not cfg.src.is_dir():
        return [], []
    both, moves = [], []
    for name in sorted(HTTP_DOORS):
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
    dmod, parse = datamodel(), NIGHTSHIFT.parse_yaml
    dpath, mpath = project / dmod.FILE, manifest_path(project)
    if not dpath.is_file() or not mpath.is_file():
        return []
    mtext = writes.get(mpath) or mpath.read_text(encoding="utf-8")
    dtext = writes.get(dpath) or dpath.read_text(encoding="utf-8")
    try:
        mdata, data = parse(mtext) or {}, parse(dtext) or {}
    except ValueError as exc:
        return [f"elle: {MANIFEST} ya da {dmod.FILE} okunamadı ({exc}); owns taşınmadı"]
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
        bad = " ve ".join(x for x, ok in ((f"{MANIFEST} owns bloğu", m_ok), (f"{dmod.FILE} entities", d_ok)) if not ok)
        return [f"elle: owns güvenle taşınamadı ({bad} beklenmedik biçimde yazılmış); anahtarları {dmod.FILE}'a "
                "elle taşı ({feature: <sahip>}), sonra owns'u sil"]
    writes[mpath] = mnew
    if dnew != dtext:
        writes[dpath] = dnew
    return [f"sahiplik: {MANIFEST} owns -> {dmod.FILE} ({len(new)} yeni varlık; alanlarını yaz, alanı olmayan varlık kıyasa girmez; "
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
    if not has_manifest(project):
        return [], []
    try:
        cfg = load(project)
    except LayoutError:
        return [], []
    found = inner_migration_dirs(cfg)
    if not found:
        return [], []
    rel = lambda p: p.relative_to(project.resolve()).as_posix()
    dst = app_home(cfg) / "migrations"
    if len(found) > 1:
        return [], [f"elle: birden çok göç klasörü var ({', '.join(rel(f) for f in found)}); birini {rel(dst)}/ yap, alembic.ini'yi ona göster"]
    if dst.exists():
        return [], [f"elle: {rel(dst)} zaten var; {rel(found[0])} içeriğini oraya birleştir"]
    ini = alembic_ini(cfg) or app_home(cfg) / "alembic.ini"
    if not ini.is_file():
        writes[ini] = alembic_ini_text(cfg, ini.parent)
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


RUNTIME = "arch/runtime.yaml"


def runtime_processes(project: Path) -> set[str] | None:
    """Koddan türetilen süreç adları (arch/runtime.yaml processes); dosya yoksa ya da okunamazsa None
    (okunamayan dosyayı system_map_violations ayrıca söyler)."""
    path = project / RUNTIME
    try:
        data = NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) if path.is_file() else None
    except ValueError:
        return None
    procs = data.get("processes") if isinstance(data, dict) else None
    return set(map(str, procs)) if isinstance(procs, dict) else None


def system_map_violations(cfg: Cfg) -> tuple[list[Violation], list[Violation]]:
    """system.yaml apps ve processes denetimi, kaynak türü ile veritabanı profili (SY; uyarılar ayrı)."""
    sy = system()
    data, bad = sy.read(cfg.project, NIGHTSHIFT.parse_yaml)
    if bad or not data:
        return [], []
    packages = {f"{layer}/{p}" for src in (cfg.inventory, cfg.planned) for layer, names in src.items() for p in names}
    runtime = runtime_processes(cfg.project)
    errs, warns = sy.map_problems(cfg.project, cfg.src, data, packages, runtime, str(cfg.manifest.get("profile") or "") or None)
    if runtime is None and "processes" in data and (cfg.project / RUNTIME).is_file():
        warns.append(f"{RUNTIME} okunamadı; süreçler kodla karşılaştırılmadı (nightshift layout facts yeniden üretir)")
    return [("SY", sy.FILE, m) for m in errs], [("SY", sy.FILE, m + " (uyarı)") for m in warns]


def system_map(cfg: Cfg) -> list[str]:
    """layout map: Mermaid sistem haritası. processes yazılmamışsa koddaki süreçler (arch/runtime.yaml) bağsız çizilir;
    resources yazılmamışsa kaynak kaydı okunur."""
    sy, am = system(), archmap()
    data, bad = sy.read(cfg.project, NIGHTSHIFT.parse_yaml)
    if bad:
        raise LayoutError(f"{sy.FILE} {bad}")
    data = data or {}
    rows = data.get("resources") if "resources" in data else (read_resources(cfg.project)[0] or {})
    rows = {n: r for n, r in rows.items() if isinstance(r, dict)} if isinstance(rows, dict) else {}
    apps = {n: a for n, a in sy.section(data, "apps").items() if isinstance(a, dict)}
    procs = {n: p for n, p in sy.section(data, "processes").items() if isinstance(p, dict)}
    note = []
    if "processes" not in data:
        found = runtime_processes(cfg.project)
        procs = {n: {} for n in sorted(found or ())}
        note.append(f"%% processes {sy.FILE}'da yok: " + (f"koddaki süreçler ({RUNTIME}) bağsız gösterildi" if found
                    else f"koddan süreç türetilmedi ({RUNTIME} yok ya da boş; nightshift layout facts)"))
    proj = am.Project(cfg, list_files(cfg))
    uses = dict(proj.graph()[0])
    dirs = {r.strip("/") for sp in procs.values() for r in sy.names(sp.get("runs"))} - set(uses)
    for mod in proj.idx.mods.values():   # paket olmayan klasörler (worker, interface/http): içindeki modüllerin importları
        top = next((d for d in dirs if mod.path == d or mod.path.startswith(d + "/")), None)
        if top:
            for tpath, tname in mod.imports.values():
                dst = am.pkg_key(proj.idx.resolve(tpath, tname)[0])
                if dst:
                    uses.setdefault(top, set()).add(dst)
    out = sy.mermaid(apps, procs, rows, uses, resources().via_names)
    return out[:1] + note + out[1:]


def infra_brief(project: Path, files: list[str], work: str = "<iş>") -> list[str]:
    """show --for writer|reviewer: işin dokunduğu infra paketleri için kaynak satırı (tür, ortam anahtarları, durum),
    dış kütüphane ve kurulu sürümü, paketi kullananlar. Kaynakta olmayan SDK ya da anahtar gerekiyorsa yetki yoktur."""
    if not has_manifest(project):
        return []
    cfg = load(project)
    if cfg.ts:
        return []
    src = cfg.src.relative_to(cfg.project).as_posix() + "/"
    def key(rel: str) -> str | None:   # mapped projede gerçek yol mantıksal yola çevrilir
        rel = (cfg.view.logical(rel) or rel) if cfg.mapped else rel
        k = archmap().pkg_key(rel)
        part = k.split("/") if k else []
        return k if len(part) == 2 and part[0] == "infra" and part[1] and "." not in part[1] else None
    pkgs = list(dict.fromkeys(k for f in files if f.startswith(src) for k in [key(f[len(src):].rstrip("/"))] if k))
    if not pkgs:
        return []
    rows, bad = read_resources(project)
    file = resource_file(project)
    if bad:
        raise LayoutError(f"{file}: {bad}")
    rows = rows or {}
    proj = archmap().Project(cfg, list_files(cfg))
    used, af = proj.graph()[1], archfacts()
    out = [f"  dış kaynaklar ({file}; burada olmayan kaynak, SDK ya da ortam anahtarı gerekiyorsa: nightshift block {work} yetki-yok):"]
    for pkg in pkgs:
        out.append(f"    {pkg}: " + ("; ".join(resources().package_rows(pkg, rows)) or "kaynak kaydı yok"))
        libs = [af.with_version(proj, e) for e in af._externals(proj, pkg)]
        if libs:
            out.append(f"      kütüphane: {', '.join(libs)}")
        users = sorted(used.get(pkg, ()))
        if users:
            out.append(f"      kullananlar: {', '.join(users[:10])}" + (f" (+{len(users) - 10})" if len(users) > 10 else ""))
    return out


def plan_brief(project: Path, files: list[str], flows: list[str], work: str = "<iş>") -> list[str]:
    """show --for writer|reviewer: işin akışlarını karşılayan FR satırları (kurallarıyla) ve işin dokunduğu varlıkların
    arch/data.yaml dilimi, kayıttan olduğu gibi. Varlık: FR'nin okuduğu ya da yazdığı, akış adımının kullandığı
    (infra/<paket>:<ad>) ya da işin model, repo ve koleksiyon dosyası. Planda olmayan alan, tablo ya da kural yetki dışıdır."""
    rq, dmod, am = requirements(), datamodel(), archmap()
    reqs, rbad = rq.read(project, NIGHTSHIFT.parse_yaml)
    data, dbad = dmod.read(project, NIGHTSHIFT.parse_yaml)
    out = [f"  uyarı: {f} okunamadı ({b}); plan dilimi eksik: tahmin etme" for f, b in ((rq.FILE, rbad), (dmod.FILE, dbad)) if b]
    ids = {f.split("#")[0] for f in flows}   # dal eki (#not_found) akışın kendisi
    sat = satisfies_map(project) if reqs is not None and not rbad else {}
    mine = [r for r in rq.rows(reqs) if any(r["id"] in sat.get(f, []) for f in ids)] if sat else []
    keys: set[str] = set()
    for r in mine:
        keys |= {t.split(".")[0].split("=")[0] for k in ("reads", "writes") for t in rq.targets(r, k)}
    loaded, fbad = am.load_flows(project, NIGHTSHIFT.parse_yaml)
    specs = {f["id"]: f.get("spec") for f in loaded}
    feats = {f"{am.FLOWS_DIR}/{f.split('.')[0]}/" for f in ids}   # yalnız işin akışlarının dosyaları
    out += [f"  uyarı: {rel}: {msg}; akış adımlarının varlıkları eksik olabilir: tahmin etme"
            for _, rel, msg in fbad if any(rel.startswith(x) for x in feats)]
    for f in ids:   # bozuk akış RQ ve F0 denetimine takılır; dilim yalnız okunabileni alır
        spec = specs.get(f) if isinstance(specs.get(f), dict) else {}
        steps = spec.get("steps") if isinstance(spec.get("steps"), list) else []
        if f in specs and (not isinstance(specs[f], dict) or spec.get("steps") not in (None, steps)):
            out.append(f"  uyarı: akış {f} okunamadı (eşleme ya da steps listesi değil); adımlarının varlıkları eksik: tahmin etme")
        for step in steps:
            use = str(step.get("uses") or "") if isinstance(step, dict) else ""
            if ":" in use:
                keys.add(use.split(":", 1)[1])
    for rel in files:   # işin model, repo ya da koleksiyon dosyası (klasörse içindekiler): sahiplik anahtarı (archmap.dep_key)
        paths = [rel]
        if rel.endswith("/") or (project / rel).is_dir():
            here = Path(rel.rstrip("/")).name in am.DATA_DIRS   # klasör models/ repos/ collections/ ise içi
            paths = [p.relative_to(project).as_posix() for d in am.DATA_DIRS
                     for p in sorted((project / rel).glob("*.py" if here else f"**/{d}/*.py"))]
            paths = list(dict.fromkeys(paths))
        for path in paths:
            parts = path.split("/")
            k = am.dep_key("/".join(parts[parts.index("infra"):]).removesuffix(".py")) if "infra" in parts else None
            if k and ":" in k:
                keys.add(k.split(":", 1)[1])
    if mine:   # işin FR'sindeki hata (ör. olmayan alan): writer satırı plan sanmasın
        ids = {r["id"] for r in mine}
        try:
            bad_rq = [m for fr, m in fr_errors(project) if ids & fr]
        except LayoutError as exc:   # show --for çökmez
            bad_rq = [f"denetlenemedi ({exc})"]
        out += [f"  uyarı: gereksinim hatası: {m}; bu satırı plan sayma, nightshift block {work} karar-celiskisi \"<soru>\"" for m in bad_rq]
        raw = reqs.get("rules")
        rules = {str(x.get("id")): x.get("does") for x in (raw if isinstance(raw, list) else []) if isinstance(x, dict)}
        out.append(f"  gereksinimler ({rq.FILE}; işin akışlarını karşılayanlar, olduğu gibi):")
        for r in mine:
            bits = [f"{k}: {', '.join(rq.targets(r, k))}" for k in ("reads", "writes", "uses") if rq.targets(r, k)]
            who = f"{r.get('actor')}" + (f", {r['scope']}" if r.get("scope") else "") + (f", {r['trigger']}" if r.get("trigger") else "")
            out.append(f"    {r['id']} ({who}): {r.get('does')}" + (f"  [{'; '.join(bits)}]" if bits else ""))
            for rid in rq.targets(r, "rules"):
                out.append(f"      kural {rid}: {rules.get(rid, '?')}")
    gaps: list[str] = []
    data_job = any(f"/{d}/" in f"/{rel}" or (project / rel / d).is_dir() for rel in files for d in am.DATA_DIRS)
    if not ids and data_job and data is not None and not dbad:   # veri görevi: kodda henüz olmayan tablo dosyadan çıkmaz
        gaps, names, warn = data_gaps(project, data)
        out += warn
        for n in names:
            keys |= set(dmod.keys_of(n, dmod.entities(data)[n]))
    ents = {n: sp for n, sp in dmod.entities(data).items() if keys & set(dmod.keys_of(n, sp))}
    if gaps:
        out.append("  planla kodun farkı (nightshift layout data-diff; veri görevi bunları kapatır, işine düşeni yaz):")
        out += [f"    {m}" for m in gaps]
    if ents:
        out.append(f"  veri modeli ({dmod.FILE}; planda olmayan alan, tablo ya da kural gerekiyorsa: nightshift block {work} yetki-yok, "
                   "notta 'mimari öneri: …'):")
        out += [f"    {n} ({sp.get('feature')}): {dmod.entity_line(sp)}" for n, sp in ents.items()]
    return out


def data_gaps(project: Path, data: dict) -> tuple[list[str], list[str], list[str]]:
    """Planla kodun farkı (data_problems satırları), farkın andığı varlıklar (mesaj '<varlık>:' ya da '<varlık>.<alan>:' ile
    başlar) ve okuma uyarısı."""
    try:
        cfg = load(project)
        errs, warns = data_problems(cfg) if not cfg.ts else ([], [])
    except Exception as exc:   # show --for çökmez: rol eksik bağlamı bilir
        return [], [], [f"  uyarı: veri kıyası okunamadı ({exc}); veri görevinin varlıkları eksik: tahmin etme"]
    gaps = [m.removesuffix(" (uyarı)") for _, _, m in errs + warns]
    names = [n for n in datamodel().entities(data) if any(m.startswith((f"{n}:", f"{n}.")) for m in gaps)]
    return gaps, names, []


def draft_data(project: Path) -> str:
    """layout draft --data: koddaki SQL modellerinden ya da nosql koleksiyonlarından arch/data.yaml taslağı (yazmaz; datamodel.draft). Planlı alanı olan
    data.yaml varsa reddeder: kıyas layout data-diff'in işidir."""
    cfg = load(project)
    if cfg.ts or str(cfg.manifest.get("profile") or "") not in ("sql", "nosql") or cfg.mapped:
        raise LayoutError("draft --data yalnız sql ya da nosql profilinde ve standart yerleşimde (koddan model okunur)")
    dmod = datamodel()
    planned = [n for n, sp in dmod.entities(cfg.data).items() if sp.get("fields")]
    if planned:
        raise LayoutError(f"{dmod.FILE} planlı alan taşıyor ({', '.join(planned[:5])}): taslak yalnız alansız ya da yokken; "
                          "kodla farkı nightshift layout data-diff verir")
    tables, notes = code_models(cfg)
    manifest_owns = {k: feat for feat, keys in (cfg.manifest.get("owns") or {}).items() for k in keys or []}
    return dmod.draft(tables, notes, cfg.data, manifest_owns)


def edit_list(text: str, block: str, layer: str, change) -> str | None:
    """architecture.yaml '<block>:' altındaki '<layer>: [a, b]' satırını change(öğeler) ile yeniden yazar; satır o blokta
    yoksa None. unplan, register ve resource add ortak kullanır."""
    lines = text.splitlines(keepends=True)
    span = deploymap().block_span(lines, block)   # bloğun içindeki sütun 0 yorumları da blokta sayılır
    if span is None:
        return None
    begin, end = (sum(len(ln) for ln in lines[:i]) for i in span)
    m = re.compile(rf"(?m)^(\s+{re.escape(layer)}:\s*)\[(.*)\](\s*(?:#.*)?)$").search(text, begin, end)
    if not m:
        return None
    items = change([i.strip() for i in m.group(2).split(",") if i.strip()])
    return text[:m.start()] + f"{m.group(1)}[{', '.join(items)}]{m.group(3)}" + text[m.end():]


VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]*")


def resource_add(project: Path, name: str, kind: str, vias: list[str], envs: list[str], decision: str | None,
                 dry: bool) -> list[str]:
    """layout resource add: kaynak satırı (system.yaml resources), envanterde olmayan via için planned.infra ve kararın
    resources bağı birlikte yazılır. Önce hepsi hesaplanır ve yeniden okunarak doğrulanır; biri olmazsa hiçbir şey yazılmaz."""
    sy, dc, parse = system(), decisions(), NIGHTSHIFT.parse_yaml
    cfg = load(project)
    if (project / sy.OLD_RESOURCES).is_file() or (not (project / sy.FILE).is_file() and sy.manifest_has_deploy(project, deploymap())):
        raise LayoutError(f"kaynak kaydı ya da deploy bloğu eski yerinde ({sy.OLD_RESOURCES}, {MANIFEST} deploy:); "
                          f"önce nightshift layout migrate (ikisi de {sy.FILE}'a taşınır)")
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise LayoutError(f"kaynak adı geçersiz: {name} (küçük harf, rakam, - ve _)")
    if not VALUE.fullmatch(kind):
        raise LayoutError(f"--kind geçersiz: {kind!r} (tek sözcük: harf, rakam, . _ -; örnek postgres, redis, email-api)")
    bad_env = [e for e in envs if not ENV_KEY.fullmatch(e)]
    if bad_env:
        raise LayoutError(f"--env geçersiz: {', '.join(bad_env)} (büyük harf ortam anahtarı, örnek DATABASE_URL)")
    vias = list(dict.fromkeys(v.strip().removeprefix("infra/").strip("/") for v in vias if v.strip()))
    if not vias:
        raise LayoutError("--via gerekli: kaynağı kullanan infra paketinin adı")
    for v in vias:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", v):
            raise LayoutError(f"infra paket adı geçersiz: {v}")
    envs = list(dict.fromkeys(envs))
    path = project / sy.FILE
    data, bad = sy.read(project, parse)
    if bad:
        raise LayoutError(f"{sy.FILE} {bad}")
    if name in sy.section(data or {}, "resources"):
        raise LayoutError(f"{name} kaynak kaydında zaten var ({sy.FILE}); satırı elle düzelt")
    want = {"kind": kind, "via": [f"infra/{v}" for v in vias], **({"env": envs} if envs else {})}
    row = "{" + ", ".join(f"{k}: [{', '.join(v)}]" if isinstance(v, list) else f"{k}: {v}" for k, v in want.items()) + "}"
    try:
        new_sy = sy.add_row(sy.raw(path) if path.is_file() else sy.HEAD, name, row, parse, deploymap())
        after = sy.section(parse(sy.body(new_sy)) or {}, "resources").get(name)
    except ValueError as exc:
        raise LayoutError(f"{sy.FILE}: kaynak satırı yazılamadı ({exc}); elle ekle") from None
    if not isinstance(after, dict) or {k: ([str(x) for x in v] if isinstance(v, list) else str(v)) for k, v in after.items()} != want:
        raise LayoutError(f"{sy.FILE}: kaynak satırı güvenle yazılamadı; elle ekle")
    out = [f"{sy.FILE}: resources.{name}" + ("" if path.is_file() else " (dosya açılır)")]
    writes = {path: new_sy}
    plan = [v for v in vias if v not in cfg.inventory.get("infra", []) + cfg.planned.get("infra", [])]
    if plan:
        mpath = getattr(cfg, "manifest_file", None) or manifest_path(project)
        mtext = mpath.read_text(encoding="utf-8")
        if re.search(r"(?m)^planned:", mtext):
            mtext = edit_list(mtext, "planned", "infra", lambda items: items + plan)
            if mtext is None:
                raise LayoutError(f"{MANIFEST}: planned bloğunda 'infra: [...]' satırı yok; ekle ya da paketi önce aç "
                                  f"(nightshift layout scaffold infra {plan[0]})")
        else:
            mtext = mtext.rstrip("\n") + f"\nplanned:\n  infra: [{', '.join(plan)}]\n"
        try:
            got = sy.section(parse(mtext) or {}, "planned")
        except ValueError:
            got = {}
        if not all(v in (got.get("infra") or []) for v in plan):
            raise LayoutError(f"{MANIFEST}: planned.infra güvenle yazılamadı; elle ekle")
        writes[mpath] = mtext
        out.append(f"{MANIFEST}: planned.infra += {', '.join(plan)} (paket kodda açılınca scaffold planned'dan çıkarır)")
    if decision:
        dpath = project / dc.FILE
        dtext = dpath.read_bytes().decode("utf-8-sig") if dpath.is_file() else ""
        try:
            rows = dc.rows_of(dtext, parse)
        except ValueError as exc:
            raise LayoutError(f"{dc.FILE} okunamadı ({exc})") from None
        index, why = dc.resolve(rows, decision)
        if index is None:
            raise LayoutError(f"--decision {decision}: {why}; önce kararı yaz (insan onayıyla)")
        try:
            writes[dpath] = dc.add_resource(dtext, index, name, parse)
        except ValueError as exc:
            raise LayoutError(str(exc)) from None
        out.append(f"{dc.FILE}: {dc.label(rows[index])} resources += {name}")
        if not dc.valid([rows[index]]):
            out.append(f"uyarı: {dc.label(rows[index])} geçerli değil ({dc.status(rows[index])}); kaynak geçerli bir kararla bağlanmalı")
    if dry:
        return ["--dry-run: aşağıdakiler yazılacak, hiçbir şey yazılmadı"] + out
    for p_, body in writes.items():
        p_.parent.mkdir(parents=True, exist_ok=True)
        p_.write_text(body, encoding="utf-8")
    return out + ["yazıldı; sonra nightshift layout check (kod okumuyorsa ortam anahtarı uyarısı beklenir)"]


def decision_problems(project: Path) -> tuple[list[Violation], list[Violation]]:
    """DC: karar kimliği bozuk ya da iki kararda (hata); superseded_by, resources ya da requirements bilinmeyen yere gidiyor (uyarı)."""
    rows, bad = NIGHTSHIFT.read_decisions_file(project / decisions().FILE)
    if bad or not rows:
        return [], []
    res, rbad = read_resources(project)
    data, qbad = requirements().read(project, NIGHTSHIFT.parse_yaml)
    frs = None if qbad or data is None else {str(r.get("id")) for r in requirements().rows(data)}
    scopes = set(app_scopes(project))   # uygulama klasörünün kendi dosyasında kapsam listesi bilinmez (apps kökte yazılı): yalnız biçim denetlenir
    ctr = contract_rules(project)[0]
    errs, warns = decisions().problems(rows, None if rbad or res is None else set(res), frs, scopes or None, set(ctr) or None)
    return [("DC", decisions().FILE, m) for m in errs], [("DC", decisions().FILE, m + " (uyarı)") for m in warns]


def phase_due(project: Path, pid: str):
    """Faz P<n> kapanırken kodda olması gereken varlık ve alanlar: fazı (onu ilk yazan FR'nin fazı) n ya da öncesi olanlar;
    boş bırakılabilen alanı açıkça sonraki fazda yazılan alan sayılmaz. requirements.yaml yoksa hiçbiri."""
    rq = requirements()
    data, bad = rq.read(project, NIGHTSHIFT.parse_yaml)
    if data is None or bad:
        return lambda _e, _f: False
    n, (first, field_first, _) = int(pid[1:]), rq.first_phases(rq.rows(data))
    return lambda e, f: first.get(e, n + 1) <= n and (f is None or field_first.get((e, f), first[e]) <= n)


def code_models(cfg: Cfg) -> tuple[list[dict], list[str]]:
    """Koddaki veri modelleri, profilin okuyucusuyla: sql modeller, nosql koleksiyonlar (aynı kayıt biçimi)."""
    dmod = datamodel()
    return dmod.code_collections(cfg.src) if str(cfg.manifest.get("profile") or "") == "nosql" else dmod.code_tables(cfg.src)


def migration_gap(cfg: Cfg, files: list[str]) -> str | None:
    """sql: değişen dosyalarda model (models/ klasörü, datamodel'in tanıdığı yer) var ama göç (alembic klasörü:
    migrations/ ya da versions/) yok. Uyarıdır: göçsüz model değişikliği de olur."""
    if cfg.ts or str(cfg.manifest.get("profile") or "") != "sql":
        return None
    models = sorted((f for f in files if f.endswith(".py") and Path(f).parent.name == "models"), key=lambda f: f.endswith("__init__.py"))
    if not models or any({"migrations", "versions"} & set(Path(f).parts) for f in files):
        return None
    return (f"model değişti ({', '.join(models[:3])}) ama göç dosyası yok: yeni tablo ya da alan göçsüz canlıya çıkmaz "
            "(alembic revision --autogenerate; ortam kapısının migrate adımı alembic check ile biterse faz kapısı yakalar)")


def alembic_check_missing(cfg: Cfg) -> str | None:
    """sql: ortam kapısı göç adımı alembic check koşmuyorsa model ile göç ayrışması kapıda yakalanmaz (uyarı)."""
    migrate = str(((cfg.manifest.get("tests") or {}).get("env") or {}).get("migrate") or "")
    if (str(cfg.manifest.get("profile") or "") != "sql" or not migrate
            or re.search(r"\balembic(\s+-\S+(\s+[^-\s]\S*)?)*\s+check(?![\w./-])", migrate)   # alt komuttan önce yalnız seçenek (-c x.ini)
            or alembic_ini(cfg) is None):
        return None
    return ("model değişip göç yazılmadıysa faz kapısı fark etmez: architecture.yaml tests.env.migrate adımının sonuna "
            "`&& alembic check` ekle")


def data_problems(cfg: Cfg, phase: str | None = None) -> tuple[list[Violation], list[Violation]]:
    """DM: arch/data.yaml biçimi, owns'un iki yerde durması ve (sql, standart yerleşim) koddaki tablolarla kıyas.
    Planlı ama kodda olmayan uyarıdır (phase verilirse o faza kadar planlanmış olan hatadır); kodda olup planda olmayan
    ve farklı olan hatadır."""
    dmod, data = datamodel(), cfg.data
    if data is None or cfg.ts:
        return [], []
    errs = dmod.problems(data, cfg.inventory.get("features", []) + cfg.planned.get("features", []))
    if cfg.manifest.get("owns"):
        errs.append(f"sahiplik iki yerde: {MANIFEST} owns ve {dmod.FILE}; nightshift layout migrate owns'u data.yaml'a taşır")
    warns: list[str] = []
    if str(cfg.manifest.get("profile") or "") not in ("sql", "nosql") or cfg.mapped:
        warns.append("kod kıyası yalnız sql ya da nosql profilinde ve standart yerleşimde (eşlemeli proje okunmaz)")
    elif not errs:
        tables, notes = code_models(cfg)
        e2, w2 = dmod.diff(data, tables, phase_due(cfg.project, phase) if phase else None)
        errs += e2
        warns += w2 + [f"okunamadı: {n}" for n in notes]
    gap = alembic_check_missing(cfg)
    if gap:
        warns.append(gap)
    return [("DM", dmod.FILE, m) for m in errs], [("DM", dmod.FILE, m + " (uyarı)") for m in warns]


def data_diff(project: Path, phase: str | None = None) -> tuple[list[str], int]:
    """layout data-diff: planlı veri modeli ile koddaki tablolar; (satırlar, hata sayısı). phase: faz kapısı kıyası."""
    cfg = load(project)
    dmod, data = datamodel(), cfg.data
    if data is None:
        return [f"{dmod.FILE} yok: veri kıyası kapalı (isteğe bağlı; planlı veri modeli yazılınca açılır)"], 0
    if cfg.ts:
        raise LayoutError("data-diff yalnız backend için")
    errs, warns = data_problems(cfg, phase)
    ents = dmod.entities(data)
    planned = sum(1 for s in ents.values() if s.get("fields"))
    out = [f"{dmod.FILE}: {len(ents)} varlık ({planned} alanlı, kıyasa giren) · {len(errs)} hata · {len(warns)} uyarı"
           + ("; dosya boş: her tablo için önce {feature: <sahip>} satırı yaz, alanları sonra ekle" if not ents and not dmod.problems(data, []) else "")]
    out += [f"  hata: {m}" for _, _, m in errs]
    out += [f"  uyarı: {m.removesuffix(' (uyarı)')}" for _, _, m in warns]
    if not errs and not warns:
        out.append("  plan ve kod eşit")
    return out, len(errs)


def compose_services(project: Path) -> list[tuple[str, dict]]:
    dm = deploymap()
    paths = sorted((project / dm.ROOT / "docker").glob("compose*.y*ml")) + sorted(project.glob("*compose*.y*ml"))
    return [(p.relative_to(project).as_posix(), sv) for p in paths for sv in dm.services_in(p.read_text(encoding="utf-8", errors="replace"))]


_UIMAP = None


def uimap():
    """Frontend sözleşme haritası (widget states.yaml <-> api.ts <-> backend akışları <-> testler)."""
    global _UIMAP
    if _UIMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_uimap", str(PKG / "scripts" / "uimap.py"))
        spec = importlib.util.spec_from_loader("nightshift_uimap", loader)
        _UIMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_UIMAP)
    return _UIMAP


def ui_project(cfg: "Cfg"):
    from types import SimpleNamespace
    lay = SimpleNamespace(load=load, list_files=list_files, archmap=archmap, LayoutError=LayoutError,
                          main_checkout=main_checkout, has_manifest=has_manifest)
    return uimap().UiProject(lay, cfg)


def load(project: Path) -> Cfg:
    path = manifest_path(project)
    if not path.exists():
        raise LayoutError(f"{MANIFEST} yok ({project}); nightshift layout init <backend|frontend> ile kur")
    manifest = read_yaml(path)
    std = manifest.get("standard")
    if not std or not (STANDARDS / str(std) / "core.yaml").exists():
        raise LayoutError(f"{MANIFEST}: standard geçersiz: {std!r} (olanlar: {', '.join(sorted(p.name for p in STANDARDS.iterdir() if (p / 'core.yaml').exists()))})")
    if not manifest.get("root"):
        raise LayoutError(f"{MANIFEST}: root yok")
    core = read_yaml(STANDARDS / std / "core.yaml")
    profile: dict = {}
    if manifest.get("profile"):
        ppath = STANDARDS / std / "profiles" / f"{manifest['profile']}.yaml"
        if not ppath.exists():
            raise LayoutError(f"{MANIFEST}: profil yok: {manifest['profile']}")
        profile = read_yaml(ppath)
    cfg = Cfg(project, manifest, core, profile)
    cfg.manifest_file = path
    for layer in cfg.inventory:
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: inventory.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
    for layer, names in cfg.planned.items():
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: planned.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
        both = sorted(set(names) & set(cfg.inventory.get(layer, [])))
        if both:
            raise LayoutError(f"{MANIFEST}: {layer}/{both[0]} hem inventory hem planned içinde; kodu açılan paket planned'dan çıkar")
    owns = manifest.get("owns") or {}
    if not isinstance(owns, dict):
        raise LayoutError(f"{MANIFEST}: owns 'feature: [veri, ...]' eşlemesi olmalı")
    data, bad = datamodel().read(project, NIGHTSHIFT.parse_yaml)
    if bad:
        raise LayoutError(f"{datamodel().FILE}: {bad}")
    if data is not None:   # sahipliğin tek yeri; owns iki yerde durursa DM hatası (check), migrate taşır
        cfg.data, cfg.owns = data, datamodel().owns(data)
    else:
        seen: dict[str, str] = {}
        for feat, tables in owns.items():
            if feat != "shared" and feat not in cfg.inventory.get("features", []) + cfg.planned.get("features", []):
                raise LayoutError(f"{MANIFEST}: owns.{feat} envanterde yok")
            if not isinstance(tables or [], list):
                raise LayoutError(f"{MANIFEST}: owns.{feat} liste olmalı ([tablo, ...])")
            for tbl in tables or []:
                if tbl in seen:
                    raise LayoutError(f"{MANIFEST}: '{tbl}' iki sahipli: {seen[tbl]} ve {feat} (tek sahip ya da shared)")
                seen[tbl] = feat
    tests = manifest.get("tests") or {}
    if not isinstance(tests, dict) or set(tests) - {"root", "groups", "mirror", "run", "env"}:
        raise LayoutError(f"{MANIFEST}: tests yalnız root, groups, mirror, run, env alanlarını taşır")
    env = tests.get("env")
    if env is not None:
        if not isinstance(env, dict) or set(env) - {"up", "migrate", "run", "down"} or not env.get("up") \
                or not all(isinstance(v, str) and v.strip() for v in env.values()):
            raise LayoutError(f"{MANIFEST}: tests.env faz çıkışı ortam kapısıdır: up (zorunlu), migrate, run, down; her biri kabuk komutu")
        if not tests.get("run"):
            raise LayoutError(f"{MANIFEST}: tests.env tests.run ister (kapı test takımını koşar)")
        if env.get("run") and "{ids}" not in env["run"]:
            raise LayoutError(f"{MANIFEST}: tests.env.run komutu {{ids}} yer tutucusunu içermeli")
    if tests.get("run") and "{ids}" not in str(tests["run"]):
        raise LayoutError(f"{MANIFEST}: tests.run komutu {{ids}} yer tutucusunu içermeli")
    lib = manifest.get("lib") or {}
    if not isinstance(lib, dict) or set(lib) - {"external"}:
        raise LayoutError(f"{MANIFEST}: lib yalnız external alanını taşır")
    for e in lib.get("external") or []:
        if not isinstance(e, dict) or not e.get("module") or not e.get("why"):
            raise LayoutError(f"{MANIFEST}: lib.external her satırı module ve why ister: {e!r}")
    for exc in cfg.exceptions:
        if not isinstance(exc, dict) or not exc.get("from") or not exc.get("to") or not exc.get("why"):
            raise LayoutError(f"{MANIFEST}: her istisna from, to ve why ister: {exc!r}")
    return cfg


# ── Yol çözümü ───────────────────────────────────────────────────────────────────────────────
def strip_ext(name: str) -> str:
    return os.path.splitext(name)[0]


def layer_of(cfg: Cfg, rel: str) -> str | None:
    parts = rel.split("/")
    first = strip_ext(parts[0]) if len(parts) == 1 else parts[0]
    return first if first in cfg.layers else None


HTTP_DOORS = frozenset({"api", "admin", "webhooks", "realtime", "mcp"})


def logical_rel(rel: str) -> str:
    """HTTP kapısı diskte interface/http/<kapı>/ altındadır. Paket anahtarı interface/<kapı> kalır.
    cli ve events tek kapıdır, yerinde durur. Çekirdek dosyalar interface/http paketidir."""
    parts = rel.split("/")
    if len(parts) >= 3 and parts[0] == "interface" and parts[1] == "http" and strip_ext(parts[2]) in HTTP_DOORS:
        return "/".join(["interface", *parts[2:]])
    return rel


def pkg_of(rel: str) -> str | None:
    parts = logical_rel(rel).split("/")
    if len(parts) < 2:
        return None
    name = strip_ext(parts[1]) if len(parts) == 2 else parts[1]
    return None if name in ("__init__", "index") else name


def prefix_match(prefix: str, rel: str) -> bool:
    prefix = prefix.rstrip("/")
    bare = strip_ext(rel)
    return rel == prefix or bare == prefix or rel.startswith(prefix + "/") or bare.startswith(prefix + "/")


def list_files(cfg: Cfg) -> list[str]:
    out = []
    if not cfg.src.is_dir():
        raise LayoutError(f"kaynak kökü yok: {cfg.src}")
    for dirpath, dirnames, filenames in os.walk(cfg.src):
        dirnames[:] = sorted(d for d in dirnames if d not in ("node_modules", ".git", "__pycache__", ".venv"))
        for name in sorted(filenames):
            if not name.endswith(cfg.exts) or (cfg.ts and name.endswith(".d.ts")):
                continue
            rel = Path(dirpath, name).relative_to(cfg.src).as_posix()
            if not cfg.mapped:
                alt = logical_rel(rel)
                door = alt.split("/")[1] if alt != rel else ""
                if door and not (cfg.src / "interface" / door).exists():
                    rel = alt
            if not any(glob_match(g, rel) for g in cfg.core.get("ignore") or []):
                out.append(rel)
    if cfg.mapped:  # araçlar mantıksal yollarla çalışır; okuma cfg.real ile gerçek dosyaya gider
        out, cfg.clashes = cfg.view.bind(out)
    return out


Violation = tuple[str, str, str]  # (kural, yol, ileti)


# ── A: yerleşim ve adlar ─────────────────────────────────────────────────────────────────────
def name_violations(cfg: Cfg, rel: str) -> list[Violation]:
    names = cfg.core.get("names") or {}
    parts = rel.split("/")
    out: list[Violation] = []
    for d in parts[:-1]:
        if d in (names.get("banned_dirs") or []):
            out.append(("A2", rel, f"yasak klasör adı '{d}': işini söyleyen bir ad ver"))
    stem = strip_ext(parts[-1])
    stem = stem[:-5] if stem.endswith(".test") else stem
    layer = layer_of(cfg, rel)
    if stem in (names.get("banned_files") or []) or stem in ((names.get("layer_banned_files") or {}).get(layer) or []):
        out.append(("A2", rel, f"yasak dosya adı '{stem}': torba ad"))
    for pat in names.get("banned_patterns") or []:
        if glob_match(pat, stem):
            out.append(("A2", rel, f"yasak ad kalıbı '{pat}': tek kavram, tek ad"))
    if stem in (names.get("category_files") or []) and not any(glob_match(g, rel) for g in names.get("category_exempt") or []):
        out.append(("A2", rel, f"dosya kategori adı taşıyamaz '{stem}': paket adı olabilir, dosya adı olamaz"))
    return out


def placement_violations(cfg: Cfg, rels: list[str], whole: bool = True) -> list[Violation]:
    out: list[Violation] = []
    files_spec = cfg.core.get("files") or {}
    root_files = cfg.core.get("root_files") or []
    for rel in rels:
        out += name_violations(cfg, rel)
        for pat in cfg.forbid_paths:
            if glob_match(pat, rel):
                out.append(("A4", rel, f"bu profilde yasak yol: {pat}"))
        if any(glob_match(g, rel) for g in cfg.allow_files):
            continue
        parts = rel.split("/")
        layer = layer_of(cfg, rel)
        if layer is None:
            if len(parts) == 1:
                if parts[0] not in root_files:
                    out.append(("A1", rel, f"kökte yalnız {', '.join(root_files)} olabilir"))
            else:
                out.append(("A1", rel, f"'{parts[0]}' bir katman değil (katmanlar: {', '.join(cfg.layers)})"))
            continue
        spec = cfg.layers[layer] or {}
        pkg = pkg_of(rel)
        if pkg is not None:
            if spec.get("inventory") and pkg in cfg.planned.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' planlı paket, kodu henüz açılmadı: nightshift layout scaffold {layer} {pkg} envantere taşır"))
            elif spec.get("inventory") and pkg not in cfg.inventory.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' envanterde yok: önce nightshift layout scaffold {layer} {pkg}, yapısal değişiklik insan onayı ister"))
            if spec.get("children") and pkg not in spec["children"]:
                out.append(("A1", rel, f"'{layer}/{pkg}' izinli değil (izinliler: {', '.join(spec['children'])})"))
        if layer in (cfg.core.get("packages") or []) and len(parts) == 2 and pkg is not None:
            out.append(("A3", rel, f"{layer} altında tek dosya olmaz, '{pkg}' bir paket (klasör) olmalı"))
        fs = files_spec.get(layer) or {}
        if len(parts) == 3 and fs.get("root"):
            if not any(glob_match(g, parts[2]) for g in fs["root"]):
                out.append(("A3", rel, f"{layer}/{pkg} kökünde bu dosya olmaz (izinliler: {', '.join(fs['root'])})"))
        elif len(parts) > 3:
            inner = "/".join(parts[2:])
            if fs.get("dirs") and parts[2] not in fs["dirs"]:
                out.append(("A3", rel, f"{layer}/{pkg} altında '{parts[2]}' klasörü olmaz (izinliler: {', '.join(fs['dirs'])})"))
            elif fs.get("sub") and not any(glob_match(g, parts[-1]) or glob_match(g, inner) for g in fs["sub"]):
                out.append(("A3", rel, f"alt pakette bu dosya olmaz (izinliler: {', '.join(fs['sub'])})"))
        for shape_dir, shape in cfg.shapes.items():
            if rel.startswith(shape_dir.rstrip("/") + "/"):
                sub = rel[len(shape_dir.rstrip("/")) + 1:]
                if not any(glob_match(g, sub) for g in shape.get("files") or []):
                    out.append(("A4", rel, f"{shape_dir} yalnız şunları taşır: {', '.join(shape.get('files') or [])}"))
    if not whole:
        return out
    present = set(rels)
    for layer, spec in cfg.layers.items():
        for pkg in cfg.inventory.get(layer, []) if (spec or {}).get("inventory") else []:
            if not any(r.startswith(f"{layer}/{pkg}/") or strip_ext(r) == f"{layer}/{pkg}" for r in rels):
                out.append(("A1", f"{layer}/{pkg}", "envanterde var ama klasör yok (uyarı)"))
        fs = (cfg.core.get("files") or {}).get(layer) or {}
        if fs.get("required") and not cfg.mapped:  # eşlemeli yerleşimde paket dosyaları gerçekte yok: uyum sayısında görünür
            pkgs = sorted({pkg_of(r) for r in rels if layer_of(cfg, r) == layer and pkg_of(r)})
            for pkg in pkgs:
                for need in fs["required"]:
                    if f"{layer}/{pkg}/{need}" not in present:
                        out.append(("A3", f"{layer}/{pkg}", f"zorunlu dosya yok: {need}"))
    for shape_dir, shape in ({} if cfg.mapped else cfg.shapes).items():
        if any(r.startswith(shape_dir.rstrip("/") + "/") for r in rels):
            for need in shape.get("required") or []:
                if f"{shape_dir.rstrip('/')}/{need}" not in present:
                    out.append(("A4", shape_dir, f"zorunlu dosya yok: {need}"))
    required = {**(cfg.core.get("require_inventory") or {}), **(cfg.profile.get("require_inventory") or {})}
    for layer, names in required.items():
        for n in names:
            if n not in cfg.inventory.get(layer, []):
                out.append(("A1", MANIFEST, f"inventory.{layer} içinde '{n}' olmalı (profil {cfg.manifest.get('profile')} ister)"))
    return out


# ── B: import kuralları ──────────────────────────────────────────────────────────────────────
def exact_exists(path: Path) -> bool:
    """Büyük/küçük harf duyarlı varlık (macOS dosya sistemi Entitlements ile entitlements'ı aynı sayar)."""
    return path.exists() and path.name in os.listdir(path.parent)


def _root_all(cfg: Cfg, pkg: str) -> set[str]:
    """lib paket kökünün __all__ adları: kökün bilerek açtığı alt modül (`from app.lib.x import evals`) L3 değildir."""
    cache = cfg.__dict__.setdefault("_root_all", {})
    if pkg not in cache:
        names: set[str] = set()
        try:
            tree = ast.parse((cfg.src / "lib" / pkg / "__init__.py").read_text(encoding="utf-8"))
            for n in tree.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and any(isinstance(x, ast.Name) and x.id == "__all__"
                                                                      for x in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                    if isinstance(n.value, (ast.List, ast.Tuple)):
                        names |= {e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        except (OSError, SyntaxError):
            pass
        cache[pkg] = names
    return cache[pkg]


def py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    """İç importlar mantıksal yollarla döner (eşlemeli yerleşimde gerçek modül yolu çevrilir)."""
    found = _py_imports(cfg, cfg.real(rel), text)
    return [(k, cfg.view.module(t)) if k == "int" else (k, t) for k, t in found] if cfg.mapped else found


def _py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    tree = ast.parse(text)
    here = strip_ext(rel).split("/")
    pkg_parts = here[:-1]
    out: list[tuple[str, str]] = []

    def absolute(mod: str) -> tuple[str, str]:
        parts = mod.split(".")
        return ("int", "/".join(parts[1:])) if parts[0] == cfg.pkgname else ("ext", parts[0])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [absolute(a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: max(len(pkg_parts) - (node.level - 1), 0)]
                kind, mod = "int", "/".join(base + (node.module.split(".") if node.module else []))
            else:
                kind, mod = absolute(node.module or "")
            if kind == "ext":
                out.append((kind, mod))
                continue
            subs = [f"{mod}/{a.name}".strip("/") for a in node.names if a.name != "*"]
            real = [s for s in subs if exact_exists(cfg.src / s) or exact_exists(cfg.src / (s + ".py"))]
            if len(real) < len(node.names) or not node.names:
                out.append((kind, mod))
            out += [("int", s) for s in real]
    return out


_TS_FROM = re.compile(r"""(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\sfrom\s+)?['"]([^'"]+)['"]""")
_TS_DYN = re.compile(r"""(?:import|require)\(\s*['"]([^'"]+)['"]\s*\)""")


def ts_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    specs = _TS_FROM.findall(text) + _TS_DYN.findall(text)
    out = []
    for spec in specs:
        if spec.startswith("@/"):
            path = spec[2:]
        elif spec.startswith("."):
            path = os.path.normpath(os.path.join(os.path.dirname(rel), spec)).replace(os.sep, "/")
            if path.startswith(".."):
                continue
        else:
            bits = spec.split("/")
            out.append(("ext", "/".join(bits[:2]) if spec.startswith("@") else bits[0]))
            continue
        path = re.sub(r"\.(tsx?|jsx?)$", "", path.split("?")[0])
        path = re.sub(r"/index$", "", path)
        out.append(("int", path))
    return out


def excepted(cfg: Cfg, rel: str, target: str) -> bool:
    return any(prefix_match(str(e["from"]), rel) and prefix_match(str(e["to"]), target) for e in cfg.exceptions)


def import_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    errors: list[Violation] = []
    warns: list[Violation] = []
    core = cfg.core
    ignore = core.get("import_ignore") or []
    isolated, ordered = core.get("isolated") or [], core.get("ordered") or []
    users: dict[tuple[str, str], set[str]] = {}
    for rel, text in files.items():
        if any(glob_match(g, rel) for g in ignore):
            continue
        s_layer, s_pkg = layer_of(cfg, rel), pkg_of(rel)
        if s_layer is None:
            continue
        try:
            found = ts_imports(cfg, rel, text) if cfg.ts else py_imports(cfg, rel, text)
        except SyntaxError as exc:
            errors.append(("B0", rel, f"ayrıştırılamadı: {exc.msg} (satır {exc.lineno})"))
            continue
        for kind, target in dict.fromkeys(found):
            if kind == "ext":
                allowed = cfg.confine.get(target)
                if allowed is not None and not any(prefix_match(p, rel) for p in allowed):
                    msg = f"'{target}' yalnız {', '.join(allowed)} içinde import edilir" if allowed else f"'{target}' bu standartta yasak"
                    errors.append(("B4", rel, msg))
                continue
            t_layer, t_pkg = layer_of(cfg, target), pkg_of(target)
            if t_layer is None:
                continue
            if (t_layer, t_pkg) != (s_layer, s_pkg) and t_pkg:
                users.setdefault((t_layer, t_pkg), set()).add(s_layer)
            # LK ve L3 import YÖNÜ değil biçim kuralıdır: exceptions (izin verilen yön) onları susturmaz
            if t_layer == "lib" and core.get("lib_rules") and t_pkg:
                own = rel.startswith(f"lib/{t_pkg}/testing.py") or rel.startswith(f"lib/{t_pkg}/testing/")
                if target.split("/")[2:3] == ["testing"] and not own:
                    errors.append(("LK", rel, f"testing.py yalnız testlerindir; üretim kodu import etmez: {target}"))
                    continue
                if s_layer != "lib" and target.count("/") > 1 and not cfg.mapped \
                        and not (target.count("/") == 2 and target.split("/")[2] in _root_all(cfg, t_pkg)):
                    errors.append(("L3", rel, f"lib/{t_pkg} yalnız paket kökünden import edilir: {target}"))
            if excepted(cfg, rel, target):
                continue
            if t_layer != s_layer:
                if t_layer not in ((cfg.layers[s_layer] or {}).get("imports") or []):
                    errors.append(("B1", rel, f"{s_layer} -> {t_layer} import edemez: {target}"))
                elif t_layer == "features" and s_pkg and s_pkg == (core.get("kernel") or {}).get(s_layer):   # issue #11
                    warns.append(("B2", rel, f"çekirdek {s_layer}/{s_pkg} feature bilmez: {target}. Feature'a bağlı "
                                             f"bağımlılığı (caller gibi) yüzeyin deps.py'sine taşı (ör. {s_layer}/http/api/deps.py); "
                                             f"teknik parça {s_layer}/{s_pkg}/security/'de (uyarı)"))
                continue
            if t_pkg is None or t_pkg == s_pkg:
                continue
            kernel = (core.get("kernel") or {}).get(s_layer)
            if s_layer in isolated and kernel and t_pkg == kernel and s_pkg != kernel:
                continue  # yüzey çekirdeği kullanabilir
            if s_layer in isolated and kernel and s_pkg == kernel:
                errors.append(("B2", rel, f"çekirdek {kernel} yüzeyleri bilmez: {t_pkg} (birleştirme main.py'de)"))
                continue
            if s_layer in isolated:
                errors.append(("B2", rel, f"{s_layer} paketleri birbirini import etmez: {s_pkg} -> {t_pkg}"))
            elif s_layer in ordered:
                inv = cfg.inventory.get(s_layer, [])
                if s_pkg in inv and t_pkg in inv:
                    if inv.index(t_pkg) < inv.index(s_pkg):
                        errors.append(("B3", rel, f"{s_pkg} solundaki {t_pkg}'i import edemez (envanter sırası)"))
                    elif target.count("/") > 1 and not cfg.mapped:  # eşlemede paket kökü yok
                        errors.append(("B3", rel, f"{t_pkg} yalnız paket kökünden import edilir: {target}"))
    present = {layer_of(cfg, r) for r in files}
    for layer, allowed_layers in (core.get("needs_user") or {}).items():
        if not any(l in present for l in allowed_layers if l != layer):
            continue  # kullanıcı katmanı henüz yok: kural erken
        for pkg in sorted({pkg_of(r) for r in files if layer_of(cfg, r) == layer and pkg_of(r)}):
            got = users.get((layer, pkg), set())
            if f"{layer}/{pkg}" in (core.get("process_setup") or []):
                continue   # süreç başında bir kez kurulan paket (kayıt yapılandırması): kullanıcısı bootstrap; çağrılmıyorsa CR der
            if not got:
                warns.append(("B5", f"{layer}/{pkg}", "kullanıcısı yok (silinebilir mi?)"))
            elif not got & set(allowed_layers):
                hint = (" (yüzeyin ihtiyacıysa, ör. belge/jeton doğrulama: bir features servisi bu paketi sarar,"
                        " bootstrap o servisi kurar, ara katman yalnız servisi çağırır; standards/backend/README.md"
                        " \"Yüzeyin dış sisteme ihtiyacı\")") if got <= {"bootstrap", "main"} else ""
                errors.append(("B5", f"{layer}/{pkg}", f"yalnız {', '.join(sorted(got))} kullanıyor; yeri o katman olmalı ya da {'/'.join(allowed_layers)} kullanmalı" + hint))
    return errors, warns


_NAME = r'(?:"[^"]+"|(?:\w|\{[^}]*\})+)'
_TABLE = rf"((?:{_NAME}\.)?{_NAME})"
ALTER_RLS = re.compile(rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{_TABLE}([^;\"']*)", re.I)
POLICY_ON = re.compile(rf"\bCREATE\s+POLICY\s+{_NAME}\s+ON\s+{_TABLE}", re.I)


def _table_key(name: str) -> str:
    """'"public"."Notes"' -> 'notes'; 'audit.notes' -> 'audit.notes' (public şeması düşer, başka şema kalır)."""
    schema, _, table = name.replace('"', "").lower().rpartition(".")
    return table if schema in ("", "public") else f"{schema}.{table}"


def _upgrade_sql(text: str) -> str:
    """Göç dosyası downgrade() gövdesi olmadan (modül sabitleri ve yardımcılar dahil); yorum ve docstring'siz, Python
    kaçışlı tırnağı (\\") düz. Geri almadaki ENABLE sayılmaz."""
    code = code_only(text)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code.replace('\\"', '"')
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
    if fn:
        lines = code.splitlines()
        code = "\n".join(lines[:fn.lineno - 1] + lines[fn.end_lineno:])
    return code.replace('\\"', '"')


def migration_root(cfg: Cfg) -> str | None:
    """Kaynak kökü dışındaki göç kökü: alembic.ini'nin script_location'ı (ör. migrations). alembic.ini kaynak kökünden
    proje köküne doğru aranır (monorepo'da backend/alembic.ini); yol dosyanın klasörüne göre çözülür. Göç kökü
    çalışma zamanı paketinin dışında olabilir: göç tablo sahibi rolle dağıtım adımında koşar, uygulama göçü içe almaz."""
    import configparser
    project, src = cfg.project.resolve(), cfg.src.resolve()
    ini = alembic_ini(cfg)
    if ini is None:   # alembic.ini yoksa varsayılan yer: src ve tests ile aynı seviyedeki migrations/
        home = app_home(cfg)
        return (home / "migrations").relative_to(project).as_posix() if (home / "migrations" / "versions").is_dir() else None
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read(ini, encoding="utf-8")
        loc = parser.get("alembic", "script_location", fallback="").strip()
    except (configparser.Error, UnicodeDecodeError):
        return None
    loc = re.sub(r"^%\(here\)s[/\\]?", "", loc).strip()
    if not loc or ":" in loc:   # paket kaynağı (paket:yol) kaynak kökünün içindedir
        return None
    path = (ini.parent / loc).resolve()
    if path == src or src in path.parents or not path.is_dir():
        return None   # kaynak kökünün içinde: varsayılan yer
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return None


def alembic_ini(cfg: Cfg) -> Path | None:
    """Geçerli alembic.ini: kaynak kökünden proje köküne doğru ilk bulunan (monorepo'da backend/alembic.ini)."""
    project, d = cfg.project.resolve(), cfg.src.resolve()
    while True:
        if (d / "alembic.ini").is_file():
            return d / "alembic.ini"
        if d == project or project not in d.parents:
            return None
        d = d.parent


SKIP_DIRS = {"node_modules", "__pycache__", "site-packages", "venv", "dist", "build"}


def walk_own(project: Path):
    """os.walk, projenin kendi klasörleriyle: gizli klasörler (.git, .venv), bağımlılık ve üretim klasörleri budanır
    (sanal ortamdaki alembic paketi sahte göç alanı açmasın)."""
    for here, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        yield here, dirs, files


def app_home(cfg: Cfg) -> Path:
    """Uygulama klasörü: src ve tests'in durduğu yer (src/app -> proje kökü; backend/src/app -> backend). Göçler ve
    alembic.ini burada durur."""
    project = cfg.project.resolve()
    try:
        return project / (app_folder(cfg.src.resolve().relative_to(project).as_posix()) or ".")
    except ValueError:   # kaynak kökü proje dışında
        return project


MIGRATION_INI = STANDARDS / "backend/profiles/sql/alembic.ini"


def alembic_ini_text(cfg: Cfg, home: Path) -> str:
    """Şablon alembic.ini; prepend_sys_path kaynak klasörünü (src/app -> src; app -> uygulama klasörü) ini'ye göre gösterir."""
    srcdir = os.path.relpath(cfg.src.resolve().parent, home.resolve())
    return MIGRATION_INI.read_text(encoding="utf-8").replace("%(here)s/src", "%(here)s" + ("" if srcdir == "." else "/" + srcdir))


def inner_migration_dirs(cfg: Cfg) -> list[Path]:
    """Kaynak kökünün içindeki göç klasörleri (eski yer: infra/<paket>/migrations, .py taşıyan). Eşlenmiş (mapped)
    projede göçün yeri projenin kendi düzenidir: aranmaz."""
    if cfg.ts or cfg.mapped or str(cfg.manifest.get("profile") or "") != "sql" or not cfg.src.is_dir():   # nosql'de göç yasak yoldur (A4)
        return []
    return sorted(d.resolve() for d in cfg.src.glob("infra/*/migrations") if d.is_dir() and any(d.rglob("*.py")))


def outside_migrations(cfg: Cfg) -> dict[str, str]:
    """Kaynak kökü dışındaki göç kökünün sürüm dosyaları (proje köküne göre yol)."""
    root = migration_root(cfg)
    if not root:
        return {}
    return {f"{root}/versions/{p.name}": p.read_text(encoding="utf-8", errors="replace")
            for p in sorted((cfg.project / root / "versions").glob("*.py")) if p.name != "__init__.py"}


def tenancy(project: Path) -> tuple[str | None, str | None]:
    """Kiracı modeli kararı (arch/decisions.yaml'da subject: tenancy, choice: single|multi; yerine geçen sayılmaz).
    Dönüş: (single|multi|None, sorun)."""
    rows, bad = NIGHTSHIFT.read_decisions_file(project / "arch/decisions.yaml")
    if bad:
        return None, f"arch/decisions.yaml okunamadı ({bad}): kiracı modeli kararı okunamadı, RLS kuralları kararsız denetlenir"
    rows = [d for d in rows if str(d.get("subject") or "").strip().lower() == "tenancy"
            and str(d.get("status") or "").strip().lower() not in ("superseded", "open")]
    choices = [str(d.get("choice") or "").strip().lower() for d in rows]
    if not choices:
        return None, None
    if len(set(choices)) > 1:
        return None, f"iki etkin tenancy kararı çelişiyor ({', '.join(choices)}): eskisini status: superseded yap"
    return (choices[-1], None) if choices[-1] in ("single", "multi") else \
        (None, f"tenancy kararının seçimi single ya da multi olmalı: {choices[-1] or '-'}")


OWNER_ONLY = re.compile(r"(?m)#[ \t]*rls-owner-only:[ \t]*([\w.\"]+)[ \t]+\S[^\n]{2,}")   # gerekçe aynı satırda   # bilerek politikasız tablo: "# rls-owner-only: <tablo> <gerekçe>"


def migration_warnings(files: dict[str, str], outside: dict[str, str] | None = None, tenancy_choice: str | None = None,
                       roles: bool = False) -> tuple[list[Violation], list[Violation]]:
    """MG: göç sürümünde geri alma (downgrade) yok ya da boş. Sütun silme gibi tek yönlü göç bile gerekçesini
    downgrade gövdesinde yazar (raise NotImplementedError("...") boş sayılmaz).
    RLS: göçler downgrade() gövdesi olmadan okunur; bir göçte DISABLE edilen tablo sayılmaz (alembic dosya adları
    sırayı vermez). Politikası olan
    RLS tablosu FORCE ister (yoksa sahip aşar); politikası hiç olmayan RLS tablosunu sahibi olmayan uygulama rolü hiç
    göremez: hata vermeden boş sonuç (Postgres'te denendi). Bu durumda FORCE önerilmez, sahibi de kilitler. Tablo adı
    koddan gelirse ({t}) ad bilinmez: politika denetlenmez, FORCE sayıyla denetlenir.
    Kiracı modeli (issue #12): tek kiracılıda FORCE istenmez (RLS açılırsa uygulama rolüne politika yeter). Karar yazılıysa
    ve iki rol kuruluyorsa politikasız RLS tablosu hatadır: uygulama rolü o tabloyu hiç okuyamaz. Dönüş: (hatalar, uyarılar)."""
    out: list[Violation] = []
    errs: list[Violation] = []
    versions = {rel: text for rel, text in sorted(files.items())
                if glob_match("infra/*/migrations/versions/*.py", rel) and not rel.endswith("__init__.py")}
    versions.update(outside or {})   # paket dışı göç kökü (alembic.ini script_location)
    enabled: dict[str, str] = {}      # tablo -> RLS'yi açan göç
    disabled: set[str] = set()
    forced: set[str] = set()
    policies: set[str] = set()
    dynamic = {"enable": [], "force": 0, "policy": 0}
    unforced_later: set[str] = set()
    owner_only = {_table_key(m.group(1)) for text in versions.values() for m in OWNER_ONLY.finditer(text)}
    roles = roles or any(deploymap().app_role(_upgrade_sql(text)) for text in versions.values())   # yorum ve docstring'siz   # rolü göçle kuran proje
    for rel, text in versions.items():
        sql = _upgrade_sql(text)
        state: dict[str, str] = {}   # dosya içinde sıra bilinir: tablonun son ENABLE/DISABLE'ı
        force: dict[str, bool] = {}  # ve son FORCE/NO FORCE'u
        for m in ALTER_RLS.finditer(sql):
            key, clause = _table_key(m.group(1)), m.group(2).upper()
            for act in re.finditer(r"\b(ENABLE|DISABLE|(NO\s+)?FORCE)\s+ROW\s+LEVEL", clause):
                word = act.group(1).split()[0]
                if "{" in key:
                    if word == "ENABLE":
                        dynamic["enable"].append(rel)
                    elif word == "FORCE":
                        dynamic["force"] += 1
                elif word in ("ENABLE", "DISABLE"):
                    state[key] = word
                else:
                    force[key] = word == "FORCE"
        for key, word in state.items():   # dosyalar arası sıra bilinmez (alembic adları): son durumu DISABLE olan sayılmaz
            if word == "DISABLE":
                disabled.add(key)
            else:
                enabled[key] = rel
        for key, on in force.items():
            (forced if on else unforced_later).add(key)
        for m in POLICY_ON.finditer(sql):
            key = _table_key(m.group(1))
            if "{" in key:
                dynamic["policy"] += 1
            else:
                policies.add(key)
    by_file: dict[str, list[str]] = {}
    forced -= unforced_later   # bir göçte NO FORCE ile biten tablo FORCE'suz sayılır
    for t, rel in enabled.items():
        if t in disabled:
            continue
        by_file.setdefault(rel, []).append(t)
    for rel, tables in sorted(by_file.items()):
        bare = sorted(t for t in tables if t not in policies and t not in owner_only) if not dynamic["policy"] else []
        if bare and tenancy_choice and roles:
            errs.append(("MG", rel, f"uygulama bu tabloları okuyamaz: {', '.join(bare)} RLS açık, politikası yok ve uygulama "
                                    "sahibi olmayan rolle bağlanıyor (iki rol kurulu): hata vermeden boş sonuç. "
                                    + ("Tek kiracılı projede RLS'yi açma (koruma rol yetkileriyle) ya da uygulama rolüne politika yaz"
                                       if tenancy_choice == "single" else "Kiracı politikasını yaz (ENABLE + politika + FORCE)")
                                    + "; bilerek yalnız sahibin kullandığı tabloysa göçe '# rls-owner-only: <tablo> <gerekçe>' yaz"))
        elif bare:
            out.append(("MG", rel, f"RLS açılıyor ama politikası yok: {', '.join(bare)}. Sahibi olmayan uygulama rolü bu tabloda "
                                   "hiçbir satır görmez (hata vermeden). Uygulama rolüne politika yaz ya da RLS'yi açma; "
                                   "tek kiracılı projede koruma rol yetkileriyledir (uyarı)"))
        unforced = sorted(t for t in tables if t in policies and t not in forced) if not dynamic["force"] and tenancy_choice != "single" else []
        if unforced:
            out.append(("MG", rel, f"RLS politikalı tabloda FORCE ROW LEVEL SECURITY yok: {', '.join(unforced)}. "
                                   "FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)"))
    if len(dynamic["enable"]) > dynamic["force"] and tenancy_choice != "single":
        out.append(("MG", dynamic["enable"][0], "RLS koddan gelen tablo adıyla açılıyor ({...}) ama aynı biçimde FORCE ROW LEVEL "
                                                "SECURITY yok: politikalı tabloda tablo sahibi RLS'yi aşar (uyarı)"))
    for rel, text in versions.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
        body = [b for b in (fn.body if fn else []) if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
        if fn is None or all(isinstance(b, ast.Pass) for b in body):
            out.append(("MG", rel, "downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini "
                                   "raise NotImplementedError(\"...\") ile yaz (uyarı)"))
    if enabled and tenancy_choice is None:
        out.append(("MG", next(iter(enabled.values())), "göçler RLS açıyor ama kiracı modeli kararı yok: arch/decisions.yaml'a "
                                                        "{subject: tenancy, choice: single|multi} yaz; RLS kuralları ona göre "
                                                        "denetlenir (uyarı)"))
    return errs, out


ENGINE_CALLS = ("create_engine", "create_async_engine", "engine_from_config", "async_engine_from_config")


LOG_SETUP = {"basicConfig", "dictConfig", "fileConfig", "configure_logging"}
CLOCK_CALLS, ID_CALLS = {"now", "utcnow", "today"}, {"uuid4", "uuid1"}
CORE_BASELINE = frozenset({"errors", "actor", "events", "clock", "ids", "context", "retry", "pagination"})
NET_MODULES = frozenset({"socket", "urllib", "http", "requests", "httpx", "aiohttp"})


def _leaf(n) -> tuple[str, str]:
    """Çağrı ya da başvuru adı ve sahibi: datetime.now -> (now, datetime); uuid4 -> (uuid4, "")."""
    if isinstance(n, ast.Attribute):
        owner = n.value
        return n.attr, owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
    return getattr(n, "id", ""), ""


def _core_choices(cfg: Cfg) -> dict[str, dict] | None:
    """core:<modül> kararları. Dosya okunamazsa None (üyelik o tur denetlenmez)."""
    rows, bad = NIGHTSHIFT.read_decisions_file(cfg.project / decisions().FILE)
    if bad:
        return None
    out: dict[str, dict] = {}
    for d in decisions().valid(rows):
        sub = str(d.get("subject") or "").strip()
        if sub.startswith("core:"):
            out[sub[len("core:"):]] = d
    return out


def _core_users(cfg: Cfg, files: dict[str, str]) -> dict[str, set[str]]:
    """core/<modül> dosyasını import eden katmanlar. Çekirdeğin kendi import'u sayılmaz."""
    users: dict[str, set[str]] = {}
    for rel, text in files.items():
        layer = layer_of(cfg, rel)
        if layer in (None, "core") or cfg.ts:
            continue
        try:
            found = py_imports(cfg, rel, text)
        except SyntaxError:
            continue
        for kind, target in found:
            parts = target.split("/")
            if kind == "int" and parts[0] == "core" and len(parts) >= 2:
                users.setdefault(strip_ext(parts[1]), set()).add(layer)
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
    env_reads = deploymap().env_reads
    logged = False
    for rel, text in sorted(files.items()):
        layer = layer_of(cfg, rel)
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
        out.append(("CR", decisions().FILE, "arch/decisions.yaml okunamadı; çekirdek üyeliği bu tur denetlenmedi (uyarı)"))
        return out
    users = _core_users(cfg, files)
    for rel, text in sorted(files.items()):
        parts = rel.split("/")
        if len(parts) != 2 or parts[0] != "core" or not rel.endswith(".py"):
            continue
        name = strip_ext(parts[1])
        if name in CORE_BASELINE or name == "__init__":
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        got = py_imports(cfg, rel, text)
        layer_hit = next((t for k, t in got if k == "int" and layer_of(cfg, t) not in (None, "core")), None)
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


def except_warnings(files: dict[str, str]) -> list[Violation]:
    """EX (uyarı): geniş yakalama (`except Exception`, `BaseException`, çıplak `except:`) hatayı yutuyor: gövdede ne `raise`
    ne kayıt çağrısı var ve satırda `# noqa: BLE001 — gerekçe` yok. Yeniden fırlatan, kaydeden ya da gerekçesini yazan geçer."""
    out: list[Violation] = []
    for rel, text in sorted(files.items()):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue   # D0 bildirir
        lines = text.splitlines()
        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
            names = {getattr(e, "id", "") for e in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])} if h.type else {""}
            if not names & (BROAD_EXCEPT | {""}):
                continue
            body = [n for s in h.body for n in ast.walk(s)]
            if any(isinstance(n, ast.Raise) for n in body) or any(
                    isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in LOG_METHODS for n in body):
                continue
            if "noqa: BLE001" in (lines[h.lineno - 1] if h.lineno <= len(lines) else ""):
                continue
            out.append(("EX", rel, f"satır {h.lineno}: geniş yakalama hatayı yutuyor; kaydet, yeniden fırlat ya da satıra "
                        "`# noqa: BLE001 — <gerekçe>` yaz (uyarı)"))
    return out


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
                data = NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}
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


_OAS_TYPE = {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}


def _oas_prop(members: list[str]) -> dict:
    """Python tip üyelerini OpenAPI 3 özelliğine çevirir. Onay hâlâ *In/*Out alan karşılaştırmasındadır."""
    nullable = "None" in members
    rest = [m for m in members if m != "None"]
    if len(rest) == 1 and rest[0].startswith("list[") and rest[0].endswith("]"):
        prop = {"type": "array", "items": _oas_prop([rest[0][5:-1]])}
    elif len(rest) == 1 and rest[0] in _OAS_TYPE:
        prop = {"type": _OAS_TYPE[rest[0]]}
    elif len(rest) == 1:
        prop = {"$ref": f"#/components/schemas/{rest[0]}"}
    elif len(rest) > 1:
        prop = {"oneOf": [_oas_prop([m]) for m in rest]}
    else:
        prop = {}
    if nullable:
        prop["nullable"] = True
    return prop


def derive_openapi(files: dict[str, str]) -> dict:
    """features/**/schema.py içindeki *In/*Out sınıflarından OpenAPI bileşenleri. Alan satırındaki `# contract:` kimliği
    `x-contract` olur (CT ile aynı kimlik). paths boştur: uçlar çatının işidir. Kırıcı değişiklik `schema_breaks` ile onaylanır."""
    am = archmap()
    schemas: dict[str, dict] = {}
    for rel, text in sorted(files.items()):
        if not rel.endswith("schema.py") or "/features/" not in f"/{rel}":
            continue
        fields = am._schema_fields(text)
        lines = text.splitlines()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef) or node.name not in fields:
                continue
            props: dict[str, dict] = {}
            required: list[str] = []
            side = "Out" if node.name.endswith("Out") else "In"
            for st in node.body:
                if not (isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)):
                    continue
                wire = am._wire_name(st, side)
                if wire not in fields[node.name]:
                    continue
                members, has_default = fields[node.name][wire]
                prop = _oas_prop(members)
                line = lines[st.lineno - 1] if 0 < st.lineno <= len(lines) else ""
                bound = CONTRACT_BIND.search(line)
                if bound:
                    prop["x-contract"] = bound.group(1)
                props[wire] = prop
                if not has_default:
                    required.append(wire)
            schema = {"type": "object", "properties": props}
            if required:
                schema["required"] = required
            schemas[node.name] = schema
    return {"openapi": "3.0.3", "info": {"title": "api", "version": "0"}, "paths": {},
            "components": {"schemas": schemas}}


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
    sy = system()
    data, _ = sy.read(cfg.project, NIGHTSHIFT.parse_yaml)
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


PLAIN_ERRORS = {"Exception", "BaseException", "RuntimeError", "ValueError", "OSError", "IOError", "ConnectionError",
                "TimeoutError", "PermissionError"}   # LookupError/KeyError değil: önbellek ıskası arıza sayılmaz
# Veri paketi işareti (içerik): depo, göç ya da işlem birimi taşıyan infra paketinde istemci şekli ve boy bakılmaz, CR
# bakılır. DATA_PKGS ise ad: yalnız scaffold'un türsüz açılışta hangi iskeleti seçeceğini söyler.
DATA_MARKERS = {"repos", "migrations", "engine.py", "uow.py"}
HELPER_MIN_STMTS = 3   # bundan kısa özel yardımcı tekrar sayılmaz


def client_roles(cfg: Cfg) -> dict[str, str]:
    """İstemci paketinin dosya rolleri (core.yaml client_shape.files)."""
    return (cfg.core.get("client_shape") or {}).get("files") or {}


def is_client(layer: str, kind: str | None, name: str) -> bool:
    """scaffold: açık --kind client ya da türsüz ve veri adı (store, database…) olmayan infra paketi."""
    return layer == "infra" and (kind == "client" or kind is None and name not in DATA_PKGS)


def _helper_key(fn: ast.AST) -> str | None:
    """Özel yardımcının ad bağımsız gövde özeti: parametre ve yerel adlar sıra numarasına çevrilir; self/cls düşer."""
    body = fn.body[1:] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else fn.body
    if sum(isinstance(s, ast.stmt) for b in body for s in ast.walk(b)) < HELPER_MIN_STMTS:
        return None
    if any(isinstance(n, ast.Attribute) and getattr(n.value, "id", None) == "self" for b in body for n in ast.walk(b)):
        return None   # nesnenin istemcisini kullanan metot ağ yapar: core'a taşınamaz
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs if a.arg not in ("self", "cls")]
    local = args + [n.id for b in body for n in ast.walk(b) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    names = {v: f"v{i}" for i, v in enumerate(dict.fromkeys(local))}

    class Rename(ast.NodeTransformer):
        def visit_Name(self, n):
            return ast.Name(id=names.get(n.id, n.id), ctx=n.ctx)

    return f"{len(args)}:" + "".join(ast.dump(Rename().visit(copy.deepcopy(b))) for b in body)


def _runtime_text(tree: ast.Module) -> str:
    """if TYPE_CHECKING blokları çıkarılmış kaynak: yalnız tip için yapılan import çalışma anında yön kurmaz."""
    tree = copy.deepcopy(tree)

    class Drop(ast.NodeTransformer):
        def visit_If(self, n):
            t = n.test
            if getattr(t, "id", None) == "TYPE_CHECKING" or getattr(t, "attr", None) == "TYPE_CHECKING":
                return n.orelse or ast.Pass()
            return self.generic_visit(n)

    return ast.unparse(Drop().visit(tree))


def client_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """İstemci şekli (issue #13, uyarı). Veri paketi (profil şekli ya da depo/model taşıyan paket) ve süreç kurulumu
    dışındaki infra paketi core.yaml client_shape'e uyar: dosya başına tek rol ve paket içi yön (A4; eşlemeli yerleşimde
    bakılmaz), modül boyu (SZ). Sağlayıcı hatası core.errors ailesinden türer, Retry-After core.retry'den okunur (CR).
    Bütün infra'da aynı gövdeli özel yardımcı iki pakette yazılmışsa core'a taşınır (CR)."""
    shape = cfg.core.get("client_shape")
    if not shape:
        return []
    roles, order, limit = client_roles(cfg), list(shape.get("order") or []), int(shape["max_lines"])
    skip = set(cfg.shapes) | set(cfg.core.get("process_setup") or [])
    data = {r.split("/")[1] for r in files if r.startswith("infra/") and r.count("/") >= 2 and r.split("/")[2] in DATA_MARKERS}
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    family = "class ProviderError" in files.get("core/errors.py", "")
    retry_users = {r.split("/")[1] for r, t in files.items() if r.startswith("infra/") and ("core.retry" in t or "core import retry" in t)}
    retry_hint = "" if "core/retry.py" in files else "; projede yok: nightshift layout scaffold infra <ad> yazar ya da şablondan kopyala"
    out: list[Violation] = []
    seen: dict[str, list[tuple[str, str, int]]] = {}
    pkgs: dict[str, set[str]] = {}
    am = archmap()
    for rel, text in sorted(files.items()):
        parts = rel.split("/")
        if parts[0] != "infra" or len(parts) < 3 or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        pkg = parts[1]
        for fn in ast.walk(tree):   # özel yardımcı (modül fonksiyonu ya da metot): aynı gövde iki pakette
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("_") and not fn.name.startswith("__"):
                key = _helper_key(fn)
                if key:
                    seen.setdefault(key, []).append((pkg, rel, fn.lineno))
        if f"infra/{pkg}" in skip:
            continue
        name = "/".join(parts[2:])
        if pkg not in data:
            pkgs.setdefault(pkg, set()).add(name)
        if name in order and not cfg.mapped and pkg not in data:
            mine = [t for k, t in py_imports(cfg, rel, _runtime_text(tree)) if k == "int" and
                    (t == f"infra/{pkg}" or t.startswith(f"infra/{pkg}/"))]
            hit = {"__init__.py" if t == f"infra/{pkg}" else strip_ext(t.split("/")[2]) + ".py" for t in mine}
            later = [f for f in order[order.index(name) + 1:] if f in hit] + (["__init__.py"] if "__init__.py" in hit else [])
            if later:
                out.append(("A4", rel, f"paket içi yön ters: {name} {', '.join(later)} dosyasını import ediyor "
                                       f"(sıra: {' → '.join(order)}; paket kökü client'ı taşır) (uyarı)"))
        n = am.code_lines(text, tree)
        if n > limit and pkg not in data:
            out.append(("SZ", rel, f"{n} kod satırı (sınır {limit}): rolüne göre böl (hatalar errors, tipler types, "
                                   "yanıt çevirme parse, kimlik doğrulama credentials) (uyarı)"))
        if name != "verify.py":   # gelen webhook imza hatası sağlayıcı hatası değildir
            for c in tree.body:
                if isinstance(c, ast.ClassDef) and not c.name.startswith("_") and _bases(c) & PLAIN_ERRORS:
                    hint = "" if family else "; projede yok: standards/backend/template/src/core/errors.py'den ekle"
                    out.append(("CR", rel, f"{c.name}:{c.lineno} sağlayıcı hatası core.errors ailesinden türer (ProviderError, "
                                           f"RateLimited, Unavailable, Rejected, Misconfigured{hint}); feature tek kuralla karar verir (uyarı)"))
        if any(isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.strip().lower() == "retry-after"
               for c in ast.walk(tree)) and pkg not in retry_users:
            out.append(("CR", rel, "Retry-After başlığı geçiyor ama paket core.retry kullanmıyor: retry_after(başlık, "
                                   f"clock.now()) sayı, tarih, negatif ve okunamayan değeri tek yerde çözer{retry_hint} (uyarı)"))
    if not cfg.mapped:
        for pkg, names in sorted(pkgs.items()):
            stray = sorted(f for f in names if f not in roles)
            if stray:
                out.append(("A4", f"infra/{pkg}", f"istemci paketinde şekil dışı dosya: {', '.join(stray)}; izinliler: "
                                                  f"{', '.join(roles)} (docs/backend/infra.md \"İstemci şekli\") (uyarı)"))
            for need in shape.get("required") or []:
                if need not in names:
                    out.append(("A4", f"infra/{pkg}", f"istemci paketinde zorunlu dosya yok: {need} (uyarı)"))
    for group in seen.values():
        if len({p for p, _, _ in group}) > 1:
            (_, rel, line), *rest = group
            out.append(("CR", rel, f"satır {line}: aynı gövdeli özel yardımcı şurada da var: "
                                   f"{', '.join(f'{prefix}/{r}:{ln}' for _, r, ln in rest)}; ortak teknik parçayı core'a taşı "
                                   "(Retry-After için core.retry) (uyarı)"))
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
    for rule in [*(cfg.core.get("content") or []), *(cfg.profile.get("content") or []), *thin_rules(cfg)]:
        for rel, text in code.items():
            if not glob_match(rule["glob"], rel):
                continue
            if rule.get("require") and not re.search(rule["require"], text):
                out.append(("C1", rel, rule["why"]))
            if rule.get("forbid") and re.search(rule["forbid"], text):
                out.append(("C1", rel, rule["why"]))
    return out


def _ann_names(node: ast.AST | None, plain: frozenset = frozenset(), typed_ok: bool = False) -> set[str] | None:
    """Tip notundaki adlar (None = not yok). Literal[...] içi ve düz değerli dict[...] atlanır; tırnaklı not çözülür.
    typed_ok: parametreli dict/Mapping[...] kabın kendisi ham sayılmaz, yalnız içindeki tipler bakılır (C2L)."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return {node.value}
    out: set[str] = set()
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name):
            if n.value.id == "Literal":
                continue
            if n.value.id in ("dict", "Dict", "Mapping") and plain and (_ann_names(n.slice, plain, typed_ok) or set()) <= plain:
                continue  # dict[str, int] gibi sayım/özet: ham veri değil
            if typed_ok and n.value.id in ("dict", "Dict", "Mapping", "Sequence", "list", "tuple", "set", "frozenset", "Iterable"):
                stack.append(n.slice)
                continue  # Mapping[str, MeterRights]: kap tipli, içerik bakılır
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
            continue
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out |= _ann_names(n, plain, typed_ok) or set()
        stack += list(ast.iter_child_nodes(n))
    return out - {"None"}


# Bağlantı açan çağrılar (MetaData(), text() gibi bildirimler değil)
CLIENT_CALL = re.compile(r"(Client|Pool|Redis|Session|Connection|Stripe|OpenAI|Anthropic)$|^(create_(async_)?engine|connect|from_url|(async_)?sessionmaker)$")


def _bases(cls: ast.ClassDef) -> set[str]:
    return set().union(*(_ann_names(b) or set() for b in cls.bases)) if cls.bases else set()


def _callables(tree: ast.AST, only_suffix: str | None = None):
    """Açık yüzey: (ad, fonksiyon, parametreler). Sınıf metotları ve (only_suffix yoksa) modül fonksiyonları."""
    for n in getattr(tree, "body", []):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_") and only_suffix is None:
            yield n.name, n, [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]
        if not isinstance(n, ast.ClassDef) or n.name.startswith("_") or (only_suffix and not n.name.endswith(only_suffix)):
            continue
        if any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(n)):
            continue
        for fn in n.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("_"):
                args = [a for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs] if a.arg not in ("self", "cls")]
                yield f"{n.name}.{fn.name}", fn, args


def contract_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    """C2 servis In alır Out döner; C3 şema yalnız In/Out; C4 depo model alır model döner; C5 feature'da port yok;
    C6 modül düzeyinde istemci ve global durum yok. Uyarı: HP tek kullanıcılı yardımcı, SZ büyüyen servis."""
    c = cfg.core.get("contract") or {}
    if not c:
        return [], []
    errors: list[Violation] = []
    warns: list[Violation] = []
    trees: dict[str, ast.AST] = {}
    for rel, text in files.items():
        try:
            trees[rel] = ast.parse(text)
        except SyntaxError:
            pass  # D0 ayrıca bildirir
    enums = {n.name for tr in trees.values() for n in ast.walk(tr) if isinstance(n, ast.ClassDef) and any(x.endswith("Enum") for x in _bases(n))}
    raw, boxes = set(c.get("raw") or []), set(c.get("containers") or [])
    scalars = frozenset(c.get("scalars") or []) | enums
    sch, svc, repo, hlp = (c.get(k) or {} for k in ("schema", "service", "repo", "helpers"))
    ctx = [*(svc.get("context") or []), *((cfg.profile.get("contract") or {}).get("context") or []), *(cfg.manifest.get("context") or [])]
    sdks = {k.split(".")[0] for k in cfg.confine}
    for rel, tree in sorted(trees.items()):
        text = files[rel]
        if rel.startswith(("features/", "infra/")):
            mine = set()
            for n in tree.body:
                if isinstance(n, ast.Import):
                    mine |= {(a.asname or a.name).split(".")[0] for a in n.names if a.name.split(".")[0] in sdks}
                elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in sdks and not n.level:
                    mine |= {a.asname or a.name for a in n.names}
            for n in tree.body:
                val = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) else None
                root = val.func if isinstance(val, ast.Call) else None
                leaf = getattr(root, "attr", getattr(root, "id", ""))
                while isinstance(root, ast.Attribute):
                    root = root.value
                if isinstance(root, ast.Name) and root.id in mine and CLIENT_CALL.search(leaf):
                    errors.append(("C6", rel, f"satır {n.lineno}: modül düzeyinde istemci kuruluyor; süreç ömürlü nesneyi bootstrap kurar, sınıf constructor'dan alır"))
            for n in ast.walk(tree):
                if isinstance(n, ast.Global):
                    errors.append(("C6", rel, f"satır {n.lineno}: global durum; nesneyi bootstrap kurar, constructor'dan verilir"))
                elif isinstance(n, ast.ClassDef) and "SingletonMeta" in _bases(n) | {getattr(k.value, "id", "") for k in n.keywords}:
                    errors.append(("C6", rel, f"{n.name}:{n.lineno} tekil (singleton) kalıbı; nesneyi bootstrap bir kez kurar"))
        if rel.startswith("features/"):
            for n in ast.walk(tree):
                if isinstance(n, ast.ClassDef) and "Protocol" in _bases(n):
                    errors.append(("C5", rel, f"{n.name}:{n.lineno} feature içinde port (Protocol) tanımlanmaz: port motorundur (lib/<ad>/ports.py), "
                                   "feature onu adapters.py'de uygular; feature içinde soyutlama açılmaz"))
        kinds = [k for k, r in (("schema", sch), ("service", svc), ("repo", repo), ("helpers", hlp)) if r and glob_match(r["glob"], rel)]
        if not kinds:
            continue
        kind = kinds[0]
        if kind == "schema":
            sfx = tuple(sch["suffixes"])
            for n in tree.body:
                if isinstance(n, ast.ClassDef) and not n.name.startswith("_") and not n.name.endswith(sfx) and n.name not in enums:
                    errors.append(("C3", rel, f"{n.name}:{n.lineno} şema sınıfı {' ya da '.join('*' + s for s in sfx)} olmalı (girdi ya da çıktı; ara nesne yok)"))
        elif kind == "service":
            code = svc.get("count") == "code"
            lines = archmap().code_lines(text, tree) if code else text.count("\n")
            if svc.get("max_lines") and lines > svc["max_lines"]:
                warns.append(("SZ", rel, f"{lines} {'kod satırı' if code else 'satır'} (sınır {svc['max_lines']}): saf kararı lib'e taşı, "
                              "dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma (uyarı)"))
            for name, fn, args in _callables(tree):
                at = f"{name}:{fn.lineno}"
                ret = _ann_names(fn.returns, scalars)
                if ret is None:
                    errors.append(("C2", rel, f"{at} dönüş tipi yazılmamış (servis *Out, düz değer ya da None döner)"))
                else:
                    bad = sorted(n for n in ret if n not in scalars and n not in boxes and not n.endswith("Out"))
                    if bad:
                        errors.append(("C2", rel, f"{at} {', '.join(bad)} dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)"))
                plain = 0
                for a in args:
                    names = _ann_names(a.annotation, scalars)
                    if names is None:
                        errors.append(("C2", rel, f"{at} '{a.arg}' parametresinin tipi yazılmamış"))
                        continue
                    bad = sorted(n for n in names if n not in scalars and n not in boxes and not n.endswith("In")
                                 and not any(glob_match(g, n) for g in ctx))
                    if bad:
                        errors.append(("C2", rel, f"{at} '{a.arg}': {', '.join(bad)} alıyor: servis girdisi *In nesnesidir (ya da düz kimlik, bağlam)"))
                    elif names <= scalars | boxes:
                        plain += 1
                if fn.args.vararg or fn.args.kwarg:
                    errors.append(("C2", rel, f"{at} *args/**kwargs alıyor: girdi bir *In nesnesinde adlandırılır"))
                if plain > svc.get("max_scalars", 99):
                    errors.append(("C2", rel, f"{at} {plain} düz değer alıyor (en çok {svc['max_scalars']}): bunları bir *In nesnesinde topla"))
        elif kind == "repo":
            for name, fn, args in _callables(tree, repo["class_suffix"]):
                at = f"{name}:{fn.lineno}"
                notes = [_ann_names(fn.returns, scalars), *(_ann_names(a.annotation, scalars) for a in args)]
                if any(n is None for n in notes):
                    errors.append(("C4", rel, f"{at} tipleri eksik (depo imzası tam yazılır: model alır, model döner)"))
                    continue
                bad = sorted(set().union(*notes) & raw)
                if bad or fn.args.kwarg or fn.args.vararg:
                    errors.append(("C4", rel, f"{at} {', '.join(bad) or '**kwargs'} kullanıyor: depo dict değil model alır ve model döner"))
                elif any(fn.name == w or fn.name.startswith(w + "_") for w in repo.get("writes") or []):
                    if len(args) != 1 or not (notes[1] - scalars - boxes):
                        errors.append(("C4", rel, f"{at} yazma metodu tek bir model alır (servis modeli kurar, depo yalnız kaydeder)"))
        elif kind == "helpers":
            pkg = rel.rsplit("/", 1)[0] + "/"
            others = [t for r, t in files.items() if r.startswith(pkg) and r != rel and not r.endswith("__init__.py")]
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
                    users = sum(1 for t in others if re.search(rf"\b{re.escape(n.name)}\b", t))
                    if users < hlp.get("min_users", 2):
                        warns.append(("HP", rel, f"{n.name}: {users} kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)"))
    return errors, warns


def lib_violations(cfg: Cfg, idx) -> tuple[list[Violation], list[Violation]]:
    """lib katmanı: L1 somut I/O, L2 dış paket, L4 motor katmanı (hata); LY iç döngü, LT tip yolu, SZ boyut, C2L açık imza (uyarı).
    L3 ve LK import_violations içindedir."""
    r = cfg.core.get("lib_rules")
    if not r:
        return [], []
    lm, am = libmap(), archmap()
    errors: list[Violation] = []
    warns: list[Violation] = []
    c = cfg.core.get("contract") or {}
    raw = set(c.get("raw") or [])
    scalars = frozenset(c.get("scalars") or [])
    limit = int(r.get("max_lines") or 400)
    for pkg in lm.packages(idx):
        for m in lm._mods(idx, pkg):
            for qual, kind, line in lm.impurities(cfg, m):
                errors.append(("L1", m.rel, f"{qual}:{line} ({kind}): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al "
                               "(gerekçeli istisna: architecture.yaml exceptions)"))
            for top, line in lm.foreign(cfg, m):
                errors.append(("L2", m.rel, f"{top}:{line}: lib'in izin listesinde değil; saf bir paketse architecture.yaml "
                               "lib.external'a gerekçesiyle ekle, değilse kullanımı feature ya da infra'ya taşı"))
            n = am.code_lines(m.text, m.tree)
            if n > limit:
                warns.append(("SZ", m.rel, f"{n} kod satırı (sınır {limit}): konu modülüne ya da aşamaya böl (uyarı)"))
        for rel, target, why in lm.layering(idx, am, pkg):
            errors.append(("L4", rel, f"{target}: {why}"))
        for container, path in lm.cycles(idx, am, pkg):
            first = idx.by_path.get(f"{container}/{path[0]}")
            warns.append(("LY", first.rel if first else container, f"döngü ({container}): {' → '.join(path)}; ortak kısım alta (köke) "
                          "iner, bağımlılık tek yönde olmalı (uyarı)"))
        root = idx.by_path.get(pkg)
        for name in (root.all or []) if root else []:
            path, sym = idx.resolve(pkg, name)
            mod = idx.by_path.get(path)
            node = (mod.classes.get(sym) or mod.funcs.get(sym)) if mod and sym else None
            if node is None:
                continue
            fns = [(name, node, [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs])] \
                if not isinstance(node, ast.ClassDef) else [
                    (f"{name}.{f.name}", f, [a for a in [*f.args.posonlyargs, *f.args.args, *f.args.kwonlyargs] if a.arg not in ("self", "cls")])
                    for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")
                    and not any("validator" in ast.unparse(d) or "computed_field" in ast.unparse(d) for d in f.decorator_list)]
            if isinstance(node, ast.ClassDef) and any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(node)):
                continue
            for fname, fn, args in fns:
                bad = []
                for label, ann in [*((a.arg, a.annotation) for a in args), ("dönüş", fn.returns)]:
                    names = _ann_names(ann, scalars, typed_ok=True)
                    if names is None:
                        bad.append(f"{label} tipsiz")
                    elif names & raw:
                        bad.append(f"{label}: {', '.join(sorted(names & raw))}")
                if bad:
                    warns.append(("C2L", mod.rel, f"{fname}:{fn.lineno} açık imza tipli olmalı ({'; '.join(bad)}): lib tipi kullan (uyarı)"))
    for x in lm.crossings(idx, am):
        names = ", ".join(x["names"][:6]) + (" …" if len(x["names"]) > 6 else "")
        if x["kind"] == "interface":
            msg = f"{x['lib']} tipi interface'e ulaşıyor ({names}, {x['via']} üzerinden): dış sözleşme feature'ın *Out'udur (uyarı)"
        elif x["kind"] == "reexport":
            msg = f"{x['lib']} tiplerini yeniden dışa açıyor ({names}): kanonik yol lib'in paket köküdür; kullananlar oradan alır (uyarı)"
        else:
            msg = f"{x['lib']} tipleri {x['via']} üzerinden alınıyor ({names}): kanonik yol from app.{x['lib'].replace('/', '.')} import ... (uyarı)"
        warns.append(("LT", x["rel"], msg))
    return errors, warns


def package_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """Paket __init__.py: ilk satır amaç, __all__ dışa açık yüzey (çapa bunları okur)."""
    rule = cfg.core.get("package_init") or {}
    out: list[Violation] = []
    for rel, text in files.items():
        parts = rel.split("/")
        if len(parts) != 3 or parts[2] != "__init__.py" or parts[0] not in (rule.get("layers") or []):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            out.append(("D0", rel, f"sözdizimi hatası: {exc.msg}"))
            continue
        doc = (ast.get_docstring(tree) or "").strip()
        if rule.get("docstring") and (not doc or doc.startswith("<amaç")):
            out.append(("D1", rel, "paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)"))
        if rule.get("all") and not any(
                isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
                    isinstance(x, ast.Name) and x.id == "__all__" for x in (n.targets if isinstance(n, ast.Assign) else [n.target]))
                for n in tree.body):
            out.append(("D2", rel, "dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)"))
    return out


DOC_MESSAGES = {
    "tirnak": 'docstring üç çift tırnakla yazılır ("""metin""")',
    "tek": 'tek satırlık metnin docstring\'i tek satırda yazılır: """metin"""',
    "cok": 'çok satırlı docstring\'te açan ve kapayan """ kendi satırında olur, metin aralarındaki satırlardadır',
    "bosluk": "modül docstring'i ile ilk ifade (import) arasında tam bir boş satır olur (sınıf ya da fonksiyon başlıyorsa bir ya da iki)",
}


def docstring_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """D3: docstring biçimi. Dosya başına her tür ihlalin ilki bildirilir (satır numarası taban anahtarına girmez)."""
    defs = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    out: list[Violation] = []
    for rel, text in files.items():
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue   # D0 ayrıştırılamayanı bildirir
        lines, first = text.splitlines(), {}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, *defs)):
                continue
            stmt = node.body[0] if node.body else None
            if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)):
                continue
            seg = (ast.get_source_segment(text, stmt) or "").lstrip("rRuU")
            kinds = []
            if not seg.startswith('"""'):
                kinds.append("tirnak")
            elif stmt.lineno != stmt.end_lineno:
                inner = seg[3:-3]
                if "\n" not in inner.strip():
                    kinds.append("tek")
                elif not inner.startswith("\n") or inner.rsplit("\n", 1)[-1].strip():
                    kinds.append("cok")
            if isinstance(node, ast.Module) and len(node.body) > 1:
                blanks = next((i for i, line in enumerate(lines[stmt.end_lineno:]) if line.strip()), 0)
                if blanks not in ((1, 2) if isinstance(node.body[1], defs) else (1,)):
                    kinds.append("bosluk")
            for kind in kinds:
                first.setdefault(kind, stmt.lineno)
        out += [("D3", rel, f"satır {line}: {DOC_MESSAGES[kind]}") for kind, line in first.items()]
    return out


def _ts_doc_blocks(text: str):
    """Satır başındaki /* */ blokları: (başlangıç, bitiş, metin). Satırın ortasındaki blok yorum sayılmaz."""
    i = 0
    while True:
        j = text.find("/*", i)
        if j < 0:
            return
        line_start = text.rfind("\n", 0, j) + 1
        if text[line_start:j].strip():
            i = j + 2
            continue
        k = text.find("*/", j + 2)
        if k < 0:
            return
        end = k + 2
        yield j, end, text[j:end]
        i = end


TS_DOC_MESSAGES = {
    "tirnak": "docstring /** */ ile yazılır (/** metin */)",
    "tek": "tek satırlık metnin docstring'i tek satırda yazılır: /** metin */",
    "cok": "çok satırlı docstring'te açan /** ve kapayan */ kendi satırında olur, metin aralarındaki satırlardadır",
    "bosluk": "modül docstring'i ile ilk ifade arasında tam bir boş satır olur (fonksiyon ya da sınıf başlıyorsa bir ya da iki)",
}
_TS_DECL = re.compile(r"^(export\s+)?(default\s+)?(async\s+)?(function|class)\b")


def ts_docstring_violations(files: dict[str, str]) -> list[Violation]:
    """D3, TypeScript: /** */ biçimi Python docstring kurallarıyla aynıdır. // yorumu docstring değildir.
    Dosya başına her tür ihlalin ilki bildirilir. Eşlemeli yerleşim bu denetimi çağırmaz."""
    out: list[Violation] = []
    for rel, text in files.items():
        if not rel.endswith((".ts", ".tsx")) or rel.endswith(".d.ts"):
            continue
        lines, first = text.splitlines(), {}
        for start, end, seg in _ts_doc_blocks(text):
            line = text.count("\n", 0, start) + 1
            inner = seg[3:-2] if seg.startswith("/**") else seg[2:-2]
            kinds = []
            if not seg.startswith("/**"):
                kinds.append("tirnak")
            elif "\n" not in inner.strip():
                if "\n" in seg:
                    kinds.append("tek")
            elif not seg.startswith("/**\n") or seg.rsplit("\n", 1)[-1].strip() != "*/":
                kinds.append("cok")
            if not text[:start].strip():
                after = lines[text.count("\n", 0, end) + 1:]
                blanks = next((i for i, row in enumerate(after) if row.strip()), 0)
                nxt = next((row.strip() for row in after if row.strip()), "")
                allowed = (1, 2) if _TS_DECL.match(nxt) else (1,)
                if blanks not in allowed and (text[end:].strip() or blanks):
                    kinds.append("bosluk")
            for kind in kinds:
                first.setdefault(kind, line)
        out += [("D3", rel, f"satır {line}: {TS_DOC_MESSAGES[kind]}") for kind, line in first.items()]
    return out


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def norm(v: Violation) -> Violation:
    """Taban listesi anahtarı (archmap.baseline_key: kapanıştaki büyüme denetimi de aynı anahtarı kullanır)."""
    return archmap().baseline_key(v)


def raw_check(project: Path) -> tuple[Cfg, list[Violation], list[Violation]]:
    cfg = load(project)
    rels = list_files(cfg)
    placement = placement_violations(cfg, rels)
    warns = [v for v in placement if v[2].endswith("(uyarı)")]
    errors = [v for v in placement if v not in warns]
    files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in rels}
    e2, w2 = import_violations(cfg, files)
    if cfg.mapped:
        moved = sum(1 for r in rels if cfg.real(r) != r)
        loose = sum(1 for r in rels if cfg.real(r) == r and layer_of(cfg, r) is None and "/" in r)
        w2 = w2 + [("UY", MANIFEST, f"eşlemeli yerleşim: {moved} dosya standart dışı konumda, {loose} dosya eşlenmemiş (uyarı)")]
        w2 += [("UY", MANIFEST, f"{c} (uyarı)") for c in cfg.clashes]
    errors += e2 + content_violations(cfg, files)
    if cfg.ts:
        ui = ui_project(cfg)
        errors += ui.violations()
        warns = warns + ui.warnings()
        te, tw = contract_binding_problems(cfg, files)
        errors += te
        errors += [] if cfg.mapped else ts_docstring_violations(files)
        warns = warns + tw
    else:
        errors += package_violations(cfg, files) + unit_violations(cfg, files)
        errors += [] if cfg.mapped else docstring_violations(cfg, files)
        w2 = w2 + meaning_warnings(cfg)
        ce, cw = contract_violations(cfg, files)
        errors += ce
        te, tw = contract_binding_problems(cfg, files)
        errors += te
        cw = cw + tw
        ten, ten_bad = tenancy(cfg.project)
        me, mw = migration_warnings(files, outside_migrations(cfg), ten, deploymap().roles_defined(cfg.project))
        errors += me
        mw = mw + [("MG", d.relative_to(cfg.project.resolve()).as_posix(), "göçler kaynak paketinin içinde: varsayılan yer src ve "
                    "tests ile aynı seviyedeki migrations/ klasörüdür (göç uygulamanın parçası değil, dağıtım adımıdır); "
                    "taşımak için: nightshift layout migrate (uyarı)") for d in inner_migration_dirs(cfg)]
        mroot = migration_root(cfg)
        if mroot and (cfg.project / mroot / "env.py").is_file():   # göçün motoru da (DB)
            mw = mw + engine_warnings({f"{mroot}/env.py": (cfg.project / mroot / "env.py").read_text(encoding="utf-8", errors="replace")}, any_path=True)
        w2 = w2 + cw + mw + engine_warnings(files) + core_warnings(cfg, files) + production_gate_warnings(cfg, files) + debug_gate_warnings(cfg, files) + except_warnings(files) + client_warnings(cfg, files) + resource_warnings(cfg, files) + ([("MG", "arch/decisions.yaml", f"{ten_bad} (uyarı)")] if ten_bad else [])
        am = archmap()
        proj = am.Project(cfg, rels)
        errors += proj.contradictions() + am.owns_violations(cfg, proj.idx)
        le, lw = lib_violations(cfg, proj.idx)
        errors += le
        w2 = w2 + lw
        w2 = w2 + am.flow_file_warnings(proj.flows) + am.flow_place_warnings(proj)
        cy = (cfg.core.get("contract") or {}).get("cycles")
        for feat in cfg.inventory.get("features", []) if cy else []:   # CY: feature içindeki servisler döngü kurmaz
            for path in am.service_cycles(proj.idx, feat):
                short = " → ".join(r[len(f"features/{feat}/"):] for r in path)
                w2.append(("CY", path[0], f"servis döngüsü: {short}; bağımlılık tek yönde olmalı (uyarı)"))
        # uyarı: türetilmiş dosyalar görev dallarında yazılmaz (birleşmede çakışır). İş worktree'sinde bayatlık (AR) uyarı
        # değildir: kapanış ana dalda yeniler; her test raporunda aynı satırı tekrarlamak gerçek uyarıları gölgeler.
        in_wt = work_worktree(cfg)
        w2 = w2 + [w for w in archfacts().drift(proj, am) if not (in_wt and w[0] == "AR")]
    return cfg, errors, warns + w2


def test_tree_warnings(cfg: Cfg) -> list[Violation]:
    """Aynalı test ağacında aynı adlı dosyalar (test_service.py) olur; pytest ancak her klasörde __init__.py varsa toplar."""
    root = cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
    out: list[Violation] = []
    if not root.is_dir():
        return out
    for d in sorted({p.parent for p in root.rglob("test_*.py") if "__pycache__" not in p.parts}):
        for q in [d, *d.parents]:
            if q == root.parent:
                break
            if not (q / "__init__.py").exists():
                out.append(("T1", q.relative_to(cfg.project).as_posix(), "__init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)"))
    return sorted(set(out))


def main_checkout(cfg: Cfg) -> Path | None:
    """İş worktree'sindeyse ana checkout'taki aynı proje klasörü; değilse None."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return None
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return None
    return main / cfg.project.resolve().relative_to(here.resolve())


def work_worktree(cfg: Cfg) -> bool:
    """nightshift'in iş worktree'si mi (<proje>-wt/W-xxxx)? Kullanıcının kendi worktree'si, submodule ya da ayrı git
    dizinli klon değildir: oralarda türetilen dosyalar yazılır ve bayatlık uyarılır."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    return proc.returncode == 0 and re.search(r"-wt/W-\d{4}$", proc.stdout.strip()) is not None and main_checkout(cfg) is not None


def main_tests_run(cfg: Cfg) -> str | None:
    """tests.run ortam ayarıdır (yorumlayıcı, veritabanı adresi), kod değil: insan onu ana dizinde düzeltir ve açık işin
    eski dalı da bugünkü komutla koşar (kapı komutlarının sahiplik dosyasından gelmesi gibi)."""
    root = main_checkout(cfg)
    if not root:
        return None
    try:
        man = NIGHTSHIFT.parse_yaml((root / MANIFEST).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return None
    run = (man.get("tests") or {}).get("run") if isinstance(man, dict) else None
    return str(run) if run else None


def main_baseline(cfg: Cfg) -> set[Violation]:
    """İş worktree'sindeyken ana checkout'un taban listesi de geçerlidir: tabanı büyütmek insan kararıdır ve ana
    dizinde verilir; iş dalındaki eski kopya onu görmezden gelmesin. Yazar ana dizine yazamaz (guard)."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return set()
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return set()
    path = main / cfg.project.resolve().relative_to(here.resolve()) / archmap().BASELINE
    try:
        return {norm(tuple(x)) for x in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return set()


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Taban listesindeki (bilinen, eski) ihlaller düşülür; yenileri hata."""
    check.hidden = 0   # taban listesinin gizlediği, hâlâ duran eski hata sayısı (özet satırı için)
    cfg, errors, warns = raw_check(project)
    sy = system().errors(cfg.project, NIGHTSHIFT.parse_yaml, deploymap())   # tek kaynak: taban listesine girmez
    try:
        where, block = system().deploy_source(cfg.project, NIGHTSHIFT.parse_yaml)
    except ValueError:
        where, block = cfg.project / system().FILE, None   # SY zaten söyler
    d_errors, d_warns = deploymap().check(cfg.project, block, str(cfg.manifest.get("profile") or "") == "sql",
                                          where.relative_to(cfg.project).as_posix())  # taban listesine girmez: blok bir tercihtir
    check.deploy_codes = {r for r, _, _ in d_errors}
    dc_errors, dc_warns = decision_problems(cfg.project)   # taban listesine girmez
    dm_errors, dm_warns = data_problems(cfg)   # taban listesine girmez: plan gerçeğe eşit tutulur
    # gereksinimler backend'in arch/'ıyla birlikte denetlenir; frontend projesinde ikinci kez basılmaz
    rq_errors, rq_warns = requirement_problems(cfg.project, cfg) if not cfg.ts else ([], [])
    check.sy_source = bool(sy)
    sm_errors, sm_warns = system_map_violations(cfg) if not sy else ([], [])
    d_errors, d_warns = sy + sm_errors + dc_errors + rq_errors + dm_errors + d_errors, sm_warns + dc_warns + rq_warns + dm_warns + d_warns
    for layer, names in cfg.planned.items():   # tek satır {…} biçimi: scaffold gece durur, kurulumda söylenir
        try:
            if names:
                unplanned_text(cfg, layer, names[0])
        except LayoutError as exc:
            d_warns.append(("M", MANIFEST, f"{exc}".replace("; hiçbir şey yazılmadı", "; scaffold bu paketi açamaz")))
    if cfg.ts:
        return errors + d_errors, warns + d_warns
    warns += test_tree_warnings(cfg)
    base = {norm(x) for x in archmap().load_baseline(cfg)} | main_baseline(cfg)
    if base:
        now = {norm(e) for e in errors}
        check.hidden = len(base & now)
        errors = [e for e in errors if norm(e) not in base]
        gone = len(base - now)
        if gone:
            warns.append(("BL", archmap().BASELINE, f"{gone} eski ihlal düzelmiş: nightshift layout baseline ile listeyi küçült (uyarı)"))
    return errors + d_errors, warns + d_warns


def baseline(project: Path, accept_growth: bool) -> str:
    cfg, errors, _ = raw_check(project)
    if cfg.ts:
        raise LayoutError("taban listesi yalnız backend için")
    am = archmap()
    old = {norm(x) for x in am.load_baseline(cfg)}
    now = {norm(e) for e in errors}
    grown = now - old
    if old and grown and not accept_growth:
        raise LayoutError(f"taban listesi yalnız küçülür; {len(grown)} yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth")
    path = am.write_baseline(cfg, sorted(now))
    return f"{path.relative_to(cfg.project)}: {len(now)} ihlal (önce {len(old)})"


def baseline_list(project: Path, details: bool = False) -> list[str]:
    """Taban listesini yazmadan gösterir: check'in saymadığı eski hatalar nerede toplanıyor."""
    cfg = load(project)
    base = sorted(archmap().load_baseline(cfg))
    if not base:
        return ["taban listesi boş"]
    out = [f"{archmap().BASELINE}: {len(base)} eski hata (check bunları saymaz; düzeldikçe liste küçülür)"]
    rules: dict[str, int] = {}
    pkgs: dict[str, int] = {}
    for rule, path, _ in base:
        rules[rule] = rules.get(rule, 0) + 1
        key = "/".join(path.split("/")[:2]) if "/" in path else path
        pkgs[key] = pkgs.get(key, 0) + 1
    out.append("  kural: " + ", ".join(f"{r} {n}" for r, n in sorted(rules.items(), key=lambda x: (-x[1], x[0]))))
    out.append("  paket:")
    out += [f"    {k:32} {n}" for k, n in sorted(pkgs.items(), key=lambda x: (-x[1], x[0]))]
    if details:
        out.append("  kayıtlar:")
        out += [f"    [{r}] {repo_path(cfg, cfg.show(p))}: {cfg.show(m)}" for r, p, m in base]
    return out


def path_problems(project: Path, abs_path: Path) -> list[str]:
    """Tek bir (henüz var olmayabilen) dosya yolunun yerleşim ve ad kuralları; guard_scope kullanır."""
    cfg = load(project)
    try:
        top = abs_path.relative_to(cfg.project).as_posix()
    except ValueError:
        top = ""
    dm = deploymap()
    if top.startswith(dm.ROOT + "/"):   # dağıtım dosyası: deploy standardının kapalı yerleşimi
        try:
            block = deploy_source(cfg.project)[1]
        except LayoutError as exc:
            return [f"[SY] {exc}"]
        try:
            spec = dm.parse_spec(block) if block is not None else None
        except ValueError as exc:
            return [f"[P9] deploy bloğu geçersiz: {exc}"]
        return [f"[{c}] {top}: {m}" for c, m in dm.classify(top, spec)]
    try:
        rel = abs_path.relative_to(cfg.src).as_posix()
    except ValueError:
        return []
    if not rel.endswith(cfg.exts):
        return []
    if cfg.mapped:  # yeni dosya projenin kendi düzenine (map) uymalı
        logical = cfg.view.logical(rel)
        if logical is None:
            return []
        if logical == rel and layer_of(cfg, rel) is None:
            return [f"[A1] {rel}: architecture.yaml map'indeki hiçbir kalıba uymuyor; projenin kendi düzeninde bir yere koy"]
        rel = logical
    found = placement_violations(cfg, [rel], whole=False)
    if found and abs_path.exists():   # tabandaki (kabul edilmiş) eski ihlalin dosyası düzenlenebilir; yeni yanlış yer yine kapalı
        base = {(str(b[0]), str(b[1])) for b in archmap().load_baseline(cfg)}
        found = [v for v in found if not any(r == v[0] and (bp == v[1] or bp.endswith("/" + v[1]) or v[1].endswith("/" + bp)) for r, bp in base)]
    return [f"[{r}] {m}" for r, _, m in found]


# ── Scaffold ─────────────────────────────────────────────────────────────────────────────────
def camel(name: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_-]", name))


PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
FLOWS_TEMPLATE = """\
# Bu feature'ın akışları (niyet). Kod yazılmadan önce doldurulur; nightshift layout verify kodla karşılaştırır.
# Feature başına tek klasör; dosya adı koddaki alt paketi izler: düz feature arch/flows/<feature>/<feature>.yaml,
# alt paket <feature>/<kavram>/ ise <kavram>.yaml, iç içe <feature>/<kavram>/<alt>/ ise <kavram>.<alt>.yaml (alt klasör yok).
# Bir dosyada en çok 12 akış. Kimlik = feature.dosya adı.ad (ör. billing.catalog.admin.create_plan ->
# arch/flows/billing/catalog.admin.yaml#create_plan). Ad noktasızdır. Okumak için: nightshift layout flow <kimlik>.
# <ad>:
#   entry: POST /yol              # ya da: cli <ad> | job <ad> | schedule <ad> | ws <ad>
#   service: Sınıf.metot
#   steps:                        # sırayla; uses: infra|lib|features/<paket>[:veri]
#     - {do: "e-postayı ara", uses: "infra/store:users"}
#   outcomes:                     # ok zorunlu; diğer dallar error kodu ya da (sessiz dal) returns taşır; her dalın testi var
#     ok:     {returns: Out, writes: [users], test: test_x_ok}
#     taken:  {error: email_taken, test: test_x_taken}
"""


RLS_TEMPLATE = (STANDARDS / "backend" / "profiles" / "sql" / "rls.py").read_text(encoding="utf-8")   # iskelet infra/database/rls.py


def templates(cfg: Cfg, layer: str, kind: str, name: str, traits: tuple[str, ...] = ()) -> dict[str, str]:
    N, C = name, camel(name)
    optional = [f[:-3] for f in client_roles(cfg) if f not in ("__init__.py", "client.py")]
    if traits and not is_client(layer, kind, name):
        raise LayoutError("--traits yalnız infra istemci paketinde" + (" (veri adı: --kind client ver)" if layer == "infra" and kind is None else ""))
    if set(traits) - set(optional):
        raise LayoutError(f"bilinmeyen özellik: {', '.join(sorted(set(traits) - set(optional)))} (olanlar: {', '.join(optional)})")
    if cfg.std == "backend" and layer == "infra" and kind == "telemetry":   # kayıt yapılandırması (issue #14)
        base = STANDARDS / "backend" / "kinds" / "telemetry"
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py"))}
    if cfg.std == "backend" and layer == "interface":  # yüzey adları kapalı; şablon standards/backend/surfaces/<ad>/
        base = STANDARDS / "backend" / "surfaces" / name
        if not base.is_dir():
            raise LayoutError(f"yüzey yok: {name} (olanlar: {', '.join(sorted(d.name for d in base.parent.iterdir() if d.is_dir()))})")
        return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8")
                for f in sorted(base.rglob("*.py")) if "__pycache__" not in f.parts}
    if cfg.std == "backend":
        table = {
            ("features", "flat"): {
                "__init__.py": f'"""{PURPOSE}"""\n\nfrom .service import {C}Service\n\n__all__ = ["{C}Service"]\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    not_found = \"{N}_not_found\"\n",
                "schema.py": f"from pydantic import BaseModel\n\n\nclass {C}In(BaseModel):\n    pass\n\n\nclass {C}Out(BaseModel):\n    id: str\n",
                "service.py": f"class {C}Service:\n    \"\"\"Açık metot *In alır, *Out döner. Akış tek metotta: yükle, karar ver, modeli kur, depoya ver, Out dön.\"\"\"\n",
            },
            ("features", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\n\n__all__: list[str] = []\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    unavailable = \"{N}_unavailable\"\n",
                "wiring.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Deps:\n    \"\"\"Süreç ömürlü istemciler (bootstrap kurar).\"\"\"\n",
                "adapters.py": "# Motor portlarının gerçek uygulamaları\n",
                f"{N}/__init__.py": "",
                f"{N}/service.py": f"class {C}Service:\n    \"\"\"kilit, UoW-1 yükle, motor, UoW-2 kaydet: akış bu metotta görünür.\"\"\"\n",
                f"{N}/schema.py": "from pydantic import BaseModel\n",
            },
            ("lib", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\n\nfrom .config import {C}Config\nfrom .engine import {C}Engine\n\n__all__ = ["{C}Config", "{C}Engine"]\n',
                "engine.py": f"class {C}Engine:\n    \"\"\"\n    Cephe: tek orkestratör; aşamaları (alt paketler) kapılarından sırayla çağırır. Durumsuz: çağrının verisi alanda "
                             f"saklanmaz.\n    Süreç ömürlü bağımlılıklar (LLM, saat, config) kurucudan, işe özgü port (ilerleme) metot argümanından gelir.\n    \"\"\"\n",
                "ports.py": "from typing import Protocol\n\n# Yalnız çalışmanın ortasındaki dış iş için (LLM, arama, ilerleme, saat). Önceden yüklenebilen veri argümanla gelir.\n",
                "config.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Config:\n    pass\n",
                "types.py": "from pydantic import BaseModel\n",
                "testing.py": "# Port test çiftleri (FixedClock gibi). Yalnız testler kullanır: üretim kodu import etmez, __all__'da yer almaz (LK).\n",
            },
            ("lib", "pure"): {
                "__init__.py": f'"""{PURPOSE} (saf kurallar, I/O yok)"""\n\n# Konu başına bir modül (refunds.py, windows.py…); ortak tipler types.py. Port, alt paket, saat, rastgelelik yok.\n__all__: list[str] = []\n',
                "types.py": "from pydantic import BaseModel\n",
            },
            ("infra", "client"): {   # şekil core.yaml client_shape; --traits rol dosyalarını açar (issue #13)
                "__init__.py": f'"""{PURPOSE}"""\n\nfrom .client import {C}Client\n\n__all__ = ["{C}Client"]\n',
                "client.py": (f"class {C}Client:\n    \"\"\"\n    Taşıyıcı: dış sistemin tek sözleşmesi. Sağlayıcı ucu başına bir metot. İş kuralı yok.\n"
                              "    Sınır bir sözleşme (Protocol) ve dönüş tipidir. SDK nesnesi metottan çıkmaz.\n"
                              "    Kurucuyu bootstrap bir kez çağırır; kip (gerçek ya da aynı sözleşmenin sahtesi) orada seçilir (C6).\n"
                              "    Her dış çağrı core.retry.run_attempts(yer, op, translate) içinden geçer.\n"
                              "    Yer lock, request ya da worker'dır. Ağ, zaman aşımı ve yanlış anahtar core.errors ailesine çevrilir.\n"
                              "    Sağlayıcının beklenen sonucu (red, başarısız iade) istisna değil, dönüş tipinin durum alanıdır.\n"
                              "    Hız sınırında RateLimited(PROVIDER, retry_after=retry_after(başlık, clock.now())).\n"
                              "    \"\"\"\n\n"
                              f"    PROVIDER = \"{N}\"\n"),
                **{f: f'"""{role[0].upper()}{role[1:]}."""\n' for f, role in client_roles(cfg).items()
                   if f[:-3] in traits},
            },
            ("infra", "database"): {   # sql profili: bağlantı, oturum (unit of work), tablo tabanı, modeller, depolar, göçler
                "__init__.py": '"""İlişkisel veritabanı: bağlantı, işlem sınırı, tablo tabanı, modeller ve depolar."""\n\nfrom .engine import make_engine\nfrom .rls import rls_problems\nfrom .uow import UnitOfWork\n\n__all__ = ["UnitOfWork", "make_engine", "rls_problems"]\n',
                "rls.py": RLS_TEMPLATE,
                "engine.py": ("from sqlalchemy import Engine, create_engine\n\n\ndef make_engine(url: str, **options) -> Engine:\n"
                              "    \"\"\"\n    Veritabanı bağlantısı (URL ortamdan gelir); iş kuralı yok.\n"
                              "    hide_parameters: SQL parametreleri (e-posta gibi kişisel veri) hata metnine ve kayda yazılmaz.\n"
                              "    pool_pre_ping: kopmuş bağlantı havuzdan verilmeden önce yenilenir.\n"
                              "    Sürücüye özgü bağlantı zaman aşımı options ile verilir (psycopg: connect_args={\"connect_timeout\": 5}).\n    \"\"\"\n"
                              "    return create_engine(url, hide_parameters=True, pool_pre_ping=True, **options)\n"),
                "uow.py": ("from collections.abc import Callable\nfrom typing import Self\n\nfrom sqlalchemy import event, text\n\n\nclass UnitOfWork:\n"
                           "    \"\"\"\n    Tek işlem sınırı: depolar aynı oturumu paylaşır, commit burada. Depo commit etmez.\n"
                           "    Her depo alanı tipiyle kurulur (self.users: UsersRepo = UsersRepo(self.session)); akış analizi\n"
                           "    `with UnitOfWork(...) as uow: uow.users.find(...)` çağrısını bu tiplerden çözer. Tipsiz alan akışta görünmez.\n"
                           "    Kiracı her transaction başında set_config(..., true) ile kurulur: transaction bitince düşer, havuzdaki\n"
                           "    bağlantıyla sonraki isteğe sızmaz (oturum düzeyi SET sızar; nightshift layout check C1 yasaklar).\n"
                           "    read_only=True okuma isteğinde SET TRANSACTION READ ONLY açar.\n"
                           "    after_commit, commit başarılı olunca koşacak işi sıraya alır (kuyruk, önbellek). Rollback'te koşmaz.\n"
                           "    Yavaş dış çağrı bu sınıfın içinde yapılmaz.\n    \"\"\"\n\n"
                           "    def __init__(self, session_factory, tenant_id: str | None = None, *, read_only: bool = False) -> None:\n"
                           "        self._factory = session_factory\n        self._tenant = tenant_id\n"
                           "        self._read_only = read_only\n        self._after: list[Callable[[], None]] = []\n\n"
                           "    def __enter__(self) -> Self:\n        self.session = self._factory()\n"
                           "        event.listen(self.session, \"after_begin\", self._scope)\n"
                           "        # self.users: UsersRepo = UsersRepo(self.session)\n        return self\n\n"
                           "    def _scope(self, session, transaction, connection) -> None:\n"
                           "        if self._read_only:\n"
                           "            connection.execute(text(\"SET TRANSACTION READ ONLY\"))\n"
                           "        connection.execute(text(\"select set_config('app.tenant_id', :t, true)\"), {\"t\": self._tenant or \"\"})\n\n"
                           "    def after_commit(self, fn: Callable[[], None]) -> None:\n        self._after.append(fn)\n\n"
                           "    def __exit__(self, *exc) -> None:\n        if exc[0] is not None:\n            self.session.rollback()\n"
                           "        self._after.clear()\n        self.session.close()\n\n"
                           "    def commit(self) -> None:\n        self.session.commit()\n"
                           "        pending, self._after = self._after, []\n        for fn in pending:\n            fn()\n"),
                "base.py": "# Tablo tabanı (declarative base) ve ortak sütunlar\n",
                "models/__init__.py": "",
                "repos/__init__.py": ("\"\"\"\nDepo sayfası tek biçimdedir. Ofset yok.\n"
                                       "Sıra bir anahtar ve kimliktir. Sorgu limit+1 satır okur. Fazla satır sonraki imleci taşır.\n"
                                       "Sayfa tipi core.pagination içindedir. Depo PageRequest alır, Page döner. Sorgu bu pakette kalır.\n\"\"\"\n"),
            },
            ("infra", "store"): {
                "__init__.py": '"""Tek belge deposu: bağlantı, indeks kaydı, kiracı tabanı."""\n\nfrom .client import StoreClient\nfrom .tenant import TenantRepo\n\n__all__ = ["StoreClient", "TenantRepo"]\n',
                "client.py": "class StoreClient:\n    \"\"\"Veritabanı bağlantısı; iş kuralı yok.\"\"\"\n",
                "indexes.py": "# Bütün indeksler burada tek kayıttır (göç yerine)\nINDEXES: dict[str, list[dict]] = {}\n",
                "tenant.py": "class TenantRepo:\n    \"\"\"\n"
                              "    Her sorguya kiracı anahtarını zorlayan taban sınıf. Depo model alır, model döner (collections/).\n"
                              "    Sayfa core.pagination ile aynıdır: PageRequest alır, Page döner, ofset yok.\n"
                              "    \"\"\"\n",
                "collections/__init__.py": ('"""Belge şemaları: koleksiyon başına bir dosya (dosya adı koleksiyon adıdır), tek belge sınıfı."""\n\n'
                                            "class Ref:\n    \"\"\"Başvuru işareti (çalışma anında etkisiz): "
                                            "student_id: Annotated[str, Ref(\"students\")]. Silinince davranışı uygulama kuralıdır.\"\"\"\n\n"
                                            "    def __init__(self, collection: str) -> None:\n        self.collection = collection\n\n\n"
                                            "__all__ = [\"Ref\"]\n"),
                "repos/__init__.py": "",
            },
        }
    else:
        table = {
            ("widgets", "widget"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "View.tsx": f"export default function {C}(props: Record<string, unknown>) {{\n  return <section data-widget=\"{N}\" {{...props}} />\n}}\n",
            },
            ("widgets", "data"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "api.ts": "// Bu widget'ın backend çağrıları; yalnız shared/api yardımcıları. Her çağrı states.yaml calls'ta bildirilir.\nimport { get } from '@/shared/api'\n\nexport const load = () => get<unknown>('/TODO')\n",
                "labels.ts": "// Kullanıcıya görünen metinler; hata kodları anahtar olarak burada karşılanır.\nexport const labels: Record<string, string> = {\n  error: 'Bir şeyler ters gitti',\n}\n",
                "states.yaml": (
                    "# Widget sözleşmesi: çağırdığı uçlar, gösterdiği hâller, karşıladığı hata kodları. Her madde bir teste bağlı.\n"
                    "calls:\n"
                    "  load:\n"
                    "    endpoint: GET /TODO        # backend akışının entry'si (nightshift layout anchor backend'de görünür)\n"
                    "    errors: {}                 # backend bu uç için kod bildiriyorsa: <kod>: {label: <labels.ts anahtarı>, test: \"<test başlığı>\"}\n"
                    "states:\n"
                    "  loading: {test: TODO}\n"
                    "  ok:      {test: TODO}\n"
                    "  error:   {test: TODO}\n"),
                "View.tsx": f"import {{ useLoad }} from '@/shared/hooks/useLoad'\nimport {{ errorText }} from '@/shared/api'\nimport {{ load }} from './api'\nimport {{ labels }} from './labels'\n\nexport default function {C}() {{\n  const res = useLoad(load, [])\n  if (res.state === 'loading') return <section data-widget=\"{N}\" aria-busy=\"true\" />\n  if (res.state === 'error') return <section data-widget=\"{N}\" role=\"alert\">{{errorText(res.error, labels)}}</section>\n  return <section data-widget=\"{N}\">{{JSON.stringify(res.data)}}</section>\n}}\n",
            },
            ("templates", "template"): {
                "meta.ts": "import { defineTemplate } from '@/shared/page'\n\nexport default defineTemplate({ slots: ['main'] })\n",
                "Template.tsx": f"import type {{ ReactNode }} from 'react'\n\nexport default function {C}({{ slots }}: {{ slots: Record<string, ReactNode> }}) {{\n  return <main>{{slots.main}}</main>\n}}\n",
            },
            ("pages", "page"): {
                "page.ts": f"import {{ definePage }} from '@/shared/page'\n\nexport default definePage({{\n  route: '/{N}',\n  template: 'app-shell',\n  slots: {{ main: [] }},\n}})\n",
            },
        }
    kinds = {k: v for (la, k), v in table.items() if la == layer}
    if not kinds:
        raise LayoutError(f"{layer} katmanında scaffold yok (olanlar: {', '.join(sorted({la for la, _ in table}))})")
    sql = str(cfg.manifest.get("profile") or "") == "sql"
    if cfg.std == "backend" and layer == "infra":
        if kind == "store" and sql:
            raise LayoutError("store belge deposu (nosql) iskeletidir; sql profilinde --kind database")
        if kind == "database" and not sql:
            raise LayoutError("database sql iskeletidir; bu proje sql profilinde değil (--kind store ya da client)")
        if kind is None and name in DATA_PKGS:
            kind = "database" if sql else "store"   # veri paketi adı: profilin veri iskeleti
        if kind is None:
            kind = "client"
    kind = kind or next(iter(kinds))
    if kind not in kinds:
        raise LayoutError(f"{layer} için tür geçersiz: {kind} (olanlar: {', '.join(kinds)})")
    return kinds[kind]


def unplanned_text(cfg: Cfg, layer: str, name: str) -> str | None:
    """Paket planned'dan çıkınca bildirimin yeni metni; planlı değilse None. Düzenlenemiyorsa (tek satır {...} biçimi)
    LayoutError: scaffold bunu bir şey yazmadan önce sorar, bildirim yarım kalmaz."""
    if name not in cfg.planned.get(layer, []):
        return None
    path = getattr(cfg, "manifest_file", None) or manifest_path(cfg.project)
    text = edit_list(path.read_text(encoding="utf-8"), "planned", layer, lambda items: [i for i in items if i != name])
    if text is None:
        raise LayoutError(f"{MANIFEST} içinde 'planned.{layer}: [...]' satırı bulunamadı (planned blok biçiminde olmalı: "
                          f"'planned:' altında '  {layer}: [{name}]'; tek satır {{...}} biçimi düzenlenemez); hiçbir şey yazılmadı")
    return text


def unplan(cfg: Cfg, layer: str, name: str) -> bool:
    """Kodu açılan paketi planned bloğundan çıkarır."""
    text = unplanned_text(cfg, layer, name)
    if text is None:
        return False
    path = getattr(cfg, "manifest_file", None) or manifest_path(cfg.project)
    path.write_text(text, encoding="utf-8")
    cfg.planned[layer].remove(name)
    return True


def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    path = getattr(cfg, "manifest_file", None) or manifest_path(cfg.project)
    text = path.read_text(encoding="utf-8")
    if name in (cfg.inventory.get(layer) or []):
        return False
    new = edit_list(text, "inventory", layer, lambda items: items if name in items else [name, *items] if position == "first" else [*items, name])
    if new is None:
        raise LayoutError(f"{MANIFEST} içinde 'inventory.{layer}: [...]' satırı bulunamadı; adı elle ekle")
    if new == text:
        return False
    path.write_text(new, encoding="utf-8")
    return True


# ── Test komutu ──────────────────────────────────────────────────────────────────────────────
def test_command(project: Path, src: str | None = None) -> str:
    """Projenin test komutu. Araç kilit dosyasından çıkar; kaynak kökünden proje köküne doğru aranır
    (monorepo'da backend/uv.lock gibi). Komut proje kökünden koşar; {ids} proje köküne göre yollardır."""
    d = project / src if src and (project / src).is_dir() else project
    while True:
        rel = d.relative_to(project).as_posix()
        if (d / "uv.lock").exists():
            return "uv run" + ("" if rel == "." else f" --project {rel}") + " pytest -q {ids}"
        if (d / "poetry.lock").exists() and rel == ".":
            return "poetry run pytest -q {ids}"
        if d == project:
            break
        d = d.parent
    return ("python" if shutil.which("python") else "python3") + " -m pytest -q {ids}"


def check_test_command(cfg: "Cfg", template: str) -> None:
    """Komutun ilk programı yoksa testler 'kaldı' diye görünür ve kod suçlanır; koşmadan önce söyle."""
    import shlex
    try:
        words = [w for w in shlex.split(template) if "=" not in w.split("/")[0] or w.startswith("{")]
    except ValueError:
        words = []
    first = words[0] if words else ""
    if not first or "/" in first or first in ("cd", "env", "exec", "sh", "bash"):
        return
    if not shutil.which(first):
        hint = test_command(cfg.project, cfg.manifest.get("root"))
        raise LayoutError(f"test komutu çalışmıyor: '{first}' bu makinede yok. {MANIFEST} içindeki tests.run satırını düzelt"
                          + (f' (öneri: "{hint}")' if hint != template else ""))


# ── Sahiplik taslağı (.claude/ownership.yaml) ────────────────────────────────────────────────
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"
SENSITIVE = re.compile(r"(auth|identity|session|permission|role|tenant|billing|payment|subscription|invoice|"
                       r"user|account|admin|secret|token|crypt|password|credential)", re.I)
DATA_PKGS = {"store", "database", "db", "storage"}


def ownership_draft(project: Path) -> tuple[str, list[str], str]:
    """Haritadan risk alanları taslağı: (ownership.yaml metni, hassas paketler ve nedenleri, kural dosyası metni).
    Tahmin: ad, katman ve arch/data.yaml'da pii taşıyan varlığın sahibi özellik; insan gözden geçirir."""
    cfg = load(project)
    files = list_files(cfg)
    src = cfg.src.relative_to(project).as_posix()
    why: dict[str, str] = {}
    for layer, names in cfg.inventory.items():
        for pkg in names:
            if layer == "infra" and pkg in DATA_PKGS:
                why[f"{layer}/{pkg}"] = "veri modeli"
            elif SENSITIVE.search(pkg):
                why[f"{layer}/{pkg}"] = "kimlik, yetki ya da para"
    feats = cfg.inventory.get("features", []) + cfg.planned.get("features", [])
    for spec in datamodel().entities(cfg.data).values():   # kişisel veri taşıyan varlığın sahibi özellik (planlı dahil)
        fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
        if spec.get("feature") in feats and any(isinstance(x, dict) and x.get("pii") is True for x in fields.values()):
            why.setdefault(f"features/{spec['feature']}", "kişisel veri")
    paths: list[str] = []
    for key in why:
        if not cfg.mapped:   # eşlenmiş projede yol gerçek dosyalardan gelir; kodu olmayan paket yazılmaz
            paths.append(f"{src}/{key}/**")
            continue
        mine = {cfg.real(r) for r in files if r.startswith(key + "/") or strip_ext(r) == key}
        rest = {cfg.real(r) for r in files} - mine
        for d in sorted({os.path.dirname(r) for r in mine}):   # klasörün tamamı bu paketinse klasörü, değilse dosyaları yaz
            inside = {r for r in mine if os.path.dirname(r) == d}
            shared = any(r.startswith(d + "/") for r in rest)
            paths += [f"{src}/{d}/**"] if d and not shared else sorted(f"{src}/{r}" for r in inside)
    locks = []
    ini = (app_home(cfg) / "alembic.ini").is_file()   # göç kökü henüz açılmamış olabilir (init yalnız alembic.ini yazar)
    for name in ("migrations", "alembic"):
        if (name == "migrations" and ini) or any(name in dirs for _, dirs, _ in walk_own(project)):
            paths.append(f"**/{name}/**")
            locks = ["migrations"]
    paths = list(dict.fromkeys(paths))
    tests = cfg.manifest.get("tests") or {}
    troot = NIGHTSHIFT.tests_root(cfg.manifest)   # frontend testleri widget klasöründe (kaynak ağacında)
    run = NIGHTSHIFT.app_test_command(cfg.project)   # kapı komutu; sahiplik dosyası onu `test: app` ile anar
    top = src.split("/")[0]
    q = lambda xs: "[" + ", ".join(f'"{x}"' for x in xs) + "]"
    side = _side_areas(project, {top, troot.split("/")[0]}, q, declared_apps(project))
    deps = ["pyproject.toml", "*.lock", "requirements*.txt", "alembic.ini", "package.json", "package-lock.json", "pnpm-lock.yaml",
            "tsconfig*.json"]
    config = deps + [".gitignore", "seed/**"]
    apps = [app_folder(src), *(ln.split(":")[0].strip() for ln in side if re.match(r"  \S", ln))]
    for d in filter(None, apps):   # çok uygulamalı depo (issue #4): uygulama klasöründeki bağımlılık dosyası da yapılandırmadır
        config += [f"{d}/{x}" for x in deps]
    common = [f"    rules: {RULES_FILE}", '    lint: ["nightshift layout check"]'] + ([f"    test: {NIGHTSHIFT.APP_TEST}   # komut architecture.yaml tests.run'dan gelir"] if run else [])
    out = ["# nightshift layout ownership ile haritadan üretilen taslak. Hassas alan ad ve katmandan tahmin edildi: gözden geçir.",
           "version: 1", "max_rounds: 2", "budget_minutes: 60", "gate_timeout_minutes: 20", "areas:"]
    if paths:
        out += ["  sensitive:            # " + "; ".join(f"{k}: {v}" for k, v in why.items()),
                f"    paths: {q(paths)}", "    risk: C3", *common] + ([f"    locks: {q(locks)}"] if locks else [])
    out += ["  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik",
            '    paths: ["arch/**", ".claude/ownership.yaml", ".claude/rules/**"]', "    risk: C3", f"    rules: {RULES_FILE}",
            "  code:", f"    paths: {q(list(dict.fromkeys([top + '/**', troot + '/**'])))}"]
    if paths:
        out.append(f"    exclude: {q(paths)}")
    out += ["    risk: C2", *common,
            "  deploy:               # dağıtım dosyaları (nightshift:deployer yazar); container ve nginx -t kullanıcının ya da test komutunun",
            '    paths: ["deploy/**", ".github/**", "**/Dockerfile*", "**/.dockerignore", "**/.env.example"]', "    risk: C3", f"    rules: {RULES_FILE}",
            '    lint: ["nightshift layout check"]',
            *side,
            "  config:               # kök ve uygulama klasörü yapılandırması: bağımlılık ve araç ayarı",
            f'    paths: {q(config)}', "    risk: C3", f"    rules: {RULES_FILE}",
            "  docs:", '    paths: ["docs/**", "*.md"]', '    exclude: ["arch/**", ".claude/**"]', "    risk: C0", f"    rules: {RULES_FILE}",
            "# Hiçbir alana girmeyen dosyalar: nightshift unowned listeler; alana ekle ya da buraya yaz.",
            "unowned: []",
            "risk:",
            '  C0: {review: false, approval: false, note: "belge, yorum"}',
            '  C2: {review: true, approval: false, note: "uygulama kodu"}',
            '  C3: {review: true, approval: true, note: "veri modeli, kimlik, yetki, para, mimari"}', ""]
    rules = "\n".join([
        "# Proje kuralları", "",
        f"- Yerleşim ve import yönü: `nightshift layout check` (standart: {cfg.std}" + (f", profil: {cfg.manifest['profile']}" if cfg.manifest.get("profile") else "") + "). Temiz olmadan teslim yok.",
        "- Mimari haritası `arch/` altındadır; türetilen dosyalar elle düzenlenmez.",
        "- Akışın niyeti `arch/flows/<feature>/<kavram>.yaml`'dadır; kod ona uyar, her dalın testi vardır (`nightshift layout verify`). Akışı dosyayı açmadan oku: `nightshift layout flow <kimlik>`.",
        "- Test: `arch/architecture.yaml` `tests.run` (kapı, faz çıkışı ve `nightshift layout verify --run` aynı komutu koşar)." if run
        else "- Test komutu `arch/architecture.yaml` `tests.run` alanına yazılmalı.",
        "- Para, yetki, silme ve veri bütünlüğü mantığı aynı işte test alır.", ""])
    return "\n".join(out), [f"{k}: {v}" for k, v in why.items()], rules


def declared_apps(project: Path) -> list[str]:
    """arch/system.yaml apps'teki bu depodaki uygulama klasörleri (repo'lu satır hariç); klasör henüz olmayabilir
    (kodu ilk göreviyle gelecek frontend). Dosya yoksa ya da okunamazsa boş: hatasını nightshift layout check söyler."""
    sy = system()
    data, _ = sy.read(project, NIGHTSHIFT.parse_yaml)
    out: list[str] = []
    for spec in sy.section(data or {}, "apps").values():
        d = local_app_dir(spec)
        if d and d not in out:
            out.append(d)
    return out


def app_scopes(project: Path) -> dict[str, str]:
    """Karar kapsamı olarak yazılabilen uygulama adları ve klasörleri -> klasör (arch/system.yaml apps ve kendi bildirimi olan klasörler)."""
    out: dict[str, str] = {}
    data, _ = system().read(project, NIGHTSHIFT.parse_yaml)
    for name, spec in system().section(data or {}, "apps").items():
        d = local_app_dir(spec)
        if d:
            out[str(name)] = out[d] = d
    for d in app_roots(project):
        rel = d.relative_to(project).as_posix()
        out.setdefault(rel, rel)
    return out


def local_app_dir(spec) -> str:
    """apps satırının bu depodaki klasörü; repo'lu, geçersiz ya da kök (boş/".") satır için boş."""
    d = str(spec.get("dir") or "").strip().strip("/") if isinstance(spec, dict) and not spec.get("repo") else ""
    return d if d and deploymap().app_dir_ok(d) else ""


def _side_areas(project: Path, taken: set[str], q, declared: list[str]) -> list[str]:
    """Haritanın dışındaki uygulama klasörleri (ör. aynı depodaki frontend/): kökte kendi package.json'u olan her klasör ve
    arch/system.yaml apps'te bildirilen her klasör (henüz yoksa da) bir alan olur. Alansız dosyanın işi kapısız açılır;
    test ve lint komutu package.json betiklerinden okunur."""
    found = {p.name for p in project.iterdir() if p.is_dir() and not p.name.startswith(".") and (p / "package.json").is_file()}
    out: list[str] = []
    for name in sorted(found | set(declared)):
        if name.split("/")[0] in taken or name in {"deploy", "docs", "arch", "seed", "node_modules"}:
            continue
        pkg = project / name / "package.json"
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {} if pkg.is_file() else {}
        except (OSError, ValueError):
            scripts = {}
        why = ("komutlar package.json betiklerinden" if pkg.is_file()
               else "arch/system.yaml'da bildirildi, package.json henüz yok: gelince: nightshift layout ownership --gates")
        out += [f"  {name}:" + " " * max(1, 21 - len(name)) + f"# haritanın dışında (nightshift layout check bakmaz); {why}",
                f'    paths: ["{name}/**"]',
                "    risk: C2", f"    rules: {RULES_FILE}"]
        if scripts.get("lint"):
            out.append(f"    lint: {q([f'cd {name} && npm run lint'])}")
        if scripts.get("test"):
            out.append(f"    test: {q([f'cd {name} && npm test'])}")
    return out


def fill_gates(project: Path) -> list[str]:
    """Var olan ownership.yaml'da lint ve test satırı olmayan alana taslağın kapı satırlarını ekler (ör. ön yüzün package.json'u
    sonradan geldi). Başka satıra dokunmaz; elle yazılmış kapı korunur."""
    dest = project / OWNERSHIP
    if not dest.exists():
        raise LayoutError(f"{OWNERSHIP} yok: nightshift layout ownership --write")
    def blocks(lines: list[str]) -> dict[str, list[int]]:   # areas altındaki alan adı -> [başlık satırı, blok sonu]
        out: dict[str, list[int]] = {}
        name, inside = None, False
        for i, ln in enumerate(lines):
            if ln.strip() and not ln.startswith((" ", "#")):
                inside, name = ln.startswith("areas:"), None
            elif inside and (m := re.match(r"  ([\w-]+):", ln)):
                name, out[m.group(1)] = m.group(1), [i, i + 1]
            elif name and ln.startswith("    "):
                out[name][1] = i + 1
        return out
    draft = ownership_draft(project)[0].splitlines()
    lines = dest.read_text(encoding="utf-8").splitlines()
    have, want = blocks(lines), blocks(draft)
    added: list[str] = []
    for name, (i, j) in sorted(have.items(), key=lambda kv: kv[1][0], reverse=True):   # sondan: önceki konumlar kaymaz
        if name not in want or any(re.match(r"    (lint|test):", ln) for ln in lines[i:j]):
            continue
        new = [ln for ln in draft[want[name][0]:want[name][1]] if re.match(r"    (lint|test):", ln)]
        if new:
            lines[j:j] = new
            lines[i] = re.sub(r"arch/system\.yaml'da bildirildi, package\.json henüz yok.*$", "komutlar package.json betiklerinden", lines[i])
            added.append(f"{name}: " + "; ".join(ln.strip() for ln in new))
    if added:
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [f"kapı eklendi: {x}" for x in sorted(added)] or ["eklenecek kapı yok (kapısız alanın taslakta da komutu yok)"]


def write_ownership(project: Path) -> list[str]:
    dest = project / OWNERSHIP
    if dest.exists():
        raise LayoutError(f"{OWNERSHIP} zaten var; taslağı görmek için: nightshift layout ownership")
    text, why, rules = ownership_draft(project)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [OWNERSHIP]
    rf = project / RULES_FILE
    if not rf.exists():
        rf.parent.mkdir(parents=True, exist_ok=True)
        rf.write_text(rules, encoding="utf-8")
        made.append(RULES_FILE)
    return made + [f"hassas (inceleme + onay): {', '.join(why) or 'yok: elle işaretle'}"]


def surface_home(cfg: Cfg, layer: str, name: str) -> Path:
    """HTTP kapısı çekirdeğin altında açılır. cli, events ve çekirdeğin kendisi interface/<ad> kalır."""
    if layer == "interface" and name in HTTP_DOORS:
        return cfg.src / "interface" / "http" / name
    return cfg.src / layer / name


def scaffold(project: Path, layer: str, name: str, kind: str, position: str, purpose: str | None = None,
             traits: tuple[str, ...] = ()) -> list[str]:
    cfg = load(project)
    spec = cfg.layers.get(layer)
    if spec is None:
        raise LayoutError(f"katman yok: {layer} (katmanlar: {', '.join(cfg.layers)})")
    pattern = r"[a-z][a-z0-9-]*" if cfg.ts else r"[a-z][a-z0-9_]*"
    if not re.fullmatch(pattern, name):
        raise LayoutError(f"ad geçersiz: {name!r} (kalıp {pattern})")
    bad = name_violations(cfg, f"{layer}/{name}{cfg.exts[0]}") + name_violations(cfg, f"{layer}/{name}/__init__{cfg.exts[0]}")
    if bad:
        raise LayoutError(f"'{name}' yasak ad: {bad[0][2]}")
    unplanned_text(cfg, layer, name)   # bildirim düzenlenemiyorsa hiçbir şey yazılmadan dur
    if cfg.mapped:  # dosyalar projenin kendi düzeninde açılır; burada yalnız envantere yazılır
        if traits:
            raise LayoutError("eşlemeli yerleşimde --traits yok: rol dosyalarını projenin düzeninde aç (docs/backend/infra.md \"İstemci şekli\")")
        if name in cfg.inventory.get(layer, []):
            raise LayoutError(f"zaten envanterde: {layer}/{name}")
        if not spec.get("inventory"):
            raise LayoutError(f"{layer} envanter taşımaz")
        register(cfg, layer, name, position if layer in (cfg.core.get("ordered") or []) else "last")
        unplan(cfg, layer, name)
        where = sorted({r.split()[0] for r in cfg.manifest.get("map") or [] if f"{layer}/{{name}}" in str(r)})
        return [f"{MANIFEST} (envanter: {layer}/{name}; yapısal değişiklik, insan onayı ister)",
                "eşlemeli yerleşim: dosyaları projenin düzeninde aç" + (f" ({', '.join(w.replace('{name}', name) for w in where)})" if where else "")]
    target = surface_home(cfg, layer, name)
    if target.exists():
        raise LayoutError(f"zaten var: {target.relative_to(project)}")
    files = templates(cfg, layer, kind, name, traits)
    if layer not in (cfg.core.get("ordered") or []):
        position = "last"  # sırasız katmanda ekleme sırası korunur
    changed = register(cfg, layer, name, position) if spec.get("inventory") else False
    unplan(cfg, layer, name)
    made = []
    for rel, body in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if purpose:
            body = body.replace(PURPOSE, " ".join(purpose.split()).replace('"' * 3, "'" * 3))
        out.write_text(body, encoding="utf-8")
        made.append(out.relative_to(project).as_posix())
    ctx = cfg.src / "core" / "context.py"
    if kind == "telemetry" and not ctx.exists():   # kayıt filtresi bağlamı okur; eski projede core/context.py yok
        ctx.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STANDARDS / "backend" / "template" / "src" / "core" / "context.py", ctx)
        made.append(ctx.relative_to(project).as_posix())
    client = cfg.std == "backend" and is_client(layer, kind, name)
    retry = cfg.src / "core" / "retry.py"
    if client and not retry.exists():   # istemci Retry-After'ı core'dan okur; eski projede core/retry.py yok
        retry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STANDARDS / "backend" / "template" / "src" / "core" / "retry.py", retry)
        made.append(retry.relative_to(project).as_posix())
    errs = cfg.src / "core" / "errors.py"
    if client and "class ProviderError" not in (errs.read_text(encoding="utf-8") if errs.exists() else ""):
        made.append("not: core/errors.py'de sağlayıcı hata ailesi (ProviderError) yok; standards/backend/template/src/core/errors.py'den ekle (docs/backend/core.md \"Sağlayıcı hata ailesi\")")
    if kind == "telemetry":
        made.append("sonra: bootstrap'ta süreç başında bir kez configure_logging() çağır; düzey ayardan gelecekse Settings'e "
                    "log_level ekle (docs/backend/core.md \"Kayıt\")")
    if not purpose and any(PURPOSE in b for b in files.values()):
        made.append(f"not: {layer}/{name}/__init__ amaç satırı yer tutucu; doldurulana kadar check D1 der (--purpose \"<tek cümle>\")")
    flows = project / FLOWS_DIR / name / f"{name}.yaml"
    if layer == "features" and not cfg.ts and not flows.parent.exists():  # akışlar arch/flows/<feature>/<kavram>.yaml'da
        flows.parent.mkdir(parents=True, exist_ok=True)
        flows.write_text(FLOWS_TEMPLATE, encoding="utf-8")
        made.append(flows.relative_to(project).as_posix())
    if changed:
        made.append(f"{MANIFEST} (envanter güncellendi: yapısal değişiklik, insan onayı ister)")
    return made


def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    base = STANDARDS / std
    if not (base / "core.yaml").exists():
        raise LayoutError(f"standart yok: {std}")
    dest = project / MANIFEST
    if has_manifest(project):
        raise LayoutError(f"{MANIFEST} zaten var: proje zaten bağlı, init hiçbir şey yazmadı. "
                          "Haritayı denetlemek için: nightshift layout check; özellik tasarlamak için: /nightshift:shape")
    text = (base / "template" / "architecture.yaml").read_text(encoding="utf-8")
    want_root = root or re.search(r"(?m)^root:\s*(\S+)", text).group(1)
    code = existing_code(project / want_root)
    where = f"{want_root} altında"
    if not code:   # kök başka yerde verilmemiş olabilir: projede kaynak kodu varsa (monorepo: backend/src/app) yine dur
        code = existing_code(project, exts=(".py",) if std == "backend" else (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"))
        where = "projede"
    if code:
        raise LayoutError(
            f"{where} kod var ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}): init yalnız boş proje içindir "
            "(çalışsaydı kodun yanına ikinci bir şablon açardı); hiçbir şey yazılmadı. Kodu olan proje keşifle bağlanır: /nightshift:discover")
    profiles = sorted(p.stem for p in (base / "profiles").glob("*.yaml")) if (base / "profiles").is_dir() else []
    if profiles and not profile:
        raise LayoutError(f"profil seçilmeli: --profile {' | '.join(profiles)} (veri katmanı; sonradan değiştirmek pahalıdır)")
    if profile and profiles and profile not in profiles:
        raise LayoutError(f"bilinmeyen profil: {profile} ({', '.join(profiles)})")
    if profile:
        text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
        need = (read_yaml(base / "profiles" / f"{profile}.yaml").get("require_inventory") or {}) if profiles else {}
        for layer, names in need.items():   # profilin istediği paket envantere girer (sql: infra/database, nosql: infra/store)
            keep = ["telemetry"] if layer == "infra" else []   # süreç kurulumu her projede kalır (issue #14)
            text = re.sub(rf"(?m)^(  {layer}:\s*)\[[^\]]*\]", lambda m: m.group(1) + "[" + ", ".join(keep + list(names)) + "]", text)
    if root:
        text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    if std == "backend":
        text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
        app_dir = app_folder(root)
        if app_dir:   # monorepo: backend/src/app -> testler backend/tests; services/api/src/app -> services/api/tests
            text = re.sub(r"(?m)^(tests:\n  root:)\s*\S+", rf"\1 {app_dir}/tests", text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [MANIFEST]
    src_root = project / (root or read_yaml(dest)["root"])
    runtime = base / "template" / "src"
    if runtime.is_dir():
        for f in sorted(p for p in runtime.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")):
            out = src_root / f.relative_to(runtime)
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
                made.append(out.relative_to(project).as_posix())
    cfg = load(project)
    if std == "backend":  # envanterin varsayılan paketleri de açılır; check boş projede temiz başlar
        defaults = {("infra", "store"): "store", ("infra", "database"): "database" if str(cfg.manifest.get("profile") or "") == "sql" else None,
                    ("infra", "telemetry"): "telemetry"}
        for layer, names in cfg.inventory.items():
            for name in names:
                target = surface_home(cfg, layer, name)
                if target.exists():
                    continue
                kinds = {k for (la, k) in TEMPLATE_KINDS.get(cfg.std, ()) if la == layer}
                kind = defaults.get((layer, name)) if (layer, name) in defaults else None
                if kind is None and (layer, name) in defaults or not kinds:
                    continue
                for rel, body in templates(cfg, layer, kind, name).items():
                    out = target / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(body, encoding="utf-8")
                    made.append(out.relative_to(project).as_posix())
        tests = project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
        if not tests.exists():
            tests.mkdir(parents=True)
            (tests / "__init__.py").write_text("", encoding="utf-8")
            src_parent = os.path.relpath(cfg.src.parent, tests.parent)   # tests/ yanındaki klasöre göre (monorepo: src)
            (tests / "conftest.py").write_text(
                f"import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / {Path(src_parent).as_posix()!r}))\n",
                encoding="utf-8")
            tr = tests.relative_to(project).as_posix()
            made.append(f"{tr}/conftest.py (testler kaynak ağacının aynası: {tr}/<grup>/<katman>/<paket>/)")
        rls_test = tests / "integration/infra/database/test_rls.py"
        if (cfg.src / "infra/database/rls.py").exists() and not rls_test.exists():   # sql profili: RLS ön koşulları uygulama rolüyle
            for d in (tests / "integration", tests / "integration/infra", rls_test.parent):   # T1: ayna klasörleri paket
                d.mkdir(parents=True, exist_ok=True)
                (d / "__init__.py").touch()
            rls_test.write_text((STANDARDS / "backend/profiles/sql/test_rls.py").read_text(encoding="utf-8")
                                .replace("__PKG__", cfg.src.name), encoding="utf-8")
            made.append(rls_test.relative_to(project).as_posix() + " (uygulama rolüyle RLS ön koşulları; adresi ortam kapısı verir)")
        ini = app_home(cfg) / "alembic.ini"
        if str(cfg.manifest.get("profile") or "") == "sql" and not ini.exists():   # göçler src ve tests ile aynı seviyede
            ini.write_text(alembic_ini_text(cfg, ini.parent), encoding="utf-8")
            here = ini.parent.relative_to(project.resolve()).as_posix()
            made.append(f"{ini.relative_to(project.resolve()).as_posix()} (göç kökü {'' if here == '.' else here + '/'}migrations/, src ve tests ile aynı seviye; "
                        "klasörü ilk veri görevi `alembic init migrations` ile açar, bu dosya korunur)")
        made += arch_skeleton(project, cfg)
        for layer, names in cfg.inventory.items():
            for name in names:
                if not surface_home(cfg, layer, name).exists():
                    made.append(f"not: {layer}/{name} envanterde, klasörü yok (şablonu yok; ilk veri görevi açar, o zamana dek check uyarır)")
    if std == "backend":
        home = project / (app_folder(root) or ".")
        if not any((home / f).exists() for f in ("pyproject.toml", "requirements.txt", "setup.cfg")):
            made.append(f"not: bağımlılık dosyası yok ({(Path(app_folder(root) or '.') / 'pyproject.toml').as_posix()}): onaylanan yığını ve test "
                        "aracını (pytest) yaz, kurulumu kullanıcı onayıyla yap, tests.run'ı o araçla düzelt; yoksa hiçbir görevin testi koşmaz")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (sanal ortam, önbellek ve .env dışarıda kalmalı)")
    else:
        home = project / (app_folder(root) or ".")
        missing = [f for f in ("package.json", "tsconfig.json") if not (home / f).exists()]
        if missing:
            made.append(f"not: {', '.join(missing)} yok: onaylanan yığını (React, test aracı vitest, tip denetimi tsc), "
                        "lint ve test betiklerini yaz; kurulum kullanıcı onayıyla; sahiplik dosyasının lint/test komutları bunlara bağlanır")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (node_modules, dist ve .env dışarıda kalmalı)")
    made.append("sonra: nightshift layout check; özellikleri tasarlamak için /nightshift:shape")
    return made


def app_standard(app: Path) -> str:
    """Uygulamanın bildirimindeki standart (backend, frontend); okunamıyorsa boş."""
    try:
        data = NIGHTSHIFT.parse_yaml(manifest_path(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(data.get("standard") or "") if isinstance(data, dict) else ""


def mapped_apps(project: Path) -> list[Path]:
    """Kaynak haritalı (frontend olmayan) uygulamalar: planın seçebileceği ya da seçemeyeceği uygulamalar."""
    return [d for d in app_roots(project) if app_standard(d) != "frontend"]


def plan_root(project: Path) -> Path:
    """
    Planın, görev dosyalarının ve `test: app` komutunun dayandığı mimari klasörü (issue #5): kökte bildirim varsa kök;
    yoksa arch/system.yaml'da `plan: true` yazılı uygulama, o da yoksa kaynak haritası olan (frontend olmayan) tek uygulama.
    Seçim kullanılamıyorsa ya da birden çok kaynak haritalı uygulama seçimsizse kök döner (plan durur, nedeni plan_choice_problem söyler).
    """
    if has_manifest(project):
        return project
    mapped = mapped_apps(project)
    chosen = plan_choice(project)
    if chosen:
        return project / chosen[0] if len(chosen) == 1 and project / chosen[0] in mapped else project
    return mapped[0] if len(mapped) == 1 else project


def product_check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Yalnız uygulamaların bildirimi olan depoda kökteki ürün düzeyi kayıtların denetimi: arch/system.yaml (SY) ve
    arch/decisions.yaml (DC). (hatalar, uyarılar) (kod, dosya, ileti); kökte bildirim varsa boş."""
    if has_manifest(project):
        return [], []
    sy_errs, sy_warns = system().product_problems(project, NIGHTSHIFT.parse_yaml, deploymap())
    errs = [("SY", system().FILE, m) for m in sy_errs]
    warns = [("SY", system().FILE, m) for m in sy_warns]
    if (project / decisions().FILE).is_file():
        dc_errs, dc_warns = decision_problems(project)
        errs += dc_errs
        warns += [(c, f, m.removesuffix(" (uyarı)")) for c, f, m in dc_warns]
    return errs, warns


def plan_choice(project: Path) -> list[str]:
    """arch/system.yaml'da `plan: true` yazılı uygulama klasörleri (doğru yazılmışsa tek)."""
    data, _ = system().read(project, NIGHTSHIFT.parse_yaml)
    out: list[str] = []
    for spec in system().section(data or {}, "apps").values():
        d = local_app_dir(spec) if isinstance(spec, dict) and spec.get("plan") is True else ""
        if d and d not in out:
            out.append(d)
    return out


def plan_choice_problem(project: Path) -> str | None:
    """`plan: true` yazılı ama plan onu kullanamıyorsa nedeni: birden çok seçim ya da seçilen klasör kaynak haritalı uygulama değil."""
    chosen = plan_choice(project)
    if len(chosen) > 1:
        return f"plan: true birden çok uygulamada ({', '.join(chosen)}); yalnız birinde olabilir"
    if chosen and project / chosen[0] not in mapped_apps(project):
        return (f"plan: true yazılı uygulama ({chosen[0]}) kaynak haritalı bir uygulama değil "
                f"(klasörde {MANIFEST} yok ya da standardı frontend)")
    return None


APP_SKIP = {"node_modules", "dist", "build", "venv", "__pycache__"}


def app_roots(project: Path) -> list[Path]:
    """Kendi arch/architecture.yaml'ı olan uygulama klasörleri (issue #5): kökün altında en çok iki seviye
    (frontend, services/api); kökün kendisi, gizli ve derleme klasörleri hariç."""
    found: list[Path] = []
    for pattern in ("*/arch/architecture.yaml", "*/*/arch/architecture.yaml"):
        for manifest in sorted(project.glob(pattern)):
            d = manifest.parent.parent
            parts = d.relative_to(project).parts
            if not any(x.startswith(".") or x in APP_SKIP for x in parts) and d not in found:
                found.append(d)
    return found


def resolve_app(project: Path, cwd: Path, name: str | None = None, apps: list[Path] | None = None) -> Path:
    """
    Komutun çalışacağı proje klasörü. Ad (`--in`) verilmişse: system.yaml apps adı ya da kökten göreli klasör.
    Verilmemişse: cwd, kendi arch/architecture.yaml'ı olan bir uygulama klasörünün içindeyse o klasör; değilse proje kökü.
    """
    root = project.resolve()
    if name:
        data, _ = system().read(project, NIGHTSHIFT.parse_yaml)
        spec = system().section(data or {}, "apps").get(name)
        rel = str(spec.get("dir") or "").strip().strip("/") if isinstance(spec, dict) else ""
        target = (root / (rel or name)).resolve()
        if target != root and root not in target.parents:
            raise LayoutError(f"--in proje klasörünün dışında: {name}")
        return target
    known = {d.resolve() for d in (app_roots(project) if apps is None else apps)}
    here = cwd.resolve()
    inside = [d for d in (here, *here.parents) if root in d.parents or d == root]   # cwd proje dışındaysa köke döner
    return next((d for d in inside if d in known), root)


def app_folder(root: str | None) -> str:
    """Kaynak kökünün uygulama klasörü: 'backend/src/app' -> 'backend', 'services/api/src/app' -> 'services/api';
    kök projenin kendisindeyse ('src/app', './src/app') boş."""
    parts = [x for x in (root or "").strip("/").split("/") if x not in ("", ".")]
    if "src" in parts:
        parts = parts[:parts.index("src")]
    elif parts:
        parts = parts[:-1]
    return "/".join(parts)


def repo_path(cfg: Cfg, path: str) -> str:
    """Bulgu yolu proje köküne göre: kaynak köküne göre yazılmış kod yolu (api/routes.py) kök önekini alır
    (backend/src/app/api/routes.py); öbür bulgular zaten proje köküne göredir. Yalnız gösterim; taban listesi değişmez."""
    src = cfg.src.relative_to(cfg.project).as_posix()
    in_src = (cfg.src / path).exists() or (path.split("/")[0] in cfg.layers and not (cfg.project / path).exists())
    if not path or src in ("", ".") or path == src or path.startswith(src + "/") or not in_src:
        return path
    return f"{src}/{path}"


def existing_code(src_root: Path, exts=(".py", ".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")) -> list[str]:
    """Kökte zaten duran kaynak dosyaları (init'in şablonu bunların yanına açılmamalı). Proje kökü verilince
    yardımcı klasörler (testler, betikler, dağıtım, sanal ortamlar) sayılmaz."""
    if not src_root.is_dir():
        return []
    skip = {"__pycache__", "node_modules", ".venv", "venv", "env", ".git", ".claude", "dist", "build",
            "tests", "test", "scripts", "deploy", "docs", "arch", "seed"}
    return sorted(p.relative_to(src_root).as_posix() for p in src_root.rglob("*")
                  if p.is_file() and p.suffix in exts
                  and not skip & set(p.relative_to(src_root).parts) and p.name not in ("__init__.py", "conftest.py"))


def arch_skeleton(project: Path, cfg: Cfg) -> list[str]:
    """Sıfırdan kurulan proje de keşfedilen projeyle aynı arch/ yapısını alır: kararlar dosyası, akış klasörü, türetilenler."""
    made = []
    dec = project / "arch/decisions.yaml"
    if not dec.exists():
        dec.write_text("# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe).\n"
                       "# Mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.\n"
                       "decisions: []\n", encoding="utf-8")
        made.append("arch/decisions.yaml")
    (project / FLOWS_DIR).mkdir(parents=True, exist_ok=True)
    am = archmap()
    made += archfacts().write(am.Project(cfg, list_files(cfg)), am)
    return made


def discover(project: Path, root: str | None) -> list[str]:
    """Var olan backend: envanteri, feature sırasını, profili ve veri sahipliğini koddan çıkar, architecture.yaml yaz."""
    dest = project / MANIFEST
    if has_manifest(project):
        raise LayoutError(f"{MANIFEST} zaten var")
    core = read_yaml(STANDARDS / "backend" / "core.yaml")
    layers = core.get("layers") or {}
    if root is None:
        found = [p.parent for p in sorted(project.glob("*/*/__init__.py")) + sorted(project.glob("*/__init__.py"))
                 if any((p.parent / layer).is_dir() for layer in ("features", "infra", "interface"))]
        if not found:
            raise LayoutError("kaynak kökü bulunamadı (features/, infra/ ya da interface/ taşıyan paket); --root ver")
        root = found[0].relative_to(project).as_posix()
    src = project / root
    inventory: dict[str, list[str]] = {}
    for layer, spec in layers.items():
        if not (spec or {}).get("inventory") or not (src / layer).is_dir():
            continue
        dirs = sorted(d.name for d in (src / layer).iterdir() if d.is_dir() and d.name != "__pycache__" and any(d.rglob("*.py")))
        files = sorted(f.stem for f in (src / layer).glob("*.py") if f.stem != "__init__")
        inventory[layer] = dirs + [f for f in files if f not in dirs]
    texts = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in src.rglob("*.py") if "__pycache__" not in f.parts)
    sql = (project / "alembic.ini").exists() or any(project.rglob("migrations")) or re.search(r"(?m)^\s*(from|import) (sqlalchemy|asyncpg|psycopg)", texts)
    profile = "sql" if sql else "nosql"
    manifest = {"standard": "backend", "profile": profile, "root": root, "inventory": inventory}
    cfg = Cfg(project, manifest, core, read_yaml(STANDARDS / "backend" / "profiles" / f"{profile}.yaml"))
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    uses, _ = proj.graph()
    feats = inventory.get("features", [])
    edges = {f: {k.split("/")[1] for k in uses.get(f"features/{f}", ()) if k.startswith("features/")} & set(feats) for f in feats}
    order, rest, notes = [], set(feats), []
    while rest:
        free = sorted(f for f in rest if not any(f in edges[g] for g in rest if g != f))
        if not free:
            notes.append(f"feature döngüsü (sıra kurulamadı): {', '.join(sorted(rest))}")
            order += sorted(rest)
            break
        order += free
        rest -= set(free)
    inventory["features"] = order
    data: dict[str, set[str]] = {}
    for mod in proj.idx.mods.values():
        parts = mod.path.split("/")
        if parts[0] != "features" or len(parts) < 2:
            continue
        for tpath, tname in mod.imports.values():
            key = am.dep_key(proj.idx.resolve(tpath, tname)[0])
            if key and ":" in key:
                data.setdefault(key.split(":")[1], set()).add(parts[1])
    owns: dict[str, list[str]] = {}
    for table, users in sorted(data.items()):
        named = [f for f in feats if table == f or table.startswith(f + "_") or f.startswith(table)]
        owner = next(iter(users)) if len(users) == 1 else (named[0] if len(named) == 1 else None)
        if owner is None:
            notes.append(f"'{table}' birden çok feature'ın verisi, adından sahip çıkmıyor: {', '.join(sorted(users))} "
                         "(ortak altyapıysa shared kalsın, değilse sahibini seç)")
            owns.setdefault("shared", []).append(table)
            continue
        owns.setdefault(owner, []).append(table)
        others = sorted(users - {owner})
        if others:
            notes.append(f"'{table}' sahibi {owner}; doğrudan kullanan diğerleri: {', '.join(others)} (O1 olarak görünür; baseline dondurur)")
    text = (STANDARDS / "backend" / "template" / "architecture.yaml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
    text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
    inv = "inventory:\n" + "".join(f"  {layer}: [{', '.join(names)}]\n" for layer, names in inventory.items())
    text = re.sub(r"(?m)^inventory:\n(?:  .*\n)+", lambda _: inv, text)
    if owns and (project / datamodel().FILE).is_file():   # sahiplik data.yaml'da: buraya yazılırsa iki yer olur (DM)
        notes.append(f"sahiplik {datamodel().FILE}'da: koddan önerilen sahipler " + "; ".join(f"{f}: {', '.join(t)}" for f, t in owns.items()))
        owns = {}
    own = "owns:\n" + "".join(f"  {f}: [{', '.join(tables)}]\n" for f, tables in owns.items()) if owns else "owns: {}\n"
    text = re.sub(r"(?m)^owns: \{\}\n", lambda _: own, text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return [f"{MANIFEST} yazıldı (profil {profile}, kök {root}): gözden geçir, insan onayıyla commit'le",
            *[f"not: {n}" for n in notes],
            "sonra: nightshift layout check, ardından nightshift layout baseline (eski ihlaller donar, yenileri engellenir)"]


TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"),
                              ("infra", "client"), ("infra", "store"), ("infra", "database"), ("infra", "telemetry"),
                              ("interface", "surface")]}


def _flow_problems_at(cfg: Cfg, base: str, idents: list[str], run: str | None = None) -> set[tuple[str, str, str]]:
    """Akışların base commit'teki eksikleri: geçici, ayrık bir worktree'de değerlendirilir, sonra silinir.
    run verilirse dal testleri de orada koşulur (yalnız çağıranın verdiği akışlar için)."""
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="nightshift-base-"))
    root = cfg.project
    top = str(git_toplevel(root) or "")
    sub = root.resolve().relative_to(Path(top).resolve()) if top else Path(".")
    out: set[tuple[str, str, str]] = set()
    try:
        if subprocess.run(["git", "worktree", "add", "--detach", "-q", str(tmp / "b"), base], cwd=root, capture_output=True).returncode != 0:
            return out
        bcfg = load(tmp / "b" / sub)
        bproj = archmap().Project(bcfg, list_files(bcfg))
        for ident in idents:
            f = bproj.flow(ident)
            if f is None:
                continue
            for label, ok, detail in bproj.evaluate(f, run):
                if ok is False:
                    out.add((ident, label, re.sub(r":\d+\b", "", detail)))
    except (LayoutError, OSError, ValueError):
        pass
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp / "b")], cwd=root, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return out


DEFER_ENV = "NIGHTSHIFT_DEFER"


def gate_defer() -> dict[str, str]:
    """nightshift gate'in kapı komutuna verdiği ertelemeler: görevin eksiği -> onu teslim edecek görev (close aynısını uygular)."""
    try:
        got = json.loads(os.environ.get(DEFER_ENV) or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def defer_owner(ident: str, label: str, defer: dict[str, str]) -> str | None:
    """Akış satırının (verify etiketi: giriş, dal <ad>) eksiğini teslim edecek görev."""
    key = f"giriş:{ident}" if label == "giriş" else f"dal:{ident}#{label[4:]}" if label.startswith("dal ") else None
    return defer.get(key) if key else None


def deferred_flow(path: str, defer: dict[str, str]) -> str | None:
    """F8 ihlali (arch/flows/<feature>/<kavram>.yaml#<ad>) girişi ertelenmiş bir akışa aitse girişi yazacak görev."""
    file, _, name = path.rpartition("#")
    return defer_owner(".".join([*file.removeprefix(f"{FLOWS_DIR}/").removesuffix(".yaml").split("/"), name]), "giriş", defer)


def was_before(ident: str, label: str, detail: str, old: set[tuple[str, str, str]]) -> bool:
    """Etkilenen akışın eksiği base'de de var mıydı. Satır sayıları yok sayılır; ad listeli satırda ("…: a, b (…)")
    yeni liste eskinin alt kümesiyse de eskidir: iş eksiği azalttı, kırmadı."""
    d = re.sub(r":\d+\b", "", detail)
    if (ident, label, d) in old:
        return True

    def listed(text: str) -> tuple[str, set[str]] | None:   # "ön ek: a, b (açıklama)" -> ("ön ek", {a, b})
        m = re.fullmatch(r"(.*?): ([\w, ]+?)(?: \(.*\))?", text)
        return (m.group(1), {n.strip() for n in m.group(2).split(",")}) if m else None

    got = listed(d)
    if got is None:
        return False
    for i, lb, od in old:
        was = listed(od) if (i, lb) == (ident, label) else None
        if was and was[0] == got[0] and got[1] <= was[1]:
            return True
    return False


def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None,
             strict: bool = False, need: str | None = None) -> tuple[list[str], list[str]]:
    """nightshift close için: işin akışları tam mı (niyet = kod = test), hangi sözleşme değişiklikleri onay ister.
    `need`: işin bağlı olduğu bayrak önerisinin türü (surface beyanı koddan denetlenir)."""
    cfg = load(project)
    if cfg.ts:
        return ui_gate(cfg, flows, base)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    problems = []
    affected: list[str] = []
    files: list[str] = []
    if base:  # işin değiştirdiği paketleri adım olarak kullanan her akış da tam olmalı (başka feature'ın akışı bozulmasın)
        try:
            files = am.changed_files(cfg, base)
            affected = am.impact(proj, files, base, behavior=need == "behavior")["flows"]
        except ValueError as exc:
            problems.append(str(exc))
    others: list[tuple[str, str, str]] = []   # etkilenen (işin olmayan) akışların eksikleri: base'de de varsa bu iş kırmadı
    for ident in [*flows, *[a for a in affected if a not in flows]]:
        f = proj.flow(ident)
        if f is None:
            problems.append(f"akış yok: {ident} (arch/flows/<feature>/<kavram>.yaml)")
            continue
        for label, ok, detail in proj.evaluate(f):
            if ok is False and defer and defer_owner(ident, label, defer):
                continue
            if ok is False and ident not in flows and label.startswith("dal ") and detail == "testi yazılmamış":
                continue  # başkasının akışında beyan edilmiş test borcu: bu iş kırmadı (test silmek contract_changes'te onay ister)
            if ok is False and ident not in flows:
                others.append((ident, label, detail))
            elif ok is False:
                problems.append(f"akış {ident} [{label}] {detail}")
    if others and base:
        before = _flow_problems_at(cfg, base, sorted({i for i, _, _ in others}))
        others = [x for x in others if not was_before(*x, before)]
    problems += [f"akış {i} (değişiklikten etkilenen akış) [{lb}] {d}" for i, lb, d in others]
    try:
        reasons = am.contract_changes(cfg, proj, base, strict) if base else []
        if base:   # testlerin silinmesi ya da zayıflaması onay ister, iddiasız ve yüzeyi testsiz iş yazara döner
            problems += untested_surface(cfg, proj, am, base, files)
            reasons += surface_breaks(cfg, proj, am, base, files) if need == "surface" else []
            weak, why = am.test_changes(cfg, base, files)
            problems += weak
            reasons += why
    except ValueError as exc:
        problems.append(str(exc))
        reasons = []
    return problems, reasons


def surface_breaks(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """`need: surface` (yeni işlem) beyanlı işte var olan ve başka paketin kullandığı işlemin imzası değiştiyse onay nedeni."""
    pkgs = am.src_pkgs(cfg, [f for f in files if f.endswith(".py")])
    old_idx = am.base_index(cfg, base, pkgs)
    out = []
    for pkg in sorted(pkgs):
        old, new = am.op_signatures(old_idx, pkg), am.op_signatures(proj.idx, pkg)
        for op in sorted(k for k in old if old[k] != new.get(k)):
            if who := archfacts().users_of(proj, pkg, op):
                out.append(f"beyan yeni işlem, var olan {pkg}.{op} {'değişti' if op in new else 'silindi'} (kullanan: {', '.join(who)}); "
                           f"davranış değişikliğiyse bayrak --need behavior --op {op} olmalıydı")
    return out


def untested_surface(cfg: Cfg, proj, am, base: str, files: list[str]) -> list[str]:
    """İşin eklediği ya da imzasını değiştirdiği lib ve infra işlemlerinden testi olmayanlar (yazar düzeltir).
    İmzası değişmeyen eski testsiz işlem bu işin borcu değildir."""
    pkgs = sorted(k for k in am.src_pkgs(cfg, [f for f in files if f.endswith(".py")]) if k.split("/")[0] in ("lib", "infra"))
    added: dict[str, set[int] | None] = {}
    run = lambda *a: subprocess.run(["git", *a], cwd=cfg.project, capture_output=True, text=True)
    moved = {p[2]: p[1] for p in (ln.split("\t") for ln in run("diff", "--name-status", "--relative", "-M", base).stdout.splitlines())
             if len(p) == 3 and p[0].startswith("R")}   # yeni yol -> tabandaki yol: taşınan dosya yeni değildir

    def lines(path: str) -> set[int] | None:   # tabanda olmayan dosya: hepsi yeni (None)
        if path not in added:
            old = moved.get(path, path)
            if run("cat-file", "-e", f"{base}:./{old}").returncode:
                added[path] = None
            else:
                got: set[int] = set()
                for m in re.finditer(r"(?m)^@@ -\S+ \+(\d+)(?:,(\d+))? @@", run("diff", "-U0", "-M", base, "--", old, path).stdout):
                    got |= set(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
                added[path] = got
        return added[path]
    out = []
    for pkg in pkgs:
        for name, (n, path, first, last) in archfacts().surface_tests(proj, am, pkg).items():
            if n:
                continue
            got = lines(path)
            if got is None or any(first <= x <= last for x in got):
                out.append(f"{pkg}.{name}: yüzey işleminin testi yok ({path}:{first}); onu doğrudan çağıran test yaz")
    return out


def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    """Frontend işi: widgets.<ad> kimlikleri; sözleşme tam mı, sözleşme değişti mi."""
    ui = ui_project(cfg)
    problems = []
    for ident in flows:
        kind, _, name = ident.partition(".")
        if kind != "widgets" or name not in ui.widgets:
            problems.append(f"widget yok: {ident} (widgets.<ad>)")
            continue
        for r in ui.evaluate([name], run=False)[0]["rows"]:
            if r["ok"] is False:
                problems.append(f"{ident} [{r['check']}] {r['detail']}")
    reasons = []
    if base:
        def git(args):
            return subprocess.run(["git", *args], cwd=cfg.project, capture_output=True, text=True).stdout
        reasons = uimap().contract_changes(cfg, base, git)
    return problems, reasons


def ui_command(cfg: Cfg, args) -> int:
    ui = ui_project(cfg)
    if args.cmd == "anchor":
        print("\n".join(ui.anchor()))
        return 0
    if args.cmd != "verify":
        raise LayoutError(f"{args.cmd} frontend için yok; anchor ve verify var")
    names = []
    for t in args.target or ui.widgets:
        name = t.split(".", 1)[1] if t.startswith("widgets.") else t
        if name not in ui.widgets:
            raise LayoutError(f"widget yok: {t}")
        names.append(name)
    report = [r for r in ui.evaluate(names, args.run) if r["rows"]]
    for pg in ui.pages:
        bad = ui.page_rows(pg)
        if bad:
            report.append({"widget": f"(sayfa {pg})", "ok": False, "rows": [{"check": r, "rule": r, "ok": False, "detail": m} for r, _, m in bad]})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if r["ok"] and not args.all:
                continue
            print(f"{'✓' if r['ok'] else '✗'} {r['widget']}")
            for row in r["rows"]:
                if args.all or row["ok"] is not True:
                    print(f"   {MARK[row['ok']]} {row['check']:24} {row['detail']}")
        print(f"verify: {sum(r['ok'] for r in report)}/{len(report)} widget tam")
    return 0 if all(r["ok"] for r in report) else 1


# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
MARK = {True: "✓", False: "✗", None: "?"}


def code_command(project: Path, args) -> int:
    cfg = load(project)
    if cfg.ts:
        return ui_command(cfg, args)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))

    def say(text="", end="\n"):
        print(cfg.show(str(text)), end=end)
    try:
        if args.cmd == "anchor":
            say("\n".join(am.anchor(proj, args.target, args.concept, args.files)))
            return 0
        if args.cmd == "flow":
            say("\n".join(am.flow_view(proj, args.target, args.part)))
            return 0
        if args.cmd == "system":   # issue #15: dış kaynaklar
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in list_files(cfg)}
            inputs = resource_inputs(cfg, files)
            rows, bad, code, example, _ = inputs
            file = resource_file(cfg.project)
            if bad:
                raise LayoutError(f"{file}: {bad}")
            if rows is None and file == system().FILE:   # dosya var, bölüm yok
                file += " resources bölümü"
            af, used = archfacts(), proj.graph()[1]
            try:
                say("\n".join(resources().view(rows, args.resource, cfg.inventory.get("infra", []), used,
                                                lambda pkg: [af.with_version(proj, e) for e in af._externals(proj, pkg)],
                                                code, example, compose_services(cfg.project), resource_warnings(cfg, files, inputs),
                                                file, cfg.planned.get("infra", []))))
            except ValueError as exc:
                raise LayoutError(str(exc)) from None
            return 0
        if args.cmd in ("api", "find", "errors"):
            feats = cfg.inventory.get("features", [])
            if args.cmd == "errors" and args.target.removeprefix("features/") not in feats:
                raise LayoutError(f"feature envanterde yok: {args.target} (envanter: {', '.join(feats) or 'boş'})")
            fn = {"api": am.api, "find": am.find, "errors": am.errors_of}[args.cmd]
            say("\n".join(fn(proj, args.target, args.name) if args.cmd == "api" else fn(proj, args.target)))
            return 0
        if args.cmd == "plan":
            if args.target and not proj.select(args.target):
                raise LayoutError(f"akış ya da feature yok: {args.target} (akışlar: nightshift layout anchor; ad: nightshift layout find <ad>)")
            rows = am.plan(proj, args.target)
            if not rows:
                say("plan: eksik yok (akışlar kodda ve testte karşılıklı)")
            for i, (_, kind, what, flows) in enumerate(rows, 1):
                say(f"{i:2}. [{kind}] {what}  ← {flows}")
            return 0
        if args.cmd == "impact":
            files = args.files or am.changed_files(cfg, args.base or "HEAD")
            res = am.impact(proj, files, args.base, behavior=args.behavior)
            if args.json:
                say(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                for key, label in (("changed", "değişen"), ("surface_changed", "yüzeyi değişen"), ("affected", "etkilenen"),
                                   ("flows", "akışlar"), ("tests", "koşulacak testler")):
                    say(f"{label}: {', '.join(res[key]) or '-'}")
                for n in res["notes"]:
                    say(f"not: {n}")
            return 0
        flows = []
        named: set[str] = set()   # açıkça istenen akışlar: --base'in eklediği etkilenen akışlardan ayrı tutulur
        for target in args.target or ([] if args.base else [None]):
            got = proj.select(target)
            if not got:
                raise LayoutError(f"akış yok: {target or '(proje)'}; arch/flows/<feature>/<kavram>.yaml yaz")
            flows += [f for f in got if f not in flows]
            named |= {f["id"] for f in got}
        if args.base:
            for ident in am.impact(proj, am.changed_files(cfg, args.base), args.base, behavior=args.behavior)["flows"]:
                f = proj.flow(ident)
                if f and f not in flows:
                    flows.append(f)
        run = None
        if args.run:
            here = (cfg.manifest.get("tests") or {}).get("run")
            main_run = main_tests_run(cfg)
            run = str(main_run or here or test_command(project, cfg.manifest.get("root")))
            if main_run and here and str(here) != main_run:
                say("not: tests.run ana dizindeki güncel hâliyle koşuluyor (iş dalındaki kopya eski)")
            check_test_command(cfg, run)
        evaluated = [(f, proj.evaluate(f, run)) for f in flows]
        defer = gate_defer()   # nightshift gate: bu görevin eksiğini başka açık görev teslim eder (close da saymaz)

        def held(ident: str, row: tuple) -> tuple:
            label, ok, detail = row
            owner = defer_owner(ident, label, defer) if ok is False else None
            return (label, None, f"ertelendi → {owner}: {detail}") if owner else row

        evaluated = [(f, [held(f["id"], row) for row in rows]) for f, rows in evaluated]
        # --base'in eklediği (istenmemiş) akışta base'de de aynı biçimde olan eksik bu değişikliğin değil: kapıyı kırmaz,
        # "önceden" diye ayrı gösterilir. İstenen akışlar her zaman tam olmalı. Karşılaştırma base'in ayrık worktree'sinde
        # (run varsa yalnız eksiği olan akışların testleri orada da koşulur).
        old: set[tuple[str, str, str]] = set()
        suspects = sorted({f["id"] for f, rows in evaluated if f["id"] not in named and any(r[1] is False for r in rows)})
        if args.base and suspects:
            old = _flow_problems_at(cfg, args.base, suspects, run)
        report, failed, blocked, preexisting = [], 0, 0, 0
        for f, rows in evaluated:
            if f["id"] not in named and old:
                marked = [(a, "önceden" if b is False and was_before(f["id"], a, c, old) else b, c) for a, b, c in rows]
                preexisting += any(b == "önceden" for _, b, _ in marked) and not any(b is False for _, b, _ in marked)
                rows = [(a, None if b == "önceden" else b, f"önceden de böyleydi ({args.base[:10]}): {c}" if b == "önceden" else c)
                        for a, b, c in marked]
            bad = any(r[1] is False for r in rows)
            stuck = run is not None and any(r[1] is None and r[0].startswith("dal ") and not r[2].startswith(("önceden de böyleydi", "ertelendi"))
                                            for r in rows)
            failed += bad
            blocked += stuck and not bad
            ok = None if stuck and not bad else not bad
            if ok and any(r[2].startswith(("önceden de böyleydi", "ertelendi")) for r in rows):
                ok = None   # tam değil ama bu değişiklik kırmadı ya da eksiği başka görev teslim eder
            report.append({"flow": f["id"], "ok": ok, "rows": [{"check": a, "ok": b, "detail": c} for a, b, c in rows]})
        if args.json:
            say(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            for r in report:  # varsayılan: yalnız eksik akışlar ve eksik satırları (--all: her satır)
                if r["ok"] and not args.all:
                    continue
                say(f"{MARK[r['ok']]} {r['flow']}")
                for row in r["rows"]:
                    if args.all or row["ok"] is not True:
                        say(f"   {MARK[row['ok']]} {row['check']:12} {row['detail']}")
            say(f"verify: {len(flows) - failed - blocked - preexisting}/{len(flows)} akış tam"
                + (f"; {blocked} akışın testi koşulamadı" if blocked else "")
                + (f"; {preexisting} etkilenen akışın eksiği {args.base[:10]}'de de vardı (bu değişikliğin değil, kapıyı kırmaz)"
                   if preexisting else "")
                + ("" if args.all or not flows else "  (her satır: --all)"))
            if proj.run_note:
                say(f"test komutu test koşamadı: {proj.run_note}. Kod değil komut ya da ortam (yorumlayıcı, bağımlılık): "
                    f"{MANIFEST} tests.run satırını projenin yorumlayıcısıyla (bağımlılıkların kurulu olduğu) koşacak biçimde düzelt; bu dallar ne geçti ne kaldı.")
            if proj.env_note:
                say("ortam hazır değil: testler bağlanamadı; bu dallar ne geçti ne kaldı, servisleri başlatıp --run'ı yeniden koş.")
                for line in env_hint(project, proj.env_hosts):
                    say(line)
                say(f"  ilk hata: {proj.env_note}")
        return 1 if failed or blocked else 0
    except ValueError as exc:
        raise LayoutError(str(exc))


def env_hint(project: Path, hosts: list[str]) -> list[str]:
    """verify --run ortam notu: bağlanılamayan adresi projenin kendi servisine bağlar (CI iş servisleri,
    development compose), başlatma betiğini söyler. Projede karşılığı yoksa yalnız adres ve bilinen varsayılan port."""
    if not hosts:
        return ["  bağlanılamayan adres: çıktıda adres yok; hangi servis olduğu bilinmiyor"]
    dm = deploymap()
    services, scripts = dm.test_services(project)
    out, names = [], []
    for h in hosts:
        port = re.search(r":(\d+)", h).group(1)
        hit = dm.services_for_port(services, port)
        if hit:
            names += [s["name"] for s in hit if s["name"] not in names]
            out.append(f"  bağlanılamayan adres: {h.split(' ')[0]} -> " + ", ".join(
                f"{s['name']} ({s['sources'][0]})" for s in hit))
        else:
            out.append(f"  bağlanılamayan adres: {h} (projede bu portu yayımlayan servis bulunamadı)")
    starts = [s["script"] for s in scripts if set(names) & set(s["starts"])] or [s["script"] for s in scripts]
    if starts:
        out.append("  başlatmak için: " + " ya da ".join(starts))
    return out


def sync_flow(project: Path, ident: str) -> list[str]:
    """nightshift layout draft --sync: tek akışın adımlarını kodun bugünkü sırasıyla yeniden yazar. Giriş, servis, dallar ve
    testler değişmez; eşleşen adımın do/note/writes alanı korunur. Sonuç flow-diff'te 'koda eşitleme' sayılır."""
    cfg = load(project)
    if cfg.ts:
        raise LayoutError("--sync yalnız backend akışları için")
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    f = proj.flow(ident)
    if f is None:
        raise LayoutError(f"akış yok: {ident} (kimlik: <feature>.<kavram>.<ad>; liste: nightshift layout audit)")
    spec = f["spec"]
    mod, cls, fn = am.find_method(proj.idx, f["feature"], spec["service"], am.flow_code_concept(f))
    if fn is None:
        raise LayoutError(f"{ident}: servis metodu kodda yok ({spec['service']}); adımlar eşitlenemez")
    derived = am.Steps(proj.idx, f["feature"]).run(mod, fn, cls)
    old = [s for s in spec.get("steps") or [] if isinstance(s, dict)]
    rows = am.synced_steps(old, derived)
    path = project / f["file"] if not Path(f["file"]).is_absolute() else Path(f["file"])
    text = path.read_text(encoding="utf-8")
    try:
        new = am.sync_flow_text(text, f["key"], rows)
    except ValueError as exc:
        raise LayoutError(str(exc))
    if new == text:
        return [f"{ident}: adımlar zaten kodla aynı"]
    path.write_text(new, encoding="utf-8")
    kept = sum(1 for r in rows if "do" in r)
    return [f"{ident}: {len(old)} adım → {len(rows)} adım (açıklaması korunan {kept}); yazıldı: {f['file']}",
            "dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)"]


def flow_diff(project: Path, base: str) -> tuple[list[str], bool]:
    """Akış dosyalarını base ile karşılaştırır: her akış için 'yalnız açıklama', 'adımlar koda eşitlendi' ya da 'niyet değişti'.
    /nightshift:describe sonrası denetim: açıklama yazarken niyet değişmemeli."""
    af = archfacts()
    if base.startswith("-") or not re.fullmatch(r"[\w./@^~{}-]+", base):
        raise LayoutError(f"--base bir git ref'i olmalı (ör. HEAD, main, HEAD~1): {base!r}")
    try:
        names = subprocess.run(["git", "-C", str(project), "diff", "--name-only", "--relative", base, "--", "arch/flows"],
                               capture_output=True, text=True, check=True).stdout.split()
        names += subprocess.run(["git", "-C", str(project), "ls-files", "-o", "--exclude-standard", "--", "arch/flows"],
                                capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LayoutError(f"git diff okunamadı ({base}): {getattr(exc, 'stderr', '') or exc}")
    lines, changed, synced = [], False, False
    for rel in sorted(set(n for n in names if n.endswith(".yaml"))):
        try:
            old_text = subprocess.run(["git", "-C", str(project), "show", f"{base}:./{rel}"], capture_output=True, text=True,
                                      check=True).stdout
            old = NIGHTSHIFT.parse_yaml(old_text) or {}
        except subprocess.CalledProcessError:
            old = {}
        except ValueError as exc:
            raise LayoutError(f"{rel} ({base}) okunamadı: {exc}")
        path = project / rel
        try:
            new = NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {} if path.exists() else {}
        except ValueError as exc:
            lines.append(f"✗ {rel}: okunamadı: {exc}")
            changed = True
            continue
        old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                lines.append(f"✗ {rel} {key}: akış {'eklendi' if key in new else 'silindi'}")
                changed = True
            elif old[key] != new[key]:
                kind = af.change_kind(old[key], new[key])
                moved = af.rebound_tests(old[key], new[key]) if kind != "intent" else []
                if moved:
                    lines.append(f"✗ {rel} {key}: test bağı değişti ({'; '.join(moved)})")
                    changed = True
                    continue
                synced = synced or kind == "sync"
                changed = changed or kind == "intent"
                lines.append({"describe": f"✓ {rel} {key}: yalnız açıklama",
                              "sync": f"✓ {rel} {key}: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)",
                              "intent": f"✗ {rel} {key}: niyet değişti"}[kind])
    lines.append("flow-diff: " + ("niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)" if changed else
                                  "adımlar koda eşitlendi, niyet aynı" if synced else
                                  "yalnız açıklama değişti" if lines else "akış dosyası değişmedi"))
    return lines, changed


# ── Dağıtım ──────────────────────────────────────────────────────────────────────────────────
def deploy_report(project: Path) -> list[str]:
    """nightshift layout deploy: senaryo, zorunlu dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri."""
    dm = deploymap()
    where, block = deploy_source(project)
    lines: list[str] = []
    spec = None
    if block is None:
        g = dm.guess(project)
        lines.append("deploy: bloğu yok. Senaryo kullanıcıyla seçilir (single | local-prod | staged)"
                     + (f"; var olan dosyalardan tahmin: {g}" if g else "") + "; kurmak: nightshift layout deploy-init <senaryo>")
    else:
        try:
            spec = dm.parse_spec(block)
        except ValueError as exc:
            raise LayoutError(f"deploy bloğu geçersiz ({where.relative_to(project).as_posix()}): {exc}")
        lines.append(f"deploy: {spec.scenario} · ortamlar: {', '.join(spec.envs)} · kenar: {', '.join(spec.edge) or 'yok'} · "
                     f"izleme: {'var' if spec.monitoring else 'yok'} · uygulamalar: {', '.join(spec.apps) or 'bildirilmemiş'}")
        lines.append("dosyalar (✓ var, ✗ yok, … iskelet doldurulmamış):")
        for rel in dm.required(spec):
            p = project / rel
            mark = "✗" if not p.is_file() else ("…" if dm.TODO in dm._head(p) else "✓")
            why = dm.purpose(rel)
            lines.append(f"  {mark} {rel}" + (f"  {why}" if why else ""))
        lines.append("komutlar:")
        lines += [f"  {k}: {v}" for k, v in dm.commands(spec)]
    errors, _ = dm.check(project, block)
    other = [e for e in errors if e[0] != "P1"]
    if other:
        lines.append(f"kurala uymayan {len(other)} dosya:")
        lines += [f"  [{c}] {rel}: {m}" for c, rel, m in other]
    mv = dm.group_moves(dm.moves(project, spec), dm.files(project), project)
    if mv:
        lines.append("taşıma önerileri (klasör satırında içindeki dosyalar aynı alt yollarla taşınır; betik ve workflow içindeki yol atıfları ayrıca güncellenir):")
        lines += [f"  {o} -> {n}" + (f"  ({c} dosya)" if c > 1 else "") for o, n, c in mv]
        lines.append("uygulamak için (proje kökünde):")
        for o, n, _ in mv:
            parent = str(Path(n.rstrip("/")).parent)
            move = f"git mv {shlex.quote(o.rstrip('/'))} {shlex.quote(n.rstrip('/'))}"
            lines.append(f"  {move}" if parent == "." else f"  mkdir -p {shlex.quote(parent)} && {move}")
    clash = dm.move_conflicts(project, spec)
    if clash:
        lines.append("önerilemeyen taşımalar (insan karar verir):")
        lines += [f"  {c}" for c in clash]
    return lines


def deploy_init(project: Path, scenario: str, envs: list[str], edge: list[str] | None, monitoring: bool | None,
                apps: list[str] | None, dry: bool) -> list[str]:
    """deploy: bloğunu yazar (insan kararı) ve eksik zorunlu dosyaların iskeletini açar; var olan dosyaya dokunmaz."""
    dm = deploymap()
    manifest = manifest_path(project)
    if not manifest.exists():
        raise LayoutError(f"{MANIFEST} yok; önce nightshift layout init ya da /nightshift:discover")
    path, prev = deploy_source(project)   # system.yaml'da blok varsa ya da eski yerde yoksa system.yaml'a yazılır
    sy_path = project / system().FILE
    if sy_path.is_file() and path != sy_path:
        if prev is not None:   # ikinci blok açılmaz: önce taşı
            raise LayoutError(f"deploy bloğu {MANIFEST}'da, {system().FILE} varken; önce nightshift layout migrate")
        path = sy_path
    prev = prev if isinstance(prev, dict) else {}
    # verilmeyen seçenek eski bloktan gelir: yeniden koşmak önceki kararları silmez
    if not envs:
        envs = [e for e in (prev.get("environments") or []) if isinstance(e, str) and e not in dm.SCENARIOS[scenario]
                and e in dm.OPTIONAL_ENVS.get(scenario, ())]
    found_edge, found_mon = deploy_detect(project)
    if edge is None:
        edge = list(prev.get("edge") or []) if prev else found_edge
    if monitoring is None:
        monitoring = bool(prev.get("monitoring")) if prev else found_mon
    declared = declared_apps(project)
    if apps is None:
        root = str(read_yaml(manifest).get("root") or "")
        root_top = root.strip("./").split("/")[0]
        # paket tanımıyla tahmin (Dockerfile'ı henüz olmayan frontend) yalnız çok uygulamalı depoda ve ilk blokta (issue #4)
        apps = list(prev.get("apps") or []) or dm.detect_apps(project, manifests=not prev and bool(app_folder(root)))
        if not prev.get("apps") and root_top and root_top not in apps and (project / root_top).is_dir() and root_top not in ("src", dm.ROOT):
            apps.append(root_top)
        if not prev.get("apps"):   # system.yaml'da bildirilen, kodu henüz gelmemiş uygulama da (ör. frontend)
            apps += [d for d in declared if d not in apps]
    else:
        absent = [a for a in apps if not (project / a).is_dir() and a not in declared]
        if absent:   # bildirilmemiş ve olmayan klasör yazım hatasıdır
            raise LayoutError(f"uygulama klasörü yok: {', '.join(absent)} (--app var olan ya da {system().FILE} apps'te bildirilen "
                              "bir klasör olmalı; verilen liste eskisinin yerini alır)")
    new = sorted(a for a in apps if a in declared and not (project / a).is_dir())   # iskelet yazılmadan önce
    try:
        spec = dm.parse_spec({"scenario": scenario, "environments": list(dm.SCENARIOS[scenario]) + envs,
                              "edge": edge, "monitoring": monitoring, "apps": sorted(apps)})
    except ValueError as exc:
        raise LayoutError(str(exc))
    text, old = dm.set_block(path.read_text(encoding="utf-8"), spec)
    planned = dm.moves(project, spec)
    incoming = {new: old_ for old_, new in planned}   # taşınınca gelecek dosyaya iskelet açılmaz
    same = old is not None and old == dm.block_text(spec)
    head = "değişmiyor" if same else ("yazılacak" if dry else "yazıldı")
    out = [f"{path.relative_to(project)}: deploy bloğu {head}" + (" (eski blok değişti)" if old and not same else "")]
    if not same:
        out.append(("yeni blok:\n" if dry else "blok:\n") + "".join("  " + ln for ln in dm.block_text(spec).splitlines(keepends=True)).rstrip("\n"))
    missing = []
    for rel in dm.required(spec):
        if (project / rel).exists():
            continue
        if rel in incoming:
            out.append(f"taşınınca gelir: {incoming[rel]} -> {rel}")
            continue
        variants = sorted((project / rel).parent.glob("Dockerfile.*")) if rel.endswith("/Dockerfile") and (project / rel).parent.is_dir() else []
        if variants:
            out.append(f"iskelet açılmadı: {rel} (var olan {', '.join(v.name for v in variants)} tek Dockerfile'a çevrilir; P7)")
            continue
        missing.append(rel)
    if str(read_yaml(manifest).get("profile") or "") == "sql" and not (project / dm.ROLES).exists() \
            and not any("CREATE ROLE" in dm._read(project / r) for r in dm.files(project) if r.startswith(f"{dm.ROOT}/data/")):
        out.append(f"veritabanı rolleri{' (yazılacak)' if dry else ''}: {dm.ROLES} (göç rolü ve uygulama rolü; .env'e "
                   "MIGRATION_DB_USER, MIGRATION_DB_PASSWORD, APP_DB_USER, APP_DB_PASSWORD ve MIGRATION_DATABASE_URL ekle)")
        if not dry:
            target = project / dm.ROLES
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.ROLES_SCRIPT, encoding="utf-8")
            target.chmod(0o755)
    for rel in missing:
        out.append(f"iskelet{' (yazılacak)' if dry else ''}: {rel}")
        if not dry:
            target = project / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.skeleton(rel, spec), encoding="utf-8")
            if rel.endswith(".sh"):
                target.chmod(0o755)
    if not dry:
        path.write_text(text, encoding="utf-8")
    out += scenario_notes(project, prev.get("scenario"), spec, planned)
    if old and old != dm.block_text(spec):
        out.append("eski blok:\n" + "".join("  " + ln for ln in old.splitlines(keepends=True)).rstrip("\n"))
    out.append(f"uygulamalar (Dockerfile zorunlu): {', '.join(spec.apps) or 'yok'}; yanlışsa --app ile ver (liste eskisinin yerini alır)")
    if not spec.apps and (project / "Dockerfile").is_file():   # kökteki tek uygulama alt klasör değildir: apps boş kalır
        out.append("  kökteki tek uygulama: Dockerfile proje kökünde; apps alt klasör listesidir, boş kalması doğru")
    if new:
        out.append(f"klasörü henüz olmayan (arch/system.yaml'da bildirilen): {', '.join(new)}; Dockerfile iskeleti klasörü açar, "
                   "kodu o uygulamanın ilk görevi yazar")
    sy = system()
    sy_data, _ = sy.read(project, NIGHTSHIFT.parse_yaml)
    out += [f"uyarı: {sy.rooted_warning(n)}" for n in sy.rooted(sy.section(sy_data or {}, "apps"))]
    unlisted = [a for a in declared if a not in spec.apps]
    if unlisted:
        out.append(f"arch/system.yaml'da bildirilip listede olmayan: {', '.join(unlisted)} (dağıtılıyorsa --app ile ekle)")
    left = [a for a in dm.detect_apps(project) if a not in spec.apps]
    if left:
        out.append(f"Dockerfile'ı olup listede olmayan: {', '.join(left)} (dağıtılıyorsa --app ile ekle)")
    out.append("var olan dosyalara dokunulmadı" + (f"; {len(planned)} dosya için taşıma önerisi var: nightshift layout deploy" if planned else ""))
    out.append("sonra: nightshift layout check (P1 eksik, P8 doldurulmamış iskelet); içerik nightshift:deployer işidir")
    return out


def deploy_detect(project: Path) -> tuple[list[str], bool]:
    """Blok ilk kez yazılırken var olan dosyalardan kenar ve izleme (eski yerdekiler önerilen yerleriyle)."""
    dm = deploymap()
    edge, mon = [], False
    for rel in dm.files(project):
        if not rel.startswith(dm.ROOT + "/"):
            continue
        inner = rel[len(dm.ROOT) + 1:]
        target = dm.suggest(inner) or inner
        for e in dm.EDGES:
            if target.startswith(f"edge/{e}/") and e not in edge:
                edge.append(e)
        mon = mon or target.startswith("monitoring/") or target == "docker/compose.monitoring.yaml"
    return [e for e in dm.EDGES if e in edge], mon


def scenario_notes(project: Path, before, spec, planned: list[tuple[str, str]]) -> list[str]:
    """Yeni blokla yerinde kalmayacak dosyalar ve senaryo değişikliğinin elle yapılacak işi (yazmadan önce görünür)."""
    dm = deploymap()
    out = []
    moving = {o for o, _ in planned}
    bad = [(rel, m) for rel in dm.files(project) if rel not in moving
           for c, m in dm.classify(rel, spec) if c in ("P2", "P3")]
    if bad:
        out.append(f"yeni blokla yerinde olmayan {len(bad)} dosya (check hata sayar; taşıma ya da birleştirme deployer görevidir):")
        out += [f"  {rel}: {m}" for rel, m in bad[:12]] + ([f"  … {len(bad) - 12} dosya daha"] if len(bad) > 12 else [])
    single = project / dm.ROOT / "docker" / "compose.yaml"
    if spec.scenario != "single" and single.is_file():
        out.append("compose.yaml bölünecek: yerel servisler compose.development.yaml'a, sunucu servisleri compose.production.yaml'a"
                   + (" (ortak tanımlar compose.base.yaml'a; ortam dosyaları extends ile alır)" if spec.scenario == "staged" else ""))
    if spec.scenario == "staged" and before not in (None, "staged") and (project / dm.ROOT / "docker" / "compose.production.yaml").is_file():
        out.append("staged: var olan compose.production.yaml servisleri compose.base.yaml'dan extends ile alacak biçimde düzenlenir")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────
def feature_view(root: Path, name: str) -> list[str]:
    """Bir özelliğin iki uygulamadaki görünümü (issue #5): backend'in FR'leri ve akışları, onları çağıran frontend widget'ları,
    eksikler. Bağlar türetilir: FR'nin `feature` alanı, akışın feature klasörü, widget'ın `calls.*.endpoint`'i akışın girişi.
    root: depo kökü (kökte bildirim yoksa planın uygulaması backend sayılır)."""
    arch = plan_root(root)
    parse = NIGHTSHIFT.parse_yaml
    flows = [f for f in archmap().load_flows(arch, parse)[0] if f["feature"] == name and isinstance(f["spec"], dict)]
    rq = requirements()
    data, bad = rq.read(arch, parse)
    if bad:
        raise LayoutError(f"arch/requirements.yaml okunamadı: {bad}")
    frs = [r for r in rq.rows(data) if str(r.get("feature")) == name]
    if not flows and not frs:
        known = sorted({f["feature"] for f in archmap().load_flows(arch, parse)[0]} | {str(r.get("feature")) for r in rq.rows(data) if r.get("feature")})
        raise LayoutError(f"özellik yok: {name}" + (f" (bilinen: {', '.join(known)})" if known else " (akış ve gereksinim yok)"))
    sat = satisfies_map(arch)
    satisfied = {fr: f["id"] for f in flows for fr in sat.get(f["id"], [])}
    um = uimap()
    entries = {um.norm_ep(str(f["spec"].get("entry"))): f for f in flows if um.ENDPOINT.match(str(f["spec"].get("entry") or ""))}
    out, gaps = [f"özellik {name}  (backend {arch.relative_to(root).as_posix() if arch != root else '.'})"], []
    out.append("gereksinimler:" + ("" if frs else " yok (arch/requirements.yaml'da feature: " + name + " satırı yok)"))
    for r in frs:
        flow = satisfied.get(str(r.get("id")))
        out.append(f"  {r.get('id')} [{r.get('phase') or '-'}] {r.get('does')}  — " + (f"akış {flow}" if flow else "karşılayan akış yok"))
        if not flow:
            gaps.append(f"{r.get('id')} henüz hiçbir akışça karşılanmıyor")
    out.append("akışlar:" + ("" if flows else " yok"))
    for f in flows:
        out.append(f"  {f['id']}  giriş {f['spec'].get('entry') or '-'}")
    out.append("frontend:")
    seen_widget = set()
    for d in [*app_roots(root), *([root] if has_manifest(root) else [])]:
        if app_standard(d) != "frontend":
            continue
        rel = d.relative_to(root).as_posix() or "."
        try:
            ui = ui_project(load(d))
        except LayoutError as exc:
            out.append(f"  {rel}: okunamadı ({exc})")
            continue
        for w in ui.widgets:
            calls = (ui.contract(w)[0] or {}).get("calls")
            for n, c in (calls.items() if isinstance(calls, dict) else ()):
                flow = entries.get(um.norm_ep(str(c.get("endpoint", "")))) if isinstance(c, dict) else None
                if flow:
                    out.append(f"  {rel}  widgets.{w}  {n}: {c.get('endpoint')} → {flow['id']}")
                    seen_widget.add(flow["id"])
    if not seen_widget:
        out.append("  hiçbir widget bu özelliğin ucunu çağırmıyor")
    gaps += [f"{f['id']} ({f['spec'].get('entry')}): hiçbir widget çağırmıyor (bilgi)" for f in flows
             if um.ENDPOINT.match(str(f["spec"].get("entry") or "")) and f["id"] not in seen_widget]
    out.append("eksikler:" + ("" if gaps else " yok"))
    out += [f"  {g}" for g in gaps]
    return out


def main(argv: list[str], project: Path) -> int:
    p = argparse.ArgumentParser(prog="nightshift layout", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="yerleşim ve import kurallarını denetle")
    c.add_argument("--json", action="store_true")
    c.add_argument("--since", metavar="REF", help="ayrıca bu commit'ten beri değişen dosyalardaki hataları ayrı say (işin payı; çıkış kodu değişmez)")
    s = sub.add_parser("scaffold", help="paketi doğru yerde aç ve envantere yaz")
    s.add_argument("layer")
    s.add_argument("name")
    s.add_argument("--kind")
    s.add_argument("--traits", help="infra istemcisinin rol dosyaları, virgülle: errors,types,parse,credentials,verify (issue #13)")
    s.add_argument("--position", choices=["first", "last"], default="first", help="sıralı katmanda yer (first: diğerlerini kullanabilir)")
    s.add_argument("--purpose", help="paketin amacı, tek cümle (__init__ docstring'i; verilmezse yer tutucu kalır, D1)")
    a = sub.add_parser("anchor", help="çapa: proje haritası; hedef verilirse paketin ayrıntısı")
    a.add_argument("target", nargs="?", help="katman/paket (ör. features/billing)")
    a.add_argument("concept", nargs="?", help="yalnız bu kavramın akışları ayrıntılı (ör. orders); büyük feature'da")
    a.add_argument("--files", action="store_true", help="kavram haritası olan feature'da dosya listesini de göster")
    v = sub.add_parser("verify", help="akış kontrol listesi (niyet = kod = test)")
    v.add_argument("target", nargs="*", help="akış kimlikleri ya da feature'lar (ör. identity.identity.register identity.password billing); boşsa hepsi")
    v.add_argument("--run", action="store_true", help="her dalın testini koş (tests.run)")
    v.add_argument("--base", help="bu git ref'ten bu yana değişen paketleri kullanan akışları da ekle")
    v.add_argument("--behavior", action="store_true", help="imzası aynı, davranışı değişen iş: değişen paketin kullanıcıları geçişli eklenir")
    v.add_argument("--json", action="store_true")
    v.add_argument("--all", action="store_true", help="tam akışları ve ✓ satırlarını da göster (varsayılan: yalnız eksikler)")
    fl = sub.add_parser("flow", help="tek akış dosya açmadan: niyet, giriş (kodda nerede), servis, adımlar, dallar ve testleri")
    fl.add_argument("target", help="akış kimliği (ör. billing.catalog.admin.create_plan); sonu ya da başı tek akışa denk gelirse yeter")
    fl.add_argument("--part", choices=["intent", "entry", "steps", "outcomes"], help="yalnız bu bölüm (outcomes: dallar ve testleri)")
    au = sub.add_parser("audit", allow_abbrev=False, help="harita denetimi: yapı, kapsam, niyet = kod, test bağı ve kartlar tek raporda (script; token harcamaz)")
    au.add_argument("target", nargs="?", help="yalnız bu feature (ör. billing)")
    au.add_argument("--details", action="store_true", help="her bulguyu dosya:satır ile listele")
    au.add_argument("--write-tests", action="store_true", help="dalı sınayan tek test bulunan 'test: eksik' satırlarına o testi yaz")
    pl = sub.add_parser("plan", help="akışların kodda eksik kalanları, inşa sırasıyla")
    pl.add_argument("target", nargs="?")
    im = sub.add_parser("impact", help="değişen dosyaların etkilediği paketler, akışlar ve koşulacak testler")
    im.add_argument("files", nargs="*", help="proje-göreli yollar (boşsa git diff)")
    im.add_argument("--base", help="karşılaştırılacak git ref (yüzey değişimi için)")
    im.add_argument("--behavior", action="store_true", help="imzası aynı, davranışı değişen iş: değişen paketin kullanıcıları geçişli eklenir")
    im.add_argument("--json", action="store_true")
    o = sub.add_parser("ownership", help="haritadan risk alanları taslağı (.claude/ownership.yaml); --write yoksa yalnız basar")
    og = o.add_mutually_exclusive_group()
    og.add_argument("--write", action="store_true", help="dosya yoksa yaz (insan gözden geçirir)")
    og.add_argument("--gates", action="store_true", help="var olan dosyada kapısız alana taslağın lint ve test satırlarını ekle")
    b = sub.add_parser("baseline", help="mevcut ihlalleri taban listesine yaz (yalnız küçülür)")
    b.add_argument("--accept-growth", action="store_true", help="listeyi büyüt (insan kararı)")
    b.add_argument("--list", action="store_true", help="yazmadan listele: kural ve pakete göre sayılar")
    b.add_argument("--details", action="store_true", help="--list ile: her kaydı tek tek bas")
    sub.add_parser("map", help="sistem haritası (Mermaid): uygulamalar, süreçler, kaynaklar ve aralarındaki bağlar. Yazmaz")
    mu = sub.add_parser("mutate", help="etkinlik: fonksiyonlara küçük mutasyon uygula, testler fark etmezse yaşadı diye bas (dosya yerinde değişir, geri yazılır)")
    mu.add_argument("targets", nargs="+", help="proje-göreli dosyalar ya da katman/paket (ör. features/accounts)")
    mu.add_argument("--since", metavar="REF", help="yalnız bu commit'ten beri değişen satırlara değen fonksiyonlar")
    mu.add_argument("--limit", type=int, default=20, help="en çok bu kadar mutasyon (fonksiyonlar arasında sırayla)")
    mu.add_argument("--minutes", type=float, default=10, help="toplam süre sınırı")
    mu.add_argument("--json", action="store_true")
    rq = sub.add_parser("reqs", help="onay ekranının ham bilgisi: rol başına yetenekler (fazıyla), faz başına FR sayısı, veri özeti, "
                        "kişisel veriyi kim görür, geri alınmaz ve açık kararlar, varsayımlar. Yazmaz")
    rq.add_argument("--phase", help="yalnız bu fazın FR'leri ve dokundukları varlıklar")
    rq.add_argument("--evidence", action="store_true", help="kanıt haritası: FR → akış → dal → test (dosya:satır) ve lib/infra işlemi → "
                    "çağıran akışlar → FR'ler, dört seviye; boşlukları işaretler")
    rq.add_argument("package", nargs="?", help="--evidence ile: işlem bölümünü bu pakete süz (ör. infra/store)")
    rq.add_argument("--json", action="store_true", help="--evidence ile: JSON")
    dd = sub.add_parser("data-diff", help="planlı veri modeli (arch/data.yaml) ile koddaki tablolar: kodda olmayan, planda olmayan, farklı (tip, null, unique, ref, on_delete, enum). Yazmaz")
    dd.add_argument("--phase", help="faz kapısı: fazı bu faz ya da öncesi olan (requirements.yaml'dan) varlığın kodda olmaması da hata")
    ra = sub.add_parser("resource", help="kaynak kaydı: resource add <ad> --kind .. --via .. [--env ..] [--decision D-xxxx]")
    ra.add_argument("action", choices=["add"])
    ra.add_argument("name", help="kaynak adı (küçük harf; örnek db, mail)")
    ra.add_argument("--kind", required=True, help="kaynak türü, tek sözcük (postgres, redis, email-api)")
    ra.add_argument("--via", action="append", required=True, help="infra paketi (tekrarlanabilir)")
    ra.add_argument("--env", action="append", default=[], help="bağlantı ortam anahtarı (tekrarlanabilir)")
    ra.add_argument("--decision", help="kaynağı bağlayan kararın kimliği ya da konusu")
    ra.add_argument("--dry-run", action="store_true")
    mg = sub.add_parser("migrate", help="eski düzeni taşır: arch/resources.yaml ve deploy bloğu arch/system.yaml'a, kararlara kimlik, paket içindeki göçler src ile aynı seviyedeki migrations/'a")
    mg.add_argument("--dry-run", action="store_true")
    sy = sub.add_parser("system", help="dış kaynaklar (arch/system.yaml ya da arch/resources.yaml): kaynak → infra paketi → kullananlar → ortam anahtarı → compose; sapmalar. Yazmaz")
    sy.add_argument("--resource", metavar="AD", help="yalnız bu kaynak")
    i = sub.add_parser("init", help="architecture.yaml kur")
    i.add_argument("standard")
    i.add_argument("--profile")
    i.add_argument("--root")
    i.add_argument("--discover", action="store_true", help="var olan projeden envanter, sıra, profil ve sahiplik çıkar")
    sub.add_parser("openapi", help="*In/*Out sınıflarından OpenAPI bileşenleri (x-contract CT kimliği; paths boş, onay schema karşılaştırmasında)")
    ft = sub.add_parser("feature", help="özellik görünümü: FR'ler, akışlar, onları çağıran frontend widget'ları, eksikler (depo kökünden)")
    ft.add_argument("name")
    for name, helptext in (("api", "paketin dışa açık yüzeyi imzalarıyla (dosya açmadan kullanmak için)"),
                           ("find", "bir ad nerede: sınıf, metot, uç, akış, hata kodu, kayıt anahtarı, test -> dosya:satır"),
                           ("errors", "feature'ın hata kodları: değer, HTTP durumu, atıldığı yer, akış dalı ve testi")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("target")
        if name == "api":
            x.add_argument("name", nargs="?", help="yalnız bu sınıf ya da fonksiyon (büyük pakette)")
    f = sub.add_parser("facts", help="arch/entries, auth, tests, runtime dosyalarını koddan yeniden üret")
    f.add_argument("--run", nargs="*", metavar="TÜR", help="bu test türlerini koş ve tests.yaml verified'a yaz (boşsa hepsi)")
    sub.add_parser("packages", help="paket kartları okuma sırasıyla: durum (bekliyor, onaylandı, bayat) ve sıradaki")
    rv = sub.add_parser("review", help="paketi ya da akışı gözden geçirildi işaretle (insan kararı; tarih ve kaynak özeti yazılır)")
    rv.add_argument("package", help="katman/paket (ör. lib/auth) ya da akış kimliği (ör. billing.reconcile.run)")
    rv.add_argument("--state", choices=["doğru", "yanlış", "bilmiyorum"], help="akış için: kullanıcının cevabı (akışta zorunlu)")
    rv.add_argument("--note", default="", help="akış için: kullanıcının kararları, kısa (ör. \"rapor her koşuda gider: böyle kalsın\")")
    fd = sub.add_parser("flow-diff", help="akış dosyalarındaki değişiklik yalnız açıklama mı (summary, do, note): "
                                          "niyet değiştiyse (dal, hata kodu, giriş, test, paket) 1 ile çıkar")
    fd.add_argument("--base", default="HEAD", help="karşılaştırılacak git ref (varsayılan HEAD: commit'lenmemiş değişiklik)")
    rs = sub.add_parser("reviews", help="akışların gözden geçirme durumu: bakılmadı, doğru, yanlış, bilmiyorum, bayat")
    rs.add_argument("target", nargs="?", help="feature ya da akış (ör. billing)")
    rs.add_argument("--rehash", action="store_true", help="eski sürümün kayıtlarını yeni özete çevir (açıklama yazmadan önce; "
                                                          "yalnız bakıldığından beri değişmemiş akışlar)")
    sub.add_parser("flows-migrate", help="eski arch/flows/<feature>.yaml dosyalarını <feature>/<kavram>.yaml düzenine böl, "
                                         "iç içe klasörleri noktalı dosya adına (<kavram>.<alt>.yaml) taşı; "
                                         "değişen kimlikleri basar, taban listesini yeni yollara çevirir")
    sub.add_parser("deploy", help="dağıtım haritası: senaryo, ortamlar, dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri (yazmaz)")
    di = sub.add_parser("deploy-init", help="deploy: bloğunu yaz ve eksik zorunlu dosyaların iskeletini aç (insan kararı; var olan dosyaya dokunmaz)")
    di.add_argument("scenario", choices=["single", "local-prod", "staged"])
    di.add_argument("--env", action="append", default=[], help="isteğe bağlı ortam (staged: qa)")
    di.add_argument("--edge", action="append", choices=["nginx", "cloudflare", "none"], help="verilmezse eski bloktaki kalır; none: kenar yok")
    di.add_argument("--monitoring", action=argparse.BooleanOptionalAction, default=None, help="verilmezse eski bloktaki kalır")
    di.add_argument("--app", action="append", help="uygulama klasörü; verilmezse eski bloktan, yoksa kökte Dockerfile'ı olan klasörler ve kaynak kökünün klasörü (çok uygulamalı depoda paket tanımı olanlar da)")
    di.add_argument("--dry-run", action="store_true", help="yazmadan ne yazılacağını göster")
    d = sub.add_parser("draft", help="var olan koddan akış taslağı (arch/flows/<feature>/<kavram>.yaml) üret; yazmaz, ekrana basar")
    d.add_argument("feature", nargs="?", help="feature adı; --sync ile akış kimliği (<feature>.<kavram>.<ad>)")
    d.add_argument("--data", action="store_true", help="koddaki SQL modellerinden ya da nosql koleksiyonlarından arch/data.yaml taslağı (yazmaz; keşifle gelen projede)")
    d.add_argument("--sync", action="store_true",
                   help="tek akışın adımlarını koddan yeniden yazar (do/note/writes korunur; giriş, dallar, testler değişmez)")
    args = p.parse_args(argv)
    try:
        if args.cmd == "check":
            # manifest yokken (şekillendirme kurulumdan önce) yalnız gereksinimler denetlenir
            bare = not manifest_path(project).exists() and (project / requirements().FILE).is_file()
            errors, warns = requirement_problems(project) if bare else check(project)
            cfg = None if bare else load(project)
            defer = gate_defer()   # nightshift gate: girişi üst görevde yazılacak akışın HTTP durumu (F8) bu işin hatası değil
            held = [(e, o) for e in errors if e[0] == "F8" and (o := deferred_flow(e[1], defer))]
            errors = [e for e in errors if not any(e is h for h, _ in held)]
            if not args.json:
                for (r, path, msg), o in held:
                    print(f"ertelendi [{r}] {path} → {o}: {msg}")
            if bare and not args.json:
                for kind, rows in (("HATA  ", errors), ("uyarı ", warns)):
                    for r, path, msg in rows:
                        print(f"{kind} [{r}] {path}: {msg}")
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı ({MANIFEST} yok: yalnız gereksinimler denetlendi)")
            if bare:
                if args.json:
                    print(json.dumps({"root": None, "errors": errors, "warnings": warns, "baseline": 0}, ensure_ascii=False, indent=2))
                return 1 if errors else 0
            if args.json:
                src = cfg.src.relative_to(project).as_posix()   # kod yolları bu köke göredir
                print(json.dumps({"root": src, "errors": errors, "warnings": warns, "baseline": getattr(check, "hidden", 0)}, ensure_ascii=False, indent=2))
            else:
                if cfg.mapped:
                    list_files(cfg)
                # tek akış (stdout): hatalar önce, sonra uyarılar; '| grep' hiçbirini kaçırmaz
                # eşlemeli yerleşimde önce mantıksal yol gerçeğe çevrilir, sonra proje kökünün öneki eklenir
                for r, path, msg in errors:
                    print(f"HATA   [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                for r, path, msg in warns:
                    print(f"uyarı  [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                base = getattr(check, "hidden", 0) if not cfg.ts else 0
                tail = f" · tabanda {base} eski hata (nightshift layout baseline --list)" if base else ""
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı{tail}")
                if args.since:
                    proc = subprocess.run(["git", "diff", "--name-only", "--relative", "--no-renames", args.since], cwd=project, capture_output=True, text=True)
                    if proc.returncode != 0:
                        raise LayoutError(f"--since {args.since}: {proc.stderr.strip()[:200]}")
                    extra = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=project, capture_output=True, text=True).stdout
                    changed = set(proc.stdout.split()) | set(extra.split())
                    mine = [e for e in errors if repo_path(cfg, cfg.show(e[1])) in changed]
                    print(f"işin payı (--since {args.since}): değişen {len(changed)} dosyada {len(mine)} hata; kalan {len(errors) - len(mine)} hata bu dosyaların dışında (önceden kalma)")
                    for r, path, msg in mine:
                        print(f"  [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                if base and errors and not cfg.ts:
                    known = {r for r, _, _ in archmap().load_baseline(cfg)}
                    dep = getattr(check, "deploy_codes", set())
                    fresh = sorted({r for r, _, _ in errors} - known - dep - {"SY", "DC"})   # tabana hiç girmeyen kodlar
                    if fresh:   # sürüm yükseltmesi yeni kural getirdiyse kullanıcı ne yapacağını bilsin
                        print(f"not: {', '.join(fresh)} tabanda hiç yok; nightshift sürümü yeni kural getirdiyse bu eski kod demektir. "
                              "Tabana almak insan kararıdır: nightshift layout baseline --accept-growth (ya da önce düzelt)")
                if any(r == "SY" for r, _, _ in errors):
                    print("not: SY tabana girmez. Düzeltmek: " + ("nightshift layout migrate ya da kopyalardan birini elle sil (insan onayıyla)"
                          if getattr(check, "sy_source", False) else "arch/system.yaml'ı düzelt (insan onayıyla; docs/arch-files.md#archsystemyaml)"))
                if any(r == "DC" for r, _, _ in errors):
                    print("not: DC (karar kimliği) tabana girmez. Düzeltmek: arch/decisions.yaml'da kimliği düzelt (insan onayıyla)")
                if dep := sorted({r for r, _, _ in errors} & getattr(check, "deploy_codes", set())):
                    print(f"not: dağıtım kuralları ({', '.join(dep)}) tabana girmez (deploy bloğu bir tercihtir). Düzeltmek: "
                          "nightshift layout deploy taşıma önerilerini ayrı bir dağıtım işinde uygula (nightshift:deployer)")
            return 1 if errors else 0
        if args.cmd == "feature":
            print("\n".join(feature_view(project, args.name)))
            return 0
        if args.cmd == "openapi":
            cfg = load(project)
            if cfg.ts:
                raise LayoutError("openapi frontend için yok; sözleşme backend schema.py sınıflarındadır")
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in list_files(cfg)}
            print(json.dumps(derive_openapi(files), ensure_ascii=False, indent=2))
            return 0
        if args.cmd in ("anchor", "flow", "verify", "plan", "impact", "api", "find", "errors", "system"):
            return code_command(project, args)
        if args.cmd == "audit":
            cfg = load(project)
            if cfg.ts:
                raise LayoutError("audit frontend için yok; nightshift layout verify kullan")
            res_check = check(project)
            am, aud = archmap(), archaudit()
            proj = am.Project(cfg, list_files(cfg))
            try:
                res = aud.audit(proj, am, archfacts(), res_check, args.target)
            except ValueError as exc:
                raise LayoutError(f"audit: {exc}") from None
            if args.write_tests:
                done, skipped = aud.write_tests(proj, res)
                for line in done:
                    print(cfg.show(f"yazıldı  {line}"))
                for line in skipped:
                    print(cfg.show(f"yazılamadı  {line}  (dal satırı bulunamadı ya da test değeri eksik değil: elle yaz)"))
                print(f"audit: {len(done)} dal testine bağlandı (kapsam: {args.target or 'bütün proje'}); git diff ile gözden geçir, sonra nightshift layout facts")
                return 0
            print("\n".join(cfg.show(x) for x in aud.render(res, args.details)))
            return 0
        if args.cmd == "baseline":
            if args.details and not args.list:
                raise LayoutError("--details yalnız --list ile")
            print("\n".join(baseline_list(project, args.details)) if args.list else baseline(project, args.accept_growth))
            return 0
        if args.cmd == "flows-migrate":
            cfg = load(project)
            try:
                moved, renamed, refs = archmap().migrate_flows(cfg)
            except ValueError as exc:
                raise LayoutError(f"flows-migrate: {exc}") from None
            if not moved:
                print("flows-migrate: eski düzende akış dosyası yok")
                return 0
            for old, new in moved:
                print(f"{old} -> {', '.join(new)}")
            if renamed:
                print(f"kimliği değişen {len(renamed)} akış (düz feature: kavram = feature adı):")
                for o, n in renamed.items():
                    print(f"  {o} -> {n}")
            for rel in refs:
                print(f"uyarı: {rel} eski kimlik geçiriyor; elle güncelle")
            print("sonra: nightshift layout facts (türetilen dosyalar yeni kimlikleri alır), nightshift layout check")
            return 0
        if args.cmd == "ownership":
            out = fill_gates(project) if args.gates else write_ownership(project) if args.write else [ownership_draft(project)[0]]
            print("\n".join(out))
            return 0
        if args.cmd == "scaffold":
            traits = tuple(t.strip() for t in (args.traits or "").split(",") if t.strip())
            for line in scaffold(project, args.layer, args.name, args.kind, args.position, args.purpose, traits):
                print(line)
            return 0
        if args.cmd == "facts":
            cfg = load(project)
            am, af = archmap(), archfacts()
            proj = am.Project(cfg, list_files(cfg))
            if work_worktree(cfg):   # iş worktree'si: yazılırsa dal kapsam dışı dosya taşır, kapanış reddeder
                stale = [rel for rel, text in af.build(proj, am).items()
                         if not (project / rel).exists() or (project / rel).read_text(encoding="utf-8") != text]
                print("facts: iş worktree'sinde türetilen dosyalar yazılmaz; kapanışta ana dalda yenilenir"
                      + (f". Değişecekler: {', '.join(stale)}" if stale else ". Değişecek dosya yok"))
                if args.run is not None:
                    print("facts --run: testler koşulmadı (doğrulanmış test sayıları ana dalda yazılır)", file=sys.stderr)
                    return 1
                return 0
            if args.run is not None:
                root = am.tests_root(cfg)
                kinds = args.run or sorted(d.name for d in root.iterdir() if d.is_dir() and any(d.rglob("test_*.py")))
                path = project / "arch/tests.yaml"
                base, verified = af.split_verified(path.read_text(encoding="utf-8")) if path.exists() else ("", "")
                rows = {line.split(":")[0].strip(): line for line in verified.splitlines()[1:] if line.startswith("  ")}
                for k in kinds:
                    rows[k] = af.run_kind(proj, am, k)
                    print(rows[k].strip())
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(af.tests_doc(proj, am, "verified:\n" + "\n".join(rows[k] for k in sorted(rows))), encoding="utf-8")
            changed = af.write(proj, am)
            print("facts: " + (", ".join(changed) + " yenilendi" if changed else "hepsi güncel"))
            return 0
        if args.cmd == "flow-diff":
            lines, changed = flow_diff(project, args.base)
            for line in lines:
                print(line)
            return 1 if changed else 0
        if args.cmd in ("packages", "review", "reviews"):
            cfg = load(project)
            am, af = archmap(), archfacts()
            proj = am.Project(cfg, list_files(cfg))
            if args.cmd == "reviews" and args.rehash:
                try:
                    n = af.rehash_reviews(proj, am, args.target)
                except ValueError as exc:
                    raise LayoutError(str(exc))
                print(f"reviews: {n} kayıt yeni özete çevrildi" if n else "reviews: çevrilecek eski kayıt yok")
                return 0
            if args.cmd == "reviews":
                try:
                    rows = af.flow_review_states(proj, am, args.target)
                except ValueError as exc:
                    raise LayoutError(str(exc))
                if not rows:
                    raise LayoutError(f"akış yok: {args.target or '(proje)'}")
                count = {}
                for _, st, _, _ in rows:
                    count[st] = count.get(st, 0) + 1
                done = count.get("doğru", 0)
                print(f"akışlar: {len(rows)} · doğru {done} · " + " · ".join(
                    f"{k} {count[k]}" for k in ("yanlış", "bilmiyorum", "bayat", "bakılmadı") if count.get(k)))
                for ident, st, at, note in rows:
                    print(f"  {st:10} {ident}" + (f"  {at}" if at else "") + (f"  {note}" if note else ""))
                return 0
            if args.cmd == "review" and proj.flow(args.package):
                from datetime import date
                if not args.state:
                    raise LayoutError("akış için --state doğru|yanlış|bilmiyorum gerekir (kullanıcının cevabı)")
                try:
                    path = af.record_review(proj, am, args.package, args.state, args.note, date.today().isoformat())
                except ValueError as exc:
                    raise LayoutError(str(exc))
                print(f"{args.package}: {args.state} ({path})")
                return 0
            if args.cmd == "review":
                from datetime import date
                if args.state or args.note:
                    raise LayoutError(f"akış yok: {args.package} (--state ve --note yalnız akış içindir)")
                try:
                    print(f"onaylandı: {af.approve(proj, am, args.package.rstrip('/'), date.today().isoformat())}")
                except ValueError as exc:
                    raise LayoutError(str(exc))
                return 0
            states = af.review_states(proj)
            done = sum(1 for _, st, _ in states if st == "onaylandı")
            print(f"paketler: {len(states)} · onaylandı {done} · kalan {len(states) - done} (okuma sırası: infra, lib, feature'lar)")
            nxt = next((pkg for pkg, st, _ in states if st != "onaylandı"), None)
            for pkg, st, at in states:
                print(f"  {'→' if pkg == nxt else ' '} {pkg:32} {st}{' ' + at if at else ''}  {af.card_path(pkg)}")
            return 0
        if args.cmd == "deploy":
            print("\n".join(deploy_report(project)))
            return 0
        if args.cmd in ("map", "resource") and load(project).ts:
            raise LayoutError(f"{args.cmd} frontend için yok; sistem haritası ve kaynak kaydı backend projesinde tutulur")
        if args.cmd == "map":
            print("\n".join(system_map(load(project))))
            return 0
        if args.cmd == "reqs":
            if args.phase and not re.fullmatch(r"P\d+", args.phase):
                raise LayoutError(f"--phase P<n> olmalı: {args.phase}")
            if args.evidence:
                ev = evidence(project, args.phase, args.package)
                print(json.dumps(ev, ensure_ascii=False, indent=1) if args.json else "\n".join(evidence_lines(ev)))
                return 0
            if args.package or args.json:
                raise LayoutError("paket ve --json yalnız --evidence ile")
            print("\n".join(reqs_summary(project, args.phase)))
            return 0
        if args.cmd == "mutate":
            r = mutate(project, args.targets, args.since, args.limit, args.minutes)
            print(json.dumps(r, ensure_ascii=False, indent=1) if args.json else "\n".join(mutate_lines(r)))
            return 0
        if args.cmd == "data-diff":
            if args.phase and not re.fullmatch(r"P\d+", args.phase):
                raise LayoutError(f"--phase P<n> olmalı: {args.phase}")
            lines, n = data_diff(project, args.phase)
            print("\n".join(lines))
            return 1 if n else 0
        if args.cmd == "resource":
            for line in resource_add(project, args.name, args.kind, args.via, args.env, args.decision, args.dry_run):
                print(line)
            return 0
        if args.cmd == "migrate":
            try:
                print("\n".join(migrate(project, args.dry_run)))
            except ValueError as exc:
                raise LayoutError(str(exc)) from None
            return 0
        if args.cmd == "deploy-init":
            edge = None if args.edge is None else [e for e in args.edge if e != "none"]
            for line in deploy_init(project, args.scenario, args.env, edge, args.monitoring, args.app, args.dry_run):
                print(line)
            return 0
        if args.cmd == "draft" and args.data:
            if args.feature or args.sync:
                raise LayoutError("--data feature ve --sync almaz: bütün modellerden tek taslak")
            print(draft_data(project), end="")
            return 0
        if args.cmd == "draft" and not args.feature:
            raise LayoutError("draft: feature adı ya da --data gerekli")
        if args.cmd == "draft" and args.sync:
            for line in sync_flow(project, args.feature):
                print(line)
            return 0
        if args.cmd == "draft":
            cfg = load(project)
            try:
                text = archmap().draft(archmap().Project(cfg, list_files(cfg)), args.feature)
            except ValueError as exc:
                raise LayoutError(f"{exc} (envanter: {', '.join(cfg.inventory.get('features', [])) or 'boş'})") from None
            print(cfg.show(text), end="")
            return 0
        if args.discover:
            if args.standard != "backend":
                raise LayoutError("--discover yalnız backend için")
            for line in discover(project, args.root):
                print(line)
            return 0
        for line in init(project, args.standard, args.profile, args.root):
            print(line)
        return 0
    except LayoutError as exc:
        print(f"nightshift layout: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
