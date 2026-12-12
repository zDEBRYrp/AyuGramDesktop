#include "ayu/plugins/plugin_worker.h"
#include "ayu/plugins/plugin_dialog.h"
#include "ayu/utils/rc_manager.h"

#include "api/api_common.h"
#include "api/api_editing.h"
#include "api/api_text_entities.h"
#include "apiwrap.h"
#include "chat_helpers/message_field.h"
#include "core/application.h"
#include "core/core_settings_proxy.h"
#include "data/data_peer_id.h"
#include "data/data_channel.h"
#include "data/data_chat.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "data/data_web_page.h"
#include "history/history.h"
#include "history/history_item.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "mtproto/details/mtproto_dump_to_text.h"
#include "storage/localimageloader.h"
#include "storage/localstorage.h"
#include "storage/storage_media_prepare.h"
#include "ui/toast/toast.h"
#include "ui/chat/attach/attach_prepare.h"
#include "ui/widgets/fields/input_field.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "window/window_session_controller_link_info.h"
#include "styles/style_boxes.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonParseError>
#include <QtCore/QHash>
#include <QtCore/QPointer>
#include <QtCore/QFileInfo>
#include <QtCore/QTimer>
#include <QtGui/QColor>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>
#include <QtGui/QIntValidator>
#include <QtGui/QPalette>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QAbstractButton>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QDialog>
#include <QtWidgets/QProgressDialog>
#include <QtWidgets/QProgressBar>
#include <QtWidgets/QVBoxLayout>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QLabel>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QCheckBox>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QWidget>
#include <QtWidgets/QBoxLayout>
#include <QtCore/QSignalBlocker>

#include <climits>
#include <algorithm>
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

bool AppendTextEntities(TextWithTags &text, const QJsonArray &entities) {
	const auto tagFor = [](const QJsonObject &part) {
		const auto type = part.value(QStringLiteral("type")).toString();
		if (type == QStringLiteral("bold")) return Ui::InputField::kTagBold;
		if (type == QStringLiteral("italic")) return Ui::InputField::kTagItalic;
		if (type == QStringLiteral("underline")) return Ui::InputField::kTagUnderline;
		if (type == QStringLiteral("strike")) return Ui::InputField::kTagStrikeOut;
		if (type == QStringLiteral("code")) return Ui::InputField::kTagCode;
		if (type == QStringLiteral("pre")) {
			return Ui::InputField::kTagPre
				+ part.value(QStringLiteral("language")).toString();
		}
		if (type == QStringLiteral("spoiler")) return Ui::InputField::kTagSpoiler;
		if (type == QStringLiteral("blockquote")) {
			return part.value(QStringLiteral("collapsed")).toBool()
				? Ui::InputField::kTagBlockquoteCollapsed
				: Ui::InputField::kTagBlockquote;
		}
		if (type == QStringLiteral("text_link")) {
			return part.value(QStringLiteral("url")).toString();
		}
		if (type == QStringLiteral("custom_emoji")) {
			const auto documentId = SafeJsonInteger(
				part.value(QStringLiteral("document_id")));
			return documentId && *documentId > 0
				? Ui::InputField::kCustomEmojiTagStart
					+ QString::number(*documentId)
				: QString();
		}
		return QString();
	};
	for (const auto &entityValue : entities) {
		const auto entity = entityValue.toObject();
		const auto offset = SafeJsonInteger(entity.value(QStringLiteral("offset")));
		const auto length = SafeJsonInteger(entity.value(QStringLiteral("length")));
		if (!offset || !length || *offset < 0 || *length <= 0
			|| *offset > text.text.size()
			|| *length > text.text.size() - *offset) {
			return false;
		}
		auto tag = QString();
		if (entity.value(QStringLiteral("type")).toString()
			== QStringLiteral("tag_set")) {
			for (const auto &part : entity.value(QStringLiteral("tags")).toArray()) {
				const auto value = tagFor(part.toObject());
				if (value.isEmpty()) return false;
				if (!tag.isEmpty()) tag += QChar('\\');
				tag += value;
			}
		} else {
			tag = tagFor(entity);
		}
		if (tag.isEmpty()) return false;
		text.tags.push_back({ int(*offset), int(*length), std::move(tag) });
	}
	return true;
}

void ApplyBulletinEffect(const QJsonObject &effect);
void ApplyAlertDialogEffect(Worker *worker, const QJsonObject &effect);
void DismissAlertDialogEffect(const QJsonObject &effect);
void UpdateAlertProgressEffect(const QJsonObject &effect);
void UpdateAlertButtonEffect(const QJsonObject &effect);
void UpdateAlertViewEffect(const QJsonObject &effect);
void ApplyRpcRequestEffect(Worker *worker, const QJsonObject &effect);
void ApplySendMessageEffect(const QJsonObject &effect);
void ApplySendMediaEffect(const QJsonObject &effect);
void ApplyEditMessageEffect(const QJsonObject &effect);
void ApplyOpenUsernameEffect(const QJsonObject &effect);
void ApplyProxySettingsEffect(const QJsonObject &effect);
void ApplyProfileBadgeSetEffect(const QJsonObject &effect);
void ApplyProfileBadgeRemoveEffect(const QJsonObject &effect);
void ApplyProfileBadgeClearPluginEffect(const QJsonObject &effect);

void ApplyEffects(Worker *worker, const QJsonObject &response) {
	for (const auto &effectValue : response.value(
		QStringLiteral("effects")).toArray()) {
		const auto effect = effectValue.toObject();
		const auto type = effect.value(QStringLiteral("type")).toString();
		if (type == QStringLiteral("clipboard")
			&& effect.value(QStringLiteral("text")).isString()) {
			if (const auto clipboard = QGuiApplication::clipboard()) {
				clipboard->setText(effect.value(QStringLiteral("text")).toString());
			}
		} else if (type == QStringLiteral("schedule_ui_callback")) {
			const auto callbackId = effect.value(QStringLiteral("callback_id"));
			const auto delay = SafeJsonInteger(effect.value(QStringLiteral("delay_ms")));
			if (callbackId.isString() && !callbackId.toString().isEmpty()
				&& callbackId.toString().size() <= 64 && delay && *delay >= 0
				&& *delay <= INT_MAX
				&& !worker->scheduleUiCallback(callbackId.toString(), int(*delay))) {
				qWarning() << "Could not schedule plugin UI callback" << callbackId;
			}
		} else if (type == QStringLiteral("cancel_ui_callback")) {
			const auto callbackId = effect.value(QStringLiteral("callback_id"));
			if (callbackId.isString()) {
				worker->cancelUiCallback(callbackId.toString());
			}
		} else if (type == QStringLiteral("bulletin")) {
			ApplyBulletinEffect(effect);
		} else if (type == QStringLiteral("alert_dialog")) {
			ApplyAlertDialogEffect(worker, effect);
		} else if (type == QStringLiteral("dismiss_alert_dialog")) {
			DismissAlertDialogEffect(effect);
		} else if (type == QStringLiteral("update_alert_progress")) {
			UpdateAlertProgressEffect(effect);
		} else if (type == QStringLiteral("update_alert_button")) {
			UpdateAlertButtonEffect(effect);
		} else if (type == QStringLiteral("update_alert_view")) {
			UpdateAlertViewEffect(effect);
		} else if (type == QStringLiteral("rpc_request")) {
			ApplyRpcRequestEffect(worker, effect);
		} else if (type == QStringLiteral("send_text")
			|| type == QStringLiteral("send_message")) {
			ApplySendMessageEffect(effect);
		} else if (type == QStringLiteral("send_document")
			|| type == QStringLiteral("send_media")) {
			ApplySendMediaEffect(effect);
		} else if (type == QStringLiteral("edit_message")) {
			ApplyEditMessageEffect(effect);
		} else if (type == QStringLiteral("open_username")) {
			ApplyOpenUsernameEffect(effect);
		} else if (type == QStringLiteral("open_plugin_settings")) {
			const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
			if (!ShowPluginSettings(pluginId)) {
				qWarning() << "Could not open plugin settings for" << pluginId;
			}
		} else if (type == QStringLiteral("proxy_settings")) {
			ApplyProxySettingsEffect(effect);
		} else if (type == QStringLiteral("profile_badge_set")) {
			ApplyProfileBadgeSetEffect(effect);
		} else if (type == QStringLiteral("profile_badge_remove")) {
			ApplyProfileBadgeRemoveEffect(effect);
		} else if (type == QStringLiteral("profile_badge_clear_plugin")) {
			ApplyProfileBadgeClearPluginEffect(effect);
		}
	}
}

void ApplyProfileBadgeSetEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	const auto peerId = SafeJsonInteger(effect.value(QStringLiteral("peer_id")));
	const auto documentValue = effect.value(QStringLiteral("document_id"));
	const auto textValue = effect.value(QStringLiteral("text"));
	const auto statusValue = effect.value(QStringLiteral("status"));
	auto documentId = qint64(0);
	auto documentOk = false;
	if (documentValue.isString()) {
		documentId = documentValue.toString().toLongLong(&documentOk);
	}
	const auto status = statusValue.toString();
	if (pluginId.isEmpty() || pluginId.size() > 128
		|| !peerId || *peerId <= 0
		|| !documentOk || documentId < 0
		|| !textValue.isString() || textValue.toString().size() > 4096
		|| (status != QStringLiteral("DEFAULT")
			&& status != QStringLiteral("DEVELOPER")
			&& status != QStringLiteral("SUPPORTER"))) {
		return;
	}
	RCManager::getInstance().setPluginBadge(
		pluginId, *peerId, documentId, textValue.toString(), status);
}

void ApplyProfileBadgeRemoveEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	const auto peerId = SafeJsonInteger(effect.value(QStringLiteral("peer_id")));
	if (pluginId.isEmpty() || pluginId.size() > 128 || !peerId || *peerId <= 0) {
		return;
	}
	RCManager::getInstance().clearPluginBadge(pluginId, *peerId);
}

void ApplyProfileBadgeClearPluginEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	if (pluginId.isEmpty() || pluginId.size() > 128) {
		return;
	}
	RCManager::getInstance().clearPluginBadges(pluginId);
}

namespace {

QHash<qint64, QPointer<QDialog>> &AlertDialogs() {
	static auto dialogs = QHash<qint64, QPointer<QDialog>>();
	return dialogs;
}

using AlertViewMap = QHash<qint64, QPointer<QWidget>>;

QHash<qint64, AlertViewMap> &AlertDialogViews() {
	static auto views = QHash<qint64, AlertViewMap>();
	return views;
}

void RequestAlertDialogCallback(
		QPointer<Worker> worker,
		qint64 dialogId,
		const QString &operation,
		int which = 0,
		bool cancelled = false,
		bool back = false) {
	if (!worker) return;
	auto request = QJsonObject{
		{QStringLiteral("op"), operation},
		{QStringLiteral("dialog_id"), double(dialogId)},
	};
	if (operation == QStringLiteral("alert_dialog_action")) {
		request.insert(QStringLiteral("which"), which);
	} else {
		request.insert(QStringLiteral("cancelled"), cancelled);
		request.insert(QStringLiteral("back"), back);
	}
	worker->request(std::move(request), [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin alert dialog callback failed:"
				<< response.value(QStringLiteral("error")).toString();
		}
	}, 30000);
}

void RequestAlertDialogViewAction(
		QPointer<Worker> worker,
		qint64 dialogId,
		qint64 viewId,
		QJsonValue value = {}) {
	if (!worker) return;
	auto request = QJsonObject{
		{QStringLiteral("op"), QStringLiteral("alert_dialog_view_action")},
		{QStringLiteral("dialog_id"), double(dialogId)},
		{QStringLiteral("view_id"), double(viewId)},
	};
	if (!value.isUndefined()) {
		request.insert(QStringLiteral("value"), std::move(value));
	}
	worker->request(std::move(request), [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin alert view callback failed:"
				<< response.value(QStringLiteral("error")).toString();
		}
	}, 30000);
}

