"""Dağıtım standardı (deploy/) testleri. Çalıştır: python3 -m unittest discover tests"""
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


def load(name: str, rel: str):
    loader = importlib.machinery.SourceFileLoader(name, str(PKG / rel))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


dm = load("deploy_lib", "scripts/deploymap.py")
lay = load("layout_lib_deploy", "scripts/layout.py")
guard = load("guard_bash_deploy", "scripts/guard_bash.py")

STAGED = {"scenario": "staged", "edge": ["nginx", "cloudflare"], "monitoring": True, "apps": ["backend"]}


class Proj:
    def __init__(self, block: str = ""):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.root, check=True)
        lay.init(self.root, "backend", "sql", "src/app")
        if block:
            path = self.root / "arch/architecture.yaml"
            path.write_text(path.read_text() + block)

    def __del__(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str = "x\n") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def deploy_rows(self):
        errors, warns = lay.check(self.root)
        return [e for e in errors if e[0].startswith("P")], [w for w in warns if w[0].startswith("P")]

    def cli(self, *args):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)}
        return subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", *args], cwd=self.root, env=env,
                              capture_output=True, text=True)


class AppRoleTests(unittest.TestCase):
    def test_app_role_statement_forms(self):
        """issue #12: superuser olmayan giriş rolü; çok satırlı, sıra serbest, CREATE USER; döküm ve yorum sayılmaz."""
        for text, want in (("CREATE ROLE app LOGIN PASSWORD 'x';", True), ("create role app\n  nosuperuser\n  login;", True),
                           ("CREATE USER app;", True), (dm.ROLES_SCRIPT, True),
                           ("CREATE ROLE postgres;\nALTER ROLE postgres WITH SUPERUSER LOGIN;", False),
                           ("CREATE ROLE admin LOGIN SUPERUSER;", False), ("-- CREATE USER x;", False),
                           ("# CREATE ROLE app LOGIN;", False), ("CREATE ROLE ro NOLOGIN;", False),
                           ("CREATE USER MAPPING FOR CURRENT_USER SERVER r;", False), ("CREATE ROLE a LOGIN BYPASSRLS;", False),
                           ('psql -c "CREATE ROLE readonly"\n# LOGIN yetkisi verilmez\n', False),
                           ("CREATE ROLE ro;\nCOMMENT ON ROLE ro IS 'no LOGIN';", False),
                           ('psql -c "CREATE ROLE owner LOGIN SUPERUSER"\npsql -c "CREATE ROLE app LOGIN"\n', True),
                           ("CREATE ROLE app WITH PASSWORD 'p;q' LOGIN;", True), ('CREATE ROLE "app_user" WITH LOGIN;', True),
                           ('CREATE ROLE :"app" LOGIN;', True)):
            with self.subTest(text[:30]):
                self.assertEqual(dm.app_role(text), want)


class SpecTests(unittest.TestCase):
    def test_scenario_defaults_and_order(self):
        spec = dm.parse_spec({"scenario": "staged", "environments": ["production", "qa", "development", "staging"]})
        self.assertEqual(spec.envs, ("development", "qa", "staging", "production"))
        self.assertEqual(spec.deployed, ("qa", "staging", "production"))
        self.assertEqual(dm.parse_spec({"scenario": "single"}).envs, ("development", "production"))

    def test_invalid_blocks_say_why(self):
        cases = [({"scenario": "big"}, "scenario"), ({"scenario": "local-prod", "environments": ["development", "production", "qa"]}, "qa"),
                 ({"scenario": "staged", "environments": ["development", "staging", "production", "test"]}, "test ayrı ortam değil"),
                 ({"scenario": "staged", "environments": ["development", "production"]}, "staging"),
                 ({"scenario": "single", "edge": ["traefik"]}, "edge"), ({"scenario": "single", "monitoring": "yes"}, "monitoring"),
                 ({"scenario": "single", "apps": ["../x"]}, "apps"), ({"scenario": "single", "root": "x"}, "bilinmeyen alan"), ("x", "sözlük")]
        for block, needle in cases:
            with self.assertRaises(ValueError, msg=block) as ctx:
                dm.parse_spec(block)
            self.assertIn(needle, str(ctx.exception), block)

    def test_required_files_follow_scenario(self):
        single = dm.required(dm.parse_spec({"scenario": "single"}))
        self.assertIn("deploy/docker/compose.yaml", single)
        self.assertNotIn("deploy/docker/compose.production.yaml", single)
        self.assertNotIn(".github/workflows/production.yml", single)
        local = dm.required(dm.parse_spec({"scenario": "local-prod", "edge": ["nginx"]}))
        for rel in ("deploy/docker/compose.development.yaml", "deploy/docker/compose.production.yaml", ".github/workflows/production.yml",
                    "deploy/edge/nginx/conf.d/production.conf", "deploy/scripts/dev/start-services.sh", ".github/workflows/test.yml"):
            self.assertIn(rel, local)
        self.assertNotIn("deploy/docker/compose.base.yaml", local)
        self.assertNotIn("deploy/edge/nginx/conf.d/development.conf", local)
        staged = dm.required(dm.parse_spec(STAGED))
        for rel in ("deploy/docker/compose.base.yaml", ".github/workflows/deploy.yml", ".github/workflows/staging.yml",
                    "deploy/edge/cloudflare/tunnel.staging.yaml", "deploy/docker/compose.monitoring.yaml", "backend/Dockerfile"):
            self.assertIn(rel, staged)
        self.assertTrue(all(dm.purpose(r) for r in staged), [r for r in staged if not dm.purpose(r)])

    def test_staged_commands_use_one_file_per_environment(self):
        cmds = dict(dm.commands(dm.parse_spec(STAGED)))
        self.assertEqual(cmds["doğrula (staging)"], "docker compose --env-file .env.example -f deploy/docker/compose.staging.yaml config --quiet")
        self.assertIn("ingress validate", cmds["doğrula (tünel production)"])
        self.assertEqual(cmds["test servisleri"], "bash deploy/scripts/dev/start-services.sh")


