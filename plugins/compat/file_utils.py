"""Filesystem helpers compatible with exteraGram's portable file API."""

import logging
import os
from pathlib import Path
import secrets
from enum import Enum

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
	"""Register callbacks for files opened from supported Desktop contexts."""
	SUPPORT_ICONS = False
	_extension_owners = {}

	class Place(str, Enum):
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
		def __init__(self, place, file, file_name, message=None,
				activity=None, parent_fragment=None):
			self.place = place
			self.file = file
			self.file_name = file_name
			self.message = message
			self.activity = activity
			self.parent_fragment = parent_fragment

	class _DesktopFile:
		def __init__(self, path):
			self._path = str(path)

		def getAbsolutePath(self):
			return str(Path(self._path).resolve())

		def getPath(self):
			return self._path

		def getName(self):
			return Path(self._path).name

		def getParent(self):
			parent = Path(self._path).parent
			return str(parent) if str(parent) != "." else None

		def exists(self):
			return Path(self._path).exists()

		def isFile(self):
			return Path(self._path).is_file()

		def length(self):
			try:
				return Path(self._path).stat().st_size
			except OSError:
				return 0

	class ExtensionAlreadyRegistered(Exception):
		pass

	class ExtensionNotRegistered(Exception):
		pass

	class SecretInvalid(Exception):
		pass

	@staticmethod
	def register(file_info):
		from plugin_settings import _plugin
		plugin = _plugin()
		if not isinstance(file_info, FilesController.FileInfo):
			raise TypeError("file_info must be a FilesController.FileInfo")
		if not isinstance(file_info.ext, str):
			raise TypeError("File extension must be a string")
		ext = file_info.ext.strip().lower().lstrip(".")
		if not ext or any(char in ext for char in "/\\\0"):
			raise ValueError("File extension must be a non-empty extension")
		if not callable(file_info.on_click):
			raise TypeError("FilesController on_click must be callable")
		if file_info.whitelist_places and file_info.blacklist_places:
			raise ValueError("Use either whitelist_places or blacklist_places")
		if file_info.get_icon is not None:
			raise NotImplementedError("Custom Android file icons are unavailable on Desktop")
		if ext in FilesController._extension_owners:
			raise FilesController.ExtensionAlreadyRegistered(ext)
		secret = secrets.token_urlsafe(24)
		if not hasattr(plugin, "_file_handlers"):
			plugin._file_handlers = {}
		plugin._file_handlers[secret] = {
			"ext": ext, "on_click": file_info.on_click,
			"whitelist_places": set(file_info.whitelist_places),
			"blacklist_places": set(file_info.blacklist_places),
		}
		FilesController._extension_owners[ext] = (plugin.id, secret)
		return secret

	@staticmethod
	def unregister(ext, secret):
		from plugin_settings import _plugin
		plugin = _plugin()
		normalized = str(ext).strip().lower().lstrip(".")
		handlers = getattr(plugin, "_file_handlers", {})
		if not any(handler["ext"] == normalized for handler in handlers.values()):
			raise FilesController.ExtensionNotRegistered(normalized)
		try:
			handler = handlers[secret]
		except (AttributeError, KeyError) as error:
			raise FilesController.SecretInvalid("Invalid file handler secret") from error
		if handler["ext"] != normalized:
			raise FilesController.SecretInvalid("Secret does not match the file extension")
		del handlers[secret]
		FilesController._extension_owners.pop(normalized, None)


def remove_plugin_file_handlers(plugin):
	for secret, handler in tuple(getattr(plugin, "_file_handlers", {}).items()):
		owner = FilesController._extension_owners.get(handler["ext"])
		if owner == (plugin.id, secret):
			FilesController._extension_owners.pop(handler["ext"], None)
	plugin._file_handlers = {}


def dispatch_file_open(path, place="unknown", context=None, plugins=()):
	"""Invoke the registered handler for a file and return whether it handled it."""
	if context is None:
		context = {}
	if not isinstance(context, dict):
		raise TypeError("File-open context must be a dictionary")
	ext = Path(path).suffix.lower().lstrip(".")
	if not ext:
		return {"handled": False}
	try:
		place = FilesController.Place(place)
	except ValueError:
		place = FilesController.Place.UNKNOWN
	for plugin in plugins:
		for handler in getattr(plugin, "_file_handlers", {}).values():
			if handler["ext"] != ext:
				continue
			if handler["whitelist_places"] and place not in handler["whitelist_places"]:
				continue
			if place in handler["blacklist_places"]:
				continue
			message = None
			if isinstance(context.get("message"), dict):
				from runtime import DesktopMessage
				message = DesktopMessage(context["message"])
			args = FilesController.OnClickArgs(place,
				FilesController._DesktopFile(path), Path(path).name, message)
			from runtime import _plugin_scope
			with _plugin_scope(plugin, context.get("account")):
				handler["on_click"](args)
			return {"handled": True, "plugin_id": plugin.id,
				"extension": ext}
	return {"handled": False}
