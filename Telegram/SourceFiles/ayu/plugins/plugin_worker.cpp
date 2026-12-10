#include "ayu/plugins/plugin_worker.h"

#include "api/api_common.h"
#include "apiwrap.h"
#include "core/application.h"
#include "data/data_peer_id.h"
#include "data/data_session.h"
#include "history/history.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonParseError>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>

#include <climits>
#include <cmath>
#include <optional>
#include <utility>

namespace Ayu::Plugins {
namespace {

constexpr auto kMaxResponseBytes = 8 * 1024 * 1024;
constexpr auto kMaxPendingRequests = 128;

QJsonObject Error(const QString &error) {
	return {{"ok", false}, {"error", error}};
}

std::optional<qint64> SafeJsonInteger(const QJsonValue &value) {
	if (!value.isDouble()) {
		return std::nullopt;
	}
	const auto number = value.toDouble();
	// JSON numbers are doubles. Restrict integers to the exact IEEE-754 range.
	constexpr auto kMaxExactJsonInteger = 9007199254740991.0;
	if (!std::isfinite(number) || std::floor(number) != number
		|| std::abs(number) > kMaxExactJsonInteger) {
		return std::nullopt;
	}
	return static_cast<qint64>(number);
}

void ApplySendTextEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto textValue = effect.value(QStringLiteral("text"));
	if (!peerValue || !*peerValue || !textValue.isString()
		|| textValue.toString().isEmpty() || !Core::App().domain().started()) {
		return;
	}

	auto session = static_cast<Main::Session*>(nullptr);
	const auto accountValue = effect.value(QStringLiteral("account"));
	if (accountValue.isNull() || accountValue.isUndefined()) {
		session = Core::App().domain().active().maybeSession();
	} else if (const auto index = SafeJsonInteger(accountValue);
			index && *index >= 0 && *index <= INT_MAX) {
		for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
			if (accountIndex == *index && account) {
				session = account->maybeSession();
				break;
			}
		}
	} else {
		return;
	}
	if (!session) {
		return;
	}

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) {
			return;
		}
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		// Android dialog IDs encode both group kinds as a negative raw ID. If
		// this account has both kinds loaded with the same ID, never guess.
		if (bool(chat) == bool(channel)) {
			return;
		}
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}

	const auto history = session->data().history(peer);
	const auto thread = not_null<Data::Thread*>(
		static_cast<Data::Thread*>(history.operator->()));
	auto message = Api::MessageToSend(Api::SendAction(thread));
	message.textWithTags = { textValue.toString(), TextWithTags::Tags() };
	session->api().sendMessage(std::move(message));
}

} // namespace

Worker::Worker(QObject *parent) : QObject(parent) {
	_process.setProcessChannelMode(QProcess::SeparateChannels);
	QObject::connect(&_process, &QProcess::readyReadStandardOutput, this, [this] {
		readOutput();
	});
	// Consume stderr so logging from a plugin cannot fill the pipe and stall it.
	QObject::connect(&_process, &QProcess::readyReadStandardError, this, [this] {
		_process.readAllStandardError();
	});
	QObject::connect(&_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError) {
		abort(_process.errorString());
	});
	QObject::connect(&_process, qOverload<int, QProcess::ExitStatus>(&QProcess::finished),
		this, [this](int, QProcess::ExitStatus) {
			failAll(QStringLiteral("Plugin worker exited"));
		});
}

Worker::~Worker() {
	QObject::disconnect(&_process, nullptr, this, nullptr);
	stop();
}

bool Worker::start(const QString &python, const QString &script, const QString &registry) {
	if (_process.state() != QProcess::NotRunning || python.isEmpty() || script.isEmpty() || registry.isEmpty()) {
		return false;
	}
	_buffer.clear();
	_process.setProgram(python);
	_process.setArguments({QStringLiteral("-u"), script, QStringLiteral("--registry"), registry});
	_process.start();
	return true;
}

bool Worker::running() const {
	return _process.state() == QProcess::Running;
}

bool Worker::active() const {
	return _process.state() != QProcess::NotRunning;
}

