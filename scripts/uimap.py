"""Frontend sözleşme haritası: sayfa -> şablon -> widget -> uç -> backend akışı -> hata kodu -> test.

Her veri kullanan widget bir states.yaml taşır: hangi uçları çağırdığı, ekranın hangi hâlleri
gösterdiği ve backend'in o uç için bildirdiği her hata kodunu nasıl karşıladığı. Denetim üç
kaynağı birbirine bağlar:
  niyet   states.yaml
  kod     api.ts (shared/api istemcisiyle yapılan çağrılar) ve labels.ts (kullanıcıya görünen metin)
  karşı   backend'in arch/flows/ dosyaları (arch/architecture.yaml -> api.backend)
  kanıt   widget klasöründeki *.test.ts(x) (vitest; --run ile koşulur)
Kodlar: U0 şema, U1 backend'de olmayan uç, U2 karşılanmayan/fazla hata kodu, U3 metni olmayan
kod, U4 api.ts ile sözleşme uyuşmazlığı, U5 bulunamayan test, U6 sayfa verisi, U7 sözleşmesiz widget,
U8 hata kodu testi kodu üretmiyor ya da metni denetlemiyor (sezgisel), U9 emit/useEvent ile
sözleşmenin emits/listens'i uyuşmuyor, U10 yayınlayanı olmayan olay dinleniyor (dinleyeni olmayan yayın uyarı),
U12 shared/api yanıtı `as T` ile şemasız kabul ediliyor.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

CONTRACT = "states.yaml"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
ENDPOINT = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/\S*)$")
_CALL = re.compile(r"""\b(get|post|put|patch|del)\s*(?:<[^()]*?>)?\(\s*(['"`])(.*?)\2""", re.S)
_HELPER = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "del": "DELETE"}
LOAD_STATES = ("loading", "ok", "error")


def norm_path(path: str) -> str:
    """'/v1/x/${id}', '/v1/x/{id}', '/v1/x/:id' -> '/v1/x/{}'."""
    path = re.sub(r"\$\{[^}]*\}", "{}", path.split("?")[0])
    path = re.sub(r"\{[^}]*\}", "{}", path)
    return re.sub(r":[A-Za-z_]\w*", "{}", path).rstrip("/") or "/"


def norm_ep(ep: str) -> str:
    m = ENDPOINT.match(ep.strip())
    return f"{m.group(1)} {norm_path(m.group(2))}" if m else ep.strip()


def api_calls(text: str) -> list[str]:
    """api.ts içindeki shared/api istemci çağrıları: ['GET /v1/library', ...]."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    return list(dict.fromkeys(f"{_HELPER[m.group(1)]} {norm_path(m.group(3))}" for m in _CALL.finditer(text)
                              if m.group(3).startswith("/")))


_AS_T = re.compile(r"\bas\s+T\b")
_PARSE = re.compile(r"\.parse\s*(?:<[^>]*>)?\s*\(")


def schema_cast_violations(files: dict[str, str]) -> list[tuple[str, str, str]]:
    """U12: shared/api yanıtı `as T` ile doğrulamadan kabul ediyor ve .parse yok."""
    out: list[tuple[str, str, str]] = []
    for rel, text in sorted(files.items()):
        path = rel.replace("\\", "/")
        if "shared/api/" not in path and not path.endswith("shared/api.ts"):
            continue
        if _AS_T.search(text) and not _PARSE.search(text):
            out.append(("U12", rel, "yanıt `as T` ile doğrulanmadan kabul ediliyor; zod/valibot parse veya schema.parse kullan"))
    return out


_DYNAMIC = re.compile(r"""\b(get|post|put|patch|del)\s*(?:<[^()]*?>)?\(\s*(?!['"`])(?=\S)(?!\))""")


def dynamic_calls(text: str) -> list[str]:
    """Yolu sabit olmayan istemci çağrıları: denetlenemez, bu yüzden yasak."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    return [text[m.start():text.find(")", m.end()) + 1][:60] for m in _DYNAMIC.finditer(text) if not text[:m.start()].rstrip().endswith(("function", "const", "."))]


EVENT = re.compile(r"^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$")
_EVENT_CALL = re.compile(r"""\b(emit|useEvent)\s*\(\s*(['"`])([^'"`]*)\2""")
_EVENT_DYNAMIC = re.compile(r"""\b(emit|useEvent)\s*\(\s*(?!['"`])(?=\S)(?!\))""")


def event_calls(text: str) -> tuple[set[str], set[str], list[str]]:
    """(yayınlanan, dinlenen, adı sabit olmayan çağrılar)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    emits, listens, dynamic = set(), set(), []
    for m in _EVENT_CALL.finditer(text):
        if "${" in m.group(3):
            dynamic.append(m.group(0)[:60])
        else:
            (emits if m.group(1) == "emit" else listens).add(m.group(3))
    for m in _EVENT_DYNAMIC.finditer(text):
        if not text[:m.start()].rstrip().endswith(("function", "const", ".")):
            dynamic.append(text[m.start():text.find(")", m.end()) + 1][:60])
    return emits, listens, dynamic


def test_titles(text: str) -> set[str]:
    return {m.group(2) for m in re.finditer(r"""\b(?:it|test)(?:\.\w+)?\s*\(\s*(['"`])(.*?)\1""", text)}


# ── Backend karşısı ──────────────────────────────────────────────────────────────────────────
class Backend:
    """Backend akışlarından uç -> (akış, tel hata kodları)."""

    def __init__(self, lay, path: Path):
        self.path = path
        cfg = lay.load(path)
        if cfg.ts:
            raise lay.LayoutError(f"api.backend bir backend projesi olmalı: {path}")
        am = lay.archmap()
        proj = am.Project(cfg, lay.list_files(cfg))
        self.routes: dict[str, dict] = {}
        values: dict = {}
        for f in proj.flows:
            spec = f["spec"] if isinstance(f["spec"], dict) else {}
            ep = str(spec.get("entry") or "")
            if not ENDPOINT.match(ep):
                continue
            codes = {}
            for branch, out in (spec.get("outcomes") or {}).items():
                if isinstance(out, dict) and out.get("error"):
                    name = str(out["error"])
                    codes[am.branch_values(proj.idx, f["feature"], out, values).get(name, name)] = branch
            self.routes[norm_ep(ep)] = {"flow": f["id"], "entry": ep, "codes": codes}


# ── Proje ────────────────────────────────────────────────────────────────────────────────────
class UiProject:
    def __init__(self, lay, cfg):
        self.lay, self.cfg = lay, cfg
        self.backend: Backend | None = None
        self.backend_note = ""
        ref = (cfg.manifest.get("api") or {}).get("backend")
        if ref:
            path = (cfg.project / str(ref)).resolve()
            main = lay.main_checkout(cfg) if not lay.has_manifest(path) else None   # iş worktree'si <proje>-wt/W-xxxx:
            if main is not None and lay.has_manifest((main / str(ref)).resolve()):       # göreli yol ana checkout'a göre (issue #5)
                path = (main / str(ref)).resolve()
            try:
                self.backend = Backend(lay, path)
            except lay.LayoutError as exc:
                self.backend_note = f"backend okunamadı ({ref}): {exc}"
        else:
            self.backend_note = "api.backend yok: uçlar ve hata kodları backend'e karşı denetlenmez"
        self.widgets = sorted(d.name for d in (cfg.src / "widgets").iterdir() if d.is_dir()) if (cfg.src / "widgets").is_dir() else []
        self.templates = sorted(d.name for d in (cfg.src / "templates").iterdir() if d.is_dir()) if (cfg.src / "templates").is_dir() else []
        self.pages = sorted(d.name for d in (cfg.src / "pages").iterdir() if d.is_dir()) if (cfg.src / "pages").is_dir() else []

    # ── okuma
    def wdir(self, w: str) -> Path:
        return self.cfg.src / "widgets" / w

    def read(self, w: str, name: str) -> str | None:
        p = self.wdir(w) / name
        return p.read_text(encoding="utf-8") if p.exists() else None

    def contract(self, w: str) -> tuple[dict | None, list[str]]:
        text = self.read(w, CONTRACT)
        if text is None:
            return None, []
        try:
            data = self.cfg.parse_yaml(text) or {}
        except ValueError as exc:
            return None, [f"okunamadı: {exc}"]
        return (data, []) if isinstance(data, dict) else (None, ["calls/states eşlemesi olmalı"])

    def tests(self, w: str) -> dict[str, set[str]]:
        """test dosyası (src-göreli) -> başlıklar."""
        out = {}
        for p in sorted(self.wdir(w).rglob("*.test.ts*")):
            out[p.relative_to(self.cfg.src).as_posix()] = test_titles(p.read_text(encoding="utf-8"))
        return out

    def template_slots(self, t: str) -> list[str] | None:
        p = self.cfg.src / "templates" / t / "meta.ts"
        if not p.exists():
            return None
        m = re.search(r"slots\s*:\s*\[([^\]]*)\]", p.read_text(encoding="utf-8"))
        return re.findall(r"['\"]([^'\"]+)['\"]", m.group(1)) if m else []

    def page(self, pg: str) -> dict | None:
        p = self.cfg.src / "pages" / pg / "page.ts"
        if not p.exists():
            return None
        text = p.read_text(encoding="utf-8")
        route = re.search(r"route\s*:\s*['\"]([^'\"]+)", text)
        tpl = re.search(r"template\s*:\s*['\"]([^'\"]+)", text)
        slots = {}
        body = re.search(r"slots\s*:\s*\{(.*)\}\s*,?\s*(?:title\s*:|\}\s*\)\s*$)", text, re.S)
        for m in re.finditer(r"([A-Za-z_][\w-]*)\s*:\s*\[(.*?)\]", body.group(1) if body else "", re.S):
            slots[m.group(1)] = re.findall(r"widget\s*:\s*['\"]([^'\"]+)", m.group(2))
        return {"route": route.group(1) if route else None, "template": tpl.group(1) if tpl else None, "slots": slots}

    # ── sözleşme denetimi
    def schema(self, w: str, data: dict) -> list[str]:
        out = []
        known = {"calls", "states", "emits", "listens"}
        if set(data) - known:
            out.append(f"bilinmeyen alan: {', '.join(sorted(set(data) - known))} ({', '.join(sorted(known))})")
        for key in ("emits", "listens"):
            ev = data.get(key) or {}
            if not isinstance(ev, dict):
                out.append(f"{key} 'olay: {{test}}' eşlemesi olmalı")
                continue
            for name, e in ev.items():
                if not EVENT.match(str(name)):
                    out.append(f"{key}.{name}: olay adı '<alan>.<olay>' olmalı (ör. library.changed)")
                if not isinstance(e, dict) or not e.get("test"):
                    out.append(f"{key}.{name}: test zorunlu")
        calls, states = data.get("calls") or {}, data.get("states") or {}
        if not isinstance(calls, dict) or not isinstance(states, dict):
            return out + ["calls ve states eşleme olmalı"]
        for name, c in calls.items():
            if not isinstance(c, dict) or not ENDPOINT.match(str(c.get("endpoint", ""))):
                out.append(f"calls.{name}: endpoint 'METHOD /yol' olmalı")
                continue
            for code, e in (c.get("errors") or {}).items():
                if not isinstance(e, dict) or not e.get("test"):
                    out.append(f"calls.{name}.errors.{code}: test zorunlu")
        for name, s in states.items():
            if not isinstance(s, dict) or not s.get("test"):
                out.append(f"states.{name}: test zorunlu")
        if "ok" not in states:
            out.append("states.ok zorunlu")
        if any(str((c or {}).get("endpoint", "")).startswith("GET ") for c in calls.values() if isinstance(c, dict)):
            missing = [s for s in LOAD_STATES if s not in states]
            if missing:
                out.append(f"veri yükleyen widget şu hâlleri göstermeli: {', '.join(missing)}")
        if "TODO" in json.dumps(data, ensure_ascii=False):
            out.append("TODO kalmış")
        return out

    def rows(self, w: str) -> list[tuple[str, str, bool | None, str]]:
        """(kural, etiket, ok, ayrıntı): sözleşmenin her maddesi. ok None = denetlenemedi."""
        rows: list[tuple[str, str, bool | None, str]] = []
        data, errs = self.contract(w)
        api = self.read(w, "api.ts")
        if data is None:
            if errs:
                return [("U0", "şema", False, e) for e in errs]
            if api is not None and api_calls(api):
                return [("U7", "sözleşme", False, f"api.ts uç çağırıyor ama {CONTRACT} yok")]
            em, li, dyn = event_calls(self.code_text(w))
            if em or li or dyn:
                return [("U7", "sözleşme", False, f"widget olay kullanıyor ama {CONTRACT} yok")]
            return []
        for e in self.schema(w, data):
            rows.append(("U0", "şema", False, e))
        calls = {n: c for n, c in (data.get("calls") or {}).items() if isinstance(c, dict) and ENDPOINT.match(str(c.get("endpoint", "")))}
        labels = self.read(w, "labels.ts") or ""
        tests = self.tests(w)
        declared = {norm_ep(c["endpoint"]): n for n, c in calls.items()}
        used = api_calls(api or "")
        for call in dynamic_calls(api or ""):
            rows.append(("U4", "api.ts", False, f"yol sabit değil: {call} — yolu dize/şablon olarak yaz ki sözleşmeyle karşılaştırılabilsin"))
        for ep in used:
            if ep not in declared:
                rows.append(("U4", "api.ts", False, f"{ep} çağrılıyor ama {CONTRACT} calls'ta yok (gizli bağımlılık)"))
        for ep, n in declared.items():
            rows.append(("U4", f"çağrı {n}", ep in used, f"{ep} {'api.ts’te' if ep in used else 'api.ts’te çağrılmıyor'}"))
        for n, c in calls.items():
            ep = norm_ep(c["endpoint"])
            have = {str(k): v for k, v in (c.get("errors") or {}).items()}
            if self.backend is None:
                rows.append(("U1", f"uç {n}", None, self.backend_note))
            else:
                route = self.backend.routes.get(ep)
                if route is None:
                    rows.append(("U1", f"uç {n}", False, f"{c['endpoint']}: backend'de bu girişli akış yok"))
                else:
                    rows.append(("U1", f"uç {n}", True, f"{c['endpoint']} → {route['flow']}"))
                    for code in sorted(set(route["codes"]) - set(have)):
                        rows.append(("U2", f"{n}:{code}", False,
                                     f"backend {route['flow']} bu kodu döndürebilir ({route['codes'][code]}); karşıla: errors.{code} {{label, test}}"))
                    for code in sorted(set(have) - set(route["codes"])):
                        rows.append(("U2", f"{n}:{code}", False, f"backend {route['flow']} bu kodu bildirmiyor (bayat ya da yanlış kod)"))
            for code, e in have.items():
                if not isinstance(e, dict):
                    continue
                label = str(e.get("label") or code)
                ok = re.search(rf"(?m)(^|[\s{{,])['\"]?{re.escape(label)}['\"]?\s*:", labels) is not None
                rows.append(("U3", f"{n}:{code}", ok, f"metin labels.ts → {label}" + ("" if ok else " yok")))
                row = self._test_row(f"{n}:{code}", str(e.get("test", "")), tests)
                rows.append(row)
                if row[2]:
                    rows.append(self._exercise_row(w, f"{n}:{code}", row[3].split(" › ")[0], str(e["test"]), code, label, labels))
        for s, spec in (data.get("states") or {}).items():
            if isinstance(spec, dict):
                rows.append(self._test_row(f"hâl {s}", str(spec.get("test", "")), tests))
        rows += self._event_rows(w, data, tests)
        return rows

    def code_text(self, w: str) -> str:
        return "\n".join(p.read_text(encoding="utf-8") for p in sorted(self.wdir(w).rglob("*.ts*"))
                         if not re.search(r"\.test\.tsx?$", p.name))

    def declared_events(self, w: str) -> tuple[set[str], set[str]]:
        data, _ = self.contract(w)
        data = data or {}
        get = lambda k: {str(n) for n in (data.get(k) or {})} if isinstance(data.get(k) or {}, dict) else set()
        return get("emits"), get("listens")

    def _event_rows(self, w: str, data: dict, tests: dict[str, set[str]]):
        rows = []
        emits, listens, dynamic = event_calls(self.code_text(w))
        for call in dynamic:
            rows.append(("U9", "olay", False, f"olay adı sabit değil: {call} — adı dize olarak yaz"))
        for key, used, verb in (("emits", emits, "emit"), ("listens", listens, "useEvent")):
            spec = data.get(key) or {}
            spec = spec if isinstance(spec, dict) else {}
            for name in sorted(used - set(spec)):
                rows.append(("U9", f"{key} {name}", False, f"kod {verb}('{name}') çağırıyor ama states.yaml {key}'te yok"))
            for name, e in spec.items():
                ok = str(name) in used
                rows.append(("U9", f"{key} {name}", ok, f"{verb}('{name}') " + ("kodda" if ok else "kodda yok")))
                if not isinstance(e, dict):
                    continue
                row = self._test_row(f"{key} {name}", str(e.get("test", "")), tests)
                rows.append(row)
                if row[2]:
                    body = self._test_body(row[3].split(" › ")[0], str(e["test"]))
                    seen = str(name) in body
                    rows.append(("U8", f"{key} {name}", seen, "test olayı adıyla sınıyor" if seen
                                 else f"test '{name}' olayını ne yayınlıyor ne bekliyor (emit/useEvent ya da dinleyici)"))
        others = [o for o in self.widgets if o != w]
        for name in sorted(set((data.get("listens") or {}) if isinstance(data.get("listens"), dict) else {})):
            src = [o for o in others if str(name) in self.declared_events(o)[0]]
            rows.append(("U10", f"listens {name}", bool(src),
                         f"yayınlayan: {', '.join(src)}" if src else "hiçbir widget bu olayı yayınlamıyor (ölü dinleme)"))
        return rows

    def _test_body(self, rel: str, title: str) -> str:
        text = (self.cfg.src / rel).read_text(encoding="utf-8")
        m = re.search(rf"""\b(?:it|test)(?:\.\w+)?\s*\(\s*(['"`]){re.escape(title)}\1""", text)
        body = text[m.end():] if m else ""
        nxt = re.search(r"""\n\s*(?:it|test)(?:\.\w+)?\s*\(\s*['"`]""", body)
        return body[: nxt.start()] if nxt else body

    def warnings(self) -> list[tuple[str, str, str]]:
        out = []
        for w in self.widgets:
            for name in sorted(self.declared_events(w)[0]):
                if not any(name in self.declared_events(o)[1] for o in self.widgets if o != w):
                    out.append(("U10", f"widgets/{w}/{CONTRACT}", f"emits {name}: dinleyen widget yok (uyarı)"))
        return out

    def _test_row(self, label: str, title: str, tests: dict[str, set[str]]):
        where = [f for f, titles in tests.items() if title in titles]
        if not title or title == "TODO":
            return ("U5", label, False, "test yazılmamış")
        if not where:
            return ("U5", label, False, f"test bulunamadı: '{title}' (widget klasöründe *.test.tsx)")
        return ("U5", label, True, f"{where[0]} › {title}")

    def _exercise_row(self, w: str, label: str, rel: str, title: str, code: str, key: str, labels: str):
        """Sezgisel: kod dalının testi kodu üretmeli (sahte yanıtta geçmeli) ve kullanıcıya görünen metni denetlemeli."""
        body = self._test_body(rel, title)
        val = re.search(rf"""(?m)(?:^|[\s{{,])['"]?{re.escape(key)}['"]?\s*:\s*(['"`])(.*?)\1""", labels)
        text_val = val.group(2) if val else ""
        stim = code in body
        seen = (bool(text_val) and text_val[:12] in body) or re.search(rf"""labels(?:\.{re.escape(key)}\b|\[['"]{re.escape(key)}['"]\])""", body) is not None
        if stim and seen:
            return ("U8", label, True, "test kodu üretiyor ve metni denetliyor")
        why = [] if stim else [f"sahte yanıtta '{code}' yok (dal tetiklenmiyor)"]
        why += [] if seen else [f"metin ('{text_val[:24]}…' ya da labels.{key}) denetlenmiyor"]
        return ("U8", label, False, "test dalı kanıtlamıyor: " + "; ".join(why))

    def page_rows(self, pg: str) -> list[tuple[str, str, str]]:
        info = self.page(pg)
        rel = f"pages/{pg}/page.ts"
        if info is None:
            return []
        out = []
        if not info["template"] or info["template"] not in self.templates:
            out.append(("U6", rel, f"şablon yok: {info['template']}"))
        else:
            slots = self.template_slots(info["template"]) or []
            for s in info["slots"]:
                if s not in slots:
                    out.append(("U6", rel, f"'{info['template']}' şablonunda slot yok: {s} (olanlar: {', '.join(slots)})"))
        for s, ws in info["slots"].items():
            for w in ws:
                if w not in self.widgets:
                    out.append(("U6", rel, f"widget yok: {w} (slot {s})"))
        return out

    def violations(self) -> list[tuple[str, str, str]]:
        """check için: sözleşmenin statik hataları (testlerin varlığı dahil)."""
        out = []
        for w in self.widgets:
            for rule, label, ok, detail in self.rows(w):
                if ok is False:
                    out.append((rule, f"widgets/{w}/{CONTRACT}", f"{label}: {detail}"))
        for pg in self.pages:
            out += self.page_rows(pg)
        return out

    # ── test koşusu
    def run_tests(self, files: list[str]) -> tuple[dict[tuple[str, str], bool], str]:
        cmd = str((self.cfg.manifest.get("tests") or {}).get("run") or "")
        if not cmd:
            return {}, "tests.run yok (architecture.yaml)"
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            paths = " ".join(shlex.quote(str((self.cfg.src / f).relative_to(self.cfg.project))) for f in files)
            line = cmd.replace("{ids}", paths).replace("{report}", shlex.quote(str(report)))
            proc = subprocess.run(line, shell=True, cwd=self.cfg.project, capture_output=True, text=True, timeout=600)
            if not report.exists():
                return {}, f"test raporu çıkmadı (çıkış {proc.returncode}): {(proc.stderr or proc.stdout)[-400:]}"
            data = json.loads(report.read_text(encoding="utf-8"))
        out = {}
        for tr in data.get("testResults") or []:
            name = Path(tr.get("name", "")).resolve()
            try:
                rel = name.relative_to(self.cfg.src.resolve()).as_posix()
            except ValueError:
                continue
            for a in tr.get("assertionResults") or []:
                key = (rel, a.get("title", ""))
                out[key] = out.get(key, True) and a.get("status") == "passed"
        return out, ""

    def evaluate(self, widgets: list[str], run: bool) -> list[dict]:
        results = {}
        note = ""
        if run:
            files = sorted({f for w in widgets for f in self.tests(w)})
            if files:
                results, note = self.run_tests(files)
        report = []
        for w in widgets:
            rows = []
            for rule, label, ok, detail in self.rows(w):
                if rule == "U5" and ok and run:
                    f, _, title = detail.partition(" › ")
                    got = results.get((f, title))
                    ok = got if got is not None else (None if note else False)
                    detail += " — geçti" if got else (" — KALDI" if got is False else (f" — {note}" if note else " — koşmadı (rapor yok)"))
                rows.append({"check": label, "rule": rule, "ok": ok, "detail": detail})
            report.append({"widget": w, "ok": not any(r["ok"] is False for r in rows), "rows": rows})
        return report

    # ── çapa
    def anchor(self) -> list[str]:
        out = [f"frontend {self.cfg.project.name} (kök {self.cfg.manifest['root']})"]
        if self.backend:
            out.append(f"backend: {self.backend.path} ({len(self.backend.routes)} HTTP akışı)")
        elif self.backend_note:
            out.append(f"not: {self.backend_note}")
        out.append("sayfalar:")
        for pg in self.pages:
            info = self.page(pg) or {}
            out.append(f"  {info.get('route')}  ({pg}) şablon {info.get('template')}")
            for s, ws in (info.get("slots") or {}).items():
                out.append(f"    {s}: {', '.join(ws) or '-'}")
        out.append("widget'lar:")
        for w in self.widgets:
            data, _ = self.contract(w)
            if not data:
                out.append(f"  {w}: (sözleşme yok — veri kullanmıyor)")
                continue
            out.append(f"  {w}: hâller {', '.join((data.get('states') or {}).keys())}")
            em, li = self.declared_events(w)
            if em or li:
                out.append(f"    olaylar: yayınlar {', '.join(sorted(em)) or '-'} · dinler {', '.join(sorted(li)) or '-'}")
            for n, c in (data.get("calls") or {}).items():
                if not isinstance(c, dict):
                    continue
                route = self.backend.routes.get(norm_ep(str(c.get("endpoint", "")))) if self.backend else None
                tail = f" → {route['flow']} [{', '.join(route['codes']) or 'hata kodu yok'}]" if route else ""
                out.append(f"    {n}: {c.get('endpoint')}{tail}")
        out.append(f"şablonlar: {', '.join(self.templates) or '-'}")
        if self.backend:
            used = {norm_ep(str(c.get("endpoint", ""))) for w in self.widgets for c in ((self.contract(w)[0] or {}).get("calls") or {}).values()
                    if isinstance(c, dict)}
            out.append("backend uçları (states.yaml calls.*.endpoint ve errors buradan):")
            for ep, r in sorted(self.backend.routes.items()):
                mark = "  " if ep in used else "· "
                out.append(f"  {mark}{r['entry']}  {r['flow']}  hata kodları: {', '.join(sorted(r['codes'])) or '-'}")
            out.append("  (· = hiçbir widget kullanmıyor)")
        return out


def contract_changes(cfg, base: str, git) -> list[str]:
    """nightshift close: widget sözleşmesi değiştiyse ya da test dosyası silindiyse insan onayı."""
    names = git(["diff", "--name-status", "--no-renames", base, "HEAD", "--", str(cfg.manifest["root"])])
    out = []
    for line in names.splitlines():
        status, _, path = line.partition("\t")
        if path.endswith("/" + CONTRACT):
            out.append(f"widget sözleşmesi değişti: {path}")
        elif status == "D" and re.search(r"\.test\.tsx?$", path):
            out.append(f"test silindi: {path}")
    return out
