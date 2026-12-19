"""Akış dosyası standardı uçtan uca: tasarım (akış yazılır) -> plan -> görev -> yazarın izinleri -> kod -> doğrulama.
Ayrıca depodaki metinlerin (beceri, ajan, belge, örnek) eski biçimi öğretmediği denetlenir.
Çalıştır: python3 -m unittest tests.test_flow_standard"""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = [sys.executable, str(PKG / "bin" / "nightshift")]
EXAMPLES = PKG / "examples" / "projects"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

NESTED = """\
request_reset:
  intent: {problem: "parolasını unutan giriş yapamıyor", who: "kayıtlı kullanıcı", success: "e-postayla sıfırlama"}
  entry: POST /v1/auth/password/reset
  service: PasswordService.request_reset
  steps:
    - {call: "UsersRepo.find_by_email", uses: "infra/store:users", do: "kullanıcıyı bul"}
  outcomes:
    ok: {returns: None, test: test_request_reset_ok}
    missing: {error: no_session, test: test_logout_unknown_token}
"""

SERVICE = '''\
from app.infra.store import UsersRepo


class PasswordService:
    def __init__(self, users: UsersRepo):
        self.users = users

    async def request_reset(self, email: str) -> None:
        await self.users.find_by_email(email)
'''


def load(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


lay = load("layout_flowstd", PKG / "scripts" / "layout.py")
sys.path.insert(0, str(PKG / "scripts"))
import guard_scope  # noqa: E402


class DevelopmentFlow(unittest.TestCase):
    """Yeni bir alt kavram akışı, ajanların arch/'tan okuduğu her adımdan geçer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "id"
        shutil.copytree(EXAMPLES / "identity", self.root)
        self.env = {**ENV, "CLAUDE_PROJECT_DIR": str(self.root)}
        self.git("init", "-q", "-b", "main")
        self.commit("i")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True, check=True)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def nightshift(self, *args, ok=True):
        res = subprocess.run([*NIGHTSHIFT, *args], cwd=self.root, env=self.env, capture_output=True, text=True)
        if ok:
            self.assertEqual(res.returncode, 0, f"nightshift {' '.join(args)}\n{res.stdout}\n{res.stderr}")
        return res.stdout + res.stderr

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def allowed(self, wt: Path, rel: str) -> bool:
        return guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(self.root),
                                   "tool_input": {"file_path": str(wt / rel)}})[0]

    def test_new_concept_flow_from_design_to_code(self):
        ident = "identity.password.request_reset"
        # 1. Tasarım: akış, kavram klasörüne yazılır (shape adım 4)
        self.write("arch/flows/identity/password.yaml", NESTED)
        errors, warns = lay.check(self.root)
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] in ("FP", "FS", "F0")])
        # 2. Okuma araçları yeni kimliği tanır
        self.assertIn(ident, self.nightshift("layout", "anchor", "features/identity", "password"))
        self.assertIn(f"akış      arch/flows/identity/password.yaml  {ident}", self.nightshift("layout", "find", "request_reset"))
        self.assertIn(f"✗ {ident}", self.nightshift("layout", "verify", "identity.password", ok=False))
        plan = self.nightshift("layout", "plan", ident)
        self.assertIn("features/identity/password/service.py", plan)   # kodun yeri akış dosyasının yolundan
        self.assertIn(ident, self.nightshift("layout", "impact", "arch/flows/identity/password.yaml"))
        # 2b. Ajan akışın parçasını dosya açmadan alır
        view = self.nightshift("layout", "flow", ident)
        self.assertIn(f"akış {ident}  (arch/flows/identity/password.yaml:1;", view)
        for part in ("niyet   problem: parolasını unutan", "giriş   POST /v1/auth/password/reset", "servis  PasswordService.request_reset",
                     "1. kullanıcıyı bul\n        call: UsersRepo.find_by_email  uses: infra/store:users", "döner None"):
            self.assertIn(part, view)
        only = self.nightshift("layout", "flow", "request_reset", "--part", "outcomes")      # kısa ad tek akışa denk gelir
        self.assertIn("test test_request_reset_ok", only)
        self.assertNotIn("giriş", only)
        self.assertIn(ident, self.nightshift("layout", "flow", "identity.password"))          # dosya adı: içindeki akışlar
        self.assertIn("nightshift layout anchor features/identity", self.nightshift("layout", "flow", "identity", ok=False))
        # 3. Plan ve görev (start: faz planlama)
        self.nightshift("plan", "init")
        self.nightshift("plan", "phase", "P1", "--title", "Parola", "--goal", "sıfırlama", "--exit", ident)
        self.nightshift("plan", "add", "P1", "--kind", "build", "--title", "Sıfırlama", "--touch", "features/identity", "--flow", ident)
        self.assertIn("0 hata", self.nightshift("plan", "check", "P1"))
        self.nightshift("plan", "phase", "P1", "--activate")
        self.commit("plan")
        taken = self.nightshift("take", "P1-F01")
        self.assertIn(f"akışlar: {ident}", taken)
        card = self.nightshift("plan", "show", "P1-F01")
        self.assertIn("dosya   arch/flows/identity/\n", card)
        self.assertIn("features/identity/password/service.py", card)
        self.assertIn(f"nightshift layout verify {ident} tam", card)
        # 4. Yazarın izinleri: kendi feature'ının akış klasörü ve kodu evet, başkasınınki hayır
        wt = self.root.parent / f"{self.root.name}-wt" / "W-0001"
        self.assertTrue(self.allowed(wt, "arch/flows/identity/password.yaml"))
        self.assertTrue(self.allowed(wt, "arch/flows/identity/new_concept.yaml"))
        self.assertTrue(self.allowed(wt, "src/app/features/identity/password/service.py"))
        self.assertFalse(self.allowed(wt, "arch/flows/mail/mail.yaml"))
        self.assertFalse(self.allowed(wt, "arch/flows/identity.yaml"))
        # 5. Kod akışın gösterdiği alt pakete yazılırsa servis bulunur ve yer uyarısı çıkmaz
        self.write("src/app/features/identity/password/__init__.py", '"""Parola sıfırlama."""\n')
        self.write("src/app/features/identity/password/service.py", SERVICE)
        p = lay.archmap().Project(lay.load(self.root), lay.list_files(lay.load(self.root)))
        rows = {label: ok for label, ok, _ in p.evaluate(p.flow(ident))}
        self.assertTrue(rows["servis"])
        self.assertFalse([w for w in lay.check(self.root)[1] if w[0] == "FP"])
        self.assertNotIn("PasswordService.request_reset yok", self.nightshift("layout", "plan", ident))
        # 6. Akış yanlış dosyada kalırsa standart bunu söyler
        (self.root / "arch/flows/identity/password.yaml").rename(self.root / "arch/flows/identity/reset.yaml")
        fp = [w for w in lay.check(self.root)[1] if w[0] == "FP"]
        self.assertTrue(fp and "arch/flows/identity/password.yaml" in fp[0][2])

    def add_reset_route(self):
        self.write("src/app/features/identity/password/__init__.py", '"""Parola sıfırlama."""\n')
        self.write("src/app/features/identity/password/service.py", SERVICE)
        route = self.root / "src/app/interface/api/routes/identity.py"
        route.write_text(route.read_text() + '''

@router.post("/password/reset", operation_id="request_reset")
async def request_reset(email: str, c: Container = Depends(container)):
    await c.password.request_reset(email)
''')
        boot = self.root / "src/app/bootstrap.py"
        text = boot.read_text().replace("    identity: IdentityService\n", "    identity: IdentityService\n    password: PasswordService\n")
        boot.write_text(text.replace("from app.features.identity import IdentityService\n",
                                     "from app.features.identity import IdentityService\n"
                                     "from app.features.identity.password.service import PasswordService\n"))

    def test_draft_and_discovery_write_one_file_per_concept(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import discover  # noqa: PLC0415
        self.add_reset_route()
        cfg = lay.load(self.root)
        am = lay.archmap()
        files = am.draft_files(am.Project(cfg, lay.list_files(cfg)), "identity")
        self.assertEqual(list(files), ["arch/flows/identity/password.yaml"])   # yeni giriş yalnız alt pakette
        self.assertRegex(files["arch/flows/identity/password.yaml"], r"(?m)^request_reset:")
        shutil.rmtree(self.root / "arch/flows")
        written, n = discover.write_flows(lay, self.root)
        self.assertEqual(sorted(written), ["arch/flows/identity/identity.yaml", "arch/flows/identity/password.yaml"])
        self.assertEqual(n, 4)
        for rel in written:
            keys = re.findall(r"(?m)^([A-Za-z_][\w.]*):", (self.root / rel).read_text())
            self.assertTrue(keys and all("." not in k for k in keys), rel)
        self.assertEqual(lay.check(self.root)[0], [])
        self.assertFalse([w for w in lay.check(self.root)[1] if w[0] == "FP"])

    def test_same_class_name_in_two_concepts_binds_each_flow_to_its_own_code(self):
        two = "class Service:\n    async def start(self) -> None:\n        return None\n"
        for c in ("password", "session"):
            self.write(f"src/app/features/identity/{c}/__init__.py", f'"""{c}."""\n')
            self.write(f"src/app/features/identity/{c}/service.py", two)
            self.write(f"arch/flows/identity/{c}.yaml", "start:\n  entry: cli start\n  service: Service.start\n"
                                                         "  outcomes:\n    ok: {returns: None, test: test_x}\n")
        p = lay.archmap().Project(lay.load(self.root), lay.list_files(lay.load(self.root)))
        for c in ("password", "session"):
            self.assertIn(f"features/identity/{c}/service.py", p.derive(p.flow(f"identity.{c}.start"))["service"])
        self.assertFalse([w for w in lay.check(self.root)[1] if w[0] == "FP"])

    def test_nested_code_package_uses_a_dotted_flow_file(self):
        ident = "identity.password.reset.request_reset"
        self.write("src/app/features/identity/password/__init__.py", '"""Parola."""\n')
        self.write("src/app/features/identity/password/reset/__init__.py", '"""Sıfırlama."""\n')
        self.write("src/app/features/identity/password/reset/service.py", SERVICE)
        self.write("arch/flows/identity/password.reset.yaml", NESTED)
        errors, warns = lay.check(self.root)
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] == "FP"])
        self.assertIn("features/identity/password/reset/service.py", self.nightshift("layout", "flow", ident, "--part", "entry"))
        (self.root / "arch/flows/identity/password.reset.yaml").rename(self.root / "arch/flows/identity/password.yaml")
        fp = [w for w in lay.check(self.root)[1] if w[0] == "FP"]
        self.assertTrue(fp and "arch/flows/identity/password.reset.yaml" in fp[0][2], fp)

    def test_open_refuses_two_part_backend_ids(self):
        res = subprocess.run([*NIGHTSHIFT, "open", "--title", "t", "--file", "src/app/", "--flow", "identity.login"],
                             cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 2)
        self.assertIn("identity.identity.register", res.stderr)

    def test_migrate_refuses_two_keys_with_the_same_new_name(self):
        shutil.rmtree(self.root / "arch/flows")
        self.write("arch/flows/identity.yaml", "login:\n  entry: a\nidentity.login:\n  entry: b\n")
        res = subprocess.run([*NIGHTSHIFT, "layout", "flows-migrate"], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("hiçbir şey yazılmadı", res.stderr)
        self.assertTrue((self.root / "arch/flows/identity.yaml").exists())


class TextsTeachTheStandard(unittest.TestCase):
    """Beceri, ajan, belge ve örnekler eski biçimi (tek dosya, iki parçalı kimlik) öğretmez."""

    OLD = re.compile(r"flows/<(feature|özellik)>\.yaml|feature\.akış|kavram\.akış|(?<![.\w])kavram\.ad\b|"
                     r"arch/flows/[a-z_]+\.yaml|(?<!/)flows\.yaml|"
                     r"arch/flows/[<\w>]+/[<\w>]+/[<\w.>*]+\.yaml|noktayı `?/`? yap")   # alt klasörlü akış düzeni
    # Eski biçimi yalnız geçiş komutunun kendi açıklaması anabilir.
    ALLOWED = {"scripts/archmap.py": re.compile(r"Eski düzen|Ara düzen|anahtar 'kavram\.ad'"),
               "scripts/flowmigrate.py": re.compile(r"Eski düzen|Ara düzen|anahtar 'kavram\.ad'"),
               "scripts/layout.py": re.compile(r"flows-migrate"),
               "scripts/cli.py": re.compile(r"flows-migrate"),
               "docs/arch-files.md": re.compile(r"flows-migrate"),                       # geçiş komutunun anlatımı
               "docs/commands/layout.md": re.compile(r"flows-migrate|eski yerde|^arch/flows/\S+ -> arch/flows/")}

    def test_no_text_uses_the_old_flow_layout(self):
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=PKG, capture_output=True, text=True, check=True).stdout.split()
        hits = []
        for name in files:
            if name.startswith("tests/") or name == "CHANGELOG.md":
                continue
            try:
                text = (PKG / name).read_text()
            except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
                continue
            hits += [f"{name}:{n}: {line.strip()[:120]}" for n, line in enumerate(text.splitlines(), 1)
                     if self.OLD.search(line) and not (name in self.ALLOWED and self.ALLOWED[name].search(line))]
        self.assertEqual(hits, [])

    def test_every_flow_id_named_in_examples_exists(self):
        ref = re.compile(r"\bflows?: (\[[^\]]*\]|\"[^\"]*\")")
        for proj in sorted(d for d in EXAMPLES.iterdir() if (d / "arch/flows").is_dir()):
            cfg = lay.load(proj)
            ids = {f["id"] for f in lay.archmap().load_flows(cfg.project, cfg.parse_yaml)[0]}
            with self.subTest(proj.name):
                for path in sorted((proj / "arch").rglob("*.yaml")):
                    if "flows" in path.relative_to(proj).parts:
                        continue
                    for m in ref.finditer(path.read_text()):
                        for name in re.findall(r"[a-z_][\w.]*", m.group(1)):
                            if "." in name:
                                self.assertIn(name, ids, f"{path.relative_to(PKG)}: {name}")


if __name__ == "__main__":
    unittest.main()
