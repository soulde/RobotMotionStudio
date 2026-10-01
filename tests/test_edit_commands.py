from __future__ import annotations

from robot_motion_studio.core.edit_commands import EditCommandStack


def test_undo_and_redo_restore_immutable_states() -> None:
    history: EditCommandStack[int] = EditCommandStack()

    history.execute(10, 6)

    assert history.can_undo
    assert not history.can_redo
    assert history.undo() == 10
    assert history.can_redo
    assert history.redo() == 6


def test_new_edit_after_undo_discards_redo_state() -> None:
    history: EditCommandStack[str] = EditCommandStack()
    history.execute("original", "trimmed")
    assert history.undo() == "original"

    history.execute("original", "split")

    assert not history.can_redo
    assert history.undo() == "original"


def test_undo_and_redo_return_none_when_their_stacks_are_empty() -> None:
    history: EditCommandStack[int] = EditCommandStack()

    assert history.undo() is None
    assert history.redo() is None
