"""SessionStart kancası: nightshift projesinde izin tablosu, dışında sessizlik; tablo beceri ayarlarıyla tutarlı.
Çalıştır: python3 -m unittest tests.test_session_context"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SCRIPT = PKG / "scripts" / "session_context.py"


def run(cwd: Path, stdin: str | None = None) -> subprocess.CompletedProcess:
    data = json.dumps({"cwd": str(cwd), "source": "startup"}) if stdin is None else stdin
    return subprocess.run([sys.executable, str(SCRIPT)], input=data, capture_output=True, text=True, cwd=PKG)


class SessionContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "p"
        shutil.copytree(PKG / "examples" / "projects" / "identity", self.root)
        (self.root / ".git").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_project_gets_the_table_from_any_subfolder(self):
        for cwd in (self.root, self.root / "src" / "app"):
            res = run(cwd)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("nightshift izin tablosu", res.stdout)
            self.assertIn("Sessizlik onay değildir", res.stdout)
            self.assertIn("nightshift layout audit --write-tests", res.stdout)

    def test_approved_plan_runs_without_asking_but_keeps_outward_steps_asked(self):
        out = run(self.root).stdout
        part = out.split("Onaylı plan yürütülürken", 1)[1].split("Yalnız kullanıcı başlatır", 1)[0]
        for step in ("nightshift close --merge", "nightshift plan advance", "nightshift block", "nightshift digest", "reviewer yine inceler"):
            self.assertIn(step, part)
        asked = part.split("Onaylı planda da kullanıcıya kalır", 1)[1]
        for step in ("push", "PR", "deploy", "planı değiştirmek", "onaysız fazı", "arch/decisions.yaml", "dışa açık"):
            self.assertIn(step, asked)

    def test_outside_a_project_or_on_bad_input_it_is_silent(self):
        (self.root / "arch" / "architecture.yaml").unlink()
        self.assertEqual(run(self.root).stdout, "")
        res = run(self.root, stdin="not json")
        self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_table_names_exactly_the_skills_only_the_user_can_start(self):
        want = sorted(f"/nightshift:{f.parent.name}" for f in (PKG / "skills").glob("*/SKILL.md")
                      if re.search(r"(?m)^disable-model-invocation:\s*true\s*$", f.read_text().split("---", 2)[1]))
        line = next(x for x in run(self.root).stdout.splitlines() if x.startswith("Yalnız kullanıcı başlatır:"))
        self.assertEqual(sorted(re.findall(r"/nightshift:\w+", line.split(".")[0])), want)
        self.assertTrue(want)

    def test_hook_is_registered_and_cannot_block_the_session(self):
        hooks = json.loads((PKG / "hooks" / "hooks.json").read_text())["hooks"]["SessionStart"]
        cmds = [h for e in hooks for h in e["hooks"]]
        self.assertTrue(any("session_context.py" in h["command"] for h in cmds))
        self.assertFalse(any(h.get("onFailure") == "block" for h in cmds))


if __name__ == "__main__":
    unittest.main()