QWidget *BuildAlertView(
		const QJsonObject &spec,
		qint64 dialogId,
		QPointer<Worker> worker,
		AlertViewMap &views,
		int depth,
		int &count) {
	if (depth > 32 || ++count > 512) return nullptr;
	const auto type = spec.value(QStringLiteral("type")).toString();
	const auto id = SafeJsonInteger(spec.value(QStringLiteral("id")));
	if (!id || *id <= 0) return nullptr;
	auto widget = static_cast<QWidget*>(nullptr);
	auto childLayout = static_cast<QBoxLayout*>(nullptr);
	if (type == QStringLiteral("linear_layout")
		|| type == QStringLiteral("frame_layout")) {
		widget = new QWidget();
		if (type == QStringLiteral("linear_layout")
			&& spec.value(QStringLiteral("orientation")).toInt() == 0) {
			childLayout = new QHBoxLayout(widget);
		} else {
			childLayout = new QVBoxLayout(widget);
		}
		const auto padding = spec.value(QStringLiteral("padding")).toArray();
		if (padding.size() == 4) {
			childLayout->setContentsMargins(padding.at(0).toInt(),
				padding.at(1).toInt(), padding.at(2).toInt(),
				padding.at(3).toInt());
		}
		childLayout->setSpacing(0);
		const auto children = spec.value(QStringLiteral("children")).toArray();
		for (const auto &value : children) {
			const auto childSpec = value.toObject();
			auto child = BuildAlertView(childSpec, dialogId, worker,
				views, depth + 1, count);
			if (!child) continue;
			const auto layoutSpec = childSpec.value(QStringLiteral("layout")).toObject();
			const auto margins = layoutSpec.value(QStringLiteral("margins")).toArray();
			if (margins.size() == 4) {
				const auto left = margins.at(0).toInt();
				const auto top = margins.at(1).toInt();
				const auto right = margins.at(2).toInt();
				const auto bottom = margins.at(3).toInt();
				if (left || top || right || bottom) {
					auto wrapper = new QWidget(widget);
					auto wrapperLayout = new QVBoxLayout(wrapper);
					wrapperLayout->setContentsMargins(left, top, right, bottom);
					wrapperLayout->setSpacing(0);
					wrapperLayout->addWidget(child);
					child = wrapper;
				}
			}
			childLayout->addWidget(child,
				qMax(0, int(layoutSpec.value(QStringLiteral("weight")).toDouble())));
		}
	} else if (type == QStringLiteral("scroll_view")) {
		auto scroll = new QScrollArea();
		scroll->setWidgetResizable(true);
		const auto children = spec.value(QStringLiteral("children")).toArray();
		if (!children.isEmpty()) {
			const auto child = BuildAlertView(children.at(0).toObject(),
				dialogId, worker, views, depth + 1, count);
			if (child) scroll->setWidget(child);
		}
		widget = scroll;
	} else if (type == QStringLiteral("image_view")) {
		auto image = new QLabel(QStringLiteral("□"));
		image->setAlignment(Qt::AlignCenter);
		image->setMinimumSize(48, 48);
		const auto radius = spec.value(QStringLiteral("round_radius")).toInt();
		if (radius > 0) {
			image->setStyleSheet(QStringLiteral("border-radius: %1px;").arg(radius));
		}
		widget = image;
	} else if (type == QStringLiteral("check_box")) {
		auto checkbox = new QCheckBox(spec.value(QStringLiteral("text")).toString());
		checkbox->setChecked(spec.value(QStringLiteral("checked")).toBool());
		const auto workerGuard = worker;
		QObject::connect(checkbox, &QCheckBox::toggled, checkbox,
			[workerGuard, dialogId, viewId = *id](bool checked) {
			RequestAlertDialogViewAction(workerGuard, dialogId, viewId, checked);
		});
		widget = checkbox;
	} else if (type == QStringLiteral("edit_text")) {
		auto edit = new QLineEdit(spec.value(QStringLiteral("text")).toString());
		edit->setPlaceholderText(spec.value(QStringLiteral("hint")).toString());
		if (spec.value(QStringLiteral("input_type")).toInt() == 2) {
			edit->setValidator(new QIntValidator(edit));
		}
		const auto workerGuard = worker;
		QObject::connect(edit, &QLineEdit::textEdited, edit,
			[workerGuard, dialogId, viewId = *id](const QString &text) {
			RequestAlertDialogViewAction(workerGuard, dialogId, viewId, text);
		});
		widget = edit;
	} else if (type == QStringLiteral("text_view")
		|| type == QStringLiteral("button")) {
		const auto text = spec.value(QStringLiteral("text")).toString();
		if (spec.value(QStringLiteral("clickable")).toBool()
			|| type == QStringLiteral("button")) {
			auto button = new QPushButton(text);
			button->setFlat(type == QStringLiteral("text_view"));
			const auto workerGuard = worker;
			QObject::connect(button, &QPushButton::clicked, button,
				[workerGuard, dialogId, viewId = *id] {
				RequestAlertDialogViewAction(workerGuard, dialogId, viewId);
			});
			widget = button;
		} else {
			auto label = new QLabel(text);
			label->setWordWrap(true);
			if (spec.value(QStringLiteral("links_enabled")).toBool()) {
				label->setTextInteractionFlags(Qt::LinksAccessibleByMouse
					| Qt::TextSelectableByMouse);
				label->setOpenExternalLinks(true);
				const auto linkColor = SafeJsonInteger(
					spec.value(QStringLiteral("link_text_color")));
				if (linkColor && *linkColor >= 0
					&& *linkColor <= 0xFFFFFFFFLL) {
					const auto cssColor = QColor::fromRgba(
						static_cast<QRgb>(*linkColor)).name(QColor::HexArgb);
					label->setText(QStringLiteral(
						"<style>a { color: %1; }</style>%2").arg(cssColor, text));
				}
			}
			widget = label;
		}
	} else if (type == QStringLiteral("view")) {
		widget = new QWidget();
	} else {
		return nullptr;
	}
	widget->setProperty("ayugramViewType", type);
	views.insert(*id, widget);
	const auto padding = spec.value(QStringLiteral("padding")).toArray();
	if (padding.size() == 4) {
		widget->setContentsMargins(padding.at(0).toInt(),
			padding.at(1).toInt(), padding.at(2).toInt(),
			padding.at(3).toInt());
	}
	const auto enabled = spec.value(QStringLiteral("enabled"));
	if (enabled.isBool()) widget->setEnabled(enabled.toBool());
	const auto backgroundColor = SafeJsonInteger(
		spec.value(QStringLiteral("background_color")));
	if (backgroundColor && *backgroundColor >= 0
		&& *backgroundColor <= 0xFFFFFFFFLL) {
		widget->setStyleSheet(widget->styleSheet()
			+ QStringLiteral("background-color: %1;").arg(
				QColor::fromRgba(static_cast<QRgb>(*backgroundColor))
					.name(QColor::HexArgb)));
	}
	const auto visibility = spec.value(QStringLiteral("visibility")).toInt(0);
	widget->setVisible(visibility == 0);
	const auto layout = spec.value(QStringLiteral("layout")).toObject();
	const auto height = layout.value(QStringLiteral("height")).toInt(-2);
	if (height > 0) widget->setFixedHeight(height);
	const auto width = layout.value(QStringLiteral("width")).toInt(-2);
	if (width > 0) widget->setFixedWidth(width);
	const auto color = SafeJsonInteger(spec.value(QStringLiteral("text_color")));
	if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		widget->setStyleSheet(QStringLiteral("color: %1;").arg(
			QColor::fromRgba(static_cast<QRgb>(*color)).name(QColor::HexArgb)));
	}
	if (auto checkbox = qobject_cast<QCheckBox*>(widget)) {
		const auto tint = spec.value(QStringLiteral("button_tint")).toObject();
		const auto colors = tint.value(QStringLiteral("colors")).toArray();
		if (colors.size() == 2) {
			const auto unchecked = SafeJsonInteger(colors.at(0));
			const auto checked = SafeJsonInteger(colors.at(1));
			if (unchecked && checked
				&& *unchecked >= 0 && *unchecked <= 0xFFFFFFFFLL
				&& *checked >= 0 && *checked <= 0xFFFFFFFFLL) {
				checkbox->setStyleSheet(checkbox->styleSheet()
					+ QStringLiteral(
						"QCheckBox::indicator:unchecked { background-color: %1; }"
						"QCheckBox::indicator:checked { background-color: %2; }")
						.arg(QColor::fromRgba(static_cast<QRgb>(*unchecked))
							.name(QColor::HexArgb),
							QColor::fromRgba(static_cast<QRgb>(*checked))
							.name(QColor::HexArgb)));
			}
		}
	}
	const auto size = spec.value(QStringLiteral("text_size"));
	if (size.isDouble() && size.toDouble() > 0) {
		auto font = widget->font();
		font.setPointSizeF(size.toDouble());
		widget->setFont(font);
	}
	if (auto label = qobject_cast<QLabel*>(widget)) {
		const auto multiplier = spec.value(
			QStringLiteral("line_spacing_multiplier")).toDouble(1.0);
		const auto extra = spec.value(
			QStringLiteral("line_spacing_extra")).toDouble();
		if (std::isfinite(multiplier) && std::isfinite(extra)
			&& multiplier > 0 && (multiplier != 1.0 || extra != 0.0)) {
			const auto lineHeight = qMax(1.0,
				label->fontMetrics().lineSpacing() * multiplier + extra);
			const auto linkColor = SafeJsonInteger(
				spec.value(QStringLiteral("link_text_color")));
			auto rules = QStringLiteral("body { line-height: %1px; }")
				.arg(lineHeight);
			if (linkColor && *linkColor >= 0
				&& *linkColor <= 0xFFFFFFFFLL) {
				rules += QStringLiteral(" a { color: %1; }").arg(
					QColor::fromRgba(static_cast<QRgb>(*linkColor))
						.name(QColor::HexArgb));
			}
			label->setText(QStringLiteral("<style>%1</style>%2")
				.arg(rules, label->text()));
		}
	}
	const auto gravity = spec.value(QStringLiteral("gravity"));
	if (gravity.isDouble()) {
		const auto value = gravity.toInt();
		auto alignment = Qt::Alignment();
		if ((value & 0x7) == 1) alignment |= Qt::AlignHCenter;
		else if ((value & 0x7) == 3) alignment |= Qt::AlignLeft;
		else if ((value & 0x7) == 5) alignment |= Qt::AlignRight;
		if ((value & 0x70) == 0x10) alignment |= Qt::AlignVCenter;
		else if ((value & 0x70) == 0x50) alignment |= Qt::AlignBottom;
		else if ((value & 0x70) == 0x30) alignment |= Qt::AlignTop;
		if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setAlignment(alignment);
		} else if (auto button = qobject_cast<QPushButton*>(widget)) {
			const auto horizontal = (alignment & Qt::AlignHorizontal_Mask);
			const auto textAlign = (horizontal & Qt::AlignLeft)
				? QStringLiteral("left")
				: (horizontal & Qt::AlignRight)
				? QStringLiteral("right")
				: QStringLiteral("center");
			button->setStyleSheet(button->styleSheet()
				+ QStringLiteral("\nQPushButton { text-align: %1; }").arg(textAlign));
		} else if (auto edit = qobject_cast<QLineEdit*>(widget)) {
			edit->setAlignment(alignment);
		}
	}
	const auto hintColor = SafeJsonInteger(
		spec.value(QStringLiteral("hint_color")));
	if (hintColor && *hintColor >= 0 && *hintColor <= 0xFFFFFFFFLL) {
		auto palette = widget->palette();
		palette.setColor(QPalette::PlaceholderText,
			QColor::fromRgba(static_cast<QRgb>(*hintColor)));
		widget->setPalette(palette);
	}
	return widget;
}

} // namespace

