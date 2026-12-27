from copy import deepcopy
import json

import numpy as np
import pytest

from core.signal_store import SignalStore
from core.project_config import save_project, load_project
from core.analysis_templates import normalise_template, write_library, filed, grouped_names
from gui.main_window import MainWindow
from gui import analysis_templates
from core.calculated_signals import CalculatedSignalDefinition
import time


def make_store(group='A', names=('Target', 'Feedback'), value=10):
    store = SignalStore()
    for name in names:
        store.add_series_bulk(channel=1, message_name=group, message_id=1, signal_name=name, unit='%',
                              timestamps=np.arange(101, dtype=float)/10,
                              values=np.arange(101, dtype=float)+value, raw_values=[], has_labels=False)
    return store


@pytest.fixture
def window(qapp, tmp_path):
    widget = MainWindow('Templates', 'test')
    widget._temporary_plot_config_path = tmp_path / 'temporary.json'
    widget.measurement_path = widget.blf_path = 'current.csv'
    widget._on_worker_finished(make_store())
    yield widget
    widget.close()
    qapp.processEvents()


def configure(window):
    window.btn_windows.setChecked(True)
    window.add_signal_to_plot('CH1::A::Target')
    window.plot_panel.new_window()
    window.add_signal_to_plot('CH1::A::Feedback')
    window.plot_panel._window_specs[1]['axis_mode'] = 'individual'
    window.plot_panel.redraw()
    window.plot_panel._items['CH1::A::Target'].color = '#123456'
    return analysis_templates.capture(window)


def test_apply_replaces_curves_and_keeps_store_time_and_cursors(window, qapp):
    template = configure(window)
    panel = window.plot_panel
    window.btn_cursor1.setChecked(True)
    window.btn_cursor2.setChecked(True)
    panel._stacked_plots[0].setXRange(3, 6, padding=0)
    panel.move_cursor1(4)
    panel.move_cursor2(5)
    qapp.processEvents()
    before = list(panel._driving_vb().viewRange()[0])
    store = window.store
    window.btn_windows.setChecked(False)
    panel.clear_all()
    window.add_signal_to_plot('CH1::A::Feedback')
    panel.plot.setXRange(*before, padding=0)
    panel.move_cursor1(4)
    panel.move_cursor2(5)
    assert analysis_templates.apply(window, template)
    qapp.processEvents()
    assert window.store is store
    assert window.measurement_path == 'current.csv'
    assert panel.plotted_keys() == ['CH1::A::Target', 'CH1::A::Feedback']
    assert panel._driving_vb().viewRange()[0] == pytest.approx(before, abs=.05)
    assert panel.v_line.value() == pytest.approx(4)
    assert panel.v_line2.value() == pytest.approx(5)
    assert panel._stacked_row_keys == [['CH1::A::Target'], ['CH1::A::Feedback']]
    assert panel._window_specs[1]['axis_mode'] == 'individual'
    assert panel._items['CH1::A::Target'].color == '#123456'


def test_missing_template_signal_stays_in_its_window_and_recovers(window, qapp):
    template = configure(window)
    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(names=('Target',), value=90))
    analysis_templates.apply(window, template)
    assert window.plot_panel._stacked_row_keys == [['CH1::A::Target'], ['CH1::A::Feedback']]
    ghost = window.plot_panel._items['CH1::A::Feedback']
    assert ghost.unavailable_reason == '本日志未匹配'
    assert len(ghost.series.values) == 0
    handoff = window._capture_temporary_plot_configuration()
    window._reset_for_new_measurement()
    window._temporary_plot_handoff = handoff
    window._arm_temporary_plot_handoff()
    new = make_store(group='B', value=100)
    window._on_worker_finished(new)
    assert window.plot_panel._stacked_row_keys == [['CH1::B::Target'], ['CH1::B::Feedback']]
    assert window.plot_panel._items['CH1::B::Feedback'].series is new.get_series('CH1::B::Feedback')


def test_template_library_persists_only_in_its_project(window, tmp_path):
    template = configure(window)
    first, second = tmp_path/'first.json', tmp_path/'second.json'
    save_project(first, {'name': 'E702'}, {'channels': {}}, {})
    save_project(second, {'name': 'P717'}, {'channels': {}}, {})
    write_library(first, {'电机排查': template}, expected={})
    assert '电机排查' in load_project(first)['project']['analysis_templates']
    assert not load_project(second)['project'].get('analysis_templates')
    analysis_templates.bind_profile(window, first)
    window.template_menu.persist({'改名': template})
    assert list(load_project(first)['project']['analysis_templates']) == ['改名']
    window.template_menu.persist({})
    assert not load_project(first)['project']['analysis_templates']


