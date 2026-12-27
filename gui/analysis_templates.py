# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Named analysis views managed inside the active engineering project."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from PySide6.QtCore import QByteArray, QMimeData, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QMenu, QMessageBox, QPlainTextEdit, QToolButton,
                               QVBoxLayout)

from core.analysis_templates import (KIND, STYLE_FIELDS, normalise_template,
                                     normalise_library, write_library, grouped_names,
                                     filed, summarize_template_diff, format_template_diff,
                                     has_structural_template_changes)
from core.calculated_signals import CalculatedSignalManager, formula_references
from gui import release_test, signal_inheritance


def capture(window):
    panel = window.plot_panel
    mode = 'windows'
    styles = [dict(key=key, **{field: getattr(item, field) for field in STYLE_FIELDS})
              for key, item in panel._items.items()]
    handoff = signal_inheritance.capture(window, {'signals': styles, 'plot_type': mode}) or {}
    presentation = dict(plot_type=mode, step_lines=panel.step_lines(),
                        show_data_points=window.btn_points.isChecked(),
                        plot_line_width=panel.line_width(),
                        hide_plot_lines=window.btn_hide_line.isChecked(),
                        plot_background_color=panel.background_color(), group_colors=panel.group_colors(),
                        name_show_channel=panel._name_show_channel, name_show_message=panel._name_show_message)
    if mode == 'windows':
        presentation['window_layout'] = panel.window_layout()
    else:
        presentation['y_ranges'] = {
            key: list((item.view_box or panel.plot.plotItem.vb).viewRange()[1])
            for key, item in panel._items.items()}
    needed, pending = set(), list(panel.plotted_keys())
    while pending:
        key = pending.pop()
        definition = window.calculated_signals.definition(key)
        if definition is not None and key not in needed:
            needed.add(key)
            pending.extend(formula_references(definition.formula))
    return normalise_template(dict(kind=KIND, schema_version=1, presentation=presentation,
                                  inheritance=[entry for entry in handoff.get('inheritance', []) if entry['plotted']],
                                  dependencies=handoff.get('dependencies', {}),
                                  generated_signals=[definition.to_dict() for definition in window.calculated_signals.definitions()
                                                     if definition.key in needed]))


def apply(window, template):
    if window.store is None or window._refuse_while_loading('applying an analysis template'):
        return False
    if window._calc_thread is not None:
        QMessageBox.information(window, 'Calculation in progress', 'Wait for the signal calculation to finish.')
        return False
    template = normalise_template(template)
    merged = {definition['name']: definition for definition in window.calculated_signals.to_config()}
    merged.update({definition['name']: definition for definition in template['generated_signals']})
    staged = CalculatedSignalManager()
    errors = staged.replace_definitions(merged.values())
    if errors:
        raise ValueError('\n'.join(errors))
    panel = window.plot_panel
    time_range = panel._visible_x_range()
    cursors = panel.v_line.value(), panel.v_line2.value()
    events = list(panel._events)
    show_events = panel.events_action.isChecked()
    window.playback.pause(publish=False)
    panel.clear_all()
    panel.discard_undo_history()
    panel._window_y_restore = {}
    window.calculated_signals.replace_definitions(merged.values())
    window._refresh_generated_signal_tree()
    view = template['presentation']
    window._set_step_lines(bool(view.get('step_lines', True)), announce=False)
    window.btn_points.setChecked(bool(view.get('show_data_points', True)))
    window._set_line_width(view.get('plot_line_width'))
    window.btn_hide_line.setChecked(bool(view.get('hide_plot_lines', False)))
    panel.set_background_color(view.get('plot_background_color', '#000000'))
    panel.set_group_colors(view.get('group_colors', {}))
    panel._name_show_channel = bool(view.get('name_show_channel', False))
    panel._name_show_message = bool(view.get('name_show_message', False))
    window._pending_plot_type = view['plot_type']
    window._apply_pending_plot_type()
    config = {**deepcopy(template), 'window_layout': view.get('window_layout', [])}
    mapping = signal_inheritance.restore(window, config)
    for old_key, bounds in view.get('y_ranges', {}).items():
        item = panel._items.get(mapping.get(old_key, old_key))
        if item is not None:
            (item.view_box or panel.plot.plotItem.vb).setYRange(*bounds, padding=0)
    panel._rebuild_seq += 1
    if time_range:
        panel._driving_vb().setXRange(*time_range, padding=0)
    panel.move_cursor1(cursors[0])
    panel.move_cursor2(cursors[1])
    blocked = panel.events_action.blockSignals(True)
    panel.events_action.setChecked(show_events)
    panel.events_action.blockSignals(blocked)
    panel.set_events(events)
    return True


