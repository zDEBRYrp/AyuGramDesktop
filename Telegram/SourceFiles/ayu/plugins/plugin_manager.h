#pragma once

#include "ayu/plugins/plugin_worker.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonValue>
#include <QtCore/QList>
#include <QtCore/QSet>
#include <QtCore/QStringList>

namespace Ayu::Plugins {

// Owns the worker and exposes the operations needed by the settings screen.
class Manager final : public QObject {
public:
	using Callback = Worker::Callback;
	explicit Manager(QObject *parent = nullptr);

	bool start(const QString &python, const QString &workerScript, const QString &registryPath);
	[[nodiscard]] bool active() const;
	[[nodiscard]] bool mayHaveHook(const QString &kind,
		const QString &eventName) const;
	bool inspect(const QString &filePath, Callback callback);
	bool registerPlugin(const QString &filePath, Callback callback);
	bool enable(const QString &id, Callback callback);
	bool disable(const QString &id, Callback callback);
	bool list(Callback callback);
	bool restore(Callback callback);
	bool settings(const QString &id, Callback callback);
	bool setSetting(const QString &id, const QString &key, QJsonValue value, Callback callback);
	bool invokeSettingAction(const QString &id, int rowIndex, Callback callback);
	bool invokeCustomSettingViewAction(const QString &id, int rowIndex,
		QList<int> viewPath, const QString &action, QJsonValue value,
		Callback callback);
	bool sendMessage(int account, QJsonObject peerContext,
		const QString &text, Callback callback);
	bool prepareMediaPaths(int account, const QStringList &paths,
		const QString &method, Callback callback);
	bool openBrowserUrl(const QString &url, Callback callback);
	bool menuItems(const QString &menuType, Callback callback,
		QJsonObject context = {});
	bool invokeMenuItem(const QString &pluginId, const QString &itemId,
		QJsonObject context, bool longPress, Callback callback);
	bool openFile(const QString &path, const QString &place,
		QJsonObject context, Callback callback);
	[[nodiscard]] bool hasIntentHandlers() const;
	bool dispatchIntent(const QString &url, Callback callback);
	bool pluginHook(const QString &kind, const QString &eventName, int account,
		QJsonValue payload, QJsonValue error, Callback callback);
	bool appEvent(const QString &event, Callback callback);
	bool setSelectedAccount(int account, Callback callback);
	bool notificationEvent(const QString &name, int account,
		QJsonArray args, bool global, Callback callback);
	bool connectionStateChanged(int account, int state, Callback callback);
	bool accountContextChanged(int account, QJsonObject context, Callback callback);
	void stop();

private:
	void invalidateHookCache();
	void refreshIntentHandlerState();

	Worker _worker;
	QSet<QString> _knownUnobservedEvents;
	bool _hasIntentHandlers = false;
};

} // namespace Ayu::Plugins
