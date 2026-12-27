import sys
from unittest.mock import Mock
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox


def test_project_tree_float_and_auto_decode(qapp, tmp_path, monkeypatch):
    from gui.main_window import MainWindow
    from core.project_config import save_project
    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    monkeypatch.setattr(QMessageBox, 'critical', Mock())
    window = MainWindow('Explorer test', 'test')
    try:
        first, second = tmp_path / 'first', tmp_path / 'second'
        first.mkdir(); second.mkdir()
        window.project = dict(name='First', log_root=str(first), csv_sources=[])
        window._update_project_label()
        assert window.log_explorer.root_path == str(first)
        assert window.signal_dock.isFloating()
        assert window.left_dock.widget() is window.log_explorer
        assert window.signal_dock.isAncestorOf(window.signal_tree)
        window.left_dock.hide()
        assert not window._configuration_dict()['panels']['log_explorer']
        log = first / 'one.csv'
        log.write_text('Timestamps [s],X\n0,10\n')
        monkeypatch.setattr(window, 'load_data', Mock())
        window.log_explorer.fileActivated.emit(str(log))
        assert window.measurement_path == str(log)
        window.load_data.assert_called_once()
        profile = tmp_path / 'second.json'
        save_project(profile, dict(name='Second', log_root=str(second)), {'channels': {}}, {})
        monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(profile), ''))
        window.open_project()
        assert window.log_explorer.root_path == str(second)
        assert window.measurement_path is None
    finally:
        explorer = window.log_explorer
        explorer.set_root('')
        explorer.tree.setRootIndex(explorer.model.index(''))
        explorer.model.setRootPath('')
        window.close()
        qapp.processEvents()


def test_real_double_click_loads_once_and_hiding_survives_log_switch(qapp, tmp_path, monkeypatch):
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from gui.main_window import MainWindow
    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    monkeypatch.setattr(QMessageBox, 'critical', Mock())
    window = MainWindow('Explorer mouse test', 'test')
    path = tmp_path / 'first.csv'
    path.write_text('Timestamps [s],X\n0,10\n1,20\n')
    other = tmp_path / 'second.csv'
    other.write_text('Timestamps [s],X\n0,30\n1,40\n')
    try:
        window.resize(1400,900)
        window.show()
        window.log_explorer.set_root(str(tmp_path))
        tree = window.log_explorer.tree
        calls = []
        window.log_explorer.fileActivated.connect(calls.append)

        def double_click(file):
            index = window.log_explorer.model.index(str(file))
            deadline = time.monotonic()+10
            while not index.isValid() or tree.visualRect(index).isEmpty():
                assert time.monotonic() < deadline
                qapp.processEvents(); QTest.qWait(20)
                index = window.log_explorer.model.index(str(file))
            tree.scrollTo(index)
            point = tree.visualRect(index).center()
            QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=point)
            QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=point)
            deadline = time.monotonic()+15
            while window._thread is not None:
                assert time.monotonic() < deadline
                qapp.processEvents(); QTest.qWait(20)
            assert window.store is not None

        double_click(path)
        assert calls == [str(path)]
        assert window.measurement_path == str(path)
        assert window.signal_dock.isVisible()
        window.signal_dock.close()
        assert window.signal_dock.isHidden()
        assert not window._configuration_dict()['panels']['signals_visible']
        double_click(other)
        assert calls == [str(path), str(other)]
        assert window.measurement_path == str(other)
        assert window.signal_dock.isHidden()
        window._act_signals.trigger()
        assert window.signal_dock.isVisible()
        assert window._configuration_dict()['panels']['signals_visible']
        window.signal_dock.close()
        assert window.signal_dock.isHidden()
        assert not window._configuration_dict()['panels']['signals_visible']
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()


def test_log_explorer_select_file_retries_and_latest_request_wins(qapp, tmp_path):
    import time
    from PySide6.QtTest import QTest
    from gui.log_explorer import LogExplorer

    root = tmp_path / 'logs'
    root.mkdir()
    first = root / 'first.csv'
    second = root / 'second.csv'
    first.write_text('Timestamps [s],X\n0,1\n', encoding='utf-8')
    second.write_text('Timestamps [s],X\n0,2\n', encoding='utf-8')
    explorer = LogExplorer()
    activated = []
    explorer.fileActivated.connect(activated.append)
    try:
        explorer.set_root(str(root))
        # Request before QFileSystemModel has necessarily populated the rows,
        # then supersede it before the deferred retries run.
        explorer.select_file(first)
        explorer.select_file(second)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            qapp.processEvents()
            QTest.qWait(30)
            current = explorer.tree.currentIndex()
            if current.isValid() and Path(explorer.model.filePath(current)) == second:
                break
        current = explorer.tree.currentIndex()
        assert current.isValid()
        assert Path(explorer.model.filePath(current)) == second
        assert activated == []
    finally:
        _stop_file_system_watch(explorer)
        explorer.close()
        qapp.processEvents()


