"""Android Telegram compatibility adapters backed by Python and hook context."""

from __future__ import annotations

import os
import json
import inspect
import io
import threading
import contextvars
import gc
import concurrent.futures
import math
import random
import time
import email.utils
import urllib.request
import urllib.parse
import urllib.error
import weakref
import re
from pathlib import Path
from types import SimpleNamespace

from windows_dns_sd import WindowsDnsSd

from client_utils import (get_account_context, get_hook_account,
	get_peer_context, get_selected_account)
from android_views import (BackupImageView, Button, CheckBox, ColorStateList,
	CompoundButton, EditText, FrameLayout, Gravity, LinearLayout, ScrollView,
	ImageView, TextView, Toast, View, ViewGroup)

_java_class_names = {}


def _call_notification_observer(observer, notification_id, account, args):
	"""Call Chaquopy's Object... callback shape while retaining Python varargs."""
	callback = observer.didReceivedNotification
	try:
		parameters = inspect.signature(callback).parameters.values()
		positional = [parameter for parameter in parameters
			if parameter.kind in (parameter.POSITIONAL_ONLY,
				parameter.POSITIONAL_OR_KEYWORD)]
		variadic = any(parameter.kind is parameter.VAR_POSITIONAL
			for parameter in parameters)
	except (TypeError, ValueError):
		positional, variadic = [], True
	if not variadic and len(positional) == 3:
		return callback(notification_id, account, list(args))
	return callback(notification_id, account, *args)


def _validate_account(account, adapter):
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError(f"{adapter} account must be a non-negative integer")
	return account


def _peer_context_for_account(account):
	base = get_account_context(account)
	context = get_peer_context()
	context_account = context.get("_ayu_account")
	if context_account is None:
		context_account = get_hook_account()
	if context_account is None:
		try:
			context_account = get_selected_account()
		except RuntimeError:
			return base
	return {**base, **context} if context_account == account else base

# Generated from exteraGram NotificationCenter.java at b4d852f.
_NOTIFICATION_NAMES = (
	"didReceiveNewMessages",
	"onUpdateLoginToken",
	"updateInterfaces",
	"dialogsNeedReload",
	"closeChats",
	"closeChatActivity",
	"closeProfileActivity",
	"messagesDeleted",
	"historyCleared",
	"messagesRead",
	"threadMessagesRead",
	"monoForumMessagesRead",
	"commentsRead",
	"changeRepliesCounter",
	"messagesDidLoad",
	"didLoadSponsoredMessages",
	"didLoadSendAsPeers",
	"updateDefaultSendAsPeer",
	"messagesDidLoadWithoutProcess",
	"loadingMessagesFailed",
	"messageReceivedByAck",
	"messageReceivedByServer",
	"messageReceivedByServer2",
	"messageSendError",
	"forceImportContactsStart",
	"contactsDidLoad",
	"contactsImported",
	"hasNewContactsToImport",
	"chatDidCreated",
	"chatDidFailCreate",
	"chatInfoDidLoad",
	"chatInfoCantLoad",
	"mediaDidLoad",
	"mediaCountDidLoad",
	"mediaCountsDidLoad",
	"encryptedChatUpdated",
	"messagesReadEncrypted",
	"encryptedChatCreated",
	"dialogPhotosLoaded",
	"reloadDialogPhotos",
	"folderBecomeEmpty",
	"removeAllMessagesFromDialog",
	"notificationsSettingsUpdated",
	"blockedUsersDidLoad",
	"openedChatChanged",
	"didCreatedNewDeleteTask",
	"mainUserInfoChanged",
	"privacyRulesUpdated",
	"updateMessageMedia",
	"replaceMessagesObjects",
	"didSetPasscode",
	"passcodeDismissed",
	"twoStepPasswordChanged",
	"didSetOrRemoveTwoStepPassword",
	"didRemoveTwoStepPassword",
	"replyMessagesDidLoad",
	"didLoadPinnedMessages",
	"newSessionReceived",
	"didReceivedWebpages",
	"didReceivedWebpagesInUpdates",
	"stickersDidLoad",
	"diceStickersDidLoad",
	"featuredStickersDidLoad",
	"featuredEmojiDidLoad",
	"groupStickersDidLoad",
	"messagesReadContent",
	"botInfoDidLoad",
	"userInfoDidLoad",
	"pinnedInfoDidLoad",
	"botKeyboardDidLoad",
	"chatSearchResultsAvailable",
	"hashtagSearchUpdated",
	"chatSearchResultsLoading",
	"musicDidLoad",
	"moreMusicDidLoad",
	"needShowAlert",
	"needShowPlayServicesAlert",
	"didUpdateMessagesViews",
	"needReloadRecentDialogsSearch",
	"peerSettingsDidLoad",
	"wasUnableToFindCurrentLocation",
	"reloadHints",
	"reloadInlineHints",
	"reloadGuestBotHints",
	"reloadWebappsHints",
	"newDraftReceived",
	"recentDocumentsDidLoad",
	"needAddArchivedStickers",
	"archivedStickersCountDidLoad",
	"paymentFinished",
	"channelRightsUpdated",
	"openArticle",
	"articleClosed",
	"updateMentionsCount",
	"didUpdatePollResults",
	"chatOnlineCountDidLoad",
	"videoLoadingStateChanged",
	"stopAllHeavyOperations",
	"startAllHeavyOperations",
	"stopSpoilers",
	"startSpoilers",
	"sendingMessagesChanged",
	"didUpdateReactions",
	"didUpdateExtendedMedia",
	"didVerifyMessagesStickers",
	"scheduledMessagesUpdated",
	"newSuggestionsAvailable",
	"didLoadChatInviter",
	"didLoadChatAdmins",
	"historyImportProgressChanged",
	"stickersImportProgressChanged",
	"stickersImportComplete",
	"dialogDeleted",
	"webViewResultSent",
	"voiceTranscriptionUpdate",
	"animatedEmojiDocumentLoaded",
	"recentEmojiStatusesUpdate",
	"updateSearchSettings",
	"updateTranscriptionLock",
	"businessMessagesUpdated",
	"quickRepliesUpdated",
	"quickRepliesDeleted",
	"bookmarkAdded",
	"starReactionAnonymousUpdate",
	"businessLinksUpdated",
	"businessLinkCreated",
	"needDeleteBusinessLink",
	"messageTranslated",
	"messageTranslating",
	"dialogIsTranslatable",
	"dialogTranslate",
	"didGenerateFingerprintKeyPair",
	"walletPendingTransactionsChanged",
	"walletSyncProgressChanged",
	"httpFileDidLoad",
	"httpFileDidFailedLoad",
	"didUpdateConnectionState",
	"fileUploaded",
	"fileUploadFailed",
	"fileUploadProgressChanged",
	"fileLoadProgressChanged",
	"fileLoaded",
	"fileLoadFailed",
	"filePreparingStarted",
	"fileNewChunkAvailable",
	"filePreparingFailed",
	"dialogsUnreadCounterChanged",
	"messagePlayingProgressDidChanged",
	"messagePlayingDidReset",
	"messagePlayingPlayStateChanged",
	"messagePlayingDidStart",
	"messagePlayingDidSeek",
	"messagePlayingGoingToStop",
	"recordProgressChanged",
	"recordStarted",
	"recordStartError",
	"recordStopped",
	"recordPaused",
	"recordResumed",
	"screenshotTook",
	"albumsDidLoad",
	"audioDidSent",
	"audioRecordTooShort",
	"audioRouteChanged",
	"didStartedCall",
	"groupCallUpdated",
	"storyGroupCallUpdated",
	"groupCallSpeakingUsersUpdated",
	"groupCallScreencastStateChanged",
	"activeGroupCallsUpdated",
	"applyGroupCallVisibleParticipants",
	"groupCallTypingsUpdated",
	"didEndCall",
	"closeInCallActivity",
	"groupCallVisibilityChanged",
	"liveStoryUpdated",
	"liveStoryMessageUpdate",
	"appDidLogout",
	"configLoaded",
	"needDeleteDialog",
	"newEmojiSuggestionsAvailable",
	"themeUploadedToServer",
	"themeUploadError",
	"dialogFiltersUpdated",
	"filterSettingsUpdated",
	"suggestedFiltersLoaded",
	"updateBotMenuButton",
	"giftsToUserSent",
	"didStartedMultiGiftsSelector",
	"boostedChannelByUser",
	"boostByChannelCreated",
	"didUpdatePremiumGiftStickers",
	"didUpdateTonGiftStickers",
	"didUpdatePremiumGiftFieldIcon",
	"storiesEnabledUpdate",
	"storiesBlocklistUpdate",
	"storiesLimitUpdate",
	"storiesSendAsUpdate",
	"unconfirmedAuthUpdate",
	"dialogPhotosUpdate",
	"channelRecommendationsLoaded",
	"savedMessagesDialogsUpdate",
	"savedReactionTagsUpdate",
	"userIsPremiumBlockedUpadted",
	"storyAlbumsCollectionsUpdate",
	"savedMessagesForwarded",
	"emojiKeywordsLoaded",
	"smsJobStatusUpdate",
	"storyQualityUpdate",
	"openBoostForUsersDialog",
	"groupRestrictionsUnlockedByBoosts",
	"chatWasBoostedByUser",
	"groupPackUpdated",
	"timezonesUpdated",
	"customStickerCreated",
	"premiumFloodWaitReceived",
	"availableEffectsUpdate",
	"starOptionsLoaded",
	"starGiftOptionsLoaded",
	"starGiveawayOptionsLoaded",
	"starBalanceUpdated",
	"starTransactionsLoaded",
	"starSubscriptionsLoaded",
	"factCheckLoaded",
	"botStarsUpdated",
	"botStarsTransactionsLoaded",
	"channelStarsUpdated",
	"updateAllMessages",
	"starGiftsLoaded",
	"starUserGiftsLoaded",
	"starUserGiftCollectionsLoaded",
	"starGiftSoldOut",
	"updateStories",
	"botDownloadsUpdate",
	"channelSuggestedBotsUpdate",
	"channelConnectedBotsUpdate",
	"adminedChannelsLoaded",
	"messagesFeeUpdated",
	"commonChatsLoaded",
	"appConfigUpdated",
	"activeAuctionsUpdated",
	"conferenceEmojiUpdated",
	"contentSettingsLoaded",
	"musicListLoaded",
	"musicIdsLoaded",
	"profileMusicUpdated",
	"updatedChatRanks",
	"joinedGroup",
	"loadedAiComposeTones",
	"updatedChatbot",
	"walletUpdate",
	"walletTransactionsUpdate",
	"activeAccountChanged",
	"pushMessagesUpdated",
	"wallpapersDidLoad",
	"wallpapersNeedReload",
	"didReceiveSmsCode",
	"didReceiveCall",
	"emojiLoaded",
	"invalidateMotionBackground",
	"closeOtherAppActivities",
	"cameraInitied",
	"didReplacedPhotoInMemCache",
	"didSetNewTheme",
	"themeListUpdated",
	"didApplyNewTheme",
	"themeAccentListUpdated",
	"needCheckSystemBarColors",
	"needShareTheme",
	"needSetDayNightTheme",
	"goingToPreviewTheme",
	"locationPermissionGranted",
	"locationPermissionDenied",
	"reloadInterface",
	"suggestedLangpack",
	"didSetNewWallpapper",
	"proxySettingsChanged",
	"proxyCheckDone",
	"proxyChangedByRotation",
	"proxyPingUpdated",
	"liveLocationsChanged",
	"newLocationAvailable",
	"liveLocationsCacheChanged",
	"notificationsCountUpdated",
	"playerDidStartPlaying",
	"closeSearchByActiveAction",
	"messagePlayingSpeedChanged",
	"screenStateChanged",
	"didClearDatabase",
	"voipServiceCreated",
	"webRtcMicAmplitudeEvent",
	"webRtcSpeakerAmplitudeEvent",
	"showBulletin",
	"appUpdateAvailable",
	"appUpdateLoading",
	"onDatabaseMigration",
	"onEmojiInteractionsReceived",
	"emojiPreviewThemesChanged",
	"reactionsDidLoad",
	"attachMenuBotsDidLoad",
	"chatAvailableReactionsUpdated",
	"dialogsUnreadReactionsCounterChanged",
	"dialogsUnreadPollVotesCounterChanged",
	"onDatabaseOpened",
	"onDownloadingFilesChanged",
	"onActivityResultReceived",
	"onRequestPermissionResultReceived",
	"onUserRingtonesUpdated",
	"currentUserPremiumStatusChanged",
	"premiumPromoUpdated",
	"premiumStatusChangedGlobal",
	"currentUserShowLimitReachedDialog",
	"billingProductDetailsUpdated",
	"billingConfirmPurchaseError",
	"premiumStickersPreviewLoaded",
	"userEmojiStatusUpdated",
	"requestPermissions",
	"permissionsGranted",
	"activityPermissionsGranted",
	"topicsDidLoaded",
	"chatSwitchedForum",
	"didUpdateGlobalAutoDeleteTimer",
	"onDatabaseReset",
	"wallpaperSettedToUser",
	"storiesUpdated",
	"storyDeleted",
	"storiesListUpdated",
	"storiesDraftsUpdated",
	"chatlistFolderUpdate",
	"uploadStoryProgress",
	"uploadStoryEnd",
	"customTypefacesLoaded",
	"stealthModeChanged",
	"onReceivedChannelDifference",
	"storiesReadUpdated",
	"nearEarEvent",
	"translationModelDownloading",
	"translationModelDownloaded",
	"botForumTopicDidCreate",
	"botForumDraftUpdate",
	"botForumDraftDelete",
	"tlSchemeParseException",
	"memoryLeakFoundException",
	"callTabsVisibleToggled",
	"contactsTabVisibleToggled",
	"feedTabVisibleToggled",
	"feedNeedReload",
	"contactsPermissionBadgeCheck",
	"guardBotDecisionResult",
	"webBrowserSettingsUpdate",
	"communityPendingRequestsUpdate",
	"communitySwitchedCollapsed",
	"nowPlayingUpdated",
	"rolesUpdated",
	"servicesUpdated",
	"pluginsUpdated",
	"pluginIsNotResponding",
	"pluginSettingsRegistered",
	"pluginSettingsUnregistered",
	"pluginMenuItemsUpdated",
	"iconPackUpdated",
	"pillStackSettingsChanged",
	"pillStackLayoutChanged",
	"pluginsPySdkInfoChanged",
	"pluginAnalyzerUpdateChanged",
	"pluginCatalogUpdated",
	"playerColorsChanged",
	"exportStateChanged"
)


class NotificationCenterDelegate:
	"""Python callback base matching Telegram's notification delegate."""

	def didReceivedNotification(self, notification_id, account, *args):
		pass


class _NotificationObserversGroup:
	"""Manage account and global registrations for one Telegram delegate."""

	def __init__(self, center, observer, weak=False):
		self._center = center
		self._weak = weak
		self._observer = None if weak else observer
		self._observer_ref = weakref.ref(observer) if weak else None
		self._subscriptions = []
		self._ayu_weak_notification_group = weak
		self.__plugin_owner__ = None
		self._capture_owner()

	def _capture_owner(self):
		if self.__plugin_owner__ is not None:
			return
		try:
			from plugin_settings import _plugin
			owner = _plugin()
		except RuntimeError:
			return
		self.__plugin_owner__ = weakref.ref(owner)
		NotificationCenter._groups.add(self)

	def _get_observer(self):
		return self._observer_ref() if self._weak else self._observer

	def _add(self, center, notification_id):
		observer = self._get_observer()
		if center is None or observer is None:
			self.removeAllObservers()
			return self
		self._capture_owner()
		NotificationCenter._groups.add(self)
		center.addObserver(self if self._weak else observer, notification_id)
		self._subscriptions.append((center, notification_id))
		return self

	def add(self, notification_id):
		return self._add(self._center, notification_id)

	def addGlobal(self, notification_id):
		return self._add(NotificationCenter.getGlobalInstance(), notification_id)

	def didReceivedNotification(self, notification_id, account, *args):
		observer = self._get_observer()
		if observer is None:
			self.removeAllObservers()
			return
		_call_notification_observer(observer, notification_id, account, args)

	def removeAllObservers(self):
		observer = self if self._weak else self._get_observer()
		for center, notification_id in self._subscriptions:
			if observer is not None:
				center.removeObserver(observer, notification_id)
		self._subscriptions.clear()
		self._center = None
		self._observer = None
		self._observer_ref = None
		self.__plugin_owner__ = None
		NotificationCenter._groups.discard(self)


class NotificationCenter:
	"""Account and global observer centers for desktop plugin callbacks."""

	_notification_ids = {name: index for index, name in enumerate(
		_NOTIFICATION_NAMES, 1)}
	_notification_ids["messagesDidLoaded"] = _notification_ids["messagesDidLoad"]
	_instances = {}
	_groups = weakref.WeakSet()

	def __init__(self, account):
		self.account = account
		self._observers = {}

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		if isinstance(account, bool) or not isinstance(account, int) or account < 0:
			raise ValueError("NotificationCenter account must be a non-negative integer")
		return cls._instances.setdefault(account, cls(account))

	@classmethod
	def getGlobalInstance(cls):
		return cls._instances.setdefault(-1, cls(-1))

	@classmethod
	def _id(cls, name):
		try:
			return cls._notification_ids[name]
		except KeyError as error:
			raise ValueError(f"Unknown Telegram NotificationCenter event: {name}") from error

	def addObserver(self, observer, notification_id):
		self._add_observer(observer, notification_id, weak=False)

	def addWeakObserver(self, observer, notification_id):
		if observer is None:
			return
		self._add_observer(observer, notification_id, weak=True)

	@staticmethod
	def _resolve_observer(observer):
		return observer() if isinstance(observer, weakref.ReferenceType) else observer

	@staticmethod
	def _observer_owner(observer):
		owner = getattr(observer, "__plugin_owner__", None)
		return owner() if isinstance(owner, weakref.ReferenceType) else owner

	def _add_observer(self, observer, notification_id, weak):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		if isinstance(notification_id, bool) or not isinstance(notification_id, int):
			raise TypeError("notification_id must be an integer")
		observers = self._observers.setdefault(notification_id, [])
		if not any(self._resolve_observer(item) is observer for item in observers):
			observers.append(weakref.ref(observer) if weak else observer)
			try:
				from plugin_settings import _plugin
				owner = _plugin()
			except RuntimeError:
				owner = None
			if owner is not None:
				setattr(observer, "__plugin_owner__",
					weakref.ref(owner) if getattr(observer,
						"_ayu_weak_notification_group", False) else owner)

	def removeObserver(self, observer, notification_id=None):
		ids = (tuple(self._observers) if notification_id is None
			else (notification_id,))
		for current_id in ids:
			observers = self._observers.get(current_id, [])
			self._observers[current_id] = [
				item for item in observers
				if self._resolve_observer(item) is not observer
			]
			if not self._observers[current_id]:
				self._observers.pop(current_id, None)

	def postNotificationName(self, notification_id, *args):
		for entry in tuple(self._observers.get(notification_id, ())):
			observer = self._resolve_observer(entry)
			if observer is None:
				observers = self._observers.get(notification_id, [])
				if entry in observers:
					observers.remove(entry)
				if not observers:
					self._observers.pop(notification_id, None)
				continue
			owner = self._observer_owner(observer)
			if owner is None:
				_call_notification_observer(
					observer, notification_id, self.account, args)
				continue
			from runtime import _plugin_scope
			with _plugin_scope(owner, self.account if self.account >= 0 else None):
				_call_notification_observer(
					observer, notification_id, self.account, args)

	@classmethod
	def dispatch(cls, name, account=None, args=(), global_center=False):
		if not isinstance(args, (tuple, list)):
			raise TypeError("notification args must be a tuple or list")
		center = cls.getGlobalInstance() if global_center else cls.getInstance(account)
		notification_id = cls._id(name)
		delivered = len(center._observers.get(notification_id, ()))
		center.postNotificationName(notification_id, *args)
		return delivered

	def createObserversGroup(self, observer):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		return _NotificationObserversGroup(self, observer)

	def createWeakObserversGroup(self, observer):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		return _NotificationObserversGroup(self, observer, weak=True)

	@classmethod
	def removePluginObservers(cls, plugin):
		for group in tuple(cls._groups):
			if cls._observer_owner(group) is plugin:
				group.removeAllObservers()
		for center in tuple(cls._instances.values()):
			for notification_id, observers in tuple(center._observers.items()):
				for entry in tuple(observers):
					observer = cls._resolve_observer(entry)
					if observer is None:
						current = center._observers.get(notification_id, [])
						if entry in current:
							current.remove(entry)
						if not current:
							center._observers.pop(notification_id, None)
						continue
					if cls._observer_owner(observer) is plugin:
						center.removeObserver(observer, notification_id)


class ConnectionsManager:
	"""Narrow account-bound connection-state adapter for plugin callbacks."""

	ConnectionStateConnecting = 1
	ConnectionStateWaitingForNetwork = 2
	ConnectionStateConnected = 3
	ConnectionStateConnectingToProxy = 4
	ConnectionStateUpdating = 5
	_instances = {}
	_states = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		if isinstance(account, bool) or not isinstance(account, int) or account < 0:
			raise ValueError("ConnectionsManager account must be non-negative")
		return cls._instances.setdefault(account, cls(account))

	@classmethod
	def updateConnectionState(cls, account, state):
		if (isinstance(account, bool) or not isinstance(account, int) or account < 0
				or isinstance(state, bool) or state not in {1, 2, 3, 4, 5}):
			raise ValueError("Invalid ConnectionsManager account or connection state")
		cls._states[account] = state

	def getConnectionState(self):
		return self._states.get(self.account, self.ConnectionStateWaitingForNetwork)

	def getCurrentTime(self):
		return int(self._current_server_time())

	def getCurrentTimeMillis(self):
		return int(self._current_server_time() * 1000)

	def getTimeDifference(self):
		"""Return the account's sampled server-minus-local time difference."""
		context = get_account_context(self.account)
		server_time = context.get("server_time")
		wall_time = context.get("server_time_wall")
		if (isinstance(server_time, bool) or not isinstance(server_time, (int, float))
				or isinstance(wall_time, bool)
				or not isinstance(wall_time, (int, float))):
			return 0
		return int(server_time - wall_time)

	def _current_server_time(self):
		context = get_account_context(self.account)
		server_time = context.get("server_time")
		received_at = context.get("server_time_monotonic")
		if (isinstance(server_time, bool) or not isinstance(server_time, (int, float))
				or isinstance(received_at, bool)
				or not isinstance(received_at, (int, float))):
			return time.time()
		return server_time + max(time.monotonic() - received_at, 0)

	def sendRequest(self, request, delegate, flags=0):
		if isinstance(flags, bool) or not isinstance(flags, int):
			raise TypeError("ConnectionsManager.sendRequest flags must be an integer")
		if flags != 0:
			raise NotImplementedError(
				"ConnectionsManager.sendRequest only supports default request flags")
		from client_utils import send_request
		callback = getattr(delegate, "run", None)
		if not callable(callback):
			callback = delegate
		return send_request(request, callback, account=self.account)

	def setProxySettings(self, enabled, address, port, username="", password="", secret=""):
		if not isinstance(enabled, bool):
			raise TypeError("ConnectionsManager.setProxySettings enabled must be boolean")
		proxy_type = "mtproto" if secret else "socks5"
		from desktop_effects import emit_effect
		emit_effect({"type": "proxy_settings", "selected": {
			"type": proxy_type, "host": str(address), "port": int(port),
			"user": str(username), "password": str(secret or password)},
			"enabled": enabled})


