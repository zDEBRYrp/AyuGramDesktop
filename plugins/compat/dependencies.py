"""Install the pure-Python dependencies declared by exteraGram plugins."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path


MAX_REQUIREMENTS = 64
MAX_WHEELS = 256
MAX_WHEELHOUSE_BYTES = 100 * 1024 * 1024
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
INSTALL_TIMEOUT_SECONDS = 180
_BINARY_SUFFIXES = {".pyd", ".so", ".dll", ".dylib"}


def _split_requirement_string(value):
	parts = []
	current = []
	depth = 0
	quote = None
	escaped = False
	for character in value:
		if quote:
			current.append(character)
			if escaped:
				escaped = False
			elif character == "\\":
				escaped = True
			elif character == quote:
				quote = None
			continue
		if character in {"'", '"'}:
			quote = character
			current.append(character)
		elif character in "[(":
			depth += 1
			current.append(character)
		elif character in "])":
			depth = max(0, depth - 1)
			current.append(character)
		elif character == "," and depth == 0:
			part = "".join(current).strip()
			if part:
				if part[0] in "<>=!~" and parts:
					parts[-1] += "," + part
				else:
					parts.append(part)
			current = []
		else:
			current.append(character)
	part = "".join(current).strip()
	if part:
		if part[0] in "<>=!~" and parts:
			parts[-1] += "," + part
		else:
			parts.append(part)
	return parts


def normalize_requirements(value):
    if value is None or value == "":
        return []
    if isinstance(value, str):
        requirements = _split_requirement_string(value)
    elif isinstance(value, (list, tuple)):
        if any(not isinstance(part, str) for part in value):
            raise ValueError("Plugin requirements must be strings")
        requirements = [part.strip() for part in value if part.strip()]
    else:
        raise ValueError("Plugin requirements must be a list or comma-separated string")
    if len(requirements) > MAX_REQUIREMENTS:
        raise ValueError(f"A plugin may declare at most {MAX_REQUIREMENTS} requirements")

    try:
        from pip._vendor.packaging.requirements import Requirement
    except ImportError as error:
        raise RuntimeError("The configured Python 3.11 installation does not include pip") from error

    normalized = []
    for raw in requirements:
        if len(raw) > 256:
            raise ValueError("A plugin requirement is longer than 256 characters")
        try:
            requirement = Requirement(raw)
        except Exception as error:
            raise ValueError(f"Invalid plugin requirement {raw!r}: {error}") from error
        if requirement.url:
            raise ValueError("Direct URL and VCS dependencies are not supported; use a PyPI package name")
        normalized.append(str(requirement))
    return normalized


def _validate_wheel(wheel_path):
    try:
        from pip._vendor.packaging.utils import parse_wheel_filename
        _name, _version, _build, tags = parse_wheel_filename(wheel_path.name)
    except Exception as error:
        raise ValueError(f"Invalid dependency wheel {wheel_path.name}: {error}") from error
    if not tags or any(tag.abi != "none" or tag.platform != "any" for tag in tags):
        raise ValueError(f"Only universal pure-Python wheels are supported: {wheel_path.name}")
    with zipfile.ZipFile(wheel_path) as archive:
        total_size = 0
        wheel_metadata = []
        for info in archive.infolist():
            path = Path(info.filename)
            if "\\" in info.filename or path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unsafe path in dependency wheel {wheel_path.name}")
            total_size += info.file_size
            if total_size > MAX_WHEELHOUSE_BYTES:
                raise ValueError("A dependency wheel expands beyond the 100 MiB limit")
            if path.name == "WHEEL" and ".dist-info" in path.as_posix():
                wheel_metadata.append(archive.read(info).decode("utf-8", errors="replace"))
            if path.suffix.lower() in _BINARY_SUFFIXES:
                raise ValueError(f"Binary extension in pure-Python wheel {wheel_path.name}")
        if not wheel_metadata:
            raise ValueError(f"Missing WHEEL metadata in {wheel_path.name}")
        for text in wheel_metadata:
            tags_in_metadata = [line[5:].strip() for line in text.splitlines()
                if line.startswith("Tag: ")]
            if not tags_in_metadata or any(
                    not tag.endswith("-none-any") for tag in tags_in_metadata):
                raise ValueError(f"Non-universal tags in dependency wheel {wheel_path.name}")
    return total_size


def _run_pip(arguments, timeout=INSTALL_TIMEOUT_SECONDS):
    command = [sys.executable, "-m", "pip", *arguments]
    try:
        environment = os.environ.copy()
        environment["PIP_CONFIG_FILE"] = os.devnull
        environment.pop("PIP_EXTRA_INDEX_URL", None)
        environment["PIP_INDEX_URL"] = "https://pypi.org/simple"
        result = subprocess.run(command, text=True, capture_output=True,
            timeout=timeout, check=False, env=environment)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Dependency installation timed out") from error
    if result.returncode:
        output = (result.stderr or result.stdout).strip().splitlines()
        detail = "\n".join(output[-12:])
        raise RuntimeError("Could not install plugin dependencies:\n" + detail[-4000:])


def install_requirements(requirements, library_dir):
    """Resolve requirements together and atomically replace the shared libs tree."""
    requirements = sorted(set(normalize_requirements(requirements)), key=str.casefold)
    if not requirements:
        return
    library_dir = Path(library_dir).resolve()
    state_path = library_dir.parent / "dependency-state.json"
    fingerprint = hashlib.sha256(
        "\n".join(requirements).encode("utf-8")).hexdigest()
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    if state.get("fingerprint") == fingerprint and library_dir.is_dir():
        path = str(library_dir)
        if path not in sys.path:
            sys.path.insert(0, path)
        return

    library_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_root = Path(tempfile.mkdtemp(prefix=".plugin-deps-", dir=library_dir.parent))
    wheels_dir = temporary_root / "wheels"
    staged_libs = temporary_root / "libs"
    wheels_dir.mkdir()
    staged_libs.mkdir()
    requirements_file = temporary_root / "requirements.txt"
    requirements_file.write_text("\n".join(requirements) + "\n", encoding="utf-8")
    backup_dir = library_dir.parent / (".libs-previous-" + uuid.uuid4().hex)
    moved_old = False
    installed_new = False
    temporary_state = state_path.with_name(state_path.name + ".tmp")
    try:
        _run_pip([
            "download", "--disable-pip-version-check", "--only-binary=:all:",
            "--platform", "any", "--python-version", "3.11",
            "--implementation", "py", "--abi", "none",
            "--timeout", "15", "--retries", "1",
            "--dest", str(wheels_dir), "--requirement", str(requirements_file),
        ])
        wheels = sorted(wheels_dir.glob("*.whl"))
        if not wheels:
            raise RuntimeError("PyPI returned no compatible pure-Python wheels")
        if len(wheels) > MAX_WHEELS:
            raise RuntimeError(f"Dependency resolution produced more than {MAX_WHEELS} wheels")
        wheelhouse_size = sum(path.stat().st_size for path in wheels)
        if wheelhouse_size > MAX_WHEELHOUSE_BYTES:
            raise RuntimeError("Plugin dependencies exceed the 100 MiB download limit")
        expanded_size = 0
        for wheel in wheels:
            expanded_size += _validate_wheel(wheel)
            if expanded_size > MAX_EXPANDED_BYTES:
                raise RuntimeError("Plugin dependencies expand beyond the 256 MiB limit")
        _run_pip([
            "install", "--disable-pip-version-check", "--no-index", "--no-deps",
            "--no-compile", "--target", str(staged_libs),
            *(str(path) for path in wheels),
        ])
        for path in staged_libs.rglob("*"):
            if path.is_file() and path.suffix.lower() in _BINARY_SUFFIXES:
                raise RuntimeError(f"Unsupported native extension in {path.name}")

        temporary_state.write_text(json.dumps({
            "fingerprint": fingerprint,
            "requirements": requirements,
            "wheels": [path.name for path in wheels],
        }, indent=2) + "\n", encoding="utf-8")
        if library_dir.exists():
            os.replace(library_dir, backup_dir)
            moved_old = True
        os.replace(staged_libs, library_dir)
        installed_new = True
        os.replace(temporary_state, state_path)
        if moved_old:
            shutil.rmtree(backup_dir, ignore_errors=True)
        path = str(library_dir)
        if path not in sys.path:
            sys.path.insert(0, path)
    except Exception:
        if installed_new:
            shutil.rmtree(library_dir, ignore_errors=True)
        if moved_old and backup_dir.exists():
            os.replace(backup_dir, library_dir)
        raise
    finally:
        shutil.rmtree(temporary_root, ignore_errors=True)
        try:
            temporary_state.unlink()
        except FileNotFoundError:
            pass
