"""Persistent plugin registry with explicit enablement tied to file content."""

import json
import os
import tempfile
from pathlib import Path

from metadata import inspect_source


class PluginRegistry:
    def __init__(self, path):
        self.path = Path(path)
        self.entries = {}
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("plugins"), dict):
                raise ValueError("Invalid plugin registry")
            self.entries = data["plugins"]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps({"version": 1, "plugins": self.entries}, ensure_ascii=False, indent=2)
        descriptor, name = tempfile.mkstemp(prefix=".plugins-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
                output.write(content + "\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def refresh_compatibility_warnings(self):
        changed = False
        for plugin_id, entry in self.entries.items():
            if "compatibility_warnings" in entry:
                continue
            try:
                inspection = inspect_source(Path(entry["path"]))
                if inspection.sha256 != entry.get("sha256"):
                    warnings = ["File changed since registration; compatibility scan skipped."]
                else:
                    warnings = inspection.compatibility_warnings
            except (OSError, ValueError, UnicodeError, SyntaxError) as error:
                warnings = [f"Static compatibility scan failed: {error}"]
            entry["compatibility_warnings"] = warnings
            changed = True
        if changed:
            self.save()

    def register(self, path):
        path = Path(path).resolve(strict=True)
        inspection = inspect_source(path)
        plugin_id, name = inspection.metadata.get("id"), inspection.metadata.get("name")
        if not isinstance(plugin_id, str) or not plugin_id or not isinstance(name, str) or not name:
            raise ValueError("Plugin needs literal __id__ and __name__")
        previous = self.entries.get(plugin_id)
        if previous and Path(previous["path"]) != path:
            raise ValueError(f"Plugin ID {plugin_id!r} belongs to another file")
        changed = not previous or previous.get("sha256") != inspection.sha256
        self.entries[plugin_id] = {
            "path": str(path), "sha256": inspection.sha256,
            "enabled": False if changed else previous.get("enabled", False),
            "settings": {} if not previous else previous.get("settings", {}),
            "metadata": inspection.metadata,
            "compatibility_warnings": inspection.compatibility_warnings,
        }
        self.save()
        return {"inspection": inspection.as_dict(), "changed": changed}

    def enable(self, plugin_id, runtime):
        entry = self.entries[plugin_id]
        inspection = inspect_source(Path(entry["path"]))
        if inspection.sha256 != entry["sha256"]:
            entry["enabled"] = False
            self.save()
            raise ValueError("Plugin file changed; review and register it again")
        requirements = self._requirements_for(
            {plugin_id for plugin_id, item in self.entries.items() if item.get("enabled")}
            | {plugin_id})
        runtime.load(Path(entry["path"]), entry["settings"],
            expected_sha256=entry["sha256"], dependency_requirements=requirements)
        entry["enabled"] = True
        try:
            self.sync_runtime_settings(runtime)
            self.save()
        except Exception:
            entry["enabled"] = False
            runtime.unload(plugin_id)
            raise

    def disable(self, plugin_id, runtime):
        entry = self.entries[plugin_id]
        entry["enabled"] = False
        self.save()
        if runtime.is_loaded(plugin_id):
            runtime.unload(plugin_id)

    def set_setting(self, plugin_id, key, value, runtime):
        entry = self.entries[plugin_id]
        temporary = not runtime.is_loaded(plugin_id)
        if temporary:
            self._load_entry(plugin_id, entry, runtime, notify_start=False)
        try:
            settings = runtime.set_setting(plugin_id, key, value)
            entry["settings"] = settings
            self.sync_runtime_settings(runtime)
            self.save()
            return settings
        finally:
            if temporary and runtime.is_loaded(plugin_id):
                runtime.unload(plugin_id)

    def settings(self, plugin_id, runtime):
        entry = self.entries[plugin_id]
        temporary = not runtime.is_loaded(plugin_id)
        if temporary:
            self._load_entry(plugin_id, entry, runtime, notify_start=False)
        try:
            return runtime.settings(plugin_id)
        finally:
            if temporary and runtime.is_loaded(plugin_id):
                runtime.unload(plugin_id)

    def _requirements_for(self, plugin_ids):
        from dependencies import normalize_requirements
        values = []
        for plugin_id in plugin_ids:
            entry = self.entries.get(plugin_id, {})
            metadata = entry.get("metadata", {})
            requirement = metadata.get("requirements")
            if requirement is None:
                continue
            if isinstance(requirement, str):
                values.append(requirement)
            elif isinstance(requirement, (list, tuple)):
                values.extend(requirement)
            else:
                raise ValueError(f"Invalid requirements metadata for plugin {plugin_id!r}")
        return normalize_requirements(values)

    def _load_entry(self, plugin_id, entry, runtime, notify_start=False):
        inspection = inspect_source(Path(entry["path"]))
        if inspection.sha256 != entry["sha256"]:
            raise ValueError("Plugin file changed; review and register it again")
        enabled = {key for key, value in self.entries.items() if value.get("enabled")}
        enabled.add(plugin_id)
        runtime.load(Path(entry["path"]), entry.get("settings", {}),
            expected_sha256=entry["sha256"], notify_start=notify_start,
            dependency_requirements=self._requirements_for(enabled))

    def sync_runtime_settings(self, runtime):
        """Persist changes made through the SDK's plugin_settings facade."""
        changed = False
        for plugin_id, (plugin, _module_name) in runtime._plugins.items():
            entry = self.entries.get(plugin_id)
            if entry is not None:
                settings = plugin.export_settings()
                if entry.get("settings") != settings:
                    entry["settings"] = settings
                    changed = True
        if changed:
            self.save()

    def restore(self, runtime):
        errors = {}
        enabled_ids = {plugin_id for plugin_id, entry in self.entries.items()
            if entry.get("enabled")}
        try:
            requirements = self._requirements_for(enabled_ids)
            runtime.ensure_dependencies(requirements)
        except Exception as error:
            return {plugin_id: f"{type(error).__name__}: {error}"
                for plugin_id in enabled_ids}
        for plugin_id, entry in self.entries.items():
            if not entry.get("enabled"):
                continue
            try:
                inspection = inspect_source(Path(entry["path"]))
                if inspection.sha256 != entry["sha256"]:
                    raise ValueError("Plugin file changed; review and register it again")
                runtime.load(Path(entry["path"]), entry.get("settings", {}),
                    expected_sha256=entry["sha256"], dependency_requirements=requirements)
            except Exception as error:
                entry["enabled"] = False
                errors[plugin_id] = f"{type(error).__name__}: {error}"
        if errors:
            self.save()
        return errors
