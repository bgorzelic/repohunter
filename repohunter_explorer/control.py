"""Per-launch authorization for a single, prepared local workbench."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import tempfile
import threading
import time
import webbrowser

from . import _git, execution, make_server, recheck, workbench as bench
from .recheck import Rejected

ERRORS = (Rejected, RecursionError, *bench.ERRORS)


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _gitlink_contents(child: Path) -> bool:
    """True when a submodule (gitlink) directory has contents. `ls-files --others` does not look inside
    gitlinks, so files there would reach test discovery unreviewed."""
    for entry in _git(child, 'ls-files', '-s', '-z').split(b'\0'):
        if entry.startswith(b'160000 '):
            path = child / os.fsdecode(entry.split(b'\t', 1)[1])
            if path.is_symlink() or (path.is_dir() and any(path.iterdir())) or path.is_file():
                return True
    return False


@contextmanager
def _panel_opener(url: str, *, no_open: bool, ttl: float = 60):
    """Open the panel without putting its token in a process argument, which other local users can read.
    The browser gets a file:// redirect page in a private temporary folder. Yields (print_url, discard):
    print_url is True when the caller should print the URL itself (--no-open, or no browser);
    call discard once the panel is in use. The page is also removed after ttl seconds and on exit."""
    if no_open:
        yield True, lambda: None
        return
    folder = Path(tempfile.mkdtemp(prefix='repohunter-panel-'))  # mode 0700

    def discard():
        shutil.rmtree(folder, ignore_errors=True)

    timer = threading.Timer(ttl, discard)
    timer.daemon = True
    try:
        page = folder / 'open.html'
        target = html.escape(url, quote=True)
        bench._write(page, ('<!doctype html><meta name="referrer" content="no-referrer">'
                            '<meta http-equiv="refresh" content="0;url=%s">'
                            '<a href="%s">Open the RepoHunter control panel</a>\n' % (target, target)).encode())
        opened = webbrowser.open(page.as_uri())
        timer.start()
        yield not opened, discard
    finally:
        timer.cancel()
        discard()


def _agents(path, roots: tuple) -> dict:
    if path is None:
        return {}

    def external(file):
        return (file.is_absolute() and file.is_file() and file.resolve() == file
                and not any(root in file.parents for root in roots))

    path = path.absolute()
    if not external(path) or path.stat().st_size > 65536:
        raise Rejected('Choose a trusted external configuration file with no symlinks.')
    agents = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=recheck._unique)
    if not isinstance(agents, dict) or not agents:
        raise Rejected('Expected a mapping of agent names to argument lists.')
    for name, argv in agents.items():
        if (name not in (*bench.AGENTS[:-1], 'Local') or not isinstance(argv, list) or not argv
                or not all(isinstance(v, str) and v and v.isprintable() for v in argv)
                or not external(Path(argv[0])) or not os.access(argv[0], os.X_OK)):
            raise Rejected('Use supported names and absolute external executables without symlinks.')
    return agents


class Panel:
    def __init__(self, root, common, jobs, pin, agents):
        self.root, self.common, self.pin = root, common, pin
        self.out = jobs[0][0].parent
        self.base = jobs[0][2][1]['head']
        self.jobs = {job[0].name: job for job in jobs}
        self.agents = agents
        self.token = secrets.token_hex(32)
        self.lock = threading.Lock()
        # Cancellation must remain available during another task's full rescan.
        self.stop_lock = threading.Lock()
        self.stops = {}
        self.pending = {}
        self.runs = {}
        self.workers = {}
        self.closed = False
        self.on_first_use = None  # removes the browser redirect page once the panel is in use
        self._original()

    def _original(self):
        if (self.out.resolve(strict=True) != self.out or bench._check_config(self.root) != self.common
                or recheck._clean_head(self.root) != self.base):
            raise Rejected('Keep the original checkout at its clean baseline.')
        bench._private(self.out)
        bench._match(self.out / 'batch.sha256', self.pin.encode('ascii'))

    def _inspect(self, task, *, rescan=False):
        folder, branch, (plan, scope, _, assignment) = self.jobs[task]
        head = bench._checkout(self.common, folder, branch, assignment)
        child = folder / 'checkout'
        # Ignored modules and cached bytecode could replace tracked tests during discovery.
        if _git(child, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z'):
            raise Rejected('Inspect ignored files in the task checkout before running.')
        if _gitlink_contents(child):
            raise Rejected('Remove submodule contents from the task checkout before running.')
        after = None
        if head != self.base and rescan:
            raw = (json.dumps(plan, ensure_ascii=False, indent=2) + '\n').encode()
            facts = recheck._rescan(child, plan, scope, hashlib.sha256(raw).hexdigest())['recheck']
            if facts['head'] != head or facts['lost_tests']:
                raise Rejected('Revision changed or direct test evidence was lost.')
            after = facts['after']
        return head, after

    def _state(self):
        try:
            self._original()
            valid = True
        except ERRORS:
            valid = False
        rows = []
        for task, (_, branch, (_, scope, owner, _)) in self.jobs.items():
            run = self.runs.get(task)
            if task in self.workers:
                head, status = run['head'], 'running'
            else:
                try:
                    if not valid:
                        raise Rejected('Check the original checkout.')
                    head, _ = self._inspect(task)
                    status = 'ready'
                except ERRORS:
                    head, status = '', 'blocked'
                if run and run['head'] != head:
                    run = dict(run, status='stale')
            rows.append(dict(id=task, agent=owner, file=scope['selected'], branch=branch,
                             head=head, status=status, run=run))
        return dict(tasks=rows, agents=list(self.agents))

    def _preview(self, task, agent):
        if task in self.workers:
            raise Rejected('A run is already in progress.')
        folder, branch, (_, scope, _, assignment) = self.jobs[task]
        head, _ = self._inspect(task, rescan=True)
        if agent == 'Tests':
            if head == self.base:
                raise Rejected('Commit an in-scope change before checking tests.')
            argv, assignment = execution.TEST_ARGV, b''
        else:
            argv = self.agents[agent]
        return dict(task=task, agent=agent, argv=argv, branch=branch, head=head, file=scope['selected'],
                    checkout=str(folder / 'checkout'), assignment=assignment.decode(),
                    executable_sha256=_digest(Path(argv[0])))

    def _launch(self, ticket):
        expiry, preview = self.pending.pop(ticket)
        task, agent = preview['task'], preview['agent']
        if time.monotonic() > expiry or self._preview(task, agent) != preview:
            raise Rejected('Approval expired or work changed. Review again.')
        run = dict(id=secrets.token_hex(16), agent=agent, head=preview['head'], status='running',
                   start_head=preview['head'], branch=preview['branch'],
                   started=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   before=self.jobs[task][2][0]['before'], after=None, batch=self.pin,
                   executable_sha256=preview['executable_sha256'],
                   command_sha256=hashlib.sha256(json.dumps(preview['argv']).encode()).hexdigest())
        cancel = threading.Event()
        thread = threading.Thread(target=self._work, args=(task, preview, run, cancel))
        with self.stop_lock:
            self.stops[task, run['id']] = cancel
        self.workers[task] = (thread, cancel)
        self.runs[task] = run
        thread.start()

    def _work(self, task, preview, run, cancel):
        folder, _, (_, _, _, assignment) = self.jobs[task]
        tests = preview['agent'] == 'Tests'
        result = dict(run, status='error')
        found = set()  # Tests verdict conditions; execution.verdict picks the status
        try:
            # The approval-time rescan may have taken seconds. Revalidate after it,
            # immediately before starting the process, including ignored test files.
            self._original()
            head, _ = self._inspect(task)
            exe = Path(preview['argv'][0])
            if (head != preview['head'] or (not tests and exe.resolve() != exe)
                    or _digest(exe) != preview['executable_sha256']):
                raise Rejected('Checkout or executable changed after approval.')
            result.update(execution.run(folder / 'checkout', preview['argv'],
                                        None if tests else assignment, cancel))
            found |= set(result.get('conditions') or [result['status']])
            self._original()
            head, after = self._inspect(task, rescan=True)
            if self._inspect(task)[0] != head:
                raise Rejected('Checkout changed during the final rescan.')
            if tests and head != preview['head']:
                result['status'] = 'stale'
                found.add('stale')
            else:
                result.update(head=head, after=after)
                if (not tests and result['status'] == 'completed'
                        and (head == preview['head'] or after is None)):
                    result['status'] = 'incomplete'
        except ERRORS:
            result['status'] = 'error'
            found.add('error')
        finally:
            with self.lock:
                with self.stop_lock:
                    del self.stops[task, run['id']]
                if cancel.is_set():
                    result['status'] = 'cancelled'
                    found.add('cancelled')
                if tests:
                    result.update(conditions=sorted(found), status=execution.verdict(found))
                result['finished'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                try:
                    if folder.resolve(strict=True) != folder:
                        raise Rejected('Task directory changed.')
                    bench._private(folder)
                    bench._write(folder / ('run-' + run['id'] + '.json'),
                                 json.dumps(dict(result, schema='repohunter.run.v2'), indent=2).encode())
                except ERRORS:
                    result['status'] = 'error'  # the record is not durable
                    if tests:
                        result['conditions'] = sorted(found | {'error'})
                self.runs[task] = result
                del self.workers[task]

    def request(self, data: dict) -> dict:
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            raise Rejected('Invalid request.')
        action = data['action']
        if action == 'cancel' and set(data) == {'action', 'task', 'run'}:
            with self.stop_lock:
                cancel = self.stops.get((data['task'], data['run']))
                if cancel is None:
                    raise Rejected('Run changed.')
                cancel.set()
                return {'ok': True}
        with self.lock:
            if self.closed:
                raise Rejected('Panel is closing.')
            if action == 'state' and len(data) == 1:
                return self._state()
            self._original()
            if action == 'preview' and set(data) == {'action', 'task', 'agent'}:
                task = data['task']
                preview = self._preview(task, data['agent'])
                self.pending = {k: v for k, v in self.pending.items() if v[1]['task'] != task}
                ticket = secrets.token_hex(32)
                self.pending[ticket] = (time.monotonic() + 120, preview)
                return dict(preview, ticket=ticket)
            if action == 'launch' and set(data) == {'action', 'ticket'}:
                self._launch(data['ticket'])
                return {'ok': True}
            raise Rejected('Unknown action or unexpected parameters.')

    def handle(self, handler):
        headers = handler.headers
        host = '127.0.0.1:%d' % handler.server.server_port
        handler.connection.settimeout(4)
        if (handler.path != '/control' or headers.get_all('Host') != [host]
                or headers.get_all('Origin') != ['http://' + host]
                or headers.get_all('Content-Type') != ['application/json']
                or headers.get('Transfer-Encoding') or len(headers.get_all('Content-Length', [])) != 1
                or not secrets.compare_digest(headers.get('X-RepoHunter', '').encode(), self.token.encode())):
            return handler.reply(403)
        first_use, self.on_first_use = self.on_first_use, None
        if first_use:
            first_use()
        try:
            length = int(headers['Content-Length'])
            if not 0 < length <= 2048:
                return handler.reply(413)
            data = json.loads(handler.rfile.read(length), object_pairs_hook=recheck._unique)
            result = self.request(data)
            code = 200
        except Rejected as exc:
            result, code = {'error': str(exc)}, 409
        except ERRORS:
            result, code = {'error': 'Check the task, approval and checkout. Review again.'}, 409
        handler.reply(code, json.dumps(result).encode(), 'application/json')

    def close(self):
        with self.lock:
            self.closed = True
            workers = list(self.workers.values())
            for _, cancel in workers:
                cancel.set()
        for thread, _ in workers:
            thread.join()


def serve(args, graph, root, common, jobs, pin):
    if os.name != 'posix':
        raise Rejected('Local process control requires macOS or Linux.')
    import fcntl
    out = jobs[0][0].parent
    panel = Panel(root, common, jobs, pin, _agents(args.agents, (root, common, out)))
    def stop(signum, frame):
        raise KeyboardInterrupt

    with (out / 'batch.sha256').open('rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Rejected('This workbench already has a control panel.') from None
        with make_server(graph, control=panel) as server:
            previous = signal.signal(signal.SIGTERM, stop)
            try:
                url = f'http://127.0.0.1:{server.server_port}/#control={panel.token}'
                print('Private local control panel. Keep this session private. Stop with Ctrl+C.', flush=True)
                with _panel_opener(url, no_open=args.no_open) as (show, discard):
                    if show:
                        print(url, flush=True)
                    else:
                        panel.on_first_use = discard
                        print('Opening the panel in your browser. If no tab opens within a minute, '
                              'stop and rerun with --no-open to print its address.', flush=True)
                    server.serve_forever()
            finally:
                signal.signal(signal.SIGTERM, previous)
                panel.close()
    return 0