def new_blank(window):
    """Reset to a single blank plot window on the current measurement.

    Preserves the loaded store, visible X range, cursors, and events, and
    pushes an undo snapshot first so Ctrl+Z restores the previous view.
    """
    if window.store is None or window._refuse_while_loading('starting a blank analysis'):
        return False
    if window._calc_thread is not None:
        QMessageBox.information(window, 'Calculation in progress', 'Wait for the signal calculation to finish.')
        return False
    panel = window.plot_panel
    time_range = panel._visible_x_range()
    cursors = panel.v_line.value(), panel.v_line2.value()
    events = list(panel._events)
    show_events = panel.events_action.isChecked()
    window.playback.pause(publish=False)
    panel.clear_all()
    panel._window_specs = []
    panel._window_active_id = None
    panel._window_y_restore = {}
    window._finding_plot_keys.clear()
    window._pending_plot_type = 'windows'
    window._apply_pending_plot_type()
    if panel._windows_mode:
        panel._rebuild_curves(preserve_selection=False)
    if time_range:
        panel._driving_vb().setXRange(*time_range, padding=0)
    panel.move_cursor1(cursors[0])
    panel.move_cursor2(cursors[1])
    blocked = panel.events_action.blockSignals(True)
    panel.events_action.setChecked(show_events)
    panel.events_action.blockSignals(blocked)
    panel.set_events(events)
    window._announce_plotted_count()
    return True


def bind_profile(window, path):
    window._project_profile_path = str(Path(path).resolve()) if path else None
    window._analysis_templates_baseline = None
    if hasattr(window, 'template_menu'):
        window.template_menu.clear_active_template()
    if not path:
        return
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if data.get('kind') not in ('osvanta.project', 'catk.project') or data.get('schema_version') != 1:
            raise ValueError('Not a CATK/Osvanta project profile')
        library = normalise_library(data['project'].get('analysis_templates', {}))
        window.project['analysis_templates'] = library
        window._analysis_templates_baseline = deepcopy(library)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        window._project_profile_path = None
        window._log(f'Project template library not linked: {exc}')


class _TemplatePopup(QMenu):
    MIME_TYPE = 'application/x-osvanta-analysis-template'

    def __init__(self, owner, parent=None, target_group=None):
        super().__init__(parent)
        self.owner = owner
        self.target_group = target_group
        self.setAcceptDrops(True)
        self._drag_action = None
        self._drag_start = None

    @staticmethod
    def _template_name(action):
        if action is None:
            return None
        value = action.data()
        return value if isinstance(value, str) and value else None

    def _start_template_drag(self, name):
        mime = QMimeData()
        mime.setData(self.MIME_TYPE, QByteArray(name.encode('utf-8')))
        drag = QDrag(self)
        drag.setMimeData(mime)
        return drag.exec(Qt.DropAction.MoveAction)

    @staticmethod
    def _drop_name(event):
        data = event.mimeData().data(_TemplatePopup.MIME_TYPE)
        try:
            name = bytes(data).decode('utf-8')
        except (UnicodeDecodeError, TypeError):
            return None
        return name if name else None

    def _group_action_at(self, position):
        action = self.actionAt(position)
        if action is None:
            return None
        submenu = action.menu()
        if (isinstance(submenu, _TemplatePopup)
                and submenu.target_group is not None):
            return action
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            action = self.actionAt(event.position().toPoint())
            if self._template_name(action) and action.isEnabled():
                self._drag_action = action
                self._drag_start = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_action is not None
                and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position().toPoint() - self._drag_start).manhattanLength()
                >= QApplication.startDragDistance()):
            name = self._template_name(self._drag_action)
            self._drag_action = None
            self._drag_start = None
            if name:
                self._start_template_drag(name)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_action = None
        self._drag_start = None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(self.MIME_TYPE):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event):
        if not event.mimeData().hasFormat(self.MIME_TYPE):
            event.ignore()
            return
        if self.target_group is None:
            action = self._group_action_at(event.position().toPoint())
            if action is not None:
                self.setActiveAction(action)
                submenu = action.menu()
                if not submenu.isVisible():
                    submenu.popup(self.mapToGlobal(self.actionGeometry(action).topRight()))
        event.acceptProposedAction()

    def dropEvent(self, event):
        name = self._drop_name(event)
        target = self.target_group
        if target is None:
            action = self._group_action_at(event.position().toPoint())
            submenu = action.menu() if action is not None else None
            target = submenu.target_group if isinstance(submenu, _TemplatePopup) else None
        if (target is not None and name is not None
                and self.owner.move_template_to_group(name, target)):
            event.acceptProposedAction()
            return
        event.ignore()


