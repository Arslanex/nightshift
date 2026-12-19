"""nightshift layout testleri. Çalıştır: python3 -m unittest discover tests"""
import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
LAYOUT = PKG / "scripts" / "layout.py"
EXAMPLES = PKG / "examples" / "architecture"


def load_layout():
    loader = importlib.machinery.SourceFileLoader("layout_lib", str(LAYOUT))
    spec = importlib.util.spec_from_loader("layout_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


lay = load_layout()
KINDS = {"infra": {"store": "store"}, "lib": {}}


class Proj:
    def __init__(self, example: str | None = None, std: str | None = None, profile: str | None = None, root: str | None = None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        if example:
            (self.root / "arch").mkdir()
            (self.root / "arch/architecture.yaml").write_text((EXAMPLES / f"{example}.yaml").read_text())
            (self.root / "src" / "app").mkdir(parents=True)
        else:
            lay.init(self.root, std, profile, root or ("src/app" if std == "backend" else "src"))

    def __del__(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str = "x = 1\n") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def check(self):
        errors, warns = lay.check(self.root)
        return errors, warns

    def rules(self) -> set[str]:
        return {r for r, _, _ in self.check()[0]}

    def scaffold(self, layer, name, kind=None, position="first"):
        return lay.scaffold(self.root, layer, name, kind, position)

    def cli(self, *args):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)}
        return subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", *args], cwd=self.root, env=env, capture_output=True, text=True)


def build_backend(proj: Proj) -> None:
    for layer in ("core", "config", "worker"):
        proj.write(f"src/app/{layer}/__init__.py", "")
    proj.write("src/app/worker/app.py", "RUNTIME: list = []\n")
    proj.write("src/app/worker/kinds.py", "KINDS: dict = {}\n")
    inv = lay.load(proj.root).inventory
    for pkg in inv.get("infra", []):
        proj.scaffold("infra", pkg, "store" if pkg == "store" else "client")
    for pkg in inv.get("lib", []):
        proj.scaffold("lib", pkg, "pure")
    for pkg in inv.get("features", []):
        proj.scaffold("features", pkg, "flat")
    for pkg in inv.get("interface", []):
        proj.scaffold("interface", pkg, None)  # yüzey şablonu standards/backend/surfaces/<ad>/
    write_purposes(proj.root)


def write_purposes(root: Path) -> None:
    """Ajanın scaffold sonrası işi: yer tutucu amaç satırını gerçek amaçla değiştir."""
    for init in root.rglob("__init__.py"):
        text = init.read_text()
        if "<amaç" in text:
            init.write_text(text.replace(lay.PURPOSE, f"{init.parent.name} paketi."))


class ExampleProjects(unittest.TestCase):
    def test_every_example_scaffolds_clean(self):
        for name in ("chatbot", "messaging", "downloader"):
            with self.subTest(name):
                p = Proj(name)
                build_backend(p)
                self.assertEqual(p.check()[0], [])

    def test_frontend_example_and_init_are_clean(self):
        p = Proj(std="frontend")
        for layer, name in (("widgets", "chat-list"), ("widgets", "stats"), ("templates", "app-shell"), ("pages", "home")):
            p.scaffold(layer, name)
        self.assertEqual(p.check()[0], [])

    def test_all_profiles_exist_and_load(self):
        for prof in ("nosql", "sql"):
            p = Proj(std="backend", profile=prof)
            self.assertEqual(lay.load(p.root).manifest["profile"], prof)


