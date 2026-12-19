#!/usr/bin/env python3
"""PreToolUse(Bash) koruması: nightshift:tester ve nightshift:reviewer yalnız izin listesindeki komutları koşar.

Girdi stdin'de hook JSON'u. Engel: çıkış kodu 2 + stderr gerekçe. Ayrıştıramazsa engeller.
nightshift:writer için yalnız iş yaşam döngüsü komutları (open/close/approve/...) engellenir.
nightshift:deployer okur ve dağıtım dosyalarını yalnız statik doğrular (docker compose config --quiet, shellcheck, cloudflared
ingress validate); container başlatamaz, sunucuya, ağa, sırlara ve uzak docker'a erişemez.
Alt ajan olmayan çağrılara (ana oturum) karışmaz. Test: python3 guard_bash.py --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import re
import fnmatch
import shlex
import sys
from pathlib import Path

READONLY = {"grep", "rg", "cat", "ls", "find", "head", "tail", "wc", "pwd", "cd", "echo"}   # echo: çıkış kodunu görmek için ($? ; $( ) ve yönlendirme ayrıca engellenir)
GIT_READ = {"status", "diff", "log", "show", "rev-parse", "ls-files", "ls-tree", "blame", "cat-file", "describe",
            "merge-base", "shortlog", "name-rev", "rev-list", "for-each-ref", "branch", "worktree"}
BRANCH_LIST_FLAGS = {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all", "--remotes", "--contains", "--merged", "--no-merged"}
NIGHTSHIFT_READ = {"report", "beat", "block", "status", "show", "scope", "area", "next", "gate"}
NIGHTSHIFT_WRITER_DENIED = {"open", "claim", "round", "approve", "reject", "close", "cancel", "take", "archive", "rescope", "shape"}
PLAN_READ = {"", "tasks", "show", "preview", "check", "backlog"}   # nightshift plan alt komutları: bunlar dışındakiler (init, phase, add, approve, drop) ana oturumun
LAYOUT_READ = {"check", "audit", "anchor", "flow", "flow-diff", "verify", "plan", "impact", "draft", "api", "find", "errors", "packages", "system", "map"}   # tester/reviewer: yalnız okuyan alt komutlar
ISSUE_AGENT = {"draft", "list"}   # alt ajan nightshift'in kendi engeli için yalnız taslak yazar; göstermek ve göndermek ana oturumun (kullanıcı onayıyla)
DISCOVER_READ = {"", "questions", "group", "files"}   # keşif notlarını okumak; run/answer/report/finalize ana oturumun
LAYOUT_WRITER = LAYOUT_READ | {"scaffold"}                     # taban listesi ve init insan/ana oturum işidir
FIND_DENIED = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
SAFE_REDIRECTS = re.compile(r"\s*\d?>\s*/dev/null|\s*2>&1|\s*&>\s*/dev/null")


class Deny(Exception):
    pass


LAYOUT_DEPLOYER = LAYOUT_READ | {"deploy"}
DEPLOY_LINTERS = {"shellcheck", "actionlint", "hadolint", "yamllint"}   # yalnız dosya argümanıyla (seçenek program koşturabilir)
COMPOSE_VALUE_OPTS = {"-f", "--file", "--env-file", "--profile", "--ansi", "--progress"}
GIT_DEPLOYER = {"status", "diff", "log", "show", "add", "commit", "rev-parse", "ls-files", "mv"}
GIT_DENY_ARGS = ("--output", "--ext-diff", "--exec", "--upload-pack", "--receive-pack", "-o")
SECRET_FILE = re.compile(r"^\.env(\..+)?$", re.I)
SECRET_OK = (".example", ".sample", ".template")
SECRET_DIRS = {".ssh", ".aws", ".docker", ".gnupg", ".kube", ".config", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
               ".azure", ".gcloud", "credentials", ".password-store"}
NIGHTSHIFT_BIN = (Path(__file__).resolve().parent.parent / "bin" / "nightshift")
# 1.1 öncesi ad; bin/crew yalnız bin/nightshift'e geçer. Koruma ikisini aynı komut sayar.
NAMES = ("nightshift", "crew")
BINS = (NIGHTSHIFT_BIN, NIGHTSHIFT_BIN.parent / "crew")


def load_nightshift():
    path = Path(__file__).resolve().parent.parent / "bin" / "nightshift"
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(path))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_guard_{name}", str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        mod.HOST = _HOST
        loader.exec_module(mod)
        _SUBS[name] = mod
    return _SUBS[name]


def _take(name: str, *attrs: str) -> None:
    mod = _sub(name)
    g = globals()
    for attr in attrs:
        g[attr] = getattr(mod, attr)


class _LiveHost:
    def __getattribute__(self, name: str):
        if name in {"__doc__", "__file__", "__name__"}:
            try:
                return globals()[name]
            except KeyError as exc:
                raise AttributeError(name) from exc
        return object.__getattribute__(self, name)

    def __getattr__(self, name: str):
        try:
            return globals()[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value) -> None:
        globals()[name] = value


_HOST = _LiveHost()
for _name in ('gbsplit', 'gbsecret', 'gbenv', 'gbdeploy', 'gbrun', 'gbseg', 'gbdecide', 'gbtest'):
    _sub(_name).bind(_HOST)
_take('gbsplit', 'split_segments', 'project_commands', 'WRAPPERS', 'WRAPPER_VALUE', 'SHELLS', 'STATE', 'STATE_PATHS', 'state_hit', 'GIT_PLAIN', 'known_heads', 'unwrap', 'subcommand')
_take('gbsecret', 'is_secret', 'env_token', 'braces', 'env_name', 'ENV_NAMES', 'CODE_EXT', '_values', '_candidates', '_excludes_all_env', 'GREP_VALUE', '_grep_paths', 'SAFE_GREP_SHORT', 'SAFE_GREP_LONG', '_safe_grep_short', 'RG_VALUE', 'rg_globs')
_take('gbenv', 'recursive_env_leak', 'exclusion_values', 'unquoted_paren', 'SHELL_FLAGS', 'shell_text', 'env_guard', 'is_nightshift_env', 'check_git_write', 'check_compose')
_take('gbdeploy', 'WT', 'GLOB', 'Ctx', '_paths', 'check_git_deployer', 'is_seed', 'check_mkdir_deployer', 'deploy_kind', 'check_nightshift_path', '_prefix_of', 'check_report', 'without_work', 'baseline_read_only', 'check_deployer')
_take('gbrun', 'INLINE', 'INLINE_LONG', 'CODE_MODULES', 'INFO_FLAGS', 'RUNNERS', 'RUNNER_VALUE', 'AWKS', 'GIT_C_SAFE', 'EXEC_ENV', '_interp_key', 'command_heads', 'inline_code', 'LOCAL_REF', '_CWD', '_ref_like', '_foreign', 'RESET_MODES', 'foreign_ref', 'check_writer_git')
_take('gbseg', 'check_segment')
_take('gbdecide', 'OLD_SLUG', 'nightshift_repo_slug', 'check_main', 'decide', 'HINT', 'hint_for')
_take('gbtest', 'self_test')

def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("girdi nesne değil")
        project = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
        ok, why = decide(payload, project)
    except Exception as exc:  # şüphede engelle
        print(f"guard_bash: girdi ayrıştırılamadı, engellendi: {exc}", file=sys.stderr)
        return 2
    if not ok:
        print(f"guard_bash: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
