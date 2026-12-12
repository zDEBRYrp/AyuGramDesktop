#pragma once

#include <QtCore/QString>

namespace Ayu::Plugins {

void ShowManager(const QString &workingDirectory);
[[nodiscard]] bool ShowPluginSettings(const QString &pluginId);

} // namespace Ayu::Plugins
