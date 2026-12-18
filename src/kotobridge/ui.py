from __future__ import annotations

import os
import sys
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Qt, QTimer
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QProgressBar, QTableWidget, QInputDialog,
    QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView,
    QSplitter, QTreeWidget, QTreeWidgetItem, QButtonGroup, QMenu,
    QStackedWidget, QListWidget, QListWidgetItem,
)

from kotobridge.memory import TranslationMemory
from kotobridge.project import Project
from kotobridge.engines.native_engine import AmbiguousEngineError
from kotobridge.engines.malie_probe import inspect_malie_game_folder
from kotobridge.patch_installer import apply_game_patch_zip as apply_installable_patch
from kotobridge.providers import ArgosTranslator, DeepLTranslator
from kotobridge.translation import TranslationService

APP_DIR = Path.home() / ".kotobridge"
PROJECT_DIR = Path.home() / "Documents" / "KotoBridge Projects"


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)


class TranslationWorker(QRunnable):
    def __init__(self, service: TranslationService, entries, source: str, target: str):
        super().__init__()
        self.service = service
        self.entries = entries
        self.source = source
        self.target = target
        self.signals = WorkerSignals()

    def run(self):
        try:
            result = self.service.translate_entries(
                self.entries, self.source, self.target,
                progress=lambda done, total: self.signals.progress.emit(done, total),
            )
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("KotoBridge")
        self.resize(1220, 780)
        self.project: Project | None = None
        self.project_file: Path | None = None
        self.thread_pool = QThreadPool.globalInstance()
        self._worker = None
        self._status_filter = "all"
        self._file_filter: tuple[str, str] | None = None
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(800)
        self.save_timer.timeout.connect(self._save_project_quietly)
        self._build_ui()
        self._style()


    def _build_ui(self):
        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)
        self._build_projects_page()
        self._build_editor_page()
        self.stack.addWidget(self.projects_page)
        self.stack.addWidget(self.editor_page)
        self._refresh_recent_projects()
        self.stack.setCurrentWidget(self.projects_page)

    def _build_projects_page(self):
        self.projects_page = QWidget()
        self.projects_page.setObjectName("projectsPage")
        page = QVBoxLayout(self.projects_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        nav = QFrame()
        nav.setObjectName("globalNav")
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(26, 0, 26, 0)
        mark = QLabel("K")
        mark.setObjectName("appMark")
        mark.setFixedSize(32, 32)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav_layout.addWidget(mark)
        brand = QLabel("KotoBridge")
        brand.setObjectName("brandTitle")
        nav_layout.addWidget(brand)
        nav_layout.addSpacing(24)
        current = QLabel("Translation Projects")
        current.setObjectName("navCurrent")
        nav_layout.addWidget(current)
        nav_layout.addStretch()

        open_existing = QPushButton("Open project")
        open_existing.setObjectName("secondaryButton")
        open_existing.clicked.connect(self.open_project)
        nav_layout.addWidget(open_existing)
        import_strings = QPushButton("Import strings")
        import_strings.setObjectName("secondaryButton")
        import_strings.clicked.connect(self.import_strings_file)
        nav_layout.addWidget(import_strings)
        new_project = QPushButton("+  New project")
        new_project.setObjectName("primaryButton")
        new_project.clicked.connect(self.choose_folder)
        nav_layout.addWidget(new_project)
        nav.setFixedHeight(58)
        page.addWidget(nav)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(46, 34, 46, 28)
        content_layout.setSpacing(18)
        heading_row = QHBoxLayout()
        heading_stack = QVBoxLayout()
        heading_stack.setSpacing(4)
        heading = QLabel("Your translation projects")
        heading.setObjectName("pageHeading")
        subtitle = QLabel("Open a project or start translating a new game. Original files stay untouched.")
        subtitle.setObjectName("muted")
        heading_stack.addWidget(heading)
        heading_stack.addWidget(subtitle)
        heading_row.addLayout(heading_stack)
        heading_row.addStretch()
        refresh = QPushButton("Refresh")
        refresh.setObjectName("secondaryButton")
        refresh.clicked.connect(self._refresh_recent_projects)
        heading_row.addWidget(refresh)
        content_layout.addLayout(heading_row)

        recent = QFrame()
        recent.setObjectName("recentPanel")
        recent_layout = QVBoxLayout(recent)
        recent_layout.setContentsMargins(18, 16, 18, 18)
        recent_header = QHBoxLayout()
        recent_title = QLabel("Recent projects")
        recent_title.setObjectName("sectionTitle")
        recent_header.addWidget(recent_title)
        recent_header.addStretch()
        self.recent_count = QLabel("0 saved")
        self.recent_count.setObjectName("muted")
        recent_header.addWidget(self.recent_count)
        recent_layout.addLayout(recent_header)

        self.recent_projects = QListWidget()
        self.recent_projects.setObjectName("recentProjects")
        self.recent_projects.setSpacing(5)
        self.recent_projects.setWordWrap(True)
        self.recent_projects.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.recent_projects.itemDoubleClicked.connect(self._open_recent_project)
        recent_layout.addWidget(self.recent_projects, 1)
        self.no_projects_label = QLabel(
            "No saved projects yet.\\nChoose New project to scan a game folder, or Import strings to start from CSV/JSON."
        )
        self.no_projects_label.setObjectName("emptyState")
        self.no_projects_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        recent_layout.addWidget(self.no_projects_label)
        content_layout.addWidget(recent, 1)
        page.addWidget(content, 1)

        footer = QLabel("KotoBridge  ·  Built-in script parsers  ·  Local project files")
        footer.setObjectName("footerText")
        footer.setContentsMargins(46, 0, 46, 16)
        page.addWidget(footer)

    def _build_editor_page(self):
        self.editor_page = QWidget()
        self.editor_page.setObjectName("editorPage")
        page = QVBoxLayout(self.editor_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        nav = QFrame()
        nav.setObjectName("globalNav")
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(20, 0, 20, 0)
        nav_layout.setSpacing(12)
        mark = QLabel("K")
        mark.setObjectName("appMark")
        mark.setFixedSize(30, 30)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav_layout.addWidget(mark)
        brand = QLabel("KotoBridge")
        brand.setObjectName("brandTitle")
        nav_layout.addWidget(brand)
        back = QPushButton("←  Projects")
        back.setObjectName("navButton")
        back.clicked.connect(self._show_projects_page)
        nav_layout.addSpacing(14)
        nav_layout.addWidget(back)
        nav_layout.addStretch()

        self.import_file_button = QPushButton("Import strings")
        self.import_file_button.setObjectName("navButton")
        self.import_file_button.clicked.connect(self.import_strings_file)
        nav_layout.addWidget(self.import_file_button)
        self.glossary_button = QPushButton("Glossary")
        self.glossary_button.setObjectName("navButton")
        self.glossary_button.clicked.connect(self.edit_glossary)
        nav_layout.addWidget(self.glossary_button)
        save_nav = QPushButton("Save")
        save_nav.setObjectName("navButton")
        save_nav.clicked.connect(self.save_project)
        nav_layout.addWidget(save_nav)
        nav.setFixedHeight(54)
        page.addWidget(nav)

        project_header = QFrame()
        project_header.setObjectName("projectHeader")
        project_layout = QHBoxLayout(project_header)
        project_layout.setContentsMargins(24, 15, 24, 13)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        self.project_heading = QLabel("No project open")
        self.project_heading.setObjectName("projectHeading")
        self.project_subtitle = QLabel("Choose a game folder to detect its engine and extract dialogue.")
        self.project_subtitle.setObjectName("muted")
        titles.addWidget(self.project_heading)
        titles.addWidget(self.project_subtitle)
        project_layout.addLayout(titles)
        project_layout.addStretch()
        self.engine_label = QLabel("No engine detected")
        self.engine_label.setObjectName("engineBadge")
        project_layout.addWidget(self.engine_label)
        page.addWidget(project_header)

        controls_card = QFrame()
        controls_card.setObjectName("toolbarPanel")
        controls = QHBoxLayout(controls_card)
        controls.setContentsMargins(20, 10, 20, 10)
        controls.setSpacing(8)
        self.source_language = QComboBox()
        for label, code in (("Japanese", "JA"), ("Chinese (Simplified)", "ZH"), ("Korean", "KO"), ("English", "EN"), ("Auto detect", "auto")):
            self.source_language.addItem(label, code)
        self.source_language.setMinimumWidth(120)
        self.target_language = QComboBox()
        for label, code in (("English", "EN-US"), ("Japanese", "JA"), ("Chinese (Simplified)", "ZH"), ("Korean", "KO"), ("Spanish", "ES"), ("French", "FR"), ("German", "DE")):
            self.target_language.addItem(label, code)
        self.target_language.setMinimumWidth(120)
        self.provider = QComboBox()
        self.provider.addItem("DeepL API", "deepl")
        self.provider.addItem("Argos · offline", "argos")
        self.provider.setMinimumWidth(128)

        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("DeepL API key")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setMinimumWidth(130)
        self.api_key.setMaximumWidth(210)
        try:
            import keyring
            self.api_key.setText(keyring.get_password("KotoBridge", "deepl") or os.environ.get("DEEPL_AUTH_KEY", ""))
        except Exception:
            self.api_key.setText(os.environ.get("DEEPL_AUTH_KEY", ""))

        self.save_key_button = QPushButton("Save key")
        self.save_key_button.setObjectName("secondaryButton")
        self.save_key_button.clicked.connect(self.save_api_key)
        source_label = QLabel("From")
        source_label.setObjectName("fieldLabel")
        target_label = QLabel("To")
        target_label.setObjectName("fieldLabel")
        controls.addWidget(source_label)
        controls.addWidget(self.source_language)
        controls.addWidget(target_label)
        controls.addWidget(self.target_language)
        controls.addWidget(self.provider, 1)
        controls.addWidget(self.api_key, 2)
        controls.addWidget(self.save_key_button)

        self.translate_button = QPushButton("▶  Translate missing")
        self.translate_button.setObjectName("primaryButton")
        self.translate_button.clicked.connect(self.translate_missing)
        controls.addWidget(self.translate_button)
        self.export_button = QPushButton("Export copy")
        self.export_button.setObjectName("secondaryButton")
        self.export_button.clicked.connect(self.export_project)
        controls.addWidget(self.export_button)

        self.more_button = QPushButton("More  ▾")
        self.more_button.setObjectName("secondaryButton")
        self.more_menu = QMenu(self)
        for label, callback in (
            ("Save project", self.save_project),
            ("Import translations (.kbpatch)", self.import_patch),
            ("Share translations (.kbpatch)", self.export_patch),
            ("Build installable ZIP patch", self.export_game_patch),
            ("Apply installable ZIP patch…", self.apply_game_patch_zip),
        ):
            action = QAction(label, self)
            action.triggered.connect(callback)
            self.more_menu.addAction(action)
        self.more_menu.addSeparator()
        glossary_action = QAction("Edit glossary and style guide…", self)
        glossary_action.triggered.connect(self.edit_glossary)
        self.more_menu.addAction(glossary_action)
        self.more_button.setMenu(self.more_menu)
        controls.addWidget(self.more_button)
        self.provider.currentIndexChanged.connect(self._update_provider_controls)
        page.addWidget(controls_card)

        progress_row = QHBoxLayout()
        progress_row.setContentsMargins(20, 3, 20, 7)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.status = QLabel("Ready  ·  Original game files are never edited")
        self.status.setObjectName("muted")
        progress_row.addWidget(self.progress, 1)
        progress_row.addWidget(self.status, 2)
        page.addLayout(progress_row)

        tab_bar = QFrame()
        tab_bar.setObjectName("tabBar")
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(20, 0, 20, 0)
        self.editor_tab = QLabel("Text")
        self.editor_tab.setObjectName("activeTab")
        tab_layout.addWidget(self.editor_tab)
        tab_layout.addStretch()
        self.count_label = QLabel("Open a game folder to begin.")
        self.count_label.setObjectName("muted")
        tab_layout.addWidget(self.count_label)
        page.addWidget(tab_bar)

        editor = QSplitter(Qt.Orientation.Horizontal)
        editor.setObjectName("editorSplitter")
        editor.setChildrenCollapsible(False)
        editor.setHandleWidth(1)

        file_panel = QFrame()
        file_panel.setObjectName("filePanel")
        file_layout = QVBoxLayout(file_panel)
        file_layout.setContentsMargins(0, 0, 0, 0)
        files_title = QLabel("FILES")
        files_title.setObjectName("sectionHeading")
        files_title.setContentsMargins(15, 12, 10, 6)
        file_layout.addWidget(files_title)
        self.file_tree = QTreeWidget()
        self.file_tree.setObjectName("fileTree")
        self.file_tree.setHeaderHidden(True)
        self.file_tree.setRootIsDecorated(True)
        self.file_tree.setIndentation(14)
        self.file_tree.setUniformRowHeights(True)
        self.file_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.file_tree.itemSelectionChanged.connect(self._file_selection_changed)
        file_layout.addWidget(self.file_tree, 1)
        editor.addWidget(file_panel)

        text_panel = QFrame()
        text_panel.setObjectName("textPanel")
        text_layout = QVBoxLayout(text_panel)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(0)
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(15, 8, 15, 8)
        filter_row.setSpacing(7)
        filter_label = QLabel("Filter:")
        filter_label.setObjectName("muted")
        filter_row.addWidget(filter_label)
        self.status_filter_group = QButtonGroup(self)
        self.status_filter_group.setExclusive(True)
        self.status_buttons: dict[str, QPushButton] = {}
        for key, label in (("all", "All"), ("pending", "Pending"), ("translated", "Translated"), ("edited", "Edited"), ("failed", "Failed")):
            button = QPushButton(label)
            button.setObjectName("filterButton")
            button.setCheckable(True)
            button.setChecked(key == "all")
            button.clicked.connect(lambda _checked=False, state=key: self._set_status_filter(state))
            self.status_filter_group.addButton(button)
            self.status_buttons[key] = button
            filter_row.addWidget(button)
        filter_row.addStretch()
        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("searchField")
        self.filter_edit.setPlaceholderText("Search source, translation or context…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setMinimumWidth(220)
        self.filter_edit.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.filter_edit, 1)
        text_layout.addLayout(filter_row)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("translationTable")
        self.table.setHorizontalHeaderLabels(["#", "STATUS", "SPEAKER", "SOURCE", "TRANSLATION"])
        table_header = self.table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        table_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        table_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 48)
        self.table.setColumnWidth(1, 98)
        self.table.setColumnWidth(2, 125)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(64)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(False)
        self.table.itemChanged.connect(self._table_edited)
        text_layout.addWidget(self.table, 1)

        editor.addWidget(text_panel)
        editor.setSizes([205, 1015])
        editor.setStretchFactor(0, 0)
        editor.setStretchFactor(1, 1)
        page.addWidget(editor, 1)

        self.save_button = QPushButton("Save project")
        self.export_patch_button = QPushButton("Share translations")
        self.game_patch_button = QPushButton("Build game patch")
        self.untranslated_only = QCheckBox()
        self.untranslated_only.setChecked(False)
        self._update_provider_controls()

    def _style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #ffffff; color: #202733; font-family: "Segoe UI", "Arial"; font-size: 9pt; }
            #projectsPage, #editorPage { background: #ffffff; }
            #globalNav { background: #ffffff; border-bottom: 1px solid #e6e9ee; }
            #appMark { background: #202b3a; color: #ffffff; border: 0; border-radius: 7px; font-size: 16pt; font-weight: 800; }
            #brandTitle { color: #202733; font-size: 11pt; font-weight: 750; }
            #navCurrent { color: #344052; font-size: 9pt; font-weight: 650; }
            #navButton { background: transparent; border: 0; color: #5f6876; padding: 7px 9px; font-weight: 550; }
            #navButton:hover { color: #172231; background: #f3f5f8; }
            #pageHeading { color: #18212e; font-size: 21pt; font-weight: 720; }
            #projectHeading { color: #18212e; font-size: 15pt; font-weight: 700; }
            #muted, #footerText { color: #7a8492; }
            #footerText { font-size: 8pt; }
            #sectionTitle { color: #283241; font-size: 10pt; font-weight: 700; }
            #sectionHeading { color: #7b8491; font-size: 8pt; font-weight: 750; letter-spacing: 1px; }
            #recentPanel { background: #fbfcfd; border: 1px solid #e6e9ee; border-radius: 6px; }
            #recentProjects { background: transparent; border: 0; outline: 0; color: #273141; }
            #recentProjects::item { background: #ffffff; border: 1px solid #e6e9ee; border-radius: 4px; padding: 12px 14px; margin: 2px 1px; }
            #recentProjects::item:hover { border-color: #b9c7d7; background: #fbfdff; }
            #recentProjects::item:selected { border-color: #9bb5cf; background: #f2f7fc; color: #1d2b3d; }
            #emptyState { color: #8a93a0; background: #ffffff; border: 1px dashed #d9dee5; border-radius: 5px; padding: 30px; }
            #projectHeader, #toolbarPanel, #tabBar { background: #ffffff; border-bottom: 1px solid #e9ebef; }
            #engineBadge { color: #18704f; background: #eaf8f1; border: 1px solid #cdebdc; border-radius: 4px; padding: 5px 9px; font-weight: 650; }
            #activeTab { color: #202b3a; font-weight: 700; padding: 11px 6px 9px; border-bottom: 2px solid #202b3a; }
            #fieldLabel { color: #697483; font-size: 8pt; font-weight: 650; }
            QPushButton { background: #ffffff; color: #323d4c; border: 1px solid #dce1e7; border-radius: 4px; padding: 7px 11px; min-height: 18px; font-weight: 600; }
            QPushButton:hover { background: #f6f8fa; border-color: #c6ced8; }
            QPushButton:pressed { background: #edf0f4; }
            QPushButton:disabled { color: #a7afb9; background: #f5f6f7; border-color: #eceef1; }
            #primaryButton { background: #202b3a; color: #ffffff; border: 1px solid #202b3a; padding: 8px 13px; }
            #primaryButton:hover { background: #344357; border-color: #344357; }
            #secondaryButton { background: #ffffff; color: #344052; }
            #secondaryButton:hover { background: #f7f9fb; }
            #filterButton { border-color: transparent; background: transparent; color: #667180; padding: 5px 7px; min-height: 15px; font-weight: 550; }
            #filterButton:hover { background: #f4f6f8; }
            #filterButton:checked { color: #202b3a; background: #eef1f5; border-color: #e1e5ea; }
            QComboBox, QLineEdit { background: #ffffff; color: #273241; border: 1px solid #dce1e7; border-radius: 4px; padding: 6px 8px; min-height: 19px; }
            QComboBox:hover, QLineEdit:focus { border-color: #9cabbc; }
            QComboBox QAbstractItemView { background: #ffffff; color: #273241; selection-background-color: #edf2f7; selection-color: #1f2937; }
            #filePanel { background: #ffffff; border-right: 1px solid #e6e9ee; }
            #fileTree { background: #ffffff; color: #3a4451; border: 0; outline: 0; padding: 2px 7px 8px; }
            #fileTree::item { padding: 6px 5px; border-radius: 3px; }
            #fileTree::item:hover { background: #f6f8fa; }
            #fileTree::item:selected { color: #22364d; background: #edf3f8; }
            #textPanel { background: #ffffff; }
            #translationTable { background: #ffffff; alternate-background-color: #fcfcfd; color: #273241; border: 0; gridline-color: #f0f1f3; selection-background-color: #eef3f8; selection-color: #26364a; outline: 0; }
            #translationTable::item { padding: 10px 8px; border-bottom: 1px solid #f0f1f3; }
            #translationTable::item:selected { background: #eef3f8; color: #26364a; }
            QHeaderView::section { background: #ffffff; color: #7b8491; border: 0; border-bottom: 1px solid #e9ebef; padding: 9px 8px; font-size: 8pt; font-weight: 750; }
            QSplitter::handle { background: #e8ebef; }
            QProgressBar { background: #edf0f2; border: 0; border-radius: 2px; min-height: 4px; max-height: 4px; }
            QProgressBar::chunk { background: #1f8a63; border-radius: 2px; }
            QMenu { background: #ffffff; color: #273241; border: 1px solid #dfe3e8; padding: 5px; }
            QMenu::item { padding: 7px 22px 7px 12px; border-radius: 4px; }
            QMenu::item:selected { background: #edf2f7; }
        """)

    def _show_projects_page(self):
        self.stack.setCurrentWidget(self.projects_page)
        self._refresh_recent_projects()

    def _show_editor_page(self):
        if self.project is not None:
            self.stack.setCurrentWidget(self.editor_page)

    def _refresh_recent_projects(self):
        if not hasattr(self, "recent_projects"):
            return
        PROJECT_DIR.mkdir(parents=True, exist_ok=True)
        paths = sorted(
            PROJECT_DIR.glob("*.kotobridge.json"),
            key=lambda item: item.stat().st_mtime if item.exists() else 0,
            reverse=True,
        )
        self.recent_projects.clear()
        for path in paths:
            try:
                saved = Project.load(path)
                name = saved.source_file.stem if saved.source_file else saved.game_folder.name
                detail = f"{saved.engine_name}  ·  {len(saved.entries):,} strings"
                tooltip = str(saved.game_folder)
            except Exception as exc:
                name = path.stem.replace(".kotobridge", "")
                detail = "Project could not be read"
                tooltip = str(exc)
            item = QListWidgetItem(f"{name or 'Translation project'}  ·  {detail}")
            item.setToolTip(tooltip)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.recent_projects.addItem(item)
        count = len(paths)
        self.recent_count.setText(f"{count:,} saved")
        self.no_projects_label.setVisible(count == 0)
        self.recent_projects.setVisible(count > 0)

    def _open_recent_project(self, item):
        path_value = item.data(Qt.ItemDataRole.UserRole)
        if not path_value:
            return
        try:
            path = Path(path_value)
            self.project = Project.load(path)
            self.project_file = path
            self._refresh_table()
            self.status.setText("Project loaded")
            self._show_editor_page()
        except Exception as exc:
            QMessageBox.warning(self, "Could not open project", str(exc))

    def _update_provider_controls(self):
        if not hasattr(self, "provider"):
            return
        use_deepl = self.provider.currentData() == "deepl"
        self.api_key.setVisible(use_deepl)
        self.save_key_button.setVisible(use_deepl)
        self.provider.setToolTip(
            "DeepL API; usage is checked before Developer-key requests."
            if use_deepl else
            "Argos runs offline after you install its package and a compatible language pair."
        )

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a game folder")
        if not folder:
            return
        try:
            try:
                project = Project.scan(Path(folder))
            except AmbiguousEngineError as ambiguity:
                options = [
                    f"{candidate.display_name}  ({candidate.engine_id})"
                    for candidate in ambiguity.candidates
                ]
                selected, accepted = QInputDialog.getItem(
                    self,
                    "Choose the game's script engine",
                    "Some script files use shared or generic extensions. Choose the parser that matches this game's engine:",
                    options,
                    0,
                    False,
                )
                if not accepted:
                    return
                index = options.index(selected)
                project = Project.scan(Path(folder), ambiguity.candidates[index].engine_id)

            self.project = project
            safe_name = self.project.game_folder.name.replace(" ", "_") or "game"
            self.project_file = PROJECT_DIR / f"{safe_name}.kotobridge.json"
            self._refresh_table()
            self._show_editor_page()
            self.status.setText("Extracted safely · Original game files were not changed")
            self.save_project()
        except Exception as exc:
            try:
                inspection = inspect_malie_game_folder(Path(folder))
            except Exception:
                inspection = None
            if inspection is not None and inspection.engine == "Malie System":
                self._show_malie_scan_error(Path(folder), exc, inspection)
            else:
                QMessageBox.warning(self, "Could not open game", str(exc))


    def _show_malie_scan_error(self, folder: Path, error: Exception, inspection=None):
        inspection = inspection or inspect_malie_game_folder(folder)
        candidate_lines: list[str] = []
        for relative in (inspection.resource_candidates or [])[:18]:
            try:
                candidate = folder.joinpath(*PurePosixPath(relative).parts)
                size = candidate.stat().st_size
                with candidate.open("rb") as stream:
                    header = stream.read(16)
                candidate_lines.append(
                    f"  • {relative}  ({size:,} bytes; header {header.hex(' ') or 'empty'})"
                )
            except OSError:
                candidate_lines.append(f"  • {relative}  (could not read metadata)")

        archive_names = inspection.data_archives or []
        exec_names = inspection.loose_exec_files or []
        lines = [
            "KotoBridge identified Malie System from the game's executable, but could not extract a supported script resource.",
            "",
            f"Game folder: {folder}",
            f"Data folder: {'found' if inspection.has_data_directory else 'not found'}",
            f"Loose EXEC-name candidates: {len(exec_names)}",
            f"Possible archive/container candidates: {len(archive_names)}",
        ]
        if exec_names:
            lines.extend(["", "Loose EXEC candidates:"] + [f"  • {name}" for name in exec_names[:12]])
        if archive_names:
            lines.extend(["", "Archive candidates:"] + [f"  • {name}" for name in archive_names[:18]])
        if candidate_lines:
            lines.extend(
                ["", "Other possible resource containers (not assumed to be archives):"]
                + candidate_lines
            )
        if inspection.notes:
            lines.extend(["", "Inspection notes:"] + [f"  • {note}" for note in inspection.notes[:8]])

        lines.extend([
            "",
            "What this means:",
            "• Executable detection succeeded; script extraction did not.",
            "• This build reads loose EXEC files and EXEC entries inside unencrypted LIB/LIBU archives.",
            "• Generic .dat/.bin files are inspected by signature. Unknown or encrypted containers are not guessed or rewritten.",
            "• No original game files were changed.",
            "",
            "Select the installed game directory that contains both the executable and its data resources. A disc-image folder or only the executable is not enough.",
            "",
            f"Underlying parser message: {error}",
        ])
        details = "\\n".join(lines)
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle("Malie detected · scripts not readable")
        dialog.setText(
            "KotoBridge identified Malie System, but did not find a script resource this build can currently extract."
        )
        dialog.setInformativeText(
            "Engine detection succeeded; script extraction did not. Expand Details to see the resource inventory and signatures."
        )
        dialog.setDetailedText(details)
        copy_button = dialog.addButton("Copy diagnostics", QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Close)
        dialog.exec()
        if dialog.clickedButton() is copy_button:
            QApplication.clipboard().setText(details)

    def import_strings_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import strings", "", "Translation files (*.csv *.json)")
        if not path:
            return
        try:
            self.project = Project.scan_file(Path(path))
            safe_name = self.project.source_file.stem.replace(" ", "_")
            self.project_file = PROJECT_DIR / f"{safe_name}.kotobridge.json"
            self._refresh_table()
            self._show_editor_page()
            self.status.setText("Imported structured strings · Original file is unchanged")
            self.save_project()
        except Exception as exc:
            QMessageBox.warning(self, "Could not import file", str(exc))

    def import_patch(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open the same game version first, then import its .kbpatch translation data.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import KotoBridge translation data", "", "KotoBridge patches (*.kbpatch)")
        if not path:
            return
        try:
            matched, unmatched = self.project.apply_patch(Path(path))
            self._refresh_table()
            self._save_project_quietly()
            QMessageBox.information(
                self, "Translation data imported",
                f"Imported {matched:,} translated lines.\n{unmatched:,} lines did not match this game version and were skipped.\n\nNo game files were changed."
            )
        except Exception as exc:
            QMessageBox.warning(self, "Could not import translation data", str(exc))

    def export_patch(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open a game project first.")
            return
        project_name = self.project.source_file.stem if self.project.source_file else self.project.game_folder.name
        default_path = str(PROJECT_DIR / f"{project_name}_{self.target_language.currentData().lower()}.kbpatch")
        path, _ = QFileDialog.getSaveFileName(self, "Export translation data (not an installable game patch)", default_path, "KotoBridge patches (*.kbpatch)")
        if not path:
            return
        try:
            patch_path = Path(path)
            if patch_path.suffix.lower() != ".kbpatch":
                patch_path = patch_path.with_suffix(".kbpatch")
            self.project.export_patch(patch_path, self.target_language.currentData())
            QMessageBox.information(
                self, "Translation data exported",
                f"Translation data package saved to:\n{patch_path}\n\nOnly translated strings and their source identifiers are included. No game assets, scripts, audio, or images are packaged."
            )
            self.status.setText(f"Translation data exported · {patch_path.name}")
        except Exception as exc:
            QMessageBox.warning(self, "Patch export failed", str(exc))

    def export_game_patch(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open a game folder first.")
            return
        project_name = self.project.game_folder.name or "visual_novel"
        default_path = str(PROJECT_DIR / f"{project_name}_{self.target_language.currentData().lower()}_patch.zip")
        path, _ = QFileDialog.getSaveFileName(
            self, "Build installable translation patch", default_path, "ZIP translation patches (*.zip)"
        )
        if not path:
            return
        try:
            patch_path = Path(path)
            if patch_path.suffix.lower() != ".zip":
                patch_path = patch_path.with_suffix(".zip")
            output, count = self.project.export_game_patch(patch_path, self.target_language.currentData())
            QMessageBox.information(
                self, "Game patch built",
                f"Installable patch saved to:\n{output}\n\n"
                f"It contains {count:,} changed game files only. Unchanged game assets and executables are not included. "
                "Back up the matching game before applying it."
            )
            self.status.setText(f"Installable patch built · {output.name} · {count:,} changed files")
        except Exception as exc:
            QMessageBox.warning(self, "Game patch failed", str(exc))

    def apply_game_patch_zip(self):
        patch_file, _ = QFileDialog.getOpenFileName(
            self, "Select installable KotoBridge patch", "", "ZIP translation patches (*.zip)"
        )
        if not patch_file:
            return
        game_folder = QFileDialog.getExistingDirectory(self, "Select the matching original game folder")
        if not game_folder:
            return
        answer = QMessageBox.question(
            self,
            "Apply translation patch?",
            "KotoBridge will verify the game's original file hashes, back up every file it changes, "
            "and then apply the patch. Close the game before continuing.\n\n"
            "The original game folder will be modified. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = apply_installable_patch(Path(patch_file), Path(game_folder))
            QMessageBox.information(
                self,
                "Patch applied",
                f"Applied {result.files_applied:,} files successfully.\n\n"
                f"Backup created at:\n{result.backup_folder}\n\n"
                "Keep this backup until you have tested the translated game.",
            )
            self.status.setText(f"Patch applied · {result.files_applied:,} files · Backup created")
        except Exception as exc:
            QMessageBox.warning(self, "Patch not applied", str(exc))

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open KotoBridge project", str(PROJECT_DIR), "KotoBridge project (*.kotobridge.json)")
        if not path:
            return
        try:
            self.project = Project.load(Path(path))
            self.project_file = Path(path)
            self._refresh_table()
            self._show_editor_page()
            self.status.setText("Project loaded")
        except Exception as exc:
            QMessageBox.warning(self, "Could not open project", str(exc))

    def _refresh_table(self):
        if not self.project:
            return
        entries = self.project.entries
        translated = sum(bool(entry.target.strip()) for entry in entries)
        edited = sum(getattr(entry, "status", "") == "edited" for entry in entries)
        pending = sum(not entry.target.strip() for entry in entries)

        project_name = self.project.source_file.stem if self.project.source_file else self.project.game_folder.name
        self.project_heading.setText(project_name or "Translation project")
        self.project_subtitle.setText(str(self.project.game_folder))
        self.engine_label.setText(self.project.engine_name)
        self.count_label.setText(f"{len(entries):,} lines · {translated:,} translated · {pending:,} pending")

        self._refresh_file_tree()
        self.table.blockSignals(True)
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            status = "pending" if not entry.target.strip() else (
                "edited" if getattr(entry, "status", "") == "edited" else "translated"
            )
            speaker = ""
            marker = "Speaker: "
            if marker in entry.context:
                speaker = entry.context.split(marker, 1)[1].split(" · ", 1)[0]

            number_item = QTableWidgetItem(str(row + 1))
            number_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            number_item.setFlags(number_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            status_item = QTableWidgetItem(status)
            status_item.setFlags(status_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if status == "translated":
                status_item.setForeground(QColor("#16724f"))
                status_item.setBackground(QColor("#eaf8f1"))
            elif status == "edited":
                status_item.setForeground(QColor("#855b16"))
                status_item.setBackground(QColor("#fff6e5"))
            else:
                status_item.setForeground(QColor("#6f7885"))

            speaker_item = QTableWidgetItem(speaker)
            speaker_item.setFlags(speaker_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            source = QTableWidgetItem(entry.source)
            source.setFlags(source.flags() & ~Qt.ItemFlag.ItemIsEditable)

            target = QTableWidgetItem(entry.target)
            target.setToolTip("Double-click to edit. Changes are saved automatically.")
            self.table.setItem(row, 0, number_item)
            self.table.setItem(row, 1, status_item)
            self.table.setItem(row, 2, speaker_item)
            self.table.setItem(row, 3, source)
            self.table.setItem(row, 4, target)
        self.table.blockSignals(False)

        counts = {
            "all": len(entries),
            "pending": pending,
            "translated": translated - edited,
            "edited": edited,
            "failed": sum(getattr(entry, "status", "") == "failed" for entry in entries),
        }
        labels = {"all": "All", "pending": "Pending", "translated": "Translated", "edited": "Edited", "failed": "Failed"}
        for key, button in self.status_buttons.items():
            button.setText(f"{labels[key]}  {counts[key]:,}")
        self._apply_filter()

    def _refresh_file_tree(self):
        self.file_tree.blockSignals(True)
        self.file_tree.clear()
        all_item = QTreeWidgetItem(self.file_tree, [f"All files  ({len(self.project.entries):,})"])
        all_item.setData(0, Qt.ItemDataRole.UserRole, ("all", ""))
        all_item.setExpanded(True)

        counts: dict[str, int] = {}
        for entry in self.project.entries:
            counts[entry.file] = counts.get(entry.file, 0) + 1

        folder_nodes: dict[str, QTreeWidgetItem] = {}
        for relative, count in sorted(counts.items(), key=lambda item: item[0].casefold()):
            parts = PurePosixPath(relative).parts or (relative,)
            parent = all_item
            prefix: list[str] = []
            for part in parts[:-1]:
                prefix.append(part)
                key = "/".join(prefix)
                if key not in folder_nodes:
                    folder = QTreeWidgetItem(parent, [part])
                    folder.setData(0, Qt.ItemDataRole.UserRole, ("folder", key))
                    folder_nodes[key] = folder
                parent = folder_nodes[key]
            leaf = QTreeWidgetItem(parent, [f"{parts[-1]}  ({count:,})"])
            leaf.setData(0, Qt.ItemDataRole.UserRole, ("file", relative))
        self.file_tree.expandToDepth(1)
        self.file_tree.setCurrentItem(all_item)
        self._file_filter = None
        self.file_tree.blockSignals(False)

    def _file_selection_changed(self):
        items = self.file_tree.selectedItems()
        if not items:
            self._file_filter = None
        else:
            data = items[0].data(0, Qt.ItemDataRole.UserRole)
            if not data or data[0] == "all":
                self._file_filter = None
            else:
                self._file_filter = (data[0], data[1])
        self._apply_filter()

    def _set_status_filter(self, status: str):
        self._status_filter = status
        button = self.status_buttons.get(status)
        if button:
            button.setChecked(True)
        self._apply_filter()

    def _apply_filter(self, *_args):
        if not self.project:
            return
        query = self.filter_edit.text().strip().casefold()
        for row, entry in enumerate(self.project.entries):
            entry_status = "pending" if not entry.target.strip() else (
                "edited" if getattr(entry, "status", "") == "edited" else "translated"
            )
            matches_query = not query or query in " ".join(
                (entry.source, entry.target, entry.file, entry.context)
            ).casefold()
            matches_status = self._status_filter == "all" or entry_status == self._status_filter
            matches_file = True
            if self._file_filter:
                kind, value = self._file_filter
                if kind == "file":
                    matches_file = entry.file == value
                elif kind == "folder":
                    matches_file = entry.file == value or entry.file.startswith(value.rstrip("/") + "/")
            self.table.setRowHidden(row, not (matches_query and matches_status and matches_file))

    def _table_edited(self, item):
        if not self.project or item.column() != 4:
            return
        row = item.row()
        entry = self.project.entries[row]
        entry.target = item.text()
        entry.status = "edited" if entry.target.strip() else "untranslated"
        self._refresh_table()
        self.table.setCurrentCell(row, 4)
        if self.project_file is not None:
            self.save_timer.start()

    def _save_project_quietly(self):
        if not self.project or self.project_file is None:
            return
        try:
            self.project.save(self.project_file)
            self.status.setText(f"Auto-saved · {self.project_file.name}")
        except Exception as exc:
            self.status.setText(f"Auto-save failed: {exc}")

    def save_project(self):
        if not self.project:
            return
        if self.project_file is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save project", str(PROJECT_DIR), "KotoBridge project (*.kotobridge.json)")
            if not path:
                return
            self.project_file = Path(path)
        self.project.save(self.project_file)
        self.status.setText(f"Saved · {self.project_file.name}")

    def edit_glossary(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open a game project first.")
            return
        current = "\n".join(f"{source} = {target}" for source, target in self.project.glossary.items())
        glossary_text, accepted = QInputDialog.getMultiLineText(
            self, "Project glossary",
            "One term per line, using Source = Preferred English. These preferred names are supplied with translation requests:",
            current,
        )
        if not accepted:
            return
        glossary: dict[str, str] = {}
        for line in glossary_text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "=" not in line:
                QMessageBox.warning(self, "Invalid glossary line", f"Use Source = Translation format:\n{line}")
                return
            source_term, target_term = line.split("=", 1)
            source_term, target_term = source_term.strip(), target_term.strip()
            if source_term and target_term:
                glossary[source_term] = target_term
        self.project.glossary = glossary
        style_notes, style_accepted = QInputDialog.getMultiLineText(
            self, "Translation style guide",
            "Optional instructions for the selected translator (character voice, name romanization, tone, punctuation):",
            self.project.style_notes,
        )
        if style_accepted:
            self.project.style_notes = style_notes.strip()
        self._save_project_quietly()
        self.glossary_button.setText(f"Glossary ({len(glossary)})")
        self.status.setText(f"Project translation rules saved · {len(glossary)} glossary terms")

    def save_api_key(self):
        key = self.api_key.text().strip()
        if not key:
            QMessageBox.information(self, "No key", "Paste your DeepL API key first. Unmarked keys are checked against DeepL's free Developer allowance before translation.")
            return
        try:
            import keyring
            keyring.set_password("KotoBridge", "deepl", key)
            self.status.setText("DeepL key saved in your system credential store")
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Secure storage unavailable",
                f"Could not save the key securely. You can still paste it for this session or set DEEPL_AUTH_KEY.\n\n{exc}",
            )

    def _make_translator(self):
        kind = self.provider.currentData()
        if kind == "deepl":
            key = self.api_key.text().strip() or os.environ.get("DEEPL_AUTH_KEY", "")
            if not key:
                try:
                    import keyring
                    key = keyring.get_password("KotoBridge", "deepl") or ""
                except Exception:
                    key = ""
            return DeepLTranslator(key)
        if kind == "argos":
            return ArgosTranslator()
        raise ValueError("Choose a supported translation provider.")

    def translate_missing(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open a supported game folder first.")
            return
        source = self.source_language.currentData()
        target = self.target_language.currentData()
        if source == target:
            QMessageBox.warning(self, "Language mismatch", "Source and target languages must be different.")
            return
        pending = [entry for entry in self.project.entries if not entry.target.strip()]
        if not pending:
            QMessageBox.information(self, "Nothing to translate", "Every extracted string already has a translation.")
            return
        try:
            translator = self._make_translator()
        except Exception as exc:
            QMessageBox.warning(self, "Provider setup", str(exc))
            return
        self.translate_button.setEnabled(False)
        self.status.setText(f"Translating {len(pending):,} strings…")
        self.progress.setValue(0)
        memory = TranslationMemory(APP_DIR / "translation-memory.sqlite3")
        service = TranslationService(
            translator, memory,
            glossary=self.project.glossary,
            style_notes=self.project.style_notes,
        )
        # Pass all rows so the translator can read neighboring dialogue as context;
        # already translated rows are skipped by the service.
        worker = TranslationWorker(service, self.project.entries, source, target)
        worker.signals.progress.connect(self._translation_progress)
        worker.signals.finished.connect(self._translation_finished)
        worker.signals.failed.connect(self._translation_failed)
        self._worker = worker
        self.thread_pool.start(worker)

    def _translation_progress(self, done: int, total: int):
        self.progress.setValue(round(done * 100 / max(total, 1)))
        self.status.setText(f"Translated {done:,} / {total:,}")

    def _translation_finished(self, result):
        self.translate_button.setEnabled(True)
        self._refresh_table()
        self.save_project()
        self._worker = None
        translated, cached = result
        self.status.setText(f"Finished · {translated:,} new translations · {cached:,} from local memory")
        self.progress.setValue(100)

    def _translation_failed(self, message: str):
        self.translate_button.setEnabled(True)
        self._refresh_table()
        self._save_project_quietly()
        self._worker = None
        self.status.setText("Translation stopped · partial work saved where possible")
        QMessageBox.warning(self, "Translation failed", message)

    def export_project(self):
        if not self.project:
            QMessageBox.information(self, "No project", "Open a supported game folder first.")
            return
        parent = QFileDialog.getExistingDirectory(self, "Choose where to create the translated copy")
        if not parent:
            return
        try:
            target = self.target_language.currentData()
            project_name = self.project.source_file.stem if self.project.source_file else self.project.game_folder.name
            folder_name = f"{project_name}_{target.lower()}_translated"
            output_path = Path(parent) / folder_name
            self.project.export(output_path, target)
            QMessageBox.information(self, "Export complete", f"A translated copy was created at:\n{output_path}\n\nThe original game folder was not modified.")
            self.status.setText(f"Export complete · {output_path.name} · Original untouched")
        except Exception as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def closeEvent(self, event):
        if self.project and self.project_file:
            self.save_timer.stop()
            self._save_project_quietly()
        super().closeEvent(event)


def launch():
    app = QApplication(sys.argv)
    app.setApplicationName("KotoBridge")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
