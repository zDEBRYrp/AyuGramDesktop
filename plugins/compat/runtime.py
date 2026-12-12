"""Plugin lifecycle and outgoing-text hooks for the desktop bridge."""

from __future__ import annotations

import hashlib
import base64
import copy
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import types
import uuid
from dataclasses import dataclass
from pathlib import Path
from contextlib import contextmanager
from zipfile import ZipFile

from base_plugin import AppEvent, BasePlugin, HookResult, HookStrategy, MenuItemType
from metadata import (
	MAX_ARCHIVE_BYTES,
	MAX_ARCHIVE_ENTRIES,
	_safe_member,
	inspect_source,
	validate_sdk_version,
)
from ui.settings import Custom, EditText, Input, Text


@contextmanager
def _plugin_scope(plugin, account=None):
    # SDK plugins sometimes use plugin_settings directly instead of BasePlugin
    # helpers. Bind those calls to the plugin currently being invoked.
    from client_utils import account_scope
    from plugin_settings import bind_plugin
    from extera_utils.lifecycle import plugin_context
    with plugin_context(plugin.id), bind_plugin(plugin), account_scope(account):
        yield


def _materialize_custom_rows(plugin, rows):
    rows = list(rows)
    for row in rows:
        if not isinstance(row, Custom) or row.factory is None:
            continue
        build = getattr(row.factory, "_desktop_build", None)
        if callable(build):
            row.view, row.item = build(plugin, row)
            continue
        from extera_utils.classes import get_peer
        if get_peer(row.factory) is None:
            continue
        from client_utils import get_selected_account
        try:
            account = get_selected_account()
        except RuntimeError:
            account = 0
        from android_telegram import DesktopFragment
        context = DesktopFragment.getInstance(account).getParentActivity()
        item = row.factory.create(plugin, row, row.factory_args)
        view = row.factory.createView(context, None, account, 0, None)
        if not callable(getattr(view, "serialize", None)):
            raise TypeError("CustomSetting.Factory.createView must return an Android View")
        row.factory.bindView(view, item, False, None, None)
        row.factory.attachedView(None, view, item)
        row.view, row.item = view, item
    return rows


def _hook_object(value):
    if isinstance(value, dict):
        fields = {}
        for key, item in value.items():
            if key == "access_hash" and isinstance(item, str):
                try:
                    item = int(item)
                except ValueError:
                    pass
            fields[key] = _hook_object(item)
        return types.SimpleNamespace(**fields)
    if isinstance(value, list):
        return [_hook_object(item) for item in value]
    return value


