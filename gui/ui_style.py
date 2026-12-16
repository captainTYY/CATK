# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Unified visual tokens, QPalette, and scoped QSS for CATK light and dark themes."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from gui import observation_style

THEME_MODES = ('dark', 'light', 'system')
DEFAULT_THEME_MODE = 'dark'


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    surface: str
    surface_alt: str
    card: str
    control_bg: str
    border: str
    control_border: str
    control_hover_border: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_soft_text: str
    accent_soft_border: str
    accent_fg: str
    ink: str
    ink_secondary: str
    ink_muted: str
    header_ink: str
    status_ink: str
    danger: str
    danger_soft: str
    danger_border: str
    debug_badge: str
    scrollbar: str
    scrollbar_hover: str
    toolbar_sep: str
    toolbar_hover: str
    toolbar_hover_border: str
    toolbar_pressed: str
    toolbar_checked_hover: str
    toggle_checked_bg: str
    toggle_checked_ink: str
    toggle_checked_border: str
    toggle_checked_hover: str
    dock_btn_hover: str
    playback_border: str
    item_hover: str
    tab_hover: str
    divider_legend: str
    list_grip: str
    drag_handle_bg: str
    drag_handle_hover: str
    drag_handle_hover_active: str
    drag_handle_dot: str
    drag_handle_dot_active: str
    drag_handle_idle: str
    drag_handle_multi_idle: str
    drop_line: str
    menu_bg: str
    menu_ink: str
    menu_border: str
    menu_sel_bg: str
    menu_sel_ink: str
    menu_disabled: str
    menu_sep: str
    valid_ink: str
    invalid_ink: str


LIGHT_TOKENS = ThemeTokens(
    name='light',
    surface='#f6f7f9',
    surface_alt='#f1f3f6',
    card='#ffffff',
    control_bg='#ffffff',
    border='#dde2e8',
    control_border='#cfd6df',
    control_hover_border='#9eb3c9',
    accent='#2b5b84',
    accent_hover='#234c6f',
    accent_soft='#e6eff7',
    accent_soft_text='#1d4363',
    accent_soft_border='#b3cbe0',
    accent_fg='#ffffff',
    ink='#1e242c',
    ink_secondary='#576270',
    ink_muted='#8a94a0',
    header_ink='#334155',
    status_ink='#475569',
    danger='#b91c1c',
    danger_soft='#fef2f2',
    danger_border='#fecaca',
    debug_badge='#dc2626',
    scrollbar='#cbd5e1',
    scrollbar_hover='#94a3b8',
    toolbar_sep='#d8dfe7',
    toolbar_hover='#eaf0f6',
    toolbar_hover_border='#cfdbe7',
    toolbar_pressed='#dce7f2',
    toolbar_checked_hover='#d8e7f4',
    toggle_checked_bg='#2b5b84',
    toggle_checked_ink='#ffffff',
    toggle_checked_border='#2b5b84',
    toggle_checked_hover='#234c6f',
    dock_btn_hover='#e2e8f0',
    playback_border='#e4e8ee',
    item_hover='#eef2f6',
    tab_hover='#edf1f5',
    divider_legend='#64748b',
    list_grip='#94a3b8',
    drag_handle_bg='#f6f7f9',
    drag_handle_hover='#e2e8f0',
    drag_handle_hover_active='#dbeafe',
    drag_handle_dot='#64748b',
    drag_handle_dot_active='#2b5b84',
    drag_handle_idle='#e2e8f0',
    drag_handle_multi_idle='#cbd5e1',
    drop_line='#2b5b84',
    menu_bg='#ffffff',
    menu_ink='#1e242c',
    menu_border='#cfd6df',
    menu_sel_bg='#e6eff7',
    menu_sel_ink='#1d4363',
    menu_disabled='#8a94a0',
    menu_sep='#dde2e8',
    valid_ink='#187a28',
    invalid_ink='#b00020',
)