def test_template_contains_no_recording_samples_paths_or_old_time(window):
    template = configure(window)
    text = json.dumps(template)
    for forbidden in ('measurement_path', 'blf_path', 'channel_config', 'timestamps', 'raw_values', 'current.csv', 'position'):
        assert forbidden not in text
    poisoned = {**template, 'measurement_path': 'private.blf', 'timestamps': [1, 2, 3]}
    assert normalise_template(poisoned) == template


def test_bad_template_rejected_before_current_plot_is_changed(window):
    template = configure(window)
    template['inheritance'][0]['color'] = 'bad color'
    before = window.plot_panel.plotted_keys()
    with pytest.raises(ValueError):
        analysis_templates.apply(window, template)
    assert window.plot_panel.plotted_keys() == before


def test_library_does_not_overwrite_another_instances_edit(window, tmp_path):
    template = configure(window)
    path = tmp_path/'profile.json'
    save_project(path, {'name': 'E702'}, {'channels': {}}, {})
    write_library(path, {'Other window': template})
    before = path.read_bytes()
    with pytest.raises(ValueError, match='其他窗口'):
        write_library(path, {'My window': template}, expected={})
    assert path.read_bytes() == before


def test_template_calculations_use_the_new_recording_after_group_rename(window, qapp):
    def wait():
        end = time.monotonic()+5
        while window._calc_thread is not None and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(.005)
        assert window._calc_thread is None
    configure(window)
    definition = CalculatedSignalDefinition('Doubled target', '`CH1::A::Target` * 2', '%')
    window._queue_calculation(definition, 'create', plot_after=True)
    wait()
    template = analysis_templates.capture(window)
    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(group='B', value=90))
    analysis_templates.apply(window, template)
    wait()
    result = window.plot_panel._items[definition.key]
    assert len(result.series.values), window.log_box.toPlainText()
    assert result.series.values[0] == 180
    assert not window.plot_panel._items[definition.key].unavailable_reason


def test_template_restores_explicit_y_limits_in_windows_mode(window, qapp):
    window.add_signal_to_plot('CH1::A::Target')
    view = window.plot_panel._items['CH1::A::Target'].view_box
    assert view is not None
    view.setYRange(10, 20, padding=0)
    qapp.processEvents()
    template = analysis_templates.capture(window)
    view.setYRange(0, 100, padding=0)
    analysis_templates.apply(window, template)
    qapp.processEvents()
    assert window.plot_panel._items['CH1::A::Target'].view_box.viewRange()[1] == pytest.approx([10, 20])


def test_regular_configuration_roundtrip_preserves_window_ownership(window, qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    configure(window)
    config = window._configuration_dict()
    window.btn_windows.setChecked(False)
    window._apply_configuration(config, 'same-session.json')
    qapp.processEvents()
    assert window.btn_windows.isChecked()
    assert window.plot_panel._stacked_row_keys == [['CH1::A::Target'], ['CH1::A::Feedback']]
    assert window.plot_panel._window_specs[1]['axis_mode'] == 'individual'


def test_manual_binding_and_missing_signal_moves_keep_window_ownership(window, monkeypatch):
    from gui import signal_inheritance
    from PySide6.QtWidgets import QInputDialog
    template = configure(window)
    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(group='B', names=('Other',), value=90))
    analysis_templates.apply(window, template)
    ghost_key = 'CH1::A::Feedback'
    window.plot_panel._window_active_id = 0
    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args: (args[3][0], True))
    signal_inheritance.confirm_mapping(window, ghost_key)
    assert window.plot_panel._items['CH1::B::Other'].window_id == 1
    assert window.plot_panel._items['CH1::A::Target'].unavailable_reason
    window.plot_panel._window_active_id = 1
    assert window.add_signal_to_plot('CH1::A::Target')
    assert window.plot_panel._items['CH1::A::Target'].window_id == 1
    assert not len(window.plot_panel._items['CH1::A::Target'].series.values)


