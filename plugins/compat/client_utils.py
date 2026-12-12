"""Desktop equivalents for exteraGram's portable client utility surface."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import partial
from itertools import count
import math
import sys
from base64 import b64decode, b64encode
from threading import Lock, Timer
from time import monotonic, time as wall_time
from types import SimpleNamespace

STAGE_QUEUE = "stageQueue"
GLOBAL_QUEUE = "globalQueue"
CACHE_CLEAR_QUEUE = "cacheClearQueue"
SEARCH_QUEUE = "searchQueue"
PHONE_BOOK_QUEUE = "phoneBookQueue"
THEME_QUEUE = "themeQueue"
EXTERNAL_NETWORK_QUEUE = "externalNetworkQueue"
PLUGINS_QUEUE = "pluginsQueue"

_account = ContextVar("ayugram_plugin_account", default=None)
_peer_context = ContextVar("ayugram_plugin_peer_context", default=None)
_selected_account = None
_account_contexts = {}
_queues: dict[str, ThreadPoolExecutor] = {}
_request_ids = count(1)
_request_lock = Lock()
_request_callbacks = {}


class NotificationCenterDelegate:
	"""Python base matching Telegram's NotificationCenter callback interface."""

	def didReceivedNotification(self, notification_id, account, *args):
		pass


@contextmanager
def account_scope(account):
	token = _account.set(account)
	try:
		yield
	finally:
		_account.reset(token)


def get_hook_account():
	return _account.get()


def set_default_account(account):
	"""Update the active AyuGram account visible outside scoped callbacks."""
	global _selected_account
	if account is not None and (isinstance(account, bool)
			or not isinstance(account, int) or account < 0):
		raise ValueError("selected account must be a non-negative integer or None")
	_selected_account = account
	android_telegram = sys.modules.get("android_telegram")
	if android_telegram is not None:
		android_telegram.UserConfig.selectedAccount = (
			-1 if account is None else account)
	return account


def get_selected_account():
	account = get_hook_account()
	if account is None:
		account = _selected_account
	if account is None:
		raise RuntimeError("No Telegram account is available in this plugin callback")
	return account


def _resolve_account(account):
	if account is not None:
		return account
	account = get_hook_account()
	return _selected_account if account is None else account


def _validate_account(account):
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("Telegram account must be a non-negative integer")
	return account


@contextmanager
def peer_scope(context, account=None):
	if isinstance(context, dict):
		context = dict(context)
		if account is not None:
			context["_ayu_account"] = _validate_account(account)
	token = _peer_context.set(context if isinstance(context, dict) else None)
	try:
		yield
	finally:
		_peer_context.reset(token)


def get_peer_context():
	return _peer_context.get() or {}


def set_account_context(account, context):
	_validate_account(account)
	if not isinstance(context, dict):
		raise TypeError("Telegram account context must be a dictionary")
	stored = dict(context)
	if isinstance(stored.get("server_time"), (int, float)) and not isinstance(
			stored.get("server_time"), bool):
		stored["server_time_monotonic"] = monotonic()
		stored["server_time_wall"] = wall_time()
	_account_contexts[account] = stored
	return True


def get_account_context(account):
	_validate_account(account)
	return _account_contexts.get(account, {})


def get_queue_by_name(queue_name):
	if not isinstance(queue_name, str) or not queue_name:
		raise ValueError("Queue name must be a non-empty string")
	return _queues.setdefault(queue_name, ThreadPoolExecutor(
		max_workers=1, thread_name_prefix="AyuPlugin-" + queue_name))


def run_on_queue(fn, queue_name=PLUGINS_QUEUE, delay=0):
	if not callable(fn):
		raise TypeError("Queue callback must be callable")
	if not isinstance(queue_name, str) or not queue_name:
		raise ValueError("Queue name must be a non-empty string")
	if isinstance(delay, bool) or not isinstance(delay, (int, float)):
		raise TypeError("Queue delay must be a number of milliseconds")
	if not math.isfinite(delay):
		raise ValueError("Queue delay must be finite")
	from extera_utils.lifecycle import bind_task
	fn = bind_task(fn)
	context = copy_context()
	if delay <= 0:
		return get_queue_by_name(queue_name).submit(context.run, fn)
	future = Future()

	def submit_after_delay():
		if not future.set_running_or_notify_cancel():
			return
		try:
			inner = get_queue_by_name(queue_name).submit(context.run, fn)
		except BaseException as error:
			future.set_exception(error)
			return

		def complete(done):
			try:
				future.set_result(done.result())
			except BaseException as error:
				future.set_exception(error)

		inner.add_done_callback(complete)

	timer = Timer(delay / 1000, submit_after_delay)
	timer.daemon = True
	timer.start()
	if hasattr(fn, "set_cancel"):
		fn.set_cancel(lambda: (timer.cancel(), future.cancel()))
	return future


def run_on_queue_async(fn, queue_name=PLUGINS_QUEUE, delay=0):
	return run_on_queue(fn, queue_name, delay)


def shutdown_queues():
	queues = list(_queues.values())
	_queues.clear()
	for queue in queues:
		queue.shutdown(wait=False, cancel_futures=True)


from tl_shims import RequestDelegate


class RequestCallback(RequestDelegate):
	def __init__(self, callback, account=None):
		if not callable(callback):
			raise TypeError("Request callback must be callable")
		self.callback = callback
		self.account = account
		self._completed = False
		self._cancelled = False
		self._scheduled = False

	def run(self, response, error):
		if self._cancelled or self._completed:
			return None
		self._completed = True
		from log_utils import get_logger
		try:
			with account_scope(self.account):
				return self.callback(response, error)
		except Exception:
			get_logger(__name__).exception("Error in request callback")

	@property
	def cancelled(self):
		return self._cancelled

	def cancel(self):
		if self._cancelled or self._completed:
			return False
		self._cancelled = True
		return True


def _rpc_input_peer(peer, field):
	kind = getattr(peer, "kind", None)
	peer_id = getattr(peer, "id", None)
	if kind == "user":
		peer_id = getattr(peer, "user_id", peer_id)
	elif kind == "chat":
		peer_id = getattr(peer, "chat_id", peer_id)
	elif kind == "channel":
		peer_id = getattr(peer, "channel_id", peer_id)
	if kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) \
			or not isinstance(peer_id, int) or peer_id <= 0:
		raise ValueError(f"{field} requires an InputPeer user, chat, or channel")
	access_hash = getattr(peer, "access_hash", 0)
	if isinstance(access_hash, bool) or not isinstance(access_hash, int) \
			or not -9223372036854775808 <= access_hash <= 9223372036854775807:
		raise ValueError(f"{field} access_hash must be a signed 64-bit integer")
	return {"kind": kind, "id": peer_id, "access_hash": str(access_hash)}


