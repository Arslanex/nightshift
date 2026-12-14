#!/usr/bin/env python3
"""nightshift shape: şekillendirmenin araçları. Şimdilik tek alt komut:

verify-sources <dosya>: sektör karşılaştırmasının (scout) kaynak satırlarını doğrular. Her satırın bağlantısı çekilir ve
birebir kısa alıntı sayfanın görünen metninde aranır: bulunan satır `status: verified`, sayfası açılmayan ya da metni
okunamayan (PDF, betikle yüklenen sayfa) `status: unverified` olur; okunan sayfada alıntısı bulunmayan, bağlantısı ya da
alıntısı olmayan, alıntısı çok kısa ya da uzun satır silinir. Dosya yerinde yeniden yazılır; çıktı masa bedelini, karar
adaylarını ve her birinin kanıtını (iddia, bağlantı, alıntı) verir. Ağ yalnız satırlardaki herkese açık http(s)
adreslerine gider (yerel ve özel ağ adresi reddedilir); proje verisi gönderilmez. Yalnız stdlib.

Dosya biçimi: agents/scout.md'deki YAML bloğu (products, rows).
"""
from __future__ import annotations

import argparse
import html
import http.client
import importlib.machinery
import importlib.util
import ipaddress
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
LEGAL = "legal"
MIN_QUOTE, MAX_QUOTE = 20, 300      # kısa ve birebir: çok kısa alıntı her sayfada "bulunur"
MIN_PAGE = 500                      # görünen metni bundan kısa sayfa okunamamış sayılır (betikle yüklenen)
MIN_PRODUCTS = 3
MAX_BYTES = 3_000_000
TIMEOUT = 20
AGENT = "nightshift-verify-sources"
OFFICIAL = re.compile(r"(?i)((^|\.)((gov|gob|gouv|govt)\.[a-z]{2}|admin\.ch|bund\.de|gc\.ca|go\.(jp|kr|id|th|ke|tz|ug))|\.gov|(^|\.)(europa\.eu|iso\.org|w3\.org|"
                      r"ietf\.org|un\.org|oecd\.org))$")   # devletin ikinci düzey alanı (gov.tr, go.jp, admin.ch), .gov, AB, standart kuruluşu
INLINE = r"a|abbr|b|bdi|bdo|cite|code|data|dfn|em|i|kbd|mark|q|s|samp|small|span|strong|sub|sup|time|u|var|wbr"


class ShapeError(Exception):
    pass


