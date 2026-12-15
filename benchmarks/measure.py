#!/usr/bin/env python3
"""Bir `claude -p --output-format stream-json --verbose` koşu kaydını ölçer. Yalnız standart kütüphane, API'ye gitmez.

  measure.py KOŞU.jsonl [--json]           tek koşunun ölçüleri
  measure.py --compare A.jsonl B.jsonl     iki koşu yan yana (iş başına maliyet dahil)

Ölçüler: rol başına alt ajan, ana oturum ve alt ajan nightshift komutları (eski adıyla `crew` dahil), ana oturumda
3+ kez aynı Bash komutu, kullanıcıya soru (AskUserQuestion ve soru işaretli ana metin), izin reddi (ana oturum ve alt
ajan ayrı), en çok okunan dosyalar, maliyet, duvar saati süresi. İş: yazar ve dağıtımcı istemlerindeki ilk (işin kendi)
iş kimlikleri; kimlik yoksa yazar çağrısı (yaklaşık: yeniden açılan yazar iki kez sayılır). Maliyet ve jeton `run.py`'nin
`stream_metrics`'inden gelir (oturum başına son result sayılır).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import read_stream, stream_metrics  # noqa: E402

# Yalnız komut konumundaki çağrı: satır başı ya da ; | & ( ` sonrası. Tırnaklı metin önce silinir (echo ya da bayrak
# gerekçesi içindeki "nightshift ..." sayılmaz); yardım çağrısı (-h, --help) sayılmaz.
FLAGS = r"((?:\s+--?[\w-]+(?:[ =][\w./-]+)?)*)"
NS = re.compile(r"(?:^|[;|&(`]|\$\()\s*(?:\S*/)?(?:nightshift|crew)" + FLAGS + r"\s+([a-z][a-z-]*)" + FLAGS
                + r"(?:\s+([a-z][a-z-]*))?" + FLAGS, re.M)
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HELP = re.compile(r"(?:^|\s)(?:-h|--help)\b")
GROUPS = ("plan", "layout")
WRITER_ROLES = ("writer", "deployer")
WORK_ID = re.compile(r"\bW-\d{4}\b")


def _ts(ev: dict):
    try:
        return datetime.fromisoformat(str(ev.get("written_at")).replace("Z", "+00:00"))
    except ValueError:
        return None


def nightshift_calls(cmds: list[str]) -> dict:
    out = collections.Counter()
    for x in cmds:
        for m in NS.finditer(QUOTED.sub("''", x)):
            if HELP.search(" ".join(g or "" for g in (m.group(1), m.group(3), m.group(5)))) or m.group(4) == "help":
                continue
            out[m.group(2) + (f" {m.group(4)}" if m.group(2) in GROUPS and m.group(4) else "")] += 1
    return dict(out.most_common())


def trace(messages: list[dict]) -> dict:
    main_cmds, sub_cmds, questions, asks, reads = [], [], [], [], collections.Counter()
    agents, work_ids, writer_calls = collections.Counter(), set(), 0
    for ev in messages:
        if ev.get("type") != "assistant":
            continue
        sub = bool(ev.get("parent_tool_use_id"))
        for c in (ev.get("message") or {}).get("content") or []:
            if c.get("type") == "text" and not sub and "?" in c.get("text", ""):
                questions.append(c["text"].strip()[:200])
            if c.get("type") != "tool_use":
                continue
            name, inp = c.get("name"), c.get("input") or {}
            if name in ("Agent", "Task"):
                role = str(inp.get("subagent_type") or "?").split(":")[-1]
                agents[role] += 1
                if role in WRITER_ROLES:
                    writer_calls += 1
                    m = WORK_ID.search(str(inp.get("prompt") or ""))  # ilk kimlik işin kendisi; sonrakiler bağımlılık
                    if m:
                        work_ids.add(m.group())
            elif name == "Bash":
                (sub_cmds if sub else main_cmds).append(str(inp.get("command") or ""))
            elif name == "AskUserQuestion":
                asks.append(json.dumps(inp, ensure_ascii=False)[:200])
            elif name == "Read" and inp.get("file_path"):
                reads[str(inp["file_path"])] += 1
    denials = [ev for ev in messages if ev.get("type") == "system" and ev.get("subtype") == "permission_denied"]
    stamps = [t for t in map(_ts, messages) if t]
    sm = stream_metrics(messages)
    # İş: yazar ve dağıtımcı istemlerindeki ayrı iş kimlikleri (aynı işin yeniden açılan yazarı iki kez sayılmaz);
    # kimlik yoksa yazar çağrısı sayısı.
    jobs = len(work_ids) or writer_calls
    return {
        "agents": dict(agents.most_common()),
        "jobs": jobs,
        "main_nightshift": nightshift_calls(main_cmds),
        "sub_nightshift": nightshift_calls(sub_cmds),
        "main_bash": len(main_cmds),
        "sub_bash": len(sub_cmds),
        "repeated_main": {k: v for k, v in collections.Counter(main_cmds).items() if v >= 3},
        "ask_user": asks,
        "question_texts": questions,
        "denials_main": [str(d.get("message") or d.get("tool_name"))[:200] for d in denials if not d.get("agent_id")],
        "denials_sub": sum(1 for d in denials if d.get("agent_id")),
        "top_reads": dict(reads.most_common(10)),
        "cost_usd": sm["cost_usd"],
        "usage_stale": sm["usage_stale"],
        "cost_per_job": round(sm["cost_usd"] / jobs, 2) if jobs else None,
        "wall_min": round((max(stamps) - min(stamps)).total_seconds() / 60, 1) if len(stamps) > 1 else None,
    }


def render(name: str, t: dict) -> str:
    lines = [f"# {name}",
             f"maliyet ${t['cost_usd']:.2f}" + (" (eksik olabilir: kullanım güncellenmemiş)" if t["usage_stale"] else "")
             + f"  süre {t['wall_min']} dk  iş {t['jobs']}  iş başına ${t['cost_per_job']}",
             f"ajanlar: {t['agents']}",
             f"soru: {len(t['ask_user'])} AskUserQuestion, {len(t['question_texts'])} soru işaretli ana metin",
             f"izin reddi: ana oturum {len(t['denials_main'])}, alt ajan {t['denials_sub']}",
             f"ana Bash {t['main_bash']}, alt Bash {t['sub_bash']}; ana oturumda 3+ kez aynı komut: {len(t['repeated_main'])}"]
    lines += [f"   {v}× {k[:150]}" for k, v in t["repeated_main"].items()]
    lines.append(f"ana nightshift: {t['main_nightshift']}")
    lines.append(f"alt nightshift: {dict(list(t['sub_nightshift'].items())[:15])}")
    lines.append("en çok okunan: " + ", ".join(f"{Path(k).name}×{v}" for k, v in t["top_reads"].items()))
    lines += [f"   SORU: {q}" for q in t["ask_user"] + t["question_texts"]]
    lines += [f"   RET: {d}" for d in t["denials_main"][:10]]
    return "\n".join(lines)


COMPARE = (("maliyet $", lambda t: t["cost_usd"]), ("iş", lambda t: t["jobs"]),
           ("iş başına $", lambda t: t["cost_per_job"]), ("süre dk", lambda t: t["wall_min"]),
           ("alt ajan", lambda t: sum(t["agents"].values())),
           ("soru", lambda t: len(t["ask_user"]) + len(t["question_texts"])),
           ("3+ tekrar", lambda t: len(t["repeated_main"])),
           ("ret (ana/alt)", lambda t: f"{len(t['denials_main'])}/{t['denials_sub']}"),
           ("ana Bash", lambda t: t["main_bash"]), ("alt Bash", lambda t: t["sub_bash"]))


def compare(a: tuple[str, dict], b: tuple[str, dict]) -> str:
    (na, ta), (nb, tb) = a, b
    return "\n".join([f"{'ölçü':<16}{na:>14}{nb:>14}"] + [f"{k:<16}{str(f(ta)):>14}{str(f(tb)):>14}" for k, f in COMPARE])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", metavar="KOŞU.jsonl")
    p.add_argument("--compare", action="store_true", help="tam iki koşuyu yan yana koy")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.compare and len(a.runs) != 2:
        p.error("--compare tam iki koşu ister")
    missing = [r for r in a.runs if not Path(r).is_file()]
    if missing:
        p.error(f"dosya yok: {', '.join(missing)}")
    got = [(Path(r).stem, trace(read_stream(Path(r)))) for r in a.runs]
    if a.json:
        print(json.dumps(dict(got), ensure_ascii=False, indent=2))
    elif a.compare:
        print(compare(*got))
    else:
        print("\n\n".join(render(n, t) for n, t in got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