DARK_TOKENS = ThemeTokens(
    name='dark',
    surface='#161b22',
    surface_alt='#1c232d',
    card='#0f141a',
    control_bg='#212936',
    border='#2a3441',
    control_border='#384556',
    control_hover_border='#5c82a8',
    accent='#5ca4e6',
    accent_hover='#75b5ee',
    accent_soft='#1c334a',
    accent_soft_text='#93ccff',
    accent_soft_border='#315b84',
    accent_fg='#0b131e',
    ink='#e6edf3',
    ink_secondary='#9aa7b8',
    ink_muted='#687586',
    header_ink='#cbd5e1',
    status_ink='#94a3b8',
    danger='#f87171',
    danger_soft='#35181c',
    danger_border='#7f2d36',
    debug_badge='#f87171',
    scrollbar='#364354',
    scrollbar_hover='#4f6178',
    toolbar_sep='#2a3441',
    toolbar_hover='#222b38',
    toolbar_hover_border='#354457',
    toolbar_pressed='#2a3646',
    toolbar_checked_hover='#24405c',
    toggle_checked_bg='#5ca4e6',
    toggle_checked_ink='#0b131e',
    toggle_checked_border='#75b5ee',
    toggle_checked_hover='#75b5ee',
    dock_btn_hover='#263140',
    playback_border='#232c38',
    item_hover='#1e2733',
    tab_hover='#1e2733',
    divider_legend='#5c6b7e',
    list_grip='#4c5a6c',
    drag_handle_bg='#161b22',
    drag_handle_hover='#222c3a',
    drag_handle_hover_active='#1c334a',
    drag_handle_dot='#94a3b8',
    drag_handle_dot_active='#5ca4e6',
    drag_handle_idle='#26303d',
    drag_handle_multi_idle='#3b4a5e',
    drop_line='#5ca4e6',
    menu_bg='#1b222c',
    menu_ink='#e6edf3',
    menu_border='#344152',
    menu_sel_bg='#243b55',
    menu_sel_ink='#e6edf3',
    menu_disabled='#687586',
    menu_sep='#2a3441',
    valid_ink='#4ade80',
    invalid_ink='#f87171',
)

_ACTIVE_THEME = 'light'
_INITIAL_SYSTEM_SCHEME: Qt.ColorScheme | None = None


def normalise_theme_mode(mode: object) -> str:
    if isinstance(mode, str):
        value = mode.strip().lower()
        if value in THEME_MODES:
            return value
    return DEFAULT_THEME_MODE


def _capture_system_scheme(app: QApplication | None) -> Qt.ColorScheme | None:
    global _INITIAL_SYSTEM_SCHEME
    if _INITIAL_SYSTEM_SCHEME is None and app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
                _INITIAL_SYSTEM_SCHEME = scheme
        except AttributeError:
            pass
    return _INITIAL_SYSTEM_SCHEME


def resolve_theme(mode: str, app: QApplication | None = None) -> str:
    normalised = normalise_theme_mode(mode)
    if normalised in ('dark', 'light'):
        return normalised
    target_app = app or QApplication.instance()
    if isinstance(target_app, QApplication):
        scheme = None
        try:
            current = target_app.styleHints().colorScheme()
            if current in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
                scheme = current
        except AttributeError:
            pass
        if scheme is None:
            scheme = _capture_system_scheme(target_app)
        if scheme == Qt.ColorScheme.Dark:
            return 'dark'
        if scheme == Qt.ColorScheme.Light:
            return 'light'
        if target_app.palette().color(QPalette.ColorRole.Window).lightness() < 128:
            return 'dark'
        return 'light'
    return 'dark'


def active_theme() -> str:
    return _ACTIVE_THEME


def tokens(theme: str | None = None) -> ThemeTokens:
    resolved = 'dark' if (theme or _ACTIVE_THEME) == 'dark' else 'light'
    return DARK_TOKENS if resolved == 'dark' else LIGHT_TOKENS


def _scrollbar_qss(t: ThemeTokens) -> str:
    return f'''
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {t.scrollbar};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t.scrollbar_hover};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {t.scrollbar};
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {t.scrollbar_hover};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}
'''


def _input_and_combo_qss(t: ThemeTokens) -> str:
    return f'''
QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {t.card};
    color: {t.ink};
    border: 1px solid {t.control_border};
    border-radius: 5px;
    padding: 4px 8px;
    selection-background-color: {t.accent_soft};
    selection-color: {t.ink};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {t.accent};
}}
QComboBox {{
    background: {t.control_bg};
    color: {t.ink};
    border: 1px solid {t.control_border};
    border-radius: 5px;
    padding: 3px 22px 3px 8px;
    min-height: 20px;
}}
QComboBox:hover {{
    border-color: {t.control_hover_border};
}}
QComboBox:focus {{
    border-color: {t.accent};
}}
QComboBox:disabled {{
    background: {t.surface_alt};
    color: {t.ink_muted};
    border-color: {t.border};
}}
QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QComboBox QAbstractItemView {{
    background: {t.menu_bg};
    color: {t.menu_ink};
    border: 1px solid {t.control_border};
    selection-background-color: {t.accent_soft};
    selection-color: {t.accent_soft_text};
}}
'''


