"""Spawned process host for the optional SOMA/Newton runtime."""

from __future__ import annotations

import multiprocessing
import queue
from collections.abc import Callable
from typing import TypeAlias

from robot_motion_studio.core.retarget import (
    RetargetCatalog,
    RetargetFailure,
    RetargetRequest,
    RetargetResult,
)

WorkerMessage: TypeAlias = RetargetResult | RetargetFailure | RetargetCatalog
AdapterFactory: TypeAlias = Callable[[], object]


def _default_adapter_factory() -> object:
    """Import the optional backend only after the spawned child receives work."""
    from robot_motion_studio.retarget.soma_adapter import SomaRetargetAdapter

    return SomaRetargetAdapter.from_installed_fork()


def _worker_main(
    commands: multiprocessing.queues.Queue,
    results: multiprocessing.queues.Queue,
    adapter_factory: AdapterFactory,
) -> None:
    adapter: object | None = None
    while True:
        message = commands.get()
        if message == ("stop",):
            return
        command, request = message
        if command == "catalog":
            try:
                if adapter is None:
                    adapter = adapter_factory()
                configure_packages = getattr(adapter, "configure_robot_packages", None)
                if callable(configure_packages):
                    configure_packages(tuple(request or ()))
                catalog = adapter.list_targets()
                if not isinstance(catalog, RetargetCatalog):
                    raise TypeError("adapter returned an invalid target catalog")
            except Exception as error:  # noqa: BLE001 - report catalog errors via typed IPC.
                detail = str(error).splitlines()[0][:500].strip()
                catalog = RetargetCatalog((), detail or "Robot target catalog is unavailable.")
            results.put(catalog)
            continue
        if command != "run" or not isinstance(request, RetargetRequest):
            continue
        try:
            if adapter is None:
                adapter = adapter_factory()
            result = adapter.run(request)
            if not isinstance(result, RetargetResult):
                raise TypeError("adapter returned an invalid result")
            results.put(result)
        except Exception as error:  # noqa: BLE001 - worker boundary must always return a failure message.
            detail = str(error).splitlines()[0][:500].strip()
            results.put(
                RetargetFailure(
                    request_id=request.request_id,
                    config_revision=request.config_revision,
                    message=detail or "SOMA retargeting failed",
                )
            )


class RetargetWorker:
    """Manage one lazily started spawned process and its typed IPC queues."""

    def __init__(self, adapter_factory: AdapterFactory = _default_adapter_factory) -> None:
        self._adapter_factory = adapter_factory
        self._context = multiprocessing.get_context("spawn")
        self._process: multiprocessing.Process | None = None
        self._commands: multiprocessing.queues.Queue | None = None
        self._results: multiprocessing.queues.Queue | None = None
        self._pending_requests: dict[int, RetargetRequest] = {}
        self._terminal_messages: list[WorkerMessage] = []
        self._catalog_pending = False

    def start(self) -> None:
        """Start the child process if it is not already running."""
        if self._process is not None and self._process.is_alive():
            return
        self._commands = self._context.Queue()
        self._results = self._context.Queue()
        self._process = self._context.Process(
            target=_worker_main,
            args=(self._commands, self._results, self._adapter_factory),
            name="rms-soma-retarget",
            daemon=True,
        )
        self._process.start()

    def submit(self, request: RetargetRequest) -> None:
        """Queue one RMS request; process startup remains an explicit service choice."""
        if self._process is None or not self._process.is_alive() or self._commands is None:
            raise RuntimeError("retarget worker is not running")
        if request.request_id in self._pending_requests:
            raise ValueError(f"request {request.request_id} is already pending")
        self._pending_requests[request.request_id] = request
        try:
            self._commands.put(("run", request))
        except Exception:
            self._pending_requests.pop(request.request_id, None)
            raise

    def load_catalog(self, package_paths: tuple[str, ...] = ()) -> None:
        """Ask the child to query fork-owned SOMA targets and config defaults."""
        if self._process is None or not self._process.is_alive() or self._commands is None:
            raise RuntimeError("retarget worker is not running")
        if self._catalog_pending:
            return
        self._catalog_pending = True
        self._commands.put(("catalog", tuple(package_paths)))

    def poll(self) -> list[WorkerMessage]:
        """Return all currently available messages without waiting for the child."""
        messages = self._terminal_messages
        self._terminal_messages = []
        if self._results is not None:
            while True:
                try:
                    message = self._results.get_nowait()
                except queue.Empty:
                    break
                if isinstance(message, RetargetCatalog):
                    self._catalog_pending = False
                    messages.append(message)
                elif isinstance(message, (RetargetResult, RetargetFailure)):
                    self._pending_requests.pop(message.request_id, None)
                    messages.append(message)

        process_exited = self._process is not None and not self._process.is_alive()
        if process_exited and self._catalog_pending:
            messages.append(RetargetCatalog((), "Retarget worker exited during target discovery."))
            self._catalog_pending = False
        if process_exited and self._pending_requests:
            for request in self._pending_requests.values():
                messages.append(
                    RetargetFailure(
                        request_id=request.request_id,
                        config_revision=request.config_revision,
                        message="Retarget worker exited unexpectedly.",
                    )
                )
            self._pending_requests.clear()
        return messages

    def stop(self, timeout_seconds: float = 2.0) -> None:
        """Stop gracefully, then terminate within a bounded deadline if necessary."""
        process = self._process
        if process is None:
            return
        if timeout_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative")
        if process.is_alive() and self._commands is not None:
            try:
                self._commands.put(("stop",))
            except (OSError, ValueError):
                pass
            process.join(timeout_seconds)
        if process.is_alive():
            process.terminate()
            process.join(0.5)
        if process.is_alive():
            process.kill()
            process.join(0.5)
        if process.is_alive():
            raise RuntimeError("retarget worker could not be stopped")

        for request in self._pending_requests.values():
            self._terminal_messages.append(
                RetargetFailure(
                    request_id=request.request_id,
                    config_revision=request.config_revision,
                    message="Retarget worker stopped before the request completed.",
                )
            )
        self._pending_requests.clear()
        self._catalog_pending = False
        self._close_queue(self._commands)
        self._close_queue(self._results)
        self._commands = None
        self._results = None
        process.close()
        self._process = None

    @staticmethod
    def _close_queue(channel: multiprocessing.queues.Queue | None) -> None:
        if channel is None:
            return
        channel.cancel_join_thread()
        channel.close()


__all__ = ["AdapterFactory", "RetargetWorker", "WorkerMessage"]