def test_template_preserves_current_recording_events_and_hidden_cursor(window):
    template = configure(window)
    window.btn_cursor1.setChecked(False)
    window.plot_panel.set_events([(1.0, 'Current file event')])
    window.plot_panel.events_action.blockSignals(True)
    window.plot_panel.events_action.setChecked(True)
    window.plot_panel.events_action.blockSignals(False)
    analysis_templates.apply(window, template)
    assert not window.btn_cursor1.isChecked()
    assert window.plot_panel._events == [(1.0, 'Current file event')]
    assert window.plot_panel.events_action.isChecked()


def test_new_blank_resets_to_single_window_keeps_store_and_supports_undo(window, qapp):
    configure(window)
    panel = window.plot_panel
    panel._stacked_plots[0].setXRange(2, 6, padding=0)
    panel.move_cursor1(3.5)
    panel.move_cursor2(4.5)
    qapp.processEvents()
    before = list(panel._driving_vb().viewRange()[0])
    store = window.store

    window.template_menu.populate()
    blank_act = next(
        a for a in window.template_menu.menu_widget.actions() if a.text() == '新建空白分析'
    )
    assert blank_act.isEnabled()

    window.template_menu.start_blank()
    qapp.processEvents()

    assert window.store is store
    assert window.measurement_path == 'current.csv'
    assert panel.plotted_keys() == []
    assert len(panel._window_specs) == 1
    assert panel._window_specs[0]['name'] == '窗口 1'
    assert panel._driving_vb().viewRange()[0] == pytest.approx(before, abs=0.05)
    assert panel.v_line.value() == pytest.approx(3.5)
    assert panel.v_line2.value() == pytest.approx(4.5)

    panel.undo()
    qapp.processEvents()

    assert panel.plotted_keys() == ['CH1::A::Target', 'CH1::A::Feedback']
    assert panel._stacked_row_keys == [['CH1::A::Target'], ['CH1::A::Feedback']]
    assert panel._window_specs[1]['axis_mode'] == 'individual'


def test_template_group_is_validated_kept_in_the_project_and_listed(window, tmp_path):
    template = configure(window)
    assert 'group' not in template
    assert grouped_names({'A': template, 'B': template}) == [('', ['A', 'B'])]
    for bad in ('   ', ['电机'], 3):
        with pytest.raises(ValueError, match='group'):
            normalise_template({**template, 'group': bad})
    motor = normalise_template({**template, 'group': ' 电机 '})
    assert motor['group'] == '电机'
    # Filed out again, a template reads as never grouped.
    assert 'group' not in filed(motor, '')
    library = {'Loose': template, 'M': motor, 'H': filed(template, 'HMI'),
               'm': motor, 'Back': template}
    # Ungrouped first in library order, then each group where it is first used.
    assert grouped_names(library) == [('', ['Loose', 'Back']), ('电机', ['M', 'm']), ('HMI', ['H'])]
    profile = tmp_path/'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    write_library(profile, library)
    assert load_project(profile)['project']['analysis_templates']['M']['group'] == '电机'
    analysis_templates.bind_profile(window, profile)
    assert window.template_menu.groups() == ['电机', 'HMI']


def _menu_texts(window):
    window.template_menu.populate()
    return [action.text() for action in window.template_menu.menu_widget.actions()]


def _after_save_command(texts):
    return texts[texts.index('保存当前分析为模板…') + 1:]


def test_template_menu_lists_groups_as_second_level_menus(window):
    template = configure(window)
    menu = window.template_menu
    texts = lambda submenu: [action.text() for action in submenu.actions()]
    window.project['analysis_templates'] = {
        'Loose': template, 'M': filed(template, '电机'), 'H': filed(template, 'HMI')}
    # An unfiled template on the menu itself; every group one level down.
    assert _after_save_command(_menu_texts(window)) == [
        '更新模板…', '', 'Loose', '', '电机', 'HMI', '', '重命名模板…', '删除模板…', '分组']
    assert menu.update_action.isEnabled()
    assert menu.update_action.data() is None
    assert texts(menu.group_menus['电机']) == ['M'] and texts(menu.group_menus['HMI']) == ['H']
    assert [action.isEnabled() for action in menu.filing_menu.actions()] == [True, True, True]

    # Without groups the menu is the old one, plus the update and filing entries.
    window.project['analysis_templates'] = {'A': template, 'B': template}
    assert _after_save_command(_menu_texts(window)) == [
        '更新模板…', '', 'A', 'B', '', '重命名模板…', '删除模板…', '分组']
    assert menu.update_action.isEnabled()
    assert not menu.group_menus
    assert [action.isEnabled() for action in menu.filing_menu.actions()] == [True, False, False]

    # With every template filed, the groups open the list.
    window.project['analysis_templates'] = {'M': filed(template, '电机'), 'H': filed(template, 'HMI')}
    assert _after_save_command(_menu_texts(window)) == [
        '更新模板…', '', '电机', 'HMI', '', '重命名模板…', '删除模板…', '分组']

    window.project['analysis_templates'] = {}
    assert _after_save_command(_menu_texts(window)) == [
        '更新模板…', '', '本工程尚无模板', '', '重命名模板…', '删除模板…', '分组']
    assert not menu.update_action.isEnabled()
    assert not any(action.isEnabled() for action in menu.filing_menu.actions())


