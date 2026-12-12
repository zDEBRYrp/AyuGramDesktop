"""Xposed-style hooks for Python-backed desktop shim methods."""

from __future__ import annotations

import inspect
import itertools
import logging
import ast
import textwrap
import uuid
import dis
import sys
from dataclasses import dataclass
from functools import wraps


_logger = logging.getLogger("ayugram.plugin.hooks")
_targets = {}
_field_targets = {}
_field_classes = {}
_string_targets = {}
_tokens = itertools.count(1)


def _member_modifiers(owner, name, descriptor=None):
	result = 0x0001 if not name.startswith("_") else 0x0002
	if isinstance(descriptor, (staticmethod, classmethod)):
		result |= 0x0008
	return result


@dataclass(frozen=True)
class MethodReference:
    owner: type
    name: str
    parameter_types: tuple = ()

    def invoke(self, receiver, *args):
        target = getattr(self.owner if receiver is None else receiver, self.name)
        return target(*args)

    def getName(self):
        return self.name

    def getDeclaringClass(self):
        return self.owner

    def setAccessible(self, accessible):
        return None

    def getParameterCount(self):
        return len(self.parameter_types)

    def getModifiers(self):
        descriptor = inspect.getattr_static(self.owner, self.name, None)
        return _member_modifiers(self.owner, self.name, descriptor)


@dataclass(frozen=True)
class ConstructorReference:
    owner: type
    parameter_types: tuple = ()

    def newInstance(self, *args):
        return self.owner(*args)

    def getName(self):
        return "<init>"

    def getDeclaringClass(self):
        return self.owner

    def setAccessible(self, accessible):
        return None

    def getParameterCount(self):
        return len(self.parameter_types)

    def getModifiers(self):
        return 0x0001


@dataclass(frozen=True)
class FieldReference:
    owner: type
    name: str

    def get(self, receiver=None):
        return getattr(self.owner if receiver is None else receiver, self.name)

    def set(self, receiver, value):
        setattr(self.owner if receiver is None else receiver, self.name, value)

    def getName(self):
        return self.name

    def getDeclaringClass(self):
        return self.owner

    def setAccessible(self, accessible):
        return None

    def getModifiers(self):
        descriptor = inspect.getattr_static(self.owner, self.name, None)
        result = _member_modifiers(self.owner, self.name, descriptor)
        if self.name in vars(self.owner) and not isinstance(
                descriptor, (staticmethod, classmethod)):
            result |= 0x0008
        return result


@dataclass(frozen=True)
class HookHandle:
    owner: type
    name: str
    token: int


class MethodHookParam:
    """The useful, mutable part of Xposed's MethodHookParam contract."""

    def __init__(self, method, this_object, args):
        self.method = method
        self.thisObject = this_object
        self.args = list(args)
        self._result = None
        self._throwable = None
        self._return_early = False

    def getResult(self):
        return self._result

    def setResult(self, value):
        self._result = value
        self._throwable = None
        self._return_early = True

    def getThrowable(self):
        return self._throwable

    def setThrowable(self, error):
        if not isinstance(error, BaseException):
            raise TypeError("setThrowable expects an exception")
        self._throwable = error
        self._return_early = True

    def hasThrowable(self):
        return self._throwable is not None


class PartialChain:
    """The chain object exposed by exteraGram partial-hook callbacks."""

    def __init__(self, this_object, args, proceed, *, replace_value=False,
            caller=None, java=None):
        self.this_object = this_object
        self.args = list(args)
        self._proceed = proceed
        self._proceeded = False
        self._replace_value = replace_value
        self.caller = caller
        # Desktop plugins run against Python shims, not an Android VM.
        self.java = java

    def arg(self, index):
        return self.args[index]

    def throw_to_caller(self, error):
        if not isinstance(error, BaseException):
            raise TypeError("throw_to_caller expects an exception")
        raise error

    def proceed(self, *args):
        if self._proceeded:
            raise RuntimeError("PartialChain.proceed() may only be called once")
        self._proceeded = True
        if self._replace_value:
            if args:
                if len(args) != 1:
                    raise TypeError("Return-value hooks accept one replacement value")
                return args[0]
            return self._proceed()
        return self._proceed(tuple(args) if args else tuple(self.args))


@dataclass
class _Record:
    handle: HookHandle
    plugin: object
    hook: object
    priority: int
    before_filters: tuple
    after_filters: tuple
    replacement: bool = False


def _log_callback_error(record, phase):
    logger = getattr(record.plugin, "logger", _logger)
    logger.exception("Xposed-compatible %s hook failed", phase)


def _safe_compare(left, op, right):
    if op == "eq": return left == right
    if op == "ne": return left != right
    if op == "is": return left is right
    if op == "is_not": return left is not right
    if op == "lt": return left < right
    if op == "le": return left <= right
    if op == "gt": return left > right
    if op == "ge": return left >= right
    if op == "in": return left in right
    if op == "not_in": return left not in right
    raise ValueError("Unsupported hook filter comparison")