class _UpdateTemplateDialog(QDialog):
    def __init__(self, names, default_name, diff_provider, parent=None):
        super().__init__(parent)
        self._diff_provider = diff_provider
        self.setWindowTitle('更新分析模板')
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel('目标模板：'))
        self.target_combo = QComboBox()
        self.target_combo.addItems(names)
        if default_name in names:
            self.target_combo.setCurrentText(default_name)
        row.addWidget(self.target_combo, 1)
        layout.addLayout(row)
        self.summary_view = QPlainTextEdit()
        self.summary_view.setReadOnly(True)
        self.summary_view.setMinimumHeight(160)
        self.summary_view.setMaximumHeight(280)
        layout.addWidget(self.summary_view)
        hint = QLabel('确认后将用当前画布覆盖所选模板，并保留其原有分组。')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QDialogButtonBox()
        self.confirm_button = buttons.addButton('确认更新', QDialogButtonBox.ButtonRole.AcceptRole)
        self.cancel_button = buttons.addButton('取消', QDialogButtonBox.ButtonRole.RejectRole)
        self.confirm_button.setDefault(False)
        self.cancel_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.target_combo.currentTextChanged.connect(self._refresh_summary)
        self._refresh_summary()

    def selected_name(self) -> str:
        return self.target_combo.currentText()

    def _refresh_summary(self) -> None:
        target = self.selected_name()
        if not target:
            self.summary_view.clear()
            return
        diff = self._diff_provider(target)
        self.summary_view.setPlainText(format_template_diff(target, diff))


class _UnsavedTemplateDialog(QDialog):
    UPDATE = 'update'
    DISCARD = 'discard'
    CANCEL = 'cancel'

    def __init__(self, active_name: str, next_action_text: str, diff: dict, parent=None):
        super().__init__(parent)
        self.choice = self.CANCEL
        self.setWindowTitle('当前模板有未保存改动')
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        hint = QLabel(f'{next_action_text}前，当前模板“{active_name}”有以下未保存改动：')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.summary_view = QPlainTextEdit()
        self.summary_view.setReadOnly(True)
        self.summary_view.setMinimumHeight(150)
        self.summary_view.setMaximumHeight(260)
        self.summary_view.setPlainText(format_template_diff(active_name, diff))
        layout.addWidget(self.summary_view)
        buttons = QDialogButtonBox()
        self.update_button = buttons.addButton('更新模板并继续', QDialogButtonBox.ButtonRole.AcceptRole)
        self.discard_button = buttons.addButton('放弃改动并继续', QDialogButtonBox.ButtonRole.DestructiveRole)
        self.cancel_button = buttons.addButton('取消', QDialogButtonBox.ButtonRole.RejectRole)
        self.update_button.setDefault(False)
        self.discard_button.setDefault(False)
        self.cancel_button.setDefault(True)
        self.update_button.clicked.connect(lambda: self._finish(self.UPDATE, accept=True))
        self.discard_button.clicked.connect(lambda: self._finish(self.DISCARD, accept=True))
        self.cancel_button.clicked.connect(lambda: self._finish(self.CANCEL, accept=False))
        layout.addWidget(buttons)

    def _finish(self, choice: str, *, accept: bool) -> None:
        self.choice = choice
        if accept:
            self.accept()
        else:
            self.reject()