def menu_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return f'''
QMenu {{
    background-color: {t.menu_bg};
    color: {t.menu_ink};
    border: 1px solid {t.menu_border};
    padding: 4px 0;
}}
QMenu::item {{
    background-color: transparent;
    color: {t.menu_ink};
    padding: 5px 24px 5px 12px;
}}
QMenu::item:selected {{
    background-color: {t.menu_sel_bg};
    color: {t.menu_sel_ink};
}}
QMenu::item:disabled {{
    color: {t.menu_disabled};
}}
QMenu::separator {{
    height: 1px;
    background: {t.menu_sep};
    margin: 3px 0;
}}
'''


def main_window_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return f'''
QMainWindow {{
    background: {t.surface};
    color: {t.ink};
}}
QMainWindow::separator {{
    width: 1px;
    height: 1px;
    background: {t.border};
}}
QSplitter::handle {{
    background: {t.border};
}}
QDockWidget {{
    border: none;
    background: {t.surface};
    color: {t.ink};
}}
QStatusBar {{
    background: {t.surface};
    color: {t.status_ink};
    border-top: 1px solid {t.border};
}}
QToolTip {{
    background: {t.menu_bg};
    color: {t.menu_ink};
    border: 1px solid {t.menu_border};
    padding: 4px 6px;
}}
{menu_qss(t.name)}
{_scrollbar_qss(t)}
'''


def title_bar_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return f'''
QWidget#titleRow {{
    background: {t.surface};
    border-bottom: 1px solid {t.border};
}}
QToolBar {{
    background: transparent;
    border: none;
    spacing: 2px;
    padding: 2px 4px;
}}
QToolBar::separator {{
    background: {t.toolbar_sep};
    width: 1px;
    margin: 6px 5px;
}}
QToolButton {{
    background: transparent;
    color: {t.ink};
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 4px 8px;
}}
QToolButton:hover {{
    background: {t.toolbar_hover};
    border-color: {t.toolbar_hover_border};
}}
QToolButton:pressed {{
    background: {t.toolbar_pressed};
}}
QToolButton:checked {{
    background: {t.accent_soft};
    color: {t.accent_soft_text};
    border: 1px solid {t.accent_soft_border};
}}
QToolButton:checked:hover {{
    background: {t.toolbar_checked_hover};
}}
QToolButton:disabled {{
    color: {t.ink_muted};
}}
QToolButton#themeToggleBtn {{
    background: {t.control_bg};
    color: {t.ink};
    border: 1px solid {t.control_border};
    border-radius: 5px;
    padding: 2px 8px;
    margin: 4px 6px 4px 2px;
    font-size: 11px;
    font-weight: 600;
}}
QToolButton#themeToggleBtn:hover {{
    background: {t.toolbar_hover};
    border-color: {t.control_hover_border};
}}
QToolButton#themeToggleBtn:checked {{
    background: {t.toggle_checked_bg};
    color: {t.toggle_checked_ink};
    border: 1px solid {t.toggle_checked_border};
}}
QToolButton#themeToggleBtn:checked:hover {{
    background: {t.toggle_checked_hover};
}}
QToolButton::menu-indicator {{
    subcontrol-origin: padding;
    subcontrol-position: right center;
    right: 4px;
}}
QToolButton[popupMode="2"] {{
    padding-right: 16px;
}}
'''


def dock_title_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return f'''
QWidget#dockTitleBar {{
    background: {t.surface_alt};
    border-bottom: 1px solid {t.border};
}}
QWidget#dockTitleBar QLabel {{
    color: {t.header_ink};
    font-size: 12px;
    font-weight: 600;
    padding: 2px 2px;
}}
QWidget#dockTitleBar QToolButton {{
    background: transparent;
    color: {t.ink_secondary};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 1px 5px;
    min-width: 20px;
    min-height: 20px;
}}
QWidget#dockTitleBar QToolButton:hover {{
    background: {t.dock_btn_hover};
    color: {t.ink};
}}
'''


def plot_toolbar_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return observation_style.controls_qss(t.name) + f'''
QWidget#plotButtonRow {{
    background: {t.surface};
    border-bottom: 1px solid {t.border};
}}
'''


