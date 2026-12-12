// This is the source code of AyuGram for Desktop.
//
// We do not and cannot prevent the use of our code,
// but be respectful and credit the original author.
//
// Copyright @Radolyn, 2026
#pragma once

#include "ayu/data/entities.h"

#include "rpl/event_stream.h"

#include <QtCore/QHash>
#include <QtNetwork/QNetworkReply>

#include <cstdint>

extern std::unordered_set<ID> default_developers;
extern std::unordered_set<ID> default_channels;

struct CustomBadge
{
	EmojiStatusId emojiStatusId;
	QString text;
};

struct PluginBadgeEntry
{
	CustomBadge badge;
	QString status;
	uint64_t generation = 0;
};

class RCManager final : public QObject
{
	Q_OBJECT
public:
	static RCManager &getInstance() {
		static RCManager instance;
		return instance;
	}

	RCManager(const RCManager &) = delete;
	RCManager &operator=(const RCManager &) = delete;
	RCManager(RCManager &&) = delete;
	RCManager &operator=(RCManager &&) = delete;

	void start();

	[[nodiscard]] const std::unordered_set<ID> &developers() const {
		if (!initialized) {
			return default_developers;
		}
		return _developers;
	}

	[[nodiscard]] const std::unordered_set<ID> &channels() const {
		if (!initialized) {
			return default_channels;
		}
		return _officialChannels;
	}

	[[nodiscard]] const std::unordered_set<ID> &supporters() const {
		return _supporters;
	}

	[[nodiscard]] const std::unordered_set<ID> &supporterChannels() const {
		return _supporterChannels;
	}

	[[nodiscard]] const std::unordered_map<ID, CustomBadge> &supporterCustomBadges() const {
		return _customBadges;
	}

	void setPluginBadge(
		const QString &pluginId,
		ID peerId,
		int64 emojiStatusId,
		const QString &text,
		const QString &status);
	void clearPluginBadge(const QString &pluginId, ID peerId);
	void clearPluginBadges(const QString &pluginId);
	[[nodiscard]] CustomBadge customBadge(ID peerId) const;
	[[nodiscard]] bool hasCustomBadge(ID peerId) const;
	[[nodiscard]] bool pluginDeveloper(ID peerId) const;
	[[nodiscard]] bool pluginSupporter(ID peerId) const;
	[[nodiscard]] rpl::producer<ID> pluginBadgeUpdates() const {
		return _pluginBadgeChanges.events();
	}

	[[nodiscard]] QString donateUsername() const {
		return _donateUsername;
	}

	[[nodiscard]] QString donateAmountUsd() const {
		return _donateAmountUsd;
	}

	[[nodiscard]] QString donateAmountTon() const {
		return _donateAmountTon;
	}

	[[nodiscard]] QString donateAmountRub() const {
		return _donateAmountRub;
	}

private:
	RCManager() = default;
	~RCManager();

	void makeRequest();
	void sendRequest();
	bool tryRetryWithExteraFallback();

	void gotResponse();
	void gotFailure(QNetworkReply::NetworkError e);
	void clearSentRequest();
	bool handleResponse(const QByteArray &response);
	bool applyResponse(const QByteArray &response);

	bool initialized = false;

	std::unordered_set<ID> _developers = {};
	std::unordered_set<ID> _officialChannels = {};
	std::unordered_set<ID> _supporters = {};
	std::unordered_set<ID> _supporterChannels = {};
	std::unordered_map<ID, CustomBadge> _customBadges = {};
	std::unordered_map<ID, QHash<QString, PluginBadgeEntry>> _pluginBadges = {};
	uint64_t _pluginBadgeGeneration = 0;
	rpl::event_stream<ID> _pluginBadgeChanges;

	QString _donateUsername = QString("@ayugramOwner");
	QString _donateAmountUsd = QString("5.00");
	QString _donateAmountTon = QString("3.50");
	QString _donateAmountRub = QString("386");

	QTimer* _timer = nullptr;

	std::unique_ptr<QNetworkAccessManager> _manager = nullptr;
	QNetworkReply *_reply = nullptr;
	bool _useExteraFallback = false;
	bool _retryAttempted = false;

};
