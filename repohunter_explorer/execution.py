"""Run a locally approved command. Process groups and filtered env are not a sandbox."""
from __future__ import annotations

from contextlib import ExitStack, suppress
import hashlib
import os
from pathlib import Path
import selectors
import signal
import stat
import struct
import subprocess
import sys
import threading
import time
from typing import Optional

# Load the real unittest before putting the checkout on sys.path. Only a complete,
# fixed-size result on the separate pipe counts. Output is never parsed as evidence.
# The pipe is written by the same process that imports repository code, so that code can
# forge the result. Every test result is therefore marked self_reported, never verified.
_DISCOVER = """\
import os, struct, sys, unittest
fd = int(os.environ.pop('REPOHUNTER_RESULT_FD'))
os.set_inheritable(fd, False)
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover('.')
planned = suite.countTestCases()
result = unittest.TextTestRunner().run(suite)
ok = result.wasSuccessful() and not unittest.defaultTestLoader.errors
os.write(fd, struct.pack('!4Q?', planned, result.testsRun, len(result.skipped),
                         len(result.expectedFailures), ok))
os.close(fd)
sys.exit(0 if ok else 1)
"""
_TEST = (sys.executable, '-I', '-B', '-c', _DISCOVER)
TEST_ARGV = list(_TEST)
_RESULT = struct.Struct('!4Q?')
_LIMIT = 1024 * 1024


def _check_agent(cwd: Path, argv: list[str]) -> None:
    if not argv or not all(isinstance(s, str) and '\0' not in s for s in argv):
        raise ValueError
    path = Path(argv[0])
    if not path.is_absolute() or path.is_relative_to(cwd) or os.pathsep in str(path.parent):
        raise ValueError
    real = path.resolve(strict=True)
    mode = real.stat().st_mode
    shells = {'sh', 'bash', 'dash', 'zsh', 'ksh', 'fish', 'csh', 'tcsh'}
    if (real.is_relative_to(cwd) or not stat.S_ISREG(mode)
            or mode & (stat.S_IWOTH | stat.S_ISUID | stat.S_ISGID)
            or not os.access(real, os.X_OK) or path.name in shells or real.name in shells):
        raise ValueError


def _pump(proc: subprocess.Popen, data: bytes, cancel: threading.Event,
          deadline: float, result: dict) -> None:
    """Drain both streams without buffering the transcript or blocking on stdin."""
    digest = hashlib.sha256()
    remaining = _LIMIT
    pending = memoryview(data)
    with selectors.DefaultSelector() as selector:
        try:
            os.set_blocking(proc.stdout.fileno(), False)
            selector.register(proc.stdout, selectors.EVENT_READ)
            if proc.stdin:
                if pending:
                    os.set_blocking(proc.stdin.fileno(), False)
                    selector.register(proc.stdin, selectors.EVENT_WRITE)
                else:
                    proc.stdin.close()
            while proc.poll() is None:
                if cancel.is_set() or time.monotonic() >= deadline:
                    result['status'] = 'cancelled' if cancel.is_set() else 'timeout'
                    break
                for key, event in selector.select(0.05):
                    if event == selectors.EVENT_WRITE:
                        try:
                            pending = pending[os.write(key.fd, pending[:4096]):]
                        except BrokenPipeError:
                            selector.unregister(key.fd)
                            proc.stdin.close()
                            continue
                        except BlockingIOError:
                            continue
                        if not pending:
                            selector.unregister(key.fd)
                            proc.stdin.close()
                    else:
                        chunk = proc.stdout.read(65536)
                        if chunk == b'':
                            selector.unregister(key.fd)
                        elif chunk:
                            digest.update(chunk[:remaining])
                            result['truncated'] |= len(chunk) > remaining
                            remaining = max(0, remaining - len(chunk))
        finally:
            # Even a normally exiting leader can leave descendants holding pipes.
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            result['exit_code'] = proc.wait()
        tail = proc.stdout.read(remaining + 1) or b''
        digest.update(tail[:remaining])
        result['truncated'] |= len(tail) > remaining
        result['digest'] = digest.hexdigest()
        if result['status'] not in ('cancelled', 'timeout'):
            result['status'] = 'incomplete' if pending else 'completed'
            if proc.returncode:
                result['status'] = 'failed'


def _read_result(fd: int, result: dict) -> None:
    os.set_blocking(fd, False)
    with suppress(BlockingIOError):
        raw = os.read(fd, _RESULT.size + 1)
        if len(raw) == _RESULT.size:
            planned, tests, skipped, expected, ok = _RESULT.unpack(raw)
            result.update(tests=tests, skipped=skipped, expected_failures=expected)
            if not ok or result['exit_code']:
                result['status'] = 'failed'
            elif tests and tests == planned and not (skipped or expected):
                result['status'] = 'passed'


def run(cwd: Path, argv: list[str], assignment: Optional[bytes],
        cancel: threading.Event, timeout: int = 300) -> dict:
    """Run an approved agent with assignment on stdin, or TEST_ARGV when it is None."""
    result = dict(status='error', exit_code=None, tests=0, skipped=0,
                  expected_failures=0, digest='', truncated=False)
    if cancel.is_set():
        return dict(result, status='cancelled')
    if not isinstance(timeout, (int, float)) or not 0 < timeout < float('inf'):
        return dict(result, status='timeout')
    deadline = time.monotonic() + timeout
    if os.name != 'posix' or (assignment is not None and not isinstance(assignment, bytes)):
        return result
    try:
        cwd = cwd.resolve(strict=True)
        if not isinstance(argv, list):
            return result
        argv = list(argv)
        env = dict(PATH=os.defpath, HOME=str(Path.home()), GIT_TERMINAL_PROMPT='0')
        with ExitStack() as stack:
            inherit = ()
            if assignment is None:
                if tuple(argv) != _TEST:
                    return result
                result['self_reported'] = True
                reader, writer = os.pipe()
                stack.callback(os.close, reader)
                stack.callback(os.close, writer)
                env['REPOHUNTER_RESULT_FD'] = str(writer)
                inherit = (writer,)
            else:
                _check_agent(cwd, argv)
                env['PATH'] += os.pathsep + str(Path(argv[0]).parent)
            if cancel.is_set():
                return dict(result, status='cancelled')
            proc = stack.enter_context(subprocess.Popen(
                argv, cwd=cwd, env=env, pass_fds=inherit, start_new_session=True,
                stdin=subprocess.DEVNULL if assignment is None else subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0))
            _pump(proc, assignment or b'', cancel, deadline, result)
            if assignment is None and result['status'] in ('completed', 'failed'):
                if result['status'] == 'completed':
                    result['status'] = 'incomplete'
                _read_result(reader, result)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        result['status'] = 'error'
    return result
