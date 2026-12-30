"""TaskBoard's opt-in, read-only Monday worker. No Herdr window is required."""
import contextlib
import hashlib
import http.client
import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if os.name == 'posix':
    import fcntl

LABEL = 'dev.herdr.taskboard-autofetch'
RUN_HISTORY_LIMIT = 30
BOARD = re.compile(r'https://([a-z0-9][a-z0-9-]*\.monday\.com)/boards/([1-9][0-9]{0,19})(?:/views/[1-9][0-9]{0,19})?/?', re.I | re.ASCII)
SOURCE = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
REF = re.compile(r'env-[a-f0-9]{64}')
ITEM = re.compile(r'[1-9][0-9]{0,19}')
FIELDS = '''cursor items { id name updated_at column_values(types: [status, tags, dropdown]) {
  ... on StatusValue { label }
  ... on TagsValue { tags { name } }
  ... on DropdownValue { values { label } }
} }'''
FIRST = 'query TaskBoardScan($ids: [ID!]!) { boards(ids: $ids) { id url hierarchy_type items_page(limit: 50) { ' + FIELDS + ' } } }'
NEXT = 'query TaskBoardScanNext($cursor: String!) { next_items_page(limit: 50, cursor: $cursor) { ' + FIELDS + ' } }'


class Failure(Exception):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def private_read(path, limit, mask=0o077):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as fp:
        info = os.fstat(fp.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & mask:
            raise Failure('private-file')
        data = fp.read(limit + 1)
    if len(data) > limit:
        raise Failure('file-too-large')
    return data.decode('utf-8-sig')


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as fp:
            fp.write(data)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def source(path, key):
    if not path.is_absolute() or path.name != '.tasks.md' or len(key) > 48 or not SOURCE.fullmatch(key):
        raise Failure('invalid-source')
    # Repositories are not trusted. Read a bounded header; never follow a task-file symlink.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as fp:
        if not stat.S_ISREG(os.fstat(fp.fileno()).st_mode):
            raise Failure('invalid-source')
        text = fp.read(1048577)
    if len(text) > 1048576:
        raise Failure('invalid-source')
    meta = {}
    for line in text.decode('utf-8').splitlines():
        line = line.strip()
        if re.match(r'^##\s+', line):
            break
        m = re.fullmatch(r'[-*]\s+(\w[\w-]*)\s*:\s*(.+)', line, re.ASCII)
        if m:
            meta[m[1]] = m[2].strip()
    url = meta.get(f'suggest-source-{key}', '')
    ref = meta.get(f'suggest-connection-{key}', '')
    interval = meta.get(f'suggest-interval-{key}', '1h')
    if not BOARD.fullmatch(url) or not REF.fullmatch(ref) or not re.fullmatch(r'[1-9][0-9]{0,8}[mhd]', interval):
        raise Failure('invalid-source')
    seconds = int(interval[:-1]) * {'m': 60, 'h': 3600, 'd': 86400}[interval[-1]]
    filters = [[v.strip() for v in meta.get(f'suggest-{kind}-{key}', '').split(',') if v.strip()]
               for kind in ('statuses', 'labels')]
    return url, ref, seconds, filters


def token_for(path, key, url, ref, connections):
    # Same reference as Source Setup: the path cannot be redirected by editing the connection record.
    try:
        record = json.loads(private_read(connections / (ref + '.json'), 8192, mask=0o022))
        value = record['environmentFile']
        env = Path(value)
        if (not env.is_absolute() or env.resolve().is_relative_to(path.parent.resolve())
                or 'env-' + digest([str(path), key, url, value]) != ref):
            raise Failure('connection')
        data = private_read(env, 65536)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise Failure('connection') from exc
    entries = re.findall(r'(?m)^[ \t]*(?:export[ \t]+)?MONDAY_API_TOKEN[ \t]*=[ \t]*([^\r\n]*)', data)
    match = re.fullmatch(r'''(["']?)([A-Za-z0-9._~+/=-]+)\1[ \t]*(?:\#.*)?''', entries[0]) if len(entries) == 1 else None
    if not match:
        raise Failure('token')
    return match[2]


def request(token, query, variables):
    conn = http.client.HTTPSConnection('api.monday.com', timeout=8)
    try:
        conn.request('POST', '/v2', json.dumps({'query': query, 'variables': variables}), {
            'Authorization': token, 'Content-Type': 'application/json', 'API-Version': '2026-10',
        })
        response = conn.getresponse()
        if response.status != 200:
            raise Failure({401: 'auth', 403: 'auth', 429: 'rate'}.get(response.status, 'api'))
        raw = response.read(1048577)
    finally:
        conn.close()
    if len(raw) > 1048576:
        raise Failure('api')
    result = json.loads(raw)
    if result.get('errors'):
        raise Failure('api')
    return result['data']


def snapshot(url, token, filters, authorized):
    host, board_id = BOARD.fullmatch(url).groups()
    authorized()
    boards = request(token, FIRST, {'ids': [board_id]})['boards']
    if len(boards) != 1 or boards[0]['id'] != board_id or boards[0]['url'].rstrip('/') != f'https://{host.lower()}/boards/{board_id}':
        raise Failure('board')
    if boards[0]['hierarchy_type'] != 'classic':
        raise Failure('board-type')
    page = boards[0]['items_page']
    seen, cursors, matches, titles = set(), set(), {}, {}
    statuses, labels = (set(values) for values in filters)
    for index in range(10):
        items = page['items']
        if not isinstance(items, list) or len(items) > 50:
            raise Failure('api')
        for item in items:
            ident = item['id']
            if not ITEM.fullmatch(ident) or ident in seen:
                raise Failure('incomplete')
            seen.add(ident)
            cols = item['column_values']
            item_statuses = {' '.join(c['label'].split()) for c in cols if c.get('label')}
            item_labels = {' '.join(e['name'].split()) for c in cols for e in c.get('tags', [])}
            item_labels.update(' '.join(e['label'].split()) for c in cols for e in c.get('values', []))
            if (not statuses or statuses & item_statuses) and (not labels or labels & item_labels):
                name = item['name'].replace(token, '[redacted]')
                matches[ident] = digest([name, item['updated_at'], sorted(item_statuses), sorted(item_labels)])
                titles[ident] = ' '.join(name.split())[:220]
        cursor = page['cursor']
        if cursor is None:
            authorized()
            return matches, len(seen), titles
        if index == 9 or not isinstance(cursor, str) or not cursor or len(cursor) > 8192 or cursor in cursors:
            raise Failure('incomplete')
        cursors.add(cursor)
        authorized()
        page = request(token, NEXT, {'cursor': cursor})['next_items_page']
    raise Failure('incomplete')


class Worker:
    def __init__(self, home):
        self.home = home
        self.root = home / '.local/state/herdr-taskboard-autofetch'
        self.script = self.root / 'worker.py'
        self.state = self.root / 'state.json'

    @contextlib.contextmanager
    def locked(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Failure('private-file')
        with os.fdopen(os.open(self.root / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'wb') as fp:
            try:
                fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Failure('busy') from exc
            yield

    def load(self):
        try:
            state = json.loads(private_read(self.state, 4194304))
        except FileNotFoundError:
            return {'version': 1, 'sources': {}}
        if state.get('version') != 1 or not isinstance(state.get('sources'), dict):
            raise Failure('state')
        return state

    def save(self, state):
        atomic(self.state, json.dumps(state, separators=(',', ':')).encode())

    def enable(self, path, key, expected_url, expected_ref, connections):
        if not self.script.is_file() or not scheduler_active(self):
            raise Failure('not-installed')
        url, ref, _, _ = source(path, key)
        if (url, ref) != (expected_url, expected_ref) or not connections.is_absolute():
            raise Failure('approval-changed')
        state = self.load()
        ident = digest([str(path), key])
        if len(state['sources']) >= 64 and ident not in state['sources']:
            raise Failure('source-limit')
        previous = state['sources'].get(ident, {})
        state['sources'][ident] = {'path': str(path), 'key': key, 'url': url, 'ref': ref,
                                   'repo': str(path.parent.resolve()), 'connections': str(connections),
                                   'next': int(time.time()), 'history': previous.get('history', [])}
        self.save(state)

    def tick(self, now):
        state = self.load()
        state['heartbeat'] = now
        self.save(state)
        # Keep a tick bounded even if one board is slow. Oldest due source goes first.
        due = sorted((e for e in state['sources'].values() if e.get('next') is not None and e['next'] <= now),
                     key=lambda e: e['next'])
        if not due:
            return
        entry = due[0]
        path, key = Path(entry['path']), entry['key']
        entry['attempt'] = now
        run = {'at': now, 'trigger': 'automatic'}
        interval = 3600
        try:
            def approved():
                try:
                    config = source(path, key)
                except (OSError, ValueError, Failure) as exc:
                    raise Failure('approval-changed') from exc
                if str(path.parent.resolve()) != entry['repo'] or config[:2] != (entry['url'], entry['ref']):
                    raise Failure('approval-changed')
                return config

            url, ref, interval, filters = approved()
            def unchanged():
                if approved() != (url, ref, interval, filters):
                    raise Failure('config-changed')
            token = token_for(path, key, url, ref, Path(entry['connections']))
            current, scanned, titles = snapshot(url, token, filters, unchanged)
            previous = entry.get('baseline') if entry.get('filters') == digest(filters) else None
            counts = dict(scanned=scanned, new=None if previous is None else sum(key not in previous for key in current),
                          changed=None if previous is None else sum(key in previous and previous[key] != value for key, value in current.items()),
                          removed=None if previous is None else len(previous.keys() - current.keys()))
            # Keep a bounded list for human review, separate from the task file.
            prior_ids = [item['id'] for item in entry.get('suggestions', [])] if previous is not None else []
            additions = [ident for ident in current if previous is None or ident not in previous]
            candidates = list(dict.fromkeys([*additions, *(ident for ident in prior_ids if ident in current)]))[:50]
            entry.update(baseline=current, filters=digest(filters), success=now, error=None,
                         suggestions=[{'id': ident, 'name': titles[ident]} for ident in candidates], **counts)
            run.update(outcome='baseline' if previous is None else 'success', **counts)
        except Failure as exc:
            entry['error'] = str(exc)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
            entry['error'] = 'api'
        if entry['error']:
            run.update(outcome='incomplete' if entry['error'] == 'incomplete' else 'error', error=entry['error'])
        entry['history'] = [run, *entry.get('history', [])][:RUN_HISTORY_LIMIT]
        if entry['error'] == 'approval-changed':
            entry['next'] = None
        else:
            entry['next'] = now + max(interval, 900 if entry['error'] == 'rate' else 60)
        self.save(state)

    def status(self, path=None):
        state = self.load()
        installed = self.script.is_file()
        active = installed and scheduler_active(self)
        return {'installed': installed, 'active': active, 'heartbeat': state.get('heartbeat') if active else None,
                'sources': {e['key']: {k: e.get(k) for k in ('attempt', 'success', 'next', 'error', 'new', 'changed', 'removed', 'scanned', 'paused', 'history', 'suggestions', 'url', 'ref')}
                            for e in state['sources'].values() if e['path'] == path}}


def call(command):
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=10, check=False).returncode == 0


def scheduler(worker):
    if sys.platform == 'darwin':
        tool = '/bin/launchctl'
        domain = f'gui/{os.getuid()}'
        target = domain + '/' + LABEL
        path = worker.home / 'Library/LaunchAgents' / (LABEL + '.plist')
        body = plistlib.dumps({'Label': LABEL, 'ProgramArguments': [sys.executable, '-I', str(worker.script), 'tick'],
                              'RunAtLoad': True, 'StartInterval': 60})
        return [(path, body)], [tool, 'print', target], [[tool, 'bootstrap', domain, str(path)]], [[tool, 'bootout', target]]
    if sys.platform == 'linux':
        tool = ['/usr/bin/systemctl', '--user']
        base = Path(os.environ.get('XDG_CONFIG_HOME') or worker.home / '.config') / 'systemd/user'
        # systemd expands specifiers and environment variables even inside double quotes.
        def quote(value):
            return json.dumps(value.replace('%', '%%').replace('$', '$$'), ensure_ascii=False)
        executable = ' '.join(map(quote, [sys.executable, '-I', str(worker.script), 'tick']))
        service = LABEL + '.service'
        timer = LABEL + '.timer'
        files = [(base / service, f'[Service]\nType=oneshot\nExecStart={executable}\nTimeoutStartSec=180\n'.encode()),
                 (base / timer, b'[Timer]\nOnActiveSec=1min\nOnUnitInactiveSec=1min\nAccuracySec=10s\n[Install]\nWantedBy=timers.target\n')]
        return files, tool + ['is-active', timer], [tool + ['daemon-reload'], tool + ['enable', '--now', timer]], [tool + ['disable', '--now', timer], tool + ['stop', service]]
    raise Failure('unsupported')


def scheduler_active(worker):
    try:
        return call(scheduler(worker)[1])
    except (OSError, subprocess.SubprocessError, Failure):
        return False


def install(worker, code):
    files, status, activate, deactivate = scheduler(worker)
    # Never take ownership of an unrelated job/file, even with the same label.
    if any(path.is_symlink() or (path.exists() and path.read_bytes() != data) for path, data in files):
        raise Failure('scheduler-conflict')
    active = call(status)
    if active:
        if worker.script.is_file() and all(path.is_file() for path, _ in files):
            return
        raise Failure('scheduler-conflict')
    created = []
    try:
        # An install or repair must never start reading previously approved sources.
        worker.save({'version': 1, 'sources': {}})
        atomic(worker.script, code)
        for path, data in files:
            if not path.exists():
                atomic(path, data)
                created.append(path)
        if not all(call(cmd) for cmd in activate) or not call(status):
            raise Failure('scheduler')
    except (OSError, subprocess.SubprocessError, Failure):
        for cmd in deactivate:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                call(cmd)
        for path in created:
            path.unlink(missing_ok=True)
        worker.script.unlink(missing_ok=True)
        raise Failure('scheduler') from None


def remove(worker):
    if not worker.script.is_file():
        return
    files, status, _, deactivate = scheduler(worker)
    if any(path.is_symlink() or (path.exists() and path.read_bytes() != data) for path, data in files):
        raise Failure('scheduler-conflict')
    # Revoke approval even if the system scheduler cannot be reached.
    worker.save({'version': 1, 'sources': {}})
    had_active_job = call(status)
    stopped = [call(cmd) for cmd in deactivate]  # Try both timer and service on Linux.
    if call(status) or (sys.platform == 'linux' and not stopped[0]) or (had_active_job and not all(stopped)):
        raise Failure('scheduler')
    for path, _ in files:
        path.unlink(missing_ok=True)
    worker.script.unlink(missing_ok=True)
    if sys.platform == 'linux' and not call(['/usr/bin/systemctl', '--user', 'daemon-reload']):
        raise Failure('scheduler')


def main(args):
    if sys.platform not in ('darwin', 'linux') or sys.version_info < (3, 9):
        raise Failure('unsupported')
    worker = Worker(Path.home())
    action, *params = args
    if action == 'status':
        return worker.status(*params)
    with worker.locked():
        if action == 'install':
            install(worker, params[0].encode())
        elif action == 'remove':
            remove(worker)
        elif action == 'enable':
            path, key, url, ref, connections = params
            directory = Path(connections) if connections else worker.home / '.config/herdr-app/taskboard/connections'
            worker.enable(Path(path), key, url, ref, directory)
        elif action == 'disable':
            state = worker.load()
            entry = state['sources'].get(digest(params))
            if entry is not None:
                entry.update(paused=True, next=None)
                worker.save(state)
        elif action == 'tick':
            worker.tick(int(time.time()))
            return {}
        else:
            raise Failure('action')
    return worker.status(params[0] if action in ('enable', 'disable') else None)


if __name__ == '__main__':
    try:
        print(json.dumps(main(sys.argv[1:])))
    except Failure as error:
        print(json.dumps({'error': str(error)}))
    except subprocess.SubprocessError:
        print('{"error":"scheduler"}')
    except Exception:
        print('{"error":"worker"}')