def test_group_actions_file_rename_merge_and_dissolve(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    template = configure(window)
    profile = tmp_path/'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'Loose': template, 'M': template, 'H': template})
    item_answers, text_answers, group_boxes = [], [], []

    def get_item(*args):
        if args[5]:                      # the editable box is the group one
            group_boxes.append((args[3], args[4], args[5]))
        return item_answers.pop(0), True
    monkeypatch.setattr(QInputDialog, 'getItem', get_item)
    monkeypatch.setattr(QInputDialog, 'getText',
                        lambda *args, **kwargs: (text_answers.pop(0), True))
    monkeypatch.setattr(QMessageBox, 'question',
                        lambda *args, **kwargs: QMessageBox.StandardButton.Yes)

    def stored_groups():
        return {name: template.get('group', '') for name, template in
                load_project(profile)['project']['analysis_templates'].items()}

    item_answers.extend(['M', '电机'])
    menu.file_template()
    assert stored_groups() == {'Loose': '', 'M': '电机', 'H': ''}
    # The group box offers the groups there are with the empty last, editable,
    # and opens on the template's own.
    assert group_boxes == [([''], 0, True)]

    item_answers.extend(['H', 'HMI'])
    menu.file_template()
    item_answers.extend(['Loose', '电机'])
    menu.file_template()
    assert stored_groups() == {'Loose': '电机', 'M': '电机', 'H': 'HMI'}
    assert group_boxes[-1] == (['电机', 'HMI', ''], 2, True)

    # An empty group files the template out again.
    item_answers.extend(['H', ''])
    menu.file_template()
    assert stored_groups() == {'Loose': '电机', 'M': '电机', 'H': ''}
    assert 'group' not in load_project(profile)['project']['analysis_templates']['H']
    assert group_boxes[-1] == (['电机', 'HMI', ''], 1, True)
    item_answers.extend(['H', 'HMI'])
    menu.file_template()

    # Renaming moves every template of the group.
    item_answers.append('电机')
    text_answers.append('驱动')
    menu.rename_group()
    assert stored_groups() == {'Loose': '驱动', 'M': '驱动', 'H': 'HMI'}

    # A name that already exists takes the whole group in.
    item_answers.append('驱动')
    text_answers.append('HMI')
    menu.rename_group()
    assert stored_groups() == {'Loose': 'HMI', 'M': 'HMI', 'H': 'HMI'}
    assert menu.groups() == ['HMI']

    item_answers.append('HMI')
    menu.dissolve_group()
    assert stored_groups() == {'Loose': '', 'M': '', 'H': ''}
    assert menu.groups() == []


def test_saving_over_a_template_keeps_its_group(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    template = configure(window)
    profile = tmp_path/'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': filed(template, '电机')})
    monkeypatch.setattr(QInputDialog, 'getText', lambda *args: ('M', True))
    monkeypatch.setattr(QMessageBox, 'question',
                        lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    menu.save_current()
    stored = load_project(profile)['project']['analysis_templates']['M']
    assert stored['group'] == '电机' and 'timestamps' not in json.dumps(stored)
    assert menu.groups() == ['电机']


    from PySide6.QtCore import QByteArray, QMimeData

    template = configure(window)
    profile = tmp_path/'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'Loose': template, 'Motor': filed(template, '电机'),
                  'HMI': filed(template, 'HMI')})
    menu.populate()

    class Drop:
        def __init__(self, name):
            self._mime = QMimeData()
            self._mime.setData(analysis_templates._TemplatePopup.MIME_TYPE,
                               QByteArray(name.encode('utf-8')))
            self.accepted = False

        def mimeData(self):
            return self._mime

        def acceptProposedAction(self):
            self.accepted = True

        def ignore(self):
            self.accepted = False

    drop = Drop('Loose')
    menu.group_menus['电机'].dropEvent(drop)
    stored = load_project(profile)['project']['analysis_templates']
    assert drop.accepted
    assert stored['Loose']['group'] == '电机'
    assert stored['Motor']['group'] == '电机'
    assert stored['HMI']['group'] == 'HMI'
    assert list(stored) == ['Loose', 'Motor', 'HMI']

    # The same drag from another group changes only its group field.
    drop = Drop('HMI')
    menu.group_menus['电机'].dropEvent(drop)
    stored = load_project(profile)['project']['analysis_templates']
    assert drop.accepted and stored['HMI']['group'] == '电机'
    assert stored['Loose']['group'] == '电机' and stored['Motor']['group'] == '电机'