def playback_bar_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return observation_style.controls_qss(t.name) + _input_and_combo_qss(t) + f'''
QWidget#playbackBar {{
    background: {t.surface};
    border-bottom: 1px solid {t.playback_border};
}}
QLabel#projectBadge {{
    background: {t.accent_soft};
    color: {t.accent_soft_text};
    border: 1px solid {t.accent_soft_border};
    border-radius: 4px;
    padding: 2px 8px;
    font-weight: 600;
}}
QLabel#timeReadout {{
    color: {t.ink_secondary};
    padding: 0 2px;
}}
'''


def log_explorer_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return observation_style.controls_qss(t.name) + _input_and_combo_qss(t) + f'''
QWidget#LogExplorerPanel {{
    background: {t.surface};
}}
QLabel#mutedHint {{
    color: {t.ink_secondary};
    padding: 2px 2px;
}}
QTreeView {{
    background: {t.card};
    color: {t.ink};
    border: 1px solid {t.border};
    border-radius: 6px;
    outline: none;
    padding: 2px;
}}
QTreeView::item {{
    min-height: 22px;
    border-radius: 4px;
    padding: 1px 4px;
}}
QTreeView::item:hover:!selected {{
    background: {t.item_hover};
}}
QTreeView::item:selected {{
    background: {t.accent_soft};
    color: {t.accent_soft_text};
}}
QHeaderView {{
    background: {t.surface_alt};
    border: none;
}}
QHeaderView::section {{
    background: {t.surface_alt};
    color: {t.header_ink};
    border: none;
    border-bottom: 1px solid {t.border};
    border-right: 1px solid {t.border};
    padding: 3px 6px;
    font-weight: 600;
}}
QHeaderView::section:last {{
    border-right: none;
}}
QHeaderView::section:hover {{
    background: {t.item_hover};
}}
'''


def signal_tree_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return observation_style.controls_qss(t.name) + _input_and_combo_qss(t) + f'''
QWidget#SignalTreePanel {{
    background: {t.surface};
}}
QTreeWidget {{
    background: {t.card};
    color: {t.ink};
    border: 1px solid {t.border};
    border-radius: 6px;
    outline: none;
}}
QTreeWidget::item {{
    min-height: 21px;
    padding: 1px 4px;
}}
QTreeWidget::item:hover:!selected {{
    background: {t.item_hover};
}}
QTreeWidget::item:selected {{
    background: {t.accent_soft};
    color: {t.accent_soft_text};
}}
QHeaderView::section {{
    background: {t.surface_alt};
    color: {t.header_ink};
    border: 1px solid {t.border};
    border-radius: 4px;
    padding: 3px 6px;
    font-weight: 600;
}}
'''


def bottom_tabs_qss(theme: str | None = None) -> str:
    t = tokens(theme)
    return f'''
QTabWidget#bottomTabs::pane {{
    border: none;
    border-top: 1px solid {t.border};
    background: {t.card};
}}
QTabWidget#bottomTabs QTabBar::tab {{
    background: transparent;
    color: {t.ink_secondary};
    padding: 5px 12px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabWidget#bottomTabs QTabBar::tab:hover {{
    color: {t.ink};
    background: {t.tab_hover};
}}
QTabWidget#bottomTabs QTabBar::tab:selected {{
    color: {t.accent};
    font-weight: 600;
    border-bottom: 2px solid {t.accent};
}}
QTabWidget#bottomTabs QTextEdit {{
    background: {t.card};
    color: {t.ink};
    border: none;
    padding: 6px 8px;
}}
'''


def build_palette(theme: str) -> QPalette:
    t = tokens(theme)
    palette = QPalette()
    window = QColor(t.surface)
    base = QColor(t.card)
    alt_base = QColor(t.surface_alt)
    ink = QColor(t.ink)
    muted = QColor(t.ink_muted)
    button = QColor(t.control_bg)
    accent = QColor(t.accent)
    accent_fg = QColor(t.accent_fg)
    tooltip_bg = QColor(t.menu_bg)
    tooltip_ink = QColor(t.menu_ink)
    mid = QColor(t.border)
    midlight = QColor(t.control_border)

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        palette.setColor(group, QPalette.ColorRole.Window, window)
        palette.setColor(group, QPalette.ColorRole.WindowText, ink)
        palette.setColor(group, QPalette.ColorRole.Base, base)
        palette.setColor(group, QPalette.ColorRole.AlternateBase, alt_base)
        palette.setColor(group, QPalette.ColorRole.ToolTipBase, tooltip_bg)
        palette.setColor(group, QPalette.ColorRole.ToolTipText, tooltip_ink)
        palette.setColor(group, QPalette.ColorRole.Text, ink)
        palette.setColor(group, QPalette.ColorRole.PlaceholderText, muted)
        palette.setColor(group, QPalette.ColorRole.Button, button)
        palette.setColor(group, QPalette.ColorRole.ButtonText, ink)
        palette.setColor(group, QPalette.ColorRole.BrightText, QColor('#ffffff'))
        palette.setColor(group, QPalette.ColorRole.Link, accent)
        palette.setColor(group, QPalette.ColorRole.Highlight, accent)
        palette.setColor(group, QPalette.ColorRole.HighlightedText, accent_fg)
        palette.setColor(group, QPalette.ColorRole.Mid, mid)
        palette.setColor(group, QPalette.ColorRole.Midlight, midlight)

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window, window)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, alt_base)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, alt_base)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, muted)
    return palette


