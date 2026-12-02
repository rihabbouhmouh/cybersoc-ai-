"""Chooses the investigation runner from a setting, so Student 2's agents plug in without editing backend code.

    RUNNER=                              the mock runner (default)
    RUNNER=mock                          the mock runner
    RUNNER=package.module:Name           import package.module and use Name

Name may be a class (it is created with no arguments), a function that returns a runner, or an
object that already has run(). The runner must offer  run(request, alerts, now, emit)  and return a
RunOutcome (see backend/runner.py). A runner that does not fit is refused at start-up with a message,
not at the first investigation.

Security: this setting imports and runs code, exactly like PYTHONPATH would. It comes from the
server's own environment or backend/.env, never from a request. Keep backend/.env writable by the
operator only.
"""
import importlib
import inspect
import logging
import re
from typing import Optional

from .runner import InvestigationRunner, MockRunner

logger = logging.getLogger("soc.runner")

_SPEC = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
EXPECTED = "run(request, alerts, now, emit)"


class RunnerConfigError(RuntimeError):
    """The RUNNER setting cannot be used. The message says what to fix."""


def load_runner(spec: Optional[str], *, mock_step_delay: float = 0.0) -> InvestigationRunner:
    spec = (spec or "").strip()
    if spec in ("", "mock"):
        return MockRunner(step_delay=mock_step_delay)
    if not _SPEC.match(spec):
        raise RunnerConfigError(
            f"RUNNER={spec!r} is not valid. Use 'mock' or 'package.module:Name', for example 'agents.runner:LangGraphRunner'.")
    module_name, attribute = spec.split(":", 1)
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:  # includes ModuleNotFoundError: the message names the missing module
        raise RunnerConfigError(
            f"RUNNER={spec}: cannot import '{module_name}' ({type(exc).__name__}: {exc}). "
            "Check the name, that the package is installed in this virtual environment, "
            "and that the server starts from the repository root.") from None
    target = module
    for part in attribute.split("."):
        try:
            target = getattr(target, part)
        except AttributeError:
            raise RunnerConfigError(f"RUNNER={spec}: module '{module_name}' has no '{attribute}'.") from None

    runner = target
    if inspect.isclass(target) or (callable(target) and not hasattr(target, "run")):
        try:
            runner = target()  # a class or a factory: created once, with no arguments
        except Exception as exc:  # noqa: BLE001 - details go to the log, the message stays short
            logger.exception("creating the runner %s failed", spec)
            raise RunnerConfigError(
                f"RUNNER={spec}: creating the runner failed ({type(exc).__name__}). "
                "It must work with no arguments; see the server log for the details.") from None

    run = getattr(runner, "run", None)
    if not callable(run):
        raise RunnerConfigError(f"RUNNER={spec}: the runner has no run() method. Expected {EXPECTED}.")
    try:
        inspect.signature(run).bind(None, None, None, None)
    except TypeError:
        raise RunnerConfigError(
            f"RUNNER={spec}: run() does not accept four arguments. Expected {EXPECTED} (emit is the fourth).") from None
    except ValueError:
        pass  # signature not readable (builtin): trust it, the first investigation will tell
    if inspect.iscoroutinefunction(run):
        raise RunnerConfigError(f"RUNNER={spec}: run() is async. It runs in a worker thread and must be a normal function.")
    logger.info("investigation runner: %s", spec)
    return runner
