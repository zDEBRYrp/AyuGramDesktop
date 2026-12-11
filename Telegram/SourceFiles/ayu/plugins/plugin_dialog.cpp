#include "ayu/plugins/plugin_dialog.h"

#include "ayu/plugins/plugin_manager.h"
#include "ayu/plugins/plugin_service.h"

#include <QtCore/QJsonObject>
#include <QtCore/QJsonArray>
#include <QtCore/QRegularExpression>
#include <QtCore/QPointer>
#include <QtCore/QSignalBlocker>
#include <QtGui/QRegularExpressionValidator>
#include <QtWidgets/QDialog>
#include <QtWidgets/QCheckBox>
#include <QtWidgets/QComboBox>
#include <QtWidgets/QFileDialog>
#include <QtWidgets/QFrame>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QLabel>
#include <QtWidgets/QListWidget>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QPlainTextEdit>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QVBoxLayout>

#include <memory>

namespace Ayu::Plugins {
namespace {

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
		auto settings = new QPushButton(QStringLiteral("Настройки"), this);
		auto actions = new QPushButton(QStringLiteral("Действия"), this);
		buttons->addWidget(add);
		buttons->addWidget(enable);
		buttons->addWidget(disable);
		buttons->addWidget(settings);
		buttons->addWidget(actions);
		layout->addLayout(buttons);
		connect(add, &QPushButton::clicked, this, [this] { addPlugin(); });
		connect(enable, &QPushButton::clicked, this, [this] { setEnabled(true); });
		connect(disable, &QPushButton::clicked, this, [this] { setEnabled(false); });
		connect(settings, &QPushButton::clicked, this, [this] { showSettings(); });
		connect(actions, &QPushButton::clicked, this, [this] { showActions(); });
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
			QStringLiteral("Плагины exteraGram (*.plugin *.py *.elyx *.eaf)"));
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

