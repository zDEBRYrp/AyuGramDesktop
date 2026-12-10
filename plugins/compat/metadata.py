"""Read exteraGram plugin metadata without importing plugin code."""

from __future__ import annotations

import ast
import hashlib
import io
import tokenize
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

MAX_SOURCE_BYTES = 64 * 1024 * 1024
FIELDS = frozenset({
    "id", "name", "description", "author", "version", "icon",
    "min_version", "requirements", "app_version", "sdk_version", "category",
})
# exteraGram's public plugin format uses dunder metadata names. Keep aliases for
# early desktop plugins that used undelimited names.
ALIASES = {f"__{name}__": name for name in FIELDS}


@dataclass(frozen=True)
class Inspection:
    path: str
    sha256: str
    metadata: dict[str, Any]
    imports: list[str]
    warnings: list[str]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def inspect_source(path: Path) -> Inspection:
    """Inspect a single Python plugin; never execute or import the plugin."""
    path = Path(path)
    if path.suffix.lower() not in {".plugin", ".py"}:
        raise ValueError(f"Unsupported plugin format: {path.suffix}")
    with path.open("rb") as source_file:
        raw = source_file.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("Plugin source exceeds 64 MiB")
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    tree = ast.parse(raw.decode(encoding), filename=str(path))
    metadata: dict[str, Any] = {}
    imports: set[str] = set()
    warnings: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name) or not target.id.startswith("__") or not target.id.endswith("__"):
                    continue
                name = ALIASES.get(target.id, target.id[2:-2])
                if name not in FIELDS or node.value is None:
                    continue
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    warnings.append(f"Metadata {target.id} is not a literal")
                    continue
                if isinstance(value, (str, int, float, bool, list, tuple)) or value is None:
                    metadata[name] = value
                else:
                    warnings.append(f"Metadata {target.id} has an unsupported value")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    if "min_version" in metadata and "app_version" not in metadata:
        metadata["app_version"] = ">=" + str(metadata["min_version"])
    if not metadata.get("id"):
        warnings.append("Plugin ID is missing")
    if not metadata.get("name"):
        warnings.append("Plugin name is missing")
    return Inspection(
        path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
        metadata=metadata, imports=sorted(imports), warnings=warnings,
    )
