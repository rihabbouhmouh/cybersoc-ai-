"""Runs investigations in the background (the agreement's "in-process background jobs").

  POST /investigations  ->  create_job (fast, answers 202 "queued")  ->  worker thread runs the runner
  worker: queued -> running -> completed | failed, one event per change, all stored in the database

Limits to know: jobs live in this process. If the server stops, running jobs are marked failed
("interrupted") at the next start. Use one server process (not several workers) for now.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from contracts.models import InvestigationMode, InvestigationRequest

from .api.models import InvestigationJob
from .runner import InvestigationRunner, RunOutcome
from .store import SqlStore

logger = logging.getLogger("soc.jobs")


class InvestigationService:
    def __init__(self, store: SqlStore, runner: InvestigationRunner, *, inline: bool = False,
                 max_workers: int = 4, timeout_seconds: float = 120.0):
        self.store = store
        self.runner = runner
        self.inline = inline  # tests: run in the calling thread, so results are ready when start() returns
        self.timeout_seconds = timeout_seconds
        self._started_at = store.now()  # jobs created before this moment cannot still be running
        self._pool: Optional[ThreadPoolExecutor] = (
            None if inline else ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="investigation"))

    def start(self, incident_id: str, key: str, mode: InvestigationMode, model_id: Optional[str],
              requested_by: str, correlation_id: str) -> InvestigationJob:
        job, request = self.store.create_job(incident_id, key, mode, model_id, requested_by, correlation_id)
        if request is None:  # same Idempotency-Key as before: nothing new to run
            return job
        if self._pool is None:
            self._run(request)
            return self.store.get_job(job.job_id)
        self._pool.submit(self._run, request)
        return job

    def recover_interrupted(self) -> int:
        return self.store.recover_interrupted_jobs(self._started_at)

    def shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)

    # ---- the worker ----------------------------------------------------------------
    def _run(self, request: InvestigationRequest) -> None:
        job_id, cid = request.investigation_id, request.correlation_id
        try:
            if not self.store.mark_running(job_id, cid):
                return
            alerts = self.store.get_incident_alerts(request.incident_id)

            def emit(agent: str, message: str) -> None:
                self.store.record_step(job_id, agent, message, cid)

            outcome = self._call_runner(request, alerts, emit)
            self.store.complete_job(job_id, outcome, cid)
        except TimeoutError:
            logger.warning("investigation %s timed out after %ss", job_id, self.timeout_seconds)
            self.store.fail_job(job_id, "timeout", cid)
        except Exception:  # the details stay in the server log, never in the response or the events
            logger.exception("investigation %s failed", job_id)
            self.store.fail_job(job_id, "runner_error", cid)

    def _call_runner(self, request: InvestigationRequest, alerts, emit) -> RunOutcome:
        """Run the runner with a time limit. A runner cannot be killed: on timeout its thread is
        abandoned, and whatever it returns later is ignored (the job is already failed)."""
        box: dict = {}

        def target() -> None:
            try:
                box["outcome"] = self.runner.run(request, alerts, self.store.now(), emit)
            except BaseException as exc:  # noqa: BLE001 - handed back to the worker below
                box["error"] = exc

        thread = threading.Thread(target=target, daemon=True, name=f"runner-{request.investigation_id}")
        thread.start()
        thread.join(self.timeout_seconds)
        if thread.is_alive():
            raise TimeoutError()
        if "error" in box:
            raise box["error"]
        return box["outcome"]
