# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Scoped presentation for the offline graphic windows."""
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


AXIS_WIDTH = 64
LIST_WIDTH = 420

_THEMES = {
    'light': {
        'text': '#1e242c',
        'muted': '#8a94a0',
        'surface': '#f6f7f9',
        'header_bg': '#f1f3f6',
        'header_text': '#334155',
        'border': '#dde2e8',
        'btn_bg': '#ffffff',
        'btn_border': '#cfd6df',
        'btn_hover_bg': '#edf3f9',
        'btn_hover_border': '#9eb3c9',
        'btn_pressed_bg': '#dfeaf4',
        'btn_disabled_bg': '#f1f3f6',
        'btn_disabled_text': '#8a94a0',
        'btn_disabled_border': '#dde2e8',
        'checked_bg': '#2b5b84',
        'checked_text': '#ffffff',
        'checked_border': '#2b5b84',
        'checked_hover_bg': '#234c6f',
        'checked_hover_border': '#234c6f',
        'legend_btn_hover_bg': '#e3ecf5',
        'legend_btn_hover_border': '#b3cbe0',
        'item_selected_bg': '#e6eff7',
        'item_selected_text': '#1d4363',
        'item_selected_border': '#b3cbe0',
        'item_hover_bg': '#eef2f6',
        'swatch_bg': '#30383d',
        'swatch_border': None,
    },
    'dark': {
        'text': '#e6edf3',
        'muted': '#687586',
        'surface': '#161b22',
        'header_bg': '#1c232d',
        'header_text': '#cbd5e1',
        'border': '#2a3441',
        'btn_bg': '#212936',
        'btn_border': '#384556',
        'btn_hover_bg': '#2a3545',
        'btn_hover_border': '#5c82a8',
        'btn_pressed_bg': '#324055',
        'btn_disabled_bg': '#1c232d',
        'btn_disabled_text': '#687586',
        'btn_disabled_border': '#2a3441',
        'checked_bg': '#5ca4e6',
        'checked_text': '#0b131e',
        'checked_border': '#75b5ee',
        'checked_hover_bg': '#75b5ee',
        'checked_hover_border': '#8ec4f4',
        'legend_btn_hover_bg': '#233142',
        'legend_btn_hover_border': '#3b5a7a',
        'item_selected_bg': '#1c334a',
        'item_selected_text': '#93ccff',
        'item_selected_border': '#315b84',
        'item_hover_bg': '#1e2733',
        'swatch_bg': '#0b0f14',
        'swatch_border': '#2a3441',
    },
}

_ACTIVE_THEME = 'light'


def _theme_name(theme: str | None = None) -> str:
    return 'dark' if (theme or _ACTIVE_THEME) == 'dark' else 'light'


def active_theme() -> str:
    return _ACTIVE_THEME


def text_color(theme: str | None = None) -> str:
    return _THEMES[_theme_name(theme)]['text']


def muted_color(theme: str | None = None) -> str:
    return _THEMES[_theme_name(theme)]['muted']


def controls_qss(theme: str | None = None) -> str:
    t = _THEMES[_theme_name(theme)]
    return f'''
QToolButton, QPushButton {{
    background: {t['btn_bg']}; color: {t['text']}; border: 1px solid {t['btn_border']};
    border-radius: 5px; padding: 2px 8px; min-height: 22px;
}}
QToolButton:hover, QPushButton:hover {{ background: {t['btn_hover_bg']}; border-color: {t['btn_hover_border']}; }}
QToolButton:pressed, QPushButton:pressed {{ background: {t['btn_pressed_bg']}; }}
QToolButton:disabled, QPushButton:disabled {{
    background: {t['btn_disabled_bg']}; color: {t['btn_disabled_text']}; border-color: {t['btn_disabled_border']};
}}
QToolButton:checked, QPushButton:checked {{
    background: {t['checked_bg']}; color: {t['checked_text']}; border-color: {t['checked_border']};
}}
QToolButton:checked:hover, QPushButton:checked:hover {{
    background: {t['checked_hover_bg']}; border-color: {t['checked_hover_border']};
}}
QToolButton[popupMode="2"] {{ padding-right: 16px; }}
QToolButton::menu-indicator {{ right: 4px; }}
'''