def _rpc_media(media):
	from android_telegram import _InputMediaDocument, _InputMediaPhoto
	from base64 import b64encode
	if not isinstance(media, (_InputMediaPhoto, _InputMediaDocument)):
		raise ValueError("sendMedia supports InputMediaPhoto and InputMediaDocument")
	item = getattr(media, "id", None)
	item_id = getattr(item, "id", None)
	access_hash = getattr(item, "access_hash", None)
	file_reference = getattr(item, "file_reference", b"")
	if (isinstance(item_id, bool) or not isinstance(item_id, int) or item_id <= 0
			or isinstance(access_hash, bool) or not isinstance(access_hash, int)
			or not -9223372036854775808 <= access_hash <= 9223372036854775807):
		raise ValueError("InputMedia requires a valid positive media id and access_hash")
	if isinstance(file_reference, (bytes, bytearray, memoryview)):
		file_reference = bytes(file_reference)
	elif isinstance(file_reference, (list, tuple)) and all(
			isinstance(value, int) and not isinstance(value, bool)
			and 0 <= value <= 255 for value in file_reference):
		file_reference = bytes(file_reference)
	else:
		raise ValueError("InputMedia file_reference must be bytes")
	kind = "document" if isinstance(media, _InputMediaDocument) else "photo"
	spoiler = getattr(media, "spoiler", False)
	if type(spoiler) is not bool:
		raise ValueError("InputMedia spoiler must be a boolean")
	return {"kind": kind, "id": item_id, "access_hash": str(access_hash),
		"file_reference": b64encode(file_reference).decode("ascii"),
		"spoiler": spoiler}


def _rpc_entities(values):
	entities = []
	for entity in values:
		kind = getattr(entity, "kind", None)
		if kind not in {"bold", "italic", "underline", "strike", "code", "pre",
				"spoiler", "blockquote", "text_link", "custom_emoji"}:
			raise ValueError("sendMedia contains an unsupported message entity")
		part = {"type": kind, "offset": getattr(entity, "offset", None),
			"length": getattr(entity, "length", None)}
		if kind == "pre":
			part["language"] = getattr(entity, "language", "")
		elif kind == "blockquote":
			part["collapsed"] = bool(getattr(entity, "collapsed", False))
		elif kind == "text_link":
			part["url"] = getattr(entity, "url", "")
		elif kind == "custom_emoji":
			part["document_id"] = getattr(entity, "document_id", 0)
		entities.append(part)
	return entities


def _rpc_reply_markup(markup):
	from base64 import b64encode
	from android_telegram import (
		_InlineButtonTypeBuy, _InlineButtonTypeCallback,
		_InlineButtonTypeCopy, _InlineButtonTypeDisabled,
		_InlineButtonTypeGame, _InlineButtonTypeSwitchInline,
		_InlineButtonTypeUrl, _InlineButtonTypeUrlAuth,
		_InlineButtonTypeUserProfile, _InlineButtonTypeWebView,
		_InlineQueryPeerType, _KeyboardButtonStyle,
		_KeyboardInlineButton, _KeyboardInlineButtonRow, _ReplyInlineMarkup)
	if not isinstance(markup, _ReplyInlineMarkup):
		raise TypeError("replyMarkup must be a supported TLRPC reply markup")
	rows = []
	button_count = 0
	for row in markup.rows:
		if not isinstance(row, _KeyboardInlineButtonRow):
			raise TypeError("replyMarkup rows must be KeyboardInlineButtonRow")
		buttons = []
		for button in row.buttons:
			button_count += 1
			if button_count > 100:
				raise ValueError("replyMarkup cannot contain more than 100 buttons")
			if not isinstance(button, _KeyboardInlineButton):
				raise TypeError("replyMarkup buttons must be KeyboardInlineButton")
			if not isinstance(button.text, str) or not button.text.strip() \
					or len(button.text) > 64:
				raise ValueError("inline keyboard button text must contain 1..64 characters")
			target = button.type
			if isinstance(target, _InlineButtonTypeUrl):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("inline URL button requires a non-empty URL")
				encoded = {"kind": "url", "url": target.url}
			elif isinstance(target, _InlineButtonTypeUrlAuth):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("URL-auth button requires a non-empty URL")
				fwd_text = target.fwd_text
				if fwd_text is not None and not isinstance(fwd_text, str):
					raise ValueError("URL-auth forward text must be a string or None")
				button_id = target.button_id
				if isinstance(button_id, bool) or not isinstance(button_id, int) \
						or not -2147483648 <= button_id <= 2147483647:
					raise ValueError("URL-auth button id must be a signed 32-bit integer")
				encoded = {"kind": "url_auth", "url": target.url,
					"fwd_text": fwd_text, "button_id": button_id}
			elif isinstance(target, _InlineButtonTypeWebView):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("webview button requires a non-empty URL")
				encoded = {"kind": "webview", "url": target.url}
			elif isinstance(target, _InlineButtonTypeCallback):
				data = target.data
				if isinstance(data, (bytearray, memoryview)):
					data = bytes(data)
				if not isinstance(data, bytes) or not 1 <= len(data) <= 64:
					raise ValueError("callback button data must contain 1..64 bytes")
				requires_password = target.requires_password
				if type(requires_password) is not bool:
					raise ValueError("callback requires_password must be a bool")
				encoded = {"kind": "callback",
					"data": b64encode(data).decode("ascii"),
					"requires_password": requires_password}
			elif isinstance(target, (_InlineButtonTypeGame, _InlineButtonTypeBuy,
					_InlineButtonTypeDisabled)):
				encoded = {"kind": target.kind}
			elif isinstance(target, _InlineButtonTypeCopy):
				if not isinstance(target.copy_text, str) or not target.copy_text:
					raise ValueError("copy button requires non-empty text")
				encoded = {"kind": "copy", "copy_text": target.copy_text}
			elif isinstance(target, _InlineButtonTypeUserProfile):
				user_id = target.user_id
				if isinstance(user_id, bool) or not isinstance(user_id, int) \
						or user_id <= 0 or user_id > 9223372036854775807:
					raise ValueError("user-profile button requires a positive 64-bit user id")
				encoded = {"kind": "user_profile", "user_id": str(user_id)}
			elif isinstance(target, _InlineButtonTypeSwitchInline):
				if not isinstance(target.query, str) or type(target.same_peer) is not bool:
					raise ValueError("switch-inline button query and same_peer are invalid")
				peer_types = []
				for peer_type in target.peer_types:
					if not isinstance(peer_type, _InlineQueryPeerType) or peer_type.kind not in {
							"same_bot_pm", "pm", "chat", "megagroup", "broadcast", "bot_pm"}:
						raise ValueError("switch-inline button contains an unsupported peer type")
					peer_types.append(peer_type.kind)
				encoded = {"kind": "switch_inline", "query": target.query,
					"same_peer": target.same_peer, "peer_types": peer_types}
			else:
				raise ValueError("replyMarkup button type is not supported")
			part = {"text": button.text, **encoded}
			style = button.style
			if style is not None:
				if not isinstance(style, _KeyboardButtonStyle):
					raise TypeError("button style must be KeyboardButtonStyle")
				for name in ("bg_primary", "bg_danger", "bg_success"):
					value = getattr(style, name)
					if type(value) is not bool:
						raise ValueError(f"button style {name} must be a bool")
					part[name] = value
				if style.icon is not None:
					icon = style.icon
					if isinstance(icon, bool) or not isinstance(icon, int) \
							or not -9223372036854775808 <= icon <= 9223372036854775807:
						raise ValueError("button style icon must be a signed 64-bit document id")
					part["icon"] = str(icon)
				part["styled"] = True
			buttons.append(part)
		if not buttons:
			raise ValueError("replyMarkup rows cannot be empty")
		rows.append(buttons)
	if not rows or len(rows) > 100:
		raise ValueError("replyMarkup must contain 1..100 button rows")
	return {"kind": "inline", "rows": rows}


