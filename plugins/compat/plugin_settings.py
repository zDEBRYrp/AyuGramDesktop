"""Per-plugin settings facade matching exteraGram's portable Python API.

Desktop settings are persisted by AyuGram's registry. Calls are scoped to the
plugin callback currently running in the worker process.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy

_current_plugin = ContextVar("ayugram_plugin_settings_current", default=None)


@contextmanager
def bind_plugin(plugin):
	token = _current_plugin.set(plugin)
	try:
		yield
	finally:
		_current_plugin.reset(token)


def _plugin(plugin_id=None):
	plugin = _current_plugin.get()
	if plugin is None or (plugin_id is not None and plugin.id != plugin_id):
		raise RuntimeError("Plugin settings are only available inside that plugin's callback")
	return plugin


def init(*args, **kwargs):
	"""No-op compatibility entry point; AyuGram owns persistence."""
	return []


def get_setting(plugin_id, key, default=None):
	return deepcopy(_plugin(plugin_id).get_setting(key, default))


def set_setting(plugin_id, key, value):
	_plugin(plugin_id).set_setting(key, deepcopy(value))


def clear_settings(plugin_id):
	_plugin(plugin_id)._settings.clear()


def get_all_settings(plugin_id):
	return deepcopy(_plugin(plugin_id).export_settings())


def set_all_settings(plugin_id, settings):
	plugin = _plugin(plugin_id)
	if not isinstance(settings, dict):
		raise TypeError("Plugin settings must be a dictionary")
	plugin._settings = deepcopy(settings)