bool Worker::request(QJsonObject message, Callback callback, int timeoutMs) {
	if (_process.state() == QProcess::NotRunning || !callback || timeoutMs <= 0
		|| _pending.size() >= kMaxPendingRequests || _nextRequest == INT_MAX) {
		return false;
	}
	const auto id = ++_nextRequest;
	message.insert(QStringLiteral("request_id"), id);
	auto bytes = QJsonDocument(message).toJson(QJsonDocument::Compact);
	bytes.append('\n');
	_pending.emplace(id, std::move(callback));
	if (_process.write(bytes) != bytes.size()) {
		abort(QStringLiteral("Could not write to plugin worker"));
		// abort() delivered the callback; a true return means it was consumed.
		return true;
	}
	QTimer::singleShot(timeoutMs, this, [this, id] {
		if (_pending.find(id) != _pending.end()) {
			abort(QStringLiteral("Plugin worker timed out"));
		}
	});
	return true;
}

void Worker::readOutput() {
	_buffer += _process.readAllStandardOutput();
	while (true) {
		const auto end = _buffer.indexOf('\n');
		if (end < 0) {
			if (_buffer.size() > kMaxResponseBytes) {
				abort(QStringLiteral("Plugin worker response too large"));
			}
			return;
		}
		if (end > kMaxResponseBytes) {
			abort(QStringLiteral("Plugin worker response too large"));
			return;
		}
		const auto line = _buffer.left(end);
		_buffer.remove(0, end + 1);
		auto error = QJsonParseError();
		const auto parsed = QJsonDocument::fromJson(line, &error);
		if (error.error != QJsonParseError::NoError || !parsed.isObject()) {
			abort(QStringLiteral("Invalid response from plugin worker"));
			return;
		}
		const auto response = parsed.object();
		const auto id = response.value(QStringLiteral("request_id")).toInt(-1);
		const auto found = _pending.find(id);
		if (found == _pending.end()) {
			abort(QStringLiteral("Unexpected plugin worker response"));
			return;
		}
		auto callback = std::move(found->second);
		_pending.erase(found);
		const auto effects = response.value(QStringLiteral("effects")).toArray();
		for (const auto &effectValue : effects) {
			const auto effect = effectValue.toObject();
			const auto type = effect.value(QStringLiteral("type")).toString();
			if (type == QStringLiteral("clipboard")
				&& effect.value(QStringLiteral("text")).isString()) {
				if (const auto clipboard = QGuiApplication::clipboard()) {
					clipboard->setText(effect.value(QStringLiteral("text")).toString());
				}
			} else if (type == QStringLiteral("send_text")) {
				ApplySendTextEffect(effect);
			}
		}
		const auto guard = QPointer<Worker>(this);
		callback(response);
		if (!guard) {
			return;
		}
	}
}

void Worker::failAll(const QString &error) {
	auto pending = std::move(_pending);
	_pending.clear();
	for (auto &[id, callback] : pending) {
		callback(Error(error));
	}
}

void Worker::abort(const QString &error) {
	if (_process.state() != QProcess::NotRunning) {
		_process.kill();
	}
	_buffer.clear();
	failAll(error);
}

void Worker::stop() {
	if (_process.state() == QProcess::NotRunning) {
		failAll(QStringLiteral("Plugin worker stopped"));
		return;
	}
	if (_process.state() == QProcess::Starting && !_process.waitForStarted(1000)) {
		abort(QStringLiteral("Plugin worker did not start before shutdown"));
		return;
	}
	auto bytes = QJsonDocument(QJsonObject{{QStringLiteral("op"), QStringLiteral("shutdown")}})
		.toJson(QJsonDocument::Compact);
	bytes.append('\n');
	if (_process.write(bytes) != bytes.size()) {
		abort(QStringLiteral("Could not request plugin shutdown"));
		return;
	}
	_process.closeWriteChannel();
	if (!_process.waitForFinished(3000)) {
		_process.kill();
		_process.waitForFinished(1000);
	}
	_buffer.clear();
	failAll(QStringLiteral("Plugin worker stopped"));
}

} // namespace Ayu::Plugins
