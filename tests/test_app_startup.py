from __future__ import annotations

import os
import subprocess
import sys


def test_application_engine_loads_main_window() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = (
        "from PySide6.QtWidgets import QApplication; "
        "from robot_motion_studio.app.controller import AppController; "
        "from robot_motion_studio.app.bootstrap import create_engine; "
        "app = QApplication([]); controller = AppController(); engine = create_engine(controller); "
        "app.processEvents(); "
        "print(engine.rootObjects()[0].property('title')); "
        "import sys; "
        "print(any(name == 'soma_retargeter' or name.startswith(('newton', 'warp')) "
        "for name in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "Robot Motion Studio" in result.stdout
    assert "False" in result.stdout
    assert result.stderr.strip() == "", result.stderr
