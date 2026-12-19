"""Frontend sözleşme haritası (uimap) testleri: player örneği downloader backend'ine karşı.
Çalıştır: python3 -m unittest discover tests"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_layout import PKG, lay  # noqa: E402

PROJECTS = PKG / "examples" / "projects"

# vitest yerine: verilen test dosyalarındaki başlıkları okuyup vitest JSON raporu yazar; FAIL ortamındaki başlıklar kalır.
FAKE_VITEST = r'''
import json, os, re, sys
from pathlib import Path
report, files = sys.argv[1], sys.argv[2:]
fail = set(filter(None, os.environ.get("FAIL", "").split("|")))
out = []
for f in files:
    titles = re.findall(r"""\bit\(\s*(['"`])(.*?)\1""", Path(f).read_text())
    out.append({"name": str(Path(f).resolve()), "assertionResults": [
        {"title": t, "status": "failed" if t in fail else "passed"} for _, t in titles]})
Path(report).write_text(json.dumps({"testResults": out}))
'''


class Player:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name).resolve()
        for name in ("player", "downloader"):
            shutil.copytree(PROJECTS / name, root / name, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        self.root = root / "player"
        self.backend = root / "downloader"
        (root / "fake_vitest.py").write_text(FAKE_VITEST)
        m = self.root / "arch/architecture.yaml"
        m.write_text(m.read_text().replace(
            'run: "node_modules/.bin/vitest run --reporter=json --outputFile={report} {ids}"',
            f'run: "{sys.executable} ../fake_vitest.py {{report}} {{ids}}"'))

    def __del__(self):
        self.tmp.cleanup()

    def sub(self, rel: str, a: str, b: str, base: Path | None = None) -> None:
        p = (base or self.root) / rel
        text = p.read_text()
        assert a in text, (rel, a)
        p.write_text(text.replace(a, b, 1))

    def errors(self):
        return lay.check(self.root)[0]

    def rules(self):
        return {r for r, _, _ in self.errors()}

    def ui(self):
        return lay.ui_project(lay.load(self.root))


class PlayerContract(unittest.TestCase):
    def setUp(self):
        self.p = Player()

    def test_example_is_clean_and_linked_to_backend(self):
        self.assertEqual(self.p.errors(), [])
        ui = self.p.ui()
        self.assertEqual(ui.widgets, ["add-download", "library-grid", "player"])
        self.assertIn("GET /v1/library/{}/link", ui.backend.routes)
        self.assertEqual(ui.backend.routes["GET /v1/library/{}/link"]["codes"], {"media_not_found": "not_found"})

    def test_u12_rejects_schema_less_as_t(self):
        api = self.p.root / "src/shared/api/index.ts"
        api.write_text(api.read_text().replace("return schema.parse<T>(data)", "return data as T").replace(
            "export const schema = {\n  parse<T>(data: unknown): T {\n    return data as T\n  },\n}\n\n", ""))
        self.assertTrue(any(r == "U12" for r, _, _ in self.p.errors()))

    def test_backend_resolves_from_the_main_project_inside_a_work_worktree(self):
        """issue #5: api.backend göreli yolu ana projeye göre yazılır; iş worktree'si (<proje>-wt/W-xxxx) onu oradan çözer."""
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
        run = lambda *a, cwd=self.p.root: subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True)
        run("init", "-q", "-b", "main")
        run("add", "-A")
        run("commit", "-q", "-m", "init")
        wt = self.p.root.parent / "player-wt" / "W-0001"
        run("worktree", "add", "-q", "-b", "w1", str(wt))
        ui = lay.ui_project(lay.load(wt))
        self.assertIsNotNone(ui.backend, ui.backend_note)
        self.assertIn("GET /v1/library/{}/link", ui.backend.routes)

    def test_backend_new_error_code_breaks_frontend(self):
        self.p.sub("arch/flows/library/library.yaml", "    not_found: {error: not_found, test: test_link_unknown_media}",
                   "    not_found: {error: not_found, test: test_link_unknown_media}\n    expired:   {error: expired, test: test_link_unknown_media}",
                   self.p.backend)
        self.p.sub("src/app/features/library/errors.py", '    not_found = "media_not_found"',
                   '    not_found = "media_not_found"\n    expired = "media_expired"', self.p.backend)
        self.assertTrue(any(r == "U2" and "media_expired" in m for r, _, m in self.p.errors()))

    def test_backend_route_change_and_stale_code(self):
        self.p.sub("arch/flows/downloads/downloads.yaml", "entry: POST /v1/downloads/{download_id}/cancel",
                   "entry: DELETE /v1/downloads/{download_id}", self.p.backend)
        self.assertIn("U1", self.p.rules())
        p = Player()
        p.sub("src/widgets/player/states.yaml", "      media_not_found:",
              "      media_gone: {label: notFound, test: \"video kitaplıkta yoksa bulunamadı der\"}\n      media_not_found:")
        self.assertTrue(any(r == "U2" and "bildirmiyor" in m for r, _, m in p.errors()))

    def test_api_ts_must_match_contract(self):
        self.p.sub("src/widgets/library-grid/api.ts", "export const browse",
                   "export const peek = () => get<unknown>('/v1/downloads/x')\nexport const browse")
        self.assertTrue(any(r == "U4" and "gizli" in m for r, _, m in self.p.errors()))
        p = Player()
        p.sub("src/widgets/library-grid/api.ts", "export const browse",
              "const LIST = '/v1/downloads'\nexport const peek = () => get<unknown>(LIST)\nexport const browse")
        self.assertTrue(any(r == "U4" and "sabit değil" in m for r, _, m in p.errors()))
        p = Player()
        p.sub("src/widgets/library-grid/api.ts", "export const browse", "export const peek = () => fetch('/x')\nexport const browse")
        self.assertIn("C1", p.rules())

    def test_labels_tests_and_missing_contract(self):
        self.p.sub("src/widgets/add-download/labels.ts", "  video_too_long: 'Video çok uzun; daha kısa bir video seç.',\n", "")
        self.assertIn("U3", self.p.rules())
        p = Player()
        p.sub("src/widgets/player/View.test.tsx", "it('video kitaplıkta yoksa bulunamadı der'", "it('404'")
        self.assertIn("U5", p.rules())
        p = Player()
        (p.root / "src/widgets/player/states.yaml").unlink()
        self.assertIn("U7", p.rules())

    def test_error_test_must_exercise_the_branch(self):
        self.p.sub("src/widgets/player/View.test.tsx",
                   "  expect(await screen.findByRole('alert')).toHaveTextContent('Bu video kitaplıkta yok.')\n", "")
        self.assertTrue(any(r == "U8" and "denetlenmiyor" in m for r, _, m in self.p.errors()))
        p = Player()
        p.sub("src/widgets/player/View.test.tsx", "body: { error: 'media_not_found' }", "body: { error: 'x' }")
        self.assertTrue(any(r == "U8" and "tetiklenmiyor" in m for r, _, m in p.errors()))

    def test_schema_requires_load_states_and_no_todo(self):
        self.p.sub("src/widgets/library-grid/states.yaml", "  error:   {test: \"yüklenemezse hata ve tekrar dene gösterir\"}\n", "")
        self.assertTrue(any(r == "U0" and "error" in m for r, _, m in self.p.errors()))

    def test_page_data_is_checked(self):
        self.p.sub("src/pages/watch/page.ts", "side: [{ widget: 'library-grid' }]", "aside: [{ widget: 'library-list' }]")
        msgs = [m for r, _, m in self.p.errors() if r == "U6"]
        self.assertTrue(any("slot yok: aside" in m for m in msgs))
        self.assertTrue(any("widget yok: library-list" in m for m in msgs))

    def test_verify_run_catches_failing_test(self):
        env_ok = self.p.ui().evaluate(["player"], run=True)[0]
        self.assertTrue(env_ok["ok"], env_ok)
        import os
        os.environ["FAIL"] = "video kitaplıkta yoksa bulunamadı der"
        try:
            got = self.p.ui().evaluate(["player"], run=True)[0]
        finally:
            del os.environ["FAIL"]
        self.assertFalse(got["ok"])
        self.assertTrue(any(r["ok"] is False and "KALDI" in r["detail"] for r in got["rows"]))

    def test_scaffolded_data_widget_starts_red(self):
        lay.scaffold(self.p.root, "widgets", "stats", "data", "last")
        msgs = [(r, m) for r, path, m in self.p.errors() if "widgets/stats" in path]
        self.assertTrue(any(r == "U0" and "TODO" in m for r, m in msgs))

    def test_anchor_lists_backend_endpoints(self):
        text = "\n".join(self.p.ui().anchor())
        self.assertIn("GET /v1/library/{media_id}/link  library.library.link  hata kodları: media_not_found", text)
        self.assertIn("/watch/:mediaId", text)


class PlayerEvents(unittest.TestCase):
    W = "src/widgets/"

    def test_event_graph_is_linked(self):
        p = Player()
        self.assertEqual(p.errors(), [])
        ui = p.ui()
        self.assertEqual(ui.declared_events("add-download"), ({"library.changed"}, set()))
        self.assertEqual(ui.declared_events("library-grid"), (set(), {"library.changed"}))
        self.assertIn("olaylar: yayınlar library.changed", "\n".join(ui.anchor()))

    def test_code_and_contract_must_match(self):
        p = Player()
        p.sub(self.W + "add-download/View.tsx", "if (item?.status === 'done') emit('library.changed', { mediaId: item.media_id })", "void 0")
        self.assertTrue(any(r == "U9" and "kodda yok" in m for r, _, m in p.errors()))
        p = Player()
        p.sub(self.W + "player/View.tsx", "  const [broken, setBroken] = useState(false)", "  const [broken, setBroken] = useState(false)\n  emit('player.started')")
        self.assertTrue(any(r == "U9" and "player.started" in m for r, _, m in p.errors()))
        p = Player()
        p.sub(self.W + "library-grid/View.tsx", "useEvent('library.changed', res.reload)", "const EV = 'library.changed'\n  useEvent('library.changed', res.reload)\n  useEvent(EV, res.reload)")
        self.assertTrue(any(r == "U9" and "sabit değil" in m for r, _, m in p.errors()))

    def test_dead_listener_is_error_and_unheard_emit_is_warning(self):
        p = Player()
        p.sub(self.W + "add-download/View.tsx", "if (item?.status === 'done') emit('library.changed', { mediaId: item.media_id })", "void 0")
        p.sub(self.W + "add-download/states.yaml", 'emits:\n  library.changed: {test: "indirme bitince kitaplığa haber verir"}\n', "")
        self.assertTrue(any(r == "U10" and "ölü dinleme" in m for r, _, m in p.errors()))
        p = Player()
        p.sub(self.W + "library-grid/View.tsx", "  useEvent('library.changed', res.reload)\n", "")
        p.sub(self.W + "library-grid/states.yaml", 'listens:\n  library.changed: {test: "kitaplık değişince listeyi yeniler"}\n', "")
        errors, warns = lay.check(p.root)
        self.assertEqual(errors, [])
        self.assertTrue(any(r == "U10" and "dinleyen widget yok" in m for r, _, m in warns))

    def test_listener_test_must_fire_the_event(self):
        p = Player()
        p.sub(self.W + "library-grid/View.test.tsx", "  act(() => emit('library.changed', { mediaId: 'm9' }))\n", "  act(() => {})\n")
        self.assertTrue(any(r == "U8" and "library.changed" in m for r, _, m in p.errors()))

    def test_bad_event_name_and_contractless_widget(self):
        p = Player()
        p.sub(self.W + "library-grid/states.yaml", "  library.changed: {test", "  Changed: {test")
        self.assertTrue(any(r == "U0" and "olay adı" in m for r, _, m in p.errors()))
        p = Player()
        lay.scaffold(p.root, "widgets", "badge", None, "last")
        p.sub(self.W + "badge/View.tsx", "export default", "import { useEvent } from '@/shared/events'\nexport default")
        p.sub(self.W + "badge/View.tsx", "  return <section", "  useEvent('library.changed', () => {})\n  return <section")
        self.assertTrue(any(r == "U7" and "olay" in m for r, _, m in p.errors()))


class FrontendJobGate(unittest.TestCase):
    def test_gate_and_contract_change_needs_approval(self):
        p = Player()
        git = lambda *a: subprocess.run(["git", *a], cwd=p.root, capture_output=True, text=True, check=True)
        git("init", "-q")
        git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        base = git("rev-parse", "HEAD").stdout.strip()
        problems, reasons = lay.job_gate(p.root, ["widgets.player"], base)
        self.assertEqual((problems, reasons), ([], []))
        p.sub("src/widgets/player/states.yaml", "  unplayable: {test: \"tarayıcı videoyu açamazsa oynatılamadı der\"}\n", "")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "change")
        problems, reasons = lay.job_gate(p.root, ["widgets.player", "widgets.nope"], base)
        self.assertTrue(any("widget yok: widgets.nope" in x for x in problems))
        self.assertTrue(any("widget sözleşmesi değişti" in r for r in reasons))

    def test_nightshift_open_accepts_widget_ids(self):
        import re
        text = (PKG / "scripts" / "nsopen.py").read_text()
        pat = re.search(r're\.fullmatch\(r"([^"]+)", f\)', text).group(1)
        self.assertTrue(re.fullmatch(pat, "widgets.add-download"))
        self.assertTrue(re.fullmatch(pat, "identity.identity.register"))


if __name__ == "__main__":
    unittest.main()
