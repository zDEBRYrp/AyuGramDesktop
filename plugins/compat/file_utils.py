"""Filesystem helpers compatible with exteraGram's portable file API."""

import logging
import os
from pathlib import Path

_logger = logging.getLogger("ayugram.plugin")
_data_root = Path(os.environ.get("AYUGRAM_PLUGIN_DATA_DIR",
	Path.home() / ".ayugram" / "plugins"))


def configure(data_root):
	"""Set AyuGram's persistent plugin-data root (host initialization only)."""
	global _data_root
	_data_root = Path(data_root).expanduser().resolve()


def get_plugins_dir():
	return str(_data_root / "plugins")


def get_cache_dir():
	return str(_data_root / "cache")


def get_files_dir():
	return str(_data_root / "files")


def get_images_dir():
	return str(_data_root / "images")


def get_videos_dir():
	return str(_data_root / "videos")


def get_audios_dir():
	return str(_data_root / "audio")


def get_documents_dir():
	return str(_data_root / "documents")


def ensure_dir_exists(path):
	try:
		Path(path).expanduser().mkdir(parents=True, exist_ok=True)
		return True
	except (OSError, TypeError, ValueError) as error:
		_logger.exception("Could not create directory %r: %s", path, error)
		return False


def list_dir(path, recursive=False, include_files=True, include_dirs=False,
		extensions=None):
	root = Path(path).expanduser()
	if type(recursive) is not bool or type(include_files) is not bool \
			or type(include_dirs) is not bool:
		raise TypeError("Directory options must be booleans")
	allowed = None if extensions is None else {
		("." + item if not item.startswith(".") else item).casefold()
		for item in extensions}
	try:
		iterator = root.rglob("*") if recursive else root.iterdir()
		result = []
		for item in iterator:
			is_directory = item.is_dir()
			if is_directory and not include_dirs or not is_directory and not include_files:
				continue
			if allowed is not None and (is_directory or item.suffix.casefold() not in allowed):
				continue
			result.append(str(item))
		return sorted(result, key=str.casefold)
	except OSError as error:
		_logger.exception("Could not list directory %s: %s", root, error)
		return []


def write_file(path, content):
	if not isinstance(content, str):
		raise TypeError("File content must be text")
	try:
		target = Path(path).expanduser()
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_text(content, encoding="utf-8")
		return True
	except (OSError, TypeError, ValueError) as error:
		_logger.exception("Could not write file %r: %s", path, error)
		return False


def read_file(path):
	try:
		return Path(path).expanduser().read_text(encoding="utf-8")
	except (OSError, UnicodeError, TypeError, ValueError) as error:
		_logger.exception("Could not read file %r: %s", path, error)
		return None


def write_file_bytes(path, content):
	if not isinstance(content, bytes):
		raise TypeError("File content must be bytes")
	try:
		target = Path(path).expanduser()
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_bytes(content)
		return True
	except (OSError, TypeError, ValueError) as error:
		_logger.exception("Could not write binary file %r: %s", path, error)
		return False


def read_file_bytes(path):
	try:
		return Path(path).expanduser().read_bytes()
	except (OSError, TypeError, ValueError) as error:
		_logger.exception("Could not read binary file %r: %s", path, error)
		return None


def delete_file(path):
	try:
		Path(path).expanduser().unlink()
		return True
	except FileNotFoundError:
		return False
	except (OSError, TypeError, ValueError) as error:
		_logger.exception("Could not delete file %r: %s", path, error)
		return False


class FilesController:
	"""Import-compatible shape for Android file-open hooks.

	Desktop's file-opening UI has no exteraGram-style extension dispatcher yet.
	"""
	SUPPORT_ICONS = False

	class Place:
		UNKNOWN = "unknown"
		ChatActivity = "chat_activity"
		FilteredSearchView = "filtered_search_view"
		SharedMediaLayout = "shared_media_layout"
		SearchDownloadsContainer = "search_downloads_container"
		ChannelAdminLogActivity = "channel_admin_log_activity"

	class FileInfo:
		def __init__(self, ext, on_click, whitelist_places=None,
				blacklist_places=None, get_icon=None):
			self.ext = ext
			self.on_click = on_click
			self.whitelist_places = list(whitelist_places or [])
			self.blacklist_places = list(blacklist_places or [])
			self.get_icon = get_icon

	class OnClickArgs:
		pass

	class ExtensionAlreadyRegistered(Exception):
		pass

	class ExtensionNotRegistered(Exception):
		pass

	class SecretInvalid(Exception):
		pass

	@staticmethod
	def register(file_info):
		raise NotImplementedError(
			"FilesController handlers require a desktop file-open integration")

	@staticmethod
	def unregister(ext, secret):
		raise NotImplementedError(
			"FilesController handlers require a desktop file-open integration")
