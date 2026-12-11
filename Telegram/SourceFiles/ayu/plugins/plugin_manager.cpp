#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QJsonArray>
#include <QtCore/QFileInfo>

#include <utility>

namespace Ayu::Plugins {

Manager::Manager(QObject *parent) : QObject(parent) {
}

bool Manager::active() const {
	return _worker.active();
}

bool Manager::mayHaveHook(const QString &kind, const QString &eventName) const {
	return !_knownUnobservedEvents.contains(kind + QLatin1Char('\n') + eventName);
}

void Manager::invalidateHookCache() {
	_knownUnobservedEvents.clear();
}

bool Manager::start(const QString &python, const QString &workerScript, const QString &registryPath) {
	if (!QFileInfo::exists(python) || !QFileInfo::exists(workerScript)) {
		return false;
	}
	return _worker.start(python, workerScript, registryPath);
}

bool Manager::inspect(const QString &filePath, Callback callback) {
	return _worker.request({{"op", "inspect"}, {"path", filePath}}, std::move(callback));
}

bool Manager::registerPlugin(const QString &filePath, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "register"}, {"path", filePath}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache();
			}
			callback(std::move(response));
		});
}

bool Manager::enable(const QString &id, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "enable"}, {"id", id}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache();
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		}, 240000);
}

bool Manager::disable(const QString &id, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "disable"}, {"id", id}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache();
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		});
}

bool Manager::list(Callback callback) {
	return _worker.request({{"op", "list"}}, std::move(callback));
}

bool Manager::restore(Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "restore"}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache();
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		}, 300000);
}

bool Manager::settings(const QString &id, Callback callback) {
	return _worker.request({{"op", "settings"}, {"id", id}}, std::move(callback));
}

bool Manager::setSetting(const QString &id, const QString &key, QJsonValue value, Callback callback) {
	return _worker.request({{"op", "save_setting"}, {"id", id}, {"key", key},
		{"value", std::move(value)}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			refreshIntentHandlerState();
			callback(std::move(response));
		});
}

bool Manager::hasIntentHandlers() const {
	return _hasIntentHandlers;
}

bool Manager::dispatchIntent(const QString &url, Callback callback) {
	if (!_hasIntentHandlers) return false;
	return _worker.request({{"op", "dispatch_intent"}, {"url", url}},
		std::move(callback), 5000);
}

void Manager::refreshIntentHandlerState() {
	if (!_worker.active()) {
		_hasIntentHandlers = false;
		return;
	}
	_worker.request({{"op", "has_intent_handlers"}}, [this](QJsonObject response) {
		_hasIntentHandlers = response.value(QStringLiteral("ok")).toBool()
			&& response.value(QStringLiteral("result")).toBool();
	});
}

bool Manager::invokeSettingAction(const QString &id, int rowIndex, Callback callback) {
	if (rowIndex < 0) return false;
	return _worker.request({{"op", "invoke_setting_action"}, {"id", id},
		{"row_index", rowIndex}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 5000);
}

bool Manager::invokeCustomSettingViewAction(const QString &id, int rowIndex,
		QList<int> viewPath, const QString &action, QJsonValue value,
		Callback callback) {
	if (rowIndex < 0 || viewPath.size() > 32) return false;
	auto path = QJsonArray();
	for (const auto index : viewPath) {
		if (index < 0) return false;
		path.push_back(index);
	}
	return _worker.request({{"op", "custom_setting_view_action"},
		{"id", id}, {"row_index", rowIndex}, {"view_path", path},
		{"action", action}, {"value", std::move(value)}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 5000);
}

bool Manager::sendMessage(int account, QJsonObject peerContext,
		const QString &text, Callback callback) {
	return _worker.request({{"op", "send_message"}, {"account", account},
		{"message", text}, {"peer_context", std::move(peerContext)}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 1000);
}

bool Manager::prepareMediaPaths(int account, const QStringList &paths,
		const QString &method, Callback callback) {
	auto jsonPaths = QJsonArray();
	for (const auto &path : paths) {
		jsonPaths.push_back(path);
	}
	return _worker.request({{"op", "prepare_media_paths"}, {"account", account},
		{"paths", jsonPaths}, {"method", method}}, std::move(callback), 15000);
}

bool Manager::openBrowserUrl(const QString &url, Callback callback) {
	return _worker.request({{"op", "open_browser_url"}, {"url", url}},
		std::move(callback), 15000);
}

bool Manager::menuItems(const QString &menuType, Callback callback,
		QJsonObject context) {
	auto request = QJsonObject{{"op", "menu_items"}};
	if (!menuType.isEmpty()) request.insert(QStringLiteral("menu_type"), menuType);
	if (!context.isEmpty()) request.insert(QStringLiteral("context"),
		QJsonObject(std::move(context)));
	return _worker.request(std::move(request), std::move(callback));
}

bool Manager::invokeMenuItem(const QString &pluginId, const QString &itemId,
		QJsonObject context, bool longPress, Callback callback) {
	return _worker.request({{"op", "invoke_menu_item"}, {"plugin_id", pluginId},
		{"item_id", itemId}, {"context", std::move(context)},
		{"long_press", longPress}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 5000);
}

bool Manager::openFile(const QString &path, const QString &place,
		QJsonObject context, Callback callback) {
	return _worker.request({{"op", "open_file"}, {"path", path},
		{"place", place}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

bool Manager::pluginHook(const QString &kind, const QString &eventName, int account,
		QJsonValue payload, QJsonValue error, Callback callback) {
	if (kind != QStringLiteral("pre_request")
		&& kind != QStringLiteral("post_request")
		&& kind != QStringLiteral("update")
		&& kind != QStringLiteral("updates")) {
		return false;
	}
	const auto cacheKey = kind + QLatin1Char('\n') + eventName;
	return _worker.request({{"op", "plugin_hook"}, {"kind", kind},
		{"event_name", eventName}, {"account", account},
		{"payload", std::move(payload)}, {"error", std::move(error)}},
		[this, cacheKey, callback = std::move(callback)](
				QJsonObject response) mutable {
		if (response.value(QStringLiteral("ok")).toBool()) {
			const auto plugins = response.value(QStringLiteral("result"))
				.toObject().value(QStringLiteral("plugins")).toArray();
			if (plugins.isEmpty()) {
				_knownUnobservedEvents.insert(cacheKey);
			} else {
				invalidateHookCache();
				_knownUnobservedEvents.remove(cacheKey);
			}
		} else {
			invalidateHookCache();
		}
		callback(std::move(response));
	}, 5000);
}

bool Manager::appEvent(const QString &event, Callback callback) {
	return _worker.request({{"op", "app_event"}, {"event", event}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 5000);
}

bool Manager::setSelectedAccount(int account, Callback callback) {
	return _worker.request({{"op", "set_selected_account"}, {"account", account}},
		std::move(callback), 5000);
}

bool Manager::notificationEvent(const QString &name, int account,
		QJsonArray args, bool global, Callback callback) {
	return _worker.request({{"op", "notification_event"}, {"name", name},
		{"account", account}, {"args", std::move(args)}, {"global", global}},
		std::move(callback), 5000);
}

bool Manager::connectionStateChanged(int account, int state, Callback callback) {
	return _worker.request({{"op", "connection_state_changed"},
		{"account", account}, {"state", state}},
		std::move(callback), 5000);
}

bool Manager::accountContextChanged(int account, QJsonObject context,
		Callback callback) {
	return _worker.request({{"op", "set_account_context"},
		{"account", account}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

void Manager::stop() {
	invalidateHookCache();
	_hasIntentHandlers = false;
	_worker.stop();
}

} // namespace Ayu::Plugins