class ClassifyTests(unittest.TestCase):
    def codes(self, rel, block=STAGED):
        return [c for c, _ in dm.classify(rel, dm.parse_spec(block) if block else None)]

    def test_closed_layout(self):
        ok = ["deploy/README.md", "deploy/docker/compose.base.yaml", "deploy/docker/compose.staging.yaml", "deploy/docker/compose.monitoring.yaml",
              "deploy/edge/nginx/nginx.conf", "deploy/edge/nginx/conf.d/staging.conf", "deploy/edge/nginx/conf.d/api-upstream.conf",
              "deploy/edge/nginx/snippets/security-headers.conf", "deploy/edge/cloudflare/tunnel.production.yaml", "deploy/data/init.sql",
              "deploy/monitoring/grafana/dashboards/x.json", "deploy/scripts/dev/start-services.sh", "deploy/scripts/load/k6/lib/flows.js",
              "deploy/scripts/dev/README.md", "backend/x.py"]
        for rel in ok:
            self.assertEqual(self.codes(rel), [], rel)
        bad = {"deploy/nginx/nginx.conf": "P2", "deploy/docker/alloy/core.alloy": "P2", "deploy/docker/compose.yaml": "P2",
               "deploy/docker/compose.test.yaml": "P2", "deploy/docker/compose.qa.yaml": "P3", "deploy/docker/Dockerfile": "P2",
               "deploy/edge/nginx/conf.d/qa.conf": "P3", "deploy/edge/traefik/x.yml": "P2", "deploy/edge/cloudflare/tunnel.qa.yaml": "P3",
               "deploy/scripts/deploy/server/deploy-release.sh": "P2", "deploy/scripts/dev/start-test-services.sh": "P2",
               "deploy/scripts/dev/Seed_Dev.py": "P6", "deploy/.env": "P4", "deploy/docker/.env.production": "P4",
               "deploy/seed/legal/terms.md": "P5", "deploy/notes.txt": "P2", "deploy/.env.example": "P2"}
        for rel, code in bad.items():
            self.assertEqual(self.codes(rel), [code], rel)

    def test_scenario_specific_files(self):
        single = {"scenario": "single"}
        self.assertEqual(self.codes("deploy/docker/compose.yaml", single), [])
        self.assertEqual(self.codes("deploy/docker/compose.production.yaml", single), ["P2"])
        local = {"scenario": "local-prod"}
        self.assertEqual(self.codes("deploy/docker/compose.base.yaml", local), ["P2"])
        self.assertEqual(self.codes("deploy/docker/compose.staging.yaml", local), ["P3"])
        self.assertEqual(self.codes("deploy/monitoring/x.yml", local), ["P3"])
        self.assertEqual(self.codes("deploy/edge/nginx/nginx.conf", local), ["P3"])

    def test_without_block_only_secrets_and_seed(self):
        self.assertEqual(self.codes("deploy/nginx/nginx.conf", None), [])
        self.assertEqual(self.codes("deploy/.env", None), ["P4"])
        self.assertEqual(self.codes("deploy/seed/x.json", None), ["P5"])

    def test_move_suggestions(self):
        cases = {"nginx/nginx.conf": "edge/nginx/nginx.conf", "nginx/conf.d/site-staging.conf": "edge/nginx/conf.d/staging.conf",
                 "postgres/init.sql": "data/init.sql", "seed/legal/a.md": "../seed/legal/a.md",
                 "scripts/deploy/runner/render-env-file.py": "scripts/ci/render-env-file.py",
                 "scripts/deploy/server/deploy-release.sh": "scripts/server/deploy-release.sh",
                 "scripts/dev/start-test-services.sh": "scripts/dev/start-services.sh", "docker/alloy/core.alloy": "monitoring/alloy/core.alloy",
                 "docker-compose.prod.yml": "docker/compose.production.yaml", "docker/compose.dev.yml": "docker/compose.development.yaml",
                 "docker-compose.yml": "docker/compose.yaml"}
        for old, new in cases.items():
            self.assertEqual(dm.suggest(old), new, old)
        for same in ("docker/compose.staging.yaml", "edge/nginx/conf.d/staging.conf", "scripts/dev/start-dev.sh", "data/init.sql"):
            self.assertIsNone(dm.suggest(same), same)

    def test_group_moves_keeps_folders_honest(self):
        present = ["deploy/docker/compose.base.yaml", "deploy/docker/alloy/a.alloy", "deploy/docker/alloy/b.alloy",
                   "deploy/seed/x/a.md", "deploy/seed/y/b.md", "deploy/nginx/nginx.conf", "deploy/nginx/conf.d/site-staging.conf"]
        rows = [(r, n) for r in present for n in [dm.suggest(r[len("deploy/"):])] if n]
        rows = [(o, n[3:] if n.startswith("../") else "deploy/" + n) for o, n in rows]
        got = dm.group_moves(rows, present)
        self.assertIn(("deploy/docker/alloy/", "deploy/monitoring/alloy/", 2), got)
        self.assertIn(("deploy/seed/", "seed/", 2), got)
        self.assertNotIn("deploy/docker/", [o for o, _, _ in got])          # compose dosyaları yerinde kalır
        self.assertIn(("deploy/nginx/conf.d/site-staging.conf", "deploy/edge/nginx/conf.d/staging.conf", 1), got)
        self.assertIn(("deploy/nginx/nginx.conf", "deploy/edge/nginx/nginx.conf", 1), got)

    def test_set_block_replaces_in_place(self):
        spec = dm.parse_spec({"scenario": "local-prod"})
        text = "version: 1\ndeploy:\n  scenario: single\n  apps: [x]\n\nconfine: {}\n"
        new, old = dm.set_block(text, spec)
        self.assertIn("scenario: single", old)
        self.assertTrue(new.startswith("version: 1\ndeploy:"))
        self.assertIn("scenario: local-prod", new)
        self.assertTrue(new.endswith("\nconfine: {}\n"))
        self.assertNotIn("single", new)
        appended, none = dm.set_block("version: 1", spec)
        self.assertIsNone(none)
        self.assertTrue(appended.startswith("version: 1\ndeploy:"))