def test_template_group_drop_rejects_stale_or_foreign_payload(window, tmp_path, monkeypatch):
    from PySide6.QtCore import QByteArray, QMimeData

    template = configure(window)
    profile = tmp_path/'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'Loose': template, 'Motor': filed(template, '电机')})
    menu.populate()

    class Drop:
        def __init__(self, fmt, payload):
            self._mime = QMimeData()
            self._mime.setData(fmt, QByteArray(payload))
            self.accepted = None

        def mimeData(self):
            return self._mime

        def acceptProposedAction(self):
            self.accepted = True

        def ignore(self):
            self.accepted = False

    group = menu.group_menus['电机']
    same = Drop(analysis_templates._TemplatePopup.MIME_TYPE, b'Motor')
    group.dropEvent(same)
    assert same.accepted is True
    assert load_project(profile)['project']['analysis_templates']['Motor']['group'] == '电机'

    unknown = Drop(analysis_templates._TemplatePopup.MIME_TYPE, b'gone')
    group.dropEvent(unknown)
    assert unknown.accepted is False
    foreign = Drop('text/plain', b'Loose')
    group.dropEvent(foreign)
    assert foreign.accepted is False

    group.target_group = 'gone'
    missing_group = Drop(analysis_templates._TemplatePopup.MIME_TYPE, b'Loose')
    group.dropEvent(missing_group)
    assert missing_group.accepted is False

    group.target_group = '电机'
    before = deepcopy(menu.library())
    monkeypatch.setattr(menu, 'persist', lambda _library: False)
    failed = Drop(analysis_templates._TemplatePopup.MIME_TYPE, b'Loose')
    group.dropEvent(failed)
    assert failed.accepted is False and menu.library() == before


def test_template_menu_drag_source_carries_template_name(window, monkeypatch):
    from gui import analysis_templates as module

    template = configure(window)
    window.project['analysis_templates'] = {
        'Loose': template, 'Motor': filed(template, '电机')}
    menu = window.template_menu
    menu.populate()
    started = []

    def fake_exec(drag, *args, **kwargs):
        started.append(bytes(drag.mimeData().data(module._TemplatePopup.MIME_TYPE)).decode('utf-8'))
        return 0

    monkeypatch.setattr(module.QDrag, 'exec', fake_exec)
    menu.menu_widget._start_template_drag('Loose')
    menu.group_menus['电机']._start_template_drag('Motor')
    assert started == ['Loose', 'Motor']
    assert menu.group_menus['电机'].target_group == '电机'


