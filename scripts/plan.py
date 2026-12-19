"""nightshift plan: fazlar ve görevler (.claude/plan/), katman sıralı çakışmasız dağıtım, görev kartı, arşiv.

bin/nightshift yükler ve kendini (`c`) verir: mini YAML, iş kayıtları ve Refuse oradan gelir. Yalnız standart kütüphane.

Dosyalar:
  .claude/plan/index.yaml     fazlar, her biri tek satır
  .claude/plan/P<n>.yaml      faz: başlık, amaç, çıkış akışları, görevler (her görev tek satır)
  .claude/plan/backlog.yaml   birikim: fazsız bulgular, paket + konu başına tek madde (nightshift flag --backlog)
  .claude/plan/M.yaml         bakım şeridi: faz dışı küçük düzeltmeler (görev başına onay; faz geçişini tutmaz)
  .claude/plan/archive/       biten fazlar ve özetleri (P<n>.summary.md)
Görev durumunu (status, work, on) yalnız nightshift yazar; asıl kaynak iş kaydıdır (W-xxxx).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PHASE = re.compile(r"^P(\d+)$")
LANE = "M"            # bakım şeridi (issue #9): kalıcı, faz değil; durumu hep "lane"
TASK = re.compile(r"^(P\d+|M)-([A-Z])(\d+)$")
KINDS = ("build", "test", "fix", "arch")
FINISHED = {"done", "dropped"}
GATE_RETRY = 600       # saniye: aynı commit'te koşulamayan katman kapısı en erken bu kadar sonra yeniden denenir
HELD = {"taken", "blocked", "waiting"}          # paketi tutan görev durumları
SIDE = "side"   # side/<alan>: kaynak kökü dışındaki uygulama ya da dağıtım (ör. frontend, deploy); katman sırasına girmez, sırası --after ile
TASK_KEYS = ("kind", "title", "touches", "flows", "after", "from", "need", "op", "affects", "status", "on", "work", "note", "decision")
NEEDS = ("surface", "behavior")   # bayrağın ihtiyaç türü: yeni işlem | var olan işlemin davranışı
WAIT_STATE = "bagimlilik-bekliyor"
MAX_TASKS = 40
CARD_LINES = 40
UNKNOWN_TIER = 9


_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_plan_{name}", str(path))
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
    """plan globals: testler modülü sys.modules'e koymadan yüklese de güncel adları verir."""

    def __getattr__(self, name: str):
        try:
            return globals()[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


_HOST = _LiveHost()
for _name in ('planwrite', 'plansurface', 'planstore', 'plantouch', 'plantask', 'planscope', 'plangaps', 'planboard', 'planview', 'plancard', 'plancheck', 'plancli', 'plansuite', 'plangate', 'planbacklog'):
    _sub(_name).bind(_HOST)
_take('planwrite', 'word', 'emit', 'REVIEWS', 'STOPS', 'render_index', 'render_phase', 'write_atomic', 'approval', 'phase_no', 'flow_id', 'done_of')
_take('plansurface', 'package_defs', 'defines', 'call_names', 'KIND_SURFACE', 'HTTP_METHODS', 'flow_surface', 'entry_packages')
_take('planstore', 'PlanStore')
_take('plantouch', 'PlanTouch')
_take('plantask', 'PlanTask')
_take('planscope', 'PlanScope')
_take('plangaps', 'PlanGaps')
_take('planboard', 'PlanBoard')
_take('planview', 'PlanView')
_take('plancard', 'PlanCard')
_take('plancheck', 'PlanCheck')
_take('plancli', 'parser', 'main', 'cmd_triage')
_take('plansuite', 'SKIP_LINES', 'skipped_tests', 'exit_command', 'GATE_MISSING', 'ENV_EXEMPT', 'GATE_FIX_HINT', 'gate_missing', 'lock_missing', 'gate_step', 'env_down', 'run_suite', 'check_env', 'phase_docs')
_take('plangate', 'mutation_lines', 'exit_tests', 'GATE_FIX', 'gap_text', 'flow_gaps', 'tier_gates', 'phase_mutation', 'close_gate', '_mark_phases', 'cmd_advance', 'cmd_assume', 'cmd_init')
_take('planbacklog', 'SEVERITY', 'GATED', 'BACKLOG_HEAD', 'next_backlog_id', 'backlog_items', 'backlog_save', 'plan_lost', 'heavier', 'backlog_add', 'backlog_due', 'backlog_line', 'current_phases', 'backlog_gate', 'flag_target')

class Plan(PlanStore, PlanTouch, PlanTask, PlanScope, PlanGaps, PlanBoard, PlanView, PlanCard, PlanCheck):
    """Fazlar ve görevler."""
