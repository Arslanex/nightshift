"""nightshift plan testleri: kimlik, katman sırası, çakışma, kayıt dosyaları, bağımlılık dalları, bayrak, arşiv.
Çalıştır: python3 -m unittest discover tests"""
import importlib.machinery
import json
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import types

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = PKG / "bin" / "nightshift"
_spec = importlib.util.spec_from_file_location("ns_plan", PKG / "scripts" / "plan.py")
PLAN = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PLAN)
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
    """Downloader örneğinin git'li kopyası; nightshift'i CLI olarak çağırır."""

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

    def plant_gates(self, work, *gates, cwd=None, rc=0):
        wt = cwd or self.wt(work)
        head = self.git("rev-parse", "HEAD", cwd=wt).strip()
        p = self.root / ".claude" / "work" / "events.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for g in gates:
                fh.write(json.dumps({"t": "2020-01-01T00:00:00", "who": "tester", "item": work, "event": "gate",
                                     "data": {"gate": g, "commit": head, "rc": rc, "dirty": 0}}, ensure_ascii=False) + "\n")

    def nightshift(self, *args, cwd=None, ok=True):
        args = list(args)
        if args[:1] == ["report"] and "--role" in args:
            role = args[args.index("--role") + 1] if args.index("--role") + 1 < len(args) else ""
            if role == "tester":
                passes = [args[i + 1].partition("=")[0] for i, a in enumerate(args)
                          if a == "--gate" and i + 1 < len(args) and args[i + 1].partition("=")[2].split(":")[0] == "pass"]
                if passes:
                    self.plant_gates(args[1], *passes, cwd=cwd)
        res = subprocess.run([sys.executable, str(NIGHTSHIFT), *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True)
        if ok and res.returncode != 0:
            raise AssertionError(f"nightshift {' '.join(args)} -> {res.returncode}\n{res.stdout}{res.stderr}")
        return res

    def out(self, *args, cwd=None):
        return self.nightshift(*args, cwd=cwd).stdout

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
        self.nightshift("report", work, "--role", "tester", *[x for g in gates for x in ("--gate", f"{g}=pass")], cwd=self.wt(work))
        return self.nightshift("close", work, ok=False)

    def phase(self):
        self.out("plan", "init")
        self.commit("plan init")
        self.out("plan", "phase", "P1", "--title", "MVP: indirme", "--goal", "Link ver, izle.",
                 "--exit", "library.library.browse", "--exit", "downloads.downloads.request", "--activate")
        for args in (["--title", "Medya planı", "--touch", "lib/media_plan"],
                     ["--title", "Depo", "--touch", "infra/store"],
                     ["--title", "Çekici", "--touch", "infra/fetcher"],
                     ["--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse"],
                     ["--title", "İndirme isteği", "--touch", "features/downloads", "--flow", "downloads.downloads.request",
                      "--after", "P1-L01", "--after", "P1-F01"],
                     ["--kind", "test", "--title", "Bilinmeyen indirme", "--touch", "features/downloads", "--flow", "downloads.downloads.status#not_found"]):
            self.out("plan", "add", "P1", *args)


APP_OWNERSHIP = OWNERSHIP.replace('"src/**", "tests/**", "arch/**"', '"backend/src/**", "backend/tests/**", "backend/arch/**"')


class AppRepo(Repo):
    """issue #5: downloader örneği `backend/` uygulaması olarak (depo kökünde arch/ yok; .claude/ kökte)."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "dl"
        shutil.copytree(DOWNLOADER, self.root / "backend", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "ownership.yaml").write_text(APP_OWNERSHIP)
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        self.commit("init")


class PlanInsideAnApp(unittest.TestCase):
    def test_plan_tasks_carry_app_prefixed_files_and_close(self):
        r = AppRepo()
        r.phase()
        self.assertIn("plan check: 0 hata", r.out("plan", "check", "P1"))
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")
        r.out("take", "P1-L01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("dosya   backend/src/app/interface/api/routes/library.py", card)
        self.assertIn("dosya   backend/arch/flows/library/", card)
        rec = next((r.root / ".claude" / "work").glob("W-0001-*.yaml")).read_text()
        self.assertIn("backend/src/app/infra/store/", rec)
        self.assertIn("backend/tests/unit/infra/store/", rec)
        self.assertIn("backend/src/app/bootstrap.py", rec.split("shared:")[1])
        self.assertNotIn(" src/app/infra/store/", rec)
        r.append_line("W-0001", "backend/src/app/bootstrap.py", "        queue=queue,\n", "        # store hazır\n")
        r.append_line("W-0002", "backend/src/app/bootstrap.py", "        queue=queue,\n", "        # fetcher hazır\n")
        self.assertEqual(r.finish("W-0001").returncode, 0)
        self.assertEqual(r.finish("W-0002").returncode, 0)
        self.assertEqual(r.finish("W-0003").returncode, 0)
        self.assertIn("birleştirilen bağımlılık dalı", r.out("take", "P1-F01"))
        boot = (r.wt("W-0004") / "backend/src/app/bootstrap.py").read_text()
        self.assertIn("# store hazır", boot)
        self.assertIn("# fetcher hazır", boot)
        self.assertIn("backend/src/app/bootstrap.py merge=union", (r.root / ".gitattributes").read_text())

    def test_phase_closes_inside_an_app_through_its_own_gate(self):
        r = AppRepo()
        stub_tests(r, app="backend")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--exit", "library.library.browse", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("take", "P1-F01")
        self.assertEqual(r.finish("W-0001", gates=("test", "flows")).returncode, 0)
        self.assertIn("P1   done", r.out("plan"))
        self.assertIn("arşivlenen faz: P1", r.out("archive"))

    def test_app_decisions_and_drafts_gate_the_phase_approval(self):
        r = AppRepo()
        r.phase()
        (r.root / "backend/arch/decisions.yaml").write_text(
            "decisions:\n  - {subject: veritabani, choice: sqlite, reversible: no, status: open}\n")
        r.commit("karar")
        res = r.nightshift("plan", "approve", "P1", "--why", "deneme", ok=False)
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn("karar kullanıcı onayı bekliyor", res.stderr)
        (r.root / "backend/arch/decisions.yaml").write_text("decisions: []\n")
        r.commit("karar kapandı")
        (r.root / "backend/arch/requirements.yaml").write_text("requirements: []\n")   # commit'lenmemiş uygulama dosyası
        draft = r.nightshift("plan", "approve", "P1", "--why", "deneme", ok=False)
        self.assertIn("commit'lenmemiş", draft.stderr + draft.stdout)

    def test_app_flow_files_do_not_change_the_class_and_uncommitted_flows_stop_take(self):
        r = AppRepo()
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(APP_OWNERSHIP.replace('    paths: ["backend/src/**", "backend/tests/**", "backend/arch/**"]', '    paths: ["backend/src/**", "backend/tests/**"]')
                       .replace("risk:\n  C0:", "  mimari:\n    paths: [\"backend/arch/**\"]\n    rules: .claude/rules/backend.md\n    risk: C3\n    test: [\"true\"]\n  kodarch:\n    paths: [\"backend/src/arch/**\"]\n    rules: .claude/rules/backend.md\n    risk: C3\n    test: [\"true\"]\nrisk:\n  C3: {review: true, approval: true}\n  C0:"))
        r.commit("alanlar")
        out = r.out("open", "--title", "kütüphane", "--area", "backend", "--file", "backend/src/app/features/library/",
                    "--file", "backend/arch/flows/library/")
        self.assertIn("risk: C0", out)                     # akış klasörü sınıfı belirlemez (mimari alan C3, onay ister)
        self.assertIn("onay: False", out)
        code = r.out("open", "--title", "gizli", "--area", "backend", "--file", "backend/src/app/features/downloads/",
                     "--file", "backend/src/arch/flows/models.py", "--new-dirs")                 # gerçek kod dosyası: akış sayılmaz
        self.assertIn("risk: C3", code)
        r.phase()
        flow = r.root / "backend/arch/flows/library/library.yaml"
        flow.write_text(flow.read_text() + "\n# taslak\n")
        res = r.nightshift("take", "P1-F01", ok=False)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("backend/arch/flows/library/library.yaml", res.stderr)
        self.assertIn("git add backend/arch/flows/", res.stderr)

    def test_test_app_resolves_the_app_command_and_app_colon_names_a_folder(self):
        r = AppRepo()
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(APP_OWNERSHIP.replace('test: ["true"]', 'test: [app, "app:backend"]'))
        r.commit("test: app")
        r.phase()
        out = r.out("take", "P1-I01")
        line = next(x for x in out.splitlines() if "kapılar" in x)
        self.assertIn("(cd backend && python3 tests/runner.py tests)", line, out)   # app ve app:backend tek komut, uygulama klasöründen koşar
        self.assertEqual(line.count("cd backend"), 1, out)


class PlanWithSeveralApps(unittest.TestCase):
    def test_backend_task_and_frontend_task_share_one_plan_in_order(self):
        r = AppRepo()
        (r.root / "frontend" / "src").mkdir(parents=True)
        (r.root / "frontend" / "src" / "a.ts").write_text("x\n")
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(own.read_text().replace("areas:\n", 'areas:\n  frontend:\n    paths: ["frontend/**"]\n    risk: C2\n    test: ["true"]\n', 1))
        r.commit("frontend")
        r.phase()
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/frontend", "--after", "P1-F02")
        r.out("plan", "edit", "P1-F02", "--after", "P1-L01")   # istek akışı lib/media_plan kullanır; karar bağı uyarıyı kapatır
        self.assertIn("plan check: 0 hata, 0 uyarı", r.out("plan", "check", "P1"))
        self.assertIn("P1-U01   after: P1-F02", r.out("next"))      # frontend görevi backend akışını bekler
        self.assertNotIn("P1-U01", ready(r))
        shown = r.out("plan", "show", "P1-U01")
        self.assertIn("frontend/", shown)

    def test_two_mapped_apps_stop_the_plan(self):
        r = AppRepo()
        shutil.copytree(r.root / "backend", r.root / "api", ignore=shutil.ignore_patterns("__pycache__"))
        r.commit("ikinci uygulama")
        r.out("plan", "init")
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn("plan uygulamayı seçemiyor", res.stderr)
        self.assertIn("backend", res.stderr)
        self.assertIn("api", res.stderr)

    def two_apps(self, api="", backend=""):
        """Kaynak haritalı iki uygulama (backend, api); api/backend: apps satırına eklenen alanlar (ör. ", plan: true")."""
        r = AppRepo()
        shutil.copytree(r.root / "backend", r.root / "api", ignore=shutil.ignore_patterns("__pycache__"))
        (r.root / "arch").mkdir(exist_ok=True)
        (r.root / "arch" / "system.yaml").write_text(
            f"apps:\n  backend: {{standard: backend, dir: backend{backend}}}\n  api: {{standard: backend, dir: api{api}}}\n")
        r.commit("ikinci uygulama ve system.yaml")
        return r

    def test_app_qualified_package_names_its_own_tree_and_the_same_path_clashes(self):
        r = self.two_apps(api=", plan: true")
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(own.read_text().replace(
            '"backend/src/**", "backend/tests/**", "backend/arch/**"',
            '"backend/src/**", "backend/tests/**", "backend/arch/**", "api/src/**", "api/tests/**", "api/arch/**"'))
        r.commit("alanlar")
        r.phase()
        r.out("plan", "add", "P1", "--title", "Öbür depo", "--touch", "backend:infra/store")
        shown = r.out("plan", "show", "P1-I03")
        self.assertIn("backend/src/app/infra/store/", shown)
        self.assertNotIn("api/src/app/infra/store/", shown)
        self.assertIn("plan check: 0 hata", r.out("plan", "check", "P1"))
        r.out("plan", "add", "P1", "--title", "Aynı depo", "--touch", "api:infra/store")
        out = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertIn("paket çakışması: infra/store ve api:infra/store aynı yol api/src/app/infra/store", out)

    def test_plan_true_picks_the_plans_app_among_several(self):
        r = self.two_apps(api=", plan: true")
        r.phase()
        shown = r.out("plan", "show", "P1-I01")
        self.assertIn("api/", shown)
        self.assertNotIn("backend/src", shown)

    def test_plan_true_on_two_apps_is_a_system_error_and_stops_the_plan(self):
        r = self.two_apps(api=", plan: true", backend=", plan: true")
        self.assertIn("plan: true birden çok uygulamada", r.nightshift("layout", "check", ok=False).stdout)
        r.out("plan", "init")
        self.assertIn("plan uygulamayı seçemiyor: plan: true birden çok", r.nightshift("plan", "check", ok=False).stderr)

    def test_plan_true_on_an_unusable_app_does_not_fall_back_to_another(self):
        r = self.two_apps(api=", plan: true")
        (r.root / "api" / "arch" / "architecture.yaml").unlink()
        r.commit("api bildirimi silindi")
        r.out("plan", "init")
        err = r.nightshift("plan", "check", ok=False).stderr
        self.assertIn("plan uygulamayı seçemiyor: plan: true yazılı uygulama (api)", err)

    def test_plan_true_on_a_repo_app_is_a_system_error(self):
        r = self.two_apps(api=", repo: git@x:y/z.git, plan: true")
        self.assertIn("plan: true ayrı depodaki (repo) uygulamada olmaz", r.nightshift("layout", "check", ok=False).stdout)

    def test_root_decision_scoped_to_another_app_does_not_reach_the_plan_gate(self):
        r = AppRepo()
        (r.root / "arch").mkdir()
        (r.root / "arch" / "system.yaml").write_text("apps:\n  backend: {standard: backend, dir: backend}\n  web: {standard: frontend, dir: web}\n")
        (r.root / "arch" / "decisions.yaml").write_text(
            'decisions:\n  - {id: D-0001, scope: web, subject: eski-ui, choice: x, status: superseded, superseded_by: D-0002, packages: ["infra/objects"]}\n'
            '  - {id: D-0002, scope: web, subject: yeni-ui, choice: y}\n')
        r.commit("kök kararlar")
        r.phase()
        out = r.out("plan", "check", "P1")
        self.assertNotIn("bağlı paket hâlâ var", out)

    def test_feature_view_joins_backend_flows_and_frontend_widgets(self):
        r = AppRepo()
        r.out("layout", "init", "frontend", "--in", "frontend")
        widget = r.root / "frontend" / "src" / "widgets" / "library-list"
        widget.mkdir(parents=True)
        (widget / "states.yaml").write_text("calls:\n  list:\n    endpoint: GET /v1/library\nstates: {}\n")
        r.commit("frontend widget")
        out = r.out("layout", "feature", "library")
        self.assertIn("özellik library", out)
        self.assertIn("library.library.browse  giriş GET /v1/library", out)
        self.assertIn("widgets.library-list  list: GET /v1/library → library.library.browse", out)
        self.assertIn("POST /v1/downloads", r.out("layout", "feature", "downloads"))
        self.assertIn("hiçbir widget çağırmıyor", r.out("layout", "feature", "downloads"))
        r.phase()
        self.assertIn("P1-F01 [", r.out("layout", "feature", "library"))
        self.assertIn("P1-F02 [", r.out("layout", "feature", "downloads"))
        self.assertIn("özellik yok: nope", r.nightshift("layout", "feature", "nope", ok=False).stderr)

    def test_refusal_names_the_plan_true_remedy(self):
        r = self.two_apps()
        r.out("plan", "init")
        self.assertIn("plan: true", r.nightshift("plan", "check", ok=False).stderr)

    def test_test_app_with_a_folder_name_selects_that_apps_command(self):
        r = AppRepo()
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(APP_OWNERSHIP.replace('test: ["true"]', 'test: [app, "app:tools"]'))
        (r.root / "tools" / "arch").mkdir(parents=True)
        (r.root / "tools" / "arch" / "architecture.yaml").write_text(
            "version: 1\nstandard: frontend\nroot: src\ntests:\n  run: \"npm test -- {ids}\"\n")
        r.commit("tools")
        r.phase()
        out = r.out("take", "P1-I01")
        line = next(x for x in out.splitlines() if "kapılar" in x)
        self.assertIn("(cd backend && python3 tests/runner.py tests)", line, out)
        self.assertIn("(cd tools && npm test -- src)", line, out)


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
        res = r.nightshift("take", "P1-F01", ok=False)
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
        self.assertFalse(any(line.startswith("kayıt ") for line in test_card.splitlines()))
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
        r.nightshift("report", "W-0003", "--role", "tester", "--gate", "test=pass", cwd=r.wt("W-0003"))
        r.out("close", "W-0003")
        self.assertIn("birleştirilen bağımlılık dalı: 3", r.out("take", "P1-F01"))
        boot = (r.wt("W-0004") / "src/app/bootstrap.py").read_text()
        self.assertIn("# store hazır", boot)
        self.assertIn("# fetcher hazır", boot)
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # taban birleşmeden sonra: kapsam temiz

    def test_shared_registry_inside_other_works_folder_is_not_an_overlap(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        rec = next((r.root / ".claude" / "work").glob("W-0001-*.yaml"))
        rec.write_text(rec.read_text().replace("files:\n", "files:\n  - src/app/worker/\n", 1))   # klasörü kinds.py'yi kapsar
        self.assertIn("W-0002 açıldı", r.out("take", "P1-I02"))   # ikisi de kinds.py'yi ortak kayıt sayar: next ile take aynı der
        res = r.nightshift("open", "--title", "kuyruk", "--file", "src/app/worker/kinds.py", ok=False)
        self.assertIn("W-0001: src/app/worker/ ↔ src/app/worker/kinds.py", res.stderr)   # ortak kayıt saymayan iş için yine kesişim
        loader = importlib.machinery.SourceFileLoader("ns_core", str(NIGHTSHIFT))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_core", loader))
        loader.exec_module(core)
        hits = core.active_overlap(core.Project(r.root), ["src/app/worker/", "src/app/worker/kinds.py"], skip="W-0001",
                                   shared=["src/app/worker/kinds.py"])
        self.assertEqual(hits, [])   # ters sıra: klasör sahibi sonra açılırken de ortak kayıt kesişim değil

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
        self.assertIn("hâlâ P1-I03", r.nightshift("claim", "W-0004", ok=False).stderr)
        r.out("plan", "approve", "P1-I03", "--why", "test fikstürü: insan onayı yerine")
        self.assertEqual(ready(r), ["P1-I03"])  # yeni alt katman görevi başka feature başlatmaz
        self.assertIn("katman sırası: alt katman bitmedi (P1-I03)", r.out("next"))
        r.out("take", "P1-I03")
        (r.wt("W-0005") / "src/app/infra/store/repos/media.py").write_text(
            (r.wt("W-0005") / "src/app/infra/store/repos/media.py").read_text() + "# sayfalı listeleme\n")
        self.assertEqual(r.finish("W-0005").returncode, 0)
        self.assertIn("P1-F01   P1-I03 bitti: nightshift claim W-0004", r.out("next"))     # beklediği görev bitti: döngüye söylenir
        self.assertIn("devam ettirilebilir", r.out("digest"))
        self.assertIn("P1-I03 dalı birleştirildi", r.out("claim", "W-0004"))
        self.assertIn("# sayfalı listeleme", (r.wt("W-0004") / "src/app/infra/store/repos/media.py").read_text())
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # birleşen dalın dosyası kapsam dışı sayılmaz

    def test_flag_into_an_approved_phase_package_completes_without_asking(self):
        r = Repo()
        r.phase()
        r.out("plan", "approve", "P1", "--why", "test fikstürü")
        r.commit("onay")
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        flagged = r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))
        self.assertIn("faz içi tamamlama: P1-I03", flagged)
        self.assertEqual(ready(r), ["P1-I03"])                        # insan onayı beklemez; üst katman (P1-F03) onu bekler
        nxt = r.out("next")
        self.assertNotIn("onay bekliyor", nxt)
        self.assertIn("(faz içi tamamlama: plan onayıyla kapsanır, sormadan al)", nxt)   # ana oturum flag çıktısını görmez (yazar açtı)
        self.assertIn("katman sırası: alt katman bitmedi (P1-I03)", nxt)
        check = r.out("plan", "check", "P1")
        self.assertIn("faz içi tamamlama: P1-I03", check)
        self.assertNotIn("onaysız", check)
        r.out("take", "P1-I03")
        (r.wt("W-0005") / "src/app/infra/store/repos/media.py").write_text(
            (r.wt("W-0005") / "src/app/infra/store/repos/media.py").read_text() + "# sayfalı listeleme\n")
        self.assertEqual(r.finish("W-0005").returncode, 0)
        self.assertIn("P1-I03 dalı birleştirildi", r.out("claim", "W-0004"))
        # fazın onaylı hiçbir görevinin açmadığı paket: öneri yine insan onayı ister
        flagged = r.out("flag", "W-0004", "infra/objects", "Nesne deposu gerekli", cwd=r.wt("W-0004"))
        self.assertNotIn("faz içi tamamlama", flagged)
        self.assertIn("P1-I04   onay bekliyor (from P1-F01)", r.out("next"))
        # kullanıcının düşürdüğü görevin paketi sorusuz geri gelmez
        r.out("plan", "drop", "P1-I04", "--why", "gerek yok")
        r.out("plan", "drop", "P1-I02", "--why", "çekici sonra")
        flagged = r.out("flag", "W-0004", "infra/fetcher", "Çekici gerekli", cwd=r.wt("W-0004"))
        self.assertNotIn("faz içi tamamlama", flagged)

    def test_producer_must_write_the_calls_same_phase_flows_make(self):
        r = Repo()
        media = r.root / "src/app/infra/store/repos/media.py"
        text = media.read_text()
        start = text.index("    async def newest")
        end = text.index("    async def get")
        media.write_text(text[:start] + text[end:])
        r.commit("newest yok")
        r.phase()
        self.assertIn("yazmalı infra/store MediaRepo.newest (P1-F01 akışı çağıracak", r.out("plan", "show", "P1-I01"))
        r.out("take", "P1-I01")
        r.append_line("W-0001", "src/app/infra/store/repos/media.py", "class MediaRepo(TenantRepo):\n", "    # yalnız not\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("akış çağrısı yok: infra/store MediaRepo.newest tanımlamıyor; P1-F01", res.stderr)
        inside = r.nightshift("layout", "check", cwd=r.wt("W-0001"), ok=False)
        outside = r.nightshift("layout", "--work", "W-0001", "check", ok=False)      # cd'siz: aynı ağaç
        self.assertEqual((inside.returncode, inside.stdout), (outside.returncode, outside.stdout))
        self.assertIn("W-9999", r.nightshift("layout", "--work", "W-9999", "check", ok=False).stderr)
        (r.wt("W-0001") / "src/app/infra/store/repos/media.py").write_text(text)
        res = r.finish("W-0001")                                                        # yeni infra işlemi doğrudan test ister
        self.assertIn("MediaRepo.newest: yüzey işleminin testi yok (src/app/infra/store/repos/media.py:", res.stderr)
        t = r.wt("W-0001") / "tests/unit/infra/store/test_media.py"
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text("from app.infra.store.repos.media import MediaRepo\n\n\ndef test_newest_is_a_repo_query():\n"
                     "    assert callable(MediaRepo.newest)\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_new_infra_operation_needs_a_direct_test(self):
        """İşin eklediği infra işlemi doğrudan çağıran bir test işlevi ister; aynı dosyada adı geçmesi, fixture'sız
        yardımcı yetmez; soyut port ve imzası değişmeyen eski işlem sayılmaz."""
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        rel = "src/app/infra/store/repos/media.py"
        r.append_line("W-0001", rel, "class MediaRepo(TenantRepo):\n",
                      "    async def oldest(self, limit: int) -> list[Media]:\n        return list(self.rows())[:limit]\n\n")
        r.append_line("W-0001", rel, "    async def get(self, media_id: str) -> Media | None:\n", "        media_id = media_id.strip()\n")
        r.append_line("W-0001", rel, "from ..tenant import TenantRepo\n", "from typing import Protocol\n\n\nclass Sink(Protocol):\n"
                      "    def push(self, media: Media) -> None: ...\n")
        init = "src/app/infra/store/__init__.py"
        r.append_line("W-0001", init, "from .repos.media import MediaRepo", ", Sink")
        r.append_line("W-0001", init, '"StoreClient"', ', "Sink"')
        res = r.finish("W-0001")
        self.assertIn("infra/store.MediaRepo.oldest: yüzey işleminin testi yok", res.stderr)
        self.assertNotIn("MediaRepo.get:", res.stderr)                                  # imza aynı: eski borç bu işin değil
        self.assertNotIn("Sink.push", res.stderr)                                       # soyut port işlem değil
        t = r.wt("W-0001") / "tests/unit/infra/store/test_media.py"
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text("from app.infra.store.repos.media import MediaRepo\n\n\ndef helper():\n    return MediaRepo.oldest\n\n\n"
                     "def test_repo():\n    assert MediaRepo is not None\n")
        self.assertIn("MediaRepo.oldest: yüzey", r.finish("W-0001").stderr)            # yalnız aynı dosyada anılması yetmez
        t.write_text("from app.infra.store.repos.media import MediaRepo\n\n\ndef helper():\n    return MediaRepo.oldest\n\n\n"
                     "def test_repo(helper):\n    assert callable(helper)\n")
        res = r.finish("W-0001")                                                        # fixture olarak kullanılan yardımcı teste katılır
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_moved_file_and_generic_port_are_not_new_operations(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        wt = r.wt("W-0001")
        subprocess.run(["git", "mv", "src/app/infra/store/repos/media.py", "src/app/infra/store/repos/medias.py"], cwd=wt, check=True)
        r.append_line("W-0001", "src/app/infra/store/repos/medias.py", "from ..tenant import TenantRepo\n",
                      "from typing import Protocol, TypeVar\n\nT = TypeVar(\"T\")\n\n\nclass Sink(Protocol[T]):\n"
                      "    def push(self, item: T) -> None: ...\n")
        init = wt / "src/app/infra/store/__init__.py"
        init.write_text(init.read_text().replace("from .repos.media import MediaRepo", "from .repos.medias import MediaRepo, Sink")
                        .replace('"StoreClient"', '"StoreClient", "Sink"'))
        res = r.finish("W-0001")
        self.assertNotIn("yüzey işleminin testi yok", res.stderr)                      # taşınan dosyanın eski işlemleri ve Protocol[T]

    def test_setup_names_join_each_test_of_the_class(self):
        import ast
        spec = importlib.util.spec_from_file_location("ns_archfacts", PKG / "scripts" / "archfacts.py")
        af = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(af)
        tree = ast.parse("class T:\n    def setUp(self):\n        self.op = MediaRepo.oldest\n\n    def test_a(self):\n        assert self.op\n")
        self.assertEqual(af.op_tests([{"kind": "unit", "funcs": af._test_funcs(tree)}], "MediaRepo.oldest"), {"unit": 1})
        other = [{"kind": "unit", "funcs": af._test_funcs(ast.parse("def test_o(uow):\n    assert uow.media.oldest() == []\n"))}]
        self.assertEqual(af.op_tests(other, "MediaRepo.oldest", ambiguous=False), {"unit": 1})   # tek sahipli ad: sınıfsız kullanım yeter
        self.assertEqual(af.op_tests(other, "MediaRepo.oldest", ambiguous=True), {})            # belirsiz ad: sınıf adı da gerekir

    def test_dropping_the_flagged_task_releases_the_waiting_job(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))
        r.out("plan", "drop", "P1-I03", "--why", "gerek yok")
        self.assertIn("P1-I03 düşürüldü: nightshift claim W-0004", r.out("next"))
        self.assertIn("bekleme bağı kaldırıldı", r.out("claim", "W-0004"))
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))

    def flag_ready(self) -> "Repo":
        """Onaylı P1, alt katman bitti, P1-F01 W-0004 olarak alındı: bayrak açılabilir."""
        r = Repo()
        r.phase()
        r.out("plan", "approve", "P1", "--why", "test fikstürü")
        r.commit("onay")
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        return r

    def test_behavior_flag_names_the_operation_and_asks_only_on_a_reviewed_card(self):
        r = self.flag_ready()
        wt = r.wt("W-0004")
        bad = r.nightshift("flag", "W-0004", "infra/store", "sıra", "--need", "behavior", "--op", "MediaRepo.nwest", cwd=wt, ok=False)
        self.assertIn("MediaRepo.nwest işlemi yok; benzerleri: MediaRepo.newest", bad.stderr)
        self.assertIn("--need yalnız paket", r.nightshift("flag", "W-0004", "P1-I02", "x", "--need", "surface", cwd=wt, ok=False).stderr)
        self.assertIn("--op", r.nightshift("flag", "W-0004", "infra/store", "x", "--need", "behavior", cwd=wt, ok=False).stderr)
        self.assertIn("--op yalnız", r.nightshift("flag", "W-0004", "infra/store", "x", "--need", "surface", "--op", "MediaRepo.newest",
                                                  cwd=wt, ok=False).stderr)
        self.assertIn("faz içi tamamlama: P1-I03", r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=wt))
        self.assertNotIn("need", (r.root / ".claude/plan/P1.yaml").read_text())     # tür verilmeyen bayrak bugünkü gibi
        out = r.out("flag", "W-0004", "infra/store", "En yeni sıralaması yükleme anına göre olmalı", "--need", "behavior",
                    "--op", "MediaRepo.newest", cwd=wt)
        self.assertIn("P1-I03 bağlandı", out)                               # aynı öneriye bağlanır, behavior baskın
        self.assertIn("etkilenen: features/library", out)
        self.assertIn("faz içi tamamlama: P1-I03", out)                     # kart onaysız: sorusuz
        self.assertIn("need: behavior, op: MediaRepo.newest, affects: [features/library]", (r.root / ".claude/plan/P1.yaml").read_text())
        r.out("layout", "facts")
        r.out("layout", "review", "infra/store")
        r.commit("kart onayı")
        self.assertIn("onaylı kartın işlemi değişiyor: infra/store.MediaRepo.newest", r.out("next"))   # onaylı sınır: insan karar verir
        self.assertNotIn("P1-I03", ready(r))

    def test_surface_flag_that_changes_an_existing_used_operation_needs_approval(self):
        r = self.flag_ready()
        r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))   # tür verilmedi: yeni işlem
        r.out("take", "P1-I03")
        path = r.wt("W-0005") / "src/app/infra/store/repos/media.py"
        text = path.read_text().replace("async def newest(self, limit: int)", "async def newest(self, limit: int, offset: int = 0)")
        path.write_text(text.replace("class MediaRepo(TenantRepo):\n", "class MediaRepo(TenantRepo):\n"
                                     "    async def page(self, offset: int) -> list[Media]:\n        return list(self.rows())[offset:]\n\n"))
        res = r.finish("W-0005")
        self.assertIn("beyan yeni işlem, var olan infra/store.MediaRepo.newest değişti (kullanan: features/library)", res.stdout + res.stderr)
        self.assertNotIn("MediaRepo.page değişti", res.stdout + res.stderr)   # yeni yöntem var olanı değiştirmez
        path.write_text(text.replace("    async def newest(self, limit: int, offset: int = 0)", "    async def _newest(self, limit: int, offset: int = 0)"))
        res = r.finish("W-0005")
        self.assertIn("var olan infra/store.MediaRepo.newest silindi (kullanan: features/library)", res.stdout + res.stderr)

    def test_behavior_flag_does_not_bind_to_a_task_already_taken(self):
        r = self.flag_ready()
        r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))   # P1-I03, faz içi tamamlama
        r.out("take", "P1-I03")
        out = r.out("flag", "W-0004", "infra/store", "Sıra değişmeli", "--need", "behavior", "--op", "MediaRepo.newest", cwd=r.wt("W-0004"))
        self.assertIn("P1-I04 önerildi", out)                               # alınmış göreve bağlanıp beyanı kaybetmez
        self.assertIn("need: behavior  işlem MediaRepo.newest; etkilenen: features/library", r.out("plan", "show", "P1-I04"))

    def test_flow_written_after_the_task_is_attached_without_replanning(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library")
        r.out("plan", "approve", "P1", "--why", "test fikstürü")
        out = r.out("plan", "edit", "P1-F01", "--flow", "library.library.browse")
        self.assertNotIn("onaydan çıktı", out)                         # risk aynı: onay sürer
        r.out("plan", "phase", "P1", "--exit", "library.library.browse")
        self.assertIn("plan check: 0 hata", r.out("plan", "check", "P1"))
        self.assertIn("P1-F01", ready(r))
        self.assertIn("kendini", r.nightshift("plan", "edit", "P1-F01", "--after", "P1-F01", ok=False).stderr)
        r.out("take", "P1-F01")
        self.assertIn("nightshift rescope W-0001", r.out("plan", "edit", "P1-F01", "--title", "y"))   # alınmış görev: iş kaydı eşitlenir

    def test_taken_task_gets_an_upper_package_and_loses_a_wrong_flow_without_cancel(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")                                            # kütüphane, akışlı
        self.assertIn("taşımıyor", r.nightshift("plan", "edit", "P1-F01", "--drop-flow", "yok.yok.yok", ok=False).stderr)
        out = r.out("plan", "edit", "P1-F01", "--drop-flow", "library.library.browse", "--touch", "features/downloads")
        self.assertIn("nightshift rescope W-0004", out)
        res = r.out("rescope", "W-0004")
        self.assertIn("akışları: yok", res)
        self.assertIn("src/app/features/downloads/", res)
        rec = next((r.root / ".claude/work").glob("W-0004-*.yaml")).read_text()
        self.assertNotIn("library.library.browse", rec)
        self.assertNotIn("- flows", rec)

    def test_data_model_task_owns_the_not_yet_created_migration_folder_next_to_alembic_ini(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP.replace(
            "areas:\n", 'areas:\n  data:\n    paths: ["src/app/infra/store/**", "**/migrations/**"]\n    risk: C0\n    locks: [migrations]\n', 1))
        (r.root / "alembic.ini").write_text("[alembic]\nscript_location = %(here)s/migrations\n")
        r.commit("ini")
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Alan", "--touch", "infra/store")
        self.assertIn("dosya   migrations/", r.out("plan", "show", "P1-I01"))   # init klasörü açmaz; ilk veri görevi açar

    def test_data_model_task_owns_the_migration_folder_outside_src(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP.replace(
            "areas:\n", 'areas:\n  data:\n    paths: ["src/app/infra/store/**", "**/migrations/**"]\n    risk: C0\n    locks: [migrations]\n', 1))
        (r.root / "migrations" / "versions").mkdir(parents=True)
        (r.root / "migrations" / "versions" / "0001_init.py").write_text("x = 1\n")
        r.commit("göç")
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Alan", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Plan", "--touch", "lib/media_plan")
        self.assertIn("dosya   migrations/", r.out("plan", "show", "P1-I01"))
        self.assertNotIn("migrations/", r.out("plan", "show", "P1-L01"))
        self.assertIn("işaret  üst klasörlerin __init__.py", r.out("plan", "show", "P1-L01"))
        r.out("take", "P1-L01")
        rec = next((r.root / ".claude/work").glob("W-0001-*.yaml")).read_text()
        self.assertIn("src/app/lib/__init__.py", rec)                   # yeni paketin üst işareti kapsamda (ortak)
        self.assertIn("tests/unit/lib/__init__.py", rec)
        path = next((r.root / ".claude/work").glob("W-0001-*.yaml"))       # eski sürümle açılmış kayıt: işaretler yok
        path.write_text(rec.replace("  - src/app/lib/__init__.py\n", ""))
        self.assertIn("kapsamı genişledi: src/app/lib/__init__.py", r.out("rescope", "W-0001"))
        self.assertIn("kapsam güncel", r.out("rescope", "W-0001"))
        own = r.root / ".claude/ownership.yaml"                          # insan test komutunu değiştirdi: açık iş izler
        own.write_text(own.read_text().replace('test: ["true"]', 'test: ["python3 -m pytest -q"]', 1))
        self.assertIn("kapı komutları", r.out("rescope", "W-0001"))
        self.assertIn("pytest", next((r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())

    def test_side_app_task_runs_after_backend_with_its_own_files(self):
        r = Repo()
        r.phase()
        (r.root / "web" / "src").mkdir(parents=True)
        (r.root / "web" / "src" / "a.ts").write_text("x\n")
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(own.read_text().replace("areas:\n", 'areas:\n  web:\n    paths: ["web/**"]\n    risk: C2\n    test: ["true"]\n  deploy:\n    paths: ["deploy/**", ".github/**", "**/Dockerfile*"]\n    risk: C3\n    lint: ["true"]\n', 1))
        r.commit("web")
        self.assertIn("side/yok", r.nightshift("plan", "add", "P1", "--title", "y", "--touch", "side/yok", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/web", "--after", "P1-F02")
        r.out("plan", "add", "P1", "--title", "Dağıtım", "--touch", "side/deploy")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Uçtan uca", "--touch", "features/downloads", "--after", "P1-U02")
        r.out("plan", "edit", "P1-F02", "--after", "P1-L01")   # istek akışı lib/media_plan kullanır; karar bağı uyarıyı kapatır
        self.assertIn("P1-U01", r.out("plan", "tasks"))
        check = r.out("plan", "check", "P1")
        self.assertIn("plan check: 0 hata, 0 uyarı", check)
        self.assertIn("P1-U02: risk C3 (deploy)", check)          # desenli yol (**/Dockerfile*) alanını bulur
        self.assertIn("P1-U02", ready(r))                        # dağıtım katman sırası beklemez, kimseyi de bekletmez
        self.assertIn("P1-U01   after: P1-F02", r.out("next"))   # ekran yalnız after'ını bekler
        show = r.out("plan", "show", "P1-U02")
        self.assertIn("dosya   .github/\ndosya   **/Dockerfile*", show)
        self.assertIn("bitti   kapılar yeşil", show)
        self.assertIn("dosya   web/", r.out("plan", "show", "P1-U01"))

    def test_check_refuses_gateless_area_and_uninstalled_app_before_approval(self):
        r = Repo()
        r.phase()
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(own.read_text().replace("areas:\n", 'areas:\n  web:\n    paths: ["web/**"]\n    risk: C2\n', 1))
        (r.root / "web").mkdir()
        (r.root / "web" / "README.md").write_text("ekranlar\n")
        r.commit("web")
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/web")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("P1: P1-U01: web alanında kapı yok (lint ve test)", res.stderr)   # gece tester koşamaz: onaydan önce
        (r.root / "web" / "package.json").write_text('{"scripts": {"test": "true"}}\n')   # uygulama sonradan kuruldu
        self.assertIn('kapı eklendi: web: test: ["cd web && npm test"]', r.out("layout", "ownership", "--gates"))
        self.assertIn("eklenecek kapı yok", r.out("layout", "ownership", "--gates"))   # ikinci çağrı dokunmaz
        own.write_text(own.read_text().replace('  web:', "  web:  # arch/system.yaml'da bildirildi, package.json henüz yok: gelince", 1).replace('    test: ["cd web && npm test"]\n', ""))
        r.out("layout", "ownership", "--gates")
        self.assertIn("web:  # komutlar package.json betiklerinden\n", own.read_text())   # eskiyen açıklama da düzelir
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertNotIn("kapı yok", check)
        self.assertIn("P1-U01: web: bağımlılıklar kurulu değil (node_modules yok): kapı koşamaz; kullanıcı onayıyla npm --prefix web install", check)
        (r.root / "node_modules").mkdir()                                              # kökten kurulan çalışma alanı da sayılır
        self.assertNotIn("node_modules", r.nightshift("plan", "check", "P1", ok=False).stdout)
        own.write_text(own.read_text().replace("areas:\n", 'areas:\n  kilavuz:\n    paths: ["kilavuz/**"]\n    risk: C0\n', 1))
        for d in ("kilavuz", "notlar"):
            (r.root / d).mkdir()
            (r.root / d / "a.md").write_text("x\n")
        r.commit("yan klasörler")
        r.out("plan", "add", "P1", "--title", "Kılavuz", "--touch", "side/kilavuz")   # belge sınıfı (inceleme yok): kapı beklemez
        r.out("plan", "add", "P1", "--title", "Notlar", "--touch", "side/notlar")
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertNotIn("kilavuz alanında", check)
        self.assertIn("P1-U03: yolu hiçbir alanda değil", check)

    def test_side_job_waiting_on_a_fix_in_the_same_app_does_not_deadlock(self):
        r = Repo()
        r.phase()
        (r.root / "web" / "src").mkdir(parents=True)
        (r.root / "web" / "src" / "a.ts").write_text("x\n")
        r.commit("web")
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/web")
        r.out("plan", "add", "P1", "--title", "Admin ekranı", "--touch", "side/web", "--after", "P1-U01")
        r.out("take", "P1-U01")
        self.assertIn("karşılıklı kilit", r.nightshift("flag", "W-0001", "P1-U02", "x", ok=False).stderr)
        out = r.out("flag", "W-0001", "side/web", "önceden kalan katman ihlali")   # aynı uygulamada düzeltme görevi
        self.assertNotIn("P1-U02", out)                                     # U01'i bekleyen görev aday değil
        self.assertIn("W-0001 bekliyor", out)
        fix = next(x for x in out.split() if x.startswith("P1-U0") and x != "P1-U01")
        r.out("plan", "approve", fix, "--why", "evet")
        self.assertIn(f"  {fix}   todo", r.out("next").split("sürüyor:")[0])   # düzeltme başlatılabilir
        self.assertIn("W-0002", r.out("take", fix))                       # bekleyen iş dosyaları tutsa da açılır
        r.out("block", "W-0002", "eksik-baglam", "inceleyiciye commit verilmedi")
        self.assertIn("devralındı", r.out("claim", "W-0002"))              # düzeltme işi geri alınırken de

    def test_phase_closes_on_exit_flows_and_archive_keeps_ids(self):
        r = Repo()
        stub_tests(r)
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
        self.assertIn('"id": "W-0001"', (r.root / ".claude/work/archive/P1.jsonl").read_text())   # fazın işleri bir arada
        self.assertNotIn('"item": "W-0001"', (r.root / ".claude" / "work" / "events.jsonl").read_text())
        summary = (r.root / ".claude/plan/archive/P1.summary.md").read_text()   # issue #9: iş başına tek satır
        self.assertIn("| P1-F01 | W-0001 | Kütüphane | done, commit ", summary)
        self.assertIn("inceleme 0, onay: gerekmedi |", summary)
        self.assertIn("(arşivde)", r.out("show", "W-0001"))
        self.assertIn("P1-F01 build  Kütüphane", r.out("plan", "show", "P1-F01"))
        self.assertIn("arşivde", r.nightshift("claim", "W-0001", ok=False).stderr)
        r.out("plan", "phase", "P2", "--title", "Sonraki", "--activate")
        r.out("plan", "add", "P2", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("W-0002 açıldı", r.out("take", "P2-I01"))  # arşivlenen kimlik yeniden verilmez

    def test_requirements_are_visible_to_agents_and_user(self):
        r = Repo()
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrules:\n  - {id: R-0001, does: \"en yeni önce\"}\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], rules: [R-0001], phase: P1}\n"
            "  - {id: FR-0002, feature: downloads, actor: user, does: \"indirme ister\", writes: [downloads], phase: P2}\n")
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("browse:\n", "browse:\n  satisfies: [FR-0001]\n", 1))
        (r.root / "arch/data.yaml").write_text("entities: {}\n")
        (r.root / "arch/decisions.yaml").write_text(
            "decisions:\n  - {subject: sıra, choice: en yeni önce, id: D-0001, requirements: [FR-0001]}\n"
            "  - {subject: kuyruk, choice: tek işçi, id: D-0002, requirements: [FR-0002]}\n"
            "  - {subject: ülke, choice: TR, id: D-0003}\n")
        r.out("layout", "migrate")                                           # owns -> arch/data.yaml
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "phase", "P2", "--title", "İndirme")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        board = r.out("plan")
        self.assertIn("FR 0/1", board)
        self.assertIn("görev yok · FR 0/1", board)                           # görevsiz faz da kapsamını gösterir
        self.assertIn("veri: kod kıyası yok", board)                         # nosql: "veri farkı 0" yanlış güvence olurdu
        self.assertIn("karar 0/2 uygulandı", board)                          # FR'ye bağlı iki karar; bağsız ülke sayılmaz
        self.assertNotIn("onaysız taslak", board)
        reqs = r.out("plan", "tasks", "--reqs")
        self.assertIn("FR-0001 P1  user: kitaplığı görür — library.library.browse: P1-F01 todo", reqs)
        self.assertIn("FR-0002 P2  user: indirme ister — akış yok (akışa satisfies yaz)", reqs)
        r.out("plan", "add", "P1", "--title", "Eski", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "drop", "P1-F02", "--why", "yinelenmiş")
        trace = r.out("plan", "trace")
        for want in ("library  0/1 ✓\ndownloads  0/1 ✓", "kararlar (FR'ye bağlı):", "  D-0001 sıra: en yeni önce  0/1 FR ✓",
                     "özet: FR 0/2 ✓ (P1 0/1 · P2 0/1) · karar 0/2 uygulandı · akışı olmayan FR 1"):
            self.assertIn(want, trace)                                       # süzgeçsiz: özellik başına tek satır
        self.assertNotIn("FR-0001 P1", trace)                                   # FR satırı yok
        self.assertNotIn("ülke", trace)                                      # FR'ye bağlı olmayan karar bu görünümde yok
        one = r.out("plan", "trace", "--phase", "P1")
        self.assertIn("FR-0001 P1  user: kitaplığı görür — library.library.browse: P1-F01 todo", one)
        self.assertNotIn("P1-F02", one)                                       # düşürülen görev akışı "görevli" göstermez
        self.assertNotIn("downloads", one)
        self.assertIn("D-0001 sıra: en yeni önce  0/1 FR ✓ (eksik: FR-0001)", one)
        self.assertIn("faz yok", r.nightshift("plan", "trace", "--phase", "P9", ok=False).stderr)
        r.commit("görev")
        r.out("take", "P1-F01")
        brief = r.out("show", "W-0001", "--for", "writer")
        for want in ("gereksinimler (arch/requirements.yaml", "FR-0001 (user): kitaplığı görür  [reads: media]",
                     "kural R-0001: en yeni önce", "veri modeli (arch/data.yaml", "media (library): alan planlanmadı"):
            self.assertIn(want, brief)
        self.assertNotIn("FR-0002", brief)                                    # yalnız işin akışını karşılayan FR
        related = brief.split("genel kararlar")[0]
        self.assertIn("- sıra: en yeni önce", related)                        # akışı FR-0001'i karşılıyor: ilgili
        self.assertIn("- kuyruk: tek işçi", brief.split("genel kararlar")[1])  # FR-0002'yi henüz akış karşılamıyor: genel
        self.assertIn("- ülke: TR", brief.split("genel kararlar")[1])
        self.assertNotIn("gereksinim hatası", brief)
        wflow = r.wt("W-0001") / "arch/flows/library/library.yaml"
        good = wflow.read_text()
        wflow.write_text(good.replace("browse:\n", "browse: [1, 2]\nold_browse:\n", 1))   # bozuk akış: dilim çökmez
        broken = r.out("show", "W-0001", "--for", "reviewer")
        self.assertIn("uyarı: akış library.library.browse okunamadı", broken)  # sessiz kalmaz
        wflow.write_text(good)
        (r.root / "arch/requirements.yaml").write_text((r.root / "arch/requirements.yaml").read_text() + "\n")
        self.assertIn("onaysız taslak: arch/requirements.yaml commit'lenmemiş", r.out("plan"))
        self.assertIn("user: kitaplığı görür (P1) · indirme ister (P2)", r.out("digest"))
        r.commit("taslak")
        svc = r.wt("W-0001") / "src/app/features/library/service.py"
        svc.write_text(svc.read_text() + "\n")
        res = r.finish("W-0001", gates=("test", "flows"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("FR 1/1", r.out("plan"))                               # tahta ve digest aynı ölçüt
        self.assertIn("karar 1/2 uygulandı", r.out("plan"))                  # FR-0001 karşılandı: D-0001 uygulandı
        self.assertIn("library  1/1 ✓", r.out("plan", "trace"))               # tahtayla aynı ölçüt
        left = r.out("plan", "trace", "--open")
        self.assertNotIn("library", left)                                      # yalnız karşılanmayanlar
        self.assertNotIn("D-0001", left)
        self.assertIn("downloads  0/1 ✓\n  FR-0002 P2  user: indirme ister — akış yok", left)
        self.assertIn("D-0002 kuyruk: tek işçi  0/1 FR ✓ (eksik: FR-0002)", left)
        self.assertIn("user: kitaplığı görür ✓ · indirme ister (P2)", r.out("digest"))
        good = (r.root / "arch/requirements.yaml").read_text()
        (r.root / "arch/requirements.yaml").write_text("- bozuk\n")
        self.assertIn("arch/requirements.yaml okunamadı", r.out("plan"))
        (r.root / "arch/requirements.yaml").write_text(good)

    def test_requirements_derive_exit_flows_and_coverage(self):
        r = Repo()
        stub_tests(r)
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n"
            "  - {id: FR-0002, feature: library, actor: user, does: \"bağlantı alır\", reads: [media], phase: P1}\n")
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("browse:\n", "browse:\n  satisfies: [FR-0001]\n", 1))
        r.out("plan", "init")
        r.commit("plan")
        self.assertIn("elle yazılmaz", r.nightshift("plan", "phase", "P1", "--title", "K", "--exit", "library.library.browse", ok=False).stderr)
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Bağlantı", "--touch", "features/library", "--flow", "library.library.link")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("P1: FR-0002 hiçbir akışın satisfies'ında yok", res.stdout)
        self.assertIn("çıkış akışı library.library.browse hiçbir görevde yok", res.stdout)   # çıkış FR-0001'den türedi
        flows.write_text(flows.read_text().replace("link:\n", "link:\n  satisfies: [FR-0002]\n", 1))
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.commit("akışlar")
        self.assertNotIn("FR-0", r.nightshift("plan", "check", ok=False).stdout)
        self.assertIn("çıkış akışı 0/2", r.out("plan"))
        r.out("plan", "phase", "P0", "--title", "İskelet", "--exit", "library.library.add")   # FR'siz faz: çıkış elle
        self.assertIn("çıkış akışı library.library.add hiçbir görevde yok", r.nightshift("plan", "check", ok=False).stdout)
        r.out("plan", "phase", "P2", "--title", "Sonra")
        (r.root / "arch/requirements.yaml").write_text((r.root / "arch/requirements.yaml").read_text()
            + "  - {id: FR-0003, feature: library, actor: user, does: \"ekler\", writes: [media], phase: P2}\n")
        self.assertNotIn("P2:", r.nightshift("plan", "check", ok=False).stdout)   # görevsiz gelecek faz hazırlığı bekler
        (r.root / "arch/requirements.yaml").write_text("actors: [user]\nactors: [x]\n")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("arch/requirements.yaml okunamadı", res.stdout)
        self.assertIn("okunamadı", r.nightshift("plan", "phase", "P1", "--exit", "library.library.browse", ok=False).stderr)

    def test_check_catches_plan_and_architecture_contradictions(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--exit", "library.library.browse", "--exit", "library.missing")
        r.out("plan", "add", "P1", "--title", "Yok", "--touch", "infra/ghost")
        r.out("plan", "add", "P1", "--title", "A", "--touch", "features/library", "--flow", "library.library.browse")
        res = r.nightshift("plan", "check", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("P1-I01: infra/ghost envanterde yok", res.stdout)
        self.assertIn("çıkış akışı library.missing hiçbir görevde yok", res.stdout)
        self.assertIn("geçersiz paket", r.nightshift("plan", "add", "P1", "--title", "B", "--touch", "Bad", ok=False).stderr)
        self.assertIn("--goal", r.nightshift("plan", "phase", "P1", "--exit", "Kişi notunu bırakır", ok=False).stderr)   # düz cümle akış değildir
        r.out("plan", "phase", "P1", "--clear-exit", "--exit", "library.library.browse")
        self.assertNotIn("library.missing", (r.root / ".claude/plan/P1.yaml").read_text())
        self.assertIn("katman yok", r.nightshift("plan", "add", "P1", "--title", "B", "--touch", "nolayer/x", ok=False).stderr)

    def test_phase_docs_lists_an_unchanged_doc_for_a_changed_contract(self):
        r = Repo()
        (r.root / "arch/contracts").mkdir()
        (r.root / "arch/contracts/feed.yaml").write_text("contract: feed\nrules:\n  members.limit: 2000\n")
        (r.root / "docs").mkdir()
        (r.root / "docs/kilavuz.md").write_text("source: feed\n\n# Kılavuz\n")
        r.commit("sözleşme")
        base = r.git("rev-parse", "HEAD").strip()
        (r.root / ".claude/work").mkdir(exist_ok=True)
        (r.root / ".claude/work/W-0001.yaml").write_text(f"id: W-0001\ntask: P1-I01\nbase: {base}\nstatus: done\n")
        (r.root / "arch/contracts/feed.yaml").write_text("contract: feed\nrules:\n  members.limit: 3000\n")
        r.commit("limit")
        loader = importlib.machinery.SourceFileLoader("ns_docs", str(NIGHTSHIFT))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_docs", loader))
        loader.exec_module(core)
        project = core.Project(r.root)
        docs = core.plan_module().phase_docs(core, project, {"tasks": {"P1-I01": {}}})
        self.assertEqual(docs, ["docs/kilavuz.md (source: feed)"])

    def test_from_entry_branch_defers_to_the_entry_task_without_naming_the_branch(self):
        r = Repo()
        flow = r.root / "arch/flows/downloads/downloads.yaml"
        flow.write_text(flow.read_text().replace(
            "bad_url:   {error: invalid_url, test: test_request_rejects_non_youtube_url}",
            "bad_url:   {error: invalid_url, from: entry, test: test_request_rejects_non_youtube_url}"))
        r.commit("from entry")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İstek", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.request")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.request")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("ertelenen: P1-E01 dal/giriş", card)

    def test_mutation_failure_blocks_only_while_the_env_is_up(self):
        orig = PLAN.phase_mutation
        def boom(*_a, **_k):
            raise RuntimeError("db down")
        PLAN.phase_mutation = boom
        try:
            class C:
                EXIT_LIMIT = 3
                class Refuse(Exception):
                    def __init__(self, msg, code=0):
                        super().__init__(msg)
            with self.assertRaises(C.Refuse) as caught:
                PLAN.mutation_lines(C(), None, None, "P1", {}, True)
            self.assertIn("faz arşivlenmedi", str(caught.exception))
            self.assertEqual(PLAN.mutation_lines(C(), None, None, "P1", {}, False), ["mutasyon koşmadı: db down"])
        finally:
            PLAN.phase_mutation = orig

    def test_run_suite_can_leave_the_env_up_until_down_is_called(self):
        r = Repo()
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(arch.read_text().replace(
            'run: "python3 tests/runner.py {ids}"',
            'run: "python3 -c \'print(1)\' {ids}"\n  env:\n    up: "touch .nightshift-env-up"\n    down: "rm -f .nightshift-env-up"'))
        r.commit("env")
        loader = importlib.machinery.SourceFileLoader("ns_env", str(NIGHTSHIFT))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_env", loader))
        loader.exec_module(core)
        project = core.Project(r.root)
        pl = core.plan_module().Plan(core, project)
        res = core.plan_module().run_suite(core, pl, project, "deneme", "dur", shutdown=False)
        self.assertEqual(res[0], 0, res)
        self.assertTrue((r.root / ".nightshift-env-up").is_file())
        core.plan_module().env_down(core, pl, project)
        self.assertFalse((r.root / ".nightshift-env-up").exists())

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
        gate = r.nightshift("gate", "W-0001", "flows", ok=False)                     # tester'ın kapısı close'la aynı ertelemeyi tanır
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        self.assertIn("ertelendi → P1-E01", gate.stdout)
        self.assertIn("ertelendi → P1-F02", gate.stdout)
        errs = r.wt("W-0001") / "src/app/interface/http/errors.py"                    # lint kapısındaki layout check de (F8: HTTP durumu)
        kept = errs.read_text()
        errs.write_text(kept.replace('    "already_finished": 409,\n', ""))
        bare = r.nightshift("layout", "check", cwd=r.wt("W-0001"), ok=False).stdout
        self.assertIn("HATA   [F8]", bare)
        r.env = {**r.env, "NIGHTSHIFT_DEFER": '{"giriş:downloads.downloads.cancel": "P1-E01"}'}
        held = r.nightshift("layout", "check", cwd=r.wt("W-0001"), ok=False).stdout
        r.env = {k: v for k, v in r.env.items() if k != "NIGHTSHIFT_DEFER"}
        self.assertNotIn("HATA   [F8] arch/flows/downloads/downloads.yaml#cancel", held)
        self.assertIn("ertelendi [F8] arch/flows/downloads/downloads.yaml#cancel → P1-E01", held)
        errs.write_text(kept)
        res = r.finish("W-0001", gates=("test", "flows"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ertelendi: giriş:downloads.downloads.cancel → P1-E01", res.stdout)
        self.assertIn("ertelendi: dal:downloads.downloads.run#cancelled → P1-F02", res.stdout)
        before = r.out("plan")
        self.assertIn("P1   active", before)
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        r.out("plan", "drop", "P1-F02", "--why", "vazgeçildi")
        self.assertNotIn("P1   done", r.out("plan"))               # ertelenen eksik sahipsiz kaldı
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        self.assertIn("nightshift plan add P1 --title … --touch <girişin paketi (üst katman)> --flow downloads.downloads.cancel", res.stdout)   # öneri uygulanabilir bir komut
        # kapanmış kardeş görev eksiği devralmaz (girişi o da yazmadı); test görevi girişi yazmaz, devralmaz
        r.out("plan", "add", "P1", "--title", "Servis 2", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Test", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        plan = r.root / ".claude/plan/P1.yaml"
        plan.write_text("\n".join(line.replace("status: todo", "status: done") if "Servis 2" in line else line
                                  for line in plan.read_text().splitlines()) + "\n")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        # iş kaydı olan ama aynı girişi kendisi de ertelemiş bitmiş görev de devralmaz (iki kapanmış erteleyen birbirini susturmaz)
        plan.write_text("\n".join(line.replace("status: done", "status: done, work: W-0001") if "Servis 2" in line else line
                                  for line in plan.read_text().splitlines()) + "\n")
        self.assertIn("work: W-0001", plan.read_text())
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        # issue #3: aynı akışı (ve dalı) taşıyan yeni görevler eklenince ertelenen eksik onlara geçer, faz kilitlenmez
        r.out("plan", "add", "P1", "--title", "Uç 2", "--touch", "interface/api", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Worker dalı 2", "--touch", "features/downloads",
              "--flow", "downloads.downloads.run#cancelled")
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotIn("ertelenmişti", res.stdout + res.stderr)

    def test_check_names_the_entry_task_that_does_not_carry_the_flow(self):
        """issue #7: akış servis görevinde, uç görevi akışı taşımıyor: girişi kimin yazacağı belirsiz. plan check
        bunu söyler ve akışı uç görevine bağlayan komutu verir; bağlanınca servis görevi girişi ona erteler."""
        r = Repo()
        route = r.root / "src/app/interface/api/routes/downloads.py"
        route.write_text(route.read_text().split('\n\n@router.post("/{download_id}/cancel"')[0] + "\n")
        r.commit("iptal ucu yok")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İptal", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel",
              "--decision", "serviste: birden çok kontrol")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--after", "P1-F01")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")       # girişin paketine dokunmayan görev susar
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library", "--flow", "library.library.browse")  # girişi kodda
        r.out("plan", "add", "P1", "--title", "Ara katman", "--touch", "interface", "--after", "P1-F01")   # katmanın tamamı
        r.out("plan", "add", "P1", "--title", "Uç dalı", "--touch", "interface/api", "--flow", "downloads.downloads.cancel#not_found")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("P1-F01: downloads.downloads.cancel girişini kendisi yazar; aynı fazdaki P1-E01", res.stdout)
        self.assertIn("nightshift plan edit P1-E01 --flow downloads.downloads.cancel", res.stdout)
        self.assertIn("aynı fazdaki P1-E02", res.stdout)
        self.assertIn("aynı fazdaki P1-E03", res.stdout)                    # yalnız dalı taşımak girişi taşımak değildir
        self.assertNotIn("P1-I01", res.stdout)
        self.assertNotIn("P1-F02:", res.stdout)                            # girişi zaten kodda olan akış
        r.out("plan", "drop", "P1-E02", "--why", "x")
        r.out("plan", "drop", "P1-E03", "--why", "x")
        self.assertIn("uyarı P1-F01: downloads.downloads.cancel girişini kendisi yazar", r.out("plan", "approve", "P1", "--why", "evet"))
        r.out("plan", "edit", "P1-E01", "--flow", "downloads.downloads.cancel")
        self.assertNotIn("girişini kendisi yazar", r.out("plan", "check"))
        self.assertIn("ertelenen: P1-E01 giriş", r.out("plan", "show", "P1-F01"))

    def test_producer_task_exports_what_a_later_task_in_the_phase_calls(self):
        """issue #7: kullanan paket adı yalnız üreten paketin kökünden import eder ve o köke yazamaz. Kart üreten
        göreve açması gereken adı söyler, kapanış ad __all__'da değilse işi kapatmaz."""
        r = Repo()
        init = r.root / "src/app/features/library/__init__.py"
        init.write_text(init.read_text().replace('"MediaIn", "LibraryService"', ""))
        r.commit("kitaplık servisi ve giriş şeması açmıyor")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.run", "--after", "P1-F01")
        r.out("take", "P1-F01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("açmalı  features/library LibraryService (paket kökünden, __all__; P1-F02 kullanacak)", card)
        self.assertIn("açmalı  features/library MediaIn", card)            # LibraryService.add(MediaIn): kullanan kurar
        self.assertNotIn("MediaOut", card)                                  # dönüş tipini kullanan import etmez
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F02"))
        wt_init = r.wt("W-0001") / "src/app/features/library/__init__.py"
        wt_init.write_text(wt_init.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("yüzey: features/library LibraryService adını paket kökünden açmıyor", res.stdout + res.stderr)
        wt_init.write_text(wt_init.read_text().replace("__all__ = []", '__all__ = ["MediaIn", "LibraryService"]'))
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_name_falls_to_the_task_that_writes_it(self):
        """Pakete iki görev dokunuyor: henüz yazılmamış adı ilk kapanan açmaz, sonuncusu açar. Kısa metot adı
        (call: add) bir ad istemez: paket kökünden açılacak bir şey değildir."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        text = flows.read_text()
        step = next(line for line in text.splitlines() if "LibraryService.add" in line)
        flows.write_text(text.replace(step, step + "\n" + step.replace("LibraryService.add", "ArchiveService.put")
                                      + "\n" + step.replace("LibraryService.add", "add"), 1))
        r.commit("arşiv adımı")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Listeleme", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "Arşiv", "--touch", "features/library", "--after", "P1-F01")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Test", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.run", "--after", "P1-F02")
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F01"))
        self.assertIn("açmalı  features/library ArchiveService (paket kökünden, __all__; P1-F04 kullanacak)", r.out("plan", "show", "P1-F02"))
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F03"))      # test görevi ad açmaz
        self.assertNotIn("library add", r.out("plan", "show", "P1-F02"))
        r.out("plan", "edit", "P1-F02", "--drop-after", "P1-F01")         # sırasız iki üretici: yazılmamış adı ikisi de istemez
        r.out("plan", "edit", "P1-F04", "--after", "P1-F01")
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F02"))
        r.out("take", "P1-F01")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_function_name_is_asked_and_flow_without_entry_does_not_break_check(self):
        """Noktasız ad paketin hiçbir sınıfının metodu değilse işlevdir, sonuncu üretici açar. Girişi yazılmamış akış
        plan check'i ve onayı bozmaz (şema satırı onu ayrıca söyler)."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        text = flows.read_text()
        step = next(line for line in text.splitlines() if "make_plan" in line)
        flows.write_text(text.replace(step, step + "\n" + step.replace("make_plan", "pick_format"), 1)
                         .replace("  entry: POST /v1/downloads/{download_id}/cancel\n", "", 1))
        r.commit("işlev adımı, girişsiz akış")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Plan", "--touch", "lib/media_plan")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.request",
              "--flow", "downloads.downloads.cancel", "--after", "P1-L01")
        self.assertIn("açmalı  lib/media_plan pick_format (işlevse; metotsa açılmaz)", r.out("plan", "show", "P1-L01"))
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotIn("beklenmeyen hata", res.stdout + res.stderr)
        self.assertIn("plan check:", res.stdout)

    def test_slice_builds_one_feature_task_from_flows(self):
        r = Repo()
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: downloads, actor: user, does: \"indirir\", phase: P1}\n"
            "  - {id: FR-0002, feature: downloads, actor: user, does: \"iptal eder\", phase: P1}\n"
            "  - {id: FR-0003, feature: downloads, actor: user, does: \"saklar\", phase: P1}\n")
        (r.root / "arch/flows/downloads/downloads.yaml").write_text(
            "request:\n  satisfies: [FR-0001]\n  entry: POST /v1/downloads\n  service: DownloadsService.request\n"
            "  steps:\n    - {call: \"DownloadsRepo.add\", uses: \"infra/store:downloads\"}\n"
            "    - {check: \"row is None\", raises: \"missing\"}\n"
            "  outcomes:\n    ok: {returns: None, test: test_ok}\n"
            "cancel:\n  satisfies: [FR-0002]\n  entry: POST /v1/downloads/{id}/cancel\n  service: DownloadsService.cancel\n"
            "  steps:\n    - {call: \"DownloadsRepo.get\", uses: \"infra/store:downloads\"}\n"
            "  outcomes:\n    ok: {returns: None, test: test_cancel}\n"
            "sweep:\n  satisfies: [FR-0001]\n  entry: job downloads.sweep\n  service: DownloadsService.sweep\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_sweep}\n"
            "keep:\n  satisfies: [FR-0001]\n  entry: call\n  service: DownloadsService.keep\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_keep}\n")
        r.commit("dilim")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İndirme", "--activate")
        out = r.out("plan", "slice", "P1", "downloads")
        self.assertIn("açıldı", out)
        self.assertIn("karşılanmıyor: FR-0003", out)
        self.assertIn("açıldı P1-W01 worker", out)
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("bağ     karar serviste: tek kontrol", card)
        self.assertIn("bağ     kayıt infra/store", card)
        self.assertIn("downloads.downloads.request", card)
        self.assertIn("downloads.downloads.cancel", card)
        self.assertIn("downloads.downloads.keep", card)
        self.assertNotIn("giriş tanınmadı", out)
        worker = r.out("plan", "show", "P1-W01")
        self.assertIn("downloads.downloads.sweep", worker)
        self.assertIn("P1-F01", worker)
        again = r.out("plan", "slice", "P1", "downloads")
        self.assertNotIn("açıldı", again)
        self.assertIn("duruyor", again)
        board = r.out("plan")
        self.assertIn("downloads", board)
        self.assertIn("FR-0003 karşılanmıyor", board)
        (r.root / "arch/flows/downloads/downloads.yaml").write_text(
            "hold:\n  satisfies: [FR-0009]\n  entry: POST /v1/downloads/hold\n  service: DownloadsService.hold\n"
            "  steps:\n    - {check: \"a\", raises: \"a\"}\n    - {check: \"b\", raises: \"b\"}\n"
            "  outcomes:\n    ok: {returns: None, test: test_hold}\n")
        r.commit("iki kontrol")
        r.out("plan", "phase", "P2", "--title", "Tut")
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n  - {id: FR-0009, feature: downloads, actor: user, does: \"tutar\", reads: [media], phase: P2}\n")
        r.commit("fr")
        r.out("plan", "slice", "P2", "downloads")
        hold = r.out("plan", "show", "P2-F01")
        self.assertIn("bağ     karar serviste: birden çok kontrol", hold)
        self.assertNotIn("P2-F01: karar yok", r.out("plan", "check", "P2"))

    def test_slice_opens_the_surface_task_for_each_entry_kind(self):
        r = Repo()
        man = r.root / "arch/architecture.yaml"
        man.write_text(man.read_text().replace("interface: [http, api]",
                                               "interface: [http, api, admin, webhooks, realtime, mcp, events, cli]"))
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: downloads, actor: user, does: \"yönetir\", phase: P1}\n")
        (r.root / "arch/flows/downloads/downloads.yaml").write_text(
            "panel:\n  satisfies: [FR-0001]\n  entry: GET /admin/downloads\n  service: DownloadsService.panel\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_panel}\n"
            "hook:\n  satisfies: [FR-0001]\n  entry: webhook stripe paid\n  service: DownloadsService.hook\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_hook}\n"
            "live:\n  satisfies: [FR-0001]\n  entry: ws progress\n  service: DownloadsService.live\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_live}\n"
            "tool:\n  satisfies: [FR-0001]\n  entry: tool fetch\n  service: DownloadsService.tool\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_tool}\n"
            "gone:\n  satisfies: [FR-0001]\n  entry: event media.removed\n  service: DownloadsService.gone\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_gone}\n"
            "cmd:\n  satisfies: [FR-0001]\n  entry: cli downloads.get\n  service: DownloadsService.cmd\n"
            "  steps: []\n  outcomes:\n    ok: {returns: None, test: test_cmd}\n")
        r.commit("yüzeyler")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Yüzey", "--activate")
        out = r.out("plan", "slice", "P1", "downloads")
        self.assertNotIn("giriş tanınmadı", out)
        for pkg in ("interface/admin", "interface/webhooks", "interface/realtime", "interface/mcp",
                    "interface/events", "interface/cli"):
            self.assertIn(pkg, out)
        board = r.out("plan", "tasks", "P1")
        for pkg in ("interface/admin", "interface/cli"):
            self.assertIn(pkg, board)

    def test_feature_card_names_decision_and_store(self):
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        flows.write_text(flows.read_text() + "\nkeep:\n  entry: POST /v1/downloads/{download_id}/keep\n  service: DownloadsService.keep\n"
                         "  steps:\n    - {check: \"row.kept\", raises: \"kept\"}\n  outcomes:\n    ok: {returns: None, test: test_keep}\n")
        r.commit("karar adımı")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Plan", "--touch", "lib/media_plan")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.keep",
              "--after", "P1-L01", "--after", "P1-I01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("bağ     akış features/downloads", card)
        self.assertIn("bağ     karar lib/media_plan", card)
        self.assertIn("bağ     kayıt infra/store", card)
        r.out("plan", "add", "P1", "--title", "Yalın", "--touch", "features/downloads", "--flow", "downloads.downloads.keep")
        self.assertIn("P1-F02: karar yok", r.out("plan", "check", "P1"))
        r.out("plan", "edit", "P1-F02", "--decision", "serviste: tek karşılaştırma")
        card = r.out("plan", "show", "P1-F02")
        self.assertIn("bağ     karar serviste: tek karşılaştırma", card)
        self.assertNotIn("P1-F02: karar yok", r.out("plan", "check", "P1"))

    def test_task_without_the_flow_defers_nothing(self):
        """Akışı taşımayan görevin giriş ertelemesi teslim borcu değildir: uç görevi düşürülünce faz kilitlenmez."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.cancel", "--after", "P1-F01")
        r.out("take", "P1-F01")
        svc = r.wt("W-0001") / "src/app/features/downloads/service.py"
        svc.write_text(svc.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn("routes/downloads.py", r.out("plan", "show", "P1-F01"))   # uç dosyası akışı taşıyan uç görevinin
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        self.assertNotIn("ertelenmişti", r.nightshift("plan", "check", ok=False).stdout)

    def test_flowless_lower_task_closes_while_the_entry_task_owes_the_http_status(self):
        """Yeni hata kodunun HTTP durumunu (F8) uç görevi yazar; o açıkken akış taşımayan alt görev kapanabilir."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        flows.write_text(flows.read_text() + "\npurge:\n  entry: DELETE /v1/downloads/{download_id}\n  service: DownloadsService.purge\n"
                         "  steps:\n    - {call: \"DownloadsRepo.get\", uses: \"infra/store:downloads\", out: \"row\"}\n"
                         "    - {check: \"row.locked\", raises: \"locked\"}\n  outcomes:\n"
                         "    ok:     {returns: None, test: test_purge_ok}\n    locked: {error: locked, test: test_purge_locked}\n")
        errors = r.root / "src/app/features/downloads/errors.py"
        errors.write_text(errors.read_text().replace('    already_finished = "already_finished"\n',
                                                     '    already_finished = "already_finished"\n    locked = "download_locked"\n'))
        r.commit("yeni akış ve hata kodu")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.purge", "--after", "P1-I01")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.purge", "--after", "P1-F01")
        r.out("take", "P1-I01")
        client = r.wt("W-0001") / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("bekletildi: giriş:downloads.downloads.purge → P1-F01", res.stdout)
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        self.assertNotIn("P1-I01: giriş", r.nightshift("plan", "check", ok=False).stdout)   # akışı taşımayan görevin borcu değil

    def test_irreversible_assumption_blocks_phase_approval_and_superseded_decision_asks_cleanup(self):
        """Geri dönüşü zor varsayım onaylanmadan faz planı onaylanmaz; yerine geçen kararın paketi temizlik ister."""
        r = Repo()
        stub_tests(r)
        dec = r.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n"
                       "  - {subject: Veritabanı, choice: PostgreSQL, reversible: no, assumption: 'True'}\n"
                       "  - {subject: Kuyruk, choice: yerel kuyruk, reversible: true, assumption: true}\n"
                       "  - {subject: İndirici, choice: eski indirici, status: Superseded, superseded_by: Çekici, packages: [src/app/features/downloads/sub]}\n"
                       "  - {subject: Kayıt, choice: eski, status: superseded, packages: 5}\n")
        r.commit("kararlar")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        check = r.nightshift("plan", "check", ok=False).stdout
        self.assertIn("karar onay bekliyor (geri dönüşü zor): Veritabanı", check)
        self.assertNotIn("Kuyruk", check)                                          # geri alınır varsayım beklemez
        self.assertIn("karar yerine geçti: İndirici → Çekici; bağlı paket hâlâ var: features/downloads", check)
        self.assertIn("Kayıt; packages alanı kaynakta bir paket göstermiyor", check)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("Veritabanı: PostgreSQL (varsayım)", res.stderr)
        good = dec.read_text().replace("reversible: no, assumption: 'True'", "reversible: no").replace("packages: 5", "packages: []")
        dec.write_text(good + "   - bozuk\n")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)   # bozuk kayıt kapıyı açmaz
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("arch/decisions.yaml okunamadı", res.stderr)
        dec.write_text("---\ndecisions:\n")                                     # değersiz anahtar: karar yok, kilit yok
        self.assertNotIn("okunamadı", r.nightshift("plan", "check", ok=False).stdout)
        dec.write_text(good)
        r.out("plan", "add", "P1", "--title", "Temizlik: İndirici", "--touch", "features/downloads")
        check = r.nightshift("plan", "check", ok=False).stdout
        self.assertNotIn("karar", check)                                           # onaylandı, temizlik planlandı
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("plan", "phase", "P2", "--title", "y")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2", "--why", "evet")
        dec.write_text(good + "  - {subject: Kimlik sağlayıcı, choice: yerel, reversible: false, status: open}\n")   # onaydan sonra
        for tid in ("P1-I01", "P1-F01"):
            r.out("plan", "drop", tid, "--why", "x")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 etkinleşmedi", res.stderr)
        self.assertIn("Kimlik sağlayıcı: yerel (açık)", res.stderr)
        shutil.rmtree(r.root / "src/app/features/downloads")                     # temizlik bitti: uyarı susar
        self.assertNotIn("İndirici", r.nightshift("plan", "check", ok=False).stdout)

    def test_drop_after_removes_dependency(self):
        """issue #3: after bağı görevi düşürmeden kaldırılabilir; böylece beklenen görev düşürülebilir."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "A", "--activate")
        r.out("plan", "add", "P1", "--title", "Alt", "--touch", "features/downloads")
        r.out("plan", "add", "P1", "--title", "Üst", "--touch", "interface/api", "--after", "P1-F01")
        self.assertIn("onu bekliyor", r.nightshift("plan", "drop", "P1-F01", "--why", "gereksiz", ok=False).stderr)
        self.assertIn("bu görevi beklemiyor", r.nightshift("plan", "edit", "P1-E01", "--drop-after", "P1-X09", ok=False).stderr)
        r.out("plan", "edit", "P1-E01", "--drop-after", "P1-F01")
        self.assertNotIn("sonra", r.out("plan", "show", "P1-E01"))
        r.out("plan", "drop", "P1-F01", "--why", "gereksiz")


class AuditFixes(unittest.TestCase):
    def test_drop_of_failed_task_sticks_and_dependents_block_drop(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        r.nightshift("close", "W-0001", "--abandon", ok=False)
        self.assertIn("failed", r.out("plan", "tasks"))
        r.out("plan", "drop", "P1-I01", "--why", "gereksiz")
        r.out("next")
        self.assertRegex(r.out("plan", "tasks"), r"P1-I01\s+dropped")
        res = r.nightshift("plan", "drop", "P1-F01", "--why", "x", ok=False)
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
        res = r.nightshift("flag", "W-0004", "interface/api", "Yeni uç gerekli", cwd=r.wt("W-0004"), ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("üst katmanında", res.stderr)
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))  # iş beklemeye geçmedi
        r.out("flag", "W-0004", "interface/api", "Yeni uç gerekli", "--backlog", "--topic", "new-endpoint", "--severity", "quality", cwd=r.wt("W-0004"))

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
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("düşürülmüş", res.stdout + res.stderr)
        path.write_text(body.replace("P1-I02: {", "P1-I02: bozuk # {"))
        res = r.nightshift("plan", "check", ok=False)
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
        self.assertIn("arşivlenmedi", r.nightshift("plan", "phase", "P2", "--activate", ok=False).stderr)
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")           # sonraki faz önceden planlanır
        self.assertNotIn("P2-I01", ready(r))                                                     # ama etkin olmadan dağıtılmaz
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")               # etkin faza görev açılır


RISKY = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  store:
    paths: ["src/app/infra/store/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")


def stub_tests(r: Repo, output: str = "ok   tests/unit/x.py::test_a\n", code: int = 0, run: str = "python3 tests/stub.py {ids}",
               app: str = "") -> None:
    """Faz çıkış testlerini belirli bir çıktıyla koşan sahte koşucu (örneğin gerçek testleri ortama bağlı atlanır).
    `app`: uygulama klasörü (çok uygulamalı depoda bildirim ve testler orada)."""
    base = r.root / app
    (base / "tests/stub_out.txt").write_text(output)
    (base / "tests/stub.py").write_text(f"import sys; print(open('tests/stub_out.txt').read()); sys.exit({code})\n")
    arch = base / "arch/architecture.yaml"
    arch.write_text(re.sub(r'(?m)^  run: .*$', lambda _: f"  run: '{run}'", arch.read_text()))


def change(r: Repo, work: str, rel: str) -> str:
    """İş worktree'sinde küçük bir değişiklik, commit ve tester raporu; HEAD'i döner."""
    path = r.wt(work) / rel
    path.write_text(path.read_text() + f"\n# {work}\n")
    r.commit(f"{work} iş", cwd=r.wt(work))
    r.nightshift("report", work, "--role", "tester", "--gate", "test=pass", cwd=r.wt(work))
    return r.git("rev-parse", "HEAD", cwd=r.wt(work)).strip()


class OutputBudget(unittest.TestCase):
    """Ajana giden çıktıların karakter bütçesi (proje kökü kısaltılmış): ölçülen değerin yaklaşık %20 üstü; aşılırsa gerekçesiyle yükseltilir."""
    BUDGET = {"next": 530, "plan show": 1370, "show --for writer": 1530, "show --for tester": 1320, "show --for reviewer": 1680}

    def test_agent_facing_outputs_stay_within_budget(self):
        r = Repo()
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n")
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("browse:\n", "browse:\n  satisfies: [FR-0001]\n", 1))
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api", "--flow", "library.library.browse", "--after", "P1-F01")
        (r.root / "arch/data.yaml").write_text("entities:\n  media: {feature: library}\n")
        r.commit("veri")
        r.out("plan", "approve", "P1", "--why", "evet")
        outs = {"next": r.out("next"), "plan show": r.out("plan", "show", "P1-F01")}
        r.out("take", "P1-F01")
        for role in ("writer", "tester", "reviewer"):
            outs[f"show --for {role}"] = r.out("show", "W-0001", "--for", role)
        for name, text in outs.items():
            size = len(text.replace(str(r.root), "<root>"))
            with self.subTest(name):
                self.assertLessEqual(size, self.BUDGET[name], f"{name}: {size} karakter, bütçe {self.BUDGET[name]}")


class AutonomousPlan(unittest.TestCase):
    """Onaylı plan sormadan yürür: plan onayı riskli işi kapatır (inceleme yine şart), iş yerelde birleşir,
    faz bitince sıradaki onaylı faz etkinleşir, takılan iş sabah raporunda soru olur."""

    def test_feature_task_takes_its_code_class_not_the_flow_folder(self):
        """Uçtan uca deneme: akış klasörü C3 arch alanındaydı, her özellik görevi riskli sayılıp onay ekranını uzatıyordu."""
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP.replace('"tests/**", "arch/**"]', '"tests/**"]').replace(
            "risk:\n  C0", '  arch:\n    paths: ["arch/**"]\n    rules: .claude/rules/backend.md\n    risk: C3\nrisk:\n  C0')
            + "  C3: {review: true, approval: true}\n")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "K", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--kind", "arch", "--title", "Karar", "--touch", "features/library")
        out = r.out("plan", "approve", "P1", "--why", "evet")
        self.assertNotIn("P1-F01", out)                                     # kod alanı C0: riskli değil
        self.assertIn("onaylı riskli görev P1-F02: mimari görev", out)      # mimari görev yine gösterilir
        self.assertIn("risk: C0", r.out("take", "P1-F01"))

    def test_plan_approval_covers_listed_risky_tasks_but_not_later_ones(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("onay   P1-I01: risk C3", r.out("plan", "check", "P1"))     # geniş C0 alanın içindeki dar C3 alan sayılır
        out = r.out("plan", "approve", "P1", "--why", "evet, planı onaylıyorum")
        self.assertIn("onaylı riskli görev P1-I01: risk C3", out)
        self.assertIn("approved: {why: ", (r.root / ".claude" / "plan" / "P1.yaml").read_text())
        r.out("plan", "add", "P1", "--title", "Kiracı", "--touch", "infra/store")   # onaydan sonra eklenen görev
        self.assertIn("onaydan sonra eklenen görevler onaysız: P1-I02", r.out("plan", "check", "P1"))
        self.assertIn("risk: C3 (inceleme: True, onay: True)", r.out("take", "P1-I01"))
        change(r, "W-0001", "src/app/infra/store/client.py")
        self.assertIn("reviewer raporu yok", r.nightshift("close", "W-0001", ok=False).stderr)   # plan onayı incelemenin yerine geçmez
        self.assertNotIn("insan onayı yok", r.nightshift("close", "W-0001", ok=False).stderr)
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        self.assertIn("(onay: plan P1)", r.out("close", "W-0001"))
        self.assertIn('"approval": "plan P1"', (r.root / ".claude" / "work" / "events.jsonl").read_text())
        # onaydan sonra eklenen görev kendiliğinden başlamaz; tek başına onaylansa da riskli listesine girmez
        self.assertIn("plan onayından sonra eklendi", r.nightshift("take", "P1-I02", ok=False).stderr)
        r.out("plan", "approve", "P1-I02", "--why", "evet, kiracı görevi de")
        r.out("take", "P1-I02")
        change(r, "W-0002", "src/app/infra/store/tenant.py")
        r.nightshift("report", "W-0002", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0002"))
        self.assertIn("insan onayı yok", r.nightshift("close", "W-0002", ok=False).stderr)
        self.assertIn("W-0002 insan onayı bekliyor", r.out("digest"))

    def test_completing_a_package_shown_risky_at_approval_needs_no_human(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        self.assertIn("onaylı riskli görev P1-I01", r.out("plan", "approve", "P1", "--why", "evet"))
        r.commit("onay")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        r.out("close", "W-0001")
        r.out("take", "P1-F01")
        self.assertIn("faz içi tamamlama: P1-I02", r.out("flag", "W-0002", "infra/store", "Sayfalama", cwd=r.wt("W-0002")))
        r.out("take", "P1-I02")
        change(r, "W-0003", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0003", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0003"))
        self.assertIn("(onay: plan P1)", r.out("close", "W-0003"))   # kullanıcı riskli paketi onayda gördü

    def scoped_repo(self, ownership=RISKY):
        """FR'li iki faz (P1 etkin), owns data.yaml'a taşınmış; commit'lenmemiş."""
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(ownership)
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n"
            "  - {id: FR-0002, feature: downloads, actor: user, does: \"indirme ister\", writes: [downloads], phase: P2}\n")
        for rel, key, fr in (("library/library.yaml", "browse", "FR-0001"), ("downloads/downloads.yaml", "request", "FR-0002")):
            f = r.root / "arch/flows" / rel
            f.write_text(f.read_text().replace(f"{key}:\n", f"{key}:\n  satisfies: [{fr}]\n", 1))
        (r.root / "arch/data.yaml").write_text("entities: {}\n")
        r.out("layout", "migrate")
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "phase", "P2", "--title", "İndirme")
        return r

    def plan_ready(self, r, pid, feature):
        """Fazın akış görevlerini yazar: onay plan bitmeden verilmez."""
        r.out("plan", "slice", pid, feature)
        r.commit(f"{pid} {feature}")

    def test_scope_approval_covers_tasks_added_inside_the_approved_scope(self):
        r = self.scoped_repo()
        self.assertIn("commit'lenmemiş", r.nightshift("plan", "approve", "P1", "--scope", "--why", "evet", ok=False).stderr)
        man = r.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + "planned:\n  features: [zzz]\n")                   # şekillendirmede planlı paket
        r.commit("plan")
        self.assertIn("plan bitmedi", r.nightshift("plan", "approve", "P1", "--scope", "--why", "evet", ok=False).stderr)
        self.assertIn("görev yok", r.nightshift("plan", "approve", "P1", "--scope", "--preview", ok=False).stderr)
        self.plan_ready(r, "P1", "library")
        self.assertIn("bilinmeyen alan: auth", r.nightshift("plan", "approve", "P1", "--scope", "--class", "auth", "--why", "evet", ok=False).stderr)
        self.assertIn("yalnız --scope ile", r.nightshift("plan", "approve", "P1", "--class", "store", "--why", "evet", ok=False).stderr)
        preview = r.out("plan", "approve", "P1", "--scope", "--preview")              # onaydan önce: kullanıcı neyi onaylıyor
        for want in ("FR-0001 (user): kitaplığı görür", "alan store (C3; src/app/infra/store/**): bu alana dokunan görev ancak --class store", "takas: gece hazırlanan", "sormadan kapanır: fazın FR'lerini karşılayan"):
            self.assertIn(want, preview)
        self.assertNotIn("approved:", (r.root / ".claude/plan/P1.yaml").read_text())
        out = r.out("plan", "approve", "P1", "--scope", "--class", "store", "--why", "evet, kapsamı ve depo alanını onaylıyorum")
        for want in ("P1 kapsamı onaylandı: 1 FR (FR-0001)", "alan store (C3): onaylandı"):
            self.assertIn(want, out)
        self.assertNotIn("0 açık görev", out)
        self.assertIn("P1   active   Kütüphane (kapsam onaylı)", r.out("plan"))
        add = lambda *x: re.search(r"P1-\w+", r.out("plan", "add", "P1", *x)).group(0)
        tasks = r.out("plan", "tasks", "P1")
        f01 = re.search(r"(P1-F\d+)", tasks).group(1)
        i01 = re.search(r"(P1-I\d+)", tasks).group(1)
        check = r.out("plan", "check", "P1")
        self.assertIn(f"onay   P1: kapsam onayı: ", check)                          # FR'si kapsamda: yeniden onay yok
        self.assertIn(f01, re.search(r"kapsam onayı: (.*) \(onaydan sonra", check).group(1))
        self.assertIn(f"onay   {i01}: risk C3 (store) — kapsam onayı: sormadan kapanır", check)
        self.assertNotIn("onaysız", check)
        lib = r.root / "arch/flows/library/library.yaml"                             # hazırlık: akış onaydan sonra yazılır
        lib.write_text(lib.read_text().replace("link:\n", "link:\n  satisfies: [FR-0001]\n", 1))
        f04 = add("--title", "Bağlantı", "--touch", "features/library", "--flow", "library.library.link",
                  "--decision", "serviste: tek kontrol")
        f02 = add("--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.request",
                  "--decision", "serviste: birden çok kontrol")
        f03 = add("--title", "Yeni", "--touch", "features/yyy", "--flow", "library.library.browse")
        a01 = re.search(r"P1-\w+", r.out("plan", "add", "P1", "--kind", "arch", "--title", "Planlı paket", "--touch", "features/zzz")).group(0)
        check = r.nightshift("plan", "check", "P1", ok=False).stdout                    # features/yyy ayrıca plan hatası
        self.assertIn(f04, re.search(r"kapsam onayı: (.*) \(onaydan sonra", check).group(1))   # onaydan sonra yazılan akış, onaylı FR
        self.assertIn(f"{f02}: kapsam dışı: akışı fazın onaylı FR'lerinden birini karşılamıyor (satisfies): downloads.downloads.request", check)
        self.assertIn("nightshift plan approve <görev> ile tek tek onaylat", check)   # kapsam onayı yenilemek bu görevleri onaylamaz
        self.assertIn(f"{f03}: kapsam dışı: onaylı commit'in mimari bildiriminde olmayan yeni paket açıyor: features/yyy", check)
        self.assertIn(f"{a01}: kapsam dışı: akışı yok", check)                            # bağlanmamış mimari görev
        r.out("plan", "edit", f04, "--after", a01)                                         # akış görevi planlı paketi bekler
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertIn(a01, re.search(r"kapsam onayı: (.*) \(onaydan sonra", check).group(1))   # planlı paketi açan mimari görev kapsam içi
        (r.root / "web").mkdir()
        (r.root / "web/a.ts").write_text("x\n")
        own = r.root / ".claude/ownership.yaml"
        own.write_text(own.read_text().replace("risk:\n  C0:", '  web:\n    paths: ["web/**"]\n    risk: C0\n    test: ["true"]\nrisk:\n  C0:', 1))
        u01 = add("--title", "Ekran", "--touch", "side/web", "--after", f01)              # aynı depodaki ön yüz: paket değil, alan
        u02 = add("--title", "Bağsız ekran", "--touch", "side/web")
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertIn(u01, re.search(r"kapsam onayı: (.*) \(onaydan sonra", check).group(1), check)   # kapsam içi API görevinden sonra
        self.assertNotIn("yeni paket açıyor: side/web", check)
        self.assertIn(f"{u02}: kapsam dışı: akışı yok ve kapsam içi akışlı bir görevden sonra gelmiyor", check)
        r.out("plan", "drop", u02, "--why", "deneme")
        r.out("plan", "drop", f03, "--why", "deneme")
        self.assertIn("akış dosyası commit'lenmemiş: arch/flows/library/library.yaml",   # iş son commit'ten açılır
                      r.nightshift("take", f04, ok=False).stderr)
        self.assertIn("akış commit'lenmemiş: arch/flows/library/library.yaml", r.out("next"))   # next de söyler, take'e kalmaz
        r.commit("görevler")
        self.assertNotIn(f"{a01}", re.search(r"(?s)onay bekleyen öneri:.*|$", r.out("next")).group(0))   # kapsam içi mimari görev öneri değil
        again = r.out("plan", "approve", "P1", "--scope", "--class", "store", "--why", "evet, yine")   # ipucundaki yeniden onay
        self.assertIn(f"uyarı {f02} kapsam dışı, onaylanmadı", again)                    # var olan kapsam dışı görevi süpürmez
        self.assertIn(f"onaylı riskli görev {i01}: risk C3 (store) (kapsam onayı)", again)
        self.assertIn(f"kapsam dışı: akışı fazın onaylı", r.nightshift("take", f02, ok=False).stderr)
        r.out("take", i01)                                                              # kapsam içi: başlar
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        self.assertIn("(onay: plan P1)", r.out("close", "W-0001"))                        # kapanışta da kapsam onayı
        r.out("take", a01)                                                              # gece eklenen mimari görev de başlar (proposed doğsa da)
        (r.root / "arch/requirements.yaml").write_text((r.root / "arch/requirements.yaml").read_text().replace("kitaplığı görür", "kitaplığı süzer"))
        r.commit("gereksinim değişti")
        self.assertIn(f"{f01}: kapsam dışı: fazın FR satırları ya da kullandığı varlıklar", r.out("plan", "check", "P1"))
        self.assertIn("P1: kapsam onayı düştü", r.out("plan", "check", "P1"))       # görevi olmasa da söylenir
        self.assertIn("nightshift plan approve P1 --scope --class store ile yeniden onaylat", r.out("plan", "check", "P1"))
        self.assertIn("(kapsam düştü: yeniden onay)", r.out("plan"))

    def test_next_says_why_a_finished_phase_does_not_close(self):
        r = self.scoped_repo()
        stub_tests(r)
        req = r.root / "arch/requirements.yaml"
        r.commit("plan")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api", "--flow", "library.library.browse", "--after", "P1-F01")
        r.commit("görev")
        r.out("plan", "approve", "P1", "--why", "evet")
        req.write_text(req.read_text() + "  - {id: FR-0003, feature: library, actor: user, does: \"kitaplığı süzer\", reads: [media], phase: P1}\n")
        r.commit("FR-0003")
        r.out("plan", "add", "M", "--kind", "fix", "--title", "Kayıt düzeltmesi", "--touch", "features/downloads")   # bekleyen öneri
        r.out("take", "P1-F01")
        path = r.wt("W-0001") / "src/app/features/library/__init__.py"
        path.write_text(path.read_text() + "\n# W-0001\n")
        r.finish("W-0001", gates=("test", "flows"))
        r.out("take", "P1-E01")
        path = r.wt("W-0002") / "src/app/interface/http/api/routes/library.py"
        path.write_text(path.read_text() + "\n# W-0002\n")
        r.finish("W-0002", gates=("test", "flows"))
        self.assertIn("P1 kapanmıyor: akışı olmayan FR: FR-0003", r.out("next"))  # döngü açıklamasız durmaz
        req.write_text(req.read_text().replace('"kitaplığı süzer", reads: [media], phase: P1}', '"kitaplığı süzer", reads: [media], phase: P2}'))
        r.commit("FR-0003 P2'ye")
        self.assertIn("faz geçişi: nightshift plan advance (biten: P1", r.out("next"))   # FR taşınınca faz biter, takılmaz

    def test_scope_approval_refuses_errors_in_its_own_requirements(self):
        r = self.scoped_repo()
        req = r.root / "arch/requirements.yaml"
        good = req.read_text()
        req.write_text(good.replace('actor: user, does: "indirme ister"', 'actor: ghost, does: "indirme ister"'))   # P2'nin FR'si
        r.commit("plan")
        self.plan_ready(r, "P1", "library")
        self.assertIn("P1 kapsamı onaylandı", r.out("plan", "approve", "P1", "--scope", "--why", "evet"))   # başka fazın hatası tutmaz
        res = r.nightshift("plan", "approve", "P2", "--scope", "--why", "evet", ok=False)
        self.assertIn("P2 onaylanamaz", res.stderr)
        self.assertIn("FR-0002: aktör 'ghost' actors'ta yok", res.stderr)
        preview = r.nightshift("plan", "approve", "P2", "--scope", "--preview", ok=False)
        self.assertIn("P2 kapsamı onaylanamaz, fazın FR'lerinde gereksinim hatası", preview.stderr)   # önizleme de söyler
        self.assertIn("FR-0002: aktör 'ghost'", r.nightshift("plan", "check", "P2", ok=False).stdout)   # iş kapanırken değil, burada
        self.assertNotIn("ghost", r.nightshift("plan", "check", "P1", ok=False).stdout)

    def test_stop_phase_is_not_approved_in_advance(self):
        r = self.scoped_repo()
        r.out("plan", "phase", "P2", "--goal", "indirme açılır (durak: kontrol — gerçek dosya)")
        r.commit("plan")
        res = r.nightshift("plan", "approve", "P2", "--scope", "--why", "bütün planı onaylıyorum", ok=False)
        self.assertIn("P2 durak fazı (durak: kontrol — gerçek dosya): önceden onaylanmaz (P1 bitip arşivlenince", res.stderr)
        self.assertIn("nightshift plan phase P2 --goal", res.stderr)
        self.assertNotIn("approved:", (r.root / ".claude/plan/P2.yaml").read_text())
        r.out("plan", "phase", "P2", "--goal", "indirme açılır")                    # kullanıcı adıyla önceden onayladı: etiket silinir
        r.commit("durak kalktı")
        self.plan_ready(r, "P2", "downloads")
        self.assertIn("P2 kapsamı onaylandı", r.out("plan", "approve", "P2", "--scope", "--why", "P2'yi de onaylıyorum"))

    def test_dropped_scope_is_said_before_preparing_the_phase(self):
        r = self.scoped_repo()
        r.commit("plan")
        self.plan_ready(r, "P1", "library")
        r.out("plan", "approve", "P1", "--scope", "--why", "evet")
        req = r.root / "arch/requirements.yaml"
        req.write_text(req.read_text().replace("kitaplığı görür", "kitaplığı süzer"))
        out = r.out("next")
        self.assertIn("kapsam onayından", out)
        self.assertIn("P1: kapsam onayı düştü", r.out("plan", "check", "P1"))
        self.assertIn("P1 kapsam onayı düştü (fazın FR satırları ya da kullandığı varlıklar değişti): nightshift plan approve P1 --scope",
                      r.out("digest"))                                                 # sabah raporu kullanıcıdan ister

    def test_phase_approval_needs_committed_requirements(self):
        r = self.scoped_repo()                                                          # requirements/data commit'lenmemiş
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api", "--flow", "library.library.browse", "--after", "P1-F01")
        self.assertIn("önce commit'le, sonra onayla", r.out("plan"))
        self.assertIn("commit'lenmemiş; önce commit'le, sonra onayla",
                      r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False).stderr)   # görev onayı da kapsam onayı gibi
        r.commit("plan")
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_preview_shows_the_phase_plan_before_approval(self):
        r = self.scoped_repo()
        r.commit("plan")
        out = r.out("plan", "preview", "P1", "--depth", "hepsi")
        for want in ("iş", "FR-0001 user: kitaplığı görür", "akışlar", "library.library.browse",
                     "GET /v1/library", "görev yok", "veri", "media:", "modüller", "durak", "onay: durur"):
            self.assertIn(want, out)
        self.plan_ready(r, "P1", "library")
        out = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("features/library", out)
        self.assertIn("infra/store", out)
        self.assertIn("interface/api", out)
        self.assertIn("onay: hazır", out)
        self.assertNotIn("approved:", (r.root / ".claude/plan/P1.yaml").read_text())   # önizleme kayıt yazmaz
        self.assertIn("faz yok: P9", r.nightshift("plan", "preview", "P9", ok=False).stderr)

    def test_review_depth_changes_what_preview_shows(self):
        r = self.scoped_repo()
        r.commit("plan")
        self.plan_ready(r, "P1", "library")
        self.assertIn("inceleme: önemli", r.out("plan", "review"))
        shown = r.out("plan", "preview", "P1")
        self.assertIn("inceleme: önemli", shown)
        self.assertNotIn("\niş\n", shown)
        self.assertNotIn("modüller", shown)
        self.assertIn("durak", shown)
        r.out("plan", "review", "akış")
        flows = r.out("plan", "preview", "P1")
        self.assertIn("library.library.browse", flows)
        self.assertNotIn("modüller", flows)
        self.assertNotIn("\nkararlar\n", flows)
        r.out("plan", "review", "doğrudan")
        direct = r.out("plan", "preview", "P1")
        self.assertIn("onay: hazır", direct)
        self.assertNotIn("library.library.browse", direct)
        self.assertNotIn("approved:", (r.root / ".claude/plan/P1.yaml").read_text())   # doğrudan onay yazmaz
        self.assertIn("invalid choice", r.nightshift("plan", "preview", "P1", "--depth", "yok", ok=False).stderr)
        self.assertIn("invalid choice", r.nightshift("plan", "review", "yok", ok=False).stderr)
        over = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("modüller", over)
        self.assertIn("review: doğrudan", (r.root / ".claude/plan/index.yaml").read_text())   # --depth kaydı değiştirmez
        r.out("plan", "review", "hepsi")
        full = r.out("plan", "preview", "P1")
        self.assertIn("modüller", full)
        self.assertIn("review: hepsi", (r.root / ".claude/plan/index.yaml").read_text())
        r.out("plan", "mode", "faz")
        self.assertIn("review: hepsi", (r.root / ".claude/plan/index.yaml").read_text())   # durma biçimi derinliği silmez

    def test_phase_approval_refuses_until_the_plan_is_written(self):
        r = self.scoped_repo()
        r.commit("plan")
        res = r.nightshift("plan", "approve", "P1", "--scope", "--why", "evet", ok=False)
        self.assertIn("plan bitmedi", res.stderr)
        self.assertIn("görev yok", res.stderr)
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        (r.root / "arch/data.yaml").write_text("entities:\n  downloads: {feature: downloads}\n")
        r.commit("varlık yok")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("media data.yaml'da varlık değil", res.stderr)
        (r.root / "arch/data.yaml").write_text("entities:\n  media: {feature: library}\n  downloads: {feature: downloads}\n")
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("  satisfies: [FR-0001]\n", "", 1))
        r.commit("akış yok")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("FR-0001 hiçbir akışın satisfies'ında yok", res.stderr)
        flows.write_text(flows.read_text().replace("browse:\n", "browse:\n  satisfies: [FR-0001]\n", 1))
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api", "--flow", "library.library.browse", "--after", "P1-F01")
        r.commit("plan tamam")
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_phase_approval_refuses_missing_decision_and_worker(self):
        r = self.scoped_repo()
        req = r.root / "arch/requirements.yaml"
        req.write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n"
            "  - {id: FR-0002, feature: downloads, actor: user, does: \"indirir\", writes: [downloads], phase: P1}\n")
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        flows.write_text(flows.read_text().replace("run:\n", "run:\n  satisfies: [FR-0002]\n", 1))
        r.commit("plan")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads",
              "--flow", "downloads.downloads.request", "--flow", "downloads.downloads.run")
        (r.root / "arch/data.yaml").write_text("entities:\n  media: {feature: library}\n  downloads: {feature: downloads}\n")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("karar yok", preview)
        self.assertIn("worker: downloads.downloads.run yüzey görevi yok", preview)
        self.assertIn("interface/api: library.library.browse yüzey görevi yok", preview)
        self.assertIn("onay: durur", preview)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("plan bitmedi", res.stderr)
        self.assertIn("karar yok", res.stderr)
        self.assertIn("worker: downloads.downloads.run yüzey görevi yok", res.stderr)
        self.assertIn("interface/api: library.library.browse yüzey görevi yok", res.stderr)
        r.out("plan", "edit", "P1-F02", "--decision", "serviste: birden çok kontrol")
        r.out("plan", "add", "P1", "--title", "Yüzey worker", "--touch", "worker",
              "--flow", "downloads.downloads.run", "--after", "P1-F02")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api",
              "--flow", "library.library.browse", "--flow", "downloads.downloads.request", "--after", "P1-F01", "--after", "P1-F02")
        r.commit("karar ve worker")
        self.assertIn("onay: hazır", r.out("plan", "preview", "P1"))
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_phase_approval_refuses_missing_inventory_and_unknown_entry(self):
        r = self.scoped_repo()
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("entry: GET /v1/library\n", "entry: GET /admin/library\n", 1))
        r.commit("admin giriş")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("yüzey envanterde yok: interface/admin", preview)
        self.assertIn("onay: durur", preview)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("yüzey envanterde yok: interface/admin", res.stderr)
        man = r.root / "arch/architecture.yaml"
        man.write_text(man.read_text().replace("interface: [http, api]", "interface: [http, api, admin]"))
        r.out("plan", "add", "P1", "--kind", "arch", "--title", "Admin yüzeyi", "--touch", "interface/admin")
        r.out("plan", "add", "P1", "--title", "Yüzey admin", "--touch", "interface/admin",
              "--flow", "library.library.browse", "--after", "P1-F01")
        r.commit("admin envanter")
        self.assertIn("onay: hazır", r.out("plan", "preview", "P1"))
        r.out("plan", "approve", "P1", "--why", "evet")
        r = self.scoped_repo()
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("entry: GET /v1/library\n", "entry: mqtt browse\n", 1))
        r.commit("tanınmayan giriş")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("giriş tanınmadı: library.library.browse mqtt browse", preview)
        self.assertIn("onay: durur", preview)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("giriş tanınmadı: library.library.browse mqtt browse", res.stderr)

    def test_frless_preview_ready_without_surface_task(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--exit", "library.library.browse", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertNotIn("yüzey görevi yok", preview)
        self.assertIn("onay: hazır", preview)
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_frless_phase_approval_refuses_missing_decision(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İstek", "--activate")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.request")
        r.commit("görev")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("plan bitmedi", res.stderr)
        self.assertIn("karar yok", res.stderr)
        r.out("plan", "edit", "P1-F01", "--decision", "serviste: birden çok kontrol")
        r.commit("karar")
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_lib_tree_is_previewed_and_required_before_approval(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Plan", "--activate")
        r.out("plan", "add", "P1", "--title", "Medya planı", "--touch", "lib/media_plan")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("lib/media_plan", preview)
        self.assertIn("pure", preview)
        self.assertIn("plan.py", preview)
        self.assertIn("onay: hazır", preview)
        r.out("plan", "approve", "P1", "--why", "evet")
        (r.root / "arch/libs.yaml").unlink()
        r.commit("ağaç yok")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("lib/media_plan: ağaç yok", preview)
        self.assertIn("onay: durur", preview)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("ağaç yok", res.stderr)
        (r.root / "arch/libs.yaml").write_text(
            "libs:\n  media_plan:\n    kind: pure\n    purpose: \"Adresi plana çevir\"\n"
            "    files: [plan.py, plan_cap.py]\n")
        r.commit("bölünmüş kavram")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("aynı kavram", preview)
        self.assertIn("onay: durur", preview)
        (r.root / "arch/libs.yaml").write_text(
            "libs:\n  media_plan:\n    kind: engine\n    purpose: \"Adresi plana çevir\"\n"
            "    stages: [quote]\n"
            "    files: [engine.py, ports.py, config.py, types.py, testing.py, quote/base/deep.py]\n")
        r.commit("derin klasör")
        self.assertIn("derin klasör", r.out("plan", "preview", "P1", "--depth", "hepsi"))

    def test_two_checked_flows_need_the_decision_in_lib(self):
        r = Repo()
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: downloads, actor: user, does: \"indirir\", writes: [downloads], phase: P1}\n"
            "  - {id: FR-0002, feature: downloads, actor: user, does: \"iptal eder\", writes: [downloads], phase: P1}\n")
        (r.root / "arch/flows/downloads/downloads.yaml").write_text(
            "request:\n  satisfies: [FR-0001]\n  entry: POST /v1/downloads\n  service: DownloadsService.request\n"
            "  steps:\n    - {check: \"url\", raises: \"bad\"}\n"
            "  outcomes:\n    ok: {returns: None, test: test_ok}\n"
            "cancel:\n  satisfies: [FR-0002]\n  entry: POST /v1/downloads/{id}/cancel\n  service: DownloadsService.cancel\n"
            "  steps:\n    - {check: \"row\", raises: \"missing\"}\n"
            "  outcomes:\n    ok: {returns: None, test: test_cancel}\n")
        r.commit("iki akış")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İndirme", "--activate")
        r.out("plan", "slice", "P1", "downloads")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api",
              "--flow", "downloads.downloads.request", "--flow", "downloads.downloads.cancel", "--after", "P1-F01")
        (r.root / "arch/data.yaml").write_text("entities:\n  downloads: {feature: downloads}\n")
        r.commit("görev")
        preview = r.out("plan", "preview", "P1", "--depth", "hepsi")
        self.assertIn("karar lib'de olmalı", preview)
        self.assertIn("onay: durur", preview)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("karar lib'de olmalı", res.stderr)

    def test_scope_exemption_needs_every_touched_approval_area_and_a_clean_plan(self):
        two = RISKY.replace("risk:\n  C0:", "  plans:\n    paths: [\"src/app/lib/media_plan/**\"]\n    rules: .claude/rules/backend.md\n"
                            "    risk: C3\n    test: [\"true\"]\nrisk:\n  C0:", 1)
        r = self.scoped_repo(two)
        r.commit("plan")
        self.plan_ready(r, "P1", "library")
        r.out("plan", "approve", "P1", "--scope", "--class", "store", "--why", "evet, yalnız depo")
        out = r.out("plan", "add", "P1", "--title", "İki alan", "--touch", "features/library", "--touch", "infra/store",
                    "--touch", "lib/media_plan", "--flow", "library.library.browse")
        both = re.search(r"P1-\w+", out).group(0)
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertIn(f"{both}: kapsam dışı: onay isteyen alan plans kapsam onayında onaylanmadı", check)   # store onaylı, plans değil
        own = r.root / ".claude" / "ownership.yaml"                                      # akış klasörü C3 arch alanında olsa da
        own.write_text(own.read_text().replace("risk:\n  C0:", "  arch:\n    paths: [\"arch/flows/**\"]\n    rules: .claude/rules/backend.md\n"
                                               "    risk: C3\nrisk:\n  C0:", 1))
        out = r.out("plan", "add", "P1", "--title", "Depo ve akış", "--touch", "features/library", "--touch", "infra/store",
                    "--flow", "library.library.browse")
        flowed = re.search(r"P1-\w+", out).group(0)
        lines = r.out("plan", "approve", "P1", "--scope", "--preview").splitlines()
        noted = [ln for ln in lines if "özellik görevinin akış dosyası bunu istemez" in ln]
        self.assertEqual(len(noted), 1, lines)                                          # yalnız akış klasörünü kapsayan alan
        self.assertIn("alan arch (C3; arch/flows/**)", noted[0])
        check = r.nightshift("plan", "check", "P1", ok=False).stdout
        self.assertNotIn(f"{flowed}: kapsam dışı", check)                               # yalnız store onayı yeter (--class arch gerekmez)
        self.assertIn(f"{both}: kapsam dışı: onay isteyen alan plans", check)
        req = r.root / "arch/requirements.yaml"                                        # başka fazın FR'si değişince P1 kapsamı kalır
        req.write_text(req.read_text().replace("indirme ister", "indirmeyi sıraya koyar"))
        self.assertNotIn("kapsam onayından", r.nightshift("plan", "check", "P1", ok=False).stdout)
        (r.root / "arch/data.yaml").write_text("entities:\n  media: {feature: library, fields: {title: {type: text}}}\n  downloads: {feature: downloads}\n")   # fazın okuduğu varlık (commit'siz de) düşürür
        self.assertIn("kapsam onayından", r.nightshift("plan", "check", "P1", ok=False).stdout)

    def test_widening_an_approved_risky_task_needs_the_human_again(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        out = r.out("plan", "edit", "P1-I01", "--touch", "features/downloads")   # aynı sınıf, daha geniş kapsam
        self.assertIn("onaylı kapsam genişledi", out)
        self.assertIn("nightshift approve W-0001", out)
        r.out("rescope", "W-0001")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_human_rejection_wins_over_plan_approval(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        r.out("reject", "W-0001", "--why", "böyle değil")
        r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok (son olay ret)", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_unapproved_phase_cannot_be_approved_with_plan_errors(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x")
        self.assertIn("görev yok", r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Yok", "--touch", "infra/ghost")
        self.assertIn("plan hataları", r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False).stderr)
        r.out("plan", "add", "P1", "--kind", "arch", "--title", "Hayalet paketi aç", "--touch", "infra/ghost")
        self.assertIn("proposed", r.out("plan", "tasks", "P1"))
        out = r.out("plan", "approve", "P1", "--why", "evet")              # arch görevi paketi açar; faz onayı öneriyi de onaylar
        self.assertIn("mimari görev", out)
        self.assertNotIn("proposed", r.out("plan", "tasks", "P1"))

    def test_close_merges_locally_and_advance_moves_to_next_approved_phase(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "phase", "P2", "--title", "Çekici")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P1", "--why", "evet")
        self.assertIn("sürüyor", r.nightshift("plan", "advance", ok=False).stderr)
        r.out("take", "P1-I01")
        tip = change(r, "W-0001", "src/app/infra/store/client.py")
        self.assertIn("yerelde birleşti: nightshift/W-0001 → main", r.out("close", "W-0001", "--merge"))
        self.assertEqual(r.git("merge-base", "--is-ancestor", tip, "main"), "")
        self.assertIn("[W-0001]", r.git("log", "-1", "--format=%s", "main"))
        self.assertIn("faz geçişi: nightshift plan advance", r.out("next"))
        res = r.nightshift("plan", "advance", ok=False)                              # P2 onaylı değil: plan kullanıcının kararı
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 onaylı değil", res.stderr)
        self.assertIn("(1 görev, archive/P1.yaml)", r.out("plan"))             # biten faz yine de arşivlendi
        digest = r.out("digest")
        self.assertIn("P2 planı: gözden geçir ve onayla", digest)
        # fazda ilk kez görünen paketin onaysız kartı: sınırıyla sabah raporunda (faz kapanışını tutmadı)
        self.assertIn("infra/store kartı: Belge deposu", digest)
        self.assertIn("işlemler: ", digest)
        self.assertIn("kullanan: features/downloads, features/library; uygunsa nightshift layout review infra/store", digest)
        self.assertIn("### Onay bekleyen paket kartı", (r.root / ".claude/plan/archive/P1.summary.md").read_text())
        card = r.root / "arch/packages/infra.store.yaml"
        good = card.read_text()
        card.write_text("- bozuk\n")
        self.assertIn("infra/store kartı: -", r.out("digest"))                     # bozuk kart raporu düşürmez
        card.write_text(good)
        r.out("layout", "review", "infra/store")
        self.assertNotIn("infra/store kartı", r.out("digest"))                     # onaylanınca düşer
        r.out("layout", "review", "infra/fetcher")                                  # P2'nin paketi kapanmadan onaylı
        r.out("plan", "approve", "P2", "--why", "evet")
        r.out("plan", "assume", "P1", "Önce indirme", "--on", "P1-I01")
        r.out("plan", "mode", "faz")
        res = r.nightshift("plan", "advance", ok=False)                              # her fazda dur: etkinleşir ama döngü durur
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 active", res.stdout)
        self.assertIn("durma biçimi faz: dur", res.stdout)
        self.assertIn("  P1 1. Önce indirme → P1-I01", r.out("digest"))             # arşivlenen fazın açık kararı raporda kalır
        self.assertEqual(ready(r), ["P2-I01"])
        r.out("take", "P2-I01")
        self.assertEqual(r.git("merge-base", "--is-ancestor", tip, "HEAD", cwd=r.wt("W-0002")), "")   # yeni iş birleşmiş koddan başlar
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.out("close", "W-0002", "--merge")
        self.assertIn("plan bitti", r.out("plan", "advance"))
        self.assertNotIn("Onay bekleyen paket kartı", (r.root / ".claude/plan/archive/P2.summary.md").read_text())   # onaylı kart listelenmez

    def test_tier_gate_runs_all_tests_once_on_main_before_the_upper_tier(self):
        r = Repo()
        stub_tests(r, output="FAILED tests/unit/x.py::test_a\n", code=1)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("next", "--json")                      # alt katman birleşti: bütün takım ana dalda bir kez
        self.assertIn("katman kapısı (P1 katman 2): ana dalda bütün testler", res.stderr)   # çıktı stderr'de: JSON bozulmaz
        self.assertIn("katman kapısı: ana dalda testler kalıyor", json.loads(res.stdout)["waiting"][0]["why"][0])
        self.assertIn("FAILED tests/unit/x.py::test_a", r.out("next"))  # neden kayıtta
        self.assertNotIn("katman kapısı (", r.nightshift("next").stderr)   # aynı commit'te yeniden koşmaz
        self.assertIn("testler kalıyor", r.nightshift("take", "P1-F01", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Düzelt", "--touch", "features/library", "--kind", "fix")
        self.assertIn("P1-F02", ready(r))                         # üst katmandaki düzeltme kapıdan muaf
        (r.root / "tests/stub.py").write_text("print('ok   tests/unit/x.py::test_a')\n")   # düzeltme ana dala girdi
        r.commit("düzeltme")
        self.assertIn("katman kapısı geçti", r.nightshift("next").stderr)
        self.assertIn("P1-F01", ready(r))
        self.assertIn("ok: true", (r.root / ".claude/plan/P1.yaml").read_text())

    def test_advance_merges_unmerged_branches_and_stops_on_conflict(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # --merge olmadan kapandı
        client = r.root / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n# ana dalda çakışan satır\n")
        r.commit("çakışma")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 5)
        self.assertIn("P1-I01 W-0001", res.stderr)
        self.assertFalse((r.root / ".git" / "MERGE_HEAD").exists())           # yarım birleştirme bırakılmaz
        self.assertIn("P1   done", r.out("plan"))                                 # arşivlenmedi
        self.assertIn("BİRLEŞMEDİ", r.out("digest"))

    def test_check_refuses_uncommitted_uv_lock(self):
        """`uv run` kapısı izlenmeyen kilidi her worktree'de yazar: onaydan önce hata olarak görünür."""
        r = Repo()
        stub_tests(r, run="DATABASE_URL=x uv run --project backend pytest -q {ids}")   # başta ortam ayarı olabilir
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        (r.root / "backend").mkdir()
        (r.root / "backend/uv.lock").write_text("version = 1\n")
        r.git("add", "backend/uv.lock")                                           # yalnız index'te: worktree'de yine olmaz
        res = r.nightshift("plan", "check", ok=False)
        out = res.stdout + res.stderr
        self.assertIn("kilit dosyası commit'te yok: backend/uv.lock", out)
        self.assertIn("uv lock --project backend", out)
        r.commit("kilit")
        self.assertNotIn("kilit dosyası", r.out("plan", "check"))

    def test_advance_runs_the_suite_and_refuses_unaccepted_skips(self):
        r = Repo()
        stub_tests(r, "SKIPPED [2] tests/integration/test_db.py:12: DATABASE_URL yok\n1 passed, 2 skipped in 0.1s\n",
                   run="NIGHTSHIFT_X=a?b python3 tests/stub.py {ids} && true")       # tests.run kabuk sözdizimi taşır
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("2 atlanan test", res.stderr)
        self.assertIn("tests/integration/test_db.py: DATABASE_URL yok", res.stderr)
        self.assertNotIn("-rs", res.stdout)                                       # pytest değil: -rs eklenmez
        self.assertIn("P1   done", r.out("plan"))                                 # arşivlenmedi
        res = r.nightshift("archive", ok=False)                                   # archive aynı kapıdan geçer
        self.assertEqual(res.returncode, 3)
        self.assertIn("2 atlanan test", res.stderr)
        self.assertIn("P1   done", r.out("plan"))
        r.out("plan", "accept-skip", "P1", "tests/integration/test_db.py: DATABASE_URL yok", "--why", "veritabanı sonraki fazda")
        self.assertIn("accepted_skips", (r.root / ".claude/plan/P1.yaml").read_text())
        svc = r.root / "deploy/scripts/dev/start-services.sh"
        svc.parent.mkdir(parents=True)
        svc.write_text("#!/bin/sh\n")
        out = r.out("plan", "advance")
        self.assertIn("ortam kapısı tanımlı değil", out)                         # servis betiği var, tests.env yok: uyarı, tutmaz
        self.assertIn("2 atlanan, hepsi kabul edildi", out)
        self.assertIn("plan bitti", out)

    def test_backlog_merges_repeats_and_phase_exit_waits_for_triage(self):
        """Aynı paket ve konu tek madde; güvenlik maddesi kararsızken faz arşivlenmez, kalite maddesi yalnız gösterilir."""
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")
        leak = ("flag", "infra/db", "SQL parametreleri kayda yazılıyor", "--backlog", "--topic", "sql-params-in-logs", "--severity", "security")
        self.assertIn("birikime yazıldı: B1", r.out(leak[0], "W-0001", *leak[1:]))
        self.assertIn("birikimde zaten vardı: B1 (2 iş", r.out(leak[0], "W-0002", *leak[1:]))
        self.assertIn("B1 (2 iş", r.out(leak[0], "W-0002", *leak[1:]))           # aynı işin tekrarı sayılmaz
        r.out("flag", "W-0002", "lib/text", "kısaltma ortak olabilir", "--backlog", "--topic", "abbrev", "--severity", "quality")
        listing = r.out("plan", "backlog")
        self.assertLess(listing.index("B1"), listing.index("B2"))                 # önem sırası
        self.assertIn("2 iş (W-0001, W-0002)", listing)
        self.assertIn("B1", r.out("digest"))
        self.assertIn("birikim B1 (security)", r.out("digest"))                  # senden beklenen
        for w, f in (("W-0001", "src/app/infra/store/client.py"), ("W-0002", "src/app/infra/fetcher/client.py")):
            change(r, w, f)
            r.out("close", w, "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("karar bekliyor; faz arşivlenmedi", res.stderr)
        self.assertIn("B2", res.stdout)                                           # kalite maddesi gösterilir, tutmaz
        self.assertEqual(r.nightshift("archive", ok=False).returncode, 3)         # archive aynı kapıdan geçer
        self.assertIn("envanterde", r.nightshift("plan", "triage", "B1", "plan", "--why", "x", ok=False).stderr)   # infra/db yok: yeni paket bakım görevi olmaz
        r.out("plan", "triage", "B1", "defer", "--why", "sonraki fazda ayrı rol")
        r.out("plan", "triage", "B2", "drop", "--why", "gerek yok")
        r.out("plan", "phase", "P2", "--title", "Rol")
        r.out("plan", "add", "P2", "--title", "Göç rolü", "--touch", "infra/store")
        r.out("plan", "approve", "P2", "--why", "evet")
        self.assertIn("P2 active", r.out("plan", "advance"))
        self.assertIn("deferred (P1 sonrasına)", r.out("plan", "backlog"))
        self.assertIn("birikim B1 (security)", r.out("digest"))                  # P2 kapanışını tutacak: yeniden sorulur
        self.assertNotEqual(r.nightshift("plan", "triage", "B1", "plan", "--task", "P1-I01", "--why", "x", ok=False).returncode, 0)   # bitmiş görev
        r.out("plan", "triage", "B1", "plan", "--task", "P2-I01", "--why", "P2'de")
        self.assertNotIn("B1", r.out("plan", "backlog"))
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2-I02", "--why", "evet")
        r.out("plan", "drop", "P2-I01", "--why", "vazgeçildi")
        self.assertIn("görev düştü", r.out("plan", "backlog"))                    # görevi düşen madde yeniden karar bekler
        r.out("plan", "triage", "B1", "drop", "--why", "kabul edilen risk")
        r.out("take", "P2-I02")
        self.assertIn("yeniden açıldı", r.out("flag", "W-0003", "lib/text/", "kısaltma", "--backlog", "--topic", "abbrev", "--severity", "data"))
        self.assertIn("data     lib/text  abbrev  2 iş (W-0002, W-0003)  open — kısaltma", r.out("plan", "backlog"))   # önem yükseldi, yeniden açıldı

    def test_maintenance_lane_runs_outside_phases(self):
        """issue #9: bakım şeridi (M) faz dışı küçük düzeltme taşır; görev tek tek onaylanır, faz geçişini tutmaz,
        next onu faz görevlerinden sonra gösterir; triyajın plan kararı --task'sız şeritte görev açar."""
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        self.assertNotEqual(r.nightshift("plan", "phase", "M", "--title", "x", ok=False).returncode, 0)
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("M-I01", r.out("plan", "add", "M", "--kind", "fix", "--title", "Kayıt düzeltmesi", "--touch", "infra/fetcher"))
        self.assertIn("M-I01    proposed", r.out("plan", "tasks"))
        self.assertNotIn("M-I01", ready(r))                                          # onaysız başlamaz
        self.assertNotEqual(r.nightshift("plan", "approve", "M", "--why", "x", ok=False).returncode, 0)
        self.assertIn("envanterde yok", r.nightshift("plan", "add", "M", "--title", "x", "--touch", "infra/brandnew", ok=False).stderr)
        self.assertIn("şeridine girmez", r.nightshift("plan", "add", "M", "--kind", "arch", "--title", "x", "--touch", "infra/store", ok=False).stderr)
        r.out("plan", "approve", "M-I01", "--why", "evet")
        self.assertEqual(ready(r), ["M-I01", "P1-I01"])
        nxt = r.out("next")
        self.assertLess(nxt.index("P1-I01"), nxt.index("M-I01"))                     # faz görevi önce
        self.assertIn("M    şerit    Bakım şeridi: 1 açık", r.out("plan"))
        self.assertNotEqual(r.nightshift("plan", "edit", "M-I01", "--touch", "infra/brandnew", ok=False).returncode, 0)
        self.assertNotIn("brandnew", (r.root / ".claude/plan/M.yaml").read_text())     # reddedilen genişleme yazılmaz
        r.out("take", "P1-I01")
        r.out("take", "M-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        self.assertIn("P1   done", r.out("plan"))                                        # açık şerit görevi fazı tutmaz
        self.assertIn("faz geçişi", r.out("next"))                                    # sürüyor olsa da geçişi gizlemez
        r.out("plan", "phase", "P2", "--title", "Sonraki")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2", "--why", "evet")
        self.assertIn("P2 active", r.out("plan", "advance"))
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.out("close", "W-0002", "--merge")
        self.assertIn("M    şerit    Bakım şeridi: 0 açık, 1 bitmiş", r.out("plan"))
        r.out("flag", "W-0002", "infra/objects", "nesne adı doğrulanmıyor", "--backlog", "--topic", "object-name", "--severity", "quality")
        out = r.out("plan", "triage", "B1", "plan", "--why", "bakımda düzelt")
        self.assertIn("M-I02", out)
        self.assertNotIn("M-I03", r.out("plan", "triage", "B1", "plan", "--why", "yine"))   # aynı karar görevi yinelemez
        self.assertIn("M-I02    todo     fix", r.out("plan", "tasks"))                 # triyaj kullanıcının kararı: onaylı açılır
        self.assertIn("planned → M-I02", r.out("plan", "backlog", "--all"))
        r.out("archive")
        self.assertIn("M-I02", r.out("plan"))                                         # şerit arşivlenmez

    def test_env_gate_required_before_approval_unless_planned_or_exempt(self):
        """Veritabanı paketi olan projede ortam kapısı da onu yazacak görev de yoksa plan onaylanmaz; görev ya da
        kullanıcının ortamsız çalışma kararı (varsayım değil) hatayı kaldırır."""
        r = Repo()
        stub_tests(r)
        db = r.root / "src/app/infra/database"
        db.mkdir(parents=True)
        (db / "__init__.py").write_text("")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        res = r.nightshift("plan", "check", "P1", ok=False)
        self.assertIn("HATA   ortam kapısı tanımlı değil", res.stdout)
        self.assertIn("nightshift plan check --env", res.stdout)                   # çare: yaz ve dene, görev ekle ya da karar
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertIn("ortam kapısı tanımlı değil", res.stderr)
        r.out("plan", "add", "P1", "--title", "Faz çıkışı ortam kapısı (tests.env)", "--touch", "infra/store")   # gerçekte side/deploy
        out = r.out("plan", "check", "P1")
        self.assertIn("uyarı  ortam kapısı tanımlı değil", out)
        self.assertIn("P1-I02 yazınca kalkar", out)
        r.out("plan", "drop", "P1-I02", "--why", "deneme")
        r.out("plan", "phase", "P2", "--title", "Sonra")
        r.out("plan", "add", "P2", "--title", "Faz çıkışı ortam kapısı (tests.env)", "--touch", "infra/store")
        self.assertIn("HATA   ortam kapısı", r.nightshift("plan", "check", "P1", ok=False).stdout)   # sonraki fazın görevi P1'i kapatmaz
        r.out("plan", "add", "M", "--title", "Faz çıkışı ortam kapısı (tests.env)", "--touch", "infra/store")
        self.assertIn("HATA   ortam kapısı", r.nightshift("plan", "check", "P1", ok=False).stdout)   # onaysız şerit görevi de
        dec = r.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n  - {subject: test-env:none, choice: ortamsız, id: D-0001, assumption: true}\n")
        self.assertIn("HATA   ortam kapısı", r.nightshift("plan", "check", "P1", ok=False).stdout)   # varsayım muaf tutmaz
        for status in ("open", "superseded"):                                     # açık soru ya da yerine geçen karar da
            dec.write_text(f"decisions:\n  - {{subject: test-env:none, choice: ortamsız, id: D-0001, status: {status}}}\n")
            self.assertIn("HATA   ortam kapısı", r.nightshift("plan", "check", "P1", ok=False).stdout)
        dec.write_text("decisions:\n  - {subject: test-env:none, choice: ortamsız, id: D-0001, why: kullanıcı yerel veritabanı istemedi}\n")
        self.assertNotIn("ortam kapısı", r.out("plan", "check", "P1"))
        r.out("plan", "approve", "P1", "--why", "evet")

    def test_advance_stops_when_next_phase_lacks_env_gate(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "phase", "P2", "--title", "Kitaplık")
        r.out("plan", "add", "P2", "--title", "Kitaplık", "--touch", "features/library")
        r.out("plan", "approve", "P2", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        db = r.root / "src/app/infra/database"                                     # onaydan sonra yazılan veritabanı paketi
        db.mkdir(parents=True)
        (db / "__init__.py").write_text("")
        r.commit("veritabanı")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 plan hataları var; etkinleşmedi", res.stderr)
        self.assertIn("ortam kapısı tanımlı değil", res.stderr)
        self.assertIn("P2   planned", r.out("plan"))

    def test_check_env_tries_the_gate_once(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        res = r.nightshift("plan", "check", "--env", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("tests.env tanımlı değil", res.stderr)
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(re.sub(r"(?m)^(  run: .*)$", lambda m: m.group(1) + "\n  env: {up: 'touch env_up', run: 'python3 tests/stub.py {ids}', down: 'touch env_down'}",
                               arch.read_text(), count=1))
        out = r.out("plan", "check", "--env")
        self.assertIn("ortam kapısı çalışıyor", out)
        self.assertTrue((r.root / "env_up").exists() and (r.root / "env_down").exists())
        arch.write_text(arch.read_text().replace("up: 'touch env_up'", "up: 'echo bağlantı reddedildi; exit 1'"))
        res = r.nightshift("plan", "check", "--env", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("ortam kapısı (up) başarısız", res.stderr)
        self.assertIn("bağlantı reddedildi", res.stderr)
        arch.write_text(arch.read_text().replace("up: 'echo bağlantı reddedildi; exit 1'", "up: 'true'"))
        stub_tests(r, output="FAIL tests/unit/x.py::test_a\n", code=1, run="python3 tests/stub.py {ids}")
        res = r.nightshift("plan", "check", "--env", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("ortam kalktı; testler kalıyor", res.stdout)

    def test_tier_gate_records_env_failure_and_waits_before_retrying(self):
        """Ortam kalkmazsa katman kapısı nedeni kaydeder; aynı commit'te 10 dakika yeniden denemez, yeni commit hemen dener."""
        r = Repo()
        stub_tests(r)
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(re.sub(r"(?m)^(  run: .*)$", lambda m: m.group(1) + "\n  env: {up: 'echo docker yok; exit 1', run: 'python3 tests/stub.py {ids}'}",
                               arch.read_text(), count=1))
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("next", "--json")
        self.assertIn("ortam kapısı (up) başarısız", res.stderr)
        why = json.loads(res.stdout)["waiting"][0]["why"][0]
        self.assertIn("katman kapısı koşulamadı (ortam kapısı (up) başarısız", why)
        self.assertIn("sonraki deneme 10 dk sonra", why)
        res = r.nightshift("next")
        self.assertNotIn("katman kapısı (", res.stderr)                              # aynı commit'te beklemede: koşmaz
        self.assertIn("koşulamadı", r.nightshift("take", "P1-F01", ok=False).stderr)
        self.assertIn("docker yok", why)                                            # asıl hata satırı kayıtta
        ph = r.root / ".claude/plan/P1.yaml"
        ph.write_text(re.sub(r"at: \d+", "at: 1", ph.read_text()))                 # 10 dakika doldu: aynı commit'te yeniden dener
        self.assertIn("katman kapısı (", r.nightshift("next").stderr)
        arch.write_text(arch.read_text().replace("up: 'echo docker yok; exit 1'", "up: 'true'"))
        r.commit("ortam düzeltildi")
        self.assertIn("katman kapısı geçti", r.nightshift("next").stderr)          # yeni commit: hemen yeniden dener
        self.assertIn("P1-F01", ready(r))

    def test_environment_gate_brings_the_system_up_and_always_down(self):
        """tests.env: faz çıkışında servisler kalkar, göçler koşar, testler o ortama karşı koşar, ortam her durumda kapanır."""
        r = Repo()
        stub_tests(r)
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(re.sub(r"(?m)^(  run: .*)$", lambda m: m.group(1) + "\n  env: {up: 'touch env_up; sleep 2 & echo kalktı # servis', migrate: 'python3 tests/mig.py', "
                               "run: 'GATE_DB=up python3 tests/stub.py {ids}', down: 'touch env_down'}",
                               arch.read_text(), count=1))
        (r.root / "tests/mig.py").write_text("import sys, os; print('downgrade -1 kırıldı'); sys.exit(0 if os.path.exists('mig_ok') else 1)\n")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("ortam kapısı (migrate) başarısız", res.stderr)
        self.assertIn("downgrade -1 kırıldı", res.stderr)
        self.assertTrue((r.root / "env_up").exists() and (r.root / "env_down").exists())   # hata olsa da kapandı
        self.assertIn("P1   done", r.out("plan"))                                               # arşivlenmedi
        (r.root / "env_down").unlink()
        (r.root / "mig_ok").write_text("")
        out = r.out("plan", "advance")
        self.assertIn("ortam kapısı (up): touch env_up", out)                    # arka plandaki süreç kapıyı tutmaz
        self.assertIn("faz çıkış testleri: GATE_DB=up", out)                     # testler kapının adresleriyle koşar
        self.assertIn("faz çıkış testleri geçti", out)
        self.assertTrue((r.root / "env_down").exists())
        arch.write_text(arch.read_text().replace("up: 'touch env_up; sleep 2 & echo kalktı # servis', ", ""))
        self.assertIn("tests.env", r.nightshift("layout", "check", ok=False).stderr + r.nightshift("layout", "check", ok=False).stdout)   # up zorunlu

    def test_advance_refuses_when_the_suite_fails(self):
        r = Repo()
        stub_tests(r, "FAIL tests/unit/x.py::test_a\n", code=1)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("testler kalıyor", res.stderr)
        self.assertIn("FAIL tests/unit/x.py::test_a", res.stderr)

    def test_card_quotes_linked_decisions(self):
        """issue #8: görev kartı işe bağlı kararları kayıttan alıntılar."""
        r = Repo()
        (r.root / "arch/decisions.yaml").write_text(
            "decisions:\n"
            '  - {subject: "Liste", choice: "sayfa başına 50", why: "x", flows: ["library"]}\n'
            '  - {subject: "Depo", choice: "tek yazıcı", why: "y", packages: ["infra/store"], assumption: true}\n'
            '  - {subject: "Barındırma", choice: "tek sunucu", why: "z"}\n')
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("karar   Liste: sayfa başına 50  (arch/decisions.yaml, olduğu gibi)", card)
        self.assertNotIn("tek yazıcı", card)
        self.assertIn("karar   genel 1 karar", card)
        self.assertIn("karar   Depo: tek yazıcı  [varsayım]", r.out("plan", "show", "P1-I01"))

    def test_broken_manifest_stops_planning(self):
        """Katman ve dosyalar bildirimden gelir: okunamazsa görev katmansız açılmaz, plan check hata sayar."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(arch.read_text().replace("{ids}", "tests"))
        res = r.nightshift("plan", "add", "P1", "--title", "X", "--touch", "infra/store", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("mimari bildirimi okunamadı", res.stderr)
        self.assertIn("mimari bildirimi okunamadı", r.nightshift("plan", "check", ok=False).stdout)

    def test_phase_mutation_tries_only_changed_functions_in_approval_areas(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Plan", "--activate")
        r.out("plan", "add", "P1", "--title", "Sınır", "--touch", "lib/media_plan")
        r.out("plan", "approve", "P1", "--why", "evet")
        tree = r.root / "arch/libs.yaml"
        tree.write_text(tree.read_text().replace("files: [types.py, plan.py]", "files: [types.py, plan.py, cap.py]"))
        r.commit("ağaç")
        r.out("take", "P1-L01")
        wt = r.wt("W-0001")
        (wt / "src/app/lib/media_plan/cap.py").write_text("def capped(n: int) -> int:\n    if n < 0:\n        raise ValueError(n)\n    return n\n")
        (wt / "tests/unit/lib/media_plan/test_cap.py").write_text(
            "from app.lib.media_plan.cap import capped\n\n\ndef test_capped():\n    assert capped(2) == 2\n")
        self.assertEqual(r.finish("W-0001").returncode, 0)
        r.git("merge", "-q", "nightshift/W-0001")                                    # kapı birleştirmeden sonra koşar
        loader = importlib.machinery.SourceFileLoader("ns_core", str(NIGHTSHIFT))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_core", loader))
        loader.exec_module(core)
        project = core.Project(r.root)
        pl = core.plan_module().Plan(core, project)
        run = lambda: core.plan_module().phase_mutation(core, pl, project, "P1", pl.load("P1"))
        self.assertEqual(run(), [])                                                   # C0 onay istemez: mutasyon yok
        own = r.root / ".claude/ownership.yaml"
        own.write_text(own.read_text().replace("C0: {review: false, approval: false}", "C0: {review: true, approval: true}"))
        with self.assertRaises(core.Refuse) as ctx:
            run()
        text = str(ctx.exception)
        self.assertIn("yaşayan mutasyon", text)
        self.assertIn("src/app/lib/media_plan/cap.py:2  capped: `n < 0` → `n <= 0`", text)
        self.assertIn("src/app/lib/media_plan/cap.py:3  capped: `raise ValueError(n)` → `pass`", text)   # negatif sınanmıyor
        self.assertNotIn("plan.py", text)                                            # fazın değiştirmediği fonksiyon denenmez
        own.write_text(own.read_text().replace("version: 1\n", "version: 1\nmutation_limit: 0\n"))
        self.assertEqual(run(), [])                                                   # kapatılabilir

    def test_exit_command_keeps_shell_syntax_and_places_rs_after_pytest(self):
        loader = importlib.machinery.SourceFileLoader("ns_core", str(NIGHTSHIFT))
        core = importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_core", loader))
        loader.exec_module(core)
        ec = lambda run, root: PLAN.exit_command(core, run, root)
        self.assertEqual(ec("DATABASE_URL=x?y uv run pytest -q {ids} | tee out.log", "tests"),
                         "DATABASE_URL=x?y uv run pytest -rs -q tests | tee out.log")
        self.assertEqual(ec("python -m pytest -q -ra {ids}", "tests"), "python -m pytest -q -ra tests")      # -r zaten var
        self.assertEqual(ec("python3 tests/runner.py {ids} && true", "tests"), "python3 tests/runner.py tests && true")
        self.assertEqual(ec("npx vitest run {ids} --reporter=json --outputFile={report}", "src"), "npx vitest run src")
        self.assertEqual(ec("cd pytest-env && .venv/bin/pytest -q {ids}", "tests"), "cd pytest-env && .venv/bin/pytest -rs -q tests")
        self.assertEqual(ec("pytest {ids}", "tests"), "pytest -rs tests")
        self.assertEqual(ec('uv run pytest -k "not slow" {ids}', "tests"), 'uv run pytest -rs -k "not slow" tests')   # tırnak korunur

    def test_archive_says_exit_tests_did_not_run_for_unmerged_branches(self):
        """Elle yürütülen fazda birleştirme kullanıcının kararı: archive fazı arşivler ama testleri fazın kodu olmadan
        koşup "geçti" demez; birleşmiş fazda kapı işler (kabul edilmemiş atlama arşivi durdurur)."""
        r = Repo()
        stub_tests(r, "SKIPPED [1] tests/i/test_db.py:3: no db\n1 skipped\n")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # --merge olmadan
        res = r.nightshift("archive")
        self.assertIn("faz çıkış testleri koşulmadı", res.stderr)
        self.assertIn("P1-I01 W-0001", res.stderr)
        self.assertNotIn("geçti", res.stdout)
        self.assertIn("arşivlenen faz: P1", res.stdout)

    def test_archive_does_not_bypass_the_exit_gate_of_an_approved_phase(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # onaylı planda --merge unutuldu
        res = r.nightshift("archive", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("nightshift plan advance", res.stderr)
        self.assertIn("P1   done", r.out("plan"))
        req = r.root / "arch/requirements.yaml"                                # faz bittikten sonra akışsız FR eklendi
        req.write_text("actors: [user]\nrequirements:\n"
                       "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n")
        r.commit("FR")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("akış: akışı olmayan FR: FR-0001", res.stderr)           # kapı geçirip arşivlemez
        req.unlink()
        r.commit("FR geri")
        self.assertIn("faz çıkış testleri geçti", r.out("plan", "advance"))   # advance birleştirir ve testleri koşar

    def test_manual_archive_without_merge_says_so_in_the_summary(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library")
        r.commit("görev")
        r.out("take", "P1-F01")
        change(r, "W-0001", "src/app/features/library/__init__.py")
        r.out("close", "W-0001")                                               # dal birleşmeden
        nxt = r.out("next")
        self.assertIn("elle yürütülen faz bitti, dalları ana dala girmedi: P1: P1-F01 W-0001", nxt)   # döngü kendiliğinden birleştirmez
        self.assertIn("Birleştirmek kullanıcının kararı", r.out("digest"))
        self.assertNotIn("faz geçişi", nxt)
        self.assertIn("faz kapısı atlandı", r.nightshift("archive").stderr)
        summary = (r.root / ".claude/plan/archive/P1.summary.md").read_text()
        self.assertIn("Faz kapısı atlandı", summary)                          # sonraki fazın hazırlığı bunu okur
        self.assertIn("dallar ana dala girmeden arşivlendi: P1-F01 W-0001", summary)

    def test_phase_gate_reopens_phase_on_open_data_difference(self):
        r = Repo()
        stub_tests(r)
        (r.root / "arch/requirements.yaml").write_text(
            "actors: [user]\nrequirements:\n"
            "  - {id: FR-0001, feature: library, actor: user, does: \"kitaplığı görür\", reads: [media], phase: P1}\n")
        flows = r.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text().replace("browse:\n", "browse:\n  satisfies: [FR-0001]\n", 1))
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Yüzey api", "--touch", "interface/api", "--flow", "library.library.browse", "--after", "P1-F01")
        (r.root / "arch/data.yaml").write_text("entities: {}\n")
        r.out("layout", "migrate")
        r.commit("veri")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-F01")
        path = r.wt("W-0001") / "src/app/features/library/__init__.py"
        path.write_text(path.read_text() + "\n# W-0001\n")
        self.assertEqual(r.finish("W-0001", gates=("test", "flows")).returncode, 0)
        r.out("take", "P1-E01")
        path = r.wt("W-0002") / "src/app/interface/http/api/routes/library.py"
        path.write_text(path.read_text() + "\n# W-0002\n")
        self.assertEqual(r.finish("W-0002", gates=("test", "flows")).returncode, 0)
        # kapanıştan sonra owns geri yazıldı: iki kaynak
        man = r.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + "owns:\n  downloads: [downloads]\n  library: [media]\n")
        (r.root / "arch/data.yaml").write_text("entities:\n  media: {feature: library}\n  downloads: {feature: downloads}\n")
        r.commit("veri modeli")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn("faz kapısında açık fark", res.stderr)
        self.assertIn("P1: veri: sahiplik iki yerde", res.stderr)
        self.assertIn("P1   active", r.out("plan"))                          # arşivlenmedi, düzeltme görevi eklenebilir
        nxt = r.out("next")
        self.assertIn("P1: faz kapısında açık fark", nxt)
        self.assertNotIn("faz geçişi", nxt)                                  # değişiklik yokken kapı yeniden önerilmez
        again = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(again.returncode, 3)
        self.assertIn("dur, kullanıcıya sor", again.stderr)
        self.assertNotIn("faz çıkış testleri", again.stdout)                # takım boşa yeniden koşmaz
        r.commit("plan durumu")                                              # .claude/ commit'i değişiklik değil
        lib = r.root / "src/app/features/library/__init__.py"
        lib.write_text(lib.read_text() + "\n# düzeltme\n")
        self.assertIn("değişiklik var", r.out("next"))                      # commit'lenmemiş düzeltme de değişiklik
        lib.write_text(lib.read_text().replace("\n# düzeltme\n", ""))
        self.assertNotIn("faz geçişi", r.out("next"))
        held = r.nightshift("archive", ok=False)
        self.assertEqual(held.returncode, 3)                                 # elle yolda da sessiz geçmez
        self.assertIn("arşivlenen faz: yok (kapıda açık fark var, çıkış 3)", held.stdout)
        self.assertIn("1. P1: faz kapısında açık fark", r.out("digest"))
        fix = r.out("plan", "add", "P1", "--kind", "fix", "--title", "Sahiplik", "--touch", "features/library").split()[0]
        self.assertIn("düzeltme görevleri sürüyor", r.out("next"))
        busy = r.nightshift("archive")                                         # düzeltme sürerken çıkış 3 değil, "-"
        self.assertIn("arşivlenen faz: -", busy.stdout)
        flows = r.root / "arch/flows/library/library.yaml"                    # görevler bitti, FR akışsız kaldı
        good = flows.read_text()
        flows.write_text(good.replace("  satisfies: [FR-0001]\n", "", 1))
        r.out("plan", "drop", fix, "--why", "migrate yeter")
        self.assertIn("görevler bitti ama faz kapanmıyor: akışı olmayan FR: FR-0001", r.out("next"))   # "sürüyor" demez
        self.assertIn("görevler bitti ama faz kapanmıyor", r.out("digest"))     # kullanıcının işi
        flows.write_text(good)
        self.assertIn("değişiklik var: kapıyı yeniden koş", r.out("next"))     # fazın kaydı değişti: kapı yeniden koşar
        r.out("layout", "migrate")                                           # plan değişikliği: owns data.yaml'a taşınır
        req = r.root / "arch/requirements.yaml"                              # sonraki fazın FR'sindeki hata bu fazın kapısını tutmaz
        req.write_text(req.read_text() + "  - {id: FR-0002, feature: library, actor: ghost, does: \"siler\", writes: [media], phase: P2}\n")
        r.commit("owns taşındı")
        (r.root / "notes.txt").write_text("commit'lenmemiş\n")              # kirli ana dal
        out = r.out("plan", "advance")
        self.assertIn("arşivlenen faz: P1", out)
        summary = (r.root / ".claude/plan/archive/P1.summary.md").read_text()
        for want in ("## Kapanış", "faz çıkış testleri geçti", "faz kapısında açık fark: veri: sahiplik iki yerde", "**user olarak gir:**",
                     "ana dal kirliydi: 1 commit'lenmemiş dosya", f"{fix} düşürüldü: migrate yeter",
                     "  1. kitaplığı görür — FR-0001; akış: library.library.browse (GET /v1/library)",
                     "### Kanıt örneklemi", "- FR-0001 kitaplığı görür → akış library.library.browse → dal ok: test_browse_lists_newest_first tests/unit/features/library/test_service.py:5"):
            self.assertIn(want, summary)
        digest = r.out("digest")                                                # sabah raporu: son kapanan fazın örneklemi
        self.assertIn("kanıt örneklemi (P1; ayrıntı: nightshift layout reqs --evidence --phase P1)", digest)
        self.assertIn("P1 kanıt örneklemi: her FR'yi sınayan test doğru mu?", digest)
        self.assertNotIn("kanıt örneklemi (P1", r.out("digest", "--hours", "0"))             # pencere dışında kapanan faz yeniden sorulmaz
        ev = json.loads(r.out("layout", "reqs", "--evidence", "--phase", "P1", "--json"))
        self.assertRegex(ev["run"]["commit"], r"^[0-9a-f]{40}$")                 # koşma faz düzeyinde: kapı hangi commit'te geçti
        self.assertIn("koşma: faz kapısı geçti", r.out("layout", "reqs", "--evidence", "--phase", "P1"))

    def test_package_task_covers_the_same_named_module_file(self):
        r = Repo()
        (r.root / "src/app/lib/media_plan.py").write_text("# paketin gölgesinde kalmış eski modül\n")
        r.out("plan", "init")
        r.commit("plan")
        tid = r.out("plan", "add", "M", "--kind", "fix", "--title", "Eski modülü sil", "--touch", "lib/media_plan").split()[0]
        card = r.out("plan", "show", tid)
        self.assertIn("dosya   src/app/lib/media_plan/", card)
        self.assertIn("dosya   src/app/lib/media_plan.py", card)                     # silinecek dosya görevin kapsamında

    def test_evidence_sample_puts_risky_flows_first_and_picks_the_specific_flow(self):
        br = lambda *names: [{"name": n, "test": f"t_{n}", "loc": f"x.py:{i}", "gap": None} for i, n in enumerate(names, 1)]
        frs = [{"id": "FR-0001", "does": "a", "flows": [{"id": "f.common", "branches": br("ok")}, {"id": "f.one", "branches": br("ok", "bad")}]},
               {"id": "FR-0002", "does": "b", "flows": [{"id": "f.common", "branches": br("ok")}]},
               {"id": "FR-0003", "does": "c", "flows": [{"id": "f.pay", "branches": br("ok")}]},
               {"id": "FR-0004", "does": "d", "flows": []},
               {"id": "FR-0005", "does": "e", "flows": [{"id": "f.gap", "branches": [{"name": "ok", "test": "eksik", "loc": None, "gap": "testi yazılmamış"}]}]}]
        pl = PLAN.Plan.__new__(PLAN.Plan)
        pl.project = types.SimpleNamespace(root=Path("."))
        pl._prefix = ""                                                                             # kök proje: uygulama öneki yok
        pl.std = lambda: (types.SimpleNamespace(evidence=lambda root, pid, ops: {"frs": pl.frs}), types.SimpleNamespace(ts=False), None)
        pl.risky = lambda tid, t: "risk C3" if tid == "P1-F02" else None
        pl.risky = lambda tid, t: "risk C3" if tid in ("P1-F02", "P1-A01") else None
        ph = {"tasks": {"P1-F01": {"flows": ["f.common"]}, "P1-F02": {"flows": ["f.pay#ok"]}, "P1-F03": {"flows": ["f.one"], "status": "dropped"},
                        "P1-A01": {"kind": "arch", "flows": ["f.common"]}}}   # dal ekli akış da riskli; mimari görev öncelik vermez
        pl.frs = frs
        lines = pl.evidence_sample("P1", ph)
        self.assertEqual([x.split()[0] for x in lines], ["FR-0003", "FR-0001", "FR-0002"])          # riskli akışın FR'si önce, en çok 3
        self.assertIn("FR-0001 a → akış f.one → dal ok: t_ok x.py:1", lines)                        # iki FR'nin akışı değil, FR'ye özgü olanı
        pl.frs = frs[3:]
        self.assertEqual(pl.evidence_sample("P1", ph), ["FR-0004 d → boşluk: akışı yok", "FR-0005 e → akış f.gap → dal ok: boşluk: testi yazılmamış"])

    def test_skipped_tests_reads_common_runners(self):
        sk = PLAN.skipped_tests
        self.assertEqual(sk("SKIPPED [3] tests/i/test_db.py:9: no db\n= 4 passed, 3 skipped in 1s ="), (3, ["tests/i/test_db.py: no db"]))
        self.assertEqual(sk("test_x (pkg.mod.T.test_x) ... skipped 'no db'\nOK (skipped=1)"), (1, ["pkg.mod.T.test_x"]))
        self.assertEqual(sk("skip tests/a.py::test_b (fastapi yok)\nok   tests/a.py::test_c"), (1, ["tests/a.py::test_b"]))
        self.assertEqual(sk("....ss\n6 passed, 2 skipped"), (2, ["?"]))
        self.assertEqual(sk("test_x (pkg.mod.T) ... skipped 'no db'"), (1, ["pkg.mod.T.test_x"]))      # 3.10 öncesi biçim
        self.assertEqual(sk("5 passed in 0.2s"), (0, []))
        # unittest -v docstring'li testin adını bir satıra, sonucunu sonrakine yazar (python 3.15'te denendi)
        self.assertEqual(sk("test_doc (t.T.test_doc)\nGerçek db. ... skipped 'no db'\ntest_plain (t.T.test_plain) ... skipped 'x'\n"
                            "OK (skipped=2)"), (2, ["t.T.test_doc", "t.T.test_plain"]))
        # adı okunamayan atlama, okunan atlamanın yanında da kabul ister
        self.assertEqual(sk("test_plain (t.T.test_plain) ... skipped 'x'\n....s\nOK (skipped=2)"), (2, ["t.T.test_plain", "?"]))
        self.assertEqual(sk("SKIPPED [3] tests/a.py:1: no db\n4 skipped"), (4, ["tests/a.py: no db", "?"]))
        self.assertEqual(sk("setUpClass (t.Db) ... skipped 'no db'\ntest_s (t.U.test_s) ... skipped 'x'\nOK (skipped=2)"),
                         (2, ["t.Db.setUpClass", "t.U.test_s"]))

    def test_digest_collects_parked_work_and_questions(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--after", "P1-I01")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        r.out("block", "W-0001", "karar-celiskisi", "Kiracı kimliği başlıktan mı gelsin, yoldan mı?")
        out = r.out("digest")
        self.assertIn("kenara alınan işler:", out)
        self.assertIn("P1-F01", out.split("bekleyen görevler:")[1])           # bağımlı görev de bekler
        self.assertIn("1. W-0001 (P1-I01): Kiracı kimliği başlıktan mı gelsin, yoldan mı?", out)


    def test_plan_approval_does_not_cover_unplanned_flow_change(self):
        """Build görevi akış sözleşmesini değiştirdiyse bu plan dışı mimari değişikliktir: kullanıcıya sorulur."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "K", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-F01")
        f = r.wt("W-0001") / "arch/flows/library/library.yaml"
        f.write_text(f.read_text().replace("test: test_browse_lists_newest_first}", "test: test_browse_lists_newest_first, note: x}", 1))
        r.commit("akış", cwd=r.wt("W-0001"))
        r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok — gerekçe: akış niyeti değişti", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_plan_approval_covers_a_test_task_rewriting_its_flow_test(self):
        """Onaylı test görevi akış testini değiştirmek için vardır: değişiklik plan onayıyla kapanır; testi silmek yine sorulur."""
        RISKY_LIB = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  library:
    paths: ["src/app/features/library/**", "tests/unit/features/library/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")
        for case in ("own", "delete", "other"):
            delete = case != "own"
            r = Repo()
            (r.root / ".claude" / "ownership.yaml").write_text(RISKY_LIB)
            r.out("plan", "init")
            r.commit("plan")
            r.out("plan", "phase", "P1", "--title", "K", "--activate")
            r.out("plan", "add", "P1", "--title", "Test", "--kind", "test", "--touch", "features/library", "--flow", "library.library.browse")
            r.out("plan", "approve", "P1", "--why", "evet")
            r.out("take", "P1-F01")
            t = r.wt("W-0001") / "tests/unit/features/library/test_service.py"
            body = t.read_text()
            if case == "other":   # aynı dosyada başka akışın (link) testi: plan onayı kapsamaz
                t.write_text(body.replace("def test_link_unknown_media():", "def test_link_unknown_media():\n    assert True", 1))
            else:
                t.write_text(body.replace("def test_browse_lists_newest_first():", "def test_browse_gone():" if delete else
                                          "def test_browse_lists_newest_first():\n    assert True", 1))
            r.commit("test", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
            res = r.nightshift("close", "W-0001", ok=delete is False)
            if delete:
                self.assertIn("insan onayı yok", res.stderr)
                self.assertIn("akış testi silindi" if case == "delete" else "akış testi değişti: tests/unit/features/library/test_service.py::test_link_unknown_media (library.library.link)", res.stderr)
            else:
                self.assertIn("(onay: plan P1)", res.stdout)

    def test_plan_approval_covers_a_risky_task_syncing_its_own_flow_steps(self):
        """Yüksek riskli alanda adımları koda eşitlemek de gerekçe olur; onaylı riskli görevin kendi akışındaysa plan onayı
        kapsar, başka akışın adımı insana gider."""
        RISKY_LIB = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  library:
    paths: ["src/app/features/library/**", "tests/unit/features/library/**", "arch/flows/library/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")
        for own in (True, False):
            r = Repo()
            (r.root / ".claude" / "ownership.yaml").write_text(RISKY_LIB)
            r.out("plan", "init")
            r.commit("plan")
            r.out("plan", "phase", "P1", "--title", "K", "--activate")
            r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
            r.out("plan", "approve", "P1", "--why", "evet")
            r.out("take", "P1-F01")
            f = r.wt("W-0001") / "arch/flows/library/library.yaml"
            old, new = ('do: "videoları listele"', 'do: "en yeni videoları listele"') if own else ('do: "videoyu bul"', 'do: "videoyu kimliğiyle bul"')
            f.write_text(f.read_text().replace(old, new, 1))
            r.commit("adım", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
            res = r.nightshift("close", "W-0001", ok=own)
            if own:
                self.assertIn("(onay: plan P1)", res.stdout)
            else:
                self.assertIn("akış adımları koda eşitlendi: arch/flows/library/library.yaml (library.library.link)", res.stderr)

    def test_assumptions_and_stop_mode_survive_outside_the_conversation(self):
        r = Repo()
        r.phase()
        self.assertIn("durma biçimi değişiklik: büyük değişiklikte", r.out("next"))          # yazılmadıysa varsayılan
        r.out("plan", "add", "P1", "--title", "y", "--touch", "features/library")
        self.assertIn("dediyse şimdi: nightshift plan mode faz|kesintisiz|taslak", r.out("plan", "approve", "P1", "--why", "evet"))
        r.out("plan", "mode", "kesintisiz")
        self.assertIn("durma biçimi kesintisiz: büyük değişiklik ya da geri alınmaz soru çıkan işi kenara al", r.out("next"))
        r.out("plan", "add", "P1", "--title", "x", "--touch", "features/library")         # index yeniden yazılır: biçim kalır
        self.assertIn("stop: kesintisiz", (r.root / ".claude/plan/index.yaml").read_text())
        r.out("plan", "assume", "P1", "Liste en yeniden eskiye", "--on", "library.library.browse")
        self.assertIn("P1: 1. varsayım güncellendi", r.out("plan", "assume", "P1", "Liste en yeniden eskiye", "--on", "P1-F01"))
        self.assertIn("→ library.library.browse, P1-F01 (açık)", r.out("plan", "assume", "P1"))
        self.assertEqual(r.nightshift("plan", "assume", "P1", "--settle", "0", "--why", "x", ok=False).returncode, 2)
        digest = r.out("digest")
        self.assertIn("  P1 1. Liste en yeniden eskiye → library.library.browse", digest)
        self.assertIn("P1 1. varsayım: Liste en yeniden eskiye", digest)
        self.assertEqual(r.nightshift("plan", "assume", "P1", "--settle", "1", ok=False).returncode, 2)   # kullanıcının sözü şart
        r.out("plan", "assume", "P1", "--settle", "1", "--why", "olur")
        self.assertIn("(karar: olur)", r.out("plan", "assume", "P1"))
        self.assertNotIn("varsayım", r.out("digest"))

    def test_taslak_mode_runs_without_questions_and_reports_at_phase_end(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--exit", "library.library.browse", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library",
              "--flow", "library.library.browse", "--after", "P1-I01")
        r.out("plan", "phase", "P2", "--title", "Çekici")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("plan", "approve", "P2", "--why", "evet")
        r.out("plan", "mode", "taslak")
        self.assertIn("stop: taslak", (r.root / ".claude/plan/index.yaml").read_text())
        self.assertIn("durma biçimi taslak: onaydan sonra faz bitene kadar soru sorulmaz", r.out("next"))
        r.out("plan", "assume", "P1", "Liste en yeniden eskiye", "--on", "library.library.browse")
        report = r.out("digest")
        self.assertIn("taslak rapor:", report)
        self.assertIn("library.library.browse", report)
        self.assertIn("Liste en yeniden eskiye", report)
        self.assertIn("bunlardan değiştirmek istediğin var mı?", report)
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        r.out("take", "P1-F01")
        change(r, "W-0002", "src/app/features/library/service.py")
        r.nightshift("report", "W-0002", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0002"))
        r.out("close", "W-0002", "--merge")
        self.assertIn("sıradaki: dur, nightshift digest ile rapor ver", r.out("next"))
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("arşivlenen faz: P1", res.stdout)
        self.assertIn("durma biçimi taslak: dur", res.stdout)
        self.assertNotIn("P2 active", res.stdout)
        self.assertIn("durma biçimi taslak: dur", r.out("next"))
        digest = r.out("digest")
        self.assertIn("taslak rapor:", digest)
        self.assertIn("bunlardan değiştirmek istediğin var mı?", digest)

    def test_taslak_does_not_skip_the_approval_gate(self):
        r = Repo()
        stub_tests(r)
        dec = r.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n  - {subject: Veritabanı, choice: PostgreSQL, reversible: no, assumption: true}\n")
        r.commit("kararlar")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "mode", "taslak")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("Veritabanı: PostgreSQL (varsayım)", res.stderr)

    def test_plan_approval_never_covers_lost_tests(self):
        """Test silmek ya da iddiasını azaltmak hiçbir görevde (mimari görev dahil) plan onayıyla geçmez: insana gider."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "K", "--activate")
        r.out("plan", "add", "P1", "--kind", "arch", "--title", "Harita", "--touch", "lib/media_plan")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-L01")
        f = r.wt("W-0001") / "tests/unit/lib/media_plan/test_plan.py"
        text = f.read_text()
        f.write_text(text[:text.index("\ndef test_")])
        r.commit("test sil", cwd=r.wt("W-0001"))
        r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "lint=pass", cwd=r.wt("W-0001"))
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        res = r.nightshift("close", "W-0001", ok=False)
        self.assertIn("insan onayı yok — gerekçe: testler zayıfladı", res.stderr)

    def test_plan_approval_covers_a_test_task_rebinding_its_own_flow(self):
        """Yüksek riskli alanda akış dosyası her değişiklikte onay ister; yalnız kendi akışının test bağı çevrildiyse
        gerekçe bunu söyler ve onaylı test görevi plan onayıyla kapanır. Başka akışın bağı insana gider."""
        RISKY_LIB = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  library:
    paths: ["src/app/features/library/**", "tests/unit/features/library/**", "arch/flows/library/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")
        for own, fill, more in ((True, False, False), (False, False, False), (True, True, False), (True, False, True)):
            r = Repo()
            (r.root / ".claude" / "ownership.yaml").write_text(RISKY_LIB)
            r.out("plan", "init")
            r.commit("plan")
            r.out("plan", "phase", "P1", "--title", "K", "--activate")
            r.out("plan", "add", "P1", "--title", "Test", "--kind", "test", "--touch", "features/library", "--flow", "library.library.browse")
            r.out("plan", "approve", "P1", "--why", "evet")
            old_test = "test_browse_lists_newest_first" if own else "test_link_unknown_media"
            if fill:   # bağsız dal (eksik) tabanda; görev onu teste bağlar
                main_flow = r.root / "arch/flows/library/library.yaml"
                main_flow.write_text(main_flow.read_text().replace(f"test: {old_test}", "test: eksik", 1))
                r.commit("eksik bağ")
            r.out("take", "P1-F01")
            f = r.wt("W-0001") / "arch/flows/library/library.yaml"
            txt = f.read_text()
            if fill:
                f.write_text(txt.replace("test: eksik", f"test: {old_test}", 1))
            else:
                self.assertIn(f"test: {old_test}", txt)
                new_test = "test_link_unknown_media" if own else "test_browse_lists_newest_first"   # var olan başka teste
                txt = txt.replace(f"test: {old_test}", f"test: {new_test}", 1)
                if more:   # aynı akışta adım metni de değişti: yalnız bağ değil, katı sınıfta insana gider
                    txt = txt.replace('do: "videoları listele"', 'do: "en yeni videoları listele"', 1)
                f.write_text(txt)
            r.commit("rebind", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
            res = r.nightshift("close", "W-0001", ok=own and not more)
            if own and not more:
                self.assertIn("(onay: plan P1)", res.stdout)
            elif more:
                self.assertIn("akış sözleşmesi değişti: arch/flows/library/library.yaml", res.stderr)
            else:
                self.assertIn("insan onayı yok", res.stderr)
                self.assertIn("akış testi bağı değişti: arch/flows/library/library.yaml::link (library.library.link)", res.stderr)

    def test_done_phase_takes_no_new_tasks(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")
        self.assertIn("P1 bitti", r.nightshift("plan", "add", "P1", "--title", "Geç", "--touch", "infra/fetcher", ok=False).stderr)

    def test_unmerged_branch_holds_new_takes_until_the_user_merges(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Altyapı", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        client = r.root / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n# ana dalda çakışan satır\n")
        r.commit("çakışma")
        self.assertIn("birleşmedi: çakışma: CONFLICT", r.out("close", "W-0001", "--merge"))
        self.assertEqual(ready(r), [])                                           # her yeni iş o dalı birleştirmeye çalışırdı
        self.assertIn("ana dala birleşmeyen iş: W-0001", r.out("next"))
        self.assertIn("çözülene kadar yeni görev alınmaz", r.out("digest"))
        subprocess.run(["git", "merge", "nightshift/W-0001"], cwd=r.root, env=r.env, capture_output=True)
        client.write_text(client.read_text().replace("<<<<<<<", "#").replace("=======", "#").replace(">>>>>>>", "#"))
        r.commit("kullanıcı çözdü")
        self.assertEqual(ready(r), ["P1-F01"])
        self.assertIn("birleşti (elle)", r.out("digest"))

    def test_merge_never_touches_a_users_unfinished_merge_or_another_branch(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P1", "--why", 'tamam "bkz #12, [x" başla')    # tırnak, # ve [ içeren söz kaydı bozmaz
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")
        change(r, "W-0001", "src/app/infra/store/client.py")
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.git("checkout", "-q", "-b", "deneme")
        self.assertIn("plan main dalı için onaylandı", r.out("close", "W-0001", "--merge"))
        r.git("checkout", "-q", "main")
        (r.root / ".git" / "MERGE_HEAD").write_text(r.git("rev-parse", "HEAD"))   # kullanıcının yarım birleştirmesi
        self.assertIn("yarım kalmış bir birleştirme", r.out("close", "W-0002", "--merge"))
        self.assertTrue((r.root / ".git" / "MERGE_HEAD").exists())
        (r.root / ".git" / "MERGE_HEAD").unlink()
        self.assertIn('bkz #12, [x', (r.root / ".claude" / "plan" / "P1.yaml").read_text())
        self.assertIn("W-0002", r.out("digest"))                                  # onay kaydı okunuyor, rapor çökmez

    def test_strictest_area_gives_gates_and_answered_block_resets_rounds(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY.replace('''    risk: C3
    test: ["true"]''', '''    risk: C3
    test: ["true"]
    lint: ["true"]'''))
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("risk C3 (store)", r.out("plan", "check", "P1"))
        self.assertIn("kapılar: lint (true), test (true)", r.out("take", "P1-I01"))
        r.out("round", "W-0001")
        r.out("round", "W-0001")
        self.assertEqual(r.nightshift("round", "W-0001", ok=False).returncode, 3)
        r.out("block", "W-0001", "dogrulama-basarisiz", "Test neden kırmızı?")
        r.out("claim", "W-0001")                                                   # kullanıcı cevapladı
        self.assertIn("tur 1/", r.out("round", "W-0001"))
