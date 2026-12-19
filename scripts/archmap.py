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
STEP_KEYS = ("in", "call", "check", "raises", "uses", "out", "writes", "do", "note")
WRITE_VERBS = ("add", "create", "insert", "save", "update", "delete", "remove", "upsert", "put", "set", "mark",
               "record", "store", "append", "write", "bump", "increment", "touch", "revoke", "replace", "clear", "purge")
NEGATIVE = re.compile(r"(^|_)(rejects?|rejected|errors?|fails?|failed|invalid|denied|denies|forbidden|unauthori[sz]ed|conflicts?|"
                      r"missing|not_found|unknown|raises|refuses?|blocked|expired|too_|"
                      r"flood(ed|s)?|throttled?|rate_limit(ed)?|limited|locked|exceed(s|ed)?|[45]\d\d)(_|$)")
# Çalışan sunucu ya da yük isteyen test grupları: akış dalının testi olamaz (olağan koşuda çalışmazlar).
LIVE_GROUPS = {"smoke", "load", "perf", "performance", "bench", "benchmark", "stress"}
SILENT = re.compile(r"(^|_)(skips?|skipped|ignores?|noop|nothing|without|already|existing|unchanged|idempotent|again|twice)(_|$)")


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



def _hostbind():
    import importlib.machinery
    import importlib.util
    import sys
    name = "nightshift_hostbind"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    path = Path(__file__).with_name("hostbind.py")
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


_BIND = _hostbind().attach(__file__, globals(), "nightshift_archmap", preset=False, writable=False, dunder=False)
_HOST = _BIND.host


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    return _BIND.sub(name)


def _take(name: str, *attrs: str) -> None:
    _BIND.take(name, *attrs)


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
        return _sub('amproj').branch_test(self, flow, oc)

    def test_hits(self, flow: dict, name: str) -> list[tuple[str, str | None, int]]:
        return _sub('amproj').test_hits(self, flow, name)

    def test_hit(self, flow: dict, name: str):
        return _sub('amproj').test_hit(self, flow, name)

    def contract_rule_ids(self, feature: str) -> list[str]:
        return _sub('amproj').contract_rule_ids(self, feature)

    def test_sources(self) -> str:
        return _sub('amproj').test_sources(self)

    def flow(self, ident: str) -> dict | None:
        return _sub('amproj').flow(self, ident)

    def select(self, target: str | None) -> list[dict]:
        return _sub('amproj').select(self, target)

    def derive(self, flow: dict) -> dict:
        return _sub('amproj').derive(self, flow)

    def evaluate(self, flow: dict, run: str | None = None) -> list[tuple[str, bool | None, str]]:
        return _sub('amproj').evaluate(self, flow, run)

    def order_status(self, flow: dict) -> tuple[bool, str]:
        return _sub('amproj').order_status(self, flow)

    def entry_status(self, flow: dict) -> tuple[bool | None, str]:
        return _sub('amproj').entry_status(self, flow)

    def table_hit(self, paths: list[str], table: str, name: str, meth: str) -> str | None:
        return _sub('amproj').table_hit(self, paths, table, name, meth)

    def registered(self, name: str, meth: str) -> str | None:
        return _sub('amproj').registered(self, name, meth)

    def contradictions(self) -> list[tuple[str, str, str]]:
        return _sub('amproj').contradictions(self)

    def http_status(self) -> dict | None:
        return _sub('amproj').http_status(self)

    def entry_kind(self, entry: str) -> str:
        return _sub('amproj').entry_kind(self, entry)

    def status_gaps(self) -> list[tuple[str, str, str]]:
        return _sub('amproj').status_gaps(self)

    def unowned_routes(self) -> list[tuple[str, str, str]]:
        return _sub('amproj').unowned_routes(self)

    def _service_classes(self, feat: str) -> set[str]:
        return _sub('amproj')._service_classes(self, feat)

    def _methods_of(self, feat: str, classes: set[str]) -> set[str]:
        return _sub('amproj')._methods_of(self, feat, classes)

    # ── Paket grafiği ──
    def graph(self) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
        return _sub('amproj').graph(self)

    def purpose(self, pkg: str) -> str:
        return _sub('amproj').purpose(self, pkg)

    def surface(self, pkg: str) -> list[str]:
        return _sub('amproj').surface(self, pkg)

    def boundary(self, pkg: str) -> dict[str, str]:
        return _sub('amproj').boundary(self, pkg)


for _name in ("stout", "stwalk", "stsync", "routes", "flowcheck", "anchor", "flowview", "dent", "dflow", "dguess", "impact", "gates", "lookup", "amproj"):
    _sub(_name).bind(_HOST)
_take('stout', '_ann_type', '_ann_type_raw', '_class_fields', '_chain', '_code_of', 'step_target', 'Outline')
_take('stwalk', '_doc', '_short', 'Steps')
_take('stsync', '_calls', 'step_matches', 'match_steps', 'synced_steps', 'sync_flow_text', 'step_text', 'find_method', 'flow_code_concept')
_take('routes', 'module_const', 'routes', 'match_route', 'test_index', 'tests_root', 'node_id', 'mirror_dirs', 'error_codes', 'owners', 'owns_violations')
_take('flowcheck', 'flow_place_warnings', '_no_descriptions', 'schema_problems', 'covered', 'present', 'full_entry_owned')
_take('anchor', 'chain_order', 'entry_map', 'FLOW_CAP', '_infra_kinds', 'concept_map', '_max_lines', 'concept_lines', 'anchor', 'lib_anchor', 'am_self')
_take('flowview', 'FLOW_PARTS', '_flat', 'flow_view')
_take('dent', '_follow_depends', '_depends_names', '_alias_depends', '_guards', '_targets', 'cli_entries', 'worker_entries', 'unit_entries', 'find_service_method', 'entries', 'entry_feature')
_take('dflow', '_do_text', '_concept', 'draft', 'draft_files', '_all_test_words', '_path_tests', '_branch_tests', '_pick', '_draft_flow', '_tests_feature')
_take('dguess', '_guess_entry', '_test_words', '_code_entries', 'entry_errors', 'served_errors', '_code_values', 'branch_values', '_guess_test')
_take('impact', 'ORDER', 'plan', 'changed_files', '_signatures', '_class_shape', '_arrow', 'base_index', 'op_signatures', 'base_reader', 'base_rels', 'src_pkgs', 'impact', '_whole_suite', '_dedupe')
_take('gates', 'flow_changes', '_AF', '_archfacts', 'newly_bound', 'contract_changes')
_take('lookup', '_sig', '_named', '_class_lines', 'CAP', 'api', '_api', 'find', 'errors_of')