void ApplyAlertDialogEffect(Worker *worker, const QJsonObject &effect) {
	const auto dialogIdValue = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto title = effect.value(QStringLiteral("title"));
	const auto message = effect.value(QStringLiteral("message"));
	const auto buttons = effect.value(QStringLiteral("buttons")).toArray();
	const auto view = effect.value(QStringLiteral("view"));
	const auto progressStyle = SafeJsonInteger(
		effect.value(QStringLiteral("progress_style")));
	const auto progress = SafeJsonInteger(
		effect.value(QStringLiteral("progress")));
	if (!dialogIdValue || *dialogIdValue <= 0 || !title.isString()
		|| !message.isString() || !progressStyle || *progressStyle < 0
		|| *progressStyle > 2 || !progress || *progress < 0
		|| *progress > 100 || buttons.size() > 100) {
		return;
	}
	const auto dialogId = *dialogIdValue;
	if (AlertDialogs().contains(dialogId) && AlertDialogs().value(dialogId)) {
		return;
	}
	auto parent = Core::App().activeWindow();
	auto parentWidget = parent ? parent->widget().get() : nullptr;
	auto dialog = static_cast<QDialog*>(nullptr);
	auto messageDialog = static_cast<QMessageBox*>(nullptr);
	if (*progressStyle == 0 && view.isObject()) {
		auto customDialog = new QDialog(parentWidget);
		customDialog->setWindowTitle(title.toString());
		customDialog->setWindowModality(Qt::WindowModal);
		auto layout = new QVBoxLayout(customDialog);
		if (!message.toString().isEmpty()) {
			auto label = new QLabel(message.toString(), customDialog);
			label->setWordWrap(true);
			layout->addWidget(label);
		}
		AlertDialogViews().insert(dialogId, AlertViewMap());
		auto count = 0;
		const auto root = BuildAlertView(view.toObject(), dialogId,
			QPointer<Worker>(worker), AlertDialogViews()[dialogId], 0, count);
		if (root) {
			const auto requestedHeight = SafeJsonInteger(
				effect.value(QStringLiteral("view_height")));
			const auto maxHeight = requestedHeight && *requestedHeight > 0
				? qMin<qint64>(*requestedHeight, 100000)
				: 600;
			root->setMaximumHeight(int(maxHeight));
			layout->addWidget(root);
		}
		for (const auto &value : buttons) {
			if (!value.isObject()) continue;
			const auto button = value.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
			if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
				continue;
			}
			auto nativeButton = new QPushButton(text.toString(), customDialog);
			const auto enabled = button.value(QStringLiteral("enabled"));
			if (enabled.isBool()) nativeButton->setEnabled(enabled.toBool());
			layout->addWidget(nativeButton);
			const auto workerGuard = QPointer<Worker>(worker);
			const auto clickedWhich = int(*which);
			QObject::connect(nativeButton, &QPushButton::clicked,
				customDialog, [workerGuard, dialogId, customDialog, clickedWhich] {
				customDialog->setProperty("ayugramButtonClicked", true);
				customDialog->setProperty("ayugramCancelled", clickedWhich == -2);
				RequestAlertDialogCallback(workerGuard, dialogId,
					QStringLiteral("alert_dialog_action"), clickedWhich);
				if (clickedWhich == -2) customDialog->reject();
				else customDialog->accept();
			});
		}
		if (buttons.isEmpty()) {
			auto ok = new QPushButton(QStringLiteral("OK"), customDialog);
			layout->addWidget(ok);
			QObject::connect(ok, &QPushButton::clicked, customDialog,
				[customDialog] { customDialog->accept(); });
		}
		dialog = customDialog;
	} else if (*progressStyle == 0) {
		messageDialog = new QMessageBox(QMessageBox::Information,
			title.toString(), message.toString(), QMessageBox::NoButton,
			parentWidget);
		if (effect.value(QStringLiteral("message_text_clickable")).toBool()) {
			messageDialog->setTextFormat(Qt::RichText);
			messageDialog->setTextInteractionFlags(Qt::TextBrowserInteraction);
		}
		dialog = messageDialog;
	} else {
		const auto spinner = (*progressStyle == 2);
		auto progressDialog = new QDialog(parentWidget);
		progressDialog->setWindowTitle(title.toString());
		progressDialog->setWindowModality(Qt::WindowModal);
		auto layout = new QVBoxLayout(progressDialog);
		if (!message.toString().isEmpty()) {
			auto label = new QLabel(message.toString(), progressDialog);
			label->setWordWrap(true);
			layout->addWidget(label);
		}
		auto bar = new QProgressBar(progressDialog);
		bar->setRange(spinner ? 0 : 0, spinner ? 0 : 100);
		if (!spinner) bar->setValue(int(*progress));
		layout->addWidget(bar);
		const auto workerGuard = QPointer<Worker>(worker);
		for (const auto &value : buttons) {
			if (!value.isObject()) continue;
			const auto button = value.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
			if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
				continue;
			}
			auto nativeButton = new QPushButton(text.toString(), progressDialog);
			const auto enabled = button.value(QStringLiteral("enabled"));
			if (enabled.isBool()) nativeButton->setEnabled(enabled.toBool());
			layout->addWidget(nativeButton);
			const auto clickedWhich = int(*which);
			QObject::connect(nativeButton, &QPushButton::clicked,
				progressDialog, [workerGuard, dialogId, progressDialog, clickedWhich] {
				progressDialog->setProperty("ayugramButtonClicked", true);
				progressDialog->setProperty("ayugramCancelled", clickedWhich == -2);
				RequestAlertDialogCallback(workerGuard, dialogId,
					QStringLiteral("alert_dialog_action"), clickedWhich);
				if (clickedWhich == -2) progressDialog->reject();
				else progressDialog->accept();
			});
		}
		if (buttons.isEmpty()
			&& effect.value(QStringLiteral("cancelable")).toBool(true)) {
			auto cancel = new QPushButton(QStringLiteral("Cancel"), progressDialog);
			layout->addWidget(cancel);
			QObject::connect(cancel, &QPushButton::clicked,
				progressDialog, [progressDialog] {
				progressDialog->setProperty("ayugramCancelled", true);
				progressDialog->reject();
			});
		}
		dialog = progressDialog;
	}
	dialog->setAttribute(Qt::WA_DeleteOnClose);
	const auto cancelable = effect.value(QStringLiteral("cancelable")).toBool(true);
	dialog->setWindowFlag(Qt::WindowCloseButtonHint, cancelable);
	if (messageDialog && buttons.isEmpty()) {
		messageDialog->addButton(QMessageBox::Ok)->setProperty(
			"ayugramWhich", -1);
	}
	for (const auto &value : (messageDialog ? buttons : QJsonArray())) {
		if (!value.isObject()) continue;
		const auto button = value.toObject();
		const auto text = button.value(QStringLiteral("text"));
		const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
		const auto roleName = button.value(QStringLiteral("role")).toString();
		if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
			continue;
		}
		const auto role = roleName == QStringLiteral("negative")
			? QMessageBox::RejectRole
			: QMessageBox::ActionRole;
		auto abstractButton = messageDialog->addButton(text.toString(), role);
		abstractButton->setProperty("ayugramWhich", int(*which));
		const auto enabled = button.value(QStringLiteral("enabled"));
		if (enabled.isBool()) abstractButton->setEnabled(enabled.toBool());
		const auto color = SafeJsonInteger(
			button.value(QStringLiteral("text_color")));
		if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
			auto palette = abstractButton->palette();
			palette.setColor(QPalette::ButtonText,
				QColor::fromRgba(static_cast<QRgb>(*color)));
			abstractButton->setPalette(palette);
		}
	}
	AlertDialogs().insert(dialogId, dialog);
	const auto workerGuard = QPointer<Worker>(worker);
	if (messageDialog) QObject::connect(messageDialog, &QMessageBox::buttonClicked, dialog,
		[workerGuard, dialogId, dialog](QAbstractButton *button) {
			if (!button) return;
			const auto which = button->property("ayugramWhich");
			if (!which.isValid()) return;
			dialog->setProperty("ayugramButtonClicked", true);
			dialog->setProperty("ayugramCancelled",
				which.toInt() == -2);
			RequestAlertDialogCallback(workerGuard, dialogId,
				QStringLiteral("alert_dialog_action"), which.toInt());
		});
	QObject::connect(dialog, &QDialog::rejected, dialog,
		[dialog] {
			if (!dialog->property("ayugramButtonClicked").toBool()) {
				dialog->setProperty("ayugramBack", true);
			}
		});
	QObject::connect(dialog, &QDialog::finished, dialog,
		[workerGuard, dialogId, dialog](int) {
			AlertDialogs().remove(dialogId);
			AlertDialogViews().remove(dialogId);
			RequestAlertDialogCallback(workerGuard, dialogId,
				QStringLiteral("alert_dialog_closed"), 0,
				!dialog->property("ayugramButtonClicked").toBool()
					|| dialog->property("ayugramCancelled").toBool(),
				dialog->property("ayugramBack").toBool());
		});
	dialog->open();
}

void DismissAlertDialogEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	if (!dialogId) return;
	const auto dialog = AlertDialogs().value(*dialogId);
	if (dialog) dialog->close();
}

void UpdateAlertProgressEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto progress = SafeJsonInteger(
		effect.value(QStringLiteral("progress")));
	if (!dialogId || !progress || *progress < 0 || *progress > 100) return;
	const auto dialog = AlertDialogs().value(*dialogId);
	if (const auto progressDialog = qobject_cast<QProgressDialog*>(dialog.data())) {
		progressDialog->setValue(int(*progress));
	} else if (dialog) {
		if (const auto bar = dialog->findChild<QProgressBar*>()) {
			bar->setValue(int(*progress));
		}
	}
}

void UpdateAlertButtonEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto which = SafeJsonInteger(effect.value(QStringLiteral("which")));
	if (!dialogId || !which || *which < INT_MIN || *which > INT_MAX) return;
	const auto dialog = qobject_cast<QMessageBox*>(
		AlertDialogs().value(*dialogId).data());
	if (!dialog) return;
	auto button = static_cast<QAbstractButton*>(nullptr);
	for (const auto candidate : dialog->buttons()) {
		if (candidate->property("ayugramWhich").toInt() == int(*which)) {
			button = candidate;
			break;
		}
	}
	if (!button) return;
	const auto text = effect.value(QStringLiteral("text"));
	if (text.isString()) button->setText(text.toString());
	const auto enabled = effect.value(QStringLiteral("enabled"));
	if (enabled.isBool()) button->setEnabled(enabled.toBool());
	const auto color = SafeJsonInteger(effect.value(QStringLiteral("text_color")));
	if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		auto palette = button->palette();
		palette.setColor(QPalette::ButtonText,
			QColor::fromRgba(static_cast<QRgb>(*color)));
		button->setPalette(palette);
	}
}

void UpdateAlertViewEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto viewId = SafeJsonInteger(
		effect.value(QStringLiteral("view_id")));
	if (!dialogId || !viewId) return;
	const auto view = AlertDialogViews().value(*dialogId).value(*viewId);
	if (!view) return;
	const auto text = effect.value(QStringLiteral("text"));
	if (text.isString()) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			const auto blocker = QSignalBlocker(edit);
			edit->setText(text.toString());
		} else if (auto checkbox = qobject_cast<QCheckBox*>(view.data())) {
			checkbox->setText(text.toString());
		} else if (auto label = qobject_cast<QLabel*>(view.data())) {
			label->setText(text.toString());
		} else if (auto button = qobject_cast<QPushButton*>(view.data())) {
			button->setText(text.toString());
		}
	}
	const auto enabled = effect.value(QStringLiteral("enabled"));
	if (enabled.isBool()) view->setEnabled(enabled.toBool());
	const auto visibility = SafeJsonInteger(
		effect.value(QStringLiteral("visibility")));
	if (visibility) view->setVisible(*visibility == 0);
	const auto checked = effect.value(QStringLiteral("checked"));
	if (checked.isBool()) {
		if (auto checkbox = qobject_cast<QCheckBox*>(view.data())) {
			const auto blocker = QSignalBlocker(checkbox);
			checkbox->setChecked(checked.toBool());
		}
	}
	const auto hint = effect.value(QStringLiteral("hint"));
	if (hint.isString()) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			edit->setPlaceholderText(hint.toString());
		}
	}
	const auto inputType = SafeJsonInteger(
		effect.value(QStringLiteral("input_type")));
	if (inputType) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			if (*inputType == 2) {
				edit->setValidator(new QIntValidator(edit));
			} else {
				edit->setValidator(nullptr);
			}
		}
	}
	const auto padding = effect.value(QStringLiteral("padding")).toArray();
	if (padding.size() == 4) {
		view->setContentsMargins(padding.at(0).toInt(), padding.at(1).toInt(),
			padding.at(2).toInt(), padding.at(3).toInt());
	}
	const auto gravity = effect.value(QStringLiteral("gravity"));
	if (gravity.isDouble()) {
		const auto value = gravity.toInt();
		auto alignment = Qt::Alignment();
		if ((value & 0x7) == 1) alignment |= Qt::AlignHCenter;
		else if ((value & 0x7) == 3) alignment |= Qt::AlignLeft;
		else if ((value & 0x7) == 5) alignment |= Qt::AlignRight;
		if ((value & 0x70) == 0x10) alignment |= Qt::AlignVCenter;
		else if ((value & 0x70) == 0x50) alignment |= Qt::AlignBottom;
		else if ((value & 0x70) == 0x30) alignment |= Qt::AlignTop;
		if (auto label = qobject_cast<QLabel*>(view.data())) {
			label->setAlignment(alignment);
		} else if (auto button = qobject_cast<QPushButton*>(view.data())) {
			const auto horizontal = (alignment & Qt::AlignHorizontal_Mask);
			const auto textAlign = (horizontal & Qt::AlignLeft)
				? QStringLiteral("left")
				: (horizontal & Qt::AlignRight)
				? QStringLiteral("right")
				: QStringLiteral("center");
			button->setStyleSheet(button->styleSheet()
				+ QStringLiteral("\nQPushButton { text-align: %1; }").arg(textAlign));
		} else if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			edit->setAlignment(alignment);
		}
	}
	const auto hintColor = SafeJsonInteger(effect.value(QStringLiteral("hint_color")));
	if (hintColor && *hintColor >= 0 && *hintColor <= 0xFFFFFFFFLL) {
		auto palette = view->palette();
		palette.setColor(QPalette::PlaceholderText,
			QColor::fromRgba(static_cast<QRgb>(*hintColor)));
		view->setPalette(palette);
	}
	const auto color = SafeJsonInteger(effect.value(QStringLiteral("text_color")));
	if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		view->setStyleSheet(QStringLiteral("color: %1;").arg(
			QColor::fromRgba(static_cast<QRgb>(*color)).name(QColor::HexArgb)));
	}
}

void ApplyBulletinEffect(const QJsonObject &effect) {
	const auto text = effect.value(QStringLiteral("text"));
	const auto duration = effect.value(QStringLiteral("duration"));
	if (!text.isString() || text.toString().isEmpty()
		|| !duration.isDouble() || !Core::App().domain().started()) {
		return;
	}
	const auto milliseconds = SafeJsonInteger(duration);
	if (!milliseconds || *milliseconds < 0 || *milliseconds > 60000) return;
	if (const auto window = Core::App().activeWindow()) {
		window->showToast(text.toString(), crl::time(*milliseconds));
	}
}

QString RequestHookName(const QString &method) {
	auto result = QStringLiteral("TL_") + method;
	result.replace(QChar('.'), QChar('_'));
	return result;
}

void CompleteRpcRequest(
		Worker *worker,
		qint64 requestId,
		QJsonObject response,
		QString error) {
	if (!worker) return;
	auto message = QJsonObject{
		{"op", "request_result"},
		{"request_id", double(requestId)},
	};
	if (error.isEmpty()) {
		message.insert(QStringLiteral("response"), std::move(response));
	} else {
		message.insert(QStringLiteral("error"), std::move(error));
	}
	worker->request(std::move(message), [](QJsonObject) {}, 30000);
}

void CancelRpcRequest(Worker *worker, qint64 requestId) {
	if (!worker) return;
	worker->request({{"op", "cancel_request"},
		{"request_id", double(requestId)}}, [](QJsonObject) {}, 30000);
}

void ApplyPostRequestHook(
		Worker *worker,
		qint64 requestId,
		int account,
		QString eventName,
		QJsonObject response,
		QString error = QString()) {
	if (!worker) return;
	auto hook = QJsonObject{
		{"op", "plugin_hook"},
		{"kind", "post_request"},
		{"event_name", std::move(eventName)},
		{"account", account},
	};
	const auto responsePayload = response.contains(QStringLiteral("__tl_dump__"))
		? QJsonValue(response)
		: QJsonValue(QJsonObject{{QStringLiteral("__mtp_response__"), response}});
	hook.insert(QStringLiteral("payload"), error.isEmpty()
		? responsePayload
		: QJsonValue(QJsonValue::Null));
	if (!error.isEmpty()) {
		hook.insert(QStringLiteral("error"), error);
	}
	const auto guard = QPointer<Worker>(worker);
	const auto accepted = worker->request(std::move(hook), [guard, requestId,
			response, error](
			QJsonObject result) mutable {
		if (!guard) return;
		if (result.value(QStringLiteral("ok")).toBool()) {
			const auto hookResult = result.value(QStringLiteral("result")).toObject();
			const auto replacement = hookResult.value(QStringLiteral("response"));
			if (replacement.isObject()) response = replacement.toObject();
		}
		CompleteRpcRequest(guard, requestId,
			std::move(response), std::move(error));
	}, 30000);
	if (!accepted) {
		CompleteRpcRequest(guard, requestId,
			std::move(response), std::move(error));
	}
}

