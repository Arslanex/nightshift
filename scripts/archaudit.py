"""Harita denetimi: arch/ haritası kodu ve testleri ne kadar doğru anlatıyor. Yalnız script; model çağrısı yok.

Ölçülenler:
- yapı: nightshift layout check hataları ve uyarıları (kural başına);
- kapsam: koddaki her giriş (uç, komut, iş) bir akışta mı;
- niyet = kod: akışın girişi, servisi, adımları, sırası ve hata kodları kodla aynı mı (verify satırları, testler hariç);
- test bağı: her dal var olan bir teste bağlı mı; bağsız dal için o dalı gerçekten sınayan test var mı
  (feature'ın testi, servis metodunu çağırıyor ve dalın hata kodunu söylüyor; ok dalında hiçbir hata kodunu söylemiyor);
  bağlı test o metodu hiç anmıyorsa şüpheli; aynı adlı test akışa eşit yakınlıkta birden çok dosyadaysa belirsiz;
- kartlar: paket kartlarının durumu (onaylandı, bekliyor, bayat);
- gözden geçirme: akışların kullanıcıyla gözden geçirme durumu (doğru, yanlış, bilmiyorum, bayat, bakılmadı).
"""
from __future__ import annotations

import ast
import re
from collections import Counter

MISSING = {"eksik", "TODO", "None", ""}


GENERIC = {"get", "list", "set", "update", "delete", "remove", "add", "pop", "run", "create", "save", "items", "keys",
           "values", "find", "send", "load", "read", "write", "close", "open", "start", "stop", "call", "execute", "check"}


class Body:
    """Bir test fonksiyonu: çağrılan adlar ve alıcıları, geçen dizgeler/öznitelikler, hata beklentisi var mı."""
    __slots__ = ("calls", "words", "raises")

    def __init__(self, calls: dict[str, set[str]], words: set[str], raises: bool):
        self.calls, self.words, self.raises = calls, words, raises

    def merge(self, other: "Body") -> "Body":
        calls = {k: set(v) for k, v in self.calls.items()}
        for k, v in other.calls.items():
            calls.setdefault(k, set()).update(v)
        return Body(calls, self.words | other.words, self.raises or other.raises)


class Bodies:
    """Test fonksiyonu gövdeleri (dosya başına bir kez ayrıştırılır). Canlı ortam grupları (smoke vb.) de okunur ki
    bağlı testleri denetlenebilsin; ama aday olamazlar."""

    def __init__(self, p, am):
        self.p, self.am = p, am
        self.usable = am._branch_tests(p.tests)
        self.by_key: dict[tuple[str, str], Body] = {}
        for rel in sorted({h[0] for hits in p.tests.values() for h in hits}):
            try:
                tree = ast.parse((p.cfg.project / rel).read_text(encoding="utf-8", errors="replace"))
            except (OSError, SyntaxError):
                continue
            consts = {n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                      and isinstance(n.value.value, str)}   # modül sabitleri (URL = "/v1/...")
            funcs = [fn for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))]
            helpers = {fn.name: _body(fn) for fn in funcs if not fn.name.startswith("test_")}
            for fn in funcs:
                if fn.name.startswith("test_"):
                    body = _body(fn)
                    for h in set(body.calls) & set(helpers):   # dosyadaki yardımcı (ör. _overview) servisi çağırıyorsa test de çağırır
                        body = body.merge(helpers[h])
                    body.words |= consts
                    self.by_key[(rel, fn.name)] = body

    def of_feature(self, rel: str, feature: str) -> bool:
        return f"/features/{feature}/" in "/" + rel or self.am._tests_feature(self.p, rel, feature)

    def mentions(self, name: str, rel: str, meth: str, path: str) -> bool:
        body = self.by_key.get((rel, name))
        if body is None:
            return True   # ayrıştırılamadı: şüpheli denmez
        if meth in body.calls or meth in body.words:
            return True
        if not path:
            return False
        segs = [x for x in path.strip("/").split("/") if x]
        part = lambda xs: "/".join("[^/]+" if x.startswith("{") else re.escape(x) for x in xs)
        pats = [re.compile("^/" + part(segs) + r"/?($|\?)")]
        if any(not x.startswith("{") for x in segs[-2:]):   # göreli yol (base + "/x"): son iki parça yeter
            pats.append(re.compile("/" + part(segs[-2:]) + r"/?($|\?)"))
        return any(w.startswith("/") and any(rx.search(w) for rx in pats) for w in body.words)


