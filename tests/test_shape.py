"""nightshift shape testleri (sektör karşılaştırmasının kaynak doğrulaması). Ağa çıkmaz: yerel sunucu ve sahte çekici."""
import http.server
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent


def load(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


shape = load("shape_lib", PKG / "scripts" / "shape.py")
ns = load("ns_lib", PKG / "bin" / "nightshift")
FILL = "<p>" + "Lorem ipsum dolor sit amet. " * 25 + "</p>"     # okunmuş sayılacak kadar görünen metin

PAGES = {
    "https://a.example/docs": "<html><body><p>Applicants can <b>upload documents</b> in PDF &amp; JPG.</p>"
                              "<p>Reviewers score each application on a rubric.</p><p>Price <b>$10</b>/mo per seat</p>"
                              "<script>var x='hidden quote from a script';</script>" + FILL + "</body></html>",
    "https://b.example/help": "<p>Upload documents (PDF only).</p><p>Status emails are sent when the status changes.</p>" + FILL,
    "https://c.example/features": "<div>Upload documents with drag and drop.</div><div>Reviewers score — blind review.</div>" + FILL,
    "https://www.mevzuat.gov.tr/kvkk": "<p>Kişisel veriler, işlendikleri amaç için gerekli olan süre kadar muhafaza edilir.</p>" + FILL,
    "https://blog.example/gdpr": "<p>Data must be erased without undue delay on request.</p>" + FILL,
    "https://c.example/app": "<div id=root></div>",                                  # betikle yüklenen
    "https://law.example/doc.pdf": "%PDF-1.7 ...",
    "https://law.example/frame": '<iframe src="https://other.example/body"></iframe>' + FILL,   # başka alan adı: izlenmez
    "https://law.example/framed": "<iframe src='javascript:x'></iframe><iframe src=data:a></iframe><iframe src=//ads.example/a>"
                                  "</iframe><iframe src=/x></iframe><iframe src=/y></iframe><iframe src=/body></iframe>" + FILL,  # aynı alan adı: süzülüp izlenir
    "https://law.example/body": "<p>Veri sorumlusu kişisel verileri güvenli biçimde saklar.</p>" + FILL,
    "https://law.example/x": FILL, "https://law.example/y": FILL,
    "https://law.example/shell": "<iframe src=/inner></iframe>" + FILL, "https://law.example/inner": "<iframe src=/deep></iframe>",
}


def fake(url: str) -> str:
    if url == "https://down.example/x":
        raise shape.ShapeError("HTTP 503")
    return PAGES[url]


def row(product, feature, url, quote, claim="c", inferred=False):
    return {"product": product, "feature": feature, "claim": claim, "inferred": inferred, "url": url, "date": "2026-12-14", "quote": quote}


PRODUCTS = [{"id": x, "name": f"Ürün {x}", "url": f"https://{x.lower()}.example"} for x in "ABC"]
ROWS = [
    row("A", "belge yükleme", "https://a.example/docs", "Applicants can upload documents in PDF & JPG.", "PDF ve JPG"),
    row("B", "belge yükleme", "https://b.example/help", "Upload documents (PDF only)."),
    row("C", "belge yükleme", "https://c.example/features", "Upload documents with drag and drop."),
    row("A", "puanlama", "https://a.example/docs", "Reviewers score each application on a rubric."),
    row("C", "puanlama", "https://c.example/features", "Reviewers score — blind review.", inferred="yes"),     # yes da çıkarım
    row("A", "fiyat", "https://a.example/docs", "Price $10/mo per seat"),                                    # satır içi etiket
    row("B", "puanlama", "https://b.example/help", "Reviewers score with artificial intelligence."),          # uydurma
    row("A", "gizli", "https://a.example/docs", "hidden quote from a script"),                              # betik metni sayılmaz
    row("A", "kısa", "https://a.example/docs", "PDF"),                                                      # her sayfada bulunur
    row("C", "SSO", "https://down.example/x", "Single sign-on for every workspace"),
    row("C", "panel", "https://c.example/app", "Dashboard shows every application"),
    row("D", "x", "https://a.example/docs", "Applicants can upload documents"),
    {"product": "A", "feature": "y", "claim": "alıntısız", "url": "https://a.example/docs"},
    row("legal", "saklama süresi", "https://www.mevzuat.gov.tr/kvkk", "işlendikleri amaç için gerekli olan süre kadar muhafaza edilir"),
    row("legal", "silme talebi", "https://blog.example/gdpr", "Data must be erased without undue delay"),
    row("legal", "imha", "https://law.example/doc.pdf", "kişisel veriler silinir, yok edilir"),
    row("legal", "anonim", "https://law.example/frame", "kişisel veriler anonim hâle getirilir"),
    row("legal", "güvenlik", "https://law.example/framed", "kişisel verileri güvenli biçimde saklar"),
    row("legal", "kabuk", "https://law.example/shell", "metin iç içe çerçevenin en dibinde durur"),   # boş çerçeve: silinmez
]


def emit(products: list[dict], rows: list[dict]) -> str:
    """Satır başına bir JSON nesnesi (YAML akış eşlemesi); ASCII kaçışlı: U+2028 gibi satır sonları dosyayı bozmasın."""
    line = lambda d: "  - " + json.dumps(d, ensure_ascii=True)
    return "\n".join(["# nightshift shape verify-sources: doğrulandı (status: verified | unverified). Kalıcı kayıt değildir:",
                      "# kullanılan satır özellik kartına ve kararın why alanına bağlantı ve alıntıyla girer, sonra dosya silinir.",
                      "products:" if products else "products: []", *map(line, products),
                      "rows:" if rows else "rows: []", *map(line, rows)]) + "\n"


class VerifySources(unittest.TestCase):
    def setUp(self):
        self.text = emit(PRODUCTS, ROWS)

    def test_keeps_only_quotes_found_on_the_page_and_shows_the_evidence(self):
        text = "\n".join(shape.verify(self.text, fetcher=fake))
        self.assertIn("kaynaklar: 19 satır · doğrulandı 9 · doğrulanamadı 5 · silindi 5", text)
        for gone in ("B · puanlama: alıntı sayfada bulunamadı", "A · gizli: alıntı sayfada bulunamadı", "A · kısa: alıntı 3 karakter",
                     "ürün 'D' products'ta yok", "A · y: bağlantı ya da alıntı yok"):
            self.assertIn(gone, text)
        for unverified in ("C · SSO: HTTP 503", "C · panel: sayfanın görünen metni çok kısa", "legal · imha: PDF", "legal · anonim: metin okunamayan bir iç çerçevede", "legal · kabuk: metin okunamayan bir iç çerçevede"):
            self.assertIn(f"doğrulanamadı (sayılmaz): {unverified}", text)
        self.assertIn('masa bedeli (bütün ürünlerde doğrulanmış ve çıkarım değil, ya da resmî yasal kaynak):\n  belge yükleme (A, B, C)\n'
                      '      A: PDF ve JPG — https://a.example/docs "Applicants can upload documents in PDF & JPG."', text)
        self.assertIn("  saklama süresi (yasal)", text)
        self.assertIn("  silme talebi (yasal, resmîliği belirsiz; 0/3)", text)                    # resmî olmayan site masa bedeli değil
        self.assertIn("  puanlama (A; 1/3; yalnız çıkarım: C)", text)
        self.assertIn('Reviewers score — blind review." (çıkarım)', text)
        self.assertIn("  fiyat (A; 1/3)", text)
        self.assertIn('güvenlik (yasal, resmîliği belirsiz; 0/3)\n      legal: c — https://law.example/framed "kişisel verileri', text)  # çerçevedeki metin
        self.assertNotIn("artificial", text)

    def test_page_charset_is_read_when_the_header_has_none(self):
        body = '<meta http-equiv="Content-Type" content="text/html; charset=windows-1254"><p>işlendikleri amaç</p>'.encode("cp1254")
        self.assertIn("işlendikleri amaç", shape.decode(body, None))             # başlıksız eski resmî sayfa
        self.assertIn("işlendikleri", shape.decode("işlendikleri".encode(), "utf-8"))
        self.assertEqual(shape.decode(b"abc<meta charset=nope>", None), "abc<meta charset=nope>")   # bilinmeyen ad: utf-8

    def test_odd_characters_and_quoted_quotes_survive(self):
        odd = 'a: b # c   "q" \\ {x} [y] ğİş'
        rows = [row("A", odd, "https://a.example/docs", '"Applicants can upload documents"')]
        text = "\n".join(shape.verify(emit(PRODUCTS[:1], rows), fetcher=fake))
        self.assertIn(f"  {odd} (A; 1/1)", text)
        self.assertIn('https://a.example/docs "Applicants can upload documents"', text)       # alıntının kendi tırnağı çiftlenmez

    def test_thin_evidence_is_said_out_loud(self):
        text = "\n".join(shape.verify(emit(PRODUCTS[:2], [row("A", "belge yükleme", "https://a.example/docs", "Applicants can upload documents"),
                                                           row("B", "x", "https://down.example/x", "Single sign-on for every workspace")]), fetcher=fake))
        self.assertIn("uyarı: 2 ürün var; masa bedeli için 3 gerekir", text)
        self.assertIn("uyarı: doğrulanmış satırı olmayan ürün: B", text)
        self.assertIn("masa bedeli (", text)
        self.assertIn("  yok", text)

    def test_official_hosts(self):
        for host in ("www.mevzuat.gov.tr", "kvkk.gov.tr", "eur-lex.europa.eu", "www.legislation.gov.uk", "www.ftc.gov", "www.admin.ch", "www.iso.org"):
            self.assertTrue(shape.OFFICIAL.search(host), host)
        for host in ("go.example.com", "gdpr-info.eu", "admin.example.org", "mygov.com", "gov.example.com", "go.dev", "admin.stripe.com",
                     "bund.example.com", "mevzuat.example.com", "gc.example.com", "gov.saldirgan.com", "admin.io", "go.co", "gc.example.ca"):
            self.assertFalse(shape.OFFICIAL.search(host), host)

    def test_bad_file_is_refused(self):
        with self.assertRaisesRegex(shape.ShapeError, "^kaynaklar: kök bir eşleme"):
            shape.verify("- a\n", fetcher=fake)
        with self.assertRaisesRegex(shape.ShapeError, "^kaynaklar: kök bir eşleme"):
            shape.verify("", fetcher=fake)                                                # boş girdi

    def test_only_public_http_links_are_fetched(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "http://127.0.0.1:9/x", "http://localhost/x", "http://169.254.169.254/latest",
                    "http://10.0.0.1/", "http://a b.example/x"):
            with self.assertRaises(shape.ShapeError, msg=url):
                shape.fetch(url)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/gone":
            self.send_response(404)
            self.end_headers()
            return
        if self.path == "/jump":
            self.send_response(302)
            self.send_header("Location", "ftp://example.com/x")
            self.end_headers()
            return
        body = ("<p>Teklif son tarihten sonra kabul edilmez.</p>" + FILL).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Command(unittest.TestCase):
    def test_cli_reads_stdin_and_writes_nothing(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
                rows = [row("A", "son tarih", f"{base}/p", "Teklif son tarihten sonra kabul edilmez."),
                        row("A", "silinen", f"{base}/gone", "bu sayfa artık yok ki"), row("A", "yönlenen", f"{base}/jump", "yerel dosyaya yönlenir mi")]
                cmd = [sys.executable, str(PKG / "bin" / "nightshift"), "shape", "verify-sources", "-"]
                run = lambda env, text: subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, input=text, env={**os.environ, "CLAUDE_PROJECT_DIR": tmp, **env})
                r = run({}, emit(PRODUCTS[:1], rows))
                self.assertIn("A · son tarih: yerel ya da özel ağ adresi", r.stdout)       # varsayılan: yerel adres reddedilir
                r = run({"NIGHTSHIFT_SHAPE_ALLOW_LOCAL": "1"}, emit(PRODUCTS[:1], rows))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("kaynaklar: 3 satır · doğrulandı 1 · doğrulanamadı 2 · silindi 0", r.stdout)
                self.assertIn("HTTP 404", r.stdout)
                self.assertIn("A · yönlenen: yalnız http(s) bağlantısı", r.stdout)       # yönlendirme de denetlenir
                self.assertEqual([p.name for p in Path(tmp).iterdir()], [".git"])        # hiçbir dosya yazılmaz
                r = run({}, "")
                self.assertEqual(r.returncode, 2)
                self.assertIn("nightshift shape: kaynaklar: kök bir eşleme olmalı", r.stderr)
                r = subprocess.run([*cmd[:-1], "k.yaml"], cwd=tmp, capture_output=True, text=True)
                self.assertEqual(r.returncode, 2)
                self.assertIn("dosya okunmaz (k.yaml): YAML'ı standart girdiden ver", r.stderr)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_agents_cannot_run_shape(self):
        guard = PKG / "scripts" / "guard_bash.py"
        for agent in ("nightshift:writer", "nightshift:tester", "nightshift:reviewer", "nightshift:deployer"):
            payload = {"tool_name": "Bash", "tool_input": {"command": "nightshift shape verify-sources s.yaml"}, "agent_type": agent,
                       "cwd": tempfile.gettempdir()}
            r = subprocess.run([sys.executable, str(guard)], input=json.dumps(payload), capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, f"{agent}: {r.stderr}")


if __name__ == "__main__":
    unittest.main()
