# Python
import os
import sys

# PySide6
from PySide6.QtCore import Qt, Signal, QObject, QThread, QFile
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow

# Personal
import app_rc
from local import Local as l
from remote import Remote as r
from settings import Settings
from ui_tools import StatusText
from constants import *

from ui.mainwindow_ui import Ui_MainWindow
from progressbar import ProgressBarCustom


class LoadingWorker(QObject):
    changelog_started = Signal(int)  # int: Total
    changelog_progress = Signal(int, int)  # int: index, int: total
    changelog_finished = Signal(str)  # str: markdown_text

    markdown_text = ""
    index = 1
    total = 0

    def run(self):
        local_build = l.build if l.build else -1
        remote_build = r._jenkins_last_build if r._jenkins_last_build else -1
        self.total = remote_build - local_build

        if local_build == remote_build:
            self.changelog_finished.emit("You already have the last build.")
            return

        if local_build == -1:
            self.changelog_finished.emit(
                f"### Too long to be parsed here.  \n####  \n#### Complete changelog can be viewed here: [{JENKINS_BASE_URL}/changes]({JENKINS_BASE_URL}/changes)"
            )
            return

        self.changelog_started.emit(self.total)

        for current_build in range(remote_build, local_build, -1):
            build_data = r.getBuildChangelog(current_build)

            if build_data and type(build_data) == dict:
                self._AddChangesToMarkdown(current_build, build_data)
                self.index += 1
                self.changelog_progress.emit(self.index, self.total)
            else:
                self.changelog_finished.emit(build_data)
                return

        self.changelog_finished.emit(self.markdown_text)

    def _AddChangesToMarkdown(self, build: int, json_dict: dict):
        changes_set = json_dict["changeSets"]

        if changes_set:
            items = changes_set[0]["items"]
            if len(items) > 1:
                self.markdown_text += f"[#{build}]({JENKINS_BASE_URL}/{build}):  \n"
                for item in items:
                    self.markdown_text += f"-  **{item["msg"]}**  \n"
                self.markdown_text += "\n"
            elif len(items) == 1:
                self.markdown_text += (
                    f"[#{build}]({JENKINS_BASE_URL}/{build}): **{items[0]["msg"]}**\n\n"
                )
        else:
            self.markdown_text += (
                f"[#{build}]({JENKINS_BASE_URL}/{build}): **No changes.**\n\n"
            )


class Main(QMainWindow, Ui_MainWindow):
    download_finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings()

        # Do not try anything if <freeze.txt> is found in the program directory.
        # Usefull to keep a specific version of 86Box
        if os.path.exists(os.path.join(EXECUTABLE_PATH, "freeze.txt")):
            self.launchCommandLine()
            self.close()
            sys.exit(0)

        self.setupUi(self)
        self.statusbar.addPermanentWidget(StatusText.getWidget())

        l.load(self.settings.command_line)  # type: ignore
        r.load()

        # Loading thread
        self.loading_thread = QThread()
        self.loading_worker = LoadingWorker()
        self.loading_worker.moveToThread(self.loading_thread)

        self.loading_thread.started.connect(self.loading_worker.run)
        self.loading_worker.changelog_started.connect(self.on_changelog_started)
        self.loading_worker.changelog_progress.connect(self.on_changelog_progress)
        self.loading_worker.changelog_finished.connect(self.on_changelog_finished)
        self.loading_worker.changelog_finished.connect(self.checkUpdateNeeded)
        self.loading_worker.changelog_finished.connect(self.loading_thread.quit)
        self.loading_worker.changelog_finished.connect(self.loading_thread.deleteLater)

        self.loading_thread.start()

        if l.roms_mtime < r._github_last_commit:
            self.updateRomsCheckBox.setChecked(True)
            self.updateRomsCheckBox.setText(
                f"{self.updateRomsCheckBox.text()} (update available)"
            )

        # Window events
        self.download_finished.connect(self.on_download_finished)

        ## Widgets events
        self.updateNowPushButton.clicked.connect(self.updateNow)
        self.notNowPushButton.clicked.connect(self.launchCommandLine)
        self.notNowPushButton.clicked.connect(self.close)

        # Window properties
        self.setWindowTitle(
            f"{self.windowTitle()} v{VERSION_MAJOR}.{VERSION_MINOR}.{VERSION_PATCH}"
        )
        self.setWindowFlags(Qt.WindowType.WindowCloseButtonHint)

        # Widgets properties
        self.installedBuildLabel.setText(str(l.build))
        self.lastestBuildLabel.setText(str(r._jenkins_last_build))
        self.commandLineCheckBox.toggled.connect(self.commandLineLineEdit.setEnabled)
        self.commandLineCheckBox.toggled.connect(
            self.commandLineUpdateButton.setEnabled
        )
        self.commandLineLineEdit.setText(self.settings.command_line)  # type: ignore
        self.commandLineUpdateButton.clicked.connect(
            self.on_update_commandline_button_clicked
        )

    def checkUpdateNeeded(self):
        if not "__compiled__" in globals() and "debugpy" in sys.modules:  ### DEBUG
            return
        if l.build == r._jenkins_last_build and l.roms_mtime >= r._github_last_commit:
            self.launchCommandLine()
            self.close()

    def launchCommandLine(self):
        if os.path.exists(self.settings.command_line):  # type: ignore
            os.startfile(self.settings.command_line)  # type: ignore

    def on_download_finished(self):
        if len(r.download_workers) == 0:
            self.launchCommandLine()
            self.close()

    def on_changelog_started(self, total: int):
        self.changelogTextBrowser.setMarkdown(
            f"**Downloading changelog data... (1/{total})**"
        )

    def on_changelog_progress(self, index: int, total: int):
        self.changelogTextBrowser.setMarkdown(
            f"**Downloading changelog data... ({index}/{total})**"
        )

    def on_changelog_finished(self, changelog: str):
        self.changelogTextBrowser.setMarkdown(changelog)

    def on_update_commandline_button_clicked(self):
        try:
            self.settings.command_line = self.commandLineLineEdit.text()
            self.commandLineLineEdit.setProperty("error", False)
            self.commandLineCheckBox.toggle()
        except FileNotFoundError:
            self.commandLineLineEdit.setProperty("error", True)

        self.commandLineLineEdit.style().unpolish(self.commandLineLineEdit)
        self.commandLineLineEdit.style().polish(self.commandLineLineEdit)
        self.commandLineLineEdit.update()

    def updateNow(self):
        self.pbc_86Box = ProgressBarCustom(ZIP_86BOX_NAME)
        self.updateNowPushButton.setEnabled(False)
        self.statusbar.addWidget(self.pbc_86Box)
        r.download86Box(self.pbc_86Box, self.download_finished)

        if self.updateRomsCheckBox.isChecked():
            self.pbc_roms = ProgressBarCustom(ZIP_ROMS_NAME)
            self.statusbar.addWidget(self.pbc_roms)
            r.downloadRoms(self.pbc_roms, self.download_finished)


if __name__ == "__main__":
    app = QApplication()
    app.setOrganizationName("INFORLAC")
    app.setApplicationName("86BoxUpdater")
    app.setWindowIcon(QIcon(":/app.ico"))

    style_file = QFile(":/style.css")
    if style_file.open(QFile.OpenModeFlag.ReadOnly):
        stylesheet = style_file.readAll().toStdString()
        app.setStyleSheet(stylesheet)

    window = Main()
    window.show()
    sys.exit(app.exec())
