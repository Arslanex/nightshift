#!/usr/bin/env python3
"""PreToolUse(Edit|Write|NotebookEdit) koruması: yazma yolu worktree'nin iş kaydındaki dosyalardan biri olmalı.

İş kimliği worktree klasör adından (.../<repo>-wt/W-0001) çıkarılır. nightshift:writer yalnız bir iş
worktree'sine yazabilir; nightshift:deployer da öyle ve yalnız dağıtım dosyalarına (deploy/, .github/workflows/,
Dockerfile, .dockerignore, .env.example); nightshift:tester/reviewer hiç yazamaz. Worktree dışında alt ajan olmayan
çağrılara (ana oturum) karışmaz. Engel: çıkış kodu 2 + stderr. Test: --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

JOB_DIR = re.compile(r"^W-\d{4}$")


def load_nightshift():
    path = Path(__file__).resolve().parent.parent / "bin" / "nightshift"
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(path))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def layout_problems(wt: Path, path: Path) -> list[str]:
    """Worktree'de arch/architecture.yaml varsa yeni/değişen dosyanın yerleşimi ve adı kapalı yerleşime uymalı."""
    if not ((wt / "arch" / "architecture.yaml").exists() or (wt / "architecture.yaml").exists()) or path.name == "architecture.yaml":
        return []
    loader = importlib.machinery.SourceFileLoader("nightshift_layout", str(Path(__file__).resolve().parent / "layout.py"))
    spec = importlib.util.spec_from_loader("nightshift_layout", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    try:
        return mod.path_problems(wt, path)
    except mod.LayoutError as exc:
        return [f"architecture.yaml okunamadı: {exc}"]


def deploy_kind(rel: str) -> bool:
    loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(Path(__file__).resolve().parent / "deploymap.py"))
    spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.is_deploy_file(rel)


def worktree_of(path: Path) -> Path | None:
    for parent in [path, *path.parents]:
        if JOB_DIR.match(parent.name) and parent.parent.name.endswith("-wt"):
            return parent
    return None


def decide(payload: dict) -> tuple[bool, str]:
    agent = str(payload.get("agent_type") or "")
    tool_input = payload.get("tool_input") or {}
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return False, "dosya yolu okunamadı"
    if agent in ("nightshift:tester", "nightshift:reviewer"):
        return False, f"{agent} dosya değiştiremez"
    cwd = Path(payload.get("cwd") or os.getcwd())
    path = Path(os.path.realpath(raw if os.path.isabs(raw) else cwd / raw))
    wt = worktree_of(path)
    if wt is None:
        if agent in ("nightshift:writer", "nightshift:deployer"):
            return False, f"{agent} yalnız iş worktree'sine yazar (.../<repo>-wt/W-xxxx), bu yol dışında: {path}"
        return True, ""
    ident = wt.name
    nightshift = load_nightshift()
    main = nightshift.job_root(wt)
    if main is None:
        return False, f"{wt} için proje kökü bulunamadı"
    try:
        rec = nightshift.Project(main).record(ident)
    except nightshift.Refuse as exc:
        return False, f"iş kaydı okunamadı: {exc}"
    if rec.get("status") in nightshift.CLOSED:
        return False, f"{ident} kapalı"
    rel = os.path.relpath(path, os.path.realpath(wt))
    if agent == "nightshift:deployer" and not deploy_kind(rel):
        return False, f"{rel} dağıtım dosyası değil; deployer yalnız deploy/, .github/workflows/, Dockerfile, .dockerignore ve .env.example yazar"
    files = rec.get("files") or []
    if any(nightshift.in_scope(rel, f) for f in files):
        problems = layout_problems(Path(os.path.realpath(wt)), path)
        if problems:
            return False, f"{rel} kapalı yerleşime uymuyor: {'; '.join(problems)}; yeri nightshift layout scaffold ile aç, olmuyorsa nightshift block yetki-yok ile dur"
        return True, ""
    return False, f"{rel} {ident} iş kaydında yok (izinli: {', '.join(files)}); nightshift block yetki-yok ile dur"


def self_test() -> int:
    import subprocess
    import tempfile
    nightshift = load_nightshift()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    failed, total = 0, 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(os.path.realpath(tmp))
        root = base / "proj"
        (root / "src").mkdir(parents=True)
        (root / "src" / "a.py").write_text("x\n")
        run = lambda *a, cwd=root: subprocess.run(a, cwd=cwd, env=env, capture_output=True, text=True, check=True)
        run("git", "init", "-q", "-b", "main")
        run("git", "add", "-A")
        run("git", "commit", "-q", "-m", "i")
        res = subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "bin" / "nightshift"), "open", "--title", "t",
                              "--file", "src/a.py", "--file", "deploy/scripts/dev/start-services.sh"],
                             cwd=root, env={**env, "CLAUDE_PROJECT_DIR": str(root)}, capture_output=True, text=True)
        if res.returncode != 0:
            print("self-test kurulamadı:", res.stderr)
            return 1
        wt = base / "proj-wt" / "W-0001"
        cases = [
            ("nightshift:writer", wt / "src" / "a.py", True), ("nightshift:writer", wt / "src" / "b.py", False),
            ("nightshift:writer", root / "src" / "a.py", False), ("nightshift:writer", wt / ".claude" / "work" / "events.jsonl", False),
            ("nightshift:writer", wt / "src" / ".." / ".." / "x.py", False), ("nightshift:writer", base / "baska.txt", False),
            ("nightshift:tester", wt / "src" / "a.py", False), ("nightshift:reviewer", wt / "src" / "a.py", False),
            (None, root / "src" / "b.py", True), (None, wt / "src" / "b.py", False), (None, wt / "src" / "a.py", True),
            ("nightshift:deployer", wt / "deploy" / "scripts" / "dev" / "start-services.sh", True),
            ("nightshift:deployer", wt / "src" / "a.py", False), ("nightshift:deployer", root / "deploy" / "scripts" / "dev" / "start-services.sh", False),
            ("nightshift:deployer", wt / "deploy" / "scripts" / "dev" / "other.sh", False),
            ("nightshift:writer", wt / "deploy" / "scripts" / "dev" / "start-services.sh", True),
        ]
        for agent, path, want in cases:
            total += 1
            got, why = decide({"agent_type": agent, "cwd": str(root), "tool_input": {"file_path": str(path)}})
            if got != want:
                failed += 1
                print(f"BAŞARISIZ: {agent} {path}: beklenen {'izin' if want else 'engel'} ({why})")
        for bad in ({"agent_type": "nightshift:writer", "tool_input": {}}, {"agent_type": "nightshift:writer", "tool_input": {"file_path": 3}}):
            total += 1
            if decide(bad)[0]:
                failed += 1
                print(f"BAŞARISIZ: ayrıştırılamayan girdi izin aldı: {bad}")
    print(f"guard_scope self-test: {total - failed}/{total} geçti")
    return 1 if failed else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("girdi nesne değil")
        ok, why = decide(payload)
    except Exception as exc:  # şüphede engelle
        print(f"guard_scope: girdi ayrıştırılamadı, engellendi: {exc}", file=sys.stderr)
        return 2
    if not ok:
        print(f"guard_scope: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
