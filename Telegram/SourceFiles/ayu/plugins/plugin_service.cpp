#include "ayu/plugins/plugin_service.h"

#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDebug>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
#include <QtCore/QFile>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QPointer>
#include <QtCore/QSettings>
#include <QtCore/QStandardPaths>

namespace Ayu::Plugins {
namespace {

QString RegistryPath(const QString &workingDirectory) {
	return QDir(workingDirectory).filePath(QStringLiteral("tdata/ayu/plugins/registry.json"));
}

QString Python311() {
	const auto bundled = QCoreApplication::applicationDirPath()
		+ QStringLiteral("/modules/plugins/python/python.exe");
	if (QFileInfo::exists(bundled)) return bundled;
#ifdef Q_OS_WIN
	for (const auto &root : {QStringLiteral("HKEY_CURRENT_USER"), QStringLiteral("HKEY_LOCAL_MACHINE")}) {
		QSettings registry(root + QStringLiteral("\\Software\\Python\\PythonCore\\3.11\\InstallPath"),
			QSettings::NativeFormat);
		const auto executable = registry.value(QStringLiteral("ExecutablePath")).toString();
		if (QFileInfo::exists(executable)) return executable;
		const auto path = registry.value(QStringLiteral(".")).toString();
		const auto candidate = QDir(path).filePath(QStringLiteral("python.exe"));
		if (!path.isEmpty() && QFileInfo::exists(candidate)) return candidate;
	}
#else
	const auto python = QStandardPaths::findExecutable(QStringLiteral("python3.11"));
	if (!python.isEmpty()) return python;
#endif
	return {};
}

} // namespace

Manager *Instance() {
	static auto manager = QPointer<Manager>();
	if (!manager) manager = new Manager(QCoreApplication::instance());
	return manager;
}

bool EnsureStarted(const QString &workingDirectory, bool *started) {
	if (started) *started = false;
	const auto manager = Instance();
	if (manager->active()) return true;
	const auto python = Python311();
	const auto script = QCoreApplication::applicationDirPath()
		+ QStringLiteral("/modules/plugins/compat/worker.py");
	if (python.isEmpty() || !manager->start(python, script, RegistryPath(workingDirectory))) {
		return false;
	}
	if (started) *started = true;
	return true;
}

void RestoreAtStartup(const QString &workingDirectory) {
	if (!QFileInfo::exists(RegistryPath(workingDirectory))) return;
	bool started = false;
	if (!EnsureStarted(workingDirectory, &started)) {
		qWarning() << "Could not start plugin service";
		return;
	}
	if (started && !Instance()->restore([](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin restore failed:" << response.value(QStringLiteral("error")).toString();
		} else if (!response.value(QStringLiteral("result")).toObject().isEmpty()) {
			qWarning() << "Some plugins failed to restore:" << response.value(QStringLiteral("result")).toObject();
		}
		if (!Instance()->appEvent(QStringLiteral("start"), [](QJsonObject eventResponse) {
			if (!eventResponse.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Plugin START event failed:" << eventResponse.value(QStringLiteral("error")).toString();
			} else if (!eventResponse.value(QStringLiteral("result")).toObject().isEmpty()) {
				qWarning() << "Some plugins failed during START:" << eventResponse.value(QStringLiteral("result")).toObject();
			}
		})) {
			qWarning() << "Could not queue plugin START event";
		}
	})) {
		qWarning() << "Could not queue plugin restore";
	}
}

bool HasEnabledPlugins(const QString &workingDirectory) {
	auto file = QFile(RegistryPath(workingDirectory));
	if (!file.exists()) return false;
	if (!file.open(QIODevice::ReadOnly)) return true;
	QJsonParseError error;
	const auto doc = QJsonDocument::fromJson(file.readAll(), &error);
	if (error.error != QJsonParseError::NoError || !doc.isObject()) return true;
	const auto root = doc.object();
	if (root.value(QStringLiteral("version")).toInt(-1) != 1
		|| !root.value(QStringLiteral("plugins")).isObject()) return true;
	const auto entries = root.value(QStringLiteral("plugins")).toObject();
	for (auto it = entries.begin(); it != entries.end(); ++it) {
		if (!it.value().isObject()) return true;
		const auto enabled = it.value().toObject().value(QStringLiteral("enabled"));
		if (!enabled.isBool() || enabled.toBool()) return true;
	}
	return false;
}

bool HooksActive() {
	return Instance()->active();
}

bool HookMayExist(const QString &kind, const QString &eventName) {
	return Instance()->mayHaveHook(kind, eventName);
}

void DispatchHook(
		const QString &kind,
		int account,
		QString eventName,
		QJsonValue payload) {
	const auto manager = Instance();
	if (!manager->active()) return;
	const auto loggedKind = kind;
	const auto loggedEventName = eventName;
	manager->pluginHook(kind, eventName, account, std::move(payload),
		QJsonValue(), [loggedKind, loggedEventName](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin" << loggedKind << "hook" << loggedEventName
				<< "failed:" << response.value(QStringLiteral("error")).toString();
		}
	});
}

bool HasIntentHandlers() {
	return Instance()->hasIntentHandlers();
}

bool DispatchIntent(
		const QString &url,
		std::function<void(QJsonObject)> callback) {
	return Instance()->dispatchIntent(url, std::move(callback));
}

} // namespace Ayu::Plugins
