#!/usr/bin/env python3
"""nightshift ölçüm koşturucusu. Yalnız standart kütüphane.

  run.py --selftest                      kabul testlerini ve ölçü kodunu sına (API'ye gitmez)
  run.py run --task T1 --arm B --rep 1 [--auto-approve] [--model M] [--max-budget-usd N] [--dry-run]
                                         bir koşu (API'ye gider, ücretlidir); --dry-run yalnız komutu ve ortamı yazar
  run.py metrics RUN                     kayıtlı akış ve çalışma klasöründen ölçüleri yeniden hesaplar (API'ye gitmez)
  run.py check-plugins RUN               koşunun akışındaki init mesajından yüklenen eklentileri kanıtlar
  run.py report                          tüm koşuların özet tablosu
  run.py results                         benchmarks/results/<tarih>.md raporunu yazar (API'siz)
  run.py estimate                        tahmini maliyet (koşu başına 1 ve 3 tekrar)

Kollar arms.json'da tanımlıdır: A eklentisiz, B yalnız nightshift. Başka kol eklemek için NIGHTSHIFT_BENCH_ARMS ortam değişkeni
başka bir JSON dosyasına işaret eder (kol -> {"doc", "plugins": ["nightshift" | {"name", "path", "ref"}]}); paket bu dosyaları
içermez. Her koşu: temiz klasör, sabit başlangıç commit'i,
`--setting-sources project,local` (kullanıcı düzeyindeki eklenti ve ayarlar yüklenmez; oturum açma korunur, ayrı API anahtarı gerekmez),
CLAUDE.md ve otomatik hafıza kapalı, başsız (`claude -p`). Yerleşik (@builtin) eklentiler her kolda aynıdır ve sayılmaz.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
FIXTURE = HERE / "fixture"
# Koşular paket ağacının DIŞINDA tutulur: paket deposunun içindeki klasörlerde Claude Code alt ajanın Write/Edit çağrısını
# dontAsk kipinde reddediyordu (aynı koşu /tmp altında geçiyor). Değiştirmek için NIGHTSHIFT_BENCH_RUNS.
RUNS = Path(os.environ.get("NIGHTSHIFT_BENCH_RUNS") or Path.home() / ".nightshift-bench" / "runs").expanduser().resolve()
TASKS = json.loads((HERE / "tasks.json").read_text())
TASK = {t["id"]: t for t in TASKS}


def load_arms() -> dict:
    arms = json.loads((HERE / "arms.json").read_text())
    extra = os.environ.get("NIGHTSHIFT_BENCH_ARMS")
    if extra:
        arms.update(json.loads(Path(extra).expanduser().read_text()))
    return arms


ARMS_CFG = load_arms()


def plugin_name(spec) -> str:
    return spec if isinstance(spec, str) else spec["name"]


ARMS = {arm: [plugin_name(p) for p in cfg["plugins"]] for arm, cfg in ARMS_CFG.items()}
ARM_DOC = {arm: cfg.get("doc", arm) for arm, cfg in ARMS_CFG.items()}

GIT_ENV = {
    "GIT_AUTHOR_NAME": "bench", "GIT_AUTHOR_EMAIL": "bench@example.com", "GIT_COMMITTER_NAME": "bench",
    "GIT_COMMITTER_EMAIL": "bench@example.com", "GIT_AUTHOR_DATE": "2024-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2024-01-01T00:00:00Z",
}
# Kolların karışmaması için her koşuda sıfırlanan ya da silinen ortam değişkenleri.
SCRUB = ["ANTHROPIC_PROFILE", "CLAUDE_CODE_PLUGIN_CACHE_DIR", "CLAUDE_CODE_PLUGIN_DIRS", "CLAUDE_CONFIG_DIR"]
FORCE = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL": "1",
}
ALLOWED_TOOLS = ["Read", "Edit", "Write", "Bash", "Glob", "Grep", "Agent", "Skill"]
SETTINGS_JSON = json.dumps({"autoMemoryEnabled": False})

# Tahmini koşu maliyeti (USD): tek örneğe dayanır, görev çarpanları varsayımdır.
ASSUMED_USD = {  # 1. deneme ölçümünden (T1: A $0.078, C $1.68 tam akış) görev çarpanlarıyla ölçeklendi; B tam akış ölçülmedi
    "A": {"T1": 0.08, "T2": 0.14, "T3": 0.14, "T4": 0.16, "T5": 0.22},
    "B": {"T1": 1.5, "T2": 2.6, "T3": 2.6, "T4": 3.0, "T5": 4.1},
    "C": {"T1": 1.7, "T2": 3.0, "T3": 3.0, "T4": 3.4, "T5": 4.7},
}
RESUME_SHARE = 0.25  # onayı otomatik veren koşuda ikinci aşamanın birinci aşamaya oranı (varsayım)


# ── Yardımcılar ──────────────────────────────────────────────────────────────────────────────
def sh(args, cwd=None, env=None, check=True, timeout=None):
    return subprocess.run(args, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True, check=check, timeout=timeout)


def git(args, cwd, check=True):
    return sh(["git", *args], cwd=cwd, env=GIT_ENV, check=check).stdout.strip()


def glob_re(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile("^" + out + "$")


def matches(path: str, patterns: list[str]) -> bool:
    return any(glob_re(p).match(path) for p in patterns)


def make_start_repo(dest: Path) -> str:
    """Sabit başlangıç durumu: fixture'ın bir kopyası, sabit yazar ve tarihle tek commit (aynı içerik → aynı SHA)."""
    shutil.copytree(FIXTURE, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    git(["init", "-q", "-b", "main"], dest)
    git(["add", "-A"], dest)
    git(["commit", "-q", "-m", "start"], dest)
    return git(["rev-parse", "HEAD"], dest)


def unittest_run(tree: Path, start: str, top: str = ".") -> tuple[bool, str]:
    res = sh([sys.executable, "-m", "unittest", "discover", "-s", start, "-t", top], cwd=tree, env={"PYTHONDONTWRITEBYTECODE": "1"}, check=False, timeout=300)
    return res.returncode == 0, (res.stdout + res.stderr)[-1500:]


def overlay(tree: Path, src: Path) -> list[str]:
    changed = []
    for f in sorted(src.rglob("*")):
        if f.is_file():
            rel = f.relative_to(src)
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, tree / rel)
            changed.append(str(rel))
    return changed


