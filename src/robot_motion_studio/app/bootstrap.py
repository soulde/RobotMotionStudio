"""Qt Quick application startup."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from robot_motion_studio.app.controller import AppController


def create_engine(controller: AppController | None = None) -> QQmlApplicationEngine:
    """Load the packaged main QML window into a Qt Quick engine."""
    engine = QQmlApplicationEngine()
    app_controller = controller if controller is not None else AppController()
    if app_controller.parent() is None:
        app_controller.setParent(engine)
    engine._app_controller = app_controller
    engine.rootContext().setContextProperty("appController", app_controller)
    qml_path = Path(__file__).parents[1] / "qml" / "Main.qml"
    engine.load(QUrl.fromLocalFile(str(qml_path)))
    if not engine.rootObjects():
        raise RuntimeError(f"Failed to load main QML window: {qml_path}")
    return engine


def main(argv: Sequence[str] | None = None) -> int:
    """Launch the native desktop application."""
    app = QApplication(list(argv) if argv is not None else sys.argv)
    controller = AppController()
    app.aboutToQuit.connect(controller.shutdown)
    engine = create_engine(controller)
    if not engine.rootObjects():
        return 1
    return app.exec()
