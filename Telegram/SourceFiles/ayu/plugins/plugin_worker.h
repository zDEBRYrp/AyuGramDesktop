#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QHash>
#include <QtCore/QJsonObject>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QProcess>
#include <QtCore/QString>
#include <QtCore/QTimer>

#include <functional>
#include <map>

namespace Ayu::Plugins {

// Asynchronous transport; callers decide when plugins are enabled and started.
class Worker final : public QObject {
public:
	using Callback = std::function<void(QJsonObject)>;

	explicit Worker(QObject *parent = nullptr);
	~Worker() override;

	bool start(const QString &python, const QString &script, const QString &registry);
	bool request(QJsonObject message, Callback callback, int timeoutMs = 10000);
	bool scheduleUiCallback(const QString &callbackId, int delayMs);
	void cancelUiCallback(const QString &callbackId);
	void stop();
	[[nodiscard]] bool running() const;
	[[nodiscard]] bool active() const;

private:
	void readOutput();
	void failAll(const QString &error);
	void abort(const QString &error);

	QProcess _process;
	QByteArray _buffer;
	QHash<QString, QPointer<QTimer>> _uiCallbacks;
	std::map<int, Callback> _pending;
	int _nextRequest = 0;
};

} // namespace Ayu::Plugins