def legend_qss(theme: str | None = None) -> str:
    t = _THEMES[_theme_name(theme)]
    return controls_qss(theme) + f'''
QWidget#observationLegend {{ background: {t['surface']}; color: {t['text']}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; padding: 1px 4px; }}
QToolButton:hover {{ background: {t['legend_btn_hover_bg']}; border-color: {t['legend_btn_hover_border']}; }}
QTreeWidget {{ background: {t['surface']}; color: {t['text']}; border: none; outline: none; }}
QTreeWidget::item {{ min-height: 22px; border-bottom: 1px solid transparent; padding: 1px 2px; }}
QTreeWidget::item:selected {{ background: {t['item_selected_bg']}; color: {t['item_selected_text']}; border-bottom-color: {t['item_selected_border']}; }}
QTreeWidget::item:hover:!selected {{ background: {t['item_hover_bg']}; }}
QHeaderView::section {{ background: {t['header_bg']}; color: {t['header_text']}; padding: 3px 6px; font-weight: 600;
    border: none; border-bottom: 1px solid {t['border']}; border-right: 1px solid {t['border']}; }}
'''


def set_theme(theme: str) -> str:
    """Update the active observation theme and module-level aliases."""
    global _ACTIVE_THEME, TEXT, MUTED, CONTROLS, LEGEND
    _ACTIVE_THEME = _theme_name(theme)
    TEXT = text_color(_ACTIVE_THEME)
    MUTED = muted_color(_ACTIVE_THEME)
    CONTROLS = controls_qss(_ACTIVE_THEME)
    LEGEND = legend_qss(_ACTIVE_THEME)
    return _ACTIVE_THEME


TEXT = text_color(_ACTIVE_THEME)
MUTED = muted_color(_ACTIVE_THEME)
CONTROLS = controls_qss(_ACTIVE_THEME)
LEGEND = legend_qss(_ACTIVE_THEME)


def swatch(color, line_style='solid', theme=None):
    """The line sample keeps bright signal colours readable on either theme."""
    t = _THEMES[_theme_name(theme)]
    pixmap = QPixmap(22, 12)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    # A dark backing keeps a white/yellow signal distinguishable too.
    painter.fillRect(1, 2, 20, 8, QColor(t['swatch_bg']))
    if t['swatch_border'] is not None:
        painter.setPen(QPen(QColor(t['swatch_border']), 1))
        painter.drawRect(1, 2, 19, 7)
    style = {'dash': Qt.PenStyle.DashLine, 'dot': Qt.PenStyle.DotLine,
             'dashdot': Qt.PenStyle.DashDotLine}.get(line_style, Qt.PenStyle.SolidLine)
    painter.setPen(QPen(QColor(color), 2, style))
    painter.drawLine(3, 6, 19, 6)
    painter.end()
    return QIcon(pixmap)


def dark(background):
    c = QColor(background)
    return .299*c.redF() + .587*c.greenF() + .114*c.blueF() < .5


class ObservationGrid:
    """Keep ruler/text pens separate from dotted measurement grid pens."""
    observation_background = None

    def drawPicture(self, painter, axis_spec, ticks, texts):
        if self.observation_background is not None and self.grid:
            adjusted = []
            for pen, first, last in ticks:
                color = QColor('#2e6b40' if dark(self.observation_background) else '#478047')
                color.setAlpha(min(180, max(25, round(pen.color().alpha()*1.6))))
                grid_pen = QPen(color, 1, Qt.PenStyle.DotLine)
                grid_pen.setCosmetic(True)
                adjusted.append((grid_pen, first, last))
            ticks = adjusted
        super().drawPicture(painter, axis_spec, ticks, texts)


class ValueAxis(ObservationGrid, pg.AxisItem):
    def resizeEvent(self, event=None):
        super().resizeEvent(event)
        if self.label is not None and self.orientation == 'left':
            # A row reserves space for the widest independent-axis row. Keep
            # this axis's unit beside its own ticks, not under a neighbouring axis.
            self.label.setX(self.size().width()-AXIS_WIDTH-5)


def style_axes(plot, background):
    for direction in ('left', 'bottom'):
        axis = plot.getAxis(direction)
        axis.observation_background = background
        axis.picture = None
        axis.update()
