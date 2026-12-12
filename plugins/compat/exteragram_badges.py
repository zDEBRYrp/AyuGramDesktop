"""Python-backed subset of exteraGram's profile badge API."""

from dataclasses import dataclass
from enum import Enum
from threading import RLock


class ProfileStatus(Enum):
	DEFAULT = "DEFAULT"
	DEVELOPER = "DEVELOPER"
	SUPPORTER = "SUPPORTER"


@dataclass
class BadgeDTO:
	documentId: int
	text: str | None = None


@dataclass
class BadgeInfo:
	badge: BadgeDTO | None
	status: ProfileStatus
	canChangeBadge: bool = False
	number: int | None = None


class _BadgeCache:
	"""ConcurrentHashMap-shaped cache that mirrors updates into native UI."""

	def __init__(self):
		self._values = {}
		self._sequence = 0
		self._lock = RLock()

	@staticmethod
	def _peer_id(key):
		try:
			value = int(key)
		except (TypeError, ValueError, OverflowError) as error:
			raise TypeError("badge cache keys must be numeric peer IDs") from error
		if value <= 0:
			raise ValueError("badge cache peer IDs must be positive")
		return value

	@staticmethod
	def _plugin_id(required=False):
		from extera_utils.lifecycle import capture_scope
		scope = capture_scope()
		plugin_id = getattr(scope, "plugin_id", None)
		if required and not plugin_id:
			raise RuntimeError("badge cache changes must run in a plugin context")
		return plugin_id

	def put(self, key, value):
		peer_id = self._peer_id(key)
		if not isinstance(value, BadgeInfo):
			raise TypeError("badge cache values must be BadgeInfo instances")
		plugin_id = self._plugin_id(required=True)
		with self._lock:
			previous = self._visible_value(peer_id)
			self._sequence += 1
			self._values.setdefault(peer_id, {})[plugin_id] = (
				self._sequence, value)
			self._register_cleanup(plugin_id)
			current = self._visible_value(peer_id)
		self._emit(peer_id, current)
		return previous

	def putIfAbsent(self, key, value):
		peer_id = self._peer_id(key)
		with self._lock:
			if self._values.get(peer_id):
				return self._visible_value(peer_id)
		return self.put(key, value)

	def get(self, key):
		peer_id = self._peer_id(key)
		with self._lock:
			return self._visible_value(peer_id)

	def containsKey(self, key):
		return self.get(key) is not None

	def remove(self, key):
		peer_id = self._peer_id(key)
		plugin_id = self._plugin_id(required=True)
		with self._lock:
			values = self._values.get(peer_id, {})
			owned = values.pop(plugin_id, None)
			if not values:
				self._values.pop(peer_id, None)
		if owned is not None:
			self._emit_remove(plugin_id, peer_id)
		return owned[1] if owned is not None else None

	def clear(self):
		plugin_id = self._plugin_id(required=True)
		self.remove_plugin(plugin_id)

	def remove_plugin(self, plugin_id):
		with self._lock:
			for peer_id, values in tuple(self._values.items()):
				values.pop(plugin_id, None)
				if not values:
					self._values.pop(peer_id, None)
		self._emit_clear(plugin_id)

	def _visible_value(self, peer_id):
		values = self._values.get(peer_id, {})
		return max(values.values(), key=lambda entry: entry[0])[1] if values else None

	def _register_cleanup(self, plugin_id):
		from extera_utils.lifecycle import capture_scope
		scope = capture_scope()
		if scope is None:
			return
		registered = getattr(scope, "_badge_cleanup_registered", None)
		if registered is None:
			registered = set()
			scope._badge_cleanup_registered = registered
		if plugin_id in registered:
			return
		registered.add(plugin_id)
		scope.register_cleanup(lambda: self.remove_plugin(plugin_id))

	@staticmethod
	def _emit(peer_id, value):
		try:
			from desktop_effects import emit_effect
			plugin_id = _BadgeCache._plugin_id()
			if value is None:
				emit_effect({"type": "profile_badge_remove", "plugin_id": plugin_id,
					"peer_id": peer_id})
			else:
				badge = value.badge
				if badge is None:
					document_id, text = 0, ""
				else:
					document_id = int(badge.documentId)
					text = badge.text or ""
				emit_effect({"type": "profile_badge_set", "plugin_id": plugin_id,
					"peer_id": peer_id, "document_id": str(document_id), "text": text,
					"status": getattr(value.status, "value", str(value.status))})
		except RuntimeError as error:
			if "outside a host callback" not in str(error):
				raise

	@staticmethod
	def _emit_clear(plugin_id):
		try:
			from desktop_effects import emit_effect
			emit_effect({"type": "profile_badge_clear_plugin", "plugin_id": plugin_id})
		except RuntimeError as error:
			if "outside a host callback" not in str(error):
				raise

	@staticmethod
	def _emit_remove(plugin_id, peer_id):
		try:
			from desktop_effects import emit_effect
			emit_effect({"type": "profile_badge_remove", "plugin_id": plugin_id,
				"peer_id": peer_id})
		except RuntimeError as error:
			if "outside a host callback" not in str(error):
				raise


