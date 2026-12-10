"""Desktop implementations of the portable exteraGram plugin interfaces."""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional, List

__version__ = "1.4.6.5-desktop.1"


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


class BasePlugin:
    def __init__(self):
        self.id = ""
        self.name = ""
        self.version = ""
        self.logger = logging.getLogger("ayugram.plugin")
        self._settings = {}
        self._send_hook_priority = None

    def on_plugin_load(self):
        pass

    def on_plugin_unload(self):
        pass

    def create_settings(self):
        return []

    def on_app_event(self, event_type):
        pass

    def on_send_message_hook(self, account, params):
        return HookResult()

    def add_on_send_message_hook(self, priority=0):
        self._send_hook_priority = int(priority)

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
    # Fail clearly if a plugin attempts to install one rather than silently
    # claiming that the hook is active.
    def _unsupported_android_hook(self, *args, **kwargs):
        raise NotImplementedError(
            "This plugin uses an Android/Xposed hook that AyuGram Desktop cannot run"
        )

    add_hook = _unsupported_android_hook
    remove_hook = _unsupported_android_hook
    add_file_hook = _unsupported_android_hook
    remove_file_hook = _unsupported_android_hook
    add_intent_hook = _unsupported_android_hook
    remove_intent_hook = _unsupported_android_hook
    hook_method = _unsupported_android_hook
    hook_all_methods = _unsupported_android_hook
    hook_all_constructors = _unsupported_android_hook
    hook_call_site = _unsupported_android_hook
    hook_field_read = _unsupported_android_hook
    hook_field_write = _unsupported_android_hook
    hook_string_constant = _unsupported_android_hook
    hook_return_value = _unsupported_android_hook