	void showSettings() {
		const auto item = _list->currentItem();
		if (!item) return;
		const auto id = item->data(Qt::UserRole).toString();
		auto guard = QPointer<Dialog>(this);
		if (!_manager->settings(id, [guard, id](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			auto window = new QDialog(guard);
			window->setAttribute(Qt::WA_DeleteOnClose);
			window->setWindowTitle(QStringLiteral("Настройки плагина"));
			window->resize(480, 520);
			auto outer = new QVBoxLayout(window);
			auto scroll = new QScrollArea(window);
			scroll->setWidgetResizable(true);
			auto content = new QWidget(scroll);
			auto layout = new QVBoxLayout(content);
			const auto rows = response.value(QStringLiteral("result")).toArray();
			for (auto i = 0; i != rows.size(); ++i) {
				const auto value = rows.at(i);
				const auto row = value.toObject();
				const auto type = row.value(QStringLiteral("type")).toString();
				const auto title = row.value(QStringLiteral("text")).toString(
					row.value(QStringLiteral("hint")).toString());
				const auto subtext = row.value(QStringLiteral("subtext")).toString();
				if (type == QStringLiteral("header")) {
					auto label = new QLabel(title, content);
					auto font = label->font();
					font.setBold(true);
					label->setFont(font);
					layout->addWidget(label);
				} else if (type == QStringLiteral("divider")) {
					auto line = new QFrame(content); line->setFrameShape(QFrame::HLine); layout->addWidget(line);
				} else if (type == QStringLiteral("switch")) {
					auto control = new QCheckBox(title, content);
					control->setChecked(row.value(QStringLiteral("value")).toBool(
						row.value(QStringLiteral("default")).toBool()));
					layout->addWidget(control);
					const auto key = row.value(QStringLiteral("key")).toString();
					connect(control, &QCheckBox::toggled, window, [guard, id, key](bool enabled) {
						if (!guard) return;
						auto *manager = Instance();
						manager->setSetting(id, key, enabled, [guard](QJsonObject result) {
							if (guard) guard->check(result);
						});
					});
				} else if (type == QStringLiteral("input") || type == QStringLiteral("edit_text")) {
					layout->addWidget(new QLabel(title + (subtext.isEmpty() ? QString() : "\n" + subtext), content));
					const auto key = row.value(QStringLiteral("key")).toString();
					auto initial = row.value(QStringLiteral("value")).toString(
						row.value(QStringLiteral("default")).toString());
					const auto mask = row.value(QStringLiteral("mask")).toString();
					const auto expression = QRegularExpression(mask);
					if (type == QStringLiteral("edit_text") && !mask.isEmpty()
						&& !expression.isValid()) {
						layout->addWidget(new QLabel(
							QStringLiteral("Некорректная маска поля: ") + expression.errorString(),
							content));
						continue;
					}
					if (type == QStringLiteral("edit_text")
						&& row.value(QStringLiteral("multiline")).toBool()) {
						auto control = new QPlainTextEdit(content);
						control->setPlaceholderText(row.value(QStringLiteral("hint")).toString());
						const auto maxLength = row.value(QStringLiteral("max_length")).toInt(256);
						if (maxLength >= 0) {
							const auto codepoints = initial.toUcs4();
							if (codepoints.size() > maxLength) {
								initial = QString::fromUcs4(codepoints.constData(), maxLength);
							}
						}
						const auto validator = mask.isEmpty()
							? nullptr
							: new QRegularExpressionValidator(expression, control);
						const auto accepted = std::make_shared<QString>(initial);
						control->setPlainText(initial);
						connect(control, &QPlainTextEdit::textChanged, control,
							[control, maxLength, validator, accepted] {
								const auto original = control->toPlainText();
								auto candidate = original;
								if (maxLength >= 0) {
									const auto codepoints = candidate.toUcs4();
									if (codepoints.size() > maxLength) {
										candidate = QString::fromUcs4(
											codepoints.constData(), maxLength);
									}
								}
								if (validator) {
									auto checked = candidate;
									auto position = int(checked.size());
									if (validator->validate(checked, position) == QValidator::Invalid) {
										candidate = *accepted;
									}
								}
								if (candidate != original) {
									const auto blocker = QSignalBlocker(control);
									control->setPlainText(candidate);
								}
								*accepted = candidate;
							});
						layout->addWidget(control);
						auto save = new QPushButton(QStringLiteral("Сохранить"), content);
						layout->addWidget(save);
						connect(save, &QPushButton::clicked, window, [guard, id, key, control] {
							if (!guard) return;
							Instance()->setSetting(id, key, control->toPlainText(), [guard](QJsonObject result) {
								if (guard) guard->check(result);
							});
						});
					} else {
						auto control = new QLineEdit(content);
						control->setMaxLength(row.value(QStringLiteral("max_length")).toInt(4096));
						control->setPlaceholderText(row.value(QStringLiteral("hint")).toString());
						if (type == QStringLiteral("edit_text") && !mask.isEmpty()) {
							control->setValidator(new QRegularExpressionValidator(expression, control));
						}
						control->setText(initial);
						layout->addWidget(control);
						connect(control, &QLineEdit::editingFinished, window, [guard, id, key, control] {
							if (!guard) return;
							Instance()->setSetting(id, key, control->text(), [guard](QJsonObject result) {
								if (guard) guard->check(result);
							});
						});
					}
				} else if (type == QStringLiteral("selector")) {
					layout->addWidget(new QLabel(title, content));
					auto control = new QComboBox(content);
					for (const auto &option : row.value(QStringLiteral("items")).toArray()) {
						control->addItem(option.toString());
					}
					control->setCurrentIndex(row.value(QStringLiteral("value")).toInt(
						row.value(QStringLiteral("default")).toInt()));
					layout->addWidget(control);
					const auto key = row.value(QStringLiteral("key")).toString();
					connect(control, qOverload<int>(&QComboBox::currentIndexChanged), window, [guard, id, key](int index) {
						if (!guard || index < 0) return;
						Instance()->setSetting(id, key, index, [guard](QJsonObject result) {
							if (guard) guard->check(result);
						});
					});
				} else if (type == QStringLiteral("text")) {
					if (row.value(QStringLiteral("has_on_click")).toBool()) {
						auto button = new QPushButton(title, content);
						layout->addWidget(button);
						if (!subtext.isEmpty()) layout->addWidget(new QLabel(subtext, content));
						connect(button, &QPushButton::clicked, window, [guard, id, i] {
							if (!guard) return;
							Instance()->invokeSettingAction(id, int(i), [guard](QJsonObject result) {
								if (guard) guard->check(result);
							});
						});
					} else {
						layout->addWidget(new QLabel(title + (subtext.isEmpty() ? QString() : "\n" + subtext), content));
					}
				} else {
					layout->addWidget(new QLabel(QStringLiteral("Неподдерживаемый тип настройки: ") + type, content));
				}
			}
			layout->addStretch(1);
			scroll->setWidget(content);
			outer->addWidget(scroll);
			window->show();
		})) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	void showActions() {
		auto guard = QPointer<Dialog>(this);
		if (!_manager->menuItems({}, [guard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			auto window = new QDialog(guard);
			window->setAttribute(Qt::WA_DeleteOnClose);
			window->setWindowTitle(QStringLiteral("Действия плагинов"));
			window->resize(480, 360);
			auto layout = new QVBoxLayout(window);
			layout->addWidget(new QLabel(QStringLiteral("Действия главного меню и панели плагинов"), window));
			auto list = new QListWidget(window);
			layout->addWidget(list);
			auto run = new QPushButton(QStringLiteral("Выполнить"), window);
			layout->addWidget(run);
			for (const auto &value : response.value(QStringLiteral("result")).toArray()) {
				const auto itemData = value.toObject();
				const auto type = itemData.value(QStringLiteral("menu_type")).toString();
				if (type != QStringLiteral("main_menu")
					&& type != QStringLiteral("drawer_menu")) continue;
				auto item = new QListWidgetItem(
					itemData.value(QStringLiteral("text")).toString()
						+ QStringLiteral(" — ")
						+ itemData.value(QStringLiteral("plugin_id")).toString(), list);
				item->setData(Qt::UserRole, itemData.value(QStringLiteral("plugin_id")).toString());
				item->setData(Qt::UserRole + 1, itemData.value(QStringLiteral("item_id")).toString());
			}
			if (!list->count()) {
				list->addItem(QStringLiteral("Нет действий главного меню или панели плагинов"));
				run->setEnabled(false);
			}
			connect(run, &QPushButton::clicked, window, [guard, window, list] {
				const auto item = list->currentItem();
				if (!guard || !item || !item->data(Qt::UserRole).isValid()) return;
				auto actionGuard = QPointer<QDialog>(window);
				if (!guard->_manager->invokeMenuItem(
					item->data(Qt::UserRole).toString(),
					item->data(Qt::UserRole + 1).toString(),
					QJsonObject(), false, [actionGuard](QJsonObject result) {
						if (!actionGuard) return;
						if (!result.value(QStringLiteral("ok")).toBool()) {
							QMessageBox::warning(actionGuard, QStringLiteral("Действие плагина"),
								result.value(QStringLiteral("error")).toString());
						} else if (!result.value(QStringLiteral("result")).toObject()
							.value(QStringLiteral("invoked")).toBool()) {
							QMessageBox::information(actionGuard, QStringLiteral("Действие плагина"),
								QStringLiteral("Для этого пункта не задан обработчик нажатия."));
						}
					})) {
					QMessageBox::warning(window, QStringLiteral("Действие плагина"),
						QStringLiteral("Процесс плагинов не запущен."));
				}
			});
			window->show();
		})) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	Manager *_manager = nullptr;
	QListWidget *_list = nullptr;
};

} // namespace

void ShowManager(const QString &workingDirectory) {
	bool started = false;
	if (!EnsureStarted(workingDirectory, &started)) {
		QMessageBox::warning(nullptr, QStringLiteral("Плагины"),
			QStringLiteral("Не найден Python 3.11 или файлы системы плагинов."));
		return;
	}
	const auto manager = Instance();
	auto dialog = new Dialog(manager);
	dialog->show();
	if (!started) {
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
			if (!Instance()->appEvent(QStringLiteral("start"), [](QJsonObject eventResponse) {
				if (!eventResponse.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Plugin START event failed:" << eventResponse.value(QStringLiteral("error")).toString();
				}
			})) {
				qWarning() << "Could not queue plugin START event";
			}
			guard->refresh();
		})) {
			QMessageBox::warning(dialog, QStringLiteral("Плагины"), QStringLiteral("Не удалось запустить процесс плагинов."));
		}
	}
}

} // namespace Ayu::Plugins