class _DesktopProxyInfo:
	def __init__(self, address="", port=0, username="", password="", secret="",
			proxy_type=None):
		self.address = address
		self.port = port
		self.username = username
		self.password = password
		self.secret = secret
		self.proxy_type = proxy_type or ("mtproto" if secret else "socks5")


class _ProxyVector(list):
	def size(self):
		return len(self)

	def get(self, index):
		return self[index]

	def add(self, value):
		self.append(value)
		return True

	def remove(self, value):
		if isinstance(value, int) and not isinstance(value, bool):
			return self.pop(value)
		return super().remove(value)


class SharedConfig:
	"""Subset of Telegram's process-wide proxy settings used by exteraGram plugins."""

	ProxyInfo = _DesktopProxyInfo
	proxyList = _ProxyVector()
	currentProxy = None
	proxyEnabled = False
	proxyRotationEnabled = False
	_loaded = False
	_initial_selected = None
	_initial_enabled = False
	_initial_rotation = False

	@classmethod
	def _ensure_loaded(cls):
		if cls._loaded:
			return
		try:
			context = get_account_context(get_selected_account())
		except RuntimeError:
			context = {}
		cls._load_context(context)

	@classmethod
	def _load_context(cls, context):
		if cls._loaded or not isinstance(context, dict):
			return
		proxies = context.get("proxy_list", [])
		cls.proxyList = _ProxyVector(
			_DesktopProxyInfo(item.get("host", ""), item.get("port", 0),
				proxy_type=item.get("type", "socks5"))
			for item in proxies if isinstance(item, dict))
		selected = context.get("selected_proxy")
		cls.currentProxy = (_DesktopProxyInfo(
			selected.get("host", ""), selected.get("port", 0),
			proxy_type=selected.get("type", "socks5"))
			if isinstance(selected, dict) and selected.get("type") != "none" else None)
		cls.proxyEnabled = context.get("proxy_enabled", False) is True
		cls.proxyRotationEnabled = context.get("proxy_rotation_enabled", False) is True
		cls._initial_selected = cls._proxy_key(cls.currentProxy)
		cls._initial_enabled = cls.proxyEnabled
		cls._initial_rotation = cls.proxyRotationEnabled
		cls._loaded = True

	@staticmethod
	def _proxy_key(proxy):
		if proxy is None:
			return None
		return (proxy.proxy_type, proxy.address, proxy.port, proxy.username,
			proxy.password, proxy.secret)

	@classmethod
	def addProxy(cls, proxy):
		cls._ensure_loaded()
		if not isinstance(proxy, _DesktopProxyInfo):
			raise TypeError("SharedConfig.addProxy expects ProxyInfo")
		cls.proxyList.add(proxy)

	@classmethod
	def deleteProxy(cls, proxy):
		cls._ensure_loaded()
		for index, current in enumerate(cls.proxyList):
			if current.address == proxy.address and current.port == proxy.port:
				return cls.proxyList.pop(index)
		return None

	@classmethod
	def saveProxyList(cls):
		cls._ensure_loaded()
		from desktop_effects import emit_effect
		def serialize(proxy):
			kind = proxy.proxy_type or ("mtproto" if proxy.secret else "socks5")
			return {"type": kind, "host": str(proxy.address), "port": int(proxy.port),
				"user": str(proxy.username), "password": str(proxy.secret or proxy.password)}
		effect = {"type": "proxy_settings",
			"proxy_list": [serialize(proxy) for proxy in cls.proxyList],
		}
		if (cls._proxy_key(cls.currentProxy) != cls._initial_selected
				or bool(cls.proxyEnabled) != cls._initial_enabled):
			effect["selected"] = serialize(cls.currentProxy) if cls.currentProxy else None
			effect["enabled"] = bool(cls.proxyEnabled)
		if bool(cls.proxyRotationEnabled) != cls._initial_rotation:
			effect["rotation_enabled"] = bool(cls.proxyRotationEnabled)
		emit_effect(effect)


for _notification_name, _notification_id in NotificationCenter._notification_ids.items():
	setattr(NotificationCenter, _notification_name, _notification_id)
NotificationCenter.NotificationCenterDelegate = NotificationCenterDelegate
NotificationCenter.ObserversGroup = _NotificationObserversGroup


class ChatObject:
	CHAT_TYPE_CHAT = 0
	CHAT_TYPE_CHANNEL = 2
	CHAT_TYPE_USER = 3
	CHAT_TYPE_MEGAGROUP = 4
	CHAT_TYPE_FORUM = 5
	ACTION_PIN = 0
	ACTION_CHANGE_INFO = 1
	ACTION_BLOCK_USERS = 2
	ACTION_INVITE = 3
	ACTION_ADD_ADMINS = 4
	ACTION_POST = 5
	ACTION_SEND = 6
	ACTION_SEND_MEDIA = 7
	ACTION_SEND_STICKERS = 8
	ACTION_EMBED_LINKS = 9
	ACTION_SEND_POLLS = 10
	ACTION_VIEW = 11
	ACTION_EDIT_MESSAGES = 12
	ACTION_DELETE_MESSAGES = 13
	ACTION_MANAGE_CALLS = 14
	ACTION_MANAGE_TOPICS = 15
	ACTION_SEND_PHOTO = 16
	ACTION_SEND_VIDEO = 17
	ACTION_SEND_MUSIC = 18
	ACTION_SEND_DOCUMENTS = 19
	ACTION_SEND_VOICE = 20
	ACTION_SEND_ROUND = 21
	ACTION_SEND_TEXT = 22
	ACTION_SEND_PLAIN = 22
	ACTION_SEND_GIFS = 23
	ACTION_MANAGE_DIRECT = 24
	ACTION_MANAGE_TAGS = 25
	ACTION_SEND_REACTIONS = 26
	ACTION_MANAGE_LINKED_CHATS = 27
	ACTION_MANAGE_WELCOME = 28
	VIDEO_FRAME_NO_FRAME = 0
	VIDEO_FRAME_REQUESTING = 1
	VIDEO_FRAME_HAS_FRAME = 2

	@staticmethod
	def isChannel(chat):
		return chat is not None and bool(getattr(chat, "is_channel", False))

	@staticmethod
	def isChannelOrGiga(chat):
		return ChatObject.isChannel(chat) and (
			not getattr(chat, "megagroup", False)
			or getattr(chat, "gigagroup", False))

	@staticmethod
	def isMegagroup(chat):
		return ChatObject.isChannel(chat) and bool(
			getattr(chat, "megagroup", False))

	@staticmethod
	def isChannelAndNotMegaGroup(chat):
		return ChatObject.isChannel(chat) and not ChatObject.isMegagroup(chat)

	@staticmethod
	def isForum(chat):
		return chat is not None and bool(getattr(chat, "forum", False))

	@staticmethod
	def isMonoForum(chat):
		return chat is not None and bool(getattr(chat, "monoforum", False))

	@staticmethod
	def isNotInChat(chat):
		return chat is None or any(bool(getattr(chat, field, False))
			for field in ("empty", "forbidden", "left", "kicked", "deactivated"))

	@staticmethod
	def isInChat(chat):
		return not ChatObject.isNotInChat(chat)

	@staticmethod
	def isKickedFromChat(chat):
		return chat is None or any(bool(getattr(chat, field, False))
			for field in ("empty", "forbidden", "kicked"))

	@staticmethod
	def isCreator(chat):
		return chat is not None and bool(getattr(chat, "creator", False))

	@staticmethod
	def hasAdminRights(chat):
		if chat is None:
			return False
		if hasattr(chat, "has_admin_rights"):
			return bool(chat.has_admin_rights)
		if ChatObject.isCreator(chat):
			return True
		rights = getattr(chat, "admin_rights", None)
		if isinstance(rights, dict):
			return bool(rights.get("flags", 0))
		return bool(getattr(rights, "flags", 0))

	@staticmethod
	def _can_send(chat, permission):
		return chat is not None and bool(getattr(chat, permission, False))

	@classmethod
	def canSendMessages(cls, chat):
		return cls._can_send(chat, "can_send_messages")

	@classmethod
	def canSendPlain(cls, chat):
		return cls.canSendMessages(chat)

	@classmethod
	def canSendPhoto(cls, chat):
		return cls._can_send(chat, "can_send_photos")

	@classmethod
	def canSendVideo(cls, chat):
		return cls._can_send(chat, "can_send_videos")

	@classmethod
	def canSendRoundVideo(cls, chat):
		return cls._can_send(chat, "can_send_round_video")

	@classmethod
	def canSendVoice(cls, chat):
		return cls._can_send(chat, "can_send_voice")

	@classmethod
	def canSendMusic(cls, chat):
		return cls._can_send(chat, "can_send_music")

	@classmethod
	def canSendDocument(cls, chat):
		return cls._can_send(chat, "can_send_documents")

	@classmethod
	def canSendStickers(cls, chat):
		return cls._can_send(chat, "can_send_stickers")

	@classmethod
	def canSendGifs(cls, chat):
		return cls._can_send(chat, "can_send_gifs")

	@classmethod
	def canSendPolls(cls, chat):
		return cls._can_send(chat, "can_send_polls")

	@classmethod
	def canSendEmbed(cls, chat):
		return cls._can_send(chat, "can_send_embed_links")

	@classmethod
	def canSendAnyMedia(cls, chat):
		return cls._can_send(chat, "can_send_media")

	@classmethod
	def canChangeChatInfo(cls, chat):
		return cls._can_send(chat, "can_change_info")

	@classmethod
	def canAddUsers(cls, chat):
		return cls._can_send(chat, "can_add_users")

	@classmethod
	def canAddAdmins(cls, chat):
		return cls._can_send(chat, "can_add_admins")

	@classmethod
	def canBlockUsers(cls, chat):
		return cls._can_send(chat, "can_block_users")

	@classmethod
	def canDeleteMessages(cls, chat):
		return cls._can_send(chat, "can_delete_messages")

	@classmethod
	def canPost(cls, chat):
		return cls._can_send(chat, "can_post_messages")

	@classmethod
	def canPinMessages(cls, chat):
		return cls._can_send(chat, "can_pin_messages")

	@classmethod
	def canCreateTopic(cls, chat):
		return cls._can_send(chat, "can_create_topics")

	@classmethod
	def canManageTopics(cls, chat):
		return cls._can_send(chat, "can_manage_topics")

	@classmethod
	def canManageCalls(cls, chat):
		return cls._can_send(chat, "can_manage_calls")

	@classmethod
	def canManageTags(cls, chat):
		return cls._can_send(chat, "can_manage_tags")

	@classmethod
	def canManageLinkedChats(cls, chat):
		return cls._can_send(chat, "can_manage_linked_chats")

	@classmethod
	def shouldSendAnonymously(cls, chat):
		return cls._can_send(chat, "should_send_anonymously")

	@classmethod
	def canAddBotsToChat(cls, chat):
		return cls._can_send(chat, "can_add_bots")

	@classmethod
	def canManageMyTag(cls, chat):
		return cls._can_send(chat, "can_manage_my_tag")


class UserObject:
	REPLY_BOT = 1271266957
	ANONYMOUS = 2666000
	VERIFY = 489000
	OAUTH = 489001

	@staticmethod
	def _value(user, name, default=None):
		return user.get(name, default) if isinstance(user, dict) else getattr(
			user, name, default)

	@classmethod
	def _integer(cls, user, name, default=0):
		value = cls._value(user, name, default)
		if isinstance(value, bool):
			return default
		if isinstance(value, int):
			return value
		if isinstance(value, float) and value.is_integer():
			return int(value)
		if isinstance(value, str):
			try:
				return int(value)
			except ValueError:
				pass
		return default

	@classmethod
	def isDeleted(cls, user):
		return user is None or bool(cls._value(user, "deleted", False)
			or cls._value(user, "empty", False))

	@classmethod
	def isContact(cls, user):
		return user is not None and bool(cls._value(user, "contact", False)
			or cls._value(user, "mutual_contact", False))

	@classmethod
	def isUserSelf(cls, user):
		return user is not None and bool(cls._value(user, "self", False))

	@classmethod
	def isBot(cls, user):
		return user is not None and bool(cls._value(user, "bot", False))

	@classmethod
	def getColorId(cls, user):
		if user is None:
			return 0
		return cls._integer(user, "color_id",
			cls._integer(user, "id", 0) % 7)

	@classmethod
	def getEmojiId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "color")
		return cls._integer(color, "background_emoji_id",
			cls._integer(user, "background_emoji_id", 0))

	@classmethod
	def getProfileColorId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "profile_color")
		return cls._integer(color, "color",
			cls._integer(user, "profile_color_id", -1))

	@classmethod
	def getOnlyProfileEmojiId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "profile_color")
		return cls._integer(color, "background_emoji_id",
			cls._integer(user, "profile_background_emoji_id", 0))

	@classmethod
	def getProfileEmojiId(cls, user):
		if user is None:
			return 0
		pattern = cls._integer(user, "emoji_status_pattern_document_id", 0)
		return pattern or cls.getOnlyProfileEmojiId(user)

	@classmethod
	def getProfileCollectibleId(cls, user):
		return cls._integer(user, "emoji_status_collectible_id", 0)

	@classmethod
	def getEmojiStatusDocumentId(cls, user):
		return cls._integer(user, "emoji_status_document_id", 0)

	@classmethod
	def isReplyUser(cls, user_id):
		return user_id in (708513, cls.REPLY_BOT)

	@classmethod
	def isAnonymous(cls, user_id):
		return user_id == cls.ANONYMOUS

	@classmethod
	def getPublicUsername(cls, user, editable=False):
		if user is None:
			return None
		username = cls._value(user, "username")
		if isinstance(username, str) and username:
			return username
		for item in cls._value(user, "usernames", ()) or ():
			active = bool(cls._value(item, "active", False))
			can_edit = bool(cls._value(item, "editable", False))
			value = cls._value(item, "username")
			if (active or editable and can_edit) and isinstance(value, str) and value:
				return value
		return None

	@classmethod
	def hasPublicUsername(cls, user, username):
		if user is None or not isinstance(username, str):
			return False
		if username.casefold() == (cls._value(user, "username", "") or "").casefold():
			return True
		for item in cls._value(user, "usernames", ()) or ():
			value = cls._value(item, "username", "") or ""
			if cls._value(item, "active", False) and username.casefold() == value.casefold():
				return True
		return False

	@classmethod
	def getUserName(cls, user):
		if user is None or cls.isDeleted(user):
			return "Hidden Name"
		name = " ".join(part for part in (
			cls._value(user, "first_name", ""),
			cls._value(user, "last_name", "")) if isinstance(part, str) and part)
		return name or "Hidden Name"

	@classmethod
	def getFirstName(cls, user, allowShort=True):
		if user is None or cls.isDeleted(user):
			return "DELETED"
		first = cls._value(user, "first_name", "") or ""
		last = cls._value(user, "last_name", "") or ""
		if not first:
			first = last
		elif not allowShort and len(first) <= 2:
			return cls.getUserName(user)
		return first or "Hidden Name"

	@classmethod
	def getForcedFirstName(cls, user):
		if user is None or cls.isDeleted(user):
			return "Hidden Name"
		name = cls._value(user, "first_name", "") or cls._value(
			user, "last_name", "") or "Hidden Name"
		index = name.find(" ", 2) if isinstance(name, str) else -1
		return name[:index] if index >= 0 else name

	@staticmethod
	def isService(user_id):
		return user_id in (333000, 777000, 42777)


class DialogObject:
	_ENCRYPTED_MASK = 0x4000000000000000
	_FOLDER_MASK = 0x2000000000000000
	_SIGN_MASK = 0x8000000000000000
	_ID_MASK = 0xFFFFFFFF

	@staticmethod
	def _valid_dialog_id(dialog_id):
		return isinstance(dialog_id, int) and not isinstance(dialog_id, bool)

	@staticmethod
	def isEncryptedDialog(dialog_id):
		return bool(DialogObject._valid_dialog_id(dialog_id)
			and dialog_id & DialogObject._ENCRYPTED_MASK
			and not dialog_id & DialogObject._SIGN_MASK)

	@staticmethod
	def isFolderDialogId(dialog_id):
		return bool(DialogObject._valid_dialog_id(dialog_id)
			and dialog_id & DialogObject._FOLDER_MASK
			and not dialog_id & DialogObject._SIGN_MASK)

	@staticmethod
	def isChannel(dialog):
		if dialog is None:
			return False
		flags = getattr(dialog, "flags", 0)
		return bool(getattr(dialog, "is_channel", False)
			or isinstance(flags, int) and not isinstance(flags, bool) and flags & 1)

	@staticmethod
	def isChatDialog(dialog_id):
		return (DialogObject._valid_dialog_id(dialog_id) and dialog_id < 0
			and not DialogObject.isEncryptedDialog(dialog_id)
			and not DialogObject.isFolderDialogId(dialog_id))

	@staticmethod
	def isUserDialog(dialog_id):
		return (DialogObject._valid_dialog_id(dialog_id) and dialog_id > 0
			and not DialogObject.isEncryptedDialog(dialog_id)
			and not DialogObject.isFolderDialogId(dialog_id))

	@staticmethod
	def makeEncryptedDialogId(chat_id):
		return DialogObject._ENCRYPTED_MASK | (chat_id & DialogObject._ID_MASK)

	@staticmethod
	def getEncryptedChatId(dialog_id):
		return dialog_id & DialogObject._ID_MASK

	@staticmethod
	def makeFolderDialogId(folder_id):
		return DialogObject._FOLDER_MASK | (folder_id & DialogObject._ID_MASK)

	@staticmethod
	def getFolderId(dialog_id):
		return dialog_id & DialogObject._ID_MASK

	@staticmethod
	def getDialogId(obj):
		if obj is None:
			return 0
		kind = getattr(obj, "kind", None)
		if kind == "self":
			return 0
		if kind in {"user", "chat", "channel"}:
			value = getattr(obj, "id", getattr(obj,
				{"user": "user_id", "chat": "chat_id",
				"channel": "channel_id"}[kind], 0))
			return value if kind == "user" else -value
		for field, sign in (("user_id", 1), ("chat_id", -1),
				("channel_id", -1)):
			value = getattr(obj, field, 0)
			if isinstance(value, int) and not isinstance(value, bool) and value:
				return sign * value
		value = getattr(obj, "id", 0)
		if isinstance(value, bool) or not isinstance(value, int):
			return 0
		if hasattr(obj, "first_name") or hasattr(obj, "bot"):
			return value
		if hasattr(obj, "title") or hasattr(obj, "participants_count"):
			return -value
		return 0

	@staticmethod
	def getPeerDialogId(peer):
		return DialogObject.getDialogId(peer)

	@staticmethod
	def getLastMessageOrDraftDate(dialog, draft):
		last_message = getattr(dialog, "last_message_date", 0) if dialog else 0
		draft_date = getattr(draft, "date", 0) if draft else 0
		return draft_date if draft and draft_date >= last_message else last_message


class UserConfig:
	_instances = {}
	MAX_ACCOUNT_DEFAULT_COUNT = 3
	MAX_ACCOUNT_COUNT = 4
	selectedAccount = -1

	@staticmethod
	def getInstance(account):
		_validate_account(account, "UserConfig")
		return UserConfig._instances.setdefault(account, UserConfig(account))

	def __init__(self, account):
		self.account = account

	def getClientUserId(self):
		context = _peer_context_for_account(self.account)
		value = context.get("self_user_id", 0)
		if isinstance(value, bool):
			return 0
		if isinstance(value, int):
			return value
		if isinstance(value, float) and value.is_integer():
			return int(value)
		return 0

	def isClientActivated(self):
		return self.getClientUserId() > 0

	def getCurrentUser(self):
		context = _peer_context_for_account(self.account)
		user = context.get("self_user")
		return SimpleNamespace(**user) if isinstance(user, dict) else None

	@staticmethod
	def getActivatedAccountsCount():
		from client_utils import _account_contexts
		return sum(1 for context in _account_contexts.values()
			if isinstance(context, dict) and _valid_self_user_id(
				context.get("self_user_id")))


def _valid_self_user_id(value):
	return (isinstance(value, int) and not isinstance(value, bool) and value > 0
		or isinstance(value, float) and value.is_integer() and value > 0)


class TLContact:
	def __init__(self, user_id=0, mutual=False):
		self.user_id = int(user_id)
		self.mutual = bool(mutual)


class ContactsController:
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "ContactsController")
		return cls._instances.setdefault(account, cls(account))

	@property
	def contactsLoaded(self):
		return bool(_peer_context_for_account(self.account).get(
			"contacts_loaded", False))

	@property
	def contacts(self):
		values = _peer_context_for_account(self.account).get("contacts", [])
		if not isinstance(values, list):
			return _MutableVector()
		return _MutableVector(TLContact(item.get("user_id", 0),
			item.get("mutual", False)) for item in values
			if isinstance(item, dict))

	@property
	def contactsDict(self):
		return _JavaMap({contact.user_id: contact for contact in self.contacts})

	def isContact(self, userId):
		if isinstance(userId, bool) or not isinstance(userId, (int, float)):
			return False
		if isinstance(userId, float) and not userId.is_integer():
			return False
		userId = int(userId)
		return any(isinstance(item, dict) and item.get("user_id") == userId
			for item in _peer_context_for_account(self.account).get(
				"contacts", []))

	def isLoadingContacts(self):
		return bool(_peer_context_for_account(self.account).get(
			"contacts_loading", False))