def _condition(expression, param, object_value):
    """Evaluate the expression subset commonly used by SDK hook filters."""
    import ast
    import re

    source = re.sub(r"\btrue\b", "True", expression, flags=re.IGNORECASE)
    source = re.sub(r"\bfalse\b", "False", source, flags=re.IGNORECASE)
    source = source.replace("&&", " and ").replace("||", " or ")
    source = re.sub(r"!(?!=)", " not ", source)
    tree = ast.parse(source.strip(), mode="eval")

    def attribute(value, name):
        if name.startswith("_"):
            raise ValueError("Private attribute access is not allowed in hook filters")
        if isinstance(value, dict):
            return value.get(name)
        return getattr(value, name)

    def evaluate(node):
        if isinstance(node, ast.Constant): return node.value
        if isinstance(node, ast.Name):
            if node.id == "this": return param.thisObject
            if node.id == "object": return object_value
            if node.id == "result": return param.getResult()
            if node.id == "param": return param
            if node.id in {"True", "False", "None"}: return node.id == "True"
            raise ValueError("Unknown hook filter name")
        if isinstance(node, ast.Attribute): return attribute(evaluate(node.value), node.attr)
        if isinstance(node, ast.Subscript): return evaluate(node.value)[evaluate(node.slice)]
        if isinstance(node, (ast.List, ast.Tuple)):
            values = [evaluate(item) for item in node.elts]
            return values if isinstance(node, ast.List) else tuple(values)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                for item in node.values:
                    result = evaluate(item)
                    if not result: return result
                return result
            if isinstance(node.op, ast.Or):
                for item in node.values:
                    result = evaluate(item)
                    if result: return result
                return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not evaluate(node.operand)
        if isinstance(node, ast.Compare):
            left = evaluate(node.left)
            operations = {
                ast.Eq: "eq", ast.NotEq: "ne", ast.Is: "is", ast.IsNot: "is_not",
                ast.Lt: "lt", ast.LtE: "le", ast.Gt: "gt", ast.GtE: "ge",
                ast.In: "in", ast.NotIn: "not_in",
            }
            for operation, comparator in zip(node.ops, node.comparators):
                kind = operations.get(type(operation))
                if kind is None or not _safe_compare(left, kind, evaluate(comparator)):
                    return False
                left = evaluate(comparator)
            return True
        raise ValueError("Unsupported hook filter expression")

    return bool(evaluate(tree.body))


def _matches(filters, param):
    if not filters:
        return True
    from base_plugin import HookFilterData
    for item in filters:
        if not isinstance(item, HookFilterData):
            continue
        kind = item.filter_type
        result = param.getResult()
        if kind == "or":
            if not any(_matches([nested], param) for nested in (item.or_filters or [])):
                return False
        elif kind == "result_is_null" and result is not None: return False
        elif kind == "result_not_null" and result is None: return False
        elif kind == "result_is_true" and result is not True: return False
        elif kind == "result_is_false" and result is not False: return False
        elif kind == "result_equal" and result != item.object: return False
        elif kind == "result_not_equal" and result == item.object: return False
        elif kind == "result_is_instance_of" and not isinstance(result, item.instance_of): return False
        elif kind.startswith("argument_"):
            index = item.arg_index
            if index is None or index < 0 or index >= len(param.args): return False
            value = param.args[index]
            if kind == "argument_is_null" and value is not None: return False
            if kind == "argument_not_null" and value is None: return False
            if kind == "argument_is_true" and value is not True: return False
            if kind == "argument_is_false" and value is not False: return False
            if kind == "argument_equal" and value != item.object: return False
            if kind == "argument_not_equal" and value == item.object: return False
            if kind == "argument_is_instance_of" and not isinstance(value, item.instance_of): return False
        elif kind == "condition" and not _condition(
                item.mvel_expression or "", param, item.object):
            return False
    return True


def _dispatch(key, this_object, args, invoke_original):
    target = _targets.get(key)
    if target is None:
        return invoke_original(args)
    records = sorted(target["records"], key=lambda record: (-record.priority, record.handle.token))
    param = MethodHookParam(MethodReference(key[0], key[1]), this_object, args)
    for record in records:
        try:
            if not _matches(record.before_filters, param):
                continue
            if record.replacement:
                param.setResult(record.hook.replace_hooked_method(param))
            else:
                record.hook.before_hooked_method(param)
        except Exception:
            _log_callback_error(record, "before")
    if not param._return_early:
        try:
            param._result = _dispatch_return_partials(
                key, this_object, param.args,
                lambda: invoke_original(param.args))
        except BaseException as error:
            param._throwable = error
    for record in reversed(records):
        if record.replacement:
            continue
        try:
            if _matches(record.after_filters, param):
                record.hook.after_hooked_method(param)
        except Exception:
            _log_callback_error(record, "after")
    if param._throwable is not None:
        raise param._throwable
    return param.getResult()


