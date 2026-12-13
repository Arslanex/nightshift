"""nightshift discover testleri: kök bulma, rol, alan gruplama (standart ve standart dışı yapı), soru/cevap, finalize, önbellek.
Çalıştır: python3 -m unittest discover tests"""
import importlib.util
import json
import os
import sys
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("discover_t", PKG / "scripts" / "discover.py")
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)
DOWNLOADER = PKG / "examples" / "projects" / "downloader"


def dc_layout():
    spec_l = importlib.util.spec_from_file_location("layout_t", PKG / "scripts" / "layout.py")
    mod = importlib.util.module_from_spec(spec_l)
    spec_l.loader.exec_module(mod)
    return mod


def git_init(root: Path) -> None:
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "i"]):
        subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True)


def run(root: Path, *args) -> int:
    return dc.main(["--project", str(root), *args])


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


FLAT = {  # standart dışı: katman klasörlü düz yapı (routers/services/models), monorepo içinde
    "backend/requirements.txt": "fastapi\nsqlalchemy\n",
    "backend/app/__init__.py": "",
    "backend/app/db.py": "from sqlalchemy.orm import DeclarativeBase\nclass Base(DeclarativeBase):\n    pass\n",
    "backend/app/models/__init__.py": "",
    "backend/app/models/users.py": "from app.db import Base\nclass User(Base):\n    __tablename__ = 'users'\n",
    "backend/app/models/orders.py": "from app.db import Base\nclass Order(Base):\n    __tablename__ = 'orders'\n",
    "backend/app/repositories/__init__.py": "",
    "backend/app/repositories/users.py": "from sqlalchemy import select\nfrom app.models.users import User\nclass UserRepo:\n    async def get(self, i): return select(User)\n",
    "backend/app/repositories/orders.py": "from sqlalchemy import select\nfrom app.models.orders import Order\nclass OrderRepo:\n    async def get(self, i): return select(Order)\n",
    "backend/app/services/__init__.py": "",
    "backend/app/services/users.py": "from app.repositories.users import UserRepo\nclass UserService:\n    def __init__(self, repo: UserRepo): self.repo = repo\n"
                                     "    async def get(self, i):\n        u = await self.repo.get(i)\n        if u is None:\n            raise LookupError('no_user')\n        return u\n",
    "backend/app/services/orders.py": "from app.repositories.orders import OrderRepo\nfrom app.services.users import UserService\nclass OrderService:\n"
                                      "    def __init__(self, repo: OrderRepo, users: UserService): self.repo = repo; self.users = users\n"
                                      "    async def place(self, u):\n        await self.users.get(u)\n        return await self.repo.get(u)\n",
    "backend/app/routers/__init__.py": "",
    "backend/app/routers/users.py": "from fastapi import APIRouter\nfrom app.services.users import UserService\nrouter = APIRouter(prefix='/users')\n"
                                     "@router.get('/{i}')\nasync def get(i: str, svc: UserService):\n    return await svc.get(i)\n",
    "backend/app/routers/orders.py": "from fastapi import APIRouter\nfrom app.services.orders import OrderService\nrouter = APIRouter(prefix='/orders')\n"
                                      "@router.post('')\nasync def place(u: str, svc: OrderService):\n    return await svc.place(u)\n",
    "backend/app/routers/health.py": "from fastapi import APIRouter\nrouter = APIRouter()\n@router.get('/health')\nasync def health():\n    return {}\n",
    "backend/app/cli/manage.py": "import argparse\n",
    "backend/tests/test_users.py": "from app.services.users import UserService\ndef test_get():\n    assert client.get('/orders')\n",
    "frontend/package.json": '{"dependencies": {"react": "18"}}',
    "frontend/src/main.tsx": "export {}\n",
}


