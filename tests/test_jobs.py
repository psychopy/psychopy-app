import sys
from collections import deque
from unittest.mock import Mock

import pytest
import wx

from psychopy_app.jobs import Job


@pytest.mark.parametrize("native_output", [False, True], ids=["utf8", "windows-native"])
def test_job_delivers_output_and_finishes(native_output, monkeypatch):
    diagnostic = "Un argument non valide a été fourni."
    if native_output:
        diagnostic_bytes = diagnostic.encode("cp1252")
        if (
            sys.platform != "win32"
            or diagnostic.encode("mbcs", "replace") != diagnostic_bytes
        ):
            pytest.skip("This case reproduces the reported Windows CP1252 output")
    else:
        diagnostic_bytes = diagnostic.encode("utf-8")

    stdout_text = "PsychoPy ✓\nExperiment complete"
    stderr_bytes = "LSL ✓: ".encode() + diagnostic_bytes + b"\r\nFollowing line"
    code = (
        "import sys; "
        f"sys.stdout.write({stdout_text!a}); "
        f"sys.stderr.buffer.write({stderr_bytes!r})"
    )
    command = [sys.executable, "-c", code]
    stdout, stderr, exits = [], [], []
    pending = deque()
    monkeypatch.setattr(
        wx, "CallAfter", lambda callback, *args: pending.append((callback, args))
    )
    job = Job(
        Mock(),
        command,
        inputCallback=stdout.append,
        errorCallback=stderr.append,
        terminateCallback=lambda pid, code: exits.append((pid, code)),
    )
    pid = job.start()
    process = job._process
    readers = job._stdoutReader, job._stderrReader
    try:
        assert process.wait(timeout=5) == 0
        assert job._stderrReader._closedSignal.wait(timeout=1), (
            "stderr reader did not finish"
        )
        assert job._stdoutReader._closedSignal.wait(timeout=1), (
            "stdout reader did not finish"
        )

        job.poll()
        while pending:
            callback, args = pending.popleft()
            callback(*args)

        assert "".join(stdout) == stdout_text
        assert "".join(stderr) == f"LSL ✓: {diagnostic}\nFollowing line"
        assert exits == [(pid, 0)]
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        for reader in readers:
            reader._stopSignal.set()
            reader.join(timeout=2)
        process.stdout.close()
        process.stderr.close()
