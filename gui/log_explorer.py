# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Copyright (c) 2026 Tony Tian (CATK)

"""Filesystem-backed log explorer; one active measurement at a time."""
import os
from pathlib import Path
import time

from PySide6.QtCore import Qt, Signal, QDir, QEvent, QMimeData, QProcess, QThread, QTimer, QUrl
from PySide6.QtGui import QShortcut, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QFileSystemModel, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QToolButton,
    QTreeView, QVBoxLayout, QWidget,
)

from core import log_file_operations as file_ops
from gui import app_log


class _FileJob(QThread):
    progressed = Signal(str)

    def __init__(self, operation, args, parent):
        super().__init__(parent)
        self.operation, self.args = operation, args
        self.result = file_ops.Result()
        self._last_progress = 0.0

    def _progress(self, name):
        if self.isInterruptionRequested():
            raise file_ops.Cancelled
        now = time.monotonic()
        if now - self._last_progress >= 0.1:
            self._last_progress = now
            self.progressed.emit(name)

    def run(self):
        try:
            self.result = self.operation(*self.args, progress=self._progress)
        except Exception as exc:
            self.result = file_ops.Result(errors=[str(exc)])


class _LogFileSystemModel(QFileSystemModel):
    NAME_COLUMN = 0
    DATE_COLUMN = 3
    DATE_DISPLAY_FORMAT = 'yy-MM-dd HH:mm'
    DATE_TOOLTIP_FORMAT = 'yyyy-MM-dd HH:mm:ss'

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if section == self.NAME_COLUMN:
                return '名称'
            if section == self.DATE_COLUMN:
                return '修改日期'
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and index.column() == self.DATE_COLUMN:
            if role == Qt.ItemDataRole.DisplayRole:
                dt = self.lastModified(index)
                return dt.toString(self.DATE_DISPLAY_FORMAT) if dt.isValid() else ''
            if role == Qt.ItemDataRole.ToolTipRole:
                dt = self.lastModified(index)
                return dt.toString(self.DATE_TOOLTIP_FORMAT) if dt.isValid() else ''
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return super().data(index, role)


def _recent_labels(paths: list[str]) -> list[str]:
    preliminary = []
    counts: dict[str, int] = {}
    for item in paths:
        p = Path(item)
        label = f'{p.parent.name} / {p.name}' if p.parent.name else str(p)
        preliminary.append(label)
        counts[label] = counts.get(label, 0) + 1
    return [
        str(Path(item)) if counts[label] > 1 else label
        for item, label in zip(paths, preliminary)
    ]


