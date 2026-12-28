"""ns.py: sıra, kapılar ve plan denetimi. Gerçek denetimler yerine sahte sonuçlar kullanılır."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ns  # noqa: E402

TEMPLATE = ns.TEMPLATES / "mode1"
ARCH = ns.load_arch(TEMPLATE)
REAL = {name: getattr(ns, name) for name in ("regenerate", "prepare", "run_static", "run_tests", "run_full")}

JOB = "id: {id}\narea: {area}\nphase: {phase}\n{extra}scenario: diğer\ntouches: {area}/src/\ntests: {tests}\n\n## Amaç\nDeneme.\n"


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.old = Path.cwd()
        os.chdir(self.root)
        ns.cmd_init(Namespace(dir=str(self.root), mode="mode1", no_install=True))
        for name, pairs in {
            "project.md": {"TODO: ne yapar, kim kullanır, hangi işler var": "Bülten.", "TODO: hangi mimari (mode1, mode2 veya ozel) ve neden": "Yok.", "TODO: arayüz dili ve hitap biçimi": "Türkçe."},
            "data.md": {"TODO: her kayıt için alanlar, durumlar ve kurallar": "Issue."},
            "design/design.md": {"TODO: tek-sutun, ust-gezinme veya yan-menu; ziyaretçi ve yönetim için ayrı olabilir": "tek-sutun", "TODO: en çok beş madde; örnek ekranlardan alınanlar dahil": "- sade"},
        }.items():
            path = self.root / ".nightshift" / name
            text = path.read_text()
            for a, b in pairs.items():
                self.assertIn(a, text)
                text = text.replace(a, b)
            path.write_text(text)
        example = self.root / ".env.example"
        example.write_text(example.read_text().replace("VITE_SITE_NAME=Site", "VITE_SITE_NAME=Deneme Sitesi"))
        self.results = {"static": (0, ""), "tests": (0, ""), "full": (0, "")}
        self.ran = []
        ns.regenerate = lambda root: (0, "")
        ns.prepare = lambda root, area: None
        ns.run_static = lambda root, area: self.results["static"]
        ns.run_tests = lambda root, area, tests: (self.ran.append((area, tests)), self.results["tests"])[1]
        ns.run_full = lambda root, area: self.results["full"]

    def tearDown(self):
        for name, fn in REAL.items():
            setattr(ns, name, fn)
        os.chdir(self.old)
        self.tmp.cleanup()

    def job(self, jid, area="backend", phase="a", depends="", tests="bir test", extra=""):
        extra += f"depends: {depends}\n" if depends else ""
        (self.root / ".nightshift/jobs" / f"{jid}-is.md").write_text(JOB.format(id=jid, area=area, phase=phase, extra=extra, tests=tests))

    def run_ns(self, fn, **kwargs):
        out, code = io.StringIO(), 0
        with contextlib.redirect_stdout(out):
            try:
                fn(Namespace(**kwargs))
            except SystemExit as exc:
                code = exc.code or 0
        return code, out.getvalue()

    def approve(self):
        code, out = self.run_ns(ns.cmd_approve)
        self.assertEqual(code, 0, out)

    def write(self, rel, text="x\n"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def work(self, area="backend", name="a"):
        ext = "py" if area == "backend" else "tsx"
        self.write(f"{area}/src/{name}.{ext}")
        self.write(f"{area}/tests/test_{name}.py" if area == "backend" else f"{area}/tests/{name}.test.tsx")

    def status(self, jid):
        return ns.load_state(self.root)["jobs"][jid]["status"]


class PlanCheck(Project):
    def test_bos_form_eksikleri_adiyla_soyler(self):
        root = Path(tempfile.mkdtemp()).resolve()
        with contextlib.redirect_stdout(io.StringIO()):
            ns.cmd_init(Namespace(dir=str(root), mode="mode1", no_install=True))
        problems = ns.plan_problems(root)
        self.assertIn("project.md: 'Ürün' bölümü boş", problems)
        self.assertIn("jobs/: hiç iş yok", problems)

    def test_tam_plan_gecer(self):
        self.job("01")
        self.assertEqual(ns.plan_problems(self.root), [])

    def test_is_kaydi_eksikleri(self):
        self.job("01", depends="09")
        (self.root / ".nightshift/jobs/02-is.md").write_text("id: 02\narea: mobil\n\nTODO\n")
        problems = "\n".join(ns.plan_problems(self.root))
        for expected in ("depends '09' diye bir iş yok", "area 'mobil' geçersiz", "'touches' alanı yok", "'tests' alanı yok", "iş tanımı boş"):
            self.assertIn(expected, problems)

    def test_dongulu_bagimlilik(self):
        self.job("01", depends="02")
        self.job("02", depends="01")
        self.assertIn("bağımlılık döngüsü", "\n".join(ns.plan_problems(self.root)))

    def test_sayfa_kaydi_eksikleri(self):
        self.job("01")
        self.write(".nightshift/design/pages/x.md", "route: /x\naudience: ziyaretçi\nlayout: iki-sutun\nfeature: x\ndata: GET /x → XOut\nshared: Hero\n\n## Amaç\nx\n")
        problems = "\n".join(ns.plan_problems(self.root))
        for expected in ("layout 'iki-sutun' geçersiz", "'GET /x' ucu ne iskelette var", "'Hero' ortak bileşen listesinde", "bu sayfayı yazan bir iş yok"):
            self.assertIn(expected, problems)

    def test_iskeletteki_uc_ve_bilesen_kabul_edilir(self):
        self.job("01", area="frontend", extra="reads: design/pages/x.md\n")
        self.write(".nightshift/design/pages/x.md", "route: /x\naudience: ziyaretçi\nlayout: tek-sutun\nfeature: issues\ndata: GET /issues → IssueListOut\nshared: PageHeader\nfrom: menü\n\n## Amaç\nx\n")
        self.assertEqual(ns.plan_problems(self.root), [])

    def page(self, name, route, source):
        self.write(f".nightshift/design/pages/{name}.md", f"route: {route}\naudience: yönetim\nlayout: tek-sutun\nfeature: x\ndata: yok\nfrom: {source}\n\n## Amaç\nx\n")

    def test_nereden_acilacagi_belli_olmayan_sayfa_reddedilir(self):
        self.job("01", area="frontend", extra="reads: design/pages/liste.md, design/pages/duzenle.md\n")
        self.page("liste", "/liste", "menü")
        self.page("duzenle", "/duzenle", "/yok-boyle-sayfa")
        self.assertIn("from '/yok-boyle-sayfa'", self.run_ns(ns.cmd_plan_check)[1])
        self.page("duzenle", "/duzenle", "/duzenle")
        self.assertIn("from '/duzenle'", self.run_ns(ns.cmd_plan_check)[1])

    def test_kaynak_sayfayi_yazana_baglanti_ve_ortak_adlar_verilir(self):
        self.job("01", area="frontend", extra="reads: design/pages/liste.md\n")
        self.page("liste", "/liste", "menü")
        self.page("duzenle", "/duzenle", "/liste")
        self.write("frontend/src/features/x/labels.ts", "export const LEVELS = {};\n")
        out = self.run_ns(ns.cmd_brief, id="01")[1]
        self.assertIn("/liste sayfasında /duzenle bağlantısı olmalı", out)
        self.assertIn("features/x/labels.ts: LEVELS", out)

    def test_ornegi_olmayan_ortam_anahtari(self):
        self.job("01", extra="waits: APP_YOK\n")
        self.assertIn("waits 'APP_YOK', .env.example içinde yok", "\n".join(ns.plan_problems(self.root)))

    def test_iskelet_site_adi_reddedilir(self):
        self.job("01")
        example = self.root / ".env.example"
        example.write_text(example.read_text().replace("Deneme Sitesi", "Site"))
        self.assertIn("VITE_SITE_NAME", self.run_ns(ns.cmd_plan_check)[1])

    def test_onay_site_adini_env_dosyasina_tasir(self):
        self.job("01")
        self.approve()
        self.assertEqual(ns.env_keys(self.root / ".env")["VITE_SITE_NAME"], "Deneme Sitesi")

    def test_onaysiz_plan_gece_baslatmaz(self):
        self.job("01")
        code, out = self.run_ns(ns.cmd_next)
        self.assertEqual(code, 1)
        self.assertIn("NOT_APPROVED", out)

    def test_eksik_plan_onaylanmaz(self):
        self.assertEqual(self.run_ns(ns.cmd_approve)[0], 1)


class Queue(Project):
    def test_is_yesil_kapanir_ve_commit_atilir(self):
        self.job("01")
        self.approve()
        self.assertIn("JOB 01", self.run_ns(ns.cmd_next)[1])
        self.assertTrue(ns.git(self.root, "branch", "--show-current").startswith("nightshift/"))
        self.work()
        code, out = self.run_ns(ns.cmd_done, id="01")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.status("01"), "bitti")
        self.assertIn("01: is", ns.git(self.root, "log", "--oneline", "-1"))
        self.assertEqual(ns.changed_files(self.root), [])

    def test_kirli_agacta_gece_baslamaz(self):
        self.job("01")
        self.approve()
        self.write("yabanci.txt")
        code, out = self.run_ns(ns.cmd_next)
        self.assertEqual(code, 1)
        self.assertIn("temiz değil", out)

    def test_yarida_kalan_is_yeniden_gelir(self):
        self.job("01")
        self.job("02")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.assertIn("JOB 01", self.run_ns(ns.cmd_next)[1])

    def test_kapsam_disi_korunan_ve_testsiz_is_kirmizi(self):
        self.job("01")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.write("backend/src/a.py")
        self.write("frontend/src/b.tsx")
        self.write("backend/scripts/check.sh", "# gevşet\n")
        code, out = self.run_ns(ns.cmd_done, id="01")
        self.assertEqual(code, 1)
        self.assertIn("frontend/src/b.tsx → işin yazma alanı dışında", out)
        self.assertIn("backend/scripts/check.sh → korunan dosya", out)
        self.assertIn("TEST: bu iş test yazmadı", out)

    def test_kosulmayan_test_dosyasi_test_sayilmaz(self):
        self.job("01", area="frontend")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.write("frontend/src/a.tsx")
        self.write("frontend/tests/a.spec.ts")
        out = self.run_ns(ns.cmd_done, id="01")[1]
        self.assertIn("koşulmaz", out)
        self.assertIn("test yazmadı", out)

    def test_ts_uzantili_test_de_kosulur(self):
        self.write("frontend/tests/features/x/client.test.ts")
        self.write("frontend/src/features/x/api.ts")
        self.assertIn("tests/features/x/client.test.ts", ns.related_tests(self.root, "frontend", ["frontend/src/features/x/api.ts"]))

    def test_kirmizi_denemede_uretilen_dosya_yazara_yazilmaz(self):
        self.job("01")
        self.approve()
        self.run_ns(ns.cmd_next)
        generated = self.root / ns.load_arch(self.root)["generated"][0]
        before = generated.read_text()
        ns.regenerate = lambda root: (generated.write_text(before + "// yeni\n"), (0, ""))[1]
        self.work()
        self.results["tests"] = (1, "kırmızı")
        self.run_ns(ns.cmd_done, id="01")
        self.assertEqual(generated.read_text(), before)
        self.results["tests"] = (0, "")
        self.assertIn("GREEN", self.run_ns(ns.cmd_done, id="01")[1])

    def test_uretilen_dosyaya_elle_yazilmaz(self):
        self.assertIn("üretilen", ns.protected_reason(ARCH, "frontend/src/api/schema.d.ts"))
        self.assertIn("korunan", ns.protected_reason(ARCH, ".nightshift/design/tokens.json"))
        self.assertIsNone(ns.protected_reason(ARCH, "backend/src/app/main.py"))

    def test_uc_denemede_engel_ve_geri_alma(self):
        self.job("01")
        self.job("02", depends="01")
        self.job("03", phase="b")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.results["tests"] = (1, "FAILED test_a")
        for attempt in (1, 2, 3):
            self.work()
            code, out = self.run_ns(ns.cmd_done, id="01")
            self.assertEqual(code, 1)
            self.assertIn("BLOCKED" if attempt == 3 else "RED", out)
        self.assertEqual(self.status("01"), "engelli")
        self.assertEqual(ns.changed_files(self.root), [])  # yarım değişiklik geri alındı
        self.assertIn("JOB 03", self.run_ns(ns.cmd_next)[1])  # bağımsız faz devam eder
        self.assertEqual(self.status("02"), "atlandı")

    def test_degeri_olmayan_anahtar_isi_bekletir(self):
        with (self.root / ".env.example").open("a") as f:
            f.write("APP_STORAGE_KEY=\n")
        self.job("01", extra="waits: APP_STORAGE_KEY\n")
        self.job("02", phase="b")
        self.approve()
        self.assertIn("JOB 02", self.run_ns(ns.cmd_next)[1])
        self.assertEqual(self.status("01"), "kişiyi bekliyor")

    def test_durum_yalniz_ileri_gider(self):
        self.job("01")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.work()
        self.run_ns(ns.cmd_done, id="01")
        self.assertEqual(self.run_ns(ns.cmd_done, id="01")[0], 1)  # biten iş yeniden kapatılamaz


class RelatedTests(Project):
    def touch(self, *paths):
        for p in paths:
            self.write(p)

    def test_feature_dosyasi_o_featurein_var_olan_testlerini_kosar(self):
        self.touch("backend/tests/api/test_issues.py", "backend/tests/api/test_subscribers.py")
        picked = ns.related_tests(self.root, "backend", ["backend/src/app/features/issues/service.py"])
        self.assertEqual(picked, ["tests/api/test_issues.py"])

    def test_ortak_katman_alanin_butun_testlerini_kosar(self):
        for path in ("backend/src/app/domain/issue.py", "backend/src/app/infra/database/repos/*",
                     "backend/src/app/ports.py", "backend/tests/conftest.py"):
            self.assertIsNone(ns.related_tests(self.root, "backend", [path]))
        self.assertIsNone(ns.related_tests(self.root, "frontend", ["frontend/src/ui/Button.tsx"]))

    def test_yeni_test_dosyasi_ve_esleme(self):
        self.touch("frontend/tests/pages/issue-list.test.tsx", "frontend/tests/features/issues/x.test.tsx")
        self.assertEqual(ns.related_tests(self.root, "frontend", ["frontend/src/pages/issue-list.tsx"]), ["tests/pages/issue-list.test.tsx"])
        self.assertEqual(ns.related_tests(self.root, "frontend", ["frontend/src/features/issues/api.ts"]), ["tests/features/issues/x.test.tsx"])

    def test_eslemesi_olmayan_dosya_butun_testleri_kosar(self):
        self.assertIsNone(ns.related_tests(self.root, "frontend", ["frontend/src/pages/yeni.tsx"]))

    def test_baska_alanin_dosyasi_sayilmaz(self):
        self.assertEqual(ns.related_tests(self.root, "backend", ["frontend/src/pages/yeni.tsx"]), [])


class Phases(Project):
    def finish(self, jid, area="backend", name=None):
        self.assertIn(f"JOB {jid}", self.run_ns(ns.cmd_next)[1])
        self.work(area, name or f"f{jid}")
        code, out = self.run_ns(ns.cmd_done, id=jid)
        self.assertEqual(code, 0, out)

    def test_yesil_faz_bir_kez_incelenir_ve_bulgu_tek_duzeltme_isi_olur(self):
        self.job("01")
        self.job("02", area="frontend", phase="b", depends="01")
        self.approve()
        self.finish("01")
        self.assertIn("PHASE_END a", self.run_ns(ns.cmd_next)[1])
        self.assertIn("REVIEW a", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])
        findings = self.root / "bulgu.txt"
        findings.write_text("1. a.py:1 — boş girdi → hata.")
        self.assertIn("FIX 03", self.run_ns(ns.cmd_review, phase="a", findings=str(findings))[1])
        findings.unlink()
        self.finish("03", name="duzeltme")
        self.assertIn("PHASE_END a", self.run_ns(ns.cmd_next)[1])
        out = self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1]
        self.assertIn("CLOSED a: yeşil", out)  # ikinci inceleme yok
        self.assertNotIn("REVIEW", out)
        self.assertIn("JOB 02", self.run_ns(ns.cmd_next)[1])  # bağlı faz başlar

    def test_bulgusuz_inceleme_fazi_kapatir(self):
        self.job("01")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_phase, phase="a", no_review=False)
        self.assertIn("CLOSED a: yeşil", self.run_ns(ns.cmd_review, phase="a", findings="yok")[1])
        self.assertIn("DONE", self.run_ns(ns.cmd_next)[1])

    def test_kirmizi_faz_bagli_fazi_durdurur_bagimsizi_durdurmaz(self):
        self.job("01")
        self.job("02", area="frontend", phase="b", depends="01")
        self.job("03", phase="c")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.results["full"] = (1, "test_baska FAILED")
        self.assertIn("FIX 04", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])
        self.finish("04", name="duzeltme")
        self.run_ns(ns.cmd_next)
        self.assertIn("CLOSED a: kırmızı", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])
        self.assertIn("JOB 03", self.run_ns(ns.cmd_next)[1])
        self.assertEqual(self.status("02"), "atlandı")

    def test_kirmizi_denetim_duzelince_faz_yine_de_incelenir(self):
        self.job("01")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.results["full"] = (1, "kırmızı")
        self.assertIn("FIX 02", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])
        self.results["full"] = (0, "")
        self.finish("02", name="duzeltme")
        self.run_ns(ns.cmd_next)
        self.assertIn("REVIEW a", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])

    def test_rapor_depoyla_ortusur(self):
        self.job("01")
        self.job("02", phase="b")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_phase, phase="a", no_review=True)
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_block, id="02", reason="tanım çelişkili")
        report = self.run_ns(ns.cmd_report)[1]
        commit = ns.load_state(self.root)["jobs"]["01"]["commit"]
        self.assertIn("1 iş bitti, 1 engelli", report)
        self.assertIn(commit, report)
        self.assertIn(commit, ns.git(self.root, "log", "--oneline"))
        self.assertIn("tanım çelişkili", report)


class Scope(unittest.TestCase):
    """Kapsam tabloları iskeletle aynı dili konuşmalı; iskelet değişince bayat yol kalmamalı."""

    def test_izin_ve_koruma_tablolarindaki_her_yol_iskelette_var(self):
        paths = [p for group in ARCH["scenarios"].values() for p in group] + ARCH["protected"] + ARCH["generated"]
        for path in paths:
            if "*" in path:
                self.assertTrue((TEMPLATE / path.split("*")[0]).exists(), path)
            else:
                self.assertTrue((TEMPLATE / path).is_file(), path)

    def test_ortak_tabanlar_gece_degismez(self):
        self.assertIsNotNone(ns.protected_reason(ARCH, "backend/src/app/infra/database/base.py"))
        for path in ("backend/src/app/domain/issue.py", "backend/src/app/ports.py"):
            self.assertIsNone(ns.protected_reason(ARCH, path), path)

    def test_senaryo_izinleri(self):
        feature = ns.scope_of(ARCH, {"area": "backend", "scenario": "yeni feature", "touches": "backend/src/app/domain/note.py"})
        for path in ("backend/src/app/domain/note.py", "backend/src/app/infra/database/uow.py",
                     "backend/src/app/main.py", "backend/tests/"):
            self.assertIn(path, feature)
        self.assertNotIn("backend/src/app/ports.py", feature)  # dış servis ayrı senaryodur
        self.assertIn("backend/src/app/ports.py", ns.scope_of(ARCH, {"area": "backend", "scenario": "yeni ayar"}))
        job = ns.scope_of(ARCH, {"area": "backend", "scenario": "yeni iş", "touches": "backend/src/app/features/issues/"})
        self.assertIn("backend/src/app/main.py", job)  # yeni uç grubu burada bağlanır
        self.assertIn("backend/src/app/domain/*", job)  # sorgu kaydın dosyasındaki depoya yazılır


class Hooks(Project):
    def hook(self, name, event):
        p = subprocess.run([sys.executable, str(ns.PLUGIN / "hooks" / name)], input=__import__("json").dumps(event), capture_output=True, text=True)
        return p.stdout

    def test_nightshift_olmayan_projede_hicbir_sey_eklenmez(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(self.hook("inject.py", {"cwd": empty, "hook_event_name": "SessionStart"}), "")
            self.assertEqual(self.hook("guard.py", {"cwd": empty, "tool_input": {"file_path": f"{empty}/a.py"}}), "")

    def test_etkin_isin_alanina_gore_kart_gelir(self):
        self.job("01", area="frontend")
        self.approve()
        self.run_ns(ns.cmd_next)
        out = self.hook("inject.py", {"cwd": str(self.root), "hook_event_name": "SubagentStart"})
        self.assertIn("Ön yüz kartı", out)
        self.assertNotIn("Arka uç kartı", out)

    def test_etkin_is_yokken_yazma_engellenmez_varken_kapsam_korunur(self):
        self.job("01")
        target = {"cwd": str(self.root), "tool_input": {"file_path": str(self.root / "backend/scripts/check.sh")}}
        self.assertEqual(self.hook("guard.py", target), "")  # plan aşaması: kişi değiştirebilir
        self.approve()
        self.run_ns(ns.cmd_next)
        self.assertIn('"deny"', self.hook("guard.py", target))
        outside = {"cwd": str(self.root), "tool_input": {"file_path": str(self.root / "frontend/src/x.tsx")}}
        self.assertIn("yazma alanı dışında", self.hook("guard.py", outside))
        for shared in ("backend/src/app/infra/database/base.py", "backend/src/app/infra/database/base.py"):
            base = {"cwd": str(self.root), "tool_input": {"file_path": str(self.root / shared)}}
            self.assertIn('"deny"', self.hook("guard.py", base), shared)  # ortak taban gece büyütülmez
        inside = {"cwd": str(self.root), "tool_input": {"file_path": str(self.root / "backend/src/app/x.py")}}
        self.assertEqual(self.hook("guard.py", inside), "")

    def test_kartlar_iki_kb_gecmez(self):
        for card in ns.TEMPLATES.glob("*/.nightshift/arch/rules/*.md"):
            self.assertLessEqual(len(card.read_bytes()), 2048, card.name)


class Architecture(Project):
    """Mimari projenin içindedir: değiştirilebilir, ama değişiklik denenmeden gece başlamaz."""

    def edit(self, change):
        path = self.root / ".nightshift/arch/arch.json"
        arch = json.loads(path.read_text())
        change(arch)
        path.write_text(json.dumps(arch, ensure_ascii=False))

    def test_hazir_iskeletin_mimarisi_tamdir_ve_yeniden_denenmez(self):
        self.assertEqual(ns.arch_problems(self.root), [])
        self.job("01")
        self.approve()

    def test_olmayan_mod_kurulmaz(self):
        with tempfile.TemporaryDirectory() as empty:
            code, out = self.run_ns(ns.cmd_init, dir=empty, mode="mode9", no_install=True)
            self.assertEqual(code, 2)
            self.assertIn("diye bir mod yok", out)
            self.assertEqual(os.listdir(empty), [])

    def test_degisen_mimari_denenmeden_onaylanmaz(self):
        self.job("01")
        self.edit(lambda a: a["scenarios"].update({"yeni rapor": ["backend/src/app/reports/*"]}))
        code, out = self.run_ns(ns.cmd_approve)
        self.assertEqual(code, 1)
        self.assertIn("ns arch-check", out)

    def test_gevsetilen_denetim_betigi_de_yeniden_denetim_ister(self):
        self.job("01")
        self.write("backend/scripts/check.sh", "exit 0\n")
        self.assertIn("ns arch-check", self.run_ns(ns.cmd_approve)[1])

    def test_yazili_proje_kurali_yazara_gider_ve_deneme_istemez(self):
        self.write(".nightshift/arch/proje.md", "# Bu projenin kuralları\n- Tutarlar kuruş olarak saklanır.\n")
        self.job("01")
        self.approve()
        self.assertIn("kuruş", ns.cards(self.root, ["backend"])[-1])

    def test_yakalanmayan_ihlal_mimariyi_reddeder_ve_dosyayi_geri_alir(self):
        before, dirty = (self.root / "backend/src/app/domain/issue.py").read_text(), ns.changed_files(self.root)
        code, out = self.run_ns(ns.cmd_arch_check)  # sahte denetim her şeye yeşil der
        self.assertEqual(code, 1)
        self.assertIn("kural yalnız yazıda", out)
        self.assertEqual((self.root / "backend/src/app/domain/issue.py").read_text(), before)
        self.assertEqual(ns.changed_files(self.root), dirty)

    def test_korunmayan_denetim_betigi_ve_uzun_kart_bildirilir(self):
        self.edit(lambda a: a["protected"].remove("backend/scripts/*"))
        self.write(".nightshift/arch/proje.md", "x" * 2049)
        problems = "\n".join(ns.plan_problems(self.root))
        self.assertIn("backend/scripts/check.sh denetimde çalışıyor ama", problems)
        self.assertIn("proje.md: 2049 bayt", problems)

    def test_bozuk_mimari_dosyasi_anlasilir_hata_verir(self):
        self.write(".nightshift/arch/arch.json", "{")
        with self.assertRaises(ns.ArchError):
            ns.load_arch(self.root)

    def test_gece_ajani_mimariyi_degistiremez(self):
        self.job("01")
        self.approve()
        self.run_ns(ns.cmd_next)
        self.work()
        self.edit(lambda a: a.update(protected=[]))
        self.assertIn(".nightshift/arch/arch.json → korunan dosya", self.run_ns(ns.cmd_done, id="01")[1])

    def test_mimarisi_olmayan_eski_proje_mode1_ile_surer(self):
        shutil.rmtree(self.root / ".nightshift/arch")
        self.job("01")
        self.assertEqual(ns.plan_problems(self.root), [])
        self.approve()
        self.assertEqual(ns.load_arch(self.root)["mode"], "mode1")


class Mode2(unittest.TestCase):
    """Mode 2, Mode 1'in üstüne biner; yalnız farkını taşır."""
    mode = "mode2"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve() / "p"
        with contextlib.redirect_stdout(io.StringIO()):
            ns.cmd_init(Namespace(dir=str(cls.root), mode=cls.mode, no_install=True))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_mimarisi_tam_ve_yollari_gercek(self):
        self.assertEqual(ns.arch_problems(self.root), [])
        arch = ns.load_arch(self.root)
        self.assertEqual(arch["mode"], self.mode)
        for path in [p for group in arch["scenarios"].values() for p in group] + arch["protected"] + arch["generated"]:
            self.assertTrue(list(self.root.glob(path.rstrip("/"))), path)

    def test_mode1_ornekleri_kalmaz(self):
        text = subprocess.run(["grep", "-rniE", "editor|issue|subscriber|bülten", ".", "--include=*.py", "--include=*.ts",
                               "--include=*.tsx", "--include=*.sh", "--include=*.md", "--include=.env*", "--exclude-dir=.git"],
                              cwd=self.root, capture_output=True, text=True).stdout
        self.assertEqual(text, "")
        self.assertFalse((self.root / "overlay.json").exists())

    def test_katman_tabanla_ayni_dosyayi_tasimaz(self):
        for overlay in ns.TEMPLATES.glob("*/overlay.json"):
            base = ns.TEMPLATES / json.loads(overlay.read_text())["base"]
            for path in overlay.parent.rglob("*"):
                below = base / path.relative_to(overlay.parent)
                if path.name != "overlay.json" and path.is_file() and path.read_bytes() and below.is_file():
                    self.assertNotEqual(path.read_bytes(), below.read_bytes(), path)

    def test_betiklerde_erken_kapanan_boru_yok(self):
        """pipefail altında `... | grep -q` ara sıra yanlış cevap verir: grep erken çıkar, soldaki komut hata sayılır."""
        for path in ns.TEMPLATES.rglob("*.sh"):
            if {"node_modules", ".venv"} & set(path.parts):
                continue
            for line in path.read_text().splitlines():
                self.assertNotRegex(line.split("  # ")[0], r"\|\s*(grep -\w*q|head -1\b.*&&)", path)

    def test_onprem_mode2nin_uzerine_biner(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp).resolve() / "p"
            ns.cmd_init(Namespace(dir=str(root), mode="mode2-onprem", no_install=True))
            self.assertEqual(ns.arch_problems(root), [])
            self.assertTrue((root / "backend/src/app/workers/loop.py").exists())
            self.assertFalse((root / "backend/src/app/domain/issue.py").exists())
            self.assertTrue(os.access(root / "deploy/scripts/onprem-manage.sh", os.X_OK))


