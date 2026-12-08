#!/usr/bin/env python3
"""SessionStart kancası: crew projesinde (arch/architecture.yaml) ana oturuma izin tablosunu verir.

Kural dosyası projeye bir kez yazılır; bu tablo eklentiyle gelir, her oturumun başında (başlangıç, devam, temizleme,
sıkıştırma sonrası) yeniden verilir ve eklenti güncellenince kendiliğinden güncellenir. Proje dışında sessizdir.
Çıktı düz metindir (Claude Code SessionStart çıktısını bağlama ekler). Hata olursa sessiz kalır: oturumu engellemez.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
MANIFEST = "arch/architecture.yaml"


def user_skills() -> list[str]:
    """Yalnız kullanıcının başlatabildiği beceriler (disable-model-invocation: true)."""
    out = []
    for f in sorted((PKG / "skills").glob("*/SKILL.md")):
        text = f.read_text(encoding="utf-8")
        head = text.split("---", 2)[1] if text.startswith("---") else ""
        if re.search(r"(?m)^disable-model-invocation:\s*true\s*$", head):
            out.append(f"/crew:{f.parent.name}")
    return out


def table() -> str:
    skills = ", ".join(user_skills())
    return "\n".join([
        "crew izin tablosu (bu proje crew ile yönetiliyor; arch/architecture.yaml var). Ana oturum bu tabloya göre davranır.",
        "",
        "Sormadan yapılır (okuma ve ölçme):",
        "- crew layout check, audit, verify, flow, anchor, api, find, errors, plan, impact, packages, reviews, flow-diff, deploy; crew plan (görüntüleme), crew next, crew digest.",
        "- git status, diff, log; kod ve test dosyalarını okumak; testleri koşmak.",
        "",
        "Kullanıcının açık onayı gerekir (her biri ayrı sorulur; bir onay sonrakine geçmez):",
        "- arch/flows/ ve arch/product.md değişikliği. Bunlar niyet kaydıdır: kodun bugünkü davranışını kayda yazmak da onay ister.",
        "- arch/decisions.yaml'a karar yazmak (yalnız kullanıcının onayladığı karar yazılır).",
        "- crew layout deploy-init (dağıtım senaryosu bir mimari karardır; önce --dry-run göster).",
        "- crew layout audit --write-tests, crew layout review (kart onayı; akış kaydında yalnız kullanıcının o akış için verdiği cevap), crew layout baseline --accept-growth.",
        "- Planı değiştiren crew plan komutları (phase, add, approve, ...).",
        "- Ana çalışma dalında commit (iş dalındaki commit crew akışının parçasıdır) ve her push; kullanıcının isteğinin dışında kalan her dosya değişikliği.",
        "- crew approve, crew reject, crew plan approve: yalnız kullanıcının bu oturumdaki sözüyle, --why onun sözü; model kendiliğinden onaylamaz, .claude/plan ve .claude/work dosyalarını elle düzenlemez.",
        "",
        "Onaylı plan yürütülürken (kullanıcı fazı crew plan approve ile onayladı ve planı yürütmeni istedi) sormadan yapılır:",
        "- crew next, crew take, writer/tester/reviewer çağırmak, düzeltme turları, iş dalında commit, crew close --merge "
        "(yerel birleştirme), birleşmeden sonra crew layout facts ve türetilen dosyaların yerel commit'i, crew plan advance "
        "(sıradaki fazı yalnız onaylıysa açar), takılan işi crew block ile kenara almak, sonunda crew digest.",
        "- Plan onayı, planda listelenen riskli ve mimari görevlerin kapanış onayının yerine geçer; reviewer yine inceler.",
        "Onaylı planda da kullanıcıya kalır (gece sorma: kenara al ya da dur, sabah raporuna yaz): planı değiştirmek (add, phase, drop, approve), "
        "onaysız fazı açmak, plan dışı mimari değişiklik ve arch/decisions.yaml, push, PR, deploy, production ya da dışa açık "
        "bir sisteme dokunmak, veri silmek, git reset --hard, dal ya da worktree silmek (crew close dışında), bağımlılık eklemek "
        "ya da ağdan kurmak, iş kaydı dışına yazmak.",
        "",
        f"Yalnız kullanıcı başlatır: {skills}. Model bunları çağıramaz; gerektiğinde kullanıcıya yazacağı komutu söyler "
        "(ör. \"bunun için /crew:health billing yaz\") ve alttaki komutu onun yerine koşup becerinin işini kendisi yapmaz.",
        "",
        "Sessizlik onay değildir (onaylı planın kapsadığı adımlar dışında): yazan bir adım için \"cevap gelmezse yaparım\" denmez. Onay sorusu bir kez sorulur ve "
        "cevap beklenir; kullanıcı başka bir şey yaptı diye her turda yinelenmez.",
        "Kayıt (arch/) ile kod çelişirse kayıt kendiliğinden koda uydurulmaz: hangisinin doğru olduğu kullanıcıya ürün kararı "
        "olarak sorulur.",
    ])


def project_root(start: Path) -> Path | None:
    for d in (start, *start.parents):
        if (d / MANIFEST).is_file():
            return d
        if (d / ".git").exists():
            return None
    return None


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (ValueError, OSError):
        data = {}
    start = Path(str(data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()))
    try:
        if project_root(start.resolve()) is not None:
            print(table())
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
