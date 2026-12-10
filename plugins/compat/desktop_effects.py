"""Per-request effects that the native desktop host can execute."""

from contextlib import contextmanager
from contextvars import ContextVar

_effects = ContextVar("ayugram_plugin_desktop_effects", default=None)


@contextmanager
def collect_effects():
	collected = []
	token = _effects.set(collected)
	try:
		yield collected
	finally:
		_effects.reset(token)


def emit_effect(effect):
	collected = _effects.get()
	if collected is None:
		raise RuntimeError("Desktop UI effect requested outside a host callback")
	collected.append(effect)