class TemplateMenu(QToolButton):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setText('分析模板')
        self.setAccessibleName('工程分析模板')
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_widget = _TemplatePopup(self, parent=self)
        self.setMenu(self.menu_widget)
        self.menu_widget.aboutToShow.connect(self.populate)
        # Made once: populate() clears the menu every time it opens.
        self.filing_menu = QMenu('分组', self.menu_widget)
        self.group_menus = {}
        self._active_template: str | None = None
        self._active_template_baseline: dict | None = None
        self.update_action = None

    def library(self):
        return self.window.project.get('analysis_templates', {})

    def active_template(self) -> str | None:
        if self._active_template in self.library():
            return self._active_template
        return None

    def reset_active_baseline(self) -> None:
        self._active_template_baseline = None

    def _capture_active_baseline(self) -> None:
        try:
            self._active_template_baseline = capture(self.window)
        except (OSError, ValueError, TypeError, KeyError):
            self._active_template_baseline = None

    def clear_active_template(self) -> None:
        self._active_template = None
        self._active_template_baseline = None

    def groups(self):
        return [group for group, _names in grouped_names(self.library()) if group]

    def _group_menu(self, group):
        """The second-level menu that holds a group's templates."""
        if group not in self.group_menus:
            self.group_menus[group] = _TemplatePopup(
                self, parent=self.menu_widget, target_group=group)
            self.group_menus[group].setTitle(group)
        return self.group_menus[group]

    def populate(self):
        menu, window = self.menu_widget, self.window
        menu.clear()
        title = menu.addAction(f'工程：{window.project.get("name") or "未命名"}')
        title.setEnabled(False)
        ready = window.store is not None and window._thread is None and window._calc_thread is None
        blank = menu.addAction('新建空白分析', self.start_blank)
        blank.setEnabled(ready)
        save = menu.addAction('保存当前分析为模板…', self.save_current)
        save.setEnabled(ready)
        library = self.library()
        active = self.active_template()
        update_label = f'更新模板（{active.replace("&", "&&")}）…' if active else '更新模板…'
        update = menu.addAction(update_label, self.update_template)
        update.setEnabled(ready and bool(library))
        self.update_action = update
        menu.addSeparator()
        sections = grouped_names(library)
        # An unfiled template sits on the menu itself; a filed one is found
        # one level down, under its group.
        ungrouped = sections.pop(0)[1] if sections and not sections[0][0] else []
        for name in ungrouped:
            action = menu.addAction(name, lambda _checked=False, name=name: self.use(name))
            action.setData(name)
            action.setEnabled(ready)
            if active == name:
                action.setCheckable(True)
                action.setChecked(True)
        if ungrouped and sections:
            menu.addSeparator()
        for group, names in sections:
            submenu = self._group_menu(group)
            submenu.clear()
            # The template's own name stays the action text: it is what the
            # release scenario and the eye look for.
            for name in names:
                action = submenu.addAction(name, lambda _checked=False, name=name: self.use(name))
                action.setData(name)
                action.setEnabled(ready)
                if active == name:
                    action.setCheckable(True)
                    action.setChecked(True)
            menu.addMenu(submenu)
        for group in set(self.group_menus) - {group for group, _names in sections}:
            self.group_menus.pop(group).deleteLater()
        if not library:
            menu.addAction('本工程尚无模板').setEnabled(False)
        menu.addSeparator()
        menu.addAction('重命名模板…', self.rename).setEnabled(bool(library))
        menu.addAction('删除模板…', self.delete).setEnabled(bool(library))
        menu.addMenu(self.filing_menu)
        self.filing_menu.clear()
        self.filing_menu.addAction('设置模板分组…', self.file_template).setEnabled(bool(library))
        groups = self.groups()
        self.filing_menu.addAction('重命名分组…', self.rename_group).setEnabled(bool(groups))
        self.filing_menu.addAction('解除分组…', self.dissolve_group).setEnabled(bool(groups))

    def persist(self, library):
        window = self.window
        profile = getattr(window, '_project_profile_path', None)
        if not profile:
            profile, _ = QFileDialog.getSaveFileName(window, '保存工程与分析模板',
                                                    (window.project.get('name') or 'project') + '.osvanta_project.json',
                                                    'CATK project (*.json)')
            if not profile:
                return False
            from core.project_config import save_project
            project = {**deepcopy(window.project), 'analysis_templates': library}
            channels = window.channel_config.to_dict()
            save_project(profile, project, channels, window.playback.to_config())
            window._project_profile_path = str(Path(profile).resolve())
        else:
            write_library(profile, library, getattr(window, '_analysis_templates_baseline', None))
        window.project['analysis_templates'] = deepcopy(library)
        window._analysis_templates_baseline = deepcopy(library)
        return True

    def _save_template_update(self, target: str, candidate: dict) -> bool:
        library = self.library()
        if target not in library:
            return False
        updated = deepcopy(library)
        updated[target] = filed(candidate, updated[target].get('group', ''))
        try:
            if self.persist(updated):
                self._active_template = target
                self._active_template_baseline = filed(candidate, '')
                self.window._log(f'Analysis template updated: {target}')
                return True
            return False
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '更新模板失败', str(exc))
            return False

    def _confirm_leave_active_template(self, next_action_text: str) -> bool:
        if release_test.SCENARIO_FLAG in sys.argv:
            return True
        active = self.active_template()
        if not active or self._active_template_baseline is None:
            return True
        if self.window.store is None:
            return True
        try:
            current = capture(self.window)
        except (OSError, ValueError, TypeError, KeyError):
            return True
        if not has_structural_template_changes(self._active_template_baseline, current):
            return True
        diff = summarize_template_diff(self._active_template_baseline, current)
        dialog = _UnsavedTemplateDialog(active, next_action_text, diff, self.window)
        dialog.exec()
        if dialog.choice == _UnsavedTemplateDialog.CANCEL:
            return False
        if dialog.choice == _UnsavedTemplateDialog.DISCARD:
            return True
        return self._save_template_update(active, current)

    def start_blank(self):
        window = self.window
        if window.store is None or window._refuse_while_loading('starting a blank analysis'):
            return
        if window._calc_thread is not None:
            QMessageBox.information(window, 'Calculation in progress', 'Wait for the signal calculation to finish.')
            return
        if not self._confirm_leave_active_template('新建空白分析'):
            return
        if new_blank(window):
            self.clear_active_template()
            window._log('Blank analysis started (Ctrl+Z to undo).')

    def save_current(self):
        name, ok = QInputDialog.getText(self.window, '保存分析模板', '模板名称')
        if not ok or not name.strip():
            return
        name = name.strip()
        library = deepcopy(self.library())
        if name in library and QMessageBox.question(self.window, '覆盖模板', f'覆盖“{name}”？') != QMessageBox.StandardButton.Yes:
            return
        try:
            template = capture(self.window)
            # Filing is not part of the analysis: an updated template stays
            # in the group it was put in.
            library[name] = filed(template, library[name].get('group', '')) if name in library else template
            if self.persist(library):
                self._active_template = name
                self._active_template_baseline = filed(template, '')
                self.window._log(f'Analysis template saved: {name}')
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '保存模板失败', str(exc))

    def update_template(self):
        window = self.window
        library = self.library()
        if not library:
            return
        if window.store is None or window._refuse_while_loading('updating an analysis template'):
            return
        if window._calc_thread is not None:
            QMessageBox.information(window, 'Calculation in progress', 'Wait for the signal calculation to finish.')
            return
        try:
            candidate = capture(window)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(window, '更新模板失败', str(exc))
            return
        names = list(library)
        default_name = self.active_template() or names[0]
        dialog = _UpdateTemplateDialog(
            names,
            default_name,
            lambda target: summarize_template_diff(library[target], candidate),
            window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        target = dialog.selected_name()
        self._save_template_update(target, candidate)

    def use(self, name):
        window = self.window
        if window.store is None or window._refuse_while_loading('applying an analysis template'):
            return
        if window._calc_thread is not None:
            QMessageBox.information(window, 'Calculation in progress', 'Wait for the signal calculation to finish.')
            return
        next_label = f'重新加载模板“{name}”' if name == self.active_template() else f'切换到模板“{name}”'
        if not self._confirm_leave_active_template(next_label):
            return
        try:
            if apply(window, self.library()[name]):
                self._active_template = name
                self._capture_active_baseline()
                window._log(f'Analysis template applied: {name}')
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(window, '应用模板失败', str(exc))

    def choose(self, title):
        return QInputDialog.getItem(self.window, title, '模板', list(self.library()), 0, False)

    def rename(self):
        old, ok = self.choose('重命名模板')
        if not ok:
            return
        name, ok = QInputDialog.getText(self.window, '重命名模板', '新名称', text=old)
        if not ok or not name.strip() or name.strip() == old:
            return
        name = name.strip()
        if name in self.library():
            QMessageBox.information(self.window, '名称已存在', '请选择其他模板名称。')
            return
        library = {name if key == old else key: value for key, value in self.library().items()}
        if self._persist_edit(library) and self._active_template == old:
            self._active_template = name

    def delete(self):
        name, ok = self.choose('删除模板')
        if ok and QMessageBox.question(self.window, '删除模板', f'删除“{name}”？') == QMessageBox.StandardButton.Yes:
            if self._persist_edit({key: value for key, value in self.library().items() if key != name}) and self._active_template == name:
                self.clear_active_template()

    def move_template_to_group(self, name, group):
        """Move one template to *group* and persist the library atomically."""
        library = self.library()
        if name not in library or group not in self.groups():
            return False
        if library[name].get('group', '') == group:
            return True
        updated = deepcopy(library)
        updated[name] = filed(updated[name], group)
        try:
            if not self.persist(updated):
                return False
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '保存模板失败', str(exc))
            return False
        # The visible QMenu may still be handling dropEvent; refresh after it
        # returns so its popup hierarchy is not cleared underneath Qt.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.populate)
        return True

    def file_template(self):
        """Put one template in a group; an empty name takes it out of every group."""
        name, ok = self.choose('设置模板分组')
        if not ok:
            return
        groups = self.groups()
        current = self.library()[name].get('group', '')
        group, ok = QInputDialog.getItem(
            self.window, '设置模板分组', f'“{name}”所属的分组（可输入新名称，留空为不分组）',
            [*groups, ''], groups.index(current) if current in groups else len(groups), True)
        if not ok or group.strip() == current:
            return
        library = deepcopy(self.library())
        library[name] = filed(library[name], group.strip())
        self._persist_edit(library)

    def rename_group(self):
        """Rename a group for every template in it; an existing name takes them all in."""
        groups = self.groups()
        group, ok = QInputDialog.getItem(self.window, '重命名分组', '分组', groups, 0, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self.window, '重命名分组', '新名称', text=group)
        if not ok or not name.strip() or name.strip() == group:
            return
        name = name.strip()
        moving = [key for key, template in self.library().items() if template.get('group') == group]
        if name in groups and QMessageBox.question(
                self.window, '合并分组',
                f'“{name}”已存在，把“{group}”里的 {len(moving)} 个模板并入？') != QMessageBox.StandardButton.Yes:
            return
        library = deepcopy(self.library())
        for key in moving:
            library[key] = filed(library[key], name)
        self._persist_edit(library)

    def dissolve_group(self):
        """Take every template out of a group; the group goes with its last one."""
        group, ok = QInputDialog.getItem(self.window, '解除分组', '分组', self.groups(), 0, False)
        if not ok:
            return
        moving = [key for key, template in self.library().items() if template.get('group') == group]
        if QMessageBox.question(self.window, '解除分组',
                                f'把“{group}”里的 {len(moving)} 个模板移出分组？') != QMessageBox.StandardButton.Yes:
            return
        library = deepcopy(self.library())
        for key in moving:
            library[key] = filed(library[key], '')
        self._persist_edit(library)

    def _persist_edit(self, library) -> bool:
        try:
            return bool(self.persist(library))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '保存模板失败', str(exc))
            return False