def test_template_diff_summary_and_formatting():
    from core.analysis_templates import summarize_template_diff, format_template_diff

    def make_tpl(signals, windows=None, color='#112233'):
        entries = [
            {
                'key': key,
                'color': color,
                'visible': True,
                'group': '',
                'axis_visible': True,
                'own_axis': False,
                'multistack_id': -1,
                'line_style': 'solid',
                'identity': {'key': key, 'source': 'CH1', 'name': name, 'unit': ''},
                'plotted': True,
                'selected': False,
            }
            for key, name in signals
        ]
        if windows is None:
            windows = [{'id': 0, 'name': '窗口 1', 'axis_mode': 'shared', 'height': 200,
                        'keys': [k for k, _ in signals], 'y_ranges': {}}]
        return {
            'kind': 'osvanta.analysis_template',
            'schema_version': 1,
            'presentation': {'plot_type': 'windows', 'window_layout': windows},
            'inheritance': entries,
            'dependencies': {},
            'generated_signals': [],
        }

    old_tpl = make_tpl([('CH1::A::Sig1', 'Sig1'), ('CH1::A::Sig2', 'Sig2')])
    same_diff = summarize_template_diff(old_tpl, filed(old_tpl, '分组'))
    assert same_diff['has_changes'] is False
    assert '完全一致' in format_template_diff('T', same_diff)

    style_tpl = make_tpl([('CH1::A::Sig1', 'Sig1'), ('CH1::A::Sig2', 'Sig2')], color='#445566')
    style_diff = summarize_template_diff(old_tpl, style_tpl)
    assert style_diff['has_changes'] is True
    assert style_diff['added'] == [] and style_diff['removed'] == []
    assert '显示样式有改动' in format_template_diff('T', style_diff)

    changed_tpl = make_tpl(
        [('CH1::A::Sig1', 'Sig1'), ('CH1::B::Sig1', 'Sig1'), ('CH1::A::Sig3', 'Sig3')],
        windows=[
            {'id': 0, 'name': '窗口 1', 'axis_mode': 'shared', 'height': 200, 'keys': ['CH1::A::Sig1'], 'y_ranges': {}},
            {'id': 1, 'name': '窗口 2', 'axis_mode': 'shared', 'height': 200, 'keys': ['CH1::B::Sig1', 'CH1::A::Sig3'], 'y_ranges': {}},
        ],
    )
    diff = summarize_template_diff(old_tpl, changed_tpl)
    assert diff['old_count'] == 2 and diff['new_count'] == 3
    assert diff['old_windows'] == 1 and diff['new_windows'] == 2
    assert diff['added'] == ['Sig1 (CH1::B::Sig1)', 'Sig3']
    assert diff['removed'] == ['Sig2']
    assert diff['empty_overwrite'] is False
    text = format_template_diff('T', diff)
    assert '信号数量：2 → 3' in text
    assert '窗口数量：1 → 2' in text
    assert '+ Sig1 (CH1::B::Sig1)' in text
    assert '+ Sig3' in text
    assert '- Sig2' in text

    empty_tpl = make_tpl([], windows=[{'id': 0, 'name': '窗口 1', 'axis_mode': 'shared', 'height': 200, 'keys': [], 'y_ranges': {}}])
    empty_diff = summarize_template_diff(old_tpl, empty_tpl)
    assert empty_diff['empty_overwrite'] is True
    assert '⚠ 警告' in format_template_diff('T', empty_diff)


def test_update_template_tracks_active_shows_diff_and_requires_confirmation(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(names=('Target', 'Feedback', 'Extra'), value=10))
    window.btn_windows.setChecked(True)
    window.add_signal_to_plot('CH1::A::Target')
    tpl_other = analysis_templates.capture(window)
    window.plot_panel.new_window()
    window.add_signal_to_plot('CH1::A::Feedback')
    tpl_motor = analysis_templates.capture(window)

    profile = tmp_path / 'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': filed(tpl_motor, '电机'), 'Other': tpl_other})

    menu.use('M')
    assert menu.active_template() == 'M'
    menu.populate()
    assert menu.update_action.text() == '更新模板（M）…'
    assert menu.update_action.data() is None
    motor_action = next(a for a in menu.group_menus['电机'].actions() if a.text() == 'M')
    assert motor_action.isChecked()

    # Add Extra and remove Feedback so diff has both additions and removals.
    window.plot_panel.remove_series('CH1::A::Feedback')
    window.add_signal_to_plot('CH1::A::Extra')

    observed = []
    answer = [QDialog.DialogCode.Rejected]

    def fake_exec(dialog):
        default_text = dialog.summary_view.toPlainText()
        selected = dialog.selected_name()
        is_cancel_default = dialog.cancel_button.isDefault() and not dialog.confirm_button.isDefault()
        dialog.target_combo.setCurrentText('Other')
        other_text = dialog.summary_view.toPlainText()
        dialog.target_combo.setCurrentText(selected)
        observed.append((selected, default_text, other_text, is_cancel_default))
        return answer[0]

    monkeypatch.setattr(analysis_templates._UpdateTemplateDialog, 'exec', fake_exec)

    before_saved = load_project(profile)['project']['analysis_templates']['M']
    menu.update_template()
    assert observed
    selected, default_text, other_text, is_cancel_default = observed[-1]
    assert selected == 'M'
    assert is_cancel_default is True
    assert '+ Extra' in default_text
    assert '- Feedback' in default_text
    assert '目标模板：Other' in other_text
    assert load_project(profile)['project']['analysis_templates']['M'] == before_saved

    # Confirm update: writes new signals, preserves group, keeps active template.
    answer[0] = QDialog.DialogCode.Accepted
    menu.update_template()
    stored = load_project(profile)['project']['analysis_templates']['M']
    stored_keys = [entry['key'] for entry in stored['inheritance']]
    assert 'CH1::A::Extra' in stored_keys
    assert 'CH1::A::Feedback' not in stored_keys
    assert stored['group'] == '电机'
    assert menu.active_template() == 'M'
    assert 'Analysis template updated: M' in window.log_box.toPlainText()


