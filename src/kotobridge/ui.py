from __future__ import annotations

import os
import sys
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QProgressBar, QTableWidget, QInputDialog,
    QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView,
    QSplitter, QTreeWidget, QTreeWidgetItem, QButtonGroup, QMenu,
)

from kotobridge.memory import TranslationMemory
from kotobridge.project import Project
from kotobridge.engines.native_engine import AmbiguousEngineError
from kotobridge.engines.malie_probe import inspect_malie_game_folder
from kotobridge.patch_installer import apply_game_patch_zip as apply_installable_patch
from kotobridge.providers import ArgosTranslator, DeepLTranslator, OllamaTranslator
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
        patch_menu = self.menuBar().addMenu("&Patch")
        apply_patch_action = QAction("Apply installable ZIP patch…", self)
        apply_patch_action.triggered.connect(self.apply_game_patch_zip)
        patch_menu.addAction(apply_patch_action)

        root = QWidget()
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(14, 10, 14, 10)
        page.setSpacing(9)

        # Compact application header, inspired by RuneTranslate's editor layout.
        header = QFrame()
        header.setObjectName("topbar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 8, 10, 8)
        header_layout.setSpacing(8)

        logo = QLabel("K")
        logo.setObjectName("appMark")
        logo.setFixedSize(34, 34)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(logo)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        title = QLabel("KotoBridge")
        title.setObjectName("brandTitle")
        subtitle = QLabel("Visual novel translation studio")
        subtitle.setObjectName("muted")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        header_layout.addLayout(brand)
        header_layout.addStretch()

        self.open_project_button = QPushButton("Projects")
        self.open_project_button.setObjectName("toolButton")
        self.open_project_button.clicked.connect(self.open_project)
        self.import_file_button = QPushButton("Import file")
        self.import_file_button.setObjectName("toolButton")
        self.import_file_button.clicked.connect(self.import_strings_file)
        self.glossary_button = QPushButton("Glossary")
        self.glossary_button.setObjectName("toolButton")
        self.glossary_button.clicked.connect(self.edit_glossary)
        self.open_button = QPushButton("＋  Open game folder")
        self.open_button.setObjectName("primaryButton")
        self.open_button.clicked.connect(self.choose_folder)
        header_layout.addWidget(self.open_project_button)
        header_layout.addWidget(self.import_file_button)
        header_layout.addWidget(self.glossary_button)
        header_layout.addWidget(self.open_button)
        page.addWidget(header)

        project_header = QHBoxLayout()
        project_header.setContentsMargins(4, 4, 4, 0)
        project_titles = QVBoxLayout()
        project_titles.setSpacing(2)
        self.project_heading = QLabel("No project open")
        self.project_heading.setObjectName("projectHeading")
        self.project_subtitle = QLabel("Choose a game folder to detect its engine and extract dialogue.")
        self.project_subtitle.setObjectName("muted")
        project_titles.addWidget(self.project_heading)
        project_titles.addWidget(self.project_subtitle)
        project_header.addLayout(project_titles)
        project_header.addStretch()
        self.engine_label = QLabel("No engine detected")
        self.engine_label.setObjectName("engineBadge")
        project_header.addWidget(self.engine_label)
        page.addLayout(project_header)

        # Language and provider controls stay together, while translation/export
        # actions are visually separated like the reference editor toolbar.
        controls_card = QFrame()
        controls_card.setObjectName("toolbarPanel")
        controls = QHBoxLayout(controls_card)
        controls.setContentsMargins(10, 8, 10, 8)
        controls.setSpacing(7)

        self.source_language = QComboBox()
        self.source_language.addItem("Japanese", "JA")
        self.source_language.addItem("Chinese (Simplified)", "ZH")
        self.source_language.addItem("Korean", "KO")
        self.source_language.addItem("English", "EN")
        self.source_language.addItem("Auto detect", "auto")

        self.target_language = QComboBox()
        self.target_language.addItem("English", "EN-US")
        self.target_language.addItem("Japanese", "JA")
        self.target_language.addItem("Chinese (Simplified)", "ZH")
        self.target_language.addItem("Korean", "KO")
        self.target_language.addItem("Spanish", "ES")
        self.target_language.addItem("French", "FR")
        self.target_language.addItem("German", "DE")

        self.provider = QComboBox()
        self.provider.addItem("Ollama · local", "ollama")
        self.provider.addItem("Argos · offline", "argos")
        self.provider.addItem("DeepL API", "deepl")

        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("DeepL API key (optional)")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setMinimumWidth(150)
        self.api_key.setMaximumWidth(245)
        try:
            import keyring
            self.api_key.setText(keyring.get_password("KotoBridge", "deepl") or os.environ.get("DEEPL_AUTH_KEY", ""))
        except Exception:
            self.api_key.setText(os.environ.get("DEEPL_AUTH_KEY", ""))

        self.save_key_button = QPushButton("Save key")
        self.save_key_button.setObjectName("toolButton")
        self.save_key_button.clicked.connect(self.save_api_key)
        controls.addWidget(QLabel("From"))
        controls.addWidget(self.source_language)
        controls.addWidget(QLabel("To"))
        controls.addWidget(self.target_language)
        controls.addWidget(self.provider, 1)
        controls.addWidget(self.api_key, 2)
        controls.addWidget(self.save_key_button)

        self.translate_button = QPushButton("▶  Translate missing")
        self.translate_button.setObjectName("primaryButton")
        self.translate_button.clicked.connect(self.translate_missing)
        controls.addWidget(self.translate_button)

        self.export_button = QPushButton("Export")
        self.export_button.setObjectName("toolButton")
        self.export_button.clicked.connect(self.export_project)
        controls.addWidget(self.export_button)

        self.more_button = QPushButton("More  ▾")
        self.more_button.setObjectName("toolButton")
        self.more_menu = QMenu(self)
        menu_items = (
            ("Save project", self.save_project),
            ("Import translations (.kbpatch)", self.import_patch),
            ("Share translations (.kbpatch)", self.export_patch),
            ("Build installable ZIP patch", self.export_game_patch),
            ("Apply installable ZIP patch…", self.apply_game_patch_zip),
        )
        for label, callback in menu_items:
            action = QAction(label, self)
            action.triggered.connect(callback)
            self.more_menu.addAction(action)
        self.more_menu.addSeparator()
        glossary_action = QAction("Edit glossary and style guide…", self)
        glossary_action.triggered.connect(self.edit_glossary)
        self.more_menu.addAction(glossary_action)
        self.more_button.setMenu(self.more_menu)
        controls.addWidget(self.more_button)
        page.addWidget(controls_card)

        # Thin run progress strip and status text.
        progress_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.status = QLabel("Ready · Original game files are never edited")
        self.status.setObjectName("muted")
        progress_row.addWidget(self.progress, 1)
        progress_row.addWidget(self.status, 2)
        page.addLayout(progress_row)

        editor = QSplitter(Qt.Orientation.Horizontal)
        editor.setObjectName("editorSplitter")
        editor.setChildrenCollapsible(False)

        # Left-hand file navigator.
        file_panel = QFrame()
        file_panel.setObjectName("filePanel")
        file_layout = QVBoxLayout(file_panel)
        file_layout.setContentsMargins(0, 0, 0, 0)
        file_layout.setSpacing(5)
        files_heading = QLabel("FILES")
        files_heading.setObjectName("sectionHeading")
        file_layout.addWidget(files_heading)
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

        # Right-hand translation editor.
        text_panel = QFrame()
        text_panel.setObjectName("textPanel")
        text_layout = QVBoxLayout(text_panel)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(7)

        editor_title = QHBoxLayout()
        self.editor_tab = QLabel("Text")
        self.editor_tab.setObjectName("activeTab")
        editor_title.addWidget(self.editor_tab)
        editor_title.addStretch()
        self.count_label = QLabel("Open a game folder to begin.")
        self.count_label.setObjectName("muted")
        editor_title.addWidget(self.count_label)
        text_layout.addLayout(editor_title)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(5)
        self.status_filter_group = QButtonGroup(self)
        self.status_filter_group.setExclusive(True)
        self.status_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("all", "All"),
            ("pending", "Pending"),
            ("translated", "Translated"),
            ("edited", "Edited"),
            ("failed", "Failed"),
        ):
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
        self.filter_edit.setPlaceholderText("Search source, translation, file or context…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setMinimumWidth(220)
        self.filter_edit.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.filter_edit, 1)
        text_layout.addLayout(filter_row)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("translationTable")
        self.table.setHorizontalHeaderLabels(["#", "STATUS", "SPEAKER", "SOURCE", "TRANSLATION"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 48)
        self.table.setColumnWidth(1, 102)
        self.table.setColumnWidth(2, 128)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(56)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.itemChanged.connect(self._table_edited)
        text_layout.addWidget(self.table, 1)

        editor.addWidget(text_panel)
        editor.setSizes([225, 995])
        page.addWidget(editor, 1)

        # Keep legacy export controls available to the existing handlers.
        self.save_button = QPushButton("Save project")
        self.export_patch_button = QPushButton("Share translations")
        self.game_patch_button = QPushButton("Build game patch")
        self.untranslated_only = QCheckBox()
        self.untranslated_only.setChecked(False)

    def _style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #f6f7f9; color: #252a32; font-family: "Segoe UI", "Arial"; font-size: 9pt; }
            QMenuBar { background: #ffffff; color: #3c424b; border-bottom: 1px solid #e4e7eb; }
            QMenuBar::item { padding: 6px 10px; background: transparent; }
            QMenuBar::item:selected { background: #eef1f5; }
            QMenu { background: #ffffff; color: #252a32; border: 1px solid #dfe3e8; padding: 5px; }
            QMenu::item { padding: 7px 22px 7px 12px; border-radius: 4px; }
            QMenu::item:selected { background: #edf2fa; }
            #topbar, #toolbarPanel, #filePanel, #textPanel { background: #ffffff; border: 1px solid #e1e5ea; border-radius: 7px; }
            #appMark { background: #e8efff; color: #2857bd; border: 1px solid #d5e2ff; border-radius: 8px; font-size: 17pt; font-weight: 800; }
            #brandTitle { color: #202630; font-size: 12pt; font-weight: 750; }
            #projectHeading { color: #202630; font-size: 15pt; font-weight: 700; }
            #muted { color: #7c8592; }
            #engineBadge { color: #365d9d; background: #edf3ff; border: 1px solid #dce7fa; border-radius: 12px; padding: 5px 10px; font-weight: 650; }
            #sectionHeading { color: #737d8a; font-size: 8pt; font-weight: 750; padding: 8px 10px 2px 10px; letter-spacing: 1px; }
            QPushButton { background: #ffffff; color: #343b46; border: 1px solid #dce1e7; border-radius: 5px; padding: 7px 10px; font-weight: 600; }
            QPushButton:hover { background: #f2f5f9; border-color: #cbd3dd; }
            QPushButton:pressed { background: #e9eef5; }
            QPushButton:disabled { color: #a8afb8; background: #f4f5f7; }
            #primaryButton { background: #252a32; color: #ffffff; border: 1px solid #252a32; padding: 8px 13px; }
            #primaryButton:hover { background: #3b424d; border-color: #3b424d; }
            #filterButton { border-color: transparent; background: transparent; color: #737d8a; padding: 5px 8px; font-weight: 550; }
            #filterButton:hover { background: #f0f3f7; }
            #filterButton:checked { color: #2c5db7; background: #edf3ff; border-color: #dce7fa; }
            QComboBox, QLineEdit { background: #ffffff; color: #2c323b; border: 1px solid #dce1e7; border-radius: 5px; padding: 7px 8px; min-height: 18px; }
            QComboBox:hover, QLineEdit:focus { border-color: #9eb5dc; }
            QComboBox QAbstractItemView { background: #ffffff; color: #252a32; selection-background-color: #e8effb; selection-color: #253c66; }
            #fileTree { background: #ffffff; color: #39414c; border: 0; outline: 0; padding: 3px 5px 8px 5px; }
            #fileTree::item { padding: 5px 4px; border-radius: 4px; }
            #fileTree::item:selected { color: #2857bd; background: #edf3ff; }
            #translationTable { background: #ffffff; alternate-background-color: #fafbfc; color: #2d333c; border: 1px solid #e5e8ec; gridline-color: #eff1f4; selection-background-color: #edf3ff; selection-color: #253c66; outline: 0; }
            #translationTable::item { padding: 9px 8px; border-bottom: 1px solid #f0f2f5; }
            #translationTable::item:selected { background: #edf3ff; color: #253c66; }
            QHeaderView::section { background: #fbfcfd; color: #87909c; border: 0; border-bottom: 1px solid #e8ebef; padding: 9px 8px; font-size: 8pt; font-weight: 750; }
            QProgressBar { background: #e8ebef; border: 0; border-radius: 2px; min-height: 5px; max-height: 5px; }
            QProgressBar::chunk { background: #5279c8; border-radius: 2px; }
        """)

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
            "KotoBridge recognized Malie System from the game's executable, but it could not locate a script resource it can currently read.",
            "",
            f"Game folder: {folder}",
            f"Data folder: {'found' if inspection.has_data_directory else 'not found'}",
            f"Loose EXEC-name candidates: {len(exec_names)}",
            f"LIB/LIBU/LIBP/.dat archive candidates: {len(archive_names)}",
        ]
        if exec_names:
            lines.extend(["", "Loose EXEC candidates:"] + [f"  • {name}" for name in exec_names[:12]])
        if archive_names:
            lines.extend(["", "Archive candidates:"] + [f"  • {name}" for name in archive_names[:18]])
        if candidate_lines:
            lines.extend(["", "Other possible resource containers (not assumed to be archives):"] + candidate_lines)
        if inspection.notes:
            lines.extend(["", "Inspection notes:"] + [f"  • {note}" for note in inspection.notes[:8]])
        lines.extend([
            "",
            "What this means:",
            "• Engine detection succeeded; script extraction did not.",
            "• KotoBridge can currently read loose Malie EXEC files and EXEC entries in unencrypted LIB/LIBU archives.",
            "• A generic .dat or .bin file may use a game-specific or encrypted layout. KotoBridge will not guess its format or rewrite it.",
            "",
            "Next step: check that this is the complete installed game folder. The listed resource names and headers give us the evidence needed to identify the edition's container format.",
            "",
            f"Original diagnostic: {error}",
        ])
        QMessageBox.warning(self, "Malie resources not recognized", "\n".join(lines))

    def import_strings_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import strings", "", "Translation files (*.csv *.json)")
        if not path:
            return
        try:
            self.project = Project.scan_file(Path(path))
            safe_name = self.project.source_file.stem.replace(" ", "_")
            self.project_file = PROJECT_DIR / f"{safe_name}.kotobridge.json"
            self._refresh_table()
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
            "One term per line, using Source = Preferred English. These exact names are supplied to local AI translation:",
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
            "Optional instructions for local AI translation (character voice, name romanization, tone, punctuation):",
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
        if kind == "ollama":
            return OllamaTranslator(model=os.environ.get("KOTOBRIDGE_OLLAMA_MODEL", "qwen2.5:7b"))
        return ArgosTranslator()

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
