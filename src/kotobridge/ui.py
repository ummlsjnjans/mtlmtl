from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QProgressBar, QTableWidget, QInputDialog,
    QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView,
)

from kotobridge.memory import TranslationMemory
from kotobridge.project import Project
from kotobridge.engines.native_engine import AmbiguousEngineError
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
        layout = QVBoxLayout(root)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(16)

        header = QHBoxLayout()
        brand = QVBoxLayout()
        title = QLabel("KotoBridge")
        title.setObjectName("brandTitle")
        subtitle = QLabel("Japanese visual-novel translation and patch studio")
        subtitle.setObjectName("muted")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        header.addLayout(brand)
        header.addStretch()
        self.open_button = QPushButton("Open game folder")
        self.open_button.clicked.connect(self.choose_folder)
        self.import_file_button = QPushButton("Import CSV / JSON")
        self.import_file_button.setObjectName("secondaryButton")
        self.import_file_button.clicked.connect(self.import_strings_file)
        self.open_project_button = QPushButton("Open project")
        self.open_project_button.setObjectName("secondaryButton")
        self.open_project_button.clicked.connect(self.open_project)
        self.import_patch_button = QPushButton("Import translations (.kbpatch)")
        self.import_patch_button.setObjectName("secondaryButton")
        self.import_patch_button.clicked.connect(self.import_patch)
        self.glossary_button = QPushButton("Glossary")
        self.glossary_button.setObjectName("secondaryButton")
        self.glossary_button.clicked.connect(self.edit_glossary)
        header.addWidget(self.open_project_button)
        header.addWidget(self.import_file_button)
        header.addWidget(self.import_patch_button)
        header.addWidget(self.glossary_button)
        header.addWidget(self.open_button)
        layout.addLayout(header)

        card = QFrame()
        card.setObjectName("panel")
        controls = QHBoxLayout(card)
        controls.setContentsMargins(18, 14, 18, 14)
        self.engine_label = QLabel("No project loaded")
        self.engine_label.setObjectName("engineLabel")
        controls.addWidget(self.engine_label, 2)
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
        self.provider.addItem("Ollama (local model)", "ollama")
        self.provider.addItem("Argos Translate (offline)", "argos")
        self.provider.addItem("DeepL API (free allowance verified)", "deepl")
        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("DeepL API key · :fx Free or 1M-character Developer plan")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        try:
            import keyring
            self.api_key.setText(keyring.get_password("KotoBridge", "deepl") or os.environ.get("DEEPL_AUTH_KEY", ""))
        except Exception:
            self.api_key.setText(os.environ.get("DEEPL_AUTH_KEY", ""))
        self.save_key_button = QPushButton("Save key")
        self.save_key_button.setObjectName("secondaryButton")
        self.save_key_button.clicked.connect(self.save_api_key)
        self.translate_button = QPushButton("Translate missing")
        self.translate_button.clicked.connect(self.translate_missing)
        controls.addWidget(self.source_language)
        controls.addWidget(self.target_language)
        controls.addWidget(self.provider)
        controls.addWidget(self.api_key, 2)
        controls.addWidget(self.save_key_button)
        controls.addWidget(self.translate_button)
        layout.addWidget(card)

        bar = QHBoxLayout()
        self.count_label = QLabel("Open a supported game folder to begin.")
        self.count_label.setObjectName("muted")
        bar.addWidget(self.count_label)
        bar.addStretch()
        self.export_button = QPushButton("Export translated copy")
        self.export_button.setObjectName("secondaryButton")
        self.export_button.clicked.connect(self.export_project)
        self.game_patch_button = QPushButton("Build installable .zip patch")
        self.game_patch_button.setObjectName("secondaryButton")
        self.game_patch_button.clicked.connect(self.export_game_patch)
        self.save_button = QPushButton("Save project")
        self.save_button.setObjectName("secondaryButton")
        self.save_button.clicked.connect(self.save_project)
        self.export_patch_button = QPushButton("Share translations (.kbpatch)")
        self.export_patch_button.setObjectName("secondaryButton")
        self.export_patch_button.clicked.connect(self.export_patch)
        bar.addWidget(self.save_button)
        bar.addWidget(self.export_patch_button)
        bar.addWidget(self.game_patch_button)
        bar.addWidget(self.export_button)
        layout.addLayout(bar)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["SOURCE TEXT", "TRANSLATION", "FILE / CONTEXT"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.itemChanged.connect(self._table_edited)
        filter_bar = QHBoxLayout()
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Search source text, translation, file, or context…")
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.untranslated_only = QCheckBox("Untranslated only")
        self.untranslated_only.toggled.connect(self._apply_filter)
        filter_bar.addWidget(self.filter_edit, 1)
        filter_bar.addWidget(self.untranslated_only)
        layout.addLayout(filter_bar)
        layout.addWidget(self.table, 1)

        footer = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.status = QLabel("Ready · Original game files are never edited")
        self.status.setObjectName("muted")
        footer.addWidget(self.progress, 1)
        footer.addWidget(self.status, 2)
        layout.addLayout(footer)

    def _style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #10141d; color: #e9edf5; font-family: 'Segoe UI'; font-size: 10pt; }
            #brandTitle { font-size: 25pt; font-weight: 700; color: #f4f6fb; }
            #muted { color: #9ba8bb; }
            #panel { background: #171e2a; border: 1px solid #2a3547; border-radius: 14px; }
            #engineLabel { font-size: 11pt; font-weight: 600; color: #a5c8ff; }
            QPushButton { background: #8bb8ff; color: #101827; font-weight: 700; border: 0; border-radius: 9px; padding: 10px 15px; }
            QPushButton:hover { background: #a9ccff; }
            QPushButton:disabled { background: #3a4558; color: #8792a5; }
            #secondaryButton { background: #273449; color: #e8eef8; border: 1px solid #3a4b64; }
            #secondaryButton:hover { background: #32425a; }
            QComboBox, QLineEdit { background: #111925; border: 1px solid #35445b; border-radius: 8px; padding: 9px; color: #e9edf5; min-width: 95px; }
            QComboBox QAbstractItemView { background: #182231; selection-background-color: #344f76; }
            QTableWidget { background: #141b26; alternate-background-color: #182230; border: 1px solid #2a3547; border-radius: 10px; gridline-color: #263244; selection-background-color: #314b70; }
            QHeaderView::section { background: #202b3b; color: #9eb0c8; border: 0; padding: 11px; font-size: 9pt; font-weight: 700; }
            QTableWidget QTableCornerButton::section { background: #202b3b; border: 0; }
            QProgressBar { background: #202a39; border: 0; border-radius: 4px; min-height: 8px; max-height: 8px; }
            QProgressBar::chunk { background: #83b4ff; border-radius: 4px; }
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
            QMessageBox.warning(self, "Could not open game", str(exc))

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
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.project.entries))
        for row, entry in enumerate(self.project.entries):
            source = QTableWidgetItem(entry.source)
            source.setFlags(source.flags() & ~Qt.ItemFlag.ItemIsEditable)
            target = QTableWidgetItem(entry.target)
            context = QTableWidgetItem(f"{entry.file}  ·  {entry.context}")
            context.setFlags(context.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, source)
            self.table.setItem(row, 1, target)
            self.table.setItem(row, 2, context)
        self.table.blockSignals(False)
        translated = sum(bool(entry.target.strip()) for entry in self.project.entries)
        self.engine_label.setText(self.project.engine_name)
        self.count_label.setText(f"{len(self.project.entries):,} strings  ·  {translated:,} translated  ·  {len(self.project.entries)-translated:,} remaining")
        self._apply_filter()

    def _apply_filter(self, *_args):
        if not self.project:
            return
        query = self.filter_edit.text().strip().casefold()
        only_untranslated = self.untranslated_only.isChecked()
        for row, entry in enumerate(self.project.entries):
            matches_query = not query or query in " ".join((entry.source, entry.target, entry.file, entry.context)).casefold()
            matches_status = not only_untranslated or not entry.target.strip()
            self.table.setRowHidden(row, not (matches_query and matches_status))

    def _table_edited(self, item):
        if not self.project or item.column() != 1:
            return
        entry = self.project.entries[item.row()]
        entry.target = item.text()
        entry.status = "translated" if entry.target.strip() else "untranslated"
        translated = sum(bool(entry.target.strip()) for entry in self.project.entries)
        self.count_label.setText(f"{len(self.project.entries):,} strings  ·  {translated:,} translated  ·  {len(self.project.entries)-translated:,} remaining")
        self._apply_filter()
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
