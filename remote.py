import json
import os
import requests
from contextlib import suppress
from datetime import datetime
from zipfile import ZipFile

from PySide6.QtCore import Signal, QFile, QObject, SignalInstance
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply

from constants import *
from ui_tools import StatusText
from progressbar import ProgressBarCustom


### DOWNLOAD THREAD START ###
class DownloadWorker(QObject):
    aborted = Signal(str)
    initiated = Signal(str)
    extracting = Signal(str)
    download_updated = Signal(int, int)
    task_completed = Signal()

    def __init__(self, source: str, target: str):
        super().__init__()
        self._source_url = source
        self._target_file = QFile(target)
        self._nam = QNetworkAccessManager()

    def run(self) -> None:
        assert self._source_url, "No source url specified."
        assert self._target_file, "No target file specified."
        self.initiated.emit("Loading...")
        request = QNetworkRequest(self._source_url)
        self.reply = self._nam.get(request)
        self.reply.downloadProgress.connect(self.on_download_progress)
        self.reply.errorOccurred.connect(self.on_error_occured)
        self.reply.finished.connect(self.on_finished)

    def on_error_occured(self, error: QNetworkReply.NetworkError):
        self.aborted.emit(str(error.value))

    def on_finished(self):
        self.extracting.emit("Extracting...")
        self._target_file.open(QFile.OpenModeFlag.WriteOnly)
        self._target_file.write(self.reply.readAll())
        self._target_file.close()
        try:
            if ZIP_86BOX_NAME in self._target_file.fileName():
                with ZipFile(self._target_file.fileName()) as zf:
                    zf.extractall()
                os.remove(self._target_file.fileName())
            elif ZIP_ROMS_NAME in self._target_file.fileName():
                with ZipFile(self._target_file.fileName()) as zf:
                    for zip_info in zf.filelist:
                        if zip_info.filename != "roms-master/":
                            zip_info.filename = zip_info.filename.replace(
                                "roms-master/", "roms/"
                            )
                            zf.extract(zip_info)
                os.remove(self._target_file.fileName())
        except Exception as e:
            print(e)
            self.aborted.emit(e.args[0])
        finally:
            self.deleteLater()

    def on_download_progress(self, bytes_received: int, bytes_total: int):
        if bytes_total == -1:
            # Download finish
            bytes_total = bytes_received
        self.download_updated.emit(bytes_received, bytes_total)


class Remote:
    _jenkins_last_build = -1
    _github_last_commit = datetime(2000, 1, 1, 0, 0, 0, 0)
    download_workers: list[QObject] = []

    @classmethod
    def load(cls):
        # Jenkins last successful build
        with suppress(Exception):
            response = requests.get(f"{JENKINS_BASE_URL}/api/json")
            if response.status_code == 200:
                json_data = json.loads(response.content)
                cls._jenkins_last_build = int(
                    json_data["lastSuccessfulBuild"]["number"]
                )

        # Github roms last commit date
        with suppress(Exception):
            response = requests.get(ROMS_COMMITS_URL)
            if response.status_code == 200:
                json_data = json.loads(response.content)
                date_str = json_data[0]["commit"]["verification"]["verified_at"]
                cls._github_last_commit = datetime.strptime(
                    date_str, "%Y-%m-%dT%H:%M:%SZ"
                )

    @classmethod
    def download86Box(
        cls, pb: ProgressBarCustom | None, callback: SignalInstance | None
    ):
        """Download the last artifact of 86Box from Jenkins.

        Args:
            ndr (bool): Specify if we must download the New Dynarec instead of the Old Dynare
            pb (ProgressBarCustom, optional): The progress bar used for progression.
            callback (Signal, optional): The signal who will be send at the end of the work.
        """
        if cls._jenkins_last_build == -1:
            StatusText.setText("No remote build found.")

        worker = DownloadWorker(cls._buildArtifactURL(), ZIP_86BOX_FILE)
        if pb:
            worker.aborted.connect(pb.showErrorText)
            worker.initiated.connect(pb.showInformationText)
            worker.download_updated.connect(pb.setValueAndMax)
            worker.extracting.connect(pb.showInformationText)
            worker.destroyed.connect(pb.showDoneText)
        worker.destroyed.connect(lambda: cls.download_workers.remove(worker))
        if callback:
            worker.destroyed.connect(callback.emit)
        cls.download_workers.append(worker)
        pb.show()  # type: ignore
        worker.run()

    @classmethod
    def downloadRoms(
        cls, pb: ProgressBarCustom | None, callback: SignalInstance | None
    ):
        """Download the last Roms repository.

        Args:
            pb (ProgressBarCustom, optional): The progress bar used for progression.
            callback (Signal, optional): The signal who will be send at the end of the work.
        """
        worker = DownloadWorker(ROMS_URL, ZIP_ROMS_FILE)
        if pb:
            worker.aborted.connect(pb.showErrorText)
            worker.initiated.connect(pb.showInformationText)
            worker.download_updated.connect(pb.setValueAndMax)
            worker.extracting.connect(pb.showInformationText)
            worker.destroyed.connect(pb.showDoneText)
        worker.destroyed.connect(lambda: cls.download_workers.remove(worker))
        if callback:
            worker.destroyed.connect(callback.emit)
        cls.download_workers.append(worker)
        pb.show()  # type: ignore
        worker.run()

    @classmethod
    def getBuildChangelog(cls, build: int) -> dict | str | None:
        """Get the changelog for a specific build.

        Args:
            build (int): The build number.

        Returns:
            str: Return the formatted changelog.
        """
        try:
            response = requests.get(f"{JENKINS_BASE_URL}/{build}/api/json")
            if response.status_code == 200:
                return json.loads(response.content) or {}
        except Exception:
            return "Error during the changelog request."

    @classmethod
    def _buildArtifactURL(cls):
        return f"{JENKINS_BASE_URL}/{cls._jenkins_last_build}/artifact/Windows - x64 (64-bit)/86Box-Windows-64-b{cls._jenkins_last_build}.zip"
