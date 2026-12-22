import numpy as np
import pytest
from PySide6.QtCore import QPointF

from core.signal_store import SignalSeries
from gui.plot_widget import PlotPanel
from gui import plot_windows


def series(name, unit='V', value=1):
    return SignalSeries(channel=1, message_name='Message', message_id=1, signal_name=name,
                        unit=unit, timestamps=np.arange(101, dtype=float)/10,
                        values=np.arange(101, dtype=float)*value)


@pytest.fixture
def windows(qapp):
    panel = PlotPanel()
    panel.resize(1350, 650)
    panel.show()
    panel.set_windows(True)
    yield panel
    panel.close()
    qapp.processEvents()


def test_list_divider_drags_all_signal_lists_and_tracks_the_ruler(windows, qapp):
    from PySide6.QtCore import QPoint
    from tests.test_edge_tab import drag

    panel = windows
    grip = panel.window_list_grip
    settle(qapp)
    assert grip.isVisible()
    empty_list = panel._window_widgets[0][1]
    initial = empty_list.width()
    drag(grip, dx=-72)
    settle(qapp)
    assert empty_list.width() == initial - 72

    for index in range(3):
        if index:
            panel.new_window()
        signal = series(f'WidthTest_{index}')
        panel.add_series(signal.key, signal)
    settle(qapp)
    trees = [tree for _widget, tree in panel._window_widgets.values()]
    assert {tree.width() for tree in trees} == {initial - 72}
    drag(grip, dx=104)
    settle(qapp)
    assert {tree.width() for tree in trees} == {initial + 32}
    assert all(tree.topLevelItemCount() == 1 for tree in trees)
    edge = trees[0].mapToGlobal(QPoint(trees[0].width(), 0)).x()
    assert abs(grip.mapToGlobal(QPoint(grip.THICKNESS//2, 0)).x() - edge) <= 1
    assert abs(panel.window_ruler.mapToGlobal(QPoint()).x() - edge) <= 1

    drag(grip, dx=-3000)
    settle(qapp)
    assert {tree.width() for tree in trees} == {grip.MIN_WIDTH}
    panel.set_stacked(True)
    settle(qapp)
    assert grip.isHidden()
    panel.set_windows(True)
    settle(qapp)
    assert {tree.width() for _widget, tree in panel._window_widgets.values()} == {grip.MIN_WIDTH}


@pytest.mark.parametrize(('fraction', 'delta', 'factor'), [(.2, 120, .8), (.75, -120, 1.25)])
def test_timeline_wheel_anchors_time_under_the_pointer(windows, qapp, fraction, delta, factor):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QWheelEvent
    from tests.test_edge_tab import drag

    panel = windows
    for index in range(2):
        if index:
            panel.new_window()
        signal = series(f'ZoomTest_{index}', value=index + 1)
        panel.add_series(signal.key, signal)
    settle(qapp)
    drag(panel.window_list_grip, dx=72)
    settle(qapp)

    ruler = panel.window_ruler
    graph = panel.glw
    view = panel._driving_vb()
    view.setXRange(20, 100, padding=0)
    settle(qapp)
    y_ranges = [plot.vb.viewRange()[1] for plot in panel._stacked_plots]
    anchor = 20 + 80 * fraction

    def pointer_x():
        scene = view.mapViewToScene(QPointF(anchor, 0))
        viewport = graph.viewportTransform().map(scene)
        return ruler.mapFromGlobal(graph.viewport().mapToGlobal(viewport)).x()

    position = QPointF(pointer_x(), 18)
    assert ruler.rect().contains(position.toPoint())
    event = QWheelEvent(position, ruler.mapToGlobal(position), QPoint(), QPoint(0, delta),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    qapp.sendEvent(ruler, event)
    settle(qapp)

    assert event.isAccepted()
    assert pointer_x() == pytest.approx(position.x(), abs=.01)
    bounds = [anchor + (edge - anchor) * factor for edge in (20, 100)]
    for plot, y_range in zip(panel._stacked_plots, y_ranges):
        x, y = plot.vb.viewRange()
        assert x == pytest.approx(bounds)
        assert y == pytest.approx(y_range)


def test_each_window_has_its_own_list_and_one_source_of_data(windows, qapp):
    panel = windows
    assert panel.table_panel.isHidden()
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    qapp.processEvents()
    assert len(panel._stacked_plots) == 2
    assert list(panel._window_widgets[0][1].rows) == [a.key]
    assert list(panel._window_widgets[1][1].rows) == [b.key]
    assert panel._items[a.key].series is a
    assert panel._items[b.key].series is b
    assert panel.window_ruler.isVisible()
    assert all(not plot.getAxis('bottom').style['showValues'] for plot in panel._stacked_plots)
    plot_windows.activate(panel, 1)
    panel.add_series(a.key, a)
    assert panel._stacked_row_keys == [[], [a.key, b.key]]


@pytest.mark.parametrize('count', [1, 3, 6])
def test_only_the_top_window_reserves_space_for_signal_column_headings(windows, qapp, count):
    from PySide6.QtCore import QPoint
    panel = windows
    signals = [series(f'Signal_{index}') for index in range(count)]
    for index, signal in enumerate(signals):
        if index:
            panel.new_window()
        panel.add_series(signal.key, signal)
    panel.set_cursor1_enabled(True)
    panel.set_cursor2_enabled(True)
    panel.move_cursor1(3)
    panel.move_cursor2(4)
    settle(qapp)
    for index, spec in enumerate(panel.window_layout()):
        tree = panel._window_widgets[spec['id']][1]
        assert tree.isHeaderHidden() == (index > 0)
        assert tree.header().isVisible() == (index == 0)
        viewport_top = tree.viewport().mapTo(tree, QPoint()).y()
        assert viewport_top == (tree.header().height() if index == 0 else 0)
        item = tree.rows[signals[index].key]
        assert tree.visualItemRect(item).top() == 0
        assert item.text(1) == '30.000' and item.text(2) == '40.000'
        assert panel._items[signals[index].key].series is signals[index]


def test_single_signal_header_follows_window_order_close_undo_and_restore(windows, qapp):
    panel = windows
    for index in range(3):
        if index:
            panel.new_window()
        signal = series(f'Signal_{index}')
        panel.add_series(signal.key, signal)
    settle(qapp)
    originals = {key: item.series for key, item in panel._items.items()}

    def check_top(identifier):
        settle(qapp)
        visible = [spec['id'] for spec in panel.window_layout()
                   if panel._window_widgets[spec['id']][1].header().isVisible()]
        assert visible == [identifier]

    check_top(0)
    plot_windows.move_window(panel, panel._window_specs[0], 1)
    check_top(1)
    saved = panel.window_layout()
    plot_windows.close_window(panel, panel._window_specs[0])
    check_top(0)
    panel.undo()
    check_top(1)
    panel.apply_window_layout(saved)
    panel.resize(1100, 700)
    check_top(1)
    assert all(panel._items[key].series is value for key, value in originals.items())
    panel.set_stacked(True)
    panel.set_windows(True)
    check_top(1)


def test_x_range_cursors_and_readouts_follow_in_both_directions(windows, qapp):
    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    panel.set_cursor1_enabled(True)
    panel.set_cursor2_enabled(True)
    qapp.processEvents()
    panel._stacked_plots[1].setXRange(2, 4, padding=0)
    qapp.processEvents()
    assert panel._stacked_plots[0].vb.viewRange()[0] == pytest.approx([2, 4], abs=.03)
    panel._stacked_c1_lines[1].setPos(3)
    panel._stacked_c2_lines[0].setPos(3.5)
    assert panel.v_line.value() == pytest.approx(3)
    assert panel._stacked_c1_lines[0].value() == pytest.approx(3)
    assert panel._stacked_c2_lines[1].value() == pytest.approx(3.5)
    assert panel._window_widgets[0][1].rows[a.key].text(1) == '30.000'
    assert panel._window_widgets[1][1].rows[b.key].text(2) == '35.000'


@pytest.mark.parametrize('column', [1, 2])
def test_cursor_move_repaints_every_embedded_signal_list(windows, qapp, column):
    from PySide6.QtWidgets import QStyledItemDelegate

    class PaintedReadout(QStyledItemDelegate):
        value = None

        def paint(self, painter, option, index):
            if index.column() == column:
                self.value = index.data()
            super().paint(painter, option, index)

    panel = windows
    for index in range(5):
        if index:
            panel.new_window()
        signal = series(f'Readout_{index}', value=index+1)
        panel.add_series(signal.key, signal)
    panel.set_cursor1_enabled(True)
    panel.set_cursor2_enabled(True)
    move = panel.move_cursor1 if column == 1 else panel.move_cursor2
    lines = panel._stacked_c1_lines if column == 1 else panel._stacked_c2_lines
    move(2)
    settle(qapp)

    delegates = []
    for _, tree in panel._window_widgets.values():
        delegate = PaintedReadout(tree)
        tree.setItemDelegate(delegate)
        delegates.append(delegate)
    panel.glw.viewport().update()
    settle(qapp)
    assert [delegate.value for delegate in delegates] == [f'{20*i:.3f}' for i in range(1, 6)]

    move(5)
    settle(qapp)
    assert [delegate.value for delegate in delegates] == [f'{50*i:.3f}' for i in range(1, 6)]
    lines[3].setPos(8)
    settle(qapp)
    assert [delegate.value for delegate in delegates] == [f'{80*i:.3f}' for i in range(1, 6)]


@pytest.mark.parametrize('column', [1, 2])
def test_cursor_toggle_hides_its_readouts_without_another_move(windows, qapp, column):
    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    panel.set_cursor1_enabled(True)
    panel.set_cursor2_enabled(True)
    settle(qapp)
    toggle = panel.set_cursor1_enabled if column == 1 else panel.set_cursor2_enabled
    toggle(False)
    settle(qapp)
    for _, tree in panel._window_widgets.values():
        assert tree.isColumnHidden(column)
        assert not tree.isColumnHidden(3-column)


def test_whole_window_axes_switch_and_y_ranges_are_independent(windows, qapp):
    panel = windows
    a, b = series('A', 'V', 1), series('B', 'rpm', 100)
    panel.add_series(a.key, a)
    panel.add_series(b.key, b)
    assert panel._items[a.key].view_box is panel._items[b.key].view_box
    plot_windows.change_axis_mode(panel, 0, 'individual')
    qapp.processEvents()
    assert panel._window_specs[0]['axis_mode'] == 'individual'
    assert panel._items[a.key].view_box is not panel._items[b.key].view_box
    panel.fit_to_window()
    assert panel._items[b.key].view_box.viewRange()[1][1] > 1000
    assert panel._items[a.key].view_box.viewRange()[1][1] < 200
    panel._stacked_plots[0].setXRange(1, 2, padding=0)
    panel.fit_vertical()
    assert panel._items[a.key].view_box.viewRange()[1][1] < 30


def test_legends_use_color_samples_and_keep_names_and_cursor_values_readable(windows, qapp):
    from PySide6.QtCore import Qt
    from gui import observation_style
    panel = windows
    signal = series('Long_signal_name_that_used_to_fill_the_vertical_axis')
    panel.add_series(signal.key, signal, color='#ffff00')
    panel.set_cursor1_enabled(True)
    panel.set_cursor2_enabled(True)
    panel.move_cursor1(3)
    panel.move_cursor2(4)
    settle(qapp)
    tree = panel._window_widgets[0][1]
    item = tree.rows[signal.key]
    assert item.text(0) == signal.signal_name
    assert item.foreground(0).color().name() == observation_style.TEXT
    assert not item.icon(0).isNull()
    assert item.text(1) == '30.000' and item.text(2) == '40.000'
    assert item.textAlignment(1) & Qt.AlignmentFlag.AlignRight
    assert '3.000000' in tree.headerItem().toolTip(1)
    assert panel._items[signal.key].axis.labelText == 'V'
    assert signal.signal_name in panel._items[signal.key].axis.toolTip()
    old_icon = item.icon(0).cacheKey()
    panel.set_series_color(signal.key, '#ff0000')
    assert item.icon(0).cacheKey() != old_icon
    curve = panel._items[signal.key].curve
    data = curve.xData, curve.yData
    old_icon = item.icon(0).cacheKey()
    panel.set_series_line_style(signal.key, 'dash')
    assert item.icon(0).cacheKey() != old_icon
    assert curve.xData is data[0] and curve.yData is data[1]
    item.setCheckState(0, Qt.CheckState.Unchecked)
    settle(qapp)
    assert not panel._items[signal.key].curve.isVisible()
    assert panel._window_widgets[0][1].rows[signal.key].foreground(0).color().name() == observation_style.MUTED
    assert panel._items[signal.key].series is signal


def test_window_axis_labels_follow_units_and_background_without_changing_data(windows, qapp):
    from gui.observation_style import AXIS_WIDTH
    panel = windows
    a, b = series('A', 'V'), series('B', 'rpm', 100)
    panel.add_series(a.key, a)
    panel.add_series(b.key, b)
    assert panel._items[a.key].axis.labelText == 'V / rpm'
    panel._window_specs[0]['axis_mode'] = 'individual'
    panel.redraw()
    settle(qapp)
    assert panel._items[a.key].axis.labelText == 'V'
    assert panel._items[b.key].axis.labelText == 'rpm'
    assert panel._items[b.key].axis.width() == AXIS_WIDTH
    panel.set_background_color('#ffffff')
    settle(qapp)
    for plot in panel._stacked_plots:
        assert plot.getAxis('bottom').observation_background == '#ffffff'
        assert plot.getAxis('bottom').textPen().color().name() == '#000000'
    assert panel._items[a.key].series is a and panel._items[b.key].series is b


def test_window_order_height_close_and_undo(windows, qapp):
    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    second = panel._window_specs[1]
    second['height'] = 350
    plot_windows.move_window(panel, second, -1)
    assert panel._stacked_row_keys == [[b.key], [a.key]]
    assert panel.window_layout()[0]['height'] == 350
    plot_windows.close_window(panel, second)
    assert panel.plotted_keys() == [a.key]
    panel.undo()
    assert panel.plotted_keys() == [a.key, b.key]
    assert len(panel._window_specs) == 2
    assert panel._window_specs[0]['id'] == second['id']


def test_switching_to_legacy_modes_releases_extra_views_and_proxy_widgets(windows, qapp):
    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.add_series(b.key, b)
    panel._window_specs[0]['axis_mode'] = 'individual'
    panel.redraw()
    assert len(panel._window_extra_axes) == 1
    panel.set_stacked(True)
    qapp.processEvents()
    assert not panel._windows_mode
    assert not panel._window_extra_axes
    assert not panel._window_widgets
    assert len(panel._stacked_plots) == 2


def settle(qapp):
    from PySide6.QtTest import QTest
    for _ in range(4):
        qapp.processEvents()
        QTest.qWait(10)


def assert_tiles(panel):
    from PySide6.QtCore import QPoint
    plots = panel._stacked_plots
    assert plots[0].geometry().top() == pytest.approx(0, abs=1)
    for first, second in zip(plots, plots[1:]):
        assert first.geometry().bottom() == pytest.approx(second.geometry().top(), abs=.01)
    assert plots[-1].geometry().bottom()+plot_windows.RULER_HEIGHT == pytest.approx(panel.glw.viewport().height(), abs=1)
    footer_top = panel._cursor_line.mapToGlobal(QPoint()).y()
    assert panel.window_ruler.mapToGlobal(QPoint(0, panel.window_ruler.height())).y() == footer_top
    if panel._stacked_scroll.verticalScrollBar().value() == panel._stacked_scroll.verticalScrollBar().maximum():
        tree = panel._window_widgets[panel._window_specs[-1]['id']][1]
        assert tree.mapToGlobal(QPoint(0, tree.height())).y() == pytest.approx(footer_top, abs=1)
    assert len(panel._window_grips) == len(plots)-1


@pytest.mark.parametrize('size', [(1350, 650), (1450, 950), (1100, 510)])
def test_windows_tile_to_ruler_after_resize_without_rewriting_ratios(windows, qapp, size):
    panel = windows
    panel.new_window()
    panel.new_window()
    for spec, height in zip(panel._window_specs, (160, 320, 160)):
        spec['height'] = height
    panel.resize(*size)
    settle(qapp)
    assert_tiles(panel)
    assert [spec['height'] for spec in panel._window_specs] == [160, 320, 160]
    assert sum(panel._window_heights)+plot_windows.RULER_HEIGHT == panel._stacked_scroll.viewport().height()
    assert min(panel._window_heights) >= plot_windows.MIN_WINDOW_HEIGHT
    assert panel._stacked_scroll.verticalScrollBar().maximum() == 0
    # The only horizontal space between a list and its graph is the Y axis.
    for index, plot in enumerate(panel._stacked_plots):
        widget = panel._window_widgets[panel._window_specs[index]['id']][0]
        proxy = widget.graphicsProxyWidget()
        assert proxy.geometry().right() == pytest.approx(plot.geometry().left(), abs=.01)


def test_overflow_preserves_readable_rows_and_bottom_ruler(windows, qapp):
    panel = windows
    for _ in range(7):
        panel.new_window()
    settle(qapp)
    assert min(panel._window_heights) >= plot_windows.MIN_WINDOW_HEIGHT
    bar = panel._stacked_scroll.verticalScrollBar()
    assert bar.maximum() > 0
    ruler_y = panel.window_ruler.mapToGlobal(panel.window_ruler.rect().topLeft()).y()
    bar.setValue(bar.maximum())
    settle(qapp)
    last = panel.glw.mapFromScene(panel._stacked_plots[-1].geometry().bottomLeft())
    last = panel._stacked_scroll.viewport().mapFromGlobal(panel.glw.viewport().mapToGlobal(last))
    assert last.y()+plot_windows.RULER_HEIGHT == pytest.approx(panel._stacked_scroll.viewport().height(), abs=1)
    assert panel.window_ruler.mapToGlobal(panel.window_ruler.rect().topLeft()).y() == ruler_y
    assert_tiles(panel)
    # A shrinking stack also releases its old minimum height and scrollbar.
    for spec in list(panel._window_specs[2:]):
        plot_windows.close_window(panel, spec)
    settle(qapp)
    assert panel._stacked_scroll.verticalScrollBar().maximum() == 0
    assert_tiles(panel)


def test_divider_drag_changes_only_neighbours_and_undo_restores(windows, qapp):
    from PySide6.QtCore import QPointF, QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    panel = windows
    panel.resize(1350, 950)
    a = series('A')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.new_window()
    settle(qapp)
    panel._driving_vb().setXRange(2, 4, padding=0)
    panel.set_cursor1_enabled(True)
    panel.v_line.setValue(3)
    settle(qapp)
    before = list(panel._window_heights)
    saved = [spec['height'] for spec in panel._window_specs]
    grip = panel._window_grips[0]
    QTest.mousePress(grip, Qt.MouseButton.LeftButton)
    local = QPointF(grip.rect().center())
    global_pos = QPointF(grip.mapToGlobal(grip.rect().center()))+QPointF(0, 40)
    QApplication.sendEvent(grip, QMouseEvent(QEvent.Type.MouseMove, local, global_pos,
                           Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(grip, Qt.MouseButton.LeftButton)
    settle(qapp)
    assert panel._window_heights == [before[0]+40, before[1]-40, before[2]]
    assert_tiles(panel)
    assert panel._items[a.key].series is a
    assert panel._driving_vb().viewRange()[0] == pytest.approx([2, 4], abs=.02)
    assert panel.v_line.value() == 3
    panel.undo()
    settle(qapp)
    assert [spec['height'] for spec in panel._window_specs] == saved
    assert_tiles(panel)


@pytest.mark.parametrize('direction', [-1, 1])
def test_height_drag_allows_thin_and_scrollable_rows_and_restores_layout(windows, qapp, direction):
    from core.analysis_templates import normalise_windows
    from tests.test_edge_tab import drag

    panel = windows
    for index in range(3):
        if index:
            panel.new_window()
        signal = series(f'HeightTest_{index}')
        panel.add_series(signal.key, signal)
    settle(qapp)
    before = panel._window_heights[:]
    grip = panel._window_grips[0]
    thin, tall = (0, 1) if direction < 0 else (1, 0)

    drag(grip, dy=direction*2000)
    settle(qapp)
    assert panel._window_heights[thin] == grip.THICKNESS
    assert panel._window_heights[tall] == before[tall] + 2000
    assert panel._window_heights[2] == before[2]
    assert panel._stacked_scroll.verticalScrollBar().maximum() > 0
    for index in (thin, tall):
        widget, tree = panel._window_widgets[index]
        plot = panel._stacked_plots[index]
        proxy = widget.graphicsProxyWidget()
        assert proxy.geometry().top() == pytest.approx(plot.geometry().top(), abs=.01)
        assert tree.height() == widget.height() == panel._window_heights[index]
        assert plot.geometry().height() == panel._window_heights[index]
    assert_tiles(panel)

    saved = normalise_windows(panel.window_layout())
    panel.undo()
    settle(qapp)
    assert panel._window_heights == before
    panel.apply_window_layout(saved)
    settle(qapp)
    assert panel._window_heights == [window['height'] for window in saved]

    bar = panel._stacked_scroll.verticalScrollBar()
    grip = panel._window_grips[0]
    bar.setValue(max(0, grip.y() - panel._stacked_scroll.viewport().height()//2))
    settle(qapp)
    assert panel._stacked_scroll.viewport().rect().contains(
        grip.mapTo(panel._stacked_scroll.viewport(), grip.rect().center()))
    drag(grip, dy=-direction*50)
    settle(qapp)
    assert panel._window_heights[thin] == grip.THICKNESS + 50
    assert panel._window_heights[tall] == before[tall] + 1950
    assert_tiles(panel)


def test_proportions_and_extreme_ratios_respect_minimum(qapp):
    assert plot_windows.fitted_heights([160, 320, 160], 801) == [200, 401, 200]
    assert plot_windows.fitted_heights([120, 1600, 120], 500) == [120, 260, 120]
    assert plot_windows.fitted_heights([220]*8, 400) == [120]*8


def test_leaving_overflow_restores_legacy_layout_and_clears_handles(windows, qapp):
    panel = windows
    a = series('A')
    panel.add_series(a.key, a)
    for _ in range(7):
        panel.new_window()
    settle(qapp)
    assert panel._stacked_scroll.verticalScrollBar().maximum() > 0
    panel.set_stacked(True)
    settle(qapp)
    assert not panel._window_grips
    assert panel.glw.minimumHeight() == 0
    assert panel.glw.ci.layout.getContentsMargins() == panel._stacked_layout_margins
    assert not panel.window_ruler.isVisible()


def test_zoom_after_cursor_rebuild_supersedes_deferred_old_viewport(windows, qapp):
    panel = windows
    panel.add_series(series('A').key, series('A'))
    panel.new_window()
    settle(qapp)
    panel.set_cursor2_enabled(True)
    # Deliberately zoom before the queued rebuild restore runs.
    panel._stacked_plots[1].setXRange(2, 4, padding=0)
    settle(qapp)
    assert all(plot.vb.viewRange()[0] == pytest.approx([2, 4], abs=.001)
               for plot in panel._stacked_plots)


def test_independent_axes_resize_never_becomes_a_horizontal_zoom(windows, qapp):
    panel = windows
    for name, unit in [('A', 'V'), ('B', 'rpm')]:
        item = series(name, unit)
        panel.add_series(item.key, item)
    panel.new_window()
    panel._window_specs[0]['axis_mode'] = 'individual'
    panel.redraw()
    settle(qapp)
    panel._stacked_plots[1].setXRange(2, 4, padding=0)
    for width, height in [(1550, 900), (1100, 550), (1350, 650)]:
        panel.resize(width, height)
        settle(qapp)
        views = [p.vb for p in panel._stacked_plots]+[view for _axis, view in panel._window_extra_axes]
        assert all(view.viewRange()[0] == pytest.approx([2, 4], abs=.001) for view in views)


@pytest.mark.parametrize('count', [1, 2, 3])
def test_last_signal_list_reaches_the_cursor_information_bar(windows, qapp, count):
    from PySide6.QtCore import QPoint
    panel = windows
    for _ in range(count-1):
        panel.new_window()
    settle(qapp)
    assert panel.glw.isVisible() and panel.window_ruler.isVisible()
    tree = panel._window_widgets[panel._window_specs[-1]['id']][1]
    list_bottom = tree.mapToGlobal(QPoint(0, tree.height())).y()
    information_top = panel._cursor_line.mapToGlobal(QPoint()).y()
    assert list_bottom == pytest.approx(information_top, abs=1)
    # The actual tree occupies the old black strip, not a background patch.
    ruler_left = panel.window_ruler.mapToGlobal(QPoint()).x()
    list_right = tree.mapToGlobal(QPoint(tree.width(), 0)).x()
    assert ruler_left == pytest.approx(list_right, abs=1)


@pytest.mark.parametrize('background', ['#000000', '#353535'])
def test_old_black_strip_is_part_of_the_real_interactive_tree(windows, qapp, background):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QTreeWidgetItem
    panel = windows
    panel.new_window()
    panel.set_background_color(background)
    settle(qapp)
    tree = panel._window_widgets[panel._window_specs[-1]['id']][1]
    footer = panel._cursor_line.mapToGlobal(QPoint())
    target = QPoint(tree.mapToGlobal(QPoint()).x()+40, footer.y()-25)
    image_point = panel.mapFromGlobal(target)
    assert panel.grab().toImage().pixelColor(image_point) == tree.palette().color(QPalette.ColorRole.Base)
    assert panel.grab().toImage().pixelColor(image_point) != QColor(background)
    for number in range(100):
        tree.addTopLevelItem(QTreeWidgetItem([f'Test signal {number}', '1.000']))
    settle(qapp)
    local = tree.viewport().mapFromGlobal(target)
    assert tree.viewport().rect().contains(local)
    assert tree.itemAt(local) is not None


def test_bottom_alignment_survives_reorder_close_undo_and_table_view(windows, qapp):
    panel = windows
    panel.new_window()
    panel.new_window()
    settle(qapp)
    plot_windows.move_window(panel, panel._window_specs[-1], -1)
    settle(qapp)
    assert_tiles(panel)
    plot_windows.close_window(panel, panel._window_specs[-1])
    settle(qapp)
    assert_tiles(panel)
    panel.undo()
    settle(qapp)
    assert_tiles(panel)
    panel.set_table_view(True)
    settle(qapp)
    assert_tiles(panel)
    panel.set_table_view(False)
    settle(qapp)
    assert_tiles(panel)


def test_window_dividers_are_visible_full_width_drag_targets(windows, qapp):
    """The height grips exist to be found: shown at each boundary, spanning
    the viewport, cursor and tooltip saying what they do."""
    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    qapp.processEvents()

    assert len(panel._window_grips) == len(panel._stacked_plots) - 1
    viewport = panel.glw.viewport()
    for index, grip in enumerate(panel._window_grips):
        assert grip.isVisible()
        assert grip.width() == viewport.width()
        bottom = panel._stacked_plots[index].geometry().bottom()
        expected = panel.glw.mapFromScene(QPointF(0, bottom)).y()
        assert grip.y() == pytest.approx(expected - grip.THICKNESS // 2, abs=1)
        assert '高度' in grip.toolTip()


def _luminance(color) -> float:
    from PySide6.QtGui import QColor
    if isinstance(color, str):
        color = QColor(color)
    return (0.299*color.red() + 0.587*color.green() + 0.114*color.blue()) / 255


@pytest.mark.parametrize('background', ['#000000', '#353535', '#ffffff'])
def test_window_dividers_contrast_with_the_plot_background(windows, qapp, background):
    """A divider nobody can see is a divider nobody drags. Over the plot area
    its line takes the background-adaptive colour the ruler already uses, and
    follows a background change without a rebuild."""
    panel = windows
    panel.add_series(series('A').key, series('A'))
    panel.new_window()
    qapp.processEvents()
    grip = panel._window_grips[0]

    def painted_colours():
        # Left segment overlays the light #f6f7f9 legend; right segment overlays the plot.
        image = grip.grab().toImage()
        row = image.height() // 2
        split_x = max(0, min(image.width(), panel.window_list_grip.column_width()))
        left = {image.pixelColor(x, row).name() for x in range(0, split_x)}
        right = {image.pixelColor(x, row).name() for x in range(split_x, image.width())}
        assert len(left) == 1, left
        assert len(right) == 1, right
        return next(iter(left)), next(iter(right))

    panel.set_background_color(background)
    settle(qapp)
    base = _luminance(background)
    left_c, right_c = painted_colours()
    assert abs(_luminance(left_c) - _luminance('#f6f7f9')) >= .4, left_c
    assert abs(_luminance(right_c) - base) >= .5, right_c

    panel.set_background_color('#ffffff' if background != '#ffffff' else '#000000')
    settle(qapp)
    base = 1 - base
    left_c, right_c = painted_colours()
    assert abs(_luminance(left_c) - _luminance('#f6f7f9')) >= .4, left_c
    assert abs(_luminance(right_c) - base) >= .5, right_c


def _label_series(name, labels):
    return SignalSeries(channel=1, message_name='Message', message_id=1, signal_name=name,
                        unit='', timestamps=np.arange(len(labels), dtype=float),
                        values=np.arange(len(labels), dtype=float),
                        raw_values=list(labels), has_labels=True)


def test_cursor_columns_widen_until_enum_labels_read_in_full(windows, qapp):
    """Only the top window's list has a header to drag, so a long enum label
    like "BO_SeatOccupancySt_Free" used to read "BO_SeatO…" in every list.
    The cursor columns now widen to the label — one width for all windows."""
    panel = windows
    state = 'BO_SeatOccupancySt_Free'
    signal = _label_series('SIN_SeatOccupancySt_FL', [state] * 11)
    panel.add_series(signal.key, signal)
    panel.new_window()
    panel.add_series(series('Plain').key, series('Plain'))
    panel.set_cursor1_enabled(True)
    panel.move_cursor1(5)
    settle(qapp)
    trees = [tree for _widget, tree in panel._window_widgets.values()]
    cap = max(plot_windows._CURSOR_COLUMN_FLOOR,
              panel.window_list_grip.column_width() - plot_windows._SIGNAL_NAME_FLOOR)
    wanted = min(trees[0].fontMetrics().horizontalAdvance(state) + 16, cap)
    assert wanted > plot_windows._CURSOR_COLUMN_FLOOR
    assert {tree.columnWidth(1) for tree in trees} == {wanted}
    item = trees[0].rows[signal.key]
    assert item.text(1) == state
    assert state in item.toolTip(1)          # hover shows the whole value too


def test_cursor_columns_stop_at_the_signal_name_floor_and_shrink_back(windows, qapp):
    panel = windows
    signal = _label_series('Long', ['AnEnumStateNameFarTooLongForAnyColumn'] * 11)
    panel.add_series(signal.key, signal)
    panel.set_cursor1_enabled(True)
    panel.move_cursor1(5)
    settle(qapp)
    cap = max(plot_windows._CURSOR_COLUMN_FLOOR,
              panel.window_list_grip.column_width() - plot_windows._SIGNAL_NAME_FLOOR)
    assert next(iter(panel._window_widgets.values()))[1].columnWidth(1) == cap
    panel.remove_series(signal.key)
    plain = series('Plain')
    panel.add_series(plain.key, plain)
    panel.move_cursor1(5)
    settle(qapp)
    tree = next(iter(panel._window_widgets.values()))[1]
    # Numbers never widen past what reading them needs (the window font needs
    # a little more than the old fixed 82 px for a 6-digit value).
    number = max(plot_windows._CURSOR_COLUMN_FLOOR,
                 tree.fontMetrics().horizontalAdvance('50.000') + 16)
    assert tree.columnWidth(1) == number


def test_long_enum_keeps_e702_signal_names_readable(windows, qapp):
    panel = windows
    cnt = series('SIN_D_Cnt5_setSystemFunc_GlobalACSysPara')
    hmi = series('HMI_HMISts_FL')
    seat = _label_series('SIN_SeatOccupySt_FL', ['BO_SeatOccupySt_enum_NotOccupied'] * 11)
    panel.add_series(cnt.key, cnt)
    panel.new_window()
    panel.add_series(hmi.key, hmi)
    panel.new_window()
    panel.add_series(seat.key, seat)
    panel.set_cursor1_enabled(True)
    panel.move_cursor1(5)
    settle(qapp)
    trees = [tree for _widget, tree in panel._window_widgets.values()]
    floor = plot_windows._SIGNAL_NAME_FLOOR - plot_windows.WindowDragHandle.WIDTH - 4
    assert all(tree.columnWidth(0) >= floor for tree in trees)
    fm = trees[0].fontMetrics()
    assert trees[1].columnWidth(0) >= fm.horizontalAdvance('HMI_HMISts_FL') + 56
    assert trees[2].columnWidth(0) >= floor


def test_list_divider_double_click_autofits_long_signal_name_and_drag_rebalances(windows, qapp):
    from gui import observation_style
    from tests.test_edge_tab import drag

    panel = windows
    long_name = 'SIN_D_Cnt5_setSystemFunc_GlobalACSysPara'
    cnt = series(long_name)
    seat = _label_series('SIN_SeatOccupySt_FL', ['BO_SeatOccupySt_enum_NotOccupied'] * 11)
    panel.add_series(cnt.key, cnt)
    panel.new_window()
    panel.add_series(seat.key, seat)
    panel.set_cursor1_enabled(True)
    panel.move_cursor1(5)
    settle(qapp)

    grip = panel.window_list_grip
    assert grip._divider_color(False).name() != '#f6f7f9'

    grip.doubleClicked.emit()
    settle(qapp)
    assert grip.preferred_width > observation_style.LIST_WIDTH
    trees = [tree for _widget, tree in panel._window_widgets.values()]
    assert trees[0].columnWidth(0) >= trees[0].fontMetrics().horizontalAdvance(long_name) + 56

    before_c1 = trees[0].columnWidth(1)
    drag(grip, dx=-180)
    settle(qapp)
    assert grip.preferred_width <= grip.parentWidget().width() - grip.MIN_PLOT_WIDTH
    assert trees[0].columnWidth(1) <= before_c1
    assert trees[0].columnWidth(0) + trees[0].columnWidth(1) <= trees[0].width()


def test_add_window_places_divider_tightly_below_populated_signals(windows, qapp):
    panel = windows
    for i in range(5):
        s = series(f'Sig_{i}')
        panel.add_series(s.key, s)
    settle(qapp)
    panel.new_window()
    settle(qapp)
    available = panel._stacked_scroll.viewport().height() - plot_windows.RULER_HEIGHT
    assert len(panel._window_heights) == 2
    assert panel._window_heights[0] < available / 2
    assert panel._window_heights[1] > panel._window_heights[0]
    assert_tiles(panel)


def test_window_signals_multiselect_delete_and_click_does_not_clear(windows, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    panel = windows
    a, b, c = series('A'), series('B'), series('C')
    for s in (a, b, c):
        panel.add_series(s.key, s)
    settle(qapp)

    tree = panel._window_widgets[0][1]
    tree.rows[a.key].setSelected(True)
    tree.rows[b.key].setSelected(True)
    tree.select()
    settle(qapp)
    assert panel.selected_keys() == [a.key, b.key]

    # Clicking inside the embedded signal list must NOT trigger plot-area clearSelection().
    proxy = panel._window_widgets[0][0].graphicsProxyWidget()
    center_scene = proxy.sceneBoundingRect().center()
    class _FakeEvent:
        def button(self): return Qt.MouseButton.LeftButton
        def scenePos(self): return center_scene
    panel._on_stacked_scene_click(_FakeEvent())
    assert panel.selected_keys() == [a.key, b.key]

    QTest.keyClick(tree, Qt.Key.Key_Delete)
    settle(qapp)
    assert panel.plotted_keys() == [c.key]
    panel.undo()
    settle(qapp)
    assert set(panel.plotted_keys()) == {a.key, b.key, c.key}


def _click_list_row(panel, tree, row, modifiers):
    """A click on *row* of an embedded list, through the view as a user's is."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    point = tree.viewport().mapToGlobal(tree.visualItemRect(tree.topLevelItem(row)).center())
    QTest.mouseClick(panel.glw.viewport(), Qt.MouseButton.LeftButton, modifiers,
                     pos=panel.glw.viewport().mapFromGlobal(point))


def _list_selection(tree):
    return [key for key, item in tree.rows.items() if item.isSelected()]


def test_window_list_keeps_its_selection_and_anchor_when_rebuilt(windows, qapp):
    from PySide6.QtCore import Qt

    panel = windows
    a, b, c, d = series('A'), series('B'), series('C'), series('D')
    for s in (a, b, c, d):
        panel.add_series(s.key, s)
    settle(qapp)

    tree = panel._window_widgets[0][1]
    _click_list_row(panel, tree, 0, Qt.KeyboardModifier.NoModifier)
    settle(qapp)
    _click_list_row(panel, tree, 1, Qt.KeyboardModifier.ShiftModifier)
    settle(qapp)
    assert panel.selected_keys() == [a.key, b.key]
    assert tree.currentItem() is tree.rows[b.key]

    # Everything that rebuilds the lists — a checkbox, a menu action, undo, a
    # redraw — used to bring them back with no row lit, while the selection
    # stayed in force and the next Shift-click had no anchor to extend from.
    for rebuild in (panel.redraw,
                    lambda: tree.rows[a.key].setCheckState(0, Qt.CheckState.Unchecked)):
        rebuild()
        settle(qapp)
        tree = panel._window_widgets[0][1]
        assert _list_selection(tree) == [a.key, b.key]
        assert tree.currentItem() is tree.rows[b.key]
        assert panel.selected_keys() == [a.key, b.key]

    # The anchor survived too: Shift-clicking D reaches back to B, taking C.
    _click_list_row(panel, tree, 3, Qt.KeyboardModifier.ShiftModifier)
    settle(qapp)
    assert panel.selected_keys() == [a.key, b.key, c.key, d.key]


def test_window_list_keeps_its_selection_through_rename_and_undo(windows, qapp):
    from PySide6.QtCore import Qt

    panel = windows
    a, b, c = series('A'), series('B'), series('C')
    for s in (a, b, c):
        panel.add_series(s.key, s)
    settle(qapp)
    tree = panel._window_widgets[0][1]
    _click_list_row(panel, tree, 0, Qt.KeyboardModifier.NoModifier)
    settle(qapp)
    _click_list_row(panel, tree, 1, Qt.KeyboardModifier.ShiftModifier)
    settle(qapp)

    # Both rebuild without keeping a selection and then hand it back — but
    # only ever to the table under the lists.
    renamed = a.key + '2'
    assert panel.rename_series_key(a.key, renamed)
    settle(qapp)
    tree = panel._window_widgets[0][1]
    assert _list_selection(tree) == [renamed, b.key]
    assert tree.currentItem() is tree.rows[b.key]
    assert panel.selected_keys() == [renamed, b.key]

    panel._push_undo()
    panel._items[c.key].color = '#123456'
    panel.redraw()
    settle(qapp)
    panel.undo()
    settle(qapp)
    tree = panel._window_widgets[0][1]
    assert _list_selection(tree) == [renamed, b.key]
    assert tree.currentItem() is tree.rows[b.key]
    assert panel.selected_keys() == [renamed, b.key]


def test_window_lists_in_several_windows_get_their_selection_back(windows, qapp):
    from PySide6.QtCore import QItemSelectionModel, Qt

    panel = windows
    a, b = series('A'), series('B')
    panel.add_series(a.key, a)
    panel.new_window()
    panel.add_series(b.key, b)
    settle(qapp)

    # Ctrl keeps the other list's selection; set both the way Ctrl would.
    for window_id, key in ((0, a.key), (1, b.key)):
        tree = panel._window_widgets[window_id][1]
        was_blocked = tree.blockSignals(True)
        try:
            tree.rows[key].setSelected(True)
            tree.setCurrentItem(tree.rows[key], 0, QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            tree.blockSignals(was_blocked)

    panel.redraw()
    settle(qapp)
    first, second = (panel._window_widgets[window_id][1] for window_id in (0, 1))
    assert _list_selection(first) == [a.key] and first.currentItem() is first.rows[a.key]
    assert _list_selection(second) == [b.key] and second.currentItem() is second.rows[b.key]
    assert panel.selected_keys() == [a.key, b.key]


def test_same_window_signal_drag_reorders_and_window_handle_reorders_windows(windows, qapp):
    panel = windows
    a, b, c = series('A'), series('B'), series('C')
    panel.add_series(a.key, a)
    panel.add_series(b.key, b)
    panel.new_window()
    panel.add_series(c.key, c)
    settle(qapp)

    # Active handle follows window activation and stays slim.
    assert plot_windows.WindowDragHandle.WIDTH <= 6
    assert panel._window_widgets[0][1]._drag_handle.width() == plot_windows.WindowDragHandle.WIDTH
    assert panel._window_widgets[1][1]._drag_handle.is_active_window()
    assert not panel._window_widgets[0][1]._drag_handle.is_active_window()
    plot_windows.activate(panel, 0)
    assert panel._window_widgets[0][1]._drag_handle.is_active_window()

    # Reorder signals within window 0 (move B to index 0).
    assert plot_windows.move_signals_to_window(panel, [b.key], 0, insert_index=0)
    settle(qapp)
    assert panel._stacked_row_keys[0] == [b.key, a.key]
    panel.undo()
    settle(qapp)
    assert panel._stacked_row_keys[0] == [a.key, b.key]

    # Reorder windows (move window 1 above window 0).
    assert plot_windows.reorder_window(panel, 1, 0)
    settle(qapp)
    assert [spec['id'] for spec in panel._window_specs] == [1, 0]
    panel.undo()
    settle(qapp)
    assert [spec['id'] for spec in panel._window_specs] == [0, 1]


def test_signal_menu_default_order_puts_remove_first_and_persists_custom_order(windows, qapp, tmp_path, monkeypatch):
    from gui import app_data

    monkeypatch.setenv(app_data.DATA_DIR_ENV_VAR, str(tmp_path))
    panel = windows
    a = series('A')
    panel.add_series(a.key, a)
    settle(qapp)

    menu = panel._build_signal_menu([a.key], window_id=0)
    labels = [act.text() for act in menu.actions() if not act.isSeparator() and act.text()]
    assert labels[0] == 'Remove selected signal'
    assert labels.index('Remove selected signal') < labels.index('上移窗口')
    assert labels.index('Remove selected signal') < labels.index('Signal name display')
    assert labels[-1] == '自定义右键菜单顺序…'
    menu.deleteLater()

    custom = ['background_color', 'name_display', 'remove_selected']
    panel.set_signal_menu_order(custom, persist=True)
    panel._signal_menu_order = None  # force reload from disk
    reloaded = panel.signal_menu_order()
    assert reloaded[:3] == custom

    menu2 = panel._build_signal_menu([a.key], window_id=0)
    labels2 = [act.text() for act in menu2.actions() if not act.isSeparator() and act.text()]
    assert labels2[0] == 'Set plot background color...'
    assert labels2[1] == 'Signal name display'
    assert labels2[2] == 'Remove selected signal'
    menu2.deleteLater()


def _gap_under_last_signal(panel):
    """Pixels between the last signal row of the newest window with signals and the divider under it."""
    from PySide6.QtCore import QPoint
    index = len(panel._window_specs) - 2
    tree = panel._window_widgets[panel._window_specs[index]['id']][1]
    rows = tree.topLevelItemCount()
    header = 0 if tree.isHeaderHidden() else tree.header().height()
    last_row_bottom = tree.mapToGlobal(QPoint(0, header + rows*tree.sizeHintForRow(0))).y()
    grip = panel._window_grips[index]
    return grip.mapToGlobal(QPoint(0, grip.height()//2)).y() - last_row_bottom


@pytest.mark.parametrize('count', [1, 2, 4, 7])
def test_add_window_divider_sits_just_under_the_last_signal_row(windows, qapp, count):
    panel = windows
    for index in range(count):
        panel.add_series(f'Row_{index}', series(f'Row_{index}'))
    settle(qapp)
    panel.new_window()
    settle(qapp)
    assert _gap_under_last_signal(panel) == pytest.approx(plot_windows.TIGHT_PADDING, abs=1)
    assert_tiles(panel)


def test_add_window_tightens_the_last_window_the_user_had_dragged(windows, qapp):
    from tests.test_edge_tab import drag
    panel = windows
    for index in range(3):
        if index:
            panel.new_window()
        panel.add_series(f'Dragged_{index}', series(f'Dragged_{index}'))
        settle(qapp)
    # Tightening the window before it by hand flags the last window too and
    # leaves it as tall as all the spare space.
    drag(panel._window_grips[1], dy=-2000)
    settle(qapp)
    assert panel._window_specs[-1]['height_is_manual']
    assert panel._window_heights[-1] > 400
    kept = panel._window_heights[:-1]
    panel.new_window()
    settle(qapp)
    assert _gap_under_last_signal(panel) == pytest.approx(plot_windows.TIGHT_PADDING, abs=1)
    assert panel._window_heights[:2] == kept
    assert_tiles(panel)


def test_each_added_window_ends_under_its_signals_down_a_long_list(windows, qapp):
    panel = windows
    for index in range(6):
        if index:
            panel.new_window()
            settle(qapp)
            assert _gap_under_last_signal(panel) == pytest.approx(plot_windows.TIGHT_PADDING, abs=1)
        panel.add_series(f'List_{index}', series(f'List_{index}'))
        settle(qapp)
    panel.new_window()
    settle(qapp)
    assert _gap_under_last_signal(panel) == pytest.approx(plot_windows.TIGHT_PADDING, abs=1)
    # The tightened windows leave the newest one on screen without scrolling.
    assert_tiles(panel)


def test_add_window_scrolls_to_the_new_window_below_the_fold(windows, qapp):
    from PySide6.QtCore import QPoint
    panel = windows
    for index in range(7):
        if index:
            panel.new_window()
            settle(qapp)
        for row in range(4):
            panel.add_series(f'Fold_{index}_{row}', series(f'Fold_{index}_{row}'))
        settle(qapp)
    bar = panel._stacked_scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    settle(qapp)
    panel.new_window()
    settle(qapp)
    assert bar.value() == bar.maximum()
    viewport = panel._stacked_scroll.viewport()
    grip = panel._window_grips[-1]
    assert viewport.rect().contains(grip.mapTo(viewport, QPoint(0, grip.height()//2)))
    assert _gap_under_last_signal(panel) == pytest.approx(plot_windows.TIGHT_PADDING, abs=1)
    assert_tiles(panel)


def test_undo_after_add_window_gives_the_last_window_its_height_back(windows, qapp):
    panel = windows
    a = series('A')
    panel.add_series(a.key, a)
    settle(qapp)
    before = panel.window_layout()
    panel.new_window()
    settle(qapp)
    assert panel._window_specs[0]['height_is_manual']
    panel.undo()
    settle(qapp)
    assert [spec['height'] for spec in panel._window_specs] == [window['height'] for window in before]
    assert 'height_is_manual' not in panel._window_specs[0]
    assert panel._window_heights == [panel._stacked_scroll.viewport().height() - plot_windows.RULER_HEIGHT]
