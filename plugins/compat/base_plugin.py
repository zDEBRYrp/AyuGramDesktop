"""Desktop implementations of the portable exteraGram plugin interfaces."""

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional, List

__version__ = "1.4.6.5-desktop.1"
__compat_sdk_version__ = "1.4.6.5"


@dataclass
class PluginMetadata:
	id: str
	name: str
	description: str = ""
	author: str = ""
	version: str = ""
	icon: Optional[str] = None
	min_version: str = ""
	requirements: Optional[List[str]] = None


class HookStrategy(Enum):
    DEFAULT = "default"
    CANCEL = "cancel"
    MODIFY = "modify"
    MODIFY_FINAL = "modify_final"


@dataclass
class HookResult:
    strategy: HookStrategy = HookStrategy.DEFAULT
    request: Any = None
    response: Any = None
    update: Any = None
    updates: Any = None
    error: Any = None
    params: Any = None


class AppEvent(Enum):
    START = "start"
    STOP = "stop"
    PAUSE = "pause"
    RESUME = "resume"


class IntentHookType(Enum):
	BEFORE = 0
	AFTER = 1


class XposedHook(ABC):
	"""Marker type matching exteraGram's Android method-hook API."""


class MethodHook(XposedHook):
	def before_hooked_method(self, param):
		pass

	def after_hooked_method(self, param):
		pass


class MethodReplacement(XposedHook, ABC):
	@abstractmethod
	def replace_hooked_method(self, param):
		pass


class BaseHook(MethodHook):
	def __init__(self, plugin=None, *, before=None, after=None,
			before_filters=None, after_filters=None):
		self.plugin = plugin
		self.before = before
		self.after = after
		self.before_filters = before_filters
		self.after_filters = after_filters

	def before_hooked_method(self, param):
		if self.before:
			self.before(param)

	def after_hooked_method(self, param):
		if self.after:
			self.after(param)


@dataclass
class HookFilterData:
	filter_type: str
	arg_index: Optional[int] = None
	or_filters: Any = None
	mvel_expression: Optional[str] = None
	instance_of: Any = None
	object: Any = None


class HookFilter(Enum):
	RESULT_IS_NULL = "result_is_null"
	RESULT_IS_TRUE = "result_is_true"
	RESULT_IS_FALSE = "result_is_false"
	RESULT_NOT_NULL = "result_not_null"

	@property
	def filter_data(self):
		return HookFilterData(self.value)

	@staticmethod
	def ResultIsInstanceOf(clazz): return HookFilterData("result_is_instance_of", instance_of=clazz)
	@staticmethod
	def ResultEqual(value): return HookFilterData("result_equal", object=value)
	@staticmethod
	def ResultNotEqual(value): return HookFilterData("result_not_equal", object=value)
	@staticmethod
	def ArgumentIsNull(index): return HookFilterData("argument_is_null", arg_index=index)
	@staticmethod
	def ArgumentIsTrue(index): return HookFilterData("argument_is_true", arg_index=index)
	@staticmethod
	def ArgumentIsFalse(index): return HookFilterData("argument_is_false", arg_index=index)
	@staticmethod
	def ArgumentNotNull(index): return HookFilterData("argument_not_null", arg_index=index)
	@staticmethod
	def ArgumentIsInstanceOf(index, clazz): return HookFilterData("argument_is_instance_of", arg_index=index, instance_of=clazz)
	@staticmethod
	def ArgumentEqual(index, value): return HookFilterData("argument_equal", arg_index=index, object=value)
	@staticmethod
	def ArgumentNotEqual(index, value): return HookFilterData("argument_not_equal", arg_index=index, object=value)
	@staticmethod
	def Condition(condition, object=None): return HookFilterData("condition", mvel_expression=condition, object=object)
	@staticmethod
	def Or(*filters): return HookFilterData("or", or_filters=list(filters)) if filters else None


def hook_filters(*filters):
	def decorate(function):
		selected = filters[0] if len(filters) == 1 and isinstance(filters[0], list) else filters
		function.__hook_filters__ = [
			item if isinstance(item, HookFilterData) else item.filter_data
			for item in selected
		]
		return function
	return decorate


class MenuItemType(Enum):
	MESSAGE_CONTEXT_MENU = "message_context_menu"
	DRAWER_MENU = "drawer_menu"
	MAIN_MENU = "main_menu"
	CHAT_ACTION_MENU = "chat_action_menu"
	PROFILE_ACTION_MENU = "profile_action_menu"


