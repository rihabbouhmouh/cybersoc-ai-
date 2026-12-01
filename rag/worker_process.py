"""Bounded output and process-tree cleanup for trusted local tool workers.

File-backed streams avoid Windows communicate() reader threads waiting forever
on handles inherited by the venv launcher's child after the launcher is killed.
"""
import os
from pathlib import Path
import signal
import subprocess
import tempfile


def stop_tree(process):
    if os.name == "nt":
        # Kill only this owned worker PID and its descendants, never by image name.
        executable = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
        killer = subprocess.Popen([str(executable), "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            shell=False, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            killer.wait(timeout=2)
        except subprocess.TimeoutExpired:
            killer.kill()
            killer.wait(timeout=1)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=1)


def run_worker(args, *, input, cwd, timeout, max_output):
    """Run an application-owned argv; return bounded UTF-8 stdout, no stderr text.

    The configured work deadline excludes process startup and up to four seconds
    of cleanup. This is worker lifecycle control, not an OS resource sandbox.
    """
    with tempfile.TemporaryFile() as incoming, tempfile.TemporaryFile() as outgoing, tempfile.TemporaryFile() as errors:
        incoming.write(input.encode("utf-8"))
        incoming.seek(0)
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        process = subprocess.Popen(args, stdin=incoming, stdout=outgoing, stderr=errors,
            shell=False, cwd=cwd, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **options)
        try:
            process.wait(timeout=timeout)
        except BaseException:
            # Also reap on cancellation; never wait on inherited stdout pipes.
            stop_tree(process)
            raise
        outgoing.seek(0)
        raw = outgoing.read(max_output + 1)
        if len(raw) > max_output:
            raise ValueError("Worker output exceeds the size limit")
        return subprocess.CompletedProcess(args, process.returncode, raw.decode("utf-8"), "")
