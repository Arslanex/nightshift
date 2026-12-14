"""Belgeler kodla eşit mi: her komut ve kural kodu anlatılmış, her göreli bağlantı var olan bir dosyaya gidiyor."""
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
        code = "import sys\nfor f in sys.argv[1:]:\n    compile(open(f, encoding='utf-8').read(), f, 'exec')\n"
        res = subprocess.run([old, "-c", code, *files], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
