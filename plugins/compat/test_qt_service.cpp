#include "ayu/plugins/plugin_manager.h"
#include "ayu/plugins/plugin_service.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QJsonObject>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QTemporaryDir>
#include <QtCore/QTimer>

int main(int argc, char **argv) {
	QCoreApplication app(argc, argv);
	if (app.arguments().size() != 2) return 2;
	QTemporaryDir temporary;
	if (!temporary.isValid() || Ayu::Plugins::HasEnabledPlugins(temporary.path())) return 7;
	QDir().mkpath(temporary.path() + "/tdata/ayu/plugins");
	QFile registry(temporary.path() + "/tdata/ayu/plugins/registry.json");
	if (!registry.open(QIODevice::WriteOnly)) return 8;
	registry.write("broken json");
	registry.close();
	if (!Ayu::Plugins::HasEnabledPlugins(temporary.path())) return 9;
	if (!registry.open(QIODevice::WriteOnly | QIODevice::Truncate)) return 10;
	registry.write("{\"version\":1,\"plugins\":{\"a\":{\"enabled\":false}}}");
	registry.close();
	if (Ayu::Plugins::HasEnabledPlugins(temporary.path())) return 11;
	if (!Ayu::Plugins::HasEnabledPlugins(app.arguments()[1])) return 12;
	Ayu::Plugins::RestoreAtStartup(app.arguments()[1]);
	auto manager = Ayu::Plugins::Instance();
	if (!manager->active()) return 3;
	QTimer::singleShot(15000, &app, [&] { app.exit(4); });
	if (!manager->sendMessage(0, "hello", [&](QJsonObject response) {
		const auto result = response.value("result").toObject();
		app.exit(response.value("ok").toBool()
			&& result.value("message").toString() == "hello from plugin" ? 0 : 5);
	})) return 6;
	return app.exec();
}
