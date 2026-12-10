"""nightshift env: .env ile değer görmeden çalışma ve alt ajan korumaları."""
import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = PKG / "bin" / "nightshift"
SECRET = "cok-gizli-deger-42"


def load(name, rel):
    loader = importlib.machinery.SourceFileLoader(name, str(PKG / rel))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class EnvCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "backend").mkdir()
        (self.root / "backend/.env.example").write_text(
            "# Veritabanı bağlantısı\nDATABASE_URL=postgres://localhost/app\n# Oturum anahtarı\nSECRET_KEY=\nDEBUG=false\n")
        self.env = self.root / "backend/.env"
        self.env.write_text(f'DATABASE_URL=postgres://u:{SECRET}@h/db\nexport SECRET_KEY="{SECRET} x"\nEXTRA=\n# not\n')
        os.chmod(self.env, 0o600)

    def tearDown(self):
        self.tmp.cleanup()

    def nightshift(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(NIGHTSHIFT), "env", *args], cwd=self.root, input=stdin,
                              capture_output=True, text=True)

    def test_keys_and_check_never_print_values(self):
        out = self.nightshift().stdout
        self.assertIn("DATABASE_URL  dolu  # Veritabanı bağlantısı", out)
        self.assertIn("EXTRA         boş", out)
        res = self.nightshift("check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("eksik: DEBUG", res.stdout)
        self.assertIn("fazla (örnekte yok): EXTRA", res.stdout)
        self.assertIn("boş: EXTRA", res.stdout)
        for r in (out, res.stdout, res.stderr):
            self.assertNotIn(SECRET, r)

    def test_set_and_unset_touch_one_key_and_keep_permissions(self):
        self.assertIn("DEBUG eklendi", self.nightshift("set", "DEBUG", "--value", "true").stdout)
        res = self.nightshift("set", "SECRET_KEY", "--stdin", "--file", "backend/.env", stdin="yeni değer\n")
        self.assertIn("SECRET_KEY güncellendi (dolu)", res.stdout)
        self.assertNotIn("yeni", res.stdout)
        self.assertIn("EXTRA silindi", self.nightshift("unset", "EXTRA").stdout)
        text = self.env.read_text()
        self.assertIn(f"postgres://u:{SECRET}@h/db", text)            # öbür satır olduğu gibi
        self.assertIn('SECRET_KEY="yeni değer"', text)
        self.assertIn("# not", text)
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)
        self.assertEqual(self.nightshift("check").returncode, 0)
        self.assertEqual(self.nightshift("set", "1BAD", "--value", "x").returncode, 2)
        self.assertEqual(self.nightshift("set", "X").returncode, 2)          # değer yok


class EnvGuards(unittest.TestCase):
    def test_subagents_read_env_only_through_nightshift_env(self):
        bash = load("nightshift_guard_env_b", "scripts/guard_bash.py")
        read = load("nightshift_guard_env_r", "scripts/guard_read.py")
        run = lambda agent, cmd: bash.decide({"agent_type": agent, "tool_input": {"command": cmd}}, extra=set())[0]
        self.assertFalse(run("nightshift:writer", "cat backend/.env"))
        self.assertFalse(run("nightshift:reviewer", "grep -r KEY backend/.env.local"))
        self.assertTrue(run("nightshift:reviewer", "nightshift env check --file backend/.env"))
        self.assertFalse(run("nightshift:writer", "nightshift env set X --value 1"))
        self.assertTrue(run("nightshift:writer", "cat backend/.env.example"))
        self.assertFalse(read.decide({"agent_type": "nightshift:tester", "tool_name": "Read", "tool_input": {"file_path": "/w/backend/.env"}})[0])
        self.assertTrue(read.decide({"agent_type": "nightshift:tester", "tool_name": "Read", "tool_input": {"file_path": "/w/backend/.env.example"}})[0])

    def test_main_session_table_points_at_nightshift_env(self):
        ctx = load("nightshift_session_ctx_env", "scripts/session_context.py")
        self.assertIn("nightshift env keys", ctx.table())


if __name__ == "__main__":
    unittest.main()
