"""Runs approved action proposals in the sandbox (Step 7, agreement section 9: always simulated,
never a real device). Mirrors InvestigationService (backend/jobs.py) on purpose, same shape:

  decision approved -> ExecutionService.start (fast)  ->  worker thread claims + runs the adapter
  worker: SqlStore.claim_execution (atomic) -> SandboxExecutor.run -> SqlStore.complete_execution

Limits to know: like investigations, executions live in this process. One still "executing" when
the server stops is marked failed ("interrupted") at the next start; it is never silently retried,
because re-running a side-effecting action without a fresh human approval is exactly what the
security gate exists to prevent. Use one server process (not several workers) for now.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from contracts.models import ActionProposal

from .sandbox import ActionExecutor
from .store import SqlStore

logger = logging.getLogger("soc.executor")


class ExecutionService:
    def __init__(self, store: SqlStore, executor: ActionExecutor, *, inline: bool = False,
                 max_workers: int = 4, timeout_seconds: float = 30.0):
        self.store = store
        self.executor = executor
        self.inline = inline  # tests: run in the calling thread, so the result is ready when start() returns
        self.timeout_seconds = timeout_seconds
        self._started_at = store.now()  # executions claimed before this moment cannot still be running
        self._pool: Optional[ThreadPoolExecutor] = (
            None if inline else ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sandbox"))

    def start(self, action_id: str, correlation_id: str) -> None:
        """Called right after an approval is recorded. The worker itself claims the execution
        (store.claim_execution), so calling this more than once for the same action_id, or calling
        it for an action that turns out not to be approved any more, is always safe and a no-op."""
        if self._pool is None:
            self._run(action_id, correlation_id)
            return
        self._pool.submit(self._run, action_id, correlation_id)

    def recover_interrupted(self) -> int:
        return self.store.recover_interrupted_executions(self._started_at)

    def shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)

    # ---- the worker ----------------------------------------------------------------
    def _run(self, action_id: str, correlation_id: str) -> None:
        claimed = self.store.claim_execution(action_id, correlation_id)
        if claimed is None:
            return  # nothing to execute: not approved any more, expired, or already claimed
        proposal, execution_id = claimed
        try:
            detail = self._call_adapter(proposal)
            self.store.complete_execution(action_id, execution_id, succeeded=True, detail=detail,
                                          correlation_id=correlation_id)
        except TimeoutError:
            logger.warning("execution %s (action %s) timed out after %ss", execution_id, action_id, self.timeout_seconds)
            self.store.complete_execution(action_id, execution_id, succeeded=False, detail="",
                                          correlation_id=correlation_id, reason="timeout")
        except Exception:  # the details stay in the server log, never in the response or the events
            logger.exception("execution %s (action %s) failed", execution_id, action_id)
            self.store.complete_execution(action_id, execution_id, succeeded=False, detail="",
                                          correlation_id=correlation_id, reason="adapter_error")

    def _call_adapter(self, proposal: ActionProposal) -> str:
        """Runs the sandbox adapter with a time limit, the same pattern as InvestigationService._call_runner.
        An adapter here never does real I/O, so a timeout would only mean a bug; it is still
        enforced, because an adapter is still code and code can still hang."""
        box: dict = {}

        def target() -> None:
            try:
                box["detail"] = self.executor.run(proposal.action_type, proposal.parameters)
            except BaseException as exc:  # noqa: BLE001 - handed back to the worker below
                box["error"] = exc

        thread = threading.Thread(target=target, daemon=True, name=f"sandbox-{proposal.action_id}")
        thread.start()
        thread.join(self.timeout_seconds)
        if thread.is_alive():
            raise TimeoutError()
        if "error" in box:
            raise box["error"]
        return box["detail"]