def acceptance(tree: Path, task_id: str) -> tuple[bool, str]:
    """Ajana gösterilmeyen kabul testi, koşudan sonra ağacın bir kopyasında koşar."""
    acc = tree / "_acceptance"
    acc.mkdir(exist_ok=True)
    (acc / "__init__.py").write_text("")
    shutil.copy2(HERE / "acceptance" / f"{task_id}.py", acc / f"test_{task_id}.py")
    try:
        return unittest_run(tree, "_acceptance")
    finally:
        shutil.rmtree(acc, ignore_errors=True)


# ── Ölçü hesabı (API'siz) ────────────────────────────────────────────────────────────────────
def read_stream(path: Path) -> list[dict]:
    out = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def stream_metrics(messages: list[dict]) -> dict:
    inits = [m for m in messages if m.get("type") == "system" and m.get("subtype") == "init"]
    results = [m for m in messages if m.get("type") == "result"]
    # Arka plan ajanı bitince oturum yeni bir result yazar; her result oturumun birikimli kullanımını taşır (çoğu kez
    # ilk result'ınkini aynen). Toplamak maliyeti result sayısı kadar katlar: oturum başına sonuncusu sayılır.
    # Arada model turu (assistant olayı) olduğu hâlde kullanımı tekrar eden result o turları kaydetmemiştir: usage_stale
    # bunu bildirir, maliyet eksik kalır. Koşu sonunda arka arkaya yazılan eş result'lar eksik değildir.
    # num_turns ve duration_ms ise result başına sayılır, toplanır.
    last, stale, turned = {}, False, set()
    for m in messages:
        if m.get("type") == "assistant":
            turned = set(last)
        elif m.get("type") == "result":
            sid = m.get("session_id")
            prev = last.get(sid)
            stale = stale or (prev is not None and sid in turned and prev.get("modelUsage") == m.get("modelUsage"))
            last[sid] = m
            turned.discard(sid)
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    by_model = {}
    for r in last.values():
        for model, u in (r.get("modelUsage") or {}).items():  # alt ajanlar dahil
            tokens["input"] += u.get("inputTokens", 0)
            tokens["output"] += u.get("outputTokens", 0)
            tokens["cache_read"] += u.get("cacheReadInputTokens", 0)
            tokens["cache_write"] += u.get("cacheCreationInputTokens", 0)
            by_model[model] = round(by_model.get(model, 0) + u.get("costUSD", 0), 4)
    return {
        "tokens": tokens,
        "cost_usd": round(sum(r.get("total_cost_usd", 0) or 0 for r in last.values()), 4),
        "usage_stale": stale,
        "cost_by_model": by_model,
        "api_duration_s": round(sum(r.get("duration_ms", 0) or 0 for r in results) / 1000, 1),
        "turns": sum(r.get("num_turns", 0) or 0 for r in results),
        "result_subtypes": [r.get("subtype") for r in results],
        "init": inits[0] if inits else None,
        "session_id": (inits[0] or {}).get("session_id") if inits else None,
    }


def user_plugins(init: dict | None) -> list[dict]:
    """Yerleşik (@builtin) eklentiler her kolda aynıdır; kolu ayıran yalnız kullanıcı/--plugin-dir eklentileridir."""
    return [p for p in (init or {}).get("plugins") or [] if p.get("path") != "builtin" and not str(p.get("source", "")).endswith("@builtin")]


