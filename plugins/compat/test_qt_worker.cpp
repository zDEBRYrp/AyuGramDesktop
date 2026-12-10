#include "ayu/plugins/plugin_worker.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QJsonObject>
#include <QtCore/QTimer>
#include <cstdio>

int main(int argc, char **argv) {
	QCoreApplication app(argc, argv);
	std::fprintf(stderr, "app created\n");
	const auto args = app.arguments();
	if (args.size() != 5 && args.size() != 6) {
		return 2;
	}
	Ayu::Plugins::Worker worker;
	std::fprintf(stderr, "worker created\n");
	if (!worker.start(args[1], args[2], args[3])) {
		return 3;
	}
	std::fprintf(stderr, "worker starting\n");
	QTimer::singleShot(15000, &app, [&] { app.exit(4); });
	if (args.size() == 6 && args[5] == "timeout") {
		const auto accepted = worker.request({
			{"op", "load"}, {"path", args[4]},
		}, [&](QJsonObject response) {
			const auto timedOut = !response.value("ok").toBool()
				&& response.value("error").toString().contains("timed out");
			app.exit(timedOut ? 0 : 9);
		}, 300);
		return accepted ? app.exec() : 10;
	}
	const auto accepted = worker.request({
		{"op", "inspect"}, {"path", args[4]},
	}, [&](QJsonObject response) {
		std::fprintf(stderr, "inspect response\n");
		const auto result = response.value("result").toObject();
		const auto metadata = result.value("metadata").toObject();
		if (!response.value("ok").toBool() || metadata.value("id").toString() != "qt_test") {
			app.exit(5);
			return;
		}
		if (!worker.request({{"op", "shutdown"}}, [&](QJsonObject done) {
			std::fprintf(stderr, "shutdown response\n");
			app.exit(done.value("ok").toBool() ? 0 : 6);
		})) {
			app.exit(7);
		}
	});
	if (!accepted) {
		return 8;
	}
	std::fprintf(stderr, "request accepted\n");
	return app.exec();
}
