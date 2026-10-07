from __future__ import annotations

import runpy

from robot_motion_studio.app import bootstrap


def test_spawn_import_of_module_entrypoint_does_not_start_application(monkeypatch) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(bootstrap, "main", lambda: calls.append(True) or 0)

    runpy.run_module("robot_motion_studio.__main__", run_name="__mp_main__")

    assert calls == []
