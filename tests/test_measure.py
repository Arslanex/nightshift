"""benchmarks/measure.py: koşu kaydı ölçümü (sahte stream-json ile, API'siz)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG / "benchmarks"))
import measure as T  # noqa: E402


def tool(name, inp, parent=None):
    return {"type": "assistant", "parent_tool_use_id": parent,
            "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


def text(t):
    return {"type": "assistant", "parent_tool_use_id": None, "message": {"content": [{"type": "text", "text": t}]}}


def result(sid, cost, at):
    return {"type": "result", "subtype": "success", "session_id": sid, "total_cost_usd": cost, "num_turns": 1,
            "duration_ms": 1000, "modelUsage": {"m": {"costUSD": cost, "outputTokens": int(cost * 10)}}, "written_at": at}


RUN = [
    {"type": "system", "subtype": "init", "session_id": "s", "written_at": "2026-12-15T08:00:00Z"},
    tool("Agent", {"subagent_type": "nightshift:writer", "prompt": "İş kimliği: W-0001"}),
    tool("Agent", {"subagent_type": "nightshift:writer", "prompt": "İş kimliği: W-0001 (yeniden)"}),
    tool("Agent", {"subagent_type": "nightshift:deployer", "prompt": "İş kimliği: W-0002"}),
    tool("Agent", {"subagent_type": "nightshift:tester", "run_in_background": True}),
    tool("Bash", {"command": "nightshift next"}),
    tool("Bash", {"command": "nightshift next"}),
    tool("Bash", {"command": "nightshift next"}),
    tool("Bash", {"command": "cd x && nightshift plan approve P0; echo 'nightshift take bunu say'"}),
    tool("Bash", {"command": "git diff main nightshift/W-0001"}),
    tool("Bash", {"command": 'nightshift take -h; nightshift plan approve --help; nightshift flag W-1 x "neden; nightshift veri"'}),
    tool("Bash", {"command": "/a/bin/nightshift layout --work W-0001 check"}, parent="t1"),
    tool("Read", {"file_path": "/p/project.md"}),
    tool("Read", {"file_path": "/p/project.md"}),
    tool("AskUserQuestion", {"questions": [{"question": "Hangisi?"}]}),
    text("Devam ediyorum."),
    text("Bunu onaylıyor musun?"),
    {"type": "system", "subtype": "permission_denied", "tool_name": "Bash", "message": "ls dışarıda"},
    {"type": "system", "subtype": "permission_denied", "tool_name": "Bash", "message": "alt", "agent_id": "a1"},
    result("s", 3.0, "2026-12-15T08:10:00Z"),
    result("s", 4.0, "2026-12-15T08:30:00Z"),  # oturumun birikimli kullanımı: sonuncusu sayılır
]


class TraceTest(unittest.TestCase):
    def test_counts_roles_commands_questions_and_cost(self):
        t = T.trace(RUN)
        self.assertEqual(t["agents"], {"writer": 2, "deployer": 1, "tester": 1})
        self.assertEqual(t["jobs"], 2)                                           # aynı işin yeniden açılan yazarı bir iş
        # echo ve tırnaklı gerekçe içindeki metin, yardım çağrısı sayılmaz
        self.assertEqual(t["main_nightshift"], {"next": 3, "plan approve": 1, "flag": 1})
        self.assertEqual(t["sub_nightshift"], {"layout check": 1})               # bayrak alt komutu gizlemez
        self.assertEqual(t["repeated_main"], {"nightshift next": 3})
        self.assertEqual((len(t["ask_user"]), len(t["question_texts"])), (1, 1))
        self.assertEqual((len(t["denials_main"]), t["denials_sub"]), (1, 1))
        self.assertEqual(t["top_reads"], {"/p/project.md": 2})
        self.assertEqual((t["cost_usd"], t["cost_per_job"], t["wall_min"]), (4.0, 2.0, 30.0))
        self.assertFalse(t["usage_stale"])

    def test_cost_marked_stale_only_when_turns_were_not_recorded(self):
        turn = text("Devam.")
        self.assertTrue(T.trace([result("s", 1.0, "2026-12-15T08:00:00Z"), turn, result("s", 1.0, "2026-12-15T08:01:00Z")])["usage_stale"])
        self.assertFalse(T.trace([turn, result("s", 1.0, "2026-12-15T08:00:00Z"), result("s", 1.0, "2026-12-15T08:00:01Z")])["usage_stale"])

    def test_job_is_the_first_work_id_not_its_dependencies(self):
        t = T.trace([tool("Agent", {"subagent_type": "nightshift:writer", "prompt": "İş kimliği: W-0003; W-0001 birleşti"})])
        self.assertEqual(t["jobs"], 1)

    def test_no_jobs_no_cost_per_job(self):
        t = T.trace([tool("Agent", {"subagent_type": "nightshift:tester"}), result("s", 1.0, "2026-12-15T08:00:00Z")])
        self.assertEqual((t["jobs"], t["cost_per_job"], t["wall_min"]), (0, None, None))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a, self.b = Path(self.tmp.name, "a.jsonl"), Path(self.tmp.name, "b.jsonl")
        self.a.write_text("\n".join(json.dumps(e) for e in RUN) + "\nbozuk satır\n")
        self.b.write_text("\n".join(json.dumps(e) for e in RUN[:4] + [result("s", 1.0, "2026-12-15T08:05:00Z")]))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(PKG / "benchmarks" / "measure.py"), *map(str, args)], capture_output=True, text=True)

    def test_cli_single_compare_and_json(self):
        one = self.run_cli(self.a)
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertIn("iş başına $2.0", one.stdout)
        self.assertIn("3× nightshift next", one.stdout)
        cmp = self.run_cli("--compare", self.a, self.b)
        self.assertEqual(cmp.returncode, 0, cmp.stderr)
        self.assertRegex(cmp.stdout, r"iş başına \$\s+2\.0\s+0\.5")
        self.assertEqual(json.loads(self.run_cli("--json", self.a).stdout)["a"]["jobs"], 2)

    def test_cli_errors(self):
        self.assertEqual(self.run_cli("--compare", self.a).returncode, 2)
        self.assertEqual(self.run_cli(Path(self.tmp.name, "yok.jsonl")).returncode, 2)

if __name__ == "__main__":
    unittest.main()