class ReviewRegressionTests(unittest.TestCase):
    def test_single_with_monitoring_accepts_its_required_file(self):
        spec = dm.parse_spec({"scenario": "single", "monitoring": True})
        self.assertIn("deploy/docker/compose.monitoring.yaml", dm.required(spec))
        self.assertEqual(dm.classify("deploy/docker/compose.monitoring.yaml", spec), [])

    def test_odd_yaml_values_are_value_errors(self):
        for block in ({"scenario": ["a"]}, {"scenario": {"a": 1}}, {1: "x", "foo": "y"}, {"scenario": "single", "apps": ["."]},
                      {"scenario": "single", "apps": ["deploy/x"]}):
            with self.assertRaises(ValueError, msg=block):
                dm.parse_spec(block)

    def test_unicode_names_are_seen(self):
        p = Proj()
        p.write("deploy/nginx/çatı.conf")
        self.assertIn("deploy/nginx/çatı.conf", dm.files(p.root))

    def test_yaml_aliases_and_monitoring_only_moves(self):
        self.assertEqual(dm.suggest("docker/compose.prod.yaml"), "docker/compose.production.yaml")
        self.assertEqual(dm.suggest("docker/compose.dev.yaml"), "docker/compose.development.yaml")
        self.assertEqual(dm.suggest("docker/postgres/init.sql"), "data/init.sql")
        self.assertIsNone(dm.suggest("docker/app/Dockerfile"))
        self.assertIsNone(dm.suggest("edge/nginx/conf.d/site-staging.conf"))   # doğru yerde: ad önerisi yok

    def test_unsuffixed_site_beside_staging_one_becomes_production(self):
        p = Proj()
        for name in ("shop.conf", "shop-staging.conf", "api-upstream.conf"):
            p.write(f"deploy/nginx/conf.d/{name}")
        got = dict(dm.moves(p.root))
        self.assertEqual(got["deploy/nginx/conf.d/shop-staging.conf"], "deploy/edge/nginx/conf.d/staging.conf")
        self.assertEqual(got["deploy/nginx/conf.d/shop.conf"], "deploy/edge/nginx/conf.d/production.conf")   # boş iskelet yanında kalmaz
        self.assertEqual(got["deploy/nginx/conf.d/api-upstream.conf"], "deploy/edge/nginx/conf.d/api-upstream.conf")

    def test_colliding_moves_are_not_suggested(self):
        p = Proj()
        p.write("deploy/nginx/conf.d/api-staging.conf")
        p.write("deploy/nginx/conf.d/web-staging.conf")
        p.write("deploy/postgres/init.sql")
        p.write("deploy/data/init.sql")
        targets = [n for _, n in dm.moves(p.root)]
        self.assertNotIn("deploy/edge/nginx/conf.d/staging.conf", targets)
        self.assertNotIn("deploy/data/init.sql", targets)
        clash = "\n".join(dm.move_conflicts(p.root))
        self.assertIn("aynı hedef", clash)
        self.assertIn("hedef zaten var", clash)

    def test_init_rerun_keeps_previous_choices(self):
        p = Proj()
        p.write("backend/Dockerfile", "FROM x\n")
        self.assertEqual(p.cli("deploy-init", "staged", "--edge", "nginx", "--monitoring").returncode, 0)
        p.write("deploy/README.md", "elle\n")
        res = p.cli("deploy-init", "staged")
        self.assertEqual(res.returncode, 0, res.stderr)
        text = (p.root / "arch/architecture.yaml").read_text()
        for must in ("edge: [nginx]", "monitoring: true", "apps: [backend]"):
            self.assertIn(must, text)
        self.assertEqual((p.root / "deploy/README.md").read_text(), "elle\n")
        self.assertEqual(p.cli("deploy-init", "staged", "--edge", "none", "--no-monitoring").returncode, 0)
        self.assertNotIn("edge:", (p.root / "arch/architecture.yaml").read_text())
        self.assertNotIn("monitoring", (p.root / "arch/architecture.yaml").read_text())

    def test_set_block_edge_cases(self):
        spec = dm.parse_spec({"scenario": "single"})
        text = "a: 1\ndeploy:\n  scenario: staged\n# yorum\n  edge: [nginx]\nb: 2\n"
        new, _ = dm.set_block(text, spec)
        self.assertEqual(new, "a: 1\n" + dm.block_text(spec) + "b: 2\n")
        new, old = dm.set_block("deployments: 1\n", spec)
        self.assertIsNone(old)
        self.assertIn("deployments: 1\ndeploy:", new)
        new, old = dm.set_block('"deploy":\n  scenario: x\n', spec)
        self.assertIsNotNone(old)
        self.assertEqual(new.count("deploy"), 1 + dm.block_text(spec).count("deploy") - 1)

    def test_development_message_and_junk_files(self):
        spec = dm.parse_spec({"scenario": "local-prod", "edge": ["nginx"]})
        self.assertIn("sunucuya kurulmaz", dm.classify("deploy/edge/nginx/conf.d/development.conf", spec)[0][1])
        self.assertEqual(dm.classify("deploy/scripts/dev/Makefile".lower(), spec), [])
        self.assertEqual(dm.classify("deploy/docker/README.md", spec), [])
        p = Proj()
        p.write("deploy/.DS_Store")
        p.write("deploy/scripts/dev/.gitkeep")
        self.assertEqual(dm.files(p.root), [])

    def test_baseline_file_holds_no_deploy_codes(self):
        p = Proj("deploy:\n  scenario: single\n")
        p.write("src/app/bad.py")   # bir backend ihlali taban listesine girsin
        self.assertEqual(p.cli("baseline", "--accept-growth").returncode, 0, p.cli("baseline").stderr)
        base = (p.root / "arch/baseline.json").read_text() if (p.root / "arch/baseline.json").exists() else "[]"
        self.assertNotRegex(base, r'"P\d"')