class Mode3(Mode2):
    """Mode 3, Mode 2'nin üstüne biner."""
    mode = "mode3"
    test_katman_tabanla_ayni_dosyayi_tasimaz = test_onprem_mode2nin_uzerine_biner = None
    test_betiklerde_erken_kapanan_boru_yok = None  # Mode2 hepsine bakar

    def test_mode2_kullanicilari_kalmaz(self):
        text = subprocess.run(["grep", "-rnE", r"features/users|features\.users|password_reset|can_manage_users|Mode 2|mode2\b|create-user",
                               ".", "--exclude-dir=.git", "--exclude=boundaries.mjs", "--exclude=project.md"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertEqual(text, "")

    def test_uygulama_ve_migration_ayri_rolle_baglanir(self):
        env = ns.env_keys(self.root / ".env")
        app, owner = env["APP_DATABASE_URL"], env["DEPLOY_DB_OWNER_URL"]
        self.assertIn(f"//app_runtime:{env['DEPLOY_DB_RUNTIME_PASSWORD']}@", app)
        self.assertNotIn("app_runtime", owner)
        self.assertEqual(app.split("@")[1], owner.split("@")[1])  # port ikisinde birden değişir
        self.assertIn(f":{env['DEPLOY_DB_PORT']}/", owner)


class Robustness(Project):
    """Yarıda kesilme, ajanın kendi git komutları, ikinci gece ve başarısız oturum."""
    finish = Phases.finish

    def git(self, *args):
        return ns.git(self.root, *args)

    def begin(self, **kwargs):
        self.job("01", **kwargs)
        self.approve()
        self.run_ns(ns.cmd_next)

    def test_ajanin_kendi_commiti_denetimden_kacmaz(self):
        self.begin()
        self.write("backend/scripts/check.sh", "exit 0\n")
        self.git("commit", "-qam", "wip")
        self.work()
        self.assertIn("backend/scripts/check.sh → korunan", self.run_ns(ns.cmd_done, id="01")[1])
        self.git("checkout", "HEAD", "--", "backend/scripts/check.sh")
        self.git("add", "-A")
        self.git("commit", "-qm", "wip 2")
        self.assertIn("GREEN 01", self.run_ns(ns.cmd_done, id="01")[1])
        self.assertEqual(self.git("log", "-2", "--format=%s").splitlines(), ["01: is", "plan: onaylandı"])

    def test_engellenen_isin_commitleri_de_geri_alinir(self):
        self.begin()
        head = self.git("rev-parse", "HEAD")
        self.work()
        self.git("add", "-A")
        self.git("commit", "-qm", "wip")
        self.run_ns(ns.cmd_block, id="01", reason="x")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_tasinan_korunan_dosya_gorulur(self):
        self.begin()
        self.work()
        self.git("mv", "backend/scripts/check.sh", "backend/tests/eski.sh")
        self.assertIn("backend/scripts/check.sh → korunan", self.run_ns(ns.cmd_done, id="01")[1])

    def test_ic_ice_git_deposu_commitlenmez_ve_temizlenir(self):
        self.begin()
        self.work()
        self.write("backend/src/paket/a.py")
        ns.sh(["git", "init", "-q"], self.root / "backend/src/paket")
        self.assertIn("ayrı bir git deposu", self.run_ns(ns.cmd_done, id="01")[1])
        self.run_ns(ns.cmd_block, id="01", reason="x")
        self.assertFalse((self.root / "backend/src/paket").exists())

    def test_etkin_olmayan_is_engellenemez_ve_dosyaya_dokunmaz(self):
        self.job("01")
        self.approve()
        self.write("not.txt")
        self.assertIn("etkin iş değil", self.run_ns(ns.cmd_block, id="99", reason="x")[1])
        self.assertTrue((self.root / "not.txt").exists())

    def test_baska_dalda_is_yazilmaz(self):
        self.job("01")
        self.job("02")
        self.approve()
        self.finish("01")
        self.git("switch", "-q", "main")
        self.assertIn("STOP: iş dalı", self.run_ns(ns.cmd_next)[1])
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_yeni_onay_yeni_dal_acar_ve_bitmeyeni_yeniden_dener(self):
        self.job("01", extra="waits: APP_STORAGE_KEY\n")
        self.job("02")
        self.job("03", phase="b", depends="01")
        with (self.root / ".env.example").open("a") as f:
            f.write("APP_STORAGE_KEY=\n")
        self.approve()
        self.finish("02")
        self.assertEqual((self.status("01"), self.status("03")), ("kişiyi bekliyor", "atlandı"))
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_phase, phase="a", no_review=True)
        first = ns.load_state(self.root)
        first["deadline"] = 1
        ns.save_state(self.root, first)
        self.git("switch", "-q", "main")
        self.git("merge", "-q", first["branch"])
        with (self.root / ".env").open("a") as f:
            f.write("APP_STORAGE_KEY=deger\n")
        self.assertIn("yeniden denenecek: 01, 03", self.run_ns(ns.cmd_approve)[1])
        self.finish("01")
        self.assertNotIn(self.git("branch", "--show-current"), ("main", first["branch"]))
        self.assertIn("PHASE_END a", self.run_ns(ns.cmd_next)[1])
        self.run_ns(ns.cmd_phase, phase="a", no_review=True)
        self.assertIn("JOB 03", self.run_ns(ns.cmd_next)[1])

    def test_kapanmis_faza_eklenen_is_yeni_onayla_kosulur(self):
        self.job("01")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_phase, phase="a", no_review=True)
        self.job("02")
        self.approve()
        self.assertIn("JOB 02", self.run_ns(ns.cmd_next)[1])

    def test_yarim_is_varken_onay_alinmaz(self):
        self.begin()
        self.work()
        self.assertIn("01 işi yarım", self.run_ns(ns.cmd_approve)[1])

    def test_yersiz_bulgu_fazi_kirmizi_yapmaz(self):
        self.job("01")
        self.approve()
        self.finish("01")
        self.run_ns(ns.cmd_next)
        self.run_ns(ns.cmd_phase, phase="a", no_review=False)
        found = Path(tempfile.mkdtemp()) / "b"
        found.write_text("1. yersiz bulgu")
        self.run_ns(ns.cmd_review, phase="a", findings=str(found))
        self.run_ns(ns.cmd_next)
        self.assertIn("GREEN 02 değişiklik gerekmedi", self.run_ns(ns.cmd_done, id="02")[1])
        self.run_ns(ns.cmd_next)
        self.assertIn("CLOSED a: yeşil", self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1])

    def test_commitle_durum_arasinda_kesilen_is_bitmis_sayilir(self):
        self.begin()
        self.work()
        real = ns.close_job
        ns.close_job = lambda *_: sys.exit(1)  # commit atıldı, durum yazılamadan süreç öldü
        try:
            self.run_ns(ns.cmd_done, id="01")
        finally:
            ns.close_job = real
        self.assertEqual(self.status("01"), "yazılıyor")
        self.assertIn("PHASE_END a", self.run_ns(ns.cmd_next)[1])
        self.assertEqual(self.status("01"), "bitti")

    def hook(self, text):
        path = self.root / ".git/hooks/pre-commit"
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/bin/sh\n" + text)
        path.chmod(0o755)

    def test_commit_kancasi_reddederse_deneme_sayilir_ve_uretilen_dosya_kalmaz(self):
        self.hook("echo kanca kırmızı; exit 1\n")
        self.begin()  # plan commit'i kancaya takılmaz
        self.work()
        generated = ns.load_arch(self.root)["generated"][0]
        ns.regenerate = lambda root: (self.write(generated, "yeni\n"), (0, ""))[1]
        code, out = self.run_ns(ns.cmd_done, id="01")
        self.assertEqual(code, 1)
        self.assertIn("kanca kırmızı", out)
        self.assertNotIn(generated, ns.changed_files(self.root))
        self.hook("exit 0\n")
        self.assertIn("GREEN 01", self.run_ns(ns.cmd_done, id="01")[1])

    def test_sahipsiz_degisiklik_gece_kenara_konur_silinmez(self):
        self.job("01")
        self.job("02")
        self.approve()
        self.finish("01")
        self.write("backend/src/yabanci.py", "emek\n")
        self.assertIn("STOP", self.run_ns(ns.cmd_next)[1])  # kişi başındayken durur
        state = ns.load_state(self.root)
        state["deadline"] = 9e12
        ns.save_state(self.root, state)
        self.assertIn("JOB 02", self.run_ns(ns.cmd_next)[1])
        self.assertIn("emek", self.git("show", "stash@{0}^3:backend/src/yabanci.py"))
        self.assertIn("backend/src/yabanci.py", self.run_ns(ns.cmd_report)[1])

    def test_geri_alinamayan_degisiklik_gizlenmez(self):
        self.begin()
        self.work()
        self.git("add", "-A")
        (self.root / ".git/index.lock").touch()
        self.assertIn("GERİ ALINAMADI", self.run_ns(ns.cmd_block, id="01", reason="x")[1])

    def cli(self, *args, **env):
        return subprocess.run([sys.executable, ns.__file__, *args], cwd=self.root, capture_output=True, text=True, env={**os.environ, **env})

    def test_ayni_anda_iki_komut_durumu_ezmez(self):
        self.job("01")
        self.approve()
        ns.lock(self.root, "state", 0)
        try:
            out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(ns.__file__).parent)!r}); import ns; "
                                  "from pathlib import Path; ns.lock(Path('.'), 'state', 0)"], cwd=self.root, capture_output=True, text=True)
        finally:
            ns._LOCKS.pop().close()
        self.assertEqual(out.returncode, 1)
        self.assertIn("başka bir ns komutu", out.stdout)

    def night(self, script, hours="1"):
        fake = Path(tempfile.mkdtemp())
        (fake / "claude").write_text("#!/bin/sh\n" + script)
        (fake / "claude").chmod(0o755)
        self.job("01")
        self.approve()
        return self.cli("night", "--hours", hours, PATH=f"{fake}:{os.environ['PATH']}")

    def test_basarisiz_gece_raporun_basinda_yazar(self):
        out = self.night("""echo '{"subtype":"success","is_error":true,"result":"usage limit reached"}'; exit 1\n""")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("Gece yarıda kesildi", out.stdout)
        self.assertIn("usage limit reached", out.stdout)

    def test_okunamayan_cikti_da_rapora_yazilir(self):
        out = self.night("echo '[1]'\n")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("çıktı okunamadı", (self.root / ".nightshift/report.md").read_text())

    def test_basarili_gece_sifir_doner_ve_sure_tavanini_birakmaz(self):
        out = self.night("""echo '{"subtype":"success","is_error":false,"total_cost_usd":1.5,"num_turns":3}'\n""")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("yarıda kesildi", out.stdout)
        self.assertNotIn("deadline", ns.load_state(self.root))

    def test_takilan_oturum_ve_torunlari_kapatilir(self):
        import time
        mark = self.root.parent / f"{self.root.name}-torun"
        with self.assertRaises(subprocess.TimeoutExpired):
            ns.run_group(f"(sleep 2; touch {mark}) & sleep 30", self.root, 0.5, stderr=subprocess.PIPE)
        time.sleep(2.2)
        self.assertFalse(mark.exists())

    def test_utf8_olmayan_cikti_araci_dusurmez(self):
        self.assertEqual(ns.sh("printf '\\377'; exit 3", self.root)[0], 3)

    def test_kilitlenen_veya_cakisan_plan_gecmez(self):
        self.job("01")
        self.job("02", phase="b", depends="01")
        self.job("03", depends="02")
        self.job("04", phase="giriş/çıkış")
        self.write(".nightshift/jobs/05-x.md", JOB.format(id="01", area="backend", phase="a", extra="", tests="x"))
        problems = "\n".join(ns.plan_problems(self.root))
        for expected in ("fazlar birbirini bekliyor", "'giriş/çıkış' yalnız", "'01' numarası birden çok"):
            self.assertIn(expected, problems)

    def test_env_depoya_girmez(self):
        self.git("add", "-f", ".env")
        self.assertIn(".env depoda izleniyor", "\n".join(ns.plan_problems(self.root)))


