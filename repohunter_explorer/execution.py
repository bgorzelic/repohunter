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

# A supervisor that never imports the checkout holds the result pipe. It reads the committed
# test files with ast to list the tests unittest must run, then starts a worker that imports
# the checkout and reports one event per test on a separate pipe. A run passes only if every
# listed test reported ok. Output is never parsed as evidence.
# The worker runs repository code, which can write the expected events itself. Results are
# therefore always self_reported: the supervisor narrows forgery, it does not prevent it.
_WORKER = """\
import json, os, sys, unittest
fd = int(os.environ.pop('REPOHUNTER_EVENT_FD'))
os.set_inheritable(fd, False)
events = os.fdopen(fd, 'w', encoding='utf-8')
def emit(kind, test):
    events.write(json.dumps([kind, test.id()[:1024]]) + '\\n')
    events.flush()
class Result(unittest.TextTestResult):
    def addSuccess(self, test):
        super().addSuccess(test); emit('ok', test)
    def addFailure(self, test, err):
        super().addFailure(test, err); emit('bad', test)
    def addError(self, test, err):
        super().addError(test, err); emit('bad', test)
    def addSkip(self, test, reason):
        super().addSkip(test, reason); emit('skip', test)
    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err); emit('xfail', test)
    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test); emit('bad', test)
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            emit('bad', test)
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover('.')
if unittest.defaultTestLoader.errors:
    events.write('["bad", "<loader>"]\\n')
unittest.TextTestRunner(resultclass=Result).run(suite)
events.write('["done", ""]\\n')
events.close()
"""

_SUPERVISOR = 'WORKER = %r\n' % _WORKER + """\
import ast, json, os, re, struct, subprocess, sys
fd = int(os.environ.pop('REPOHUNTER_RESULT_FD'))
os.set_inheritable(fd, False)
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*$')

def listed(path, module):
    tree = ast.parse(open(path, 'rb').read(1 << 22))
    cases, deleted = set(), set()
    for node in tree.body:
        if isinstance(node, ast.Delete):
            deleted |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) if hasattr(ast, 'unparse') else getattr(b, 'id', getattr(b, 'attr', ''))
                     for b in node.bases]
            if any(b.endswith('TestCase') or b in cases for b in bases):
                cases.add(node.name)
                if node.name in deleted:  # an abstract base removed so unittest skips it
                    continue
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith('test'):
                        yield '%s.%s.%s' % (module, node.name, item.name)

def expected(folder='.', prefix=''):
    found = set()
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if os.path.islink(path):
            continue
        if os.path.isdir(path):
            if NAME.match(name) and os.path.isfile(os.path.join(path, '__init__.py')):
                found |= expected(path, prefix + name + '.')
        elif name.startswith('test') and name.endswith('.py') and NAME.match(name[:-3]):
            found |= set(listed(path, prefix + name[:-3]))
    return found

try:
    want = expected()
except (OSError, SyntaxError, ValueError, RecursionError):
    want = set()
reader, writer = os.pipe()
env = dict(os.environ, REPOHUNTER_EVENT_FD=str(writer))
worker = subprocess.Popen([sys.executable, '-I', '-B', '-c', WORKER], env=env, pass_fds=(writer,),
                          stdin=subprocess.DEVNULL)
os.close(writer)
seen, bad, done, size = {}, False, False, 0
with os.fdopen(reader, 'rb') as stream:
    for line in stream:
        size += len(line)
        try:
            kind, test = json.loads(line[:2048].decode('utf-8'))
            assert isinstance(kind, str) and isinstance(test, str) and size <= 1 << 22
        except (ValueError, TypeError, AssertionError, UnicodeDecodeError):
            bad = True
            continue
        if kind == 'done':
            done = True
            break
        if test == '<loader>':
            bad = True
        elif kind in ('ok', 'skip', 'xfail') and seen.get(test) != 'bad':
            seen[test] = kind
        else:
            bad = True
            seen[test] = 'bad'
code = worker.wait()
skipped = sum(v == 'skip' for v in seen.values())
xfail = sum(v == 'xfail' for v in seen.values())
# A failing test, a crash or a missing end marker fails the run. The parent turns the counts
# into a verdict: listed tests the worker never reported leave the run incomplete.
ok = done and not bad and code == 0
missing = len(want - set(seen))
os.write(fd, struct.pack('!5Q?', len(want), len(seen), missing, skipped, xfail, ok))
os.close(fd)
sys.exit(0 if ok else 1)
"""
_TEST = (sys.executable, '-I', '-B', '-c', _SUPERVISOR)
TEST_ARGV = list(_TEST)
_RESULT = struct.Struct('!5Q?')
# Test verdicts, most decisive first: the first that applies is the run's status. A run passes
# only when 'passed' is the sole condition found.
VERDICTS = ('stale', 'error', 'invalid', 'failed', 'cancelled', 'timeout',
            'no_tests', 'incomplete', 'passed')


def verdict(conditions) -> str:
    """Pick the run's status from every condition found; no evidence at all is invalid."""
    return next((v for v in VERDICTS if v in conditions), 'invalid')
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


def _read_result(fd: int, result: dict) -> set[str]:
    """Return every verdict condition the supervisor's counts support."""
    os.set_blocking(fd, False)
    raw = b''
    with suppress(BlockingIOError):
        raw = os.read(fd, _RESULT.size + 1)
    if len(raw) != _RESULT.size:
        return {'invalid'}  # no record from the supervisor, or more than it writes
    listed, reported, missing, skipped, expected, ok = _RESULT.unpack(raw)
    result.update(listed=listed, tests=reported, missing=missing, skipped=skipped,
                  expected_failures=expected)
    found = set()
    if missing > listed or skipped + expected > reported:
        found.add('invalid')
    if not ok or result['exit_code']:
        found.add('failed')
    if not reported:  # zero tests discovered or executed
        found.add('no_tests')
    # Unreported listed tests, an unconfirmable list, skips and expected failures prove nothing.
    if missing or not listed or skipped or expected:
        found.add('incomplete')
    return found or {'passed'}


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
            if assignment is None:
                # Partial results from a stopped run cannot establish success.
                found = ({result['status']} if result['status'] in ('cancelled', 'timeout')
                         else _read_result(reader, result))
                result.update(conditions=sorted(found), status=verdict(found))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        result['status'] = 'error'
    return result
