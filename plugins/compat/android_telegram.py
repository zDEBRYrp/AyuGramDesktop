"""Small, data-only Android Telegram API adapters backed by hook context."""

from __future__ import annotations

from types import SimpleNamespace

from client_utils import get_peer_context, get_selected_account


class ChatObject:
	@staticmethod
	def isChannel(chat):
		return bool(getattr(chat, "is_channel", False))


class DialogObject:
	@staticmethod
	def isEncryptedDialog(dialog_id):
		return isinstance(dialog_id, int) and dialog_id > 0xFFFFFFFF

	@staticmethod
	def getEncryptedChatId(dialog_id):
		return (dialog_id >> 32) & 0xFFFFFFFF


class UserConfig:
	@staticmethod
	def getInstance(account):
		if account != get_selected_account():
			raise ValueError("UserConfig account does not match the current plugin callback")
		return SimpleNamespace(getClientUserId=lambda: get_peer_context().get("self_user_id", 0))


class InputChannel:
	def __init__(self, channel_id, access_hash):
		self.channel_id = channel_id
		self.access_hash = int(access_hash)


class MessagesController:
	def getChat(self, chat_id):
		chat = get_peer_context().get("chat")
		if not isinstance(chat, dict) or chat.get("id") != chat_id:
			return None
		return SimpleNamespace(**chat)

	def getUser(self, user_id):
		user = get_peer_context().get("user")
		if not isinstance(user, dict) or user.get("id") != user_id:
			return None
		return SimpleNamespace(**user)

	def getEncryptedChat(self, chat_id):
		encrypted = get_peer_context().get("encrypted_chat")
		if not isinstance(encrypted, dict) or encrypted.get("id") != chat_id:
			return None
		return SimpleNamespace(**encrypted)

	def getInputChannel(self, channel_id):
		chat = self.getChat(channel_id)
		if chat is None or not getattr(chat, "is_channel", False):
			return None
		return InputChannel(channel_id, getattr(chat, "access_hash", 0))


class TLRequest:
	method = ""

	def __init__(self):
		self.channel = None
		self.chat_id = 0


class _GetFullChannel(TLRequest):
	method = "channels.getFullChannel"


class _GetFullChat(TLRequest):
	method = "messages.getFullChat"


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


class _MutableVector(list):
	def add(self, value):
		self.append(value)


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
	tgnet = package("org.telegram.tgnet")
	org.telegram = telegram
	telegram.messenger = messenger
	telegram.tgnet = tgnet
	messenger.ChatObject = ChatObject
	messenger.DialogObject = DialogObject
	messenger.UserConfig = UserConfig
	tgnet.TLRPC = SimpleNamespace(
		TL_channels_getFullChannel=_GetFullChannel,
		TL_messages_getFullChat=_GetFullChat,
		TL_messages_getMessages=_GetMessages,
		TL_messages_readMessageContents=_ReadMessageContents,
	)
	java = package("java")
	java_lang = package("java.lang")
	java.lang = java_lang
	java_lang.Integer = int
	java_util = package("java.util")
	java.util = java_util
	java_util.ArrayList = _MutableVector
	return ("org", "org.telegram", "org.telegram.messenger", "org.telegram.tgnet",
		"java", "java.lang", "java.util")