CUSTOM = {
    "mode": "ozel", "summary": "Tek paket: lib/ ve spec/.",
    "areas": {"kod": {
        "dir": ".", "paths": ["lib/", "spec/"], "tests_dir": "spec/", "test_files": r"spec/.*_spec\.sh",
        "static": "sh tools/check.sh", "full": "sh tools/check.sh && sh spec/all.sh", "test": "sh spec/all.sh {tests}",
        "related": [{"files": r"lib/([^/]+)\.sh", "tests": "spec/{0}_spec.sh"}]}},
    "scenarios": {"yeni modül": ["lib/index.txt"]}, "protected": ["tools/*", "spec/all.sh"],
    "probes": [{"rule": "lib içinde eval yok", "area": "kod", "file": "lib/probe.sh", "append": "eval x\n", "expect": "eval kullanılmış"}],
}


class OwnArchitecture(unittest.TestCase):
    """Var olan bir depo, kendi klasörleri ve kendi komutlarıyla. Hiçbir denetim sahte değildir."""
    setUp_files = {
        "tools/check.sh": "if grep -rn eval lib; then echo 'eval kullanılmış'; exit 1; fi\n",
        "spec/all.sh": 'for f in "${@:-spec/a_spec.sh}"; do sh "$f" || exit 1; done\n',
        "lib/a.sh": "echo a\n", "spec/a_spec.sh": "sh lib/a.sh | grep -q a\n",
    }
    run_ns = Project.run_ns
    write = Project.write

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.old = Path.cwd()
        os.chdir(self.root)
        for name, text in self.setUp_files.items():
            self.write(name, text)
        for args in (["init", "-q", "-b", "trunk"], ["add", "-A"], ["commit", "-q", "-m", "ilk"]):
            ns.git(self.root, *args)

    tearDown = Project.tearDown

    def install(self):
        return self.run_ns(ns.cmd_init, dir=str(self.root), mode="ozel", no_install=True)

    def test_kirli_depoya_kurulmaz(self):
        self.write("lib/b.sh")
        code, out = self.install()
        self.assertEqual(code, 2)
        self.assertIn("commit'lenmemiş", out)
        self.assertFalse((self.root / ".nightshift").exists())

    def test_bos_taslak_mimari_denetimden_gecmez(self):
        self.install()
        self.assertEqual(self.run_ns(ns.cmd_arch_check)[0], 1)

    def test_nokta_yollari_butun_projeyi_ve_ayni_dizini_anlatir(self):
        self.assertTrue(ns.matches("lib/a.sh", ["."]))
        self.assertTrue(ns.matches("lib/a.sh", ["./lib/"]))
        self.assertFalse(ns.matches("lib/a.sh", ["./spec/"]))

    def test_env_yok_sayilir(self):
        self.install()
        self.write(".env", "SECRET=x\n")
        self.assertNotIn(".env", ns.changed_files(self.root))

    def test_dizin_disindaki_testler_ve_agacta_dosya_birakan_denetim_soylenir(self):
        self.install()
        custom = json.loads(json.dumps(CUSTOM))
        custom["areas"]["kod"]["full"] += " && touch artik.txt"
        self.write(".nightshift/arch/arch.json", json.dumps(custom))
        self.write(".nightshift/arch/rules/kod.md", "# Kod kartı\n")
        self.write(".nightshift/arch/review.md", "- lib sade mi?\n")
        self.assertIn("artik.txt", self.run_ns(ns.cmd_arch_check)[1])
        custom["areas"]["kod"].update(dir="lib")
        self.write(".nightshift/arch/arch.json", json.dumps(custom))
        self.assertIn("tests_dir, 'dir' içinde", "\n".join(ns.arch_problems(self.root)))

    def test_kendi_duzeniyle_bastan_sona_bir_is(self):
        self.assertEqual(self.install()[0], 0)
        self.write(".nightshift/arch/arch.json", json.dumps(CUSTOM))
        self.write(".nightshift/arch/rules/kod.md", "# Kod kartı\n")
        self.write(".nightshift/arch/review.md", "- lib sade mi?\n")
        self.write(".nightshift/project.md", "# P\n\n## Ürün\nx\n\n## Mod\nozel\n\n## Dil ve ton\nx\n")
        self.write(".nightshift/data.md", "# K\n\n## Kayıtlar\nyok\n")
        self.write(".nightshift/jobs/01-b.md", "id: 01\narea: kod\nphase: a\nscenario: yeni modül\ntouches: lib/b.sh\ntests: b\n\n## Amaç\nb\n")
        self.assertEqual(self.run_ns(ns.cmd_plan_check), (0, "plan tamam: 1 iş, 1 faz\n"))
        self.assertIn("ns arch-check", self.run_ns(ns.cmd_approve)[1])
        code, out = self.run_ns(ns.cmd_arch_check)
        self.assertEqual(code, 0, out)
        self.assertIn("yakalandı: lib içinde eval yok", out)
        self.assertEqual(self.run_ns(ns.cmd_approve)[0], 0)
        self.run_ns(ns.cmd_next)
        self.write("lib/b.sh", "eval 'echo b'\n")
        self.write("spec/b_spec.sh", "sh lib/b.sh | grep -q b\n")
        self.write("tools/check.sh", "exit 0\n")
        self.assertIn("tools/check.sh → korunan dosya", self.run_ns(ns.cmd_done, id="01")[1])
        ns.git(self.root, "checkout", "tools/check.sh")
        self.assertIn("eval kullanılmış", self.run_ns(ns.cmd_done, id="01")[1])
        self.write("lib/b.sh", "echo b\n")
        self.assertEqual(ns.related_tests(self.root, "kod", ["lib/b.sh"]), ["spec/b_spec.sh"])
        self.assertIn("GREEN 01", self.run_ns(ns.cmd_done, id="01")[1])
        self.run_ns(ns.cmd_next)
        review = self.run_ns(ns.cmd_phase, phase="a", no_review=False)[1]
        self.assertIn(f"taban: {ns.git(self.root, 'rev-parse', 'trunk')}", review)


if __name__ == "__main__":
    unittest.main()
