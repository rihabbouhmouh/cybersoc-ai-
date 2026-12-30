import ctypes
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

import pytest

from rag.worker_process import run_worker


def run(code, **changes):
    return run_worker([sys.executable, "-c", code], input="", cwd=Path.cwd(), timeout=3,
                      **({"max_output": 1000} | changes))


def test_output_is_bounded_before_decoding_and_invalid_utf8_is_rejected():
    with pytest.raises(ValueError, match="size limit"):
        run("print('x' * 1001)")
    with pytest.raises(ValueError):
        run("import sys; sys.stdout.buffer.write(b'\\xff')")


@pytest.mark.skipif(os.name != "nt", reason="Windows venv launcher/descendant regression")
def test_windows_timeout_kills_the_owned_worker_and_its_child(tmp_path):
    marker = tmp_path / "child_pid.txt"
    child_code = "import time; time.sleep(30)"
    parent_code = ("import subprocess,sys,time,pathlib; "
        f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}]); "
        f"pathlib.Path({str(marker)!r}).write_text(str(p.pid)); time.sleep(30)")
    started = monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_worker([sys.executable, "-c", parent_code], input="", cwd=tmp_path,
                   timeout=1, max_output=1000)
    assert monotonic() - started < 5
    assert marker.exists(), "Fixture must reach the descendant launch before timing out"
    # Opening a process handle is read-only. os.kill(pid, 0) is not a safe
    # existence probe on Windows, so use the Windows wait API instead.
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    api.OpenProcess.restype = ctypes.c_void_p
    api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    api.WaitForSingleObject.restype = ctypes.c_ulong
    api.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = api.OpenProcess(0x00100000, False, int(marker.read_text()))  # SYNCHRONIZE
    if handle:
        try:
            assert api.WaitForSingleObject(handle, 1000) == 0  # terminated
        finally:
            api.CloseHandle(handle)