def _hook_json(value):
    if isinstance(value, types.SimpleNamespace):
        return _hook_json(vars(value))
    if isinstance(value, dict):
        return {
            key: (str(item) if key == "access_hash" and isinstance(item, int)
                and not isinstance(item, bool) else _hook_json(item))
            for key, item in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [_hook_json(item) for item in value]
    return value


class _TlDumpParser:
    """Decode the named, human-readable TL dump emitted by Desktop's schema writer."""

    def __init__(self, source):
        self.source = source
        self.position = 0

    def _skip(self):
        while self.position < len(self.source) and (
            self.source[self.position].isspace()
            or self.source[self.position] == ","
        ):
            self.position += 1

    def _until(self, chars):
        start = self.position
        while self.position < len(self.source) and self.source[self.position] not in chars:
            self.position += 1
        return self.source[start:self.position]

    def _object(self):
        if self.source[self.position] != "{":
            raise ValueError("Expected a TL object")
        self.position += 1
        self._skip()
        name = self._until(" \t\r\n}").strip()
        if not name:
            raise ValueError("Missing TL constructor name")
        result = {"__tl_type__": name}
        while True:
            self._skip()
            if self.position >= len(self.source):
                raise ValueError("Unclosed TL object")
            if self.source[self.position] == "}":
                self.position += 1
                return result
            key = self._until(":\r\n}").strip()
            if not key or self.position >= len(self.source) or self.source[self.position] != ":":
                raise ValueError("Malformed TL field")
            self.position += 1
            self._skip()
            result[key] = self._value()

    def _vector(self):
        self.position += 1
        header = self._until("\r\n]").strip()
        if not header.lower().startswith("vector<"):
            raise ValueError("Unsupported TL bracket value")
        if self.position < len(self.source) and self.source[self.position] in "\r\n":
            while self.position < len(self.source) and self.source[self.position].isspace():
                self.position += 1
        values = []
        while True:
            self._skip()
            if self.position >= len(self.source):
                raise ValueError("Unclosed TL vector")
            if self.source[self.position] == "]":
                self.position += 1
                return values
            values.append(self._value())

    def _atom(self):
        start = self.position
        quoted = False
        escaped = False
        while self.position < len(self.source):
            char = self.source[self.position]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in ",\r\n}":
                break
            self.position += 1
        raw = self.source[start:self.position].strip()
        if not raw:
            raise ValueError("Empty TL value")
        match = re.fullmatch(r'(.*) \[([A-Z0-9 ]+)\]', raw, re.DOTALL)
        value = match.group(1).strip() if match else raw
        kind = match.group(2) if match else ""
        if value.startswith('"'):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value[1:-1]
        if kind in ("INT", "LONG", "FLAGS", "FLAGS64"):
            try:
                return int(value)
            except ValueError:
                return value
        if kind == "DOUBLE":
            try:
                return float(value)
            except ValueError:
                return value
        if value in ("true", "false"):
            return value == "true"
        return value

    def _value(self):
        if self.position >= len(self.source):
            raise ValueError("Missing TL value")
        char = self.source[self.position]
        if char == "{":
            value = self._object()
            if value.get("__tl_type__") == "boolTrue":
                return True
            if value.get("__tl_type__") == "boolFalse":
                return False
            return value
        if char == "[":
            return self._vector()
        return self._atom()

    def parse(self):
        self._skip()
        value = self._vector() if self.position < len(self.source) \
            and self.source[self.position] == "[" else self._object()
        self._skip()
        if self.position != len(self.source):
            raise ValueError("Trailing data after TL object")
        return value


def _decode_tl_dump(payload):
    dump = payload.get("__tl_dump__")
    if not isinstance(dump, str):
        return payload
    try:
        result = _TlDumpParser(dump).parse()
    except (ValueError, RecursionError):
        return payload
    if isinstance(result, list):
        return result
    result.update((key, value) for key, value in payload.items()
        if key != "__tl_dump__")
    result["__tl_dump__"] = dump
    return result


@dataclass
class MessageParams:
    message: str
    peer: int = 0


class _DesktopPeer:
    def __init__(self, value=0):
        self.user_id = self.chat_id = self.channel_id = 0
        field = getattr(type(self), "_field", "user_id")
        setattr(self, field, int(value))


TL_peerUser = type("TL_peerUser", (_DesktopPeer,), {"_field": "user_id"})
TL_peerChat = type("TL_peerChat", (_DesktopPeer,), {"_field": "chat_id"})
TL_peerChannel = type("TL_peerChannel", (_DesktopPeer,), {"_field": "channel_id"})


def _media_file(data):
    result = types.SimpleNamespace(
        id=int(data.get("id", 0)),
        access_hash=int(data.get("access_hash", 0)),
        file_reference=b"",
        file_name=data.get("file_name", ""),
        mime_type=data.get("mime_type", ""),
        is_sticker=bool(data.get("is_sticker", False)),
        is_animation=bool(data.get("is_animation", False)),
        is_voice=bool(data.get("is_voice", False)),
        is_round_video=bool(data.get("is_round_video", False)),
        is_music=bool(data.get("is_music", False)),
    )
    result.attributes = []
    file_name = result.file_name
    if file_name:
        try:
            from org.telegram.tgnet import TLRPC
            from android_telegram import _MutableVector
            attribute = TLRPC.TL_documentAttributeFilename()
            attribute.file_name = file_name
            result.attributes = _MutableVector([attribute])
        except (ImportError, AttributeError, TypeError):
            pass
    reference = data.get("file_reference", "")
    if isinstance(reference, str):
        try:
            result.file_reference = base64.b64decode(reference, validate=True)
        except (ValueError, base64.binascii.Error):
            pass
    return result


class TL_messageMediaPhoto:
    def __init__(self, data=None):
        self.photo = _media_file((data or {}).get("photo", {}))
        self.ttl_seconds = 0
        self.spoiler = False


class TL_messageMediaDocument:
    def __init__(self, data=None):
        self.document = _media_file((data or {}).get("document", {}))
        self.ttl_seconds = 0
        self.spoiler = False


class TL_messageMediaEmpty:
    pass


class TL_messageMediaWebPage:
    def __init__(self, data=None):
        self.webpage = types.SimpleNamespace(**(data or {}))


class TL_documentAttributeFilename:
    def __init__(self):
        self.file_name = ""


def _desktop_peer(data, field, legacy_field):
    kind = data.get(field)
    value = data.get(legacy_field, 0)
    try:
        from org.telegram.tgnet import TLRPC
        peer_type = {
            "user": TLRPC.TL_peerUser,
            "chat": TLRPC.TL_peerChat,
            "channel": TLRPC.TL_peerChannel,
        }.get(kind)
        if peer_type:
            return peer_type(abs(int(value)))
    except (ImportError, AttributeError, TypeError, ValueError):
        pass
    return value


def _desktop_entities(values):
    if not isinstance(values, (list, tuple)):
        values = []
    try:
        from org.telegram.tgnet import TLRPC
        from android_telegram import _MutableVector
        result = _MutableVector()
        constructors = {
            "bold": TLRPC.TL_messageEntityBold,
            "italic": TLRPC.TL_messageEntityItalic,
            "underline": TLRPC.TL_messageEntityUnderline,
            "strike": TLRPC.TL_messageEntityStrike,
            "code": TLRPC.TL_messageEntityCode,
            "pre": TLRPC.TL_messageEntityPre,
            "spoiler": TLRPC.TL_messageEntitySpoiler,
            "blockquote": TLRPC.TL_messageEntityBlockquote,
            "text_link": TLRPC.TL_messageEntityTextUrl,
            "custom_emoji": TLRPC.TL_messageEntityCustomEmoji,
        }
        for value in values:
            if not isinstance(value, dict):
                continue
            constructor = constructors.get(value.get("type"))
            if constructor is None:
                continue
            entity = constructor(
                int(value.get("offset", 0)), int(value.get("length", 0)))
            for name in ("language", "collapsed", "url", "document_id"):
                if name in value:
                    setattr(entity, name, value[name])
            result.add(entity)
    except (ImportError, AttributeError, TypeError, ValueError):
        return []
    return result


def _desktop_forward_header(data):
    if not isinstance(data, dict):
        return None
    result = dict(data)
    if "from_id" in result:
        result["from_id"] = _desktop_peer(
            data, "from_kind", "from_id")
    if "saved_from_peer" in result:
        result["saved_from_peer"] = _desktop_peer(
            data, "saved_from_kind", "saved_from_peer")
    return types.SimpleNamespace(**result)


class DesktopMessage:
    """Desktop message handle compatible with portable MessageObject helpers."""

    def __init__(self, data):
        if not isinstance(data, dict):
            raise TypeError("Menu message context must be an object")
        self._data = dict(data)
        self.messageText = self._data.get("text", "")
        media_data = self._data.get("media")
        self._media = None
        if isinstance(media_data, dict):
            kind = media_data.get("kind")
            if kind == "photo":
                self._media = TL_messageMediaPhoto(media_data)
            elif kind == "document":
                self._media = TL_messageMediaDocument(media_data)
            elif kind == "web_page":
                self._media = TL_messageMediaWebPage(media_data.get("webpage"))
            elif kind and kind != "empty":
                self._media = types.SimpleNamespace(**media_data)
        reply_data = self._data.get("reply_message")
        self.replyMessageObject = DesktopMessage(reply_data) if isinstance(
            reply_data, dict) else None
        self.entities = _desktop_entities(self._data.get("entities", []))
        self.messageOwner = types.SimpleNamespace(
            id=self.getId(),
            message=self.messageText,
            date=self._data.get("date", 0),
            out=self._data.get("out", False),
            from_id=_desktop_peer(self._data, "from_kind", "from_id"),
            dialog_id=self._data.get("dialog_id", 0),
            peer_id=_desktop_peer(self._data, "peer_kind", "peer_id"),
            grouped_id=self._data.get("grouped_id", 0),
            random_id=self._data.get("random_id", self.getId()),
            reply_to_msg_id=self._data.get("reply_to_msg_id", 0),
            reply_to_top_id=self._data.get("reply_to_top_id", 0),
            reply_to=(types.SimpleNamespace(
                reply_to_msg_id=self._data.get("reply_to_msg_id", 0),
                reply_to_top_id=self._data.get("reply_to_top_id", 0),
            ) if self._data.get("reply_to_msg_id", 0) else None),
            fwd_from=_desktop_forward_header(self._data.get("fwd_from")),
            entities=self.entities,
            media=self._media,
        )

    def getId(self):
        return self._data["id"]

    def getDialogId(self):
        return self._data.get("dialog_id", 0)

    def getFromId(self):
        return self._data.get("from_id", 0)

    def isOutOwner(self):
        return bool(self._data.get("out", False))

    def isOut(self):
        return self.isOutOwner()

    def getDate(self):
        return self._data.get("date", 0)

    def getMedia(self):
        return self._media

    def getGroupId(self):
        return self._data.get("grouped_id", 0)

    def getReplyToMsgId(self):
        return self._data.get("reply_to_msg_id", 0)

    def getReplyTopMsgId(self):
        return self._data.get("reply_to_top_id", 0)

    def isService(self):
        return bool(self._data.get("service", False))

    def isMediaEmpty(self):
        return not bool(self._data.get("has_media", False))

    def isPhoto(self):
        return isinstance(self._media, TL_messageMediaPhoto)

    def isDocument(self):
        return isinstance(self._media, TL_messageMediaDocument)

    def isVideo(self):
        return self.isDocument() and str(
            self._media.document.mime_type).startswith("video/")

    def isVoice(self):
        return self.isDocument() and self._media.document.is_voice

    def isSticker(self):
        return self.isDocument() and bool(
            getattr(self._media.document, "is_sticker", False))

    def isRoundVideo(self):
        return self.isDocument() and self._media.document.is_round_video

    def isGif(self):
        return self.isDocument() and self._media.document.is_animation

    def isMusic(self):
        return self.isDocument() and self._media.document.is_music


def _menu_condition_matches(expression, context):
    """Evaluate a deliberately small, non-executable MVEL boolean subset."""
    if expression is None or expression == "":
        return True
    if not isinstance(expression, str):
        return False
    tokens = re.findall(
        r"\s*(\&\&|\|\||==|!=|>=|<=|>|<|\(|\)|!|"
        r"(?:true|false)\b|-?\d+(?:\.\d+)?|"
        r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|"
        r"[A-Za-z_][A-Za-z0-9_.]*)",
        expression,
    )
    if not tokens or "".join(tokens).replace(" ", "") != re.sub(r"\s+", "", expression):
        return False
    position = 0

    def value(token):
        lowered = token.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        if token.startswith(("'", '"')):
            return token[1:-1]
        try:
            return float(token) if "." in token else int(token)
        except ValueError:
            pass
        current = context
        for part in token.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    def parse_atom():
        nonlocal position
        if position >= len(tokens):
            raise ValueError("Missing condition operand")
        token = tokens[position]
        if token == "!":
            position += 1
            return not bool(parse_atom())
        if token == "(":
            position += 1
            result = parse_or()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError("Unclosed condition group")
            position += 1
            return result
        if token in {"&&", "||", ")", "==", "!=", ">", "<", ">=", "<="}:
            raise ValueError("Expected condition value")
        left = value(token)
        position += 1
        if position < len(tokens) and tokens[position] in {"==", "!=", ">", "<", ">=", "<="}:
            operator = tokens[position]
            position += 1
            if position >= len(tokens):
                raise ValueError("Missing comparison value")
            right = value(tokens[position])
            position += 1
            if operator == "==":
                return type(left) is type(right) and left == right
            if operator == "!=":
                return type(left) is not type(right) or left != right
            if type(left) not in (int, float) or type(right) not in (int, float):
                raise ValueError("Ordered comparisons require numeric values")
            return {">": left > right, "<": left < right,
                    ">=": left >= right, "<=": left <= right}[operator]
        return bool(left)

    def parse_and():
        nonlocal position
        result = parse_atom()
        while position < len(tokens) and tokens[position] == "&&":
            position += 1
            right = parse_atom()
            result = bool(result) and bool(right)
        return bool(result)

    def parse_or():
        nonlocal position
        result = parse_and()
        while position < len(tokens) and tokens[position] == "||":
            position += 1
            right = parse_and()
            result = bool(result) or bool(right)
        return bool(result)

    try:
        matched = parse_or()
        return matched and position == len(tokens)
    except (TypeError, ValueError):
        return False


class PluginRuntime:
    def __init__(self, dependency_dir=None):
        self._operation_lock = threading.RLock()
        self._plugins = {}
        self._selected_account = None
        self._managed_import_paths = set()
        self._app_started = False
        self._extracts = {}
        self._plugin_packages = {}
        self._plugin_local_modules = {}
        self._dependency_dir = Path(dependency_dir) if dependency_dir is not None else None
        from android_telegram import install_modules
        self._android_telegram_modules = install_modules()
        from android_telegram import _DesktopPluginsController
        _DesktopPluginsController.getInstance()._runtime = self

    def set_selected_account(self, account):
        from client_utils import set_default_account
        self._selected_account = set_default_account(account)
        return self._selected_account

    def set_account_context(self, account, context):
        from client_utils import set_account_context
        result = set_account_context(account, context)
        from android_telegram import SharedConfig
        SharedConfig._load_context(context)
        return result

    def dispatch_notification(self, name, account=None, args=(), global_center=False):
        from android_telegram import NotificationCenter
        if name == "didReceiveNewMessages" and len(args) >= 2:
            args = list(args)
            messages = args[1]
            if isinstance(messages, (tuple, list)):
                from android_telegram import _MutableVector
                args[1] = _MutableVector(
                    DesktopMessage(item) if isinstance(item, dict) else item
                    for item in messages)
        return NotificationCenter.dispatch(name, account, args, global_center)

    def dispatch_connection_state(self, account, state):
        from android_telegram import ConnectionsManager
        ConnectionsManager.updateConnectionState(account, state)
        return self.dispatch_notification(
            "didUpdateConnectionState", account, ())

    def ensure_dependencies(self, requirements):
        requirements = requirements or []
        if not requirements:
            return
        if self._dependency_dir is None:
            raise RuntimeError("Plugin dependencies need the managed plugin library directory")
        from dependencies import install_requirements
        install_requirements(requirements, self._dependency_dir)

    def load(self, path: Path, settings=None, expected_sha256=None, notify_start=True,
             dependency_requirements=None):
        with self._operation_lock:
            return self._load(path, settings, expected_sha256, notify_start,
                dependency_requirements)

    def _load(self, path: Path, settings=None, expected_sha256=None, notify_start=True,
             dependency_requirements=None):
        inspection = inspect_source(path)
        if expected_sha256 is not None and inspection.sha256 != expected_sha256:
            raise ValueError("Plugin file changed; review and register it again")
        validate_sdk_version(inspection.metadata)
        plugin_id = inspection.metadata.get("id")
        name = inspection.metadata.get("name")
        if not isinstance(plugin_id, str) or not plugin_id or not isinstance(name, str) or not name:
            raise ValueError("Plugin needs literal __id__ and __name__")
        if plugin_id in self._plugins:
            raise ValueError(f"Plugin {plugin_id!r} is already loaded")
        self.ensure_dependencies(
            inspection.metadata.get("requirements", [])
            if dependency_requirements is None else dependency_requirements)
        extraction = None
        plugin_source = path
        if Path(path).suffix.lower() in {".elyx", ".eaf"}:
            extraction = self._extract_elyx(Path(path), inspection.sha256)
            plugin_source = extraction / (inspection.main_file or "main.py")
        package_name = "_ayugram_plugin_" + uuid.uuid4().hex
        module_name = package_name + ".main"
        package = types.ModuleType(package_name)
        package.__path__ = [str(plugin_source.resolve().parent)]
        package.__package__ = package_name
        sys.modules[package_name] = package
        module = types.ModuleType(module_name)
        module.__file__ = str(plugin_source)
        module.__package__ = package_name
        sys.modules[module_name] = module
        modules_before_load = set(sys.modules)
        plugin_directory = str(plugin_source.resolve().parent)
        if plugin_directory not in sys.path:
            sys.path.insert(0, plugin_directory)
            self._managed_import_paths.add(plugin_directory)
        try:
            with open(plugin_source, "rb") as source_file:
                source = source_file.read()
            # Fail if the inspected file changed before execution.
            source_digest = hashlib.sha256(source).hexdigest()
            if Path(path).suffix.lower() not in {".elyx", ".eaf"} \
					and source_digest != inspection.sha256:
                raise ValueError("Plugin changed during loading")
            try:
                if plugin_source.suffix.lower() == ".pyc":
                    from importlib.machinery import SourcelessFileLoader
                    code = SourcelessFileLoader(
                        module_name, str(plugin_source)).get_code(module_name)
                    if code is None:
                        raise ValueError("Elyx bytecode did not produce a code object")
                    exec(code, module.__dict__)
                else:
                    exec(compile(source, str(plugin_source), "exec"), module.__dict__)
            except ModuleNotFoundError as error:
                if error.name and any(error.name == root
                        or error.name.startswith(root + ".")
                        for root in {"java", "android", "androidx", "org", "com"}):
                    raise RuntimeError(
                        f"Plugin requires Android/JVM API '{error.name}', which AyuGram Desktop does not provide"
                    ) from error
                raise
            classes = [obj for obj in module.__dict__.values()
                       if isinstance(obj, type) and obj is not BasePlugin
                       and issubclass(obj, BasePlugin) and obj.__module__ == module.__name__]
            if len(classes) != 1:
                raise ValueError("Plugin must define exactly one BasePlugin subclass")
            plugin = classes[0]()
            plugin.id = plugin_id
            plugin.name = name
            plugin.version = str(inspection.metadata.get("version", ""))
            plugin.description = str(inspection.metadata.get("description", ""))
            plugin.author = str(inspection.metadata.get("author", ""))
            plugin.icon = inspection.metadata.get("icon")
            from log_utils import Logger
            plugin.logger = Logger("plugin." + plugin_id)
            from extera_utils.lifecycle import begin
            plugin._lifecycle = begin(plugin_id, plugin)
            module.__dict__["__extera_plugin_scope__"] = plugin._lifecycle
            if settings is not None:
                plugin.import_settings(settings)
            with _plugin_scope(plugin):
                plugin.on_plugin_load()
            self._plugins[plugin_id] = (plugin, module_name)
            from android_telegram import _DesktopPlugin, _DesktopPluginsController
            _DesktopPluginsController.getInstance().plugins[plugin_id] = _DesktopPlugin(plugin)
            self._plugin_packages[plugin_id] = package_name
            self._plugin_local_modules[plugin_id] = self._local_modules_since(
                modules_before_load, plugin_directory)
            if extraction is not None:
                self._extracts[plugin_id] = extraction
            if self._app_started and notify_start:
                try:
                    self._notify_plugin(plugin, AppEvent.START)
                except Exception:
                    plugin.logger.exception("Plugin failed during app START event")
            return inspection
        except BaseException:
            from extera_utils.lifecycle import stop
            stop(plugin_id)
            if "plugin" in locals():
                try:
                    plugin.unhook_all()
                except Exception:
                    plugin.logger.exception("Failed to remove method hooks after plugin load failure")
                from android_telegram import NotificationCenter
                NotificationCenter.removePluginObservers(plugin)
                from file_utils import remove_plugin_file_handlers
                remove_plugin_file_handlers(plugin)
                from log_utils import reset_plugin_logger
                reset_plugin_logger(plugin)
            sys.modules.pop(module_name, None)
            sys.modules.pop(package_name, None)
            for name in self._local_modules_since(modules_before_load, plugin_directory):
                sys.modules.pop(name, None)
            self._prune_import_path(plugin_directory)
            if extraction is not None:
                shutil.rmtree(extraction, ignore_errors=True)
            raise

    def unload(self, plugin_id):
        with self._operation_lock:
            return self._unload(plugin_id)

    def _unload(self, plugin_id):
        plugin, module_name = self._plugins.pop(plugin_id)
        from android_telegram import _DesktopPluginsController
        _DesktopPluginsController.getInstance().plugins.pop(plugin_id, None)
        from client_utils import cancel_plugin_requests
        cancel_plugin_requests(plugin)
        from ui.alert import remove_plugin_dialogs
        from desktop_effects import emit_effect
        for dialog_id in remove_plugin_dialogs(plugin):
            try:
                emit_effect({"type": "dismiss_alert_dialog", "dialog_id": dialog_id})
            except RuntimeError:
                # Direct shutdown outside a worker request has no effect collector.
                pass
        module = sys.modules.get(module_name)
        plugin_directory = (str(Path(module.__file__).resolve().parent)
                            if module and getattr(module, "__file__", None) else None)
        try:
            with _plugin_scope(plugin):
                plugin.on_plugin_unload()
        finally:
            from extera_utils.lifecycle import stop
            stop(plugin_id)
            try:
                plugin.unhook_all()
            except Exception:
                plugin.logger.exception("Failed to remove method hooks during plugin unload")
            from android_telegram import NotificationCenter
            NotificationCenter.removePluginObservers(plugin)
            from file_utils import remove_plugin_file_handlers
            remove_plugin_file_handlers(plugin)
            from log_utils import reset_plugin_logger
            reset_plugin_logger(plugin)
            sys.modules.pop(module_name, None)
            package_name = self._plugin_packages.pop(plugin_id, None)
            if package_name:
                for name in tuple(sys.modules):
                    if name.startswith(package_name + "."):
                        sys.modules.pop(name, None)
                sys.modules.pop(package_name, None)
            local_modules = self._plugin_local_modules.pop(plugin_id, set())
            other_roots = {
                str(Path(sys.modules[name].__file__).resolve().parent)
                for _active, name in self._plugins.values()
                if name in sys.modules and getattr(sys.modules[name], "__file__", None)
            }
            if plugin_directory not in other_roots:
                for name in local_modules:
                    sys.modules.pop(name, None)
            if plugin_directory:
                self._prune_import_path(plugin_directory)
            extraction = self._extracts.pop(plugin_id, None)
            if extraction is not None:
                shutil.rmtree(extraction, ignore_errors=True)

    def load_plugin_from_file(self, path, registry, plugin_metadata=None):
        with self._operation_lock:
            return self._load_plugin_from_file(path, registry, plugin_metadata)

    def _load_plugin_from_file(self, path, registry, plugin_metadata=None):
        """Install or update a plugin using exteraGram's engine contract."""
        source_path = Path(path).resolve(strict=True)
        archive_source = source_path.suffix.lower() in {".elyx", ".eaf"}
        max_source_bytes = 512 * 1024 * 1024 if archive_source else 64 * 1024 * 1024
        if source_path.stat().st_size > max_source_bytes:
            raise ValueError("Plugin source exceeds its supported size limit")

        inspection_path = source_path
        temporary_inspection = None
        if source_path.suffix.lower() not in {".plugin", ".py", ".elyx", ".eaf"}:
            descriptor, name = tempfile.mkstemp(suffix=".plugin")
            temporary_inspection = Path(name)
            try:
                with os.fdopen(descriptor, "wb") as destination, source_path.open("rb") as source:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
                inspection_path = temporary_inspection
            except BaseException:
                temporary_inspection.unlink(missing_ok=True)
                raise
        try:
            inspection = inspect_source(inspection_path)
        finally:
            if temporary_inspection is not None:
                temporary_inspection.unlink(missing_ok=True)

        metadata = inspection.metadata
        validate_sdk_version(metadata)
        plugin_id = metadata.get("id")
        if not isinstance(plugin_id, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", plugin_id):
            raise ValueError("Plugin ID is missing or cannot be used as a file name")
        if not isinstance(metadata.get("name"), str) or not metadata["name"]:
            raise ValueError("Plugin needs a literal __name__")
        if plugin_metadata is not None:
            expected_id = getattr(plugin_metadata, "getId", None)
            expected_id = expected_id() if callable(expected_id) else getattr(
                plugin_metadata, "id", None)
            if expected_id is not None and expected_id != plugin_id:
                raise ValueError("Plugin metadata ID does not match the source file")
        if registry is None:
            raise RuntimeError("Plugin installation requires the managed plugin registry")

        from android_telegram import _DesktopPluginsController
        controller = _DesktopPluginsController.getInstance()
        previous_entry = copy.deepcopy(registry.entries.get(plugin_id))
        was_loaded = self.is_loaded(plugin_id)
        loaded_pair = self._plugins.get(plugin_id)
        loaded_plugin = loaded_pair[0] if loaded_pair else None
        loaded_module = (sys.modules.get(loaded_pair[1]) if loaded_pair else None)
        loaded_path = (Path(loaded_module.__file__).resolve()
            if loaded_module and getattr(loaded_module, "__file__", None)
            else None)
        settings = (copy.deepcopy(previous_entry.get("settings", {}))
            if previous_entry is not None else
            (loaded_plugin.export_settings() if loaded_plugin else {}))
        if previous_entry is not None:
            target = Path(previous_entry["path"]).resolve()
            if target.suffix.lower() not in {".plugin", ".py", ".elyx", ".eaf"}:
                raise ValueError("Unsupported installed plugin format")
        else:
            target_dir = Path(controller.pluginsDir.getAbsolutePath())
            extension = source_path.suffix.lower()
            target = (target_dir / (plugin_id + (extension
                if extension in {".plugin", ".py", ".elyx", ".eaf"}
                else ".plugin"))).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)

        staged = None
        original_bytes = target.read_bytes() if target.exists() else None
        if previous_entry is not None and original_bytes is None:
            raise FileNotFoundError("Installed plugin file is missing")
        if previous_entry is not None and hashlib.sha256(
                original_bytes).hexdigest() != previous_entry.get("sha256"):
            raise ValueError("Installed plugin changed since it was registered")
        try:
            descriptor, staged_name = tempfile.mkstemp(
                prefix=".plugin-update-", suffix=target.suffix, dir=target.parent)
            staged = Path(staged_name)
            with os.fdopen(descriptor, "wb") as destination, source_path.open("rb") as source:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
            staged_inspection = inspect_source(staged)
            if staged_inspection.sha256 != inspection.sha256:
                raise ValueError("Plugin file changed while it was being installed")

            if was_loaded:
                self.unload(plugin_id)
            os.replace(staged, target)
            staged = None

            registry.register(target)
            entry = registry.entries[plugin_id]
            entry["enabled"] = True
            entry["settings"] = settings
            registry.save()
            registry.enable(plugin_id, self)
            registry.sync_runtime_settings(self)
            return staged_inspection
        except BaseException as error:
            if self.is_loaded(plugin_id):
                try:
                    self.unload(plugin_id)
                except Exception:
                    pass
            try:
                if original_bytes is None:
                    target.unlink(missing_ok=True)
                else:
                    descriptor, restore_name = tempfile.mkstemp(
                        prefix=".plugin-restore-", suffix=target.suffix,
                        dir=target.parent)
                    with os.fdopen(descriptor, "wb") as destination:
                        destination.write(original_bytes)
                        destination.flush()
                        os.fsync(destination.fileno())
                    os.replace(restore_name, target)
                if previous_entry is None:
                    registry.entries.pop(plugin_id, None)
                else:
                    registry.entries[plugin_id] = previous_entry
                registry.save()
                if was_loaded:
                    if previous_entry is not None:
                        old_sha = hashlib.sha256(original_bytes).hexdigest()
                        if old_sha != previous_entry.get("sha256"):
                            raise ValueError("Original plugin changed before rollback")
                        registry._load_entry(plugin_id, previous_entry, self)
                    elif loaded_path is not None:
                        self.load(loaded_path, settings)
            except Exception as rollback_error:
                raise RuntimeError(
                    f"Plugin update failed ({error}); rollback failed ({rollback_error})") from error
            raise
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)

    @staticmethod
    def _local_modules_since(previous, directory):
        result = set()
        for name in set(sys.modules) - previous:
            module = sys.modules.get(name)
            filename = getattr(module, "__file__", None) if module else None
            if filename:
                try:
                    if Path(filename).resolve().is_relative_to(Path(directory).resolve()):
                        result.add(name)
                except (OSError, ValueError):
                    pass
        return result

    @staticmethod
    def _extract_elyx(path, expected_sha256):
        raw_archive = path.read_bytes()
        if hashlib.sha256(raw_archive).hexdigest() != expected_sha256:
            raise ValueError("Elyx file changed during loading")
        if len(raw_archive) > MAX_ARCHIVE_BYTES:
            raise ValueError("Elyx archive exceeds 512 MiB")
        with ZipFile(io.BytesIO(raw_archive)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
                raise ValueError("Elyx archive is empty or has too many entries")
            total_size = 0
            for entry in entries:
                _safe_member(entry.filename)
                total_size += entry.file_size
                if total_size > MAX_ARCHIVE_BYTES:
                    raise ValueError("Elyx archive expands beyond 512 MiB")
                mode = entry.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError(f"Elyx archive contains a symbolic link: {entry.filename}")
            root = Path(tempfile.mkdtemp(prefix="ayugram-elyx-"))
            try:
                for entry in entries:
                    member = _safe_member(entry.filename)
                    if not member:
                        continue
                    destination = root.joinpath(*member.split("/"))
                    resolved = destination.resolve()
                    if not resolved.is_relative_to(root.resolve()):
                        raise ValueError(f"Elyx archive path escapes extraction directory: {entry.filename}")
                    if entry.is_dir():
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target, length=1024 * 1024)
                return root
            except BaseException:
                shutil.rmtree(root, ignore_errors=True)
                raise

    def _prune_import_path(self, path):
        if path not in self._managed_import_paths:
            return
        if any(str(Path(sys.modules[name].__file__).resolve().parent) == path
               for _plugin, name in self._plugins.values()
               if name in sys.modules and getattr(sys.modules[name], "__file__", None)):
            return
        try:
            sys.path.remove(path)
        except ValueError:
            pass
        self._managed_import_paths.discard(path)

    def is_loaded(self, plugin_id):
        return plugin_id in self._plugins

    def app_event(self, event_type):
        """Deliver exteraGram application lifecycle events to loaded plugins."""
        event = event_type if isinstance(event_type, AppEvent) else AppEvent(event_type)
        if event is AppEvent.START:
            self._app_started = True
        elif event is AppEvent.STOP:
            self._app_started = False
        errors = {}
        for plugin_id, (plugin, _module_name) in list(self._plugins.items()):
            try:
                self._notify_plugin(plugin, event)
            except Exception as error:
                errors[plugin_id] = f"{type(error).__name__}: {error}"
        return errors

    @staticmethod
    def _notify_plugin(plugin, event):
        with _plugin_scope(plugin):
            plugin.on_app_event(event)

    def settings(self, plugin_id):
        from ui.settings import describe
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            result = []
            rows = _materialize_custom_rows(plugin, plugin.create_settings())
            for row in rows:
                item = describe(row)
                key = getattr(row, "key", None)
                if key is not None:
                    item["value"] = plugin.get_setting(key, getattr(row, "default", None))
                result.append(item)
            return result

    def set_setting(self, plugin_id, key, value):
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = plugin.create_settings()
        row = next((row for row in rows if getattr(row, "key", None) == key), None)
        if row is None:
            raise KeyError(f"Unknown plugin setting: {key}")
        default = getattr(row, "default", None)
        if default is None or type(value) is not type(default):
            raise TypeError(f"Invalid value type for plugin setting: {key}")
        if isinstance(row, (Input, EditText)) and len(value) > getattr(row, "max_length", 1_000_000):
            raise ValueError(f"Plugin setting is too long: {key}")
        if hasattr(row, "items") and (not isinstance(value, int) or not 0 <= value < len(row.items)):
            raise ValueError(f"Invalid selection for plugin setting: {key}")
        with _plugin_scope(plugin):
            plugin.set_setting(key, value)
            callback = getattr(row, "on_change", None)
            if callback:
                callback(value)
        return plugin.export_settings()

    def invoke_setting_action(self, plugin_id, row_index):
        if isinstance(row_index, bool) or not isinstance(row_index, int) or row_index < 0:
            raise ValueError("Plugin settings row index must be a non-negative integer")
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = plugin.create_settings()
        if row_index >= len(rows):
            raise IndexError("Plugin settings row index is out of range")
        row = rows[row_index]
        callback = getattr(row, "on_click", None)
        if not isinstance(row, Text) or callback is None:
            return {"invoked": False}
        if not callable(callback):
            raise TypeError("Plugin text setting on_click must be callable")
        # Android's View cannot cross the desktop bridge. None keeps the SDK's
        # callback arity while plugins that ignore the view remain usable.
        with _plugin_scope(plugin):
            callback(None)
        return {"invoked": True}

    def invoke_custom_setting_view_action(self, plugin_id, row_index,
            view_path, action, value=None):
        if isinstance(row_index, bool) or not isinstance(row_index, int) or row_index < 0:
            raise ValueError("Plugin settings row index must be a non-negative integer")
        if not isinstance(view_path, list) or len(view_path) > 32:
            raise ValueError("Custom setting view path must be a short list")
        if any(isinstance(index, bool) or not isinstance(index, int) or index < 0
                for index in view_path):
            raise ValueError("Custom setting view path must contain non-negative integers")
        if action not in {"click", "text", "checked", "factory_click",
                "factory_long_click"}:
            raise ValueError(f"Unknown custom setting view action: {action}")
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = _materialize_custom_rows(plugin, plugin.create_settings())
        if row_index >= len(rows) or not isinstance(rows[row_index], Custom):
            raise IndexError("Plugin settings row is not a custom row")
        view = rows[row_index].view
        row = rows[row_index]
        if action in {"factory_click", "factory_long_click"}:
            callback_name = "on_click" if action == "factory_click" else "on_long_click"
            callback = getattr(row.factory, callback_name, None)
            if not callable(callback):
                java_callback_name = "onClick" if action == "factory_click" else "onLongClick"
                callback = getattr(row.factory, java_callback_name, None)
            if not callable(callback):
                return {"invoked": False}
            with _plugin_scope(plugin):
                result = callback(plugin, row.item, view)
            return {"invoked": bool(result) if action == "factory_long_click" else True}
        if view is None:
            raise ValueError("Custom setting does not contain an Android View")
        from android_views import ViewGroup
        for index in view_path:
            if not isinstance(view, ViewGroup):
                raise IndexError("Custom setting view path crosses a non-container")
            view = view.getChildAt(index)
            if view is None:
                raise IndexError("Custom setting view path is out of range")
        with _plugin_scope(plugin):
            if action == "click":
                invoked = bool(view.performClick())
            elif action == "checked":
                from android_views import CompoundButton
                if not isinstance(view, CompoundButton) or type(value) is not bool:
                    raise TypeError("Checked actions require a CompoundButton and boolean value")
                view.setChecked(value)
                if view.enabled and view.click_listener:
                    view.click_listener(view)
                invoked = True
            else:
                from android_views import EditText
                if not isinstance(view, EditText) or not isinstance(value, str):
                    raise TypeError("Text actions require an EditText and string value")
                view.setText(value)
                invoked = True
        return {"invoked": invoked}

    def menu_items(self, menu_type=None, context=None):
        if context is None:
            context = {}
        if not isinstance(context, dict):
            raise TypeError("Menu condition context must be a dictionary")
        if menu_type is not None:
            try:
                menu_type = menu_type if isinstance(menu_type, MenuItemType) else MenuItemType(menu_type)
            except ValueError as error:
                raise ValueError(f"Unknown plugin menu type: {menu_type}") from error
        items = []
        for plugin_id, (plugin, _module_name) in self._plugins.items():
            for item in plugin._registered_menu_items.values():
                if menu_type is not None and item.menu_type is not menu_type:
                    continue
                if not _menu_condition_matches(item.condition, context):
                    continue
                items.append({
                    "plugin_id": plugin_id,
                    "item_id": item.item_id,
                    "menu_type": item.menu_type.value,
                    "text": item.text,
                    "icon": item.icon,
                    "subtext": item.subtext,
                    "condition": item.condition,
                    "priority": item.priority,
                    "has_long_click": item.on_long_click is not None,
                })
        return sorted(items, key=lambda item: (-item["priority"], item["plugin_id"], item["item_id"]))

    def invoke_menu_item(self, plugin_id, item_id, context, long_press=False):
        if not isinstance(context, dict):
            raise TypeError("Menu callback context must be a dictionary")
        if type(long_press) is not bool:
            raise TypeError("long_press must be a bool")
        try:
            plugin = self._plugins[plugin_id][0]
        except KeyError as error:
            raise KeyError(f"Plugin is not loaded: {plugin_id}") from error
        try:
            item = plugin._registered_menu_items[item_id]
        except KeyError as error:
            raise KeyError(f"Menu item is not registered: {item_id}") from error
        if not _menu_condition_matches(item.condition, context):
            return {"invoked": False, "hidden": True}
        callback = item.on_long_click if long_press else item.on_click
        if callback is None:
            return {"invoked": False}
        context = dict(context)
        if "message" in context and isinstance(context["message"], dict):
            context["message"] = DesktopMessage(context["message"])
        from client_utils import peer_scope
        with _plugin_scope(plugin, context.get("account")), peer_scope(
                context, context.get("account")):
            result = callback(context)
        return {"invoked": True, "result": result}

    def open_file(self, path, place="unknown", context=None):
        from file_utils import dispatch_file_open
        return dispatch_file_open(path, place, context,
            (plugin for plugin, _module in self._plugins.values()))

    def has_intent_handlers(self):
        from intents import IntentsManager
        return IntentsManager.has_handlers()

    def dispatch_intent(self, url):
        from intents import IntentsManager
        return IntentsManager.dispatch(url)

    def send_message(self, account: int, text: str, peer_context=None):
        if not isinstance(text, str):
            raise TypeError("Outgoing message must be text")
        if peer_context is not None and not isinstance(peer_context, dict):
            raise TypeError("Outgoing peer context must be an object")
        peer = peer_context.get("dialog_id", 0) if isinstance(peer_context, dict) else 0
        params = MessageParams(text, peer)
        hooks = sorted(
            (entry[0] for entry in self._plugins.values()
             if entry[0]._send_hook_priority is not None),
            key=lambda plugin: plugin._send_hook_priority,
            reverse=True,
        )
        for plugin in hooks:
            # exteraGram passes the current params object directly to each hook;
            # in-place mutations therefore remain visible for DEFAULT too.
            proposed = MessageParams(params.message, params.peer)
            from client_utils import peer_scope
            with _plugin_scope(plugin, account), peer_scope(peer_context, account):
                result = plugin.on_send_message_hook(account, proposed)
            if not isinstance(result, HookResult) or not isinstance(result.strategy, HookStrategy):
                raise TypeError(f"Plugin {plugin.id!r} returned an invalid hook result")
            if result.strategy is HookStrategy.CANCEL:
                return {"cancelled": True, "message": params.message}
            if result.strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL):
                replacement = result.params
                if replacement is None:
                    replacement = proposed
                if not isinstance(getattr(replacement, "message", None), str):
                    raise TypeError(f"Plugin {plugin.id!r} returned invalid message parameters")
                params = MessageParams(replacement.message, replacement.peer)
                if result.strategy is HookStrategy.MODIFY_FINAL:
                    break
            else:
                params = proposed
        return {"cancelled": False, "message": params.message}

    def prepare_media_paths(self, paths, method="prepareSendingMedia", account=None):
        if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
            raise TypeError("Media paths must be a list of strings")
        methods = {
            "prepareSendingMedia",
            "prepareSendingDocuments",
            "prepareSendingDocument",
            "prepareSendingDocumentInternal",
            "prepareSendingPhoto",
            "prepareSendingVideo",
        }
        if method not in methods:
            raise ValueError(f"Unsupported media preparation method: {method}")
        from android_telegram import _MutableVector
        from client_utils import account_scope
        from hook_utils import find_class

        helper = find_class("org.telegram.messenger.SendMessagesHelper")
        if helper is None:
            raise RuntimeError("SendMessagesHelper compatibility shim is unavailable")
        with account_scope(account):
            if method in {"prepareSendingMedia", "prepareSendingDocuments"}:
                mutable_paths = _MutableVector(paths)
                getattr(helper, method)(mutable_paths)
                result = list(mutable_paths)
            else:
                result = []
                for path in paths:
                    rewritten = getattr(helper, method)(path)
                    result.append(rewritten if isinstance(rewritten, str) else path)
        if any(not isinstance(path, str) for path in result):
            raise TypeError("Media hooks must leave a list of string paths")
        return {"paths": result}

    def open_browser_url(self, url):
        if not isinstance(url, str):
            raise TypeError("Browser URL must be a string")
        from client_utils import account_scope
        from hook_utils import find_class

        browser = find_class("org.telegram.messenger.browser.Browser")
        if browser is None:
            raise RuntimeError("Browser compatibility shim is unavailable")
        with account_scope(None):
            result = browser.openUrl(url)
        return {"cancelled": result is None,
            "url": result if isinstance(result, str) else url}

    def dispatch_event_hook(self, kind, event_name, account, payload, error=None):
        """Deliver a named SDK hook from a desktop event bridge.

        JSON snapshots for the full-chat request bridge are exposed as
        attribute objects to match the Python SDK's object callbacks.
        """
        callbacks = {
            "pre_request": "pre_request_hook",
            "post_request": "post_request_hook",
            "update": "on_update_hook",
            "updates": "on_updates_hook",
        }
        callback_name = callbacks.get(kind)
        if callback_name is None:
            raise ValueError(f"Unknown plugin event hook: {kind}")
        result_field = {
            "pre_request": "request",
            "post_request": "response",
            "update": "update",
            "updates": "updates",
        }[kind]
        if not isinstance(event_name, str) or not event_name:
            raise ValueError("Plugin event name must be a non-empty string")
        matches = []
        for plugin, _module_name in self._plugins.values():
            for registered, (substring, priority) in plugin._event_hooks.items():
                if registered == event_name or (substring and registered in event_name):
                    matches.append((priority, plugin))
                    break
        matches.sort(key=lambda item: item[0], reverse=True)
        delivered = []
        cancelled = False
        stopped = False
        mtp_request = kind == "pre_request" and isinstance(payload, dict) \
            and isinstance(payload.get("params"), dict)
        mtp_response = kind == "post_request" and isinstance(payload, dict) \
            and isinstance(payload.get("__mtp_response__"), dict)
        tl_response = kind == "post_request" and isinstance(payload, dict) \
            and isinstance(payload.get("__tl_dump__"), str)
        if mtp_request:
            current = _hook_object(payload["params"])
        elif mtp_response:
            current = _hook_object(payload["__mtp_response__"])
        elif tl_response:
            current = _hook_object(_decode_tl_dump(payload))
        elif kind in ("update", "updates") and isinstance(payload, dict):
            current = _hook_object(_decode_tl_dump(payload))
        else:
            current = payload
        if kind == "post_request" and isinstance(error, str) and error:
            error = types.SimpleNamespace(text=error)
        for _priority, plugin in matches:
            if stopped:
                break
            with _plugin_scope(plugin, account):
                callback = getattr(plugin, callback_name)
                if kind == "pre_request":
                    result = callback(event_name, account, current)
                elif kind == "post_request":
                    result = callback(event_name, account, current, error)
                else:
                    result = callback(event_name, account, current)
            if not isinstance(result, HookResult) or not isinstance(result.strategy, HookStrategy):
                raise TypeError(f"Plugin {plugin.id!r} returned an invalid hook result")
            delivered.append(plugin.id)
            if result.strategy is HookStrategy.CANCEL:
                cancelled = True
                stopped = True
            elif result.strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL):
                replacement = getattr(result, result_field)
                if replacement is not None:
                    current = replacement
                if result.strategy is HookStrategy.MODIFY_FINAL:
                    stopped = True
        if mtp_request:
            current = {"method": payload["method"], "params": _hook_json(current)}
        elif mtp_response or tl_response:
            current = _hook_json(current)
        elif kind in ("update", "updates"):
            current = _hook_json(current)
        return {result_field: current, "cancelled": cancelled, "plugins": delivered}

    def close(self):
        with self._operation_lock:
            return self._close()

    def _close(self):
        errors = []
        if self._app_started:
            errors.extend(self.app_event(AppEvent.STOP).items())
        for plugin_id in list(self._plugins):
            try:
                self.unload(plugin_id)
            except Exception as error:
                errors.append((plugin_id, error))
        from client_utils import shutdown_queues
        shutdown_queues()
        from client_utils import _account_contexts, set_default_account
        _account_contexts.clear()
        set_default_account(None)
        from android_telegram import _DesktopPluginsController
        controller = _DesktopPluginsController.getInstance()
        if controller._runtime is self:
            controller._runtime = None
            controller._registry = None
        return errors