def _load(name: str, rel: str):
    loader = importlib.machinery.SourceFileLoader(name, str(PKG / rel))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def norm(text: str) -> str:
    """Karşılaştırma biçimi: betik ve stil atılır, satır içi etiket boşluksuz, blok etiket boşlukla silinir; varlıklar
    çözülür, tırnak ve tire türleri birleşir, küçük harf, hiç boşluk yok (etiketin bıraktığı boşluk eşleşmeyi bozmasın)."""
    text = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1>", " ", text)
    text = re.sub(rf"(?i)</?(?:{INLINE})\b[^>]*>", "", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    for a, b in (("“", '"'), ("”", '"'), ("„", '"'), ("’", "'"), ("‘", "'"), ("–", "-"), ("—", "-"), ("‑", "-")):
        text = text.replace(a, b)
    return re.sub(r"\s+", "", text).casefold()


def _public(url: str) -> None:
    """Yalnız http(s) ve herkese açık adres: bağlantılar web içeriğinden gelir (yerel ve iç ağa istek atılmaz)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ShapeError("yalnız http(s) bağlantısı")
    if os.environ.get("NIGHTSHIFT_SHAPE_ALLOW_LOCAL") == "1":   # yalnız testlerin yerel sunucusu
        return
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))}
    except (OSError, UnicodeError, ValueError) as exc:
        raise ShapeError(f"adres çözülemedi: {exc}")
    for a in addrs:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise ShapeError(f"yerel ya da özel ağ adresi ({a}) reddedildi")


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> str:
    """Sayfanın ham metni; açılamazsa ShapeError (nedeniyle)."""
    _public(url)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,text/plain,*/*"})
    try:
        with urllib.request.build_opener(_Redirect).open(req, timeout=TIMEOUT) as resp:
            body = resp.read(MAX_BYTES)
            charset = resp.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ShapeError(f"HTTP {exc.code}")
    except ShapeError:
        raise
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        raise ShapeError(f"açılamadı: {getattr(exc, 'reason', exc)}")
    return body.decode(charset, errors="replace")


def emit(products: list[dict], rows: list[dict]) -> str:
    """Satır başına bir JSON nesnesi (YAML akış eşlemesi); ASCII kaçışlı: U+2028 gibi satır sonları dosyayı bozmasın."""
    line = lambda d: "  - " + json.dumps(d, ensure_ascii=True)
    return "\n".join(["# nightshift shape verify-sources: doğrulandı (status: verified | unverified). Kalıcı kayıt değildir:",
                      "# kullanılan satır özellik kartına ve kararın why alanına bağlantı ve alıntıyla girer, sonra dosya silinir.",
                      "products:" if products else "products: []", *map(line, products),
                      "rows:" if rows else "rows: []", *map(line, rows)]) + "\n"


def _evidence(r: dict) -> str:
    return f"      {r.get('product')}: {r.get('claim', '')} — {r.get('url')} \"{r.get('quote')}\"" + (" (çıkarım)" if r["_inf"] else "")


def verify(path: Path, fetcher=fetch, label: str | None = None) -> list[str]:
    """Satırları doğrular, dosyayı yeniden yazar; rapor satırları."""
    ns, dec = _load("nightshift_lib", "bin/nightshift"), _load("nightshift_decisions", "scripts/decisions.py")
    try:
        data = ns.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as exc:
        raise ShapeError(f"{path} okunamadı: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise ShapeError(f"{path}: kök bir eşleme olmalı ve rows listesi taşımalı (products, rows)")
    products = [p for p in data.get("products") or [] if isinstance(p, dict) and p.get("id")]
    ids = [str(p["id"]) for p in products]
    pages: dict[str, str | ShapeError] = {}
    kept, dropped = [], []
    for i, r in enumerate(data["rows"], 1):
        if not isinstance(r, dict):
            dropped.append(f"satır {i}: eşleme değil")
            continue
        where = f"{r.get('product', '?')} · {r.get('feature', '?')}"
        url, quote = str(r.get("url") or "").strip(), str(r.get("quote") or "").strip()
        prod = str(r.get("product") or "")
        why = ("bağlantı ya da alıntı yok" if not url or not quote
               else f"alıntı {len(quote)} karakter (kısa ve birebir olmalı: {MIN_QUOTE}–{MAX_QUOTE})" if not MIN_QUOTE <= len(quote) <= MAX_QUOTE
               else f"ürün '{prod}' products'ta yok (yasal kaynak için product: {LEGAL})" if prod != LEGAL and prod not in ids else None)
        if why:
            dropped.append(f"{where}: {why}")
            continue
        if url not in pages:
            try:
                raw = fetcher(url)
                pages[url] = (ShapeError("PDF: metni okunamadı") if raw.lstrip().startswith("%PDF")
                              else ShapeError("metin iç çerçevede (iframe) ya da betikle yükleniyor olabilir") if re.search(r"(?i)<iframe\b", raw)
                              and not norm(quote) in norm(raw) else norm(raw))
            except ShapeError as exc:
                pages[url] = exc
        page = pages[url]
        row = {k: v for k, v in r.items() if k not in ("status", "note")}
        if isinstance(page, str) and norm(quote) in page:
            kept.append({**row, "status": "verified"})
        elif isinstance(page, str) and len(page) >= MIN_PAGE:
            dropped.append(f"{where}: alıntı sayfada bulunamadı ({url})")
        else:
            note = str(page) if isinstance(page, ShapeError) else "sayfanın görünen metni çok kısa (betikle yükleniyor olabilir)"
            kept.append({**row, "status": "unverified", "note": note})
    path.write_text(emit(products, kept), encoding="utf-8")

    ok = [r for r in kept if r["status"] == "verified"]
    out = [f"{label or path}: {len(data['rows'])} satır · doğrulandı {len(ok)} · doğrulanamadı {len(kept) - len(ok)} · silindi {len(dropped)}"]
    out += [f"  silindi: {d}" for d in dropped]
    out += [f"  doğrulanamadı (sayılmaz): {r.get('product')} · {r.get('feature')}: {r.get('note')}" for r in kept if r["status"] != "verified"]
    if len(ids) < MIN_PRODUCTS:
        out.append(f"uyarı: {len(ids)} ürün var; masa bedeli için {MIN_PRODUCTS} gerekir: ürün satırları yalnız karar adayıdır")
    silent = [p for p in ids if not any(r.get("product") == p for r in ok)]
    if silent:
        out.append(f"uyarı: doğrulanmış satırı olmayan ürün: {', '.join(silent)} (masa bedeli onsuz sayılmaz)")
    feats: dict[str, list[dict]] = {}
    for r in ok:
        feats.setdefault(str(r.get("feature") or "?"), []).append({**r, "_inf": dec.yes(r.get("inferred"))})
    table, cand = [], []
    for f, rs in sorted(feats.items()):
        official = any(r.get("product") == LEGAL and OFFICIAL.search(urllib.parse.urlsplit(str(r.get("url"))).hostname or "") for r in rs)
        firm = {r["product"] for r in rs if r.get("product") != LEGAL and not r["_inf"]}
        prods = sorted({r["product"] for r in rs if r.get("product") != LEGAL})
        if official:
            table.append((f"{f} (yasal)", rs))
        elif len(ids) >= MIN_PRODUCTS and set(ids) <= firm:
            table.append((f"{f} ({', '.join(prods)})", rs))
        else:
            soft = sorted(set(prods) - firm)
            cand.append((f"{f} ({', '.join(sorted(firm)) or ('yasal, resmîliği belirsiz' if not prods else '-')}; {len(firm)}/{len(ids)}"
                         + (f"; yalnız çıkarım: {', '.join(soft)}" if soft else "") + ")", rs))
    out.append("masa bedeli (bütün ürünlerde doğrulanmış ve çıkarım değil, ya da resmî yasal kaynak):")
    for head, rs in table:
        out += [f"  {head}"] + [_evidence(r) for r in rs]
    if not table:
        out.append("  yok")
    if cand:
        out.append("karar adayı (kullanıcıya en çok 3, iştaha etkisiyle):")
        for head, rs in cand:
            out += [f"  {head}"] + [_evidence(r) for r in rs]
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift shape", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify-sources", help="scout kaynaklarını doğrula: bağlantıyı çek, alıntıyı ara; bulunmayanı sil, dosyayı yeniden yaz")
    v.add_argument("file")
    return p


def main(argv: list[str], project: Path) -> int:
    a = build_parser().parse_args(argv)
    try:
        path = Path(a.file)
        lines = verify(path if path.is_absolute() else project / path, label=a.file)
    except (ShapeError, OSError) as exc:
        print(f"nightshift shape: {exc}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
