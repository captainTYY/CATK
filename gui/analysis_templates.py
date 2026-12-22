# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Named analysis views managed inside the active engineering project."""
from copy import deepcopy
import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QApplication, QFileDialog, QInputDialog, QMessageBox,
                               QToolButton, QMenu)

from core.analysis_templates import (KIND, STYLE_FIELDS, normalise_template,
                                     normalise_library, write_library, grouped_names, filed)
from core.calculated_signals import CalculatedSignalManager, formula_references
from gui import signal_inheritance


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

    def library(self):
        return self.window.project.get('analysis_templates', {})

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
        menu.addSeparator()
        library = self.library()
        sections = grouped_names(library)
        # An unfiled template sits on the menu itself; a filed one is found
        # one level down, under its group.
        ungrouped = sections.pop(0)[1] if sections and not sections[0][0] else []
        for name in ungrouped:
            action = menu.addAction(name, lambda _checked=False, name=name: self.use(name))
            action.setData(name)
            action.setEnabled(ready)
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

    def start_blank(self):
        if new_blank(self.window):
            self.window._log('Blank analysis started (Ctrl+Z to undo).')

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
                self.window._log(f'Analysis template saved: {name}')
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '保存模板失败', str(exc))

    def use(self, name):
        try:
            if apply(self.window, self.library()[name]):
                self.window._log(f'Analysis template applied: {name}')
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '应用模板失败', str(exc))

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
        self._persist_edit(library)

    def delete(self):
        name, ok = self.choose('删除模板')
        if ok and QMessageBox.question(self.window, '删除模板', f'删除“{name}”？') == QMessageBox.StandardButton.Yes:
            self._persist_edit({key: value for key, value in self.library().items() if key != name})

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

    def _persist_edit(self, library):
        try:
            self.persist(library)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.critical(self.window, '保存模板失败', str(exc))