def _rpc_reply_to(request):
	reply = getattr(request, "reply_to", None)
	if reply is None:
		return None
	message_id = getattr(reply, "reply_to_msg_id", 0)
	top_id = getattr(reply, "top_msg_id", 0)
	if (isinstance(message_id, bool) or not isinstance(message_id, int)
			or message_id <= 0 or isinstance(top_id, bool)
			or not isinstance(top_id, int) or top_id < 0
			or top_id > 2147483647):
		raise ValueError("sendMedia reply_to is invalid")
	return {"message_id": message_id, "top_id": top_id}


def send_request(request, callback, *, account=None):
	"""Send supported MTProto requests through the selected desktop account."""
	from android_telegram import TLRequest
	if not isinstance(request, TLRequest):
		raise TypeError("send_request expects a supported Telegram request object")
	if not isinstance(callback, RequestCallback) and not callable(callback):
		raise TypeError("callback must be callable or RequestCallback")
	account = _resolve_account(account)
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("send_request requires a non-negative Telegram account index")
	if request.method == "messages.sendMedia":
		message = getattr(request, "message", "")
		if not isinstance(message, str):
			raise ValueError("messages.sendMedia message must be a string")
		random_id = getattr(request, "random_id", 0)
		if isinstance(random_id, bool) or not isinstance(random_id, int):
			raise ValueError("messages.sendMedia random_id must be an integer")
		if not random_id:
			import secrets
			random_id = secrets.randbits(63) or 1
		params = {"peer": _rpc_input_peer(request.peer, "messages.sendMedia"),
			"media": _rpc_media(request.media), "message": message,
			"random_id": str(random_id)}
		reply_markup = getattr(request, "reply_markup", None)
		if reply_markup is not None:
			params["reply_markup"] = _rpc_reply_markup(reply_markup)
		entities = _rpc_entities(getattr(request, "entities", ()))
		if entities:
			params["entities"] = entities
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "messages.sendMultiMedia":
		items = list(getattr(request, "multi_media", ()))
		if not 1 <= len(items) <= 10:
			raise ValueError("messages.sendMultiMedia requires 1 to 10 media items")
		serialized = []
		for item in items:
			message = getattr(item, "message", "")
			if not isinstance(message, str):
				raise ValueError("InputSingleMedia message must be a string")
			random_id = getattr(item, "random_id", 0)
			if isinstance(random_id, bool) or not isinstance(random_id, int):
				raise ValueError("InputSingleMedia random_id must be an integer")
			if not random_id:
				import secrets
				random_id = secrets.randbits(63) or 1
			entry = {"media": _rpc_media(getattr(item, "media", None)),
				"message": message, "random_id": str(random_id)}
			entities = _rpc_entities(getattr(item, "entities", ()))
			if entities:
				entry["entities"] = entities
			serialized.append(entry)
		params = {"peer": _rpc_input_peer(request.peer, "messages.sendMultiMedia"),
			"multi_media": serialized}
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "channels.getFullChannel":
		channel = getattr(request, "channel", None)
		if channel is None:
			raise ValueError("channels.getFullChannel requires channel")
		params = {"channel_id": int(channel.channel_id),
			"access_hash": str(int(channel.access_hash))}
	elif request.method == "messages.getFullChat":
		chat_id = request.chat_id
		if isinstance(chat_id, bool) or not isinstance(chat_id, int) or chat_id <= 0:
			raise ValueError("messages.getFullChat requires a positive chat_id")
		params = {"chat_id": chat_id}
	elif request.method == "contacts.getContacts":
		hash_value = getattr(request, "hash", 0)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("contacts.getContacts hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "contacts.search":
		query = getattr(request, "q", None)
		limit = getattr(request, "limit", None)
		if not isinstance(query, str):
			raise ValueError("contacts.search q must be a string")
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("contacts.search limit must be between 1 and 100")
		params = {"q": query, "limit": limit}
	elif request.method == "contacts.resolveUsername":
		username = getattr(request, "username", None)
		if not isinstance(username, str) or not username.strip().lstrip("@"):
			raise ValueError("contacts.resolveUsername username must not be empty")
		username = username.strip().lstrip("@")
		params = {"username": username}
		referer = getattr(request, "referer", None)
		if referer is not None:
			if not isinstance(referer, str):
				raise ValueError("contacts.resolveUsername referer must be a string or None")
			params["referer"] = referer
	elif request.method == "contacts.resolvePhone":
		phone = getattr(request, "phone", None)
		if not isinstance(phone, str) or not phone.strip():
			raise ValueError("contacts.resolvePhone phone must not be empty")
		params = {"phone": phone.strip()}
	elif request.method == "contacts.getBlocked":
		offset = getattr(request, "offset", None)
		limit = getattr(request, "limit", None)
		my_stories_from = getattr(request, "my_stories_from", False)
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or not 0 <= offset <= 2147483647):
			raise ValueError("contacts.getBlocked offset must be non-negative")
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("contacts.getBlocked limit must be between 1 and 100")
		if type(my_stories_from) is not bool:
			raise ValueError("contacts.getBlocked my_stories_from must be a boolean")
		params = {"offset": offset, "limit": limit,
			"my_stories_from": my_stories_from}
	elif request.method == "messages.getDialogFilters":
		params = {}
	elif request.method == "contacts.getContactIDs":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("contacts.getContactIDs hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "contacts.getStatuses":
		params = {}
	elif request.method == "users.getFullUser":
		user = getattr(request, "id", None)
		kind = getattr(user, "kind", None)
		if kind == "self":
			params = {"id": {"kind": "self", "id": 0, "access_hash": "0"}}
		else:
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (kind != "user" or isinstance(user_id, bool)
					or not isinstance(user_id, int) or user_id <= 0
					or isinstance(access_hash, bool) or not isinstance(access_hash, int)):
				raise ValueError("users.getFullUser requires a valid InputUser")
			params = {"id": {"kind": "user", "id": user_id,
				"access_hash": str(access_hash)}}
	elif request.method == "messages.readMessageContents":
		ids = list(request.id)
		if not ids or any(isinstance(item, bool) or not isinstance(item, int)
				or item <= 0 or item > 2147483647 for item in ids):
			raise ValueError("messages.readMessageContents requires positive message ids")
		params = {"id": ids}
	elif request.method == "messages.getMessages":
		ids = list(request.id)
		if not ids or any(isinstance(item, bool) or not isinstance(item, int)
				or item <= 0 or item > 2147483647 for item in ids):
			raise ValueError("messages.getMessages requires positive message ids")
		params = {"id": ids}
	elif request.method == "messages.getMessageEditData":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageEditData")
		message_id = getattr(request, "id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageEditData id must be positive")
		params = {"peer": peer, "id": message_id}
	elif request.method == "channels.getMessages":
		channel = getattr(request, "channel", None)
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getMessages requires a valid InputChannel")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("channels.getMessages requires 1 to 100 positive message ids")
		params = {"channel_id": channel_id,
			"access_hash": str(access_hash), "id": ids}
	elif request.method == "messages.getPollResults":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getPollResults")
		msg_id = getattr(request, "msg_id", None)
		poll_hash = getattr(request, "poll_hash", 0)
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.getPollResults msg_id must be positive")
		if (isinstance(poll_hash, bool) or not isinstance(poll_hash, int)
				or not -9223372036854775808 <= poll_hash <= 9223372036854775807):
			raise ValueError("messages.getPollResults poll_hash must be a signed 64-bit integer")
		params = {"peer": peer, "msg_id": msg_id, "poll_hash": str(poll_hash)}
	elif request.method == "messages.getChats":
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0
				or item > 9223372036854775807 for item in ids):
			raise ValueError("messages.getChats requires 1 to 100 positive chat ids")
		params = {"id": ids}
	elif request.method == "users.getUsers":
		users = list(request.id)
		if not users or len(users) > 100:
			raise ValueError("users.getUsers requires 1 to 100 InputUser values")
		params_users = []
		for user in users:
			kind = getattr(user, "kind", None)
			if kind == "self":
				params_users.append({"kind": "self"})
				continue
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (kind != "user" or isinstance(user_id, bool)
					or not isinstance(user_id, int) or user_id <= 0
					or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)):
				raise ValueError("users.getUsers requires valid InputUser values")
			params_users.append({"kind": "user", "id": user_id,
				"access_hash": str(access_hash)})
		params = {"id": params_users}
	elif request.method == "messages.getHistory":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.getHistory requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.getHistory requires a positive peer id")
		params = {"peer": {"kind": peer.kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}}
		for field in ("offset_id", "offset_date", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getHistory {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getHistory limit must be between 1 and 100")
	elif request.method == "upload.getFile":
		location = getattr(request, "location", None)
		location_kind = getattr(location, "kind", None)
		if location is None or location_kind != "document":
			raise ValueError("upload.getFile requires an InputDocumentFileLocation")
		file_id = getattr(location, "id", None)
		access_hash = getattr(location, "access_hash", None)
		file_reference = getattr(location, "file_reference", None)
		thumb_size = getattr(location, "thumb_size", "")
		if (isinstance(file_id, bool) or not isinstance(file_id, int) or file_id <= 0
				or isinstance(access_hash, bool) or not isinstance(access_hash, int)
				or not -9223372036854775808 <= access_hash <= 9223372036854775807):
			raise ValueError("upload.getFile document id and access_hash are invalid")
		if isinstance(file_reference, (bytes, bytearray, memoryview)):
			file_reference = bytes(file_reference)
		elif isinstance(file_reference, (list, tuple)) and all(
				isinstance(value, int) and not isinstance(value, bool)
				and 0 <= value <= 255 for value in file_reference):
			file_reference = bytes(file_reference)
		else:
			raise ValueError("upload.getFile file_reference must be bytes")
		if not isinstance(thumb_size, str):
			raise ValueError("upload.getFile thumb_size must be a string")
		offset = getattr(request, "offset", None)
		limit = getattr(request, "limit", None)
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or offset < 0 or offset % 1024
				or isinstance(limit, bool) or not isinstance(limit, int)
				or not 4096 <= limit <= 1024 * 1024 or limit % 1024):
			raise ValueError("upload.getFile offset and limit must be aligned to 1024 bytes")
		params = {"location": {"kind": "document", "id": file_id,
			"access_hash": str(access_hash),
			"file_reference": b64encode(file_reference).decode("ascii"),
			"thumb_size": thumb_size}, "offset": offset, "limit": limit}
	elif request.method == "messages.search":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.search requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.search requires a positive peer id")
		query = request.q
		if not isinstance(query, str):
			raise ValueError("messages.search q must be a string")
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}, "q": query}
		for field in ("min_date", "max_date", "offset_id", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.search {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.search limit must be between 1 and 100")
	elif request.method == "messages.getReplies":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.getReplies requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.getReplies requires a positive peer id")
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}}
		for field in ("msg_id", "offset_id", "offset_date", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getReplies {field} must be an integer")
			params[field] = value
		if params["msg_id"] <= 0:
			raise ValueError("messages.getReplies msg_id must be positive")
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getReplies limit must be between 1 and 100")
	elif request.method == "messages.getDialogs":
		params = {}
		for field in ("folder_id", "offset_date", "offset_id", "limit", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getDialogs {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getDialogs limit must be between 1 and 100")
		offset_peer = getattr(request, "offset_peer", None)
		if offset_peer is None:
			params["offset_peer"] = {"kind": "empty", "id": 0, "access_hash": "0"}
		else:
			peer_kind = getattr(offset_peer, "kind", None)
			peer_id = getattr(offset_peer, "id", None)
			if peer_kind == "user":
				peer_id = getattr(offset_peer, "user_id", peer_id)
			elif peer_kind == "chat":
				peer_id = getattr(offset_peer, "chat_id", peer_id)
			elif peer_kind == "channel":
				peer_id = getattr(offset_peer, "channel_id", peer_id)
			if peer_kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
				raise ValueError("messages.getDialogs offset_peer must be a valid InputPeer")
			params["offset_peer"] = {"kind": peer_kind, "id": peer_id,
				"access_hash": str(getattr(offset_peer, "access_hash", 0))}
	elif request.method == "messages.getPeerDialogs":
		peers = list(getattr(request, "peers", ()))
		if not 1 <= len(peers) <= 100:
			raise ValueError("messages.getPeerDialogs requires 1 to 100 input dialog peers")
		params_peers = []
		for dialog_peer in peers:
			kind = getattr(dialog_peer, "kind", None)
			if kind == "folder":
				folder_id = getattr(dialog_peer, "folder_id", None)
				if (isinstance(folder_id, bool) or not isinstance(folder_id, int)
						or not 0 <= folder_id <= 2147483647):
					raise ValueError("messages.getPeerDialogs folder_id is invalid")
				params_peers.append({"kind": "folder", "folder_id": folder_id})
			elif kind == "community":
				channel = getattr(dialog_peer, "community", None)
				channel_id = getattr(channel, "channel_id", None)
				access_hash = getattr(channel, "access_hash", None)
				if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
						or channel_id <= 0 or isinstance(access_hash, bool)
						or not isinstance(access_hash, int)):
					raise ValueError("messages.getPeerDialogs community is invalid")
				params_peers.append({"kind": "community", "channel_id": channel_id,
					"access_hash": str(access_hash)})
			elif kind == "peer":
				peer = getattr(dialog_peer, "peer", None)
				peer_kind = getattr(peer, "kind", None)
				peer_id = getattr(peer, "id", None)
				if peer_kind == "user":
					peer_id = getattr(peer, "user_id", peer_id)
				elif peer_kind == "chat":
					peer_id = getattr(peer, "chat_id", peer_id)
				elif peer_kind == "channel":
					peer_id = getattr(peer, "channel_id", peer_id)
				if peer_kind == "self":
					params_peers.append({"kind": "peer", "peer": {"kind": "self"}})
					continue
				access_hash = getattr(peer, "access_hash", 0)
				if (peer_kind not in {"user", "chat", "channel"}
						or isinstance(peer_id, bool) or not isinstance(peer_id, int)
						or peer_id <= 0 or isinstance(access_hash, bool)
						or not isinstance(access_hash, int)):
					raise ValueError("messages.getPeerDialogs peer is invalid")
				params_peers.append({"kind": "peer", "peer": {
					"kind": peer_kind, "id": peer_id,
					"access_hash": str(access_hash)}})
			else:
				raise ValueError("messages.getPeerDialogs requires InputDialogPeer values")
		params = {"peers": params_peers}
	elif request.method == "messages.getPinnedDialogs":
		folder_id = getattr(request, "folder_id", None)
		if (isinstance(folder_id, bool) or not isinstance(folder_id, int)
				or not 0 <= folder_id <= 2147483647):
			raise ValueError("messages.getPinnedDialogs folder_id must be a non-negative integer")
		params = {"folder_id": folder_id}
	elif request.method == "messages.getMessageReactionsList":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageReactionsList")
		message_id = getattr(request, "id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageReactionsList id must be positive")
		offset = getattr(request, "offset", "")
		if offset is None:
			offset = ""
		if not isinstance(offset, str):
			raise ValueError("messages.getMessageReactionsList offset must be a string")
		limit = getattr(request, "limit", 100)
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("messages.getMessageReactionsList limit must be between 1 and 100")
		reaction_value = getattr(request, "reaction", None)
		reaction = None
		if reaction_value is not None:
			kind = getattr(reaction_value, "kind", None)
			if kind == "emoji":
				emoticon = getattr(reaction_value, "emoticon", None)
				if not isinstance(emoticon, str) or not emoticon:
					raise ValueError("messages.getMessageReactionsList reaction emoji is invalid")
				reaction = {"kind": kind, "emoticon": emoticon}
			elif kind == "custom_emoji":
				document_id = getattr(reaction_value, "document_id", None)
				if (isinstance(document_id, bool) or not isinstance(document_id, int)
						or not 0 < document_id <= 9223372036854775807):
					raise ValueError("messages.getMessageReactionsList custom emoji id is invalid")
				reaction = {"kind": kind, "document_id": str(document_id)}
			elif kind == "paid":
				reaction = {"kind": kind}
			else:
				raise ValueError("messages.getMessageReactionsList reaction is unsupported")
		params = {"peer": peer, "id": message_id, "reaction": reaction,
			"offset": offset, "limit": limit}
	elif request.method == "messages.getMessageReadParticipants":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageReadParticipants")
		message_id = getattr(request, "msg_id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageReadParticipants msg_id must be positive")
		params = {"peer": peer, "msg_id": message_id}
	elif request.method == "messages.getMessagesViews":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessagesViews")
		ids = list(getattr(request, "id", ()))
		if (not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or not 0 < item <= 2147483647
				for item in ids)):
			raise ValueError("messages.getMessagesViews requires 1..100 positive message ids")
		increment = getattr(request, "increment", False)
		if not isinstance(increment, bool):
			raise ValueError("messages.getMessagesViews increment must be a bool")
		params = {"peer": peer, "id": ids, "increment": increment}
	elif request.method == "messages.getAvailableReactions":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -2147483648 <= hash_value <= 2147483647):
			raise ValueError("messages.getAvailableReactions hash must be a signed 32-bit integer")
		params = {"hash": hash_value}
	elif request.method == "messages.sendReaction":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.sendReaction")
		message_id = getattr(request, "msg_id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.sendReaction msg_id must be positive")
		big = getattr(request, "big", False)
		add_to_recent = getattr(request, "add_to_recent", False)
		if type(big) is not bool or type(add_to_recent) is not bool:
			raise ValueError("messages.sendReaction flags must be booleans")
		reactions = []
		for value in list(getattr(request, "reaction", ()) or ()):
			kind = getattr(value, "kind", None)
			if kind == "emoji":
				emoticon = getattr(value, "emoticon", None)
				if not isinstance(emoticon, str) or not emoticon:
					raise ValueError("messages.sendReaction emoji is invalid")
				reactions.append({"kind": kind, "emoticon": emoticon})
			elif kind == "custom_emoji":
				document_id = getattr(value, "document_id", None)
				if (isinstance(document_id, bool) or not isinstance(document_id, int)
						or not 0 < document_id <= 9223372036854775807):
					raise ValueError("messages.sendReaction custom emoji id is invalid")
				reactions.append({"kind": kind, "document_id": str(document_id)})
			elif kind == "paid":
				reactions.append({"kind": kind})
			else:
				raise ValueError("messages.sendReaction contains an unsupported reaction")
		params = {"peer": peer, "msg_id": message_id, "reaction": reactions,
			"big": big, "add_to_recent": add_to_recent}
	elif request.method == "messages.sendMessage":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.sendMessage requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.sendMessage requires a positive peer id")
		message = getattr(request, "message", None)
		if not isinstance(message, str) or not message:
			raise ValueError("messages.sendMessage requires non-empty text")
		random_id = getattr(request, "random_id", 0)
		if isinstance(random_id, bool) or not isinstance(random_id, int):
			raise ValueError("messages.sendMessage random_id must be an integer")
		if random_id == 0:
			import secrets
			random_id = secrets.randbits(63) or 1
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))},
			"message": message, "random_id": str(random_id)}
		entities = []
		for entity in getattr(request, "entities", ()):
			kind = getattr(entity, "kind", None)
			if kind not in {"bold", "italic", "underline", "strike", "code",
					"pre", "spoiler", "blockquote", "text_link", "custom_emoji"}:
				raise ValueError("messages.sendMessage contains an unsupported entity")
			part = {"type": kind, "offset": getattr(entity, "offset", None),
				"length": getattr(entity, "length", None)}
			if kind == "pre":
				part["language"] = getattr(entity, "language", "")
			elif kind == "blockquote":
				part["collapsed"] = bool(getattr(entity, "collapsed", False))
			elif kind == "text_link":
				part["url"] = getattr(entity, "url", "")
			elif kind == "custom_emoji":
				part["document_id"] = getattr(entity, "document_id", 0)
			entities.append(part)
		if entities:
			params["entities"] = entities
		reply_to = getattr(request, "reply_to", None)
		if reply_to is not None:
			reply_id = getattr(reply_to, "reply_to_msg_id", 0)
			top_id = getattr(reply_to, "top_msg_id", 0)
			if (isinstance(reply_id, bool) or not isinstance(reply_id, int)
					or reply_id <= 0 or isinstance(top_id, bool)
				or not isinstance(top_id, int) or top_id < 0):
				raise ValueError("messages.sendMessage reply_to is invalid")
			params["reply_to_msg_id"] = reply_id
			params["top_msg_id"] = top_id
	elif request.method == "messages.forwardMessages":
		def input_peer(value, field):
			kind = getattr(value, "kind", None)
			peer_id = getattr(value, "id", None)
			if kind == "user":
				peer_id = getattr(value, "user_id", peer_id)
			elif kind == "chat":
				peer_id = getattr(value, "chat_id", peer_id)
			elif kind == "channel":
				peer_id = getattr(value, "channel_id", peer_id)
			if kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
				raise ValueError(f"messages.forwardMessages requires valid {field}")
			return {"kind": kind, "id": peer_id,
				"access_hash": str(getattr(value, "access_hash", 0))}
		from_peer = input_peer(getattr(request, "from_peer", None), "from_peer")
		to_peer = input_peer(getattr(request, "to_peer", None), "to_peer")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("messages.forwardMessages requires 1 to 100 positive message ids")
		random_ids = list(getattr(request, "random_id", ()))
		if not random_ids:
			import secrets
			random_ids = [secrets.randbits(63) or 1 for _ in ids]
		if len(random_ids) != len(ids) or any(isinstance(item, bool)
				or not isinstance(item, int) or item == 0
				or abs(item) > 9223372036854775807 for item in random_ids):
			raise ValueError("messages.forwardMessages random_id must match id count")
		top_id = getattr(request, "top_msg_id", 0)
		if isinstance(top_id, bool) or not isinstance(top_id, int) or top_id < 0 or top_id > 2147483647:
			raise ValueError("messages.forwardMessages top_msg_id is invalid")
		for field in ("drop_author", "drop_media_captions"):
			if type(getattr(request, field, False)) is not bool:
				raise ValueError(f"messages.forwardMessages {field} must be a boolean")
		params = {"from_peer": from_peer, "to_peer": to_peer, "id": ids,
			"random_id": [str(value) for value in random_ids],
			"top_msg_id": top_id,
			"drop_author": request.drop_author,
			"drop_media_captions": request.drop_media_captions}
	elif request.method in {"messages.deleteMessages", "channels.deleteMessages"}:
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError(f"{request.method} requires 1 to 100 positive message ids")
		params = {"id": ids}
		if request.method == "messages.deleteMessages":
			if type(request.revoke) is not bool:
				raise ValueError("messages.deleteMessages revoke must be a boolean")
			params["revoke"] = request.revoke
		else:
			channel = request.channel
			if channel is None:
				raise ValueError("channels.deleteMessages requires channel")
			channel_id = getattr(channel, "channel_id", None)
			access_hash = getattr(channel, "access_hash", None)
			if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
					or channel_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)):
				raise ValueError("channels.deleteMessages requires a valid InputChannel")
			params["channel_id"] = channel_id
			params["access_hash"] = str(access_hash)
	elif request.method == "channels.getParticipant":
		channel = request.channel
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getParticipant requires a valid InputChannel")
		participant = request.participant
		kind = getattr(participant, "kind", None)
		if kind == "self":
			participant_params = {"kind": "self", "id": 0, "access_hash": "0"}
		elif kind == "user":
			user_id = getattr(participant, "user_id", getattr(participant, "id", None))
			user_hash = getattr(participant, "access_hash", None)
			if (isinstance(user_id, bool) or not isinstance(user_id, int)
					or user_id <= 0 or isinstance(user_hash, bool)
					or not isinstance(user_hash, int)):
				raise ValueError("channels.getParticipant requires a valid user peer")
			participant_params = {"kind": kind, "id": user_id,
				"access_hash": str(user_hash)}
		else:
			raise ValueError("channels.getParticipant supports user or self peer")
		params = {"channel_id": channel_id,
			"access_hash": str(access_hash), "participant": participant_params}
	elif request.method == "channels.getParticipants":
		channel = request.channel
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getParticipants requires a valid InputChannel")
		participant_filter = getattr(request, "filter", None)
		filter_kind = getattr(participant_filter, "kind", None)
		query_kinds = {"search", "banned", "kicked", "contacts"}
		if filter_kind not in {"recent", "admins", "bots", "mentions", *query_kinds}:
			raise ValueError("channels.getParticipants requires a supported participant filter")
		filter_params = {"kind": filter_kind}
		if filter_kind in query_kinds:
			query = getattr(participant_filter, "q", "")
			if not isinstance(query, str):
				raise ValueError("channels.getParticipants filter query must be a string")
			filter_params["q"] = query
		elif filter_kind == "mentions":
			query = getattr(participant_filter, "q", None)
			if query is not None:
				if not isinstance(query, str):
					raise ValueError("channels.getParticipants mentions query must be a string")
				filter_params["q"] = query
			top_msg_id = getattr(participant_filter, "top_msg_id", None)
			if top_msg_id is not None:
				if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
						or not 0 <= top_msg_id <= 2147483647):
					raise ValueError("channels.getParticipants mentions top_msg_id is invalid")
				filter_params["top_msg_id"] = top_msg_id
		params = {"channel_id": channel_id, "access_hash": str(access_hash),
			"filter": filter_params}
		for field in ("offset", "limit", "hash"):
			value = getattr(request, field, 0)
			if (isinstance(value, bool) or not isinstance(value, int)
					or (field == "offset" and value < 0)
					or (field == "limit" and not 1 <= value <= 200)
					or (field == "hash" and not -9223372036854775808 <= value <= 9223372036854775807)):
				raise ValueError(f"channels.getParticipants {field} is invalid")
			params[field] = str(value) if field == "hash" else value
	else:
		raise NotImplementedError(f"MTProto request {request.method!r} is not supported yet")
	if isinstance(callback, RequestCallback):
		if callback.account is None:
			callback.account = account
		if callback._scheduled and not callback._cancelled and not callback._completed:
			raise ValueError("RequestCallback is already scheduled")
	else:
		callback = RequestCallback(callback, account)
	from plugin_settings import _plugin
	plugin = _plugin()
	with _request_lock:
		request_id = next(_request_ids)
		callback._scheduled = True
		_request_callbacks[request_id] = (plugin, callback, account,
			get_peer_context())
	try:
		from desktop_effects import emit_effect
		emit_effect({"type": "rpc_request", "request_id": request_id,
			"account": account, "method": request.method,
			"params": params})
	except BaseException:
		with _request_lock:
			_request_callbacks.pop(request_id, None)
		callback.cancel()
		raise
	return request_id