def _text(node) -> str | None:
    """Dizge sabiti ya da f-string (değişken parçalar {x} olur: "/v1/items/{x}/login")."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{x}" for v in node.values)
    return None


def _body(fn) -> Body:
    calls: dict[str, set[str]] = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute):
                try:
                    recv = ast.unparse(n.func.value).lower()
                except Exception:   # noqa: BLE001
                    recv = ""
                calls.setdefault(n.func.attr, set()).add(recv)
            elif isinstance(n.func, ast.Name):
                calls.setdefault(n.func.id, set()).add("")
    inner = {id(v) for n in ast.walk(fn) if isinstance(n, ast.JoinedStr) for v in n.values}
    words = {t for n in ast.walk(fn) if id(n) not in inner and (t := _text(n)) is not None} | \
            {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    raises = "raises" in calls or any(isinstance(n, (ast.With, ast.AsyncWith)) and "raises" in ast.unparse(n.items[0].context_expr)
                                      for n in ast.walk(fn) if isinstance(n, (ast.With, ast.AsyncWith)) and n.items)
    return Body(calls, words, raises)


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _deeper(rel: str, pkg: str) -> bool:
    """Test, servisin paketinden daha alt bir paketin klasöründe mi (ör. password/ servisine password/reset/ testi)."""
    rest = ("/" + rel).split(pkg, 1)[1]
    return "/" in rest


def _marks(code, values: dict) -> set[str]:
    if not isinstance(code, str) or not code:
        return set()
    return {code, code.lower(), values.get(code)} - {None}


def candidates(b: Bodies, flow: dict, branch: str, values: dict, service_file: str) -> list[tuple[str, str, int]]:
    """Bağsız dalı sınayan testler: (ad, dosya, satır).
    - test feature'ın testidir; servisin kendi alt paketinin test klasöründe (daha altında değil) ya da sınıf adını anar;
    - servis metodunu çağırır; genel adlı metotta (get, run, ...) alıcı servisi anmalı (service, svc, sınıf adı, kavram);
    - hata dalı: dalın hata kodunu söyler; ok dalı: hiçbir hata kodunu söylemez, hata beklemez (raises), adı olumsuz
      değildir, adı metodu söyler ve bu akışın başka dalına bağlı değildir;
    - adı başka dosyada da olan test, ancak akışa en yakın tek dosya buysa aday olur (verify de onu seçer)."""
    spec = flow["spec"]
    outs = {str(k): v for k, v in spec["outcomes"].items() if isinstance(v, dict)}
    oc = outs.get(branch, {})
    service = str(spec.get("service", ""))
    cls, _, meth = service.partition(".")
    code = oc.get("error")
    codes = set().union(*(_marks(o.get("error"), values) for o in outs.values()))
    want = _marks(code, values)
    if code and not want:
        return []
    used = {str(o.get("test")) for o in outs.values()}
    pkg = "/" + service_file.rsplit("/", 1)[0] + "/" if service_file.startswith("features/") else None
    hints = {"service", "svc", cls.lower(), _snake(cls)} | ({pkg.strip("/").rsplit("/", 1)[-1]} if pkg else set())
    out = []
    for (rel, name), body in b.by_key.items():
        if name not in b.usable or meth not in body.calls or not b.of_feature(rel, flow["feature"]):
            continue
        if not ((pkg and pkg in "/" + rel and not _deeper(rel, pkg)) or cls in body.calls or cls in body.words):
            continue   # aynı adlı metot başka serviste: testin yeri ya da sınıf adı bağlamalı
        if meth in GENERIC and not any(h and h in r for r in body.calls[meth] for h in hints):
            continue   # params.get(...) servis çağrısı değildir
        if code:
            if not body.words & want:
                continue
        elif body.words & codes or body.raises or b.am.NEGATIVE.search(name) or name in used or meth not in name:
            continue
        hits = b.p.test_hits(flow, name)   # aynı adlı başka dosya varsa bu dosya en yakın ve tek olmalı
        if len(hits) == 1 and hits[0][0] == rel:
            out.append((name, rel, hits[0][2]))
    return out


def audit(p, am, af, check_result, target: str | None = None, files: list[str] | None = None) -> dict:
    """Ölçümler sözlüğü; render() ekrana çevirir. files verilirse yalnız o akış dosyaları (keşif yeni yazdıklarına bakar)."""
    errors, warns = check_result
    feat = target.removeprefix("features/") if target else None
    if feat and feat not in p.cfg.inventory.get("features", []):
        raise ValueError(f"feature envanterde yok: {feat}")
    flows = [f for f in p.flows if (not feat or f["feature"] == feat) and (files is None or f["file"] in files)]
    b = Bodies(p, am)
    res: dict = {"errors": Counter(r for r, _, _ in errors), "warns": Counter(r for r, _, _ in warns), "scope": feat,
                 "flows": len(flows), "features": {}, "linkable": [], "ambiguous": [], "untested": [],
                 "suspect": [], "dup_names": [], "drift": Counter(), "uncovered": []}
    # kapsam: girişin servisi hiçbir akışta yok
    services = {str(f["spec"].get("service")) for f in p.flows if isinstance(f["spec"], dict)}
    entries = 0
    for e in am.entries(p):
        for service, f in am.entry_feature(e).items():
            if feat and f != feat:
                continue
            if not re.fullmatch(r"[A-Z]\w*\.[a-z_]\w*", service) or service.split(".")[1].startswith("model_"):   # şema doğrulaması servis değil
                continue
            entries += 1
            if service not in services:
                res["uncovered"].append(f"{e.get('kind')} {e.get('name') or e.get('path') or ''} -> {service}".strip())
    res["entries"] = entries
    values_of: dict[str, dict] = {}
    for f in flows:
        st = res["features"].setdefault(f["feature"], Counter())
        st["flows"] += 1
        spec = f["spec"]
        if not isinstance(spec, dict) or not isinstance(spec.get("outcomes"), dict):
            res["drift"]["şema"] += 1
            continue
        steps = [s for s in spec.get("steps") or [] if isinstance(s, dict)] if isinstance(spec.get("steps"), list) else []
        text = lambda v: isinstance(v, str) and bool(v.strip())
        st["described"] += text(spec.get("summary")) and all(text(s.get("do")) for s in steps)
        try:
            rows = p.evaluate(f)
            service_file = (p.derive(f)["service"] or "").partition(":")[0]
        except (KeyError, AttributeError, TypeError, ValueError):   # tanım bozuk: şema sayılır, dalları yine sayılır
            rows, service_file = [("şema", False, "")], ""
        bad = [r[0] for r in rows if not r[0].startswith("dal ") and r[1] is False]
        for r in bad:
            res["drift"][r] += 1
        st["code_ok"] += not bad
        values = values_of.setdefault(f["feature"], am._code_values(p.idx, f["feature"]))
        meth = str(spec.get("service", "")).partition(".")[2]
        entry = str(spec.get("entry", ""))
        path = entry.partition(" ")[2] if entry.split(" ")[0].isupper() else ""
        outcomes = {str(k): v for k, v in spec["outcomes"].items() if isinstance(v, dict)}
        for name, oc in outcomes.items():
            st["branches"] += 1
            test = str(oc.get("test"))
            hits = p.test_hits(f, test)
            if hits:
                st["linked"] += 1
                if len({h[0] for h in hits}) > 1:   # en yakın sırada bile birden çok dosya: verify hepsini koşar, ama bağ belirsiz
                    res["dup_names"].append((f["id"], name, test, len(hits)))
                elif oc.get("from") != "entry" and not b.mentions(test, hits[0][0], meth, path):
                    res["suspect"].append((f["id"], name, test, f"{hits[0][0]}:{hits[0][2]}"))
                continue
            cands = candidates(b, f, name, values, service_file)
            if len(cands) == 1:
                st["linkable"] += 1
                res["linkable"].append((f, name, *cands[0]))
            elif cands:
                st["ambiguous"] += 1
                res["ambiguous"].append((f["id"], name, [c[0] for c in cands]))
            else:
                st["untested"] += 1
                res["untested"].append((f["id"], name, test))
        st["complete"] += all(r[1] is not False for r in rows)   # verify'ın "tam"ı: değerlendirmenin her satırı doğru
    res["cards"] = Counter(state for pkg, state, _ in af.review_states(p) if not feat or pkg == f"features/{feat}")
    try:
        res["reviews"] = Counter(st for _, st, _, _ in af.flow_review_states(p, am, feat))
    except ValueError as exc:   # bozuk kayıt dosyası: denetim yine çalışır, satır sorunu söyler
        res["reviews"], res["reviews_error"] = Counter(), str(exc)
    return res


def render(res: dict, details: bool = False) -> list[str]:
    tot = Counter()
    for st in res["features"].values():
        tot.update(st)
    pct = lambda a, b: f"%{round(100 * a / b)}" if b else "-"
    rules = lambda c: ", ".join(f"{k} {n}" for k, n in c.most_common())
    out = ["harita denetimi (script; kod ve testlerden ölçülür)"]
    out.append(f"  yapı        {sum(res['errors'].values())} hata, {sum(res['warns'].values())} uyarı" + (" (tüm proje)" if res.get("scope") else "")
               + (f"  ({rules(res['errors'] + res['warns'])})" if res["errors"] or res["warns"] else ""))
    out.append(f"  kapsam      {res['entries'] - len(res['uncovered'])}/{res['entries']} giriş bir akışta"
               + (f"; akışsız: {', '.join(res['uncovered'][:5])}" if res["uncovered"] else ""))
    out.append(f"  niyet=kod   {tot['code_ok']}/{res['flows']} akış kodla aynı ({pct(tot['code_ok'], res['flows'])})"
               + (f"; ayrılan {res['flows'] - tot['code_ok']} akış, sebebe göre akış sayısı (bir akışta birden çok sebep olabilir): "
                  f"{rules(res['drift'])}" if res["drift"] else ""))
    out.append(f"  test bağı   {tot['linked']}/{tot['branches']} dal bir teste bağlı ({pct(tot['linked'], tot['branches'])})")
    out.append(f"  tam         {tot['complete']}/{res['flows']} akış eksiksiz: kodla aynı, her dalın testi var ({pct(tot['complete'], res['flows'])}; "
               "verify ile aynı sayı); testlerin geçtiğini verify --run söyler")
    out.append(f"  açıklama    {tot['described']}/{res['flows']} akışın insan dilinde özeti ve her adımının cümlesi var "
               f"({pct(tot['described'], res['flows'])}; yazmak: /nightshift:describe <özellik>)")
    missing = tot["branches"] - tot["linked"]
    if missing:
        out.append(f"              bağsız {missing} dal: {tot['linkable']} dalı sınayan test var (bağlanmamış), "
                   f"{tot['ambiguous']} dalda birden çok aday, {tot['untested']} dal gerçekten testsiz")
    if res["suspect"]:
        out.append(f"              şüpheli bağ: {len(res['suspect'])} (bağlı test servis metodunu ve ucu hiç anmıyor)")
    if res["dup_names"]:
        out.append(f"              belirsiz bağ: {len(res['dup_names'])} (aynı adlı test akışa eşit yakınlıkta birden çok dosyada; verify hepsini koşar)")
    c = res["cards"]
    out.append(f"  kartlar     {sum(c.values())} paket: {c.get('onaylandı', 0)} onaylı, {c.get('bekliyor', 0)} bekliyor, "
               f"{c.get('bayat', 0)} bayat" + (f", {c['kart yok']} kartsız" if c.get("kart yok") else ""))
    r = res.get("reviews") or Counter()
    if res.get("reviews_error"):
        out.append(f"  gözden geçirme {res['reviews_error']}")
    elif r:
        out.append(f"  gözden geçirme {sum(r.values()) - r.get('bakılmadı', 0)}/{sum(r.values())} akış kullanıcıyla bakıldı: "
                   + ", ".join(f"{k} {r[k]}" for k in ("doğru", "yanlış", "bilmiyorum", "bayat") if r.get(k))
                   + ("" if sum(r.values()) - r.get("bakılmadı", 0) else "henüz yok")
                   + (" (bayat: bakıldıktan sonra niyet ya da kod değişti, yeniden sorulur)" if r.get("bayat") else ""))
    if len(res["features"]) > 1:
        out.append("  özellik     akış  kodla aynı  tam  dal  bağlı  bağlanabilir  testsiz")
        for name, st in sorted(res["features"].items(), key=lambda kv: (kv[1]["linked"] / (kv[1]["branches"] or 1), kv[0])):
            out.append(f"    {name:16} {st['flows']:4}  {st['code_ok']:10}  {st['complete']:3}  {st['branches']:3}  {st['linked']:5}  "
                       f"{st['linkable']:12}  {st['untested']:7}")
    if details:
        for f, name, test, rel, line in res["linkable"]:
            out.append(f"  bağlanabilir  {f['id']} {name}: {test}  {rel}:{line}")
        for ident, name, names in res["ambiguous"]:
            out.append(f"  aday çok      {ident} {name}: {', '.join(sorted(names)[:4])}")
        for ident, name, test, where in res["suspect"]:
            out.append(f"  şüpheli       {ident} {name}: {test}  {where}")
        for ident, name, test, n in res["dup_names"]:
            out.append(f"  belirsiz      {ident} {name}: {test} ({n} dosyada)")
        for ident, name, _ in res["untested"]:
            out.append(f"  testsiz       {ident} {name}")
    nxt = []
    if res["linkable"]:
        nxt.append(f"nightshift layout audit --write-tests ({len(res['linkable'])} bağı akış dosyalarına yazar; git diff ile gözden geçir)")
    if not details and (missing or res["suspect"] or res["dup_names"]):
        nxt.append("nightshift layout audit --details (her satırı dosya:satır ile listeler)")
    if res["drift"]:
        nxt.append("nightshift layout verify (kodla ayrılan akışlar)")
    out += [f"  sıradaki    {n}" for n in nxt]
    return out


def write_tests(p, res: dict) -> tuple[list[str], list[str]]:
    """Bağlanabilir dalların 'test: eksik' değerini bulunan testle değiştirir; yalnız o satıra dokunur.
    Dönüş: (yazılanlar, yazılamayanlar: dal satırı bulunamadı ya da değer eksik/TODO değil)."""
    done, skipped = [], []
    by_file: dict[str, list] = {}
    for f, name, test, rel, line in res["linkable"]:
        by_file.setdefault(f["file"], []).append((f["key"], name, test, rel, line))
    for file, items in sorted(by_file.items()):
        path = p.cfg.project / file
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for key, branch, test, rel, line in items:
            i = _branch_line(lines, key, branch)
            ok = False
            if i is not None:
                indent = len(lines[i]) - len(lines[i].lstrip())
                for j in range(i, len(lines)):
                    if j > i and lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                        break
                    new = MISSING_VALUE.sub(lambda m: m.group(1).rstrip() + " " + test, lines[j], count=1)
                    if new != lines[j]:
                        lines[j], ok = new, True
                        break
            (done if ok else skipped).append(f"{file}#{key} {branch}: {test}  ({rel}:{line})")
        path.write_text("".join(lines), encoding="utf-8")
    return done, skipped


MISSING_VALUE = re.compile(r"""(\btest:[ \t]*)(?:eksik|TODO|"eksik"|'eksik'|"TODO"|'TODO'|""|'')?(?=[ \t]*(?:[,}]|#|\r?\n|$))""")


def _branch_line(lines: list[str], key: str, branch: str) -> int | None:
    """Akışın outcomes bloğunun doğrudan çocuğu olan dal satırı (blok biçimi; tek satırlık outcomes: {...} desteklenmez)."""
    top = re.compile(rf"""^(["']?){re.escape(key)}\1\s*:""")
    start = next((i for i, s in enumerate(lines) if top.match(s)), None)
    if start is None:
        return None
    outcomes = child = None
    for i in range(start + 1, len(lines)):
        s = lines[i]
        if not s.strip() or s.lstrip().startswith("#"):
            continue
        ind = len(s) - len(s.lstrip())
        if ind == 0:
            return None   # sonraki akış
        if outcomes is None:
            if re.match(r"^\s+outcomes\s*:\s*(#.*)?$", s):
                outcomes = ind
            continue
        if ind <= outcomes:
            return None   # outcomes bloğu bitti
        child = ind if child is None else child
        if ind == child and re.match(rf"""^\s+(["']?){re.escape(branch)}\1\s*:""", s):
            return i
    return None
