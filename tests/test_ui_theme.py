# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Tests for CATK Dark/Light/System UI theme switching, live refresh, and persistence."""
from __future__ import annotations

import json

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

from core.signal_store import SignalSeries
from gui import observation_style, ui_style
from gui.brand_logo import DARK_COLOURS, LIGHT_COLOURS


@pytest.fixture()
def restore_theme(qapp):
    saved_palette = QPalette(qapp.palette())
    saved_theme = ui_style.active_theme()
    try:
        saved_scheme = qapp.styleHints().colorScheme()
    except AttributeError:
        saved_scheme = None
    yield
    try:
        if saved_scheme is not None and hasattr(qapp.styleHints(), 'setColorScheme'):
            qapp.styleHints().setColorScheme(saved_scheme)
    except AttributeError:
        pass
    ui_style.apply_app_theme(saved_theme, qapp)
    qapp.setPalette(saved_palette)
    qapp.processEvents()


def _make_window(qapp, monkeypatch, tmp_path):
    from gui.main_window import MainWindow

    monkeypatch.setattr(MainWindow, '_settings_folder', staticmethod(lambda: tmp_path))
    return MainWindow('CATK', 'v00.02.02+test')


def _make_series(name: str) -> SignalSeries:
    ts = np.linspace(0.0, 5.0, 50)
    return SignalSeries(
        channel=1,
        message_name='HVAC',
        message_id=0x100,
        signal_name=name,
        unit='degC',
        timestamps=ts,
        values=np.sin(ts) * 10.0 + 20.0,
        raw_values=[],
        has_labels=False,
    )


def test_default_startup_uses_dark_theme(qapp, restore_theme, monkeypatch, tmp_path):
    window = _make_window(qapp, monkeypatch, tmp_path)
    try:
        assert ui_style.active_theme() == 'dark'
        assert observation_style.active_theme() == 'dark'
        assert qapp.palette().color(QPalette.ColorRole.Window).lightness() < 128
        assert window.brand_logo.colours() is DARK_COLOURS
        assert ui_style.DARK_TOKENS.surface in window.styleSheet()
        assert ui_style.DARK_TOKENS.surface in window.title_row.styleSheet()
        assert window.theme_toggle_btn.isChecked()
        assert window.theme_toggle_btn.text() == '夜间'
        assert window._theme_actions['dark'].isChecked()
    finally:
        window.close()
        qapp.processEvents()


def test_live_toggle_updates_chrome_legends_and_logo(qapp, restore_theme, monkeypatch, tmp_path):
    window = _make_window(qapp, monkeypatch, tmp_path)
    try:
        window.plot_panel.add_series('sig_a', _make_series('CabTemp'))
        window.plot_panel.add_series('sig_b', _make_series('EvapTemp'))
        qapp.processEvents()

        # Start in dark mode: legend widget and item foreground use dark tokens.
        assert len(window.plot_panel._window_widgets) >= 1
        widget, tree = next(iter(window.plot_panel._window_widgets.values()))
        item = next(iter(tree.rows.values()))
        assert ui_style.DARK_TOKENS.surface in widget.styleSheet()
        assert item.foreground(0).color().name() == QColor(observation_style.text_color('dark')).name()
        assert ui_style.DARK_TOKENS.drop_line in tree._drop_line.styleSheet()

        # Click the 1-click toggle button -> switches live to light mode.
        window.theme_toggle_btn.click()
        qapp.processEvents()

        assert ui_style.active_theme() == 'light'
        assert observation_style.active_theme() == 'light'
        assert qapp.palette().color(QPalette.ColorRole.Window).lightness() >= 128
        assert window.brand_logo.colours() is LIGHT_COLOURS
        assert not window.theme_toggle_btn.isChecked()
        assert window.theme_toggle_btn.text() == '日间'
        assert window._theme_actions['light'].isChecked()
        assert ui_style.LIGHT_TOKENS.surface in window.styleSheet()
        assert ui_style.LIGHT_TOKENS.surface in window.log_explorer.styleSheet()
        assert ui_style.LIGHT_TOKENS.surface in window.signal_tree.styleSheet()
        assert ui_style.LIGHT_TOKENS.surface in window.playback.styleSheet()
        assert ui_style.LIGHT_TOKENS.surface in window.plot_button_row.styleSheet()
        assert ui_style.LIGHT_TOKENS.card in window.bottom_tabs.styleSheet()
        for bar in window._dock_title_bars:
            assert ui_style.LIGHT_TOKENS.surface_alt in bar.styleSheet()
        assert ui_style.LIGHT_TOKENS.surface in widget.styleSheet()
        assert item.foreground(0).color().name() == QColor(observation_style.text_color('light')).name()
        assert ui_style.LIGHT_TOKENS.drop_line in tree._drop_line.styleSheet()

        # Toggle back to dark mode -> live-refreshes back.
        window.theme_toggle_btn.click()
        qapp.processEvents()

        assert ui_style.active_theme() == 'dark'
        assert window.brand_logo.colours() is DARK_COLOURS
        assert window.theme_toggle_btn.isChecked()
        assert ui_style.DARK_TOKENS.surface in widget.styleSheet()
        assert item.foreground(0).color().name() == QColor(observation_style.text_color('dark')).name()
    finally:
        window.close()
        qapp.processEvents()


def test_theme_persists_across_window_restarts(qapp, restore_theme, monkeypatch, tmp_path):
    first = _make_window(qapp, monkeypatch, tmp_path)
    try:
        first.set_ui_theme('light')
        qapp.processEvents()
        saved = json.loads((tmp_path / 'osvanta_user_settings.json').read_text(encoding='utf-8'))
        assert saved['ui_theme'] == 'light'
    finally:
        first.close()
        qapp.processEvents()

    second = _make_window(qapp, monkeypatch, tmp_path)
    try:
        assert ui_style.active_theme() == 'light'
        assert second.brand_logo.colours() is LIGHT_COLOURS
        assert second._theme_actions['light'].isChecked()
        second.set_ui_theme('dark')
        saved = json.loads((tmp_path / 'osvanta_user_settings.json').read_text(encoding='utf-8'))
        assert saved['ui_theme'] == 'dark'
    finally:
        second.close()
        qapp.processEvents()


def test_system_mode_resolves_cleanly(qapp, restore_theme, monkeypatch, tmp_path):
    window = _make_window(qapp, monkeypatch, tmp_path)
    try:
        resolved = window.set_ui_theme('system')
        qapp.processEvents()
        assert resolved in ('dark', 'light')
        assert window._theme_actions['system'].isChecked()
        saved = json.loads((tmp_path / 'osvanta_user_settings.json').read_text(encoding='utf-8'))
        assert saved['ui_theme'] == 'system'
        assert ui_style.normalise_theme_mode('unknown-value') == 'dark'
    finally:
        window.close()
        qapp.processEvents()
