"""nightshift issue: nightshift'in kendi engeli için temizlenmiş taslak, kullanıcıya gösterme ve onayla gönderme.
Çalıştır: python3 -m unittest tests.test_issue"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = PKG / "bin" / "nightshift"


def load(name, rel):
    loader = importlib.machinery.SourceFileLoader(name, str(PKG / rel))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


issue = load("nightshift_issue_t", "scripts/issue.py")
guard = load("nightshift_guard_t", "scripts/guard_bash.py")

FAKE_GH = """#!/bin/sh
echo "$@" >> "$GH_LOG"
case "$1 $2" in
  "issue list") printf '%s' "${GH_LIST:-[]}" ;;
  "issue create") echo "https://github.com/Arslanex/nightshift/issues/42" ;;
  "api user") echo "octo" ;;
  "issue comment") echo "https://github.com/Arslanex/nightshift/issues/7#issuecomment-1" ;;
esac
"""

BODY = """## Ne istendi
Kullanıcı `SubscriptionService.cancel` akışını düzeltme görevine çevirmemi istedi; `nightshift plan add` çalışmadı.
## Ne engelledi
Dosya backend/src/app/features/billing/subscriptions/service.py:202, hata kodu SUBSCRIPTION_NOT_ACTIVE.
Yol {root}/backend, ev {home}/notlar. Kullanıcı ali@example.com, ghp_abcdefghijklmnopqrstuvwxyz123456, DB_PASSWORD=hunter2.
Sunucu 10.0.3.4, yerel 127.0.0.1:55442. https://internal.acme.io/x ve https://github.com/Arslanex/nightshift/blob/main/skills/health/SKILL.md
skills/health/SKILL.md adım 5; audit 18/18; deploy/edge ve arch/flows standart. Proje secret-shop.
"""


class IssueFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.root = base / "secret-shop"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "remote", "add", "origin", "git@github.com:acme/secret-shop.git"], cwd=self.root, check=True)
        bindir = base / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        self.log = base / "gh.log"
        self.env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "GH_LOG": str(self.log),
                    "NIGHTSHIFT_ISSUE_REPO": "Arslanex/nightshift"}
        self._old = dict(os.environ)
        os.environ.update(self.env)
        self.body = BODY.format(root=self.root, home=Path.home())

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old)
        self.tmp.cleanup()

    def no_gh(self) -> dict:
        """gh'nin hiçbir yerde olmadığı ortam: PATH yalnız git'i görür (CI'da /usr/bin/gh var; gerçek gönderim denenmesin)."""
        d = Path(self.tmp.name) / "nogh"
        if not d.exists():
            d.mkdir()
            (d / "git").symlink_to(shutil.which("git"))
        return {**self.env, "PATH": str(d)}

    def nightshift(self, *args, env=None):
        return subprocess.run([sys.executable, str(NIGHTSHIFT), "issue", *args], cwd=self.root, capture_output=True, text=True,
                              env=env or self.env)

    def draft(self, title="health: secret-shop için görev açılamıyor"):
        res = self.nightshift("draft", "--kind", "eksik", "--title", title, "--body", self.body, "--where", "skills/health/SKILL.md adım 5")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads((self.root / ".claude/nightshift/issues/I-0001.json").read_text())

    def gh_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    # ── temizleyici ────────────────────────────────────────────────────────────────────────────
    def test_scrubber_removes_what_belongs_to_the_project(self):
        rec = self.draft()
        text = rec["title"] + "\n" + rec["body"]
        for leak in ("secret-shop", "acme", str(self.root), str(Path.home()), "ali@example.com", "ghp_", "hunter2", "10.0.3.4",
                     "internal.acme.io", "SubscriptionService", "SUBSCRIPTION_NOT_ACTIVE", "service.py", "billing/subscriptions"):
            self.assertNotIn(leak, text, leak)
        for kept in ("skills/health/SKILL.md", "nightshift plan add", "127.0.0.1:55442", "18/18", "deploy/edge", "arch/flows",
                     "https://github.com/Arslanex/nightshift/blob/main/skills/health/SKILL.md", "nightshift sürümü", "**Tür:** eksik"):
            self.assertIn(kept, text, kept)
        self.assertIn("<proje dosyası (.py)>", text)
        self.assertTrue(any(r.startswith("gizli anahtar") for r in rec["removed"]))

    def test_scrubber_keeps_nightshift_standard_files_and_tool_paths(self):
        text, _ = issue.scrub('`arch/architecture.yaml` tests.run; test: ["node_modules/.bin/vitest run src"]; '
                              '.claude/ownership.yaml; src/shop/billing.py', self.root)
        for kept in ("arch/architecture.yaml", "node_modules/.bin/vitest", ".claude/ownership.yaml"):
            self.assertIn(kept, text, kept)
        self.assertNotIn("billing.py", text)

    def test_names_from_absolute_paths_are_scrubbed_everywhere(self):
        text = "Başlık: zeytin-app kapısı kırık\n/home/kemal/work/zeytin-app/backend/x.py çöktü; zeytin-app yine"
        names = issue.path_names(text)
        self.assertIn("zeytin-app", names)
        self.assertIn("kemal", names)
        clean, removed = issue.scrub(text, self.root, names)
        for leak in ("zeytin-app", "kemal", "/home/"):
            self.assertNotIn(leak, clean, leak)
        self.assertEqual(len(removed), len(set(removed)))           # aynı not tek satır, sayıyla
        tilde = "komut: ~/work/zeytin-app/backend/.venv/bin/python -m pytest"
        clean, _ = issue.scrub(tilde, self.root, issue.path_names(tilde))
        self.assertEqual(clean, "komut: <proje yolu> -m pytest")

    def test_scrubber_is_stable_on_its_own_output(self):
        clean, _ = issue.scrub(self.body, self.root)
        again, removed = issue.scrub(clean, self.root)
        self.assertEqual(clean, again)
        self.assertEqual(removed, [])

    def test_scrubber_catches_bare_files_hosts_and_bearer_tokens(self):
        clean, _ = issue.scrub("billing.py ve config.json, db.internal.acme.io:5432, Authorization: Bearer abcdefghijkl1234, "
                               "plugin.json ve SKILL.md kalır", self.root)
        for leak in ("billing.py", "config.json", "acme.io", "abcdefghijkl1234"):
            self.assertNotIn(leak, clean, leak)
        self.assertIn("plugin.json", clean)
        self.assertIn("SKILL.md", clean)

    def test_timeout_on_send_marks_result_unknown_and_blocks_a_duplicate(self):
        self.draft()
        self.nightshift("show", "I-0001", "--offline")
        orig = issue.subprocess.run

        def slow(*a, **k):
            raise issue.subprocess.TimeoutExpired(a[0], 60)
        issue.subprocess.run = slow
        try:
            with self.assertRaises(issue.IssueError):
                issue.cmd_send(self.root, type("A", (), {"id": "I-0001", "comment": None})())
        finally:
            issue.subprocess.run = orig
        rec = json.loads((self.root / ".claude/nightshift/issues/I-0001.json").read_text())
        self.assertTrue(rec["sent"].startswith("belirsiz"))
        self.assertIn("zaten gönderildi", self.nightshift("send", "I-0001").stderr)

    # ── akış ───────────────────────────────────────────────────────────────────────────────────
    def test_send_needs_show_first_and_sends_exactly_what_was_shown(self):
        self.draft()
        res = self.nightshift("send", "I-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("gösterilen metin değil", res.stderr)
        self.assertFalse(any(c.startswith("issue create") for c in self.gh_calls()))
        shown = self.nightshift("show", "I-0001")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("herkese açık", shown.stdout)
        self.assertIn("hesap: octo", shown.stdout)
        self.assertIn("Temizleyicinin çıkardıkları", shown.stdout)
        res = self.nightshift("send", "I-0001")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("issues/42", res.stdout)
        create = [c for c in self.gh_calls() if c.startswith("issue create")]
        self.assertEqual(len(create), 1)
        self.assertIn("--repo Arslanex/nightshift", create[0])
        self.assertIn("--label enhancement", create[0])
        self.assertNotIn("secret-shop", create[0])
        again = self.nightshift("send", "I-0001")
        self.assertEqual(again.returncode, 1)
        self.assertIn("zaten gönderildi", again.stderr)

    def test_text_changed_after_show_is_refused(self):
        self.draft()
        self.nightshift("show", "I-0001", "--offline")
        f = self.root / ".claude/nightshift/issues/I-0001.json"
        rec = json.loads(f.read_text())
        rec["body"] += "\nek satır"
        f.write_text(json.dumps(rec))
        res = self.nightshift("send", "I-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("gösterilen metin değil", res.stderr)

    def test_hand_edited_leak_is_refused_even_if_reshown(self):
        self.draft()
        f = self.root / ".claude/nightshift/issues/I-0001.json"
        rec = json.loads(f.read_text())
        rec["body"] += "\nproje secret-shop"
        f.write_text(json.dumps(rec))
        self.nightshift("show", "I-0001", "--offline")
        res = self.nightshift("send", "I-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("temizlenmemiş", res.stderr)

    def test_similar_open_issue_is_offered_and_comment_goes_to_it(self):
        self.draft()
        env = {**self.env, "GH_LIST": json.dumps([{"number": 7, "title": "health görev açılamıyor", "url": "https://github.com/Arslanex/nightshift/issues/7"}])}
        shown = self.nightshift("show", "I-0001", env=env)
        self.assertIn("#7 health görev açılamıyor", shown.stdout)
        self.assertIn("--comment", shown.stdout)
        res = self.nightshift("send", "I-0001", "--comment", "7", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(any(c.startswith("issue comment 7 --repo Arslanex/nightshift") for c in self.gh_calls()))
        self.assertFalse(any(c.startswith("issue create") for c in self.gh_calls()))

    def test_list_and_drop(self):
        self.draft()
        self.assertIn("taslak: kullanıcıya sorulmadı", self.nightshift("list", "--pending").stdout)
        self.assertEqual(self.nightshift("drop", "I-0001", "--why", "kullanıcı istemedi").returncode, 0)
        self.assertIn("taslak yok", self.nightshift("list", "--pending").stdout)
        self.nightshift("show", "I-0001", "--offline")                 # gösterilmiş olsa da düşürülen taslak gitmez
        res = self.nightshift("send", "I-0001", env=self.no_gh())   # gh yok: ağa çıkamaz
        self.assertEqual(res.returncode, 1)
        self.assertIn("bırakıldı", res.stderr)

    def test_missing_gh_is_reported_without_sending(self):
        self.draft()
        self.nightshift("show", "I-0001", "--offline")
        res = self.nightshift("send", "I-0001", env=self.no_gh())
        self.assertEqual(res.returncode, 1)
        self.assertIn("gh yok", res.stderr)
        self.assertIsNone(json.loads((self.root / ".claude/nightshift/issues/I-0001.json").read_text())["sent"])

    def test_draft_needs_known_kind_and_text(self):
        self.assertEqual(self.nightshift("draft", "--kind", "istek", "--title", "x", "--body", "y").returncode, 1)
        self.assertEqual(self.nightshift("draft", "--kind", "öneri", "--title", "x", "--body", "y").returncode, 0)
        self.assertEqual(self.nightshift("draft", "--kind", "hata", "--title", "x", "--body", " ").returncode, 1)

    def test_repeated_draft_joins_the_open_one_and_carries_the_version(self):
        def draft(title, where="", kind="hata"):
            return self.nightshift("draft", "--kind", kind, "--title", title, "--where", where, "--body", f"gövde {title}").stdout
        draft("guard_bash kapı komutunu izin listesinde görmüyor", "scripts/guard_bash.py")
        self.assertIn("I-0001 benzer açık taslağa eklendi (2. kez", draft("guard_bash venv kapı komutunu görmüyor", "scripts/guard_bash.py"))
        self.assertIn("I-0001 benzer açık taslağa eklendi (3. kez", draft("guard_bash kapı komutunu izin listesinde bulamadı"))
        self.assertIn("I-0002 taslak yazıldı", draft("layout check uyarı satırları çok uzun", kind="öneri"))
        # aynı dosyada ayrı bir sorun birleşmez; yazan ve başlık da temizlenir (temizlenmemiş metin gönderimi kilitlerdi)
        self.assertIn("I-0003 taslak yazıldı", draft("nightshift close kapanışta tamamen başka sorun", "scripts/guard_bash.py"))
        self.nightshift("draft", "--kind", "hata", "--by", f"{self.root} writer", "--title", "guard_bash kapı komutunu izin listesinde görmüyor",
                  "--body", "x")
        rec = json.loads((self.root / ".claude/nightshift/issues/I-0001.json").read_text())
        self.assertNotIn(str(self.root), rec["body"])
        self.assertIn("guard_bash venv kapı komutunu görmüyor", rec["body"])   # ikinci başlık kaybolmaz
        again, _ = issue.scrub(rec["title"] + "\n" + rec["body"], self.root)     # gönderim yeniden temizler: değişmemeli
        self.assertEqual(again, rec["title"] + "\n" + rec["body"])
        self.assertEqual(rec["repeats"], 4)
        rec = {**rec, "repeats": 3, "body": rec["body"]}
        self.assertEqual(rec["body"].count("**Tekrar ("), 3)
        self.assertEqual(rec["body"].count("---\n"), 1)          # altbilgi bir kez, sonda
        self.assertIn("nightshift ", self.nightshift("list").stdout.split("I-0001")[1].split("\n")[0])
        self.nightshift("drop", "I-0001", "--why", "x")
        self.assertIn("I-0004 taslak yazıldı", draft("guard_bash kapı komutunu izin listesinde görmüyor", "scripts/guard_bash.py"))

    # ── guard ve oturum ────────────────────────────────────────────────────────────────────────
    def test_agents_only_draft_and_main_session_cannot_bypass_send(self):
        def ok(agent, cmd):
            return guard.decide({"agent_type": agent, "cwd": str(self.root), "tool_input": {"command": cmd}}, extra=set())[0]
        self.assertTrue(ok("nightshift:tester", "nightshift issue draft --kind hata --title x --body y"))
        self.assertFalse(ok("nightshift:writer", "nightshift issue send I-0001"))
        self.assertFalse(ok("nightshift:reviewer", "nightshift issue show I-0001"))
        self.assertFalse(ok("", "gh issue create --repo Arslanex/nightshift --title x --body y"))
        self.assertFalse(ok("", "gh issue create --repo arslanex/saas-crew --title x --body y"))
        self.assertTrue(ok("", "gh issue create --repo someone/else --title x"))
        self.assertTrue(ok("", "nightshift issue send I-0001"))

    def test_session_start_mentions_pending_drafts(self):
        root = Path(self.tmp.name).resolve() / "p"
        shutil.copytree(PKG / "examples" / "projects" / "identity", root)
        (root / ".git").mkdir()
        d = root / ".claude/nightshift/issues"
        d.mkdir(parents=True)
        (d / "I-0003.json").write_text(json.dumps({"id": "I-0003", "sent": None}))
        (d / "I-0004.json").write_text(json.dumps({"id": "I-0004", "sent": "https://x"}))
        out = subprocess.run([sys.executable, str(PKG / "scripts/session_context.py")], input=json.dumps({"cwd": str(root)}),
                             capture_output=True, text=True).stdout
        self.assertIn("Bekleyen nightshift issue taslakları (I-0003)", out)
        self.assertIn("nightshift issue send", out)


if __name__ == "__main__":
    unittest.main()