class AccountInstance:
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "AccountInstance")
		return cls._instances.setdefault(account, cls(account))

	def getMessagesController(self):
		return MessagesController.getInstance(self.account)

	def getUserConfig(self):
		return UserConfig.getInstance(self.account)

	def getContactsController(self):
		return ContactsController.getInstance(self.account)

	def getConnectionsManager(self):
		return ConnectionsManager.getInstance(self.account)

	def getNotificationCenter(self):
		return NotificationCenter.getInstance(self.account)

	def getSendMessagesHelper(self):
		from android_telegram import _SendMessagesHelper
		return _SendMessagesHelper.getInstance(self.account)


class InputChannel:
	def __init__(self, channel_id, access_hash):
		self.channel_id = channel_id
		self.access_hash = int(access_hash)


class InputPeer:
	def __init__(self, kind, peer_id, access_hash=0):
		self.kind = kind
		self.id = int(peer_id)
		self.access_hash = int(access_hash)


class _InputPeerUser(InputPeer):
	def __init__(self, user_id=0, access_hash=0):
		super().__init__("user", user_id, access_hash)
		self.user_id = self.id


class _InputPeerChat(InputPeer):
	def __init__(self, chat_id=0):
		super().__init__("chat", chat_id)
		self.chat_id = self.id


class _InputPeerChannel(InputPeer):
	def __init__(self, channel_id=0, access_hash=0):
		super().__init__("channel", channel_id, access_hash)
		self.channel_id = self.id


class _InputPeerSelf(InputPeer):
	def __init__(self):
		super().__init__("self", 0)


class InputUser:
	def __init__(self, user_id=0, access_hash=0):
		self.kind = "user"
		self.id = int(user_id)
		self.user_id = self.id
		self.access_hash = int(access_hash)


class _InputUserSelf(InputUser):
	def __init__(self):
		super().__init__()
		self.kind = "self"


class InputDialogPeer:
	def __init__(self, kind, value):
		self.kind = kind
		if kind == "peer":
			self.peer = value
		elif kind == "folder":
			self.folder_id = int(value)
		elif kind == "community":
			self.community = value


class _InputDialogPeer(InputDialogPeer):
	def __init__(self, peer=None):
		super().__init__("peer", peer)


class _InputDialogPeerFolder(InputDialogPeer):
	def __init__(self, folder_id=0):
		super().__init__("folder", folder_id)


class _InputDialogPeerCommunity(InputDialogPeer):
	def __init__(self, community=None):
		super().__init__("community", community)


class _TLPeerEntity:
	def __init__(self, **values):
		self.__dict__.update(values)


class _TLUser(_TLPeerEntity):
	pass


class _TLChat(_TLPeerEntity):
	pass


class _TLChannel(_TLPeerEntity):
	pass


class MessagesController:
	_instances = {}

	def __init__(self, account=None):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "MessagesController")
		return cls._instances.setdefault(account, cls(account))

	def getChat(self, chat_id):
		if isinstance(chat_id, bool) or not isinstance(chat_id, int):
			return None
		chat = _peer_context_for_account(self.account).get("chat")
		if not isinstance(chat, dict) or chat.get("id") != chat_id:
			return None
		return (_TLChannel if chat.get("is_channel", False) else _TLChat)(**chat)

	def getChatFull(self, chat_id):
		chat = self.getChat(chat_id)
		if chat is None or not getattr(chat, "full_loaded", False):
			return None
		return SimpleNamespace(id=chat.id, about=getattr(chat, "about", ""),
			participants_count=getattr(chat, "participants_count", 0),
			full_loaded=True)

	def getUser(self, user_id):
		if isinstance(user_id, bool) or not isinstance(user_id, int):
			return None
		context = _peer_context_for_account(self.account)
		for user in (context.get("self_user"), context.get("user")):
			if isinstance(user, dict) and user.get("id") == user_id:
				return _TLUser(**user)
		for user in context.get("contact_users", []):
			if isinstance(user, dict) and user.get("id") == user_id:
				return _TLUser(**user)
		return None

	def getUserFull(self, user_id):
		user = self.getUser(user_id)
		if user is None or not getattr(user, "full_loaded", False):
			return None
		return SimpleNamespace(id=user_id, user_id=user_id,
			about=getattr(user, "about", ""), full_loaded=True)

	def getUserOrChat(self, dialog_id):
		"""Resolve Telegram's signed dialog ID to its cached user or chat."""
		if isinstance(dialog_id, bool) or not isinstance(dialog_id, int) or not dialog_id:
			return None
		return self.getChat(-dialog_id) if dialog_id < 0 else self.getUser(dialog_id)

	def getDialog(self, dialog_id):
		dialog = _peer_context_for_account(self.account).get("dialog")
		if not isinstance(dialog, dict) or dialog.get("id") != dialog_id:
			return None
		return SimpleNamespace(**dialog)

	def getEncryptedChat(self, chat_id):
		encrypted = _peer_context_for_account(self.account).get("encrypted_chat")
		if not isinstance(encrypted, dict) or encrypted.get("id") != chat_id:
			return None
		return SimpleNamespace(**encrypted)

	def getInputChannel(self, channel_id):
		chat = self.getChat(channel_id)
		if chat is None or not getattr(chat, "is_channel", False):
			return None
		return InputChannel(channel_id, getattr(chat, "access_hash", 0))

	def getInputPeer(self, dialog_id):
		if isinstance(dialog_id, bool) or not isinstance(dialog_id, int):
			return None
		context = _peer_context_for_account(self.account)
		if dialog_id == context.get("self_user_id"):
			return _InputPeerSelf()
		if dialog_id < 0:
			chat = self.getChat(-dialog_id)
			if chat is None:
				return None
			if getattr(chat, "is_channel", False):
				return _InputPeerChannel(chat.id, getattr(chat, "access_hash", 0))
			return _InputPeerChat(chat.id)
		user = self.getUser(dialog_id)
		if user is None:
			return None
		return _InputPeerUser(user.id, getattr(user, "access_hash", 0))

	def getInputUser(self, user):
		if isinstance(user, InputPeer):
			if user.kind == "self":
				return _InputUserSelf()
			if user.kind != "user":
				return None
			user_id = user.id
			access_hash = user.access_hash
		elif isinstance(user, int) and not isinstance(user, bool):
			user_id = user
			access_hash = None
		elif hasattr(user, "id"):
			user_id = user.id
			access_hash = getattr(user, "access_hash", 0)
		else:
			return None
		context = _peer_context_for_account(self.account)
		if user_id == context.get("self_user_id"):
			return _InputUserSelf()
		if access_hash is None:
			user = self.getUser(user_id)
			if user is None:
				return None
			access_hash = getattr(user, "access_hash", 0)
		return InputUser(user_id, access_hash)

	def openByUserName(self, username, fragment=None, type=1, progress=None):
		if fragment is None:
			return False
		if not isinstance(username, str) or not username.strip():
			raise ValueError("openByUserName requires a non-empty username")
		if (isinstance(type, bool) or not isinstance(type, int)
				or type not in {0, 1, 2, 3}):
			raise ValueError("openByUserName type must be between 0 and 3")
		username = username.strip().lstrip("@")
		if not username:
			raise ValueError("openByUserName requires a non-empty username")
		from desktop_effects import emit_effect
		emit_effect({"type": "open_username", "account": self.account,
			"username": username, "open_type": type})
		return True


class _DesktopPluginSettingsActivity:
	"""Marker carrying a plugin ID to the native Desktop settings screen."""

	def __init__(self, plugin):
		plugin_id = getattr(plugin, "getId", None)
		if callable(plugin_id):
			plugin_id = plugin_id()
		if not isinstance(plugin_id, str) or not plugin_id:
			plugin_id = getattr(plugin, "id", None)
		if not isinstance(plugin_id, str) or not plugin_id:
			raise ValueError("PluginSettingsActivity requires a plugin model with an ID")
		self.plugin = plugin
		self.plugin_id = plugin_id


class DesktopFragment:
	"""Read-only fragment context for the open desktop peer."""
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account):
		_validate_account(account, "DesktopFragment")
		return cls._instances.setdefault(account, cls(account))

	def getDialogId(self):
		value = _peer_context_for_account(self.account).get("dialog_id", 0)
		return value if isinstance(value, int) and not isinstance(value, bool) else 0

	def getTopicId(self):
		context = _peer_context_for_account(self.account)
		value = context.get("topic_id", context.get("thread_id", 0))
		return value if isinstance(value, int) and not isinstance(value, bool) else 0

	def getCurrentChat(self):
		chat = _peer_context_for_account(self.account).get("chat")
		return SimpleNamespace(**chat) if isinstance(chat, dict) else None

	def getCurrentEncryptedChat(self):
		chat = _peer_context_for_account(self.account).get("encrypted_chat")
		return SimpleNamespace(**chat) if isinstance(chat, dict) else None

	def getChatMode(self):
		return 0

	def getSavedDialogId(self):
		return 0

	def getMergeDialogId(self):
		return 0

	def getMessagesController(self):
		return MessagesController.getInstance(self.account)

	def getConnectionsManager(self):
		return ConnectionsManager.getInstance(self.account)

	def getUserConfig(self):
		return UserConfig.getInstance(self.account)

	def getParentActivity(self):
		# Portable dialog helpers need a non-null context; Android widgets still
		# fail explicitly and let plugins use their Qt-backed fallback.
		return _DesktopActivityContext.instance()

	def presentFragment(self, fragment, *args, **kwargs):
		if not isinstance(fragment, _DesktopPluginSettingsActivity):
			raise NotImplementedError(
				"Desktop navigation only supports the exteraGram plugin settings screen")
		from desktop_effects import emit_effect
		emit_effect({"type": "open_plugin_settings",
			"plugin_id": fragment.plugin_id})
		return True


class LaunchActivity:
	@staticmethod
	def getSafeLastFragment():
		from client_utils import get_last_fragment
		return get_last_fragment()


class _DesktopTheme:
	_colors = {
		"key_dialogBackground": 0xFFFFFFFF,
		"key_dialogTextBlack": 0xFF202124,
		"key_dialogTextHint": 0xFF777777,
		"key_dialogTextLink": 0xFF3390EC,
		"key_checkbox": 0xFF8A8A8A,
		"key_checkboxCheck": 0xFF3390EC,
	}

	@staticmethod
	def getColor(key):
		return _DesktopTheme._colors.get(key, 0xFF202124)

	def __getattr__(self, name):
		if name.startswith("key_"):
			return name
		raise AttributeError(name)


from tl_shims import RequestDelegate, TLObject


class TLRequest(TLObject):
	method = ""

	def __init__(self):
		self.channel = None
		self.chat_id = 0


class _GetFullChannel(TLRequest):
	method = "channels.getFullChannel"


class _GetFullChat(TLRequest):
	method = "messages.getFullChat"


class _GetFullUser(TLRequest):
	method = "users.getFullUser"

	def __init__(self):
		super().__init__()
		self.id = None


class _GetContacts(TLRequest):
	method = "contacts.getContacts"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _SearchContacts(TLRequest):
	method = "contacts.search"

	def __init__(self):
		super().__init__()
		self.q = ""
		self.limit = 20


class _ResolveUsername(TLRequest):
	method = "contacts.resolveUsername"

	def __init__(self):
		super().__init__()
		self.username = ""
		self.referer = None


class _ResolvePhone(TLRequest):
	method = "contacts.resolvePhone"

	def __init__(self):
		super().__init__()
		self.phone = ""


class _GetBlocked(TLRequest):
	method = "contacts.getBlocked"

	def __init__(self):
		super().__init__()
		self.offset = 0
		self.limit = 100
		self.my_stories_from = False


class _GetDialogFilters(TLRequest):
	method = "messages.getDialogFilters"


class _GetContactIDs(TLRequest):
	method = "contacts.getContactIDs"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetContactStatuses(TLRequest):
	method = "contacts.getStatuses"


class _ReadMessageContents(TLRequest):
	method = "messages.readMessageContents"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetMessages(TLRequest):
	method = "messages.getMessages"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetMessageEditData(TLRequest):
	method = "messages.getMessageEditData"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = 0


class _GetChannelMessages(TLRequest):
	method = "channels.getMessages"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.id = _MutableVector()


class _GetPollResults(TLRequest):
	method = "messages.getPollResults"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.poll_hash = 0


class _GetChats(TLRequest):
	method = "messages.getChats"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetUsers(TLRequest):
	method = "users.getUsers"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetHistory(TLRequest):
	method = "messages.getHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.offset_id = 0
		self.offset_date = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _InputDocumentFileLocation:
	"""Document location used by Telegram's upload.getFile API."""
	kind = "document"

	def __init__(self):
		self.id = 0
		self.access_hash = 0
		self.file_reference = b""
		self.thumb_size = ""


class _GetFile(TLRequest):
	method = "upload.getFile"

	def __init__(self):
		super().__init__()
		self.location = None
		self.offset = 0
		self.limit = 128 * 1024


class _SearchMessages(TLRequest):
	method = "messages.search"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.q = ""
		self.min_date = 0
		self.max_date = 0
		self.offset_id = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _GetReplies(TLRequest):
	method = "messages.getReplies"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.offset_id = 0
		self.offset_date = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _GetDialogs(TLRequest):
	method = "messages.getDialogs"

	def __init__(self):
		super().__init__()
		self.folder_id = 0
		self.offset_date = 0
		self.offset_id = 0
		self.offset_peer = None
		self.limit = 100
		self.hash = 0


class _GetPeerDialogs(TLRequest):
	method = "messages.getPeerDialogs"

	def __init__(self):
		super().__init__()
		self.peers = _MutableVector()


class _GetPinnedDialogs(TLRequest):
	method = "messages.getPinnedDialogs"

	def __init__(self):
		super().__init__()
		self.folder_id = 0


class _GetMessageReactionsList(TLRequest):
	method = "messages.getMessageReactionsList"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = 0
		self.reaction = None
		self.offset = ""
		self.limit = 100


class _GetMessageReadParticipants(TLRequest):
	method = "messages.getMessageReadParticipants"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0


class _GetMessagesViews(TLRequest):
	method = "messages.getMessagesViews"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = _MutableVector()
		self.increment = False


class _GetAvailableReactions(TLRequest):
	method = "messages.getAvailableReactions"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _SendReaction(TLRequest):
	method = "messages.sendReaction"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.reaction = _MutableVector()
		self.big = False
		self.add_to_recent = False


class _ReactionEmoji:
	kind = "emoji"

	def __init__(self, emoticon=""):
		self.emoticon = emoticon


class _ReactionCustomEmoji:
	kind = "custom_emoji"

	def __init__(self, document_id=0):
		self.document_id = document_id


class _ReactionPaid:
	kind = "paid"


class _InputReplyToMessage:
	def __init__(self, reply_to_msg_id=0, top_msg_id=0):
		self.reply_to_msg_id = int(reply_to_msg_id)
		self.top_msg_id = int(top_msg_id)


class _InlineButtonTypeUrl:
	kind = "url"

	def __init__(self, url=""):
		self.url = url


class _InlineButtonTypeUrlAuth:
	kind = "url_auth"

	def __init__(self, url="", fwd_text=None, button_id=0):
		self.url = url
		self.fwd_text = fwd_text
		self.button_id = button_id


class _InlineButtonTypeWebView:
	kind = "webview"

	def __init__(self, url=""):
		self.url = url


class _InlineButtonTypeCallback:
	kind = "callback"

	def __init__(self, data=b"", requires_password=False):
		self.data = data
		self.requires_password = requires_password


class _InlineButtonTypeGame:
	kind = "game"


class _InlineButtonTypeBuy:
	kind = "buy"


class _InlineButtonTypeSwitchInline:
	kind = "switch_inline"

	def __init__(self, query="", same_peer=False):
		self.query = query
		self.same_peer = same_peer
		self.peer_types = _MutableVector()


class _InlineQueryPeerType:
	def __init__(self, kind):
		self.kind = kind


class _InlineButtonTypeUserProfile:
	kind = "user_profile"

	def __init__(self, user_id=0):
		self.user_id = user_id


class _InlineButtonTypeCopy:
	kind = "copy"

	def __init__(self, copy_text=""):
		self.copy_text = copy_text


class _InlineButtonTypeDisabled:
	kind = "disabled"


class _KeyboardButtonStyle:
	def __init__(self):
		self.bg_primary = False
		self.bg_danger = False
		self.bg_success = False
		self.icon = None


class _KeyboardInlineButton:
	def __init__(self, text="", button_type=None):
		self.text = text
		self.type = button_type
		self.style = None


class _KeyboardInlineButtonRow:
	def __init__(self):
		self.buttons = _MutableVector()


class _ReplyInlineMarkup:
	def __init__(self):
		self.rows = _MutableVector()


class _SendMessage(TLRequest):
	method = "messages.sendMessage"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.message = ""
		self.random_id = 0
		self.reply_to = None
		self.reply_markup = None
		self.entities = _MutableVector()
		self.flags = 0


class _InputPhoto:
	def __init__(self):
		self.id = 0
		self.access_hash = 0
		self.file_reference = b""


class _InputDocument(_InputPhoto):
	pass


class _InputMediaPhoto:
	def __init__(self):
		self.id = None
		self.spoiler = False
		self.ttl_seconds = 0


class _InputMediaDocument:
	def __init__(self):
		self.id = None
		self.spoiler = False
		self.ttl_seconds = 0
		self.video_timestamp = 0
		self.query = ""


class _InputSingleMedia:
	def __init__(self):
		self.media = None
		self.random_id = 0
		self.message = ""
		self.entities = _MutableVector()
		self.flags = 0


class _SendMedia(TLRequest):
	method = "messages.sendMedia"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.media = None
		self.message = ""
		self.random_id = 0
		self.reply_to = None
		self.reply_markup = None
		self.entities = _MutableVector()
		self.flags = 0


class _SendMultiMedia(TLRequest):
	method = "messages.sendMultiMedia"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.multi_media = _MutableVector()
		self.reply_to = None
		self.flags = 0


class _MessageEntity:
	def __init__(self, kind, offset=0, length=0, **values):
		self.kind = kind
		self.offset = int(offset)
		self.length = int(length)
		for key, value in values.items():
			setattr(self, key, value)


def _entity_constructor(kind, extra=()):
	class Entity(_MessageEntity):
		def __init__(self, offset=0, length=0, *values):
			super().__init__(kind, offset, length,
				**dict(zip(extra, values)))
	name = {
		"text_link": "TextUrl",
		"custom_emoji": "CustomEmoji",
	}.get(kind, kind.title().replace("_", ""))
	return type("TL_messageEntity" + name, (Entity,), {})


class _ForwardMessages(TLRequest):
	method = "messages.forwardMessages"

	def __init__(self):
		super().__init__()
		self.from_peer = None
		self.to_peer = None
		self.id = _MutableVector()
		self.random_id = _MutableVector()
		self.top_msg_id = 0
		self.drop_author = False
		self.drop_media_captions = False


class _DeleteMessages(TLRequest):
	method = "messages.deleteMessages"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()
		self.revoke = True


class _DeleteChannelMessages(TLRequest):
	method = "channels.deleteMessages"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.id = _MutableVector()


class _GetChannelParticipant(TLRequest):
	method = "channels.getParticipant"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.participant = None


class _ChannelParticipantsFilter(TLObject):
	def __init__(self, kind, q=None, top_msg_id=None):
		self.kind = kind
		if q is not None:
			self.q = q
		if top_msg_id is not None:
			self.top_msg_id = top_msg_id


def _channel_participants_filter(kind, takes_query=False):
	if takes_query:
		def construct(q=""):
			return _ChannelParticipantsFilter(kind, q)
	else:
		def construct():
			return _ChannelParticipantsFilter(kind)
	return construct


def _channel_participants_mentions(q=None, top_msg_id=None):
	return _ChannelParticipantsFilter("mentions", q, top_msg_id)


class _GetChannelParticipants(TLRequest):
	method = "channels.getParticipants"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.filter = None
		self.offset = 0
		self.limit = 200
		self.hash = 0


class _MutableVector(list):
	def __init__(self, initial_capacity=0):
		if isinstance(initial_capacity, bool):
			raise TypeError("ArrayList capacity must be an integer")
		if isinstance(initial_capacity, int):
			if initial_capacity < 0:
				raise ValueError("ArrayList capacity must not be negative")
			super().__init__()
		else:
			super().__init__(initial_capacity)

	def size(self):
		return len(self)

	def get(self, index):
		return self[index]

	def set(self, index, value):
		previous = self[index]
		self[index] = value
		return previous

	def add(self, value):
		self.append(value)
		return True

	def addAll(self, values):
		previous = len(self)
		self.extend(values)
		return len(self) != previous

	def contains(self, value):
		return value in self

	def isEmpty(self):
		return not self

	def iterator(self):
		return _JavaIterator(self)

	def toArray(self):
		return _JavaArray(self)


