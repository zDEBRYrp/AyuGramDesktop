"""Read exteraGram plugin metadata without importing plugin code."""

from __future__ import annotations

import ast
import dis
import hashlib
import io
import json
import importlib.util
import marshal
import tokenize
import types
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10000
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
FIELDS = frozenset({
    "id", "name", "description", "author", "version", "icon",
    "min_version", "requirements", "app_version", "sdk_version", "category",
})
# exteraGram's public plugin format uses dunder metadata names. Keep aliases for
# early desktop plugins that used undelimited names.
ALIASES = {f"__{name}__": name for name in FIELDS}
SUPPORTED_IMPORTS = ("com.exteragram.messenger.plugins",)

UNSUPPORTED_IMPORTS = {
	"android.app": "Android Activity and Fragment APIs have no Desktop host.",
	"android.content": "Context, Intent, preferences, and clipboard have partial Desktop shims; other content services are unavailable.",
	"android.os": "Handler and Looper have Desktop shims; other Android OS services are unavailable.",
	"android.view": "Android View support is partial; some widgets and listeners are bridged to Qt.",
	"android.widget": "Android widget support is partial; some widgets and listeners are bridged to Qt.",
	"androidx": "AndroidX APIs are unavailable in the Desktop runtime.",
	"com.exteragram.messenger.plugins.ui": "PluginSettingsActivity opens the native Desktop plugin settings panel; Android activity lifecycle and navigation APIs are unavailable.",
	"com.exteragram": "ExteraGram APIs outside the bridged plugins package are unavailable.",
	"dalvik.system": "The Android Dalvik runtime is unavailable on Desktop.",
	"de.robv.android.xposed": "Native Android Xposed hooks are unavailable on Desktop.",
	"org.telegram.ui.Adapters": "Android Telegram UI adapters are not bridged.",
}


