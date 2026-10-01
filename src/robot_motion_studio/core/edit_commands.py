"""Session-local undo and redo history for immutable editor states."""

from __future__ import annotations

from typing import Generic, TypeVar

State = TypeVar("State")


class EditCommandStack(Generic[State]):
    """Store before/after snapshots for one editing session."""

    def __init__(self) -> None:
        self._undo: list[tuple[State, State]] = []
        self._redo: list[tuple[State, State]] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def execute(self, before: State, after: State) -> None:
        """Record a successful state transition and discard any redo branch."""
        if before == after:
            return
        self._undo.append((before, after))
        self._redo.clear()

    def undo(self) -> State | None:
        if not self._undo:
            return None
        before, after = self._undo.pop()
        self._redo.append((before, after))
        return before

    def redo(self) -> State | None:
        if not self._redo:
            return None
        before, after = self._redo.pop()
        self._undo.append((before, after))
        return after

    def clear(self) -> None:
        """Forget history when switching projects or closing the session."""
        self._undo.clear()
        self._redo.clear()


__all__ = ["EditCommandStack"]
