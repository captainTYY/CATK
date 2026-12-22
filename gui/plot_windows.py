# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Window ownership, local signal lists and per-window axes on one timeline."""
from copy import deepcopy

import pyqtgraph as pg
from PySide6.QtCore import (
    Qt, QRect, QRectF, QMimeData, QPoint, QPointF, QSize, QTimer, QItemSelectionModel,
)
from PySide6.QtGui import QActionGroup, QColor, QBrush, QDrag, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem,
                              QGraphicsProxyWidget, QGraphicsWidget, QMenu, QInputDialog,
                              QAbstractItemView, QHeaderView, QSizePolicy, QFrame, QRubberBand)

from gui.signal_tree import SignalTreeWidget
from gui.edge_tab import EdgeTab
from gui.time_axis import TimePan
from gui import observation_style, ui_style


MIN_WINDOW_HEIGHT = 120  # Default for automatically sized rows.
TIGHT_PADDING = 6  # Under the last signal row of a window add_window() tightens.
QT_MAX_WIDGET_HEIGHT = 16777215
RULER_HEIGHT = 30
WINDOW_MIME_TYPE = 'application/x-osvanta-window-id'


class TimelineRuler(QWidget):
    """A fixed overlay on the right; the left list continues to the footer."""
    def __init__(self, panel):
        super().__init__(panel._stacked_scroll.viewport())
        self.panel = panel
        self._pan = None
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip('按住鼠标左键左右拖动刻度尺，所有窗口同步平移时间轴；滚轮以鼠标位置为中心缩放。')
        self.setFixedHeight(RULER_HEIGHT)
        self.hide()

    def paintEvent(self, event):
        from gui.plot_widget import _cursor_color_on
        panel = self.panel
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(panel.background_color()))
        if not panel._stacked_plots:
            return
        view = panel._stacked_plots[0].vb
        rect = view.sceneBoundingRect()
        left = self.mapFromGlobal(panel.glw.viewport().mapToGlobal(QPoint(round(rect.left()), 0))).x()
        right = left + rect.width()
        low, high = view.viewRange()[0]
        if high <= low or right <= left:
            return
        axis = panel._stacked_plots[0].getAxis('bottom')
        painter.setPen(QPen(QColor(_cursor_color_on(panel.background_color())), 1))
        painter.drawLine(QPoint(round(left), 1), QPoint(round(right), 1))
        for level, (spacing, values) in enumerate(axis.tickValues(low, high, right-left)):
            labels = axis.tickStrings(values, 1, spacing)
            for value, label in zip(values, labels):
                x = left + (value-low) * (right-left) / (high-low)
                painter.drawLine(QPoint(round(x), 1), QPoint(round(x), 9 if level == 0 else 5))
                if level == 0:
                    label_width = painter.fontMetrics().horizontalAdvance(label) + 4
                    label_left = max(left, min(x-label_width/2, min(right, self.width()-2)-label_width))
                    painter.drawText(QRectF(label_left, 10, label_width, 17), Qt.AlignmentFlag.AlignHCenter, label)
        painter.drawText(QRectF(2, 10, max(0, left-8), 17), Qt.AlignmentFlag.AlignRight, 't / s')

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        view = self.panel._driving_vb()
        graph = self.panel.glw
        pointer = graph.viewport().mapFromGlobal(self.mapToGlobal(event.position()))
        scene = graph.viewportTransform().inverted()[0].map(pointer)
        low, high = view.viewRange()[0]
        anchor = max(low, min(high, view.mapSceneToView(scene).x()))
        view.scaleBy(x=.8 if delta > 0 else 1.25, center=(anchor, 0))
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            view = self.panel._driving_vb()
            self._pan = TimePan(view, event.globalPosition().x(),
                                view.sceneBoundingRect().width(), self.panel.begin_time_pan)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._pan.move(event.globalPosition().x())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pan is not None:
            self._pan.move(event.globalPosition().x())
            self._pan = None
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class HeightGrip(EdgeTab):
    """Resize neighbours and extend the scroll area after one reaches the handle."""
    def __init__(self, panel, index):
        super().__init__(Qt.Orientation.Horizontal, panel.glw.viewport())
        self.panel, self.index = panel, index
        self.setToolTip('拖动调整相邻窗口高度')
        self.dragStarted.connect(self.begin_resize)
        self.dragged.connect(self.resize_pair)

    def _divider_color(self, active):
        # Over the plot area a theme Midlight can be a near-invisible grey on
        # the plot background, and a system dark palette makes it worse. The
        # ruler already picks its colour from the background; the divider
        # between windows does the same, so it stays out of the theme's hands.
        if active:
            return super()._divider_color(active)
        from gui.plot_widget import _cursor_color_on
        return QColor(_cursor_color_on(self.panel.background_color()))

    def paintEvent(self, event):
        active = self.underMouse() or self._dragging
        y = round(self._line_offset if self._line_offset is not None else self.height() // 2)
        split_x = max(0, min(self.width(), self.panel.window_list_grip.column_width()))
        painter = QPainter(self)

        def _draw_segment(x0: int, x1: int, color: QColor, show_dashes: bool = True):
            if x1 <= x0:
                return
            painter.setPen(QPen(color, 2 if active else 1))
            painter.drawLine(x0, y, x1 - 1, y)
            if show_dashes and x1 - x0 >= 60:
                grip_pen = QPen(color, 3)
                grip_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                painter.setPen(grip_pen)
                centre = (x0 + x1) // 2
                for start, stop in ((centre - 26, centre - 18), (centre - 4, centre + 4),
                                    (centre + 18, centre + 26)):
                    painter.drawLine(start, y, stop, y)

        if active:
            highlight = self._divider_color(True)
            _draw_segment(0, self.width(), highlight, show_dashes=False)
            for x0, x1 in ((0, split_x), (split_x, self.width())):
                if x1 - x0 >= 60:
                    grip_pen = QPen(highlight, 3)
                    grip_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                    painter.setPen(grip_pen)
                    centre = (x0 + x1) // 2
                    for start, stop in ((centre - 26, centre - 18), (centre - 4, centre + 4),
                                        (centre + 18, centre + 26)):
                        painter.drawLine(start, y, stop, y)
        else:
            # Left segment overlays the themed legend; right segment overlays the plot.
            _draw_segment(0, split_x, QColor(ui_style.tokens().divider_legend))
            _draw_segment(split_x, self.width(), self._divider_color(False))

    def begin_resize(self):
        self.panel._push_undo()
        self.heights = list(self.panel._window_heights)

    def resize_pair(self, delta):
        panel, index = self.panel, self.index
        if not hasattr(self, 'heights') or index+1 >= len(panel._window_specs):
            return
        first, second = self.heights[index:index+2]
        delta = round(delta)
        heights = list(self.heights)
        heights[index] = max(self.THICKNESS, first + delta)
        heights[index+1] = max(self.THICKNESS, second - delta)
        for window, height in zip(panel._window_specs, heights):
            window['height'] = height
        for window in panel._window_specs[index:index+2]:
            window['height_is_manual'] = True
        arrange(panel)


class ListWidthGrip(EdgeTab):
    """Resize the shared signal-list column without rebuilding any plots."""

    MIN_WIDTH = 200
    MIN_PLOT_WIDTH = 240

    def __init__(self, panel):
        super().__init__(Qt.Orientation.Vertical, panel._stacked_scroll.viewport())
        self.panel = panel
        self.preferred_width = observation_style.LIST_WIDTH
        self._start_width = self.preferred_width
        self.setToolTip('左右拖动调整信号列表宽度；双击自动适配最长信号名')
        self.setAccessibleName('调整信号列表宽度')
        self.dragStarted.connect(self._begin_resize)
        self.dragged.connect(self._resize_list)
        self.doubleClicked.connect(self.auto_fit)
        self.hide()

    def _divider_color(self, active: bool) -> QColor:
        if active:
            return super()._divider_color(active)
        return QColor(ui_style.tokens().list_grip)

    def column_width(self, width=None):
        available = self.parentWidget().width()
        maximum = max(self.MIN_WIDTH, available - self.MIN_PLOT_WIDTH)
        return max(self.MIN_WIDTH, min(maximum, self.preferred_width if width is None else width))

    def _begin_resize(self):
        layout = self.panel.glw.ci.layout
        self._start_width = round(layout.columnMinimumWidth(0))

    def _resize_list(self, delta):
        self.preferred_width = self.column_width(self._start_width + round(delta))
        arrange(self.panel)
        refresh_values(self.panel)
        for grip in self.panel._window_grips:
            grip.update()

    def auto_fit(self):
        cursors = ((1, self.panel._cursor1_enabled), (2, self.panel._cursor2_enabled))
        needed = {column: _CURSOR_COLUMN_FLOOR for column, enabled in cursors if enabled}
        name_width = 0
        for _widget, tree in self.panel._window_widgets.values():
            fm = tree.fontMetrics()
            for item in tree.rows.values():
                name_width = max(name_width, fm.horizontalAdvance(item.text(0)))
                for column in needed:
                    needed[column] = max(needed[column], fm.horizontalAdvance(item.text(column)) + 16)
        signal_width = (name_width + 64 + WindowDragHandle.WIDTH) if name_width else _SIGNAL_NAME_FLOOR
        target = max(self.MIN_WIDTH, signal_width + sum(needed.values()) + 8)
        self.preferred_width = self.column_width(target)
        arrange(self.panel)
        refresh_values(self.panel)
        for grip in self.panel._window_grips:
            grip.update()


class WindowDragHandle(QWidget):
    """Left-edge grip on each window list: shows active window & drags to reorder."""

    WIDTH = 5

    def __init__(self, tree: 'WindowSignals'):
        super().__init__(tree)
        self.tree = tree
        self._drag_start: QPoint | None = None
        self._hovered = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip('按住上下拖动调整窗口顺序；点击设为当前目标窗口')

    def is_active_window(self) -> bool:
        return self.tree.panel._window_active_id == self.tree.window['id']

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        t = ui_style.tokens()
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, QColor(t.drag_handle_bg))
        active = self.is_active_window()
        multi = len(self.tree.panel._window_specs) > 1
        if self._hovered:
            painter.fillRect(rect, QColor(t.drag_handle_hover_active if active else t.drag_handle_hover))
            dot_color = QColor(t.drag_handle_dot_active if active else t.drag_handle_dot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot_color)
            cx = self.width() // 2
            cy = self.height() // 2
            for dy in (-5, 0, 5):
                painter.drawEllipse(QPoint(cx, cy + dy), 1, 1)
        elif multi:
            painter.fillRect(QRect(0, 0, 2, self.height()),
                             QColor(t.drag_handle_dot_active if active else t.drag_handle_multi_idle))
        else:
            painter.fillRect(QRect(0, 0, 1, self.height()), QColor(t.drag_handle_idle))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
            activate(self.tree.panel, self.tree.window['id'])
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_start is not None
                and (event.buttons() & Qt.MouseButton.LeftButton)
                and (event.position().toPoint() - self._drag_start).manhattanLength() >= QApplication.startDragDistance()):
            self._drag_start = None
            mime = QMimeData()
            mime.setData(WINDOW_MIME_TYPE, str(self.tree.window['id']).encode('utf-8'))
            drag = QDrag(self)
            drag.setMimeData(mime)
            drag.exec(Qt.DropAction.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_start = None
        super().mouseReleaseEvent(event)


class WindowSignals(QTreeWidget):
    def __init__(self, panel, window):
        super().__init__()
        self.panel, self.window = panel, window
        self.setColumnCount(3)
        self.setHeaderLabels(['信号', 'C1', 'C2'])
        self.setToolTip('拖动信号可调整顺序或移到其他窗口；Ctrl/Shift 或空白区拖框可多选；Delete 移除所选信号；右键菜单可自定义。')
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            self.header().setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.setColumnWidth(column, 82)
        self.setRootIsDecorated(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.header().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header().customContextMenuRequested.connect(self.header_menu)
        self.itemSelectionChanged.connect(self.select)
        self.itemChanged.connect(self.changed)
        self.rows = {}
        self._drag_handle = WindowDragHandle(self)
        self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self._rubber_origin: QPoint | None = None
        self._rubber_base_keys: set[str] = set()
        drop_qss = f'background: {ui_style.tokens().drop_line}; border: none;'
        self._drop_line = QFrame(self.viewport())
        self._drop_line.setFixedHeight(2)
        self._drop_line.setStyleSheet(drop_qss)
        self._drop_line.hide()
        self._window_drop_line = QFrame(self)
        self._window_drop_line.setFixedHeight(3)
        self._window_drop_line.setStyleSheet(drop_qss)
        self._window_drop_line.hide()

    def _position_drag_handle(self):
        m = self.viewportMargins()
        self._drag_handle.setGeometry(0, m.top(), WindowDragHandle.WIDTH, max(0, self.height() - m.top()))
        self._drag_handle.raise_()

    def updateGeometries(self):
        super().updateGeometries()
        m = self.viewportMargins()
        if m.left() != WindowDragHandle.WIDTH:
            self.setViewportMargins(WindowDragHandle.WIDTH, m.top(), m.right(), m.bottom())
        self._position_drag_handle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_drag_handle()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            if selected_keys(self.panel):
                self.panel.remove_selected_series()
                event.accept()
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and self.itemAt(pos) is None:
            self._rubber_origin = pos
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._rubber_base_keys = {str(item.data(0, Qt.ItemDataRole.UserRole)) for item in self.selectedItems()}
            else:
                self._rubber_base_keys = set()
                clear_selections(self.panel)
            self._rubber_band.setGeometry(QRect(pos, QSize()))
            self._rubber_band.show()
            activate(self.panel, self.window['id'])
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._rubber_origin is not None:
            rect = QRect(self._rubber_origin, event.position().toPoint()).normalized()
            self._rubber_band.setGeometry(rect)
            was_blocked = self.blockSignals(True)
            try:
                for row in range(self.topLevelItemCount()):
                    item = self.topLevelItem(row)
                    key = str(item.data(0, Qt.ItemDataRole.UserRole))
                    hit = self.visualItemRect(item).intersects(rect) or key in self._rubber_base_keys
                    item.setSelected(hit)
            finally:
                self.blockSignals(was_blocked)
            self.select()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._rubber_origin is not None and event.button() == Qt.MouseButton.LeftButton:
            self._rubber_origin = None
            self._rubber_base_keys = set()
            self._rubber_band.hide()
            self.select()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def select(self):
        if not (QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier):
            clear_selections(self.panel, except_window_id=self.window['id'])
        self.panel._window_active_id = self.window['id']
        keys = selected_keys(self.panel)
        self.panel.table.blockSignals(True)
        try:
            self.panel._restore_selection(keys)
        finally:
            self.panel.table.blockSignals(False)
        self.panel._refresh_highlight()
        activate(self.panel, self.window['id'])

    def changed(self, item, column):
        if column != 0:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key in self.panel._items:
            self.panel._items[key].visible = item.checkState(0) == Qt.CheckState.Checked
            QTimer.singleShot(0, self.panel, self.panel.redraw)

    def header_menu(self, position):
        panel, window_id = self.panel, self.window['id']
        global_position = self.header().mapToGlobal(position)
        activate(panel, window_id)
        QTimer.singleShot(0, panel, lambda: show_window_menu(panel, window_id, global_position))

    def menu(self, position):
        panel, window_id = self.panel, self.window['id']
        global_position = self.viewport().mapToGlobal(position)
        activate(panel, window_id)
        item = self.itemAt(position)
        if item is None:
            QTimer.singleShot(0, panel, lambda: show_window_menu(panel, window_id, global_position))
            return
        if not item.isSelected():
            clear_selections(panel)
            was_blocked = self.blockSignals(True)
            try:
                item.setSelected(True)
            finally:
                self.blockSignals(was_blocked)
        self.select()
        keys = selected_keys(panel)
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if panel._items[key].unavailable_reason:
            def open_menu():
                menu = QMenu(panel)
                add_window_actions(panel, menu, window_id)
                menu.addSeparator()
                menu.addAction('匹配到本日志信号…', lambda: panel.signalMatchRequested.emit(key))
                menu.addAction('移除此曲线', lambda: panel.remove_series(key))
                menu.exec(global_position)
                menu.deleteLater()
            QTimer.singleShot(0, panel, open_menu)
            return
        QTimer.singleShot(0, panel, lambda: panel._show_signal_menu(
            keys, global_position, window_id=window_id))

    def startDrag(self, actions):
        keys = selected_keys(self.panel) or [str(item.data(0, Qt.ItemDataRole.UserRole)) for item in self.selectedItems()]
        if not keys:
            return
        mime = QMimeData()
        mime.setData(SignalTreeWidget.MIME_TYPE, '\n'.join(keys).encode('utf-8'))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

    def _drop_index_at(self, pos: QPoint) -> tuple[int, int]:
        count = self.topLevelItemCount()
        if count == 0:
            return 0, 0
        for row in range(count):
            rect = self.visualItemRect(self.topLevelItem(row))
            if pos.y() < rect.center().y():
                return row, max(0, rect.top())
        last_rect = self.visualItemRect(self.topLevelItem(count - 1))
        return count, max(0, min(self.viewport().height() - 2, last_rect.bottom() + 1))

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasFormat(SignalTreeWidget.MIME_TYPE) or mime.hasFormat(WINDOW_MIME_TYPE):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        mime = event.mimeData()
        pos = event.position().toPoint()
        if mime.hasFormat(WINDOW_MIME_TYPE):
            self._drop_line.hide()
            after = pos.y() >= self.height() // 2
            y = max(0, self.height() - 3) if after else 0
            self._window_drop_line.setGeometry(0, y, self.width(), 3)
            self._window_drop_line.raise_()
            self._window_drop_line.show()
            event.acceptProposedAction()
            return
        if mime.hasFormat(SignalTreeWidget.MIME_TYPE):
            self._window_drop_line.hide()
            vp_pos = self.viewport().mapFrom(self, pos)
            _slot, line_y = self._drop_index_at(vp_pos)
            self._drop_line.setGeometry(0, line_y, self.viewport().width(), 2)
            self._drop_line.raise_()
            self._drop_line.show()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._drop_line.hide()
        self._window_drop_line.hide()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._drop_line.hide()
        self._window_drop_line.hide()
        mime = event.mimeData()
        pos = event.position().toPoint()
        if mime.hasFormat(WINDOW_MIME_TYPE):
            try:
                source_id = int(bytes(mime.data(WINDOW_MIME_TYPE)).decode('utf-8').strip())
            except ValueError:
                event.ignore()
                return
            after = pos.y() >= self.height() // 2
            if queue_window_reorder(self.panel, source_id, self.window['id'], after=after):
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        if not mime.hasFormat(SignalTreeWidget.MIME_TYPE):
            event.ignore()
            return
        keys = self.panel._decode_signal_mime(mime, SignalTreeWidget.MIME_TYPE)
        vp_pos = self.viewport().mapFrom(self, pos)
        insert_index, _ = self._drop_index_at(vp_pos)
        if queue_drop(self.panel, keys, self.window['id'], insert_index=insert_index):
            event.acceptProposedAction()
        else:
            event.ignore()


def selected_keys(panel) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    for spec in panel._window_specs:
        pair = panel._window_widgets.get(spec['id'])
        if not pair:
            continue
        tree = pair[1]
        for row in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(row)
            if item.isSelected():
                key = str(item.data(0, Qt.ItemDataRole.UserRole))
                if key and key not in seen:
                    seen.add(key)
                    keys.append(key)
    return keys


def clear_selections(panel, *, except_window_id: int | None = None) -> None:
    for wid, (_widget, tree) in panel._window_widgets.items():
        if except_window_id is not None and wid == except_window_id:
            continue
        was_blocked = tree.blockSignals(True)
        try:
            tree.clearSelection()
        finally:
            tree.blockSignals(was_blocked)


def remember_selection(panel) -> tuple[list[str], dict[int, str]]:
    """What the window lists show as selected, and each list's anchor row.

    A rebuild replaces every list; this is what restore_selection() puts back.
    """
    anchors: dict[int, str] = {}
    for window_id, (_widget, tree) in panel._window_widgets.items():
        item = tree.currentItem()
        if item is not None:
            anchors[window_id] = str(item.data(0, Qt.ItemDataRole.UserRole))
    return selected_keys(panel), anchors


def restore_selection(panel, selection) -> None:
    """Light the remembered rows again and put each list's anchor back.

    The table keeps its selection through a rebuild, so the selection stays
    in force either way; without this the rebuilt lists come back with no
    row lit, and the next Shift-click has no anchor to extend from. Keys no
    longer plotted have no row and are skipped.
    """
    keys, anchors = selection
    wanted = set(keys)
    for window_id, (_widget, tree) in panel._window_widgets.items():
        was_blocked = tree.blockSignals(True)
        try:
            for key, item in tree.rows.items():
                if key in wanted:
                    item.setSelected(True)
            anchor = anchors.get(window_id)
            if anchor in tree.rows:
                # The anchor only: NoUpdate leaves the rows above as selected.
                tree.setCurrentItem(tree.rows[anchor], 0,
                                    QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            tree.blockSignals(was_blocked)


def move_signals_to_window(panel, keys, target, insert_index: int | None = None):
    """Move or reorder signal objects together in one redraw and undo step."""
    if not panel._windows_mode or target not in {window['id'] for window in panel._window_specs}:
        return False
    moving = [key for key in dict.fromkeys(keys) if key in panel._items]
    if not moving:
        return False
    moving_set = set(moving)
    target_existing = [k for k, item in panel._items.items() if item.window_id == target]
    if insert_index is None:
        if all(panel._items[k].window_id == target for k in moving):
            return False
        new_target_order = [k for k in target_existing if k not in moving_set] + moving
    else:
        before_in_target = [k for k in target_existing[:insert_index] if k not in moving_set]
        after_in_target = [k for k in target_existing[insert_index:] if k not in moving_set]
        new_target_order = before_in_target + moving + after_in_target
        if all(panel._items[k].window_id == target for k in moving) and new_target_order == target_existing:
            return False
    panel._push_undo()
    for key in moving:
        panel._items[key].window_id = target
    other_keys = [k for k in panel._items if k not in moving_set and panel._items[k].window_id != target]
    rebuilt_order = other_keys + new_target_order
    panel._items = {k: panel._items[k] for k in rebuilt_order}
    activate(panel, target)
    panel.redraw()
    return True


def queue_drop(panel, keys, target, insert_index: int | None = None):
    """Finish the Qt drop before rebuilding the proxy that owns its source."""
    keys = tuple(dict.fromkeys(key for key in keys if key))
    if not keys or not panel._windows_mode or target not in {window['id'] for window in panel._window_specs}:
        return False
    revision = panel._rebuild_seq
    def apply():
        if panel._rebuild_seq != revision or not panel._windows_mode:
            return
        if target not in {window['id'] for window in panel._window_specs}:
            return
        existing = [key for key in keys if key in panel._items]
        new = [key for key in keys if key not in panel._items]
        activate(panel, target)
        move_signals_to_window(panel, existing, target, insert_index=insert_index)
        if new:
            panel.signalDropped.emit(new)
    QTimer.singleShot(0, panel, apply)
    return True


def reorder_window(panel, source_id: int, target_index: int) -> bool:
    specs = panel._window_specs
    source_index = next((i for i, w in enumerate(specs) if w['id'] == source_id), None)
    if source_index is None:
        return False
    target_index = max(0, min(len(specs) - 1, target_index))
    if source_index == target_index:
        return False
    panel._push_undo()
    spec = specs.pop(source_index)
    specs.insert(target_index, spec)
    activate(panel, source_id)
    panel.redraw()
    return True


def queue_window_reorder(panel, source_id: int, target_id: int, *, after: bool = False) -> bool:
    if not panel._windows_mode or source_id == target_id:
        return False
    specs = panel._window_specs
    source_index = next((i for i, w in enumerate(specs) if w['id'] == source_id), None)
    target_index = next((i for i, w in enumerate(specs) if w['id'] == target_id), None)
    if source_index is None or target_index is None:
        return False
    dest = target_index + (1 if after else 0)
    if source_index < dest:
        dest -= 1
    if dest == source_index:
        return False
    revision = panel._rebuild_seq
    def apply():
        if panel._rebuild_seq != revision or not panel._windows_mode:
            return
        cur_src = next((i for i, w in enumerate(panel._window_specs) if w['id'] == source_id), None)
        cur_tgt = next((i for i, w in enumerate(panel._window_specs) if w['id'] == target_id), None)
        if cur_src is None or cur_tgt is None:
            return
        final_dest = cur_tgt + (1 if after else 0)
        if cur_src < final_dest:
            final_dest -= 1
        reorder_window(panel, source_id, final_dest)
    QTimer.singleShot(0, panel, apply)
    return True


def initialise(panel):
    panel._windows_mode = False
    panel._window_specs = []
    panel._window_active_id = 0
    panel._window_widgets = {}
    panel._window_extra_axes = []
    panel._window_resize_hooks = []
    panel._window_time_hooks = []
    panel._window_time_syncing = False
    panel._window_time_revision = 0
    panel._window_history = {}
    panel._window_y_restore = {}
    panel._window_grips = []
    panel._window_heights = []
    panel._window_arranging = False
    panel._window_ruler_spacer = None


def ensure(panel):
    if not panel._window_specs:
        panel._window_specs = [dict(id=0, name='窗口 1', axis_mode='shared', height=220)]
    valid = {window['id'] for window in panel._window_specs}
    if panel._window_active_id not in valid:
        panel._window_active_id = panel._window_specs[0]['id']
    for item in panel._items.values():
        if item.window_id not in valid:
            item.window_id = panel._window_active_id


def activate(panel, window_id):
    panel._window_active_id = window_id
    for _widget, tree in panel._window_widgets.values():
        handle = getattr(tree, '_drag_handle', None)
        if handle is not None:
            handle.update()


def tight_height(panel, window):
    """The window's signal count and the height that ends just under its last row."""
    tree = panel._window_widgets.get(window['id'], (None, None))[1]
    rows = sum(1 for item in panel._items.values() if item.window_id == window['id'])
    header_h = (tree.header().height()
                if tree is not None and not tree.isHeaderHidden()
                else (28 if len(panel._window_specs) == 1 else 0))
    row_h = (tree.sizeHintForRow(0)
             if tree is not None and tree.sizeHintForRow(0) > 0
             else 24)
    return rows, header_h + rows * row_h + TIGHT_PADDING


def reveal(panel, window_id):
    """Scroll to a window that does not fit whole above the ruler."""
    def scroll():
        index = next((i for i, window in enumerate(panel._window_specs) if window['id'] == window_id), None)
        if index is None:
            return
        bar = panel._stacked_scroll.verticalScrollBar()
        bottom = sum(panel._window_heights[:index + 1])
        if bottom > bar.value() + panel._stacked_scroll.viewport().height() - RULER_HEIGHT:
            bar.setValue(bar.maximum())
    # The scroll range grows with the relaid out rows, on the next event loop pass.
    QTimer.singleShot(0, panel, scroll)


def add_window(panel):
    panel._push_undo()
    identifier = max([window['id'] for window in panel._window_specs], default=-1) + 1
    new_height = 220
    if panel._window_specs:
        prev = panel._window_specs[-1]
        rows, tight = tight_height(panel, prev)
        if rows:
            available = panel._stacked_scroll.viewport().height() - RULER_HEIGHT
            if len(panel._window_heights) == len(panel._window_specs) and len(panel._window_specs) > 1:
                for spec, actual_h in zip(panel._window_specs[:-1], panel._window_heights[:-1]):
                    spec['height'] = actual_h
            earlier = (sum(panel._window_heights[:-1])
                       if len(panel._window_heights) == len(panel._window_specs)
                       else sum(w['height'] for w in panel._window_specs[:-1]))
            # Manual whether or not the user had dragged this window. A window the
            # user dragged is otherwise left as tall as all the spare space, and
            # arrange() would raise any window back to MIN_WINDOW_HEIGHT.
            prev['height'] = tight
            prev['height_is_manual'] = True
            if available - earlier - tight >= MIN_WINDOW_HEIGHT:
                new_height = available - earlier - tight
    panel._window_specs.append(dict(id=identifier, name=f'窗口 {identifier+1}', axis_mode='shared', height=new_height))
    panel._window_active_id = identifier
    panel._rebuild_curves(preserve_selection=True)
    reveal(panel, identifier)


def close_window(panel, window):
    panel._push_undo()
    for key in [key for key, item in panel._items.items() if item.window_id == window['id']]:
        panel._items.pop(key)
    panel._window_specs.remove(window)
    ensure(panel)
    panel._current_key = next(iter(panel._items), None)
    panel.redraw()


def move_window(panel, window, direction):
    index = panel._window_specs.index(window)
    target = index + direction
    if 0 <= target < len(panel._window_specs):
        panel._push_undo()
        panel._window_specs[index], panel._window_specs[target] = panel._window_specs[target], panel._window_specs[index]
        panel.redraw()


def change_axis_mode(panel, window_id, mode):
    if not panel._windows_mode or mode not in ('shared', 'individual'):
        return False
    window = next((spec for spec in panel._window_specs if spec['id'] == window_id), None)
    if window is None or window['axis_mode'] == mode:
        return False
    panel._push_undo()
    window['axis_mode'] = mode
    panel._window_y_restore = {}

    def redraw():
        if not panel._windows_mode or not any(spec['id'] == window_id for spec in panel._window_specs):
            return
        panel._rebuild_curves(preserve_selection=True, preserve_y_range=False)
        panel.fit_vertical()

    # The rebuild removes the proxy that opened the menu; let its event return first.
    QTimer.singleShot(0, panel, redraw)
    return True


def add_axis_mode_menu(panel, menu, window_id):
    window = next((spec for spec in panel._window_specs if spec['id'] == window_id), None)
    if not panel._windows_mode or window is None:
        return
    submenu = menu.addMenu('此窗口 Y 轴')
    submenu.setObjectName('windowAxisModeMenu')
    group = QActionGroup(submenu)
    group.setExclusive(True)
    for label, mode in (('共轴', 'shared'), ('独立轴', 'individual')):
        action = submenu.addAction(label)
        action.setData(mode)
        action.setCheckable(True)
        action.setChecked(window['axis_mode'] == mode)
        group.addAction(action)
        action.triggered.connect(
            lambda _checked=False, target=window_id, value=mode:
            change_axis_mode(panel, target, value))


def add_window_axis_action(panel, menu, window_id):
    add_axis_mode_menu(panel, menu, window_id)


def add_window_close_action(panel, menu, window_id):
    window = next((spec for spec in panel._window_specs if spec['id'] == window_id), None)
    if not panel._windows_mode or window is None:
        return
    close = menu.addAction('关闭此窗口及其曲线')
    close.triggered.connect(lambda: QTimer.singleShot(0, panel, lambda: close_window(panel, window)))


def add_window_manage_actions(panel, menu, window_id, *, include_title: bool = False):
    window = next((spec for spec in panel._window_specs if spec['id'] == window_id), None)
    if not panel._windows_mode or window is None:
        return
    if include_title:
        name = menu.addAction(window['name'])
        name.setEnabled(False)
        menu.addSeparator()
    target = menu.addAction('设为添加信号的目标窗口')
    target.setCheckable(True)
    target.setChecked(window_id == panel._window_active_id)
    target.triggered.connect(lambda: activate(panel, window_id))

    def rename():
        name, ok = QInputDialog.getText(panel, '窗口名称', '名称', text=window['name'])
        if ok and name.strip():
            window['name'] = name.strip()

    menu.addAction('重命名窗口…', rename)
    index = panel._window_specs.index(window)
    for label, direction in (('上移窗口', -1), ('下移窗口', 1)):
        action = menu.addAction(label)
        action.setEnabled(0 <= index + direction < len(panel._window_specs))
        action.triggered.connect(
            lambda _checked=False, step=direction:
            QTimer.singleShot(0, panel, lambda s=step: move_window(panel, window, s)))


def add_window_actions(panel, menu, window_id):
    window = next((spec for spec in panel._window_specs if spec['id'] == window_id), None)
    if not panel._windows_mode or window is None:
        return
    name = menu.addAction(window['name'])
    name.setEnabled(False)
    menu.addSeparator()
    add_window_manage_actions(panel, menu, window_id, include_title=False)
    add_window_axis_action(panel, menu, window_id)
    add_window_close_action(panel, menu, window_id)


def show_window_menu(panel, window_id, global_position):
    if not panel._windows_mode or not any(spec['id'] == window_id for spec in panel._window_specs):
        return
    menu = QMenu(panel)
    add_window_actions(panel, menu, window_id)
    menu.exec(global_position)
    menu.deleteLater()


def make_list(panel, window, keys, row, last=False):
    widget = QWidget()
    widget.setObjectName('observationLegend')
    widget.setStyleSheet(observation_style.legend_qss())
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    tree = WindowSignals(panel, window)
    tree.setHeaderHidden(row != 0)
    tree.setFrameShape(QTreeWidget.Shape.NoFrame)
    # A short row clips the tree content while keeping the graph and list aligned.
    policy = tree.sizePolicy()
    policy.setVerticalPolicy(QSizePolicy.Policy.Ignored)
    tree.setSizePolicy(policy)
    tree.blockSignals(True)
    for key in keys:
        plotted = panel._items[key]
        reason = f' — {plotted.unavailable_reason}' if plotted.unavailable_reason else ''
        item = QTreeWidgetItem([plotted.series.signal_name + reason, '', ''])
        item.setData(0, Qt.ItemDataRole.UserRole, key)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.Checked if plotted.visible else Qt.CheckState.Unchecked)
        muted = bool(plotted.unavailable_reason or not plotted.visible)
        fg = observation_style.muted_color() if muted else observation_style.text_color()
        item.setForeground(0, QBrush(QColor(fg)))
        item.setIcon(0, observation_style.swatch(observation_style.muted_color() if muted else plotted.color,
                                               plotted.line_style))
        for column in (1, 2):
            item.setTextAlignment(column, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setToolTip(0, f'{key}\n单位：{plotted.series.unit or "无"}\n{plotted.unavailable_reason}')
        tree.addTopLevelItem(item)
        tree.rows[key] = item
    tree.blockSignals(False)
    layout.addWidget(tree, 1)
    proxy = QGraphicsProxyWidget()
    proxy.setWidget(widget)
    # The last list spans its graph and the ruler's reserved row. It remains a
    # real, interactive tree all the way down to the cursor/file information.
    panel.glw.addItem(proxy, row=row, col=0, rowspan=2 if last else 1)
    panel._window_widgets[window['id']] = (widget, tree)


def finish_rows(panel):
    # Reserve scrolling space below the last graph so no graph samples are
    # hidden under the fixed ruler at the bottom of the right viewport.
    panel._window_ruler_spacer = QGraphicsWidget()
    panel.glw.addItem(panel._window_ruler_spacer, row=len(panel._window_specs), col=1)


def clear_renderers(panel):
    panel.window_list_grip.hide()
    panel.glw.setMinimumHeight(0)
    for grip in panel._window_grips:
        grip.hide()
        grip.deleteLater()
    panel._window_grips.clear()
    panel._window_heights.clear()
    for view, callback in panel._window_time_hooks:
        view.sigXRangeChanged.disconnect(callback)
    panel._window_time_hooks.clear()
    for row in range(len(panel._window_widgets)+1):
        panel.glw.ci.layout.setRowMinimumHeight(row, 0)
        panel.glw.ci.layout.setRowMaximumHeight(row, QT_MAX_WIDGET_HEIGHT)
        panel.glw.ci.layout.setRowPreferredHeight(row, -1)
        panel.glw.ci.layout.setRowStretchFactor(row, 1)
    panel.glw.ci.layout.setColumnMinimumWidth(0, 0)
    panel.glw.ci.layout.setColumnMaximumWidth(0, 16777215)
    panel.glw.ci.layout.setColumnPreferredWidth(0, -1)
    for view, callback in panel._window_resize_hooks:
        view.sigResized.disconnect(callback)
    panel._window_resize_hooks.clear()
    for axis, view in panel._window_extra_axes:
        axis.unlinkFromView()
        view.setXLink(None)
        if axis.scene() is not None:
            axis.scene().removeItem(axis)
        if view.scene() is not None:
            view.scene().removeItem(view)
    panel._window_extra_axes.clear()
    panel._window_widgets.clear()
    panel._window_ruler_spacer = None


def axes_for_window(panel, plot, window, keys, width):
    plot.getAxis('left').setWidth(width)
    visible = [key for key in keys if panel._items[key].visible]
    views = {key: (plot.vb, plot.getAxis('left')) for key in keys}
    if window['axis_mode'] == 'individual':
        extra = []
        for index, key in enumerate(visible[1:], 1):
            plotted = panel._items[key]
            view = pg.ViewBox(enableMenu=False)
            axis = observation_style.ValueAxis('left')
            axis.setWidth(observation_style.AXIS_WIDTH)
            axis.setZValue(20)
            axis.setLabel(plotted.series.unit or '', color=plotted.color)
            axis.setToolTip(f'{plotted.series.signal_name}\n{plotted.series.unit or "无单位"}')
            axis.setPen(pg.mkPen(plotted.color))
            axis.setTextPen(pg.mkPen(plotted.color))
            plot.scene().addItem(view)
            plot.scene().addItem(axis)
            axis.linkToView(view)
            view.enableAutoRange(x=False)
            views[key] = view, axis
            panel._window_extra_axes.append((axis, view))
            extra.append((axis, view, index))
        def geometry():
            rect = plot.vb.sceneBoundingRect()
            bounds = list(plot.vb.viewRange()[0])
            was_syncing = panel._window_time_syncing
            panel._window_time_syncing = True
            try:
                for axis, view, index in extra:
                    # ViewBox resizing emits range changes before its final
                    # geometry is known. Those are not horizontal user zooms.
                    view.setGeometry(rect)
                    view.setXRange(*bounds, padding=0)
                    width = observation_style.AXIS_WIDTH
                    axis.setGeometry(QRectF(rect.left() - (index+1)*width, rect.top(), width, rect.height()))
            finally:
                panel._window_time_syncing = was_syncing
        plot.vb.sigResized.connect(geometry)
        panel._window_resize_hooks.append((plot.vb, geometry))
        geometry()
    return views


def link_times(panel):
    views = [plot.vb for plot in panel._stacked_plots] + [view for _axis, view in panel._window_extra_axes]
    def changed(source, bounds):
        if panel._window_time_syncing:
            return
        panel._window_time_revision += 1
        panel._window_time_syncing = True
        try:
            for view in views:
                if view is not source:
                    view.setXRange(*bounds, padding=0)
        finally:
            panel._window_time_syncing = False
        panel.window_ruler.update()
    for view in views:
        view.enableAutoRange(x=False)
        view.sigXRangeChanged.connect(changed)
        panel._window_time_hooks.append((view, changed))


def fitted_heights(weights, available, minimums=None):
    """Proportional allocation with per-row minimums and exact total height."""
    if not weights:
        return []
    if minimums is None:
        minimums = [MIN_WINDOW_HEIGHT]*len(weights)
    total = max(round(available), sum(minimums))
    free, remaining = set(range(len(weights))), total
    result = [0]*len(weights)
    while free:
        weight_sum = sum(weights[index] for index in free)
        small = [index for index in free
                 if remaining*weights[index]/weight_sum < minimums[index]]
        if not small:
            exact = {index: remaining*weights[index]/weight_sum for index in free}
            for index in free:
                result[index] = int(exact[index])
            extra = remaining-sum(result[index] for index in free)
            for index in sorted(free, key=lambda i: (-(exact[i]-result[i]), i))[:extra]:
                result[index] += 1
            break
        for index in small:
            result[index] = minimums[index]
            free.remove(index)
            remaining -= minimums[index]
    return result


def position_grips(panel):
    if not panel._windows_mode:
        return
    width = panel.glw.viewport().width()
    for index, grip in enumerate(panel._window_grips):
        if index >= len(panel._stacked_plots):
            continue
        bottom = panel._stacked_plots[index].geometry().bottom()
        y = panel.glw.mapFromScene(QPointF(0, bottom)).y()
        grip.setGeometry(0, y-grip.THICKNESS//2, width, grip.THICKNESS)
        grip.raise_()
        grip.show()
    position_ruler(panel)


def position_ruler(panel):
    if not panel._windows_mode or not panel._window_widgets:
        return
    viewport = panel._stacked_scroll.viewport()
    widget = next(iter(panel._window_widgets.values()))[0]
    proxy = widget.graphicsProxyWidget()
    edge = panel.glw.mapFromScene(QPointF(proxy.sceneBoundingRect().right(), 0))
    left = viewport.mapFromGlobal(panel.glw.viewport().mapToGlobal(edge)).x()
    left = max(0, min(viewport.width(), left))
    grip = panel.window_list_grip
    grip.setGeometry(left - grip.THICKNESS//2, 0, grip.THICKNESS,
                     max(0, viewport.height() - RULER_HEIGHT))
    grip.raise_()
    grip.show()
    panel.window_ruler.setGeometry(left, viewport.height()-RULER_HEIGHT,
                                   viewport.width()-left, RULER_HEIGHT)
    panel.window_ruler.raise_()


def arrange(panel):
    if panel._window_arranging:
        return
    panel._window_arranging = True
    try:
        layout = panel.glw.ci.layout
        if not panel._windows_mode:
            panel.glw.setMinimumHeight(0)
            layout.setContentsMargins(*panel._stacked_layout_margins)
            layout.setHorizontalSpacing(panel._stacked_layout_spacing[0])
            layout.setVerticalSpacing(panel._stacked_layout_spacing[1])
            return
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setColumnFixedWidth(0, panel.window_list_grip.column_width())
        weights = [window['height'] for window in panel._window_specs]
        manual = [window.get('height_is_manual', False) for window in panel._window_specs]
        minimums = [EdgeTab.THICKNESS if adjusted else MIN_WINDOW_HEIGHT for adjusted in manual]
        available = panel._stacked_scroll.viewport().height() - RULER_HEIGHT
        if any(manual):
            available = max(available, min(sum(weights), QT_MAX_WIDGET_HEIGHT - RULER_HEIGHT))
        heights = fitted_heights(weights, available, minimums)
        panel._window_heights = heights
        panel.glw.setMinimumHeight(sum(heights)+RULER_HEIGHT)
        for row, height in enumerate(heights):
            layout.setRowFixedHeight(row, height)
        layout.setRowFixedHeight(len(heights), RULER_HEIGHT)
        layout.activate()
        while len(panel._window_grips) < max(0, len(heights)-1):
            panel._window_grips.append(HeightGrip(panel, len(panel._window_grips)))
        position_grips(panel)
        panel.window_ruler.update()
    finally:
        panel._window_arranging = False


#: Cursor columns start just wide enough for numbers. Label values (DBC
#: enums, MDF text) widen them so the whole value reads in the list; the
#: signal-name column keeps this floor before a cursor column may grow more.
_CURSOR_COLUMN_FLOOR = 82
_SIGNAL_NAME_FLOOR = 240


def refresh_values(panel):
    cursors = ((1, panel._cursor1_enabled, panel.v_line),
               (2, panel._cursor2_enabled, panel.v_line2))
    trees = [tree for _widget, tree in panel._window_widgets.values()]
    needed = {column: _CURSOR_COLUMN_FLOOR for column, _enabled, _line in cursors}
    for widget, tree in panel._window_widgets.values():
        repaint = False
        for column, enabled, line in cursors:
            if tree.isColumnHidden(column) == enabled:
                tree.setColumnHidden(column, not enabled)
                repaint = True
            if not enabled:
                continue
            tree.headerItem().setToolTip(column, f'C{column}  t = {line.value():.6f} s')
            for key, item in tree.rows.items():
                row = panel._row_lookup.get(key)
                cell = panel.table.item(row, column+1) if row is not None else None
                text = cell.text() if cell is not None else ''
                if item.text(column) != text:
                    item.setText(column, text)
                    repaint = True
                item.setToolTip(column, cell.toolTip() if cell is not None else '')
                needed[column] = max(needed[column],
                                     tree.fontMetrics().horizontalAdvance(text) + 16)
        if repaint:
            # The view may only repaint the cursor lines or upper trees on its
            # own. Invalidate the embedded list at its actual scene position.
            widget.graphicsProxyWidget().update()
    # Only the top window's list has a header to drag, so the cursor columns
    # fit their own content instead: every list takes the same width, wide
    # enough for the widest label any of them shows at the cursors.
    available = panel.window_list_grip.column_width()
    shown = sum(1 for _column, enabled, _line in cursors if enabled)
    for column, enabled, _line in cursors:
        cap = max(_CURSOR_COLUMN_FLOOR,
                  (available - _SIGNAL_NAME_FLOOR) // max(1, shown))
        width = min(needed[column], cap)
        for tree in trees:
            if tree.columnWidth(column) != width:
                tree.setColumnWidth(column, width)


def refresh_signal_style(panel, key):
    plotted = panel._items.get(key)
    if plotted is None or plotted.window_id not in panel._window_widgets:
        return
    tree = panel._window_widgets[plotted.window_id][1]
    item = tree.rows.get(key)
    if item is None:
        return
    blocked = tree.blockSignals(True)
    try:
        muted = bool(plotted.unavailable_reason or not plotted.visible)
        fg = observation_style.muted_color() if muted else observation_style.text_color()
        item.setForeground(0, QBrush(QColor(fg)))
        item.setIcon(0, observation_style.swatch(observation_style.muted_color() if muted else plotted.color,
                                               plotted.line_style))
    finally:
        tree.blockSignals(blocked)
    window = next(window for window in panel._window_specs if window['id'] == plotted.window_id)
    if window['axis_mode'] == 'individual' and plotted.visible and plotted.axis is not None:
        plotted.axis.setLabel(plotted.series.unit or '', color=plotted.color)
        plotted.axis.setTextPen(pg.mkPen(plotted.color))
        plotted.axis.setPen(pg.mkPen(plotted.color))


def apply_theme(panel) -> None:
    """Re-style all existing observation window legends, handles, and grips."""
    legend_qss = observation_style.legend_qss()
    drop_qss = f'background: {ui_style.tokens().drop_line}; border: none;'
    text_fg = observation_style.text_color()
    muted_fg = observation_style.muted_color()
    for widget, tree in list(getattr(panel, '_window_widgets', {}).values()):
        widget.setStyleSheet(legend_qss)
        tree._drop_line.setStyleSheet(drop_qss)
        tree._window_drop_line.setStyleSheet(drop_qss)
        tree._drag_handle.update()
        blocked = tree.blockSignals(True)
        try:
            for key, item in tree.rows.items():
                plotted = panel._items.get(key)
                if plotted is None:
                    continue
                muted = bool(plotted.unavailable_reason or not plotted.visible)
                item.setForeground(0, QBrush(QColor(muted_fg if muted else text_fg)))
                item.setIcon(0, observation_style.swatch(muted_fg if muted else plotted.color,
                                                         plotted.line_style))
        finally:
            tree.blockSignals(blocked)
        proxy = widget.graphicsProxyWidget()
        if proxy is not None:
            proxy.update()
    for grip in getattr(panel, '_window_grips', ()):
        grip.update()
    grip = getattr(panel, 'window_list_grip', None)
    if grip is not None:
        grip.update()


def snapshot(panel):
    ensure(panel)
    windows = deepcopy(panel._window_specs)
    for window in windows:
        keys = [key for key, item in panel._items.items() if item.window_id == window['id']]
        window['keys'] = keys
        ranges = {}
        for key in keys:
            view = panel._items[key].view_box
            if view is not None:
                ranges[key] = list(view.viewRange()[1])
        window['y_ranges'] = ranges
    return windows


def apply_layout(panel, windows, mapping=None):
    mapping = mapping or {}
    panel._window_specs = [
        {key: deepcopy(window[key]) for key in ('id', 'name', 'axis_mode', 'height', 'height_is_manual')
         if key in window}
        for window in windows
    ]
    panel._window_y_restore = {}
    for window in windows:
        for old_key in window['keys']:
            key = mapping.get(old_key, old_key)
            if key in panel._items:
                panel._items[key].window_id = window['id']
                if old_key in window.get('y_ranges', {}):
                    panel._window_y_restore[key] = window['y_ranges'][old_key]
    ensure(panel)


def restore_y(panel):
    for key, bounds in panel._window_y_restore.items():
        item = panel._items.get(key)
        if item is not None and item.view_box is not None:
            item.view_box.setYRange(*bounds, padding=0)


def fit_individual(panel, visible_only=False):
    from gui.plot_widget import _value_range, _window_range
    for window in panel._window_specs:
        if window['axis_mode'] != 'individual':
            continue
        for item in panel._items.values():
            if item.window_id != window['id'] or not item.visible or item.view_box is None:
                continue
            series = item.series
            limits = (_window_range(series.timestamps, series.values, *item.view_box.viewRange()[0])
                      if visible_only else _value_range(series.values))
            if limits:
                item.view_box.setYRange(*limits, padding=.05)
