#!/usr/bin/env python3
"""A checkpoint before the auto-compact, instead of a summary that loses what was in flight. Opt-in:
PROVEN_CHECKPOINT_BEFORE_COMPACT=1.

    pre   (from pre-compact.py) An automatic compact is put off (exit 2: Claude Code skips a compact it
          started before the context limit, and the conversation goes on) while the context has grown by
          less than PROVEN_CHECKPOINT_MARGIN tokens (20,000) since the first one was put off, and no
          checkpoint has been written since. Past the margin, or once a checkpoint exists, it goes
          through, and the summary is told to keep the checkpoint's path.
    stop  (a task of stop.py) The turn that put a compact off is sent back once: write the checkpoint
          (~/.claude/commands/checkpoint.md), give the resume line, and say the compact can go ahead.

A manual /compact is never put off. A compact Claude Code starts after the API refused an over-long
request can't be told apart from a planned one, and putting that one off fails the request: the margin
keeps the first block well under any model's limit, and the next compact always goes through.
State lives in ~/.claude/proven/sessions/compact-<session id>.json.
"""
from __future__ import annotations

import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from utils import CLAUDE_HOME, SESSIONS_DIR, read_json, write_json, warn  # noqa: E402

DEFAULT_MARGIN = 20_000


def enabled() -> bool:
    return os.environ.get('PROVEN_CHECKPOINT_BEFORE_COMPACT') == '1'


def margin() -> int:
    try:
        return int(os.environ.get('PROVEN_CHECKPOINT_MARGIN') or DEFAULT_MARGIN)
    except ValueError:
        return DEFAULT_MARGIN


def state_path(session_id: str) -> str:
    safe = ''.join(c for c in (session_id or 'unknown') if c.isalnum() or c in '-_')[:80]
    return os.path.join(SESSIONS_DIR, f'compact-{safe}.json')


def context_tokens(transcript_path: str) -> int | None:
    """What the last response's request held: input, cache read, cache written and output tokens."""
    try:
        with open(transcript_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()[-400:]
    except OSError:
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        usage = (entry.get('message') or {}).get('usage') if entry.get('type') == 'assistant' else None
        if usage:
            return sum(int(usage.get(k) or 0) for k in
                       ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens', 'output_tokens'))
    return None


def checkpoint_since(since: float) -> str | None:
    found = [p for p in glob.glob(os.path.join(CLAUDE_HOME, 'sessions', 'checkpoint-*.md')) if os.path.getmtime(p) > since]
    return max(found, key=os.path.getmtime) if found else None


def pre(payload: dict, now: float) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) for a PreCompact hook."""
    if not enabled() or payload.get('trigger') != 'auto':
        return 0, '', ''
    path = state_path(payload.get('session_id'))
    state = read_json(path) or {}
    tokens = context_tokens(payload.get('transcript_path') or '')
    if tokens is None:
        return 0, '', ''
    if 'putOffAt' not in state:
        write_json(path, {'putOffAt': now, 'tokens': tokens, 'told': False})
        return 2, '', ('[proven] Auto-compact put off once: the turn finishes, then a checkpoint is written '
                       '(PROVEN_CHECKPOINT_BEFORE_COMPACT).\n')
    checkpoint = checkpoint_since(state['putOffAt'])
    if not checkpoint and tokens - state['tokens'] < margin():
        return 2, '', '[proven] Auto-compact put off until the checkpoint is written.\n'
    os.remove(path)
    if not checkpoint:
        return 0, '', ''
    return 0, (f'A checkpoint was written just before this compact: {checkpoint}. Keep its full path and its '
               'resume line word for word in the summary, and say to read it first after the compact.\n'), ''


def stop(payload: dict) -> str | None:
    """The message that sends the turn back, once, after a compact was put off."""
    if not enabled():
        return None
    path = state_path(payload.get('session_id'))
    state = read_json(path)
    if not state or state.get('told') or payload.get('stop_hook_active'):
        return None
    state['told'] = True
    write_json(path, state)
    commands = os.path.join(CLAUDE_HOME, 'commands', 'checkpoint.md').replace('\\', '/')
    return ('The context reached the auto-compact point during this turn, and the compact was put off so '
            f'nothing in flight is lost. Write a checkpoint now, following {commands} (the journal entry, the '
            'dirty files, what is in flight, saved to ~/.claude/sessions/checkpoint-<timestamp>.md), give the '
            'resume line, and tell the developer the compact can go ahead.')


def main():
    """As a task of stop.py: returns the message that sends the turn back, or None."""
    try:
        payload = json.loads(sys.stdin.read() or '{}')
    except ValueError:
        return None
    try:
        return stop(payload) if 'stop' in sys.argv[1:] else None
    except Exception as e:
        warn('compact-checkpoint', e)
        return None
