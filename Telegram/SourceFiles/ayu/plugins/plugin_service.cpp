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
#include <QtCore/QMap>
#include <QtCore/QSettings>
#include <QtCore/QStandardPaths>
#include <QtGui/QGuiApplication>

namespace Ayu::Plugins {
namespace {

QString RegistryPath(const QString &workingDirectory) {
	return QDir(workingDirectory).filePath(QStringLiteral("tdata/ayu/plugins/registry.json"));
}

bool &LifecycleStarted() {
	static auto started = false;
	return started;
}

bool &LifecycleActive() {
	static auto active = false;
	return active;
}

bool &LifecycleTracked() {
	static auto tracked = false;
	return tracked;
}

int &SelectedAccount() {
	static auto account = -1;
	return account;
}

int &LastNotifiedAccount() {
	static auto account = -1;
	return account;
}

QMap<int, int> &ConnectionStates() {
	static auto states = QMap<int, int>();
	return states;
}

void LogAppEventResult(const QString &event, const QJsonObject &response) {
	if (!response.value(QStringLiteral("ok")).toBool()) {
		qWarning() << "Plugin" << event << "event failed:"
			<< response.value(QStringLiteral("error")).toString();
		return;
	}
	const auto errors = response.value(QStringLiteral("result")).toObject();
	for (auto i = errors.begin(); i != errors.end(); ++i) {
		qWarning() << "Plugin" << i.key() << "failed during" << event
			<< ":" << i.value().toString();
	}
}

void DispatchAppEvent(const QString &event) {
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->appEvent(event, [event](QJsonObject response) {
		LogAppEventResult(event, response);
	})) {
		qWarning() << "Could not queue plugin" << event << "event";
	}
}

void TrackApplicationLifecycle() {
	if (LifecycleTracked()) return;
	const auto app = qobject_cast<QGuiApplication*>(QCoreApplication::instance());
	if (!app) {
		// Headless service tests have no foreground/background lifecycle.
		LifecycleActive() = true;
		return;
	}
	LifecycleActive() = (app->applicationState() == Qt::ApplicationActive);
	QObject::connect(app, &QGuiApplication::applicationStateChanged, app,
		[](Qt::ApplicationState state) {
			const auto active = (state == Qt::ApplicationActive);
			if (active == LifecycleActive()) return;
			LifecycleActive() = active;
			if (!LifecycleStarted()) return;
			DispatchAppEvent(active
				? QStringLiteral("resume")
				: QStringLiteral("pause"));
		});
	LifecycleTracked() = true;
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
	TrackApplicationLifecycle();
	const auto manager = Instance();
	if (manager->active()) return true;
	const auto python = Python311();
	const auto script = QCoreApplication::applicationDirPath()
		+ QStringLiteral("/modules/plugins/compat/worker.py");
	if (python.isEmpty() || !manager->start(python, script, RegistryPath(workingDirectory))) {
		return false;
	}
	if (started) *started = true;
	if (SelectedAccount() >= 0
		&& !manager->setSelectedAccount(SelectedAccount(), [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not set plugin account:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue selected plugin account";
	}
	for (auto i = ConnectionStates().cbegin(); i != ConnectionStates().cend(); ++i) {
		if (!manager->connectionStateChanged(i.key(), i.value(), [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not restore plugin connection state:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
			qWarning() << "Could not queue plugin connection state" << i.key();
		}
	}
	return true;
}

void SetSelectedAccount(int account) {
	if (account < 0) return;
	SelectedAccount() = account;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->setSelectedAccount(account, [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Could not update plugin account:"
				<< response.value(QStringLiteral("error")).toString();
		}
	})) {
		qWarning() << "Could not queue selected plugin account update";
	}
}

void NotifySelectedAccountChanged(int account) {
	if (account < 0 || account == LastNotifiedAccount()) return;
	const auto previous = LastNotifiedAccount();
	LastNotifiedAccount() = account;
	if (previous < 0) return;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->notificationEvent(QStringLiteral("activeAccountChanged"),
		account, {}, true, [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not dispatch active-account notification:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue active-account notification";
	}
}

void DispatchConnectionState(int account, int state) {
	if (account < 0 || state < 1 || state > 5) return;
	const auto i = ConnectionStates().constFind(account);
	if (i != ConnectionStates().cend() && i.value() == state) return;
	ConnectionStates().insert(account, state);
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->connectionStateChanged(account, state, [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Could not dispatch connection-state notification:"
				<< response.value(QStringLiteral("error")).toString();
		}
	})) {
		qWarning() << "Could not queue connection-state notification" << account;
	}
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
		NotifyAppStart();
	})) {
		qWarning() << "Could not queue plugin restore";
	}
}

void NotifyAppStart() {
	TrackApplicationLifecycle();
	LifecycleStarted() = true;
	DispatchAppEvent(QStringLiteral("start"));
	if (!LifecycleActive()) {
		DispatchAppEvent(QStringLiteral("pause"));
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
