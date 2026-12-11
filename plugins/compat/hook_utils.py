"""Reflection helpers for the Python-backed Android compatibility shims."""

import inspect
import sys

from xposed import FieldReference, MethodReference


def find_class(name):
    if not isinstance(name, str) or not name:
        return None
    dotted = name.replace("$", ".")
    parts = dotted.split(".")
    for boundary in range(len(parts), 0, -1):
        module = sys.modules.get(".".join(parts[:boundary]))
        if module is None:
            continue
        value = module
        try:
            for part in parts[boundary:]:
                value = getattr(value, part)
        except AttributeError:
            continue
        return value
    return None


def _owner(value):
    return find_class(value) if isinstance(value, str) else value


def get_method(clazz, name, *parameter_types):
    owner = _owner(clazz)
    if owner is None or not isinstance(name, str) or not name:
        return None
    try:
        descriptor = inspect.getattr_static(owner, name)
    except (AttributeError, TypeError):
        return None
    function = descriptor.__func__ if isinstance(descriptor, (staticmethod, classmethod)) else descriptor
    if not (inspect.isfunction(function) or inspect.ismethoddescriptor(function)):
        return None
    if parameter_types:
        try:
            parameters = list(inspect.signature(function).parameters.values())
        except (TypeError, ValueError):
            return None
        if isinstance(descriptor, (staticmethod, classmethod)) is False and parameters:
            parameters = parameters[1:]
        elif isinstance(descriptor, classmethod) and parameters:
            parameters = parameters[1:]
        if len(parameters) != len(parameter_types):
            return None
    return MethodReference(owner, name, tuple(parameter_types))


def get_field(clazz, name):
    owner = _owner(clazz)
    if owner is None or not isinstance(name, str) or not name:
        return None
    annotations = getattr(owner, "__annotations__", {})
    if name not in annotations and not hasattr(owner, name):
        return None
    return FieldReference(owner, name)


def get_private_field(obj, field_name):
    try:
        return getattr(obj, field_name)
    except AttributeError:
        return _unsupported("get_private_field", field_name)


def set_private_field(obj, field_name, value):
    try:
        setattr(obj, field_name, value)
        return True
    except (AttributeError, TypeError):
        return _unsupported("set_private_field", field_name)


def get_static_private_field(clazz, field_name):
    return get_private_field(_owner(clazz), field_name)


def set_static_private_field(clazz, field_name, value):
    return set_private_field(_owner(clazz), field_name, value)


def hooking_available():
    """Native Android method hooking is unavailable in the desktop host."""
    return False


def _unsupported(name, target=None):
    subject = f" {target!r}" if target is not None else ""
    raise NotImplementedError(
        f"hook_utils.{name}{subject} is not exposed by the AyuGram Desktop shim"
    )


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return lambda *args, **kwargs: _unsupported(name)
