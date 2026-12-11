#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QFileInfo>

#include <utility>

namespace Ayu::Plugins {

Manager::Manager(QObject *parent) : QObject(parent) {
}

bool Manager::active() const {
	return _worker.active();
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
	return _worker.request({{"op", "register"}, {"path", filePath}}, std::move(callback));
}

bool Manager::enable(const QString &id, Callback callback) {
	return _worker.request({{"op", "enable"}, {"id", id}}, std::move(callback), 20000);
}

bool Manager::disable(const QString &id, Callback callback) {
	return _worker.request({{"op", "disable"}, {"id", id}}, std::move(callback));
}

bool Manager::list(Callback callback) {
	return _worker.request({{"op", "list"}}, std::move(callback));
}

bool Manager::restore(Callback callback) {
	return _worker.request({{"op", "restore"}}, std::move(callback), 30000);
}

bool Manager::settings(const QString &id, Callback callback) {
	return _worker.request({{"op", "settings"}, {"id", id}}, std::move(callback));
}

bool Manager::setSetting(const QString &id, const QString &key, QJsonValue value, Callback callback) {
	return _worker.request({{"op", "save_setting"}, {"id", id}, {"key", key},
		{"value", std::move(value)}}, std::move(callback));
}

bool Manager::invokeSettingAction(const QString &id, int rowIndex, Callback callback) {
	if (rowIndex < 0) return false;
	return _worker.request({{"op", "invoke_setting_action"}, {"id", id},
		{"row_index", rowIndex}}, std::move(callback), 5000);
}

bool Manager::sendMessage(int account, QJsonObject peerContext,
		const QString &text, Callback callback) {
	return _worker.request({{"op", "send_message"}, {"account", account},
		{"message", text}, {"peer_context", std::move(peerContext)}},
		std::move(callback), 1000);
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
		{"long_press", longPress}}, std::move(callback), 5000);
}

bool Manager::pluginHook(const QString &kind, const QString &eventName, int account,
		QJsonValue payload, QJsonValue error, Callback callback) {
	if (kind != QStringLiteral("pre_request")
		&& kind != QStringLiteral("post_request")
		&& kind != QStringLiteral("update")
		&& kind != QStringLiteral("updates")) {
		return false;
	}
	return _worker.request({{"op", "plugin_hook"}, {"kind", kind},
		{"event_name", eventName}, {"account", account},
		{"payload", std::move(payload)}, {"error", std::move(error)}},
		std::move(callback), 5000);
}

bool Manager::appEvent(const QString &event, Callback callback) {
	return _worker.request({{"op", "app_event"}, {"event", event}},
		std::move(callback), 5000);
}

void Manager::stop() {
	_worker.stop();
}

} // namespace Ayu::Plugins