class _Vector:
	def __init__(self, size=0, values=()):
		self._size = max(0, int(size))
		self._values = list(values)

	def size(self):
		return self._size

	def __len__(self):
		return self._size

	def __iter__(self):
		return iter(self._values)

	def __getitem__(self, index):
		return self._values[index]


def _response_object(value):
	if isinstance(value, dict):
		if set(value) == {"__bytes__"} and isinstance(value["__bytes__"], str):
			try:
				return b64decode(value["__bytes__"], validate=True)
			except (ValueError, TypeError):
				return b""
		result = {key: _response_object(item) for key, item in value.items()
			if key != "participants_count"}
		if "participants_count" in value:
			count_value = value["participants_count"]
			result["participants_count"] = count_value
			if value.get("participants_available", True):
				result["participants"] = SimpleNamespace(participants=_Vector(count_value))
			result.pop("participants_available", None)
		return SimpleNamespace(**result)
	if isinstance(value, list):
		return _Vector(len(value), (_response_object(item) for item in value))
	return value


def dispatch_request_result(request_id, response=None, error=None):
	if isinstance(request_id, bool) or not isinstance(request_id, int):
		raise TypeError("request_id must be an integer")
	with _request_lock:
		entry = _request_callbacks.pop(request_id, None)
	if entry is None:
		return {"delivered": False}
	plugin, callback, account, peer_context = entry
	from runtime import _plugin_scope
	with _plugin_scope(plugin, account), peer_scope(peer_context):
		if isinstance(response, dict) and isinstance(response.get("__tl_dump__"), str):
			from runtime import _decode_tl_dump
			response = _decode_tl_dump(response)
		callback.run(_response_object(response) if response is not None else None,
			SimpleNamespace(text=str(error)) if error else None)
	return {"delivered": True}


