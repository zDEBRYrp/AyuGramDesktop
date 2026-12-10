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
				if (!manager.pluginHook("update", "TL_updateNewMessage", 0,
					QJsonObject{{"id", 1}}, QJsonValue(), [&](QJsonObject hook) {
					if (!hook.value("ok").toBool() || !hook.value("result").isObject()) {
						app.exit(8);
						return;
					}
					if (!manager.menuItems("main_menu", [&](QJsonObject menus) {
						if (!menus.value("ok").toBool() || !menus.value("result").isArray()) {
							app.exit(9);
							return;
						}
						if (!manager.disable("qt_test", [&](QJsonObject disabled) {
							app.exit(disabled.value("ok").toBool() ? 0 : 10);
						})) {
							app.exit(11);
						}
					})) {
						app.exit(12);
					}
				})) {
					app.exit(13);
				}
			})) {
				app.exit(14);
			}
		})) {
			app.exit(15);
		}
	});
	return registerOk ? app.exec() : 12;
}