def _sync_legacy_exports(resolved: str) -> None:
    global SURFACE, SURFACE_ALT, CARD, BORDER, CONTROL_BORDER, CONTROL_HOVER_BORDER
    global ACCENT, ACCENT_HOVER, ACCENT_SOFT, ACCENT_SOFT_TEXT, ACCENT_SOFT_BORDER
    global INK, INK_SECONDARY, INK_MUTED, DANGER, DANGER_SOFT, DANGER_BORDER
    global MAIN_WINDOW_QSS, TITLE_BAR_QSS, DOCK_TITLE_QSS, PLOT_TOOLBAR_QSS
    global PLAYBACK_BAR_QSS, LOG_EXPLORER_QSS, SIGNAL_TREE_QSS, BOTTOM_TABS_QSS

    t = tokens(resolved)
    SURFACE = t.surface
    SURFACE_ALT = t.surface_alt
    CARD = t.card
    BORDER = t.border
    CONTROL_BORDER = t.control_border
    CONTROL_HOVER_BORDER = t.control_hover_border
    ACCENT = t.accent
    ACCENT_HOVER = t.accent_hover
    ACCENT_SOFT = t.accent_soft
    ACCENT_SOFT_TEXT = t.accent_soft_text
    ACCENT_SOFT_BORDER = t.accent_soft_border
    INK = t.ink
    INK_SECONDARY = t.ink_secondary
    INK_MUTED = t.ink_muted
    DANGER = t.danger
    DANGER_SOFT = t.danger_soft
    DANGER_BORDER = t.danger_border

    MAIN_WINDOW_QSS = main_window_qss(resolved)
    TITLE_BAR_QSS = title_bar_qss(resolved)
    DOCK_TITLE_QSS = dock_title_qss(resolved)
    PLOT_TOOLBAR_QSS = plot_toolbar_qss(resolved)
    PLAYBACK_BAR_QSS = playback_bar_qss(resolved)
    LOG_EXPLORER_QSS = log_explorer_qss(resolved)
    SIGNAL_TREE_QSS = signal_tree_qss(resolved)
    BOTTOM_TABS_QSS = bottom_tabs_qss(resolved)


def apply_app_theme(mode: str, app: QApplication | None = None) -> str:
    """Apply light/dark/system theme to observation_style, exports, and Qt app."""
    global _ACTIVE_THEME
    target_app = app or QApplication.instance()
    normalised = normalise_theme_mode(mode)
    if isinstance(target_app, QApplication):
        _capture_system_scheme(target_app)
        if normalised == 'system':
            try:
                hints = target_app.styleHints()
                if hasattr(hints, 'setColorScheme'):
                    hints.setColorScheme(Qt.ColorScheme.Unknown)
            except AttributeError:
                pass
    resolved = resolve_theme(normalised, target_app if isinstance(target_app, QApplication) else None)
    _ACTIVE_THEME = resolved
    observation_style.set_theme(resolved)
    _sync_legacy_exports(resolved)

    if isinstance(target_app, QApplication):
        if normalised != 'system':
            try:
                hints = target_app.styleHints()
                if hasattr(hints, 'setColorScheme'):
                    hints.setColorScheme(
                        Qt.ColorScheme.Dark if resolved == 'dark' else Qt.ColorScheme.Light
                    )
            except AttributeError:
                pass
        # Under offscreen or styles that do not auto-switch QPalette via
        # setColorScheme, enforce a matching QPalette so BrandLogo, plot_icons,
        # TabularView, and PlotPanel headers match the active QSS theme.
        palette_dark = target_app.palette().color(QPalette.ColorRole.Window).lightness() < 128
        if palette_dark != (resolved == 'dark'):
            target_app.setPalette(build_palette(resolved))
    return resolved


_sync_legacy_exports(_ACTIVE_THEME)