class Discover(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def flat(self) -> Path:
        root = Path(self.tmp.name) / "flat"
        for rel, text in FLAT.items():
            write(root, rel, text)
        git_init(root)
        return root

    def test_project_without_package_manifest_is_still_a_candidate(self):
        root = Path(self.tmp.name) / "nomani"
        for rel, text in FLAT.items():
            if not rel.endswith("requirements.txt"):
                write(root, rel, text)
        git_init(root)
        self.assertEqual(run(root, "run"), 0)
        roots = dc.load(root, "roots.json")
        py = [c for c in roots["candidates"] if c["language"] == "python"]
        self.assertEqual([(c["path"], c["kind"]) for c in py], [("backend", "backend")])   # fastapi importtan; cli/manage.py aday değil
        self.assertIn("paket tanımı yok", py[0]["evidence"])
        roots["selected"] = None
        (root / ".claude/discover/roots.json").write_text(json.dumps(roots))
        self.assertEqual(run(root, "root", "backend"), 0)
        run(root, "run")
        self.assertEqual(dc.load(root, "roots.json")["selected"], "backend")    # run seçimi silmez

    def test_standard_project_maps_one_to_one_and_passes_check(self):
        root = Path(self.tmp.name) / "dl"
        shutil.copytree(DOWNLOADER, root, ignore=shutil.ignore_patterns("__pycache__", "architecture.yaml"))
        write(root, "pyproject.toml", '[project]\nname = "dl"\ndependencies = ["fastapi"]\n')
        git_init(root)
        self.assertEqual(run(root, "run"), 0)
        groups = dc.load(root, "groups.json")
        self.assertEqual(groups["containers"], ["features"])
        self.assertEqual(sorted(groups["domains"]), ["downloads", "library"])
        files = {r["path"]: r["role"] for r in dc.load(root, "files.jsonl")}
        self.assertEqual(files["src/app/features/downloads/service.py"], "service")
        self.assertEqual(files["src/app/interface/api/routes/downloads.py"], "entry-http")
        self.assertEqual(groups["assign"]["src/app/interface/api/routes/downloads.py"]["domain"], "downloads")  # import oyu
        mapping = dc.load(root, "mapping.json")
        self.assertTrue(mapping["same_layers"])
        self.assertEqual(dc.load(root, "questions.json"), [])
        self.assertEqual(mapping["check"]["errors"], 0, mapping["check"])

    def test_flat_layered_project_in_monorepo(self):
        root = self.flat()
        roots = dc.stage_roots(root)
        self.assertEqual(roots["selected"], "backend")                   # backend/app/cli/manage.py ayrı uygulama değil
        self.assertEqual(sorted(c["kind"] for c in roots["candidates"]), ["backend", "frontend"])
        self.assertEqual(run(root, "run"), 0)
        groups = dc.load(root, "groups.json")
        self.assertEqual(groups["containers"], [])                         # alan klasörü yok: alanlar dosya adlarından
        self.assertEqual(sorted(groups["domains"]), ["order", "user"])
        a = groups["assign"]
        self.assertEqual(a["backend/app/routers/orders.py"]["domain"], "order")
        self.assertIsNone(a["backend/app/routers/health.py"]["domain"])    # alan sinyali yok: bileşen
        self.assertEqual(groups["owners"]["users"]["owner"], "user")
        asis = dc.load(root, "asis.json")
        self.assertIn("katman klasörlü", asis["style"])
        graph = dc.load(root, "graph.json")
        place = next(r for r in graph["routes"] if r["path"] == "/orders")
        self.assertEqual(place["services"][0]["class"], "OrderService")     # parametre tipinden servis
        rows = {r["from"]: r["to"] for r in dc.load(root, "mapping.json")["rows"]}
        self.assertEqual(rows["routers"], "interface")
        self.assertEqual(rows["services"], "features")
        self.assertFalse(dc.load(root, "mapping.json")["same_layers"])
        self.assertEqual(run(root, "report"), 0)
        flows = (root / ".claude/discover/rapor/akislar/order.md").read_text()
        self.assertIn("servis: `OrderService.place`", flows)
        self.assertIn("`users.get`", flows)

    def test_conflicting_signals_become_a_question_and_answer_resolves_it(self):
        root = self.flat()
        write(root, "backend/app/routers/mixed.py",
              "from fastapi import APIRouter\nfrom app.services.users import UserService\nfrom app.services.orders import OrderService\n"
              "router = APIRouter()\n@router.get('/m')\nasync def m(a: UserService, b: OrderService):\n    return await a.get(1), await b.place(1)\n")
        git_init(root)
        self.assertEqual(run(root, "run"), 0)
        qs = dc.load(root, "questions.json")
        q = next(q for q in qs if q["path"] == "backend/app/routers/mixed.py")
        self.assertEqual(sorted(q["options"]), ["-", "order", "user"])
        self.assertEqual(run(root, "finalize"), 1)                         # açık soru varken kalıcı dosya yazılmaz
        self.assertEqual(run(root, "answer", q["id"], "order", "--why", "test: sipariş ekranı"), 0)
        run(root, "run", "S4")
        self.assertEqual(dc.load(root, "groups.json")["assign"]["backend/app/routers/mixed.py"]["domain"], "order")
        for other in dc.load(root, "questions.json"):
            if other["path"] not in json.loads((root / ".claude/discover/answers.json").read_text()):
                run(root, "answer", other["id"], other["options"][0], "--why", "test")
        self.assertEqual(run(root, "finalize"), 1)                         # S4'e kadar koşu eşlemeyi yenilemedi: bayat
        self.assertEqual(run(root, "run"), 0)
        self.assertEqual(run(root, "finalize"), 0)
        self.assertTrue((root / ".claude/ownership.yaml").exists())               # risk alanları taslağı keşifle gelir
        self.assertTrue((root / "arch/architecture.yaml").exists())
        self.assertFalse((root / ".claude/discover").exists())             # geçici notlar silindi
        dec = (root / "arch/decisions.yaml").read_text()                    # cevaplar gerekçeleriyle kalıcı
        self.assertIn('subject: "backend/app/routers/mixed.py", choice: "order", why: "test: sipariş ekranı"', dec)
        # yeniden keşif kararı önceki cevap sayar: soru tekrar sorulmaz
        (root / "arch/architecture.yaml").rename(root / "old.yaml")
        self.assertEqual(run(root, "run"), 0)
        self.assertEqual([q for q in dc.load(root, "questions.json") if q["path"] == "backend/app/routers/mixed.py"
                          and q["path"] not in dc.load_answers(root)], [])
        self.assertEqual(dc.load(root, "groups.json")["assign"]["backend/app/routers/mixed.py"]["domain"], "order")

    def test_rediscovery_keeps_decision_rows_it_did_not_write(self):
        """Yeniden keşif başka biçimli, yerine geçmiş ve aynı konulu karar satırlarını silmez; yalnız kendi cevabını ekler."""
        root = Path(self.tmp.name) / "dec"
        dec = root / "arch/decisions.yaml"
        dec.parent.mkdir(parents=True)
        body = ("# elle\n---\ndecisions:\n"
                "  - {subject: Veritabanı, choice: PostgreSQL, why: shape, reversible: false}\n"
                "  - {subject: \"İndirici\", choice: \"eski\", status: superseded, superseded_by: Çekici, packages: [features/downloads]}\n"
                "  - {subject: \"İndirici\", choice: \"Çekici\", why: \"yeni\"}\n"
                "  - subject: Kimlik\n    choice: yerel\n    why: blok biçim\n"
                "  - {subject: \"c.py\", reversible: false, status: open}\n"
                "  - {subject: \"a.py\", choice: \"eski\", why: \"x\", date: \"2026-01-01\", by: \"kullanıcı\", source: \"discover\"}\n"
                "version: 1\n")
        dec.write_text(body)
        ans = dc.load_answers(root)
        self.assertEqual(ans["İndirici"]["choice"], "Çekici")             # yerine geçen satır cevap sayılmaz
        self.assertEqual(ans["Kimlik"]["choice"], "yerel")                # blok biçim de okunur
        self.assertNotIn("c.py", ans)                                      # seçimi olmayan açık karar cevap değil
        _, added, warn = dc.write_decisions(root, {**ans, "a.py": {"choice": "yeni", "why": "y"}, "b.py": {"choice": "order", "why": "z"},
                                                   "Kimlik": {"choice": "oauth", "why": "w"}}, "2026-12-12")
        self.assertEqual(added, 3)
        self.assertEqual(warn, ["aynı konuda başka bir etkin karar var: Kimlik; eskisini status: superseded yap (açıksa kapat)"])
        text = dec.read_text()
        for line in body.splitlines():
            if "a.py" not in line:
                self.assertIn(line, text)
        self.assertNotIn('choice: "eski", why: "x"', text)               # kendi önceki satırı yenilendi
        self.assertIn('{subject: "a.py", choice: "yeni"', text)
        self.assertIn('{subject: "b.py", choice: "order", why: "z", date: "2026-12-12", by: "kullanıcı", source: "discover", id: "D-0002"}', text)
        self.assertLess(text.index('"b.py"'), text.index("version: 1"))   # liste içine eklendi
        rows = dc.decision_rows(root)
        self.assertEqual(len(rows), 8)
        self.assertIn(("İndirici", "superseded"), {(d["subject"], d.get("status")) for d in rows})
        dc.write_decisions(root, dc.load_answers(root), "2026-12-12")     # yalnız eski cevaplar: dosya değişmez
        self.assertEqual(dec.read_text(), text)
        dec.write_text('decisions:\n  - {subject: "a.py", choice: "eski", source: "discover", status: superseded, id: "D-0001"}\n'
                       '  - {subject: "b.py", choice: "o", why: "x", source: "discover", id: "D-0002", resources: [mail]}\n')
        dc.write_decisions(root, {"a.py": {"choice": "yeni", "why": "y"}, "b.py": {"choice": "p", "why": "z"}}, "2026-12-12")
        text = dec.read_text()                                             # yerine geçen satırın kimliği alınmaz
        self.assertIn('{subject: "a.py", choice: "yeni", why: "y", date: "2026-12-12", by: "kullanıcı", source: "discover", id: "D-0003"}', text)
        self.assertIn('choice: "p", why: "z", date: "2026-12-12", by: "kullanıcı", source: "discover", resources: ["mail"], id: "D-0002"}', text)
        dec.write_text('decisions:\n  - {subject: "m.py", choice: "order", why: "eski", source: "discover"}\n'
                       '  - subject: blok\n    why: |\n      user id: değil\n')
        lay = dc._layout()
        new, _ = lay.decisions().assign_ids(dec.read_text(), lay.NIGHTSHIFT.parse_yaml)   # önce migrate'in kimlik adımı
        dec.write_text(new)
        self.assertIn("    id: D-0002\n", new)                               # blok içi metindeki id: alan sayılmaz
        dc.write_decisions(root, {"m.py": {"choice": "billing", "why": "yeni"}}, "2026-12-12")
        text = dec.read_text()                                             # migrate'ten sonra da yerinde yenilenir
        self.assertEqual(text.count('"m.py"'), 1)
        self.assertIn('choice: "billing", why: "yeni", date: "2026-12-12", by: "kullanıcı", source: "discover", id: "D-0001"}', text)
        flow = "decisions: [{subject: x, choice: y}]\n"                   # tek satırlık dolu liste: dokunmadan reddeder
        dec.write_text(flow)
        with self.assertRaises(dc.DecisionsError):
            dc.write_decisions(root, {"d.py": {"choice": "z", "why": "w"}}, "2026-12-12")
        self.assertEqual(dec.read_text(), flow)
        dec.write_text(flow + "decisions:\n  - {subject: z, choice: w}\n")  # yinelenen anahtar sessizce okunmaz
        self.assertEqual(dc.decision_rows(root), [])

    def test_shared_table_answer_is_kept_and_late_answer_needs_a_rerun(self):
        root = self.flat()
        write(root, "backend/app/models/journal.py", "from app.db import Base\nclass Journal(Base):\n    __tablename__ = 'journal'\n")
        for name, cls in (("users", "UserRepo"), ("orders", "OrderRepo")):
            path = root / f"backend/app/repositories/{name}.py"
            path.write_text("from app.models.journal import Journal\n" + path.read_text())
        git_init(root)
        self.assertEqual(run(root, "run"), 0)
        q = next((q for q in dc.load(root, "questions.json") if q["path"] == "table:journal"), None)
        self.assertIsNotNone(q, dc.load(root, "questions.json"))
        for other in dc.load(root, "questions.json"):
            run(root, "answer", other["id"], "-" if other is q or other["path"] == "table:journal" else other["options"][0], "--why", "test")
        os.utime(root / ".claude/discover/answers.json")
        self.assertTrue(dc.stale_after_answers(root))
        self.assertEqual(run(root, "finalize"), 1)                          # cevaplar koşuya girmeden kalıcı dosya yazılmaz
        self.assertEqual(run(root, "run"), 0)
        self.assertFalse(dc.stale_after_answers(root))
        self.assertEqual([x for x in dc.load(root, "questions.json") if x["path"] == "table:journal"], [])   # "-" cevabı soruyu kapatır
        self.assertEqual(run(root, "finalize"), 0)

    def test_nonstandard_project_is_documented_as_mapped_and_tools_work(self):
        root = self.flat()
        self.assertEqual(run(root, "run"), 0)
        self.assertEqual(run(root, "finalize"), 0)
        arch = (root / "arch/architecture.yaml").read_text()
        self.assertIn("layout: mapped", arch)
        self.assertIn("services/orders.py features/order/service.py", arch)
        self.assertIn("services/{name}.py features/{name}/service.py", arch)   # yeni dosyalar da kalıba düşer
        self.assertTrue((root / "arch/flows/order/order.yaml").exists())              # akışlar kalıcı, feature klasörü yok
        self.assertTrue((root / "arch/baseline.json").exists())
        order = (root / "arch/flows/order/order.yaml").read_text()
        self.assertIn("place:\n  entry: POST /orders\n  service: OrderService.place", order)   # girişten aşağı
        self.assertIn('    - {call: "UserService.get", uses: "features/user"}\n    - {call: "OrderRepo.get", uses: "infra/database:order"}', order)
        entries = (root / "arch/entries.yaml").read_text()                       # türetilenler de yazıldı
        self.assertIn('at: "POST /orders", code: "backend/app/routers/orders.py:5", auth: "public", flow: "order.order.place"', entries)
        self.assertIn("http 3", entries)
        self.assertIn("kök: {files: 1, tests: 1}", (root / "arch/tests.yaml").read_text())
        self.assertTrue((root / "arch/auth.yaml").exists() and (root / "arch/runtime.yaml").exists())
        lay = dc_layout()
        errors, warns = lay.check(root)
        self.assertEqual(errors, [])                                             # bugünkü ihlaller dondu
        self.assertTrue(any(w[0] == "UY" and "standart dışı" in w[2] for w in warns))   # uyum bayrağı
        cfg = lay.load(root)
        am = lay.archmap()
        proj = am.Project(cfg, lay.list_files(cfg))
        self.assertEqual(cfg.show("\n".join(am.find(proj, "OrderService"))).split()[1], "services/orders.py:3")   # gerçek yol
        self.assertIn("OrderService", "\n".join(am.api(proj, "features/order")))
        rows = dict((a, b) for a, b, _ in proj.evaluate(proj.flow("user.user.get")))
        self.assertTrue(all(v is not False for v in rows.values()), rows)       # giriş, servis, adım, test eşlendi
        self.assertEqual(rows["dal ok"], True)
        # yeni ihlal engellenir: features -> interface
        write(root, "backend/app/services/payments.py", "from app.routers.orders import router\n")
        errors, _ = lay.check(root)
        self.assertTrue(any(e[0] == "B1" for e in errors), errors)
        res = subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", "check"], cwd=root,
                             env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}, capture_output=True, text=True)
        line = next(l for l in res.stdout.splitlines() if l.startswith("HATA   [B1]"))
        shown = line.split("] ", 1)[1].split(":", 1)[0]
        self.assertTrue((root / shown).is_file(), line)                          # yazılan yol kökten açılır
        # yeni dosya projenin düzenine uymalı
        self.assertTrue(lay.path_problems(root, root / "backend/app/helpers/x.py"))
        self.assertFalse([p for p in lay.path_problems(root, root / "backend/app/services/user.py") if "kalıba" in p])

    def test_inventory_is_cached_by_content(self):
        root = self.flat()
        run(root, "run", "S1")
        self.assertEqual(dc.load(root, "inventory.json")["parsed"], 17)
        write(root, "backend/app/services/users.py", FLAT["backend/app/services/users.py"] + "\n# değişti\n")
        run(root, "run", "S1")
        meta = dc.load(root, "inventory.json")
        self.assertEqual((meta["parsed"], meta["cached"]), (1, 16))


if __name__ == "__main__":
    unittest.main()