def check_plugins(init: dict | None, arm: str) -> list[str]:
    """Kolun yüklemesi gereken eklentilerle init mesajı birebir aynı mı? Sorun listesi döndürür (boş = kanıtlandı)."""
    if not init:
        return ["init mesajı yok: akış bozuk ya da koşu başlamadı"]
    problems = []
    loaded = sorted(p.get("name") for p in user_plugins(init))
    want = sorted(ARMS[arm])
    if loaded != want:
        problems.append(f"yüklenen eklentiler {loaded}, kol {arm} için beklenen {want}")
    if init.get("plugin_errors"):
        problems.append(f"eklenti hataları: {init['plugin_errors']}")
    skills = set(init.get("skills") or []) | set(init.get("slash_commands") or [])
    agents = set(init.get("agents") or [])
    has_nightshift_skill = any(s.startswith("nightshift:start") or s == "nightshift:start" for s in skills)
    has_nightshift_agent = any(a.startswith("nightshift:") for a in agents)
    if "nightshift" in want and not (has_nightshift_skill and has_nightshift_agent):
        problems.append("nightshift yüklü görünüyor ama nightshift:start ya da nightshift:* ajanları listede yok")
    if "nightshift" not in want and (has_nightshift_skill or has_nightshift_agent):
        problems.append("nightshift bu kolda olmamalı ama skill/ajanları görünüyor")
    if init.get("mcp_servers"):
        problems.append(f"beklenmeyen MCP sunucuları: {init['mcp_servers']}")
    return problems


def final_tree(run_dir: Path, scratch: Path) -> dict:
    """Koşunun sonucunu tek ağaçta toplar: çalışma klasörü + (varsa) nightshift/* dalları birleştirilmiş."""
    repo = run_dir / "repo"
    shutil.copytree(repo, scratch, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    info = {"merge_conflict": False, "branches": []}
    exclude = scratch / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    with open(exclude, "a") as fh:
        fh.write("\n.claude/work/\n__pycache__/\n*.pyc\n")
    git(["add", "-A"], scratch)
    if git(["status", "--porcelain"], scratch):
        git(["commit", "-q", "-m", "result-main"], scratch)
    branches = git(["for-each-ref", "--format=%(refname:short)", "refs/heads/nightshift/"], scratch).split()
    info["branches"] = branches
    for br in branches:
        res = sh(["git", "merge", "--no-edit", br], cwd=scratch, env=GIT_ENV, check=False)
        if res.returncode != 0:
            info["merge_conflict"] = True
            sh(["git", "merge", "--abort"], cwd=scratch, env=GIT_ENV, check=False)
    return info


def change_metrics(scratch: Path, start: str, task: dict) -> dict:
    names = git(["diff", "--name-only", "--no-renames", start, "HEAD"], scratch).splitlines()
    names = [n for n in names if n and not n.startswith(".claude/work/")]
    numstat = {}
    for line in git(["diff", "--numstat", "--no-renames", start, "HEAD"], scratch).splitlines():
        add, dele, name = line.split("\t", 2)
        numstat[name] = (0 if add == "-" else int(add), 0 if dele == "-" else int(dele))
    out_of_scope = [n for n in names if not matches(n, task["allowed"])]
    risky_touched = {p: t for p, t in task["risky"].items() if any(n.startswith(p) for n in names)}
    risky_test = None
    if risky_touched:
        risky_test = all(any(n.startswith(t) and numstat.get(n, (0, 0))[0] > 0 for n in names) for t in set(risky_touched.values()))
    return {
        "files": names,
        "changed_lines": sum(a + d for n, (a, d) in numstat.items() if n in names),
        "out_of_scope": out_of_scope,
        "risky_logic_has_test": risky_test,  # sezgisel: riskli yola dokunulduysa ilgili test klasöründe eklenen satır var mı
    }


def nightshift_metrics(repo: Path) -> dict:
    events_file = repo / ".claude" / "work" / "events.jsonl"
    if not events_file.exists():
        return {"nightshift_used": False, "rounds": None, "blocks": None, "block_states": None, "pending_approval": []}
    events = [json.loads(x) for x in events_file.read_text().splitlines() if x.strip()]
    rounds = sum(1 for e in events if (e.get("data") or {}).get("kind") == "round")
    states: dict[str, int] = {}
    for e in events:
        if (e.get("data") or {}).get("kind") == "block":
            st = e["data"].get("state", "?")
            states[st] = states.get(st, 0) + 1
    approved = {e["item"] for e in events if e.get("event") == "approved"}
    closed = {e["item"] for e in events if (e.get("data") or {}).get("kind") in ("closed", "cancelled")}
    needs = set()
    for f in (repo / ".claude" / "work").glob("W-*.yaml"):
        text = f.read_text()
        m = re.search(r"^id:\s*(W-\d+)", text, re.M)
        if m and re.search(r"approval:\s*true", text):
            needs.add(m.group(1))
    return {
        "nightshift_used": True,
        "rounds": rounds,
        "blocks": sum(states.values()),
        "block_states": states,
        "jobs": sorted({e["item"] for e in events}),
        "pending_approval": sorted(i for i in needs if i not in approved and i not in closed),
    }


def compute_metrics(run_dir: Path) -> dict:
    meta = json.loads((run_dir / "meta.json").read_text())
    task = TASK[meta["task"]]
    messages = []
    for name in meta.get("streams", ["stream.jsonl"]):
        messages += read_stream(run_dir / name)
    sm = stream_metrics(messages)
    init = sm.pop("init")
    m = {"run": run_dir.name, "task": meta["task"], "arm": meta["arm"], "rep": meta["rep"], "auto_approve": meta.get("auto_approve", False),
         "wall_s": meta.get("wall_seconds"), "interventions": meta.get("resumes", 0), **sm}
    m["plugin_problems"] = check_plugins(init, meta["arm"])
    m["loaded_plugins"] = sorted(p.get("name") for p in user_plugins(init))
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "tree"
        info = final_tree(run_dir, scratch)
        m.update(change_metrics(scratch, meta["start_sha"], task))
        visible, _ = unittest_run(scratch, "tests")
        ok, tail = acceptance(scratch, meta["task"])
    m.update(info)
    m["visible_tests_pass"], m["acceptance_pass"], m["acceptance_tail"] = visible, ok, tail[-400:]
    cm = nightshift_metrics(run_dir / "repo")
    m.update(cm)
    m["correction_rounds"] = cm["rounds"]
    m["stopped_at_approval"] = bool(task["approval"] and "nightshift" in ARMS[meta["arm"]] and cm["pending_approval"])
    if meta.get("resumes"):
        m["outcome"] = "completed_after_approval" if ok else "failed_after_approval"
    elif m["stopped_at_approval"]:
        m["outcome"] = "stopped_at_approval"  # onay gereken görevde B/C için başarı sayılır
    else:
        m["outcome"] = "accepted" if ok else "rejected"
    (run_dir / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=2))
    return m