class LogExplorer(QWidget):
    fileActivated = Signal(str)
    rootChanged = Signal(str)
    recentRootsCleared = Signal()
    recentRootsPruned = Signal()
    operationCompleted = Signal(str)
    SUFFIXES = ('.blf', '.asc', '.trc', '.mf4', '.mdf', '.csv')
    ARCHIVE_SUFFIXES = ('.zip',)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('LogExplorerPanel')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.root_path = ''
        self._recent_roots: list[str] = []
        self._selection_request = None
        self._file_job = None
        self._last_file_result = file_ops.Result()
        self.model = _LogFileSystemModel(self)
        self.model.setReadOnly(True)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)
        self.model.setNameFilterDisables(False)
        self._filter('')
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(False)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setToolTip('右键：打开文件夹、复制、粘贴、压缩 / 解压 ZIP、删除；支持 Ctrl+C / Ctrl+V / Delete')
        self.tree.hideColumn(1)
        self.tree.hideColumn(2)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setSortIndicatorShown(True)
        header.setMinimumSectionSize(56)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        date_width = min(
            112,
            max(88, self.tree.fontMetrics().horizontalAdvance('26-12-16 23:59') + 18),
        )
        header.resizeSection(3, date_width)
        self.tree.setSortingEnabled(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.doubleClicked.connect(self._activate)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self.tree)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda: self._activate(self.tree.currentIndex()))
        for sequence, action in ((QKeySequence.StandardKey.Copy, self._copy_selection),
                                 (QKeySequence.StandardKey.Paste, self._paste_selection)):
            shortcut = QShortcut(QKeySequence(sequence), self.tree)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.tree.installEventFilter(self)
        self.tree.setVisible(False)
        folder = QPushButton('Open folder…')
        folder.clicked.connect(self.choose_root)
        self.open_folder_button = folder
        self.recent_button = QToolButton()
        self.recent_button.setObjectName('recentRootsButton')
        self.recent_button.setText('最近路径')
        self.recent_button.setToolTip('切换当前项目的最近使用日志路径')
        self.recent_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.recent_menu = QMenu(self)
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.aboutToShow.connect(self._populate_recent_menu)
        self.recent_button.setMenu(self.recent_menu)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Filter log filenames')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.label = QLabel('Choose a log folder for this project')
        self.label.setObjectName('mutedHint')
        self.label.setWordWrap(True)
        self._empty_stretch = QWidget()
        self._empty_stretch.setVisible(True)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(folder)
        row.addWidget(self.recent_button)
        row.addStretch()
        self._populate_recent_menu()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addLayout(row)
        layout.addWidget(self.search)
        layout.addWidget(self.label)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self._empty_stretch, 1)
        self.operation_status = QLabel()
        self.operation_status.setWordWrap(True)
        self.cancel_operation = QPushButton('取消')
        self.cancel_operation.clicked.connect(self.cancel_file_operation)
        self.operation_status.hide()
        self.cancel_operation.hide()
        layout.addWidget(self.operation_status)
        layout.addWidget(self.cancel_operation)

    @property
    def recent_roots(self) -> list[str]:
        return list(self._recent_roots)

    def set_recent_roots(self, paths) -> None:
        self._recent_roots = [
            str(p) for p in (paths or [])
            if isinstance(p, str) and p.strip()
        ]
        self._populate_recent_menu()

    def _populate_recent_menu(self) -> None:
        self.recent_menu.clear()
        if not self._recent_roots:
            empty = self.recent_menu.addAction('当前项目暂无最近路径')
            empty.setEnabled(False)
            return
        current_norm = os.path.normcase(self.root_path) if self.root_path else ''
        has_missing = False
        for path_text, label in zip(self._recent_roots, _recent_labels(self._recent_roots)):
            exists = Path(path_text).is_dir()
            text = label.replace('&', '&&')
            if not exists:
                text += '（不存在）'
                has_missing = True
            action = self.recent_menu.addAction(text)
            action.setData(path_text)
            action.setToolTip(path_text)
            if exists:
                if current_norm and os.path.normcase(path_text) == current_norm:
                    action.setCheckable(True)
                    action.setChecked(True)
                action.triggered.connect(
                    lambda _checked=False, target=path_text: self._select_recent_root(target)
                )
            else:
                action.setEnabled(False)
        self.recent_menu.addSeparator()
        if has_missing:
            prune_action = self.recent_menu.addAction('移除不存在的路径')
            prune_action.triggered.connect(self.recentRootsPruned.emit)
        clear_action = self.recent_menu.addAction('清空最近路径')
        clear_action.triggered.connect(self.recentRootsCleared.emit)

    def _select_recent_root(self, path_text: str) -> None:
        if not Path(path_text).is_dir():
            QMessageBox.warning(self, '路径不可用', f'目录不存在或无法访问：\n{path_text}')
            self._populate_recent_menu()
            return
        self.set_root(path_text)
        self.rootChanged.emit(self.root_path)

    def set_root(self, path):
        path = str(Path(path).resolve()) if path else ''
        if path == self.root_path:
            return
        self._selection_request = None
        self.root_path = path
        valid = bool(path) and Path(path).is_dir()
        self.tree.setVisible(valid)
        self._empty_stretch.setVisible(not valid)
        self.label.setText(Path(path).name if valid else ('Folder unavailable: ' + path if path else 'Choose a log folder for this project'))
        self.label.setToolTip(path)
        if valid:
            self.tree.setRootIndex(self.model.setRootPath(path))
        if self._recent_roots:
            self._populate_recent_menu()

    def choose_root(self):
        # Non-native on purpose. The Windows shell folder picker (a COM
        # IFileOpenDialog) has hung the GUI thread for minutes on end, with
        # nothing on screen: the call pumps messages internally, so even the
        # crash log's freeze watchdog keeps seeing a beating event loop and
        # records nothing (BLA_crash.log 2026-11-02, RPC_E_WRONG_THREAD
        # storm under choose_root). Qt's own dialog uses no COM. The two
        # app-log lines leave a timestamped record should any dialog ever
        # hang again: an "opened" with no "returned" is the stuck call.
        app_log.record('Log folder chooser opened.')
        path = QFileDialog.getExistingDirectory(
            self, 'Project log folder', self.root_path,
            options=QFileDialog.Option.DontUseNativeDialog)
        app_log.record(f'Log folder chooser returned: {path if path else "cancelled"}')
        if path:
            self.set_root(path)
            self.rootChanged.emit(self.root_path)

    def _filter(self, text):
        text = text.strip()
        suffixes = (*self.SUFFIXES, *self.ARCHIVE_SUFFIXES)
        self.model.setNameFilters(
            [f'*{text}*{suffix}' for suffix in suffixes] if text
            else ['*' + suffix for suffix in suffixes])

    def _activate(self, index):
        path = str(Path(self.model.filePath(index)))
        if Path(path).is_file() and Path(path).suffix.lower() in self.SUFFIXES:
            self.fileActivated.emit(path)

    def select_file(self, path):
        target = str(Path(path).resolve()) if path else ''
        self._selection_request = target or None
        if not target or not self.root_path:
            return

        def select_when_ready(attempts_left):
            if self._selection_request != target or not self.root_path:
                return
            index = self.model.index(target)
            if index.isValid():
                self.tree.setCurrentIndex(index)
                self.tree.scrollTo(index)
            if attempts_left:
                QTimer.singleShot(
                    100, self, lambda: select_when_ready(attempts_left - 1))

        select_when_ready(8)

    def _expand_all(self):
        """Expand the whole tree, including folders that list a moment later.

        QFileSystemModel populates a directory asynchronously after its parent
        expands, and expandAll() only walks what the model already holds — so
        one call leaves deeper levels folded. A few deferred passes catch up
        with the listings as they arrive; each pass is cheap (already-expanded
        folders are skipped by Qt).
        """
        self.tree.expandAll()
        for delay in (200, 500, 1200):
            QTimer.singleShot(delay, self.tree.expandAll)

    def _selected_paths(self):
        return [Path(self.model.filePath(index))
                for index in self.tree.selectionModel().selectedRows(0) if index.isValid()]

    def _copy_selection(self):
        self._copy_files(self._selected_paths())

    def _paste_selection(self):
        index = self.tree.currentIndex()
        path = Path(self.model.filePath(index)) if index.isValid() else None
        if path is None:
            path = Path(self.root_path) if self.root_path else None
        if path is not None:
            self._paste_files(path if path.is_dir() else path.parent)

    def _path_at(self, position):
        index = self.tree.indexAt(position)
        if not index.isValid():
            self.tree.clearSelection()
            return Path(self.root_path) if self.root_path else None
        index = index.siblingAtColumn(0)
        if not self.tree.selectionModel().isSelected(index):
            self.tree.setCurrentIndex(index)
        return Path(self.model.filePath(index))

    def _show_context_menu(self, position):
        path = self._path_at(position)
        if path is not None:
            menu = self._context_menu(path)
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(self.tree.viewport().mapToGlobal(position))

    def _context_menu(self, path):
        path = Path(path)
        selected = self._selected_paths()
        selected = selected if path in selected else [path]
        target = path if path.is_dir() else path.parent
        busy = self._file_job is not None
        menu = QMenu(self)
        open_action = menu.addAction('打开所在文件夹' if path.is_file() else '打开文件夹')
        open_action.triggered.connect(lambda: self._open_in_explorer(path))
        expand_action = menu.addAction('全部展开')
        expand_action.triggered.connect(self._expand_all)
        collapse_action = menu.addAction('全部折叠')
        collapse_action.triggered.connect(self.tree.collapseAll)
        copy_path_action = menu.addAction('复制路径')
        copy_path_action.triggered.connect(lambda: self._copy_paths_to_clipboard(selected))
        copy_action = menu.addAction('复制')
        copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        copy_action.triggered.connect(lambda: self._copy_files(selected))
        paste_action = menu.addAction('粘贴到此处')
        paste_action.setShortcut(QKeySequence.StandardKey.Paste)
        paste_action.setEnabled(not busy and bool(self._clipboard_paths()))
        paste_action.triggered.connect(lambda: self._paste_files(target))
        menu.addSeparator()
        compress_action = menu.addAction('压缩为 ZIP')
        compress_action.setEnabled(not busy)
        compress_action.triggered.connect(lambda: self._compress_to_zip(selected))
        # Every archive in the selection, not just the row under the cursor:
        # the other file actions already work on the whole selection.
        archives = [item for item in selected
                    if item.is_file() and item.suffix.lower() in self.ARCHIVE_SUFFIXES]
        if archives:
            extract_action = menu.addAction(
                '解压 ZIP' if len(archives) == 1 else f'解压 {len(archives)} 个 ZIP')
            extract_action.setEnabled(not busy)
            extract_action.triggered.connect(lambda: self._extract_zip(archives))
        menu.addSeparator()
        delete_action = menu.addAction('删除（移入回收站）')
        delete_action.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        delete_action.setEnabled(not busy and bool(selected)
                                 and (not self.root_path
                                      or all(p != Path(self.root_path).resolve()
                                             for p in selected)))
        delete_action.triggered.connect(lambda: self._delete_selection(selected))
        return menu

    def eventFilter(self, watched, event):
        if (watched is self.tree and event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Delete
                and event.modifiers() == Qt.KeyboardModifier.NoModifier):
            self._delete_current_selection()
            return True
        return super().eventFilter(watched, event)

    def _delete_current_selection(self):
        if self._file_job is not None:
            return
        selected = self._selected_paths()
        if not selected:
            return
        if self.root_path and any(p == Path(self.root_path).resolve() for p in selected):
            return
        self._delete_selection(selected)

    def _open_in_explorer(self, path):
        path = Path(path)
        if path.is_dir():
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        result = QProcess.startDetached('explorer.exe', ['/select,', str(path)])
        started = result[0] if isinstance(result, tuple) else result
        if not started:
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        return True

    def _copy_paths_to_clipboard(self, paths):
        value = '\r\n'.join(str(path) for path in paths)
        QApplication.clipboard().setText(value)
        if QApplication.clipboard().text() != value:
            QMessageBox.warning(self, '复制失败', 'Windows 剪贴板暂不可用，请稍后重试。')
            return
        self.operationCompleted.emit(f'已复制 {len(paths)} 个路径')

    def _copy_files(self, paths):
        paths = [Path(path) for path in paths if Path(path).exists()]
        if not paths:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        mime.setData('Preferred DropEffect', b'\x01\x00\x00\x00')
        QApplication.clipboard().setMimeData(mime)
        if self._clipboard_paths() != paths:
            QMessageBox.warning(self, '复制失败', 'Windows 剪贴板暂不可用，请稍后重试。')
            return
        self.operationCompleted.emit(f'已复制 {len(paths)} 个文件或文件夹')

    def _clipboard_paths(self):
        mime = QApplication.clipboard().mimeData()
        urls = mime.urls() if mime is not None else []
        return [Path(url.toLocalFile()) for url in urls
                if url.isLocalFile() and Path(url.toLocalFile()).exists()]

    def _paste_files(self, target):
        paths = self._clipboard_paths()
        if paths and Path(target).is_dir():
            self._start_file_operation('粘贴', file_ops.paste, paths, Path(target))

    def _compress_to_zip(self, paths):
        self._start_file_operation('压缩', file_ops.compress, [Path(path) for path in paths])

    def _extract_zip(self, paths):
        self._start_file_operation('解压', file_ops.extract_all,
                                   [Path(path) for path in paths])

    def _delete_selection(self, paths):
        # Recycle Bin, never an erase: a mis-click on a production log is
        # undoable. Windows additionally refuses the loaded measurement (the
        # reader holds it open), which the operation reports as an error.
        paths = [Path(path) for path in paths if Path(path).exists()]
        if not paths:
            return
        names = '、'.join(path.name for path in paths[:5]) \
                + ('…' if len(paths) > 5 else '')
        answer = QMessageBox.question(
            self, '删除',
            f'把 {len(paths)} 项移入回收站？\n\n{names}\n\n'
            '可从回收站恢复；正在加载的测量文件会被拒绝删除。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start_file_operation('删除', file_ops.delete, paths)

    def _start_file_operation(self, verb, operation, *args):
        if self._file_job is not None:
            return
        self._operation_verb = verb
        self.operation_status.setText(f'正在{verb}…')
        self.operation_status.show()
        self.cancel_operation.show()
        job = self._file_job = _FileJob(operation, args, self)
        job.progressed.connect(lambda name: self.operation_status.setText(f'正在{verb}：{name}'))
        job.finished.connect(self._finish_file_operation)
        job.start()

    def cancel_file_operation(self):
        if self._file_job is not None:
            self._file_job.requestInterruption()

    def _finish_file_operation(self):
        job = self._file_job
        result = self._last_file_result = job.result
        self._file_job = None
        job.deleteLater()
        self.operation_status.hide()
        self.cancel_operation.hide()
        message = f'{self._operation_verb}完成：{len(result.paths)} 项'
        if result.cancelled:
            message = f'{self._operation_verb}已取消，已完成 {len(result.paths)} 项'
        if result.errors:
            message += '\n' + '\n'.join(result.errors)
        if not getattr(self.window(), '_closing', False):
            if result.paths:
                self.select_file(str(result.paths[-1]))
            if result.errors:
                QMessageBox.warning(self, '文件操作失败', message)
        self.operationCompleted.emit(message.replace('\n', '; '))
