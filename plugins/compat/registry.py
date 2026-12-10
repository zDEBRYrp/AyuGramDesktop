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
        runtime.load(Path(entry["path"]), entry["settings"], expected_sha256=entry["sha256"])
        entry["enabled"] = True
        try:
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
        settings = runtime.set_setting(plugin_id, key, value)
        self.entries[plugin_id]["settings"] = settings
        self.save()
        return settings

    def restore(self, runtime):
        errors = {}
        for plugin_id, entry in self.entries.items():
            if not entry.get("enabled"):
                continue
            try:
                inspection = inspect_source(Path(entry["path"]))
                if inspection.sha256 != entry["sha256"]:
                    raise ValueError("Plugin file changed; review and register it again")
                runtime.load(Path(entry["path"]), entry.get("settings", {}), expected_sha256=entry["sha256"])
            except Exception as error:
                entry["enabled"] = False
                errors[plugin_id] = f"{type(error).__name__}: {error}"
        if errors:
            self.save()
        return errors