class InitOnExistingProject(unittest.TestCase):
    def test_init_refuses_existing_code_and_points_to_discover(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend/src/app/api").mkdir(parents=True)
            (root / "backend/src/app/api/routes.py").write_text("x = 1\n")
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(root, "backend", "sql", "backend/src/app")
            self.assertIn("/nightshift:discover", str(ctx.exception))
            self.assertFalse((root / "arch").exists())                  # hiçbir şey yazılmadı
            self.assertFalse((root / "tests").exists())
            self.assertFalse((root / ".claude/ownership.yaml").exists())

    def test_profile_is_a_decision_not_a_default(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(Path(d), "backend", None, "src/app")
            self.assertIn("--profile nosql | sql", str(ctx.exception))
            with self.assertRaises(lay.LayoutError):
                lay.init(Path(d), "backend", "mongo", "src/app")
            self.assertFalse((Path(d) / "arch").exists())

    def test_monorepo_root_puts_tests_next_to_the_app(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend").mkdir()
            lay.init(root, "backend", "sql", "backend/src/app")
            self.assertEqual(lay.load(root).manifest["tests"]["root"], "backend/tests")
            conf = (root / "backend/tests/conftest.py").read_text()
            self.assertIn("parent.parent / 'src'", conf)                    # backend/tests/.. / src = backend/src
            self.assertFalse((root / "tests").exists())
            (root / "frontend").mkdir()                                     # issue #4: aynı depoda frontend ve dağıtım
            (root / "frontend/package.json").write_text('{"scripts": {"test": "vitest run"}}')
            own = lay.NIGHTSHIFT.parse_yaml(lay.ownership_draft(root)[0])
            self.assertEqual(own["areas"]["code"]["test"], "app")   # test komutunun tek yeri architecture.yaml tests.run
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude/ownership.yaml").write_text(lay.ownership_draft(root)[0])
            resolved = lay.NIGHTSHIFT.Project(root).ownership()["areas"]["code"]["test"]
            self.assertEqual(resolved, [lay.NIGHTSHIFT.app_test_command(root)])
            self.assertIn("backend/tests", resolved[0])   # {ids} test kökü olur
            ns = lay.NIGHTSHIFT
            self.assertEqual(ns.gate_line('uv run pytest -k "not slow" {ids}', "t"), 'uv run pytest -k "not slow" t')   # tırnak korunur
            self.assertEqual(ns.gate_line("cd web && vitest run --reporter json --outputFile {report} -t 'a b' {ids}", "src"),
                             "cd web && vitest run -t 'a b' src")
            self.assertEqual(ns.gate_line("pytest {ids} --junitxml={report} 2>&1 | tee o.log", "t"), "pytest t 2>&1 | tee o.log")
            self.assertEqual(ns.gate_line("FOO=$(pwd) pytest {ids} --junit-xml {report} -q", "t"), "FOO=$(pwd) pytest t -q")
            self.assertEqual(ns.gate_line("pytest -x --junitxml={report} {ids}", "t"), "pytest -x t")   # önceki bayrak kalır
            self.assertEqual(ns.gate_line('vitest run --outputFile "{report}" {ids}', "t"), "vitest run t")
            self.assertEqual(ns.gate_line("pytest --junitxml out/{report}.xml {ids}", "t"), "pytest t")
            self.assertEqual(ns.gate_line("vitest run --reporter=dot {ids}", "t"), "vitest run --reporter=dot t")   # {report} yoksa dokunulmaz
            (root / ".claude/ownership.yaml").write_text('areas:\n  code:\n    paths: ["**"]\n    test: [app, "echo ek"]\n')
            self.assertEqual(ns.Project(root).ownership()["areas"]["code"]["test"], [resolved[0], "echo ek"])
            man = root / "arch/architecture.yaml"
            man.write_text(re.sub(r"(?m)^  run: .*\n", "", man.read_text()))
            areas = ns.Project(root).ownership()["areas"]
            self.assertEqual(areas["code"]["test"], ["echo ek"])
            with self.assertRaises(ns.Refuse) as ctx:   # tests.run yokken test kapısı sessizce düşmez
                ns.require_test(areas, ["code"])
            self.assertIn("tests.run yok", str(ctx.exception))
            hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
            for f in ("backend/pyproject.toml", "backend/alembic.ini", "frontend/package.json", "frontend/package-lock.json", "pyproject.toml"):
                self.assertIn("config", hit(f), f)                          # bağımlılık dosyası kod değil yapılandırma (C3)
            self.assertEqual(hit("frontend/src/App.tsx"), ["frontend"])
            self.assertEqual(lay.deploymap().detect_apps(root), [])                       # öneri satırı yalnız Dockerfile'lı klasör
            (root / "e2e").mkdir()
            (root / "e2e/package.json").write_text("{}")                                  # yardımcı klasör uygulama değil
            self.assertEqual(lay.deploymap().detect_apps(root, manifests=True), ["frontend"])   # ilk blokta paket tanımından
            out = lay.deploy_init(root, "local-prod", [], None, None, None, True)
            self.assertIn("iskelet (yazılacak): frontend/Dockerfile", out)
            self.assertIn("iskelet (yazılacak): backend/Dockerfile", out)    # backend kaynak kökünün klasöründen
        with tempfile.TemporaryDirectory() as d:                             # tek uygulamalı projede yardımcı klasör uygulama değil
            root = Path(d)
            lay.init(root, "backend", "sql", "src/app")
            (root / "e2e").mkdir()
            (root / "e2e/package.json").write_text("{}")
            out = lay.deploy_init(root, "single", [], None, None, None, True)
            self.assertFalse(any("e2e" in line for line in out), out)
        for given, want in (("backend/src/app", "backend"), ("services/api/src/app", "services/api"),
                            ("./backend/src/app", "backend"), ("src/app", ""), ("./src/app", ""), ("backend/app", "backend")):
            self.assertEqual(lay.app_folder(given), want, given)

    def test_declared_frontend_without_folder_gets_area_and_deploy_skeleton(self):
        # uçtan uca deneme: yeni projede frontend system.yaml'da bildirilir, klasörü ilk görevle gelir
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend").mkdir()
            lay.init(root, "backend", "sql", "backend/src/app")
            (root / "arch/system.yaml").write_text("apps:\n  backend: {standard: backend, dir: backend}\n"
                                                   "  web: {standard: frontend, dir: frontend/}\n"
                                                   "  ext: {standard: frontend, dir: mobile, repo: x/mobile}\n")
            own = lay.NIGHTSHIFT.parse_yaml(lay.ownership_draft(root)[0])
            hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
            self.assertEqual(hit("frontend/src/App.tsx"), ["frontend"])
            self.assertEqual(own["areas"]["frontend"]["risk"], "C2")
            self.assertNotIn("test", own["areas"]["frontend"])               # package.json yokken komut uydurulmaz
            self.assertIn("config", hit("frontend/package.json"))
            self.assertNotIn("mobile", own["areas"])                         # başka depodaki uygulama alan olmaz
            (root / "backend/.venv/lib/site-packages/alembic").mkdir(parents=True)   # sanal ortamdaki paket göç alanı değildir
            text = lay.ownership_draft(root)[0]
            self.assertNotIn("alembic/**", text)
            self.assertNotIn("backend", own["areas"])                        # haritalı uygulama code alanında
            with self.assertRaises(lay.LayoutError) as ctx:                  # bildirilmemiş, olmayan klasör hâlâ reddedilir
                lay.deploy_init(root, "single", [], None, None, ["backend", "admin"], True)
            self.assertIn("admin", str(ctx.exception))
            out = lay.deploy_init(root, "single", [], None, None, ["backend", "frontend"], True)
            self.assertIn("iskelet (yazılacak): frontend/Dockerfile", out)
            self.assertTrue(any("klasörü henüz olmayan" in ln and "frontend" in ln for ln in out), out)
            self.assertFalse((root / "frontend").exists())                   # dry-run yazmaz
            out = lay.deploy_init(root, "single", [], None, None, None, False)   # --app verilmeden de bildirimden
            self.assertIn("iskelet: frontend/Dockerfile", out)
            self.assertTrue(any("klasörü henüz olmayan" in ln for ln in out), out)
            self.assertTrue((root / "frontend/Dockerfile").is_file())
            self.assertNotIn("mobile", (root / "arch/system.yaml").read_text().split("deploy:")[-1])
            (root / "arch/system.yaml").write_text("apps:\n  backend: {standard: backend, dir: .}\n  web: {standard: frontend, dir: frontend}\n")
            self.assertTrue(any(ln.startswith("uyarı: apps.backend: kökteki uygulama") for ln in
                                lay.deploy_init(root, "single", [], None, None, None, True)))   # dağıtım kurulurken söylenir
            (root / "arch/system.yaml").write_text("apps:\n  backend: {standard: backend, dir: backend}\n  web: {standard: frontend, dir: frontend/}\n")
            out = lay.deploy_init(root, "single", [], None, None, ["backend"], True)   # bildirilen ama listeden çıkarılan söylenir
            self.assertTrue(any("bildirilip listede olmayan: frontend" in ln for ln in out), out)

    def test_fresh_init_passes_its_own_check_for_each_profile(self):
        for prof in ("sql", "nosql"):
            with tempfile.TemporaryDirectory() as d:
                made = lay.init(Path(d), "backend", prof, "src/app")
                self.assertEqual(lay.check(Path(d))[0], [], prof)
                self.assertFalse([w for w in lay.check(Path(d))[1] if w[0] == "OB"], prof)
                need = "database" if prof == "sql" else "store"
                self.assertEqual(lay.load(Path(d)).inventory["infra"], ["telemetry", need])
                self.assertEqual(lay.load(Path(d)).inventory["features"], ["identity"])
                self.assertEqual(lay.load(Path(d)).inventory["lib"], ["credentials"])
                self.assertTrue((Path(d) / "src/app/features/identity/service.py").is_file())
                self.assertTrue((Path(d) / "src/app/lib/credentials/hashing.py").is_file())
                self.assertTrue((Path(d) / "src/app/interface/http/api/routes/identity.py").is_file())
                if prof == "sql":
                    self.assertTrue((Path(d) / "src/app/infra/database/repos/outbox.py").is_file())
                    self.assertTrue((Path(d) / "src/app/worker/runtime/tenant.py").is_file())
                else:
                    self.assertTrue((Path(d) / "src/app/infra/store/outbox.py").is_file())
                    self.assertTrue((Path(d) / "src/app/infra/store/leases.py").is_file())
                self.assertIn("sonra: nightshift layout check", made[-1])
                self.assertTrue((Path(d) / ".claude/ownership.yaml").is_file(), prof)
                self.assertTrue((Path(d) / ".claude/rules/project.md").is_file(), prof)
                own = lay.NIGHTSHIFT.parse_yaml((Path(d) / ".claude/ownership.yaml").read_text())
                hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
                self.assertEqual(hit("src/app/features/identity/service.py"), ["sensitive"])
                self.assertIn("nightshift layout check", (Path(d) / ".claude/rules/project.md").read_text())

    def test_init_keeps_handmade_ownership(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".claude").mkdir()
            handmade = "version: 1\nareas:\n  code:\n    paths: [\"**\"]\n    risk: C0\nrisk:\n  C0: {review: false, approval: false}\n"
            (root / ".claude/ownership.yaml").write_text(handmade)
            made = lay.init(root, "backend", "sql", "src/app")
            self.assertEqual((root / ".claude/ownership.yaml").read_text(), handmade)
            self.assertTrue(any("zaten var" in m for m in made), made)

    def test_missing_queue_skeleton_is_ob_warning(self):
        with tempfile.TemporaryDirectory() as d:
            lay.init(Path(d), "backend", "sql", "src/app")
            (Path(d) / "src/app/infra/database/queue.py").unlink()
            warns = lay.check(Path(d))[1]
            self.assertTrue(any(w[0] == "OB" and w[1] == "infra/database/queue.py" for w in warns), warns)
        with tempfile.TemporaryDirectory() as d:
            lay.init(Path(d), "backend", "nosql", "src/app")
            (Path(d) / "src/app/infra/store/outbox.py").unlink()
            warns = lay.check(Path(d))[1]
            self.assertTrue(any(w[0] == "OB" and w[1] == "infra/store/outbox.py" for w in warns), warns)

    def test_data_package_skeleton_follows_the_profile(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            made = lay.init(root, "backend", "sql", "src/app")
            for rel in ("engine.py", "uow.py", "base.py", "models/__init__.py", "repos/__init__.py"):
                self.assertTrue((root / "src/app/infra/database" / rel).exists(), rel)
            self.assertIn("make_session_factory", (root / "src/app/infra/database/__init__.py").read_text())
            self.assertFalse((root / "src/app/infra/database/migrations").exists())   # göçler src ile aynı seviyede
            self.assertTrue((root / "alembic.ini").exists())
            self.assertFalse((root / "src/app/infra/database/client.py").exists())
            self.assertTrue(any("bağımlılık dosyası yok" in m for m in made))
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(root, "infra", "cache", "store", "last")     # belge deposu sql projesine açılmaz
        with tempfile.TemporaryDirectory() as d:
            lay.init(Path(d), "backend", "nosql", "src/app")
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(Path(d), "infra", "db2", "database", "last")

    def test_init_refuses_code_elsewhere_in_the_project(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend/app").mkdir(parents=True)
            (root / "backend/app/main.py").write_text("x = 1\n")
            (root / "scripts").mkdir()
            (root / "scripts/tool.py").write_text("x = 1\n")        # yardımcı betik engel değil, uygulama kodu engel
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(root, "backend", "sql", None)
            self.assertIn("projede kod var (backend/app/main.py)", str(ctx.exception))
            (root / "backend/app/main.py").unlink()
            lay.init(root, "backend", "sql", None)                     # yalnız betik varken kurulur

    def test_check_prints_every_line_on_stdout_with_repo_paths(self):
        p = Proj(std="backend", profile="sql")
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)
        (p.root / "src/app/api").mkdir()
        (p.root / "src/app/api/routes.py").write_text("x = 1\n")
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(p.root)}
        res = subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", "check"], cwd=p.root, env=env,
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(res.stderr, "")
        self.assertIn("HATA   [A1] src/app/api/routes.py", res.stdout)
        self.assertLess(res.stdout.index("HATA"), res.stdout.index("layout:"))

    def test_worktree_honors_main_baseline(self):
        p = Proj(std="backend", profile="sql")
        g = lambda *a, cwd=p.root: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        (p.root / "src/app/api").mkdir()
        (p.root / "src/app/api/routes.py").write_text("x = 1\n")
        g("init", "-q"); g("add", "-A"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
        wt = p.root.parent / (p.root.name + "-wt")
        g("worktree", "add", "-q", "-b", "w", str(wt))
        self.addCleanup(__import__("shutil").rmtree, wt, True)
        self.assertTrue(lay.check(wt)[0])
        lay.baseline(p.root, accept_growth=False)          # insan ana dizinde tabana alır
        self.assertEqual(lay.check(wt)[0], [])             # worktree'nin eski kopyası onu görmezden gelmez


    def test_worktree_reads_tests_run_from_main(self):
        p = Proj(std="backend", profile="sql")
        g = lambda *a, cwd=p.root: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        g("init", "-q"); g("add", "-A"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
        wt = p.root.parent / (p.root.name + "-wt2")
        g("worktree", "add", "-q", "-b", "w2", str(wt))
        self.addCleanup(__import__("shutil").rmtree, wt, True)
        self.assertIsNone(lay.main_tests_run(lay.load(p.root)))                 # ana dizinde: kendi dosyası
        man = p.root / lay.MANIFEST
        text = man.read_text()
        man.write_text(text.replace("tests:\n", 'tests:\n  run: "venv/bin/python -m pytest -q {ids}"\n', 1) if "  run:" not in text
                       else __import__("re").sub(r"^  run: .*$", '  run: "venv/bin/python -m pytest -q {ids}"', text, flags=__import__("re").M))
        self.assertEqual(lay.main_tests_run(lay.load(wt)), "venv/bin/python -m pytest -q {ids}")


class BackendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj("chatbot")
        build_backend(self.p)

    def test_unlisted_infra_package_is_refused(self):
        self.p.write("src/app/infra/access/__init__.py", "")
        self.assertIn("A1", self.p.rules())

    def test_docstring_format_d3(self):
        d3 = lambda: [m for r, _, m in self.p.check()[0] if r == "D3"]
        self.assertEqual(d3(), [])                                  # scaffold çıktısı biçime uyar
        rel = "src/app/core/__init__.py"
        for text, want in (('"""\nTek.\n"""\n\nimport os\n', "tek satırlık"),
                           ('"""Tek."""\nimport os\n', "tam bir boş satır"),
                           ('"""Tek."""\n\n\nimport os\n', "tam bir boş satır"),
                           ('"""\nBaşlık\nikinci"""\n\nimport os\n', "çok satırlı"),
                           ('"""Başlık\nikinci\n"""\n\nimport os\n', "çok satırlı"),
                           ('"""Tek."""\n\n\n\ndef f():\n    pass\n', "tam bir boş satır"),
                           ("\'\'\'Tek.\'\'\'\n\nimport os\n", "üç çift tırnak"),
                           ('"""Tek."""\n\n\ndef f():\n    """Başlık\n    ikinci\n    """\n', "çok satırlı")):
            with self.subTest(text):
                self.p.write(rel, text)
                self.assertTrue(any(want in m for m in d3()), d3())
        for ok in ('"""Tek."""\n\nimport os\n', '"""\nBaşlık\nikinci\n"""\n\nimport os\n', '"""Yalnız docstring."""\n',
                   '"""Tek."""\n\n\ndef f():\n    """\n    Başlık\n    ikinci\n    """\n\n\nclass A:\n    """Tek."""\n'):
            with self.subTest(ok):
                self.p.write(rel, ok)
                self.assertEqual(d3(), [])

    def test_category_and_bag_names_are_refused(self):
        for rel in ("src/app/infra/auth.py", "src/app/features/chat/misc_service.py", "src/app/lib/chat_engine/utils.py", "src/app/features/chat/helpers/a.py"):
            with self.subTest(rel):
                self.p.write(rel)
                self.assertIn("A2", self.p.rules())

    def test_layer_matrix(self):
        self.p.write("src/app/interface/api/routes/chat.py", "from app.infra.store import client\n")
        errors = self.p.check()[0]
        self.assertTrue(any(r == "B1" and "interface -> infra" in m for r, _, m in errors))

    def test_lib_isolation(self):
        self.p.write("src/app/lib/chat_engine/engine.py", "from app.lib.other import x\n")
        self.p.scaffold("lib", "other", "pure")
        self.assertIn("B2", self.p.rules())

    def test_feature_order_and_package_root(self):
        # envanter: chat solda; conversations sağda. chat -> conversations serbest, tersi yasak.
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations import ConversationsService\n")
        self.assertNotIn("B3", self.p.rules())
        self.p.write("src/app/features/conversations/service.py", "from app.features.chat import ChatService\n")
        self.assertIn("B3", self.p.rules())
        self.p.write("src/app/features/conversations/service.py", "x = 1\n")
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations.schema import X\n")
        self.assertIn("B3", self.p.rules())

    def test_relative_imports_are_resolved(self):
        self.p.write("src/app/features/conversations/service.py", "from ..chat import ChatService\n")
        self.assertIn("B3", self.p.rules())

    def test_sdk_confinement(self):
        self.p.write("src/app/features/chat/service.py", "import pymongo\n")
        self.assertIn("B4", self.p.rules())
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write("src/app/infra/store/repos/messages.py", "import pymongo\n")
        self.assertNotIn("B4", self.p.rules())

    def test_infra_used_only_by_interface(self):
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write("src/app/interface/http/__init__.py", "")
        self.p.write("src/app/interface/http/deps.py", "x = 1\n")
        self.assertNotIn("B5", self.p.rules())  # interface infra'yı zaten B1 ile import edemez
        self.p.write("src/app/bootstrap.py", "from app.infra.llm import client\n")
        self.assertIn("B5", self.p.rules())  # yalnız bootstrap kullanıyor
        self.assertTrue(any(e[0] == "B5" and "bir features servisi bu paketi sarar" in e[2] for e in self.p.check()[0]))
        self.p.write("src/app/features/chat/service.py", "from app.infra.llm import client\n")
        self.assertNotIn("B5", self.p.rules())

    def test_nosql_profile_shape(self):
        self.p.write("src/app/infra/store/migrations/0001.py")
        rules = self.p.rules()
        self.assertIn("A4", rules)
        (self.p.root / "src/app/infra/store/tenant.py").unlink()
        self.assertTrue(any("zorunlu dosya yok: tenant.py" in m for _, _, m in self.p.check()[0]))

    def test_feature_root_files(self):
        self.p.write("src/app/features/chat/loading.py")
        self.assertIn("A3", self.p.rules())

    def test_service_takes_in_and_returns_out(self):
        svc = "src/app/features/chat/service.py"
        ok = ("from enum import Enum\n\n\nclass Mode(str, Enum):\n    a = 'a'\n\n\nclass ChatService:\n"
              "    async def send(self, chat_id: str, data: 'MessageIn', actor: 'UserActor') -> 'MessageOut | None': ...\n"
              "    async def page(self, owner: str, limit: int, cursor: str) -> 'tuple[list[MessageOut], int]': ...\n"
              "    async def mode(self, mode: Mode) -> dict[str, int]: ...\n"
              "    def _load(self, x): ...\n")
        self.p.write(svc, ok)
        self.assertNotIn("C2", self.p.rules())
        for bad in ("    async def raw(self, chat_id: str) -> dict: ...\n",                      # dict dışarı çıkmaz
                    "    async def leak(self, chat_id: str) -> 'Message': ...\n",                # model dışarı çıkmaz
                    "    async def bare(self, chat_id: str): ...\n",                             # dönüş tipi yok
                    "    async def wide(self, a: str, b: str, c: int, d: int) -> None: ...\n",    # In nesnesi gerekir
                    "    async def model(self, row: 'Message') -> None: ...\n",                  # girdi In değil
                    "    async def kw(self, **fields: str) -> None: ...\n"):
            self.p.write(svc, ok + bad)
            self.assertIn("C2", self.p.rules(), bad)
        self.p.write(svc, ok + "\n\nclass Chats:\n    def all(self) -> dict: ...\n")       # ada göre kaçış yok
        self.assertIn("C2", self.p.rules())
        self.p.write(svc, ok + "\n\ndef export() -> list[dict]: ...\n")
        self.assertIn("C2", self.p.rules())
        self.p.write(svc, ok)
        self.p.write("arch/architecture.yaml", (self.p.root / "arch/architecture.yaml").read_text() + "context: [Tenant]\n")
        self.p.write(svc, ok + "    async def scoped(self, tenant: 'Tenant') -> None: ...\n")   # proje kendi bağlam tipini ekler
        self.assertNotIn("C2", self.p.rules())

    def test_schema_is_only_in_and_out(self):
        sch = "src/app/features/chat/schema.py"
        self.p.write(sch, "from enum import Enum\n\n\nclass _Base:\n    pass\n\n\nclass Kind(str, Enum):\n    a = 'a'\n\n\nclass MessageIn(_Base):\n    pass\n\n\nclass MessageOut(_Base):\n    pass\n")
        self.assertNotIn("C3", self.p.rules())
        self.p.write(sch, "class MessageDTO:\n    pass\n")
        self.assertIn("C3", self.p.rules())

    def test_repo_takes_model_and_returns_model(self):
        repo = "src/app/infra/store/repos/messages.py"
        ok = ("class MessagesRepo:\n    async def add(self, message: 'Message') -> 'Message': ...\n"
              "    async def get(self, message_id: str) -> 'Message | None': ...\n"
              "    async def set_status(self, message_id: str, status: str) -> None: ...\n"
              "    async def counts(self) -> dict[str, int]: ...\n"
              "    async def delete(self, message_id: str) -> bool: ...\n")
        self.p.write(repo, ok)
        self.assertNotIn("C4", self.p.rules())
        for bad in ("    async def add(self, text: str, owner: str) -> 'Message': ...\n",   # servis modeli kurar
                    "    async def find(self, q: str) -> dict | None: ...\n",
                    "    async def patch(self, message_id: str, **fields) -> None: ...\n",
                    "    async def first(self, q): ...\n"):
            self.p.write(repo, ok.replace("    async def add(self, message: 'Message') -> 'Message': ...\n", "") + bad)
            self.assertIn("C4", self.p.rules(), bad)

    def test_no_port_in_feature_and_no_module_level_client(self):
        self.p.write("src/app/features/chat/service.py", "from typing import Protocol\n\n\nclass Sink(Protocol):\n    pass\n")
        self.assertIn("C5", self.p.rules())
        self.p.write("src/app/features/chat/service.py", "from enum import Enum\n\n\nclass Protocol(str, Enum):\n    http = 'http'\n")
        self.assertNotIn("C5", self.p.rules())
        self.p.write("src/app/infra/store/client.py", "import pymongo\n\nclient = pymongo.MongoClient()\n")
        self.assertIn("C6", self.p.rules())
        self.p.write("src/app/infra/store/client.py", "from functools import cache\n\n_n = 0\n\n\n@cache\ndef pattern():\n    return 1\n\n\ndef bump():\n    global _n\n")
        self.assertIn("C6", self.p.rules())   # global durum; saf fonksiyonda @cache serbest
        self.p.write("src/app/infra/store/client.py", "from functools import cache\n\n\n@cache\ndef pattern():\n    return 1\n")
        self.assertNotIn("C6", self.p.rules())

    def test_helper_with_one_user_and_big_service_warn(self):
        self.p.write("src/app/features/chat/helpers.py", "def shared():\n    pass\n\n\ndef lonely():\n    pass\n")
        self.p.write("src/app/features/chat/service.py", "from .helpers import lonely, shared\n" + "# x\n" * 401)
        self.assertNotIn("SZ", {r for r, _, _ in self.p.check()[1]})   # yorum ve docstring boyut sayılmaz
        self.p.write("src/app/features/chat/service.py", '"""' + "belge\n" * 300 + '"""\nfrom .helpers import lonely, shared\n'
                     + "".join(f"x{i} = {i}\n" for i in range(401)))
        self.p.write("src/app/features/chat/runner.py", "from .helpers import shared\n")
        warns = {(r, m.split(":")[0]) for r, _, m in self.p.check()[1]}
        self.assertIn(("HP", "lonely"), warns)
        self.assertNotIn(("HP", "shared"), warns)
        self.assertIn("SZ", {r for r, _ in warns})
        self.assertIn("kod satırı", next(m for r, _, m in self.p.check()[1] if r == "SZ"))

    def test_root_files(self):
        self.p.write("src/app/stray.py")
        self.assertIn("A1", self.p.rules())

    def test_exception_needs_reason_and_works(self):
        manifest = self.p.root / "arch/architecture.yaml"
        self.p.write("src/app/infra/store/leases.py")
        self.p.write("src/app/worker/app.py", "from app.infra.store import leases\n")
        self.assertIn("B1", self.p.rules())
        manifest.write_text(manifest.read_text().replace("exceptions: []", 'exceptions:\n  - {from: worker, to: infra/store/leases, why: "iş kirası"}'))
        self.assertNotIn("B1", self.p.rules())
        manifest.write_text(manifest.read_text().replace(', why: "iş kirası"', ""))
        with self.assertRaises(lay.LayoutError):
            lay.load(self.p.root)

    def test_syntax_error_is_reported(self):
        self.p.write("src/app/features/chat/service.py", "def (:\n")
        self.assertIn("B0", self.p.rules())

    def test_path_problems_for_guard(self):
        root = self.p.root
        self.assertEqual(lay.path_problems(root, root / "src/app/features/chat/service.py"), [])
        self.assertTrue(lay.path_problems(root, root / "src/app/infra/access/client.py"))
        self.assertTrue(lay.path_problems(root, root / "src/app/features/chat/utils.py"))
        self.assertEqual(lay.path_problems(root, root / "docs/readme.md"), [])


class CoreStandards(unittest.TestCase):
    """issue #14: core'un küçük standartları (saat, kimlik, bağlam), config'te ortam, infra/telemetry ile kayıt."""

    def test_fresh_skeleton_is_clean_and_brings_core_standards(self):
        p = Proj(std="backend", profile="sql")
        for f in ("core/clock.py", "core/ids.py", "core/context.py", "core/schema.py", "infra/telemetry/logs.py"):
            self.assertTrue((p.root / "src/app" / f).is_file(), f)
        self.assertIn("FeatureIn", (p.root / "src/app/features/identity/schema.py").read_text())
        self.assertIn("telemetry", lay.load(p.root).inventory["infra"])
        errors, warns = p.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] in ("CR", "B5") and "telemetry" in w[1] + w[2]], warns)
        self.assertFalse([w for w in warns if w[0] == "CR"], warns)

    def test_core_standards_warnings(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py",
                "import os\nfrom datetime import datetime\nimport uuid\n\n"
                "def f():\n    return os.environ.get('X'), datetime.now(), uuid.uuid4()\n")
        cr = [m for r, _, m in p.check()[1] if r == "CR"]
        self.assertEqual(len(cr), 3, cr)
        p.write("src/app/config/extra.py", "import os\nX = os.getenv('X')\n")   # config serbest
        self.assertEqual(len([w for w in p.check()[1] if w[0] == "CR"]), 3)

    def test_clock_and_id_warnings_need_the_core_modules(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py", "from datetime import datetime\nfrom uuid import uuid4\nA = (datetime.now(), uuid4())\n")
        self.assertEqual(len([w for w in p.check()[1] if w[0] == "CR"]), 2)
        (p.root / "src/app/core/clock.py").unlink()
        (p.root / "src/app/core/ids.py").unlink()
        p.write("src/app/core/events.py", "")
        self.assertEqual([w for w in p.check()[1] if w[0] == "CR"], [])

    def test_missing_logging_setup_warns(self):
        p = Proj(std="backend", profile="sql")
        text = (p.root / "src/app/bootstrap.py").read_text()
        p.write("src/app/bootstrap.py", text.replace("    configure_logging(settings.log_level)\n", ""))
        warns = p.check()[1]
        self.assertTrue(any(r == "CR" and "kayıt" in m for r, _, m in warns), warns)   # tanım ve import çağrı sayılmaz
        self.assertFalse([w for w in warns if w[0] == "B5" and "telemetry" in w[1]], warns)

    def test_model_defaults_and_core_files_are_checked(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py", "from dataclasses import field\nfrom datetime import datetime\nfrom uuid import uuid4\n"
                "A = field(default_factory=uuid4)\nB = field(default_factory=datetime.utcnow)\n")
        p.write("src/app/core/week.py", "import os\nX = os.environ.get('X')\n")
        cr = {(f, m.split(";")[0]) for r, f, m in p.check()[1] if r == "CR"}
        self.assertEqual(len([f for f, _ in cr if f.endswith("helpers.py")]), 2, cr)
        self.assertTrue(any(f.endswith("core/week.py") for f, _ in cr), cr)

    def test_extra_core_module_needs_a_decision_and_two_layers(self):
        p = Proj(std="backend", profile="sql")
        p.write("src/app/core/jobs.py", "class Claimed:\n    pass\n")
        cr = [m for _, f, m in p.check()[1] if "core/jobs.py" in f]
        self.assertTrue(any("core:jobs" in m for m in cr), cr)
        self.assertTrue(any("tek katman" in m for m in cr), cr)
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py", "from app.core.jobs import Claimed\n")
        p.write("src/app/worker/kinds.py", "from app.core.jobs import Claimed\n")
        cr = [m for _, f, m in p.check()[1] if "core/jobs.py" in f]
        self.assertTrue(any("core:jobs" in m for m in cr), cr)
        self.assertFalse(any("tek katman" in m for m in cr), cr)
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: core:jobs, choice: \"iki katman, giriş-çıkış yok\"}\n")
        self.assertFalse([m for _, f, m in p.check()[1] if "core/jobs.py" in f])
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: core:jobs, choice: \"eski\", status: superseded}\n")
        self.assertTrue(any("core:jobs" in m for _, f, m in p.check()[1] if "core/jobs.py" in f))

    def test_core_io_layer_import_and_every_project(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/core/money.py", "import socket\nfrom app.features.orders.schema import OrderIn\n")
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: core:money, choice: \"her projede gerekli\"}\n")
        cr = [m for _, f, m in p.check()[1] if "core/money.py" in f]
        self.assertTrue(any("ağ" in m for m in cr), cr)
        self.assertTrue(any("uygulama katmanı" in m for m in cr), cr)
        self.assertFalse(any("tek katman" in m or "kararı yok" in m for m in cr), cr)
        p.write("src/app/core/money.py", "class Amount:\n    pass\n")
        self.assertFalse([m for _, f, m in p.check()[1] if "core/money.py" in f])

    def test_telemetry_scaffold_brings_context_on_older_projects(self):
        p = Proj(std="backend", profile="sql")
        for f in ("core/context.py", "infra/telemetry/__init__.py", "infra/telemetry/logs.py"):
            (p.root / "src/app" / f).unlink()
        (p.root / "src/app/infra/telemetry").rmdir()
        text = (p.root / "arch/architecture.yaml").read_text().replace("infra: [telemetry, database]", "infra: [database]")
        p.write("arch/architecture.yaml", text)
        made = p.scaffold("infra", "telemetry", "telemetry")
        self.assertIn("src/app/core/context.py", made)
        self.assertTrue(any("configure_logging" in m for m in made))
        out = subprocess.run([sys.executable, "-c", "import app.infra.telemetry"], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_skeleton_settings_and_event_context(self):
        p = Proj(std="backend", profile="sql")
        code = ("import dataclasses\nfrom app.config.settings import Settings, SettingsError\n"
                "@dataclasses.dataclass(frozen=True, kw_only=True)\nclass S(Settings):\n    database_url: str\n"
                "try:\n    S.from_env({'DATABASE_URL': ''})\n    print('geçti')\nexcept SettingsError as e:\n    print(e)\n"
                "from app.core.context import bound\nfrom app.core.events import Event\nfrom app.core.clock import SystemClock\n"
                "with bound(request_id='r1', correlation_id='c1'):\n    e = Event(type='a.b', occurred_at=SystemClock().now())\n"
                "print(e.correlation_id, e.causation_id)\n")
        out = subprocess.run([sys.executable, "-c", code], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.stdout.split("\n")[:2], ["eksik ortam değişkenleri: DATABASE_URL", "c1 r1"], out.stderr)

    def test_attempt_budget_retries_only_unavailable(self):
        p = Proj(std="backend", profile="sql")
        code = (
            "from app.core.errors import Rejected, Unavailable\n"
            "from app.core.retry import attempt_budget, run_attempts\n"
            "print(attempt_budget('lock'), attempt_budget('request'), attempt_budget('worker'))\n"
            "n = {'c': 0}\n"
            "def op():\n"
            "    n['c'] += 1\n"
            "    raise Unavailable('x')\n"
            "try:\n"
            "    run_attempts('request', op, lambda e: e)\n"
            "except Unavailable:\n"
            "    print(n['c'])\n"
            "n['c'] = 0\n"
            "try:\n"
            "    run_attempts('lock', op, lambda e: e)\n"
            "except Unavailable:\n"
            "    print(n['c'])\n"
            "def reject():\n"
            "    raise Rejected('x')\n"
            "try:\n"
            "    run_attempts('worker', reject, lambda e: e)\n"
            "except Rejected:\n"
            "    print('rejected')\n"
        )
        out = subprocess.run([sys.executable, "-c", code], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.stdout.split(), ["0", "1", "2", "2", "1", "rejected"], out.stderr)
        text = (p.root / "src/app/infra/database/uow.py").read_text()
        self.assertIn("after_commit", text)
        self.assertIn("SET TRANSACTION READ ONLY", text)
        self.assertIn("set_config('app.tenant_id', :t, true)", text)
        self.assertIn("set_config('app.publisher', :p, true)", text)
        self.assertIn('connection.dialect.name != "postgresql"', text)

    def test_pagination_is_skeleton_and_cursor_roundtrips(self):
        p = Proj(std="backend", profile="sql")
        self.assertTrue((p.root / "src/app/core/pagination.py").is_file())
        self.assertFalse([m for _, f, m in p.check()[1] if "pagination" in f and "kararı yok" in m])
        code = (
            "from app.core.pagination import Page, PageRequest, decode_cursor, encode_cursor\n"
            "token = encode_cursor('2026-01-01T00:00:00Z', 'id-1')\n"
            "print(*decode_cursor(token))\n"
            "print(PageRequest(limit=500).limit, PageRequest(limit=0).limit)\n"
            "print(hasattr(PageRequest(), 'offset'))\n"
            "print(Page(items=['a'], next_cursor=None).items[0])\n"
            "try:\n"
            "    decode_cursor('nope')\n"
            "except ValueError:\n"
            "    print('bozuk')\n"
        )
        out = subprocess.run([sys.executable, "-c", code], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.stdout.split(), ["2026-01-01T00:00:00Z", "id-1", "100", "20", "False", "a", "bozuk"], out.stderr)


class ClientShape(unittest.TestCase):
    """issue #13: infra istemci şekli (dosya rolleri, iç yön, boy), core'da sağlayıcı hataları ve Retry-After."""

    HELPER = "def _wait(v):\n    if not v:\n        return None\n    n = float(v)\n    return max(n, 0)\n"

    def warns(self, p, code):
        return [w for w in p.check()[1] if w[0] == code and w[1].startswith("infra/")]

    def test_traits_scaffold_role_files_and_check_is_clean(self):
        p = Proj(std="backend", profile="sql")
        made = lay.scaffold(p.root, "infra", "mailer", None, "first", "posta gönderir", ("parse", "credentials"))
        self.assertTrue(any(m.endswith("infra/mailer/credentials.py") for m in made), made)
        self.assertIn("kimlik doğrulama", (p.root / "src/app/infra/mailer/credentials.py").read_text().lower())
        errors, warns = p.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] in ("A4", "SZ", "CR")], warns)
        for layer, name, kind, traits in (("infra", "feed", None, ("bogus",)), ("features", "orders", None, ("parse",)),
                                          ("infra", "storage", None, ("parse",)), ("infra", "logs", "telemetry", ("parse",))):
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(p.root, layer, name, kind, "first", None, traits)
        lay.scaffold(p.root, "infra", "storage", "client", "first", None, ("parse",))   # veri adı ama açık istemci
        self.assertTrue((p.root / "src/app/infra/storage/parse.py").is_file())

    def test_shape_order_size_and_errors_warn(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("infra", "storage", "client")   # veri adı taşısa da istemci: denetlenir
        p.write("src/app/infra/storage/helpers.py", "class S3Error(Exception):\n    pass\n")
        p.write("src/app/infra/storage/parse.py", "from .client import StorageClient\n")
        p.write("src/app/infra/storage/types.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .client import X\n"
                + "\n".join(f"x{i} = {i}" for i in range(201)) + "\n")
        p.write("src/app/infra/storage/errors.py", "from app.infra.storage import StorageClient\n")
        p.write("src/app/infra/storage/verify.py", "class BadSignature(ValueError):\n    pass\n")
        a4 = [m for _, _, m in self.warns(p, "A4")]
        self.assertTrue(any("şekil dışı dosya: helpers.py" in m for m in a4), a4)
        ters = [w for w in self.warns(p, "A4") if "yön ters" in w[2]]
        self.assertEqual(sorted(w[1] for w in ters), ["infra/storage/errors.py", "infra/storage/parse.py"], ters)   # TYPE_CHECKING sayılmaz
        self.assertEqual([w[1] for w in self.warns(p, "SZ")], ["infra/storage/types.py"])
        self.assertEqual([w[2].split(":")[0] for w in self.warns(p, "CR")], ["S3Error"])   # şekil dışı dosyada da; verify.py değil
        (p.root / "src/app/infra/storage/client.py").unlink()
        self.assertTrue(any("zorunlu dosya yok: client.py" in m for _, _, m in self.warns(p, "A4")))
        p.write("src/app/infra/legacy/repos/users.py", "")   # depo taşıyan paket veri paketidir: şekil yok, CR var
        p.write("src/app/infra/legacy/notes.py", "class LegacyError(Exception):\n    pass\n")
        self.assertFalse([w for w in p.check()[1] if w[0] == "A4" and ("database" in w[1] or "legacy" in w[1])])
        self.assertTrue([w for w in self.warns(p, "CR") if "legacy" in w[1]])
        p.write("src/app/infra/llm/models/names.py", "")   # models/ tek başına veri işareti değil
        p.write("src/app/infra/llm/client.py", "")
        self.assertTrue([w for w in self.warns(p, "A4") if w[1] == "infra/llm"])

    def test_duplicate_helper_and_retry_after_parsing(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("infra", "mailer")
        p.scaffold("infra", "feed")
        p.write("src/app/infra/mailer/parse.py", self.HELPER)
        self.assertEqual(self.warns(p, "CR"), [])   # tek pakette
        method = "class C:\n    def _delay(self, value):\n        if not value:\n            return None\n" \
                 "        k = float(value)\n        return max(k, 0)\n"
        p.write("src/app/infra/feed/parse.py", method)   # metot, farklı adlar: aynı gövde
        cr = self.warns(p, "CR")
        self.assertEqual(len(cr), 1, cr)
        self.assertIn("src/app/infra/", cr[0][2])
        p.write("src/app/infra/feed/client.py", "def wait(r):\n    return r.headers.get('Retry-After')\n")
        self.assertTrue(any("Retry-After" in m for _, _, m in self.warns(p, "CR")))
        p.write("src/app/infra/feed/client.py", "from app.core.retry import retry_after\n\ndef wait(r, now):\n"
                "    return retry_after(r.headers.get('Retry-After'), now)\n")
        p.write("src/app/infra/feed/types.py", "HEADER = 'Retry-After'\n")   # paket core.retry kullanıyor: sus
        self.assertFalse(any("Retry-After başlığı" in m for _, _, m in self.warns(p, "CR")))
        p.write("src/app/infra/feed/parse.py", "class C:\n    def _get(self, path):\n        r = self.http.get(path)\n"
                "        r.raise_for_status()\n        return r.json()\n")
        p.write("src/app/infra/mailer/parse.py", "class D:\n    def _fetch(self, url):\n        r = self.http.get(url)\n"
                "        r.raise_for_status()\n        return r.json()\n")
        self.assertEqual(self.warns(p, "CR"), [])   # self kullanan metot core'a taşınamaz

    def test_old_project_gets_retry_and_provider_note(self):
        p = Proj(std="backend", profile="sql")
        (p.root / "src/app/core/retry.py").unlink()
        errs = p.root / "src/app/core/errors.py"
        errs.write_text(errs.read_text().split("class ProviderError")[0])
        made = p.scaffold("infra", "mailer")
        self.assertTrue((p.root / "src/app/core/retry.py").is_file())
        self.assertTrue(any("ProviderError" in m for m in made), made)
        p.write("src/app/infra/mailer/errors.py", "class MailError(Exception):\n    pass\n")
        self.assertIn("projede yok", self.warns(p, "CR")[0][2])

    def test_mapped_layout_skips_shape_but_keeps_cr(self):
        p = Proj(std="backend", profile="sql")
        p.write("src/app/clients/mail.py", "class MailError(Exception):\n    pass\n")
        cfg = lay.load(p.root)
        man = cfg.manifest_file if hasattr(cfg, "manifest_file") else p.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + "layout: mapped\nmap:\n  - \"clients/{name}.py infra/{name}/sender.py\"\n")
        warns = p.check()[1]
        self.assertFalse([w for w in warns if w[0] == "A4" and "infra/mail" in w[1] + w[2]], warns)
        self.assertTrue([w for w in warns if w[0] == "CR" and "MailError" in w[2]], warns)
        with self.assertRaises(lay.LayoutError):
            lay.scaffold(p.root, "infra", "feed", None, "first", None, ("parse",))

    def test_every_backend_template_passes_d3(self):
        p = Proj(std="backend", profile="sql")
        cfg = lay.load(p.root)
        for layer, kind in (("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"), ("infra", "client"),
                            ("infra", "database"), ("infra", "telemetry")):
            with self.subTest(layer=layer, kind=kind):
                files = {f"{layer}/{k}": v for k, v in lay.templates(cfg, layer, kind, "demo", ()).items()}
                self.assertEqual(lay.docstring_violations(cfg, files), [])
        for surface in sorted((PKG / "standards/backend/surfaces").iterdir()):
            with self.subTest(surface=surface.name):
                files = {f"interface/{k}": v for k, v in lay.templates(cfg, "interface", None, surface.name, ()).items()}
                self.assertEqual(lay.docstring_violations(cfg, files), [])

    def test_d3_escaped_newline_on_one_line_is_fine_and_mapped_is_skipped(self):
        one = '"""Satırları \\n ile böler."""\n\nimport os\n'
        self.assertEqual(lay.docstring_violations(None, {"a.py": one}), [])
        p = Proj(std="backend", profile="sql")
        p.write("src/app/core/__init__.py", '"""\nTek.\n"""\nimport os\n')
        self.assertIn("D3", p.rules())
        man = p.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + 'layout: mapped\nmap:\n  - "clients/{name}.py infra/{name}/sender.py"\n')
        self.assertNotIn("D3", p.rules())

    PROBE = (
        "import json, sys\n"
        "from dataclasses import replace\n"
        "from app.config.checks import ensure_production, production_problems\n"
        "from app.config.settings import Settings, SettingsError\n"
        "out = {}\n"
        "for name, values in json.loads(sys.argv[1]).items():\n"
        "    s = replace(Settings(), **values)\n"
        "    try:\n"
        "        ensure_production(s)\n"
        "        raised = ''\n"
        "    except SettingsError as e:\n"
        "        raised = str(e)\n"
        "    out[name] = [production_problems(s), raised]\n"
        "print(json.dumps(out))\n"
    )

    def test_production_gate_template_behaviour(self):
        p = Proj(std="backend", profile="sql")
        f = p.root / "src/app/config/settings.py"
        f.write_text(f.read_text().replace(
            '    log_level: str = "INFO"\n',
            '    log_level: str = "INFO"\n    session_secret: str = field(default="dev-secret", repr=False)\n'
            '    api_key: str = field(default="", repr=False)\n    signing_key: str | None = field(default=None, repr=False)\n'
            '    hook_token: str = field(default="", repr=False)\n').replace("import MISSING, dataclass, fields", "import MISSING, dataclass, field, fields"))
        good = "a1b2c3d4" * 8
        ok = {"app_env": "production", "session_secret": good + "1", "api_key": "Zk9xxxQ" + "a" * 40, "signing_key": good + "3", "hook_token": good + "4"}
        cases = {
            "dev": {},
            "ok": ok,
            "bad": {**ok, "session_secret": "dev-secret", "api_key": "kisa", "signing_key": None, "hook_token": "change-me-" + good},
            "same": {**ok, "api_key": good, "hook_token": good},
            "staging": {**ok, "app_env": "staging", "session_secret": "dev-secret"},
            "typo": {**ok, "app_env": "prod", "session_secret": "dev-secret"},
            "cased": {**ok, "app_env": " Production ", "session_secret": "dev-secret"},
        }
        env = {**os.environ, "PYTHONPATH": str(p.root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        res = subprocess.run([sys.executable, "-c", self.PROBE, json.dumps(cases)], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got["dev"], [[], ""])
        self.assertEqual(got["ok"], [[], ""])                                # "xxx" içeren uzun rastgele sır yer tutucu sayılmaz
        self.assertEqual(sorted(x.split(":")[0] for x in got["bad"][0]), ["API_KEY", "HOOK_TOKEN", "SESSION_SECRET", "SIGNING_KEY"])
        self.assertIn("SIGNING_KEY: boş", got["bad"][0])                     # str | None: None sırsızdır
        self.assertTrue(got["bad"][1].startswith("production ayarları güvenli değil"))
        self.assertTrue(any("API_KEY, HOOK_TOKEN: aynı değer" in x for x in got["same"][0]))
        self.assertTrue(got["staging"][0] and got["staging"][1] == "")       # staging yalnız uyarır
        self.assertEqual(got["typo"][0], ["APP_ENV: bilinmeyen ortam, development/staging/production olmalı"])
        self.assertTrue(got["typo"][1])                                      # bilinmeyen ortam açılmaz
        self.assertTrue(got["cased"][1])                                     # büyük harf ve boşluk normalize edilir
        for problems, raised in got.values():                                # değer hiçbir iletiye girmez
            for text in [*problems, raised]:
                self.assertNotIn(good, text)
                self.assertNotIn("dev-secret", text)

    def test_pg_warns_when_secret_fields_have_no_production_gate(self):
        p = Proj(std="backend", profile="sql")
        pg = lambda: [m for r, _, m in p.check()[0] + p.check()[1] if r == "PG"]
        self.assertEqual(pg(), [])                                          # sır alanı yok
        f = p.root / "src/app/config/settings.py"
        f.write_text(f.read_text().replace('    log_level: str = "INFO"\n', '    log_level: str = "INFO"\n    session_secret: str = "x"\n'))
        self.assertEqual(pg(), [])                                          # şablonun kapısı bağlı
        b = p.root / "src/app/bootstrap.py"
        b.write_text(b.read_text().replace("    ensure_production(settings)", "    pass"))
        self.assertTrue(pg() and "session_secret" in pg()[0] and '"x"' not in pg()[0], pg())
        b.write_text(b.read_text().replace("    pass", "    ensure_production(settings)"))
        c = p.root / "src/app/config/checks.py"
        c.write_text("def production_problems(:\n")                         # bozuk dosya çökertmez, D0 bildirir
        self.assertEqual(pg(), [])
        c.unlink()
        self.assertTrue(pg(), pg())

    def test_pg_binds_secret_fields_to_a_process(self):
        p = Proj(std="backend", profile="sql")
        f = p.root / "src/app/config/settings.py"
        f.write_text(f.read_text().replace(
            '    log_level: str = "INFO"\n',
            '    log_level: str = "INFO"\n    session_secret: str = "x"\n    api_key: str = "y"\n'))
        pg = lambda: [m for r, _, m in p.check()[0] + p.check()[1] if r == "PG"]
        self.assertEqual(pg(), [])
        sysf = p.root / "arch/system.yaml"
        sysf.write_text("processes:\n  api: {runs: [interface/api]}\n  worker: {runs: [worker]}\n")
        self.assertTrue(any("secrets listesi taşımıyor" in m and "session_secret" in m for m in pg()), pg())
        sysf.write_text(
            "processes:\n  api: {runs: [interface/api], secrets: [session_secret]}\n"
            "  worker: {runs: [worker], secrets: [nope]}\n")
        text = " ".join(pg())
        self.assertIn("api_key", text)
        self.assertIn("nope", text)
        sysf.write_text("processes:\n  api: {runs: [interface/api], secrets: [session_secret, api_key]}\n")
        self.assertEqual(pg(), [])
        env = {**os.environ, "PYTHONPATH": str(p.root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        probe = (
            "import json\nfrom dataclasses import replace\n"
            "from app.config.checks import production_problems\n"
            "from app.config.settings import Settings\n"
            "s = replace(Settings(), app_env='production')\n"
            "print(json.dumps(production_problems(s, {'api_key'})))\n"
        )
        res = subprocess.run([sys.executable, "-c", probe], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertTrue(any(x.startswith("API_KEY") for x in got), got)
        self.assertFalse(any("SESSION" in x for x in got), got)

    def test_dg_warns_only_when_debug_is_unchecked(self):
        p = Proj(std="backend", profile="sql")
        env = {**os.environ, "PYTHONPATH": str(p.root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        probe = (
            "import json\nfrom dataclasses import replace\n"
            "from app.config.checks import production_problems\n"
            "from app.config.settings import Settings\n"
            "base = dict(app_env='production')\n"
            "out = {\n"
            "  'on': production_problems(replace(Settings(), **base, debug=True), set()),\n"
            "  'off': production_problems(replace(Settings(), **base, debug=False)),\n"
            "  'dev': production_problems(replace(Settings(), debug=True)),\n"
            "  'word': production_problems(replace(Settings(), **base, debug='true'), set()),\n"
            "}\n"
            "print(json.dumps(out))\n"
        )
        res = subprocess.run([sys.executable, "-c", probe], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertTrue(any(x.startswith("DEBUG") for x in got["on"]), got["on"])
        self.assertFalse(any(x.startswith("DEBUG") for x in got["off"]), got["off"])
        self.assertEqual(got["dev"], [])
        self.assertTrue(any(x.startswith("DEBUG") for x in got["word"]), got["word"])
        dg = lambda: [m for r, _, m in p.check()[0] + p.check()[1] if r == "DG"]
        f = p.root / "src/app/config/settings.py"
        f.write_text(f.read_text().replace("    debug: bool = False            # production'da True olamaz (DG); sır alanı değildir\n", ""))
        self.assertEqual(dg(), [])
        f.write_text(f.read_text().replace('    log_level: str = "INFO"\n', '    log_level: str = "INFO"\n    debug: bool = False\n'))
        self.assertEqual(dg(), [])
        c = p.root / "src/app/config/checks.py"
        c.write_text(c.read_text().replace("debug", "trace"))
        self.assertTrue(dg() and "Settings.debug" in dg()[0], dg())
        man = p.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + 'layout: mapped\nmap:\n  - "clients/{name}.py infra/{name}/sender.py"\n')
        self.assertEqual(dg(), [])

    def test_ex_warns_on_silent_broad_except(self):
        ex = lambda src: [m for r, _, m in sorted(lay.except_warnings({"infra/x/a.py": src})) if r == "EX"]
        self.assertEqual(len(ex("try:\n    f()\nexcept Exception:\n    pass\n")), 1)            # sessiz
        self.assertEqual(len(ex("try:\n    f()\nexcept:\n    x = 1\n")), 1)                     # çıplak
        self.assertEqual(len(ex("try:\n    f()\nexcept (OSError, Exception):\n    pass\n")), 1)
        self.assertEqual(ex("try:\n    f()\nexcept Exception:\n    log.exception('x')\n"), [])  # kaydediyor
        self.assertEqual(ex("try:\n    f()\nexcept Exception as e:\n    raise Boom() from e\n"), [])
        self.assertEqual(ex("try:\n    f()\nexcept Exception:   # noqa: BLE001 — hazır değil\n    return False\n"), [])
        self.assertEqual(ex("try:\n    f()\nexcept OSError:\n    pass\n"), [])                  # dar yakalama serbest
        self.assertEqual(ex("def f(:\n"), [])                                                   # bozuk dosya çökertmez

    def test_ew_worker_swallow_is_error_and_noqa_does_not_exempt(self):
        src = "try:\n    f()\nexcept Exception:\n    pass\n"
        err, warn = lay.except_violations({"worker/app.py": src})
        self.assertTrue(any(r == "EW" for r, _, _ in err), err)
        self.assertEqual(warn, [])
        src2 = "try:\n    f()\nexcept Exception:  # noqa: BLE001 — x\n    pass\n"
        err2, _ = lay.except_violations({"worker/app.py": src2})
        self.assertTrue(any(r == "EW" for r, _, _ in err2), err2)
        logged = "try:\n    f()\nexcept Exception:\n    log.exception('x')\n"
        self.assertEqual(lay.except_violations({"worker/app.py": logged})[0], [])

    def test_ph_rejects_sha256_password_hash_and_accepts_argon2(self):
        red = {"lib/credentials/hashing.py": "import hashlib\ndef hash_password(p):\n    return hashlib.sha256(p.encode()).hexdigest()\n"}
        self.assertTrue(any(r == "PH" for r, _, _ in lay.password_violations(red)), red)
        green = {"lib/credentials/hashing.py": "from argon2 import PasswordHasher\ndef hash_password(p):\n    return PasswordHasher().hash(p)\n"}
        self.assertEqual(lay.password_violations(green), [])

    def test_sql_concat_is_c1(self):
        red = {"features/x/service.py": "def f(q):\n    db.execute(f'SELECT {q}')\n"}
        self.assertTrue(any(r == "C1" for r, _, _ in lay.sql_concat_violations(red)))
        green = {"features/x/service.py": "def f(q):\n    db.execute('SELECT id FROM t WHERE q = :q', {'q': q})\n"}
        self.assertEqual(lay.sql_concat_violations(green), [])

    def test_retry_after_parser(self):
        import types
        errors = types.ModuleType("app.core.errors")
        for name in ("ProviderError", "RateLimited", "Unavailable"):
            setattr(errors, name, type(name, (Exception,), {}))
        saved = {k: sys.modules.get(k) for k in ("app", "app.core", "app.core.errors")}
        sys.modules["app"] = types.ModuleType("app")
        sys.modules["app.core"] = types.ModuleType("app.core")
        sys.modules["app.core.errors"] = errors
        ns: dict = {}
        try:
            exec((PKG / "standards/backend/template/src/core/retry.py").read_text(encoding="utf-8"), ns)   # şablon, paket değil
        finally:
            for key, mod in saved.items():
                if mod is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = mod
        ra = ns["retry_after"]
        from datetime import datetime, timezone
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(ra("120", now), 120.0)
        self.assertEqual(ra("Thu, 01 Jan 2026 00:01:00 GMT", now), 60.0)
        self.assertEqual(ra("Wed, 31 Dec 2025 00:00:00 GMT", now), 0.0)
        self.assertEqual(ra("120", now, cap=30), 30.0)
        for bad in (None, "", "-5", "1.5", "inf", "nan", "soon", "+5", "120, 60"):
            self.assertIsNone(ra(bad, now), bad)
        self.assertEqual(ra("9" * 5000, now), 1e9)
        self.assertEqual(ra("0000000000120", now), 120.0)
        with self.assertRaises(ValueError):
            ra("120", datetime(2026, 1, 1))


class HttpKernel(unittest.TestCase):
    """issue #11: çekirdek feature bilmez; security yapı taşları; yüzey deps.py; websocket kapanış kodu tek tablodan."""

    def test_kernel_importing_feature_warns_and_surface_deps_is_allowed(self):
        p = Proj(std="backend", profile="sql")
        for f in ("security/__init__.py", "security/bearer.py", "security/signature.py"):
            self.assertTrue((p.root / "src/app/interface/http" / f).is_file(), f)
        self.assertTrue((p.root / "src/app/interface/http/api/deps.py").is_file())
        lay.scaffold(p.root, "interface", "admin", None, "first")
        self.assertTrue((p.root / "src/app/interface/http/admin/deps.py").is_file())
        self.assertTrue((p.root / "src/app/features/identity/service.py").is_file())
        imp = "from app.features.identity import IdentityService\n"
        p.write("src/app/interface/http/api/deps.py", imp)   # yüzey: serbest
        errors, warns = p.check()
        self.assertFalse([e for e in errors if e[0] in ("A4", "B2")], errors)
        self.assertFalse([w for w in warns if w[0] == "B2"], warns)
        p.write("src/app/interface/http/security/bearer.py", imp)
        p.write("src/app/interface/http/middleware/audit.py", imp)
        b2 = [w for w in p.check()[1] if w[0] == "B2"]
        self.assertEqual(sorted(w[1] for w in b2), ["interface/http/middleware/audit.py", "interface/http/security/bearer.py"], b2)
        self.assertIn("interface/http/api/deps.py", b2[0][2])

    def test_http_door_keeps_its_package_name_and_migrate_dry_run_writes_nothing(self):
        self.assertEqual(lay.pkg_of("interface/http/api/routes/x.py"), "api")
        self.assertEqual(lay.pkg_of("interface/http/server.py"), "http")
        self.assertEqual(lay.pkg_of("interface/cli/commands/x.py"), "cli")
        self.assertEqual(lay.pkg_of("interface/events/topics/x.py"), "events")
        p = Proj(std="backend", profile="sql")
        old = p.root / "src/app/interface/admin"
        old.mkdir()
        (old / "__init__.py").write_text("from app.interface.admin import door\n")
        (old / "app.py").write_text("HANDLERS = []\n")
        notes = lay.migrate(p.root, True)
        self.assertTrue(any("admin" in n for n in notes), notes)
        self.assertTrue((old / "__init__.py").is_file())
        self.assertFalse((p.root / "src/app/interface/http/admin").exists())
        both = p.root / "src/app/interface/http/admin"
        both.mkdir()
        notes = lay.migrate(p.root, False)
        self.assertTrue(any("hem eski yerde" in n for n in notes), notes)
        self.assertTrue((old / "__init__.py").is_file())

    def test_security_and_close_code_templates(self):
        base = PKG / "standards/backend/surfaces/http"
        ns: dict = {}
        exec((base / "security/bearer.py").read_text(encoding="utf-8"), ns)
        exec((base / "security/signature.py").read_text(encoding="utf-8"), ns)
        bearer, valid = ns["bearer"], ns["valid_hmac"]
        self.assertEqual(bearer("Bearer abc"), "abc")
        for bad in (None, "", "Basic abc", "Bearer ", "Bearer", "Bearer a b"):
            self.assertIsNone(bearer(bad), bad)
        import hashlib
        import hmac
        sig = hmac.new(b"k", b"body", hashlib.sha256).hexdigest()
        self.assertTrue(valid(b"k", b"body", sig) and valid(b"k", b"body", "sha256=" + sig.upper()))
        for args in ((b"k", b"x", sig), (b"", b"body", sig), (b"k", b"body", None), (b"k", b"body", "ğ")):
            self.assertFalse(valid(*args), args)
        tree = ast.parse((base / "errors.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "close_code")
        ns = {"STATUS": {"orders_not_found": 404, "boom": 503}}
        exec(compile(ast.Module([fn], []), "errors.py", "exec"), ns)
        self.assertEqual([ns["close_code"](c) for c in ("orders_not_found", "boom", "unknown")], [4404, 1011, 1011])


class Resources(unittest.TestCase):
    """issue #15: arch/resources.yaml (niyet) kodla, örnek ortam dosyasıyla ve karar kaydıyla karşılaştırılır (RS);
    layout system zinciri gösterir. Kayıt yoksa denetim yok."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        for name in ("mailer", "authsaas"):
            self.p.scaffold("infra", name, "client")
        settings = self.p.root / "src/app/config/settings.py"
        settings.write_text(settings.read_text().replace('    log_level: str = "INFO"\n',
                            '    log_level: str = "INFO"\n    database_url: str\n    mail_token: str = ""\n    auth_key: str = ""\n'))
        self.p.write(".env.example", "DATABASE_URL=postgres://x\nAUTH_KEY=\n")
        subprocess.run(["git", "init", "-q"], cwd=self.p.root, check=True)

    def rs(self):
        return sorted((w[1], w[2]) for w in self.p.check()[1] if w[0] == "RS")

    def test_no_record_no_check_and_system_prints_draft(self):
        self.assertEqual(self.rs(), [])
        out = self.p.cli("system")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("\n  mailer\n", out.stdout)
        self.assertNotIn("telemetry", out.stdout)   # süreç kurulumu kaynak sayılmaz

    def test_record_drift(self):
        self.p.write("arch/resources.yaml", """resources:
  db: {kind: postgres, via: database, env: [DATABASE_URL]}
  mailer: {kind: email-api, via: mailer, env: [MAIL_TOKEN, MAIL_FROM]}
  authsaas: {kind: saas-api, via: authsaas, env: [AUTH_KEY], status: removed}
  cache: {kind: redis, via: cache, env: [redis_url], colour: red}
""")
        text = "\n".join(f"{a}: {b}" for a, b in self.rs())
        for part in ("mailer: kayıttaki ortam anahtarını kod okumuyor: MAIL_FROM",
                     "mailer: bağlantı anahtarı örnek ortam dosyasında yok: MAIL_TOKEN, MAIL_FROM",
                     "authsaas kaldırıldı ama infra/authsaas paketi duruyor",
                     "authsaas kaldırıldı ama kod hâlâ okuyor: AUTH_KEY (config/settings.py)",
                     "authsaas kaldırıldı ama örnek ortam dosyasında duruyor: AUTH_KEY",
                     "authsaas kaldırıldı ama kararı bağlı değil",
                     "cache: bilinmeyen alan colour",
                     "cache: env büyük harfli",
                     "cache: via infra/cache envanterde ya da planned'da yok"):
            self.assertIn(part, text)
        self.assertNotIn("db:", text)
        self.assertNotIn("infra/authsaas: hiçbir", text)   # kaldırılan kaynağın paketi ayrıca 'bağsız' sayılmaz
        self.assertNotIn("infra/telemetry", text)
        self.p.write("deploy/docker/compose.development.yaml", "services:\n  postgres:\n    image: postgres:16\n    ports:\n      - \"5432:5432\"\n")
        out = self.p.cli("system", "--resource", "db")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("compose  postgres (deploy/docker/compose.development.yaml: 5432:5432)", out.stdout)
        self.assertIn("sapma yok", out.stdout)
        self.assertNotEqual(self.p.cli("system", "--resource", "yok").returncode, 0)

    def test_unbound_package_and_decision_link(self):
        self.p.write("arch/resources.yaml", "resources:\n  db: {kind: postgres, via: database, env: [DATABASE_URL]}\n"
                                            "  authsaas: {via: authsaas, status: removed, decision: kimlik}\n")
        rs = self.rs()
        self.assertIn(("infra/mailer", "hiçbir kaynağa bağlı değil: arch/resources.yaml'a kaynağını yaz (via: mailer) (uyarı)"), rs)
        self.assertTrue(any("kararı arch/decisions.yaml'da yok ya da geçerli değil (açık, yerine geçilmiş): kimlik" in m for _, m in rs), rs)
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi, status: superseded}\n")
        self.assertTrue(any("kararı arch" in m for _, m in self.rs()))   # yerine geçilmiş karar bağ değildir
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi}\n")
        self.assertFalse(any("kararı" in m for _, m in self.rs()))
        for text, msg in (("resources: [db]\n", "resources bir eşleme olmalı (ad: {kind, via, env}) (uyarı)"),
                          ("- a\n", "kök bir eşleme olmalı: resources: {ad: {kind, via, env}} (uyarı)"),
                          ("resources:\n  db: {via: database}\nresources:\n  x: {via: x}\n",
                           "resources anahtarı birden çok kez yazılmış; tek resources: altında birleştir (uyarı)"),
                          ("resources:\n  db: {via: database}\n  db: {via: mailer}\n", "aynı kaynak birden çok kez yazılmış: db (uyarı)")):
            self.p.write("arch/resources.yaml", text)
            self.assertEqual([m for _, m in self.rs()], [msg], text)

    def test_provider_swap_keeps_shared_package(self):
        """Sağlayıcı değişir, paket ve anahtar kalır: kaldırılan kaynak etkin olanın paketini sildirmez."""
        self.p.write(".env.example", "DATABASE_URL=x\nMAIL_TOKEN=\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: e-posta sağlayıcı, choice: yeni}\n")
        self.p.write("arch/resources.yaml", """resources:
  db: {kind: postgres, via: database, env: [DATABASE_URL]}
  mail: {kind: email-api, via: mailer, env: [MAIL_TOKEN]}
  oldmail: {kind: email-api, via: mailer, env: [MAIL_TOKEN], status: removed, decision: e-posta sağlayıcı}
  auth: {kind: saas-api, via: authsaas, env: [AUTH_KEY], status: gone}
""")
        msgs = [m for _, m in self.rs()]
        self.assertFalse([m for m in msgs if m.startswith("oldmail")], msgs)
        self.assertIn("auth: status 'gone' geçersiz; active ya da removed (uyarı)", msgs)
        self.assertFalse([m for m in msgs if "infra/authsaas" in m or "hiçbir" in m], msgs)   # geçersiz satır da paketi bağlar

    def test_duplicate_scan_is_scoped_to_resources_block(self):
        dup = lay.resources().duplicates
        self.assertEqual(dup("resources:\n  db:\n    via: database\n    env:\n      - DATABASE_URL\n  db:\n    via: mailer\n"), ["db"])
        self.assertEqual(dup('resources:\n  "db": {via: a}\n  db: {via: b}\n'), ["db"])
        self.assertEqual(dup("resources:\n  db: {via: a}\n  mail: {via: b}\nnotes:\n  db: ana\n"), [])
        self.assertEqual(dup("meta:\n  owner: me\nresources:\n  owner: {via: a}\n"), [])
        self.assertEqual(dup("resources:\n  -db: {via: a}\n  -db: {via: b}\n  x:\n    - y: 1\n    - y: 2\n"), ["-db"])
        self.p.write("arch/resources.yaml", "resources:\n  db: {kind: a,\n    via: database}\n")
        self.assertTrue(any("tek satırda yazılır" in m for _, m in self.rs()))
        (self.p.root / "arch/resources.yaml").write_text("\ufeffresources:\n  db: {via: database}\n", encoding="utf-8")
        self.assertFalse(any("infra/database" in w for w, _ in self.rs()))   # BOM'lu kayıt okunur
        (self.p.root / "arch/resources.yaml").write_bytes(b"resources:\n  db: {via: database, note: \"caf\xe9\"}\n")
        self.assertTrue(any("okunamadı" in m for _, m in self.rs()))   # UTF-8 dışı bayt check'i düşürmez
        self.p.write("arch/resources.yaml", "# eski {not\nresources:\n  db: {via: database}\n   bad: x\n")
        self.assertFalse(any("tek satırda" in m for _, m in self.rs()))   # yorumdaki { ipucu doğurmaz
        self.p.write("arch/resources.yaml", "---\nresources:\n  mail: {kind: email-api, via: [mailer]}\n  db: {via: database, env: [DATABASE_URL]}\n"
                                            "  authsaas: {via: authsaas, status: removed, decision: kimlik}\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi, status: Superseded}\n")
        msgs = [m for _, m in self.rs()]
        self.assertFalse([m for m in msgs if m.startswith("mail:")], msgs)   # liste via geçerlidir (system.yaml biçimi)
        self.assertFalse([m for m in msgs if "okunamadı" in m or "hiçbir" in m], msgs)   # --- soyulur; liste via paketi bağlar
        self.assertTrue([m for m in msgs if "kararı arch" in m], msgs)   # büyük harfli durum da yerine geçilmiş sayılır

    def test_doc_example_parses(self):
        text = (PKG / "docs/arch-files.md").read_text(encoding="utf-8")
        block = text[text.index("## arch/resources.yaml"):]
        block = block[block.index("```yaml") + 7:]
        self.p.write("arch/resources.yaml", block[:block.index("```")])
        self.assertFalse([m for _, m in self.rs() if "okunamadı" in m or "bilinmeyen" in m or "eşleme" in m])


class DecisionIds(unittest.TestCase):
    """Karar kimliği (id: D-0001) ve tek yönlü kaynak bağı (kararın resources alanı)."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        self.p.scaffold("infra", "mailer")
        subprocess.run(["git", "init", "-q"], cwd=self.p.root, check=True)

    def dc(self):
        errs, warns = self.p.check()[:2]
        return sorted(e[2] for e in errs if e[0] == "DC"), sorted(w[2] for w in warns if w[0] == "DC")

    def test_bad_and_duplicate_ids_are_errors(self):
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: a, choice: x, id: D-0001}\n"
                                            "  - {subject: b, choice: y, id: D-0001}\n  - {subject: c, choice: z, id: 7}\n"
                                            "  - {subject: d, choice: w, superseded_by: D-0099}\n  - {subject: e, id: }\n")
        errs, warns = self.dc()
        self.assertTrue(any("D-0001 iki kararda" in e and "D-0002" in e for e in errs), errs)
        self.assertTrue(any("'7' geçersiz" in e for e in errs), errs)
        self.assertTrue(any("e: id '' geçersiz" in e for e in errs), errs)   # boş kimlik de hata (migrate ile aynı)
        self.assertTrue(any("superseded_by D-0099" in w for w in warns), warns)
        self.assertIn("DC (karar kimliği) tabana girmez", self.p.cli("check").stdout)

    def test_migrate_assigns_ids_and_moves_link(self):
        self.p.write("arch/decisions.yaml", "# kararlar\ndecisions:\n  - {subject: e-posta, choice: kaldır, id: D-0003}   # not\n"
                                            "  - subject: kimlik\n    choice: kendi\n")
        self.p.write("arch/system.yaml", "resources:\n  mail: {kind: email-api, via: mailer, status: removed, decision: e-posta}\n")
        self.assertTrue(any("kaynak satırı karar taşımaz" in w[2] for w in self.p.check()[1] if w[0] == "RS"))
        before = (self.p.root / "arch/decisions.yaml").read_text()
        self.assertEqual(self.p.cli("migrate", "--dry-run").returncode, 0)
        self.assertEqual((self.p.root / "arch/decisions.yaml").read_text(), before)
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("D-0004 kimlik", out.stdout)
        dec = (self.p.root / "arch/decisions.yaml").read_text()
        self.assertIn("{subject: e-posta, choice: kaldır, id: D-0003, resources: [mail]}   # not", dec)
        self.assertIn("  - subject: kimlik\n    choice: kendi\n    id: D-0004\n", dec)
        self.assertNotIn("decision", (self.p.root / "arch/system.yaml").read_text())
        rs = [w[2] for w in self.p.check()[1] if w[0] == "RS"]
        self.assertFalse(any("kararı bağlı değil" in m or "karar taşımaz" in m for m in rs), rs)
        self.assertEqual(self.dc(), ([], []))
        self.assertIn("taşınacak bir şey yok", self.p.cli("migrate").stdout)

    def test_migrate_reads_fields_not_text(self):
        """Tırnak içindeki #, id: ve yorumdaki } yazımı şaşırtmaz; ikinci koşu bir şey yapmaz."""
        body = ("decisions:\r\n  - {subject: a, why: \"C# dili\", id: D-0001}\r\n"
                "  - {subject: b, why: \"user id: taşınır\", superseded_by: D-0001}\r\n"
                "  - {subject: c, choice: \"#genel\"}  # bkz {x}\r\n"
                "  - {subject: d, choice: x}\r\n      # girintili not\r\n")
        (self.p.root / "arch/decisions.yaml").write_bytes(body.encode())
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("D-0002 b, D-0003 c, D-0004 d", out.stdout)
        dec = (self.p.root / "arch/decisions.yaml").read_bytes().decode()
        self.assertIn('  - {subject: a, why: "C# dili", id: D-0001}\r\n', dec)
        self.assertIn('  - {subject: c, choice: "#genel", id: D-0003}  # bkz {x}\r\n', dec)
        self.assertEqual(dec.count("\r\n"), body.count("\r\n"))
        self.assertIn("taşınacak bir şey yok", self.p.cli("migrate").stdout)
        self.assertEqual(self.dc(), ([], []))

    def test_migrate_writes_nothing_when_a_step_fails_and_skips_links_on_duplicate_ids(self):
        self.p.write("arch/resources.yaml", "resources:\n  mail: {kind: email-api, via: mailer, status: removed, decision: b}\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: a, choice: x,\n     why: y}\n")
        res = self.p.cli("migrate")
        self.assertEqual(res.returncode, 2)
        self.assertTrue((self.p.root / "arch/resources.yaml").exists())   # yarım taşıma yok
        self.assertFalse((self.p.root / "arch/system.yaml").exists())
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: a, id: D-0001}\n  - {subject: b, id: D-0001}\n")
        out = self.p.cli("migrate")
        self.assertIn("elle: mail: karar kimlikleri bozuk", out.stdout)
        self.assertNotIn("resources", (self.p.root / "arch/decisions.yaml").read_text())
        self.assertIn("decision: b", (self.p.root / "arch/system.yaml").read_text())

    def test_link_to_superseded_decision_is_flagged(self):
        self.p.write("arch/system.yaml", "resources:\n  mail:   # eski {ses}\n    kind: email-api\n    via: mailer\n"
                                          "    status: removed\n    decision: e-posta\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: e-posta, choice: kaldır, status: superseded, id: D-0001}\n")
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("uyarı: D-0001 e-posta açık ya da yerine geçilmiş", out.stdout)
        self.assertNotIn("decision", (self.p.root / "arch/system.yaml").read_text())
        rs = [w[2] for w in self.p.check()[1] if w[0] == "RS"]
        self.assertTrue(any("bağlayan karar geçerli değil" in m for m in rs), rs)

    def test_migrate_round_two_cases(self):
        """Geçerli karar yeğlenir; kesme işareti tırnak değil; geniş girinti; son alan temiz silinir; boş id reddedilir."""
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: e-posta, status: superseded, id: D-0001}\n"
                                            "  - {subject: e-posta, choice: kaldır, id: D-0002}\n"
                                            "  - {subject: db, choice: Postgres'e geçiş}  # not\n"
                                            "  -   subject: geniş\n      choice: x\n")
        self.p.write("arch/system.yaml", "resources:\n  mail: {kind: email-api, via: mailer, status: removed, decision: e-posta}   # eski\n")
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("mail -> D-0002 e-posta", out.stdout)
        dec = (self.p.root / "arch/decisions.yaml").read_text()
        self.assertIn("{subject: e-posta, choice: kaldır, id: D-0002, resources: [mail]}", dec)
        self.assertIn("{subject: db, choice: Postgres'e geçiş, id: D-0003}  # not", dec)
        self.assertIn("  -   subject: geniş\n      choice: x\n      id: D-0004\n", dec)
        self.assertIn("mail: {kind: email-api, via: mailer, status: removed}   # eski", (self.p.root / "arch/system.yaml").read_text())
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: db, choice: Postgres'e, id: D-0007}\n  - subject: x\n    id : D-0008\n")   # kesme işaretinden sonraki ve "id :" alanı okunur
        self.assertIn("taşınacak bir şey yok", self.p.cli("migrate").stdout)
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: b, id: , choice: y}\n")
        res = self.p.cli("migrate")
        self.assertEqual(res.returncode, 2)
        self.assertIn("id alanı boş (b)", res.stderr + res.stdout)

    def test_unknown_resource_in_decision_warns(self):
        self.p.write("arch/system.yaml", "resources:\n  mail: {kind: email-api, via: mailer}\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: s, choice: ses, id: D-0001, resources: [mail, sms]}\n")
        self.assertEqual(self.dc(), ([], ["D-0001 s: resources sms kaynak kaydında yok (uyarı)"]))

    def test_decision_bound_to_requirements_is_checked(self):
        self.p.write("arch/requirements.yaml", "actors: [user]\nrequirements:\n"
                     "  - {id: FR-0001, feature: library, actor: user, does: \"görür\", reads: [media], phase: P1}\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: a, choice: x, id: D-0001, requirements: [FR-0001, FR-0009]}\n"
                     "  - {subject: b, choice: y, id: D-0002, requirements: [FR-0001], packages: [features/library]}\n")
        self.assertEqual(self.dc(), ([], ["D-0001 a: requirements FR-0009 arch/requirements.yaml'da yok (uyarı)"]))


class SystemMap(unittest.TestCase):
    """system.yaml apps ve processes, sistem haritası (layout map) ve resource add."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        self.p.scaffold("infra", "mailer")
        subprocess.run(["git", "init", "-q"], cwd=self.p.root, check=True)

    def sy(self):
        errs, warns = self.p.check()[:2]
        return sorted(e[2] for e in errs if e[0] == "SY"), sorted(w[2] for w in warns if w[0] == "SY")

    def test_apps_and_processes_are_checked(self):
        self.p.write("arch/system.yaml", "apps:\n  backend: {standard: backend, dir: .}\n  web: {standard: mobile, dir: web}\n"
                                          "processes:\n  api: {app: backend, runs: [infra/mailer], calls: [cron]}\n"
                                          "  w: {app: ghost, runs: [worker/nope]}\n"
                                          "resources:\n  db: {kind: mongodb, via: [infra/database]}\n")
        errs, warns = self.sy()
        self.assertTrue(any("apps.web: standard 'mobile' geçersiz" in e for e in errs), errs)
        self.assertTrue(any("processes.api: calls cron processes'te yok" in e for e in errs), errs)
        self.assertTrue(any("processes.w: app ghost apps'te yok" in e for e in errs), errs)
        self.assertTrue(any("resources.db: kind mongodb veritabanı profiliyle (sql) uyuşmuyor" in e for e in errs), errs)
        self.assertTrue(any("apps.web: klasör yok: web" in w for w in warns), warns)
        self.assertTrue(any("apps.backend: kökteki uygulama aynı depodaki başka uygulamayla dağıtılamaz" in w for w in warns), warns)
        self.p.write("arch/system.yaml", "apps:\n  backend: {standard: backend, dir: .}\n  m: {standard: frontend, dir: m, repo: x/m}\n")
        self.assertFalse(any("kökteki uygulama" in w for w in self.sy()[1]))   # başka depodaki uygulama sayılmaz

    def test_processes_against_runtime_evidence(self):
        self.p.write("arch/system.yaml", "processes:\n  api: {runs: [infra/mailer]}\n  worker: {runs: [worker/nope]}\n")
        self.p.write("arch/runtime.yaml", "processes:\n  api: {entry: x.py}\n  cli: {entry: y.py}\n")
        errs, warns = self.sy()
        self.assertEqual(errs, [])
        self.assertIn("processes.worker: kodda bu adla süreç yok (arch/runtime.yaml: api, cli); adı koddakiyle eşle ya da süreci aç "
                      "(giriş dosyası, sonra nightshift layout facts) (uyarı)", warns)
        self.assertIn("kodda süreç var ama processes'te yok: cli (arch/runtime.yaml); processes'e ekle (uyarı)", warns)
        self.assertIn("processes.worker: runs worker/nope envanterde, planned'da ya da depoda yok (uyarı)", warns)
        self.p.write("src/app/worker/__init__.py", "")
        self.p.write("arch/system.yaml", "processes:\n  worker: {runs: [worker]}\n")   # worker klasörü kaynak kökünde: bilinen
        self.p.write("arch/runtime.yaml", "processes: {}\n")   # boş kanıt da kanıttır
        self.assertEqual(self.sy()[1], ["processes.worker: kodda bu adla süreç yok (arch/runtime.yaml: süreç yok); adı koddakiyle eşle "
                                        "ya da süreci aç (giriş dosyası, sonra nightshift layout facts) (uyarı)"])
        self.p.write("arch/system.yaml", "apps:\n  b: {standard: backend, dir: .}\n  web: frontend\nprocesses:\n  api: {app: web}\n")
        self.assertTrue(any("apps.web: {standard" in e for e in self.sy()[0]))   # bozuk uygulama satırı çökertmez

    def test_map_draws_apps_processes_and_derived_links(self):
        self.p.write("arch/system.yaml", "apps:\n  backend: {standard: backend, dir: .}\n"
                                          "processes:\n  api: {app: backend, runs: [infra/mailer], calls: [worker]}\n  worker: {app: backend}\n"
                                          "resources:\n  mail: {kind: email-api, via: [infra/mailer]}\n  old: {kind: sms, status: removed}\n")
        out = self.p.cli("map")
        self.assertEqual(out.returncode, 0, out.stderr)
        for line in ("flowchart LR", 'subgraph a0["backend (backend, .)"]', 'p1["api<br/>infra/mailer"]',
                     'r3[("mail: email-api")]', 'r4[("old: sms (kaldırıldı)")]', "p1 --> p2", "p1 -.-> r3"):
            self.assertIn(line, out.stdout)
        self.assertNotIn("p2 -.->", out.stdout)
        self.p.write("arch/system.yaml", 'processes:\n  a-b: {calls: [a_b]}\n  a_b: {runs: [worker]}\n'
                                          'resources:\n  q: {kind: \'po"stg\', via: mailer}\n')
        self.p.write("src/app/worker/jobs.py", "from app.infra.mailer import x\n")
        out = self.p.cli("map").stdout
        self.assertIn("p0 --> p1", out)   # a-b ile a_b ayrı düğüm
        self.assertIn('r2[("q: po#quot;stg")]', out)
        self.assertIn("p1 -.-> r2", out)   # paket olmayan klasör (worker) importlarıyla bağ

    def test_resource_add_writes_row_planned_and_decision_link(self):
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: e-posta, choice: ses, id: D-0001}\n")
        before = {f: (self.p.root / f).read_text() for f in ("arch/architecture.yaml", "arch/decisions.yaml")}
        dry = self.p.cli("resource", "add", "sms", "--kind", "sms-api", "--via", "sms", "--env", "SMS_KEY", "--decision", "D-0001", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse((self.p.root / "arch/system.yaml").exists())
        self.assertEqual({f: (self.p.root / f).read_text() for f in before}, before)
        out = self.p.cli("resource", "add", "sms", "--kind", "sms-api", "--via", "infra/sms", "--env", "SMS_KEY", "--decision", "e-posta")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("  sms: {kind: sms-api, via: [infra/sms], env: [SMS_KEY]}\n", (self.p.root / "arch/system.yaml").read_text())
        self.assertIn("infra: [sms]", (self.p.root / "arch/architecture.yaml").read_text().split("planned:", 1)[1])
        self.assertIn("{subject: e-posta, choice: ses, id: D-0001, resources: [sms]}", (self.p.root / "arch/decisions.yaml").read_text())
        rs = [w[2] for w in self.p.check()[1] if w[0] == "RS"]
        self.assertFalse(any("envanterde" in m for m in rs), rs)   # planned paket via olarak geçerli
        again = self.p.cli("resource", "add", "mail", "--kind", "email-api", "--via", "mailer")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("mailer", (self.p.root / "arch/architecture.yaml").read_text().split("planned:", 1)[1])   # envanterde: planned'a yazılmaz
        self.assertEqual(self.p.cli("resource", "add", "sms", "--kind", "x", "--via", "sms").returncode, 2)
        self.assertEqual(self.p.cli("resource", "add", "q", "--kind", "x", "--via", "q", "--decision", "D-0099").returncode, 2)
        self.assertNotIn("  q:", (self.p.root / "arch/system.yaml").read_text())
        for bad in (["--kind", "postgres, env: [EVIL]"], ["--kind", ""], ["--kind", 'p"g'], ["--kind", "x", "--env", "A], x: [B"]):
            res = self.p.cli("resource", "add", "inj", "--via", "inj", *bad)
            self.assertEqual(res.returncode, 2, (bad, res.stdout))
        self.assertNotIn("inj", (self.p.root / "arch/system.yaml").read_text())
        self.p.cli("resource", "add", "dup", "--kind", "x", "--via", "dup", "--via", "infra/dup")
        self.assertIn("infra: [sms, dup]", (self.p.root / "arch/architecture.yaml").read_text())   # tekrarlanan via bir kez
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: eski, choice: x, id: D-0002, status: superseded}\n")
        self.assertIn("uyarı: D-0002 eski geçerli değil", self.p.cli("resource", "add", "old", "--kind", "x", "--via", "mailer", "--decision", "D-0002").stdout)
        self.p.write("arch/resources.yaml", "resources: {}\n")
        res = self.p.cli("resource", "add", "z", "--kind", "x", "--via", "z")
        self.assertEqual(res.returncode, 2)
        self.assertIn("önce nightshift layout migrate", res.stderr)

    def test_infra_brief_for_writer_shows_resource_library_and_users(self):
        self.p.write("src/app/infra/mailer/client.py", "import httpx\n")
        self.assertEqual(self.p.cli("resource", "add", "mail", "--kind", "email-api", "--via", "mailer", "--env", "MAIL_TOKEN").returncode, 0)
        out = lay.infra_brief(self.p.root, ["src/app/infra/mailer/client.py", "src/app/core/x.py"], "W-0009")
        self.assertIn("nightshift block W-0009 yetki-yok", out[0])
        self.assertIn("    infra/mailer: mail email-api, env MAIL_TOKEN", out)
        self.assertIn("      kütüphane: httpx", out)
        self.assertEqual(lay.infra_brief(self.p.root, ["src/app/core/x.py"]), [])   # infra paketi yoksa dilim yok
        self.assertIn("    infra/database: kaynak kaydı yok", lay.infra_brief(self.p.root, ["src/app/infra/database/x.py"]))
        self.assertEqual(lay.infra_brief(self.p.root, ["src/app/infra/__init__.py", "src/app/infra/"]), [])   # infra kökü paket değil
        self.assertIn("infra/mailer:", "\n".join(lay.infra_brief(self.p.root, ["src/app/infra/mailer/"])))
        (self.p.root / "arch/system.yaml").write_text("resources: [1, 2]\n", encoding="utf-8")
        with self.assertRaises(lay.LayoutError):   # bozuk kayıt "kaynak kaydı yok" diye görünmez
            lay.infra_brief(self.p.root, ["src/app/infra/mailer/client.py"])

    def test_resource_add_waits_for_migrate_and_keeps_indent(self):
        self.p.write("arch/architecture.yaml", (self.p.root / "arch/architecture.yaml").read_text() + "deploy:\n  scenario: single\n")
        res = self.p.cli("resource", "add", "db", "--kind", "postgres", "--via", "database")
        self.assertEqual(res.returncode, 2)
        self.assertIn("önce nightshift layout migrate", res.stderr)
        self.assertFalse((self.p.root / "arch/system.yaml").exists())
        self.p.write("arch/architecture.yaml", (self.p.root / "arch/architecture.yaml").read_text().split("deploy:")[0])
        self.p.write("arch/system.yaml", "resources:\n    mail: {kind: email-api, via: mailer}\n")
        self.assertEqual(self.p.cli("resource", "add", "db", "--kind", "postgres", "--via", "database").returncode, 0)
        self.assertIn("    db: {kind: postgres, via: [infra/database]}\n", (self.p.root / "arch/system.yaml").read_text())
        self.p.write("arch/system.yaml", "resources:\n  a: {kind: x, via: mailer}\n")
        self.p.write("arch/runtime.yaml", "processes: [")
        self.p.write("arch/system.yaml", "processes:\n  api: {}\n")
        self.assertTrue(any("arch/runtime.yaml okunamadı" in w for w in self.sy()[1]))


class SystemYaml(unittest.TestCase):
    """Kök mimari: arch/system.yaml dış kaynakların ve dağıtım senaryosunun tek yeridir; eski yerler taşınır (migrate),
    ikisi birden duruyorsa SY hatası."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        self.p.scaffold("infra", "mailer", "client")
        settings = self.p.root / "src/app/config/settings.py"
        settings.write_text(settings.read_text().replace('    log_level: str = "INFO"\n',
                            '    log_level: str = "INFO"\n    database_url: str\n    mail_token: str = ""\n'))
        self.p.write(".env.example", "DATABASE_URL=x\nMAIL_TOKEN=\n")
        subprocess.run(["git", "init", "-q"], cwd=self.p.root, check=True)

    def sy(self):
        return sorted((e[1], e[2]) for e in self.p.check()[0] if e[0] == "SY")

    def rs(self):
        return sorted((w[1], w[2]) for w in self.p.check()[1] if w[0] == "RS")

    def test_migrate_moves_both_and_check_reads_new_home(self):
        self.p.write("arch/resources.yaml", "# kaynaklar\nresources:\n  db: {kind: postgres, via: database, env: [DATABASE_URL]}\n"
                                            "  mail: {kind: email-api, via: [infra/mailer], env: [MAIL_TOKEN]}\n")
        self.assertEqual(self.p.cli("deploy-init", "single").returncode, 0)
        self.assertEqual(self.rs(), [])
        dry = self.p.cli("migrate", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse((self.p.root / "arch/system.yaml").exists())
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse((self.p.root / "arch/resources.yaml").exists())
        manifest = (self.p.root / "arch/architecture.yaml").read_text()
        self.assertNotIn("deploy:", manifest)
        text = (self.p.root / "arch/system.yaml").read_text()
        self.assertIn("resources:\n  db: {kind: postgres", text)
        self.assertIn("\n  scenario: single", text.split("deploy:", 1)[1])
        self.assertEqual(self.sy(), [])
        self.assertEqual(self.rs(), [])
        self.assertNotIn("P9", self.p.rules())   # deploy bloğu yeni yerinden okunur
        self.assertIn("taşınacak bir şey yok", self.p.cli("migrate").stdout)
        res = self.p.cli("deploy-init", "single", "--app", "src")   # yeniden yazım yeni yere gider
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("arch/system.yaml: deploy bloğu", res.stdout)
        self.assertNotIn("deploy:", (self.p.root / "arch/architecture.yaml").read_text())
        out = self.p.cli("system", "--resource", "mail")
        self.assertIn("paket    infra/mailer", out.stdout)

    def test_two_homes_is_an_error(self):
        self.p.write("arch/system.yaml", "resources:\n  db: {kind: postgres, via: database, env: [DATABASE_URL]}\n")
        self.p.write("arch/resources.yaml", "resources: {}\n")
        self.assertIn("arch/resources.yaml", [w for w, _ in self.sy()])
        self.assertEqual(self.p.cli("deploy-init", "single").returncode, 0)   # system.yaml varken blok oraya yazılır
        self.assertIn("deploy:", (self.p.root / "arch/system.yaml").read_text())
        (self.p.root / "arch/resources.yaml").unlink()
        self.assertEqual(self.sy(), [])
        m = self.p.root / "arch/architecture.yaml"
        m.write_text(m.read_text() + "deploy:\n  scenario: single\n  environments: [development, production]\n")
        self.assertIn("arch/architecture.yaml", [w for w, _ in self.sy()])
        self.assertNotEqual(self.p.cli("migrate").returncode, 0)   # iki yerde: elle seçilir

    def test_reader_and_providers(self):
        for text, msg in (("foo: {}\n", "bilinmeyen bölüm: foo"),
                          ("resources: {}\nresources: {}\n", "bölüm birden çok kez yazılmış: resources"),
                          ("- a\n", "kök bir eşleme olmalı")):
            self.p.write("arch/system.yaml", text)
            self.assertTrue(any(msg in m for _, m in self.sy()), (text, self.sy()))
        self.p.write("arch/system.yaml", "resources:\n  mail: {kind: email-api, via: mailer, env: [MAIL_TOKEN], "
                                          "providers: {development: mailtrap, staging: ses}}\n"
                                          "deploy:\n  scenario: single\n  environments: [development, production]\n")
        self.assertEqual(self.sy(), [("arch/system.yaml", "mail: providers ortamı bildirilmemiş: staging (ortamlar: development, production)")])
        self.assertIn("mailer", self.p.cli("system").stdout)
        self.assertIn("sağlayıcı development: mailtrap", self.p.cli("system", "--resource", "mail").stdout)
        self.p.write("arch/system.yaml", "resources:\n  mail: {kind: email-api, via: mailer, env: [MAIL_TOKEN], "
                                          "providers: {development: mailtrap, production: ses}}\ndeploy: {scenario: single}\n")
        self.assertEqual(self.sy(), [])   # ortamlar yazılmamışsa senaryonun ortamları sayılır
        self.p.write("arch/resources.yaml", "resources:\n  mail: {via: mailer, env: [MAIL_TOKEN], providers: {development: x}}\n")
        (self.p.root / "arch/system.yaml").unlink()
        self.assertTrue(any("bilinmeyen alan providers" in m and "yalnız arch/system.yaml" in m for _, m in self.rs()), self.rs())
        (self.p.root / "arch/resources.yaml").unlink()
        self.p.write("arch/system.yaml", "deploy:\n  scenario: single\n  environments: [development, production]\n")
        self.assertEqual(self.rs(), [])   # resources bölümü yoksa kayıt yok: RS susar
        out = self.p.cli("system")
        self.assertIn("arch/system.yaml resources bölümü yok", out.stdout)
        self.assertNotEqual(self.p.cli("system", "--resource", "db").returncode, 0)
        self.p.write("arch/system.yaml", "foo: {}\n")
        self.assertEqual(self.p.cli("system").returncode, 2)   # okunamayan dosya "yok" sayılmaz
        self.assertEqual(self.rs(), [])   # SY söyler, RS tekrar etmez
        for text, msg in (("resources: [a, b]\n", "resources bir eşleme olmalı"),
                          ("resources:\n  db: {via: database}\n  db: {via: mailer}\n", "aynı kaynak birden çok kez yazılmış: db")):
            self.p.write("arch/system.yaml", text)   # bölümün içeriği bozuksa SY değil RS söyler
            self.assertEqual(self.sy(), [])
            self.assertTrue(any(msg in m for _, m in self.rs()), (text, self.rs()))

    def test_migrate_keeps_comments_and_refuses_loss(self):
        self.p.write("arch/resources.yaml", "# kaynaklar: insan onaylı\n---\nresources:\n  db: {kind: postgres, via: database, env: [DATABASE_URL]}\n# son not\n")
        m = self.p.root / "arch/architecture.yaml"
        m.write_text(m.read_text() + "# dağıtım kararı (insan)\n\"deploy\":\n  scenario: single\n")
        self.p.write("arch/system.yaml", "# SİSTEM BAŞ\n---\n")
        out = self.p.cli("migrate")
        self.assertEqual(out.returncode, 0, out.stderr)
        text = (self.p.root / "arch/system.yaml").read_text()
        for part in ("# SİSTEM BAŞ", "# kaynaklar: insan onaylı", "# son not", "# dağıtım kararı (insan)\n\"deploy\":"):
            self.assertIn(part, text)
        self.assertNotIn("dağıtım kararı", m.read_text())
        self.assertEqual(self.sy(), [])
        res = self.p.cli("deploy-init", "single")   # tırnaklı anahtar da aynı blok sayılır: ikinci blok açılmaz
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.sy(), [])
        for text, msg in (("db: {kind: postgres}\n", "resources dışında üst anahtar taşıyor (db)"), ("- db\n", "resources: anahtarı olmadan"),
                          ("resources: {}\nnotes: x\n", "resources dışında üst anahtar")):
            (self.p.root / "arch/system.yaml").unlink(missing_ok=True)
            self.p.write("arch/resources.yaml", text)
            out = self.p.cli("migrate")
            self.assertEqual(out.returncode, 2, out.stdout)
            self.assertIn(msg, out.stderr)
            self.assertTrue((self.p.root / "arch/resources.yaml").exists())   # hiçbir şey silinmez
            self.assertFalse((self.p.root / "arch/system.yaml").exists())

    def test_deploy_init_refuses_second_block(self):
        self.assertEqual(self.p.cli("deploy-init", "staged").returncode, 0)   # eski yerde
        self.p.write("arch/system.yaml", "resources: {}\n")
        res = self.p.cli("deploy-init", "single")
        self.assertEqual(res.returncode, 2)
        self.assertIn("nightshift layout migrate", res.stderr)
        self.assertNotIn("deploy", (self.p.root / "arch/system.yaml").read_text())
        self.assertIn("staged", self.p.cli("deploy").stdout)   # okuma eski yerdeki bloğu gösterir (SY ayrıca söyler)
        self.assertNotIn("P0", self.p.rules())
        out = self.p.cli("check")
        self.assertIn("not: SY tabana girmez. Düzeltmek: nightshift layout migrate", out.stdout)
        self.assertNotIn("nightshift:deployer", out.stdout.split("not: SY")[1].split("\n")[0])


class LibRules(unittest.TestCase):
    """0.8.0 lib kuralları: L1 saflık, L2 dış paket, L3 paket kökü, LK test çifti, L4 motor katmanı, LY döngü, LS durumsuz, LD degraded, LP yutma, LT tip yolu, SZ, C2L."""
    def setUp(self):
        self.p = Proj("chatbot")
        build_backend(self.p)
        self.lib = "src/app/lib/chat_engine"

    def found(self, code: str, errors: bool = True) -> list[str]:
        e, w = self.p.check()
        return [f"{r} {m}" for r, _, m in (e if errors else w) if r == code]

    def manifest(self, extra: str) -> None:
        path = self.p.root / "arch/architecture.yaml"
        path.write_text(path.read_text().replace("exceptions: []\n", "") + extra)

    def test_clean_scaffold_has_no_lib_findings(self):
        e, w = self.p.check()
        self.assertEqual([x for x in e + w if x[0] in ("L1", "L2", "L3", "L4", "LK", "LY", "LS", "LD", "LP", "LT", "C2L", "LA")], [])

    def test_planned_lib_tree_must_match_code(self):
        self.assertEqual(self.found("LA"), [])
        self.p.write("arch/libs.yaml",
                     "libs:\n  chat_engine:\n    kind: pure\n    purpose: \"Sohbet kararı\"\n    files: [types.py]\n")
        self.assertEqual(self.found("LA"), [])
        self.p.write(f"{self.lib}/extra.py", "X = 1\n")
        self.assertTrue(any("extra.py kodda var, planda yok" in x for x in self.found("LA")), self.found("LA"))
        (self.p.root / f"{self.lib}/extra.py").unlink()
        (self.p.root / f"{self.lib}/types.py").unlink()
        self.assertTrue(any("types.py planda var, kodda yok" in x for x in self.found("LA")), self.found("LA"))
        (self.p.root / "arch/libs.yaml").write_text(
            "libs:\n  chat_engine:\n    kind: pure\n    purpose: \"Sohbet kararı\"\n"
            "    files: [types.py, quote/base/deep.py]\n")
        self.assertTrue(any("derin klasör" in x for x in self.found("LA")), self.found("LA"))

    def test_purity_resolves_aliases(self):
        cases = {
            "from datetime import datetime as dt\n\ndef f() -> str:\n    return str(dt.now())\n": "datetime.datetime.now",
            "import datetime\n\ndef f() -> str:\n    return str(datetime.date.today())\n": "datetime.date.today",
            "import secrets\n": "secrets",
            "from pathlib import Path\n\ndef f(p: str) -> str:\n    return Path(p).read_text()\n": "pathlib.read_text",
            "import os\nX = os.environ.get('A')\n": "os.environ",
            "def f(p: str) -> str:\n    return open(p).read()\n": "open",
            "from uuid import uuid4 as u\nX = u()\n": "uuid.uuid4",
        }
        for code, want in cases.items():
            with self.subTest(want):
                self.p.write(f"{self.lib}/calc.py", code)
                self.assertTrue(any(want in x for x in self.found("L1")), self.found("L1"))
        self.p.write(f"{self.lib}/calc.py", "from datetime import datetime, timedelta\n\ndef later(now: datetime) -> datetime:\n    return now + timedelta(days=1)\n")
        self.assertEqual(self.found("L1"), [])

    def test_purity_exception_needs_reason_and_applies(self):
        self.p.write(f"{self.lib}/codes.py", "import secrets\n")
        self.manifest("exceptions:\n  - {from: lib/chat_engine/codes.py, to: secrets, why: kurtarma kodu}\n")
        self.assertEqual(self.found("L1"), [])

    def test_external_allowlist(self):
        self.p.write(f"{self.lib}/calc.py", "import argon2\nimport pydantic\nimport regex\n")
        self.assertEqual([x.split(":")[0] for x in self.found("L2")], ["L2 argon2"])
        self.manifest("lib:\n  external:\n    - {module: argon2, why: parola özeti}\n")
        self.assertEqual(self.found("L2"), [])
        self.manifest("lib:\n  external:\n    - {module: jwt}\n")
        with self.assertRaises(lay.LayoutError):
            lay.load(self.p.root)

    def test_root_only_and_testing(self):
        self.p.write(f"{self.lib}/calc.py", "def f(x: int) -> int:\n    return x\n")
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.calc import f\n")
        self.assertTrue(self.found("L3"))
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.testing import FixedClock\n")
        self.assertTrue(self.found("LK"))
        self.assertFalse(self.found("L3"))
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write(f"{self.lib}/engine.py", "from .testing import FixedClock\n")
        self.assertTrue(self.found("LK"))

    def test_engine_layering_and_cycles(self):
        for st in ("scoring", "rules"):
            self.p.write(f"{self.lib}/{st}/__init__.py", f"from .core import {st}_fn\n\n__all__ = ['{st}_fn']\n")
        self.p.write(f"{self.lib}/scoring/core.py", "def scoring_fn(x: int) -> int:\n    return x\n")
        self.p.write(f"{self.lib}/rules/core.py", "from ..scoring import scoring_fn\n\ndef rules_fn(x: int) -> int:\n    return scoring_fn(x)\n")
        self.p.write(f"{self.lib}/engine.py", "from .rules import rules_fn\n")
        self.assertEqual(self.found("L4"), [])
        self.p.write(f"{self.lib}/engine.py", "from .rules.core import rules_fn\n")
        self.assertTrue(any("kapısından" in x for x in self.found("L4")))
        self.p.write(f"{self.lib}/engine.py", "from .rules import rules_fn\n")
        self.p.write(f"{self.lib}/scoring/core.py", "from .. import ChatEngineEngine\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertTrue(any("paket kökünü" in x for x in self.found("L4")))
        self.p.write(f"{self.lib}/scoring/core.py", "from ..rules import rules_fn\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertTrue(any("rules → scoring → rules" in x or "scoring → rules → scoring" in x for x in self.found("LY")))
        self.p.write(f"{self.lib}/scoring/core.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from ..rules import rules_fn\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertEqual(self.found("LY"), [])
        self.p.write(f"{self.lib}/text.py", "from .rules import rules_fn\n")
        self.assertTrue(any("kök yardımcısı" in x for x in self.found("L4")))

    def test_engine_state_degraded_and_swallow(self):
        self.p.write(f"{self.lib}/ports.py", "from typing import Protocol\n\nclass Clock(Protocol):\n    def now(self) -> str: ...\n")
        self.p.write(f"{self.lib}/types.py", "from dataclasses import dataclass\n\n@dataclass\nclass Out:\n    ok: bool\n")
        self.p.write(f"{self.lib}/engine.py",
                     "from .types import Out\n\nclass ChatEngineEngine:\n    def __init__(self) -> None:\n        self.n = 0\n"
                     "    def run(self, x: int) -> Out:\n        self.n = x\n        try:\n            return Out(ok=True)\n"
                     "        except Exception:\n            return Out(ok=False)\n")
        self.p.write(f"{self.lib}/__init__.py",
                     '"""Sohbet motoru."""\nfrom .engine import ChatEngineEngine\n\n__all__ = ["ChatEngineEngine"]\n')
        self.assertTrue(any("self alanına" in x for x in self.found("LS")), self.found("LS"))
        self.assertTrue(any("degraded" in x for x in self.found("LD")), self.found("LD"))
        self.assertTrue(any("geniş yakalama" in x for x in self.found("LP")), self.found("LP"))
        self.p.write(f"{self.lib}/types.py",
                     "from dataclasses import dataclass, field\nfrom datetime import datetime\n\n"
                     "@dataclass\nclass Degraded:\n    step: str\n    error: str\n\n"
                     "@dataclass\nclass Out:\n    value: int\n    as_of: datetime\n"
                     "    degraded: list[Degraded] = field(default_factory=list)\n")
        self.p.write(f"{self.lib}/engine.py",
                     "from datetime import datetime\nfrom .types import Out\n\nclass ChatEngineEngine:\n"
                     "    def run(self, x: int) -> Out:\n        return Out(value=x, as_of=datetime(2020, 1, 1))\n")
        self.assertEqual(self.found("LS"), [])
        self.assertEqual(self.found("LD"), [])
        self.assertEqual(self.found("LP"), [])

    def test_type_path_and_signature(self):
        self.p.write(f"{self.lib}/types.py", "from pydantic import BaseModel\n\nclass Verdict(BaseModel):\n    ok: bool\n")
        self.p.write(f"{self.lib}/__init__.py", '"""Sohbet motoru."""\nfrom typing import Any\nfrom .engine import ChatEngineEngine\nfrom .types import Verdict\n\n'
                     "def parse(data: dict[str, Any]) -> Verdict:\n    return Verdict(ok=True)\n\n__all__ = ['ChatEngineEngine', 'Verdict', 'parse']\n")
        self.p.write("src/app/features/conversations/__init__.py", '"""Konuşmalar."""\nfrom app.lib.chat_engine import Verdict\n\n__all__ = ["Verdict"]\n')
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations import Verdict\n")
        kinds = sorted(x.split("(")[0] for x in self.found("LT", errors=False))
        self.assertEqual(len(kinds), 2, kinds)
        self.assertTrue(any("parse" in x and "Any" in x for x in self.found("C2L")))

    def test_review_regressions(self):
        self.p.write(f"{self.lib}/codes.py", "from http import HTTPStatus\nfrom typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import socket\n\n"
                     "class Lease:\n    def touch(self) -> None:\n        pass\n\ndef f(open: bool, lease: Lease) -> bool:\n    lease.touch()\n    return open\n")
        self.assertEqual(self.found("L1"), [])
        self.p.write("src/app/features/chat/testing.py", "from app.lib.chat_engine.testing import FixedClock\n")
        self.assertTrue(self.found("LK"))

    def test_baseline_key_ignores_allowed_file_list(self):
        a = ("A4", "infra/database/x.py", "infra/database yalnız şunları taşır: a.py, b.py")
        b = ("A4", "infra/database/x.py", "infra/database yalnız şunları taşır: a.py, b.py, migrations/*.py")
        self.assertEqual(lay.norm(a), lay.norm(b))

    def test_c2l_typed_container_ok(self):
        self.p.write(f"{self.lib}/meters.py", "from collections.abc import Mapping\nfrom dataclasses import dataclass\nfrom typing import Any\n\n"
                     "@dataclass\nclass Rights:\n    n: int\n\ndef merge(m: Mapping[str, Rights]) -> dict[str, Rights]:\n    return dict(m)\n\n"
                     "def raw(m: Mapping, x: dict[str, Any]) -> None:\n    pass\n")
        self.p.write(f"{self.lib}/__init__.py", '"""x"""\nfrom .meters import merge, raw\n\n__all__ = ["merge", "raw"]\n')
        msgs = self.found("C2L")
        self.assertFalse(any("merge" in m for m in msgs), msgs)
        self.assertTrue(any("raw" in m and "Mapping" in m and "Any" in m for m in msgs), msgs)

    def test_l3_root_exported_submodule_ok(self):
        self.p.write(f"{self.lib}/evals/__init__.py", '"""Değerlendirme yardımcıları."""\n\n__all__: list[str] = []\n')
        self.p.write(f"{self.lib}/__init__.py", '"""Sohbet motoru."""\nfrom . import evals\n\n__all__ = ["evals"]\n')
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine import evals\n")
        self.assertEqual(self.found("L3"), [])
        self.p.write(f"{self.lib}/evals/metrics.py", "def ndcg() -> float:\n    return 1.0\n")
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.evals.metrics import ndcg\n")
        self.assertTrue(self.found("L3"))

    def test_lib_module_size(self):
        self.p.write(f"{self.lib}/big.py", "".join(f"X{i} = {i}\n" for i in range(410)))
        self.assertTrue(any("lib/chat_engine/big.py" in r for r, *_ in [(v[1],) for v in self.p.check()[1] if v[0] == "SZ"]))


class Scaffold(unittest.TestCase):
    def test_scaffold_registers_in_inventory_and_position(self):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "chat", "flat")
        p.scaffold("features", "billing", "flat", "last")
        self.assertEqual(lay.load(p.root).inventory["features"], ["chat", "identity", "billing"])
        p.scaffold("features", "admin", "flat")
        self.assertEqual(lay.load(p.root).inventory["features"][0], "admin")

    def test_scaffold_refuses_inline_planned_without_writing(self):
        p = Proj(std="backend", profile="nosql")
        man = lay.manifest_path(p.root)
        man.write_text(man.read_text() + "planned: {features: [calendar]}\n")
        before = man.read_text()
        self.assertTrue(any("blok biçiminde" in m for _, _, m in lay.check(p.root)[1]))   # kurulumda söylenir
        with self.assertRaisesRegex(lay.LayoutError, "blok biçiminde"):
            p.scaffold("features", "calendar", "flat")
        self.assertEqual(man.read_text(), before)                                  # envanter yarım yazılmadı
        self.assertFalse((p.root / "src/app/features/calendar").exists())
        man.write_text(before.replace("planned: {features: [calendar]}\n", "planned:\n  features: [calendar]\n"))
        p.scaffold("features", "calendar", "flat")
        self.assertIn("calendar", lay.load(p.root).inventory["features"])
        self.assertNotIn("calendar", lay.load(p.root).planned.get("features", []))

    def test_scaffold_refuses_bad_input(self):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "chat", "flat")
        for args in (("features", "chat"), ("features", "Bad-Name"), ("features", "utils"), ("features", "x_service"), ("nope", "x"), ("core", "x")):
            with self.subTest(args):
                with self.assertRaises(lay.LayoutError):
                    p.scaffold(*args)

    def test_cli_exit_codes(self):
        p = Proj(std="backend", profile="nosql")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=p.root, check=True)
        self.assertEqual(p.cli("scaffold", "features", "chat").returncode, 0)
        res = p.cli("check")
        self.assertIn("layout:", res.stdout)
        p.write("src/app/infra/access/__init__.py", "")
        self.assertEqual(p.cli("check").returncode, 1)
        self.assertEqual(p.cli("scaffold", "features", "chat").returncode, 2)
        self.assertEqual(json.loads(p.cli("check", "--json").stdout)["errors"][0][0], "A1")


class AppsOwnArch(unittest.TestCase):
    """issue #5: bir depoda uygulama başına arch/; .claude depo kökünde tek."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.root, check=True)
        (self.root / ".claude").mkdir()

    def run_in(self, cwd, *args):
        return subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", *args], cwd=self.root / cwd,
                              env=self.env, capture_output=True, text=True)

    def init_both(self):
        self.assertEqual(self.run_in(".", "init", "backend", "--profile", "sql", "--root", "src/app", "--in", "backend").returncode, 0)
        self.assertEqual(self.run_in(".", "init", "frontend", "--in", "frontend").returncode, 0)

    def test_each_app_gets_its_own_arch_and_root_has_none(self):
        self.init_both()
        self.assertTrue((self.root / "backend/arch/architecture.yaml").is_file())
        self.assertTrue((self.root / "frontend/arch/architecture.yaml").is_file())
        self.assertFalse((self.root / "arch/architecture.yaml").exists())
        self.assertTrue((self.root / "backend/src/app").is_dir())
        self.assertFalse((self.root / "backend/backend").exists())
        self.assertTrue((self.root / ".claude/ownership.yaml").is_file())
        self.assertFalse((self.root / "backend/.claude/ownership.yaml").exists())
        own = lay.NIGHTSHIFT.parse_yaml((self.root / ".claude/ownership.yaml").read_text())
        hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
        self.assertEqual(hit("backend/src/app/features/identity/service.py"), ["sensitive"])
        res = self.run_in(".", "init", "backend", "--profile", "sql", "--root", "src/app", "--in", "services")
        self.assertEqual(res.returncode, 0)
        wrong = self.run_in(".", "init", "backend", "--profile", "sql", "--root", "api/src/app", "--in", "api")
        self.assertEqual(wrong.returncode, 2)                               # --root uygulama klasörüne göredir
        self.assertIn("uygulama klasörüne göre", wrong.stderr)
        self.assertFalse((self.root / "api/api").exists())
        self.assertEqual(self.run_in(".", "init", "backend", "--profile", "sql", "--in", "frontend").returncode, 2)   # zaten bağlı

    def test_check_picks_the_app_from_cwd_or_in_and_aggregates_at_root(self):
        self.init_both()
        (self.root / "frontend/src/stray_dir").mkdir(parents=True)
        (self.root / "frontend/src/stray_dir/x.ts").write_text("export const x = 1\n")
        frontend = self.run_in("frontend", "check")                    # cwd uygulama klasörü: yalnız o uygulama
        backend = self.run_in("backend", "check")
        self.assertEqual(backend.returncode, 0, backend.stdout + backend.stderr)
        self.assertNotIn("──", backend.stdout)
        explicit = self.run_in(".", "check", "--in", "frontend")        # kökten --in
        self.assertEqual(explicit.stdout, frontend.stdout)
        agg = self.run_in(".", "check")                                # kök: ikisi birden, başlıklı
        self.assertIn("── backend ──", agg.stdout)
        self.assertIn("── frontend ──", agg.stdout)
        self.assertEqual(agg.returncode, max(backend.returncode, frontend.returncode))
        js = json.loads(self.run_in(".", "check", "--json").stdout)       # toplu --json tek geçerli belgedir
        self.assertEqual(sorted(js), ["backend", "frontend"])

    def test_since_matches_changed_files_inside_an_app(self):
        self.init_both()
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=self.env, check=True)
        subprocess.run(["git", "commit", "-qm", "i"], cwd=self.root, env=self.env, check=True)
        (self.root / "frontend/src/stray").mkdir(parents=True)
        (self.root / "frontend/src/stray/x.ts").write_text("export const x = 1\n")
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=self.env, check=True)    # izlenen değişiklik
        (self.root / "frontend/src/stray2").mkdir()
        (self.root / "frontend/src/stray2/z.ts").write_text("export const z = 1\n")     # izlenmeyen
        res = self.run_in(".", "check", "--in", "frontend", "--since", "HEAD")
        self.assertIn("değişen 2 dosyada", res.stdout, res.stdout)

    def test_in_resolves_system_yaml_app_name_and_refuses_paths_outside_the_repo(self):
        self.init_both()
        (self.root / "arch").mkdir()
        (self.root / "arch/system.yaml").write_text("apps:\n  web: {standard: frontend, dir: frontend}\n")
        self.assertEqual(self.run_in(".", "check", "--in", "web").stdout, self.run_in("frontend", "check").stdout)
        res = self.run_in(".", "check", "--in", "../elsewhere")
        self.assertEqual(res.returncode, 2)
        self.assertIn("dışında", res.stderr)


class AppsJobGate(unittest.TestCase):
    """issue #5, ikinci dilim: iş kapanışı uygulamanın kendi arch/'ına göre denetler."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "proj"
        self.root.mkdir()
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        (self.root / ".claude").mkdir()
        (self.root / ".claude/ownership.yaml").write_text(
            "version: 1\nmax_rounds: 2\nareas:\n  backend:\n    paths: [backend/**]\n    risk: C0\n"
            "    test: [\"true\"]\n    lint: [\"true\"]\nrisk:\n  C0: {review: false, approval: false}\n")
        self.ns("layout", "init", "backend", "--profile", "sql", "--root", "src/app", "--in", "backend")
        self.git("add", "-A")
        self.git("commit", "-qm", "i")
        self.wt = self.root.parent / "proj-wt" / "W-0001"

    def git(self, *a, cwd=None):
        return subprocess.run(["git", *a], cwd=cwd or self.root, env=self.env, capture_output=True, text=True)

    def plant_gates(self, ident, *gates, cwd=None, rc=0):
        wt = cwd or self.wt
        head = self.git("rev-parse", "HEAD", cwd=wt).stdout.strip()
        p = self.root / ".claude" / "work" / "events.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for g in gates:
                fh.write(json.dumps({"t": "2020-01-01T00:00:00", "who": "tester", "item": ident, "event": "gate",
                                     "data": {"gate": g, "commit": head, "rc": rc, "dirty": 0}}, ensure_ascii=False) + "\n")

    def ns(self, *a):
        args = list(a)
        if args[:1] == ["report"] and "--role" in args:
            role = args[args.index("--role") + 1] if args.index("--role") + 1 < len(args) else ""
            if role == "tester":
                passes = [args[i + 1].partition("=")[0] for i, x in enumerate(args)
                          if x == "--gate" and i + 1 < len(args) and args[i + 1].partition("=")[2].split(":")[0] == "pass"]
                if passes:
                    self.plant_gates(args[1], *passes)
        return subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def open_job(self, *files):
        args = ["open", "--title", "x", "--area", "backend"] + [x for f in files for x in ("--file", f)]
        self.assertEqual(self.ns(*args).returncode, 0)

    def finish(self):
        self.git("add", "-A", cwd=self.wt)
        self.git("commit", "-qm", "w", cwd=self.wt)
        self.assertEqual(self.ns("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass").returncode, 0)
        return self.ns("close", "W-0001")

    def test_close_refuses_a_layout_violation_inside_an_app_and_passes_when_clean(self):
        self.open_job("backend/src/app/stray_pkg/__init__.py", "backend/src/app/config/settings.py")
        (self.wt / "backend/src/app/stray_pkg").mkdir()
        (self.wt / "backend/src/app/stray_pkg/__init__.py").write_text("")
        bad = self.finish()
        self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
        self.assertIn("[A1] backend/", bad.stderr)
        self.assertNotIn("[A1] stray_pkg", bad.stderr)
        self.git("rm", "-rq", "backend/src/app/stray_pkg", cwd=self.wt)
        (self.wt / "backend/src/app/config/settings.py").write_text((self.wt / "backend/src/app/config/settings.py").read_text() + "\n# not\n")
        good = self.finish()
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)

    def test_close_refuses_when_an_app_manifest_is_deleted(self):
        self.open_job("backend/arch/architecture.yaml")
        self.git("rm", "-q", "backend/arch/architecture.yaml", cwd=self.wt)
        res = self.finish()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("backend/arch/architecture.yaml silinmiş", res.stderr)

    def test_close_refuses_deleting_the_old_root_manifest(self):
        (self.root / "architecture.yaml").write_text("version: 1\nstandard: backend\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "legacy")
        self.open_job("architecture.yaml")
        self.git("rm", "-q", "architecture.yaml", cwd=self.wt)
        res = self.finish()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("architecture.yaml silinmiş", res.stderr)

    def test_a_spaced_app_folder_is_not_reported_as_deleted(self):
        self.git("mv", "backend", "my app")
        own = self.root / ".claude/ownership.yaml"
        own.write_text(own.read_text().replace("backend/**", "my app/**"))
        self.git("add", "-A")
        self.git("commit", "-qm", "rename")
        self.open_job("my app/src/app/config/settings.py")
        f = self.wt / "my app/src/app/config/settings.py"
        f.write_text(f.read_text() + "\n# x\n")
        ok = self.finish()
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_root_product_files_still_ask_for_approval_in_an_app_only_repo(self):
        own = self.root / ".claude/ownership.yaml"
        own.write_text(own.read_text().replace("paths: [backend/**]", "paths: [backend/**, arch/**]"))
        (self.root / "arch").mkdir()
        (self.root / "arch/system.yaml").write_text("apps:\n  api: {standard: backend, dir: backend}\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "system")
        self.open_job("arch/system.yaml")
        f = self.wt / "arch/system.yaml"
        f.write_text(f.read_text() + "# degisti\n")
        res = self.finish()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("arch/system.yaml değişti", res.stderr)
        self.assertIn("insan onayı yok", res.stderr)

    def write_decisions(self):
        self.ns("layout", "init", "frontend", "--in", "frontend")
        (self.root / "arch").mkdir(exist_ok=True)
        (self.root / "arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, scope: product, subject: dil, choice: tr, why: ürün dili}\n')
        (self.root / "backend/arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, subject: sayfalama, choice: imleç, why: büyük listeler}\n')
        (self.root / "frontend/arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, subject: tema, choice: koyu, why: göz yorgunluğu}\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "kararlar")

    def test_decisions_command_reads_by_scope_and_product_shows_everywhere(self):
        self.write_decisions()
        out = self.ns("decisions", "--scope", "backend").stdout
        self.assertIn("dil: tr", out)
        self.assertIn("sayfalama: imleç", out)
        self.assertNotIn("tema", out)
        every = self.ns("decisions").stdout
        self.assertIn("tema: koyu", every)
        self.assertIn("[frontend]", every)

    def test_scoped_general_decisions_reach_only_the_jobs_in_their_scope(self):
        self.write_decisions()
        self.open_job("frontend/src/")
        out = self.ns("show", "W-0001", "--for", "writer").stdout
        self.assertIn("tema: koyu", out)
        self.assertIn("dil: tr", out)
        self.assertNotIn("sayfalama", out)

    def test_linked_decision_of_another_app_does_not_reach_the_job_and_unscoped_root_one_does(self):
        self.write_decisions()
        (self.root / "frontend/arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, subject: ui-paket, choice: x, packages: ["app/x"]}\n')
        (self.root / "arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, subject: kok-kural, choice: y}\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "kararlar")
        self.open_job("backend/src/app/x/")
        out = self.ns("show", "W-0001", "--for", "writer").stdout
        self.assertNotIn("ui-paket", out)
        self.assertIn("kok-kural: y", out)
        self.assertIn("kok-kural", self.ns("decisions", "--scope", "backend").stdout)

    def test_root_decision_errors_carry_the_decisions_file_and_dc_code(self):
        self.write_decisions()
        (self.root / "arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, subject: a, choice: b}\n  - {id: D-0001, subject: c, choice: d}\n')
        res = self.ns("layout", "check", "--json")
        doc = json.loads(res.stdout)
        self.assertEqual(doc["arch"]["result"]["errors"][0][:2], ["DC", "arch/decisions.yaml"])

    def test_unknown_decision_scope_warns_and_a_bad_one_is_an_error(self):
        self.write_decisions()
        (self.root / "arch/decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, scope: mobil, subject: dil, choice: tr}\n  - {id: D-0002, scope: 3, subject: b, choice: c}\n')
        res = self.ns("layout", "check")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("scope mobil bilinmiyor", res.stdout)
        self.assertIn("scope bir ad olmalı", res.stdout)

    def write_contract(self, where="backend", rules="members.limit: 2000"):
        """where: uygulama klasörü; None depo kökü (ürün düzeyi sözleşme)."""
        d = self.root / (where or ".") / "arch" / "contracts"
        d.mkdir(parents=True, exist_ok=True)
        (d / "feed.yaml").write_text(f"contract: feed\nrules:\n  {rules}\n")

    def bind(self, line):
        f = self.root / "backend/src/app/config/limits.py"
        f.write_text(f'"""Sınırlar."""\n\n{line}\n')

    def test_openapi_derives_in_out_and_keeps_the_contract_id(self):
        doc = lay.derive_openapi({
            "features/billing/schema.py":
                "class PlanOut:\n"
                "    price: int  # contract: billing.price\n"
                "    note: str | None = None\n"
                "class PlanIn:\n"
                "    name: str\n"
                "    seats: int = 1\n",
        })
        out = doc["components"]["schemas"]["PlanOut"]
        inn = doc["components"]["schemas"]["PlanIn"]
        self.assertEqual(out["properties"]["price"], {"type": "integer", "x-contract": "billing.price"})
        self.assertEqual(out["required"], ["price"])
        self.assertEqual(out["properties"]["note"]["nullable"], True)
        self.assertEqual(inn["required"], ["name"])
        self.assertEqual(doc["paths"], {})

    def test_contract_binding_matches_value_and_unknown_or_changed_values_fail(self):
        self.write_contract()
        self.bind("LIMIT = 2000  # contract: feed.members.limit")
        out = self.ns("layout", "check", "--in", "backend").stdout
        self.assertNotIn("feed.members.limit kodda", out, out)
        self.assertNotIn("sözleşme kuralı yok", out, out)
        self.bind("LIMIT = 500  # contract: feed.members.limit")
        res = self.ns("layout", "check", "--in", "backend")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("feed.members.limit kodda 500, sözleşmede 2000", res.stdout)
        self.bind("LIMIT = 2000  # contract: feed.nope")
        self.assertIn("sözleşme kuralı yok: feed.nope", self.ns("layout", "check", "--in", "backend").stdout)

    def test_unbound_contract_rule_warns_and_root_contract_ids_are_known_to_apps(self):
        self.write_contract()
        res = self.ns("layout", "check", "--in", "backend")
        self.assertIn("feed.members.limit: sözleşme kuralının kodda bağı yok", res.stdout)
        self.write_contract(None, "items.limit: 500")
        (self.root / "backend/arch/contracts/feed.yaml").unlink()
        self.bind("LIMIT = 500  # contract: feed.items.limit")
        out = self.ns("layout", "check", "--in", "backend").stdout
        self.assertNotIn("feed.items.limit kodda", out, out)
        self.assertNotIn("sözleşme kuralı yok", out, out)

    def test_contract_values_compare_as_numbers_and_urls_do_not_break_the_comment(self):
        self.write_contract(rules="members.limit: 2000\n  url: https://x.test/a#b")
        self.bind("LIMIT: int = 2_000.0  # contract: feed.members.limit")
        self.assertNotIn("feed.members.limit kodda", self.ns("layout", "check", "--in", "backend").stdout)
        self.bind('URL = "https://x.test/other#b"  # contract: feed.url')
        self.assertIn("feed.url kodda", self.ns("layout", "check", "--in", "backend").stdout)
        self.bind("# contract: C2 service")   # noktasız söz kimlik sayılmaz
        self.assertNotIn("sözleşme kuralı yok", self.ns("layout", "check", "--in", "backend").stdout)

    def test_same_contract_rule_in_the_app_and_the_root_is_an_error(self):
        self.write_contract()
        self.write_contract(None, "members.limit: 3000")
        out = self.ns("layout", "check", "--in", "backend").stdout
        self.assertIn("feed.members.limit iki sözleşme dosyasında", out)

    def test_contract_change_asks_for_approval_and_stale_docs_are_listed(self):
        self.write_contract()
        (self.root / "docs").mkdir()
        (self.root / "docs/kilavuz.md").write_text("source: feed\n\n# Kılavuz\n")
        own = self.root / ".claude/ownership.yaml"
        self.assertIn("paths: [backend/**]", own.read_text())
        own.write_text(own.read_text().replace("paths: [backend/**]", "paths: [backend/**, docs/**]"))
        self.git("add", "-A")
        self.git("commit", "-qm", "sözleşme")
        self.open_job("backend/arch/contracts/feed.yaml")
        f = self.wt / "backend/arch/contracts/feed.yaml"
        f.write_text(f.read_text().replace("2000", "3000"))
        res = self.finish()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("backend/arch/contracts/feed.yaml değişti", res.stderr)
        self.assertIn("insan onayı yok", res.stderr)
        loader = importlib.machinery.SourceFileLoader("nightshift_cli", str(PKG / "bin" / "nightshift"))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("nightshift_cli", loader))
        loader.exec_module(cli)
        self.assertEqual(cli.docs_to_review(self.root, ["backend/arch/contracts/feed.yaml"]), ["docs/kilavuz.md (source: feed)"])
        self.assertEqual(cli.docs_to_review(self.root, ["backend/arch/contracts/feed.yaml", "docs/kilavuz.md"]), [])

    def test_show_for_names_the_app_and_its_manifest(self):
        self.open_job("backend/src/app/")
        res = self.ns("show", "W-0001", "--for", "reviewer")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("uygulamalar: backend (mimari backend/arch/architecture.yaml, komutlar backend/ klasöründen)", res.stdout)

    def test_frontend_finds_the_backend_app_in_the_job_tree_and_in_the_main_copy(self):
        self.ns("layout", "init", "frontend", "--in", "frontend")
        fa = self.root / "frontend/arch/architecture.yaml"
        fa.write_text(fa.read_text() + "\napi:\n  backend: ../backend\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "frontend")
        added = self.git("worktree", "add", "-q", "-b", "nightshift/W-0009", str(self.root.parent / "proj-wt" / "W-0009"))
        self.assertEqual(added.returncode, 0, added.stderr)
        wt = self.root.parent / "proj-wt" / "W-0009"
        um = lay.uimap()
        inside = um.UiProject(lay, lay.load(wt / "frontend"))
        self.assertEqual(inside.backend.path, (wt / "backend").resolve(), inside.backend_note)
        shutil.rmtree(wt / "backend")                                     # işin ağacında backend yok: ana kopyaya düşer
        fallback = um.UiProject(lay, lay.load(wt / "frontend"))
        self.assertEqual(fallback.backend.path, (self.root / "backend").resolve(), fallback.backend_note)

    def test_layout_work_checks_the_app_inside_the_job_tree(self):
        self.open_job("backend/src/app/config/settings.py")
        (self.wt / "backend/src/app/stray_pkg").mkdir()
        (self.wt / "backend/src/app/stray_pkg/__init__.py").write_text("")
        res = self.ns("layout", "--work", "W-0001", "check", "--in", "backend")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("stray_pkg", res.stdout)
        agg = self.ns("layout", "--work", "W-0001", "check")
        self.assertIn("── backend ──", agg.stdout)


class MigrationsBesideSrc(unittest.TestCase):
    """Göçler src ve tests ile aynı seviyede (migrations/); init alembic.ini yazar, eski yer uyarılır ve migrate taşır."""

    def test_init_writes_alembic_ini_beside_src_and_no_migrations_in_package(self):
        p = Proj(std="backend", profile="sql")
        ini = (p.root / "alembic.ini").read_text()
        self.assertIn("script_location = %(here)s/migrations", ini)
        self.assertIn("prepend_sys_path = %(here)s/src", ini)
        self.assertIn("[loggers]", ini)   # alembic init'in env.py'si fileConfig ister
        self.assertFalse((p.root / "src/app/infra/database/migrations").exists())
        self.assertFalse(Proj(std="backend", profile="nosql").root.joinpath("alembic.ini").exists())
        self.assertIn('"**/migrations/**"', lay.ownership_draft(p.root)[0])   # klasör açılmadan da veri alanının

    def test_root_migrations_are_checked_and_old_place_is_moved(self):
        p = Proj(std="backend", profile="sql")
        down = "\n\ndef downgrade():\n    op.execute('select 1')\n"
        p.write("migrations/versions/0001_a.py", "def upgrade():\n    pass\n")
        self.assertTrue(any(f == "migrations/versions/0001_a.py" for c, f, _ in p.check()[1] if c == "MG"))   # yeni yer denetlenir (MG)
        (p.root / "migrations/versions/0001_a.py").unlink()
        (p.root / "migrations/versions").rmdir()
        (p.root / "migrations").rmdir()
        p.write("src/app/infra/database/migrations/env.py", "import app\n")
        p.write("src/app/infra/database/migrations/versions/0001_a.py", "def upgrade():\n    pass" + down)
        p.write("alembic.ini", "[alembic]\nscript_location = src/app/infra/database/migrations\nprepend_sys_path = .\n")
        warn = [m for c, f, m in p.check()[1] if f == "src/app/infra/database/migrations"]
        self.assertTrue(warn and "nightshift layout migrate" in warn[0])
        dry = lay.migrate(p.root, True)
        self.assertIn("göçler: src/app/infra/database/migrations -> migrations", "\n".join(dry))
        self.assertTrue((p.root / "src/app/infra/database/migrations").exists())   # dry-run dokunmaz
        lay.migrate(p.root, False)
        self.assertTrue((p.root / "migrations/versions/0001_a.py").exists())
        self.assertFalse((p.root / "src/app/infra/database/migrations").exists())
        ini = (p.root / "alembic.ini").read_text()
        self.assertIn("script_location = %(here)s/migrations", ini)
        self.assertIn("prepend_sys_path = %(here)s/src", ini)
        self.assertFalse([m for c, f, m in p.check()[1] if f == "src/app/infra/database/migrations"])
        self.assertIn("taşınacak bir şey yok", "\n".join(lay.migrate(p.root, False)))

    def old_layout(self, root="src/app", ini_dir=""):
        p = Proj(std="backend", profile="sql", root=root)
        base = f"{root}/infra/database/migrations"
        p.write(f"{base}/__init__.py", "")
        p.write(f"{base}/env.py", "import app\n")
        p.write(f"{base}/versions/0001_a.py", "def upgrade():\n    pass\n\n\ndef downgrade():\n    op.execute('x')\n")
        for stale in p.root.rglob("alembic.ini"):
            stale.unlink()
        p.write(f"{ini_dir}alembic.ini", f"[alembic]\nscript_location = {base[len(ini_dir):]}\nprepend_sys_path = .\n\n[other]\nscript_location = keep\n")
        return p, base

    def test_migrate_rolls_back_when_a_write_fails(self):
        p, base = self.old_layout()
        before = (p.root / "alembic.ini").read_text()
        (p.root / "alembic.ini").chmod(0o444)
        try:
            with self.assertRaises(ValueError):
                lay.migrate(p.root, False)
        finally:
            (p.root / "alembic.ini").chmod(0o644)
        self.assertTrue((p.root / base / "env.py").exists())   # klasör yerinde
        self.assertFalse((p.root / "migrations").exists())
        self.assertEqual((p.root / "alembic.ini").read_text(), before)

    def test_migrate_updates_the_monorepo_root_ini_and_only_its_alembic_section(self):
        p, base = self.old_layout(root="backend/src/app")
        out = "\n".join(lay.migrate(p.root, False))
        self.assertIn("backend/src/app/infra/database/migrations -> backend/migrations", out)
        ini = (p.root / "alembic.ini").read_text()   # geçerli ini kökte: ikinci bir ini açılmaz, kök ini yeni yeri gösterir
        self.assertFalse((p.root / "backend/alembic.ini").exists())
        self.assertIn("script_location = %(here)s/backend/migrations", ini)
        self.assertIn("prepend_sys_path = %(here)s/backend/src", ini)
        self.assertIn("[other]\nscript_location = keep", ini)
        self.assertFalse((p.root / "backend/migrations/__init__.py").exists())   # göç klasörü paket değil

    def test_migrate_moves_version_locations_and_env_engine_is_checked(self):
        p, base = self.old_layout()
        p.write("alembic.ini", f"[alembic]\nscript_location = {base}\nversion_locations = {base}/versions\n")
        p.write(f"{base}/env.py", "from sqlalchemy import engine_from_config\nengine = engine_from_config({}, prefix='sqlalchemy.')\n")
        lay.migrate(p.root, False)
        self.assertIn("version_locations = %(here)s/migrations/versions", (p.root / "alembic.ini").read_text())
        self.assertTrue(any(c == "DB" and f == "migrations/env.py" for c, f, _ in p.check()[1]))   # göç motoru da denetlenir

    def test_nosql_inner_migrations_are_not_moved(self):
        p = Proj(std="backend", profile="nosql")
        p.write("src/app/infra/store/migrations/m001.py", "x = 1\n")
        self.assertIn("taşınacak bir şey yok", "\n".join(lay.migrate(p.root, False)))   # yasak yol (A4) taşınarak örtülmez
        self.assertFalse((p.root / "alembic.ini").exists())

    def test_init_points_sys_path_at_the_app_folder_when_there_is_no_src(self):
        p = Proj(std="backend", profile="sql", root="app")
        self.assertIn("prepend_sys_path = %(here)s\n", (p.root / "alembic.ini").read_text())

    def test_migrate_refuses_when_target_exists(self):
        p = Proj(std="backend", profile="sql")
        p.write("src/app/infra/database/migrations/env.py", "import app\n")
        p.write("migrations/README", "x\n")
        out = "\n".join(lay.migrate(p.root, False))
        self.assertIn("elle: migrations zaten var", out)
        self.assertTrue((p.root / "src/app/infra/database/migrations/env.py").exists())



class NosqlData(unittest.TestCase):
    """nosql: koleksiyon dosyaları (ad = dosya adı) ve indexes.py INDEXES; sql okuyucusunun kayıt biçimiyle kıyas."""

    APP = ("import enum\nfrom dataclasses import dataclass, field\nfrom typing import Annotated, ClassVar, Literal, Optional\n"
           "from pydantic import BaseModel, Field\nfrom bson import ObjectId\nfrom . import Ref\n\n"
           "class Level(enum.Enum):\n    low = 'L'\n    high = 'H'\n\n"
           "class Address(BaseModel):\n    city: str\n\n"
           "class Application(BaseModel):\n"
           "    model_config = {'populate_by_name': True}\n"
           "    KIND: ClassVar[str] = 'app'\n"
           "    oid: ObjectId = Field(alias='_id')\n"
           "    tenant_id: str\n"
           "    student_id: Annotated[str, Ref('students')]\n"
           "    period: str\n"
           "    status: Literal['draft', 'submitted'] = 'draft'\n"
           "    level: Level\n"
           "    note: Optional[str] = None\n"
           "    address: Address\n"
           "    tags: list[str] = Field(default_factory=list)\n")
    STUDENT = ("from dataclasses import dataclass\n\n@dataclass\nclass Student:\n    email: str\n    id: str = ''\n")
    INDEXES = ('INDEXES: dict[str, list[dict]] = {"students": [{"keys": [("tenant_id", 1), ("email", 1)], "unique": True}],\n'
               '    "applications": [{"keys": ["student_id", "period"], "unique": True}, {"keys": ["created"], "expireAfterSeconds": 60},\n'
               '                     {"keys": [("tenant_id", 1), ("_id", 1)], "unique": True}]}\n')
    PLAN = ("entities:\n"
            "  applications:\n    feature: applications\n    fields:\n"
            "      student_id: {type: ref, to: students, on_delete: cascade}\n"
            "      period: {type: text}\n      status: {type: enum, values: [draft, submitted]}\n"
            "      level: {type: enum, values: [H, L]}\n      note: {type: text, null: true}\n"
            "      address: {type: json}\n      tags: {type: json}\n"
            "    unique: [[student_id, period]]\n"
            "  students:\n    feature: applications\n    fields:\n      email: {type: text, unique: true, pii: true}\n")

    def project(self, plan=None):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "applications")
        for name in ("users", "sessions"):   # kimlik iskeleti bu kıyasın konusu değil
            (p.root / f"src/app/infra/store/collections/{name}.py").unlink(missing_ok=True)
        p.write("src/app/infra/store/collections/applications.py", self.APP)
        p.write("src/app/infra/store/collections/students.py", self.STUDENT)
        p.write("src/app/infra/store/indexes.py", self.INDEXES)
        if plan is not None:
            p.write("arch/data.yaml", plan)
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)
        return p

    def test_collections_are_read_and_compared_like_tables(self):
        p = self.project(self.PLAN)
        self.assertIn("class Ref:", (p.root / "src/app/infra/store/collections/__init__.py").read_text())   # iskelet işareti yazar
        diff = p.cli("data-diff")
        self.assertEqual(diff.returncode, 0, diff.stdout + diff.stderr)
        self.assertIn("plan ve kod eşit", diff.stdout)       # _id alias kimlik, ClassVar/model_config atlanır, enum değerle, on_delete kıyaslanmaz,
        p.write("arch/data.yaml", self.PLAN.replace("[H, L]", "[high, low]").replace("[[student_id, period]]", "[[period]]"))
        out = p.cli("data-diff").stdout                     # kiracılı unique planda kiracısız, partial yok
        self.assertIn("applications.level: enum değerleri farklı (planda fazla: high, low; kodda fazla: H, L)", out)
        self.assertNotIn("SQLAlchemy", out)
        self.assertIn("applications: unique (period) planda var, kodda yok", out)
        p.write("arch/data.yaml", self.PLAN.replace("[[student_id, period]]", "[[tenant_id, period], [student_id, period]]"))
        self.assertIn("applications: unique (period) planda var, kodda yok", p.cli("data-diff").stdout)   # kiracı kırpması yönü korur
        p.write("arch/requirements.yaml", "actors: [student]\nrequirements:\n  - {id: FR-0001, feature: applications, actor: student, "
                "scope: own, does: \"başvurur\", writes: [applications], phase: P1}\n")
        self.assertIn("student_id→students (silinince: cascade; uygulama kuralı)", p.cli("reqs").stdout)

    def test_draft_data_round_trips_and_unreadable_shapes_are_said(self):
        p = self.project()
        res = p.cli("draft", "--data")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for want in ("      student_id: {type: ref, to: students, on_delete: no_action}   # nosql: silinince davranışı uygulama kuralıdır",
                     "      level: {type: enum, values: [H, L]}", "      address: {type: json}", "      email: {type: text, unique: true}",
                     "    unique: [[period, student_id]]"):
            self.assertIn(want, res.stdout)
        self.assertNotIn("oid", res.stdout)
        p.write("arch/data.yaml", res.stdout.replace('feature: ""', "feature: applications"))
        self.assertIn("plan ve kod eşit", p.cli("data-diff").stdout)
        p.write("src/app/infra/store/collections/events.py",
                "from beanie import Document, Indexed\n\nclass Event(Document):\n    name: Indexed(str, unique=True)\n")
        p.write("src/app/infra/store/collections/pair.py", "class A:\n    x: int\n\nclass B:\n    y: int\n")
        p.write("src/app/infra/store/collections/orders.py",                 # aynı dosyada mixin ve tırnaklı ileri başvuru
                "from typing import Optional\nfrom pydantic import BaseModel\n\nclass Stamps(BaseModel):\n    created: str\n\n"
                "class Order(Stamps):\n    addr: Optional[\"Address\"] = None\n\nclass Address(BaseModel):\n    city: str\n")
        p.write("src/app/infra/store/indexes.py", 'INDEXES = {"students": [{"keys": ["email"], "unique": True, "sparse": True}]}\n')
        out = p.cli("data-diff").stdout
        for want in ("collections/events.py: beanie belge sınıfı", "collections/pair.py: birden çok belge sınıfı: A, B",
                     "students: unique (email) planda var, kodda yok",                 # seyrek indeks tam tekillik değil
                     "tablo orders (infra/store/collections/orders.py) kodda var"):
            self.assertIn(want, out)
        self.assertNotIn("orders.py: birden çok", out)
        tables, _ = lay.datamodel().code_collections(p.root / "src/app")
        order = next(t for t in tables if t["table"] == "orders")
        self.assertEqual({k: v["type"] for k, v in order["fields"].items()}, {"created": "text", "addr": "json"})
        p.write("src/app/infra/store/indexes.py", "INDEXES = build()\n")
        out = p.cli("data-diff").stdout
        self.assertIn("INDEXES literal değil", out)
        self.assertNotIn("unique (email) planda var", out)                             # okunamayan kayıt: tahmin yok

    def test_sql_tenant_unique_and_alembic_check_warning(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "applications")
        for name in ("users", "sessions", "jobs", "outbox", "processed_events", "event_actions"):
            (p.root / f"src/app/infra/database/models/{name}.py").unlink(missing_ok=True)
        p.write("src/app/infra/database/models/student.py",
                "from sqlalchemy import UniqueConstraint\nfrom sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base\n\n"
                "class Student(Base):\n    __tablename__ = 'students'\n    __table_args__ = (UniqueConstraint('tenant_id', 'email'),)\n"
                "    id: Mapped[int] = mapped_column(primary_key=True)\n    tenant_id: Mapped[int]\n    email: Mapped[str]\n")
        p.write("arch/data.yaml", "entities:\n  student:\n    feature: applications\n    fields:\n      email: {type: text, unique: true}\n")
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)
        out = p.cli("data-diff").stdout
        self.assertIn("plan ve kod eşit", out)              # kiracı kapsamlı unique planda kiracısız yazılır
        man = p.root / "arch/architecture.yaml"
        man.write_text(man.read_text().replace("tests:\n", 'tests:\n  env: {up: "true", migrate: "alembic upgrade head"}\n', 1))
        self.assertTrue(lay.alembic_ini(lay.load(p.root)))                    # iskelet alembic.ini yazar
        self.assertIn("tests.env.migrate adımının sonuna `&& alembic check` ekle", p.cli("data-diff").stdout)
        man.write_text(man.read_text().replace('migrate: "alembic upgrade head"', 'migrate: "alembic upgrade head && alembic check"'))
        self.assertNotIn("alembic check` ekle", p.cli("data-diff").stdout)
        man.write_text(man.read_text().replace("&& alembic check", "&& alembic -c alembic.ini check"))   # genel seçenek alt komuttan önce
        self.assertNotIn("alembic check` ekle", p.cli("data-diff").stdout)
        text = man.read_text()
        for wrong in ("&& echo check", "> check.log", "&& alembic -c check/alembic.ini current"):   # check koşmayan yazımlar uyarıyı susturmaz
            man.write_text(text.replace("&& alembic -c alembic.ini check", wrong))
            self.assertIn("alembic check` ekle", p.cli("data-diff").stdout, wrong)

class DataModel(unittest.TestCase):
    """arch/data.yaml: planlı veri modeli, sahipliğin tek yeri ve koddaki tablolarla kıyas (DM, layout data-diff)."""

    MODEL = (
        "import enum\nfrom typing import Optional\n"
        "from sqlalchemy import Column, Enum, ForeignKey, String, UniqueConstraint\n"
        "from sqlalchemy.orm import Mapped, mapped_column, relationship\nfrom ..base import Base\n\n"
        "class Status(enum.Enum):\n    draft = 'draft'\n    submitted = 'submitted'\n\n"
        "class Application(Base):\n    __tablename__ = 'applications'\n"
        "    __table_args__ = (UniqueConstraint('student_id', 'period'),)\n"
        "    id: Mapped[int] = mapped_column(primary_key=True)\n"
        "    tenant_id: Mapped[int]\n"
        "    student_id: Mapped[int] = mapped_column(ForeignKey('students.id', ondelete='RESTRICT'))\n"
        "    period: Mapped[str] = mapped_column(String(20))\n"
        "    status: Mapped[Status] = mapped_column(Enum(Status))\n"
        "    note: Mapped[Optional[str]]\n"
        "    scores: Mapped[list['Score']] = relationship()\n"
    )
    STUDENT = ("from sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base\n\n"
               "class Student(Base):\n    __tablename__ = 'students'\n"
               "    id: Mapped[int] = mapped_column(primary_key=True)\n"
               "    email: Mapped[str] = mapped_column(unique=True)\n")
    PLAN = ("entities:\n"
            "  application:\n    feature: applications\n    fields:\n"
            "      student_id: {type: ref, to: student, on_delete: restrict}\n"
            "      period: {type: text}\n"
            "      status: {type: enum, values: [draft, submitted]}\n"
            "      note: {type: text, null: true}\n"
            "    unique: [[student_id, period]]\n"
            "  student:\n    feature: applications\n    fields:\n"
            "      email: {type: text, unique: true, pii: true}\n")

    def project(self, plan=None):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "applications")
        p.scaffold("features", "scoring")
        for name in ("users", "sessions", "jobs", "outbox", "processed_events", "event_actions"):
            (p.root / f"src/app/infra/database/models/{name}.py").unlink(missing_ok=True)
        p.write("src/app/infra/database/models/application.py", self.MODEL)
        p.write("src/app/infra/database/models/student.py", self.STUDENT)
        if plan is not None:
            p.write("arch/data.yaml", plan)
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)   # CLI git deposu ister
        return p

    def dm(self, p):
        errors, warns = p.check()
        return [m for c, _, m in errors if c == "DM"], [m for c, _, m in warns if c == "DM"]

    def test_without_data_yaml_nothing_is_checked(self):
        p = self.project()
        self.assertEqual(self.dm(p), ([], []))
        lines, n = lay.data_diff(p.root)
        self.assertIn("kapalı", lines[0])
        self.assertEqual(n, 0)

    def test_plan_brief_quotes_the_planned_entities_of_the_work(self):
        p = self.project(self.PLAN)
        whole = lay.plan_brief(p.root, ["src/app/infra/database/"], [], "W-1")      # klasör görevi: paketin varlıkları
        self.assertIn("    application (applications): student_id ref→student on_delete restrict; period text; "
                      "status enum[draft|submitted]; note text null; unique (student_id, period)", whole)
        self.assertIn("    student (applications): email text unique pii", whole)
        one = lay.plan_brief(p.root, ["src/app/infra/database/models/student.py"], [], "W-1")
        self.assertTrue(any(ln.startswith("    student ") for ln in one))
        self.assertFalse(any(ln.startswith("    application ") for ln in one))
        self.assertEqual(lay.plan_brief(p.root, ["src/app/features/scoring/"], [], "W-1"), [])

    def test_plan_brief_flags_a_wrong_field_in_the_works_requirement(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml", "actors: [student]\nrequirements:\n"
                "  - {id: FR-0001, feature: applications, actor: student, scope: own, does: \"başvurur\", "
                "writes: [application, application.grade], phase: P1}\n")
        p.write("arch/flows/applications/applications.yaml", "submit:\n  entry: POST /v1/applications\n  service: ApplicationService.submit\n"
                "  satisfies: [FR-0001]\n  steps: []\n  outcomes:\n    ok: {returns: ApplicationOut, test: test_submit}\n")
        brief = lay.plan_brief(p.root, [], ["applications.applications.submit"], "W-1")
        self.assertTrue(any("uyarı: gereksinim hatası: FR-0001" in ln and "application.grade" in ln for ln in brief), brief)

    def test_close_warns_when_a_model_changes_without_a_migration(self):
        from types import SimpleNamespace
        loader = importlib.machinery.SourceFileLoader("ns_core", str(PKG / "bin" / "nightshift"))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_core", loader))
        loader.exec_module(core)
        p = self.project()
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        git = lambda *a: subprocess.run(["git", *a], cwd=p.root, env=env, check=True, capture_output=True, text=True).stdout.strip()
        git("add", "-A"); git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        git("checkout", "-qb", "work")
        p.write("src/app/infra/database/models/payment.py", "x = 1\n")
        git("add", "-A"); git("commit", "-qm", "model")
        rec = {"base": base, "branch": "work"}
        note = core.migration_note(SimpleNamespace(root=p.root), rec)
        self.assertIn("model değişti (src/app/infra/database/models/payment.py) ama göç dosyası yok", note or "")
        self.assertNotIn("düzeltme görevi", note)                                # plan görevine bağlı değil: ipucu yok
        p.write("migrations/versions/0002_payment.py", "x = 1\n")
        git("add", "-A"); git("commit", "-qm", "göç")
        self.assertIsNone(core.migration_note(SimpleNamespace(root=p.root), rec))

    def test_plan_brief_gives_a_flowless_data_task_its_new_tables(self):
        p = self.project(self.PLAN + "  payment:\n    feature: applications\n    fields:\n      amount: {type: int}\n")
        brief = lay.plan_brief(p.root, ["src/app/infra/database/"], [], "W-1")    # tablo henüz kodda yok: model dosyası yok
        self.assertIn("  planla kodun farkı (nightshift layout data-diff; veri görevi bunları kapatır, işine düşeni yaz):", brief)
        self.assertTrue(any(ln.startswith("    payment (applications): amount int") for ln in brief), brief)
        flowed = lay.plan_brief(p.root, ["src/app/infra/database/"], ["applications.applications.list"], "W-1")
        self.assertFalse(any("planla kodun farkı" in ln for ln in flowed))          # akışlı işe fark listesi gelmez
        other = lay.plan_brief(p.root, ["src/app/features/scoring/"], [], "W-1")
        self.assertFalse(any("planla kodun farkı" in ln for ln in other))           # veri klasörüne dokunmayan akışsız işe de

    def test_draft_data_from_code_round_trips_with_data_diff(self):
        p = self.project()
        res = p.cli("draft", "--data")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = res.stdout
        for want in ("  application:", "      student_id: {type: ref, to: student, on_delete: restrict}",
                     "      status: {type: enum, values: [draft, submitted]}", "      note: {type: text, null: true}",
                     "    unique: [[period, student_id]]", "      email: {type: text, unique: true}", "pii alanlarını elle"):
            self.assertIn(want, text)
        self.assertNotIn("tenant_id", text.split("entities:")[1])                  # tenant_id ve birincil anahtar yazılmaz
        self.assertNotIn("      id:", text)
        self.assertFalse((p.root / "arch/data.yaml").exists())                     # yazmaz
        p.write("arch/data.yaml", text.replace('feature: ""', "feature: applications"))
        diff = p.cli("data-diff")
        self.assertEqual(diff.returncode, 0, diff.stdout + diff.stderr)
        self.assertIn("plan ve kod eşit", diff.stdout)                            # taslak kodla birebir
        self.assertIn("draft: feature adı ya da --data", p.cli("draft").stderr)
        self.assertIn("feature ve --sync almaz", p.cli("draft", "--data", "applications").stderr)
        p.write("src/app/infra/database/models/link.py", "from sqlalchemy import Column, ForeignKey, Table\nfrom .base import Base\n\n"
                "student_period = Table(\"student_period\", Base.metadata, Column(\"student_id\", ForeignKey(\"students.id\")))\n")
        self.assertIn("models/link.py:4: student_period: Table() ile tanımlı tablo okunmadı", p.cli("data-diff").stdout)   # sessizce yok olmaz

    def test_draft_data_handles_hard_cases_and_keeps_existing_ownership(self):
        p = self.project()
        p.write("src/app/infra/database/models/order.py",
                "import enum\nfrom typing import Optional\n"
                "from sqlalchemy import Enum, ForeignKey, UniqueConstraint\n"
                "from sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base\n\n"
                "class Kind(enum.Enum):\n    null = 'null'\n    real = 'real'\n\n"
                "class Order(Base):\n    __tablename__ = 'orders'\n"
                "    __table_args__ = (UniqueConstraint('code'), UniqueConstraint('tenant_id', 'email'))\n"
                "    id: Mapped[int] = mapped_column(primary_key=True)\n"
                "    tenant_id: Mapped[int]\n"
                "    code: Mapped[str]\n    email: Mapped[str]\n"
                "    kind: Mapped[Kind] = mapped_column(Enum(Kind))\n"
                "    coupon_id: Mapped[Optional[int]] = mapped_column(ForeignKey('coupons.id', ondelete='SET DEFAULT'))\n")
        p.write("arch/data.yaml", "entities:\n  application: {feature: applications, modules: [application_repo]}\n"
                "  student: {feature: applications}\n  order: {feature: scoring}\n")
        res = p.cli("draft", "--data")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = res.stdout
        for want in ("      code: {type: text, unique: true}",                         # tek sütunlu UniqueConstraint
                     "      email: {type: text, unique: true}",                          # kiracı kapsamlı unique kiracısız
                     'values: ["null", real]',                                        # ayrılmış sözcük tırnaklı
                     "coupon_id: {type: ref, to: coupons, on_delete: no_action, null: true}",
                     "kodda on_delete set_default", "  coupons: {feature: scoring}",   # modellerde olmayan ref hedefi
                     "    modules: [application_repo]", "  order:\n    feature: scoring"):
            self.assertIn(want, text)
        self.assertEqual(text.count("application_repo"), 1)                        # diğer ad ayrı varlık olmaz
        p.write("arch/data.yaml", text)
        dm = [m for c, _, m in p.check()[0] if c == "DM"]
        self.assertEqual(dm, ["order.coupon_id: on_delete planda no_action, kodda set_default"])   # yalnız yorumun söylediği seçim
        self.assertIn("planlı alan taşıyor", p.cli("draft", "--data").stderr)          # alanlı data.yaml: kıyas data-diff'in işi

    def test_draft_data_names_extra_tables_without_sharing_ownership_keys(self):
        p = self.project()
        hdr = "from sqlalchemy import ForeignKey\nfrom sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base\n\n"
        p.write("src/app/infra/database/models/catalog.py", hdr +
                "class Catalog(Base):\n    __tablename__ = 'catalogs'\n    id: Mapped[int] = mapped_column(primary_key=True)\n    name: Mapped[str]\n\n"
                "class Tag(Base):\n    __tablename__ = 'tags'\n    id: Mapped[int] = mapped_column(primary_key=True)\n"
                "    catalog_id: Mapped[int] = mapped_column(ForeignKey('catalogs.id'))\n\n"
                "class Bee(Base):\n    __tablename__ = 'bee'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        p.write("src/app/infra/database/models/bee.py", hdr +
                "class Hive(Base):\n    __tablename__ = 'hives'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        res = p.cli("draft", "--data")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = res.stdout
        self.assertNotIn("modules:", text)                                         # ikinci tablo modül anahtarını almaz
        for want in ("  catalog:\n", "  tags:\n", "  catalog_bee:\n    feature", "    table: bee", "  bee:\n", "    table: hives",
                     "catalog_id: {type: ref, to: catalog"):
            self.assertIn(want, text)
        p.write("arch/data.yaml", text.replace('feature: ""', "feature: applications"))
        dm = [m for c, _, m in p.check()[0] if c == "DM"]
        self.assertEqual(dm, [])

    def test_plan_equal_to_code(self):
        p = self.project(self.PLAN)
        self.assertEqual(self.dm(p), ([], []))   # birincil anahtar ve tenant_id planda yazılmaz, ilişki alan değil
        res = p.cli("data-diff")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("plan ve kod eşit", res.stdout)

    def test_differences_are_errors_and_missing_is_warning(self):
        plan = (self.PLAN.replace("values: [draft, submitted]", "values: [draft, submitted, accepted]")
                .replace("on_delete: restrict", "on_delete: cascade")
                .replace("note: {type: text, null: true}", "note: {type: text}")
                .replace("    unique: [[student_id, period]]\n", "")
                + "      name: {type: text}\n")
        p = self.project(plan)
        p.write("src/app/infra/database/models/payment.py", "from sqlalchemy.orm import Mapped\nfrom ..base import Base\n\n"
                "class Payment(Base):\n    __tablename__ = 'payments'\n    amount: Mapped[int]\n")
        errors, warns = self.dm(p)
        text = "\n".join(errors)
        self.assertIn("application.status: enum değerleri", text)
        self.assertIn("application.student_id: on_delete planda cascade, kodda restrict", text)
        self.assertIn("application.note: null planda False, kodda True", text)
        self.assertIn("unique (period, student_id) kodda var, planda yok", text)
        self.assertIn("tablo payments", text)
        self.assertTrue(any("student.name: planlı, kodda alan yok" in w for w in warns))
        res = p.cli("data-diff")
        self.assertEqual(res.returncode, 1)
        self.assertIn("hata: application.status", res.stdout)

    def test_phase_gate_requires_what_the_phase_planned(self):
        plan = (self.PLAN + "      name: {type: text}\n      phone: {type: text, null: true}\n"
                "  score:\n    feature: scoring\n    fields:\n      value: {type: int}\n")
        p = self.project(plan)
        p.write("arch/requirements.yaml", "actors: [student]\nrequirements:\n"
                "  - {id: FR-0001, feature: applications, actor: student, scope: own, does: \"kaydolur\", writes: [student], phase: P1}\n"
                "  - {id: FR-0002, feature: applications, actor: student, scope: own, does: \"telefon ekler\", writes: [student.phone], phase: P2}\n"
                "  - {id: FR-0003, feature: scoring, actor: student, does: \"puan görür\", writes: [score], phase: P2}\n")
        lines, n = lay.data_diff(p.root, "P1")
        text = "\n".join(lines)
        self.assertIn("hata: student.name: planlı, kodda alan yok", text)      # P1'de doğan alan: kapı ister
        self.assertIn("uyarı: student.phone: planlı, kodda alan yok", text)    # boş bırakılabilen, P2'de yazılan
        self.assertIn("uyarı: score: planlı, kodda tablo yok", text)           # P2'nin varlığı
        self.assertEqual(n, 1)
        self.assertIn("hata: score: planlı, kodda tablo yok", "\n".join(lay.data_diff(p.root, "P2")[0]))
        self.assertEqual(lay.data_diff(p.root)[1], 0)                         # fazsız kıyas: eksik uyarıdır
        self.assertEqual(p.cli("data-diff", "--phase", "P1").returncode, 1)

    def test_unplanned_field_and_unreadable_column(self):
        p = self.project(self.PLAN)
        p.write("src/app/infra/database/models/student.py", self.STUDENT + "    phone = Column(String)\n    nick: Mapped[str]\n")
        errors, warns = self.dm(p)
        self.assertTrue(any("student.nick: kodda var, planda yok" in e for e in errors))
        self.assertTrue(any("phone: klasik Column okunmaz" in w for w in warns))   # tahmin yok: okunamadı denir

    def test_bad_plan_is_reported(self):
        p = self.project("entities:\n  x:\n    feature: nowhere\n    fields:\n"
                         "      a: {type: money}\n      b: {type: ref, to: ghost}\n      c: {type: enum}\n      d: {type: ref, to: [x]}\n")
        errors, _ = self.dm(p)
        text = "\n".join(errors)
        for want in ("feature 'nowhere'", "type 'money' geçersiz", "ref hedefi 'ghost'", "enum alanı values"):
            self.assertIn(want, text)

    def test_ownership_comes_from_data_yaml(self):
        p = self.project(self.PLAN.replace("  student:\n    feature: applications", "  student:\n    feature: scoring"))
        p.write("src/app/features/applications/service.py", "from app.infra.database.models.student import Student\n")
        o1 = [m for c, _, m in p.check()[0] if c == "O1"]
        self.assertTrue(o1 and "scoring feature'ının verisi" in o1[0], o1)
        anchor = p.cli("anchor")
        self.assertRegex(anchor.stdout, r"features/scoring .*veri: student")   # harita da sahipliği data.yaml'dan okur

    def test_owns_in_both_places_is_error_and_migrate_moves_it(self):
        p = self.project(self.PLAN)
        m = p.root / "arch/architecture.yaml"
        m.write_text(m.read_text().replace("owns: {}", "owns:\n  applications: [application, application_repo, student]\n  scoring: [score]"))
        p.write("src/app/infra/database/repos/application_repo.py", "from ..models.application import Application\n")
        self.assertTrue(any("sahiplik iki yerde" in e for e in self.dm(p)[0]))
        p.write("src/app/infra/database/repos/score_repo.py", "from ..models.score import Score\n")
        m.write_text(m.read_text().replace("scoring: [score]", "scoring: [score, score_repo]"))
        out = "\n".join(lay.migrate(p.root, False))
        self.assertIn("owns -> arch/data.yaml (3 yeni varlık", out)
        self.assertNotIn("owns:", m.read_text())
        data = (p.root / "arch/data.yaml").read_text()
        for line in ("  application_repo: {feature: applications}", "  score: {feature: scoring}", "  score_repo: {feature: scoring}"):
            self.assertIn(line, data)   # her anahtar kendi varlığı: sahiplik kaybolmaz
        self.assertEqual(self.dm(p), ([], []))   # alanı olmayan varlık (score) kıyasa girmez
        data = (p.root / "arch/data.yaml").read_text()
        p.write("arch/data.yaml", data + "  users: {feature: identity}\n  sessions: {feature: identity}\n")
        p.write("src/app/features/applications/service.py", "from app.infra.database.repos.application_repo import Repo\n")
        self.assertFalse([e for e in p.check()[0] if e[0] == "O1"])   # repo modülü sahibini kaybetmedi

    def test_migrate_refuses_unexpected_shapes(self):
        for dtext, mtail in (("entities: {application: {feature: applications}}\n", "owns:\n  scoring: [score]\n"),
                             (self.PLAN, "owns:\n  scoring: [score]\n# yorum\n  applications: [student]"),
                             ("entities: {}  # boş\nentities: {}\n", "owns:\n  scoring: [score]\n"),
                             (self.PLAN, "owns:\n  scoring: [score]\n  applications: [score]\n"),
                             ("entities:\n  student:\n    fields:\n      email: {type: text}\n", "owns:\n  applications: [student]\n"),
                             ("entities: {}\n", "owns:\n  scoring: score\n")):
            p = self.project(dtext)
            m = p.root / "arch/architecture.yaml"
            before = m.read_text().replace("owns: {}\n", "") + mtail
            m.write_text(before)
            data_before = (p.root / "arch/data.yaml").read_text()
            out = "\n".join(lay.migrate(p.root, False))
            self.assertIn("elle:", out)   # yazmadan önce yeniden okunur; iki sahipli anahtar: veri kaybı ya da bozuk YAML yok
            self.assertEqual(m.read_text(), before)
            self.assertEqual((p.root / "arch/data.yaml").read_text(), data_before)

    def test_code_reading_does_not_guess(self):
        p = self.project("entities:\n  application: {feature: applications}\n  student:\n    feature: applications\n    fields:\n"
                         "      email: {type: text, unique: true}\n      photo: {type: text}\n      created_at: {type: datetime}\n"
                         "      grade: {type: enum, values: [a, b]}\n")
        p.write("src/app/infra/database/base.py", "from datetime import datetime\nfrom sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\n"
                "class Base(DeclarativeBase):\n    pass\n"
                "class Stamped:\n    created_at: Mapped[datetime] = mapped_column()\n")
        p.write("src/app/infra/database/models/student.py",
                "import enum\nfrom sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base, Stamped\n"
                "class Grade(enum.Enum):\n    a = enum.auto()\n    b = enum.auto()\n"
                "class Student(Stamped, Base):\n    __tablename__ = 'students'\n"
                "    id: Mapped[int] = mapped_column(primary_key=True)\n    email: Mapped[str] = mapped_column(unique=True)\n"
                "    photo: Mapped[bytes | None] = mapped_column()\n    grade: Mapped[Grade] = mapped_column()\n")
        errors, warns = self.dm(p)
        self.assertEqual(errors, [])   # bytes enum sayılmaz; mixin alanı okunur; auto() enum adlarla (a, b) kıyaslanır
        self.assertTrue(any("photo: tip bytes tanınmadı" in w for w in warns), warns)

    def test_refs_tables_and_inheritance(self):
        p = self.project("entities:\n  application: {feature: applications}\n  user: {feature: applications, table: users}\n"
                         "  student:\n    feature: applications\n    table: students\n    fields:\n"
                         "      user_id: {type: ref, to: user}\n      photo: {type: text, unique: true}\n")
        p.write("src/app/infra/database/models/student.py",
                "from sqlalchemy import ForeignKey, LargeBinary\nfrom sqlalchemy.orm import Mapped, mapped_column\nfrom ..base import Base\n"
                "class Student(Base):\n    __tablename__ = 'students'\n    id: Mapped[int] = mapped_column(primary_key=True)\n"
                "    user_id: Mapped[int] = mapped_column(ForeignKey('auth.users.id'))\n"
                "    photo: Mapped[str] = mapped_column(LargeBinary, unique=True)\n"
                "class Guardian(Base):\n    __tablename__ = 'guardians'\n    id: Mapped[int] = mapped_column(primary_key=True)\n"
                "class Senior(Student):\n    __tablename__ = 'seniors'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        errors, warns = self.dm(p)
        text = "\n".join(errors)
        self.assertNotIn("ref hedefi", text)   # şemalı FK ve modeli olmayan tablo (users -> user)
        self.assertNotIn("unique", text)       # okunamayan alanın unique'i yine okunur
        self.assertIn("tablo guardians", text)   # table: veren varlık modülünün öteki tablosunu örtmez
        self.assertIn("tablo seniors", text)
        self.assertNotIn("seniors.", text)
        self.assertTrue(any("sütun tipi LargeBinary tanınmadı" in w for w in warns), warns)
        self.assertTrue(any("tabanı Student kendisi tablo" in w for w in warns), warns)
        p.write("arch/data.yaml", "entities:\n  application: {feature: applications}\n  user: {feature: applications, table: users}\n"
                "  student: {feature: applications, table: students}\n  students: {feature: applications}\n")
        self.assertTrue(any("'students' tablosu iki varlıkta" in e for e in self.dm(p)[0]))

    def test_migrate_keeps_owns_on_conflict(self):
        p = self.project(self.PLAN)
        m = p.root / "arch/architecture.yaml"
        m.write_text(m.read_text().replace("owns: {}", "owns:\n  scoring: [student]"))
        out = "\n".join(lay.migrate(p.root, False))
        self.assertIn("sahibi seç", out)
        self.assertIn("owns:", m.read_text())

    def test_data_yaml_is_protected(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import guard_bash  # noqa: PLC0415
        self.assertIn("arch/data.yaml", guard_bash.STATE)
        self.assertIn('"arch/data.yaml"', (PKG / "bin/nightshift").read_text())
        self.assertIn("arch/requirements.yaml", guard_bash.STATE)
        self.assertIn('"arch/requirements.yaml"', (PKG / "bin/nightshift").read_text())


class Requirements(unittest.TestCase):
    """arch/requirements.yaml: roller, kurallar, FR satırları ve data.yaml ile başvuruları (RQ)."""

    MODEL, STUDENT, PLAN = DataModel.MODEL, DataModel.STUDENT, DataModel.PLAN
    project = DataModel.project
    REQS = ("actors: [student, admin, system]\n"
            "rules:\n  - {id: R-0001, does: \"dönem kapalıysa gönderilmez\"}\n"
            "requirements:\n"
            "  - {id: FR-0001, feature: applications, actor: student, scope: own, does: \"kayıt olur\", writes: [student], phase: P1}\n"
            "  - {id: FR-0002, feature: applications, actor: student, scope: own, does: \"taslak açar\", writes: [application], phase: P1}\n"
            "  - {id: FR-0003, feature: applications, actor: student, scope: own, does: \"gönderir\", "
            "writes: [application.status=submitted], rules: [R-0001], phase: P1}\n")

    def rq(self, p):
        errors, warns = p.check()
        return [m for c, _, m in errors if c == "RQ"], [m for c, _, m in warns if c == "RQ"]

    def test_consistent_requirements_pass(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml", self.REQS)
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: \"retention:student\", choice: \"mezuniyetten 1 yıl sonra silinir\"}\n")
        self.assertEqual(self.rq(p), ([], []))

    def test_references_and_data_rules(self):
        p = self.project(self.PLAN + "  user:\n    feature: applications\n    fields:\n      role: {type: enum, values: [student, admin]}\n")
        p.write("arch/requirements.yaml", self.REQS.replace("phase: P1}\n  - {id: FR-0002", "phase: P2}\n  - {id: FR-0002")
                + "  - {id: FR-0004, feature: scoring, actor: judge, does: \"puanlar\", reads: [student, student.name], writes: [application.status=won], "
                  "rules: [R-0009], uses: [mail], phase: P1}\n"
                  "  - {id: FR-0005, feature: scoring, actor: admin, scope: all, does: \"listeler\", phase: P1, trigger: \"event:x\"}\n")
        p.write("arch/system.yaml", "resources: {}\n")
        errors, warns = self.rq(p)
        text = "\n".join(errors)
        for want in ("aktör 'judge' actors'ta yok", "kural R-0009 rules'ta yok", "kaynak 'mail' kaynak kaydında yok",
                     "student.name data.yaml'da alan değil", "'won' application.status değerlerinde yok",
                     "FR-0005: reads, writes ve uses üçü de boş", "FR-0005: trigger yalnız system", "user: hiçbir FR yazmıyor",
                     "student: kişisel veri var ama onaylı saklama kararı yok", "ref hedefi student P2'de yazılıyor",
                     "rol admin: hiçbir FR writes'ında user.role=admin yok", "kişisel veri (student) okuyan ya da yazan FR'de scope"):
            self.assertIn(want, text)
        self.assertTrue(any("scoring özelliği application'i yazıyor ama sahibi applications" in w for w in warns), warns)

    def test_rule_no_requirement_uses_is_a_warning(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml", self.REQS.replace("rules:\n", "rules:\n  - {id: R-0002, does: \"hiçbir FR anmıyor\"}\n"))
        errors, warns = self.rq(p)
        self.assertIn("kural R-0002 hiçbir FR'nin rules'ında yok (göreve ulaşmaz; kullanan FR'ye ekle ya da sil) (uyarı)", warns)
        self.assertFalse(any("R-0001 hiçbir" in w for w in warns), warns)   # FR-0003 anıyor

    def test_gradual_adoption_is_not_red(self):
        p = self.project(self.PLAN + "  score: {feature: scoring}\n"
                         "  user:\n    feature: applications\n    fields:\n      role: {type: enum, values: [student, admin]}\n"
                         "      team_id: {type: ref, to: team, null: true}\n"
                         "  team:\n    feature: applications\n    fields:\n      name: {type: text}\n")
        p.write("arch/requirements.yaml", self.REQS.replace("writes: [student], phase: P1}", "writes: [student, user], phase: P1}")
                + "  - {id: FR-0004, feature: applications, actor: system, does: \"ilk yöneticiyi tohumlar\", writes: [user.role=admin], phase: P1}\n"
                  "  - {id: FR-0005, feature: applications, actor: admin, scope: all, does: \"takım kurar\", writes: [team, user.team_id], phase: P2}\n"
                  "  - {id: FR-0006, feature: applications, actor: admin, scope: all, does: \"ödeme alır\", uses: [pay], phase: P2}\n")
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: \"retention:student\", choice: \"1 yıl\"}\n")
        errors, warns = self.rq(p)
        self.assertEqual(errors, [])   # varsayılan rol kayıtla açılır; boş bırakılabilen ref kendi fazında dolar; uses yeter
        self.assertIn("score: hiçbir FR yazmıyor (uyarı)", warns)   # yalnız sahiplik: kademeli benimseme

    def test_role_must_be_opened_before_its_actor_phase(self):
        p = self.project(self.PLAN + "  user:\n    feature: applications\n    fields:\n      role: {type: enum, values: [student, admin]}\n")
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: \"retention:student\", choice: \"1 yıl\"}\n")
        reqs = (self.REQS.replace("writes: [student], phase: P1}", "writes: [student, user], phase: P1}")
                + "  - {id: FR-0004, feature: applications, actor: admin, scope: all, does: \"listeler\", reads: [application], phase: P1}\n"
                  "  - {id: FR-0005, feature: applications, actor: system, does: \"yöneticiyi tohumlar\", writes: [user.role=admin], phase: P2}\n")
        p.write("arch/requirements.yaml", reqs)
        self.assertIn("FR-0004: aktör admin P1 fazında, rolü açan FR (user.role=admin) P2 fazında: rolü açan önce gelmeli", self.rq(p)[0])
        p.write("arch/requirements.yaml", reqs.replace("user.role=admin], phase: P2}", "user.role=admin], phase: P1}"))
        self.assertEqual(self.rq(p)[0], [])                                   # aynı fazda açılır: geçer

    def test_read_before_its_record_is_born_is_an_error(self):
        p = self.project(self.PLAN + "  user:\n    feature: applications\n    fields:\n      role: {type: enum, values: [student, admin]}\n")
        p.write("arch/decisions.yaml", "decisions:\n  - {subject: \"retention:student\", choice: \"1 yıl\"}\n")
        reqs = (self.REQS.replace("writes: [student], phase: P1}", "writes: [student, user], phase: P1}")
                + "  - {id: FR-0004, feature: applications, actor: student, scope: own, does: \"yöneticinin listesini görür\", "
                  "reads: [user.role=admin], phase: P1}\n"
                  "  - {id: FR-0005, feature: applications, actor: system, does: \"yöneticiyi tohumlar\", writes: [user.role=admin], phase: P2}\n"
                  "  - {id: FR-0006, feature: applications, actor: student, scope: own, does: \"başvurusunu görür\", reads: [application], phase: P1}\n"
                  "  - {id: FR-0007, feature: applications, actor: admin, scope: all, does: \"başvuruyu düzeltir\", writes: [application], phase: P2}\n")
        # FR-0006: varlığı yazmak güncelleme de olabilir (kodda var olan kayıt): varlık düzeyi denetlenmez
        p.write("arch/requirements.yaml", reqs)
        errs = self.rq(p)[0]
        self.assertIn("FR-0004: reads 'user.role=admin' P2'de doğuyor, FR P1 fazında: yaratan FR önce gelmeli ya da bu FR ertelenmeli", errs)
        self.assertFalse([e for e in errs if e.startswith("FR-0006")])
        p.write("arch/requirements.yaml", reqs.replace("phase: P2}", "phase: P1}"))
        self.assertFalse([e for e in self.rq(p)[0] if "doğuyor" in e])        # aynı fazda doğar: geçer
        p.write("arch/requirements.yaml", reqs.replace("user.role=admin], phase: P1}", "user.role=student], phase: P1}")
                .replace("actor: student, scope: own, does: \"yöneticinin", "actor: system, scope: own, does: \"yöneticinin")
                + "  - {id: FR-0008, feature: applications, actor: system, does: \"rolü düşürür\", writes: [user.role=student], phase: P2}\n")
        self.assertFalse([e for e in self.rq(p)[0] if "doğuyor" in e])        # varsayılan değer kayıtla (P1) doğar

    def test_flow_satisfies_must_name_a_requirement(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml", self.REQS)
        p.write("arch/flows/applications/applications.yaml",
                "submit:\n  entry: POST /v1/applications\n  service: ApplicationService.submit\n  satisfies: [FR-0003, FR-0099]\n"
                "  steps: []\n  outcomes:\n    ok: {returns: ApplicationOut, test: test_submit}\n")
        self.assertIn("akış applications.applications.submit: satisfies FR-0099 requirements'ta yok", self.rq(p)[0])

    def test_meaning_warns_when_the_linked_test_misses_the_requirement(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml",
                "actors: [student]\nrequirements:\n"
                "  - {id: FR-0001, feature: applications, actor: student, does: \"başvuruyu gönderir\", phase: P1}\n")
        p.write("arch/flows/applications/applications.yaml",
                "submit:\n  entry: POST /v1/applications\n  service: ApplicationService.submit\n  satisfies: [FR-0001]\n"
                "  steps: []\n  outcomes:\n    ok: {returns: ApplicationOut, test: test_submit}\n")
        p.write("tests/test_submit.py", "def test_submit():\n    assert True\n")
        mn = lambda: [m for r, _, m in p.check()[1] if r == "MN"]
        self.assertTrue(any("FR-0001" in m and "gönderir" in m for m in mn()), mn())
        p.write("tests/test_submit.py", "def test_submit():\n    assert 'gönderir' == 'gönderir'\n")
        self.assertEqual(mn(), [])

    def test_reqs_summary_gives_the_approval_screen_facts(self):
        p = self.project(self.PLAN)
        p.write("arch/requirements.yaml", self.REQS + "  - {id: FR-0004, feature: applications, actor: admin, scope: all, "
                "does: \"başvuruları listeler\", reads: [application, student], phase: P2}\n")
        p.write("arch/decisions.yaml", "decisions:\n  - {id: D-0001, subject: \"retention:student\", choice: \"mezuniyetten 1 yıl sonra\"}\n"
                "  - {id: D-0002, subject: tenancy, choice: single, reversible: false, assumption: true}\n"
                "  - {id: D-0003, subject: login, choice: e-posta, reversible: false, status: open}\n"
                "  - {id: D-0004, subject: \"retention:x\", status: open}\n"
                "  - {id: D-0005, subject: pay, choice: stripe, reversible: \"no\", assumption: \"yes\"}\n")
        res = p.cli("reqs")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        out = res.stdout
        for want in ("  student:\n    P1: FR-0001 kayıt olur [own]", "  admin:\n    P2: FR-0004 başvuruları listeler [all]",
                     "fazlar (bütün plan): P1 3 FR · P2 1 FR", "saklama: D-0001 retention:student = mezuniyetten 1 yıl sonra",
                     "student_id→student (silinince: restrict)", "admin okur all (FR-0004, P2)", "student yazar own (FR-0001, P1)",
                     "R-0001 dönem kapalıysa gönderilmez (FR-0003)", "gönderir [own; rules: R-0001]",
                     "D-0004 retention:x = (seçilmedi)", "D-0005 pay = stripe",
                     "geri alınmaz kararlar:\n  D-0002 tenancy = single (varsayım)", "açık kararlar", "D-0003 login = e-posta",
                     "varsayımlar (onayda listelenir):\n  D-0002"):
            self.assertIn(want, out)
        one = p.cli("reqs", "--phase", "P2").stdout
        self.assertNotIn("FR-0001 kayıt olur", one)
        self.assertIn("P2: FR-0004", one)
        self.assertIn("student yazar own (FR-0001, P1)", one)                     # görünürlük bütün plandan
        self.assertIn("P9: FR yok", p.cli("reqs", "--phase", "P9").stdout)
        p.write("arch/data.yaml", self.PLAN + "      phone: {type: text, pii: true}\n")
        self.assertIn("  student.email, phone: student yazar own", p.cli("reqs").stdout)   # okuyanı aynı alanlar tek satır

    def test_reqs_summary_derives_the_draft_map(self):
        p = self.project(self.PLAN)
        p.write("arch/data.yaml", "entities:\n  student: {feature: accounts}\n  application: {feature: applications}\n")
        reqs = ("actors: [student, system]\nrules:\n  - {id: R-0001, does: \"dönem kapalı\"}\nrequirements:\n"
                "  - {id: FR-0001, feature: accounts, actor: student, does: \"kayıt\", writes: [student], rules: [R-0001], phase: P1}\n"
                "  - {id: FR-0002, feature: applications, actor: student, does: \"başvurur\", reads: [student], writes: [application], "
                "rules: [R-0001], phase: P2}\n"
                "  - {id: FR-0003, feature: applications, actor: system, trigger: \"schedule:daily\", does: \"hatırlatır\", "
                "reads: [application], uses: [mail], phase: P2}\n")
        p.write("arch/requirements.yaml", reqs)
        out = p.cli("reqs").stdout
        for want in ("taslak harita (FR'lerden", "özellikler: applications P2 (dayanır: accounts) · accounts P1",   # envanter: bağımlı solda
                     "dış kaynaklar: mail P2 (kullanan: applications)", "arka plan işleri: FR-0003 applications P2 (schedule:daily)",
                     "lib adayı (birden çok özelliğin kuralı): R-0001 (accounts, applications)"):
            self.assertIn(want, out)
        self.assertNotIn("döngü", out)
        self.assertNotIn("erken faz", out)
        self.assertNotIn("taslak harita", p.cli("reqs", "--phase", "P2").stdout)   # harita bütün plandan
        p.write("arch/requirements.yaml", reqs.replace("writes: [student], rules", "reads: [application], writes: [student], rules")
                + "  - {id: FR-0004, feature: reports, actor: student, does: \"rapor\", reads: [application], phase: P2}\n")
        out = p.cli("reqs").stdout
        self.assertIn("döngü: accounts, applications — accounts→applications (FR-0001) · applications→accounts (FR-0002)", out)
        self.assertNotIn("döngü: accounts, applications, reports", out)            # döngüye dayanan döngüde değil
        self.assertIn("erken faz geç faza dayanıyor (sahibin fazını öne al ya da FR'yi ertele): accounts→applications P2 (FR-0001)", out)
        p.write("arch/requirements.yaml", reqs + "  - {id: FR-0005, feature: accounts, actor: student, does: \"görür\", "
                "reads: [application], phase: P2}\n")
        self.assertNotIn("erken faz", p.cli("reqs").stdout)                         # kenarı kuran FR de P2: faz sırası doğru

    def test_check_runs_without_manifest(self):
        p = Proj(std="backend", profile="sql")
        (p.root / lay.MANIFEST).unlink()
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)
        p.write("arch/requirements.yaml", "actors: [student]\nrequirements:\n  - {id: FR-0001, feature: x, actor: ghost, does: d, writes: [a], phase: P1}\n")
        res = p.cli("check")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("[RQ] arch/requirements.yaml: FR-0001: aktör 'ghost' actors'ta yok", res.stdout)
        p.write("arch/data.yaml", "entities:\n  a: {}\n")
        self.assertIn("[DM] arch/data.yaml: a: feature yok", p.cli("check").stdout)   # manifestsiz de data.yaml biçimi
        p.write("arch/data.yaml", "entities:\n  a: {feature: x}\nentities:\n  b: {feature: x}\n")
        self.assertIn("entities anahtarı birden çok kez yazılmış", p.cli("check").stdout)
        p.write("arch/decisions.yaml", "- {subject: x}\n")
        self.assertIn("arch/decisions.yaml: okunamadı", p.cli("check").stdout)   # kök decisions: unutulunca sessiz kalmaz
        self.assertIn("yalnız gereksinimler denetlendi", res.stdout)


class TenantRules(unittest.TestCase):
    """Kiracı ayarı transaction'la sınırlı (SQL), kiracı başlıktan alınmaz (her profil); iskeletin UoW'u kurala uyar."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        self.uow = "src/app/infra/database/uow.py"
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: tenancy, choice: multi, why: test}\n")

    def test_tenancy_decision_drives_rls_rules(self):
        """issue #12: kiracı modeli kararı RLS kurallarını belirler; politikasız RLS + iki rol hatadır; iskelet RLS testini yazar."""
        test = (self.p.root / "tests/integration/infra/database/test_rls.py").read_text()   # iskelet: multi kararıyla
        self.assertIn('from app.infra.database import rls_problems', test)
        self.assertNotIn("TENANCY", test)                                                       # karar tek yerde
        compile(test, "test_rls.py", "exec")
        self.assertTrue((self.p.root / "tests/integration/infra/__init__.py").exists())
        self.assertFalse([w for w in self.p.check()[1] if w[0] == "T1"])                        # iskelet kendi kuralına uyar
        rel = "migrations/versions/0002_rls.py"
        down = "\n\ndef downgrade():\n    op.execute('select 1')\n"
        policy = "CREATE POLICY t ON notes USING (true)"
        mg = lambda i: [m for r, _, m in self.p.check()[i] if r == "MG"]
        self.p.write(rel, f'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + down)
        self.assertTrue(any("FORCE" in m for m in mg(1)))                                     # çok kiracılı: FORCE ister
        dec = self.p.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n  - {subject: tenancy, choice: multi, status: superseded}\n  - {subject: Tenancy, choice: Single}\n")
        self.assertEqual(mg(1), [])                                                            # tek kiracılı: FORCE istenmez
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        self.assertTrue(any("politikası yok: notes" in m for m in mg(1)))                      # rol yok: uyarı
        self.assertEqual(mg(0), [])
        self.p.write("deploy/data/README.md", "CREATE ROLE app LOGIN NOSUPERUSER\n")                     # açıklama rol değil
        self.p.write("deploy/data/postgres/initdb/00-ro.sql", "-- CREATE ROLE x LOGIN NOSUPERUSER\nCREATE ROLE ro NOLOGIN;\n")
        self.assertEqual(mg(0), [])
        self.p.write("migrations/versions/0003_doc.py",
                     '"""Uygulama rolü sonra CREATE ROLE app LOGIN ile ayrılacak."""\n\ndef upgrade():\n    pass  # CREATE ROLE b LOGIN\n' + down)
        self.assertEqual(mg(0), [])                                                            # göçün açıklaması rol değil
        self.p.write("deploy/data/postgres/initdb/01-roles.sh", "psql -c 'create role app login password x nosuperuser'\n")
        self.assertTrue(any("uygulama bu tabloları okuyamaz: notes" in m and "RLS'yi açma" in m for m in mg(0)))   # iki rol: hata
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")  # rls-owner-only: notes\n' + down)
        self.assertTrue(mg(0))                                                                 # gerekçesiz istisna geçmez
        self.p.write(rel, 'def upgrade():\n    # rls-owner-only: notes yalnız göç rolü yazar\n'
                          '    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        self.assertEqual(mg(0), [])                                                            # gerekçeli istisna
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        dec.write_text("decisions:\n  - {subject: tenancy, choice: single}\n  - {subject: tenancy, choice: multi}\n")
        self.assertTrue(any("çelişiyor" in m for m in mg(1)))
        dec.write_text("decisions:\n   - bozuk\n  - x\n")
        self.assertTrue(any("okunamadı" in m for m in mg(1)))
        dec.write_text("decisions: []\n")
        self.assertEqual(mg(0), [])                                                            # karar yok: geçiş, hata değil
        self.assertTrue(any("kiracı modeli kararı yok" in m for m in mg(1)))
        dec.write_text("decisions:\n  - {subject: tenancy, choice: çok}\n")
        self.assertTrue(any("single ya da multi" in m for m in mg(1)))

    def test_rls_problems_skips_multi_tenant_checks_for_single(self):
        import types
        fake = types.ModuleType("sqlalchemy")
        fake.Connection, fake.text = object, str
        if "sqlalchemy" not in sys.modules:
            sys.modules["sqlalchemy"] = fake
            self.addCleanup(sys.modules.pop, "sqlalchemy")
        ns: dict = {}
        exec((self.p.root / "src/app/infra/database/rls.py").read_text(), ns)

        class Conn:
            def execute(self, sql, params):
                return [("notes",)]
        multi = ns["rls_problems"](Conn())
        single = ns["rls_problems"](Conn(), tenancy="single")
        self.assertEqual(len(multi), 4)
        self.assertEqual(len(single), 2)
        self.assertTrue(any("superuser" in s for s in single) and any("politikası yok" in s for s in single))

    def c1(self, rel):
        return [m for r, path, m in self.p.check()[0] if r == "C1" and path.endswith(rel.split("src/app/")[1])]

    def test_scaffolded_unit_of_work_passes(self):
        self.assertEqual(self.c1(self.uow), [])
        self.assertIn("set_config('app.tenant_id', :t, true)", (self.p.root / self.uow).read_text())

    def test_session_level_setting_is_refused_local_is_allowed(self):
        bad = ('conn.execute(text("SET app.tenant_id = :t"))\n', 'conn.execute(text("set session app.tenant_id = 1"))\n',
               "conn.execute(text(\"select set_config('app.tenant_id', :t, false)\"))\n")
        for line in bad:
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertTrue(any("havuzdaki bağlantıyla" in m for m in self.c1(self.uow)), line)
        for line in ('conn.execute(text("SET LOCAL app.tenant_id = :t"))\n',
                     "conn.execute(text(\"select set_config('app.tenant_id', :t, true)\"))\n",
                     "self.settings.app = 1\n"):
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertEqual(self.c1(self.uow), [], line)

    def test_comments_and_docstrings_do_not_trigger_content_rules(self):
        self.p.write(self.uow, '"""Oturum düzeyi SET app.tenant_id sızar; set_config(..., false) da."""\n'
                               '# SET app.x yazma\nX = 1  # set_config(\'app.t\', t, false)\n')
        self.assertEqual(self.c1(self.uow), [])
        self.p.write(self.uow, 'Q = "SET app.x = 1"  # kod\n')
        self.assertTrue(self.c1(self.uow))

    def test_nested_and_quoted_false_and_header_param_are_caught(self):
        for line in ("conn.execute(text(\"select set_config('app.t', str(t), false)\"))\n",
                     "conn.execute(text(\"select set_config('app.t', :t, 'false')\"))\n",
                     'conn.execute(text("select set_config(:name, :value, false)"))\n'):
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertTrue(self.c1(self.uow), line)
        rel = "src/app/interface/http/deps.py"
        for line in ("def tenant(x_tenant_id: str = Header()):\n    return x_tenant_id\n",
                     "def tenant(x_tenant_id: Annotated[str, Header()]):\n    return x_tenant_id\n"):
            with self.subTest(line):
                self.p.write(rel, line)
                self.assertTrue(self.c1(rel), line)

    def test_scaffold_has_rls_guard_and_migration_without_force_warns(self):
        self.assertIn("def rls_problems", (self.p.root / "src/app/infra/database/rls.py").read_text())
        self.assertEqual([e for e in self.p.check()[0]], [])
        rel = "migrations/versions/0002_rls.py"
        body = "\n\ndef downgrade():\n    op.execute('drop policy t on notes')\n"
        policy = "CREATE POLICY t ON notes USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        self.p.write(rel, f'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + body)
        self.assertTrue(any(r == "MG" and "FORCE" in m for r, _, m in self.p.check()[1]))
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY; '
                          f'ALTER TABLE notes FORCE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + body)
        self.assertFalse(any(r == "MG" for r, _, m in self.p.check()[1]))

    def test_migration_root_outside_the_package(self):
        """issue #6: göç kökü paket dışında (kökte alembic.ini + migrations/): MG o kökü okur, yerleşim hata vermez.
        alembic.ini paket içini gösterirse ya da paket kaynağı (paket:yol) yazarsa varsayılan yer geçerli kalır."""
        self.p.write("alembic.ini", "[alembic]\nscript_location = %(here)s/migrations\nsqlalchemy.url = driver://\n")
        self.p.write("migrations/env.py", "from alembic import context\n")
        self.p.write("migrations/versions/0001_notes.py",
                     'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        errors, warns = self.p.check()
        self.assertEqual(errors, [])
        got = [(path, m) for r, path, m in warns if r == "MG"]
        self.assertTrue(any(path == "migrations/versions/0001_notes.py" and "downgrade" in m for path, m in got), got)
        self.assertTrue(any("politikası yok: notes" in m for _, m in got), got)
        self.p.write("alembic.ini", "[alembic]\nscript_location = migrations  # paket dışı kök\n")
        self.assertTrue(any(path == "migrations/versions/0001_notes.py" for r, path, _ in self.p.check()[1] if r == "MG"))
        for loc in ("src/app/infra/database/migrations", "app.infra.database:migrations"):
            self.p.write("alembic.ini", f"[alembic]\nscript_location = {loc}\n")
            self.assertFalse(any(path.startswith("migrations/") for r, path, _ in self.p.check()[1] if r == "MG"), loc)

    def test_migration_root_in_a_monorepo_backend(self):
        """issue #6 örneği: kaynak kökü backend/src/app, alembic.ini ve migrations/ backend/ altında."""
        p = Proj.__new__(Proj)
        p.tmp = tempfile.TemporaryDirectory()
        p.root = Path(p.tmp.name).resolve()
        lay.init(p.root, "backend", "sql", "backend/src/app")
        p.write("backend/alembic.ini", "[alembic]\nscript_location = migrations\n")
        p.write("backend/migrations/versions/0001_x.py", 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        self.assertEqual(lay.migration_root(lay.load(p.root)), "backend/migrations")
        got = [(path, m) for r, path, m in p.check()[1] if r == "MG"]
        self.assertTrue(any(path == "backend/migrations/versions/0001_x.py" and "downgrade" in m for path, m in got), got)

    def test_rls_without_policy_warns_lockout_not_force(self):
        """issue #12: politikasız RLS tablosunu sahibi olmayan uygulama rolü hiç göremez (Postgres'te denendi: 0 satır,
        hata yok). FORCE önerilmez (sahibi de kilitler); politika sonraki göçte yazılırsa uyarı kalkar."""
        rel = "migrations/versions/0002_rls.py"
        body = "\n\ndef downgrade():\n    op.execute('alter table notes disable row level security')\n"
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + body)
        got = [m for r, _, m in self.p.check()[1] if r == "MG"]
        self.assertTrue(any("politika" in m and "notes" in m for m in got), got)
        self.assertFalse(any("FORCE" in m for m in got), got)
        self.p.write("migrations/versions/0003_policy.py",
                     'def upgrade():\n    op.execute("CREATE POLICY app_all ON notes TO app USING (true)")'
                     '\n\n\ndef downgrade():\n    op.execute("DROP POLICY app_all ON notes")\n')
        got = [m for r, _, m in self.p.check()[1] if r == "MG"]
        self.assertFalse(any("politikası yok" in m for m in got), got)

    def mg(self, *files):
        """Göç sürümlerini yazar, MG iletilerini döner (önceki sürümler silinir)."""
        vdir = self.p.root / "migrations/versions"
        vdir.mkdir(parents=True, exist_ok=True)
        for f in vdir.glob("0*.py"):
            f.unlink()
        for i, up in enumerate(files, 1):
            down = "\n\n\ndef downgrade():\n    raise NotImplementedError('veri')\n"
            (vdir / f"000{i}_x.py").write_text("def upgrade():\n" + up + down)
        return [m for r, _, m in self.p.check()[1] if r == "MG"]

    def test_rls_statement_forms_from_reviews(self):
        """İnceleyicilerin denediği biçimler: tek deyimde virgüllü FORCE, tırnaklı ve boşluklu politika adı, kaçışlı
        tırnaklı şema, f-string döngüsü, sonraki göçte DISABLE, yorumda ve downgrade'de geçen ENABLE."""
        pol = '    op.execute(\'CREATE POLICY "tenant isolation" ON public.notes USING (true)\')\n'
        self.assertEqual(self.mg('    op.execute("""ALTER TABLE notes\n ENABLE ROW LEVEL SECURITY,\n FORCE ROW LEVEL SECURITY""")\n' + pol), [])
        self.assertEqual(self.mg('    op.execute("ALTER TABLE \\"public\\".\\"notes\\" ENABLE ROW LEVEL SECURITY")\n'
                                 '    op.execute("ALTER TABLE notes FORCE ROW LEVEL SECURITY")\n' + pol), [])
        got = self.mg('    op.execute("ALTER TABLE \\"public\\".\\"notes\\" ENABLE ROW LEVEL SECURITY")\n' + pol)
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)
        got = self.mg('    for t in T:\n        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")\n')
        self.assertTrue(any("FORCE" in m for m in got), got)                  # eski sayım kuralının yakaladığı
        got = self.mg('    op.execute("ALTER TABLE a ENABLE ROW LEVEL SECURITY; ALTER TABLE a FORCE ROW LEVEL SECURITY")\n'
                      '    for t in T:\n        op.execute(f"CREATE POLICY p ON {t} USING (true)")\n')
        self.assertFalse(any("politikası yok" in m for m in got), got)        # politika koddan gelen adla: bilinmez
        self.assertEqual(self.mg('    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n',
                                 '    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n'), [])   # issue #12
        self.assertEqual(self.mg('    # ALTER TABLE notes ENABLE ROW LEVEL SECURITY\n    pass\n'), [])
        vdir = self.p.root / "migrations/versions"
        (vdir / "0001_x.py").write_text('def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n\n\n'
                                        'def downgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        self.assertEqual([m for r, _, m in self.p.check()[1] if r == "MG"], [])
        got = self.mg('    op.execute("ALTER TABLE audit.notes ENABLE ROW LEVEL SECURITY")\n'
                      '    op.execute("CREATE POLICY p ON notes USING (true)")\n')
        self.assertTrue(any("politikası yok: audit.notes" in m for m in got), got)   # başka şemadaki aynı ad

    def test_rls_outside_upgrade_loop_names_and_hash_order(self):
        """İkinci inceleme turu: modül sabitindeki ya da yardımcıdaki SQL de okunur (yalnız downgrade okunmaz); döngüde
        p_{t} adlı politika "politikası yok" dedirtmez; alembic'in onaltılık dosya adlarında DISABLE sırası önemsizdir."""
        vdir = self.p.root / "migrations/versions"
        vdir.mkdir(parents=True, exist_ok=True)
        down = "\n\n\ndef downgrade():\n    raise NotImplementedError('veri')\n"

        def mg(**files):
            for f in vdir.glob("*.py"):
                f.unlink()
            for name, text in files.items():
                (vdir / f"{name}.py").write_text(text + down)
            return [m for r, _, m in self.p.check()[1] if r == "MG"]

        got = mg(a1='SQL = "ALTER TABLE notes ENABLE ROW LEVEL SECURITY"\n\n\ndef upgrade():\n    op.execute(SQL)\n')
        self.assertTrue(any("politikası yok: notes" in m for m in got), got)
        got = mg(a1='def _rls(t):\n    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")\n\n\n'
                    'def upgrade():\n    for t in T:\n        _rls(t)\n')
        self.assertTrue(any("FORCE" in m for m in got), got)
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY")\n'
                    '    for t in T:\n        op.execute(f"CREATE POLICY p_{t} ON {t} USING (true)")\n')
        self.assertEqual(got, [])
        pol = '    op.execute("CREATE POLICY p ON notes USING (true)")\n'
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n    op.execute("UPDATE notes SET x = 1")\n'
                    '    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n' + pol)
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)   # aynı dosyada son durum ENABLE
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY")\n' + pol,
                 b2='def upgrade():\n    op.execute("ALTER TABLE notes NO\n FORCE ROW LEVEL SECURITY")\n')
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)   # sonraki göçte NO FORCE
        got = mg(f3a_enable='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n',
                 a1b_disable='def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n')
        self.assertEqual(got, [])

    def test_rls_guard_finds_policyless_tables(self):
        """Sorgu postgres:16'da denendi (politikasız a bulunur; politikalı b ve auth şemasındaki tablo bulunmaz)."""
        text = (self.p.root / "src/app/infra/database/rls.py").read_text()
        self.assertIn("pg_policy", text)
        self.assertIn("current_schemas(false)", text)                  # Supabase auth.* gibi başka şemalar sayılmaz
        self.assertIn("ignore: tuple[str, ...] = ()", text)           # bilerek politikasız bırakılan tablo

    def test_engine_skeleton_hides_parameters_and_bare_engine_warns(self):
        """issue #12: hata metnine ve kayda SQL parametresi (e-posta gibi kişisel veri) yazılmaz."""
        engine = self.p.root / "src/app/infra/database/engine.py"
        self.assertIn("hide_parameters=True", engine.read_text())
        self.assertFalse(any(r == "DB" for r, _, _ in self.p.check()[1]))
        for call in ("create_engine(url)", "create_engine(url, hide_parameters=False)", "create_engine(url, hide_parameters=DEBUG)",
                     "engine_from_config(cfg, prefix='sqlalchemy.')"):
            engine.write_text(f"from sqlalchemy import create_engine\n\n\ndef make_engine(url, cfg):\n    return {call}\n")
            self.assertTrue(any(r == "DB" and "hide_parameters" in m for r, _, m in self.p.check()[1]), call)
        engine.write_text("from sqlalchemy import create_engine\n\n\ndef make_engine(url, **kw):\n    return create_engine(url, **kw)\n")
        self.assertFalse(any(r == "DB" for r, _, _ in self.p.check()[1]))

    def test_tenant_header_is_refused_in_interface_only(self):
        rel = "src/app/interface/http/deps.py"
        self.p.write(rel, 'def tenant(request):\n    return request.headers.get("X-Tenant-Id")\n')
        self.assertTrue(any("kiracı istemcinin başlığından" in m for m in self.c1(rel)))
        self.p.write(rel, 'def tenant(request):\n    return request.headers.get("x-request-id")\n')
        self.assertEqual(self.c1(rel), [])

    def test_nosql_has_no_sql_rule_but_keeps_header_rule(self):
        p = Proj(std="backend", profile="nosql")
        p.write("src/app/infra/store/client.py", 'Q = "SET app.tenant_id = 1"\n')
        self.assertFalse(any("havuzdaki" in m for r, _, m in p.check()[0] if r == "C1"))


class ShortRules(unittest.TestCase):
    """0.9.1 kısa kurallar: lib log yazmaz (L1), mesaj SDK'ları infra'da (B4), göçün geri alması (MG uyarı)."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")

    def test_logging_in_lib_is_refused_but_allowed_in_features(self):
        self.p.scaffold("lib", "pricing", "pure")
        self.p.scaffold("features", "orders", "flat")
        self.p.write("src/app/lib/pricing/rules.py", "import logging\n\nlog = logging.getLogger(__name__)\n")
        self.assertTrue(any(r == "L1" and "log" in m for r, _, m in self.p.check()[0]))
        self.p.write("src/app/lib/pricing/rules.py", "X = 1\n")
        self.p.write("src/app/features/orders/helpers.py", "import logging\n\nlog = logging.getLogger(__name__)\n")
        self.assertFalse(any(r in ("L1", "C6") for r, _, _ in self.p.check()[0]))

    def test_messaging_sdk_only_in_infra(self):
        self.p.scaffold("features", "orders", "flat")
        for mod in ("sendgrid", "twilio", "resend", "postmarker"):
            with self.subTest(mod):
                self.p.write("src/app/features/orders/helpers.py", f"import {mod}\n")
                self.assertIn("B4", self.p.rules())
        self.p.write("src/app/features/orders/helpers.py", "X = 1\n")

    def test_migration_without_downgrade_warns(self):
        rel = "migrations/versions/0001_orders_add.py"
        cases = {"def upgrade():\n    pass\n": True,
                 'def upgrade():\n    pass\n\n\ndef downgrade():\n    """geri"""\n    pass\n': True,
                 "def upgrade():\n    pass\n\n\ndef downgrade():\n    op.drop_column('orders', 'x')\n": False,
                 'def upgrade():\n    pass\n\n\ndef downgrade():\n    raise NotImplementedError("veri silinir")\n': False}
        for text, warns in cases.items():
            with self.subTest(text):
                self.p.write(rel, text)
                got = [m for r, path, m in self.p.check()[1] if r == "MG"]
                self.assertEqual(bool(got), warns, got)


class FrontendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj(std="frontend")
        for layer, name in (("widgets", "chat-list"), ("widgets", "stats"), ("templates", "app-shell"), ("pages", "home")):
            self.p.scaffold(layer, name)

    def test_ts_docstring_format_d3(self):
        self.assertNotIn("D3", self.p.rules())
        d3 = lambda src: [m for _, _, m in lay.ts_docstring_violations({"src/widgets/stats/api.ts": src})]
        for text, want in (("/**\nTek.\n*/\n\nexport const load = () => 1\n", "tek satırlık"),
                           ("/**Tek.*/\nexport const load = () => 1\n", "tam bir boş satır"),
                           ("/* Tek. */\n\nexport function load() { return 1 }\n", "/** */"),
                           ("/**\nBaşlık\nikinci*/\n\nexport const load = () => 1\n", "çok satırlı")):
            with self.subTest(text):
                self.assertTrue(any(want in m for m in d3(text)), d3(text))
        ok = "/**\nBaşlık\nikinci\n*/\n\nexport const load = () => 1\n"
        self.assertEqual(d3(ok), [])
        self.assertEqual(d3("// bu bir yorum\nexport const load = () => 1\n"), [])
        self.p.write("src/widgets/stats/api.ts", "/**\nTek.\n*/\n\nexport const load = () => 1\n")
        self.assertIn("D3", self.p.rules())

    def test_widgets_are_isolated_and_pages_are_data(self):
        self.p.write("src/widgets/chat-list/View.tsx", "import S from '@/widgets/stats/View'\nexport default function A() { return null }\n")
        self.p.write("src/pages/home/page.ts", "import { definePage } from '@/shared/page'\nimport V from '../../widgets/stats/View'\nexport default definePage({route:'/',template:'a',slots:{}})\n")
        errors = self.p.check()[0]
        self.assertTrue(any(r == "B2" for r, _, _ in errors))
        self.assertTrue(any(r == "B1" and r and "pages" in p for r, p, _ in errors))

    def test_dynamic_import_is_seen(self):
        self.p.write("src/widgets/stats/api.ts", "export const load = () => import('../chat-list/View')\n")
        self.assertIn("B2", self.p.rules())

    def test_banned_packages_and_fetch(self):
        self.p.write("src/widgets/stats/api.ts", "import _ from 'lodash'\n")
        self.assertIn("B4", self.p.rules())
        self.p.write("src/widgets/stats/api.ts", "export {}\n")
        self.p.write("src/widgets/stats/View.tsx", "export default function A() { fetch('/x'); return null }\n")
        self.assertIn("C1", self.p.rules())

    def test_content_rules(self):
        self.p.write("src/widgets/stats/View.tsx", "export function A() { return null }\n")
        self.assertIn("C1", self.p.rules())  # default export yok
        self.p.write("src/widgets/stats/View.tsx", "export default function A() { return null }\n")
        self.p.write("src/widgets/stats/meta.ts", "import V from './View'\nexport default {}\n")
        self.assertIn("C1", self.p.rules())  # meta View'u import edemez

    def test_closed_shapes(self):
        self.p.write("src/widgets/stats/deep/a.ts", "export {}\n")
        self.p.write("src/shared/stuff/a.ts", "export {}\n")
        self.p.write("src/pages/home/extra.ts", "export {}\n")
        rules = [r for r, _, _ in self.p.check()[0]]
        self.assertGreaterEqual(rules.count("A3"), 2)
        self.assertIn("A1", rules)

    def test_required_files(self):
        (self.p.root / "src/widgets/stats/View.tsx").unlink()
        self.assertTrue(any("zorunlu dosya yok: View.tsx" in m for _, _, m in self.p.check()[0]))

    def test_tests_may_cross_import(self):
        self.p.write("src/widgets/stats/View.test.tsx", "import A from '../chat-list/View'\n")
        self.assertEqual(self.p.check()[0], [])

    def test_runtime_files_are_part_of_the_standard(self):
        for rel in ("app/registry.ts", "app/PageRenderer.tsx", "app/routes.tsx", "shared/page/index.ts"):
            self.assertTrue((self.p.root / "src" / rel).exists(), rel)


class GuardAndClose(unittest.TestCase):
    def test_guard_scope_blocks_misplaced_file_in_job_worktree(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import guard_scope  # noqa: PLC0415
        p = Proj("chatbot")
        build_backend(p)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "CLAUDE_PROJECT_DIR": str(p.root)}
        run = lambda *a: subprocess.run(a, cwd=p.root, env=env, capture_output=True, text=True, check=True)
        run("git", "init", "-q", "-b", "main")
        run("git", "add", "-A")
        run("git", "commit", "-q", "-m", "i")
        opened = subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "open", "--title", "t", "--file", "src/app/"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        wt = p.root.parent / f"{p.root.name}-wt" / "W-0001"
        good = wt / "src/app/features/chat/service.py"
        bad = wt / "src/app/infra/access/client.py"
        ok, _ = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(good)}})
        self.assertTrue(ok)
        ok, why = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(bad)}})
        self.assertFalse(ok)
        self.assertIn("kapalı yerleşim", why)
        ok, why = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(wt / "src/app/features/chat/utils.py")}})
        self.assertFalse(ok)



class BaselineLineNumbers(unittest.TestCase):
    def test_line_numbers_in_messages_do_not_change_the_baseline_key(self):
        n = lay.norm
        self.assertEqual(n(("C6", "a.py", "satır 47: global durum; x")), n(("C6", "a.py", "satır 52: global durum; x")))
        self.assertEqual(n(("B0", "a.py", "ayrıştırılamadı: y (satır 1)")), n(("B0", "a.py", "ayrıştırılamadı: y (satır 9)")))
        self.assertNotEqual(n(("C6", "a.py", "satır 4: global durum")), n(("C6", "b.py", "satır 4: global durum")))

if __name__ == "__main__":
    unittest.main()
