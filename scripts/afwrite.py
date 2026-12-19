"""Türetilmiş dosyalar: üretim, yazma ve sapma.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── hepsi ───────────────────────────────────────────────────────────────────────────────────────
def build(p, am) -> dict[str, str]:
    existing = p.cfg.project / "arch/tests.yaml"
    verified = _af().split_verified(existing.read_text(encoding="utf-8"))[1] if existing.exists() else ""
    out = {"arch/entries.yaml": _af().entries_doc(p, am), "arch/auth.yaml": _af().auth_doc(p, am),
           "arch/tests.yaml": _af().tests_doc(p, am, verified), "arch/runtime.yaml": _af().runtime_doc(p, am)}
    for pkg in _af().packages(p):
        out[_af().card_path(pkg)] = _af().package_card(p, am, pkg)
    return out


def write(p, am) -> list[str]:
    out = []
    for rel, text in build(p, am).items():
        path = p.cfg.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            out.append(rel)
    keep = {_af().card_path(pkg) for pkg in _af().packages(p)}
    cards = p.cfg.project / _af().PKG_DIR
    for old in sorted(cards.glob("*.yaml")) if cards.is_dir() else []:   # envanterden çıkan paketin kartı kalmaz
        rel = old.relative_to(p.cfg.project).as_posix()
        if rel not in keep:
            old.unlink()
            out.append(f"{rel} (silindi)")
    return out


_CODE_LINE = re.compile(r'(code: "[^"]*?):\d+"')


_CONCEPTS = re.compile(r"(?ms)^(?:concepts|lib):.*?(?=^\S|\Z)")


def _concepts_shape(block: str) -> str:
    """Kavram haritasının satır sayısına bağlı kısımları kıyasa girmez: sayılar, en uzun metotlar ve 'size' nedeni."""
    block = re.sub(r'longest: \{[^{}]*\}(, )?', "", block)
    block = re.sub(r", size(?=[\],])", "", block)
    block = re.sub(r"\[size(, )?", "[", block).replace('["?"]', "[]")   # size gidince '?' kalır: aynı şey sayılır
    return re.sub(r": \d+", ": #", block)


def _no_lines(text: str) -> str:
    """Kıyas için satır numaralarını at: kod yukarıda büyüyünce yalnız satırı kayan kayıt değişmiş sayılmaz.
    Asıl referans sembol ve dosyadır; satır atlamak içindir ve facts ile tazelenir. Kavram haritasında yalnız satır
    sayısına bağlı olanlar da kıyasa girmez (her düzenlemede kart bayatlamasın); kavram, sıra, sınıf ve alt paket girer."""
    text = _CONCEPTS.sub(lambda m: _concepts_shape(m.group(0)), text)
    return _CODE_LINE.sub(r'\1"', text)


def drift(p, am) -> list[tuple[str, str, str]]:
    """Var olan türetilmiş dosyalar kodla uyuşuyor mu (verified bloğu hariç)."""
    if not any((p.cfg.project / rel).exists() for rel in _af().FILES):
        return []
    out = [("PK", _af().card_path(pkg), f"{pkg} gözden geçirildikten sonra değişti (bayat): yeniden oku, nightshift layout review {pkg} (uyarı)")
           for pkg, state, _ in _af().review_states(p) if state == "bayat"]
    for rel, text in build(p, am).items():
        path = p.cfg.project / rel
        if not path.exists():
            out.append(("AR", rel, "türetilmiş dosya yok: nightshift layout facts ile üret (uyarı)"))
            continue
        have = _no_lines(_af().split_verified(path.read_text(encoding="utf-8"))[0]).splitlines()
        want = _no_lines(_af().split_verified(text)[0]).splitlines()
        if have != want:
            diff = len(set(have) ^ set(want))
            out.append(("AR", rel, f"kodla uyuşmuyor ({diff} satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)"))
    return out
