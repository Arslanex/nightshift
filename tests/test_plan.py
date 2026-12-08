"""crew plan testleri: kimlik, katman sırası, çakışma, kayıt dosyaları, bağımlılık dalları, bayrak, arşiv.
Çalıştır: python3 -m unittest discover tests"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
CREW = PKG / "bin" / "crew"
DOWNLOADER = PKG / "examples" / "projects" / "downloader"
OWNERSHIP = """\
version: 1
areas:
  backend:
    paths: ["src/**", "tests/**", "arch/**"]
    rules: .claude/rules/backend.md
    risk: C0
    test: ["true"]
risk:
  C0: {review: false, approval: false}
"""


class Repo:
    """Downloader örneğinin git'li kopyası; crew'u CLI olarak çağırır."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "dl"
        shutil.copytree(DOWNLOADER, self.root, ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP)
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        self.commit("init")

    def __del__(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self, msg, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "--allow-empty", "-m", msg, cwd=cwd)

    def crew(self, *args, cwd=None, ok=True):
        res = subprocess.run([sys.executable, str(CREW), *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True)
        if ok and res.returncode != 0:
            raise AssertionError(f"crew {' '.join(args)} -> {res.returncode}\n{res.stdout}{res.stderr}")
        return res

    def out(self, *args, cwd=None):
        return self.crew(*args, cwd=cwd).stdout

    def wt(self, work):
        return self.root.parent / "dl-wt" / work

    def append_line(self, work, rel, after, line):
        path = self.wt(work) / rel
        text = path.read_text()
        assert after in text, after
        path.write_text(text.replace(after, after + line, 1))

    def finish(self, work, gates=("test",)):
        """Writer'ın commit'i ve tester raporu; sonra kapanış."""
        self.commit(f"{work} iş", cwd=self.wt(work))
        self.crew("report", work, "--role", "tester", *[x for g in gates for x in ("--gate", f"{g}=pass")], cwd=self.wt(work))
        return self.crew("close", work, ok=False)

    def phase(self):
        self.out("plan", "init")
        self.commit("plan init")
        self.out("plan", "phase", "P1", "--title", "MVP: indirme", "--goal", "Link ver, izle.",
                 "--exit", "library.library.browse", "--exit", "downloads.downloads.request", "--activate")
        for args in (["--title", "Medya planı", "--touch", "lib/media_plan"],
                     ["--title", "Depo", "--touch", "infra/store"],
                     ["--title", "Çekici", "--touch", "infra/fetcher"],
                     ["--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse"],
                     ["--title", "İndirme isteği", "--touch", "features/downloads", "--flow", "downloads.downloads.request", "--after", "P1-F01"],
                     ["--kind", "test", "--title", "Bilinmeyen indirme", "--touch", "features/downloads", "--flow", "downloads.downloads.status#not_found"]):
            self.out("plan", "add", "P1", *args)


def ready(r: Repo) -> list[str]:
    rows, inside = [], False
    for line in r.out("next").splitlines():
        if not line.startswith("  "):
            inside = line.startswith("başlatılabilir")
        elif inside:
            rows.append(line.split()[0])
    return sorted(rows)


class Plan(unittest.TestCase):
    def test_ids_carry_phase_and_layer_code_and_plan_is_clean(self):
        r = Repo()
        r.phase()
        tasks = r.out("plan", "tasks")
        for tid in ("P1-L01", "P1-I01", "P1-I02", "P1-F01", "P1-F02", "P1-F03"):
            self.assertIn(tid, tasks)
        self.assertIn("plan check: 0 hata", r.out("plan", "check"))
        board = r.out("plan")
        self.assertIn("lib, infra: 0/3 · features: 0/3 · çıkış akışı 0/2", board)
        self.assertEqual(r.out("plan", "tasks", "--kind", "test").count("\n"), 1)
        self.assertEqual(r.out("plan", "tasks", "--layer", "F").count("\n"), 3)
        self.assertEqual(r.out("plan", "tasks", "--layer", "infra").count("\n"), 2)

    def test_layers_go_in_order_and_same_layer_runs_in_parallel(self):
        r = Repo()
        r.phase()
        self.assertEqual(ready(r), ["P1-I01", "P1-I02", "P1-L01"])
        self.assertIn("katman sırası: alt katman bitmedi", r.out("next"))
        res = r.crew("take", "P1-F01", ok=False)
        self.assertEqual(res.returncode, 5)
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        self.assertIn("P1-I01   taken", r.out("plan", "tasks"))

    def test_take_gives_package_tests_handlers_and_shared_registries(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        rec = (r.root / ".claude" / "work").glob("W-0001-*.yaml").__next__().read_text()
        self.assertIn("src/app/infra/store/", rec)
        self.assertIn("tests/unit/infra/store/", rec)
        self.assertIn("task: P1-I01", rec)
        self.assertIn("src/app/bootstrap.py", rec.split("shared:")[1])
        card = r.out("plan", "show", "P1-F01").splitlines()
        self.assertLessEqual(len(card), 40)
        self.assertIn("dosya   src/app/interface/api/routes/library.py", card)
        self.assertTrue(any(line.startswith("kullanır ") and "infra/store (P1-I01 taken)" in line for line in card))
        test_card = r.out("plan", "show", "P1-F03")
        self.assertIn("dal     not_found: hata not_found, test test_get_unknown_id", test_card)
        self.assertNotIn("kayıt", test_card)
        self.assertIn("dosya   arch/flows/downloads/\n", test_card)

    def test_registries_open_together_merge_by_union_and_only_grow(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")  # ikisi de bootstrap.py'yi ortak kayıt olarak tutar: kesişim sayılmaz
        r.out("take", "P1-L01")
        r.append_line("W-0001", "src/app/bootstrap.py", "        queue=queue,\n", "        # store hazır\n")
        r.append_line("W-0002", "src/app/bootstrap.py", "        queue=queue,\n", "        # fetcher hazır\n")
        path = r.wt("W-0003") / "src/app/main.py"
        path.write_text(path.read_text().replace('    "api": api.surface,', '    "api": api.surface,  # değişti'))
        self.assertEqual(r.finish("W-0001").returncode, 0)
        self.assertEqual(r.finish("W-0002").returncode, 0)
        res = r.finish("W-0003")
        self.assertEqual(res.returncode, 1)
        self.assertIn("kayıt dosyasında yalnız ekleme yapılır: src/app/main.py", res.stderr)
        path.write_text(path.read_text().replace("  # değişti", ""))
        r.commit("geri al", cwd=r.wt("W-0003"))
        r.crew("report", "W-0003", "--role", "tester", "--gate", "test=pass", cwd=r.wt("W-0003"))
        r.out("close", "W-0003")
        self.assertIn("birleştirilen bağımlılık dalı: 3", r.out("take", "P1-F01"))
        boot = (r.wt("W-0004") / "src/app/bootstrap.py").read_text()
        self.assertIn("# store hazır", boot)
        self.assertIn("# fetcher hazır", boot)
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # taban birleşmeden sonra: kapsam temiz

    def test_flag_waits_for_approved_dependency_then_resumes_with_its_branch(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        flagged = r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))
        self.assertIn("P1-I03 önerildi (proposed); W-0004 bekliyor.", flagged)
        nxt = r.out("next")
        self.assertIn("P1-F01   waiting W-0004 → P1-I03", nxt)
        self.assertIn("P1-I03   onay bekliyor (from P1-F01)", nxt)
        self.assertIn("hâlâ P1-I03", r.crew("claim", "W-0004", ok=False).stderr)
        r.out("plan", "approve", "P1-I03", "--why", "test fikstürü: insan onayı yerine")
        self.assertEqual(ready(r), ["P1-I03"])  # yeni alt katman görevi başka feature başlatmaz
        self.assertIn("katman sırası: alt katman bitmedi (P1-I03)", r.out("next"))
        r.out("take", "P1-I03")
        (r.wt("W-0005") / "src/app/infra/store/repos/media.py").write_text(
            (r.wt("W-0005") / "src/app/infra/store/repos/media.py").read_text() + "# sayfalı listeleme\n")
        self.assertEqual(r.finish("W-0005").returncode, 0)
        self.assertIn("P1-I03 dalı birleştirildi", r.out("claim", "W-0004"))
        self.assertIn("# sayfalı listeleme", (r.wt("W-0004") / "src/app/infra/store/repos/media.py").read_text())
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # birleşen dalın dosyası kapsam dışı sayılmaz

    def test_phase_closes_on_exit_flows_and_archive_keeps_ids(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--exit", "library.library.browse", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("take", "P1-F01")
        self.assertEqual(r.finish("W-0001", gates=("test", "flows")).returncode, 0)
        self.assertIn("P1   done", r.out("plan"))
        self.assertIn("arşivlenen faz: P1; arşivlenen iş: 1", r.out("archive"))
        self.assertIn("(1 görev, archive/P1.yaml)", r.out("plan"))
        self.assertFalse(list((r.root / ".claude" / "work").glob("W-0001-*.yaml")))
        self.assertIn('"id": "W-0001"', (r.root / ".claude" / "work" / "archive").glob("*.jsonl").__next__().read_text())
        self.assertNotIn('"item": "W-0001"', (r.root / ".claude" / "work" / "events.jsonl").read_text())
        self.assertIn("P1-F01 build  Kütüphane", r.out("plan", "show", "P1-F01"))
        self.assertIn("arşivde", r.crew("claim", "W-0001", ok=False).stderr)
        r.out("plan", "phase", "P2", "--title", "Sonraki", "--activate")
        r.out("plan", "add", "P2", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("W-0002 açıldı", r.out("take", "P2-I01"))  # arşivlenen kimlik yeniden verilmez

    def test_check_catches_plan_and_architecture_contradictions(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--exit", "library.library.browse", "--exit", "library.missing")
        r.out("plan", "add", "P1", "--title", "Yok", "--touch", "infra/ghost")
        r.out("plan", "add", "P1", "--title", "A", "--touch", "features/library", "--flow", "library.library.browse")
        res = r.crew("plan", "check", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("P1-I01: infra/ghost envanterde yok", res.stdout)
        self.assertIn("çıkış akışı library.missing hiçbir görevde yok", res.stdout)
        self.assertIn("geçersiz paket", r.crew("plan", "add", "P1", "--title", "B", "--touch", "Bad", ok=False).stderr)
        self.assertIn("katman yok", r.crew("plan", "add", "P1", "--title", "B", "--touch", "nolayer/x", ok=False).stderr)

    def test_lower_tier_task_defers_entry_and_branch_to_planned_tasks(self):
        """Gerçek senaryo: iptal sökülür; servis (F), worker dalı testi (F, test) ve uç (E) ayrı görevlerdir.
        Feature görevi girişi ve başkasının dal testini yazmaz; kapanış bunları teslim edecek görevlere erteler."""
        r = Repo()
        svc = r.root / "src/app/features/downloads/service.py"
        svc.write_text(svc.read_text().split("    async def cancel")[0].rstrip() + "\n")
        route = r.root / "src/app/interface/api/routes/downloads.py"
        route.write_text(route.read_text().split('\n\n@router.post("/{download_id}/cancel"')[0] + "\n")
        tests = r.root / "tests/unit/features/downloads/test_service.py"
        original_tests = tests.read_text()
        tests.write_text(original_tests.split("\n\ndef test_cancel_pending")[0].replace(
            original_tests[original_tests.index("def test_run_skips_cancelled"):original_tests.index("def test_run_marks_failed")], "") + "\n")
        r.commit("iptal yok")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İptal", "--exit", "downloads.downloads.cancel", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Worker dalı", "--touch", "features/downloads",
              "--flow", "downloads.downloads.run#cancelled", "--after", "P1-F01")
        r.out("take", "P1-F01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("rotası yok  → P1-E01 yazar, sen yazma", card)
        self.assertNotIn("routes/downloads.py", card)               # giriş dosyası uç görevinin
        self.assertNotIn("interface/http/errors.py", card)          # HTTP durumu da
        self.assertIn("ertelenen: P1-E01 giriş, P1-F02 dal", card)
        svc_wt = r.wt("W-0001") / "src/app/features/downloads/service.py"
        svc_wt.write_text((DOWNLOADER / "src/app/features/downloads/service.py").read_text())
        (r.wt("W-0001") / "tests/unit/features/downloads/test_service.py").write_text(
            original_tests.replace(original_tests[original_tests.index("def test_run_skips_cancelled"):original_tests.index("def test_run_marks_failed")], ""))
        res = r.finish("W-0001", gates=("test", "flows"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ertelendi: giriş:downloads.downloads.cancel → P1-E01", res.stdout)
        self.assertIn("ertelendi: dal:downloads.downloads.run#cancelled → P1-F02", res.stdout)
        before = r.out("plan")
        self.assertIn("P1   active", before)
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        r.out("plan", "drop", "P1-F02", "--why", "vazgeçildi")
        self.assertNotIn("P1   done", r.out("plan"))               # ertelenen eksik sahipsiz kaldı
        res = r.crew("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)


class AuditFixes(unittest.TestCase):
    def test_drop_of_failed_task_sticks_and_dependents_block_drop(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        r.crew("close", "W-0001", "--abandon", ok=False)
        self.assertIn("failed", r.out("plan", "tasks"))
        r.out("plan", "drop", "P1-I01", "--why", "gereksiz")
        r.out("next")
        self.assertRegex(r.out("plan", "tasks"), r"P1-I01\s+dropped")
        res = r.crew("plan", "drop", "P1-F01", "--why", "x", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("P1-F02", res.stderr)

    def test_next_does_not_offer_tasks_whose_files_overlap(self):
        r = Repo()
        r.phase()
        r.out("plan", "add", "P1", "--title", "Tüm infra", "--touch", "infra")
        nxt = r.out("next")
        self.assertIn("dosya çakışması", nxt)
        self.assertLess(len(ready(r)), 4)

    def test_flag_to_upper_layer_does_not_deadlock(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        res = r.crew("flag", "W-0004", "interface/api", "Yeni uç gerekli", cwd=r.wt("W-0004"), ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("üst katmanında", res.stderr)
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))  # iş beklemeye geçmedi
        r.out("flag", "W-0004", "interface/api", "Yeni uç gerekli", "--backlog", cwd=r.wt("W-0004"))

    def test_check_reports_task_waiting_on_dropped_dependency(self):
        r = Repo()
        r.phase()
        path = r.root / ".claude/plan/P1.yaml"
        text = path.read_text()
        self.assertIn("P1-F01", text)
        r.out("plan", "add", "P1", "--title", "Sonraki", "--touch", "infra/fetcher", "--after", "P1-I02")
        body = path.read_text()
        i = body.index("P1-I02:")
        j = body.index("status: todo", i)
        path.write_text(body[:j] + "status: dropped" + body[j + len("status: todo"):])
        res = r.crew("plan", "check", ok=False)
        self.assertIn("düşürülmüş", res.stdout + res.stderr)
        path.write_text(body.replace("P1-I02: {", "P1-I02: bozuk # {"))
        res = r.crew("plan", "check", ok=False)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("bozuk", res.stderr)

    def test_plan_events_match_the_event_schema(self):
        import json
        import re
        r = Repo()
        r.phase()
        r.out("plan", "drop", "P1-F03", "--why", "x")
        schema = json.loads((PKG / "schemas/event.schema.json").read_text())
        events = [json.loads(x) for x in (r.root / ".claude/work/events.jsonl").read_text().splitlines()]
        plan = [e for e in events if e["event"] == "plan"]
        self.assertGreater(len(plan), 3)
        for e in events:
            self.assertIn(e["event"], schema["properties"]["event"]["enum"], e)
            self.assertRegex(e["item"], schema["properties"]["item"]["pattern"], e)
            self.assertFalse(set(e) - set(schema["properties"]), e)

    def test_next_phase_waits_for_archive(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "İskelet", "--activate")
        r.out("plan", "phase", "P2", "--title", "Sonraki", "--goal", "yalnız başlık ve amaç")   # şekillendirme serbest
        self.assertIn("arşivlenmedi", r.crew("plan", "phase", "P2", "--activate", ok=False).stderr)
        self.assertIn("arşivlenmeden görev açılmaz", r.crew("plan", "add", "P2", "--title", "Depo", "--touch", "infra/store", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")               # etkin faza görev açılır
