"""Reflection helpers for the Python-backed Android compatibility shims."""

import inspect
import sys

from xposed import ConstructorReference, FieldReference, MethodReference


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
        if isinstance(value, type):
            from android_telegram import _JavaClassAdapter
            return _JavaClassAdapter(value, name)
        return value
    return None


def java_class(clazz):
    """Resolve an exteraGram-style class value to desktop reflection metadata.

    The Android SDK returns ``java.lang.Class`` objects for strings, Java
    proxies, and existing Class values. The desktop shim provides reflection
    for its Python-backed classes and common primitive names; unavailable
    Android classes return ``None`` rather than pretending to be supported.
    """
    from android_telegram import _JavaClassAdapter, _JavaClassReflection

    if isinstance(clazz, _JavaClassReflection):
        return clazz
    primitives = {
        "boolean": (bool, "boolean"),
        "byte": (int, "byte"),
        "char": (str, "char"),
        "short": (int, "short"),
        "int": (int, "int"),
        "long": (int, "long"),
        "float": (float, "float"),
        "double": (float, "double"),
        "void": (type(None), "void"),
    }
    if isinstance(clazz, str):
        if clazz.endswith("[]") or clazz.startswith("["):
            if clazz.endswith("[]"):
                component_name = clazz[:-2]
            else:
                component_descriptor = clazz[1:]
                descriptor_primitives = {
                    "Z": "boolean", "B": "byte", "C": "char", "S": "short",
                    "I": "int", "J": "long", "F": "float", "D": "double",
                }
                if component_descriptor.startswith("L") and component_descriptor.endswith(";"):
                    component_name = component_descriptor[1:-1]
                else:
                    component_name = descriptor_primitives.get(component_descriptor,
                        component_descriptor)
            component = java_class(component_name)
            if component is None or component.getName() == "void":
                return None
            from android_telegram import _JavaArray
            primitive_descriptors = {
                "boolean": "Z", "byte": "B", "char": "C", "short": "S",
                "int": "I", "long": "J", "float": "F", "double": "D",
            }
            component_name = component.getName()
            resolved_name = component.getName()
            name = ("[" + resolved_name if resolved_name.startswith("[") else
                "[" + primitive_descriptors[resolved_name]
                if resolved_name in primitive_descriptors else
                "[L" + resolved_name + ";")
            return _JavaClassReflection(_JavaArray, name, component)
        primitive = primitives.get(clazz)
        if primitive is not None:
            return _JavaClassReflection(*primitive)
        clazz = find_class(clazz)
    if isinstance(clazz, _JavaClassAdapter):
        return _JavaClassReflection(clazz._target, clazz._name)
    elif not isinstance(clazz, type) and hasattr(clazz, "getClass"):
        try:
            result = clazz.getClass()
        except (AttributeError, TypeError):
            return None
        return result if isinstance(result, _JavaClassReflection) else None
    if isinstance(clazz, type):
        return _JavaClassReflection(clazz)
    return None


def _owner(value):
    if isinstance(value, str):
        value = find_class(value)
    return getattr(value, "_target", value)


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


def get_constructor(clazz, *parameter_types):
    owner = _owner(clazz)
    if not isinstance(owner, type):
        return None
    try:
        descriptor = inspect.getattr_static(owner, "__init__")
    except (AttributeError, TypeError):
        return None
    function = descriptor.__func__ if isinstance(descriptor, (staticmethod, classmethod)) else descriptor
    if not (inspect.isfunction(function) or inspect.ismethoddescriptor(function)):
        return None
    try:
        parameters = list(inspect.signature(function).parameters.values())
    except (TypeError, ValueError):
        return None
    if parameters:
        parameters = parameters[1:]
    positional = [parameter for parameter in parameters
        if parameter.kind in (inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD)]
    required = sum(parameter.default is inspect.Parameter.empty
        for parameter in positional)
    has_varargs = any(parameter.kind is inspect.Parameter.VAR_POSITIONAL
        for parameter in parameters)
    has_required_keywords = any(parameter.kind is inspect.Parameter.KEYWORD_ONLY
        and parameter.default is inspect.Parameter.empty for parameter in parameters)
    argument_count = len(parameter_types)
    if has_required_keywords or (argument_count < required
            or (not has_varargs and argument_count > len(positional))):
        return None
    return ConstructorReference(owner, tuple(parameter_types))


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


def jarray(component_type):
    """Return a Java-array constructor backed by a mutable desktop list."""
    if component_type is None:
        raise TypeError("Array component type must not be None")

    target = getattr(component_type, "target", component_type)
    target_name = getattr(target, "__name__", None)

    def default_value():
        if target_name == "_JavaByte":
            return 0
        return {bool: False, int: 0, float: 0.0, str: "\0"}.get(target)

    def normalize(values):
        if target_name == "_JavaByte":
            from android_telegram import _JavaByte
            return [_JavaByte(value) for value in values]
        if target is bool and any(type(value) is not bool for value in values):
            raise TypeError("boolean[] values must be bool")
        return list(values)

    def construct(values=0):
        if isinstance(values, bool):
            raise TypeError("Array length must be a non-negative integer")
        if isinstance(values, int):
            if values < 0:
                raise ValueError("Array length must be non-negative")
            result = _desktop_array([default_value()] * values)
            result._component_type = target
            return result
        try:
            result = _desktop_array(normalize(values))
            result._component_type = target
            return result
        except TypeError as error:
            raise TypeError("Array initializer must be iterable or an integer length") from error

    return construct


def dynamic_proxy(interface):
    """Create a Python-backed implementation base for a Java interface shim.

    Desktop can preserve Python callback methods and multiple inheritance for
    interfaces represented by shim classes. It cannot implement JVM/Dex
    proxying for Android-only interfaces.
    """
    if not isinstance(interface, type):
        raise TypeError("dynamic_proxy expects a Python-backed interface type")

    class DynamicProxy(interface):
        __java_interface__ = interface

        def __init__(self, *args, **kwargs):
            initializer = getattr(super(), "__init__", None)
            if initializer is not None:
                initializer(*args, **kwargs)

    DynamicProxy.__name__ = interface.__name__ + "Proxy"
    DynamicProxy.__qualname__ = DynamicProxy.__name__
    DynamicProxy.__module__ = interface.__module__
    return DynamicProxy


def _desktop_array(values):
    from android_telegram import _JavaArray
    return _JavaArray(values)


def _unsupported(name, target=None):
    subject = f" {target!r}" if target is not None else ""
    raise NotImplementedError(
        f"hook_utils.{name}{subject} is not exposed by the AyuGram Desktop shim"
    )


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return lambda *args, **kwargs: _unsupported(name)
