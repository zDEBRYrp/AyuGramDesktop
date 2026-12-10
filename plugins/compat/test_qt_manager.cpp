#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QJsonObject>
#include <QtCore/QTimer>

int main(int argc, char **argv) {
	QCoreApplication app(argc, argv);
	const auto args = app.arguments();
	if (args.size() != 5) {
		return 2;
	}
	Ayu::Plugins::Manager manager;
	if (!manager.start(args[1], args[2], args[3])) {
		return 3;
	}
	QTimer::singleShot(15000, &app, [&] { app.exit(4); });
	const auto registerOk = manager.registerPlugin(args[4], [&](QJsonObject registered) {
		if (!registered.value("ok").toBool()) {
			app.exit(5);
			return;
		}
		if (!manager.enable("qt_test", [&](QJsonObject enabled) {
			if (!enabled.value("ok").toBool()) {
				app.exit(6);
				return;
			}
			if (!manager.sendMessage(0, "hello", [&](QJsonObject message) {
				const auto result = message.value("result").toObject();
				if (!message.value("ok").toBool() || result.value("message").toString() != "hello from plugin") {
					app.exit(7);
					return;
				}
				if (!manager.disable("qt_test", [&](QJsonObject disabled) {
					app.exit(disabled.value("ok").toBool() ? 0 : 8);
				})) {
					app.exit(9);
				}
			})) {
				app.exit(10);
			}
		})) {
			app.exit(11);
		}
	});
	return registerOk ? app.exec() : 12;
}
