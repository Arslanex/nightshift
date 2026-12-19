"""Akış görünümü.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations


HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


FLOW_PARTS = ("intent", "entry", "steps", "outcomes")


def _flat(v) -> str:
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def flow_view(p: _am().Project, ident: str, part: str | None = None) -> list[str]:
    """Tek akış, dosyayı açmadan: niyet, giriş (kodda nerede), servis, adımlar, dallar ve testleri (dosya:satır).
    part verilirse yalnız o bölüm. Kimlik tam değilse sonu ya da başı eşleşen tek akış alınır; birden çoksa adaylar."""
    f = p.flow(ident)
    if f is None:
        feature = any(x["feature"] == ident for x in p.flows)
        group = [x for x in p.flows if ident in (x["id"].rsplit(".", 1)[0], x["id"].rsplit(".", 1)[0].split(".", 1)[-1])]
        group = [x for x in group if not (feature and x["feature"] == ident)]   # düz feature'ın kendi dosyası: anchor
        short = [x for x in p.flows if x["id"].endswith("." + ident) and x not in group]
        if feature and not group and not short:
            raise ValueError(f"{ident} bir feature: dosyaları ve akışları için nightshift layout anchor features/{ident}")
        if group and not short and not feature:   # bir dosyanın (kavramın) adı verildi: içindeki akışlar
            files = sorted({x["file"] for x in group})
            return [f"{', '.join(files)}: {len(group)} akış; tekini: nightshift layout flow <kimlik>"] + \
                   [f"  {x['id']}" for x in group]
        if len(short) == 1 and not group and not feature:
            f = short[0]
        else:
            cands = short + group if (short or group) else [x for x in p.flows if x["id"].startswith(ident + ".")]
            if len(cands) == 1 and not feature:
                f = cands[0]
            else:
                near = ", ".join(x["id"] for x in cands[:12]) + (" ..." if len(cands) > 12 else "")
                hint = f"; features/{ident} için: nightshift layout anchor features/{ident}" if feature else ""
                raise ValueError(f"akış yok: {ident}" + (f"; adaylar: {near}" if cands else
                                 "; ad biliyorsan: nightshift layout find <ad>, liste: nightshift layout anchor features/<feature>") + hint)
    spec = f["spec"] if isinstance(f["spec"], dict) else {}
    try:
        text = (p.cfg.project / f["file"]).read_text(encoding="utf-8").splitlines()
        line = next((n for n, s in enumerate(text, 1) if (m := _am()._TOP_KEY.match(s)) and m.group(2) == f["key"]), 0)
    except OSError:
        line = 0
    out = [f"akış {f['id']}  ({f['file']}{':' + str(line) if line else ''}; değiştirmek için bu dosya)"]
    if isinstance(spec.get("summary"), str) and not part:
        out.append(f"  özet    {spec['summary']}")
    bad = _am().schema_problems(p.cfg, f)
    if bad:
        out.append("  tanım geçersiz: " + "; ".join(bad))
    want = (part,) if part else FLOW_PARTS
    if "intent" in want:
        it = spec.get("intent") if isinstance(spec.get("intent"), dict) else {}
        if it:
            out += [f"  niyet   {k}: {v}" for k, v in it.items()]
        elif part:
            out.append("  niyet   (yazılmamış)")
    if "entry" in want:
        try:
            ok, detail = p.entry_status(f) if spec else (False, "")
        except (KeyError, AttributeError, TypeError):
            ok, detail = False, ""
        d = p.derive(f) if spec else {"service": None}
        out.append(f"  giriş   {detail or spec.get('entry')}" + ("" if ok else "  (kodda yok)" if ok is False else ""))
        out.append(f"  servis  {spec.get('service')}  {d['service'] or '(kodda yok)'}")
    if "steps" in want:
        raw = spec.get("steps")
        steps = [s for s in raw if isinstance(s, dict)] if isinstance(raw, list) else []
        out.append(f"  adımlar ({len(steps)})" if steps else "  adımlar (yok: servis başka pakete gitmiyor)")
        for i, s in enumerate(steps, 1):
            if isinstance(s.get("do"), str):   # insan cümlesi önce, teknik satır altında
                out.append(f"    {i:2}. {s['do']}")
                out.append("        " + "  ".join(f"{k}: {_flat(s[k])}" for k in _am().STEP_KEYS if k in s and k != "do"))
            else:
                out.append(f"    {i:2}. " + "  ".join(f"{k}: {_flat(s[k])}" for k in _am().STEP_KEYS if k in s))
    if "outcomes" in want:
        out.append("  dallar")
        raw = spec.get("outcomes")
        ocs = {str(n): oc for n, oc in raw.items() if isinstance(oc, dict)} if isinstance(raw, dict) else {}
        width = max((len(str(n)) for n in ocs), default=0)
        for name, oc in ocs.items():
            test = str(oc.get("test"))
            hit = p.test_hit(f, test)
            where = f"test {test}  {hit[0]}:{hit[2]}" if hit else \
                "testi yazılmamış" if test in ("eksik", "TODO", "None") else f"test {test}  (testlerde yok)"
            what = f"hata {oc['error']}" if oc.get("error") else f"döner {oc['returns']}" if oc.get("returns") else ""
            extra = "  ".join(f"{k}: {_flat(oc[k])}" for k in oc if k not in ("error", "returns", "test", "summary"))
            out.append(f"    {name:{width}}  {what:30} {where}" + (f"  {extra}" if extra else ""))
            if isinstance(oc.get("summary"), str):
                out.append(f"    {'':{width}}  {oc['summary']}")
    return out