def test_opening_a_log_outside_the_current_root_remembers_its_parent(
        qapp, tmp_path, monkeypatch):
    from unittest.mock import Mock
    from gui.main_window import MainWindow

    first_root = tmp_path / 'first'
    second_root = tmp_path / 'second'
    first_root.mkdir(); second_root.mkdir()
    path = second_root / 'run.csv'
    path.write_text('Timestamps [s],X\n0,1\n', encoding='utf-8')
    window = MainWindow('Explorer root memory test', 'test')
    window.log_explorer.set_root(str(first_root))
    monkeypatch.setattr(window, 'load_data', Mock())
    try:
        window.open_measurement_path(str(path))
        assert window.project['log_root'] == str(second_root.resolve())
        assert window.log_explorer.root_path == str(second_root.resolve())
        window.load_data.assert_not_called()
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()


def _stop_file_system_watch(explorer):
    explorer.set_root('')
    explorer.tree.setRootIndex(explorer.model.index(''))
    explorer.model.setRootPath('')


def _wait_file_job(qapp, explorer):
    import time
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 10
    while explorer._file_job is not None:
        assert time.monotonic() < deadline
        qapp.processEvents()
        QTest.qWait(10)
    return explorer._last_file_result


def test_log_tree_context_menu_entries(qapp, tmp_path, monkeypatch):
    import time
    from PySide6.QtCore import Qt
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    root = tmp_path / 'logs'
    package = root / 'case'
    package.mkdir(parents=True)
    source = package / 'Recorder.csv'
    source.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')

    window = MainWindow('Log file operations test', 'test')
    explorer = window.log_explorer
    try:
        explorer.set_root(str(root))
        index = explorer.model.index(str(source))
        deadline = time.monotonic() + 5
        while not index.isValid() and time.monotonic() < deadline:
            qapp.processEvents()
            index = explorer.model.index(str(source))
        assert index.isValid()
        explorer.tree.setCurrentIndex(index)
        qapp.processEvents()

        assert explorer.tree.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
        menu = explorer._context_menu(source)
        labels = [action.text() for action in menu.actions() if action.text()]
        assert '打开所在文件夹' in labels
        assert '复制路径' in labels
        assert '复制' in labels
        assert '压缩为 ZIP' in labels
        assert '粘贴到此处' in labels

        _stop_file_system_watch(explorer)
        archive = root / 'case.zip'
        archive.write_bytes(b'PK\x03\x04')
        menu = explorer._context_menu(archive)
        assert '解压 ZIP' in [action.text() for action in menu.actions() if action.text()]
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()