class ApiBadgeSource:
	cache: _BadgeCache

	def __init__(self, *_args, **_kwargs):
		self.cache = _BadgeCache()

	def getBadge(self, peer_id, _is_user=True):
		info = self.cache.get(peer_id)
		return info.badge if info is not None else None

	def isDeveloper(self, peer_id):
		info = self.cache.get(peer_id)
		return info is not None and info.status == ProfileStatus.DEVELOPER

	def getStatus(self, peer_id):
		info = self.cache.get(peer_id)
		return info.status if info is not None else None

	def getNumber(self, peer_id):
		info = self.cache.get(peer_id)
		return info.number if info is not None else None

	def canChangeBadge(self, peer_id):
		info = self.cache.get(peer_id)
		return bool(info and (info.canChangeBadge or self.isDeveloper(peer_id)))


class BadgesController:
	DEV_BADGE = BadgeDTO(5359407509327085568)
	SUPPORTER_BADGE = BadgeDTO(5391059537102927631)
	INSTANCE = None
	apiBadgeSource: ApiBadgeSource

	def __init__(self):
		self.apiBadgeSource = ApiBadgeSource()

	def getBadge(self, peer=None):
		peer_id = _peer_id(peer)
		return self.apiBadgeSource.getBadge(peer_id) if peer_id else None

	def hasBadge(self, peer=None):
		return self.getBadge(peer) is not None

	def isDeveloper(self, peer):
		peer_id = _peer_id(peer)
		return bool(peer_id and self.apiBadgeSource.isDeveloper(peer_id))

	def isSupporter(self, peer_id):
		status = self.apiBadgeSource.getStatus(peer_id)
		return status in (ProfileStatus.SUPPORTER, ProfileStatus.DEVELOPER)

	def canChangeBadge(self, peer):
		peer_id = _peer_id(peer)
		return bool(peer_id and self.apiBadgeSource.canChangeBadge(peer_id))

	def getDefaultBadge(self, peer):
		return self.DEV_BADGE if self.isDeveloper(peer) else self.SUPPORTER_BADGE

	def getNumber(self, peer_id):
		number = self.apiBadgeSource.getNumber(peer_id)
		return number if number is not None and number >= 0 \
			and self.isSupporter(peer_id) else None

	@staticmethod
	def formatNumber(number):
		return f"#{int(number)}"

	def isExtera(self, peer):
		return self.isDeveloper(peer)

	@staticmethod
	def isTrusted(_peer_id):
		return False

	def hasCustomBadge(self, peer):
		badge = self.getBadge(peer)
		if badge is None or self.isDeveloper(peer):
			return False
		return self.isSupporter(_peer_id(peer)) or self.getCustomBadgeId(peer) != 0

	def getCustomBadgeId(self, peer):
		badge = self.getBadge(peer)
		default = self.getDefaultBadge(peer)
		return badge.documentId if badge is not None and badge != default else 0


BadgesController.INSTANCE = BadgesController()


def _peer_id(peer):
	if peer is None:
		return 0
	value = getattr(peer, "id", peer)
	value = getattr(value, "value", value)
	try:
		result = int(value)
	except (TypeError, ValueError, OverflowError):
		return 0
	return result if result > 0 else 0


def install_modules(package):
	"""Install the Java package/module names used by exteraGram reflection."""
	messenger = package("com.exteragram.messenger")
	badges = package("com.exteragram.messenger.badges")
	messenger.badges = badges
	badges.source = package("com.exteragram.messenger.badges.source")
	badges.BadgesController = BadgesController
	badges.ApiBadgeSource = ApiBadgeSource
	badges.source.ApiBadgeSource = ApiBadgeSource
	ApiBadgeSource.BadgeInfo = BadgeInfo
	api = package("com.exteragram.messenger.api")
	messenger.api = api
	dto = package("com.exteragram.messenger.api.dto")
	model = package("com.exteragram.messenger.api.model")
	api.dto = dto
	api.model = model
	dto.BadgeDTO = BadgeDTO
	model.ProfileStatus = ProfileStatus
