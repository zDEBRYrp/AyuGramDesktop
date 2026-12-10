#include "ayu/plugins/plugin_service.h"

#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDebug>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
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
	})) {
		qWarning() << "Could not queue plugin restore";
	}
}

} // namespace Ayu::Plugins