class CheckTests(unittest.TestCase):
    def test_no_deploy_folder_is_silent(self):
        p = Proj()
        self.assertEqual(p.deploy_rows(), ([], []))

    def test_folder_without_block_warns_and_guesses(self):
        p = Proj()
        p.write("deploy/docker/compose.staging.yaml")
        p.write("deploy/seed/a.json")
        p.write("deploy/seed/b/c.json")
        p.write("deploy/.env.production", "SECRET=1\n")
        errors, warns = p.deploy_rows()
        self.assertEqual([e[0] for e in errors], ["P4"])
        self.assertIn("tahmin: staged", next(w[2] for w in warns if w[0] == "P0"))
        seed = [w for w in warns if w[0] == "P5"]
        self.assertEqual(len(seed), 1)
        self.assertIn("(2 dosya) (uyarı)", seed[0][2])

    def test_block_requires_files_and_flags_skeletons(self):
        p = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        errors, _ = p.deploy_rows()
        missing = {e[1] for e in errors if e[0] == "P1"}
        self.assertEqual(missing, set(dm.required(dm.parse_spec({"scenario": "single", "apps": ["backend"]}))))
        (p.root / "backend").mkdir(exist_ok=True)
        res = p.cli("deploy-init", "single", "--app", "backend")
        self.assertEqual(res.returncode, 0, res.stderr)
        errors, warns = p.deploy_rows()
        self.assertEqual(errors, [])
        self.assertTrue(warns and all(w[0] == "P8" for w in warns))
        self.assertTrue(os.access(p.root / "deploy/scripts/dev/start-services.sh", os.X_OK))

    def test_sql_project_gets_two_db_roles_and_migration_url_is_checked(self):
        """#10 yorumu: uygulama superuser ve tablo sahibi olarak bağlanıyordu. deploy-init iki rolü kuran betiği yazar;
        check betik yoksa, örnek ortamda göç adresi yoksa ve göç adımı göç adresini kullanmıyorsa uyarır."""
        p = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        (p.root / "backend").mkdir(exist_ok=True)
        self.assertTrue(any(w[0] == "P10" and "rol" in w[2] for w in p.deploy_rows()[1]))
        self.assertEqual(p.cli("deploy-init", "single", "--app", "backend").returncode, 0)
        roles = (p.root / dm.ROLES).read_text()
        for word in ("NOBYPASSRLS", "ALTER DEFAULT PRIVILEGES", "MIGRATION_DB_USER", "APP_DB_USER"):
            self.assertIn(word, roles)
        self.assertNotIn(dm.TODO, roles)
        self.assertFalse(any(w[0] == "P10" for w in p.deploy_rows()[1]))
        p.write(".env.example", "DATABASE_URL=postgresql+psycopg://app:x@db/app\n")
        self.assertTrue(any(w[0] == "P10" and "MIGRATION_DATABASE_URL" in w[2] for w in p.deploy_rows()[1]))
        p.write(".env.example", "DATABASE_URL=postgresql+psycopg://app:x@db/app\nMIGRATION_DATABASE_URL=postgresql+psycopg://owner:x@db/app\n")
        p.write("deploy/scripts/server/deploy-release.sh", "#!/usr/bin/env bash\nDATABASE_URL=$DATABASE_URL alembic upgrade head\n")
        self.assertTrue(any(w[0] == "P10" and w[1] == "deploy/scripts/server/deploy-release.sh" for w in p.deploy_rows()[1]))
        p.write("deploy/scripts/server/deploy-release.sh", "#!/usr/bin/env bash\nDATABASE_URL=$MIGRATION_DATABASE_URL alembic upgrade head\n")
        self.assertFalse(any(w[0] == "P10" for w in p.deploy_rows()[1]))

    def test_code_env_and_worker_drift_from_deploy_files_warns(self):
        """#10: kodda okunan ortam değişkeni .env.example'da yok ya da kodda iş/zamanlanmış iş var ama dağıtımda worker
        süreci yok; hiçbir denetim uyarmıyordu (zamanlanmış işler canlıda koşmayacaktı)."""
        p = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        p.write("backend/src/app/config/settings.py",
                'import os\nKEY = os.environ["STRIPE_KEY"]\nURL = os.environ.get("DATABASE_URL")\nX = os.getenv("REDIS_URL", "")\n')
        p.write("backend/tests/test_x.py", 'import os\nT = os.environ.get("TEST_ONLY")\n')
        p.write(".env.example", "DATABASE_URL=x\n")
        drift = [w for w in p.deploy_rows()[1] if w[0] == "P11"]
        self.assertEqual(len(drift), 1, drift)
        self.assertIn("REDIS_URL, STRIPE_KEY", drift[0][2])
        self.assertNotIn("TEST_ONLY", drift[0][2])                     # testin okuduğu değişken dağıtımın değil
        p.write(".env.example", "DATABASE_URL=x\nSTRIPE_KEY=\nREDIS_URL=\n")
        self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P11"])
        p.write("backend/arch/runtime.yaml", 'processes: {}\njobs: []\nschedules:\n  - {name: "nightly", runs: "X.y"}\n')
        p.write("deploy/docker/compose.production.yaml", "services:\n  api:\n    command: python -m app.main http\n")
        drift = [w for w in p.deploy_rows()[1] if w[0] == "P11"]
        self.assertEqual([w[1] for w in drift], ["deploy/docker/compose.production.yaml"], drift)
        self.assertIn("worker", drift[0][2])
        p.write("deploy/docker/compose.production.yaml", "services:\n  api:\n    command: python -m app.main http\n"
                "  worker:\n    command: python -m app.main worker\n")
        self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P11"])

    def test_drift_reads_only_real_env_reads_and_worker_services(self):
        """İnceleyicilerin denediği yanlış uyarılar ve kaçanlar (P11)."""
        p = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        p.write("backend/src/app/config/settings.py",
                'import os\nfrom os import environ, getenv\n"""os.environ["IN_DOCSTRING"]"""\n# os.environ["IN_COMMENT"]\n'
                'os.environ["WRITTEN"] = "1"\nA = getenv("FROM_IMPORT")\nB = "FLAG" in os.environ\nC = environ["PLAIN"]\n'
                'D = os.environ.get("HOME")\nE = os.getenv("CI")\n')
        p.write("backend/src/app/interface/http/wsgi.py",
                'def ip(request, environ, config):\n    return request.environ.get("REMOTE_ADDR"), request.environ["HTTP_HOST"], '
                'environ["REQUEST_METHOD"], config.getenv("CONFIG_ONLY")\n')
        p.write("backend/src/app/config/extra.py", 'import os\nT = os.environ.pop("POPPED", None)\n')
        p.write("backend/src/app/config/alias.py", 'import os as _os\nfrom os import environ as env, getenv as ge\n'
                'A = _os.environ["ALIAS_MOD"]\nB = env["ALIAS_ENV"]\nC = ge("ALIAS_GETENV")\n')
        p.write("backend/src/app/conftest.py", 'import os\nX = os.environ["CONFTEST_ONLY"]\n')
        p.write("backend/src/app/features/test_inline.py", 'import os\nX = os.environ["INLINE_TEST"]\n')
        p.write("node_modules/pkg/.env.example", "DATABASE_URL=x\n")
        p.write("deploy/.env.example", "PLAIN=\n")
        drift = [w for w in p.deploy_rows()[1] if w[0] == "P11"]
        self.assertEqual(len(drift), 1, drift)
        self.assertEqual(drift[0][1], "deploy/.env.example")            # deploy/ altındaki örnek dosya da okunur
        self.assertIn("ALIAS_ENV, ALIAS_GETENV, ALIAS_MOD, FLAG, FROM_IMPORT, POPPED", drift[0][2])
        for name in ("REMOTE_ADDR", "HTTP_HOST", "REQUEST_METHOD", "CONFIG_ONLY", "IN_DOCSTRING", "IN_COMMENT", "WRITTEN", "CONFTEST_ONLY", "INLINE_TEST", "PLAIN", "HOME", "CI"):
            self.assertNotIn(name, drift[0][2])
        p.write("deploy/.env.example", "PLAIN=\nFLAG=\nFROM_IMPORT=\nPOPPED=\nALIAS_ENV=\nALIAS_GETENV=\nALIAS_MOD=\n")
        p.write("arch/runtime.yaml", 'jobs:\n  - {name: "x", runs: "X.y"}\nschedules: []\n')
        for compose in ("services:\n  api:\n    command: gunicorn --worker-class uvicorn.workers.UvicornWorker app\n",
                        "services:\n  api:  # worker sonra\n    command: python -m app.main http\n"):
            p.write("deploy/docker/compose.yaml", compose)
            self.assertTrue([w for w in p.deploy_rows()[1] if w[0] == "P11"], compose)
        for compose in ("services:\n  jobs:\n    command: [python, -m, app.main, worker]\n",
                        "services:\n  jobs:\n    command: python -m app.worker\n",
                        "services:\n  celery-worker:\n    command: arq app.tasks.Settings\n"):
            p.write("deploy/docker/compose.yaml", compose)
            self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P11"], compose)

    def test_db_roles_check_follows_the_real_wiring(self):
        """P10: rol betiği compose'daki postgres servisine bağlanmalı; göç adresini env.py okuyorsa göç komutu tek başına
        uyarılmaz; rolleri ilk göç kuran proje de geçer; bağımlılık klasöründeki örnek dosya sayılmaz."""
        p = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        (p.root / "backend").mkdir(exist_ok=True)
        p.cli("deploy-init", "single", "--app", "backend")
        p.write("node_modules/pkg/.env.example", "DATABASE_URL=x\n")
        self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P10"])
        for image in ("postgres:16", "postgis/postgis:16-3.4", "pgvector/pgvector:pg16"):
            p.write("deploy/docker/compose.yaml", f"services:\n  db:\n    image: {image}\n")
            rows = [w for w in p.deploy_rows()[1] if w[0] == "P10"]
            self.assertTrue(any("docker-entrypoint-initdb.d" in w[2] for w in rows), image)
        p.write("deploy/docker/compose.yaml", "services:\n  db:\n    image: postgres:16\n    volumes:\n"
                "      - ../data/postgres/initdb:/docker-entrypoint-initdb.d:ro\n")
        self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P10"])
        p.write("backend/Dockerfile", "FROM python:3.13\nCMD alembic upgrade head && python -m app.main http\n")
        self.assertTrue([w for w in p.deploy_rows()[1] if w[0] == "P10"])
        p.write("backend/src/app/infra/database/migrations/env.py", 'import os\nURL = os.environ["MIGRATION_DATABASE_URL"]\n')
        self.assertFalse([w for w in p.deploy_rows()[1] if w[0] == "P10"])
        q = Proj("deploy:\n  scenario: single\n  apps: [backend]\n")
        q.write("backend/src/app/infra/database/migrations/versions/0001_roles.py", 'def upgrade():\n    op.execute("CREATE ROLE app")\n')
        self.assertFalse([w for w in q.deploy_rows()[1] if w[0] == "P10" and "rol" in w[2]])

    def test_roles_script_is_valid_bash_and_rerunnable(self):
        """Betik postgres:16'da iki kez koşturularak denendi (ikinci koşu hata vermez, var olan tablolar da yetki alır)."""
        res = subprocess.run(["bash", "-n"], input=dm.ROLES_SCRIPT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        for word in ("\\gexec", "WHERE NOT EXISTS", "ON ALL TABLES", "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
                     "OWNER TO %I", "GRANT CREATE ON DATABASE", "MATERIALIZED VIEW", "typtype = 'e'"):   # var olan nesneler göç rolüne geçer
            self.assertIn(word, dm.ROLES_SCRIPT)

    def test_invalid_block_is_one_error_and_not_a_crash(self):
        p = Proj("deploy:\n  scenario: huge\n")
        errors, _ = p.deploy_rows()
        self.assertEqual([e[0] for e in errors], ["P9"])
        self.assertEqual(p.cli("anchor").returncode, 0)

    def test_path_problems_cover_deploy_paths(self):
        p = Proj("deploy:\n  scenario: local-prod\n")
        self.assertEqual(lay.path_problems(p.root, p.root / "deploy/docker/compose.production.yaml"), [])
        self.assertIn("[P3]", lay.path_problems(p.root, p.root / "deploy/docker/compose.staging.yaml")[0])
        self.assertIn("[P4]", lay.path_problems(p.root, p.root / "deploy/.env")[0])
        q = Proj()
        self.assertEqual(lay.path_problems(q.root, q.root / "deploy/anything.txt"), [])


class InitAndReportTests(unittest.TestCase):
    def test_init_dry_run_writes_nothing(self):
        p = Proj()
        before = (p.root / "arch/architecture.yaml").read_text()
        res = p.cli("deploy-init", "staged", "--edge", "nginx", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("yazılacak", res.stdout)
        self.assertEqual((p.root / "arch/architecture.yaml").read_text(), before)
        self.assertFalse((p.root / "deploy").exists())

    def test_init_never_overwrites_and_skips_incoming_moves(self):
        p = Proj()
        p.write("deploy/README.md", "elle yazıldı\n")
        p.write("deploy/scripts/dev/start-test-services.sh", "echo eski\n")
        p.write("deploy/nginx/nginx.conf", "events {}\n")
        p.write("backend/pyproject.toml", "[project]\nname='b'\n")
        p.write("backend/Dockerfile.prod", "FROM x\n")
        res = p.cli("deploy-init", "local-prod", "--edge", "nginx")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((p.root / "deploy/README.md").read_text(), "elle yazıldı\n")
        self.assertFalse((p.root / "deploy/scripts/dev/start-services.sh").exists())
        self.assertFalse((p.root / "deploy/edge/nginx/nginx.conf").exists())
        self.assertFalse((p.root / "backend/Dockerfile").exists())
        self.assertIn("taşınınca gelir: deploy/scripts/dev/start-test-services.sh -> deploy/scripts/dev/start-services.sh", res.stdout)
        self.assertIn("Dockerfile.prod", res.stdout)
        self.assertIn("apps: [backend]", (p.root / "arch/architecture.yaml").read_text())
        again = p.cli("deploy-init", "local-prod", "--edge", "nginx")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((p.root / "arch/architecture.yaml").read_text().count("\ndeploy:"), 1)

    def test_init_rejects_impossible_environment(self):
        p = Proj()
        res = p.cli("deploy-init", "local-prod", "--env", "qa")
        self.assertEqual(res.returncode, 2)
        self.assertIn("qa", res.stderr)

    def test_report_lists_status_commands_and_moves(self):
        p = Proj("deploy:\n  scenario: local-prod\n  edge: [nginx]\n")
        p.write("deploy/docker/compose.production.yaml", "services: {}\n")
        p.write("deploy/postgres/init.sql", "select 1;\n")
        out = p.cli("deploy").stdout
        self.assertIn("deploy: local-prod", out)
        self.assertIn("✓ deploy/docker/compose.production.yaml", out)
        self.assertIn("✗ deploy/docker/compose.development.yaml", out)
        self.assertIn("docker compose --env-file .env.example -f deploy/docker/compose.production.yaml config --quiet", out)
        self.assertIn("[P2] deploy/postgres/init.sql", out)
        self.assertIn("deploy/postgres/ -> deploy/data/", out)
        bare = Proj()
        bare.write("deploy/docker-compose.yml", "services: {}\n")
        out = bare.cli("deploy").stdout
        self.assertIn("tahmin: single", out)
        self.assertIn("deploy/docker-compose.yml -> deploy/docker/compose.yaml", out)


class DeployerGuardTests(unittest.TestCase):
    def allowed(self, cmd):
        return guard.decide({"agent_type": "nightshift:deployer", "cwd": "/p/dl-wt/W-0001", "tool_input": {"command": cmd}}, extra=set())[0]

    def test_validators_open_servers_closed(self):
        nightshift_bin = str(PKG / "bin" / "nightshift")
        for cmd in ("docker compose --env-file .env.example -f deploy/docker/compose.production.yaml config --quiet",
                    "shellcheck deploy/scripts/dev/start-services.sh", "nightshift layout deploy", "nightshift report W-0001 --role writer",
                    f"python3 {nightshift_bin} layout check", "bash -n deploy/scripts/dev/start-dev.sh", "cat .env.example", "grep -r KEY deploy"):
            self.assertTrue(self.allowed(cmd), cmd)
        for cmd in ("docker compose -f deploy/docker/compose.development.yaml up -d postgres", "nginx -t -c /w/deploy/edge/nginx/nginx.conf",
                    "docker compose -f deploy/docker/compose.staging.yaml config", "ssh deploy@host", "cat .env", "cat .env*",
                    "bash deploy/scripts/server/deploy-release.sh", "bash -n +n x.sh", "nightshift layout deploy-init staged",
                    "gh workflow run production.yml", "git push", "DOCKER_HOST=ssh://h docker compose -f compose.yaml ps",
                    "python3 -c \"x\"/nightshift status", "git -c alias.x='!sh' x", "cat /p/proj/.env", "cat .{env,}", "nightshift report W-0001 --role writer --role reviewer"):
            self.assertFalse(self.allowed(cmd), cmd)

    def test_read_guard_blocks_secrets_for_deployer_and_env_for_every_agent(self):
        rg = load("guard_read_deploy", "scripts/guard_read.py")
        dec = lambda agent, tool, inp: rg.decide({"agent_type": agent, "cwd": "/p/dl-wt/W-0001", "tool_name": tool, "tool_input": inp})[0]
        self.assertFalse(dec("nightshift:deployer", "Read", {"file_path": "/p/proj/.env"}))
        self.assertFalse(dec("nightshift:deployer", "Grep", {"pattern": "K", "path": "/tmp"}))
        self.assertTrue(dec("nightshift:deployer", "Grep", {"pattern": "K", "path": "/p/dl-wt/W-0001/deploy"}))
        self.assertFalse(dec("nightshift:writer", "Read", {"file_path": "/w/.env"}))          # 0.8.3: nightshift env
        self.assertTrue(dec("nightshift:writer", "Read", {"file_path": "/w/src/a.py"}))
        hooks = json.loads((PKG / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"]
        self.assertTrue(any(h["matcher"] == "Read|Grep|Glob" and "guard_read.py" in h["hooks"][0]["command"] for h in hooks))

    def test_scope_kind(self):
        for rel in ("deploy/x.sh", ".github/workflows/x.yml", "backend/Dockerfile", "frontend/Dockerfile.prod", ".dockerignore", ".env.example", "backend/.env.example"):
            self.assertTrue(dm.is_deploy_file(rel), rel)
        for rel in ("deploy/.env", "deploy/.env.production", "src/Dockerfile.py", "src/app.py", ".env", "backend/.env.local", "src/Dockerfiles.py"):
            self.assertFalse(dm.is_deploy_file(rel), rel)

    def test_self_tests_pass(self):
        for script in ("guard_bash.py", "guard_scope.py", "guard_read.py"):
            res = subprocess.run([sys.executable, str(PKG / "scripts" / script), "--self-test"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class TextTests(unittest.TestCase):
    def test_deployer_agent_and_routing(self):
        agent = (PKG / "agents" / "deployer.md").read_text()
        tools = next(line for line in agent.splitlines() if line.startswith("tools:"))
        self.assertIn("mcp__plugin_nightshift_context7__*", tools)
        for must in ("--role writer", "nightshift layout deploy", "config --quiet", "nginx -t", "ingress validate", "extends",
                     "docs.docker.com", "nginx.org", "developers.cloudflare.com", "docs.github.com", "shellcheck", "nightshift:todo"):
            self.assertIn(must, agent, must)
        self.assertIn("nightshift:deployer", (PKG / "skills/start/SKILL.md").read_text())
        shape = (PKG / "skills/shape/SKILL.md").read_text()
        for must in ("## Dağıtım senaryosu", "nightshift layout deploy-init", "--dry-run", "reversible: true"):
            self.assertIn(must, shape, must)
        self.assertIn("nightshift layout deploy", (PKG / "skills/discover/SKILL.md").read_text())
        std = (PKG / "standards/deploy/README.md").read_text()
        for code in ("P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9"):
            self.assertIn(f"| {code} |", std)
        ctx = load("session_ctx_deploy", "scripts/session_context.py").table()
        self.assertIn("nightshift layout deploy-init", ctx)


LEGACY = {"deploy/docker-compose.yml": "services: {}\n", "deploy/docker-compose.prod.yml": "services: {}\n",
          "deploy/nginx/nginx.conf": "x\n", "deploy/nginx/conf.d/default.conf": "x\n",
          "deploy/scripts/Deploy_Prod.sh": "x\n", ".github/workflows/ci.yml": "x\n", "backend/Dockerfile": "FROM x\n"}


def legacy() -> Proj:
    p = Proj()
    for rel, text in LEGACY.items():
        p.write(rel, text)
    return p


def apply_moves(p: Proj) -> None:
    """nightshift layout deploy'un önerdiği taşımaları olduğu gibi uygular (geliştiricinin yapacağı gibi)."""
    out = p.cli("deploy").stdout
    rows = out.split("taşıma önerileri", 1)[1].split("önerilemeyen", 1)[0].splitlines()[1:] if "taşıma önerileri" in out else []
    for row in rows:
        if " -> " not in row:
            break   # "uygulamak için" komutları
        old, _, new = row.strip().partition(" -> ")
        new = new.split("  (")[0]
        (p.root / new.rstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "mv", old.rstrip("/"), new.rstrip("/")], cwd=p.root, check=True, capture_output=True)


class FollowSuggestionsTests(unittest.TestCase):
    """Geliştirici denemesi: önerileri izleyen kişi temiz denetime varmalı (tek tur)."""

    def run_scenario(self, scenario: str, *flags: str):
        p = legacy()
        subprocess.run(["git", "add", "-A"], cwd=p.root, check=True)
        res = p.cli("deploy-init", scenario, "--app", "backend", *flags)
        self.assertEqual(res.returncode, 0, res.stderr)
        apply_moves(p)
        return p, p.deploy_rows()

    def test_local_prod_and_staged_are_clean_after_one_round(self):
        for scenario, flags in (("local-prod", ()), ("staged", ("--edge", "nginx", "--monitoring"))):
            with self.subTest(scenario=scenario):
                p, (errors, warns) = self.run_scenario(scenario, *flags)
                self.assertEqual(errors, [])
                self.assertTrue(all(w[0] in ("P8",) for w in warns), warns)
                self.assertTrue((p.root / "deploy/docker/compose.development.yaml").read_text().startswith("services"))
                self.assertTrue((p.root / "deploy/edge/nginx/conf.d/default.conf").is_file())   # iç içe nginx/nginx değil
                self.assertTrue((p.root / "deploy/scripts/server/deploy-prod.sh").is_file())
                self.assertTrue((p.root / ".github/workflows/test.yml").is_file())

    def test_single_leaves_only_the_merge_decision(self):
        p, (errors, _) = self.run_scenario("single")
        self.assertEqual([(e[0], e[1]) for e in errors], [("P2", "deploy/docker-compose.prod.yml")])
        self.assertIn("birleştirilir", errors[0][2])

    def test_edge_detected_and_guess_reads_legacy_names(self):
        p = legacy()
        self.assertIn("tahmin: local-prod", p.cli("deploy").stdout)
        out = p.cli("deploy-init", "local-prod", "--app", "backend", "--dry-run").stdout
        self.assertIn("edge: [nginx]", out)
        self.assertIn("yeni blok:", out)

    def test_unchanged_block_and_missing_app(self):
        p = legacy()
        p.cli("deploy-init", "local-prod", "--app", "backend")
        self.assertIn("değişmiyor", p.cli("deploy-init", "local-prod", "--dry-run").stdout)
        res = p.cli("deploy-init", "local-prod", "--app", "nope", "--dry-run")
        self.assertEqual(res.returncode, 2)
        self.assertIn("klasörü yok", res.stderr)

    def test_scenario_change_lists_what_breaks(self):
        p = Proj("deploy:\n  scenario: single\n")
        p.write("deploy/docker/compose.yaml", "services: {}\n")
        out = p.cli("deploy-init", "staged", "--dry-run").stdout
        self.assertIn("compose.yaml bölünecek", out)
        self.assertIn("yerinde olmayan", out)

    def test_secret_anywhere_and_workflow_envs(self):
        p = Proj("deploy:\n  scenario: local-prod\n")
        p.write(".env")
        p.write("backend/.env.local")
        p.write(".env.example")
        p.write(".github/workflows/staging.yml")
        p.write(".github/workflows/codeql.yml")
        errors, _ = p.deploy_rows()
        self.assertEqual({e[1] for e in errors if e[0] == "P4"}, {".env", "backend/.env.local"})
        self.assertIn(("P3", ".github/workflows/staging.yml"), {(e[0], e[1]) for e in errors})
        self.assertNotIn(".github/workflows/codeql.yml", {e[1] for e in errors})
        (p.root / ".gitignore").write_text(".env\n")
        self.assertNotIn(".env", {e[1] for e in p.deploy_rows()[0] if e[0] == "P4"})

    def test_workflows_alone_do_not_warn_without_block(self):
        p = Proj()
        p.write(".github/workflows/ci.yml")
        self.assertEqual(p.deploy_rows(), ([], []))

    def test_shrink_flags_staged_only_workflows_and_tracked_secret(self):
        p = Proj("deploy:\n  scenario: single\n")
        p.write(".github/workflows/deploy.yml")
        p.write(".github/workflows/production.yml")
        p.write(".env")
        (p.root / ".gitignore").write_text(".env\n")
        subprocess.run(["git", "add", "-f", ".env"], cwd=p.root, check=True)
        errors, _ = p.deploy_rows()
        got = {(e[0], e[1]) for e in errors}
        self.assertIn(("P3", ".github/workflows/deploy.yml"), got)
        self.assertIn(("P3", ".github/workflows/production.yml"), got)
        self.assertIn("git rm --cached .env", next(e[2] for e in errors if e[0] == "P4"))

    def test_move_commands_create_folders(self):
        p = legacy()
        p.cli("deploy-init", "local-prod", "--app", "backend")
        out = p.cli("deploy").stdout
        self.assertIn("mkdir -p deploy/docker && git mv deploy/docker-compose.yml deploy/docker/compose.development.yaml", out)
        p.write("frontend/Dockerfile", "FROM x\n")
        self.assertIn("listede olmayan: frontend", p.cli("deploy-init", "local-prod", "--app", "backend", "--dry-run").stdout)

    def test_script_names_get_group_and_kebab_target(self):
        self.assertEqual(dm.suggest("scripts/Deploy_Prod.sh"), "scripts/server/deploy-prod.sh")
        self.assertEqual(dm.suggest("scripts/dev/StartAll.sh"), "scripts/dev/start-all.sh")
        self.assertIsNone(dm.suggest("scripts/mystery.sh"))

    def test_compose_suggestion_follows_scenario(self):
        single, staged = dm.parse_spec({"scenario": "single"}), dm.parse_spec({"scenario": "staged"})
        self.assertEqual(dm.suggest("docker-compose.yml", single), "docker/compose.yaml")
        self.assertEqual(dm.suggest("docker-compose.yml", staged), "docker/compose.development.yaml")
        self.assertIsNone(dm.suggest("docker-compose.prod.yml", single))
        self.assertIsNone(dm.suggest("docker/compose.yaml", staged))   # bölünür, taşınmaz

    def test_skeletons_validate(self):
        spec = dm.parse_spec({"scenario": "staged"})
        self.assertIn("services: {}", dm.skeleton("deploy/docker/compose.qa.yaml", spec))
        wf = dm.skeleton(".github/workflows/production.yml", spec)
        self.assertIn("on: workflow_dispatch", wf)
        self.assertIn("on: workflow_call", dm.skeleton(".github/workflows/deploy.yml", spec))
        self.assertIn(dm.TODO, wf)
        self.assertIn("http_status:404", dm.skeleton("deploy/edge/cloudflare/tunnel.qa.yaml", spec))


class ReviewFindingsTests(unittest.TestCase):
    def test_workflow_skeleton_run_is_quoted(self):
        wf = dm.skeleton(".github/workflows/production.yml", dm.parse_spec({"scenario": "staged"}))
        run = next(l for l in wf.splitlines() if "- run:" in l)
        self.assertTrue(run.split("- run: ", 1)[1].startswith('"'))

    def test_compose_port_forms(self):
        y = ("services:\n  pg:\n    image: postgres:16  # pinned\n    ports:\n    - 5432:5432  # pg\n"
             "  db: {image: \"mysql:8\", ports: [\"3306:3306\"]}\n"
             "  api:\n    ports:\n      - published: 8020\n        target: 8000\n      - 8000-8010:80\n")
        by = {s["name"]: s for s in dm.services_in(y)}
        self.assertEqual((by["pg"]["image"], by["pg"]["ports"]), ("postgres:16", [("5432", "5432")]))
        self.assertEqual((by["db"]["image"], by["db"]["ports"]), ("mysql:8", [("3306", "3306")]))
        self.assertEqual(by["api"]["ports"], [("8020", "8000")])

    def test_no_workflow_move_into_an_error(self):
        p = Proj("deploy:\n  scenario: local-prod\n")
        p.write(".github/workflows/stage.yml")
        spec = dm.parse_spec({"scenario": "local-prod"})
        self.assertEqual(dm.moves(p.root, spec), [])

    def test_kebab_keeps_turkish_letters_readable(self):
        self.assertEqual(dm.kebab("Başla_Şimdi.sh"), "basla-simdi.sh")
        self.assertIsNone(dm.suggest("scripts/___.sh"))


class ServicesTests(unittest.TestCase):
    def test_ci_and_compose_services_and_start_script(self):
        p = Proj()
        p.write(".github/workflows/test.yml", "jobs:\n  t:\n    services:\n      postgres:\n        image: postgres:16@sha256:ab\n"
                "        ports: [\"55442:5432\"]\n    steps:\n      - run: x\n")
        p.write("deploy/docker/compose.development.yaml", "services:\n  redis:\n    image: redis:7\n    ports:\n"
                "      - \"127.0.0.1:${REDIS_PORT:-56389}:6379\"\n  app:\n    build: .\n")
        p.write("deploy/scripts/dev/start-test-services.sh", "docker compose -f x up -d postgres redis\n")
        services, scripts = dm.test_services(p.root)
        by = {s["name"]: s for s in services}
        self.assertEqual(by["postgres"]["ports"], [("55442", "5432")])
        self.assertEqual(by["postgres"]["image"], "postgres:16")
        self.assertEqual(by["redis"]["ports"], [("56389", "6379")])
        self.assertEqual(by["postgres"]["sources"], [".github/workflows/test.yml:4"])
        self.assertEqual(scripts, [{"script": "deploy/scripts/dev/start-test-services.sh", "starts": ["postgres", "redis"]}])
        hint = lay.env_hint(p.root, ["localhost:56389", "localhost:9999"])
        self.assertIn("-> redis (deploy/docker/compose.development.yaml:2)", hint[0])
        self.assertIn("bulunamadı", hint[1])
        self.assertIn("start-test-services.sh", hint[2])
        self.assertNotIn("PostgreSQL", "\n".join(hint))


if __name__ == "__main__":
    unittest.main()
