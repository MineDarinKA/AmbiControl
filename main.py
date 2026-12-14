import sys
from pathlib import Path

import keyring
from PySide6.QtGui import QIcon
from PySide6.QtCore import QLockFile
from settings import SETTINGS_PATH
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMessageBox

from ui import MainWindow, STYLE

SERVICE_NAME = "AmbiControl"
TOKEN_KEY = "yandex_oauth_token"


def main():
    minimized = "--minimized" in sys.argv
    app = QApplication([arg for arg in sys.argv if arg != "--minimized"])
    app.setApplicationName("AmbiControl")
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(SETTINGS_PATH.parent / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if not minimized:
            QMessageBox.information(None, "AmbiControl", "Приложение уже запущено. Проверь системный трей.")
        return 0
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    icon = Path(__file__).resolve().parent / "assets" / "AmbiControl.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    try:
        token = keyring.get_password(SERVICE_NAME, TOKEN_KEY)
    except Exception as exc:
        QMessageBox.warning(None, "Хранилище токена", str(exc))
        token = None
    if not token:
        token, ok = QInputDialog.getText(None, "Подключение Яндекса", "OAuth-токен:", QLineEdit.EchoMode.Password)
        if not ok or not token.strip():
            return 0
    window = MainWindow(token.strip())
    app.setQuitOnLastWindowClosed(False)
    if not minimized or window.tray is None:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