class _SendMessagesHelper:
	"""Account-bound send helper plus media-preparation hook targets."""
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "SendMessagesHelper")
		return cls._instances.setdefault(account, cls(account))

	def sendMessage(self, params, parse_mode=None):
		from client_utils import send_message
		return send_message(params, parse_mode, account=self.account)

	@staticmethod
	def prepareSendingMedia(paths, *args, **kwargs):
		return paths

	@staticmethod
	def prepareSendingDocuments(paths, *args, **kwargs):
		return paths

	@staticmethod
	def prepareSendingDocument(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingDocumentInternal(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingPhoto(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingVideo(path, *args, **kwargs):
		return path


class _Browser:
	@staticmethod
	def openUrl(url, *args, **kwargs):
		return url


class _JavaIterator:
	def __init__(self, values):
		self._values = iter(values)
		self._pending = ...

	def hasNext(self):
		if self._pending is ...:
			self._pending = next(self._values, ...)
		return self._pending is not ...

	def next(self):
		if not self.hasNext():
			raise StopIteration
		value, self._pending = self._pending, ...
		return value

	def __iter__(self):
		return self

	def __next__(self):
		return self.next()


class _JavaMapEntry:
	def __init__(self, mapping, key):
		self._mapping = mapping
		self._key = key

	def getKey(self):
		return self._key

	def getValue(self):
		return self._mapping.get(self._key)

	def setValue(self, value):
		previous = self._mapping.get(self._key)
		self._mapping[self._key] = value
		return previous


class _JavaMap(dict):
	def put(self, key, value):
		previous = self.get(key)
		super().__setitem__(key, value)
		return previous

	def putAll(self, values):
		self.update(values)

	def containsKey(self, key):
		return key in self

	def containsValue(self, value):
		return value in self.values()

	def remove(self, key):
		return super().pop(key, None)

	def size(self):
		return len(self)

	def isEmpty(self):
		return not self

	def keySet(self):
		return _JavaSet(self.keys())

	def values(self):
		return _MutableVector(super().values())

	def entrySet(self):
		return _MutableVector(_JavaMapEntry(self, key) for key in self)


class _JavaSet(set):
	def add(self, value):
		if value in self:
			return False
		super().add(value)
		return True

	def contains(self, value):
		return value in self

	def remove(self, value):
		if value not in self:
			return False
		super().remove(value)
		return True

	def size(self):
		return len(self)

	def isEmpty(self):
		return not self

	def iterator(self):
		return _JavaIterator(self)


class _JavaCollections:
	@staticmethod
	def emptyList():
		return _MutableVector()

	@staticmethod
	def singletonList(value):
		return _MutableVector([value])

	@staticmethod
	def reverse(values):
		values.reverse()

	@staticmethod
	def sort(values, comparator=None):
		values.sort(key=comparator)

	@staticmethod
	def unmodifiableList(values):
		return tuple(values)


class _JavaArray(_MutableVector):
	@property
	def length(self):
		return len(self)


class _JavaArrays:
	@staticmethod
	def asList(*values):
		if len(values) == 1 and isinstance(values[0], (list, tuple)):
			values = tuple(values[0])
		return _MutableVector(values)

	@staticmethod
	def toString(values):
		return "[" + ", ".join(map(str, values)) + "]"

	@staticmethod
	def equals(left, right):
		return list(left) == list(right)

	@staticmethod
	def copyOf(values, new_length):
		result = list(values[:new_length])
		result.extend([None] * max(0, new_length - len(result)))
		return _JavaArray(result)

	@staticmethod
	def sort(values):
		values.sort()


class _JavaLocale:
	@staticmethod
	def getDefault():
		import locale
		language = locale.getlocale()[0] or "en"
		return SimpleNamespace(getLanguage=lambda: language.split("_", 1)[0].split("-", 1)[0])


class _JavaClassReflection:
	def __init__(self, target, name=None, component_type=None):
		self.target = target
		self._name = name
		self._component_type = component_type

	def getName(self):
		if self._name is not None:
			return self._name
		if self.target in _java_class_names:
			return _java_class_names[self.target]
		return getattr(self.target, "__module__", "") + "." + getattr(
			self.target, "__name__", type(self.target).__name__)

	def getSimpleName(self):
		if self.isArray():
			return self._component_type.getSimpleName() + "[]"
		name = self.getName()
		return name.rsplit(".", 1)[-1].rsplit("$", 1)[-1]

	def getCanonicalName(self):
		if self.isArray():
			component = self._component_type.getCanonicalName()
			return None if component is None else component + "[]"
		return self.getName()

	def getPackageName(self):
		if self.isArray():
			return self._component_type.getPackageName()
		name = self.getName()
		return name.rpartition(".")[0]

	def isPrimitive(self):
		return self._name in {"boolean", "byte", "char", "short", "int",
			"long", "float", "double", "void"}

	def isArray(self):
		return self._component_type is not None

	def getModifiers(self):
		return _JavaModifier.PUBLIC

	def getComponentType(self):
		return self._component_type

	def isInstance(self, value):
		return isinstance(value, self.target)

	def isAssignableFrom(self, other):
		from hook_utils import java_class
		other = java_class(other)
		if other is None:
			return False
		try:
			return issubclass(other.target, self.target)
		except TypeError:
			return False

	def getSuperclass(self):
		parent = getattr(self.target, "__base__", None)
		if parent is None or parent is object:
			return None
		return _JavaClassReflection(parent)

	def getDeclaredMethod(self, name, *parameter_types):
		from hook_utils import get_method
		if not isinstance(self.target, type) or name not in vars(self.target):
			raise LookupError(f"No declared desktop shim method {self.getName()}.{name}")
		method = get_method(self.target, name, *parameter_types)
		if method is None:
			raise LookupError(f"No desktop shim method {self.getName()}.{name}")
		return method

	def getMethod(self, name, *parameter_types):
		from hook_utils import get_method
		if not isinstance(self.target, type) or not isinstance(name, str) or name.startswith("_"):
			raise LookupError(f"No public desktop shim method {self.getName()}.{name}")
		for owner in self.target.__mro__:
			if name not in vars(owner):
				continue
			method = get_method(owner, name, *parameter_types)
			if method is not None:
				return method
		raise LookupError(f"No public desktop shim method {self.getName()}.{name}")

	def getDeclaredConstructor(self, *parameter_types):
		from hook_utils import get_constructor
		constructor = get_constructor(self.target, *parameter_types)
		if constructor is None:
			types = ", ".join(map(str, parameter_types))
			raise LookupError(f"No desktop shim constructor {self.getName()}({types})")
		return constructor

	def getConstructor(self, *parameter_types):
		return self.getDeclaredConstructor(*parameter_types)

	def getDeclaredField(self, name):
		from hook_utils import get_field
		if (not isinstance(self.target, type) or name not in vars(self.target)
				and name not in getattr(self.target, "__annotations__", {})):
			raise LookupError(f"No declared desktop shim field {self.getName()}.{name}")
		field = get_field(self.target, name)
		if field is None:
			raise LookupError(f"No desktop shim field {self.getName()}.{name}")
		return field

	def getField(self, name):
		from hook_utils import get_field
		if not isinstance(self.target, type) or not isinstance(name, str) or name.startswith("_"):
			raise LookupError(f"No public desktop shim field {self.getName()}.{name}")
		for owner in self.target.__mro__:
			if name not in vars(owner) and name not in getattr(owner, "__annotations__", {}):
				continue
			field = get_field(owner, name)
			if field is not None:
				return field
		raise LookupError(f"No public desktop shim field {self.getName()}.{name}")


class _JavaObject:
	def getClass(self):
		return _JavaClassReflection(type(self))

	def equals(self, other):
		return self is other

	def hashCode(self):
		return hash(self)

	def toString(self):
		return str(self)


class _JavaString(str):
	def length(self):
		return len(self.encode("utf-16-le")) // 2

	def charAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("String index must be an integer")
		encoded = self.encode("utf-16-le")
		start = index * 2
		if index < 0 or start + 2 > len(encoded):
			raise IndexError("String index out of bounds")
		return chr(int.from_bytes(encoded[start:start + 2], "little"))


class _JavaSystem:
	@staticmethod
	def currentTimeMillis():
		return int(time.time() * 1000)

	@staticmethod
	def nanoTime():
		return time.perf_counter_ns()

	@staticmethod
	def arraycopy(source, source_pos, destination, destination_pos, length):
		values = (source_pos, destination_pos, length)
		if any(isinstance(value, bool) or not isinstance(value, int)
				for value in values):
			raise TypeError("arraycopy indexes and length must be integers")
		if source is None or destination is None:
			raise TypeError("arraycopy source and destination must not be None")
		if source_pos < 0 or destination_pos < 0 or length < 0:
			raise IndexError("arraycopy indexes and length must be non-negative")
		if source_pos + length > len(source) or destination_pos + length > len(destination):
			raise IndexError("arraycopy range exceeds array bounds")
		copied = [source[source_pos + offset] for offset in range(length)]
		for offset, value in enumerate(copied):
			destination[destination_pos + offset] = value

	@staticmethod
	def identityHashCode(value):
		return 0 if value is None else id(value) & 0x7FFFFFFF

	@staticmethod
	def lineSeparator():
		return os.linesep

	@staticmethod
	def gc():
		return gc.collect()


class _JavaMath:
	PI = math.pi
	E = math.e

	@staticmethod
	def abs(value): return abs(value)
	@staticmethod
	def min(first, second):
		if math.isnan(first) or math.isnan(second): return float("nan")
		if first == second == 0: return -0.0 if math.copysign(1, first) < 0 or math.copysign(1, second) < 0 else 0.0
		return first if first < second else second
	@staticmethod
	def max(first, second):
		if math.isnan(first) or math.isnan(second): return float("nan")
		if first == second == 0: return 0.0 if math.copysign(1, first) > 0 or math.copysign(1, second) > 0 else -0.0
		return first if first > second else second
	@staticmethod
	def round(value): return math.floor(float(value) + 0.5)
	@staticmethod
	def ceil(value): return float(math.ceil(value))
	@staticmethod
	def floor(value): return float(math.floor(value))
	@staticmethod
	def rint(value): return float(round(value))
	@staticmethod
	def sqrt(value): return math.sqrt(value)
	@staticmethod
	def cbrt(value): return math.copysign(abs(value) ** (1.0 / 3.0), value)
	@staticmethod
	def pow(base, exponent): return math.pow(base, exponent)
	@staticmethod
	def exp(value): return math.exp(value)
	@staticmethod
	def log(value): return math.log(value)
	@staticmethod
	def log10(value): return math.log10(value)
	@staticmethod
	def sin(value): return math.sin(value)
	@staticmethod
	def cos(value): return math.cos(value)
	@staticmethod
	def tan(value): return math.tan(value)
	@staticmethod
	def asin(value): return math.asin(value)
	@staticmethod
	def acos(value): return math.acos(value)
	@staticmethod
	def atan(value): return math.atan(value)
	@staticmethod
	def atan2(y, x): return math.atan2(y, x)
	@staticmethod
	def toRadians(degrees): return math.radians(degrees)
	@staticmethod
	def toDegrees(radians): return math.degrees(radians)
	@staticmethod
	def signum(value):
		if math.isnan(value) or value == 0: return value
		return math.copysign(1.0, value)
	@staticmethod
	def copySign(magnitude, sign): return math.copysign(magnitude, sign)
	@staticmethod
	def hypot(x, y): return math.hypot(x, y)
	@staticmethod
	def IEEEremainder(value, divisor): return math.remainder(value, divisor)
	@staticmethod
	def random(): return random.random()
	@staticmethod
	def floorDiv(dividend, divisor):
		if divisor == 0: raise ZeroDivisionError("integer division by zero")
		return dividend // divisor
	@staticmethod
	def floorMod(dividend, divisor):
		return dividend - _JavaMath.floorDiv(dividend, divisor) * divisor
	@staticmethod
	def addExact(first, second): return _JavaMath._checked_integer(first + second)
	@staticmethod
	def subtractExact(first, second): return _JavaMath._checked_integer(first - second)
	@staticmethod
	def multiplyExact(first, second): return _JavaMath._checked_integer(first * second)
	@staticmethod
	def toIntExact(value): return _JavaMath._checked_integer(value, 32)
	@staticmethod
	def _checked_integer(value, bits=64):
		minimum, maximum = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("exact arithmetic requires integers")
		if not minimum <= value <= maximum:
			raise ArithmeticError("integer overflow")
		return value


class _JavaStringBuilder(_JavaObject):
	def __init__(self, value=""):
		self._parts = [str(value)]

	def append(self, value):
		self._parts.append("null" if value is None else str(value))
		return self

	def length(self):
		return len(str(self))

	def toString(self):
		return str(self)

	def __str__(self):
		return "".join(self._parts)


class _DesktopFile:
	separator = os.sep
	separatorChar = os.sep
	pathSeparator = os.pathsep
	pathSeparatorChar = os.pathsep
	__slots__ = ("path",)

	def __init__(self, path, child=None):
		self.path = os.path.join(os.fspath(path), os.fspath(child)) \
			if child is not None else os.fspath(path)

	def getPath(self):
		return self.path

	def getAbsolutePath(self):
		return os.path.abspath(self.path)

	def getAbsoluteFile(self):
		return _DesktopFile(self.getAbsolutePath())

	def getCanonicalPath(self):
		return os.path.realpath(self.path)

	def getCanonicalFile(self):
		return _DesktopFile(self.getCanonicalPath())

	def getParent(self):
		parent = os.path.dirname(self.path.rstrip(os.sep))
		return parent or None

	def getParentFile(self):
		parent = self.getParent()
		return _DesktopFile(parent) if parent is not None else None

	def exists(self):
		return os.path.exists(self.path)

	def isFile(self):
		return os.path.isfile(self.path)

	def isDirectory(self):
		return os.path.isdir(self.path)

	def canRead(self):
		return os.access(self.path, os.R_OK)

	def canWrite(self):
		return os.access(self.path, os.W_OK)

	def canExecute(self):
		return os.access(self.path, os.X_OK)

	def length(self):
		try:
			return os.path.getsize(self.path) if self.isFile() else 0
		except OSError:
			return 0

	def lastModified(self):
		try:
			return int(os.path.getmtime(self.path) * 1000)
		except OSError:
			return 0

	def setLastModified(self, timestamp):
		if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
			return False
		try:
			os.utime(self.path, (timestamp / 1000, timestamp / 1000))
			return True
		except OSError:
			return False

	def mkdir(self):
		try:
			os.mkdir(self.path)
			return True
		except OSError:
			return False

	def mkdirs(self):
		try:
			os.makedirs(self.path)
			return True
		except OSError:
			return False

	def createNewFile(self):
		try:
			descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
				0o666)
			os.close(descriptor)
			return True
		except FileExistsError:
			return False
		except OSError:
			return False

	def delete(self):
		try:
			os.rmdir(self.path) if self.isDirectory() else os.remove(self.path)
			return True
		except OSError:
			return False

	def list(self, filename_filter=None):
		try:
			entries = os.listdir(self.path)
		except OSError:
			return None
		if filename_filter is not None:
			entries = [name for name in entries
				if filename_filter.accept(self, name)]
		return entries

	def listFiles(self, file_filter=None, filename_filter=None):
		names = self.list(filename_filter)
		if names is None:
			return None
		files = [_DesktopFile(self, name) for name in names]
		return [file for file in files if file_filter is None or
			file_filter.accept(file)]

	def renameTo(self, destination):
		try:
			os.rename(self.path, os.fspath(destination))
			return True
		except OSError:
			return False

	def getTotalSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).total
		except OSError:
			return 0

	def getFreeSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).free
		except OSError:
			return 0

	def getUsableSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).free
		except OSError:
			return 0

	def isHidden(self):
		return self.getName().startswith(".")

	def setReadOnly(self):
		try:
			os.chmod(self.path, os.stat(self.path).st_mode & ~0o222)
			return True
		except OSError:
			return False

	def getName(self):
		return os.path.basename(self.path.rstrip(os.sep))

	def toURI(self):
		from pathlib import Path
		return _DesktopUri(Path(self.getAbsolutePath()).as_uri())

	def __eq__(self, other):
		return isinstance(other, _DesktopFile) and os.path.normcase(
			self.getAbsolutePath()) == os.path.normcase(other.getAbsolutePath())

	def __hash__(self):
		return hash(os.path.normcase(self.getAbsolutePath()))

	def __fspath__(self):
		return self.path

	def __str__(self):
		return self.getAbsolutePath()


class _AndroidContext:
	CLIPBOARD_SERVICE = "clipboard"
	NSD_SERVICE = "servicediscovery"
	MODE_PRIVATE = 0
	MODE_WORLD_READABLE = 1
	MODE_WORLD_WRITEABLE = 2
	MODE_MULTI_PROCESS = 4

	def getSystemService(self, name):
		if name == self.CLIPBOARD_SERVICE:
			return _DesktopClipboard.Manager()
		if name == self.NSD_SERVICE:
			return NsdManager.getInstance()
		return None

	def getSharedPreferences(self, name, mode=MODE_PRIVATE):
		if not isinstance(name, str) or not name or any(
			character in name for character in ("/", "\\", "\0")):
			raise ValueError("SharedPreferences name must be a non-empty filename")
		if isinstance(mode, bool) or not isinstance(mode, int) or mode < 0:
			raise ValueError("SharedPreferences mode must be a non-negative integer")
		from file_utils import get_plugins_dir
		return _DesktopSharedPreferences.get(os.path.join(
			get_plugins_dir(), "shared_prefs", name + ".json"))


class _DesktopApplicationContext(_AndroidContext):
	def getFilesDir(self):
		from file_utils import get_files_dir
		return _DesktopFile(get_files_dir())

	def getCacheDir(self):
		return self._cache_path("android-cache")

	def getExternalCacheDir(self):
		return self._cache_path("android-external-cache")

	@staticmethod
	def _cache_path(name):
		from file_utils import get_cache_dir
		path = os.path.join(get_cache_dir(), name)
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)


class NsdServiceInfo:
	"""Android DNS-SD service metadata shape used by plugin APIs."""
	def __init__(self):
		self._service_name = ""
		self._service_type = ""
		self._port = 0
		self._attributes = {}

	def setServiceName(self, value):
		if not isinstance(value, str):
			raise TypeError("service name must be a string")
		self._service_name = value

	def getServiceName(self):
		return self._service_name

	def setServiceType(self, value):
		if not isinstance(value, str):
			raise TypeError("service type must be a string")
		self._service_type = value

	def getServiceType(self):
		return self._service_type

	def setPort(self, value):
		if isinstance(value, bool) or not isinstance(value, int) \
				or not 1 <= value <= 65535:
			raise ValueError("service port must be in range 1..65535")
		self._port = value

	def getPort(self):
		return self._port

	def setAttribute(self, key, value):
		if not isinstance(key, str) or not key or "=" in key:
			raise ValueError("service attribute key must be non-empty and contain no '='")
		if isinstance(value, str):
			value = value.encode("utf-8")
		elif isinstance(value, (bytes, bytearray)):
			value = bytes(value)
		else:
			raise TypeError("service attribute value must be a string or bytes")
		encoded_key = key.encode("utf-8")
		if len(encoded_key) + len(value) + 1 > 255:
			raise ValueError("service attribute exceeds the DNS-SD TXT limit")
		self._attributes[key] = value

	def getAttributes(self):
		return dict(self._attributes)


class NsdManager:
	PROTOCOL_DNS_SD = 1
	FAILURE_INTERNAL_ERROR = 0
	FAILURE_ALREADY_ACTIVE = 3
	FAILURE_MAX_LIMIT = 4
	_FAILURE_BAD_PARAMETERS = 2
	_default_instance = None
	_default_lock = threading.Lock()

	def __init__(self, backend_factory=WindowsDnsSd):
		self._backend_factory = backend_factory
		self._backend = None
		self._registrations = {}
		self._lock = threading.RLock()

	@classmethod
	def getInstance(cls):
		with cls._default_lock:
			if cls._default_instance is None:
				cls._default_instance = cls()
			return cls._default_instance

	def registerService(self, service_info, protocol_type, listener):
		if listener is None:
			raise TypeError("registration listener is required")
		if protocol_type != self.PROTOCOL_DNS_SD:
			raise ValueError("only DNS-SD service registration is supported")
		try:
			self._validate_service_info(service_info)
		except (AttributeError, TypeError, ValueError):
			self._notify(listener, "onRegistrationFailed", service_info,
				self._FAILURE_BAD_PARAMETERS)
			return
		with self._lock:
			if id(listener) in self._registrations:
				self._notify(listener, "onRegistrationFailed", service_info,
					self.FAILURE_ALREADY_ACTIVE)
				return
			try:
				if self._backend is None:
					self._backend = self._backend_factory()
				from extera_utils.lifecycle import capture_scope
				scope = capture_scope()
				registration = {
					"info": service_info,
					"listener": listener,
					"callback_listener": _ScopedNsdListener(listener),
				}
				self._registrations[id(listener)] = registration
				if scope is not None:
					def unregister_on_unload():
						with self._lock:
							if self._registrations.get(id(listener)) is registration:
								self.unregisterService(listener)
					registration["cleanup"] = scope.register_cleanup(
						unregister_on_unload)
				registration["native"] = self._backend.register(service_info,
					lambda status: self._registration_complete(registration, status))
			except Exception:
				self._registrations.pop(id(listener), None)
				self._notify(listener, "onRegistrationFailed", service_info,
					self.FAILURE_INTERNAL_ERROR)

	def unregisterService(self, listener):
		if listener is None:
			raise TypeError("registration listener is required")
		with self._lock:
			registration = self._registrations.get(id(listener))
			if registration is None:
				self._notify(listener, "onUnregistrationFailed", None,
					self.FAILURE_MAX_LIMIT)
				return
			registration["unregistering"] = True
			try:
				self._backend.unregister(registration,
					lambda status: self._unregistration_complete(registration, status))
			except Exception:
				registration.pop("unregistering", None)
				self._notify(listener, "onUnregistrationFailed",
					registration["info"], self.FAILURE_INTERNAL_ERROR)

	@staticmethod
	def _validate_service_info(service_info):
		name = service_info.getServiceName()
		service_type = service_info.getServiceType()
		port = service_info.getPort()
		if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 63:
			raise ValueError("invalid DNS-SD service name")
		if not isinstance(service_type, str) or not re.fullmatch(
			r"_[A-Za-z0-9-]+\._(?:tcp|udp)\.?", service_type):
			raise ValueError("service type must look like '_service._tcp'")
		if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
			raise ValueError("service port must be in range 1..65535")
		for key, value in service_info.getAttributes().items():
			if not isinstance(key, str) or not isinstance(value, bytes):
				raise ValueError("invalid DNS-SD TXT record")
			value.decode("utf-8")

	def _registration_complete(self, registration, status):
		with self._lock:
			listener = registration["listener"]
			if registration.get("unregistering"):
				return
			if status:
				self._registrations.pop(id(listener), None)
			self._notify(registration["callback_listener"], "onServiceRegistered" if not status
				else "onRegistrationFailed", registration["info"], status)

	def _unregistration_complete(self, registration, status):
		with self._lock:
			listener = registration["listener"]
			if not status:
				self._registrations.pop(id(listener), None)
			self._notify(registration["callback_listener"], "onServiceUnregistered" if not status
				else "onUnregistrationFailed", registration["info"], status)
			if status:
				registration.pop("unregistering", None)

	@staticmethod
	def _notify(listener, method, service_info, error_code):
		callback = getattr(listener, method, None)
		if callable(callback):
			callback(service_info, error_code) if method.endswith("Failed") else callback(service_info)

	class RegistrationListener:
		pass

	class DiscoveryListener:
		pass

	class ResolveListener:
		pass


