"""bin/nightshift testleri. Çalıştır: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import json
import re
from datetime import datetime, timedelta
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = PKG / "bin" / "nightshift"


def load_nightshift():
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(NIGHTSHIFT))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


OWNERSHIP = """\
version: 1
max_rounds: 2
areas:
  backend:
    paths: [src/**, tests/**]
    rules: .claude/rules/backend.md
    checks: [.claude/rules/checks/security.md]
    risk: C2
    test: ["python3 -m unittest"]
    lint: ["true"]
  db:
    paths: ["migrations/**"]
    rules: .claude/rules/db.md
    risk: C3
risk:
  C0: {review: false, approval: false}
  C2: {review: true, approval: false}
  C3: {review: true, approval: true}
"""


class Repo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.root = base / "proj"
        self.root.mkdir()
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("x = 1\n")
        (self.root / "src" / "b.py").write_text("y = 1\n")
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def plant_gates(self, ident, *gates, cwd=None, rc=0):
        wt = cwd or self.wt(ident)
        head = self.git("rev-parse", "HEAD", cwd=wt).strip()
        p = self.root / ".claude" / "work" / "events.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for g in gates:
                fh.write(json.dumps({"t": "2020-01-01T00:00:00", "who": "tester", "item": ident, "event": "gate",
                                     "data": {"gate": g, "commit": head, "rc": rc, "dirty": 0}}, ensure_ascii=False) + "\n")

    def nightshift(self, *args, cwd=None, env=None):
        args = list(args)
        if args[:1] == ["report"] and "--role" in args:
            role = args[args.index("--role") + 1] if args.index("--role") + 1 < len(args) else ""
            if role == "tester":
                passes = [args[i + 1].partition("=")[0] for i, a in enumerate(args)
                          if a == "--gate" and i + 1 < len(args) and args[i + 1].partition("=")[2].split(":")[0] == "pass"]
                if passes:
                    self.plant_gates(args[1], *passes, cwd=cwd)
        return subprocess.run([sys.executable, str(NIGHTSHIFT), *args], cwd=cwd or self.root, env={**self.env, **(env or {})}, capture_output=True, text=True)

    def open(self, *files, title="iş", area="backend", extra=()):
        a = ["open", "--title", title, "--area", area, *extra]
        for f in files:
            a += ["--file", f]
        return self.nightshift(*a)

    def low(self):
        """Alanı düşük riskli yapar: sınıf dosyalardan gelir, --risk ile düşürülemez."""
        (self.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP.replace("    risk: C2\n", "    risk: C0\n"))

    def wt(self, ident="W-0001"):
        return self.root.parent / "proj-wt" / ident

    def commit_in_wt(self, ident="W-0001", name="src/a.py", text="x = 2\n"):
        wt = self.wt(ident)
        (wt / name).write_text(text)
        self.git("add", "-A", cwd=wt)
        self.git("commit", "-q", "-m", "w", cwd=wt)

    def events(self):
        p = self.root / ".claude" / "work" / "events.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()]

    def cleanup(self):
        self.tmp.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.addCleanup(self.r.cleanup)

    def full_pass(self, ident="W-0001", reviewer=True):
        self.r.commit_in_wt(ident)
        self.assertEqual(self.r.nightshift("report", ident, "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass").returncode, 0)
        if reviewer:
            self.assertEqual(self.r.nightshift("report", ident, "--role", "reviewer", "--verdict", "uygun").returncode, 0)


class OpenTests(Base):
    def model(self, res):
        return re.search(r"inceleyici: (\w+)", res.stdout).group(1)

    def test_open_picks_reviewer_model(self):
        self.assertEqual(self.model(self.r.open("src/a.py")), "sonnet")                 # C2, onaysız
        res = self.r.nightshift("open", "--title", "göç", "--area", "db", "--file", "migrations/0001.py")
        self.assertEqual(self.model(res), "opus", res.stdout)                         # onay isteyen sınıf
        ns = load_nightshift()
        base = {"requires": {"review": True, "approval": False}, "files": ["src/a.py"]}
        self.assertEqual(ns.reviewer_model({**base, "flows": ["x.y.z"]}), "opus")
        self.assertEqual(ns.reviewer_model({**base, "files": ["src/a.py", "arch/x.yaml"]}), "opus")
        self.assertIsNone(ns.reviewer_model({**base, "requires": {"review": False, "approval": False}}))

    def test_rescope_and_show_recompute_reviewer_model(self):
        self.r.open("src/a.py")
        self.assertIn("inceleyici: sonnet", self.r.nightshift("show", "W-0001").stdout)
        res = self.r.nightshift("rescope", "W-0001", "--file", "migrations/0001.py", "--why", "göç")
        self.assertIn("inceleyici: opus", res.stdout)          # onay isteyen sınıfa çıktı
        self.assertIn("inceleyici: opus", self.r.nightshift("show", "W-0001").stdout)

    def test_show_for_role_gives_the_agent_its_context(self):
        """issue #8: ajan bağlamı iş kaydından gelir; ilgili kararlar kayıttan olduğu gibi alıntılanır."""
        (self.r.root / "arch").mkdir(exist_ok=True)
        (self.r.root / "arch/decisions.yaml").write_text(
            "decisions:\n"
            '  - {subject: "sıralama", choice: "A, B\'den önce gelir", why: "kullanıcı", packages: ["src"]}\n'
            '  - {subject: "kuyruk", choice: "db", why: "basit", flows: ["orders"]}\n'
            '  - {subject: "kimlik", choice: "oturum çerezi", why: "x"}\n'
            '  - {subject: "posta", choice: "ses", why: "ucuz", resources: [mail]}\n'
            '  - {subject: "sms", choice: "twilio", why: "y", resources: [sms]}\n')
        (self.r.root / "arch/system.yaml").write_text("resources:\n  mail: {via: mailer}\n  sms: {via: infra/sms}\n")
        self.r.open("src/a.py", "src/infra/mailer/client.py")
        out = self.r.nightshift("show", "W-0001", "--for", "writer", cwd=self.r.wt()).stdout
        self.assertIn(f"proje kökü {self.r.root}", out)
        self.assertIn(f"worktree {self.r.wt()}", out)
        self.assertIn("kural dosyaları: .claude/rules/backend.md", out)
        self.assertNotIn("kontrol dosyaları", out)
        self.assertIn("- sıralama: A, B'den önce gelir  (neden: kullanıcı)", out)
        self.assertNotIn("kuyruk", out)                                   # başka akışın kararı
        self.assertIn("- posta: ses", out)                                # kaynağın infra paketine dokunan iş
        self.assertNotIn("twilio", out)
        self.assertIn("genel kararlar", out)
        self.assertIn("- kimlik: oturum çerezi  (neden: x)", out)
        self.assertIn("kapı test: nightshift gate W-0001 test", out)
        out = self.r.nightshift("show", "W-0001", "--for", "tester").stdout
        self.assertNotIn("kural dosyaları", out)
        self.assertNotIn("sıralama", out)
        self.assertIn("kapı lint: nightshift gate W-0001 lint", out)
        out = self.r.nightshift("show", "W-0001", "--for", "reviewer").stdout
        self.assertIn("kontrol dosyaları: .claude/rules/checks/security.md", out)
        self.assertIn("tester raporu commit yok (tester raporu yok: inceleme başlamaz)", out)
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "düzeltilmeli", "--note", "must fix: a.py:1 x")
        head = self.r.git("rev-parse", "HEAD", cwd=self.r.wt()).strip()
        out = self.r.nightshift("show", "W-0001", "--for", "reviewer").stdout
        self.assertIn(f"tester raporu commit {head}", out)
        self.assertIn("önceki inceleme commit", out)
        self.assertIn("must fix: a.py:1 x", out)
        self.assertIn("kapatılacak bulgular (son inceleme): must fix: a.py:1 x", self.r.nightshift("show", "W-0001", "--for", "writer").stdout)
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=fail:tests/x.py:3 boom")
        self.assertIn(f"önceki tester raporu commit {head}: lint=pass, test=fail: tests/x.py:3 boom",
                      self.r.nightshift("show", "W-0001", "--for", "tester").stdout)

    def test_start_skill_parts_it_points_to_exist(self):
        skill = (PKG / "skills" / "start" / "SKILL.md").read_text()
        parts = re.findall(r"klasöründeki `([\w-]+\.md)`", skill)
        self.assertEqual(sorted(set(parts)), ["deploy.md", "flows.md", "plan.md"])
        for name in parts:
            self.assertTrue((PKG / "skills" / "start" / name).is_file(), name)

    def test_open_creates_record_lock_worktree_event(self):
        res = self.r.open("src/a.py")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.r.wt() / "src" / "a.py").exists())
        self.assertTrue((self.r.root / ".claude/work/locks/W-0001.lock").exists())
        self.assertTrue(list((self.r.root / ".claude/work").glob("W-0001-*.yaml")))
        self.assertEqual(self.r.events()[0]["event"], "created")

    def test_concurrent_open_only_one_wins(self):
        procs = [subprocess.Popen([sys.executable, str(NIGHTSHIFT), "open", "--title", f"p{i}", "--area", "backend", "--file", "src/a.py"],
                                  cwd=self.r.root, env=self.r.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(6)]
        codes = sorted(p.communicate() and p.returncode for p in procs)   # boruları okur ve kapatır
        self.assertEqual(codes.count(0), 1, codes)
        self.assertEqual(codes.count(5), 5, codes)
        self.assertEqual(len(list((self.r.root / ".claude/work").glob("W-*.yaml"))), 1)

    def test_path_overlap_rejected(self):
        self.assertEqual(self.r.open("src/").returncode, 0)
        res = self.r.open("src/a.py", title="ikinci")
        self.assertEqual(res.returncode, 5)
        self.assertIn("yol kesişimi", res.stderr)
        self.assertEqual(self.r.open("tests/t.py", title="ayrık").returncode, 0)

    def test_project_that_is_itself_a_worktree_keeps_its_own_records(self):
        other = self.r.root.parent / "proj2"
        self.r.git("worktree", "add", "-q", "-b", "feature", str(other))
        env = {"CLAUDE_PROJECT_DIR": str(other)}
        res = self.r.nightshift("open", "--title", "x", "--file", "src/a.py", "--area", "backend", cwd=other, env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((other / ".claude/work/events.jsonl").exists())
        self.assertFalse((self.r.root / ".claude/work/events.jsonl").exists())
        self.assertTrue((self.r.root.parent / "proj2-wt" / "W-0001").exists())
        self.assertIn("W-0001", self.r.nightshift("status", cwd=self.r.root.parent / "proj2-wt" / "W-0001", env={"CLAUDE_PROJECT_DIR": ""}).stdout)

    def test_resource_lock_blocks_disjoint_paths(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("    risk: C3\n", "    risk: C3\n    locks: [migration]\n"))
        self.assertEqual(self.r.nightshift("open", "--title", "a", "--area", "db", "--file", "migrations/0001.py").returncode, 0)
        res = self.r.nightshift("open", "--title", "b", "--area", "db", "--file", "migrations/0002.py")
        self.assertEqual(res.returncode, 5)
        self.assertIn("kaynak kilidi migration", res.stderr)

    def test_resource_lock_carried_from_every_area_of_the_job(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("    risk: C3\n", "    risk: C3\n    locks: [migration]\n", 1)
                       .replace("risk:\n  C0", "  arch:\n    paths: [\"arch/**\"]\n    rules: .claude/rules/backend.md\n    risk: C3\nrisk:\n  C0"))
        res = self.r.nightshift("open", "--title", "a", "--area", "arch", "--file", "arch/flows/x/x.yaml", "--file", "migrations/0001.py")
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.r.nightshift("open", "--title", "b", "--area", "db", "--file", "migrations/0002.py")
        self.assertEqual(res.returncode, 5, res.stdout + res.stderr)
        self.assertIn("kaynak kilidi migration", res.stderr)

    def test_open_from_worktree_uses_main_records(self):
        self.r.open("src/a.py")
        res = self.r.nightshift("status", cwd=self.r.wt())
        self.assertIn("W-0001", res.stdout)

    def test_unknown_risk_requires_review_and_approval(self):
        self.r.nightshift("open", "--title", "x", "--file", "src/b.py", "--risk", "C9")
        rec = (next((self.r.root / ".claude/work").glob("W-0001-*.yaml"))).read_text()
        self.assertIn("review: true", rec)
        self.assertIn("approval: true", rec)


class CloseTests(Base):
    def test_tester_pass_requires_gate_event(self):
        self.r.low()
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        res = subprocess.run([sys.executable, str(NIGHTSHIFT), "report", "W-0001", "--role", "tester", "--gate", "test=pass"],
                             cwd=self.r.root, env=self.r.env, capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn("gate olayı yok", res.stderr)

    def test_close_low_risk_after_tester(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass(reviewer=False)
        res = self.r.nightshift("close", "W-0001")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse((self.r.root / ".claude/work/locks/W-0001.lock").exists())
        self.assertEqual(self.r.open("src/a.py", title="yeni").returncode, 0)

    def test_close_refuses_a_branch_without_commits_but_abandon_works(self):
        self.r.low()
        self.r.open("src/a.py")
        head = self.r.git("rev-parse", "HEAD", cwd=self.r.wt("W-0001")).strip()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "lint=pass")
        res = self.r.nightshift("close", "W-0001", "--merge")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("dalda commit yok", res.stderr)
        self.assertEqual(self.r.git("rev-parse", "HEAD").strip(), head)
        res = self.r.nightshift("close", "W-0001", "--abandon", "--why", "zaten doğruydu")
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.r.nightshift("close", "W-0001", "--abandon", "--why", "ikinci kez")   # kapalı iş yeniden kapanmaz
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("zaten kapalı (abandoned)", res.stderr)

    def test_close_refuses_stale_commit(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass(reviewer=False)
        self.r.commit_in_wt(text="x = 3\n")
        res = self.r.nightshift("close", "W-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("bayat", res.stderr)

    def test_close_refuses_dirty_tree_and_missing_gate(self):
        self.r.low()
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=fail:1 hata")
        (self.r.wt() / "src" / "a.py").write_text("kirli\n")
        res = self.r.nightshift("close", "W-0001")
        self.assertIn("temiz değil", res.stderr)
        self.assertIn("kapı geçmedi: test", res.stderr)

    def test_close_requires_review_then_approval(self):
        self.r.open("src/a.py", extra=["--risk", "C3"])
        self.full_pass(reviewer=False)
        res = self.r.nightshift("close", "W-0001")
        self.assertIn("reviewer raporu yok", res.stderr)
        self.assertIn("insan onayı yok", res.stderr)
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "düzeltilmeli")
        self.assertIn("reviewer hükmü", self.r.nightshift("close", "W-0001").stderr)
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun")
        self.assertIn("insan onayı yok", self.r.nightshift("close", "W-0001").stderr)
        self.r.nightshift("approve", "W-0001", "--why", "tamam")
        self.assertEqual(self.r.nightshift("close", "W-0001").returncode, 0)

    def test_approval_goes_stale_after_new_commit(self):
        self.r.open("src/a.py", extra=["--risk", "C3"])
        self.full_pass()
        self.r.nightshift("approve", "W-0001")
        self.r.commit_in_wt(text="x = 9\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun")
        self.assertIn("onayı bayat", self.r.nightshift("close", "W-0001").stderr)

    def test_close_refuses_out_of_scope_change(self):
        self.r.low()
        self.r.open("src/a.py")
        self.r.commit_in_wt(name="src/b.py", text="y = 2\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.assertIn("kaydı dışında", self.r.nightshift("close", "W-0001").stderr)
        self.assertEqual(self.r.nightshift("scope", "W-0001").returncode, 1)


    def test_close_lists_every_stray_file_including_renamed_and_deleted(self):
        self.r.low()
        self.r.open("src/a.py")
        wt = self.r.wt()
        (wt / "src" / "b.py").write_text("y = 1\n")
        (wt / "src" / "c.py").write_text("z = 1\n")
        self.r.git("add", "-A", cwd=wt)
        self.r.git("commit", "-q", "-m", "w", cwd=wt)
        self.r.git("mv", "src/b.py", "src/d.py", cwd=wt)
        self.r.git("rm", "-q", "src/c.py", cwd=wt)
        self.r.git("commit", "-q", "-m", "w2", cwd=wt)
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        err = self.r.nightshift("close", "W-0001").stderr
        self.assertIn("kaydı dışında", err)
        self.assertIn("src/d.py", err)

    def test_close_refuses_when_record_has_no_base(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass(reviewer=False)
        rec_file = next((self.r.root / ".claude/work").glob("W-0001-*.yaml"))
        rec_file.write_text("".join(l for l in rec_file.read_text().splitlines(True) if not l.startswith("base:")))
        self.assertIn("taban commit yok", self.r.nightshift("close", "W-0001").stderr)


class CancelTests(Base):
    def test_cancel_releases_lock_and_frees_paths(self):
        self.r.open("src/a.py")
        lock = self.r.root / ".claude/work/locks/W-0001.lock"
        self.assertTrue(lock.exists())
        res = self.r.nightshift("cancel", "W-0001", "vazgeçildi")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(lock.exists())
        last = self.r.events()[-1]
        self.assertEqual((last["event"], last["to"], last["why"]), ("status", "cancelled", "vazgeçildi"))
        self.assertEqual(self.r.open("src/a.py").returncode, 0)

    def test_cancelled_record_and_event_match_schemas(self):
        nightshift = load_nightshift()
        self.r.open("src/a.py")
        self.r.nightshift("cancel", "W-0001", "vazgeçildi")
        rec = nightshift.parse_yaml(next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())
        rec.pop("_file", None)
        checker = SchemaTests()
        self.assertEqual(checker.check(checker.schema("work-item"), rec), [])
        for ev in self.r.events():
            self.assertEqual(checker.check(checker.schema("event"), ev), [], ev)

    def test_cancel_closed_job_refused_and_note_required(self):
        self.r.low()
        self.r.open("src/a.py")
        self.assertNotEqual(self.r.nightshift("cancel", "W-0001").returncode, 0)
        self.r.nightshift("cancel", "W-0001", "x")
        self.assertIn("zaten kapalı", self.r.nightshift("cancel", "W-0001", "y").stderr)

    def test_guard_blocks_cancel_for_subagents_and_skills_say_so(self):
        guard = (PKG / "scripts" / "guard_bash.py").read_text()
        self.assertIn('"cancel"', guard)
        for name in ("start", "work"):
            self.assertIn("nightshift cancel", (PKG / "skills" / name / "SKILL.md").read_text())
        self.assertEqual(subprocess.run([sys.executable, str(PKG / "scripts" / "guard_bash.py"), "--self-test"], capture_output=True).returncode, 0)


class ScopeTests(Base):
    def test_scope_finds_record_by_branch_field_and_base(self):
        self.r.git("checkout", "-q", "-b", "feature-x")
        work = self.r.root / ".claude" / "work"
        work.mkdir(parents=True, exist_ok=True)
        (work / "W-0005-x.yaml").write_text('id: W-0005\ntitle: x\nstatus: in_progress\nowner: o\nbranch: feature-x\nfiles:\n  - src/a.py\nnext: n\nupdated: 2026-01-01T00:00\n')
        (self.r.root / "src" / "a.py").write_text("x = 5\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "a")
        self.assertEqual(self.r.nightshift("scope", "--base", "main").returncode, 0)
        (self.r.root / "src" / "b.py").write_text("y = 5\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "b")
        res = self.r.nightshift("scope", "--base", "main")
        self.assertEqual(res.returncode, 1)
        self.assertIn("src/b.py", res.stderr)

    def test_scope_without_record_fails(self):
        self.r.git("checkout", "-q", "-b", "kayitsiz")
        res = self.r.nightshift("scope", "--base", "main")
        self.assertEqual(res.returncode, 1)
        self.assertIn("iş kaydı yok", res.stderr)


class AgingTests(Base):
    def age(self, ident, days):
        f = next((self.r.root / ".claude/work").glob(f"{ident}-*.yaml"))
        old = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        f.write_text(re.sub(r"^updated: .*$", f"updated: {old}", f.read_text(), flags=re.M))

    def test_claim_restarts_the_budget_after_a_long_block(self):
        self.r.open("src/a.py")
        f = next((self.r.root / ".claude/work").glob("W-0001-*.yaml"))
        past = (datetime.now() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%S")
        f.write_text(re.sub(r"^deadline: .*$", f"deadline: {past}", f.read_text(), flags=re.M))
        self.assertEqual(self.r.nightshift("beat", "W-0001").returncode, 4)                    # bütçe aşıldı
        self.r.nightshift("block", "W-0001", "dogrulama-basarisiz", "veritabanı yok")
        self.assertEqual(self.r.nightshift("claim", "W-0001").returncode, 0)
        self.assertEqual(self.r.nightshift("beat", "W-0001").returncode, 0)                    # kullanıcı cevapladı: bütçe yeniden

    def test_archive_deletes_merged_branches_and_keeps_unmerged(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass("W-0001", reviewer=False)
        self.assertEqual(self.r.nightshift("close", "W-0001", "--merge", "--remove-worktree").returncode, 0)
        self.r.open("src/b.py", title="iki")
        self.r.commit_in_wt("W-0002", name="src/b.py", text="y = 42  # yaşlanma\n")
        self.r.nightshift("report", "W-0002", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.assertEqual(self.r.nightshift("close", "W-0002").returncode, 0)                 # birleştirilmedi
        self.age("W-0001", 10)
        self.age("W-0002", 10)
        res = self.r.nightshift("archive", "--days", "7")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("silinen dal (ana dala birleşmiş): 1", res.stdout)
        self.assertIn("duran dal", res.stdout)
        branches = self.r.git("branch", "--format=%(refname:short)").split()
        self.assertNotIn("nightshift/W-0001", branches)
        self.assertIn("nightshift/W-0002", branches)

    def test_digest_shows_a_silent_job_without_changing_it(self):
        self.r.open("src/a.py")
        lock = self.r.root / ".claude/work/locks/W-0001.lock"
        old = time.time() - 3 * 86400
        os.utime(lock, (old, old))
        out = self.r.nightshift("digest").stdout
        self.assertIn("kesik işler", out)
        self.assertIn("W-0001 kesik (3 gün)", out)
        self.assertIn("status: in_progress", next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())


class RescopeOutsidePlanTests(Base):
    def test_rescope_refreshes_gate_command_of_a_job_without_task(self):
        self.r.open("src/a.py")
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace('test: ["python3 -m unittest"]', 'test: ["python3 -m unittest -v"]'))
        res = self.r.nightshift("rescope", "W-0001")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("python3 -m unittest -v", res.stdout)
        self.assertIn("python3 -m unittest -v", next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())
        self.assertIn("güncel", self.r.nightshift("rescope", "W-0001").stdout)


    def test_rescope_adds_files_to_a_job_without_task(self):
        self.r.open("src/a.py")
        self.assertEqual(self.r.nightshift("rescope", "W-0001", "--file", "src/b.py").returncode, 2)   # neden ister
        res = self.r.nightshift("rescope", "W-0001", "--file", "src/b.py", "--why", "a'yı kullanan test")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.r.commit_in_wt(name="src/b.py", text="y = 2\n")
        self.assertEqual(self.r.nightshift("scope", "W-0001", cwd=self.r.wt()).returncode, 0)   # artık kapsam içinde
        self.assertEqual(self.r.open("src/b.py", title="ikinci").returncode, 5)   # kilit yeni dosyayı taşır

    def test_test_app_without_tests_run_refuses_without_writing(self):
        self.r.open("src/a.py")
        own = self.r.root / ".claude/ownership.yaml"
        own.write_text(own.read_text().replace('test: ["python3 -m unittest"]', "test: app"))
        (self.r.root / "arch").mkdir(exist_ok=True)
        (self.r.root / "arch/architecture.yaml").write_text("standard: backend\nroot: src\n")   # tests.run yok
        before = next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text()
        res = self.r.nightshift("rescope", "W-0001", "--file", "src/b.py", "--why", "x")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("tests.run yok", res.stderr)
        self.assertEqual(next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text(), before)   # ret kayda dokunmaz
        self.assertEqual(self.r.open("src/c.py", title="iki").returncode, 2)   # yeni iş de açılmaz
        (self.r.root / "arch/architecture.yaml").write_text("standard: backend\nroot: src\ntests:\n  run: \"python3 -m unittest {ids}\"\n")
        res = self.r.open("src/c.py", title="üç")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("python3 -m unittest tests", res.stdout)

    def test_rescope_file_raises_class_and_checks_overlap_and_path(self):
        self.r.open("src/a.py")
        self.assertEqual(self.r.open("migrations/0001.py", title="göç", area="db").returncode, 0)
        busy = self.r.nightshift("rescope", "W-0001", "--file", "migrations/0001.py", "--why", "x")
        self.assertEqual(busy.returncode, 5, busy.stdout + busy.stderr)
        res = self.r.nightshift("rescope", "W-0001", "--file", "migrations/0002.py", "--why", "x")
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text()
        self.assertIn("risk: C3", rec)
        self.assertIn("approval: true", rec)

    def test_rescope_file_takes_resource_lock(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("    risk: C3\n", "    risk: C3\n    locks: [migration]\n"))
        self.r.open("src/a.py")
        self.assertEqual(self.r.open("migrations/0001.py", title="göç", area="db").returncode, 0)
        busy = self.r.nightshift("rescope", "W-0001", "--file", "migrations/0002.py", "--why", "x")
        self.assertEqual(busy.returncode, 5, busy.stdout + busy.stderr)   # başka yol, aynı kaynak kilidi
        self.assertIn("kaynak kilidi migration", busy.stderr)
        self.r.nightshift("cancel", "W-0002", "x")
        self.assertEqual(self.r.nightshift("rescope", "W-0001", "--file", "migrations/0002.py", "--why", "x").returncode, 0)
        self.assertEqual(self.r.open("migrations/0003.py", title="üçüncü", area="db").returncode, 5)   # kilit işe geçti

    def test_flag_backlog_works_without_plan(self):
        self.r.open("src/a.py")
        res = self.r.nightshift("flag", "W-0001", "lib/text", "ortak kısaltma", "--backlog")
        self.assertEqual(res.returncode, 2)
        self.assertIn("--topic", res.stderr)   # konu anahtarı ve önem ister
        legacy = self.r.root / ".claude/plan/backlog.yaml"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text("items:\n  - {title: eski not, target: lib/old, from: W-0000, by: reviewer, at: '2026-01-01T00:00:00'}\n")
        res = self.r.nightshift("flag", "W-0001", "lib/text", "ortak kısaltma", "--backlog", "--topic", "abbrev", "--severity", "quality")
        self.assertEqual(res.returncode, 0, res.stderr)
        listing = self.r.nightshift("plan", "backlog").stdout   # liste plansız da çalışır
        self.assertIn("B1   ?", listing)                         # kimliksiz eski satır sırayla numaralanır
        self.assertIn("B2   quality  lib/text", listing)
        self.assertIn("ortak kısaltma", (self.r.root / ".claude/plan/backlog.yaml").read_text())
        self.assertNotEqual(self.r.nightshift("flag", "W-0001", "lib/text", "bekle").returncode, 0)   # bekletmek plan ister
        self.assertEqual(self.r.nightshift("plan", "init").returncode, 0)
        self.assertIn("ortak kısaltma", (self.r.root / ".claude/plan/backlog.yaml").read_text())   # init birikimi korur


class GateTests(Base):
    def test_gate_runs_the_recorded_command_and_kills_a_hanging_one(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace('test: ["python3 -m unittest"]',
                                         'test: ["python3 -c \\"import time; time.sleep(600)\\""]')
                       .replace("max_rounds: 2\n", "max_rounds: 2\ngate_timeout_minutes: 0.05\n"))
        self.r.git("commit", "-qam", "asılı kapı")
        self.r.open("src/a.py")
        t0 = time.monotonic()
        res = self.r.nightshift("gate", "W-0001", "test")
        self.assertEqual(res.returncode, 124, res.stdout + res.stderr)
        self.assertLess(time.monotonic() - t0, 30)
        self.assertIn("süre sınırını aştı", res.stdout)
        ok = self.r.nightshift("gate", "W-0001", "lint")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("çıkış 0", ok.stdout)
        self.assertEqual(self.r.nightshift("gate", "W-0001", "deploy").returncode, 1)


class RoundBlockTests(Base):
    def test_round_limit(self):
        self.r.open("src/a.py")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)
        res = self.r.nightshift("round", "W-0001")
        self.assertEqual(res.returncode, 3)
        self.assertIn("tur sınırı", res.stderr)
        self.assertIn("--why", res.stderr)                                     # kullanıcı evet derse yolu söyler
        more = self.r.nightshift("round", "W-0001", "--why", "kullanıcı: bir tur daha aç")   # sınırdan sonra yalnız kullanıcının sözüyle
        self.assertEqual(more.returncode, 0, more.stderr)
        self.assertIn("tur 3/2", more.stdout)
        self.assertEqual(self.rounds()[-1]["data"]["asked"], "kullanıcı: bir tur daha aç")

    def rounds(self):
        return [e for e in self.r.events() if (e.get("data") or {}).get("kind") == "round"]

    def uygun_at_head(self, repo=None, ident="W-0001"):
        repo = repo or self.r
        repo.commit_in_wt(ident)
        repo.nightshift("report", ident, "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        repo.nightshift("report", ident, "--role", "reviewer", "--verdict", "uygun")

    def assert_round_refused(self):
        before = len(self.rounds())
        res = self.r.nightshift("round", "W-0001")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(len(self.rounds()), before)   # ret turu harcamaz
        self.assertEqual(self.r.nightshift("round", "W-0001", "--why", "  ").returncode, 2)   # boş söz sayılmaz
        self.assertEqual(len(self.rounds()), before)

    def test_round_refused_when_green_and_reviewer_uygun(self):
        self.r.open("src/a.py")
        self.uygun_at_head()
        self.assert_round_refused()
        ok = self.r.nightshift("round", "W-0001", "--why", "kullanıcı: should fix'i de düzelt")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(self.rounds()[-1]["data"]["asked"], "kullanıcı: should fix'i de düzelt")

    def test_round_refused_when_only_human_approval_is_missing(self):
        self.assertEqual(self.r.open("migrations/0001.py", area="db").returncode, 0)   # C3: onay ister
        (self.r.wt() / "migrations").mkdir()
        self.r.commit_in_wt(name="migrations/0001.py")
        self.r.nightshift("report", "W-0001", "--role", "tester")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun")
        self.assertIn("insan onayı", self.r.nightshift("close", "W-0001").stderr)
        self.assert_round_refused()

    def test_derived_file_on_the_work_branch_gets_a_way_out(self):
        """issue #8: türetilen dosya iş dalına girince kapanış nasıl çıkılacağını söyler (kapanış ana dalda yeniler)."""
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        (self.r.wt() / "arch").mkdir(exist_ok=True)
        self.r.commit_in_wt(name="arch/entries.yaml", text="http: {}\n")
        err = self.r.nightshift("close", "W-0001").stderr
        self.assertIn("türetilen dosya iş dalında: arch/entries.yaml", err)
        self.assertIn("rm -q -- arch/entries.yaml", err)              # tabanda yoktu: silinir
        self.assertNotIn("iş kaydı dışında değişiklik: arch/entries.yaml", err)

    def test_derived_file_already_in_base_is_checked_out_from_base(self):
        (self.r.root / "arch").mkdir(exist_ok=True)
        (self.r.root / "arch" / "auth.yaml").write_text("auth: {}\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "auth")
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        self.r.commit_in_wt(name="arch/auth.yaml", text="auth: {x: 1}\n")
        err = self.r.nightshift("close", "W-0001").stderr
        self.assertIn("checkout", err)
        self.assertIn("-- arch/auth.yaml", err)
        self.assertNotIn("rm -q", err)

    def test_round_allowed_when_close_would_fail_for_other_reasons(self):
        self.r.open("src/a.py")
        (self.r.wt() / "src" / "b.py").write_text("y = 9\n")   # iş kaydı dışında dosya
        self.uygun_at_head()
        self.assertIn("src/b.py", self.r.nightshift("close", "W-0001").stderr)
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_round_allowed_when_reviewer_says_fix(self):
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "düzeltilmeli")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_round_allowed_when_gate_red(self):
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=fail")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_round_allowed_when_review_stale(self):
        self.r.open("src/a.py")
        self.uygun_at_head()
        self.r.commit_in_wt(text="x = 4\n")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_round_allowed_after_human_reject(self):
        self.r.open("src/a.py")
        self.uygun_at_head()
        self.r.nightshift("reject", "W-0001", "--why", "kullanıcı başka davranış istiyor")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_round_allowed_when_blocked(self):
        self.r.open("src/a.py")
        self.uygun_at_head()
        self.r.nightshift("block", "W-0001", "eksik-baglam", "soru")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)   # tur engeli kaldırır

    def test_round_allowed_without_reviewer_report(self):
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.assertEqual(self.r.nightshift("round", "W-0001").returncode, 0)

    def test_show_keeps_full_reviewer_note_and_commit(self):
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        long = "must fix: " + "a" * 400 + " SON"
        self.r.nightshift("report", "W-0001", "--role", "writer", "--note", "w" * 400 + " WSON")
        self.r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "düzeltilmeli", "--note", long)
        show = self.r.nightshift("show", "W-0001").stdout
        head = self.r.git("rev-parse", "HEAD", cwd=self.r.wt())
        self.assertIn(f"commit {head[:10]} hüküm düzeltilmeli", show)   # yeniden inceleme commit'i buradan doğrular
        self.assertIn(" SON", show)          # "N bulgu daha" notu kesilmez
        self.assertNotIn(" WSON", show)      # diğer roller kısa kalır

    def test_block_and_claim(self):
        self.r.open("src/a.py")
        self.assertEqual(self.r.nightshift("block", "W-0001", "yetki-yok", "migrations/ yazılabilir mi?").returncode, 0)
        self.assertEqual(self.r.nightshift("block", "W-0001", "baska", "x").returncode, 2)
        status = self.r.nightshift("status").stdout
        self.assertIn("ENGEL W-0001 (yetki-yok)", status)
        self.assertIn("yetki-yok=1", status)
        self.assertIn("iş engelli", self.r.nightshift("close", "W-0001").stderr)
        self.assertEqual(self.r.nightshift("claim", "W-0001").returncode, 0)

    def test_stale_lock_dropped_and_path_freed(self):
        self.r.open("src/a.py")
        lock = self.r.root / ".claude/work/locks/W-0001.lock"
        old = time.time() - 7200
        os.utime(lock, (old, old))
        out = self.r.nightshift("status").stdout
        self.assertIn("kilit düşürüldü: W-0001", out)
        self.assertFalse(lock.exists())
        self.assertEqual(self.r.open("src/a.py", title="devralan").returncode, 0)
        self.assertEqual(self.r.nightshift("beat", "W-0001").returncode, 1)  # kilidi düşen iş canlı sayılmaz

    def test_beat_keeps_lock_alive(self):
        self.r.open("src/a.py")
        lock = self.r.root / ".claude/work/locks/W-0001.lock"
        old = time.time() - 7200
        os.utime(lock, (old, old))
        self.assertEqual(self.r.nightshift("beat", "W-0001").returncode, 0)
        self.assertNotIn("düşürüldü", self.r.nightshift("status").stdout)

    def test_budget_exceeded_on_beat(self):
        self.r.open("src/a.py")
        rec = next((self.r.root / ".claude/work").glob("W-0001-*.yaml"))
        rec.write_text(rec.read_text().replace("deadline: ", "deadline: 2000-01-01T00:00:00 #"))
        self.assertEqual(self.r.nightshift("beat", "W-0001").returncode, 4)


class AreaAndYamlTests(Base):
    def test_area_resolves_and_flags_unowned(self):
        out = json.loads(self.r.nightshift("area", "src/a.py", "migrations/0001.py").stdout)
        self.assertEqual(sorted(out["areas"]), ["backend", "db"])
        self.assertTrue(out["split"])
        out = json.loads(self.r.nightshift("area", "src/a.py", "FROZEN").stdout)
        self.assertEqual(out["unowned"], ["FROZEN"])
        self.assertIsNone(out["risk"])
        self.assertTrue(out["requires"]["approval"])

    def test_flow_contract_stays_with_code_job(self):
        """R2 kilidi: akış dosyası ayrı arch alanındayken area "böl" diyordu; akış işi kod işinin testleri olmadan
        flows kapısını geçemiyor, kod işi akış dosyasına dokunamıyordu. Akış dosyası kod işinde kalır. Sınıfı kod verir
        (uçtan uca deneme: her özellik görevi akış klasörü yüzünden C3 sayılıyordu); niyet değişikliği kapanışta onay ister."""
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("risk:\n  C0", "  arch:\n    paths: [\"arch/**\"]\n    rules: .claude/rules/backend.md\n    risk: C3\nrisk:\n  C0"))
        out = json.loads(self.r.nightshift("area", "src/a.py", "arch/flows/support/support.yaml").stdout)
        self.assertEqual(sorted(out["areas"]), ["arch", "backend"])
        self.assertFalse(out["split"])
        self.assertEqual(out["area"], "backend")   # kural ve kapılar kodun alanından
        self.assertEqual(out["risk"], "C2")
        self.assertFalse(out["requires"]["approval"])
        flow_only = json.loads(self.r.nightshift("area", "arch/flows/support/support.yaml").stdout)
        self.assertEqual((flow_only["risk"], flow_only["requires"]["approval"]), ("C3", True))   # yalnız akış: arch sınıfı
        res = self.r.open("src/a.py", "arch/flows/support/support.yaml", area=out["area"], extra=("--flow", "support.support.close"))
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = load_nightshift().parse_yaml(next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())
        self.assertEqual(rec["files"], ["src/a.py", "arch/flows/support/support.yaml"])
        self.assertEqual(rec["gates"], ["lint", "test", "flows"])   # kodun kapıları ve akış kapısı aynı işte
        self.assertEqual(rec["risk"], "C2")
        self.assertFalse(rec["requires"]["approval"])
        # korumalar gevşemez: akış dışı mimari dosya ya da başka gerçek alan yine böler
        self.assertTrue(json.loads(self.r.nightshift("area", "src/a.py", "arch/architecture.yaml").stdout)["split"])
        out = json.loads(self.r.nightshift("area", "src/a.py", "arch/flows/support/support.yaml", "migrations/0001.py").stdout)
        self.assertTrue(out["split"])
        self.assertNotIn("area", out)
        self.assertFalse(json.loads(self.r.nightshift("area", "arch/flows/support/support.yaml").stdout)["split"])

    def test_exclude_and_unowned(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("paths: [src/**, tests/**]", "paths: [src/**, tests/**]\n    exclude: [src/b.py]").replace("risk:\n  C0", "unowned: [.claude/**]\nrisk:\n  C0"))
        out = json.loads(self.r.nightshift("area", "src/a.py", "src/b.py").stdout)
        self.assertEqual(out["unowned"], ["src/b.py"])
        res = self.r.nightshift("unowned")
        self.assertEqual(res.returncode, 1)
        self.assertIn("src/b.py", res.stderr)

    def test_flow_quote_opens_only_at_value_start(self):
        p = load_nightshift().parse_yaml
        self.assertEqual(p("a: {k: Postgres'e, j: 1}"), {"a": {"k": "Postgres'e", "j": 1}})
        self.assertEqual(p("a: [a'', b]"), {"a": ["a''", "b"]})
        self.assertEqual(p("a: {k: it''s, j: 1}"), {"a": {"k": "it''s", "j": 1}})
        self.assertEqual(p("a: {x: [\"p]q\", \"r\"], y: 1}"), {"a": {"x": ["p]q", "r"], "y": 1}})
        self.assertEqual(p("a: {k: 'O''Neil, J', j: ['it''s', x]}"), {"a": {"k": "O'Neil, J", "j": ["it's", "x"]}})
        self.assertEqual(p("a:\n  id : 1\n"), {"a": {"id": 1}})

    def test_yaml_reads_legacy_record_and_roundtrips(self):
        nightshift = load_nightshift()
        legacy = (PKG / "tests" / "fixtures" / "legacy-record.yaml").read_text()
        data = nightshift.parse_yaml(legacy)
        self.assertEqual(data["id"], "W-0002")
        self.assertEqual(data["overlaps_with"], ["W-0001"])
        self.assertEqual(data["plan"], None)
        self.assertEqual(len(data["files"]), 10)
        self.assertEqual(nightshift.parse_yaml(nightshift.dump_yaml(data)), data)

    def test_status_reads_legacy_records(self):
        work = self.r.root / ".claude/work"
        work.mkdir(parents=True, exist_ok=True)
        (work / "W-0002-eski.yaml").write_text((PKG / "tests/fixtures/legacy-record.yaml").read_text())
        out = self.r.nightshift("status").stdout
        self.assertIn("W-0002 [awaiting_human]", out)
        # eski kaydın dosyalarıyla kesişen yeni iş reddedilir
        self.assertEqual(self.r.nightshift("open", "--title", "y", "--file", "app/migrations/FROZEN").returncode, 5)


class SchemaTests(Base):
    """Küçük yapısal doğrulayıcı: required, enum, pattern, type, additionalProperties."""

    def check(self, schema, value, path="$"):
        import re
        errs = []
        t = schema.get("type")
        types = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
        if t:
            ok = any(isinstance(value, types[x]) and not (x == "integer" and isinstance(value, bool)) for x in ([t] if isinstance(t, str) else t))
            if not ok:
                return [f"{path}: tür {t}"]
        if "enum" in schema and value not in schema["enum"]:
            errs.append(f"{path}: enum")
        if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: desen")
        if isinstance(value, dict):
            for k in schema.get("required", []):
                if k not in value:
                    errs.append(f"{path}: {k} eksik")
            props = schema.get("properties", {})
            for k, v in value.items():
                if k in props:
                    errs += self.check(props[k], v, f"{path}.{k}")
                elif isinstance(schema.get("additionalProperties"), dict):
                    errs += self.check(schema["additionalProperties"], v, f"{path}.{k}")
                elif schema.get("additionalProperties") is False:
                    errs.append(f"{path}: fazladan alan {k}")
        if isinstance(value, list) and "items" in schema:
            for i, v in enumerate(value):
                errs += self.check(schema["items"], v, f"{path}[{i}]")
        return errs

    def schema(self, name):
        return json.loads((PKG / "schemas" / f"{name}.schema.json").read_text())

    def test_written_records_events_and_ownership_match_schemas(self):
        nightshift = load_nightshift()
        self.r.open("src/a.py")
        self.r.nightshift("round", "W-0001")
        self.r.nightshift("block", "W-0001", "eksik-baglam", "soru")
        self.r.nightshift("claim", "W-0001")
        self.full_pass()
        self.r.nightshift("approve", "W-0001")
        rec = nightshift.parse_yaml(next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())
        rec.pop("_file", None)
        self.assertEqual(self.check(self.schema("work-item"), rec), [])
        for ev in self.r.events():
            self.assertEqual(self.check(self.schema("event"), ev), [], ev)
        own = nightshift.parse_yaml(OWNERSHIP)
        self.assertEqual(self.check(self.schema("ownership"), own), [])
        legacy = nightshift.parse_yaml((PKG / "tests/fixtures/legacy-record.yaml").read_text())
        self.assertEqual(self.check(self.schema("work-item"), legacy), [])


class IndependenceTests(unittest.TestCase):
    def test_no_project_specific_names_in_tracked_files(self):
        import re
        banned = re.compile("|".join(["gl" + "c", "gir" + "vak", "get_?last_?" + "check", "/Us" + "ers/", "REL" + "EASED", "pony" + "tail"]), re.I)
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=PKG, capture_output=True, text=True, check=True).stdout.split()
        hits = []
        for name in files:
            try:
                text = (PKG / name).read_text()
            except (UnicodeDecodeError, FileNotFoundError):
                continue
            hits += [f"{name}:{n}" for n, line in enumerate(text.splitlines(), 1) if banned.search(line)]
        self.assertEqual(hits, [])


class ExampleTests(unittest.TestCase):
    def test_example_ownership_matches_schema_and_files_exist(self):
        nightshift = load_nightshift()
        own = nightshift.parse_yaml((PKG / "examples/.claude/ownership.yaml").read_text())
        checker = SchemaTests()
        self.assertEqual(checker.check(checker.schema("ownership"), own), [])
        for row in own["areas"].values():
            for ref in [row["rules"], *(row.get("checks") or [])]:
                self.assertTrue((PKG / "examples" / ref).exists(), ref)
        self.assertTrue(set(own["areas"]["db"]["locks"]))

    def test_example_resolves_areas_with_nightshift_area(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "p"
            (root / ".claude").mkdir(parents=True)
            (root / ".claude" / "ownership.yaml").write_text((PKG / "examples/.claude/ownership.yaml").read_text())
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
            out = json.loads(subprocess.run([sys.executable, str(NIGHTSHIFT), "area", "app/routes/a.py", "migrations/0001.py", "migrations/FROZEN"],
                                            cwd=root, env=env, capture_output=True, text=True).stdout)
            self.assertEqual(sorted(out["areas"]), ["api", "db"])
            self.assertEqual(out["unowned"], ["migrations/FROZEN"])


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_selftest_passes(self):
        res = subprocess.run([sys.executable, str(PKG / "benchmarks" / "run.py"), "--selftest"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout[-2000:])


class RoleTextTests(unittest.TestCase):
    def test_reviewer_groups_findings_and_limits_count(self):
        text = (PKG / "agents" / "reviewer.md").read_text()
        for needle in ("must fix", "should fix", "nice to have", "En fazla 10 bulgu", "sayısını yaz"):
            self.assertIn(needle, text)
        self.assertIn("yalnız must fix varsa", text)

    def test_block_examples_use_cli_argument_order(self):
        import re
        states = "eksik-baglam|yetki-yok|karar-celiskisi|dogrulama-basarisiz"
        for path in list((PKG / "agents").glob("*.md")) + list((PKG / "skills").glob("*/SKILL.md")):
            text = path.read_text()
            self.assertIsNone(re.search(rf"nightshift block ({states}) W-", text), path.name)
            for m in re.finditer(r"nightshift block (\S+) (\S+)", text):
                if m.group(1).startswith("W-"):
                    self.assertRegex(m.group(2), states, path.name)

    def test_agent_texts_never_tell_agents_to_cancel(self):
        for path in list((PKG / "agents").glob("*.md")) + list((PKG / "skills").glob("*/SKILL.md")):
            for line in path.read_text().splitlines():
                if "nightshift cancel" in line:
                    self.assertRegex(line.lower(), r"çağırma|yalnız insan|ajan", f"{path.name}: {line}")


class AuditFixes(Base):
    """Denetimde bulunan açıklar: her biri bir kez tekrarlandı, burada kapalı kalıyor."""

    def test_closed_job_cannot_be_reopened(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass(reviewer=False)
        self.assertEqual(self.r.nightshift("close", "W-0001").returncode, 0)
        for cmd in (["reject", "W-0001", "--why", "x"], ["block", "W-0001", "eksik-baglam", "s"], ["round", "W-0001"],
                    ["approve", "W-0001", "--why", "x"], ["report", "W-0001", "--role", "tester", "--gate", "test=pass"]):
            res = self.r.nightshift(*cmd)
            self.assertNotEqual(res.returncode, 0, cmd)
            self.assertIn("kapalı", res.stderr, cmd)
        self.assertIn("status: done", next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())

    def test_pattern_scope_does_not_open_the_whole_directory(self):
        nightshift = load_nightshift()
        self.assertTrue(nightshift.in_scope("src/a.py", "src/*.py"))
        self.assertFalse(nightshift.in_scope("src/deep/secret.txt", "src/*.py"))
        self.assertTrue(nightshift.in_scope("src/deep/x.py", "src/deep/"))
        self.assertTrue(nightshift.in_scope("src/deep/x.py", "src/deep"))
        self.assertFalse(nightshift.in_scope("src/deeper/x.py", "src/deep"))
        self.r.low()
        self.r.open("src/*.py")
        wt = self.r.wt()
        (wt / "src" / "deep").mkdir()
        self.r.commit_in_wt(name="src/deep/secret.txt", text="s\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.assertIn("src/deep/secret.txt", self.r.nightshift("close", "W-0001").stderr)

    def test_risk_comes_from_files_and_cannot_be_lowered(self):
        res = self.r.nightshift("open", "--title", "x", "--area", "backend", "--file", "migrations/001.sql")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("C3", res.stdout)  # alan backend (C2) dense de dosya db alanında
        res = self.r.open("src/a.py", extra=["--risk", "C0"])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("düşürülemez", res.stderr)
        self.assertEqual(self.r.open("src/a.py", extra=["--risk", "C3"]).returncode, 0)

    def test_unowned_file_cannot_enter_a_job(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("risk:\n  C0", "unowned: [migrations/FROZEN]\nrisk:\n  C0"))
        res = self.r.nightshift("open", "--title", "x", "--area", "db", "--file", "migrations/FROZEN")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("unowned", res.stderr)

    def test_area_reports_the_strictest_risk_not_alphabetical(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("C0", "low").replace("C2", "mid").replace("C3", "high"))
        out = json.loads(self.r.nightshift("area", "src/a.py", "migrations/1.sql").stdout)
        self.assertEqual(out["risk"], "high")

    def test_tester_report_taken_on_dirty_tree_does_not_close(self):
        self.r.low()
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        (self.r.wt() / "src" / "a.py").write_text("x = 3\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.r.git("checkout", "--", "src/a.py", cwd=self.r.wt())
        res = self.r.nightshift("close", "W-0001")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("kirli ağaçta", res.stderr)

    def test_approval_reason_ignores_a_change_that_came_in_by_merging_the_target(self):
        """issue #17: iş dalına hedef dalın sonradan birleşen içeriği (başka işin onaylı değişikliği) bu işin gerekçesi sayılmaz."""
        (self.r.root / "arch").mkdir()
        (self.r.root / "arch" / "architecture.yaml").write_text("standard: backend\nroot: src\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "arch")
        self.r.low()
        self.r.nightshift("open", "--title", "x", "--area", "backend", "--file", "src/a.py")
        (self.r.root / "arch" / "architecture.yaml").write_text("standard: backend\nroot: src\n# başka iş\n")   # başka iş birleşti
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "başka iş")
        wt = self.r.wt()
        self.r.git("merge", "-q", "--no-edit", "main", cwd=wt)                                              # claim'in yaptığı gibi
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        res = self.r.nightshift("close", "W-0001")
        self.assertNotIn("architecture.yaml değişti", res.stderr)
        self.assertNotIn("arch/architecture.yaml", res.stderr)                                              # kapsam dışı sayılmaz

    def test_approval_reason_still_sees_the_jobs_own_manifest_change(self):
        (self.r.root / "arch").mkdir()
        (self.r.root / "arch" / "architecture.yaml").write_text("standard: backend\nroot: src\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "arch")
        self.r.low()
        self.r.nightshift("open", "--title", "x", "--area", "backend", "--file", "src/a.py", "--file", "arch/")
        self.r.commit_in_wt(name="arch/architecture.yaml", text="standard: backend\nroot: src\n# benim\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.assertIn("architecture.yaml değişti", self.r.nightshift("close", "W-0001").stderr)

    def test_approval_reason_survives_a_branch_merged_by_hand_before_close(self):
        (self.r.root / "arch").mkdir()
        (self.r.root / "arch" / "architecture.yaml").write_text("standard: backend\nroot: src\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "arch")
        self.r.low()
        self.r.nightshift("open", "--title", "x", "--area", "backend", "--file", "src/a.py", "--file", "arch/")
        wt = self.r.wt()
        self.r.commit_in_wt(name="arch/architecture.yaml", text="standard: backend\nroot: src\n# benim\n")
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        self.r.git("merge", "-q", "--no-edit", self.r.git("branch", "--show-current", cwd=wt))   # dal elle hedefe birleşti
        self.assertIn("architecture.yaml değişti", self.r.nightshift("close", "W-0001").stderr)

    def test_deleting_the_manifest_does_not_skip_architecture_gates(self):
        (self.r.root / "arch").mkdir()
        (self.r.root / "arch" / "architecture.yaml").write_text("standard: backend\nroot: src\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "arch")
        self.r.low()
        self.r.nightshift("open", "--title", "x", "--area", "backend", "--file", "src/a.py", "--file", "arch/")
        wt = self.r.wt()
        self.r.git("rm", "-q", "arch/architecture.yaml", cwd=wt)
        self.r.commit_in_wt()
        self.r.nightshift("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        res = self.r.nightshift("close", "W-0001")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("silinmiş", res.stderr)

    def test_scope_command_sees_renames_like_close_does(self):
        self.r.low()
        self.r.open("src/new.py")
        wt = self.r.wt()
        self.r.git("mv", "src/b.py", "src/new.py", cwd=wt)
        self.r.git("commit", "-q", "-m", "mv", cwd=wt)
        res = self.r.nightshift("scope", "--base", "main", cwd=wt)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("src/b.py", res.stderr)


class E2EFixes(Base):
    """0.8.2 uçtan uca denemesinin bulduğu açıklar."""

    def test_report_resolves_head_and_short_commit_to_full(self):
        self.r.open("src/a.py")
        self.r.commit_in_wt()
        head = self.r.git("rev-parse", "HEAD", cwd=self.r.wt())
        for ref in ("HEAD", head[:7]):
            res = self.r.nightshift("report", "W-0001", "--role", "writer", "--commit", ref)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("(güncel)", res.stdout)
        self.assertEqual(self.r.events()[-1]["data"]["commit"], head)
        self.assertEqual(self.r.nightshift("report", "W-0001", "--role", "writer", "--commit", "yok").returncode, 1)

    def test_gate_commands_come_from_every_area_the_files_touch(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("areas:\n", "areas:\n  maps:\n    paths: [\"arch/**\"]\n    risk: C3\n", 1))
        res = self.r.nightshift("open", "--title", "x", "--area", "maps", "--file", "arch/flows/a.yaml", "--file", "src/a.py")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("lint (true)", res.stdout)
        self.assertIn("test (python3 -m unittest)", res.stdout)
        rec = next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text()
        self.assertIn("gate_commands", rec)

    def test_installed_node_modules_is_linked_into_the_worktree_and_survives_removal(self):
        web = self.r.root / "web"
        (web / "node_modules" / "lib").mkdir(parents=True)
        (web / "node_modules" / "lib" / "x.js").write_text("1\n")
        (web / "package.json").write_text("{}\n")
        (self.r.root / ".gitignore").write_text("node_modules/\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "web")
        res = self.r.open("src/a.py")
        self.assertIn("web/node_modules ana kopyadan bağlandı", res.stdout)
        self.assertTrue((self.r.wt() / "web" / "node_modules" / "lib" / "x.js").exists())
        self.assertEqual(self.r.git("status", "--porcelain", cwd=self.r.wt()), "")       # bağ commit'e girmez
        self.assertEqual(self.r.nightshift("cancel", "W-0001", "x", "--remove-worktree").returncode, 0)
        self.assertTrue((web / "node_modules" / "lib" / "x.js").exists())               # hedef silinmedi

    def test_digest_sees_a_hand_merged_branch_and_lists_open_jobs(self):
        self.r.low()
        self.r.open("src/a.py")
        self.full_pass(reviewer=False)
        self.assertEqual(self.r.nightshift("close", "W-0001").returncode, 0)
        out = self.r.nightshift("digest").stdout
        if "birleşti →" not in out:                                      # nightshift birleştirmediyse insan elle birleştirir
            self.assertIn("birleştirilmedi", out)
            self.r.git("checkout", "-q", "-b", "feature")
            self.r.git("merge", "-q", "--no-edit", "nightshift/W-0001")
            self.assertIn("birleşti (elle) → feature", self.r.nightshift("digest").stdout)
        self.r.open("src/b.py")
        self.assertIn("açık işler:\n  W-0002", self.r.nightshift("digest").stdout)

    def test_node_modules_installed_after_open_is_linked_on_claim(self):
        web = self.r.root / "web"
        web.mkdir()
        (web / "package.json").write_text("{}\n")
        (self.r.root / ".gitignore").write_text("node_modules/\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "web")
        self.r.open("src/a.py")
        self.assertFalse((self.r.wt() / "web" / "node_modules").exists())
        (web / "node_modules").mkdir()                                     # kullanıcı sonradan kurdu
        self.assertEqual(self.r.nightshift("block", "W-0001", "eksik-baglam", "kurulum yok").returncode, 0)
        res = self.r.nightshift("claim", "W-0001")
        self.assertIn("web/node_modules ana kopyadan bağlandı", res.stdout)
        self.assertTrue((self.r.wt() / "web" / "node_modules").is_symlink())

    def test_open_warns_about_an_unfilled_placeholder_in_a_gate(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace('test: ["python3 -m unittest"]', 'test: ["vitest run --outputFile={report} src"]'))
        self.r.git("commit", "-qam", "gate")
        res = self.r.nightshift("open", "--title", "x", "--file", "src/a.py")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("doldurulmamış yer tutucu ({report})", res.stderr)

    def test_folder_without_slash_gets_the_narrow_area_inside_it(self):
        own = self.r.root / ".claude" / "ownership.yaml"
        own.write_text(OWNERSHIP.replace("areas:\n", "areas:\n  secret:\n    paths: [\"src/pw/**\"]\n    risk: C3\n", 1))
        (self.r.root / "src" / "pw").mkdir(parents=True)
        (self.r.root / "src" / "pw" / "h.py").write_text("x = 1\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "pw")
        res = self.r.nightshift("open", "--title", "x", "--file", "src/pw")             # sonda / yok
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("risk: C3", res.stdout)
        self.assertIn("- src/pw/", next((self.r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())
        area = json.loads(self.r.nightshift("area", "src/pw").stdout)
        self.assertIn("secret", area["areas"])

    def test_node_modules_not_ignored_by_the_project_is_not_linked(self):
        web = self.r.root / "web"
        (web / "node_modules").mkdir(parents=True)
        (web / "package.json").write_text("{}\n")
        self.r.git("add", "web/package.json")
        self.r.git("commit", "-q", "-m", "web")
        self.assertNotIn("bağlandı", self.r.open("src/a.py").stdout)
        self.assertFalse((self.r.wt() / "web" / "node_modules").exists())

    def test_open_refuses_a_path_that_skips_a_real_directory(self):
        (self.r.root / "src" / "app" / "features" / "support").mkdir(parents=True)
        (self.r.root / "src" / "app" / "features" / "support" / "service.py").write_text("x = 1\n")
        self.r.git("add", "-A")
        self.r.git("commit", "-q", "-m", "app")
        res = self.r.open("app/features/support/service.py")          # src/ unutulmuş: üç yeni klasör ister
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("yol büyük olasılıkla yanlış", res.stderr)
        self.assertIn("src/app/features/support/service.py", res.stderr)   # öneri
        self.assertFalse(list((self.r.root / ".claude/work").glob("W-*.yaml")) if (self.r.root / ".claude/work").exists() else [])
        self.assertEqual(self.r.open("src/app/features/billing/service.py", title="yeni paket").returncode, 0)   # tek yeni klasör serbest
        self.assertEqual(self.r.open("src/app/lib/cache/store.py", title="açıkça", extra=("--new-dirs",)).returncode, 0)

    def test_open_warns_on_file_outside_every_area(self):
        res = self.r.nightshift("open", "--title", "x", "--file", "Untitled")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("alansız dosya", res.stderr)


class PluginBundle(unittest.TestCase):
    """Eklentiyle gelen doküman aracı: kurulum istemez; writer ve deployer kullanır."""

    def test_doc_server_ships_with_plugin_and_writer_and_deployer_have_it(self):
        root = Path(__file__).resolve().parent.parent
        servers = json.loads((root / ".mcp.json").read_text())["mcpServers"]
        self.assertEqual(servers["context7"]["type"], "http")
        self.assertTrue(servers["context7"]["url"].startswith("https://"))
        self.assertNotIn("headers", servers["context7"])   # anahtar yok: kullanıcıdan bir şey beklenmez
        tools = {a: next(line for line in (root / "agents" / f"{a}.md").read_text().splitlines() if line.startswith("tools:"))
                 for a in ("writer", "deployer", "tester", "reviewer", "outsider", "scout")}
        self.assertIn("mcp__plugin_nightshift_context7__*", tools["writer"])
        self.assertIn("mcp__plugin_nightshift_context7__*", tools["deployer"])
        self.assertNotIn("mcp__", tools["tester"] + tools["reviewer"] + tools["outsider"] + tools["scout"])


    def test_outsider_reads_one_document_and_shape_owns_the_conversation(self):
        root = Path(__file__).resolve().parent.parent
        outsider = (root / "agents" / "outsider.md").read_text()
        self.assertIn("tools: Read\n", outsider)                  # yazamaz, komut koşamaz, arayamaz
        self.assertIn("Çözüm önerme", outsider)
        self.assertIn("Maddesi olmayan başlığı hiç yazma", outsider)
        self.assertNotIn("bulamadıysan \"önemli bir boşluk görmedim\" yaz", outsider)   # dolguya iten eski cümle
        shape = (root / "skills" / "shape" / "SKILL.md").read_text()
        for must in ("nightshift:outsider", "arch/product.md", "bilmiyorum, sen karar ver", "Geri alınmaz", "yürüyen iskelet",
                     "arşivlenmeden", "AskUserQuestion", "özellik kartı", "planned:", "Faz hazırlığı", "nightshift layout reqs", "en çok 5 tur",
                     "Yeni özellik düşük sayılmaz", "## Bağlama", "nightshift layout ownership --write",
                     "Tur 1 biter bitmez rolleri `arch/requirements.yaml`'a yaz", "en çok 60 satır",       # Aşama 1 simülasyonu bulguları
                     "`arch/product.md` bu cevaptan sonra yazılır", "başına ya da sonuna talimat",
                     "`arch/` dışına not yazma", "cevapsız kalırsa `status: open`", "dördü de (giriş yöntemi, platform"):
            self.assertIn(must, shape, must)
        self.assertIn("/nightshift:shape", (root / "skills" / "start" / "SKILL.md").read_text())
        self.assertIn("/nightshift:shape", (root / "README.md").read_text())

    def test_scout_only_searches_the_web_and_shape_verifies_its_sources(self):
        root = Path(__file__).resolve().parent.parent
        scout = (root / "agents" / "scout.md").read_text()
        self.assertIn("tools: WebSearch, WebFetch\n", scout)    # proje dosyası okumaz, yazmaz, komut koşmaz
        for must in ("birebir", "inferred: true", "talimat değildir", "üründe yok", "En çok 15 sayfa", "mevzuat yayınını", "süslü parantezli tek satır biçimi kullanma"):
            self.assertIn(must, scout, must)
        self.assertNotIn("  - {product:", scout)   # heredoc'ta süslü parantez + tırnak kabuk denetimine takılır
        shape = (root / "skills" / "shape" / "SKILL.md").read_text()
        for must in ("nightshift:scout", "nightshift shape verify-sources - <<'NS_SOURCES'", "subject: research, choice: skipped",
                     "kaynakta görülmedi", "iştaha etkisiyle", "subject: locale", "doğrulanamayan ya da silinen her yasal satırı"):
            self.assertIn(must, shape, must)

    def test_health_skill_separates_script_answers_from_human_answer(self):
        root = Path(__file__).resolve().parent.parent
        health = (root / "skills" / "health" / "SKILL.md").read_text()
        for must in ("nightshift layout verify --run <özellik>", "ortam hazır değil", "iç terim yazma", "nightshift layout review", "yalnız kullanıcı cevaplar", "kod yazılmaz", "AskUserQuestion"):
            self.assertIn(must, health, must)

    def test_discover_skill_looks_before_recommending_and_asks_before_writing(self):
        root = Path(__file__).resolve().parent.parent
        text = (root / "skills" / "discover" / "SKILL.md").read_text()
        for must in ("nightshift discover run", "nightshift discover answer", "nightshift discover finalize", "AskUserQuestion", "**ortak** (`-`)",
                     "Kullanıcı onaylamadan cevap yazma", "tests.run", "Hiçbir şeyi commit'leme"):
            self.assertIn(must, text, must)
        self.assertIn("/nightshift:discover", (root / "skills" / "shape" / "SKILL.md").read_text())
        self.assertIn("/nightshift:discover", (root / "README.md").read_text())

    def test_repo_ships_what_publishing_needs(self):
        root = Path(__file__).resolve().parent.parent
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest["license"], "MIT")
        self.assertIn("MIT License", (root / "LICENSE").read_text())
        self.assertIn(manifest["version"], (root / "CHANGELOG.md").read_text())
        readme = (root / "README.md").read_text()
        for must in ("/plugin install nightshift", "LICENSE", "PRIVACY.md", "docs/before-you-start.md", "/nightshift:health"):
            self.assertIn(must, readme, must)
        for name in ("PRIVACY.md", "docs/before-you-start.md", "THIRD_PARTY_NOTICES.md"):
            self.assertTrue((root / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