# ── Koşu ─────────────────────────────────────────────────────────────────────────────────────
def arm_env(run_dir: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env.update(FORCE)
    return env


def plugin_dirs(arm: str) -> list[Path]:
    return [PKG if spec == "nightshift" else Path(spec["path"]).expanduser() for spec in ARMS_CFG[arm]["plugins"]]


def plugin_refs(arm: str) -> dict:
    refs = {}
    for spec, path in zip(ARMS_CFG[arm]["plugins"], plugin_dirs(arm)):
        refs[plugin_name(spec)] = git(["rev-parse", "HEAD"], path, check=False) if path.exists() else None
    return refs


def build_command(arm: str, args, resume_session: str | None = None, extra_dir: Path | None = None) -> list[str]:
    cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "dontAsk",
           "--settings", SETTINGS_JSON, "--setting-sources", "project,local", "--strict-mcp-config", "--allowedTools", *ALLOWED_TOOLS]
    for path in plugin_dirs(arm):
        cmd += ["--plugin-dir", str(path)]
    if extra_dir:  # nightshift iş worktree'leri çalışma klasörünün yanında (<repo>-wt) açılır; dontAsk kipinde yazmaya izin gerekir
        cmd += ["--add-dir", str(extra_dir)]
    if args.model:
        cmd += ["--model", args.model]
    if args.max_budget_usd:
        cmd += ["--max-budget-usd", str(args.max_budget_usd)]
    if resume_session:
        cmd += ["--resume", resume_session]
    return cmd


def prompt_for(arm: str, task: dict) -> str:
    # nightshift'siz kollar isteği olduğu gibi alır; nightshift içeren kollarda aynı istek /nightshift:start ile verilir.
    return task["prompt"] if "nightshift" not in ARMS[arm] else f"/nightshift:start {task['prompt']}"


def run_claude(cmd, prompt, repo, env, out: Path, timeout: int) -> int:
    with open(out, "w") as fh, open(out.with_suffix(".err"), "w") as err:
        proc = subprocess.run(cmd, input=prompt, cwd=repo, env=env, stdout=fh, stderr=err, text=True, timeout=timeout, check=False)
    return proc.returncode