def _dispatch_return_partials(key, this_object, args, invoke_original):
    target = _targets.get(key)
    if target is None or not target["partial_records"]:
        return invoke_original()
    has_specific_return = any(record.occurrence >= 0
        for record in target["partial_records"])
    if has_specific_return:
        result, occurrence = _invoke_with_return_occurrence(key, invoke_original)
    else:
        result, occurrence = invoke_original(), -1
    records = sorted(target["partial_records"],
        key=lambda record: (-record.priority, record.handle.token))
    for record in records:
        if record.occurrence not in (-1, occurrence):
            continue
        chain = PartialChain(this_object, [result],
            lambda _args=(), value=result: value,
            replace_value=True, caller=this_object)
        try:
            result = record.callback(chain)
        except Exception:
            logger = getattr(record.plugin, "logger", _logger)
            logger.exception("exteraGram partial return hook failed")
    return result


def _base_function(key):
    descriptor = _targets[key]["base_descriptor"]
    return descriptor.__func__ if isinstance(descriptor,
        (staticmethod, classmethod)) else descriptor


def _invoke_with_return_occurrence(key, invoke_original):
    """Capture which Python return instruction produced a method's result."""
    function = _base_function(key)
    code = getattr(function, "__code__", None)
    if code is None:
        return invoke_original(), -1
    return_positions = {instruction.offset: index for index, instruction in
        enumerate(item for item in dis.get_instructions(code)
            if item.opname in ("RETURN_VALUE", "RETURN_CONST"))}
    if not return_positions:
        return invoke_original(), -1

    selected = [-1]
    previous_trace = sys.gettrace()

    def global_trace(frame, event, arg):
        previous_local = previous_trace(frame, event, arg) if previous_trace else None
        if event != "call" or frame.f_code is not code:
            return previous_local

        def target_trace(target_frame, target_event, target_arg):
            nonlocal previous_local
            if target_event == "return":
                selected[0] = return_positions.get(target_frame.f_lasti, -1)
            if previous_local is not None:
                previous_local = previous_local(
                    target_frame, target_event, target_arg)
            return target_trace

        return target_trace

    sys.settrace(global_trace)
    try:
        result = invoke_original()
    finally:
        sys.settrace(previous_trace)
    return result, selected[0]


def _method_code(method):
    key = (method.owner, method.name)
    target = _targets.get(key)
    descriptor = target["descriptor"] if target else inspect.getattr_static(
        method.owner, method.name, None)
    function = descriptor.__func__ if isinstance(descriptor,
        (staticmethod, classmethod)) else descriptor
    return getattr(function, "__code__", None)


def _member_operation_offsets(code, name, kind):
    """Return Python bytecode offsets corresponding to a member operation."""
    instructions = list(dis.get_instructions(code))
    if kind == "call":
        offsets = []
        for index, instruction in enumerate(instructions):
            if instruction.opname not in ("LOAD_ATTR", "LOAD_METHOD") \
                    or instruction.argval != name:
                continue
            for following in instructions[index + 1:]:
                if following.opname in ("CALL", "CALL_FUNCTION", "CALL_METHOD"):
                    offsets.append(following.offset)
                    break
        return tuple(offsets)
    operations = {
        "read": {"LOAD_ATTR", "LOAD_METHOD"},
        "write": {"STORE_ATTR"},
    }[kind]
    return tuple(instruction.offset for instruction in instructions
        if instruction.opname in operations and instruction.argval == name)


def _instruction_active(code, offsets, frame_offset):
    instructions = list(dis.get_instructions(code))
    positions = {instruction.offset: index
        for index, instruction in enumerate(instructions)}
    for offset in offsets:
        index = positions.get(offset)
        if index is None:
            continue
        end = instructions[index + 1].offset if index + 1 < len(instructions) \
            else offset + 2
        if offset <= frame_offset < end:
            return True
    return False


def _receiver_from_frame(frame, argument_name):
    return frame.f_locals.get(argument_name) if frame is not None \
        and argument_name else None


def _dispatch_call_sites(key, this_object, args, invoke_original):
    target = _targets.get(key)
    if target is None or not target["call_site_records"]:
        return invoke_original(args)
    caller = inspect.currentframe().f_back.f_back
    records = [record for record in target["call_site_records"]
        if caller is not None and caller.f_code is record.caller_code
        and (record.occurrence == -1 or _instruction_active(
            record.caller_code, record.call_offsets, caller.f_lasti))]
    if not records:
        return invoke_original(args)
    records.sort(key=lambda record: (-record.priority, record.handle.token))

    def proceed(index, call_args):
        if index >= len(records):
            return invoke_original(call_args)
        record = records[index]
        chain = PartialChain(this_object, call_args,
            lambda replacement: proceed(index + 1, replacement),
            caller=_receiver_from_frame(caller, record.caller_arg_name))
        return record.callback(chain)

    return proceed(0, tuple(args))