@dataclass(frozen=True)
class Inspection:
    path: str
    sha256: str
    metadata: dict[str, Any]
    imports: list[str]
    warnings: list[str]
    main_file: str | None = None
    compatibility_warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def inspect_source(path: Path) -> Inspection:
    """Inspect a Python or Elyx plugin; never execute or import its code."""
    path = Path(path)
    if path.suffix.lower() in {".elyx", ".eaf"}:
        return inspect_elyx(path)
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
    references = set(imports)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        function = node.func
        function_name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", None)
        if function_name not in {"find_class", "java_class", "jclass"}:
            continue
        value = node.args[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            references.add(value.value)
    if "min_version" in metadata and "app_version" not in metadata:
        metadata["app_version"] = ">=" + str(metadata["min_version"])
    if not metadata.get("id"):
        warnings.append("Plugin ID is missing")
    if not metadata.get("name"):
        warnings.append("Plugin name is missing")
    return Inspection(
        path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
        metadata=metadata, imports=sorted(imports), warnings=warnings,
        compatibility_warnings=_plugin_compatibility_warnings(references, metadata),
    )


def _compatibility_warnings(references: set[str]) -> list[str]:
	warnings = set()
	for reference in references:
		for prefix, reason in UNSUPPORTED_IMPORTS.items():
			if reference != prefix and not reference.startswith(prefix + "."):
				continue
			if prefix == "com.exteragram" and any(
					reference == supported or reference.startswith(supported + ".")
					for supported in SUPPORTED_IMPORTS):
				break
			warnings.add(f"{reference}: {reason}")
			break
	return sorted(warnings)

def _plugin_compatibility_warnings(references: set[str], metadata: dict[str, Any]) -> list[str]:
	warnings = _compatibility_warnings(references)
	version_warning = sdk_version_warning(metadata)
	if version_warning:
		warnings.append(version_warning)
	app_warning = app_version_warning(metadata)
	if app_warning:
		warnings.append(app_warning)
	return sorted(warnings)


def sdk_version_warning(metadata: dict[str, Any]) -> str | None:
	requirement = metadata.get("sdk_version")
	if requirement in (None, ""):
		return None
	try:
		from pip._vendor.packaging.specifiers import SpecifierSet
		from pip._vendor.packaging.version import Version
		from base_plugin import __compat_sdk_version__
		constraint = SpecifierSet(requirement)
		version = Version(__compat_sdk_version__)
	except (ImportError, TypeError, ValueError) as error:
		return f"Invalid __sdk_version__ requirement {requirement!r}: {error}"
	if not constraint.contains(version, prereleases=True):
		return (f"Plugin requires exteraGram SDK {constraint}; AyuGram plugin bridge "
			f"supports SDK {version}")
	return None


def validate_sdk_version(metadata: dict[str, Any]) -> None:
	warning = sdk_version_warning(metadata)
	if warning:
		raise ValueError(warning)


def app_version_warning(metadata: dict[str, Any]) -> str | None:
	requirement = metadata.get("app_version")
	if requirement in (None, ""):
		return None
	try:
		from pip._vendor.packaging.specifiers import SpecifierSet
		SpecifierSet(requirement)
	except (ImportError, TypeError, ValueError) as error:
		return f"Invalid __app_version__ requirement {requirement!r}: {error}"
	return (f"Cannot verify __app_version__ requirement {requirement!r}: "
		"AyuGram Desktop has no exteraGram Android app-version identity")


def _safe_member(name: str) -> str:
	if not name or "\\" in name or "\0" in name:
		raise ValueError(f"Unsafe Elyx archive path: {name!r}")
	clean = name.rstrip("/")
	path = Path(clean)
	if (not clean or path.is_absolute() or path.drive
		or any(part in {"..", ""} or ":" in part for part in clean.split("/"))):
		raise ValueError(f"Unsafe Elyx archive path: {name!r}")
	return clean


def _parse_elyx_data(raw: bytes, name: str) -> dict:
	if len(raw) > 1024 * 1024:
		raise ValueError(f"Elyx metadata file is too large: {name}")
	text = raw.decode("utf-8-sig")
	try:
		value = json.loads(text)
		if isinstance(value, dict):
			return value
	except json.JSONDecodeError:
		pass
	try:
		import yaml
		value = yaml.safe_load(text)
		if isinstance(value, dict):
			return value
	except ImportError:
		pass
	except Exception as error:
		raise ValueError(f"Invalid Elyx metadata {name}: {error}") from error

	# Keep basic mapping/list metadata usable on the standard-library runtime
	# when PyYAML is absent. Nested YAML structures are intentionally rejected.
	result = {}
	current_list = None
	for line_number, line in enumerate(text.splitlines(), 1):
		stripped = line.strip()
		if not stripped or stripped.startswith("#") or stripped in {"---", "..."}:
			continue
		if stripped.startswith("- ") and current_list is not None:
			current_list.append(_yaml_scalar(stripped[2:].strip()))
			continue
		if line[:1].isspace():
			raise ValueError(f"Nested Elyx metadata needs PyYAML ({name}:{line_number})")
		if ":" not in stripped:
			raise ValueError(f"Invalid Elyx metadata mapping ({name}:{line_number})")
		key, raw_value = stripped.split(":", 1)
		key = key.strip().strip("'\"")
		if not key:
			raise ValueError(f"Empty Elyx metadata key ({name}:{line_number})")
		if not raw_value.strip():
			result[key] = []
			current_list = result[key]
		else:
			result[key] = _yaml_scalar(raw_value.strip())
			current_list = None
	return result


def _yaml_scalar(value: str):
	if value in {"null", "Null", "NULL", "~"}:
		return None
	if value.lower() in {"true", "false"}:
		return value.lower() == "true"
	try:
		return json.loads(value)
	except json.JSONDecodeError:
		if value.startswith("'") and value.endswith("'"):
			return value[1:-1].replace("''", "'")
		return value.split(" #", 1)[0].strip()


def _pyc_code(raw: bytes, filename: str):
	if len(raw) < 16 or raw[:4] != importlib.util.MAGIC_NUMBER:
		actual = raw[:4].hex() if len(raw) >= 4 else "truncated"
		expected = importlib.util.MAGIC_NUMBER.hex()
		raise ValueError(
			f"Elyx bytecode is incompatible with this Python runtime "
			f"({actual}; expected {expected}): {filename}")
	flags = int.from_bytes(raw[4:8], "little")
	if flags & ~0b11:
		raise ValueError(f"Invalid Elyx bytecode header flags: {filename}")
	try:
		code = marshal.loads(raw[16:])
	except (EOFError, ValueError, TypeError, RecursionError) as error:
		raise ValueError(f"Invalid Elyx bytecode: {filename}: {error}") from error
	if not isinstance(code, types.CodeType):
		raise ValueError(f"Elyx bytecode does not contain a module: {filename}")
	return code


def inspect_elyx(path: Path) -> Inspection:
	"""Read Elyx metadata and main-module imports without running plugin code."""
	path = Path(path)
	with path.open("rb") as archive_file:
		raw_archive = archive_file.read(MAX_ARCHIVE_BYTES + 1)
	if len(raw_archive) > MAX_ARCHIVE_BYTES:
		raise ValueError("Elyx archive exceeds 512 MiB")
	sha256 = hashlib.sha256(raw_archive).hexdigest()
	try:
		with ZipFile(io.BytesIO(raw_archive)) as archive:
			entries = archive.infolist()
			if not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
				raise ValueError("Elyx archive is empty or has too many entries")
			members = {}
			total_size = 0
			for entry in entries:
				member = _safe_member(entry.filename)
				if member in members:
					raise ValueError(f"Duplicate Elyx archive path: {member}")
				members[member] = entry
				total_size += entry.file_size
				if total_size > MAX_ARCHIVE_BYTES:
					raise ValueError("Elyx archive expands beyond 512 MiB")
			if not members:
				raise ValueError("Elyx archive is empty")

			def read_data(name):
				member = members.get(name)
				if member is None:
					return None
				return _parse_elyx_data(archive.read(member), name)

			refmap = {}
			for candidate in ("refmap.yaml", "refmap.yml", "refmap.json"):
				if candidate in members:
					refmap = read_data(candidate)
					break
			metadata_file = refmap.get("metainfo")
			metadata = read_data(_safe_member(metadata_file)) if isinstance(metadata_file, str) else None
			if metadata is None:
				for candidate in ("metainfo.yaml", "metainfo.yml", "metainfo.json"):
					if candidate in members:
						metadata = read_data(candidate)
						break
			metadata = metadata or {}
			main_file = refmap.get("main", "main.py")
			main_file = _safe_member(main_file) if isinstance(main_file, str) else "main.py"
			if main_file not in members or members[main_file].is_dir():
				compiled = main_file[:-3] + ".pyc" if main_file.endswith(".py") else ""
				if compiled and compiled in members and not members[compiled].is_dir():
					main_file = compiled
				else:
					raise ValueError(f"Elyx main file not found: {main_file}")
			if members[main_file].file_size > MAX_SOURCE_BYTES:
				raise ValueError("Elyx main module exceeds 64 MiB")
			main_source = archive.read(members[main_file])
	except BadZipFile as error:
		raise ValueError("Invalid Elyx ZIP archive") from error

	canonical = {}
	for key, value in metadata.items():
		name = key.strip("_")
		if name in FIELDS:
			canonical[name] = value
	if "min_version" in canonical and "app_version" not in canonical:
		canonical["app_version"] = ">=" + str(canonical["min_version"])
	imports = set()
	if main_file.endswith(".pyc"):
		code = _pyc_code(main_source, f"{path}!/{main_file}")
		pending = [code]
		while pending:
			current = pending.pop()
			for instruction in dis.get_instructions(current):
				if instruction.opname == "IMPORT_NAME":
					imports.add(str(instruction.argval))
			pending.extend(value for value in current.co_consts
				if isinstance(value, types.CodeType))
	else:
		try:
			tree = ast.parse(main_source.decode("utf-8-sig"), filename=f"{path}!/{main_file}")
		except (UnicodeError, SyntaxError) as error:
			raise ValueError(f"Invalid Elyx main module: {error}") from error
		for node in ast.walk(tree):
			if isinstance(node, ast.Import):
				imports.update(alias.name for alias in node.names)
			elif isinstance(node, ast.ImportFrom) and node.module:
				imports.add(node.module)
	warnings = []
	if not canonical.get("id"):
		warnings.append("Plugin ID is missing")
	if not canonical.get("name"):
		warnings.append("Plugin name is missing")
	return Inspection(
		path=str(path), sha256=sha256, metadata=canonical,
		imports=sorted(imports), warnings=warnings, main_file=main_file,
		compatibility_warnings=_plugin_compatibility_warnings(imports, canonical),
	)
