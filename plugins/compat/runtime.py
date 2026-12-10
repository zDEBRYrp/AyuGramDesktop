"""Plugin lifecycle and outgoing-text hooks for the desktop bridge."""

from __future__ import annotations

import logging
import sys
import types
import uuid
from dataclasses import dataclass
from pathlib import Path
from contextlib import contextmanager

from base_plugin import BasePlugin, HookResult, HookStrategy
from metadata import inspect_source
from ui.settings import EditText, Input


@contextmanager
def _plugin_scope(plugin):
    # SDK plugins sometimes use plugin_settings directly instead of BasePlugin
    # helpers. Bind those calls to the plugin currently being invoked.
    from plugin_settings import bind_plugin
    with bind_plugin(plugin):
        yield


@dataclass
class MessageParams:
    message: str


class PluginRuntime:
    def __init__(self):
        self._plugins = {}
        self._managed_import_paths = set()

    def load(self, path: Path, settings=None, expected_sha256=None):
        inspection = inspect_source(path)
        if expected_sha256 is not None and inspection.sha256 != expected_sha256:
            raise ValueError("Plugin file changed; review and register it again")
        plugin_id = inspection.metadata.get("id")
        name = inspection.metadata.get("name")
        if not isinstance(plugin_id, str) or not plugin_id or not isinstance(name, str) or not name:
            raise ValueError("Plugin needs literal __id__ and __name__")
        if plugin_id in self._plugins:
            raise ValueError(f"Plugin {plugin_id!r} is already loaded")
        module_name = "_ayugram_plugin_" + uuid.uuid4().hex
        module = types.ModuleType(module_name)
        module.__file__ = str(path)
        sys.modules[module_name] = module
        plugin_directory = str(path.resolve().parent)
        if plugin_directory not in sys.path:
            sys.path.insert(0, plugin_directory)
            self._managed_import_paths.add(plugin_directory)
        try:
            with open(path, "rb") as source_file:
                source = source_file.read()
            # Fail if the inspected file changed before execution.
            import hashlib
            if hashlib.sha256(source).hexdigest() != inspection.sha256:
                raise ValueError("Plugin changed during loading")
            exec(compile(source, str(path), "exec"), module.__dict__)
            classes = [obj for obj in module.__dict__.values()
                       if isinstance(obj, type) and obj is not BasePlugin
                       and issubclass(obj, BasePlugin) and obj.__module__ == module.__name__]
            if len(classes) != 1:
                raise ValueError("Plugin must define exactly one BasePlugin subclass")
            plugin = classes[0]()
            plugin.id = plugin_id
            plugin.name = name
            plugin.version = str(inspection.metadata.get("version", ""))
            plugin.logger = logging.getLogger("ayugram.plugin." + plugin_id)
            if settings is not None:
                plugin.import_settings(settings)
            with _plugin_scope(plugin):
                plugin.on_plugin_load()
            self._plugins[plugin_id] = (plugin, module_name)
            return inspection
        except BaseException:
            sys.modules.pop(module_name, None)
            self._prune_import_path(plugin_directory)
            raise

    def unload(self, plugin_id):
        plugin, module_name = self._plugins.pop(plugin_id)
        module = sys.modules.get(module_name)
        plugin_directory = (str(Path(module.__file__).resolve().parent)
                            if module and getattr(module, "__file__", None) else None)
        try:
            with _plugin_scope(plugin):
                plugin.on_plugin_unload()
        finally:
            sys.modules.pop(module_name, None)
            if plugin_directory:
                self._prune_import_path(plugin_directory)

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

    def settings(self, plugin_id):
        from ui.settings import describe
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            result = []
            for row in plugin.create_settings():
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

    def send_message(self, account: int, text: str):
        if not isinstance(text, str):
            raise TypeError("Outgoing message must be text")
        params = MessageParams(text)
        hooks = sorted(
            (entry[0] for entry in self._plugins.values()
             if entry[0]._send_hook_priority is not None),
            key=lambda plugin: plugin._send_hook_priority,
            reverse=True,
        )
        for plugin in hooks:
            # Give each callback its own value: DEFAULT must not mutate the message.
            proposed = MessageParams(params.message)
            with _plugin_scope(plugin):
                result = plugin.on_send_message_hook(account, proposed)
            if not isinstance(result, HookResult) or not isinstance(result.strategy, HookStrategy):
                raise TypeError(f"Plugin {plugin.id!r} returned an invalid hook result")
            if result.strategy is HookStrategy.CANCEL:
                return {"cancelled": True, "message": params.message}
            if result.strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL):
                if not isinstance(getattr(result.params, "message", None), str):
                    raise TypeError(f"Plugin {plugin.id!r} returned invalid message parameters")
                params = MessageParams(result.params.message)
                if result.strategy is HookStrategy.MODIFY_FINAL:
                    break
        return {"cancelled": False, "message": params.message}

    def close(self):
        errors = []
        for plugin_id in list(self._plugins):
            try:
                self.unload(plugin_id)
            except Exception as error:
                errors.append((plugin_id, error))
        return errors