def _dispatch_string_constant(key, value, occurrence, this_object):
    state = _string_targets.get(key)
    records = [record for record in state["records"]
        if record.text == value and
        (record.occurrence == -1 or record.occurrence == occurrence)] if state else []
    if not records:
        return value
    records.sort(key=lambda record: (-record.priority, record.handle.token))

    def proceed(index, args):
        if index >= len(records):
            return args[0]
        record = records[index]
        chain = PartialChain(this_object, args,
            lambda replacement: proceed(index + 1, replacement),
            caller=this_object)
        value = record.callback(chain)
        if not isinstance(value, str):
            raise TypeError("String constant hook callbacks must return a string")
        return value

    return proceed(0, (value,))


def _target_function(key):
    descriptor = _targets[key]["descriptor"]
    return descriptor.__func__ if isinstance(descriptor,
        (staticmethod, classmethod)) else descriptor


def _cleanup_target(key):
    target = _targets.get(key)
    if target is None or target["records"] or target["partial_records"] \
            or target["call_site_records"]:
        return
    if _string_targets.get(key, {}).get("records"):
        return
    setattr(key[0], key[1], target["base_descriptor"])
    _targets.pop(key, None)


def _rebuild_string_method(key):
    state = _string_targets[key]
    target = _targets[key]
    original_descriptor = target["base_descriptor"]
    original = original_descriptor.__func__ if isinstance(original_descriptor,
        (staticmethod, classmethod)) else original_descriptor
    if not inspect.isfunction(original) or original.__closure__:
        raise NotImplementedError(
            "String constant hooks require a Python method with source and no closure")
    try:
        source = textwrap.dedent(inspect.getsource(original))
        tree = ast.parse(source)
    except (OSError, TypeError, IndentationError, SyntaxError) as error:
        raise NotImplementedError(
            "String constant hooks require inspectable Python source") from error
    function_node = next((node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == original.__name__), None)
    if function_node is None or not isinstance(function_node, ast.FunctionDef):
        raise NotImplementedError("Only regular Python methods can use string constant hooks")
    helper_name = state["helper_name"]
    hooked_texts = {record.text for record in state["records"]}
    occurrences = {}

    class RewriteConstants(ast.NodeTransformer):
        def visit_FunctionDef(self, node):
            if node is not function_node:
                return node
            node.decorator_list = []
            node.returns = None
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body.pop(0)
            for argument in (*node.args.posonlyargs, *node.args.args,
                    *node.args.kwonlyargs):
                argument.annotation = None
            node.args.defaults = []
            node.args.kw_defaults = [None for _ in node.args.kwonlyargs]
            return self.generic_visit(node)

        def visit_Constant(self, node):
            if not isinstance(node.value, str) or node.value not in hooked_texts:
                return node
            occurrence = occurrences.get(node.value, 0)
            occurrences[node.value] = occurrence + 1
            first_arg = original.__code__.co_varnames[0] if original.__code__.co_argcount else None
            this_object = (ast.Constant(None) if isinstance(original_descriptor, staticmethod)
                or first_arg is None else ast.Name(first_arg, ast.Load()))
            replacement = ast.Call(ast.Name(helper_name, ast.Load()),
                [ast.Constant(node.value), ast.Constant(occurrence), this_object], [])
            return ast.copy_location(replacement, node)

    module = ast.Module(body=[RewriteConstants().visit(function_node)], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {}
    exec(compile(module, original.__code__.co_filename, "exec"),
        original.__globals__, namespace)
    rewritten = namespace[original.__name__]
    rewritten.__code__ = rewritten.__code__.replace(
        co_firstlineno=original.__code__.co_firstlineno)
    rewritten.__defaults__ = original.__defaults__
    rewritten.__kwdefaults__ = original.__kwdefaults__
    rewritten.__annotations__ = dict(original.__annotations__)
    rewritten.__dict__.update(original.__dict__)
    rewritten.__module__ = original.__module__
    rewritten.__qualname__ = original.__qualname__
    rewritten.__doc__ = original.__doc__
    if isinstance(original_descriptor, staticmethod):
        target["descriptor"] = staticmethod(rewritten)
    elif isinstance(original_descriptor, classmethod):
        target["descriptor"] = classmethod(rewritten)
    else:
        target["descriptor"] = rewritten
    return occurrences


def hook_string_constant(plugin, in_method, text, callback, occurrence=-1, priority=0):
    if not isinstance(in_method, MethodReference):
        plugin.logger.warning(
            "Cannot install partial string-constant hook: target class or method is unavailable on AyuGram Desktop")
        return None
    if not isinstance(text, str):
        raise TypeError("string constant must be a string")
    if not callable(callback):
        raise TypeError("partial hook callback must be callable")
    if isinstance(occurrence, bool) or not isinstance(occurrence, int):
        raise TypeError("occurrence must be an integer")
    if occurrence < -1:
        raise ValueError("occurrence must be -1 or a non-negative integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("Hook priority must be an integer")
    key = _install_target(in_method.owner, in_method.name)
    state = _string_targets.get(key)
    if state is None:
        helper_name = "_ayugram_string_hook_" + uuid.uuid4().hex
        state = {"records": [], "helper_name": helper_name,
            "globals": _target_function(key).__globals__}
        state["globals"][helper_name] = lambda value, index, this_object, _key=key: \
            _dispatch_string_constant(_key, value, index, this_object)
        _string_targets[key] = state
    token = next(_tokens)
    handle = HookHandle(in_method.owner, in_method.name, token)
    record = _StringRecord(handle, plugin, callback, priority, text, occurrence)
    state["records"].append(record)
    try:
        occurrences = _rebuild_string_method(key)
        if (occurrences.get(text, 0) == 0
                or (occurrence >= 0 and occurrences.get(text, 0) <= occurrence)):
            raise LookupError(f"String constant {text!r} occurrence {occurrence} not found")
    except BaseException:
        if record in state["records"]:
            state["records"].remove(record)
        if state["records"]:
            _rebuild_string_method(key)
        else:
            state["globals"].pop(state["helper_name"], None)
            _string_targets.pop(key, None)
            target = _targets.get(key)
            if target is not None:
                target["descriptor"] = target["base_descriptor"]
            _cleanup_target(key)
        raise
    plugin._partial_hook_handles.append(handle)
    return handle


def _dispatch_field_access(instance, name, kind, invoke_original):
    caller = inspect.currentframe().f_back.f_back
    owner = type(instance)
    state = None
    for candidate in owner.__mro__:
        state = _field_targets.get((candidate, name))
        if state:
            records = [record for record in state[kind]
                if caller is not None and caller.f_code is record.caller_code
                and (record.occurrence == -1
                    or _instruction_active(record.caller_code,
                        record.operation_offsets, caller.f_lasti))]
            if records:
                break
            state = None
    if state is None:
        return invoke_original()
    records.sort(key=lambda record: (-record.priority, record.handle.token))
    if kind == "read":
        value = invoke_original()
        base_args = (value,)
        original = lambda _args: value
    else:
        base_args = (invoke_original[1],)
        original = lambda values: invoke_original[0](values[0])

    def proceed(index, args):
        if index >= len(records):
            return original(args)
        record = records[index]
        chain = PartialChain(instance, args,
            lambda replacement: proceed(index + 1, replacement),
            caller=_receiver_from_frame(caller, record.caller_arg_name))
        return record.callback(chain)

    return proceed(0, base_args)


def _install_field_class(owner):
    if owner in _field_classes:
        return
    original_getattribute = owner.__dict__.get("__getattribute__")
    original_setattr = owner.__dict__.get("__setattr__")
    if original_getattribute is None or original_setattr is None:
        inherited = next((_field_classes[parent] for parent in owner.__mro__[1:]
            if parent in _field_classes), None)
        if inherited is not None:
            original_getattribute = original_getattribute or inherited[0]
            original_setattr = original_setattr or inherited[1]
    original_getattribute = original_getattribute or owner.__getattribute__
    original_setattr = original_setattr or owner.__setattr__

    def getattribute(instance, name):
        if not isinstance(name, str):
            return original_getattribute(instance, name)
        return _dispatch_field_access(instance, name, "read",
            lambda: original_getattribute(instance, name))

    def setattr_(instance, name, value):
        if not isinstance(name, str):
            return original_setattr(instance, name, value)
        return _dispatch_field_access(instance, name, "write",
            (lambda replacement: original_setattr(instance, name, replacement), value))

    _field_classes[owner] = (original_getattribute, original_setattr,
        getattribute, setattr_)
    owner.__getattribute__ = getattribute
    owner.__setattr__ = setattr_


def _restore_field_class_if_unused(owner):
    if any(field_owner is owner and (state["read"] or state["write"])
            for (field_owner, _name), state in _field_targets.items()):
        return
    state = _field_classes.pop(owner, None)
    if state is None:
        return
    original_getattribute, original_setattr, getattribute, setattr_ = state
    if owner.__dict__.get("__getattribute__") is getattribute:
        owner.__getattribute__ = original_getattribute
    if owner.__dict__.get("__setattr__") is setattr_:
        owner.__setattr__ = original_setattr


def _hook_field(plugin, in_method, field, callback, kind, occurrence, priority):
    if not isinstance(in_method, MethodReference) or not isinstance(field, FieldReference):
        raise TypeError(f"hook_field_{kind} expects reflection method and field references")
    if not callable(callback):
        raise TypeError("partial hook callback must be callable")
    if isinstance(occurrence, bool) or not isinstance(occurrence, int):
        raise TypeError("occurrence must be an integer")
    if occurrence < -1:
        raise ValueError("occurrence must be -1 or a non-negative integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("Hook priority must be an integer")
    caller_code = _method_code(in_method)
    if caller_code is None:
        raise TypeError("in_method is not a Python-backed method")
    operation_offsets = _member_operation_offsets(caller_code, field.name, kind)
    if occurrence >= len(operation_offsets):
        raise LookupError(f"Field {field.name!r} {kind} occurrence {occurrence} not found")
    if occurrence >= 0:
        operation_offsets = (operation_offsets[occurrence],)
    descriptor = inspect.getattr_static(in_method.owner, in_method.name, None)
    is_static = isinstance(descriptor, staticmethod)
    caller_arg_name = None if is_static or caller_code.co_argcount == 0 \
        else caller_code.co_varnames[0]
    key = (field.owner, field.name)
    state = _field_targets.setdefault(key, {"read": [], "write": []})
    _install_field_class(field.owner)
    token = next(_tokens)
    handle = HookHandle(field.owner, field.name, token)
    record = _PartialRecord(handle, plugin, callback, priority)
    record.caller_code = caller_code
    record.occurrence = occurrence
    record.operation_offsets = operation_offsets
    record.caller_arg_name = caller_arg_name
    state[kind].append(record)
    plugin._partial_hook_handles.append(handle)
    return handle


def _install_target(owner, name):
    key = (owner, name)
    if key in _targets:
        return key
    try:
        descriptor = inspect.getattr_static(owner, name)
    except AttributeError as error:
        raise LookupError(f"Method {owner.__name__}.{name} does not exist") from error
    if isinstance(descriptor, staticmethod):
        original = descriptor.__func__

        @wraps(original)
        def wrapper(*args, **kwargs):
            if kwargs:
                return _target_function(key)(*args, **kwargs)
            return _dispatch_call_sites(key, None, args,
                lambda values: _dispatch(key, None, values,
                    lambda final: _target_function(key)(*final)))

        patched = staticmethod(wrapper)
    elif isinstance(descriptor, classmethod):
        original = descriptor.__func__

        @wraps(original)
        def wrapper(cls, *args, **kwargs):
            if kwargs:
                return _target_function(key)(cls, *args, **kwargs)
            return _dispatch_call_sites(key, cls, args,
                lambda values: _dispatch(key, cls, values,
                    lambda final: _target_function(key)(cls, *final)))

        patched = classmethod(wrapper)
    elif inspect.isfunction(descriptor):
        original = descriptor

        @wraps(original)
        def wrapper(this_object, *args, **kwargs):
            if kwargs:
                return _target_function(key)(this_object, *args, **kwargs)
            return _dispatch_call_sites(key, this_object, args,
                lambda values: _dispatch(key, this_object, values,
                    lambda final: _target_function(key)(this_object, *final)))

        patched = wrapper
    else:
        raise TypeError(f"{owner.__name__}.{name} is not a hookable Python method")
    _targets[key] = {"descriptor": descriptor, "base_descriptor": descriptor,
        "records": [],
        "partial_records": [], "call_site_records": []}
    setattr(owner, name, patched)
    return key


def _normalize_hook(plugin, xposed_hook, before, after, before_filters, after_filters):
    from base_plugin import BaseHook, HookFilterData, MethodHook, MethodReplacement
    if xposed_hook is None:
        if before is None and after is None:
            raise TypeError("Provide an Xposed hook object or before/after callback")
        hook = BaseHook(plugin, before=before, after=after,
            before_filters=before_filters, after_filters=after_filters)
        replacement = False
    elif isinstance(xposed_hook, (MethodHook, MethodReplacement)):
        hook = xposed_hook
        replacement = isinstance(hook, MethodReplacement)
        if before is not None or after is not None:
            raise TypeError("Callback functions cannot be combined with an Xposed hook object")
        before_filters = before_filters if before_filters is not None else getattr(
            getattr(hook, "before_hooked_method", None), "__hook_filters__", None)
        after_filters = after_filters if after_filters is not None else getattr(
            getattr(hook, "after_hooked_method", None), "__hook_filters__", None)
        before_filters = before_filters if before_filters is not None else getattr(
            hook, "before_filters", None)
        after_filters = after_filters if after_filters is not None else getattr(
            hook, "after_filters", None)
    else:
        raise TypeError("xposed_hook must be MethodHook or MethodReplacement")
    def normalized(filters):
        result = []
        if filters is None:
            return ()
        if isinstance(filters, HookFilterData) or hasattr(filters, "filter_data"):
            filters = (filters,)
        for item in filters:
            if isinstance(item, HookFilterData):
                result.append(item)
            elif hasattr(item, "filter_data"):
                result.append(item.filter_data)
            else:
                raise TypeError("Hook filters must be HookFilter values")
        return tuple(result)
    return hook, replacement, normalized(before_filters), normalized(after_filters)


def hook_method(plugin, method, xposed_hook=None, priority=None, *, before=None,
                after=None, before_filters=None, after_filters=None):
    from base_plugin import MethodReplacement
    if isinstance(method, ConstructorReference):
        method = MethodReference(method.owner, "__init__", method.parameter_types)
    if not isinstance(method, MethodReference):
        raise TypeError("hook_method expects a reflection method or constructor from hook_utils")
    if priority is None:
        priority = 0
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("Hook priority must be an integer")
    hook, replacement, before_filters, after_filters = _normalize_hook(
        plugin, xposed_hook, before, after, before_filters, after_filters)
    key = _install_target(method.owner, method.name)
    token = next(_tokens)
    handle = HookHandle(method.owner, method.name, token)
    record = _Record(handle, plugin, hook, priority, before_filters, after_filters, replacement)
    _targets[key]["records"].append(record)
    plugin._method_hook_handles.append(handle)
    return handle


def hook_all_methods(plugin, owner, method_name, xposed_hook=None, priority=None, **options):
    from android_telegram import _JavaClassAdapter
    if isinstance(owner, _JavaClassAdapter):
        owner = owner._target
    if not isinstance(owner, type):
        raise TypeError("hook_all_methods expects a Python-backed class")
    result = []
    for name, descriptor in tuple(vars(owner).items()):
        if name.startswith("__") or (method_name and name != method_name):
            continue
        if isinstance(descriptor, (staticmethod, classmethod)) or inspect.isfunction(descriptor):
            result.append(hook_method(plugin, MethodReference(owner, name),
                xposed_hook, priority, **options))
    return result


def hook_all_constructors(plugin, owner, xposed_hook=None, priority=None, **options):
    from android_telegram import _JavaClassAdapter
    if isinstance(owner, _JavaClassAdapter):
        owner = owner._target
    if not isinstance(owner, type):
        raise TypeError("hook_all_constructors expects a Python-backed class")
    return hook_method(plugin, MethodReference(owner, "__init__"),
        xposed_hook, priority, **options)


def unhook_method(plugin, handle):
    if isinstance(handle, (list, tuple)):
        return any(unhook_method(plugin, item) for item in handle)
    if not isinstance(handle, HookHandle):
        return False
    key = (handle.owner, handle.name)
    target = _targets.get(key)
    if target is None:
        return False
    records = target["records"]
    match = next((record for record in records
        if record.handle == handle and record.plugin is plugin), None)
    if match is None:
        return False
    records.remove(match)
    if handle in plugin._method_hook_handles:
        plugin._method_hook_handles.remove(handle)
    _cleanup_target(key)
    return True


def unhook_all(plugin):
    handles = tuple(plugin._method_hook_handles)
    partial_handles = tuple(plugin._partial_hook_handles)
    return (sum(1 for handle in handles if unhook_method(plugin, handle))
        + sum(1 for handle in partial_handles if unhook_partial(plugin, handle)))


@dataclass
class _PartialRecord:
    handle: HookHandle
    plugin: object
    callback: object
    priority: int
    caller_code: object = None
    occurrence: int = -1
    operation_offsets: tuple = ()
    caller_arg_name: str = None


@dataclass
class _CallSiteRecord:
    handle: HookHandle
    plugin: object
    callback: object
    priority: int
    caller_code: object
    occurrence: int = -1
    call_offsets: tuple = ()
    caller_arg_name: str = None


@dataclass
class _StringRecord:
    handle: HookHandle
    plugin: object
    callback: object
    priority: int
    text: str
    occurrence: int


def hook_call_site(plugin, in_method, callee, callback, occurrence=-1, priority=0):
    if not isinstance(in_method, MethodReference) or not isinstance(callee, MethodReference):
        plugin.logger.warning(
            "Cannot install partial call-site hook: target class or method is unavailable on AyuGram Desktop")
        return None
    if not callable(callback):
        raise TypeError("partial hook callback must be callable")
    if isinstance(occurrence, bool) or not isinstance(occurrence, int):
        raise TypeError("occurrence must be an integer")
    if occurrence < -1:
        raise ValueError("occurrence must be -1 or a non-negative integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("Hook priority must be an integer")
    caller_code = _method_code(in_method)
    if caller_code is None:
        raise TypeError("in_method is not a Python-backed method")
    call_offsets = _member_operation_offsets(caller_code, callee.name, "call")
    if occurrence >= len(call_offsets):
        raise LookupError(f"Call to {callee.name!r} occurrence {occurrence} not found")
    if occurrence >= 0:
        call_offsets = (call_offsets[occurrence],)
    descriptor = inspect.getattr_static(in_method.owner, in_method.name, None)
    is_static = isinstance(descriptor, staticmethod)
    caller_arg_name = None if is_static or caller_code.co_argcount == 0 \
        else caller_code.co_varnames[0]
    key = _install_target(callee.owner, callee.name)
    token = next(_tokens)
    handle = HookHandle(callee.owner, callee.name, token)
    record = _CallSiteRecord(handle, plugin, callback, priority, caller_code,
        occurrence, call_offsets, caller_arg_name)
    _targets[key]["call_site_records"].append(record)
    plugin._partial_hook_handles.append(handle)
    return handle


def hook_return_value(plugin, in_method, callback, occurrence=-1, priority=0):
    if not isinstance(in_method, MethodReference):
        plugin.logger.warning(
            "Cannot install partial return-value hook: target class or method is unavailable on AyuGram Desktop")
        return None
    if not callable(callback):
        raise TypeError("partial hook callback must be callable")
    if isinstance(occurrence, bool) or not isinstance(occurrence, int):
        raise TypeError("occurrence must be an integer")
    if occurrence < -1:
        raise ValueError("occurrence must be -1 or a non-negative integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise TypeError("Hook priority must be an integer")
    key = _install_target(in_method.owner, in_method.name)
    function = _base_function(key)
    code = getattr(function, "__code__", None)
    returns = () if code is None else tuple(instruction for instruction
        in dis.get_instructions(code)
        if instruction.opname in ("RETURN_VALUE", "RETURN_CONST"))
    if occurrence >= len(returns):
        raise LookupError(f"Return occurrence {occurrence} not found")
    token = next(_tokens)
    handle = HookHandle(in_method.owner, in_method.name, token)
    record = _PartialRecord(handle, plugin, callback, priority)
    record.occurrence = occurrence
    _targets[key]["partial_records"].append(record)
    plugin._partial_hook_handles.append(handle)
    return handle


def unhook_partial(plugin, handle):
    if not isinstance(handle, HookHandle):
        return False
    key = (handle.owner, handle.name)
    target = _targets.get(key)
    if target is not None:
        records = target["partial_records"]
        call_site_records = target["call_site_records"]
        selected = records
        match = next((record for record in records
            if record.handle == handle and record.plugin is plugin), None)
        if match is None:
            selected = call_site_records
            match = next((record for record in call_site_records
                if record.handle == handle and record.plugin is plugin), None)
        if match is not None:
            selected.remove(match)
            if handle in plugin._partial_hook_handles:
                plugin._partial_hook_handles.remove(handle)
            _cleanup_target(key)
            return True
    string_state = _string_targets.get(key)
    if string_state is not None:
        match = next((record for record in string_state["records"]
            if record.handle == handle and record.plugin is plugin), None)
        if match is not None:
            string_state["records"].remove(match)
            if handle in plugin._partial_hook_handles:
                plugin._partial_hook_handles.remove(handle)
            if string_state["records"]:
                _rebuild_string_method(key)
            else:
                string_state["globals"].pop(string_state["helper_name"], None)
                _string_targets.pop(key, None)
                target["descriptor"] = target["base_descriptor"]
                _cleanup_target(key)
            return True
    field_target = _field_targets.get(key)
    if field_target is None:
        return False
    for kind in ("read", "write"):
        match = next((record for record in field_target[kind]
            if record.handle == handle and record.plugin is plugin), None)
        if match is not None:
            field_target[kind].remove(match)
            if handle in plugin._partial_hook_handles:
                plugin._partial_hook_handles.remove(handle)
            if not field_target["read"] and not field_target["write"]:
                _field_targets.pop(key, None)
                _restore_field_class_if_unused(handle.owner)
            return True
    return False


def hook_field_read(plugin, in_method, field, callback, occurrence=-1, priority=0):
    if not isinstance(in_method, MethodReference) or not isinstance(field, FieldReference):
        plugin.logger.warning(
            "Cannot install partial field-read hook: target class, method, or field is unavailable on AyuGram Desktop")
        return None
    return _hook_field(plugin, in_method, field, callback, "read", occurrence, priority)


def hook_field_write(plugin, in_method, field, callback, occurrence=-1, priority=0):
    if not isinstance(in_method, MethodReference) or not isinstance(field, FieldReference):
        plugin.logger.warning(
            "Cannot install partial field-write hook: target class, method, or field is unavailable on AyuGram Desktop")
        return None
    return _hook_field(plugin, in_method, field, callback, "write", occurrence, priority)


def has_hooks(plugin):
    return bool(plugin._method_hook_handles or plugin._partial_hook_handles)
