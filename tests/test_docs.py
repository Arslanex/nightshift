"""Belgeler kodla eşit mi: her komut ve kural kodu anlatılmış, her göreli bağlantı var olan bir dosyaya gidiyor."""
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FENCE = re.compile(r"^(```|~~~).*?^\1", re.S | re.M)
END = r"(?![\w-])"   # "flow" başlığı "flow-diff" ile karşılanmış sayılmasın


def choices(*args: str) -> set[str]:
    """argparse'ın kendi listesi: geçersiz alt komutla çağrılınca "choose from ..." basar (döngüyle eklenenler dahil)."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
        r = subprocess.run([sys.executable, str(ROOT / "bin" / "nightshift"), *args, "zzz-yok"], cwd=tmp, capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": tmp})
    m = re.search(r"choose from (.*)\)", r.stderr)
    assert m, f"nightshift {' '.join(args)}: alt komut listesi okunamadı: {r.stderr[-300:]}"
    names = {x.strip(" '") for x in m.group(1).split(",")}   # 3.12 tırnaksız, 3.13 tırnaklı basar
    assert names and all(re.fullmatch(r"[a-z][a-z\-]*", n) for n in names), names
    return names


def headings(doc: Path) -> str:
    text = FENCE.sub("", doc.read_text(encoding="utf-8"))
    return "\n".join(line for line in text.splitlines() if line.startswith("#"))


def slugs(doc: Path) -> set[str]:
    """Belgedeki başlıkların GitHub çapaları; aynı başlık tekrarlanırsa -1, -2 eklenir."""
    out: set[str] = set()
    seen: dict[str, int] = {}
    for line in headings(doc).splitlines():
        title = re.sub(r"^#+\s*", "", line).strip()
        if "İ" in title:   # GitHub İ'yi i + U+0307 yapar; çapası güvenilir değil: bağlantı verilecek başlık İ taşımasın
            continue
        slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        out.add(slug if n == 0 else f"{slug}-{n}")
    return out


def rule_codes() -> set[str]:
    """Denetim betiklerinin ürettiği kural kodları: ("A1", ...) demetleri ve "S2" if ... else "S3" atamaları."""
    codes: set[str] = set()
    for f in (ROOT / "scripts").glob("*.py"):
        text = f.read_text(encoding="utf-8")
        codes |= set(re.findall(r'\(\s*"([A-Z]{1,2}\d{1,2}|[A-Z]{2})"\s*,', text))
        codes |= set(re.findall(r'"([A-Z]{1,2}\d{1,2})" if ', text)) | set(re.findall(r'else "([A-Z]{1,2}\d{1,2})"', text))
    return codes


class Docs(unittest.TestCase):
    def missing(self, names: set[str], prefix: str, doc: str) -> list[str]:
        text = headings(DOCS / "commands" / doc)
        return sorted(n for n in names if not re.search(rf"{prefix} {re.escape(n)}{END}", text))

    def test_every_nightshift_subcommand_has_a_heading(self):
        names = choices() - {"layout", "plan", "discover", "issue", "env", "shape"}
        self.assertEqual(self.missing(names, "nightshift", "nightshift.md"), [], "docs/commands/nightshift.md başlıklarında yok")

    def test_every_nested_subcommand_has_a_heading(self):
        for sub in ("layout", "plan", "discover", "issue", "env", "shape"):
            self.assertEqual(self.missing(choices(sub), f"nightshift {sub}", f"{sub}.md"), [], f"docs/commands/{sub}.md başlıklarında yok")

    def test_every_rule_code_is_documented(self):
        text = "\n".join((DOCS / name).read_text(encoding="utf-8") for name in ("backend/rules.md", "frontend/overview.md", "deploy/overview.md"))
        codes = rule_codes()
        self.assertTrue({"A1", "C2", "MG", "S3", "P3", "U10"} <= codes, "kural kodu taraması bozuldu")
        missing = sorted(c for c in codes if not re.search(rf"\b{c}\b", text))
        self.assertEqual(missing, [], "docs/backend/rules.md, docs/frontend/overview.md ya da docs/deploy/overview.md'de anlatılmayan kural kodları")

    def test_relative_links_resolve(self):
        files = [ROOT / "README.md", *DOCS.rglob("*.md"), *(ROOT / "agents").glob("*.md"), *(ROOT / "skills").rglob("*.md")]
        broken = []
        for f in files:
            text = re.sub(r"`[^`\n]*`", "", FENCE.sub("", f.read_text(encoding="utf-8")))
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if re.match(r"[a-z]+:", target) or target.startswith("#"):
                    continue
                path = (f.parent / target.split("#", 1)[0]).resolve()
                if not path.exists():
                    broken.append(f"{f.relative_to(ROOT)} → {target}")
        self.assertEqual(broken, [])

    def test_link_anchors_match_headings(self):
        """#çapa bağlantıları başlığın GitHub slug'ına gider (küçük harf, noktalama silinir, boşluk -, Türkçe harf kalır)."""
        files = [ROOT / "README.md", *DOCS.rglob("*.md")]
        broken = []
        for f in files:
            text = re.sub(r"`[^`\n]*`", "", FENCE.sub("", f.read_text(encoding="utf-8")))
            for target in re.findall(r"\]\(([^)\s]*#[^)\s]+)\)", text):
                if re.match(r"[a-z]+:", target):
                    continue
                page, anchor = target.split("#", 1)
                doc = (f.parent / page).resolve() if page else f
                if doc.suffix == ".md" and doc.exists() and anchor not in slugs(doc):
                    broken.append(f"{f.relative_to(ROOT)} → {target}")
        self.assertEqual(broken, [])

    def test_old_docs_are_gone(self):
        for name in ("guide.md", "architecture.md", "backend-layers.md", "getting-started.md", "workflows", "agents.md", "safety.md", "internals.md"):
            self.assertFalse((DOCS / name).exists(), f"docs/{name} yeni belgelere dağıtılmalı")

    def test_shape_round_budget_matches_skill(self):
        """Yeni ürün soru bütçesinin tek kaynağı skills/shape/SKILL.md: 5 tur, tur başına 4, toplam 20."""
        skill = (ROOT / "skills" / "shape" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("en çok 5 tur", skill)
        self.assertIn("toplam en çok 20", skill)
        stale, missing = [], []
        pages = (ROOT / "README.md", DOCS / "user-guide.md", DOCS / "before-you-start.md",
                 DOCS / "architecture" / "internals.md", DOCS / "planning" / "new-project.md", DOCS / "commands" / "slash.md")
        for page in pages:
            text = page.read_text(encoding="utf-8")
            rel = str(page.relative_to(ROOT))
            if re.search(r"en çok dört tur|en çok 4 tur", text):
                stale.append(rel)
            if "5 tur" not in text:
                missing.append(rel)
        self.assertEqual(stale, [], "eski 4 tur bütçesi duruyor")
        self.assertEqual(missing, [], "5 tur bütçesi yazılmamış")

    def test_every_command_doc_is_listed_in_docs_map(self):
        text = (DOCS / "README.md").read_text(encoding="utf-8")
        missing = sorted(p.name for p in (DOCS / "commands").glob("*.md") if p.name != "README.md" and p.name not in text)
        self.assertEqual(missing, [], "docs/README.md komut belgelerini saymıyor")

    def test_every_layout_heading_is_in_the_command_index(self):
        heads = re.findall(r"^### nightshift layout (.+)$", (DOCS / "commands" / "layout.md").read_text(encoding="utf-8"), re.M)
        index = (DOCS / "commands" / "README.md").read_text(encoding="utf-8")
        missing = [h for h in heads if f"`{h}`" not in index]
        self.assertEqual(missing, [], "docs/commands/README.md layout komutunu saymıyor")

    def defined_in(self, path: Path, name: str) -> bool:
        body = path.read_text(encoding="utf-8") if path.exists() else ""
        return bool(re.search(rf"^(?:async )?def {re.escape(name)}\b|^{re.escape(name)}\s*=", body, re.M))

    def test_cited_script_functions_exist(self):
        """Belgedeki `scripts/x.py` `fn` ve `bin/nightshift` `fn` işaretleri tanım dosyasında olmalı."""
        cite = re.compile(r"`((?:scripts/[a-z0-9_]+\.py)|bin/nightshift)` `([A-Za-z_][A-Za-z0-9_]*)`")
        missing = []
        for doc in [ROOT / "README.md", *DOCS.rglob("*.md")]:
            text = doc.read_text(encoding="utf-8")
            for rel, name in cite.findall(text):
                path = ROOT / rel
                if self.defined_in(path, name):
                    continue
                missing.append(f"{doc.relative_to(ROOT)} → {rel} `{name}`")
        self.assertEqual(missing, [], "belgedeki işlev işareti tanım dosyasında yok")

    def test_extracts_have_a_facade(self):
        """Her extract ve iç içe cephe engines haritasında bir yükleyene bağlıdır."""
        loader = importlib.machinery.SourceFileLoader("nightshift_engines", str(ROOT / "scripts" / "engines.py"))
        spec = importlib.util.spec_from_loader("nightshift_engines", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        loose = [row["file"] for row in mod.inventory()["rows"]
                 if row["kind"] in {"extract", "iç içe cephe"} and not row["loaded_by"]]
        self.assertEqual(loose, [], "yükleyeni olmayan extract")

    def test_rule_sources_contain_their_codes(self):
        """rules.md girişindeki `scripts/x.py` (KOD) işaretinin kodu o dosyada geçer."""
        text = (DOCS / "backend" / "rules.md").read_text(encoding="utf-8").split("## Özet tablo", 1)[0]
        cited = re.findall(r"`scripts/([a-z0-9_]+)\.py`\s*\(([^)]+)\)", text)
        self.assertTrue(cited, "rules.md kural kaynağı taraması bozuldu")
        missing = []
        for name, codes in cited:
            body = (ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8")
            for code in re.findall(r"[A-Z]{1,2}\d{0,2}", codes):
                if code not in body:
                    missing.append(f"{name}.py içinde {code} yok")
        self.assertEqual(missing, [], "kural belgesi kodu tanım dosyasında yok")

    def test_internals_lists_scripts_and_unit_tests(self):
        text = (DOCS / "architecture" / "internals.md").read_text(encoding="utf-8")
        scripts = sorted(p.name for p in (ROOT / "scripts").glob("*.py") if p.name not in text)
        tests = sorted(p.name for p in (ROOT / "tests").glob("test_*.py") if p.name not in text)
        self.assertEqual(scripts, [], "docs/architecture/internals.md scripts/ dosyasını saymıyor")
        self.assertEqual(tests, [], "docs/architecture/internals.md test dosyasını saymıyor")
        self.assertIn("3.10, 3.11 ve 3.13", text)

    def test_engines_map_lists_every_script_and_matches_code(self):
        text = (DOCS / "architecture" / "engines.md").read_text(encoding="utf-8")
        scripts = sorted(p.name for p in (ROOT / "scripts").glob("*.py") if f"`{p.name}`" not in text)
        self.assertEqual(scripts, [], "docs/architecture/engines.md scripts/ dosyasını saymıyor")
        res = subprocess.run([sys.executable, str(ROOT / "scripts" / "engines.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_plugin_sources_compile(self):
        res = subprocess.run([sys.executable, str(ROOT / "scripts" / "lint.py")], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

class OldPython(unittest.TestCase):
    """Desteklenen en eski sürümler (3.10+) 3.12'nin f-string genişlemesini (iç içe aynı tırnak, ifadede ters bölü) tanımaz."""

    def test_sources_compile_on_older_python(self):
        import shutil
        def older(p: str) -> bool:
            if not shutil.which(p):
                return False
            out = subprocess.run([p, "-c", "import sys; print(sys.version_info < (3, 12))"], capture_output=True, text=True)
            return out.stdout.strip() == "True"
        old = next((p for p in ("python3.10", "python3.11", "/usr/bin/python3") if older(p)), None)
        if not old:
            self.skipTest("3.12'den eski python yok")
        root = Path(__file__).resolve().parent.parent
        files = [str(p) for p in sorted((root / "scripts").glob("*.py"))] + [str(root / "bin" / "nightshift")]
        files += [str(p) for tree in ("standards", "examples") for p in sorted((root / tree).rglob("*.py"))]
        code = "import sys\nfor f in sys.argv[1:]:\n    compile(open(f, encoding='utf-8').read(), f, 'exec')\n"
        res = subprocess.run([old, "-c", code, *files], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
