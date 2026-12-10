#pragma once

#include <QtCore/QString>

namespace Ayu::Plugins {

class Manager;

// Returns an existing manager, creating one owned by the application if needed.
Manager *Instance();
// Starts the process if needed. `started` tells the caller to request restore.
bool EnsureStarted(const QString &workingDirectory, bool *started = nullptr);
// Restores existing enabled plugins at app startup without creating a registry.
void RestoreAtStartup(const QString &workingDirectory);

} // namespace Ayu::Plugins
