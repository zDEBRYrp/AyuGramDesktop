#include "ayu/plugins/plugin_dialog.h"

#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonObject>
#include <QtCore/QPointer>
#include <QtCore/QSettings>
#include <QtCore/QStandardPaths>
#include <QtWidgets/QDialog>
#include <QtWidgets/QFileDialog>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QLabel>
#include <QtWidgets/QListWidget>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QVBoxLayout>

namespace Ayu::Plugins {
namespace {

QString Python311() {
	const auto bundled = QCoreApplication::applicationDirPath()
		+ QStringLiteral("/modules/plugins/python/python.exe");
	if (QFileInfo::exists(bundled)) {
		return bundled;
	}
#ifdef Q_OS_WIN
	for (const auto &root : {QStringLiteral("HKEY_CURRENT_USER"), QStringLiteral("HKEY_LOCAL_MACHINE")}) {
		QSettings registry(root + QStringLiteral("\\Software\\Python\\PythonCore\\3.11\\InstallPath"),
			QSettings::NativeFormat);
		const auto executable = registry.value(QStringLiteral("ExecutablePath")).toString();
		if (QFileInfo::exists(executable)) {
			return executable;
		}
		const auto path = registry.value(QStringLiteral(".")).toString();
		const auto candidate = QDir(path).filePath(QStringLiteral("python.exe"));
		if (!path.isEmpty() && QFileInfo::exists(candidate)) {
			return candidate;
		}
	}
#else
	const auto python = QStandardPaths::findExecutable(QStringLiteral("python3.11"));
	if (!python.isEmpty()) {
		return python;
	}
#endif
	return {};
}

class Dialog final : public QDialog {
public:
	explicit Dialog(Manager *manager) : _manager(manager) {
		setAttribute(Qt::WA_DeleteOnClose);
		setWindowTitle(QStringLiteral("Плагины"));
		resize(560, 420);
		auto layout = new QVBoxLayout(this);
		layout->addWidget(new QLabel(QStringLiteral("Плагины exteraGram для AyuGram"), this));
		_list = new QListWidget(this);
		layout->addWidget(_list);
		auto buttons = new QHBoxLayout();
		auto add = new QPushButton(QStringLiteral("Добавить"), this);
		auto enable = new QPushButton(QStringLiteral("Включить"), this);
		auto disable = new QPushButton(QStringLiteral("Выключить"), this);
		buttons->addWidget(add);
		buttons->addWidget(enable);
		buttons->addWidget(disable);
		layout->addLayout(buttons);
		connect(add, &QPushButton::clicked, this, [this] { addPlugin(); });
		connect(enable, &QPushButton::clicked, this, [this] { setEnabled(true); });
		connect(disable, &QPushButton::clicked, this, [this] { setEnabled(false); });
	}

	void refresh() {
		auto guard = QPointer<Dialog>(this);
		if (!_manager->list([guard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			guard->_list->clear();
			const auto entries = response.value(QStringLiteral("result")).toObject();
			for (auto it = entries.begin(); it != entries.end(); ++it) {
				const auto entry = it.value().toObject();
				const auto metadata = entry.value(QStringLiteral("metadata")).toObject();
				const auto name = metadata.value(QStringLiteral("name")).toString(it.key());
				const auto enabled = entry.value(QStringLiteral("enabled")).toBool();
				auto item = new QListWidgetItem(name + (enabled
					? QStringLiteral(" — включён") : QStringLiteral(" — выключен")), guard->_list);
				item->setData(Qt::UserRole, it.key());
				item->setToolTip(entry.value(QStringLiteral("path")).toString());
			}
		})) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

private:
	bool check(const QJsonObject &response) {
		if (response.value(QStringLiteral("ok")).toBool()) return true;
		showError(response.value(QStringLiteral("error")).toString(QStringLiteral("Неизвестная ошибка")));
		return false;
	}

	void showError(const QString &error) {
		QMessageBox::warning(this, QStringLiteral("Плагины"), error);
	}

	void addPlugin() {
		const auto path = QFileDialog::getOpenFileName(this, QStringLiteral("Выберите плагин"), {},
			QStringLiteral("Плагины (*.plugin *.py)"));
		if (path.isEmpty()) return;
		auto guard = QPointer<Dialog>(this);
		if (!_manager->registerPlugin(path, [guard](QJsonObject response) {
			if (guard && guard->check(response)) guard->refresh();
		})) showError(QStringLiteral("Процесс плагинов не запущен."));
	}

	void setEnabled(bool enabled) {
		const auto item = _list->currentItem();
		if (!item) return;
		const auto id = item->data(Qt::UserRole).toString();
		auto guard = QPointer<Dialog>(this);
		auto callback = [guard](QJsonObject response) {
			if (guard && guard->check(response)) guard->refresh();
		};
		const auto accepted = enabled ? _manager->enable(id, callback) : _manager->disable(id, callback);
		if (!accepted) showError(QStringLiteral("Процесс плагинов не запущен."));
	}

	Manager *_manager = nullptr;
	QListWidget *_list = nullptr;
};

} // namespace

void ShowManager(const QString &workingDirectory) {
	static auto manager = QPointer<Manager>();
	if (!manager) manager = new Manager(QCoreApplication::instance());
	const auto alreadyActive = manager->active();
	if (!alreadyActive) {
		const auto python = Python311();
		const auto script = QCoreApplication::applicationDirPath()
			+ QStringLiteral("/modules/plugins/compat/worker.py");
		const auto registry = QDir(workingDirectory).filePath(QStringLiteral("tdata/ayu/plugins/registry.json"));
		if (python.isEmpty() || !manager->start(python, script, registry)) {
			QMessageBox::warning(nullptr, QStringLiteral("Плагины"),
				QStringLiteral("Не найден Python 3.11 или файлы системы плагинов."));
			return;
		}
	}
	auto dialog = new Dialog(manager);
	dialog->show();
	if (alreadyActive) {
		dialog->refresh();
	} else {
		auto guard = QPointer<Dialog>(dialog);
		if (!manager->restore([guard](QJsonObject response) {
			if (!guard) return;
			if (!response.value(QStringLiteral("ok")).toBool()) {
				QMessageBox::warning(guard, QStringLiteral("Плагины"),
					response.value(QStringLiteral("error")).toString());
			} else {
				const auto errors = response.value(QStringLiteral("result")).toObject();
				if (!errors.isEmpty()) {
					QStringList details;
					for (auto it = errors.begin(); it != errors.end(); ++it) {
						details.push_back(it.key() + QStringLiteral(": ") + it.value().toString());
					}
					QMessageBox::warning(guard, QStringLiteral("Не удалось загрузить плагины"),
						details.join('\n'));
				}
			}
			guard->refresh();
		})) {
			QMessageBox::warning(dialog, QStringLiteral("Плагины"), QStringLiteral("Не удалось запустить процесс плагинов."));
		}
	}
}

} // namespace Ayu::Plugins