def test_log_tree_basic_file_operations(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    root = tmp_path / 'logs'
    package = root / 'case'
    package.mkdir(parents=True)
    source = package / 'Recorder.csv'
    source.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')
    (package / 'notes').mkdir()
    (package / 'notes' / 'note.txt').write_text('keep me', encoding='utf-8')
    paste_target = root / 'paste'
    paste_target.mkdir()

    window = MainWindow('Log file operations test', 'test')
    explorer = window.log_explorer
    try:
        explorer._copy_files([source])
        explorer._paste_files(paste_target)
        _wait_file_job(qapp, explorer)
        copied = paste_target / source.name
        assert copied.read_text(encoding='utf-8').startswith('Timestamps')

        explorer._compress_to_zip([package])
        _wait_file_job(qapp, explorer)
        archive = root / 'case.zip'
        assert archive.is_file()
        explorer._extract_zip([archive])
        assert not _wait_file_job(qapp, explorer).errors
        extracted = root / 'case (1)' / 'case'
        assert extracted != package
        assert (extracted / 'Recorder.csv').read_text(encoding='utf-8').startswith('Timestamps')
        assert (extracted / 'notes' / 'note.txt').read_text(encoding='utf-8') == 'keep me'

        menu = explorer._context_menu(archive)
        assert '解压 ZIP' in [action.text() for action in menu.actions() if action.text()]
        assert not QMessageBox.warning.called
        QApplication.clipboard().clear()
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_log_tree_file_operations_never_overwrite_and_reject_zip_escape(
        qapp, tmp_path, monkeypatch):
    import zipfile
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow

    warning = Mock()
    monkeypatch.setattr(QMessageBox, 'warning', warning)
    root = tmp_path / 'logs'
    package = root / 'case'
    paste = root / 'paste'
    package.mkdir(parents=True)
    paste.mkdir()
    source = package / 'Recorder.csv'
    source.write_text('new recording', encoding='utf-8')
    existing_copy = paste / 'Recorder.csv'
    existing_copy.write_text('existing copy', encoding='utf-8')
    existing_archive = root / 'case.zip'
    existing_archive.write_text('existing archive', encoding='utf-8')
    existing_extract = root / 'case (1)'
    existing_extract.mkdir()
    (existing_extract / 'keep.txt').write_text('existing folder', encoding='utf-8')

    window = MainWindow('Safe file operations test', 'test')
    explorer = window.log_explorer
    try:
        explorer._copy_files([source])
        explorer._paste_files(paste)
        _wait_file_job(qapp, explorer)
        assert existing_copy.read_text(encoding='utf-8') == 'existing copy'
        assert (paste / 'Recorder (1).csv').read_text(encoding='utf-8') == 'new recording'

        explorer._compress_to_zip([package])
        _wait_file_job(qapp, explorer)
        assert existing_archive.read_text(encoding='utf-8') == 'existing archive'
        safe_archive = root / 'case (1).zip'
        assert safe_archive.is_file()

        explorer._extract_zip([safe_archive])
        _wait_file_job(qapp, explorer)
        assert (existing_extract / 'keep.txt').read_text(encoding='utf-8') == 'existing folder'
        extracted = root / 'case (1) (1)'
        assert (extracted / 'case' / 'Recorder.csv').read_text(encoding='utf-8') == 'new recording'

        unsafe_archive = root / 'unsafe.zip'
        with zipfile.ZipFile(unsafe_archive, 'w') as archive:
            archive.writestr('../escaped.txt', 'must not escape')
        explorer._extract_zip([unsafe_archive])
        _wait_file_job(qapp, explorer)
        assert not (root.parent / 'escaped.txt').exists()
        assert not (root / 'unsafe').exists()
        assert warning.call_count == 1
        assert 'unsafe entry' in warning.call_args.args[-1]
    finally:
        QApplication.clipboard().clear()
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_log_tree_extracts_every_zip_in_the_selection(qapp, tmp_path, monkeypatch):
    import time
    import zipfile
    from PySide6.QtTest import QTest
    from gui.main_window import MainWindow

    warning = Mock()
    monkeypatch.setattr(QMessageBox, 'warning', warning)
    root = tmp_path / 'logs'
    root.mkdir()
    archives = []
    for name in ('CAN', 'LIN'):
        path = root / f'{name}.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('Recorder.csv', name)
        archives.append(path)
    broken = root / 'broken.zip'
    broken.write_bytes(b'bad ZIP')
    log = root / 'a.csv'
    log.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')
    (root / 'folder').mkdir()

    window = MainWindow('Batch extract test', 'test')
    explorer = window.log_explorer
    try:
        explorer.set_root(str(root))
        # Let the tree finish listing before selecting: a row that arrives
        # while the unshown view holds a selection makes it drop that selection.
        # (A shown view keeps it, a new file in the folder included.)
        tree = explorer.tree.rootIndex()
        deadline = time.monotonic() + 10
        while explorer.model.rowCount(tree) != 5:
            assert time.monotonic() < deadline
            qapp.processEvents()
            QTest.qWait(20)
        for _ in range(3):
            qapp.processEvents()
            QTest.qWait(50)
        # The whole tree: three archives among logs and folders.
        explorer.tree.selectAll()
        qapp.processEvents()
        assert len(explorer._selected_paths()) == 5

        menu = explorer._context_menu(broken)
        labels = [action.text() for action in menu.actions()]
        assert '解压 3 个 ZIP' in labels and '解压 ZIP' not in labels
        next(action for action in menu.actions() if action.text() == '解压 3 个 ZIP').trigger()
        result = _wait_file_job(qapp, explorer)

        assert set(result.paths) == {root / 'CAN', root / 'LIN'}
        assert (root / 'CAN' / 'Recorder.csv').read_text(encoding='utf-8') == 'CAN'
        assert (root / 'LIN' / 'Recorder.csv').read_text(encoding='utf-8') == 'LIN'
        # The archives stay; a bad one is reported without holding the others back.
        assert all(path.is_file() for path in archives) and broken.is_file()
        assert not (root / 'broken').exists()
        assert warning.call_count == 1
        reported = warning.call_args.args[-1]
        assert 'broken.zip' in reported and 'CAN.zip' not in reported
        assert log.read_text(encoding='utf-8') == 'Timestamps [s],X\n0,10\n'

        # One archive selected: the menu reads as before.
        explorer.tree.clearSelection()
        explorer.tree.setCurrentIndex(explorer.model.index(str(archives[0])))
        menu = explorer._context_menu(archives[0])
        assert '解压 ZIP' in [action.text() for action in menu.actions()]
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_signal_titlebar_has_no_minimise_but_restores_maximises_and_hides(qapp, monkeypatch):
    from PySide6.QtCore import Qt
    from gui.main_window import MainWindow
    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    window = MainWindow('Signal controls test', 'playback.5')
    try:
        window.show()
        panel = window.signal_dock
        panel.show()
        flags = panel.windowFlags()
        # No minimize button: minimized, an owned floating window folds into a
        # strip over the log tree instead of going to the taskbar.
        assert not flags & Qt.WindowType.WindowMinimizeButtonHint
        for flag in (Qt.WindowType.WindowMaximizeButtonHint, Qt.WindowType.WindowCloseButtonHint):
            assert flags & flag
        assert not flags & Qt.WindowType.FramelessWindowHint
        panel.showMinimized()
        qapp.processEvents()
        assert panel.isMinimized()
        assert not window.isMinimized()
        window._act_signals.trigger()
        qapp.processEvents()
        assert panel.isVisible() and not panel.isMinimized()
        panel.showMaximized()
        qapp.processEvents()
        assert panel.isMaximized()
        panel.showNormal()
        panel.close()
        assert panel.isHidden()
        assert window.isVisible()
        assert not window._configuration_dict()['panels']['signals_visible']
        window._act_signals.trigger()
        assert panel.isVisible()
    finally:
        window.close()
        qapp.processEvents()


def test_zip_is_visible_on_open_and_clipboard_tracks_external_changes(qapp, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from gui.log_explorer import LogExplorer

    first = tmp_path / 'a.csv'
    second = tmp_path / 'b.csv'
    first.write_text('one')
    second.write_text('two')
    archive = tmp_path / 'case.zip'
    archive.write_bytes(b'ZIP')
    explorer = LogExplorer()
    try:
        explorer.set_root(str(tmp_path))
        assert '*.zip' in explorer.model.nameFilters()
        explorer._copy_files([first])
        assert explorer._clipboard_paths() == [first]
        external = QMimeData()
        external.setUrls([QUrl.fromLocalFile(str(second))])
        QApplication.clipboard().setMimeData(external)
        QTest.qWait(20)
        assert explorer._clipboard_paths() == [second]
        QApplication.clipboard().setText('plain text')
        assert not explorer._clipboard_paths()
    finally:
        QApplication.clipboard().clear()
        _stop_file_system_watch(explorer)
        explorer.close()
        qapp.processEvents()


def test_file_job_runs_off_gui_thread_and_can_be_cancelled(qapp, tmp_path):
    import threading
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from gui.log_explorer import LogExplorer
    from core import log_file_operations as ops

    explorer = LogExplorer()
    started, release = threading.Event(), threading.Event()
    gui_id = threading.get_ident()
    worker_ids, ticks = [], []
    def slow_operation(progress):
        worker_ids.append(threading.get_ident())
        started.set()
        release.wait(3)
        try:
            progress('test')
        except ops.Cancelled:
            return ops.Result(cancelled=True)
        return ops.Result()
    try:
        explorer._start_file_operation('复制', slow_operation)
        assert started.wait(3)
        QTimer.singleShot(0, lambda: ticks.append(True))
        qapp.processEvents()
        assert ticks and worker_ids == [worker_ids[0]] and worker_ids[0] != gui_id
        QTest.mouseClick(explorer.cancel_operation, Qt.MouseButton.LeftButton)
        release.set()
        result = _wait_file_job(qapp, explorer)
        assert result.cancelled
    finally:
        release.set()
        _wait_file_job(qapp, explorer)
        explorer.close()
        qapp.processEvents()


def test_tree_copy_paste_shortcuts_and_explorer_launch(qapp, tmp_path, monkeypatch):
    import time
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from gui.log_explorer import LogExplorer, QDesktopServices, QProcess

    source = tmp_path / '记录.csv'
    source.write_text('original samples')
    explorer = LogExplorer()
    explorer.resize(500, 500)
    try:
        explorer.set_root(str(tmp_path))
        explorer.show()
        index = explorer.model.index(str(source))
        deadline = time.monotonic() + 5
        while not index.isValid() or explorer.tree.visualRect(index).isEmpty():
            assert time.monotonic() < deadline
            qapp.processEvents()
            QTest.qWait(20)
            index = explorer.model.index(str(source))
        explorer.tree.setCurrentIndex(index)
        explorer.activateWindow()
        explorer.tree.setFocus()
        qapp.processEvents()
        QTest.keyClick(explorer.tree, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        assert explorer._clipboard_paths() == [source]
        QTest.keyClick(explorer.tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        assert not _wait_file_job(qapp, explorer).errors
        assert (tmp_path / '记录 (1).csv').read_text() == 'original samples'

        launch = Mock(return_value=(True, 123))
        opened = Mock(return_value=True)
        monkeypatch.setattr(QProcess, 'startDetached', launch)
        monkeypatch.setattr(QDesktopServices, 'openUrl', opened)
        explorer._open_in_explorer(source)
        launch.assert_called_once_with('explorer.exe', ['/select,', str(source)])
        assert not opened.called
        launch.return_value = (False, 0)
        explorer._open_in_explorer(source)
        assert Path(opened.call_args.args[0].toLocalFile()) == tmp_path
        explorer._open_in_explorer(tmp_path)
        assert Path(opened.call_args.args[0].toLocalFile()) == tmp_path
    finally:
        QApplication.clipboard().clear()
        _stop_file_system_watch(explorer)
        explorer.close()
        qapp.processEvents()


def test_main_window_close_cancels_file_job_without_destroying_running_thread(qapp):
    import threading
    from gui.main_window import MainWindow
    from core import log_file_operations as ops

    release, started = threading.Event(), threading.Event()
    def slow_operation(progress):
        started.set()
        release.wait(3)
        try:
            progress('test')
        except ops.Cancelled:
            return ops.Result(cancelled=True)
        return ops.Result()
    window = MainWindow('Close during file operation', 'test')
    try:
        window.show()
        window.log_explorer._start_file_operation('复制', slow_operation)
        assert started.wait(3)
        window.close()
        assert window._closing and not window.isVisible()
        release.set()
        assert _wait_file_job(qapp, window.log_explorer).cancelled
    finally:
        release.set()
        _wait_file_job(qapp, window.log_explorer)
        window.close()
        qapp.processEvents()


@pytest.mark.skipif(sys.platform != 'win32', reason='Recycle Bin delete is Windows-only')
def test_delete_moves_selection_to_the_recycle_bin(qapp, tmp_path, monkeypatch):
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    monkeypatch.setattr(QMessageBox, 'question',
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    root = tmp_path / 'logs'
    package = root / 'case'
    package.mkdir(parents=True)
    doomed = package / 'Recorder.csv'
    doomed.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')

    window = MainWindow('Recycle delete test', 'test')
    explorer = window.log_explorer
    try:
        explorer.set_root(str(root))
        explorer._delete_selection([doomed, package])
        result = _wait_file_job(qapp, explorer)
        assert not result.errors
        assert doomed not in result.paths or not doomed.exists()
        assert not doomed.exists() and not package.exists()

        # a cancelled confirmation must not start anything
        monkeypatch.setattr(QMessageBox, 'question',
                            lambda *a, **k: QMessageBox.StandardButton.No)
        keeper = root / 'keep.csv'
        keeper.write_text('x', encoding='utf-8')
        explorer._delete_selection([keeper])
        qapp.processEvents()
        assert explorer._file_job is None and keeper.exists()
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_delete_entry_is_offered_but_not_for_the_root(qapp, tmp_path, monkeypatch):
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    root = tmp_path / 'logs'
    root.mkdir()
    (root / 'a.csv').write_text('x', encoding='utf-8')

    window = MainWindow('Delete menu test', 'test')
    explorer = window.log_explorer
    try:
        explorer.set_root(str(root))
        menu = explorer._context_menu(root / 'a.csv')
        delete = next(a for a in menu.actions() if a.text().startswith('删除'))
        assert delete.isEnabled()

        # the log root itself is never a delete target
        menu = explorer._context_menu(root)
        delete = next(a for a in menu.actions() if a.text().startswith('删除'))
        assert not delete.isEnabled()
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_log_tree_expand_and_collapse_all(qapp, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    root = tmp_path / 'logs'
    (root / 'case' / 'inner').mkdir(parents=True)
    (root / 'case' / 'inner' / 'Recorder.csv').write_text('x', encoding='utf-8')

    window = MainWindow('Expand all test', 'test')
    explorer = window.log_explorer
    try:
        explorer.set_root(str(root))
        QTest.qWait(600)                      # let the model list the tree
        case = explorer.model.index(str(root / 'case'))
        inner = explorer.model.index(str(root / 'case' / 'inner'))
        assert case.isValid() and inner.isValid()

        explorer._expand_all()
        QTest.qWait(1600)                     # deferred passes: 200/500/1200 ms
        assert explorer.tree.isExpanded(case)
        assert explorer.tree.isExpanded(inner)

        explorer.tree.collapseAll()
        assert not explorer.tree.isExpanded(case)

        menu = explorer._context_menu(root / 'case')
        labels = [a.text() for a in menu.actions() if a.text()]
        assert '全部展开' in labels and '全部折叠' in labels
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_delete_shortcut_routes_by_focus_between_log_explorer_and_plot(qapp, tmp_path, monkeypatch):
    import time
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from core.signal_store import SignalSeries
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    root = tmp_path / 'logs'
    root.mkdir()
    target = root / 'Trigger.csv'
    target.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')

    window = MainWindow('Delete routing test', 'test')
    explorer = window.log_explorer
    try:
        window.resize(1200, 700)
        window.show()
        explorer.set_root(str(root))
        index = explorer.model.index(str(target))
        deadline = time.monotonic() + 5
        while not index.isValid() or explorer.tree.visualRect(index).isEmpty():
            assert time.monotonic() < deadline
            qapp.processEvents()
            QTest.qWait(20)
            index = explorer.model.index(str(target))

        menu = explorer._context_menu(target)
        delete_act = next(a for a in menu.actions() if a.text().startswith('删除'))
        assert delete_act.shortcut().toString() == 'Del'

        sig = SignalSeries(channel=1, message_name='M', message_id=1, signal_name='KeepMe',
                           unit='', timestamps=np.array([0.0, 1.0]), values=np.array([1.0, 2.0]))
        window.plot_panel.add_series(sig.key, sig)
        window.plot_panel._restore_selection([sig.key])
        assert window.plot_panel.plotted_keys() == [sig.key]

        deleted = []
        monkeypatch.setattr(explorer, '_delete_selection', lambda paths: deleted.extend(paths))
        explorer.tree.setCurrentIndex(index)
        window.activateWindow()
        explorer.tree.setFocus()
        qapp.processEvents()

        # Firing MainWindow's Delete handler while LogExplorer has focus must delete the file, NOT the plotted curve.
        window._shortcut_delete()
        assert deleted == [target]
        assert window.plot_panel.plotted_keys() == [sig.key]

        # Direct Delete key in LogExplorer also routes to _delete_selection.
        deleted.clear()
        QTest.keyClick(explorer.tree, Qt.Key.Key_Delete)
        qapp.processEvents()
        assert deleted == [target]
        assert window.plot_panel.plotted_keys() == [sig.key]
    finally:
        _stop_file_system_watch(explorer)
        window.close()
        qapp.processEvents()


def test_log_explorer_shows_modified_date_column_and_sorts_by_date(qapp, tmp_path):
    import os
    import time
    from datetime import datetime
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from gui.log_explorer import LogExplorer
    from gui import ui_style

    older = tmp_path / 'older.csv'
    newer = tmp_path / 'newer.csv'
    older.write_text('Timestamps [s],X\n0,10\n', encoding='utf-8')
    newer.write_text('Timestamps [s],X\n0,20\n', encoding='utf-8')
    older_ts = datetime(2025, 11, 5, 8, 15, 10).timestamp()
    newer_ts = datetime(2026, 12, 16, 14, 17, 35).timestamp()
    os.utime(older, (older_ts, older_ts))
    os.utime(newer, (newer_ts, newer_ts))

    explorer = LogExplorer()
    explorer.resize(400, 300)
    try:
        explorer.set_root(str(tmp_path))
        explorer.show()
        older_idx = explorer.model.index(str(older))
        newer_idx = explorer.model.index(str(newer))
        deadline = time.monotonic() + 5
        while (not older_idx.isValid() or not newer_idx.isValid()
               or explorer.model.rowCount(explorer.tree.rootIndex()) < 2):
            assert time.monotonic() < deadline
            qapp.processEvents()
            QTest.qWait(20)
            older_idx = explorer.model.index(str(older))
            newer_idx = explorer.model.index(str(newer))

        assert not explorer.tree.isHeaderHidden()
        assert not explorer.tree.isColumnHidden(0)
        assert not explorer.tree.isColumnHidden(3)
        assert explorer.tree.isColumnHidden(1)
        assert explorer.tree.isColumnHidden(2)
        assert explorer.model.headerData(0, Qt.Orientation.Horizontal) == '名称'
        assert explorer.model.headerData(3, Qt.Orientation.Horizontal) == '修改日期'

        older_date = older_idx.siblingAtColumn(3)
        newer_date = newer_idx.siblingAtColumn(3)
        assert older_date.data(Qt.ItemDataRole.DisplayRole) == '25-11-05 08:15'
        assert newer_date.data(Qt.ItemDataRole.DisplayRole) == '26-12-16 14:17'
        assert older_date.data(Qt.ItemDataRole.ToolTipRole) == '2025-11-05 08:15:10'
        assert newer_date.data(Qt.ItemDataRole.ToolTipRole) == '2026-12-16 14:17:35'

        root_idx = explorer.tree.rootIndex()

        def row_names():
            return [explorer.model.index(r, 0, root_idx).data()
                    for r in range(explorer.model.rowCount(root_idx))]

        explorer.tree.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        deadline = time.monotonic() + 3
        while row_names() != ['newer.csv', 'older.csv']:
            assert time.monotonic() < deadline, f'unexpected desc order: {row_names()}'
            qapp.processEvents()
            QTest.qWait(20)

        explorer.tree.sortByColumn(3, Qt.SortOrder.AscendingOrder)
        deadline = time.monotonic() + 3
        while row_names() != ['older.csv', 'newer.csv']:
            assert time.monotonic() < deadline, f'unexpected asc order: {row_names()}'
            qapp.processEvents()
            QTest.qWait(20)

        assert 'QHeaderView::section' in ui_style.log_explorer_qss('dark')
        assert 'QHeaderView::section' in ui_style.log_explorer_qss('light')
    finally:
        _stop_file_system_watch(explorer)
        explorer.close()
        qapp.processEvents()


def test_recent_log_roots_per_project_persist_and_switch(qapp, tmp_path, monkeypatch):
    import json
    from gui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, 'warning', Mock())
    monkeypatch.setattr(QMessageBox, 'critical', Mock())
    kp_a = tmp_path / 'KP31_logs' / 'RunA'
    kp_b = tmp_path / 'KP31_logs' / 'RunB'
    kp_c = tmp_path / 'KP31_logs' / 'RunC'
    e702_a = tmp_path / 'E702_logs' / 'Bench1'
    for folder in (kp_a, kp_b, kp_c, e702_a):
        folder.mkdir(parents=True)
    ext_log = kp_c / 'outside.csv'
    ext_log.write_text('Timestamps [s],X\n0,1\n', encoding='utf-8')

    window = MainWindow('Recent roots test', 'test')
    monkeypatch.setattr(window, 'load_data', Mock())
    try:
        window.project = {'name': 'KP31', 'log_root': str(kp_a), 'csv_sources': []}
        window._update_project_label()
        window.log_explorer._select_recent_root(str(kp_b))
        window.open_measurement_path(str(ext_log))
        # Different case on Windows should deduplicate and move to the top.
        window.log_explorer.rootChanged.emit(str(kp_a).swapcase())

        expected_kp = [str(kp_a.resolve()), str(kp_c.resolve()), str(kp_b.resolve())]
        assert window.log_explorer.recent_roots == expected_kp

        # Switch to E702: separate bucket.
        window.project = {'name': 'E702', 'log_root': str(e702_a), 'csv_sources': []}
        window._update_project_label()
        assert window.log_explorer.recent_roots == [str(e702_a.resolve())]

        # Switch back to KP31 without an active root, then pick RunB from the menu.
        window.project = {'name': 'KP31', 'log_root': '', 'csv_sources': []}
        window._update_project_label()
        assert window.log_explorer.recent_roots == expected_kp
        window.log_explorer._populate_recent_menu()
        actions = [a for a in window.log_explorer.recent_menu.actions() if a.data()]
        assert not any(a.isChecked() for a in actions)
        target_action = next(a for a in actions if Path(a.data()) == kp_b.resolve())
        target_action.trigger()
        assert window.log_explorer.root_path == str(kp_b.resolve())
        assert window.project['log_root'] == str(kp_b.resolve())
        assert window.log_explorer.recent_roots[0] == str(kp_b.resolve())
        actions = [a for a in window.log_explorer.recent_menu.actions() if a.data()]
        assert actions[0].isChecked()
        assert Path(actions[0].data()) == kp_b.resolve()
        # Session/project dict must not carry recent_log_roots.
        assert 'recent_log_roots' not in window.project
        assert 'recent_log_roots' not in window._configuration_dict()

        saved = json.loads(window._user_settings_path.read_text(encoding='utf-8'))
        assert saved['recent_log_roots']['KP31'][0] == str(kp_b.resolve())
        assert saved['recent_log_roots']['E702'] == [str(e702_a.resolve())]
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()

    # Reopening a fresh MainWindow keeps the per-project history.
    window2 = MainWindow('Recent roots reload test', 'test')
    try:
        window2.project = {'name': 'KP31', 'log_root': '', 'csv_sources': []}
        window2._update_project_label()
        assert window2.log_explorer.recent_roots == [
            str(kp_b.resolve()), str(kp_a.resolve()), str(kp_c.resolve()),
        ]
    finally:
        _stop_file_system_watch(window2.log_explorer)
        window2.close()
        qapp.processEvents()


def test_recent_log_roots_limit_disambiguation_and_escape(qapp, tmp_path):
    from gui.main_window import MainWindow

    window = MainWindow('Recent roots limit test', 'test')
    try:
        window.project = {'name': 'LimitProj', 'log_root': '', 'csv_sources': []}
        window._update_project_label()
        folders = []
        for idx in range(12):
            folder = tmp_path / f'grp{idx}' / f'dir{idx}'
            folder.mkdir(parents=True)
            folders.append(folder)
            window._log_root_changed(str(folder))
        assert len(window.log_explorer.recent_roots) == window.MAX_RECENT_LOG_ROOTS
        assert window.log_explorer.recent_roots[0] == str(folders[-1].resolve())
        assert str(folders[0].resolve()) not in window.log_explorer.recent_roots
        assert str(folders[1].resolve()) not in window.log_explorer.recent_roots

        # Duplicate parent/name labels disambiguate to full paths, and '&' is escaped.
        dup1 = tmp_path / 'one' / 'same' / 'leaf'
        dup2 = tmp_path / 'two' / 'same' / 'leaf'
        amp = tmp_path / 'R&D' / 'A&B'
        for folder in (dup1, dup2, amp):
            folder.mkdir(parents=True)
        window.log_explorer.set_recent_roots([str(dup1), str(dup2), str(amp)])
        actions = [a for a in window.log_explorer.recent_menu.actions() if a.data()]
        texts = {a.data(): a.text() for a in actions}
        assert texts[str(dup1)] == str(dup1)
        assert texts[str(dup2)] == str(dup2)
        assert texts[str(amp)] == 'R&&D / A&&B'
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()


def test_recent_log_roots_missing_prune_and_clear(qapp, tmp_path):
    import shutil
    from gui.main_window import MainWindow

    window = MainWindow('Recent roots prune test', 'test')
    try:
        keep_dir = tmp_path / 'proj' / 'keep'
        gone_dir = tmp_path / 'proj' / 'gone'
        keep_dir.mkdir(parents=True)
        gone_dir.mkdir(parents=True)
        window.project = {'name': 'PruneProj', 'log_root': '', 'csv_sources': []}
        window._update_project_label()
        window._log_root_changed(str(keep_dir))
        window._log_root_changed(str(gone_dir))

        shutil.rmtree(gone_dir)
        window.log_explorer._populate_recent_menu()
        menu = window.log_explorer.recent_menu
        path_actions = {a.data(): a for a in menu.actions() if a.data()}
        assert not path_actions[str(gone_dir.resolve())].isEnabled()
        assert '（不存在）' in path_actions[str(gone_dir.resolve())].text()
        assert path_actions[str(keep_dir.resolve())].isEnabled()

        prune_action = next(a for a in menu.actions() if a.text() == '移除不存在的路径')
        prune_action.trigger()
        assert window.log_explorer.recent_roots == [str(keep_dir.resolve())]
        assert all(a.text() != '移除不存在的路径' for a in menu.actions())

        clear_action = next(a for a in menu.actions() if a.text() == '清空最近路径')
        clear_action.trigger()
        assert window.log_explorer.recent_roots == []
        actions = menu.actions()
        assert len(actions) == 1
        assert actions[0].text() == '当前项目暂无最近路径'
        assert not actions[0].isEnabled()
    finally:
        _stop_file_system_watch(window.log_explorer)
        window.close()
        qapp.processEvents()
