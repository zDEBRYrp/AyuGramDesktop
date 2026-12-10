#include "ayu/plugins/plugin_manager.h"
#include "ayu/plugins/plugin_service.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QJsonObject>
#include <QtCore/QTimer>

int main(int argc, char **argv) {
	QCoreApplication app(argc, argv);
	if (app.arguments().size() != 2) return 2;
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
