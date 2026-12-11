"""Identify the plugin frame responsible for a callback or log message."""

from __future__ import annotations

import inspect
import os


ELYX_PLUGIN_NAMESPACE = "ElyxPlugins"


def _callable_location(fn):
	seen = set()
	for _ in range(5):
		if fn is None or id(fn) in seen:
			break
		seen.add(id(fn))
		code = getattr(fn, "__code__", None)
		if code is not None:
			return (code.co_filename, code.co_name, code.co_firstlineno,
				getattr(fn, "__module__", ""))
		target = getattr(fn, "__wrapped__", None)
		if target is None:
			target = getattr(fn, "__func__", None)
		if target is None:
			target = getattr(fn, "func", None)
		if target is None:
			target = getattr(type(fn), "__call__", None)
		fn = target
	return None


def _plugin_id(filename, module_name=""):
	parts = str(module_name).split(".")
	if len(parts) > 1 and parts[0] == ELYX_PLUGIN_NAMESPACE:
		return parts[1]
	path_parts = str(filename).replace("\\", "/").split("/")
	try:
		index = path_parts.index(ELYX_PLUGIN_NAMESPACE)
		if index + 1 < len(path_parts):
			return path_parts[index + 1]
	except ValueError:
		pass
	return os.path.splitext(os.path.basename(str(filename)))[0]


def get_plugin_id(fn=None):
	"""Return ``(location_prefix, plugin_id)`` for a callable or its caller."""
	try:
		location = _callable_location(fn) if fn is not None else None
	except Exception:
		location = None
	if location is None:
		frame = None
		caller = None
		try:
			frame = inspect.currentframe()
			caller = frame.f_back.f_back if frame and frame.f_back else None
			if caller is None:
				return "", ""
			code = caller.f_code
			location = (code.co_filename, code.co_name, caller.f_lineno,
				caller.f_globals.get("__name__", ""))
		finally:
			del frame
		if caller is not None:
			del caller
	filename, function, lineno, module_name = location
	return f"[{os.path.basename(str(filename))}:{function}:{lineno}] ", _plugin_id(
		filename, module_name)
