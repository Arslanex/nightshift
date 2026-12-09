"""crew layout testleri. Çalıştır: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import json
import os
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
    def __init__(self, example: str | None = None, std: str | None = None, profile: str | None = None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        if example:
            (self.root / "arch").mkdir()
            (self.root / "arch/architecture.yaml").write_text((EXAMPLES / f"{example}.yaml").read_text())
            (self.root / "src" / "app").mkdir(parents=True)
        else:
            lay.init(self.root, std, profile, "src/app" if std == "backend" else "src")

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
        return subprocess.run([sys.executable, str(PKG / "bin" / "crew"), "layout", *args], cwd=self.root, env=env, capture_output=True, text=True)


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
            self.assertIn("/crew:discover", str(ctx.exception))
            self.assertFalse((root / "arch").exists())                  # hiçbir şey yazılmadı
            self.assertFalse((root / "tests").exists())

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
        for given, want in (("backend/src/app", "backend"), ("services/api/src/app", "services/api"),
                            ("./backend/src/app", "backend"), ("src/app", ""), ("./src/app", ""), ("backend/app", "backend")):
            self.assertEqual(lay.app_folder(given), want, given)

    def test_fresh_init_passes_its_own_check_for_each_profile(self):
        for prof in ("sql", "nosql"):
            with tempfile.TemporaryDirectory() as d:
                made = lay.init(Path(d), "backend", prof, "src/app")
                self.assertEqual(lay.check(Path(d))[0], [], prof)
                need = "database" if prof == "sql" else "store"
                self.assertEqual(lay.load(Path(d)).inventory["infra"], [need])
                self.assertIn("sonra: crew layout check", made[-1])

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
        res = subprocess.run([sys.executable, str(PKG / "bin" / "crew"), "layout", "check"], cwd=p.root, env=env,
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(res.stderr, "")
        self.assertIn("HATA   [A1] src/app/api/routes.py", res.stdout)
        self.assertLess(res.stdout.index("HATA"), res.stdout.index("layout:"))


class BackendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj("chatbot")
        build_backend(self.p)

    def test_unlisted_infra_package_is_refused(self):
        self.p.write("src/app/infra/access/__init__.py", "")
        self.assertIn("A1", self.p.rules())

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


class Scaffold(unittest.TestCase):
    def test_scaffold_registers_in_inventory_and_position(self):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "chat", "flat")
        p.scaffold("features", "billing", "flat", "last")
        self.assertEqual(lay.load(p.root).inventory["features"], ["chat", "billing"])
        p.scaffold("features", "admin", "flat")
        self.assertEqual(lay.load(p.root).inventory["features"][0], "admin")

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


class FrontendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj(std="frontend")
        for layer, name in (("widgets", "chat-list"), ("widgets", "stats"), ("templates", "app-shell"), ("pages", "home")):
            self.p.scaffold(layer, name)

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
        opened = subprocess.run([sys.executable, str(PKG / "bin" / "crew"), "open", "--title", "t", "--file", "src/app/"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        wt = p.root.parent / f"{p.root.name}-wt" / "W-0001"
        good = wt / "src/app/features/chat/service.py"
        bad = wt / "src/app/infra/access/client.py"
        ok, _ = guard_scope.decide({"agent_type": "crew:writer", "cwd": str(p.root), "tool_input": {"file_path": str(good)}})
        self.assertTrue(ok)
        ok, why = guard_scope.decide({"agent_type": "crew:writer", "cwd": str(p.root), "tool_input": {"file_path": str(bad)}})
        self.assertFalse(ok)
        self.assertIn("kapalı yerleşim", why)
        ok, why = guard_scope.decide({"agent_type": "crew:writer", "cwd": str(p.root), "tool_input": {"file_path": str(wt / "src/app/features/chat/utils.py")}})
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
