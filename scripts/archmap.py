"""nightshift layout'un kod zekâsı (yalnız Python backend): çapa, akış denetimi, plan, etki, taban listesi.

Elle tutulan: arch/architecture.yaml (owns, tests) ve arch/flows/<feature>/<kavram>.yaml. Geri kalan her şey koddan üretilir.
Yalnız stdlib. layout.py bu modülü yükler; doğrudan çalıştırılmaz.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path

METHODS = ("get", "post", "put", "patch", "delete")
DATA_DIRS = ("repos", "models", "collections")
ENTRY = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/\S*)$|^cli \S+( \S+)*$|^(job|schedule|ws|tool|event) \S+$|^webhook \S+ \S+$|^call$")
USES = re.compile(r"^(infra|lib|features)/([a-z][a-z0-9_]*)(?::([a-z][a-z0-9_]*))?$")
CONTRACT_REF = re.compile(r"(?:#|//)\s*contract:\s*([A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*)+)")
BASELINE = "arch/baseline.json"
FLOWS_DIR = "arch/flows"      # akışlar: <proje>/arch/flows/<feature>/<kavram yolu>.yaml; kimlik = yol + anahtar
FLOW_FILE_CAP = 12            # bir akış dosyasında bundan çok akış: kavramı böl (uyarı)
INTENT = {"problem", "who", "success", "out_of_scope"}   # akışın isteğe bağlı niyet başlığı


def _mapped(cfg) -> bool:
    return bool(getattr(cfg, "mapped", False))


def _module(cfg, path: str) -> str:
    return cfg.view.module(path) if _mapped(cfg) else path


def _real(cfg, rel: str) -> str:
    return cfg.real(rel) if hasattr(cfg, "real") else rel


def first_line(text: str | None) -> str:
    for line in (text or "").strip().splitlines():
        if line.strip():
            line = line.strip()
            return line if len(line) <= 110 else line[:107] + "..."
    return ""



_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_archmap_{name}", str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        _SUBS[name] = mod
    return _SUBS[name]


def _take(name: str, *attrs: str) -> None:
    mod = _sub(name)
    g = globals()
    for attr in attrs:
        g[attr] = getattr(mod, attr)


_take("testrun", "ENV_DOWN", "SECTION", "ASSERTED", "_env_line", "env_down", "ENDPOINT", "SOURCE_EXT",
      "KNOWN_PORTS", "endpoints", "run_tests", "BROKEN", "run_broken", "_q")
_take("graph", "_doc_lines", "code_line_set", "code_lines", "_span", "_sccs", "_cycle_path", "_type_only",
      "_internal_edges", "service_cycles")
_take("flowload", "SEGMENT", "flow_file_parts", "flow_file_of", "load_flows", "flow_file_warnings")
_take("flowmigrate", "_TOP_KEY", "_OLD_ID_END", "_split_old_flows", "migrate_flows")
_take("baseline", "baseline_key", "load_baseline", "write_baseline")
_take("apischema", "_TYPING_LOWER", "_type_members", "_field_call", "_has_default", "_wire_name",
      "_schema_fields", "published", "schema_breaks")
_take("claims", "CLAIM_CALLS", "CONDITIONAL_SKIPS", "_call_name", "_skips", "_claim_helpers", "_claims",
      "_test_claims", "test_changes", "_test_bodies")

# ── İndeks: modüller, importlar, tanımlar ─────────────────────────────────────────────────────
class Module:
    def __init__(self, rel: str, tree: ast.Module, text: str):
        self.rel, self.tree, self.text = rel, tree, text
        self.path = rel[:-12] if rel.endswith("/__init__.py") else rel[:-3]  # x/y (paket ya da modül)
        self.is_pkg = rel.endswith("/__init__.py")
        self.doc = first_line(ast.get_docstring(tree))
        self.imports: dict[str, tuple[str, str | None]] = {}  # yerel ad -> (modül yolu, sembol)
        self.classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        self.funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.all: list[str] | None = None
        for n in tree.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets) and isinstance(n.value, (ast.List, ast.Tuple)):
                    self.all = [e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]


class Index:
    def __init__(self, cfg, reader=None):
        self.cfg = cfg
        self.read = reader or (lambda rel: (cfg.src / _real(cfg, rel)).read_text(encoding="utf-8", errors="replace"))
        self.mods: dict[str, Module] = {}
        self.by_path: dict[str, Module] = {}
        self.errors: list[tuple[str, str]] = []

    def load(self, rels: list[str]) -> "Index":
        for rel in rels:
            if not rel.endswith(".py"):
                continue
            try:
                text = self.read(rel)
                mod = Module(rel, ast.parse(text), text)
            except (SyntaxError, OSError, ValueError) as exc:
                self.errors.append((rel, str(exc)))
                continue
            self.mods[rel] = mod
            self.by_path[mod.path] = mod
        for mod in self.mods.values():
            self._imports(mod)
        return self

    def _imports(self, mod: Module) -> None:
        pkg = self.cfg.pkgname
        real = _real(self.cfg, mod.rel)  # göreli import gerçek konuma göredir
        real_path = real[:-12] if real.endswith("/__init__.py") else real[:-3]
        base_parts = real_path.split("/") if mod.is_pkg else real_path.split("/")[:-1]
        for n in ast.walk(mod.tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    parts = a.name.split(".")
                    if parts[0] == pkg:
                        mod.imports[a.asname or parts[0]] = (_module(self.cfg, "/".join(parts[1:])), None)
            elif isinstance(n, ast.ImportFrom):
                if n.level:
                    base = base_parts[: len(base_parts) - (n.level - 1)] if n.level > 1 else base_parts
                    target = "/".join(base + (n.module.split(".") if n.module else []))
                elif n.module and n.module.split(".")[0] == pkg:
                    target = "/".join(n.module.split(".")[1:])
                else:
                    continue
                target = _module(self.cfg, target)
                for a in n.names:
                    if a.name != "*":
                        mod.imports[a.asname or a.name] = (target, a.name)

    def resolve(self, path: str, name: str | None, depth: int = 0) -> tuple[str, str | None]:
        """(modül, sembol) -> sembolün tanımlandığı (modül, sembol); paket __init__ yeniden dışa aktarımlarını izler."""
        if name is None or depth > 6:
            return path, name
        sub = f"{path}/{name}" if path else name
        sub = _module(self.cfg, sub)
        if sub in self.by_path:
            return sub, None
        mod = self.by_path.get(path)
        if mod is None:
            return path, name
        if name in mod.classes or name in mod.funcs:
            return path, name
        if name in mod.imports:
            tpath, tname = mod.imports[name]
            return self.resolve(tpath, tname, depth + 1)
        return path, name

    def lookup(self, mod: Module, name: str) -> tuple[str, str | None] | None:
        if name in mod.classes or name in mod.funcs:
            return mod.path, name
        if name in mod.imports:
            return self.resolve(*mod.imports[name])
        return None

    def definition(self, path: str, name: str | None):
        mod = self.by_path.get(path)
        if mod is None or name is None:
            return None, None
        return mod, mod.classes.get(name) or mod.funcs.get(name)


_LM = None


def libmap():
    """lib analizi (scripts/libmap.py): kart ve çapa check ile aynı sonucu kullanır."""
    global _LM
    if _LM is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("nightshift_libmap_" + __name__, Path(__file__).with_name("libmap.py"))
        _LM = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_LM)
    return _LM


def dep_key(path: str) -> str | None:
    parts = path.split("/")
    if len(parts) < 2 or parts[0] not in ("infra", "lib", "features"):
        return None
    key = f"{parts[0]}/{parts[1]}"
    if parts[0] == "infra" and len(parts) >= 4 and parts[2] in DATA_DIRS:
        key += f":{parts[3]}"
    return key


def pkg_key(path: str) -> str | None:
    parts = path.split("/")
    if len(parts) >= 2 and parts[0] in ("infra", "lib", "features", "interface"):
        return f"{parts[0]}/{parts[1]}"
    return None





class Project:
    """Bir projenin kod ve akış bilgisi; komutlar bunu kullanır."""

    def __init__(self, cfg, rels: list[str]):
        self.cfg = cfg
        self.rels = rels
        self.idx = Index(cfg).load(rels)
        self.flows, self.flow_errors = load_flows(cfg.project, cfg.parse_yaml)
        self._routes = None
        self._tests = None
        self.env_note = ""  # verify --run: ortam hazır değilse ilk hata satırı
        self.env_hosts: list[str] = []  # verify --run: bağlanılamayan adresler
        self.run_note = ""  # verify --run: test komutu hiç test koşamadıysa (import, yorumlayıcı) ilk hata satırı

    @property
    def routes(self):
        if self._routes is None:
            self._routes = routes(self.idx, self.cfg.units)
        return self._routes

    @property
    def tests(self):
        if self._tests is None:
            self._tests = test_index(self.cfg)
        return self._tests

    def branch_test(self, flow: dict, oc) -> tuple[str, list, str | None]:
        """Dalın testi: (ad, bulunan dosyalar en yakından, boşluk metni ya da None)."""
        test = str(oc.get("test") or "") if isinstance(oc, dict) else ""
        hits = self.test_hits(flow, test) if test and test not in ("eksik", "TODO") else []
        return test, hits, None if hits else "testi yazılmamış" if test in ("", "eksik", "TODO") else f"{test} yok"

    def test_hits(self, flow: dict, name: str) -> list[tuple[str, str | None, int]]:
        """Akışın dalındaki test adının dosyaları, en yakından: servisin alt paketinin test klasörü, feature'ın test ağacı,
        feature'ı import eden test, sonra geri kalan. Aynı adlı test başka feature'da da olabilir (test_service.py:test_create);
        dönen liste en iyi sıradaki eşleri taşır: birden çoksa (ör. unit/ ve integration/ aynalarında aynı ad) hepsi koşulur.
        Canlı ortam gruplarındaki (smoke, load, ...) aynı adlı test, başka yoksa sayılır."""
        hits = self.tests.get(name) or []
        live = [h for h in hits if set(str(h[0]).split("/")[:-1]) & LIVE_GROUPS]   # smoke, load...: dal testi değil
        hits = [h for h in hits if h not in live] or live
        if len(hits) < 2:
            return list(hits)
        pkg = "/" + "/".join(["features", flow["feature"], *flow_code_concept(flow)]) + "/"
        feat = f"/features/{flow['feature']}/"

        def rank(h) -> int:
            path = "/" + h[0]
            if pkg in path and "/" not in path.split(pkg, 1)[1]:
                return 0
            if feat in path:
                return 1
            return 2 if _tests_feature(self, h[0], flow["feature"]) else 3
        best = min(rank(h) for h in hits)
        return [h for h in hits if rank(h) == best]

    def test_hit(self, flow: dict, name: str):
        hits = self.test_hits(flow, name)
        return hits[0] if hits else None

    def contract_rule_ids(self, feature: str) -> list[str]:
        """Akışın feature'ından ulaşılabilen modüllerdeki `# contract: <ad>.<kural>` kimlikleri."""
        seen: set[str] = set()
        found: list[str] = []
        stack = [m for m in self.idx.mods.values()
                 if m.path == f"features/{feature}" or m.path.startswith(f"features/{feature}/")]
        while stack:
            mod = stack.pop()
            if mod.path in seen:
                continue
            seen.add(mod.path)
            found += CONTRACT_REF.findall(mod.text)
            for tpath, tname in mod.imports.values():
                path, _ = self.idx.resolve(tpath, tname)
                other = self.idx.by_path.get(path)
                if other is not None and other.path not in seen:
                    stack.append(other)
        return list(dict.fromkeys(found))

    def test_sources(self) -> str:
        if getattr(self, "_test_blob", None) is None:
            root = tests_root(self.cfg)
            parts = []
            if root.is_dir():
                for path in sorted(root.rglob("test_*.py")):
                    if "__pycache__" in path.parts:
                        continue
                    parts.append(path.read_text(encoding="utf-8", errors="replace"))
            self._test_blob = "\n".join(parts)
        return self._test_blob

    def flow(self, ident: str) -> dict | None:
        return next((f for f in self.flows if f["id"] == ident), None)

    def select(self, target: str | None) -> list[dict]:
        if not target:
            return self.flows
        target = target.removeprefix("features/")
        return [f for f in self.flows if f["id"] == target or f["id"].startswith(target + ".")]

    def derive(self, flow: dict) -> dict:
        spec = flow["spec"] if isinstance(flow["spec"], dict) else {}
        mod, cls, fn = find_method(self.idx, flow["feature"], str(spec.get("service", "")), flow_code_concept(flow))
        res = {"service": None, "deps": [], "codes": [], "via": []}
        if fn is not None:
            ol = Outline(self.idx, flow["feature"])
            ol.walk_function(mod, fn, cls)
            res = {"service": f"{mod.rel}:{fn.lineno}", "deps": ol.deps, "codes": ol.codes, "via": ol.via}
        return res

    def evaluate(self, flow: dict, run: str | None = None) -> list[tuple[str, bool | None, str]]:
        """Akışın kontrol listesi: (etiket, durum, ayrıntı). durum None: doğrulanamadı."""
        rows: list[tuple[str, bool | None, str]] = []
        problems = schema_problems(self.cfg, flow)
        rows.append(("şema", not problems, "; ".join(problems) or "geçerli"))
        if problems:
            return rows
        spec = flow["spec"]
        entry = spec["entry"]
        kind = str(entry).partition(" ")[0].lower()
        outcomes = spec.get("outcomes") or {}
        if kind in {"post", "put", "patch", "delete", "job", "schedule"}:
            if not any(isinstance(oc, dict) and oc.get("error") for oc in outcomes.values()):
                rows.append(("F9", False, "yazan girişte (POST/PUT/PATCH/DELETE/job/schedule) en az bir error dalı zorunlu"))
        meth = spec["service"].split(".")[1]
        rows.append(("giriş", *self.entry_status(flow)))
        d = self.derive(flow)
        if d["service"] is None:
            rows.append(("servis", False, f"{spec['service']} yok"))
        else:
            rows.append(("servis", True, f"{spec['service']}  {d['service']}"))
            declared = list(dict.fromkeys(s["uses"] for s in spec["steps"] if s.get("uses")))
            missing = [u for u in declared if not present(u, d["deps"])]
            hidden = [x for x in d["deps"] if not covered(x, declared)]
            rows.append(("adımlar", not missing and not hidden,
                         f"{len(declared) - len(missing)}/{len(declared)} kodda" +
                         (f"; kodda yok: {', '.join(missing)} (adım silinmiş ya da bağımlılık tipsiz: kurucu parametresine tip yaz)"
                          if missing else "") +
                         (f"; gizli bağımlılık: {', '.join(hidden)}" if hidden else "")))
        if d["service"] is not None and any("call" in s or "check" in s for s in spec["steps"]):
            rows.append(("sıra", *self.order_status(flow)))
        errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
        at_entry = entry_errors(spec)
        served = served_errors(spec)
        known = error_codes(self.idx, flow["feature"])
        anywhere = set(_code_values(self.idx, flow["feature"], anywhere=True)) if at_entry else set()
        via = d.get("via") or []
        unknown = [e for e in errors if known is not None and e not in known and e not in via and not (e in at_entry and e in anywhere)]
        if unknown:
            hint = " (from: entry kodu akışın feature'ında, core'da ya da tek bir feature'da olmalı)" if set(unknown) & at_entry else ""
            rows.append(("hata kodları", False, f"ErrorCode listesinde yok: {', '.join(unknown)}{hint}"))
        if d["service"] is not None:
            undeclared = [c for c in d["codes"] if c not in errors]
            unraised = [e for e in served if e not in d["codes"] and e not in via]   # çağrılan feature'dan geçen dal da atılmıştır; from: entry dalını giriş atar
            rows.append(("dallar", not undeclared and not unraised,
                          "her hata dalı kodda" if not undeclared and not unraised else
                          "; ".join(x for x in (f"kodda atılıyor, niyette yok: {', '.join(undeclared)}" if undeclared else "",
                                                f"niyette var, kodda atılmıyor: {', '.join(unraised)}" if unraised else "") if x)))
        ids = {str(oc["test"]): [node_id(h, str(oc["test"])) for h in self.test_hits(flow, str(oc["test"]))]
               for oc in spec["outcomes"].values() if self.tests.get(str(oc["test"]))}
        results: dict[str, bool | None] = {}
        broken: dict[str, str] = {}
        if run and ids:  # önce hepsi tek çağrıda; kalırsa hangisi olduğunu bulmak için tek tek
            if run_tests(self.cfg, run, sorted({n for v in ids.values() for n in v}))[0]:
                results = {k: True for k in ids}
            else:
                for k, v in ids.items():
                    results[k], note = run_tests(self.cfg, run, v)
                    if note.startswith("komut: "):   # test hiç koşmadı: ortam değil komut ya da import sorunu
                        self.run_note = self.run_note or note[len("komut: "):]
                        broken[k] = note[len("komut: "):]
                        continue
                    self.env_note = self.env_note or note.partition("\n")[0][:200]
                    self.env_hosts += [h for h in endpoints(note) if h not in self.env_hosts]
        for name, oc in spec["outcomes"].items():
            test, hits, gap = self.branch_test(flow, oc)
            if gap:
                rows.append((f"dal {name}", False, gap))
                continue
            loc = f"{hits[0][0]}:{hits[0][2]}" + (f" (+{len(hits) - 1} aynı adlı; hepsi koşulur)" if len(hits) > 1 else "")
            if run:
                ok = results[test]
                said = "geçti" if ok else "kaldı" if ok is False else \
                    f"koşulamadı: {broken[test]}" if test in broken else "koşulamadı: ortam hazır değil"
                rows.append((f"dal {name}", ok, f"{test}  {loc}  {said}"))
            else:
                rows.append((f"dal {name}", True, f"{test}  {loc}"))
        ids = self.contract_rule_ids(flow["feature"])
        if ids:
            blob = self.test_sources()
            missing = [i for i in ids if i not in blob]
            rows.append(("sözleşme", not missing, "test yok: " + ", ".join(missing) if missing else ", ".join(ids)))
        return rows

    def order_status(self, flow: dict) -> tuple[bool, str]:
        """Yazılı adımlar kodda aynı sırayla var mı. Kodun ek adımları (commit, alan doğrulaması, yardımcı çağrısı) sırayı
        bozmaz: yeni bağımlılığı 'adımlar', yeni hata dalını 'dallar' satırı yakalar. do/note/writes/out insanındır."""
        spec = flow["spec"]
        mod, cls, fn = find_method(self.idx, flow["feature"], spec["service"], flow_code_concept(flow))
        derived = Steps(self.idx, flow["feature"]).run(mod, fn, cls)
        pairs = match_steps(spec["steps"], derived)
        missing = [i for i, j in enumerate(pairs) if j is None]
        extra = len(derived) - sum(1 for j in pairs if j is not None)
        tail = f" (kodda ayrıca {extra} adım; dosyaya eklemek için: nightshift layout draft --sync {flow['id']})" if extra else ""
        if not missing:
            return True, f"{len(pairs)} adım kodla aynı sırada" + tail
        keys = ("in", "call", "check", "raises", "uses", "out")
        s = spec["steps"][missing[0]]
        show = "{" + ", ".join(f"{k}: {s[k]}" for k in keys if s.get(k)) + "}"
        return False, (f"adım {missing[0] + 1} kodda bu sırada yok: {show} (dosya {len(pairs)}, kod {len(derived)} adım;"
                       f" koddan eşitle: nightshift layout draft --sync {flow['id']})")

    def entry_status(self, flow: dict) -> tuple[bool | None, str]:
        """Giriş noktası kodda mı ve servisi çağırıyor mu. None: bu tür otomatik doğrulanmıyor."""
        spec = flow["spec"]
        entry, meth = spec["entry"], spec["service"].partition(".")[2]
        kind, _, name = entry.partition(" ")
        if kind in [m.upper() for m in METHODS]:
            r = match_route(self.routes, entry)
            if r is None:
                return False, f"{entry} rotası yok"
            if spec["service"] not in r["targets"] and (r["targets_known"] or meth not in r["calls"]):
                return False, f"{entry} ({r['file']}:{r['line']}) {spec['service']}() çağırmıyor"
            return True, f"{entry}  {r['file']}:{r['line']}"
        if kind in ("job", "schedule"):
            file, table = ("worker/kinds", "KINDS") if kind == "job" else ("worker/schedules", "SCHEDULES")
            hit = self.table_hit([file], table, name, meth)
            if hit is None:  # Kind(name="x", run=r.run) / Schedule("x", ..., r.metot) kaydı
                e = next((e for e in worker_entries(self) if e["kind"] == kind and e["name"] == name
                          and spec["service"] in e["where"]), None)
                hit = f"{e['file']}:{e['line']}" if e else None
            if hit is None:
                return False, f"{entry}: {file}.py {table} tablosunda '{name}' yok ya da {meth}() çağırmıyor"
            return True, f"{entry}  {hit}"
        unit = next(((d, u) for d, u in (self.cfg.units or {}).items() if u.get("kind") == kind and u.get("table")), None)
        if unit is not None:
            d, u = unit
            key = name
            if u.get("named") == "provider":
                provider, _, key = name.partition(" ")
                files = [f"{d}/{u['handlers']}/{provider}"]
            else:
                files = sorted(m.path for m in self.idx.mods.values() if m.path.startswith(f"{d}/{u['handlers']}/") and not m.is_pkg)
            hit = self.table_hit(files, u["table"], key, meth)
            if hit is None and kind == "cli":  # argparse/click komutu: tablo yerine komut ağacı
                e = next((e for e in cli_entries(self) if e["name"] == name and spec["service"] in e["where"]), None)
                hit = f"{e['file']}:{e['line']}" if e else None
            if hit is None:
                where = files[0] + ".py" if u.get("named") == "provider" else f"{d}/{u['handlers']}/*.py"
                return False, f"{entry}: {where} {u['table']} tablosunda '{key}' yok ya da {meth}() çağırmıyor"
            return True, f"{entry}  {hit}"
        if kind == "cli":
            e = next((e for e in cli_entries(self) if e["name"] == name), None)
            if e is None:
                return False, f"{entry}: komut bulunamadı"
            if spec["service"] not in e["where"]:
                return False, f"{entry} ({e['file']}:{e['line']}) {spec['service']}() çağırmıyor"
            return True, f"{entry}  {e['file']}:{e['line']}"
        if kind == "call":
            cls = spec["service"].partition(".")[0]
            if cls not in self.surface(f"features/{flow['feature']}"):
                return False, f"call: {cls} features/{flow['feature']} yüzeyinde (__all__) yok"
            users = sorted(u for u in self.graph()[1].get(f"features/{flow['feature']}", ()) if u.startswith("features/"))
            return True, f"call: {cls} dışa açık" + (f"; kullanan: {', '.join(users)}" if users else "")
        return None, f"{entry}: bu giriş türü otomatik doğrulanmıyor"

    def table_hit(self, paths: list[str], table: str, name: str, meth: str) -> str | None:
        """Verilen modüllerde TABLE = {name: ... .meth(...)} kaydı var mı (ör. KINDS = {"download": lambda c, r: c.downloads.run(r)})."""
        for path in paths:
            mod = self.idx.by_path.get(path)
            if mod is None:
                continue
            for n in mod.tree.body:
                targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
                if not any(isinstance(t, ast.Name) and t.id == table for t in targets) or not isinstance(n.value, ast.Dict):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if isinstance(k, ast.Constant) and k.value == name and v is not None and any(
                            isinstance(x, ast.Attribute) and x.attr == meth for x in ast.walk(v)):
                        return f"{mod.rel}:{k.lineno}"
        return None

    def registered(self, name: str, meth: str) -> str | None:
        """worker/ altında name anahtarlı bir kayıt meth'i çağırıyor mu (ör. KINDS = {"download": ... .run(...)})."""
        for mod in self.idx.mods.values():
            if not mod.path.startswith("worker/"):
                continue
            for node in ast.walk(mod.tree):
                if not isinstance(node, ast.Dict):
                    continue
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == name and v is not None and any(
                            isinstance(x, ast.Attribute) and x.attr == meth for x in ast.walk(v)):
                        return f"{mod.rel}:{k.lineno}"
        return None

    def contradictions(self) -> list[tuple[str, str, str]]:
        """Kodla çelişen akışlar (kod henüz yokken hata vermez); nightshift layout check kullanır."""
        out = list(self.flow_errors)
        for f in self.flows:
            problems = schema_problems(self.cfg, f)
            if problems:
                out += [("F0", f"{f['file']}#{f['key']}", p) for p in problems]
                continue
            spec = f["spec"]
            kind = str(spec.get("entry") or "").partition(" ")[0].lower()
            outcomes = spec.get("outcomes") or {}
            if kind in {"post", "put", "patch", "delete", "job", "schedule"}:
                if not any(isinstance(oc, dict) and oc.get("error") for oc in outcomes.values()):
                    out.append(("F9", f"{f['file']}#{f['key']}",
                                "yazan girişte (POST/PUT/PATCH/DELETE/job/schedule) en az bir error dalı zorunlu"))
            d = self.derive(f)
            errors = [oc.get("error") for oc in spec["outcomes"].values() if oc.get("error")]
            if d["service"] is None:
                continue  # kod henüz yok: eksikler plan'da, çelişki değil
            declared = list(dict.fromkeys(s["uses"] for s in spec["steps"] if s.get("uses")))
            for x in d["deps"]:
                if not covered(x, declared):
                    out.append(("F2", f"{f['file']}#{f['key']}", f"gizli bağımlılık: kod {x} kullanıyor, adımlarda yok ({d['service']})"))
            for c in d["codes"]:
                if c not in errors:
                    out.append(("F7", f"{f['file']}#{f['key']}", f"tanımsız dal: kod {c} atıyor, outcomes'ta yok"))
        out += self.unowned_routes()
        out += self.status_gaps()
        return out

    def http_status(self) -> dict | None:
        """interface/http/errors.py STATUS = {"kod": durum}; dosya ya da tablo yoksa None."""
        mod = self.idx.by_path.get("interface/http/errors")
        by_kind: dict[str, int | None] = {}
        for n in mod.tree.body if mod else ():
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            if any(isinstance(t, ast.Name) and t.id == "STATUS" for t in targets) and isinstance(n.value, ast.Dict):
                return {k.value: (v.value if isinstance(v, ast.Constant) else None) for k, v in zip(n.value.keys, n.value.values)
                        if isinstance(k, ast.Constant)}
            # durum türe göre: {ErrorKind.NOT_FOUND: 404, ...}; kodun türü ErrorCode("x", ErrorKind.NOT_FOUND) çağrısından
            if targets and isinstance(n.value, ast.Dict) and n.value.keys and all(isinstance(k, ast.Attribute) for k in n.value.keys):
                by_kind = {k.attr: (v.value if isinstance(v, ast.Constant) else None) for k, v in zip(n.value.keys, n.value.values)}
        if not by_kind:
            return None
        out: dict = {}
        for m in self.idx.mods.values():
            if m.path == "core/errors" or (m.path.startswith("features/") and m.path.endswith("/errors")):
                for _, value, kind in _code_entries(m):
                    if kind in by_kind:
                        out[value] = by_kind[kind]
        return out

    def entry_kind(self, entry: str) -> str:
        kind = entry.partition(" ")[0]
        return "http" if kind in [m.upper() for m in METHODS] else kind

    def status_gaps(self) -> list[tuple[str, str, str]]:
        """F8: HTTP çekirdeğinden geçen akışların her hata kodu interface/http/errors.py STATUS'ta bir duruma eşlenmeli."""
        borne = set(self.cfg.core.get("http_borne") or [])
        flows = [f for f in self.flows if isinstance(f["spec"], dict) and isinstance(f["spec"].get("entry"), str)
                 and self.entry_kind(f["spec"]["entry"]) in borne]
        if not flows:
            return []
        status = self.http_status()
        out = []
        values: dict = {}
        for f in flows:
            for name, oc in (f["spec"].get("outcomes") or {}).items():
                if not isinstance(oc, dict) or not oc.get("error"):
                    continue
                vals = branch_values(self.idx, f["feature"], oc, values)
                if str(oc["error"]) not in vals and str(oc["error"]) not in vals.values():
                    continue  # kod henüz yazılmadı: niyet çelişki değildir; plan 'giriş' adımında STATUS satırını ister
                code = vals.get(str(oc["error"]), str(oc["error"]))
                if status is None:
                    out.append(("F8", f"{f['file']}#{f['key']}", f"HTTP girişli akış var ama interface/http/errors.py STATUS tablosu yok ({code})"))
                elif code not in status:
                    out.append(("F8", f"{f['file']}#{f['key']}", f"'{code}' hata kodu interface/http/errors.py STATUS'ta yok: istemci hangi HTTP durumunu alacak?"))
        return sorted(set(out))

    def unowned_routes(self) -> list[tuple[str, str, str]]:
        """Akış dosyası olan feature'larda akışa bağlanmamış HTTP uçları."""
        out = []
        feats = {f["feature"] for f in self.flows}
        for feat in sorted(feats):
            services = {str(f["spec"].get("service", "")).split(".")[0] for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            methods = {str(f["spec"].get("service", "")).partition(".")[2] for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            entries = {f["spec"].get("entry") for f in self.flows if f["feature"] == feat and isinstance(f["spec"], dict)}
            for r in self.routes:
                full = (r["prefix"] or "") + r["path"]
                if f"{r['method']} {full}" in entries:
                    continue
                if full_entry_owned(self.flows, r):
                    continue
                hit = {f"{c}.{m}" for c in services for m in self._methods_of(feat, {c})}
                if (r["targets"] & hit) if r["targets_known"] else (r["calls"] & self._methods_of(feat, services)):
                    out.append(("F4", f"{r['file']}:{r['line']}", f"{r['method']} {full}: {feat} servisini çağırıyor ama akışı yok"))
        return out

    def _service_classes(self, feat: str) -> set[str]:
        return {c for m in self.idx.mods.values() if m.path.startswith(f"features/{feat}/") for c in m.classes}

    def _methods_of(self, feat: str, classes: set[str]) -> set[str]:
        out = set()
        for m in self.idx.mods.values():
            if m.path.startswith(f"features/{feat}/"):
                for name in classes:
                    c = m.classes.get(name)
                    if c:
                        out |= {f.name for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")}
        return out

    # ── Paket grafiği ──
    def graph(self) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
        uses: dict[str, set[str]] = {}
        used: dict[str, set[str]] = {}
        for mod in self.idx.mods.values():
            src = pkg_key(mod.path)
            if not src:
                continue
            for tpath, tname in mod.imports.values():
                path, _ = self.idx.resolve(tpath, tname)
                dst = pkg_key(path)
                if dst and dst != src:
                    uses.setdefault(src, set()).add(dst)
                    used.setdefault(dst, set()).add(src)
        return uses, used

    def purpose(self, pkg: str) -> str:
        mod = self.idx.by_path.get(pkg)
        if mod is None and _mapped(self.cfg):  # paket __init__'i yok: ilk modülün docstring'i
            mod = next((m for k, m in sorted(self.idx.by_path.items()) if k.startswith(pkg + "/") and m.doc), None)
        return mod.doc if mod else ""

    def surface(self, pkg: str) -> list[str]:
        mod = self.idx.by_path.get(pkg)
        return list(mod.all or []) if mod else []

    def boundary(self, pkg: str) -> dict[str, str]:
        """Paketin sınırı (kart onayı bunu onaylar): dışa açılan adlar ve paket modüllerinin `_`'sız her sınıf ve işlevi,
        modül yoluyla (aynı ad iki modülde olabilir): işlev imzası; sınıfta genel yöntem imzaları, alanlar ve Enum üyeleri."""
        out = dict(_signatures(self.idx, pkg))
        for m in self.idx.by_path.values():
            if m.path == pkg or m.path.startswith(pkg + "/"):
                for n in [*m.classes.values(), *m.funcs.values()]:
                    if not n.name.startswith("_"):
                        out[f"{m.path}:{n.name}"] = _arrow(n) if not isinstance(n, ast.ClassDef) else _class_shape(n)
        return out


class _LiveHost:
    """archmap globals: testler modülü sys.modules'e koymadan yüklese de güncel adları verir."""

    def __getattr__(self, name: str):
        try:
            return globals()[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


_HOST = _LiveHost()
for _name in ("steps", "routes", "flowcheck", "anchor", "flowview", "draft", "impact", "gates", "lookup"):
    _sub(_name).bind(_HOST)
_take('steps', '_ann_type', '_ann_type_raw', '_class_fields', '_chain', '_code_of', 'step_target', 'Outline', '_doc', '_short', 'Steps', 'STEP_KEYS', '_calls', 'step_matches', 'match_steps', 'synced_steps', 'sync_flow_text', 'step_text', 'find_method', 'flow_code_concept')
_take('routes', 'module_const', 'routes', 'match_route', 'test_index', 'tests_root', 'node_id', 'mirror_dirs', 'error_codes', 'owners', 'owns_violations')
_take('flowcheck', 'flow_place_warnings', '_no_descriptions', 'schema_problems', 'covered', 'present', 'full_entry_owned')
_take('anchor', 'chain_order', 'entry_map', 'FLOW_CAP', '_infra_kinds', 'concept_map', '_max_lines', 'concept_lines', 'anchor', 'lib_anchor', 'am_self')
_take('flowview', 'FLOW_PARTS', '_flat', 'flow_view')
_take('draft', '_follow_depends', '_depends_names', '_alias_depends', '_guards', '_targets', 'cli_entries', 'worker_entries', 'unit_entries', 'find_service_method', 'entries', 'entry_feature', 'WRITE_VERBS', '_do_text', '_concept', 'draft', 'draft_files', '_all_test_words', '_path_tests', 'NEGATIVE', 'LIVE_GROUPS', '_branch_tests', 'SILENT', '_pick', '_draft_flow', '_tests_feature', '_guess_entry', '_test_words', '_code_entries', 'entry_errors', 'served_errors', '_code_values', 'branch_values', '_guess_test')
_take('impact', 'ORDER', 'plan', 'changed_files', '_signatures', '_class_shape', '_arrow', 'base_index', 'op_signatures', 'base_reader', 'base_rels', 'src_pkgs', 'impact', '_whole_suite', '_dedupe')
_take('gates', 'flow_changes', '_AF', '_archfacts', 'newly_bound', 'contract_changes')
_take('lookup', '_sig', '_named', '_class_lines', 'CAP', 'api', '_api', 'find', 'errors_of')
