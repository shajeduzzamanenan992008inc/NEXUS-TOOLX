"""Compatibility alias — the canonical task queue is `agents/task_queue.py`.

Two parallel copies of the agent engine existed (`agent/` and `agents/`) and had
drifted: the newer one carries the learned-rule prompt, the dynamic feature
tools, the skill-forge path and the `player` bridge. Rather than keep two
implementations, this module *is* the canonical module — the alias means a caller
importing `agent.task_queue` gets the same objects, and a monkeypatch
against this path patches the one real implementation.
"""
import sys

import agents.task_queue as _canonical

sys.modules[__name__] = _canonical