def test_active_template_updates_on_rename_delete_blank_and_rebind(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    template = configure(window)
    profile = tmp_path / 'profile.json'
    other_profile = tmp_path / 'other.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    save_project(other_profile, {'name': 'P717'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': template})

    menu.use('M')
    assert menu.active_template() == 'M'

    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args, **kwargs: ('M', True))
    monkeypatch.setattr(QInputDialog, 'getText', lambda *args, **kwargs: ('M2', True))
    menu.rename()
    assert menu.active_template() == 'M2'

    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args, **kwargs: ('M2', True))
    monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    menu.delete()
    assert menu.active_template() is None

    menu.persist({'M': template})
    menu.use('M')
    assert menu.active_template() == 'M'
    menu.start_blank()
    assert menu.active_template() is None

    menu.use('M')
    assert menu.active_template() == 'M'
    analysis_templates.bind_profile(window, other_profile)
    assert menu.active_template() is None


def test_structural_change_ignores_zoom_height_and_visibility(window, tmp_path, monkeypatch):
    from core.analysis_templates import has_structural_template_changes

    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(names=('Target', 'Feedback', 'Extra'), value=10))
    window.btn_windows.setChecked(True)
    window.add_signal_to_plot('CH1::A::Target')
    tpl_other = analysis_templates.capture(window)
    window.plot_panel.new_window()
    window.add_signal_to_plot('CH1::A::Feedback')
    tpl_motor = analysis_templates.capture(window)

    profile = tmp_path / 'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': tpl_motor, 'Other': tpl_other})
    menu.use('M')

    # Adjust Y range, height, and curve visibility: not structural changes.
    view = window.plot_panel._items['CH1::A::Target'].view_box
    if view is not None:
        view.setYRange(0, 500, padding=0)
    window.plot_panel._window_specs[0]['height'] = 333
    window.plot_panel._window_specs[0]['height_is_manual'] = True
    window.plot_panel._items['CH1::A::Target'].visible = False
    adjusted = analysis_templates.capture(window)
    assert has_structural_template_changes(menu._active_template_baseline, adjusted) is False

    prompted = []
    monkeypatch.setattr(
        analysis_templates._UnsavedTemplateDialog,
        'exec',
        lambda self: (prompted.append(self.summary_view.toPlainText()), 0)[1],
    )
    menu.use('Other')
    assert prompted == []
    assert menu.active_template() == 'Other'

    # Returning to M, then moving a signal to a new window counts as structural.
    menu.use('M')
    window.plot_panel._items['CH1::A::Feedback'].window_id = 0
    moved = analysis_templates.capture(window)
    assert has_structural_template_changes(menu._active_template_baseline, moved) is True