def cancel_plugin_requests(plugin):
	with _request_lock:
		for request_id, entry in tuple(_request_callbacks.items()):
			if entry[0] is plugin:
				_request_callbacks.pop(request_id, None)
				entry[1].cancel()


def cancel_request_callback(request_id):
	if isinstance(request_id, bool) or not isinstance(request_id, int):
		raise TypeError("request_id must be an integer")
	with _request_lock:
		entry = _request_callbacks.pop(request_id, None)
	if entry is None:
		return False
	entry[1].cancel()
	return True


class AccountClient:
	"""Account-bound facade; Telegram operations need the desktop API bridge."""
	def __init__(self, account):
		self.account = account

	def get_account_instance(self):
		return get_account_instance(self.account)

	def get_messages_controller(self):
		return get_messages_controller(self.account)

	def get_contacts_controller(self):
		return get_contacts_controller(self.account)

	def get_send_messages_helper(self):
		return get_send_messages_helper(self.account)

	def get_connections_manager(self):
		return get_connections_manager(self.account)

	def get_user_config(self):
		return get_user_config(self.account)

	def get_notification_center(self):
		return get_notification_center(self.account)

	def send_request(self, request, callback):
		return send_request(request, callback, account=self.account)

	def send_text(self, peer, text, *, parse_mode=None, **kwargs):
		return send_text(peer, text, account=self.account,
			parse_mode=parse_mode, **kwargs)

	def send_message(self, params, parse_mode=None):
		return send_message(params, parse_mode, account=self.account)

	def send_document(self, peer, path, caption="", **kwargs):
		return send_document(peer, path, caption=caption,
			account=self.account, **kwargs)

	def send_photo(self, peer, path, caption="", high_quality=False, **kwargs):
		return send_photo(peer, path, caption=caption,
			high_quality=high_quality, account=self.account, **kwargs)

	def send_video(self, peer, path, caption="", **kwargs):
		return send_video(peer, path, caption=caption,
			account=self.account, **kwargs)

	def send_audio(self, peer, path, caption="", **kwargs):
		return send_audio(peer, path, caption=caption,
			account=self.account, **kwargs)

	def edit_message(self, message, text=None, file_path=None,
			with_spoiler=False, parse_mode=None):
		return edit_message(message, text, file_path, with_spoiler,
			parse_mode, account=self.account)

	def __getattr__(self, name):
		return _unsupported(name)


