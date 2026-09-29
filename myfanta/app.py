"""Application entry point."""

import sys

from PyQt6.QtWidgets import QApplication, QMessageBox

from .ui.main_window import MyFantaWindow


def main() -> int:
    application = QApplication(sys.argv)
    try:
        window = MyFantaWindow()
    except (OSError, ValueError) as error:
        QMessageBox.critical(
            None,
            "Configurazione non valida",
            f"Impossibile avviare MyFanta:\n{error}",
        )
        return 1
    window.show()
    return application.exec()