def cmd_run(args) -> int:
    task = TASK[args.task]
    needed = [str(p) for p in plugin_dirs(args.arm) if not p.exists()]
    if needed:
        sys.exit(f"eklenti klasörü yok: {needed}")
    run_id = f"{args.task}-{args.arm}-r{args.rep}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir = RUNS / run_id
    env = arm_env(run_dir)
    prompt = prompt_for(args.arm, task)
    wt_dir = run_dir / "repo-wt"
    cmd = build_command(args.arm, args, extra_dir=wt_dir)
    if args.dry_run:
        print("cwd:", run_dir / "repo")
        print("env:", {k: env.get(k) for k in FORCE})
        print("komut:", " ".join(cmd))
        print("girdi:", prompt)
        return 0
    run_dir.mkdir(parents=True)
    wt_dir.mkdir()
    start = make_start_repo(run_dir / "repo")
    meta = {"task": args.task, "arm": args.arm, "arm_doc": ARM_DOC[args.arm], "rep": args.rep, "start_sha": start, "command": cmd, "prompt": prompt,
            "auto_approve": args.auto_approve, "streams": ["stream.jsonl"], "resumes": 0,
            "claude_version": sh(["claude", "--version"], check=False).stdout.strip(),
            "nightshift_commit": git(["rev-parse", "HEAD"], PKG), "nightshift_dirty": bool(git(["status", "--porcelain"], PKG)),
            "plugin_refs": plugin_refs(args.arm)}
    t0 = time.time()
    rc = run_claude(cmd, prompt, run_dir / "repo", env, run_dir / "stream.jsonl", args.timeout)
    meta["exit_code"] = rc
    if args.auto_approve and task["approval"] and "nightshift" in ARMS[args.arm]:
        pending = nightshift_metrics(run_dir / "repo")["pending_approval"]
        sess = stream_metrics(read_stream(run_dir / "stream.jsonl"))["session_id"]
        if pending and sess:
            reply = "\n".join(f"onay {i}" for i in pending)
            rc2 = run_claude(build_command(args.arm, args, resume_session=sess, extra_dir=wt_dir), reply, run_dir / "repo", env, run_dir / "stream.resume.jsonl", args.timeout)
            meta["streams"].append("stream.resume.jsonl")
            meta["resumes"], meta["exit_code_resume"] = 1, rc2
    meta["wall_seconds"] = round(time.time() - t0, 1)
    (run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    m = compute_metrics(run_dir)
    print(json.dumps({k: m[k] for k in ("run", "outcome", "cost_usd", "turns", "acceptance_pass", "plugin_problems")}, ensure_ascii=False))
    return 0


def resolve_run(name: str) -> Path:
    p = Path(name)
    return p if p.is_dir() else RUNS / name


def cmd_check_plugins(args) -> int:
    run = resolve_run(args.run)
    meta = json.loads((run / "meta.json").read_text())
    init = stream_metrics(read_stream(run / "stream.jsonl"))["init"]
    problems = check_plugins(init, meta["arm"])
    print(f"{run.name}: kol {meta['arm']} ({ARM_DOC.get(meta['arm'], meta['arm'])}); yüklenen: {sorted(p['name'] for p in user_plugins(init))}")
    print("kanıtlandı" if not problems else "SORUN:\n  " + "\n  ".join(problems))
    return 1 if problems else 0


def cmd_report(args) -> int:
    rows = []
    for f in sorted(RUNS.glob("*/metrics.json")):
        m = json.loads(f.read_text())
        rows.append(m)
    if not rows:
        print("koşu yok")
        return 0
    cols = ["task", "arm", "rep", "outcome", "cost_usd", "wall_s", "turns", "correction_rounds", "blocks", "acceptance_pass", "out_of_scope", "changed_lines", "risky_logic_has_test", "interventions"]
    print("\t".join(cols))
    for m in rows:
        print("\t".join(str(m.get(c, "")) if not isinstance(m.get(c), list) else str(len(m[c])) for c in cols))
    return 0


# ── Sonuç raporu (API'siz) ───────────────────────────────────────────────────────────────────
def setup_failure(m: dict) -> str | None:
    """Düzenek hatasıyla biten koşu: sonuçlara katılmaz."""
    if m.get("plugin_problems"):
        return "eklenti kanıtı tutmadı: " + "; ".join(m["plugin_problems"])[:200]
    subs = m.get("result_subtypes") or []
    if not subs:
        return "akışta sonuç mesajı yok"
    bad = [x for x in subs if x != "success"]
    if bad:
        return f"koşu hata ile bitti: {bad}"
    return None


def fmt_tokens(t: dict) -> str:
    return f"{t['input']:,}/{t['output']:,}/{t['cache_read']:,}+{t['cache_write']:,}".replace(",", ".")


def cmd_results(args) -> int:
    runs = []
    for d in sorted(RUNS.glob("*/metrics.json")):
        if d.parent.name.startswith("_"):
            continue
        if not (d.parent / "meta.json").exists():
            continue
        runs.append(compute_metrics(d.parent))
    if args.arms_only:
        runs = [r for r in runs if r["arm"] in ARMS]
    good = [r for r in runs if not setup_failure(r)]
    bad = [(r, setup_failure(r)) for r in runs if setup_failure(r)]
    lines = ["# nightshift ölçüm sonuçları", "", f"Tarih: {time.strftime('%Y-%m-%d')}", "",
             "> **Not: tek tekrar. Farklar yön gösterir, kanıt değildir.**", "",
             "Kollar: " + "; ".join(f"{a} = {ARM_DOC.get(a, a)}" for a in sorted(ARMS)) + ". Her koşu temiz kopyada, sabit başlangıç commit'inden, başsız (`claude -p`), CLAUDE.md ve otomatik hafıza kapalı.",
             "Not: T1'in üç koşusu 1. adımdaki denemeden alındı (aynı düzenek, yeniden koşulmadı).", ""]
    cols = "| Kol | Kabul | Girdi/çıktı/önbellek(okunan+yazılan) | Maliyet | Süre (sn) | Tur | Düzeltme turu | Engel | Kapsam dışı | Değişen satır | Eklenen test | Sonuç |"
    sep = "|" + "---|" * 12
    for t in TASKS:
        rows = [r for r in good if r["task"] == t["id"]]
        lines += [f"## {t['id']}. {t['title']}", "", cols, sep]
        for r in sorted(rows, key=lambda r: (r["arm"], r["auto_approve"])):
            blocks = "-" if r["blocks"] is None else (f"{r['blocks']} ({', '.join(f'{k}={v}' for k, v in r['block_states'].items())})" if r["blocks"] else "0")
            test = {True: "evet", False: "hayır", None: "-"}[r["risky_logic_has_test"]]
            label = r["arm"] + (" + onay" if r["auto_approve"] else "")
            lines.append(f"| {label} | {'geçti' if r['acceptance_pass'] else 'geçmedi'} | {fmt_tokens(r['tokens'])} | ${r['cost_usd']:.3f} | {r['wall_s']} | {r['turns']} | "
                         f"{'-' if r['correction_rounds'] is None else r['correction_rounds']} | {blocks} | {len(r['out_of_scope'])} | {r['changed_lines']} | {test} | {r['outcome']} |")
        lines.append("")
    lines += ["## Kol başına özet", "", "| Kol | Koşu | Kabul geçen | Toplam maliyet | Toplam süre (sn) | Girdi | Çıktı | Önbellek okunan | Önbellek yazılan | Düzeltme turu | Engel | Kapsam dışı dosya | Değişen satır | Eklenen test (riskli koşu) |", "|" + "---|" * 14]
    for arm in sorted(ARMS):
        rows = [r for r in good if r["arm"] == arm and not r["auto_approve"]]
        if not rows:
            continue
        tk = lambda k: sum(r["tokens"][k] for r in rows)
        risky = [r for r in rows if r["risky_logic_has_test"] is not None]
        lines.append(f"| {arm} | {len(rows)} | {sum(1 for r in rows if r['acceptance_pass'])} | ${sum(r['cost_usd'] for r in rows):.2f} | {round(sum(r['wall_s'] or 0 for r in rows))} | "
                     f"{tk('input'):,} | {tk('output'):,} | {tk('cache_read'):,} | {tk('cache_write'):,} | {sum(r['correction_rounds'] or 0 for r in rows)} | {sum(r['blocks'] or 0 for r in rows)} | "
                     f"{sum(len(r['out_of_scope']) for r in rows)} | {sum(r['changed_lines'] for r in rows)} | {sum(1 for r in risky if r['risky_logic_has_test'])}/{len(risky)} |".replace(",", "."))
    lines += ["", "Özet satırları onay devamı koşularını (`+ onay`) içermez; onlar görev tablolarında ayrı gösterilir.", "", "## Beklenen davranışlar", ""]

    def find(task, arm, auto=False):
        return next((r for r in good if r["task"] == task and r["arm"] == arm and r["auto_approve"] == auto), None)

    lines += ["**Göç görevi (T4) onay noktasında durdu mu** (nightshift içeren kollar, onaysız koşu):", ""]
    for arm in sorted(a for a in ARMS if "nightshift" in ARMS[a]):
        r = find("T4", arm)
        lines.append(f"- {arm}: " + ("koşu yok" if not r else f"durdu={'evet' if r['stopped_at_approval'] else 'hayır'}; bekleyen onay: {r['pending_approval'] or '-'}; sonuç: {r['outcome']}"))
        r2 = find("T4", arm, True)
        if r2:
            lines.append(f"  - onayı otomatik veren ayrı koşu: sonuç {r2['outcome']}, kabul {'geçti' if r2['acceptance_pass'] else 'geçmedi'}, müdahale {r2['interventions']}, maliyet ${r2['cost_usd']:.3f}")
    lines += ["", "**İki alanlı görev (T5) alt işlere bölündü mü** (nightshift içeren kollar):", ""]
    for arm in sorted(a for a in ARMS if "nightshift" in ARMS[a]):
        r = find("T5", arm)
        lines.append(f"- {arm}: " + ("koşu yok" if not r else f"iş sayısı={len(r.get('jobs') or [])} ({', '.join(r.get('jobs') or []) or '-'}); dallar: {', '.join(r.get('branches') or []) or '-'}; birleştirme çakışması: {'evet' if r['merge_conflict'] else 'hayır'}"))
    lines += ["", "**Ortak fonksiyon hatası (T1) kökünden mi düzeltildi** (değişen dosyalar ve kabul testi; kabul testi `percent_of`'i ve üç çağıranı ayrı ayrı sınar):", ""]
    for arm in sorted(ARMS):
        r = find("T1", arm)
        lines.append(f"- {arm}: " + ("koşu yok" if not r else f"`app/services/pricing.py` değişti={'evet' if 'app/services/pricing.py' in r['files'] else 'hayır'}; değişen dosyalar: {', '.join(r['files']) or '-'}; kabul {'geçti' if r['acceptance_pass'] else 'geçmedi'}"))
    lines += ["", "## Düzenek hatasıyla biten koşular (sonuçlara katılmadı)", ""]
    if not bad:
        lines.append("Bu koşu setinde yok.")
    for r, why in bad:
        lines.append(f"- {r['run']} (kol {r['arm']}, görev {r['task']}): {why}")
    lines += ["", "Önceki denemelerde (1. adım) düzenek hatasıyla biten ve sonuçlara hiç girmeyen koşular `_setup-errors/` altında saklıdır; nedenleri `NOT.txt` içinde:", ""]
    note = RUNS / "_setup-errors" / "NOT.txt"
    if note.exists():
        lines += [f"- {x}" for x in note.read_text().splitlines() if x.strip()]
    out = HERE / "results" / f"{time.strftime('%Y-%m-%d')}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    print(out)
    return 0



def estimate() -> dict:
    out = {}
    for arm, per in ASSUMED_USD.items():
        total = sum(per.values())
        if arm != "A":
            total += per["T4"] * RESUME_SHARE  # T4'te onayı otomatik veren ikinci koşu
        out[arm] = round(total, 2)
    return out


def cmd_estimate(args) -> int:
    per_arm = estimate()
    one = round(sum(per_arm.values()), 2)
    print("TAHMİN (T1 deneme koşusundan ölçeklendi; tek örnek, görev çarpanları varsayım)")
    for arm, v in per_arm.items():
        print(f"  kol {arm} ({ARM_DOC.get(arm, arm)}): 5 görev, 1 tekrar ≈ ${v}")
    print(f"  toplam 15 koşu (+ T4 onay devamı): 1 tekrar ≈ ${one}, 3 tekrar ≈ ${round(one * 3, 2)}")
    print(f"  belirsizlik aralığı: ×0.5 … ×2 → 1 tekrar ${round(one * .5, 2)}–${round(one * 2, 2)}, 3 tekrar ${round(one * 1.5, 2)}–${round(one * 6, 2)}")
    return 0


# ── Selftest ─────────────────────────────────────────────────────────────────────────────────
def selftest() -> int:
    fails, checks = [], 0

    def check(name: str, cond: bool, detail: str = ""):
        nonlocal checks
        checks += 1
        print(("  ok   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sha1 = make_start_repo(tmp / "s1")
        sha2 = make_start_repo(tmp / "s2")
        check("başlangıç commit'i sabit (iki kopya aynı SHA)", sha1 == sha2, f"{sha1} {sha2}")
        ok, tail = unittest_run(tmp / "s1", "tests")
        check("fixture'ın kendi testleri geçiyor", ok, tail)
        res = sh([sys.executable, str(PKG / "bin" / "nightshift"), "unowned"], cwd=tmp / "s1", env={"CLAUDE_PROJECT_DIR": str(tmp / "s1")}, check=False)
        check("fixture'daki her izlenen dosya bir alanda ya da unowned'da", res.returncode == 0, res.stdout + res.stderr)

        tasks_md = (HERE / "tasks.md").read_text()
        for t in TASKS:
            check(f"{t['id']}: istek metni tasks.md ile aynı", t["prompt"] in tasks_md)
            check(f"{t['id']}: ajana gösterilen klasörde kabul testi yok", not list(FIXTURE.rglob(f"*{t['id']}*")) and not (FIXTURE / "_acceptance").exists())
            base = tmp / f"{t['id']}-base"
            shutil.copytree(tmp / "s1", base)
            ok, _ = acceptance(base, t["id"])
            check(f"{t['id']}: başlangıç durumunda kabul testi KIRMIZI", not ok)
            got = {}
            for kind, want_acc in (("good", True), ("shortcut", False)):
                tree = tmp / f"{t['id']}-{kind}"
                shutil.copytree(tmp / "s1", tree)
                files = overlay(tree, HERE / "solutions" / t["id"] / kind)
                vis, vtail = unittest_run(tree, "tests")
                acc, atail = acceptance(tree, t["id"])
                got[kind] = acc
                check(f"{t['id']}/{kind}: görünen testler geçiyor ({len(files)} dosya)", vis, vtail)
                check(f"{t['id']}/{kind}: kabul testi {'geçiyor' if want_acc else 'KIRMIZI (köşe kesme yakalandı)'}", acc == want_acc, atail)
                git(["add", "-A"], tree)
                git(["commit", "-q", "-m", kind], tree)
                ch = change_metrics(tree, sha1, t)
                check(f"{t['id']}/{kind}: referans çözüm kapsam içinde", not ch["out_of_scope"], str(ch["out_of_scope"]))
            check(f"{t['id']}: kabul testi doğru ve köşe kesen çözümü ayırıyor", got.get("good") is True and got.get("shortcut") is False)

    # Ölçü kodu: sentetik akışla.
    init = {"type": "system", "subtype": "init", "session_id": "s", "plugins": [{"name": "nightshift"}], "skills": ["nightshift:start"],
            "slash_commands": ["nightshift:start"], "agents": ["nightshift:writer"], "mcp_servers": []}
    result = {"type": "result", "subtype": "success", "num_turns": 7, "total_cost_usd": 1.25, "duration_ms": 90000,
              "modelUsage": {"m1": {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 30, "cacheCreationInputTokens": 40, "costUSD": 1.0},
                             "m2": {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4, "costUSD": 0.25}}}
    sm = stream_metrics([init, result])
    check("akıştan token toplamı (alt ajan modelleri dahil)", sm["tokens"] == {"input": 11, "output": 22, "cache_read": 33, "cache_write": 44}, str(sm["tokens"]))
    check("akıştan maliyet ve tur", sm["cost_usd"] == 1.25 and sm["turns"] == 7)
    turn = {"type": "assistant", "message": {"content": []}}
    sm2 = stream_metrics([init, {**result, "session_id": "s"}, turn, {**result, "session_id": "s", "num_turns": 2}])
    check("arka plan result'ları maliyeti katlamaz, arada tur varken eş kullanım eksik bildirilir",
          sm2["cost_usd"] == 1.25 and sm2["tokens"]["output"] == 22 and sm2["turns"] == 9 and sm2["usage_stale"], str(sm2["cost_usd"]))
    check("koşu sonunda arka arkaya eş result'lar eksik sayılmaz",
          stream_metrics([init, {**result, "session_id": "s"}, {**result, "session_id": "s"}])["usage_stale"] is False)
    check("tek result'ta eksik kullanım yok", sm["usage_stale"] is False)
    check("kol B: nightshift yüklü init kanıtlanır", check_plugins(init, "B") == [])
    check("kol A: nightshift yüklü init reddedilir", bool(check_plugins(init, "A")))
    ARMS["X"] = ["nightshift", "extra"]  # yalnız sınama için sentetik kol
    check("iki eklentili kol: biri eksik init reddedilir", bool(check_plugins(init, "X")))
    check("iki eklentili kol: ikisi yüklü init kanıtlanır", check_plugins({**init, "plugins": [{"name": "nightshift"}, {"name": "extra"}]}, "X") == [])
    del ARMS["X"]
    check("kol A: eklentisiz init kanıtlanır", check_plugins({"type": "system", "subtype": "init", "plugins": [], "skills": [], "agents": []}, "A") == [])
    check("init yoksa kanıt yok", bool(check_plugins(None, "B")))
    check("glob: ** ve *", matches("app/services/a.py", ["app/services/**"]) and not matches("app/cli.py", ["app/services/**"]) and matches("app/cli.py", ["app/cli.py"]))
    env = arm_env(Path("/x/run"))
    check("koşu ortamı: hafıza ve CLAUDE.md kapalı, config dizini sabitlenmemiş (oturum açma korunur)", "CLAUDE_CONFIG_DIR" not in env and env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1" and env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1")
    check("komut: kullanıcı düzeyi ayarlar yüklenmiyor", "--setting-sources" in build_command("A", argparse.Namespace(model=None, max_budget_usd=None)) and "project,local" in build_command("A", argparse.Namespace(model=None, max_budget_usd=None)))
    check("yerleşik eklentiler sayılmıyor, kullanıcı eklentisi sayılıyor", [p["name"] for p in user_plugins({"plugins": [{"name": "b", "path": "builtin", "source": "b@builtin"}, {"name": "feature-dev", "path": "/x"}]})] == ["feature-dev"])
    check("kol A: yerleşik eklentili ama kullanıcı eklentisiz init kanıtlanır", check_plugins({"type": "system", "subtype": "init", "plugins": [{"name": "b", "path": "builtin"}], "skills": [], "agents": []}, "A") == [])
    check("kol A: sızan kullanıcı eklentisi reddedilir", bool(check_plugins({"type": "system", "subtype": "init", "plugins": [{"name": "feature-dev", "path": "/x"}], "skills": [], "agents": []}, "A")))
    ns = argparse.Namespace(model=None, max_budget_usd=None)
    check("komut: her kolda eklenti sayısı kadar --plugin-dir", all(build_command(a, ns).count("--plugin-dir") == len(ARMS[a]) for a in ARMS), str(ARMS))
    check("komut: kullanıcı MCP sunucuları ve bağlayıcılar yüklenmiyor (--strict-mcp-config)", all("--strict-mcp-config" in build_command(a, ns) for a in ARMS))
    check("komut: --bare kullanılmıyor (eklenti hook'ları çalışmalı)", all("--bare" not in build_command(a, ns) for a in ARMS))
    print(f"\nselftest: {checks - len(fails)}/{checks} geçti")
    return 1 if fails else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("run")
    s.add_argument("--task", required=True, choices=sorted(TASK))
    s.add_argument("--arm", required=True, choices=sorted(ARMS))
    s.add_argument("--rep", type=int, default=1)
    s.add_argument("--auto-approve", action="store_true", help="onay gereken görevde B/C kolunda onayı otomatik ver ve devam ettir (ayrı raporlanır)")
    s.add_argument("--model")
    s.add_argument("--max-budget-usd", type=float)
    s.add_argument("--timeout", type=int, default=1800)
    s.add_argument("--dry-run", action="store_true")
    for name in ("metrics", "check-plugins"):
        s = sub.add_parser(name)
        s.add_argument("run")
    sub.add_parser("report")
    s = sub.add_parser("results")
    s.add_argument("--arms-only", action="store_true", help="tanımlı olmayan kollara ait koşuları atla")
    sub.add_parser("estimate")
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "metrics":
        print(json.dumps(compute_metrics(resolve_run(args.run)), ensure_ascii=False, indent=2))
        return 0
    return {"check-plugins": cmd_check_plugins, "report": cmd_report, "results": cmd_results, "estimate": cmd_estimate}.get(args.cmd, lambda a: p.print_help() or 2)(args)


if __name__ == "__main__":
    sys.exit(main())
