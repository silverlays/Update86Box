from constants import *

from PySide6.QtCore import QSettings


class Settings:
    _command_line = EXECUTABLE_FILE

    def __init__(self):
        self.qs = QSettings()
        self._command_line = self.qs.value("command_line", self._command_line, type=str)

    @property
    def command_line(self):
        return self._command_line

    @command_line.setter
    def command_line(self, value: str):
        if value and os.path.exists(value):
            self._command_line = value
            self.qs.setValue("command_line", self._command_line)
        else:
            raise FileNotFoundError()
