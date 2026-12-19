"""nightshift komut satırı.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift", description=_ns().__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    try:
        _ver = json.loads((Path(_ns().__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        _ver = "bilinmiyor"
    p.add_argument("--version", action="version", version=f"nightshift {_ver}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, func, ident=True, **kw):
        s = sub.add_parser(name, **kw)
        if ident:
            s.add_argument("id")
        s.add_argument("--who", default=_ns().who_default())
        s.set_defaults(func=func)
        return s

    s = add("open", _ns().cmd_open, ident=False, help="iş aç")
    s.add_argument("--title", required=True)
    s.add_argument("--file", action="append", help="iş kaydındaki dosya/dizin (yinelenebilir)")
    s.add_argument("--area")
    s.add_argument("--risk")
    s.add_argument("--gate", action="append")
    s.add_argument("--lock", action="append", help="aynı anda tek işin tutabileceği kaynak adı")
    s.add_argument("--flow", action="append", help="işin teslim edeceği akış (backend <feature>.<kavram>.<ad>, frontend widgets.<ad>; yinelenebilir); kapanışta verify zorunlu")
    s.add_argument("--review", action="store_true", help="incelemeyi zorunlu kıl")
    s.add_argument("--approval", action="store_true", help="insan onayını zorunlu kıl")
    s.add_argument("--new-dirs", action="store_true", help="var olmayan yol için iki ya da daha çok yeni klasör açılacağını doğrula")
    s.add_argument("--owner")
    s.add_argument("--base")
    s.add_argument("--id")
    s = add("claim", _ns().cmd_claim)
    s.add_argument("--why")
    s = add("rescope", _ns().cmd_rescope, help="açık işi eşitle: plan görevinin bugünkü dosyaları ve akışları; her işte sahiplik dosyasındaki kapı komutu ve sınıf; plan dışı işe --file ile dosya (ana oturum)")
    s.add_argument("--file", action="append", help="plan dışı işe eklenecek dosya (yalnız ekler)")
    s.add_argument("--why", help="dosya eklemenin nedeni")
    s.add_argument("--new-dirs", action="store_true", help="yol gerçekten yeni klasör istiyor")
    add("beat", _ns().cmd_beat)
    s = add("round", _ns().cmd_round)
    s.add_argument("--why", help="hüküm uygunken yine de tur açmak için kullanıcının sözü")
    s = add("block", _ns().cmd_block)
    s.add_argument("state")
    s.add_argument("question")
    s = add("report", _ns().cmd_report)
    s.allow_abbrev = False   # --r/--ver kısaltmaları rol ve hükmü korumadan kaçırmasın
    s.add_argument("--role", required=True)
    s.add_argument("--gate", action="append")
    s.add_argument("--verdict")
    s.add_argument("--commit")
    s.add_argument("--note")
    s = add("approve", _ns().cmd_approve)
    s.add_argument("--why")
    s = add("reject", _ns().cmd_reject)
    s.add_argument("--why", required=True)
    s = add("close", _ns().cmd_close)
    s.add_argument("--abandon", action="store_true")
    s.add_argument("--why")
    s.add_argument("--remove-worktree", action="store_true")
    s.add_argument("--merge", action="store_true", help="kapanınca dalı ana çalışma dizininin dalına yerelde birleştir (push yok)")
    s = add("cancel", _ns().cmd_cancel, help="işi iptal et (yalnız insan)")
    s.add_argument("note")
    s.add_argument("--remove-worktree", action="store_true")
    s = add("status", _ns().cmd_status, ident=False)
    s.add_argument("--json", action="store_true")
    s = add("show", _ns().cmd_show, help="tek işin özeti: risk, base, dosyalar, akışlar, kapı komutları, son raporlar (salt okuma)")
    s.add_argument("--for", dest="role", choices=["writer", "tester", "reviewer", "deployer"],
                   help="o rolün görev bağlamı: kök, worktree, kural ve kontrol dosyaları, kapılar, raporlar, ilgili kararlar")
    s = add("decisions", _ns().cmd_decisions, ident=False, help="karar kaydını kapsama ve özelliğe göre oku (salt okuma)")
    s.add_argument("--scope", help="product | deploy | uygulama adı ya da klasörü; product kararları her kapsamda görünür")
    s.add_argument("--feature", help="kararın feature alanı")
    s.add_argument("--all", action="store_true", help="yerine geçilmiş ve açık kararlar da")
    s = add("gate", _ns().cmd_gate, help="iş kaydındaki kapı komutunu worktree'de süre sınırıyla koş (tester)")
    s.add_argument("gate", help="kapı adı: lint | test")
    s.add_argument("args", nargs=argparse.REMAINDER, help="komutun sonuna eklenecek argümanlar (-- ile)")
    s = add("scope", _ns().cmd_scope, ident=False, help="değişen dosyalar iş kaydı kapsamında mı")
    s.add_argument("id", nargs="?")
    s.add_argument("--base")
    s = add("unowned", _ns().cmd_unowned, ident=False, help="sahipsiz izlenen dosyaları listele")
    s.add_argument("--limit", type=int, default=50)
    s = add("area", _ns().cmd_area, ident=False, help="yolları alana, kural dosyasına ve riske çöz")
    s.add_argument("paths", nargs="+")
    s = add("layout", _ns().cmd_layout, ident=False, help="mimari yerleşim: check | scaffold | init")
    s.add_argument("--work", metavar="W-xxxx", help="işin worktree'sini denetle (cd'siz)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("discover", _ns().cmd_discover, ident=False, help="var olan mimariyi keşfet: (durum) | run | root <yol> | questions | answer | group | files | report | finalize")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("env", _ns().cmd_env, ident=False, help=".env değer görmeden: keys | check | set | unset (değer hiçbir çıktıya girmez)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("issue", _ns().cmd_issue, ident=False, help="nightshift'in kendi engeli için issue: draft | show | send | list | drop (göndermek kullanıcı onayıyla)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("shape", _ns().cmd_shape, ident=False, help="şekillendirme araçları: verify-sources - (sektör karşılaştırmasının kaynaklarını doğrula)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("plan", _ns().cmd_plan, ident=False, help="fazlar ve görevler: (boş) | tasks | show | check | backlog | init | phase | add | edit | approve | triage | drop | advance")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = add("next", _ns().cmd_next, ident=False, help="şimdi aynı anda başlatılabilecek görevler ve bekleyenler")
    s.add_argument("phase", nargs="?")
    s.add_argument("--json", action="store_true")
    s = add("take", _ns().cmd_take, ident=False, help="görevi işe çevir (iş kaydı, worktree, bağımlılık dalları)")
    s.add_argument("task")
    s = add("flag", _ns().cmd_flag, help="paket dışı değişiklik ihtiyacı: öneri görevi aç, işi beklet")
    s.add_argument("target", help="katman/paket, akış ya da beklenecek görev (P1-U04)")
    s.add_argument("why")
    s.add_argument("--backlog", action="store_true", help="işi bekletme, birikime yaz (reviewer)")
    s.add_argument("--topic", help="birikim: konu anahtarı, kısa kebab (aynı paket ve konu tek madde)")
    s.add_argument("--severity", choices=_ns().plan_module().SEVERITY, help="birikim önemi")
    s.add_argument("--need", help="ihtiyacın türü: surface (yeni işlem, varsayılan) ya da behavior (var olan işlemin davranışı)")
    s.add_argument("--op", help="--need behavior: davranışı değişen işlem (Sınıf.yöntem ya da işlev)")
    s = add("digest", _ns().cmd_digest, ident=False, help="sabah raporu: biten, kenara alınan, bekleyen ve senden beklenen kararlar")
    s.add_argument("--hours", type=int, help="bu kadar saat içinde biten işler (varsayılan: son plan onayından beri, en az 24 saat)")
    s = add("archive", _ns().cmd_archive, ident=False, help="biten fazları ve kapanmış işleri arşive taşı")
    s.add_argument("--days", type=int, default=0, help="yalnız bu kadar gün önce kapanmış işler")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(_ns().Project(_ns().find_root()), args)
    except _ns().Refuse as exc:
        print(f"nightshift: {exc}", file=sys.stderr)
        return exc.code
    except (OSError, ValueError, KeyError) as exc:
        print(f"nightshift: beklenmeyen hata: {exc!r}", file=sys.stderr)
        return 1
    except KeyboardInterrupt as exc:   # Ctrl+C ya da SIGTERM (faz çıkışında ortam kapısı önce kapatıldı)
        print(f"nightshift: durduruldu{' (' + str(exc) + ')' if str(exc) else ''}", file=sys.stderr)
        return 130
