#!/usr/bin/env python3
"""PreCompact hook — saves critical state before compaction wipes history, and (opt-in) puts an
automatic compact off until a checkpoint is written (compact-checkpoint.py).
Profile: standard, strict."""

import importlib.util
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from utils import (  # noqa: E402
    should_run, get_session_path, read_json, write_json, append_log,
    SESSIONS_DIR, _iso_now, warn,
)

import subprocess


def _git(args):
    try:
        out = subprocess.run(['git'] + args, capture_output=True, text=True, timeout=3)
        return out.stdout.strip()
    except Exception:
        return ''  # not a git repo, or git unavailable — fine


def checkpoint_first(payload):
    """Exits 2 when the compact waits for a checkpoint; prints the summary's instructions otherwise."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location('compact_checkpoint', os.path.join(here, 'compact-checkpoint.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    put_off, out, err = mod.pre(payload, time.time())
    if err:
        sys.stderr.write(err)
    if put_off:
        sys.exit(2)
    if out:
        sys.stdout.write(out)


def main():
    if not should_run('pre:compact', ['standard', 'strict']):
        return

    try:
        payload = json.loads(sys.stdin.buffer.read() or b'{}')
    except Exception:
        payload = {}
    try:
        checkpoint_first(payload)
    except SystemExit:
        raise
    except Exception as e:
        warn('pre-compact', e)

    try:
        state_path = get_session_path('state')
        state = read_json(state_path) or {}

        modified = [f for f in _git(['diff', '--name-only']).splitlines() if f]
        branch = _git(['branch', '--show-current'])

        state['preCompactSnapshot'] = {
            'savedAt': _iso_now(),
            'toolCallCount': state.get('toolCallCount', 0),
            'modifiedFiles': modified,
            'currentBranch': branch,
        }
        write_json(state_path, state)

        sys.stderr.write(
            f'[proven] Pre-compact state saved. {len(modified)} modified files captured.\n')
    except Exception as e:
        warn('pre-compact', e)


if __name__ == '__main__':
    main()