def get_client(account=None):
	if account is None:
		account = get_selected_account()
	return AccountClient(_validate_account(account))


def get_messages_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import MessagesController
	return MessagesController.getInstance(account)


def get_media_data_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		try:
			account = get_selected_account()
		except RuntimeError:
			account = 0
	_validate_account(account)
	from android_telegram import MediaDataController
	return MediaDataController.getInstance(account)


def get_contacts_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import ContactsController
	return ContactsController.getInstance(account)


def get_connections_manager(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("ConnectionsManager account must be non-negative")
	from android_telegram import ConnectionsManager
	return ConnectionsManager.getInstance(account)


def get_last_fragment():
	from android_telegram import DesktopFragment
	account = get_hook_account()
	if account is None:
		account = get_selected_account()
	return DesktopFragment.getInstance(account)


def get_account_instance(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import AccountInstance
	return AccountInstance.getInstance(account)


def get_user_config(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import UserConfig
	return UserConfig.getInstance(account)


def get_send_messages_helper(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _SendMessagesHelper
	return _SendMessagesHelper.getInstance(account)


def get_notification_center(account=None):
	if account is None:
		account = get_hook_account()
		if account is None:
			account = get_selected_account()
	from android_telegram import NotificationCenter
	return NotificationCenter.getInstance(account)


def send_text(peer, text, *, account=None, parse_mode=None, **kwargs):
	"""Send text using the same parameter contract as exteraGram's helper."""
	params = {"peer": peer, "message": text}
	params.update(kwargs)
	return send_message(params, parse_mode, account=account)


def send_message(params, parse_mode=None, *, account=None):
	"""Queue a supported text SendMessageParams dictionary in the Qt host."""
	account = _resolve_account(account)
	if not isinstance(params, dict):
		raise TypeError("params must be a dictionary")
	allowed = {"peer", "message", "caption", "entities", "replyToMsg",
		"replyToTopMsg", "notify", "scheduleDate", "scheduleRepeatPeriod",
		"effect_id", "searchLinks", "photo", "document", "path",
		"sendingHighQuality", "hasMediaSpoilers", "ttl", "replyMarkup", "params"}
	allowed.update({"stars", "quick_reply_shortcut_id", "invert_media"})
	unsupported = set(params) - allowed
	if unsupported:
		option = sorted(unsupported)[0]
		raise NotImplementedError(f"client_utils.send_message option {option!r} is not supported yet")
	peer = params.get("peer")
	if (isinstance(peer, bool) or not isinstance(peer, int) or peer == 0
		or abs(peer) > 9007199254740991):
		raise TypeError("peer must be a non-zero integer dialog id")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	photo = params.get("photo") is not None
	document = params.get("document") is not None
	path = params.get("path")
	search_links = params.get("searchLinks", True)
	if type(search_links) is not bool:
		raise TypeError("searchLinks must be a boolean")
	if params.get("params") is not None:
		raise NotImplementedError("send_message params are not supported yet")
	if photo or document or path is not None:
		if photo and document:
			raise ValueError("send_message cannot send photo and document together")
		caption = params.get("message") or params.get("caption", "")
		if not isinstance(caption, str):
			raise TypeError("message or caption must be a string")
		if not isinstance(path, str) or not path:
			raise TypeError("media send_message requires a local file path")
		mediaType = "photo" if photo else "document"
		if "entities" in params and not parse_mode:
			entities = params["entities"]
			if not isinstance(entities, list) or any(not isinstance(item, dict) for item in entities):
				raise TypeError("entities must be a list of entity dictionaries")
			from text_formatting import normalize_entities
			entities = normalize_entities(entities)
		else:
			entities = None
		return _send_file(mediaType, peer, path, caption=caption,
			account=account, parse_mode=parse_mode, entities=entities,
			replyMarkup=params.get("replyMarkup"),
			high_quality=params.get("sendingHighQuality", False),
			stars=params.get("stars", 0),
			quick_reply_shortcut_id=params.get("quick_reply_shortcut_id", 0),
			invert_media=params.get("invert_media", False),
			replyToMsg=params.get("replyToMsg"),
			replyToTopMsg=params.get("replyToTopMsg"),
			notify=params.get("notify", True),
			scheduleDate=params.get("scheduleDate"),
			scheduleRepeatPeriod=params.get("scheduleRepeatPeriod"),
			effect_id=params.get("effect_id"),
			hasMediaSpoilers=params.get("hasMediaSpoilers", False),
			ttl=params.get("ttl"))
	if params.get("ttl") is not None or params.get("hasMediaSpoilers", False) \
		or params.get("sendingHighQuality", False):
		raise ValueError("media-only send_message options require a media path")
	text = params.get("message")
	if not text:
		text = params.get("caption", text)
	if not isinstance(text, str):
		raise TypeError("message or caption must be a string")
	if not text:
		raise ValueError("Message text must not be empty")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(text, parse_mode)
	else:
		formatted = {"message": text, "entities": []}
	entities = params.get("entities")
	if entities is not None:
		if not isinstance(entities, list) or any(not isinstance(item, dict) for item in entities):
			raise TypeError("entities must be a list of entity dictionaries")
		if not parse_mode:
			from text_formatting import normalize_entities
			formatted = {"message": text, "entities": normalize_entities(entities)}
	effect = {"type": "send_message", "account": account,
		"peer": peer, "text": formatted["message"], "entities": formatted["entities"]}
	if params.get("replyMarkup") is not None:
		effect["reply_markup"] = _rpc_reply_markup(params["replyMarkup"])
	if not search_links:
		effect["searchLinks"] = False
	for key in ("replyToMsg", "replyToTopMsg", "scheduleDate", "scheduleRepeatPeriod", "effect_id"):
		value = params.get(key)
		if value is not None:
			if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
				raise TypeError(f"{key} must be a non-negative integer")
			if key in {"replyToMsg", "replyToTopMsg"} and value == 0:
				raise ValueError(f"{key} must be a positive message id")
			effect[key] = value
	if type(params.get("notify", True)) is not bool:
		raise TypeError("notify must be a boolean")
	effect["notify"] = params.get("notify", True)
	for key in ("stars", "quick_reply_shortcut_id"):
		value = params.get(key, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not 0 <= value <= 2147483647):
			raise TypeError(f"{key} must be a non-negative 32-bit integer")
		if value:
			effect[key] = value
	invert_media = params.get("invert_media", False)
	if type(invert_media) is not bool:
		raise TypeError("invert_media must be a boolean")
	if invert_media:
		effect["invert_media"] = True
	if "replyToTopMsg" in effect and "replyToMsg" not in effect:
		raise ValueError("replyToTopMsg requires replyToMsg")
	if "scheduleRepeatPeriod" in effect and not effect.get("scheduleDate"):
		raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
	from desktop_effects import emit_effect
	emit_effect(effect)
	return None


def _send_file(media_type, peer, path, *, caption="", account=None,
		parse_mode=None, high_quality=False, entities=None, **kwargs):
	account = _resolve_account(account)
	if (isinstance(peer, bool) or not isinstance(peer, int) or peer == 0
		or abs(peer) > 9007199254740991):
		raise TypeError("peer must be a non-zero integer dialog id")
	if not isinstance(path, str) or not path:
		raise TypeError("path must be a non-empty local file path")
	if not isinstance(caption, str):
		raise TypeError("caption must be a string")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if type(high_quality) is not bool:
		raise TypeError("high_quality must be a boolean")
	if media_type != "photo" and high_quality:
		raise TypeError("high_quality is only supported for photos")
	if "parse_mode" in kwargs:
		parse_mode = kwargs.pop("parse_mode")
	allowed = {"replyToMsg", "replyToTopMsg", "notify", "scheduleDate",
		"scheduleRepeatPeriod", "effect_id", "hasMediaSpoilers", "ttl",
		"stars", "quick_reply_shortcut_id", "invert_media", "replyMarkup"}
	unsupported = set(kwargs) - allowed
	if unsupported:
		option = sorted(unsupported)[0]
		raise NotImplementedError(f"client_utils.send_{media_type} option {option!r} is not supported yet")
	effect = {"type": "send_media", "media_type": media_type,
		"account": account, "peer": peer, "path": path,
		"caption": caption, "entities": []}
	if parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(caption, parse_mode)
		effect["caption"] = formatted["message"]
		effect["entities"] = formatted["entities"]
	elif entities is not None:
		effect["entities"] = entities
	if media_type == "photo":
		effect["high_quality"] = high_quality
	if kwargs.get("replyMarkup") is not None:
		effect["reply_markup"] = _rpc_reply_markup(kwargs["replyMarkup"])
	if type(kwargs.get("hasMediaSpoilers", False)) is not bool:
		raise TypeError("hasMediaSpoilers must be a boolean")
	effect["hasMediaSpoilers"] = kwargs.get("hasMediaSpoilers", False)
	for key in ("stars", "quick_reply_shortcut_id"):
		value = kwargs.get(key, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not 0 <= value <= 2147483647):
			raise TypeError(f"{key} must be a non-negative 32-bit integer")
		if value:
			effect[key] = value
	invert_media = kwargs.get("invert_media", False)
	if type(invert_media) is not bool:
		raise TypeError("invert_media must be a boolean")
	if invert_media:
		effect["invert_media"] = True
	for key in ("replyToMsg", "replyToTopMsg", "scheduleDate", "scheduleRepeatPeriod"):
		value = kwargs.get(key)
		if value is not None:
			if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
				raise TypeError(f"{key} must be a non-negative integer")
			if key == "replyToMsg" and value == 0:
				raise ValueError("replyToMsg must be a positive message id")
			effect[key] = value
	if "replyToTopMsg" in effect and (effect["replyToTopMsg"] == 0
		or "replyToMsg" not in effect):
		raise ValueError("replyToTopMsg requires a positive replyToMsg")
	if "scheduleRepeatPeriod" in effect and not effect.get("scheduleDate"):
		raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
	if "ttl" in kwargs and kwargs["ttl"] is not None:
		ttl = kwargs["ttl"]
		if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl < 0 or ttl > 9007199254740991:
			raise TypeError("ttl must be a non-negative integer")
		if ttl and effect.get("scheduleDate"):
			raise ValueError("ttl cannot be used with scheduled media")
		if ttl:
			effect["ttl"] = ttl
	if "effect_id" in kwargs and kwargs["effect_id"] is not None:
		value = kwargs["effect_id"]
		if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
			raise TypeError("effect_id must be a non-negative integer")
		effect["effect_id"] = value
	if type(kwargs.get("notify", True)) is not bool:
		raise TypeError("notify must be a boolean")
	effect["notify"] = kwargs.get("notify", True)
	from desktop_effects import emit_effect
	emit_effect(effect)
	return None


def send_document(peer, path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local file as a document using Desktop's native upload pipeline."""
	return _send_file("document", peer, path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def send_photo(peer, path, caption="", high_quality=False,
		*, account=None, parse_mode=None, **kwargs):
	"""Send a local image as a Telegram photo."""
	return _send_file("photo", peer, path, caption=caption,
		high_quality=high_quality, account=account, parse_mode=parse_mode, **kwargs)


def send_video(peer, path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local video using Desktop's media preparation pipeline."""
	return _send_file("video", peer, path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def send_audio(peer, path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local audio file using Desktop's media preparation pipeline."""
	return _send_file("audio", peer, path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def edit_message(message, text=None, file_path=None, with_spoiler=False,
		parse_mode=None, *, account=None):
	"""Edit a message represented by the desktop's read-only menu proxy."""
	if account is None:
		account = get_hook_account()
	data = getattr(message, "_data", None)
	if not isinstance(data, dict):
		raise TypeError("message must be a DesktopMessage context object")
	try:
		message_id = message.getId()
		peer = message.getDialogId()
	except (AttributeError, KeyError, TypeError) as error:
		raise TypeError("message must expose getId() and getDialogId()") from error
	if isinstance(message_id, bool) or not isinstance(message_id, int) or message_id <= 0:
		raise TypeError("message id must be a positive integer")
	if isinstance(peer, bool) or not isinstance(peer, int) or peer == 0:
		raise TypeError("message dialog id must be a non-zero integer")
	if text is not None and not isinstance(text, str):
		raise TypeError("text must be a string or None")
	if file_path is not None and (not isinstance(file_path, str) or not file_path):
		raise TypeError("file_path must be a non-empty local path or None")
	if text is None and file_path is None:
		raise ValueError("edit_message requires text or file_path")
	if type(with_spoiler) is not bool:
		raise TypeError("with_spoiler must be a boolean")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if account is None:
		account = data.get("account")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	formatted = {"message": text, "entities": []}
	if text is not None and parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(text, parse_mode)
	from desktop_effects import emit_effect
	emit_effect({"type": "edit_message", "account": account,
		"peer": peer, "message_id": message_id,
		"text": formatted["message"], "entities": formatted["entities"],
		"file_path": file_path, "with_spoiler": with_spoiler})
	return None


def _unsupported(name):
	def operation(*args, **kwargs):
		raise NotImplementedError(
			f"client_utils.{name} needs a Telegram object/API bridge that AyuGram Desktop has not implemented"
		)
	return operation


def __getattr__(name):
	if name.startswith("__"):
		raise AttributeError(name)
	if name in {"send_request",
		"get_messages_controller", "get_media_data_controller",
		"get_location_controller", "get_notifications_controller",
		"get_messages_storage", "get_file_loader", "get_secret_chat_helper",
		"get_download_controller", "get_notifications_settings", "get_media_controller"}:
		return _unsupported(name)
	raise AttributeError(f"module 'client_utils' has no attribute {name!r}")