def test_switching_template_prompts_on_unsaved_changes_with_three_choices(window, tmp_path, monkeypatch):
    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(names=('Target', 'Feedback', 'Extra'), value=10))
    window.btn_windows.setChecked(True)
    window.add_signal_to_plot('CH1::A::Target')
    tpl_other = analysis_templates.capture(window)
    window.plot_panel.new_window()
    window.add_signal_to_plot('CH1::A::Feedback')
    tpl_motor = analysis_templates.capture(window)

    profile = tmp_path / 'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': filed(tpl_motor, '电机'), 'Other': tpl_other})
    menu.use('M')
    window.add_signal_to_plot('CH1::A::Extra')

    dialog_cls = analysis_templates._UnsavedTemplateDialog
    choice = [dialog_cls.CANCEL]
    seen_texts = []

    def fake_exec(self):
        assert self.cancel_button.isDefault()
        assert not self.update_button.isDefault()
        assert not self.discard_button.isDefault()
        seen_texts.append(self.summary_view.toPlainText())
        self.choice = choice[0]
        return 1 if self.choice != dialog_cls.CANCEL else 0

    monkeypatch.setattr(dialog_cls, 'exec', fake_exec)

    # 1. Cancel: stay on M with Extra, M untouched on disk.
    menu.use('Other')
    assert seen_texts and '+ Extra' in seen_texts[-1]
    assert menu.active_template() == 'M'
    assert 'CH1::A::Extra' in window.plot_panel.plotted_keys()
    assert 'CH1::A::Extra' not in [e['key'] for e in load_project(profile)['project']['analysis_templates']['M']['inheritance']]

    # 2. Discard: switch to Other, M untouched on disk.
    choice[0] = dialog_cls.DISCARD
    menu.use('Other')
    assert menu.active_template() == 'Other'
    assert window.plot_panel.plotted_keys() == ['CH1::A::Target']
    assert 'CH1::A::Extra' not in [e['key'] for e in load_project(profile)['project']['analysis_templates']['M']['inheritance']]

    # 3. Update & continue: save Extra into M (keeping group), then switch to Other.
    menu.use('M')
    window.add_signal_to_plot('CH1::A::Extra')
    choice[0] = dialog_cls.UPDATE
    menu.use('Other')
    stored_m = load_project(profile)['project']['analysis_templates']['M']
    assert stored_m['group'] == '电机'
    assert 'CH1::A::Extra' in [e['key'] for e in stored_m['inheritance']]
    assert menu.active_template() == 'Other'
    assert window.plot_panel.plotted_keys() == ['CH1::A::Target']


def test_start_blank_prompts_on_unsaved_changes_and_skips_in_release_test(window, tmp_path, monkeypatch):
    from gui import release_test

    window._reset_for_new_measurement()
    window._on_worker_finished(make_store(names=('Target', 'Feedback', 'Extra'), value=10))
    window.btn_windows.setChecked(True)
    window.add_signal_to_plot('CH1::A::Target')
    tpl_other = analysis_templates.capture(window)
    window.plot_panel.new_window()
    window.add_signal_to_plot('CH1::A::Feedback')
    tpl_motor = analysis_templates.capture(window)

    profile = tmp_path / 'profile.json'
    save_project(profile, {'name': 'E702'}, {'channels': {}}, {})
    analysis_templates.bind_profile(window, profile)
    menu = window.template_menu
    menu.persist({'M': filed(tpl_motor, '电机'), 'Other': tpl_other})
    menu.use('M')
    window.add_signal_to_plot('CH1::A::Extra')

    dialog_cls = analysis_templates._UnsavedTemplateDialog
    choice = [dialog_cls.CANCEL]
    monkeypatch.setattr(
        dialog_cls,
        'exec',
        lambda self: (setattr(self, 'choice', choice[0]), 1 if choice[0] != dialog_cls.CANCEL else 0)[1],
    )

    menu.start_blank()
    assert menu.active_template() == 'M'
    assert 'CH1::A::Extra' in window.plot_panel.plotted_keys()

    choice[0] = dialog_cls.UPDATE
    menu.start_blank()
    assert menu.active_template() is None
    assert window.plot_panel.plotted_keys() == []
    stored_m = load_project(profile)['project']['analysis_templates']['M']
    assert stored_m['group'] == '电机'
    assert 'CH1::A::Extra' in [e['key'] for e in stored_m['inheritance']]

    # In release-test mode, leave confirmation is bypassed without prompting.
    menu.use('M')
    window.add_signal_to_plot('CH1::A::Extra')
    monkeypatch.setattr('sys.argv', ['app.py', release_test.SCENARIO_FLAG, 'scenario.json'])
    prompted = []
    monkeypatch.setattr(dialog_cls, 'exec', lambda self: (prompted.append(True), 0)[1])
    menu.use('Other')
    assert prompted == []
    assert menu.active_template() == 'Other'