std::optional<MTPReplyMarkup> ParsePluginReplyMarkup(const QJsonValue &value) {
	if (value.isUndefined()) return MTPReplyMarkup();
	if (!value.isObject()) return std::nullopt;
	const auto markup = value.toObject();
	const auto rowsValue = markup.value(QStringLiteral("rows")).toArray();
	if (markup.value(QStringLiteral("kind")).toString()
			!= QStringLiteral("inline")
		|| rowsValue.isEmpty() || rowsValue.size() > 100) {
		return std::nullopt;
	}
	auto rows = QVector<MTPKeyboardInlineButtonRow>();
	int buttonCount = 0;
	for (const auto &rowValue : rowsValue) {
		const auto row = rowValue.toArray();
		if (row.isEmpty() || row.size() > 100
			|| buttonCount + row.size() > 100) {
			return std::nullopt;
		}
		auto buttons = QVector<MTPKeyboardInlineButton>();
		for (const auto &buttonValue : row) {
			const auto button = buttonValue.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto kind = button.value(QStringLiteral("kind")).toString();
			if (!text.isString() || text.toString().trimmed().isEmpty()
				|| text.toString().size() > 64) {
				return std::nullopt;
			}
			auto type = MTPInlineButtonType();
			if (kind == QStringLiteral("url")) {
				const auto url = button.value(QStringLiteral("url"));
				if (!url.isString() || url.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeUrl(MTP_string(url.toString()));
			} else if (kind == QStringLiteral("url_auth")) {
				const auto url = button.value(QStringLiteral("url"));
				const auto fwdText = button.value(QStringLiteral("fwd_text"));
				const auto buttonId = SafeJsonInteger(
					button.value(QStringLiteral("button_id")));
				if (!url.isString() || url.toString().isEmpty()
					|| (!fwdText.isNull() && !fwdText.isString())
					|| !buttonId || *buttonId < INT_MIN || *buttonId > INT_MAX) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeUrlAuth::Flags();
			auto forwardText = MTP_string(QString());
			if (fwdText.isString()) {
				flags |= MTPDinlineButtonTypeUrlAuth::Flag::f_fwd_text;
				forwardText = MTP_string(fwdText.toString());
			}
			type = MTP_inlineButtonTypeUrlAuth(MTP_flags(flags),
				forwardText, MTP_string(url.toString()), MTP_int(int(*buttonId)));
			} else if (kind == QStringLiteral("webview")) {
				const auto url = button.value(QStringLiteral("url"));
				if (!url.isString() || url.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeWebView(MTP_string(url.toString()));
			} else if (kind == QStringLiteral("callback")) {
				const auto encoded = button.value(QStringLiteral("data"));
				const auto requiresPassword = button.value(
					QStringLiteral("requires_password"));
				if (!encoded.isString()) return std::nullopt;
				if (!requiresPassword.isBool()) return std::nullopt;
				const auto base64 = encoded.toString().toLatin1();
				const auto data = QByteArray::fromBase64(base64);
				if (data.isEmpty() || data.size() > 64
					|| data.toBase64() != base64) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeCallback::Flags();
			if (requiresPassword.toBool()) {
				flags |= MTPDinlineButtonTypeCallback::Flag::f_requires_password;
			}
				type = MTP_inlineButtonTypeCallback(
					MTP_flags(flags), MTP_bytes(data));
			} else if (kind == QStringLiteral("game")) {
				type = MTP_inlineButtonTypeGame();
			} else if (kind == QStringLiteral("buy")) {
				type = MTP_inlineButtonTypeBuy();
			} else if (kind == QStringLiteral("switch_inline")) {
				const auto query = button.value(QStringLiteral("query"));
				const auto samePeer = button.value(QStringLiteral("same_peer"));
				const auto peerTypesValue = button.value(
					QStringLiteral("peer_types")).toArray();
				if (!query.isString() || !samePeer.isBool()) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeSwitchInline::Flags();
			if (samePeer.toBool()) {
				flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_same_peer;
			}
			auto peerTypes = QVector<MTPInlineQueryPeerType>();
			for (const auto &peerTypeValue : peerTypesValue) {
				if (!peerTypeValue.isString()) return std::nullopt;
				const auto peerType = peerTypeValue.toString();
				if (peerType == QStringLiteral("same_bot_pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeSameBotPM());
				} else if (peerType == QStringLiteral("pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypePM());
				} else if (peerType == QStringLiteral("chat")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeChat());
				} else if (peerType == QStringLiteral("megagroup")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeMegagroup());
				} else if (peerType == QStringLiteral("broadcast")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeBroadcast());
				} else if (peerType == QStringLiteral("bot_pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeBotPM());
				} else {
					return std::nullopt;
				}
			}
			if (!peerTypes.isEmpty()) {
				flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_peer_types;
			}
			type = MTP_inlineButtonTypeSwitchInline(MTP_flags(flags),
				MTP_string(query.toString()),
				MTP_vector<MTPInlineQueryPeerType>(std::move(peerTypes)));
			} else if (kind == QStringLiteral("user_profile")) {
				bool userIdValid = false;
				const auto userId = button.value(QStringLiteral("user_id"))
					.toString().toLongLong(&userIdValid);
				if (!userIdValid || userId <= 0) return std::nullopt;
				type = MTP_inlineButtonTypeUserProfile(MTP_long(userId));
			} else if (kind == QStringLiteral("copy")) {
				const auto copyText = button.value(QStringLiteral("copy_text"));
				if (!copyText.isString() || copyText.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeCopy(
					MTP_string(copyText.toString()));
			} else if (kind == QStringLiteral("disabled")) {
				type = MTP_inlineButtonTypeDisabled();
			} else {
				return std::nullopt;
			}
			auto buttonFlags = MTPDkeyboardInlineButton::Flags();
			auto style = MTPKeyboardButtonStyle();
			if (button.value(QStringLiteral("styled")).toBool()) {
				auto styleFlags = MTPDkeyboardButtonStyle::Flags();
				for (const auto &[name, flag] : {
					std::pair{QStringLiteral("bg_primary"),
						MTPDkeyboardButtonStyle::Flag::f_bg_primary},
					std::pair{QStringLiteral("bg_danger"),
						MTPDkeyboardButtonStyle::Flag::f_bg_danger},
					std::pair{QStringLiteral("bg_success"),
						MTPDkeyboardButtonStyle::Flag::f_bg_success}}) {
					const auto enabled = button.value(name);
					if (!enabled.isBool()) return std::nullopt;
					if (enabled.toBool()) styleFlags |= flag;
				}
				qint64 iconId = 0;
				const auto icon = button.value(QStringLiteral("icon"));
				if (!icon.isUndefined()) {
					bool iconValid = false;
					iconId = icon.toString().toLongLong(&iconValid);
					if (!iconValid) return std::nullopt;
					styleFlags |= MTPDkeyboardButtonStyle::Flag::f_icon;
				}
				style = MTP_keyboardButtonStyle(MTP_flags(styleFlags),
					MTP_long(iconId));
				buttonFlags |= MTPDkeyboardInlineButton::Flag::f_style;
			}
			buttons.push_back(MTP_keyboardInlineButton(
				MTP_flags(buttonFlags), style,
				MTP_string(text.toString()), type));
		}
		buttonCount += row.size();
		rows.push_back(MTP_keyboardInlineButtonRow(
			MTP_vector<MTPKeyboardInlineButton>(std::move(buttons))));
	}
	return MTP_replyInlineMarkup(MTP_flags(0),
		MTP_vector<MTPKeyboardInlineButtonRow>(std::move(rows)));
}

void ApplyRpcRequestEffect(Worker *worker, const QJsonObject &effect) {
	const auto requestId = SafeJsonInteger(
		effect.value(QStringLiteral("request_id")));
	const auto accountIndex = SafeJsonInteger(
		effect.value(QStringLiteral("account")));
	const auto method = effect.value(QStringLiteral("method")).toString();
	const auto params = effect.value(QStringLiteral("params")).toObject();
	if (!requestId || *requestId <= 0) return;
	const auto guard = QPointer<Worker>(worker);
	if (!accountIndex || *accountIndex < 0 || *accountIndex > INT_MAX
		|| !Core::App().domain().started()) {
		CompleteRpcRequest(guard, *requestId, {},
			QStringLiteral("ACCOUNT_NOT_AVAILABLE"));
		return;
	}
	if (!effect.value(QStringLiteral("pre_checked")).toBool()) {
		auto hook = QJsonObject{
			{"op", "plugin_hook"},
			{"kind", "pre_request"},
			{"event_name", RequestHookName(method)},
			{"account", int(*accountIndex)},
			{"payload", QJsonObject{
				{"method", method}, {"params", params}}},
		};
		const auto accepted = worker->request(std::move(hook), [guard, effect](QJsonObject result) {
			if (!guard) return;
			const auto requestId = SafeJsonInteger(
				effect.value(QStringLiteral("request_id")));
			if (!requestId || *requestId <= 0) return;
			if (!result.value(QStringLiteral("ok")).toBool()) {
				CompleteRpcRequest(guard, *requestId, {},
					result.value(QStringLiteral("error")).toString());
				return;
			}
			const auto hookResult = result.value(QStringLiteral("result")).toObject();
			if (hookResult.value(QStringLiteral("cancelled")).toBool()) {
				CancelRpcRequest(guard, *requestId);
				return;
			}
			const auto changed = hookResult.value(QStringLiteral("request")).toObject();
			if (changed.isEmpty()) {
				CompleteRpcRequest(guard, *requestId, {},
					QStringLiteral("REQUEST_INVALID"));
				return;
			}
			auto next = effect;
			next.insert(QStringLiteral("method"), changed.value(QStringLiteral("method")));
			next.insert(QStringLiteral("params"), changed.value(QStringLiteral("params")));
			next.insert(QStringLiteral("pre_checked"), true);
			ApplyRpcRequestEffect(guard, next);
		}, 30000);
		if (!accepted) {
			CompleteRpcRequest(guard, *requestId, {},
				QStringLiteral("PLUGIN_WORKER_BUSY"));
		}
		return;
	}
	auto session = static_cast<Main::Session*>(nullptr);
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (index == *accountIndex && account) {
			session = account->maybeSession();
			break;
		}
	}
	if (!session) {
		CompleteRpcRequest(guard, *requestId, {},
			QStringLiteral("ACCOUNT_NOT_AVAILABLE"));
		return;
	}
	const auto complete = [guard, id = *requestId,
			account = int(*accountIndex), hookName = RequestHookName(method)](
			QJsonObject response, QString error = QString()) {
		ApplyPostRequestHook(guard, id, account, hookName,
			std::move(response), std::move(error));
	};
	const auto parseReplyMarkup = ParsePluginReplyMarkup;
	if (method == QStringLiteral("channels.getFullChannel")) {
		const auto id = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		if (!id || *id <= 0) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		bool hashValid = false;
		const auto accessHash = params.value(
			QStringLiteral("access_hash")).toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		session->api().request(MTPchannels_GetFullChannel(
			MTP_inputChannel(MTP_long(*id), MTP_long(accessHash))
		)).done([complete](const MTPmessages_ChatFull &result) {
			auto count = 0;
			result.c_messages_chatFull().vfull_chat().match([&](
					const MTPDchannelFull &data) {
				count = data.vparticipants_count().value_or_empty();
			}, [](const auto &) {
			});
			auto fullChat = QJsonObject();
			fullChat.insert(QStringLiteral("participants_count"), count);
			complete(QJsonObject{{QStringLiteral("full_chat"), fullChat}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getFullChat")) {
		const auto id = SafeJsonInteger(params.value(QStringLiteral("chat_id")));
		if (!id || *id <= 0) {
			complete({}, QStringLiteral("CHAT_ID_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetFullChat(
			MTP_long(*id)
		)).done([complete](const MTPmessages_ChatFull &result) {
			auto count = 0;
			auto participantsAvailable = false;
			result.c_messages_chatFull().vfull_chat().match([&](
					const MTPDchatFull &data) {
				data.vparticipants().match([&](const MTPDchatParticipants &participants) {
					count = participants.vparticipants().v.size();
					participantsAvailable = true;
				}, [](const auto &) {
				});
			}, [](const auto &) {
			});
			auto fullChat = QJsonObject();
			fullChat.insert(QStringLiteral("participants_count"), count);
			fullChat.insert(QStringLiteral("participants_available"), participantsAvailable);
			complete(QJsonObject{{QStringLiteral("full_chat"), fullChat}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getContacts")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash) {
			complete({}, QStringLiteral("CONTACTS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_GetContacts(
			MTP_long(*hash)
		)).done([complete](const MTPcontacts_Contacts &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.search")) {
		const auto query = params.value(QStringLiteral("q"));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		if (!query.isString() || !limit || *limit < 1 || *limit > 100) {
			complete({}, QStringLiteral("CONTACTS_SEARCH_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_Search(
			MTP_flags(MTPcontacts_Search::Flag()),
			MTP_string(query.toString()),
			MTP_int(int(*limit))
		)).done([complete](const MTPcontacts_Found &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.resolveUsername")) {
		const auto usernameValue = params.value(QStringLiteral("username"));
		auto username = usernameValue.toString().trimmed();
		if (username.startsWith(QChar('@'))) username.remove(0, 1);
		const auto refererValue = params.value(QStringLiteral("referer"));
		if (!usernameValue.isString() || username.isEmpty()
			|| (!refererValue.isUndefined() && !refererValue.isNull()
				&& !refererValue.isString())) {
			complete({}, QStringLiteral("USERNAME_INVALID"));
			return;
		}
		using Flag = MTPcontacts_ResolveUsername::Flag;
		const auto hasReferer = refererValue.isString();
		const auto flags = hasReferer ? Flag::f_referer : Flag();
		session->api().request(MTPcontacts_ResolveUsername(
			MTP_flags(flags),
			MTP_string(username),
			MTP_string(refererValue.toString())
		)).done([complete](const MTPcontacts_ResolvedPeer &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.resolvePhone")) {
		const auto phoneValue = params.value(QStringLiteral("phone"));
		const auto phone = phoneValue.toString().trimmed();
		if (!phoneValue.isString() || phone.isEmpty()) {
			complete({}, QStringLiteral("PHONE_NUMBER_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_ResolvePhone(
			MTP_string(phone)
		)).done([complete](const MTPcontacts_ResolvedPeer &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getBlocked")) {
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto myStoriesFromValue = params.value(QStringLiteral("my_stories_from"));
		if (!offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 1 || *limit > 100
			|| !myStoriesFromValue.isBool()) {
			complete({}, QStringLiteral("BLOCKED_PEERS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPcontacts_GetBlocked::Flag;
		const auto flags = myStoriesFromValue.toBool()
			? Flag::f_my_stories_from
			: Flag();
		session->api().request(MTPcontacts_GetBlocked(
			MTP_flags(flags),
			MTP_int(int(*offset)),
			MTP_int(int(*limit))
		)).done([complete](const MTPcontacts_Blocked &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDialogFilters")) {
		session->api().request(MTPmessages_GetDialogFilters(
		)).done([complete](const MTPmessages_DialogFilters &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getContactIDs")) {
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("CONTACT_IDS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_GetContactIDs(
			MTP_long(hash)
		)).done([complete](const MTPVector<MTPint> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getStatuses")) {
		session->api().request(MTPcontacts_GetStatuses(
		)).done([complete](const MTPVector<MTPContactStatus> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readMessageContents")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPmessages_ReadMessageContents(
			MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageEditData")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_EDIT_DATA_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessageEditData(
			inputPeer,
			MTP_int(int(*messageId))
		)).done([complete](const MTPmessages_MessageEditData &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPinnedDialogs")) {
		const auto folderId = SafeJsonInteger(params.value(QStringLiteral("folder_id")));
		if (!folderId || *folderId < 0 || *folderId > INT_MAX) {
			complete({}, QStringLiteral("PINNED_DIALOGS_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetPinnedDialogs(
			MTP_int(int(*folderId))
		)).done([complete](const MTPmessages_PeerDialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageReactionsList")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("id")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto offsetValue = params.value(QStringLiteral("offset"));
		const auto offset = offsetValue.toString();
		const auto reactionValue = params.value(QStringLiteral("reaction"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !limit
			|| *limit < 1 || *limit > 100 || !offsetValue.isString()
			|| (!reactionValue.isNull() && !reactionValue.isObject())
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_REACTIONS_LIST_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		using Flag = MTPmessages_getMessageReactionsList::Flag;
		auto reaction = MTPReaction(MTP_reactionEmpty());
		auto hasReaction = false;
		if (reactionValue.isObject()) {
			const auto object = reactionValue.toObject();
			const auto reactionKind = object.value(QStringLiteral("kind")).toString();
			if (reactionKind == QStringLiteral("emoji")) {
				const auto emoticonValue = object.value(QStringLiteral("emoticon"));
				const auto emoticon = emoticonValue.toString();
				if (!emoticonValue.isString() || emoticon.isEmpty()) {
					complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
					return;
				}
				hasReaction = true;
				reaction = MTP_reactionEmoji(MTP_string(emoticon));
			} else if (reactionKind == QStringLiteral("custom_emoji")) {
				bool documentIdValid = false;
				const auto documentId = object.value(QStringLiteral("document_id"))
					.toString().toLongLong(&documentIdValid);
				if (!documentIdValid || documentId <= 0) {
					complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
					return;
				}
				hasReaction = true;
				reaction = MTP_reactionCustomEmoji(MTP_long(documentId));
			} else if (reactionKind == QStringLiteral("paid")) {
				hasReaction = true;
				reaction = MTP_reactionPaid();
			} else {
				complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
				return;
			}
		}
		const auto flags = Flag(0)
			| (hasReaction ? Flag::f_reaction : Flag(0))
			| (!offset.isEmpty() ? Flag::f_offset : Flag(0));
		session->api().request(MTPmessages_GetMessageReactionsList(
			MTP_flags(flags),
			inputPeer,
			MTP_int(int(*messageId)),
			reaction,
			MTP_string(offset),
			MTP_int(int(*limit))
		)).done([complete](const MTPmessages_MessageReactionsList &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageReadParticipants")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("READ_PARTICIPANTS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessageReadParticipants(
			inputPeer,
			MTP_int(int(*messageId))
		)).done([complete](const MTPVector<MTPReadParticipantDate> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessagesViews")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		const auto increment = params.value(QStringLiteral("increment"));
		if (!peerId || *peerId <= 0 || !peerHashValid
			|| values.isEmpty() || values.size() > 100
			|| !increment.isBool()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_VIEWS_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_VIEWS_PARAMS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessagesViews(
			inputPeer,
			MTP_vector<MTPint>(std::move(ids)),
			MTP_bool(increment.toBool())
		)).done([complete](const MTPmessages_MessageViews &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getAvailableReactions")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash || *hash < INT_MIN || *hash > INT_MAX) {
			complete({}, QStringLiteral("AVAILABLE_REACTIONS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetAvailableReactions(
			MTP_int(int(*hash))
		)).done([complete](const MTPmessages_AvailableReactions &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendReaction")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto reactionValues = params.value(QStringLiteral("reaction")).toArray();
		const auto bigValue = params.value(QStringLiteral("big"));
		const auto addToRecentValue = params.value(QStringLiteral("add_to_recent"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !bigValue.isBool()
			|| !addToRecentValue.isBool() || reactionValues.size() > 3
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_REACTION_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto reactions = QVector<MTPReaction>();
		reactions.reserve(reactionValues.size());
		for (const auto &value : reactionValues) {
			if (!value.isObject()) {
				complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
				return;
			}
			const auto object = value.toObject();
			const auto reactionKind = object.value(QStringLiteral("kind")).toString();
			if (reactionKind == QStringLiteral("emoji")) {
				const auto emoticonValue = object.value(QStringLiteral("emoticon"));
				const auto emoticon = emoticonValue.toString();
				if (!emoticonValue.isString() || emoticon.isEmpty()) {
					complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
					return;
				}
				reactions.push_back(MTP_reactionEmoji(MTP_string(emoticon)));
			} else if (reactionKind == QStringLiteral("custom_emoji")) {
				bool documentIdValid = false;
				const auto documentId = object.value(QStringLiteral("document_id"))
					.toString().toLongLong(&documentIdValid);
				if (!documentIdValid || documentId <= 0) {
					complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
					return;
				}
				reactions.push_back(MTP_reactionCustomEmoji(MTP_long(documentId)));
			} else if (reactionKind == QStringLiteral("paid")) {
				reactions.push_back(MTP_reactionPaid());
			} else {
				complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
				return;
			}
		}
		using Flag = MTPmessages_SendReaction::Flag;
		const auto flags = (reactions.isEmpty() ? Flag(0) : Flag::f_reaction)
			| (bigValue.toBool() ? Flag::f_big : Flag(0))
			| (addToRecentValue.toBool() ? Flag::f_add_to_recent : Flag(0));
		session->api().request(MTPmessages_SendReaction(
			MTP_flags(flags),
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_vector<MTPReaction>(std::move(reactions))
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPollResults")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		bool pollHashValid = false;
		const auto pollHash = params.value(QStringLiteral("poll_hash"))
			.toString().toLongLong(&pollHashValid);
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !pollHashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("POLL_RESULTS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetPollResults(
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_long(pollHash)
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getMessages")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto accessHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!channelId || *channelId <= 0 || !hashValid
			|| values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("CHANNEL_MESSAGES_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputMessage>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("CHANNEL_MESSAGES_PARAMS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputMessageID(MTP_int(int(*id))));
		}
		session->api().request(MTPchannels_GetMessages(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash)),
			MTP_vector<MTPInputMessage>(std::move(ids))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputMessage>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputMessageID(MTP_int(int(*id))));
		}
		session->api().request(MTPmessages_GetMessages(
			MTP_vector<MTPInputMessage>(std::move(ids))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getChats")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("CHAT_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPlong>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0) {
				complete({}, QStringLiteral("CHAT_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_long(*id));
		}
		session->api().request(MTPmessages_GetChats(
			MTP_vector<MTPlong>(std::move(ids))
		)).done([complete](const MTPmessages_Chats &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("users.getFullUser")) {
		const auto user = params.value(QStringLiteral("id")).toObject();
		const auto kind = user.value(QStringLiteral("kind")).toString();
		MTPInputUser inputUser;
		if (kind == QStringLiteral("self")) {
			inputUser = MTP_inputUserSelf();
		} else {
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (kind != QStringLiteral("user") || !userId || *userId <= 0
				|| !hashValid) {
				complete({}, QStringLiteral("USER_ID_INVALID"));
				return;
			}
			inputUser = MTP_inputUser(MTP_long(*userId), MTP_long(accessHash));
		}
		session->api().request(MTPusers_GetFullUser(
			std::move(inputUser)
		)).done([complete](const MTPusers_UserFull &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("users.getUsers")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("USER_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputUser>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto user = value.toObject();
			const auto kind = user.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("self")) {
				ids.push_back(MTP_inputUserSelf());
				continue;
			}
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (kind != QStringLiteral("user") || !userId || *userId <= 0
				|| !hashValid) {
				complete({}, QStringLiteral("USER_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputUser(MTP_long(*userId), MTP_long(accessHash)));
		}
		session->api().request(MTPusers_GetUsers(
			MTP_vector<MTPInputUser>(std::move(ids))
		)).done([complete](const MTPVector<MTPUser> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getHistory")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("PEER_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto offsetId = intParam("offset_id");
		const auto offsetDate = intParam("offset_date");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!offsetId || !offsetDate || !addOffset || !limit || !maxId || !minId
			|| *limit < 1 || *limit > 100 || !requestHashValid) {
			complete({}, QStringLiteral("HISTORY_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetHistory(
			peerInput,
			MTP_int(*offsetId),
			MTP_int(*offsetDate),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("upload.getFile")) {
		const auto location = params.value(QStringLiteral("location")).toObject();
		const auto id = SafeJsonInteger(location.value(QStringLiteral("id")));
		bool hashValid = false;
		const auto accessHash = location.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto encodedReference = location.value(QStringLiteral("file_reference"));
		const auto thumbSize = location.value(QStringLiteral("thumb_size"));
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		if (location.value(QStringLiteral("kind")).toString() != QStringLiteral("document")
			|| !id || *id <= 0 || !hashValid || !encodedReference.isString()
			|| !thumbSize.isString() || !offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 4096 || *limit > 1024 * 1024
			|| *offset % 1024 || *limit % 1024) {
			complete({}, QStringLiteral("FILE_PARAMS_INVALID"));
			return;
		}
		const auto encoded = encodedReference.toString().toLatin1();
		const auto fileReference = QByteArray::fromBase64(encoded);
		if (fileReference.toBase64() != encoded) {
			complete({}, QStringLiteral("FILE_REFERENCE_INVALID"));
			return;
		}
		session->api().request(MTPupload_GetFile(
			MTP_flags(MTPupload_GetFile::Flag()),
			MTP_inputDocumentFileLocation(MTP_long(*id), MTP_long(accessHash),
				MTP_bytes(fileReference), MTP_string(thumbSize.toString())),
			MTP_long(*offset),
			MTP_int(int(*limit))
		)).done([complete](const MTPupload_File &result) {
			result.match([&](const MTPDupload_file &data) {
				complete(QJsonObject{{QStringLiteral("kind"), QStringLiteral("file")},
					{QStringLiteral("bytes"), QJsonObject{
						{QStringLiteral("__bytes__"), QString::fromLatin1(
							data.vbytes().v.toBase64())}}}});
			}, [&](const MTPDupload_fileCdnRedirect &) {
				complete({}, QStringLiteral("FILE_CDN_REDIRECT_UNSUPPORTED"));
			});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.search")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto query = params.value(QStringLiteral("q"));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid || !query.isString()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEARCH_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto minDate = intParam("min_date");
		const auto maxDate = intParam("max_date");
		const auto offsetId = intParam("offset_id");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!minDate || !maxDate || !offsetId || !addOffset || !limit
			|| !maxId || !minId || *limit < 1 || *limit > 100
			|| !requestHashValid) {
			complete({}, QStringLiteral("SEARCH_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_Search(
			MTP_flags(0),
			peerInput,
			MTP_string(query.toString()),
			MTP_inputPeerEmpty(), // from_id
			MTP_inputPeerEmpty(), // saved_peer_id
			MTP_vector<MTPReaction>(), // saved_reaction
			MTP_int(0), // top_msg_id
			MTP_inputMessagesFilterEmpty(),
			MTP_int(*minDate),
			MTP_int(*maxDate),
			MTP_int(*offsetId),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getReplies")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("PEER_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto rootId = intParam("msg_id");
		const auto offsetId = intParam("offset_id");
		const auto offsetDate = intParam("offset_date");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!rootId || *rootId <= 0 || !offsetId || !offsetDate || !addOffset
			|| !limit || !maxId || !minId || *limit < 1 || *limit > 100
			|| !requestHashValid) {
			complete({}, QStringLiteral("REPLIES_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetReplies(
			peerInput,
			MTP_int(*rootId),
			MTP_int(*offsetId),
			MTP_int(*offsetDate),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDialogs")) {
		const auto peer = params.value(QStringLiteral("offset_peer")).toObject();
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		auto offsetPeer = MTP_inputPeerEmpty();
		if (kind == QStringLiteral("user") && peerId && *peerId > 0 && hashValid) {
			offsetPeer = MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind == QStringLiteral("chat") && peerId && *peerId > 0) {
			offsetPeer = MTP_inputPeerChat(MTP_long(*peerId));
		} else if (kind == QStringLiteral("channel") && peerId && *peerId > 0 && hashValid) {
			offsetPeer = MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind != QStringLiteral("empty")) {
			complete({}, QStringLiteral("OFFSET_PEER_INVALID"));
			return;
		}
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto folderId = intParam("folder_id");
		const auto offsetDate = intParam("offset_date");
		const auto offsetId = intParam("offset_id");
		const auto limit = intParam("limit", 100);
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!folderId || !offsetDate || !offsetId || !limit
			|| *folderId < 0 || *limit < 1 || *limit > 100
			|| !requestHashValid) {
			complete({}, QStringLiteral("DIALOGS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPmessages_GetDialogs::Flag;
		session->api().request(MTPmessages_GetDialogs(
			MTP_flags(Flag::f_folder_id),
			MTP_int(*folderId),
			MTP_int(*offsetDate),
			MTP_int(*offsetId),
			offsetPeer,
			MTP_int(*limit),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Dialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPeerDialogs")) {
		const auto values = params.value(QStringLiteral("peers")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
			return;
		}
		auto peers = QVector<MTPInputDialogPeer>();
		peers.reserve(values.size());
		for (const auto &value : values) {
			const auto dialogPeer = value.toObject();
			const auto kind = dialogPeer.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("folder")) {
				const auto folderId = SafeJsonInteger(
					dialogPeer.value(QStringLiteral("folder_id")));
				if (!folderId || *folderId < 0 || *folderId > INT_MAX) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				peers.push_back(MTP_inputDialogPeerFolder(MTP_int(int(*folderId))));
			} else if (kind == QStringLiteral("community")) {
				const auto community = dialogPeer;
				const auto channelId = SafeJsonInteger(
					community.value(QStringLiteral("channel_id")));
				bool hashValid = false;
				const auto accessHash = community.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				if (!channelId || *channelId <= 0 || !hashValid) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				peers.push_back(MTP_inputDialogPeerCommunity(
					MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash))));
			} else if (kind == QStringLiteral("peer")) {
				const auto peer = dialogPeer.value(QStringLiteral("peer")).toObject();
				const auto peerKind = peer.value(QStringLiteral("kind")).toString();
				if (peerKind == QStringLiteral("self")) {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerSelf()));
					continue;
				}
				const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
				bool hashValid = false;
				const auto accessHash = peer.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				if (!peerId || *peerId <= 0
					|| (peerKind != QStringLiteral("chat") && !hashValid)
					|| (peerKind != QStringLiteral("user")
						&& peerKind != QStringLiteral("chat")
						&& peerKind != QStringLiteral("channel"))) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				if (peerKind == QStringLiteral("user")) {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerUser(
						MTP_long(*peerId), MTP_long(accessHash))));
				} else if (peerKind == QStringLiteral("chat")) {
					peers.push_back(MTP_inputDialogPeer(
						MTP_inputPeerChat(MTP_long(*peerId))));
				} else {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerChannel(
						MTP_long(*peerId), MTP_long(accessHash))));
				}
		} else {
			complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
			return;
		}
		}
		session->api().request(MTPmessages_GetPeerDialogs(
			MTP_vector(std::move(peers))
		)).done([complete](const MTPmessages_PeerDialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendMessage")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto message = params.value(QStringLiteral("message"));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		bool randomIdValid = false;
		const auto randomId = params.value(QStringLiteral("random_id"))
			.toString().toLongLong(&randomIdValid);
		if (!peerId || *peerId <= 0 || !hashValid || !message.isString()
			|| message.toString().isEmpty() || !randomIdValid || !randomId
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_MESSAGE_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		auto replyTo = MTPInputReplyTo();
		auto sendFlags = MTPmessages_sendMessage::Flags();
		auto textWithTags = TextWithTags();
		textWithTags.text = message.toString();
		const auto entityValues = params.value(QStringLiteral("entities"));
		if (!entityValues.isUndefined() && !entityValues.isArray()) {
			complete({}, QStringLiteral("MESSAGE_ENTITIES_INVALID"));
			return;
		}
		if (!AppendTextEntities(textWithTags, entityValues.toArray())) {
			complete({}, QStringLiteral("MESSAGE_ENTITIES_INVALID"));
			return;
		}
		const auto entities = Api::EntitiesToMTP(session,
			TextUtilities::ConvertTextTagsToEntities(textWithTags.tags),
			Api::ConvertOption::SkipLocal);
		if (!entities.v.isEmpty()) {
			sendFlags |= MTPmessages_sendMessage::Flag::f_entities;
		}
		const auto markupValue = params.value(QStringLiteral("reply_markup"));
		auto replyMarkup = parseReplyMarkup(markupValue);
		if (!replyMarkup) {
			complete({}, QStringLiteral("REPLY_MARKUP_INVALID"));
			return;
		}
		if (!markupValue.isUndefined()) {
			sendFlags |= MTPmessages_sendMessage::Flag::f_reply_markup;
		}
		const auto replyValue = params.value(QStringLiteral("reply_to_msg_id"));
		if (!replyValue.isUndefined()) {
			const auto replyId = SafeJsonInteger(replyValue);
			const auto topId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
			if (!replyId || *replyId <= 0 || !topId || *topId < 0
				|| *replyId > INT_MAX || *topId > INT_MAX) {
				complete({}, QStringLiteral("REPLY_PARAMS_INVALID"));
				return;
			}
			replyTo = MTP_inputReplyToMessage(
				MTP_flags(0), MTP_int(int(*replyId)), MTP_int(int(*topId)),
				MTPInputPeer(), MTP_string(QString()),
				MTPVector<MTPMessageEntity>(), MTP_int(0), MTPInputPeer(),
				MTP_int(0), MTP_bytes(QByteArray()), MTPVector<MTPRichText>());
			sendFlags |= MTPmessages_sendMessage::Flag::f_reply_to;
		}
		session->api().request(MTPmessages_SendMessage(
			MTP_flags(sendFlags),
			peerInput,
			replyTo,
			MTP_string(message.toString()),
			MTP_long(randomId),
			*replyMarkup,
			entities,
			MTP_int(0), MTP_int(0), MTP_inputPeerEmpty(),
			MTPInputQuickReplyShortcut(), MTP_long(0), MTP_long(0),
			MTPSuggestedPost(), MTPInputRichMessage()
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendMedia")
		|| method == QStringLiteral("messages.sendMultiMedia")) {
		const auto parsePeer = [](const QJsonObject &peer)
			-> std::optional<MTPInputPeer> {
			const auto id = SafeJsonInteger(peer.value(QStringLiteral("id")));
			const auto kind = peer.value(QStringLiteral("kind")).toString();
			bool hashValid = false;
			const auto hash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0) return std::nullopt;
			if (kind == QStringLiteral("user") && hashValid) {
				return MTP_inputPeerUser(MTP_long(*id), MTP_long(hash));
			} else if (kind == QStringLiteral("chat")) {
				return MTP_inputPeerChat(MTP_long(*id));
			} else if (kind == QStringLiteral("channel") && hashValid) {
				return MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash));
			}
			return std::nullopt;
		};
		const auto parseMedia = [](const QJsonObject &media)
			-> std::optional<MTPInputMedia> {
			const auto kind = media.value(QStringLiteral("kind")).toString();
			const auto id = SafeJsonInteger(media.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto hash = media.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			const auto reference = media.value(QStringLiteral("file_reference"));
			const auto spoiler = media.value(QStringLiteral("spoiler"));
			if (!id || *id <= 0 || !hashValid || !reference.isString()
				|| !spoiler.isBool()) {
				return std::nullopt;
			}
			const auto encoded = reference.toString().toLatin1();
			const auto decoded = QByteArray::fromBase64(encoded);
			if (decoded.toBase64() != encoded) return std::nullopt;
			if (kind == QStringLiteral("photo")) {
				auto flags = MTPDinputMediaPhoto::Flags();
				if (spoiler.toBool()) {
					flags |= MTPDinputMediaPhoto::Flag::f_spoiler;
				}
				return MTP_inputMediaPhoto(
					MTP_flags(flags),
					MTP_inputPhoto(MTP_long(*id), MTP_long(hash),
						MTP_bytes(decoded)),
					MTPint(),
					MTPInputDocument());
			} else if (kind == QStringLiteral("document")) {
				auto flags = MTPDinputMediaDocument::Flags();
				if (spoiler.toBool()) {
					flags |= MTPDinputMediaDocument::Flag::f_spoiler;
				}
				return MTP_inputMediaDocument(
					MTP_flags(flags),
					MTP_inputDocument(MTP_long(*id), MTP_long(hash),
						MTP_bytes(decoded)),
					MTPInputPhoto(), MTPint(), MTPint(), MTPstring());
			}
			return std::nullopt;
		};
		const auto peer = parsePeer(params.value(QStringLiteral("peer")).toObject());
		const auto replyValue = params.value(QStringLiteral("reply_to"));
		const auto reply = replyValue.toObject();
		const auto replyId = SafeJsonInteger(reply.value(QStringLiteral("message_id")));
		const auto topId = SafeJsonInteger(reply.value(QStringLiteral("top_id")));
		if (!peer || (!replyValue.isUndefined()
				&& (!replyValue.isObject() || !replyId || *replyId <= 0
					|| !topId || *topId < 0 || *topId > INT_MAX))) {
			complete({}, QStringLiteral("MEDIA_REQUEST_PARAMS_INVALID"));
			return;
		}
		auto replyTo = MTPInputReplyTo();
		auto sendFlags = MTPmessages_sendMedia::Flags();
		if (!replyValue.isUndefined()) {
			auto replyFlags = MTPDinputReplyToMessage::Flags();
			if (*topId) replyFlags |= MTPDinputReplyToMessage::Flag::f_top_msg_id;
			replyTo = MTP_inputReplyToMessage(
				MTP_flags(replyFlags), MTP_int(int(*replyId)), MTP_int(int(*topId)),
				MTPInputPeer(), MTPstring(), MTPVector<MTPMessageEntity>(),
				MTPint(), MTPInputPeer(), MTPint(), MTP_bytes(QByteArray()),
				MTPVector<MTPRichText>());
			sendFlags |= MTPmessages_sendMedia::Flag::f_reply_to;
		}
		const auto makeEntities = [session](
				const QJsonValue &value,
				const QString &message)
			-> std::optional<MTPVector<MTPMessageEntity>> {
			if (!value.isUndefined() && !value.isArray()) return std::nullopt;
			auto text = TextWithTags();
			text.text = message;
			if (!AppendTextEntities(text, value.toArray())) return std::nullopt;
			return Api::EntitiesToMTP(session,
				TextUtilities::ConvertTextTagsToEntities(text.tags),
				Api::ConvertOption::SkipLocal);
		};
		const auto encodeResult = [complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		if (method == QStringLiteral("messages.sendMedia")) {
			const auto media = parseMedia(
				params.value(QStringLiteral("media")).toObject());
			const auto message = params.value(QStringLiteral("message"));
			bool randomValid = false;
			const auto randomId = params.value(QStringLiteral("random_id"))
				.toString().toLongLong(&randomValid);
			const auto entities = makeEntities(
				params.value(QStringLiteral("entities")), message.toString());
			if (!media || !message.isString() || !randomValid || !randomId
				|| !entities) {
				complete({}, QStringLiteral("SEND_MEDIA_PARAMS_INVALID"));
				return;
			}
			if (!entities->v.isEmpty()) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_entities;
			}
			const auto markupValue = params.value(QStringLiteral("reply_markup"));
			const auto replyMarkup = parseReplyMarkup(markupValue);
			if (!replyMarkup) {
				complete({}, QStringLiteral("REPLY_MARKUP_INVALID"));
				return;
			}
			if (!markupValue.isUndefined()) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_reply_markup;
			}
			session->api().request(MTPmessages_SendMedia(
				MTP_flags(sendFlags), *peer, replyTo, *media,
				MTP_string(message.toString()), MTP_long(randomId), *replyMarkup,
				*entities, MTPint(), MTPint(), MTP_inputPeerEmpty(),
				MTPInputQuickReplyShortcut(), MTPlong(), MTPlong(), MTPSuggestedPost()
			)).done(encodeResult).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		} else {
			if (!params.value(QStringLiteral("reply_markup")).isUndefined()) {
				complete({}, QStringLiteral("MULTI_MEDIA_REPLY_MARKUP_UNSUPPORTED"));
				return;
			}
			const auto values = params.value(QStringLiteral("multi_media")).toArray();
			if (values.isEmpty() || values.size() > 10) {
				complete({}, QStringLiteral("MULTI_MEDIA_PARAMS_INVALID"));
				return;
			}
			auto items = QVector<MTPInputSingleMedia>();
			for (const auto &value : values) {
				const auto item = value.toObject();
				const auto media = parseMedia(
					item.value(QStringLiteral("media")).toObject());
				const auto message = item.value(QStringLiteral("message"));
				bool randomValid = false;
				const auto randomId = item.value(QStringLiteral("random_id"))
					.toString().toLongLong(&randomValid);
				const auto entities = makeEntities(
					item.value(QStringLiteral("entities")), message.toString());
				if (!media || !message.isString() || !randomValid || !randomId
					|| !entities) {
					complete({}, QStringLiteral("MULTI_MEDIA_ITEM_INVALID"));
					return;
				}
				auto flags = MTPDinputSingleMedia::Flags();
				if (!entities->v.isEmpty()) {
					flags |= MTPDinputSingleMedia::Flag::f_entities;
				}
				items.push_back(MTP_inputSingleMedia(MTP_flags(flags), *media,
					MTP_long(randomId), MTP_string(message.toString()), *entities));
			}
			auto flags = MTPmessages_sendMultiMedia::Flags();
			if (!replyValue.isUndefined()) {
				flags |= MTPmessages_sendMultiMedia::Flag::f_reply_to;
			}
			session->api().request(MTPmessages_SendMultiMedia(
				MTP_flags(flags), *peer, replyTo,
				MTP_vector(std::move(items)), MTPint(), MTP_inputPeerEmpty(),
				MTPInputQuickReplyShortcut(), MTPlong(), MTPlong()
			)).done(encodeResult).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		}
	} else if (method == QStringLiteral("messages.forwardMessages")) {
		const auto parsePeer = [](const QJsonObject &peer)
			-> std::optional<MTPInputPeer> {
			const auto id = SafeJsonInteger(peer.value(QStringLiteral("id")));
			const auto kind = peer.value(QStringLiteral("kind")).toString();
			bool hashValid = false;
			const auto hash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0) return std::nullopt;
			if (kind == QStringLiteral("user") && hashValid) {
				return MTP_inputPeerUser(MTP_long(*id), MTP_long(hash));
			} else if (kind == QStringLiteral("chat")) {
				return MTP_inputPeerChat(MTP_long(*id));
			} else if (kind == QStringLiteral("channel") && hashValid) {
				return MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash));
			}
			return std::nullopt;
		};
		const auto fromPeer = parsePeer(
			params.value(QStringLiteral("from_peer")).toObject());
		const auto toPeer = parsePeer(
			params.value(QStringLiteral("to_peer")).toObject());
		const auto idValues = params.value(QStringLiteral("id")).toArray();
		const auto randomValues = params.value(QStringLiteral("random_id")).toArray();
		const auto topId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto dropAuthor = params.value(QStringLiteral("drop_author"));
		const auto dropCaptions = params.value(QStringLiteral("drop_media_captions"));
		if (!fromPeer || !toPeer || idValues.isEmpty() || idValues.size() > 100
			|| randomValues.size() != idValues.size() || !topId || *topId < 0
			|| *topId > INT_MAX || !dropAuthor.isBool() || !dropCaptions.isBool()) {
			complete({}, QStringLiteral("FORWARD_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		auto randomIds = QVector<MTPlong>();
		ids.reserve(idValues.size());
		randomIds.reserve(randomValues.size());
		for (const auto &value : idValues) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		for (const auto &value : randomValues) {
			bool valid = false;
			const auto id = value.toString().toLongLong(&valid);
			if (!valid || !id) {
				complete({}, QStringLiteral("RANDOM_IDS_INVALID"));
				return;
			}
			randomIds.push_back(MTP_long(id));
		}
		using Flag = MTPmessages_forwardMessages::Flag;
		auto flags = MTPmessages_forwardMessages::Flags();
		if (*topId) flags |= Flag::f_top_msg_id;
		if (dropAuthor.toBool()) flags |= Flag::f_drop_author;
		if (dropCaptions.toBool()) flags |= Flag::f_drop_media_captions;
		session->api().request(MTPmessages_ForwardMessages(
			MTP_flags(flags),
			*fromPeer,
			MTP_vector<MTPint>(std::move(ids)),
			MTP_vector<MTPlong>(std::move(randomIds)),
			*toPeer,
			MTP_int(int(*topId)),
			MTPInputReplyTo(),
			MTP_int(0), MTP_int(0), MTP_inputPeerEmpty(),
			MTPInputQuickReplyShortcut(), MTP_long(0), MTP_int(0),
			MTP_long(0), MTPSuggestedPost()
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100
			|| !params.value(QStringLiteral("revoke")).isBool()) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		using Flag = MTPmessages_DeleteMessages::Flag;
		const auto flags = params.value(QStringLiteral("revoke")).toBool()
			? MTP_flags(Flag::f_revoke)
			: MTP_flags(Flag(0));
		session->api().request(MTPmessages_DeleteMessages(
			flags, MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.deleteMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto accessHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (values.isEmpty() || values.size() > 100
			|| !channelId || *channelId <= 0 || !hashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPchannels_DeleteMessages(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash)),
			MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getParticipant")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool channelHashValid = false;
		const auto channelHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&channelHashValid);
		const auto participant = params.value(QStringLiteral("participant")).toObject();
		const auto participantKind = participant.value(QStringLiteral("kind")).toString();
		auto participantInput = MTPInputPeer();
		if (participantKind == QStringLiteral("self")) {
			participantInput = MTP_inputPeerSelf();
		} else if (participantKind == QStringLiteral("user")) {
			const auto participantId = SafeJsonInteger(
				participant.value(QStringLiteral("id")));
			bool participantHashValid = false;
			const auto participantHash = participant.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&participantHashValid);
			if (!participantId || *participantId <= 0 || !participantHashValid) {
				complete({}, QStringLiteral("PARTICIPANT_INVALID"));
				return;
			}
			participantInput = MTP_inputPeerUser(
				MTP_long(*participantId), MTP_long(participantHash));
		} else {
			complete({}, QStringLiteral("PARTICIPANT_INVALID"));
			return;
		}
		if (!channelId || *channelId <= 0 || !channelHashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		session->api().request(MTPchannels_GetParticipant(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(channelHash)),
			participantInput
		)).done([complete](const MTPchannels_ChannelParticipant &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getParticipants")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool channelHashValid = false;
		const auto channelHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&channelHashValid);
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!channelId || *channelId <= 0 || !channelHashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		if (!offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 1 || *limit > 200 || !hashValid) {
			complete({}, QStringLiteral("PARTICIPANTS_PARAMS_INVALID"));
			return;
		}
		const auto filter = params.value(QStringLiteral("filter")).toObject();
		const auto filterKind = filter.value(QStringLiteral("kind")).toString();
		const auto query = filter.value(QStringLiteral("q"));
		const auto completeParticipants = [complete](
				const MTPchannels_ChannelParticipants &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		const auto send = [&](auto participantsFilter) {
			session->api().request(MTPchannels_GetParticipants(
				MTP_inputChannel(MTP_long(*channelId), MTP_long(channelHash)),
				participantsFilter,
				MTP_int(int(*offset)),
				MTP_int(int(*limit)),
				MTP_long(hash)
			)).done(completeParticipants).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		};
		if (filterKind == QStringLiteral("recent")) {
			send(MTP_channelParticipantsRecent());
		} else if (filterKind == QStringLiteral("admins")) {
			send(MTP_channelParticipantsAdmins());
		} else if (filterKind == QStringLiteral("bots")) {
			send(MTP_channelParticipantsBots());
		} else if (filterKind == QStringLiteral("contacts")) {
			if (!query.isString()) {
				complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
				return;
			}
			send(MTP_channelParticipantsContacts(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("mentions")) {
			auto flags = MTPDchannelParticipantsMentions::Flags();
			auto queryText = QString();
			if (!query.isUndefined()) {
				if (!query.isString()) {
					complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
					return;
				}
				flags |= MTPDchannelParticipantsMentions::Flag::f_q;
				queryText = query.toString();
			}
			auto topMessageId = 0;
			const auto topMessageIdValue = filter.value(QStringLiteral("top_msg_id"));
			if (!topMessageIdValue.isUndefined()) {
				const auto parsed = SafeJsonInteger(topMessageIdValue);
				if (!parsed || *parsed < 0 || *parsed > INT_MAX) {
					complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
					return;
				}
				flags |= MTPDchannelParticipantsMentions::Flag::f_top_msg_id;
				topMessageId = int(*parsed);
			}
			send(MTP_channelParticipantsMentions(
				MTP_flags(flags),
				MTP_string(queryText),
				MTP_int(topMessageId)));
		} else if (!query.isString()) {
			complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
		} else if (filterKind == QStringLiteral("search")) {
			send(MTP_channelParticipantsSearch(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("banned")) {
			send(MTP_channelParticipantsBanned(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("kicked")) {
			send(MTP_channelParticipantsKicked(MTP_string(query.toString())));
		} else {
			complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
		}
	} else {
		complete({}, QStringLiteral("REQUEST_UNSUPPORTED"));
	}
}

void ApplyOpenUsernameEffect(const QJsonObject &effect) {
	const auto usernameValue = effect.value(QStringLiteral("username"));
	const auto openType = SafeJsonInteger(
		effect.value(QStringLiteral("open_type")));
	if (!usernameValue.isString() || usernameValue.toString().trimmed().isEmpty()
		|| !openType || *openType < 0 || *openType > 3) {
		return;
	}
	const auto window = Core::App().activeWindow();
	const auto navigation = window ? window->sessionController() : nullptr;
	if (!navigation) {
		return;
	}
	const auto username = usernameValue.toString().trimmed();
	const auto resolveType = (*openType == 0)
		? Window::ResolveType::Profile
		: Window::ResolveType::Default;
	navigation->showPeerByLink(Window::PeerByLinkInfo{
		.usernameOrId = username.startsWith(QChar('@'))
			? username.mid(1)
			: username,
		.resolveType = resolveType,
	});
}

void ApplyProxySettingsEffect(const QJsonObject &effect) {
	const auto parseProxy = [](const QJsonValue &value)
		-> std::optional<MTP::ProxyData> {
		if (!value.isObject()) return std::nullopt;
		const auto object = value.toObject();
		const auto type = object.value(QStringLiteral("type"));
		const auto host = object.value(QStringLiteral("host"));
		const auto port = SafeJsonInteger(object.value(QStringLiteral("port")));
		const auto user = object.value(QStringLiteral("user"));
		const auto password = object.value(QStringLiteral("password"));
		if (!type.isString() || !host.isString() || host.toString().isEmpty()
			|| host.toString().size() > 2048 || !port || *port < 1
			|| *port > 65535
			|| (!user.isUndefined() && !user.isString())
			|| (!password.isUndefined() && !password.isString())) {
			return std::nullopt;
		}
		auto proxy = MTP::ProxyData();
		const auto name = type.toString();
		if (name == QStringLiteral("mtproto")) {
			proxy.type = MTP::ProxyData::Type::Mtproto;
		} else if (name == QStringLiteral("socks5")) {
			proxy.type = MTP::ProxyData::Type::Socks5;
		} else if (name == QStringLiteral("http")) {
			proxy.type = MTP::ProxyData::Type::Http;
		} else if (name == QStringLiteral("web")) {
			proxy.type = MTP::ProxyData::Type::Web;
		} else {
			return std::nullopt;
		}
		if (proxy.type == MTP::ProxyData::Type::Web) {
			proxy.setWebAddress(host.toString());
		} else {
			proxy.host = host.toString();
			proxy.user = user.toString();
			proxy.password = password.toString();
		}
		proxy.port = uint32(*port);
		return proxy;
	};
	const auto completeProxy = [](MTP::ProxyData proxy,
			const std::vector<MTP::ProxyData> &previous)
		-> std::optional<MTP::ProxyData> {
		const auto found = std::find_if(previous.begin(), previous.end(),
			[&](const auto &item) {
				const auto sameAddress = (item.type == MTP::ProxyData::Type::Web)
					? item.webAddress() == proxy.webAddress()
					: item.host == proxy.host;
				return item.type == proxy.type && sameAddress
					&& item.port == proxy.port;
			});
		if (found != previous.end()) {
			if (proxy.user.isEmpty()) proxy.user = found->user;
			if (proxy.password.isEmpty()) proxy.password = found->password;
		}
		return proxy.valid()
			? std::optional<MTP::ProxyData>(std::move(proxy))
			: std::nullopt;
	};

	auto &settings = Core::App().settings().proxy();
	const auto previous = settings.list();
	auto parsedList = std::optional<std::vector<MTP::ProxyData>>();
	if (effect.contains(QStringLiteral("proxy_list"))) {
		const auto values = effect.value(QStringLiteral("proxy_list"));
		if (!values.isArray() || values.toArray().size() > 500) return;
		auto list = std::vector<MTP::ProxyData>();
		for (const auto &value : values.toArray()) {
			const auto parsed = parseProxy(value);
			if (!parsed) return;
			const auto complete = completeProxy(*parsed, previous);
			if (!complete) return;
			if (std::find(list.begin(), list.end(), *complete) == list.end()) {
				list.push_back(*complete);
			}
		}
		parsedList = std::move(list);
	}
	auto rotation = std::optional<bool>();
	if (effect.contains(QStringLiteral("rotation_enabled"))) {
		const auto value = effect.value(QStringLiteral("rotation_enabled"));
		if (!value.isBool()) return;
		rotation = value.toBool();
	}
	auto selected = std::optional<MTP::ProxyData>();
	auto mode = settings.settings();
	if (effect.contains(QStringLiteral("selected"))) {
		const auto value = effect.value(QStringLiteral("selected"));
		auto proxy = MTP::ProxyData();
		if (!value.isNull()) {
			const auto parsed = parseProxy(value);
			if (!parsed) return;
			const auto complete = completeProxy(*parsed, previous);
			if (!complete) return;
			proxy = *complete;
		}
		if (effect.contains(QStringLiteral("enabled"))) {
			const auto enabled = effect.value(QStringLiteral("enabled"));
			if (!enabled.isBool() || (enabled.toBool()
					&& proxy.type == MTP::ProxyData::Type::None)) {
				return;
			}
			mode = enabled.toBool()
				? MTP::ProxyData::Settings::Enabled
				: MTP::ProxyData::Settings::Disabled;
		}
		selected = proxy;
	} else if (effect.contains(QStringLiteral("enabled"))) {
		const auto enabled = effect.value(QStringLiteral("enabled"));
		if (!enabled.isBool() || (enabled.toBool()
				&& settings.selected().type == MTP::ProxyData::Type::None)) {
			return;
		}
		mode = enabled.toBool()
			? MTP::ProxyData::Settings::Enabled
			: MTP::ProxyData::Settings::Disabled;
	}
	if (parsedList) {
		settings.setList(std::move(*parsedList));
		const auto current = settings.selected();
		if (!selected && current.type != MTP::ProxyData::Type::None
			&& std::find(settings.list().begin(), settings.list().end(), current)
				== settings.list().end()) {
			if (settings.isEnabled()) {
				Core::App().setCurrentProxy(
					MTP::ProxyData(), MTP::ProxyData::Settings::System);
			} else {
				settings.setSelected(MTP::ProxyData());
			}
		}
	}
	if (rotation) settings.setProxyRotationEnabled(*rotation);
	if (selected) Core::App().setCurrentProxy(*selected, mode);
	else if (effect.contains(QStringLiteral("enabled"))) {
		Core::App().setCurrentProxy(settings.selected(), mode);
	}
	Local::writeSettings();
}

void ApplySendMessageEffect(const QJsonObject &effect) {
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
	message.textWithTags.text = textValue.toString();
	if (!AppendTextEntities(message.textWithTags,
		effect.value(QStringLiteral("entities")).toArray())) {
		return;
	}
	const auto searchLinks = effect.value(QStringLiteral("searchLinks"));
	if (!searchLinks.isUndefined()) {
		if (!searchLinks.isBool()) return;
		message.webPage.removed = !searchLinks.toBool();
	}

	const auto replyTo = effect.value(QStringLiteral("replyToMsg"));
	if (!replyTo.isUndefined() && !replyTo.isNull()) {
		const auto id = SafeJsonInteger(replyTo);
		if (!id || *id <= 0 || *id > INT_MAX) return;
		message.action.replyTo.messageId = FullMsgId(peer, MsgId(*id));
	}
	const auto replyToTop = effect.value(QStringLiteral("replyToTopMsg"));
	if (!replyToTop.isUndefined() && !replyToTop.isNull()) {
		const auto id = SafeJsonInteger(replyToTop);
		if (!id || *id <= 0 || *id > INT_MAX || !message.action.replyTo.messageId) return;
		message.action.replyTo.topicRootId = MsgId(*id);
	}
	const auto notify = effect.value(QStringLiteral("notify"));
	if (!notify.isUndefined()) {
		if (!notify.isBool()) return;
		message.action.options.silent = !notify.toBool();
	}
	const auto scheduled = effect.value(QStringLiteral("scheduleDate"));
	if (!scheduled.isUndefined() && !scheduled.isNull()) {
		const auto date = SafeJsonInteger(scheduled);
		if (!date || *date < 0 || *date > INT_MAX) return;
		message.action.options.scheduled = TimeId(*date);
	}
	const auto stars = effect.value(QStringLiteral("stars"));
	if (!stars.isUndefined() && !stars.isNull()) {
		const auto value = SafeJsonInteger(stars);
		if (!value || *value < 0 || *value > INT_MAX) return;
		message.action.options.starsApproved = int(*value);
	}
	const auto shortcut = effect.value(QStringLiteral("quick_reply_shortcut_id"));
	if (!shortcut.isUndefined() && !shortcut.isNull()) {
		const auto value = SafeJsonInteger(shortcut);
		if (!value || *value < 0 || *value > INT_MAX) return;
		message.action.options.shortcutId = BusinessShortcutId(*value);
	}
	const auto invertMedia = effect.value(QStringLiteral("invert_media"));
	if (!invertMedia.isUndefined()) {
		if (!invertMedia.isBool()) return;
		message.action.options.invertCaption = invertMedia.toBool();
	}
	const auto repeat = effect.value(QStringLiteral("scheduleRepeatPeriod"));
	if (!repeat.isUndefined() && !repeat.isNull()) {
		const auto period = SafeJsonInteger(repeat);
		if (!period || *period < 0 || *period > INT_MAX
			|| !message.action.options.scheduled) return;
		message.action.options.scheduleRepeatPeriod = crl::time(*period);
	}
	const auto effectId = effect.value(QStringLiteral("effect_id"));
	if (!effectId.isUndefined() && !effectId.isNull()) {
		const auto id = SafeJsonInteger(effectId);
		if (!id || *id < 0) return;
		message.action.options.effectId = EffectId(*id);
	}
	const auto markupValue = effect.value(QStringLiteral("reply_markup"));
	if (!markupValue.isUndefined()) {
		auto markup = ParsePluginReplyMarkup(markupValue);
		if (!markup) return;
		message.action.options.replyMarkup = std::make_shared<MTPReplyMarkup>(
			std::move(*markup));
	}
	session->api().sendMessage(std::move(message));
}

void ApplySendMediaEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto pathValue = effect.value(QStringLiteral("path"));
	const auto captionValue = effect.value(QStringLiteral("caption"));
	auto mediaType = effect.value(QStringLiteral("media_type")).toString();
	if (mediaType.isEmpty()) mediaType = QStringLiteral("document");
	if (!peerValue || !*peerValue || !pathValue.isString()
		|| pathValue.toString().isEmpty()
		|| (!captionValue.isUndefined() && !captionValue.isString())
		|| (mediaType != QStringLiteral("document")
			&& mediaType != QStringLiteral("photo")
			&& mediaType != QStringLiteral("video")
			&& mediaType != QStringLiteral("audio"))
		|| !Core::App().domain().started()) {
		return;
	}
	const auto path = pathValue.toString();
	const auto info = QFileInfo(path);
	if (!info.exists() || !info.isFile() || !info.isReadable()) {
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
	if (!session) return;

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) return;
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		if (bool(chat) == bool(channel)) return;
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}

	const auto history = session->data().history(peer);
	const auto thread = not_null<Data::Thread*>(
		static_cast<Data::Thread*>(history.operator->()));
	auto action = Api::SendAction(thread);
	const auto markupValue = effect.value(QStringLiteral("reply_markup"));
	if (!markupValue.isUndefined()) {
		auto markup = ParsePluginReplyMarkup(markupValue);
		if (!markup) return;
		action.options.replyMarkup = std::make_shared<MTPReplyMarkup>(
			std::move(*markup));
	}
	const auto replyTo = effect.value(QStringLiteral("replyToMsg"));
	if (!replyTo.isUndefined() && !replyTo.isNull()) {
		const auto id = SafeJsonInteger(replyTo);
		if (!id || *id <= 0 || *id > INT_MAX) return;
		action.replyTo.messageId = FullMsgId(peer, MsgId(*id));
	}
	const auto replyToTop = effect.value(QStringLiteral("replyToTopMsg"));
	if (!replyToTop.isUndefined() && !replyToTop.isNull()) {
		const auto id = SafeJsonInteger(replyToTop);
		if (!id || *id <= 0 || *id > INT_MAX || !action.replyTo.messageId) return;
		action.replyTo.topicRootId = MsgId(*id);
	}
	if (const auto notify = effect.value(QStringLiteral("notify")); !notify.isUndefined()) {
		if (!notify.isBool()) return;
		action.options.silent = !notify.toBool();
	}
	const auto scheduled = effect.value(QStringLiteral("scheduleDate"));
	if (!scheduled.isUndefined() && !scheduled.isNull()) {
		const auto date = SafeJsonInteger(scheduled);
		if (!date || *date < 0 || *date > INT_MAX) return;
		action.options.scheduled = TimeId(*date);
	}
	const auto stars = effect.value(QStringLiteral("stars"));
	if (!stars.isUndefined() && !stars.isNull()) {
		const auto value = SafeJsonInteger(stars);
		if (!value || *value < 0 || *value > INT_MAX) return;
		action.options.starsApproved = int(*value);
	}
	const auto shortcut = effect.value(QStringLiteral("quick_reply_shortcut_id"));
	if (!shortcut.isUndefined() && !shortcut.isNull()) {
		const auto value = SafeJsonInteger(shortcut);
		if (!value || *value < 0 || *value > INT_MAX) return;
		action.options.shortcutId = BusinessShortcutId(*value);
	}
	const auto invertMedia = effect.value(QStringLiteral("invert_media"));
	if (!invertMedia.isUndefined()) {
		if (!invertMedia.isBool()) return;
		action.options.invertCaption = invertMedia.toBool();
	}
	const auto repeat = effect.value(QStringLiteral("scheduleRepeatPeriod"));
	if (!repeat.isUndefined() && !repeat.isNull()) {
		const auto period = SafeJsonInteger(repeat);
		if (!period || *period < 0 || *period > INT_MAX
			|| !action.options.scheduled) return;
		action.options.scheduleRepeatPeriod = crl::time(*period);
	}
	const auto effectId = effect.value(QStringLiteral("effect_id"));
	if (!effectId.isUndefined() && !effectId.isNull()) {
		const auto id = SafeJsonInteger(effectId);
		if (!id || *id < 0) return;
		action.options.effectId = EffectId(*id);
	}
	auto list = Storage::PrepareMediaList(QStringList{ path },
		st::sendMediaPreviewSize, session->user()->isPremium());
	if (list.error != Ui::PreparedList::Error::None || list.files.empty()) {
		return;
	}
	auto &file = list.files.front();
	if (mediaType == QStringLiteral("document")) {
		file.type = Ui::PreparedFile::Type::File;
	}
	if (mediaType == QStringLiteral("photo")) {
		const auto highQuality = effect.value(QStringLiteral("high_quality"));
		if (!highQuality.isUndefined() && !highQuality.isBool()) return;
		file.sendLargePhotos = highQuality.toBool();
	}
	const auto spoilers = effect.value(QStringLiteral("hasMediaSpoilers"));
	if (!spoilers.isUndefined() && !spoilers.isBool()) return;
	file.spoiler = spoilers.toBool();
	const auto ttl = effect.value(QStringLiteral("ttl"));
	if (!ttl.isUndefined() && !ttl.isNull()) {
		const auto seconds = SafeJsonInteger(ttl);
		if (!seconds || *seconds <= 0 || *seconds > INT_MAX
			|| action.options.scheduled) return;
		file.ttlSeconds = crl::time(*seconds);
	}
	file.caption.text = captionValue.toString();
	const auto entitiesValue = effect.value(QStringLiteral("entities"));
	if (!entitiesValue.isUndefined() && !entitiesValue.isArray()) return;
	if (!AppendTextEntities(file.caption, entitiesValue.toArray())) return;
	const auto nativeType = (mediaType == QStringLiteral("document"))
		? SendMediaType::File
		: (mediaType == QStringLiteral("audio"))
		? SendMediaType::Audio
		: SendMediaType::Photo;
	session->api().sendFiles(std::move(list), nativeType, nullptr,
		std::move(action));
}

void ApplyEditMessageEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto messageValue = SafeJsonInteger(effect.value(QStringLiteral("message_id")));
	const auto textValue = effect.value(QStringLiteral("text"));
	const auto pathValue = effect.value(QStringLiteral("file_path"));
	const auto withSpoiler = effect.value(QStringLiteral("with_spoiler"));
	const auto hasText = textValue.isString();
	const auto hasPath = pathValue.isString() && !pathValue.toString().isEmpty();
	if (!peerValue || !*peerValue || !messageValue || *messageValue <= 0
		|| (!hasText && !hasPath)
		|| (!textValue.isUndefined() && !textValue.isNull() && !hasText)
		|| (!pathValue.isUndefined() && !pathValue.isNull()
			&& !pathValue.isString())
		|| (!withSpoiler.isUndefined() && !withSpoiler.isBool())
		|| !Core::App().domain().started()) {
		return;
	}
	const auto path = hasPath ? pathValue.toString() : QString();
	if (hasPath) {
		const auto info = QFileInfo(path);
		if (!info.exists() || !info.isFile() || !info.isReadable()) return;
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
	if (!session) return;

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) return;
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		if (bool(chat) == bool(channel)) return;
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}
	const auto item = session->data().message(peer, MsgId(*messageValue));
	if (!item) return;

	auto caption = TextWithTags();
	if (hasText) {
		caption.text = textValue.toString();
		const auto entities = effect.value(QStringLiteral("entities"));
		if (!entities.isUndefined() && !entities.isArray()) return;
		if (!AppendTextEntities(caption, entities.toArray())) return;
	} else {
		const auto current = item->originalText();
		caption.text = current.text;
		caption.tags = TextUtilities::ConvertEntitiesToTextTags(current.entities);
	}
	const auto spoilered = withSpoiler.toBool();
	if (hasPath) {
		auto list = Storage::PrepareMediaList(QStringList{ path },
			st::sendMediaPreviewSize, session->user()->isPremium());
		if (list.error != Ui::PreparedList::Error::None || list.files.empty()) return;
		auto &file = list.files.front();
		const auto type = (file.type == Ui::PreparedFile::Type::Photo
			|| file.type == Ui::PreparedFile::Type::Video)
			? SendMediaType::Photo
			: SendMediaType::File;
		if (type == SendMediaType::File) {
			file.type = Ui::PreparedFile::Type::File;
		}
		file.spoiler = spoilered;
		const auto thread = not_null<Data::Thread*>(
			static_cast<Data::Thread*>(item->history().operator->()));
		auto action = Api::SendAction(thread);
		action.replaceMediaOf = MsgId(*messageValue);
		session->api().editMedia(std::move(list), type,
			std::move(caption), action);
	} else {
		auto entities = TextWithEntities{
			caption.text,
			TextUtilities::ConvertTextTagsToEntities(caption.tags)
		};
		Api::EditTextMessage(
			not_null<HistoryItem*>(item),
			entities,
			Data::WebPageDraft(),
			Api::SendOptions(),
			nullptr,
			nullptr,
			spoilered);
	}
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

bool Worker::scheduleUiCallback(const QString &callbackId, int delayMs) {
	if (callbackId.isEmpty() || delayMs < 0 || _uiCallbacks.contains(callbackId)) {
		return false;
	}
	const auto timer = new QTimer(this);
	timer->setSingleShot(true);
	_uiCallbacks.insert(callbackId, timer);
	QObject::connect(timer, &QTimer::timeout, this, [this, callbackId, timer] {
		if (_uiCallbacks.value(callbackId) != timer) {
			return;
		}
		_uiCallbacks.remove(callbackId);
		timer->deleteLater();
		if (!request({
			{QStringLiteral("op"), QStringLiteral("ui_callback")},
			{QStringLiteral("callback_id"), callbackId},
		}, [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Plugin UI callback failed:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
			qWarning() << "Could not dispatch plugin UI callback" << callbackId;
		}
	});
	timer->start(delayMs);
	return true;
}

void Worker::cancelUiCallback(const QString &callbackId) {
	const auto timer = _uiCallbacks.take(callbackId);
	if (!timer) return;
	timer->stop();
	timer->deleteLater();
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
		ApplyEffects(this, response);
		const auto guard = QPointer<Worker>(this);
		callback(response);
		if (!guard) {
			return;
		}
	}
}

void Worker::failAll(const QString &error) {
	const auto callbackIds = _uiCallbacks.keys();
	for (const auto &callbackId : callbackIds) {
		cancelUiCallback(callbackId);
	}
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
	const auto callbackIds = _uiCallbacks.keys();
	for (const auto &callbackId : callbackIds) {
		cancelUiCallback(callbackId);
	}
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