class _ScopedNsdListener:
	"""Keep asynchronous native callbacks inside their plugin lifecycle."""

	def __init__(self, listener):
		from extera_utils.lifecycle import bind
		self._listener = listener
		self._callbacks = {}
		for method in ("onServiceRegistered", "onRegistrationFailed",
				"onServiceUnregistered", "onUnregistrationFailed"):
			callback = getattr(listener, method, None)
			if callable(callback):
				self._callbacks[method] = bind(callback)

	def __getattr__(self, name):
		if name in self._callbacks:
			return self._callbacks[name]
		return getattr(self._listener, name)


class _AndroidColor:
	BLACK = 0xFF000000
	DKGRAY = 0xFF444444
	GRAY = 0xFF888888
	LTGRAY = 0xFFCCCCCC
	WHITE = 0xFFFFFFFF
	RED = 0xFFFF0000
	GREEN = 0xFF00FF00
	BLUE = 0xFF0000FF
	YELLOW = 0xFFFFFF00
	CYAN = 0xFF00FFFF
	MAGENTA = 0xFFFF00FF
	TRANSPARENT = 0x00000000

	@staticmethod
	def parseColor(value):
		if not isinstance(value, str):
			raise TypeError("color must be a string")
		text = value.strip()
		if text.startswith("#"):
			digits = text[1:]
			if len(digits) == 3:
				digits = "FF" + "".join(char * 2 for char in digits)
			elif len(digits) == 4:
				digits = "".join(char * 2 for char in digits)
			elif len(digits) == 6:
				digits = "FF" + digits
			elif len(digits) != 8:
				raise ValueError("Unknown color")
			try:
				return int(digits, 16)
			except ValueError as error:
				raise ValueError("Unknown color") from error
		colors = {"black": _AndroidColor.BLACK, "darkgray": _AndroidColor.DKGRAY,
			"gray": _AndroidColor.GRAY, "lightgray": _AndroidColor.LTGRAY,
			"white": _AndroidColor.WHITE, "red": _AndroidColor.RED,
			"green": _AndroidColor.GREEN, "blue": _AndroidColor.BLUE,
			"yellow": _AndroidColor.YELLOW, "cyan": _AndroidColor.CYAN,
			"magenta": _AndroidColor.MAGENTA, "transparent": _AndroidColor.TRANSPARENT}
		try:
			return colors[text.lower()]
		except KeyError as error:
			raise ValueError("Unknown color") from error


class _AndroidPorterDuff:
	class Mode:
		CLEAR = 0
		SRC = 1
		DST = 2
		SRC_OVER = 3
		DST_OVER = 4
		SRC_IN = 5
		DST_IN = 6
		SRC_OUT = 7
		DST_OUT = 8
		SRC_ATOP = 9
		DST_ATOP = 10
		XOR = 11
		DARKEN = 12
		LIGHTEN = 13
		MULTIPLY = 14
		SCREEN = 15
		ADD = 16
		OVERLAY = 17


class _AndroidDrawable:
	class GradientDrawable:
		RECTANGLE = 0
		OVAL = 1
		LINE = 2
		RING = 3

		def __init__(self):
			self.shape = self.RECTANGLE
			self.color = None
			self.stroke = None
			self.corner_radii = None
			self.corner_radius = 0

		def setShape(self, shape):
			self.shape = int(shape)

		def setColor(self, color):
			self.color = int(color) & 0xFFFFFFFF

		def setStroke(self, width, color):
			self.stroke = (int(width), int(color) & 0xFFFFFFFF)

		def setCornerRadius(self, radius):
			self.corner_radius = float(radius)

		def setCornerRadii(self, radii):
			if len(radii) != 8:
				raise ValueError("corner radii must contain eight values")
			self.corner_radii = tuple(float(value) for value in radii)

	class RippleDrawable:
		def __init__(self, color, content, mask=None):
			self.color = color
			self.content = content
			self.mask = mask


class _AndroidSpannableString(str):
	SPAN_EXCLUSIVE_EXCLUSIVE = 0x21

	def __new__(cls, value=""):
		instance = super().__new__(cls, str(value))
		instance.spans = []
		return instance

	def setSpan(self, span, start, end, flags):
		if not 0 <= start <= end <= len(self):
			raise IndexError("span range is outside text")
		self.spans.append((span, int(start), int(end), int(flags)))

	def removeSpan(self, span):
		self.spans = [entry for entry in self.spans if entry[0] is not span]

	def getSpans(self, start, end, span_type):
		return [span for span, span_start, span_end, _flags in self.spans
			if span_start < end and span_end > start and isinstance(span, span_type)]


class _AndroidTextUtils:
	class TruncateAt:
		START = "start"
		MIDDLE = "middle"
		END = "end"
		MARQUEE = "marquee"

	@staticmethod
	def isEmpty(value):
		return value is None or len(value) == 0

	@staticmethod
	def equals(left, right):
		return left == right


class _AndroidTextStyle:
	class StrikethroughSpan:
		pass

	class URLSpan:
		def __init__(self, url):
			self.url = str(url)

		def getURL(self):
			return self.url

	class StyleSpan:
		def __init__(self, style):
			self.style = int(style)

		def getStyle(self):
			return self.style


class _AndroidMotionEvent:
	ACTION_DOWN = 0
	ACTION_UP = 1
	ACTION_MOVE = 2
	ACTION_CANCEL = 3

	def __init__(self, action=ACTION_DOWN):
		self.action = int(action)

	def getAction(self):
		return self.action


class _AndroidBuild:
	MODEL = "AyuGram Desktop"
	MANUFACTURER = "AyuGram"

	class VERSION:
		RELEASE = "Desktop"
		SDK_INT = 0


class _DesktopLocaleController:
	class _Locale:
		@staticmethod
		def getLanguage():
			import locale
			return (locale.getlocale()[0] or "en").split("_")[0].lower()

	@classmethod
	def getInstance(cls):
		return cls()

	def getCurrentLocale(self):
		return self._Locale()


class _DesktopImageLocation:
	@staticmethod
	def getForDocument(document):
		return SimpleNamespace(document=document)


class _DesktopRlottieImageView(ImageView):
	def setAnimation(self, *_args):
		raise NotImplementedError("Animated vector assets are unavailable on Desktop")

	def playAnimation(self):
		return None


class _DesktopBottomSheet:
	"""BottomSheet facade rendered through the native plugin dialog surface."""

	def __init__(self, context=None, *args):
		from ui.alert import AlertDialogBuilder
		self._dialog = AlertDialogBuilder(context)
		self._view = None
		self._shown = False

	def setApplyBottomPadding(self, _apply):
		return self

	def setApplyTopPadding(self, _apply):
		return self

	def setCanDismissWithSwipe(self, _enabled):
		return self

	def setCustomView(self, view, height=-2):
		self._view = view
		self._dialog.set_view(view, height)
		return self

	def show(self):
		self._shown = True
		self._dialog.show()
		return self

	def dismiss(self):
		if self._shown:
			self._shown = False
			self._dialog.dismiss()
		return None


class ApplicationLoader:
	applicationContext = _DesktopApplicationContext()


