#pragma once

#include <QtCore/QString>
#include <QtCore/QJsonObject>

#include <functional>

class PeerData;
namespace Main {
class Session;
} // namespace Main

namespace Ui {
struct PreparedList;
}

namespace Ayu::Plugins {

class Manager;

enum class MediaHookDispatch {
	NotApplicable,
	Queued,
	Failed,
};
using PreparedMediaCallback = std::function<void(
	bool,
	::Ui::PreparedList&&)>;

// Returns an existing manager, creating one owned by the application if needed.
Manager *Instance();
// Build the account-scoped peer and cached contacts snapshot for send hooks.
QJsonObject BuildPeerContext(Main::Session &session, PeerData *peer);
// Build and publish cached account data for controllers outside chat hooks.
QJsonObject BuildAccountContext(Main::Session &session);
// Build context for plugin actions invoked from the active desktop window.
QJsonObject BuildActivePeerContext();
void UpdateAccountContext(Main::Session &session);
void ClearAccountContext(int account);
// Starts the process if needed. `started` tells the caller to request restore.
bool EnsureStarted(const QString &workingDirectory, bool *started = nullptr);
// Set the active Telegram account index exposed to compatibility plugins.
void SetSelectedAccount(int account);
// Broadcast the Telegram global active-account notification after a real switch.
void NotifySelectedAccountChanged(int account);
// Update the worker's account-bound connection state and notify observers.
void DispatchConnectionState(int account, int state);
// Restores existing enabled plugins at app startup without creating a registry.
void RestoreAtStartup(const QString &workingDirectory);
// Notify the worker that AyuGram has finished restoring plugins at startup.
void NotifyAppStart();
// True if a configured plugin should handle outgoing messages. Invalid
// registry data is treated as enabled to avoid silently bypassing plugins.
bool HasEnabledPlugins(const QString &workingDirectory);
MediaHookDispatch PrepareOutgoingMedia(
	const QString &workingDirectory,
	int account,
	::Ui::PreparedList &&list,
	int previewWidth,
	bool premium,
	PreparedMediaCallback callback);
[[nodiscard]] bool HooksActive();
[[nodiscard]] bool HookMayExist(const QString &kind,
	const QString &eventName);
// Deliver observational update hooks without blocking Telegram's update loop.
void DispatchHook(const QString &kind, int account, QString eventName,
	QJsonValue payload);
[[nodiscard]] bool HasIntentHandlers();
bool DispatchIntent(const QString &url, std::function<void(QJsonObject)> callback);

} // namespace Ayu::Plugins