@dataclass
class MenuItemData:
	menu_type: MenuItemType
	text: str
	on_click: Any
	item_id: Optional[str] = None
	icon: Optional[str] = None
	subtext: Optional[str] = None
	condition: Optional[str] = None
	priority: int = 0
	on_long_click: Any = None


class BasePlugin:
    def __init__(self):
        self.id = ""
        self.name = ""
        self.version = ""
        self.description = ""
        self.author = ""
        self.icon = None
        self.logger = logging.getLogger("ayugram.plugin")
        self._settings = {}
        self._send_hook_priority = None
        self._event_hooks = {}
        self._registered_menu_items = {}
        self._menu_items = self._registered_menu_items
        self._method_hook_handles = []
        self._partial_hook_handles = []
        self._intent_hook_handles = []
        self._lifecycle = None

    def on_plugin_load(self):
        pass

    def on_plugin_unload(self):
        pass

    @property
    def stop_event(self):
        """Event set when this plugin is unloaded, matching exteraGram 1.4.6+."""
        return self._lifecycle.stop_event if self._lifecycle is not None else None

    def register_cleanup(self, cleanup):
        """Register a callback that runs once when the plugin is unloaded."""
        if self._lifecycle is None:
            raise RuntimeError("Plugin lifecycle is not initialized")
        return self._lifecycle.register_cleanup(cleanup)

    def create_settings(self):
        return []

    def on_app_event(self, event_type):
        pass

    def on_send_message_hook(self, account, params):
        return HookResult()

    def pre_request_hook(self, request_name, account, request):
        return HookResult()

    def post_request_hook(self, request_name, account, response, error):
        return HookResult()

    def on_update_hook(self, update_name, account, update):
        return HookResult()

    def on_updates_hook(self, container_name, account, updates):
        return HookResult()

    def add_hook(self, name, match_substring=False, priority=0):
        if not isinstance(name, str) or not name:
            raise ValueError("Hook name must be a non-empty string")
        if type(match_substring) is not bool:
            raise TypeError("match_substring must be a bool")
        if type(priority) is not int:
            raise TypeError("Hook priority must be an int")
        self._event_hooks[name] = (match_substring, priority)

    def remove_hook(self, name):
        self._event_hooks.pop(name, None)
        if name == "send_message":
            self._send_hook_priority = None

    def add_on_send_message_hook(self, priority=0):
        self.add_hook("send_message", priority=priority)
        self._send_hook_priority = priority

    def add_menu_item(self, menu_item_data):
        if not isinstance(menu_item_data, MenuItemData):
            raise TypeError("menu_item_data must be a MenuItemData")
        if not isinstance(menu_item_data.menu_type, MenuItemType):
            raise TypeError("menu_type must be a MenuItemType")
        if not isinstance(menu_item_data.text, str) or not menu_item_data.text:
            raise ValueError("Menu item text must be a non-empty string")
        if not callable(menu_item_data.on_click):
            raise TypeError("Menu item on_click must be callable")
        if menu_item_data.on_long_click is not None and not callable(menu_item_data.on_long_click):
            raise TypeError("Menu item on_long_click must be callable")
        if type(menu_item_data.priority) is not int:
            raise TypeError("Menu item priority must be an int")
        item_id = menu_item_data.item_id or uuid.uuid4().hex
        if not isinstance(item_id, str) or not item_id:
            raise ValueError("Menu item ID must be a non-empty string")
        registered = MenuItemData(
            menu_type=menu_item_data.menu_type,
            text=menu_item_data.text,
            on_click=menu_item_data.on_click,
            item_id=item_id,
            icon=menu_item_data.icon,
            subtext=menu_item_data.subtext,
            condition=menu_item_data.condition,
            priority=menu_item_data.priority,
            on_long_click=menu_item_data.on_long_click,
        )
        self._registered_menu_items[item_id] = registered
        return item_id

    def remove_menu_item(self, item_id):
        if not isinstance(item_id, str) or not item_id:
            return False
        return self._registered_menu_items.pop(item_id, None) is not None

    def get_setting(self, key, default=None):
        return self._settings.get(key, default)

    def set_setting(self, key, value, reload_settings=False):
        self._settings[key] = value

    def export_settings(self):
        return dict(self._settings)

    def import_settings(self, settings, reload_settings=True):
        if not isinstance(settings, dict):
            raise TypeError("Plugin settings must be a dictionary")
        self._settings = dict(settings)

    def log(self, message):
        self.logger.info("%s", message)

    # Android method/bytecode hooks do not have a Windows desktop equivalent.
    # Native app methods are not exposed as reflection targets. Python-backed
    # desktop shim methods can still use the Xposed-compatible dispatcher.
    def _unsupported_android_hook(self, *args, **kwargs):
        raise NotImplementedError(
            "This plugin uses an Android/Xposed hook that AyuGram Desktop cannot run"
        )

    def add_file_hook(self, file_info):
        from file_utils import FilesController
        return FilesController.register(file_info)

    def remove_file_hook(self, ext, secret):
        from file_utils import FilesController
        if not isinstance(secret, str) or not secret:
            raise TypeError("secret must be a non-empty string")
        FilesController.unregister(ext, secret)
        return True

    def add_intent_hook(self, hook_type, handler_info):
        from intents import IntentsManager
        if not isinstance(hook_type, IntentHookType):
            raise TypeError("hook_type must be an IntentHookType")
        if hook_type is IntentHookType.BEFORE:
            handle = IntentsManager.new_global_before_handler(handler_info)
        else:
            handle = IntentsManager.new_global_after_handler(handler_info)
        self._intent_hook_handles.append(handle)
        return handle

    def remove_intent_hook(self, handle):
        from intents import IntentsManager
        if not isinstance(handle, IntentsManager.HandlerHandle):
            raise TypeError("handle must be an IntentsManager.HandlerHandle")
        handle.unhandle()
        if handle in self._intent_hook_handles:
            self._intent_hook_handles.remove(handle)
        return True
    def hook_method(self, method_or_constructor, xposed_hook=None, priority=None, *,
            before=None, after=None, before_filters=None, after_filters=None):
        from xposed import hook_method
        return hook_method(self, method_or_constructor, xposed_hook, priority,
            before=before, after=after, before_filters=before_filters,
            after_filters=after_filters)

    def hook_all_methods(self, hook_class, method_name, xposed_hook=None,
            priority=None, *, before=None, after=None, before_filters=None,
            after_filters=None):
        from xposed import hook_all_methods
        return hook_all_methods(self, hook_class, method_name, xposed_hook,
            priority, before=before, after=after, before_filters=before_filters,
            after_filters=after_filters)

    def hook_all_constructors(self, hook_class, xposed_hook=None, priority=None,
            *, before=None, after=None, before_filters=None, after_filters=None):
        from xposed import hook_all_constructors
        return hook_all_constructors(self, hook_class, xposed_hook, priority,
            before=before, after=after, before_filters=before_filters,
            after_filters=after_filters)

    def unhook_method(self, handle):
        from xposed import unhook_method
        return unhook_method(self, handle)

    def hook_return_value(self, in_method, callback, occurrence=-1, priority=0):
        from xposed import hook_return_value
        return hook_return_value(self, in_method, callback, occurrence, priority)

    def hook_call_site(self, in_method, callee, callback, occurrence=-1, priority=0):
        from xposed import hook_call_site
        return hook_call_site(self, in_method, callee, callback, occurrence, priority)

    def hook_field_read(self, in_method, field, callback, occurrence=-1, priority=0):
        from xposed import hook_field_read
        return hook_field_read(self, in_method, field, callback, occurrence, priority)

    def hook_field_write(self, in_method, field, callback, occurrence=-1, priority=0):
        from xposed import hook_field_write
        return hook_field_write(self, in_method, field, callback, occurrence, priority)

    def hook_string_constant(self, in_method, text, callback, occurrence=-1, priority=0):
        from xposed import hook_string_constant
        return hook_string_constant(self, in_method, text, callback, occurrence, priority)

    def unhook_partial(self, handle):
        from xposed import unhook_partial
        return unhook_partial(self, handle)

    def unhook_all(self):
        from xposed import unhook_all
        removed = unhook_all(self)
        for handle in tuple(self._intent_hook_handles):
            try:
                handle.unhandle()
            except Exception:
                self.logger.exception("Failed to remove intent hook")
        self._intent_hook_handles.clear()
        return removed

    @property
    def hooking_available(self):
        # This is intentionally false: only methods on Python desktop shims
        # can be hooked; Android app/JVM methods are not present on Desktop.
        return False


    def client(self, account=None):
        """Return the SDK's account-bound client helper facade."""
        from client_utils import get_client
        return get_client(account)