class _DesktopActivityContext(_AndroidContext):
	_instance = None

	@classmethod
	def instance(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	def getApplicationContext(self):
		return ApplicationLoader.applicationContext

	def getCacheDir(self):
		return ApplicationLoader.applicationContext.getCacheDir()

	def getFilesDir(self):
		from file_utils import get_files_dir
		return _DesktopFile(get_files_dir())

	def getExternalCacheDir(self):
		return ApplicationLoader.applicationContext.getExternalCacheDir()

	def getResources(self):
		return _DesktopResources()



class _DesktopDisplayMetrics:
	density = 1.0
	scaledDensity = 1.0


class _DesktopResources:
	@staticmethod
	def getDisplayMetrics():
		return _DesktopDisplayMetrics()


class _DesktopSharedPreferences:
	_instances = {}
	_instances_lock = threading.RLock()

	@classmethod
	def get(cls, path):
		path = os.path.abspath(path)
		with cls._instances_lock:
			if path not in cls._instances:
				cls._instances[path] = cls(path)
			return cls._instances[path]

	def __init__(self, path):
		self._path = path
		self._lock = threading.RLock()
		self._listeners = set()
		try:
			with open(path, "r", encoding="utf-8") as source:
				values = json.load(source)
			if not isinstance(values, dict):
				values = {}
		except (OSError, ValueError, TypeError):
			values = {}
		self._values = {key: set(value) if isinstance(value, list) else value
			for key, value in values.items() if isinstance(key, str)}

	def getAll(self):
		with self._lock:
			return {key: set(value) if isinstance(value, set) else value
				for key, value in self._values.items()}

	def contains(self, key):
		with self._lock:
			return key in self._values

	def getString(self, key, default=None):
		return self._get_typed(key, default, str)

	def getInt(self, key, default=0):
		return self._get_typed(key, default, int, reject_bool=True)

	def getLong(self, key, default=0):
		return self.getInt(key, default)

	def getFloat(self, key, default=0.0):
		return self._get_typed(key, default, (int, float), reject_bool=True)

	def getBoolean(self, key, default=False):
		return self._get_typed(key, default, bool)

	def getStringSet(self, key, default=None):
		value = self._get_typed(key, default, (set, frozenset))
		return None if value is None else set(value)

	def _get_typed(self, key, default, expected, reject_bool=False):
		with self._lock:
			if key not in self._values:
				return default
			value = self._values[key]
			valid = isinstance(value, expected) and not (
				reject_bool and isinstance(value, bool))
			if not valid:
				type_name = expected.__name__ if isinstance(expected, type) else "the requested type"
				raise TypeError(f"Preference {key!r} is not {type_name}")
			return set(value) if isinstance(value, set) else value

	def edit(self):
		return _DesktopSharedPreferencesEditor(self)

	def registerOnSharedPreferenceChangeListener(self, listener):
		if listener is None:
			raise TypeError("listener must not be None")
		with self._lock:
			self._listeners.add(listener)

	def unregisterOnSharedPreferenceChangeListener(self, listener):
		with self._lock:
			self._listeners.discard(listener)

	def _commit(self, changes, clear):
		with self._lock:
			updated = set(self._values) if clear else set()
			if clear:
				self._values.clear()
			for key, value in changes.items():
				if value is _PREFERENCE_REMOVED:
					if key in self._values:
						updated.add(key)
					self._values.pop(key, None)
				else:
					copy = set(value) if isinstance(value, (set, frozenset)) else value
					if self._values.get(key, _PREFERENCE_REMOVED) != copy:
						updated.add(key)
					self._values[key] = copy
			listeners = tuple(self._listeners)
			try:
				os.makedirs(os.path.dirname(self._path), exist_ok=True)
				temporary = self._path + ".tmp"
				serialized = {key: sorted(value) if isinstance(value, set) else value
					for key, value in self._values.items()}
				with open(temporary, "w", encoding="utf-8") as destination:
					json.dump(serialized, destination, ensure_ascii=False,
						allow_nan=False)
					destination.flush()
				os.replace(temporary, self._path)
			except (OSError, TypeError, ValueError):
				return False
		for key in updated:
			for listener in listeners:
				callback = getattr(listener, "onSharedPreferenceChanged", None)
				if callable(callback):
					callback(self, key)
		return True


_PREFERENCE_REMOVED = object()


class _DesktopSharedPreferencesEditor:
	def __init__(self, preferences):
		self._preferences = preferences
		self._changes = {}
		self._clear = False

	def putString(self, key, value):
		return self._put(key, value, (str, type(None)))

	def putInt(self, key, value):
		return self._put(key, value, int, reject_bool=True)

	def putLong(self, key, value):
		return self.putInt(key, value)

	def putFloat(self, key, value):
		return self._put(key, value, (int, float), reject_bool=True)

	def putBoolean(self, key, value):
		return self._put(key, value, bool)

	def putStringSet(self, key, value):
		if value is not None and (not isinstance(value, (set, frozenset)) or
			any(not isinstance(item, str) for item in value)):
			raise TypeError("String set preferences require a set of strings")
		return self._put(key, value, (set, frozenset, type(None)))

	def _put(self, key, value, expected, reject_bool=False):
		if not isinstance(key, str):
			raise TypeError("Preference key must be a string")
		if not isinstance(value, expected) or (reject_bool and isinstance(value, bool)):
			raise TypeError("Preference value has the wrong type")
		self._changes[key] = _PREFERENCE_REMOVED if value is None else value
		return self

	def remove(self, key):
		if not isinstance(key, str):
			raise TypeError("Preference key must be a string")
		self._changes[key] = _PREFERENCE_REMOVED
		return self

	def clear(self):
		self._clear = True
		return self

	def commit(self):
		return self._preferences._commit(self._changes, self._clear)

	def apply(self):
		self.commit()


class _TypedValue:
	COMPLEX_UNIT_DIP = 1
	COMPLEX_UNIT_SP = 2

	@staticmethod
	def applyDimension(unit, value, metrics):
		density = metrics.scaledDensity if unit == _TypedValue.COMPLEX_UNIT_SP else metrics.density
		return float(value) * density


class _DesktopLayoutHelper:
	MATCH_PARENT = -1
	WRAP_CONTENT = -2

	@staticmethod
	def createLinear(width=-2, height=-2, gravity=0,
			left=0, top=0, right=0, bottom=0):
		params = LinearLayout.LayoutParams(width, height)
		params.gravity = int(gravity)
		params.setMargins(left, top, right, bottom)
		return params


class _DesktopUItem:
	_factories = []

	def __init__(self, kind, text=""):
		self.kind = kind
		self.text = str(text)

	def to_dict(self):
		return {"kind": self.kind, "text": self.text}

	@classmethod
	def asShadow(cls, text):
		return cls("shadow", text)

	@classmethod
	def ofFactory(cls, factory_class):
		item = cls("factory")
		item.factory_class = factory_class
		return item

	class UItemFactory:
		@staticmethod
		def setup(factory):
			if factory not in _DesktopUItem._factories:
				_DesktopUItem._factories.append(factory)
			return factory


class _DesktopCustomSettingFactory:
	def create(self, plugin, setting, args):
		return _DesktopUItem.ofFactory(type(self))

	def createView(self, context, list_view, current_account,
			class_guid, resources_provider):
		return None

	def bindView(self, view, item, divider, adapter, list_view):
		return False

	def onClick(self, plugin, item, view):
		return None

	def onLongClick(self, plugin, item, view):
		return False

	def attachedView(self, list_view, view, item):
		return None

	def isClickable(self):
		return False

	def isShadow(self):
		return False


class _DesktopMediaDataController:
	_instances = {}

	@classmethod
	def getInstance(cls, account=0):
		return cls._instances.setdefault(account, cls())

	@staticmethod
	def setPlaceholderImageByIndex(view, sticker_set_name, sticker_index, size):
		setter = getattr(view, "setImageToken", None)
		if callable(setter):
			setter(sticker_set_name, sticker_index, size)

	@staticmethod
	def setPlaceholderImage(view, *_args):
		return None


MediaDataController = _DesktopMediaDataController


class _DesktopJavaCollection(list):
	def toArray(self):
		return list(self)


class _DesktopPluginMap(dict):
	def values(self):
		return _DesktopJavaCollection(super().values())


class _DesktopPluginQueue:
	def postRunnable(self, runnable):
		callback = getattr(runnable, "run", None)
		if not callable(callback):
			raise TypeError("pluginsQueue expects a Runnable")
		return callback()


class _DesktopPluginValidationResult:
	def __init__(self, plugin=None, error=None):
		self.plugin = plugin
		self.error = error

	def getPlugin(self):
		return self.plugin

	def getError(self):
		return self.error


class _DesktopPluginMetadata:
	def __init__(self, metadata):
		for key in ("id", "name", "description", "author", "version", "icon"):
			setattr(self, key, metadata.get(key, "") or "")

	def getId(self): return self.id
	def getName(self): return self.name
	def getDescription(self): return self.description
	def getAuthor(self): return self.author
	def getVersion(self): return self.version


class _DesktopPythonPluginsEngine:
	def __init__(self, controller):
		self._controller = controller

	def validatePluginFromFile(self, file_path):
		try:
			from metadata import inspect_source
			path = str(file_path)
			if not path.lower().endswith((".plugin", ".py")):
				return _DesktopPluginValidationResult(error="Unsupported Python plugin file")
			inspection = inspect_source(Path(path))
			if inspection.warnings:
				return _DesktopPluginValidationResult(
					error="; ".join(inspection.warnings))
			return _DesktopPluginValidationResult(
				_DesktopPluginMetadata(inspection.metadata))
		except Exception as error:
			return _DesktopPluginValidationResult(
				error=f"{type(error).__name__}: {error}")

	def loadPluginFromFile(self, file_path, plugin_metadata=None,
			callback=None, delegate=None):
		try:
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Python plugin engine is not active")
			if delegate is not None:
				raise NotImplementedError("Dependency installer delegates are unavailable")
			runtime.load_plugin_from_file(
				file_path, self._controller._registry, plugin_metadata)
			result = None
		except Exception as error:
			result = f"{type(error).__name__}: {error}"
		if callback is not None:
			run = getattr(callback, "run", None)
			if not callable(run):
				raise TypeError("plugin callback must implement run(error)")
			run(result)
		return result


class _DesktopElyxPlugin:
	def __init__(self, plzip=None, raise_errors=True, **_kwargs):
		self.plzip = plzip
		self.raise_errors = bool(raise_errors)
		self.file_path = getattr(plzip, "filename", None)
		if not isinstance(self.file_path, str) or not self.file_path:
			raise ValueError("ElyxPlugin requires a ZIP archive file")
		from metadata import inspect_source
		self.inspection = inspect_source(Path(self.file_path))


class _DesktopElyxEngine:
	def __init__(self, controller):
		self._controller = controller

	def validatePluginFromFile(self, file_path):
		try:
			from metadata import inspect_source
			inspection = inspect_source(Path(str(file_path)))
			return _DesktopPluginValidationResult(
				_DesktopPluginMetadata(inspection.metadata))
		except Exception as error:
			return _DesktopPluginValidationResult(
				error=f"{type(error).__name__}: {error}")

	def loadPluginFromFile(self, file_path, plugin_metadata=None, callback=None,
			delegate=None):
		try:
			if delegate is not None:
				raise NotImplementedError("Dependency installer delegates are unavailable")
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Elyx plugin engine is not active")
			runtime.load_plugin_from_file(
				file_path, self._controller._registry, plugin_metadata)
			result = None
		except Exception as error:
			result = f"{type(error).__name__}: {error}"
		if callback is not None:
			callback.run(result)
		return result

	def load_from_archive(self, plugin, _enabled, on_complete=None, on_error=None):
		try:
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Elyx plugin engine is not active")
			runtime.load_plugin_from_file(
				plugin.file_path, self._controller._registry)
			if callable(on_complete):
				on_complete()
			return None
		except Exception as error:
			if callable(on_error):
				on_error(f"{type(error).__name__}: {error}")
				return None
			if plugin.raise_errors:
				raise
			return error
		finally:
			archive = getattr(plugin, "plzip", None)
			close = getattr(archive, "close", None)
			if callable(close):
				close()

	def showInstallDialog(self, fragment, params):
		path = getattr(params, "file_path", None) or getattr(params, "path", None)
		if not path:
			raise ValueError("Elyx install dialog needs a plugin archive path")
		return self._controller.showInstallDialog(fragment, path, True)


class _DesktopInstallPluginBottomSheet:
	class PluginInstallParams:
		def __init__(self, file_path, _from_plugin=False):
			self.file_path = str(file_path)
			self.from_plugin = bool(_from_plugin)


class _DesktopHeaderSetting:
	TYPE = "header"

	def __init__(self, text=None):
		self.text = text
		self.type = self.TYPE

	def __str__(self):
		return "" if self.text is None else str(self.text)


class _DesktopStarParticlesView(View):
	def __init__(self, *_args, **_kwargs):
		raise NotImplementedError("Premium particle rendering is unavailable on Desktop")


class _DesktopPluginsController:
	_instance = None
	pluginsQueue = _DesktopPluginQueue()

	def __init__(self):
		self.plugins = _DesktopPluginMap()
		from file_utils import get_plugins_dir
		self.pluginsDir = _DesktopFile(get_plugins_dir())
		self._runtime = None
		self._registry = None
		self.engines = {"python": _DesktopPythonPluginsEngine(self)}
		self.elyx_engine = _DesktopElyxEngine(self)

	@classmethod
	def getInstance(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	@classmethod
	def getPluginEngine(cls, file_path):
		if str(file_path).lower().endswith((".plugin", ".py")):
			return cls.getInstance().engines["python"]
		return None

	@classmethod
	def runOnPluginsQueue(cls, runnable):
		return cls.pluginsQueue.postRunnable(runnable)

	def showInstallDialog(self, _fragment, file_path, _from_plugin=False):
		engine = self.getPluginEngine(file_path)
		if engine is None and str(file_path).lower().endswith((".elyx", ".eaf")):
			engine = self.elyx_engine
		if engine is None:
			raise ValueError("No plugin engine supports this file")
		validation = engine.validatePluginFromFile(file_path)
		plugin = validation.getPlugin()
		if plugin is None:
			raise ValueError(validation.getError() or "Invalid plugin file")
		from ui.alert import AlertDialogBuilder
		dialog = AlertDialogBuilder()
		dialog.set_title("Install plugin")
		dialog.set_message(plugin.getName())
		def install(*_args):
			error = engine.loadPluginFromFile(file_path, plugin)
			if error:
				from desktop_effects import emit_effect
				emit_effect({"type": "bulletin", "text": error,
					"duration": 5000})
		dialog.set_positive_button("Install", install)
		dialog.set_negative_button("Cancel")
		return dialog.show()


class _DesktopPlugin:
	"""Metadata model exposed by exteraGram's PluginsController API."""

	def __init__(self, plugin):
		self._plugin = plugin

	def getId(self):
		return self._plugin.id

	def getName(self):
		return self._plugin.name

	def getDescription(self):
		return self._plugin.description

	def getAuthor(self):
		return self._plugin.author

	def getVersion(self):
		return self._plugin.version

	def getPack(self):
		icon = self._plugin.icon
		if not isinstance(icon, str) or "/" not in icon:
			return None
		return icon.rsplit("/", 1)[0]

	def getIndex(self):
		icon = self._plugin.icon
		if not isinstance(icon, str) or "/" not in icon:
			return -1
		try:
			return int(icon.rsplit("/", 1)[1])
		except ValueError:
			return -1


class AndroidUtilities:
	_callbacks = {}

	@staticmethod
	def _run(runnable):
		callback = getattr(runnable, "run", None)
		if callable(callback):
			return callback()
		if callable(runnable):
			return runnable()
		raise TypeError("runOnUIThread requires a Runnable or callable")

	@classmethod
	def runOnUIThread(cls, runnable, delay=0):
		from android_utils import run_on_ui_thread
		entry = {"runnable": runnable, "handle": None}
		def invoke():
			try:
				return cls._run(runnable)
			finally:
				entries = cls._callbacks.get(id(runnable), [])
				if entry in entries:
					entries.remove(entry)
				if not entries:
					cls._callbacks.pop(id(runnable), None)
		entry["handle"] = run_on_ui_thread(invoke, delay=delay)
		cls._callbacks.setdefault(id(runnable), []).append(entry)
		return None

	@classmethod
	def cancelRunOnUIThread(cls, runnable):
		entries = cls._callbacks.pop(id(runnable), [])
		for entry in entries:
			if entry["runnable"] is runnable and entry["handle"] is not None:
				entry["handle"].cancel()
		return None

	@staticmethod
	def dp(value):
		return value


class _JavaRunnable:
	def run(self):
		raise NotImplementedError


class _JavaThread:
	MIN_PRIORITY = 1
	NORM_PRIORITY = 5
	MAX_PRIORITY = 10

	def __init__(self, target=None, name=None):
		if target is not None and not callable(target) \
				and not callable(getattr(target, "run", None)):
			raise TypeError("Thread target must be callable or Runnable")
		self._target = target
		self._context = contextvars.copy_context()
		self._interrupted = threading.Event()
		self._thread = threading.Thread(target=self._entry, name=name)

	def _entry(self):
		self._context.run(self.run)

	def run(self):
		if self._target is None:
			return None
		callback = getattr(self._target, "run", None)
		return callback() if callable(callback) else self._target()

	def start(self):
		self._thread.start()

	def join(self, milliseconds=None):
		if milliseconds is None:
			self._thread.join()
			return None
		if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
			raise TypeError("Thread.join timeout must be numeric")
		if milliseconds < 0:
			raise ValueError("Thread.join timeout must be non-negative")
		self._thread.join(milliseconds / 1000)
		return None

	def isAlive(self):
		return self._thread.is_alive()

	def is_alive(self):
		return self.isAlive()

	def getName(self):
		return self._thread.name

	def setName(self, name):
		self._thread.name = str(name)

	def getId(self):
		return self._thread.ident or -1

	def setDaemon(self, daemon):
		self._thread.daemon = bool(daemon)

	def isDaemon(self):
		return self._thread.daemon

	def interrupt(self):
		self._interrupted.set()

	def isInterrupted(self):
		return self._interrupted.is_set()

	@staticmethod
	def sleep(milliseconds):
		if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
			raise TypeError("Thread.sleep duration must be numeric")
		if milliseconds < 0:
			raise ValueError("Thread.sleep duration must be non-negative")
		time.sleep(milliseconds / 1000)

	@staticmethod
	def yield_():
		time.sleep(0)

	@classmethod
	def currentThread(cls):
		thread = cls.__new__(cls)
		thread._thread = threading.current_thread()
		thread._target = None
		thread._context = contextvars.copy_context()
		thread._interrupted = threading.Event()
		return thread


class _JavaTimeUnit:
	_LONG_MIN = -(1 << 63)
	_LONG_MAX = (1 << 63) - 1
	_UNITS = (
		("NANOSECONDS", 1), ("MICROSECONDS", 1_000),
		("MILLISECONDS", 1_000_000), ("SECONDS", 1_000_000_000),
		("MINUTES", 60_000_000_000), ("HOURS", 3_600_000_000_000),
		("DAYS", 86_400_000_000_000),
	)

	def __init__(self, name, nanos_per_unit):
		self._name = name
		self._nanos_per_unit = nanos_per_unit

	@classmethod
	def values(cls):
		return [getattr(cls, name) for name, _factor in cls._UNITS]

	@classmethod
	def valueOf(cls, name):
		try:
			return getattr(cls, str(name))
		except AttributeError as error:
			raise ValueError(f"No TimeUnit named {name!r}") from error

	def name(self):
		return self._name

	def ordinal(self):
		return next(index for index, (name, _factor) in enumerate(self._UNITS)
			if name == self._name)

	def toNanos(self, duration): return self._scale(duration, self._nanos_per_unit)
	def toMicros(self, duration): return _JavaTimeUnit.MICROSECONDS.convert(duration, self)
	def toMillis(self, duration): return _JavaTimeUnit.MILLISECONDS.convert(duration, self)
	def toSeconds(self, duration): return _JavaTimeUnit.SECONDS.convert(duration, self)
	def toMinutes(self, duration): return _JavaTimeUnit.MINUTES.convert(duration, self)
	def toHours(self, duration): return _JavaTimeUnit.HOURS.convert(duration, self)
	def toDays(self, duration): return _JavaTimeUnit.DAYS.convert(duration, self)

	def convert(self, duration, source_unit):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if not isinstance(source_unit, _JavaTimeUnit):
			raise TypeError("source_unit must be a TimeUnit")
		numerator = source_unit._nanos_per_unit
		denominator = self._nanos_per_unit
		if numerator >= denominator:
			return self._clamp(duration * (numerator // denominator))
		divisor = denominator // numerator
		return self._clamp(abs(duration) // divisor * (-1 if duration < 0 else 1))

	def sleep(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if duration > 0:
			time.sleep(min(self.toNanos(duration), self._LONG_MAX) / 1_000_000_000)

	def timedJoin(self, thread, duration):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if not isinstance(thread, _JavaThread):
			raise TypeError("timedJoin expects a java.lang.Thread")
		if duration > 0:
			thread._thread.join(duration * self._nanos_per_unit / 1_000_000_000)

	@classmethod
	def _scale(cls, duration, factor):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		return cls._clamp(duration * factor)

	@classmethod
	def _clamp(cls, value):
		return min(max(value, cls._LONG_MIN), cls._LONG_MAX)

	def __str__(self):
		return self._name


for _time_unit_name, _time_unit_factor in _JavaTimeUnit._UNITS:
	setattr(_JavaTimeUnit, _time_unit_name,
		_JavaTimeUnit(_time_unit_name, _time_unit_factor))


class _JavaCallable:
	def call(self):
		raise NotImplementedError


class _JavaExecutionException(Exception):
	def __init__(self, cause):
		super().__init__(str(cause))
		self._cause = cause

	def getCause(self):
		return self._cause


class _JavaFuture:
	def __init__(self, future):
		self._future = future

	def cancel(self, mayInterruptIfRunning=False):
		return self._future.cancel()

	def isCancelled(self):
		return self._future.cancelled()

	def isDone(self):
		return self._future.done()

	def get(self, timeout=None, unit=None):
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("Future timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("Future timeout unit must be a TimeUnit")
			timeout = (timeout / 1000 if unit is None
				else timeout * unit._nanos_per_unit / 1_000_000_000)
		try:
			return self._future.result(timeout)
		except concurrent.futures.CancelledError:
			raise RuntimeError("Future was cancelled") from None
		except concurrent.futures.TimeoutError:
			raise TimeoutError("Future timed out") from None
		except BaseException as error:
			raise _JavaExecutionException(error) from error


class _JavaExecutorService:
	def __init__(self, max_workers, thread_name_prefix="plugin-executor"):
		self._executor = concurrent.futures.ThreadPoolExecutor(
			max_workers=max_workers, thread_name_prefix=thread_name_prefix)
		self._shutdown = False

	@staticmethod
	def _invoke(task):
		call = getattr(task, "call", None)
		if callable(call):
			return call()
		run = getattr(task, "run", None)
		if callable(run):
			return run()
		if callable(task):
			return task()
		raise TypeError("executor task must be callable, Runnable, or Callable")

	def submit(self, task, *args):
		if self._shutdown:
			raise RuntimeError("Executor has been shut down")
		if args:
			callback = getattr(task, "call", None) or getattr(task, "run", None)
			if not callable(callback):
				if not callable(task):
					raise TypeError("executor task must be callable")
				callback = task
			task = lambda: callback(*args)
		context = contextvars.copy_context()
		return _JavaFuture(self._executor.submit(
			lambda: context.run(self._invoke, task)))

	def execute(self, task):
		self.submit(task)
		return None

	def shutdown(self):
		if not self._shutdown:
			self._shutdown = True
			self._executor.shutdown(wait=False)

	def shutdownNow(self):
		self._shutdown = True
		self._executor.shutdown(wait=False, cancel_futures=True)
		return []

	def isShutdown(self):
		return self._shutdown

	def isTerminated(self):
		return (self._shutdown and all(not thread.is_alive()
			for thread in self._executor._threads))

	def awaitTermination(self, timeout, unit):
		if not self._shutdown:
			return False
		if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
			raise TypeError("termination timeout must be numeric")
		if not isinstance(unit, _JavaTimeUnit):
			raise TypeError("termination timeout unit must be a TimeUnit")
		seconds = max(0, timeout) * unit._nanos_per_unit / 1_000_000_000
		deadline = time.monotonic() + seconds
		for thread in tuple(self._executor._threads):
			thread.join(max(0, deadline - time.monotonic()))
		return self.isTerminated()


class _JavaExecutors:
	@staticmethod
	def newSingleThreadExecutor():
		return _JavaExecutorService(1)

	@staticmethod
	def newFixedThreadPool(count):
		if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
			raise ValueError("thread pool size must be a positive integer")
		return _JavaExecutorService(count)

	@staticmethod
	def newCachedThreadPool():
		return _JavaExecutorService(min(32, (os.cpu_count() or 1) + 4))


class _JavaAtomicBoolean:
	def __init__(self, value=False):
		if type(value) is not bool:
			raise TypeError("AtomicBoolean value must be boolean")
		self._value = value
		self._lock = threading.RLock()

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		if type(value) is not bool: raise TypeError("value must be boolean")
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		if type(value) is not bool: raise TypeError("value must be boolean")
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		if type(expected) is not bool or type(update) is not bool:
			raise TypeError("expected and update must be boolean")
		with self._lock:
			if self._value is not expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet

	def __bool__(self):
		return self.get()


class _JavaAtomicNumber:
	_BITS = 32

	def __init__(self, value=0):
		self._lock = threading.RLock()
		self._value = self._normalize(value)

	def _normalize(self, value):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("atomic numeric value must be an integer")
		mask = (1 << self._BITS) - 1
		value &= mask
		return value - (1 << self._BITS) if value >= (1 << (self._BITS - 1)) else value

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		value = self._normalize(value)
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		value = self._normalize(value)
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		expected, update = self._normalize(expected), self._normalize(update)
		with self._lock:
			if self._value != expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet

	def getAndAdd(self, delta):
		delta = self._normalize(delta)
		with self._lock:
			previous = self._value
			self._value = self._normalize(previous + delta)
			return previous

	def addAndGet(self, delta):
		delta = self._normalize(delta)
		with self._lock:
			self._value = self._normalize(self._value + delta)
			return self._value

	def getAndIncrement(self): return self.getAndAdd(1)
	def incrementAndGet(self): return self.addAndGet(1)
	def getAndDecrement(self): return self.getAndAdd(-1)
	def decrementAndGet(self): return self.addAndGet(-1)

	def __int__(self): return self.get()
	def __index__(self): return self.get()
	def __repr__(self): return f"{type(self).__name__}({self.get()})"


class _JavaAtomicInteger(_JavaAtomicNumber):
	_BITS = 32


class _JavaAtomicLong(_JavaAtomicNumber):
	_BITS = 64


class _JavaAtomicReference:
	def __init__(self, value=None):
		self._value = value
		self._lock = threading.RLock()

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		with self._lock:
			if self._value is not expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet


class _JavaCountDownLatch:
	def __init__(self, count):
		if isinstance(count, bool) or not isinstance(count, int) or count < 0:
			raise ValueError("latch count must be a non-negative integer")
		self._count = count
		self._condition = threading.Condition()

	def countDown(self):
		with self._condition:
			if self._count > 0:
				self._count -= 1
				if self._count == 0:
					self._condition.notify_all()

	def getCount(self):
		with self._condition: return self._count

	def await_(self, timeout=None, unit=None):
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("latch timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("latch timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
			deadline = time.monotonic() + max(seconds, 0)
		else:
			deadline = None
		with self._condition:
			while self._count:
				remaining = None if deadline is None else deadline - time.monotonic()
				if remaining is not None and remaining <= 0:
					return False
				self._condition.wait(remaining)
			return True

	def __getattr__(self, name):
		if name == "await":
			return self.await_
		raise AttributeError(name)


setattr(_JavaCountDownLatch, "await", _JavaCountDownLatch.await_)


class _JavaSemaphore:
	def __init__(self, permits, fair=False):
		if isinstance(permits, bool) or not isinstance(permits, int) or permits < 0:
			raise ValueError("semaphore permits must be a non-negative integer")
		if type(fair) is not bool:
			raise TypeError("fair must be a boolean")
		self._permits = permits
		self._condition = threading.Condition()
		self._fair = fair

	def acquire(self, permits=1):
		self._validate_permits(permits)
		with self._condition:
			while self._permits < permits:
				self._condition.wait()
			self._permits -= permits
			return None

	def tryAcquire(self, *args):
		if not args:
			permits, timeout, unit = 1, None, None
		elif len(args) == 1:
			permits, timeout, unit = args[0], None, None
		elif len(args) == 2 and isinstance(args[1], _JavaTimeUnit):
			permits, timeout, unit = 1, args[0], args[1]
		elif len(args) == 3:
			permits, timeout, unit = args
		else:
			raise TypeError("tryAcquire expects (), (permits), (timeout, unit), or (permits, timeout, unit)")
		self._validate_permits(permits)
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("semaphore timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("semaphore timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
			deadline = time.monotonic() + max(seconds, 0)
		else:
			deadline = time.monotonic()
		with self._condition:
			while self._permits < permits:
				remaining = deadline - time.monotonic()
				if remaining <= 0:
					return False
				self._condition.wait(remaining)
			self._permits -= permits
			return True

	def release(self, permits=1):
		self._validate_permits(permits)
		with self._condition:
			self._permits += permits
			self._condition.notify_all()

	def availablePermits(self):
		with self._condition: return self._permits

	def drainPermits(self):
		with self._condition:
			previous, self._permits = self._permits, 0
			return previous

	@staticmethod
	def _validate_permits(permits):
		if isinstance(permits, bool) or not isinstance(permits, int) or permits <= 0:
			raise ValueError("permits must be a positive integer")


class _JavaReentrantLock:
	def __init__(self, fair=False):
		if type(fair) is not bool:
			raise TypeError("fair must be a boolean")
		self._fair = fair
		self._lock = threading.RLock()
		self._state_lock = threading.Lock()
		self._owner = None
		self._hold_count = 0

	def lock(self):
		self._lock.acquire()
		self._record_acquire()

	lockInterruptibly = lock

	def tryLock(self, *args):
		if not args:
			acquired = self._lock.acquire(blocking=False)
		elif len(args) == 2 and isinstance(args[1], _JavaTimeUnit):
			timeout, unit = args
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("lock timeout must be numeric")
			seconds = max(0, timeout) * unit._nanos_per_unit / 1_000_000_000
			acquired = self._lock.acquire(timeout=seconds)
		else:
			raise TypeError("tryLock expects () or (timeout, TimeUnit)")
		if acquired:
			self._record_acquire()
		return acquired

	def _record_acquire(self):
		owner = threading.get_ident()
		with self._state_lock:
			if self._owner == owner:
				self._hold_count += 1
			else:
				self._owner = owner
				self._hold_count = 1

	def unlock(self):
		owner = threading.get_ident()
		with self._state_lock:
			if self._owner != owner or self._hold_count == 0:
				raise RuntimeError("current thread does not hold this lock")
			self._hold_count -= 1
			if self._hold_count == 0:
				self._owner = None
		self._lock.release()

	def isLocked(self):
		with self._state_lock: return self._owner is not None

	def isHeldByCurrentThread(self):
		with self._state_lock: return self._owner == threading.get_ident()

	def getHoldCount(self):
		with self._state_lock:
			return self._hold_count if self._owner == threading.get_ident() else 0

	def newCondition(self):
		return _JavaCondition(self)

	def __enter__(self):
		self.lock()
		return self

	def __exit__(self, *_error):
		self.unlock()
		return False


class _JavaCondition:
	def __init__(self, lock):
		self._java_lock = lock
		self._condition = threading.Condition(lock._lock)

	def await_(self, timeout=None, unit=None):
		lock = self._java_lock
		owner = threading.get_ident()
		seconds = None
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("condition timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("condition timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
		with lock._state_lock:
			if lock._owner != owner or lock._hold_count == 0:
				raise RuntimeError("current thread does not hold the associated lock")
			hold_count = lock._hold_count
			lock._owner = None
			lock._hold_count = 0
		try:
			signaled = self._condition.wait(seconds)
		finally:
			with lock._state_lock:
				lock._owner = owner
				lock._hold_count = hold_count
		return signaled if timeout is not None else None

	def awaitUninterruptibly(self):
		return self.await_()

	def awaitNanos(self, nanos_timeout):
		if isinstance(nanos_timeout, bool) or not isinstance(nanos_timeout, int):
			raise TypeError("awaitNanos timeout must be an integer")
		deadline = time.monotonic() + max(nanos_timeout, 0) / 1_000_000_000
		self.await_(nanos_timeout, _JavaTimeUnit.NANOSECONDS)
		return max(0, int((deadline - time.monotonic()) * 1_000_000_000))

	def signal(self):
		self._require_lock()
		self._condition.notify(1)

	def signalAll(self):
		self._require_lock()
		self._condition.notify_all()

	def _require_lock(self):
		if not self._java_lock.isHeldByCurrentThread():
			raise RuntimeError("current thread does not hold the associated lock")


setattr(_JavaCondition, "await", _JavaCondition.await_)


class _JavaConcurrentHashMap(_JavaMap):
	def __init__(self, initial=None, **values):
		super().__init__()
		self._concurrent_lock = threading.RLock()
		if initial is not None:
			self.update(initial)
		if values:
			self.update(values)

	@staticmethod
	def _validate_entry(key, value):
		if key is None or value is None:
			raise TypeError("ConcurrentHashMap does not allow null keys or values")

	def __getitem__(self, key):
		with self._concurrent_lock: return super().__getitem__(key)

	def __setitem__(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock: super().__setitem__(key, value)

	def __delitem__(self, key):
		with self._concurrent_lock: super().__delitem__(key)

	def __iter__(self):
		with self._concurrent_lock: return iter(tuple(super().keys()))

	def __len__(self):
		with self._concurrent_lock: return super().__len__()

	def __contains__(self, key):
		with self._concurrent_lock: return super().__contains__(key)

	def get(self, key, default=None):
		with self._concurrent_lock: return super().get(key, default)

	def getOrDefault(self, key, default):
		return self.get(key, default)

	def update(self, values=(), **kwargs):
		pairs = values.items() if hasattr(values, "items") else values
		with self._concurrent_lock:
			for key, value in pairs:
				self._validate_entry(key, value)
				super().__setitem__(key, value)
			for key, value in kwargs.items():
				self._validate_entry(key, value)
				super().__setitem__(key, value)

	def pop(self, key, *default):
		if len(default) > 1: raise TypeError("pop expected at most 2 arguments")
		with self._concurrent_lock:
			if key in self: return super().pop(key)
			if default: return default[0]
			raise KeyError(key)

	def setdefault(self, key, default=None):
		with self._concurrent_lock:
			if key in self: return super().__getitem__(key)
			self._validate_entry(key, default)
			super().__setitem__(key, default)
			return default

	def put(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			super().__setitem__(key, value)
			return previous

	def putIfAbsent(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			if key not in self: super().__setitem__(key, value)
			return previous

	def remove(self, key, *expected):
		with self._concurrent_lock:
			if key not in self: return False if expected else None
			previous = super().__getitem__(key)
			if expected:
				if len(expected) != 1: raise TypeError("remove expects key or key and value")
				if previous != expected[0]: return False
			super().__delitem__(key)
			return True if expected else previous

	def replace(self, key, *values):
		with self._concurrent_lock:
			if key not in self: return False if len(values) == 2 else None
			previous = super().__getitem__(key)
			if len(values) == 1:
				self._validate_entry(key, values[0])
				super().__setitem__(key, values[0])
				return previous
			if len(values) != 2: raise TypeError("replace expects key/value or key/old/new")
			old, new = values
			self._validate_entry(key, new)
			if previous != old: return False
			super().__setitem__(key, new)
			return True

	def computeIfAbsent(self, key, function):
		with self._concurrent_lock:
			if key in self: return super().__getitem__(key)
			value = function(key)
			if value is not None: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def computeIfPresent(self, key, function):
		with self._concurrent_lock:
			if key not in self: return None
			value = function(key, super().__getitem__(key))
			if value is None: super().__delitem__(key)
			else: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def compute(self, key, function):
		with self._concurrent_lock:
			previous = super().get(key)
			value = function(key, previous)
			if value is None: super().pop(key, None)
			else: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def merge(self, key, value, function):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			result = value if previous is None else function(previous, value)
			if result is None: super().pop(key, None)
			else: self._validate_entry(key, result); super().__setitem__(key, result)
			return result

	def containsKey(self, key): return key in self
	def containsValue(self, value):
		with self._concurrent_lock: return value in super().values()
	def size(self): return len(self)
	def isEmpty(self): return not self
	def clear(self):
		with self._concurrent_lock: super().clear()
	def keySet(self):
		with self._concurrent_lock: return set(super().keys())
	def values(self):
		with self._concurrent_lock: return list(super().values())
	def items(self):
		with self._concurrent_lock: return list(super().items())
	def entrySet(self): return set(self.items())


class _UtilitiesCallback:
	def run(self, value):
		raise NotImplementedError


setattr(_JavaThread, "yield", staticmethod(_JavaThread.yield_))


class _DesktopLooper:
	_main = None

	@classmethod
	def getMainLooper(cls):
		if cls._main is None:
			cls._main = cls()
		return cls._main

	@classmethod
	def myLooper(cls):
		return cls.getMainLooper()


class _DesktopHandler:
	def __init__(self, looper=None):
		if looper is not None and not isinstance(looper, _DesktopLooper):
			raise TypeError("Handler expects a Looper or None")
		self.looper = looper or _DesktopLooper.getMainLooper()
		self._callbacks = {}

	def post(self, runnable):
		return self.postDelayed(runnable, 0)

	def postDelayed(self, runnable, delay):
		if isinstance(delay, bool) or not isinstance(delay, int) or delay < 0:
			raise ValueError("Handler delay must be a non-negative integer")
		entries = self._callbacks.setdefault(id(runnable), [])
		entry = {"runnable": runnable, "callback": None}
		def invoke():
			try:
				return AndroidUtilities._run(runnable)
			finally:
				current = self._callbacks.get(id(runnable), [])
				if entry in current:
					current.remove(entry)
				if not current:
					self._callbacks.pop(id(runnable), None)
		entry["callback"] = invoke
		entries.append(entry)
		AndroidUtilities.runOnUIThread(invoke, delay)
		return True

	def removeCallbacks(self, runnable):
		entries = self._callbacks.pop(id(runnable), [])
		for entry in entries:
			if entry["runnable"] is runnable:
				AndroidUtilities.cancelRunOnUIThread(entry["callback"])
		return None

	def removeCallbacksAndMessages(self, token=None):
		for entries in self._callbacks.values():
			for entry in entries:
				AndroidUtilities.cancelRunOnUIThread(entry["callback"])
		self._callbacks.clear()
		return None


class _JavaScanner:
	def __init__(self, source, *_args):
		self._text = source.read() if callable(getattr(source, "read", None)) else source
		if isinstance(self._text, bytes):
			encoding = _args[0] if _args and isinstance(_args[0], str) else "utf-8"
			self._text = self._text.decode(encoding)
		else:
			self._text = str(self._text)
		self._delimiter = "\\n"
		self._whole_input = False
		self._tokens = None
		self._index = 0

	def useDelimiter(self, delimiter):
		if not isinstance(delimiter, str):
			raise TypeError("Scanner delimiter must be a string")
		self._delimiter = delimiter
		self._whole_input = delimiter == "\\A"
		self._tokens = None
		self._index = 0
		return self

	def _ensure_tokens(self):
		if self._tokens is None:
			import re
			values = ([self._text] if self._whole_input
				else re.split(self._delimiter, self._text))
			self._tokens = iter(values)
			self._index = 0

	def hasNext(self):
		self._ensure_tokens()
		if hasattr(self, "_next") and self._next is not None:
			return True
		self._next = next(self._tokens, None)
		return self._next is not None

	def next(self):
		if not self.hasNext():
			raise StopIteration
		result, self._next = self._next, None
		return result

	def hasNextLine(self):
		return self.hasNext()

	def nextLine(self):
		return self.next()

	def close(self):
		return None


class _DesktopUri:
	def __init__(self, value):
		self._value = str(value)
		self._parsed = urllib.parse.urlparse(self._value)

	@classmethod
	def parse(cls, value):
		return cls(value)

	def getPath(self):
		return self._parsed.path

	def getScheme(self):
		return self._parsed.scheme or None

	def getAuthority(self):
		return self._parsed.netloc or None

	def getQuery(self):
		return self._parsed.query or None

	def getFragment(self):
		return self._parsed.fragment or None

	def toString(self):
		return self._value

	def toURL(self):
		return _DesktopUrl(self._value)

	def getLastPathSegment(self):
		return self._parsed.path.rstrip("/").split("/")[-1]

	def getQueryParameter(self, name):
		return urllib.parse.parse_qs(self._parsed.query).get(name, [None])[0]

	def __str__(self):
		return self._value


class _DesktopHttpConnection:
	HTTP_OK = 200
	HTTP_NOT_FOUND = 404
	HTTP_BAD_REQUEST = 400
	HTTP_INTERNAL_ERROR = 500
	_default_follow_redirects = True

	def __init__(self, url):
		self.url = str(url)
		self.headers = {}
		self.timeout = None
		self._response = None
		self._method = "GET"
		self._do_input = True
		self._do_output = False
		self._use_caches = True
		self._follow_redirects = type(self)._default_follow_redirects
		self._output = io.BytesIO()

	@classmethod
	def setFollowRedirects(cls, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setFollowRedirects expects a boolean")
		cls._default_follow_redirects = enabled

	@classmethod
	def getFollowRedirects(cls):
		return cls._default_follow_redirects

	def setInstanceFollowRedirects(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setInstanceFollowRedirects expects a boolean")
		if self._response is not None:
			raise RuntimeError("Cannot change redirect mode after connecting")
		self._follow_redirects = enabled

	def getInstanceFollowRedirects(self):
		return self._follow_redirects

	def setRequestProperty(self, key, value):
		if self._response is not None:
			raise RuntimeError("Cannot change request headers after connecting")
		key, value = str(key), str(value)
		previous = next((name for name in self.headers
			if name.casefold() == key.casefold()), key)
		self.headers[previous] = value

	def addRequestProperty(self, key, value):
		if self._response is not None:
			raise RuntimeError("Cannot change request headers after connecting")
		key, value = str(key), str(value)
		previous = next((name for name in self.headers
			if name.casefold() == key.casefold()), key)
		if previous in self.headers:
			self.headers[previous] += ", " + value
		else:
			self.headers[previous] = value

	def getRequestProperty(self, key):
		key = str(key).casefold()
		return next((value for name, value in self.headers.items()
			if name.casefold() == key), None)

	def getRequestProperties(self):
		if self._response is not None:
			raise RuntimeError("Request headers are unavailable after connecting")
		return {name: [value] for name, value in self.headers.items()}

	def setConnectTimeout(self, timeout):
		self.timeout = max(0, int(timeout)) / 1000

	def setReadTimeout(self, timeout):
		self.timeout = max(0, int(timeout)) / 1000

	def setDoInput(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setDoInput expects a boolean")
		self._do_input = enabled

	def getDoInput(self):
		return self._do_input

	def setUseCaches(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setUseCaches expects a boolean")
		self._use_caches = enabled

	def getUseCaches(self):
		return self._use_caches

	def setRequestMethod(self, method):
		method = str(method).upper()
		if method not in {"GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS", "PATCH"}:
			raise ValueError(f"Unsupported HTTP method: {method}")
		if self._response is not None:
			raise RuntimeError("Cannot change HTTP method after connecting")
		self._method = method

	def setDoOutput(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setDoOutput expects a boolean")
		if self._response is not None:
			raise RuntimeError("Cannot change output mode after connecting")
		self._do_output = enabled

	def getOutputStream(self):
		if not self._do_output:
			raise RuntimeError("setDoOutput(True) must be called first")
		if self._response is not None:
			raise RuntimeError("Cannot write request body after connecting")
		return self._output

	def connect(self):
		body = self._output.getvalue() if self._do_output else None
		request = urllib.request.Request(
			self.url, data=body, headers=self.headers, method=self._method)
		try:
			if self._follow_redirects:
				self._response = urllib.request.urlopen(request, timeout=self.timeout)
			else:
				handler = urllib.request.HTTPRedirectHandler()
				handler.redirect_request = lambda *args, **kwargs: None
				self._response = urllib.request.build_opener(handler).open(
					request, timeout=self.timeout)
		except urllib.error.HTTPError as error:
			# Java exposes non-2xx bodies through getErrorStream().
			self._response = error

	def getResponseCode(self):
		if self._response is None:
			self.connect()
		return int(self._response.status)

	def getInputStream(self):
		if not self._do_input:
			raise RuntimeError("Input is disabled for this connection")
		if self._response is None:
			self.connect()
		return _DesktopHttpInputStream(self._response)

	def getErrorStream(self):
		if self._response is None:
			self.connect()
		return (_DesktopHttpInputStream(self._response)
			if int(self._response.status) >= 400 else None)

	def getResponseMessage(self):
		if self._response is None:
			self.connect()
		return str(self._response.reason)

	def getHeaderField(self, name):
		if self._response is None:
			self.connect()
		if isinstance(name, bool):
			raise TypeError("header index must be an integer or name")
		if isinstance(name, int):
			headers = list(self._response.headers.items())
			return headers[name][1] if 0 <= name < len(headers) else None
		return self._response.headers.get(str(name))

	def getHeaderFieldKey(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("header index must be an integer")
		if self._response is None:
			self.connect()
		headers = list(self._response.headers.items())
		return headers[index][0] if 0 <= index < len(headers) else None

	def getHeaderFields(self):
		if self._response is None:
			self.connect()
		return {name: [value] for name, value in self._response.headers.items()}

	def getContentType(self):
		return self.getHeaderField("Content-Type")

	def getContentLength(self):
		value = self.getHeaderField("Content-Length")
		try:
			return int(value)
		except (TypeError, ValueError):
			return -1

	def getContentLengthLong(self):
		return self.getContentLength()

	def getHeaderFieldInt(self, name, default):
		try:
			return int(self.getHeaderField(name))
		except (TypeError, ValueError):
			return int(default)

	def getHeaderFieldLong(self, name, default):
		return self.getHeaderFieldInt(name, default)

	def getHeaderFieldDate(self, name, default):
		value = self.getHeaderField(name)
		try:
			return int(email.utils.parsedate_to_datetime(value).timestamp() * 1000)
		except (TypeError, ValueError, OverflowError):
			return int(default)

	def getURL(self):
		return _DesktopUri(self.url)

	def disconnect(self):
		if self._response is not None:
			self._response.close()
			self._response = None
		self._output.close()


class _DesktopHttpInputStream:
	"""Java InputStream-compatible adapter for HTTP response reads."""
	def __init__(self, response):
		self._response = response

	def read(self, buffer=None, offset=0, length=None):
		if buffer is None:
			return self._response.read()
		if isinstance(buffer, bool) or not isinstance(buffer, (bytearray, memoryview)):
			raise TypeError("InputStream.read expects a mutable byte buffer")
		if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
			raise ValueError("InputStream byte offset must be non-negative")
		if length is None:
			length = len(buffer) - offset
		if isinstance(length, bool) or not isinstance(length, int) or length < 0:
			raise ValueError("InputStream byte length must be non-negative")
		if offset + length > len(buffer):
			raise ValueError("InputStream byte range is out of bounds")
		if not length:
			return 0
		data = self._response.read(length)
		if not data:
			return -1
		buffer[offset:offset + len(data)] = data
		return len(data)

	def close(self):
		return self._response.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False

	def available(self):
		try:
			position = self._response.tell()
			self._response.seek(0, os.SEEK_END)
			end = self._response.tell()
			self._response.seek(position)
			return max(0, end - position)
		except (AttributeError, OSError):
			return 0

	def skip(self, count):
		if isinstance(count, bool) or not isinstance(count, int):
			raise TypeError("InputStream.skip expects an integer")
		if count <= 0:
			return 0
		try:
			position = self._response.tell()
			self._response.seek(count, os.SEEK_CUR)
			return self._response.tell() - position
		except (AttributeError, OSError):
			return len(self._response.read(count))

	def mark(self, _read_limit=0):
		self._mark = self._response.tell()

	def reset(self):
		if not hasattr(self, "_mark"):
			raise OSError("InputStream has no mark")
		self._response.seek(self._mark)

	def markSupported(self):
		return bool(getattr(self._response, "seekable", lambda: False)())


class _DesktopUrl:
	def __init__(self, value):
		self.value = str(value)

	def openConnection(self):
		return _DesktopHttpConnection(self.value)

	def __str__(self):
		return self.value


class _DesktopTypeface:
	DEFAULT = "default"
	NORMAL = 0
	BOLD = 1
	ITALIC = 2
	BOLD_ITALIC = 3

	@staticmethod
	def create(_family, style):
		return int(style)


class _DesktopClipboard:
	_text = ""

	class _Clip:
		def __init__(self, text):
			self._text = str(text)

		def getItemAt(self, index):
			if index != 0:
				raise IndexError(index)
			return self

		def getText(self):
			return self._text

	@classmethod
	def newPlainText(cls, _label, text):
		return cls._Clip(text)

	class Manager:
		def setPrimaryClip(self, clip):
			_DesktopClipboard._text = str(clip.getItemAt(0).getText())

		def getPrimaryClip(self):
			return _DesktopClipboard._Clip(_DesktopClipboard._text)


class _DesktopIntent:
	ACTION_VIEW = "android.intent.action.VIEW"
	ACTION_SEND = "android.intent.action.SEND"
	ACTION_SENDTO = "android.intent.action.SENDTO"

	def __init__(self, action=None, uri=None):
		self.action = action
		self.data = uri
		self.extras = {}

	def setData(self, uri):
		self.data = uri
		return self

	def getData(self):
		return self.data

	def putExtra(self, key, value):
		self.extras[key] = value
		return self

	def getStringExtra(self, key):
		value = self.extras.get(key)
		return value if isinstance(value, str) else None


class _DesktopFileOutputStream:
	def __init__(self, path, append=False):
		if not isinstance(append, bool):
			raise TypeError("FileOutputStream append flag must be boolean")
		if isinstance(path, _DesktopFile):
			path = path.path
		self._stream = open(os.fspath(path), "ab" if append else "wb")

	def write(self, data, offset=None, length=None):
		if offset is not None or length is not None:
			if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
				raise ValueError("FileOutputStream byte offset must be non-negative")
			if isinstance(length, bool) or not isinstance(length, int) or length < 0:
				raise ValueError("FileOutputStream byte length must be non-negative")
			buffer = memoryview(data)
			if offset + length > len(buffer):
				raise ValueError("FileOutputStream byte range is out of bounds")
			data = buffer[offset:offset + length]
		return self._stream.write(data)

	def flush(self):
		return self._stream.flush()

	def close(self):
		return self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False


class _DesktopFileInputStream(_DesktopHttpInputStream):
	def __init__(self, path):
		if isinstance(path, _DesktopFile):
			path = path.path
		super().__init__(open(os.fspath(path), "rb"))


class _DesktopCompressFormat:
	JPEG = "JPEG"
	PNG = "PNG"


class _DesktopMatrix:
	def __init__(self):
		self._operations = []

	def setRotate(self, degrees):
		self._operations = [("rotate", float(degrees))]

	def setScale(self, x, y):
		self._operations = [("scale", float(x), float(y))]

	def postScale(self, x, y):
		self._operations.append(("scale", float(x), float(y)))

	def _apply(self, image, filtering=True):
		from PIL import Image
		transpose = Image.Transpose
		for operation in self._operations:
			if operation[0] == "rotate":
				image = image.rotate(-operation[1], expand=True,
					resample=Image.Resampling.BICUBIC if filtering
						else Image.Resampling.NEAREST)
				continue
			_, x, y = operation
			width = max(1, round(image.width * abs(x)))
			height = max(1, round(image.height * abs(y)))
			if (width, height) != image.size:
				image = image.resize((width, height),
					resample=Image.Resampling.BICUBIC if filtering
						else Image.Resampling.NEAREST)
			if x < 0:
				image = image.transpose(transpose.FLIP_LEFT_RIGHT)
			if y < 0:
				image = image.transpose(transpose.FLIP_TOP_BOTTOM)
		return image


class _DesktopBitmap:
	CompressFormat = _DesktopCompressFormat

	def __init__(self, image):
		self._image = image

	def getWidth(self):
		return self._require_image().width

	def getHeight(self):
		return self._require_image().height

	def recycle(self):
		if self._image is not None:
			self._image.close()
			self._image = None

	@staticmethod
	def createBitmap(source, x, y, width, height, matrix=None, filter=True):
		image = source._require_image().crop((x, y, x + width, y + height))
		if matrix is not None:
			image = matrix._apply(image, filter)
		return _DesktopBitmap(image)

	def compress(self, format, quality, stream):
		image = self._require_image()
		format = getattr(format, "value", format)
		if format not in {_DesktopCompressFormat.JPEG,
				_DesktopCompressFormat.PNG}:
			raise ValueError("Unsupported desktop bitmap compression format")
		output = getattr(stream, "_stream", stream)
		options = {"format": format}
		if format == _DesktopCompressFormat.JPEG:
			options["quality"] = max(0, min(100, int(quality)))
			if image.mode not in ("RGB", "L"):
				image = image.convert("RGB")
		image.save(output, **options)
		return True

	def _require_image(self):
		if self._image is None:
			raise ValueError("Bitmap has been recycled")
		return self._image


class _DesktopBitmapFactory:
	@staticmethod
	def decodeFile(path):
		from PIL import Image
		with Image.open(os.fspath(path)) as image:
			image.load()
			decoded = image.copy()
			decoded.info.clear()
			return _DesktopBitmap(decoded)

class _DesktopExifInterface:
	TAG_ORIENTATION = "Orientation"

	def __init__(self, path):
		self.path = os.fspath(path)

	def getAttributeInt(self, attribute, default):
		if attribute not in (self.TAG_ORIENTATION, "274"):
			return default
		try:
			from PIL import Image
			with Image.open(self.path) as image:
				return int(image.getexif().get(274, default))
		except (OSError, ValueError, TypeError):
			return default

	def getAttribute(self, attribute):
		value = self.getAttributeInt(attribute, -1)
		return None if value < 0 else str(value)


class _JavaClassAdapter:
	"""Java class-like access restricted to classes backed by desktop shims."""
	def __init__(self, target, name=None):
		self._target = target
		self._name = name
		if name is not None:
			_java_class_names.setdefault(target, name)

	def __call__(self, *args, **kwargs):
		return self._target(*args, **kwargs)

	def __getattr__(self, name):
		return getattr(self._target, name)

	def getClass(self):
		return _JavaClassReflection(self._target, self._name)

	def getName(self):
		return self.getClass().getName()


def jclass(name):
	if not isinstance(name, str) or not name:
		raise TypeError("Java class name must be a non-empty string")
	from hook_utils import find_class
	target = find_class(name)
	if target is None:
		raise LookupError(f"Java class {name!r} is not available in AyuGram Desktop")
	if isinstance(target, _JavaClassAdapter):
		return target
	return _JavaClassAdapter(target)


class _JavaClassObject:
	@staticmethod
	def forName(name):
		return jclass(name)


class _JavaModifier:
	PUBLIC = 0x0001
	PRIVATE = 0x0002
	PROTECTED = 0x0004
	STATIC = 0x0008
	FINAL = 0x0010
	SYNCHRONIZED = 0x0020
	VOLATILE = 0x0040
	TRANSIENT = 0x0080
	NATIVE = 0x0100
	INTERFACE = 0x0200
	ABSTRACT = 0x0400
	STRICT = 0x0800

	@staticmethod
	def isPublic(value): return bool(value & _JavaModifier.PUBLIC)
	@staticmethod
	def isPrivate(value): return bool(value & _JavaModifier.PRIVATE)
	@staticmethod
	def isProtected(value): return bool(value & _JavaModifier.PROTECTED)
	@staticmethod
	def isStatic(value): return bool(value & _JavaModifier.STATIC)
	@staticmethod
	def isFinal(value): return bool(value & _JavaModifier.FINAL)
	@staticmethod
	def isAbstract(value): return bool(value & _JavaModifier.ABSTRACT)
	@staticmethod
	def isInterface(value): return bool(value & _JavaModifier.INTERFACE)
	@staticmethod
	def isSynchronized(value): return bool(value & _JavaModifier.SYNCHRONIZED)
	@staticmethod
	def isVolatile(value): return bool(value & _JavaModifier.VOLATILE)
	@staticmethod
	def isTransient(value): return bool(value & _JavaModifier.TRANSIENT)
	@staticmethod
	def isNative(value): return bool(value & _JavaModifier.NATIVE)
	@staticmethod
	def isStrict(value): return bool(value & _JavaModifier.STRICT)


class _JavaReflectionArray:
	"""Common java.lang.reflect.Array operations over desktop arrays."""
	@staticmethod
	def newInstance(component_type, *dimensions):
		from hook_utils import java_class
		component = java_class(component_type)
		if component is None or component.isPrimitive() and component.getName() == "void":
			raise TypeError("Array component type must resolve to a non-void Java class")
		if len(dimensions) == 1 and isinstance(dimensions[0], (list, tuple)):
			dimensions = tuple(dimensions[0])
		if not dimensions:
			raise TypeError("Array.newInstance requires at least one dimension")
		for dimension in dimensions:
			if isinstance(dimension, bool) or not isinstance(dimension, int):
				raise TypeError("Array dimensions must be integers")
			if dimension < 0:
				raise ValueError("Array dimensions must be non-negative")

		def create(level):
			length = dimensions[level]
			if level + 1 < len(dimensions):
				result = _JavaArray(create(level + 1) for _ in range(length))
				result._component_type = _JavaArray
				return result
			default = {bool: False, int: 0, float: 0.0, str: "\0"}.get(component.target)
			result = _JavaArray([default] * length)
			result._component_type = component.target
			return result

		return create(0)

	@staticmethod
	def getLength(array):
		if not isinstance(array, _JavaArray):
			raise TypeError("Array.getLength requires a Java array")
		return array.length

	@staticmethod
	def get(array, index):
		return _JavaReflectionArray._at(array, index)

	@staticmethod
	def set(array, index, value):
		array, index = _JavaReflectionArray._at(array, index, return_index=True)
		component = getattr(array, "_component_type", None)
		if component is bool and type(value) is not bool:
			raise TypeError("Array.set requires a boolean value for boolean[]")
		if component is str and (not isinstance(value, str) or len(value) != 1):
			raise TypeError("Array.set requires a one-character string for char[]")
		if component is int and (isinstance(value, bool) or not isinstance(value, int)):
			raise TypeError("Array.set requires an integer value for an integer array")
		if component is float and (isinstance(value, bool) or not isinstance(value, (int, float))):
			raise TypeError("Array.set requires a number for a floating-point array")
		if component not in {None, bool, str, int, float} and not isinstance(value, component):
			raise TypeError("Array.set value is not assignable to the component type")
		array[index] = value

	@staticmethod
	def _at(array, index, return_index=False):
		if not isinstance(array, _JavaArray):
			raise TypeError("Array access requires a Java array")
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Array index must be an integer")
		if index < 0 or index >= len(array):
			raise IndexError("Java array index out of bounds")
		return (array, index) if return_index else array[index]


class _JavaBoolean:
	"""Value wrapper for the common java.lang.Boolean constructor contract."""
	TYPE = bool

	def __init__(self, value=False):
		self._value = bool(value)

	def booleanValue(self):
		return self._value

	def __bool__(self):
		return self._value

	def __eq__(self, other):
		return self._value == bool(other)

	def __repr__(self):
		return "true" if self._value else "false"


class _JavaInteger(int):
	pass


class _JavaLong(int):
	pass


class _JavaByte(int):
	def __new__(cls, value=0):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("byte value must be an integer")
		if not -128 <= value <= 127:
			raise ValueError("byte value must be between -128 and 127")
		return super().__new__(cls, value)


_JavaInteger.TYPE = int
_JavaInteger.MAX_VALUE = (1 << 31) - 1
_JavaInteger.MIN_VALUE = -(1 << 31)
_JavaLong.TYPE = int
_JavaLong.MAX_VALUE = (1 << 63) - 1
_JavaLong.MIN_VALUE = -(1 << 63)


def install_modules():
	"""Install the import names used by common Telegram-only SDK plugins."""
	import sys
	import types

	def package(name):
		module = sys.modules.get(name)
		if module is None:
			module = types.ModuleType(name)
			module.__path__ = []
			sys.modules[name] = module
		return module

	org = package("org")
	telegram = package("org.telegram")
	messenger = package("org.telegram.messenger")
	browser = package("org.telegram.messenger.browser")
	tgnet = package("org.telegram.tgnet")
	ui = package("org.telegram.ui")
	actionbar = package("org.telegram.ui.ActionBar")
	components = package("org.telegram.ui.Components")
	premium = package("org.telegram.ui.Components.Premium")
	gifts = package("org.telegram.ui.Gifts")
	org.telegram = telegram
	telegram.messenger = messenger
	messenger.browser = browser
	browser.Browser = _Browser
	telegram.tgnet = tgnet
	telegram.ui = ui
	ui.ActionBar = actionbar
	ui.Components = components
	components.Premium = premium
	ui.Gifts = gifts
	actionbar.Theme = _DesktopTheme()
	actionbar.BottomSheet = _DesktopBottomSheet
	components.LayoutHelper = _DesktopLayoutHelper
	components.UItem = _DesktopUItem
	components.BackupImageView = BackupImageView
	components.RLottieImageView = _DesktopRlottieImageView
	premium.StarParticlesView = _DesktopStarParticlesView
	gifts.GiftSheet = type("GiftSheet", (), {})
	messenger.ChatObject = ChatObject
	messenger.UserObject = UserObject
	messenger.DialogObject = DialogObject
	messenger.ContactsController = ContactsController
	messenger.UserConfig = UserConfig
	messenger.AccountInstance = AccountInstance
	messenger.MediaDataController = _DesktopMediaDataController
	messenger.ApplicationLoader = ApplicationLoader
	messenger.NotificationCenterDelegate = NotificationCenterDelegate
	messenger.NotificationCenter = NotificationCenter
	messenger.SharedConfig = SharedConfig
	messenger.MessagesController = MessagesController
	messenger.AndroidUtilities = AndroidUtilities
	messenger.LocaleController = _DesktopLocaleController
	messenger.ImageLocation = _DesktopImageLocation
	messenger.SendMessagesHelper = _SendMessagesHelper
	from runtime import (
		DesktopMessage,
		TL_peerUser,
		TL_peerChat,
		TL_peerChannel,
		TL_messageMediaPhoto,
		TL_messageMediaDocument,
		TL_messageMediaEmpty,
		TL_messageMediaWebPage,
		TL_documentAttributeFilename,
	)
	messenger.MessageObject = DesktopMessage
	messenger.R = SimpleNamespace()
	messenger.Utilities = SimpleNamespace(
		Callback=_UtilitiesCallback,
		pluginsQueue=_DesktopPluginsController.pluginsQueue)
	ui.LaunchActivity = LaunchActivity
	tgnet.ConnectionsManager = ConnectionsManager
	tgnet.TLRPC = SimpleNamespace(
		TL_channels_getFullChannel=_GetFullChannel,
		TL_messages_getFullChat=_GetFullChat,
		TL_users_getFullUser=_GetFullUser,
		TL_contacts_getContacts=_GetContacts,
		TL_contacts_search=_SearchContacts,
		TL_contacts_resolveUsername=_ResolveUsername,
		TL_contacts_resolvePhone=_ResolvePhone,
		TL_contacts_getBlocked=_GetBlocked,
		TL_messages_getDialogFilters=_GetDialogFilters,
		TL_contacts_getContactIDs=_GetContactIDs,
		TL_contacts_getStatuses=_GetContactStatuses,
		TL_messages_getHistory=_GetHistory,
		TL_inputDocumentFileLocation=_InputDocumentFileLocation,
		TL_upload_getFile=_GetFile,
		TL_messages_search=_SearchMessages,
		TL_messages_getReplies=_GetReplies,
		TL_messages_getDialogs=_GetDialogs,
		TL_messages_getPeerDialogs=_GetPeerDialogs,
		TL_messages_getPinnedDialogs=_GetPinnedDialogs,
		TL_messages_getMessageReactionsList=_GetMessageReactionsList,
		TL_messages_getMessageReadParticipants=_GetMessageReadParticipants,
		TL_messages_getMessagesViews=_GetMessagesViews,
		TL_messages_getAvailableReactions=_GetAvailableReactions,
		TL_messages_sendReaction=_SendReaction,
		TL_reactionEmoji=_ReactionEmoji,
		TL_reactionCustomEmoji=_ReactionCustomEmoji,
		TL_reactionPaid=_ReactionPaid,
		TL_replyInlineMarkup=_ReplyInlineMarkup,
		TL_keyboardInlineButtonRow=_KeyboardInlineButtonRow,
		TL_keyboardInlineButton=_KeyboardInlineButton,
		TL_inlineButtonTypeUrl=_InlineButtonTypeUrl,
		TL_inlineButtonTypeUrlAuth=_InlineButtonTypeUrlAuth,
		TL_inlineButtonTypeWebView=_InlineButtonTypeWebView,
		TL_inlineButtonTypeCallback=_InlineButtonTypeCallback,
		TL_inlineButtonTypeGame=_InlineButtonTypeGame,
		TL_inlineButtonTypeBuy=_InlineButtonTypeBuy,
		TL_inlineButtonTypeSwitchInline=_InlineButtonTypeSwitchInline,
		TL_inlineButtonTypeUserProfile=_InlineButtonTypeUserProfile,
		TL_inlineButtonTypeCopy=_InlineButtonTypeCopy,
		TL_inlineButtonTypeDisabled=_InlineButtonTypeDisabled,
		TL_inlineQueryPeerTypeSameBotPM=lambda: _InlineQueryPeerType("same_bot_pm"),
		TL_inlineQueryPeerTypePM=lambda: _InlineQueryPeerType("pm"),
		TL_inlineQueryPeerTypeChat=lambda: _InlineQueryPeerType("chat"),
		TL_inlineQueryPeerTypeMegagroup=lambda: _InlineQueryPeerType("megagroup"),
		TL_inlineQueryPeerTypeBroadcast=lambda: _InlineQueryPeerType("broadcast"),
		TL_inlineQueryPeerTypeBotPM=lambda: _InlineQueryPeerType("bot_pm"),
		TL_keyboardButtonStyle=_KeyboardButtonStyle,
		TL_messages_sendMessage=_SendMessage,
		TL_messages_sendMedia=_SendMedia,
		TL_messages_sendMultiMedia=_SendMultiMedia,
		TL_inputPhoto=_InputPhoto,
		TL_inputDocument=_InputDocument,
		TL_inputMediaPhoto=_InputMediaPhoto,
		TL_inputMediaDocument=_InputMediaDocument,
		TL_inputSingleMedia=_InputSingleMedia,
		TL_messageEntityBold=_entity_constructor("bold"),
		TL_messageEntityItalic=_entity_constructor("italic"),
		TL_messageEntityUnderline=_entity_constructor("underline"),
		TL_messageEntityStrike=_entity_constructor("strike"),
		TL_messageEntityCode=_entity_constructor("code"),
		TL_messageEntityPre=_entity_constructor("pre", ("language",)),
		TL_messageEntitySpoiler=_entity_constructor("spoiler"),
		TL_messageEntityBlockquote=_entity_constructor("blockquote", ("collapsed",)),
		TL_messageEntityTextUrl=_entity_constructor("text_link", ("url",)),
		TL_messageEntityCustomEmoji=_entity_constructor("custom_emoji", ("document_id",)),
		TL_messages_forwardMessages=_ForwardMessages,
		TL_inputReplyToMessage=_InputReplyToMessage,
		TL_messages_deleteMessages=_DeleteMessages,
		TL_channels_deleteMessages=_DeleteChannelMessages,
		TL_channels_getParticipant=_GetChannelParticipant,
		TL_channels_getParticipants=_GetChannelParticipants,
		TL_contact=TLContact,
		TL_channelParticipantsRecent=_channel_participants_filter("recent"),
		TL_channelParticipantsAdmins=_channel_participants_filter("admins"),
		TL_channelParticipantsBots=_channel_participants_filter("bots"),
		TL_channelParticipantsSearch=_channel_participants_filter("search", True),
		TL_channelParticipantsBanned=_channel_participants_filter("banned", True),
		TL_channelParticipantsKicked=_channel_participants_filter("kicked", True),
		TL_channelParticipantsContacts=_channel_participants_filter("contacts", True),
		TL_channelParticipantsMentions=_channel_participants_mentions,
		TL_inputChannel=InputChannel,
		TL_inputPeerSelf=_InputPeerSelf,
		TL_inputUser=InputUser,
		TL_inputUserSelf=_InputUserSelf,
		TL_inputDialogPeer=_InputDialogPeer,
		TL_inputDialogPeerFolder=_InputDialogPeerFolder,
		TL_inputDialogPeerCommunity=_InputDialogPeerCommunity,
		TL_messages_getMessages=_GetMessages,
		TL_messages_getMessageEditData=_GetMessageEditData,
		TL_channels_getMessages=_GetChannelMessages,
		TL_messages_getPollResults=_GetPollResults,
		TL_messages_getChats=_GetChats,
		TL_users_getUsers=_GetUsers,
		TL_messages_readMessageContents=_ReadMessageContents,
		TL_inputPeerUser=_InputPeerUser,
		TL_inputPeerChat=_InputPeerChat,
		TL_inputPeerChannel=_InputPeerChannel,
		TL_peerUser=TL_peerUser,
		TL_peerChat=TL_peerChat,
		TL_peerChannel=TL_peerChannel,
		TL_user=_TLUser,
		TL_chat=_TLChat,
		TL_channel=_TLChannel,
		TL_messageMediaPhoto=TL_messageMediaPhoto,
		TL_messageMediaDocument=TL_messageMediaDocument,
		TL_messageMediaEmpty=TL_messageMediaEmpty,
		TL_messageMediaWebPage=TL_messageMediaWebPage,
		TL_documentAttributeFilename=TL_documentAttributeFilename,
	)
	tgnet.TLObject = TLObject
	tgnet.RequestDelegate = RequestDelegate
	java = package("java")
	java.jint = _JavaInteger
	java_lang = package("java.lang")
	java.lang = java_lang
	java_lang.Boolean = _JavaBoolean
	java_lang.Integer = _JavaInteger
	java_lang.Long = _JavaLong
	java_lang.String = _JavaString
	java_lang.CharSequence = str
	java_lang.System = _JavaSystem
	java_lang.Math = _JavaMath
	java_lang.StrictMath = _JavaMath
	java_lang.Object = _JavaObject
	java_lang.StringBuilder = _JavaStringBuilder
	java_lang.Class = _JavaClassObject
	java_lang.Runnable = _JavaRunnable
	java_lang.Thread = _JavaThread
	java_reflect = package("java.lang.reflect")
	java_lang.reflect = java_reflect
	java_reflect.Array = _JavaReflectionArray
	java_reflect.Modifier = _JavaModifier
	java_util = package("java.util")
	java.util = java_util
	java_util_concurrent = package("java.util.concurrent")
	java_util.concurrent = java_util_concurrent
	java_util_concurrent.TimeUnit = _JavaTimeUnit
	java_util_concurrent.Callable = _JavaCallable
	java_util_concurrent.Future = _JavaFuture
	java_util_concurrent.ExecutorService = _JavaExecutorService
	java_util_concurrent.Executors = _JavaExecutors
	java_util_concurrent.CountDownLatch = _JavaCountDownLatch
	java_util_concurrent.Semaphore = _JavaSemaphore
	java_util_concurrent.ConcurrentHashMap = _JavaConcurrentHashMap
	java_util_concurrent_locks = package("java.util.concurrent.locks")
	java_util_concurrent.locks = java_util_concurrent_locks
	java_util_concurrent_locks.ReentrantLock = _JavaReentrantLock
	java_util_concurrent_atomic = package("java.util.concurrent.atomic")
	java_util_concurrent.atomic = java_util_concurrent_atomic
	java_util_concurrent_atomic.AtomicBoolean = _JavaAtomicBoolean
	java_util_concurrent_atomic.AtomicInteger = _JavaAtomicInteger
	java_util_concurrent_atomic.AtomicLong = _JavaAtomicLong
	java_util_concurrent_atomic.AtomicReference = _JavaAtomicReference
	java_util.ArrayList = _MutableVector
	java_util.List = _MutableVector
	java_util.Collection = _MutableVector
	java_util.Iterator = _JavaIterator
	java_util.HashMap = _JavaMap
	java_util.LinkedHashMap = _JavaMap
	java_util.Map = _JavaMap
	java_util.HashSet = _JavaSet
	java_util.LinkedHashSet = _JavaSet
	java_util.Set = _JavaSet
	java_util.Arrays = _JavaArrays
	java_util.Collections = _JavaCollections
	java_util.Locale = _JavaLocale
	java_util.Scanner = _JavaScanner
	from hook_utils import dynamic_proxy, jarray
	java.jclass = jclass
	java.dynamic_proxy = dynamic_proxy
	java.jarray = jarray
	java.jbyte = _JavaByte
	chaquopy = package("java.chaquopy")
	chaquopy.dynamic_proxy = dynamic_proxy
	chaquopy_dynamic_proxy = types.ModuleType(
		"java.chaquopy.dynamic_proxy")
	chaquopy_dynamic_proxy.dynamic_proxy = dynamic_proxy
	sys.modules[chaquopy_dynamic_proxy.__name__] = chaquopy_dynamic_proxy
	java.chaquopy = chaquopy
	java_io = package("java.io")
	java.io = java_io
	java_io.File = _DesktopFile
	java_io.FileInputStream = _DesktopFileInputStream
	java_io.FileOutputStream = _DesktopFileOutputStream
	java_net = package("java.net")
	java.net = java_net
	java_net.URL = _DesktopUrl
	java_net.URI = _DesktopUri
	java_net.HttpURLConnection = _DesktopHttpConnection
	android = package("android")
	android_os = package("android.os")
	android.os = android_os
	android_os.Handler = _DesktopHandler
	android_os.Looper = _DesktopLooper
	android_graphics = package("android.graphics")
	android_graphics_drawable = package("android.graphics.drawable")
	android_media = package("android.media")
	android_widget = package("android.widget")
	android_view = package("android.view")
	android_util = package("android.util")
	android_content = package("android.content")
	android_content_res = package("android.content.res")
	android_text = package("android.text")
	android_text_style = package("android.text.style")
	android_text_method = package("android.text.method")
	android_net = package("android.net")
	android_net_nsd = package("android.net.nsd")
	androidx = package("androidx")
	androidx_core = package("androidx.core")
	androidx_core_widget = package("androidx.core.widget")
	android.graphics = android_graphics
	android.media = android_media
	android.widget = android_widget
	android.view = android_view
	android.util = android_util
	android.content = android_content
	android_content.res = android_content_res
	android.text = android_text
	android_text.style = android_text_style
	android.text.method = android_text_method
	android.net = android_net
	android_net.nsd = android_net_nsd
	androidx.core = androidx_core
	androidx_core.widget = androidx_core_widget
	android_widget.Button = Button
	android_widget.CheckBox = CheckBox
	android_widget.CompoundButton = CompoundButton
	android_widget.EditText = EditText
	android_widget.FrameLayout = FrameLayout
	android_widget.ImageView = ImageView
	android_widget.LinearLayout = LinearLayout
	android_widget.ScrollView = ScrollView
	android_widget.TextView = TextView
	android_widget.Toast = Toast
	android_view.View = View
	android_view.ViewGroup = ViewGroup
	android_view.Gravity = Gravity
	android_view.MotionEvent = _AndroidMotionEvent
	android_util.TypedValue = _TypedValue
	android_content_res.ColorStateList = ColorStateList
	android_text.InputType = SimpleNamespace(
		TYPE_CLASS_TEXT=1,
		TYPE_CLASS_NUMBER=2,
		TYPE_CLASS_PHONE=3,
		TYPE_TEXT_VARIATION_PASSWORD=0x81,
		TYPE_NUMBER_FLAG_DECIMAL=0x2000,
	)
	android_text.Html = SimpleNamespace(
		fromHtml=lambda value, *_args: str(value),
		FROM_HTML_MODE_LEGACY=0,
	)
	android_text_method.LinkMovementMethod = SimpleNamespace(
		getInstance=lambda: object())
	android_graphics.BitmapFactory = _DesktopBitmapFactory
	android_graphics.Bitmap = _DesktopBitmap
	android_graphics.Matrix = _DesktopMatrix
	android_graphics.Typeface = _DesktopTypeface
	android_graphics.Color = _AndroidColor
	android_graphics.PorterDuff = _AndroidPorterDuff
	android_graphics_drawable.GradientDrawable = _AndroidDrawable.GradientDrawable
	android_graphics_drawable.RippleDrawable = _AndroidDrawable.RippleDrawable
	android_graphics.drawable = android_graphics_drawable
	android_text.SpannableString = _AndroidSpannableString
	android_text.TextUtils = _AndroidTextUtils
	android_text_style.StrikethroughSpan = _AndroidTextStyle.StrikethroughSpan
	android_text_style.URLSpan = _AndroidTextStyle.URLSpan
	android_text_style.StyleSpan = _AndroidTextStyle.StyleSpan
	android_os.Build = _AndroidBuild
	androidx_core_widget.NestedScrollView = ScrollView
	android_media.ExifInterface = _DesktopExifInterface
	android_net.Uri = _DesktopUri
	android_net_nsd.NsdManager = NsdManager
	android_net_nsd.NsdServiceInfo = NsdServiceInfo
	android_content.ClipData = _DesktopClipboard
	android_content.ClipboardManager = _DesktopClipboard.Manager
	android_content.Context = _AndroidContext
	android_content.SharedPreferences = _DesktopSharedPreferences
	android_content.Intent = _DesktopIntent
	com = package("com")
	exteragram = package("com.exteragram")
	exteragram_messenger = package("com.exteragram.messenger")
	exteragram_plugins = package("com.exteragram.messenger.plugins")
	exteragram_plugins_ui = package("com.exteragram.messenger.plugins.ui")
	exteragram_plugins_ui_components = package(
		"com.exteragram.messenger.plugins.ui.components")
	exteragram_models = package("com.exteragram.messenger.plugins.models")
	elyxcore = package("elyxcore")
	elyx_plugin_module = package("elyxcore._plugin")
	elyx_engine_module = package("elyxcore._plugin_engine")
	com.exteragram = exteragram
	exteragram.messenger = exteragram_messenger
	exteragram_messenger.plugins = exteragram_plugins
	exteragram_plugins.ui = exteragram_plugins_ui
	exteragram_plugins_ui.components = exteragram_plugins_ui_components
	exteragram_plugins.models = exteragram_models
	exteragram_plugins.Plugin = _DesktopPlugin
	exteragram_plugins.PluginsController = _DesktopPluginsController
	exteragram_plugins.PluginsConstants = SimpleNamespace(
		PYTHON="python", Settings=SimpleNamespace(TYPE_HEADER="header"))
	exteragram_models.CustomSetting = SimpleNamespace(
	Factory=_DesktopCustomSettingFactory)
	exteragram_models.HeaderSetting = _DesktopHeaderSetting
	exteragram_plugins_ui.PluginSettingsActivity = _DesktopPluginSettingsActivity
	exteragram_plugins_ui_components.InstallPluginBottomSheet = (
		_DesktopInstallPluginBottomSheet)
	from exteragram_badges import install_modules as install_badge_modules
	install_badge_modules(package)
	elyxcore._plugin = elyx_plugin_module
	elyxcore._plugin_engine = elyx_engine_module
	elyxcore.ElyxPlugin = _DesktopElyxPlugin
	elyxcore.ElyxEngine = _DesktopElyxEngine
	elyx_plugin_module.ElyxPlugin = _DesktopElyxPlugin
	elyx_engine_module.ElyxEngine = _DesktopElyxEngine
	_DesktopElyxEngine.instance = _DesktopElyxEngine(
		_DesktopPluginsController.getInstance())
	return ("org", "org.telegram", "org.telegram.messenger", "org.telegram.tgnet",
		"org.telegram.ui", "org.telegram.ui.ActionBar", "java", "java.lang",
		"java.util", "java.io", "java.net",
		"java.chaquopy", "java.chaquopy.dynamic_proxy",
		"android", "android.graphics", "android.graphics.drawable",
		"android.media", "android.os",
		"android.widget", "android.view", "android.util", "android.content",
		"android.content.res", "android.text", "android.text.style",
		"android.text.method", "androidx", "androidx.core",
		"androidx.core.widget",
		"android.net", "android.net.nsd", "com", "com.exteragram", "com.exteragram.messenger",
		"com.exteragram.messenger.plugins",
		"com.exteragram.messenger.plugins.ui",
		"com.exteragram.messenger.plugins.ui.components",
		"com.exteragram.messenger.plugins.models", "org.telegram.ui.Gifts",
		"org.telegram.ui.Components", "org.telegram.messenger.browser",
		"org.telegram.ui.Components.Premium",
		"elyxcore", "elyxcore._plugin", "elyxcore._plugin_engine")
