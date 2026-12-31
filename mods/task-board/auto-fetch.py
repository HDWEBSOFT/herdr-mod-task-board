"""TaskBoard's opt-in, read-only Monday worker. No Herdr window is required."""
import contextlib
import hashlib
import http.client
import json
import os
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if os.name == 'posix':
    import fcntl

LABEL = 'dev.herdr.taskboard-autofetch'
WORKER_VERSION = 3
# The released v1 script has no version marker; do not replace an unknown script at that path.
V1_SCRIPT_SHA256 = 'e8b6ebc75ffc99a9dbd46f9f931d1a74f66f0627e0f97be7f78a2e506679b44e'
V2_SCRIPT_SHA256 = {
    '0ffa0775f9c9243fda49d46c0686bb719f4f0af5be7a7cfe261314f343834c2a',
    '61bc2a5fb962fc1c8cef679d1e5f3a62ba255c00289e56659e19441ed988cdae',
    '65f2ac4a2f59dffbbbc828a18e789ccab6f558e2eb49d7a82a5b94ea8e6b6f61',
    '4fe0093e1900b965e97743ae56ad1ed171b8f88088efb2d056f081f014551dda',
}
STATE_LIMIT = 4 << 20
STATUS_LIMIT = 1 << 20
DISMISSAL_LIMIT = 2000
LINKED_DETAIL_BUDGET = 1 << 20
SCRIPT_LIMIT = 256 << 10
SOURCE_LIMIT = 64
PAGE_LIMIT = 10
DETAIL_LIMIT = 50
SCAN_LIMIT = PAGE_LIMIT * DETAIL_LIMIT
RUN_HISTORY_LIMIT = 30
CURRENT_DETAILS_LIMIT = 2 * DETAIL_LIMIT
TEXT_CONTROLS = re.compile(r'[\x00-\x1f\x7f-\x9f\ud800-\udfff]')
SCRIPT_VERSION = re.compile(r'^WORKER_VERSION = ([0-9]{1,4})$', re.M)
BOARD = re.compile(r'https://([a-z0-9][a-z0-9-]*\.monday\.com)/boards/([1-9][0-9]{0,19})(?:/views/[1-9][0-9]{0,19})?/?', re.I | re.ASCII)
LINEAR_TEAM = re.compile(r'https://linear\.app/([a-z0-9][a-z0-9_-]{0,79})/team/([a-z0-9][a-z0-9_-]{0,39})/all/?', re.I | re.ASCII)
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I | re.ASCII)
SOURCE = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
REF = re.compile(r'env-[a-f0-9]{64}')
ITEM = re.compile(r'[1-9][0-9]{0,19}')
COLUMN = re.compile(r'[a-zA-Z0-9_-]{1,80}')
META = re.compile(r'[-*]\s+(\w[\w-]*)\s*:\s*(.+)', re.ASCII)
FIELDS = '''cursor items { id name updated_at column_values(types: [status, tags, dropdown]) {
  ... on StatusValue { id label }
  ... on TagsValue { tags { name } }
  ... on DropdownValue { values { label } }
} }'''
FIRST = ('query TaskBoardScan($ids: [ID!]!) { boards(ids: $ids) { id url hierarchy_type columns(types: [status]) { id title }'
         ' items_page(limit: 50) { ' + FIELDS + ' } } }')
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


def read_tasks(path):
    if not path.is_absolute() or path.name != '.tasks.md':
        raise Failure('invalid-source')
    # Repositories are not trusted. Never follow a task-file symlink.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as fp:
        if not stat.S_ISREG(os.fstat(fp.fileno()).st_mode):
            raise Failure('invalid-source')
        text = fp.read(1048577)
    if len(text) > 1048576:
        raise Failure('invalid-source')
    return text.decode('utf-8')


def project_meta(text):
    meta = {}
    for line in text.splitlines():
        line = line.strip()
        if re.match(r'^##\s+', line):
            break
        if m := META.fullmatch(line):
            meta[m[1]] = m[2].strip()
    return meta


def source(meta, key):
    if len(key) > 48 or not SOURCE.fullmatch(key):
        raise Failure('invalid-source')
    url = meta.get(f'suggest-source-{key}', '')
    ref = meta.get(f'suggest-connection-{key}', '')
    interval = meta.get(f'suggest-interval-{key}', '1h')
    if not (BOARD.fullmatch(url) or LINEAR_TEAM.fullmatch(url)) or not REF.fullmatch(ref) or not re.fullmatch(r'[1-9][0-9]{0,8}[mhd]', interval):
        raise Failure('invalid-source')
    seconds = int(interval[:-1]) * {'m': 60, 'h': 3600, 'd': 86400}[interval[-1]]
    filters = [[v.strip() for v in meta.get(f'suggest-{kind}-{key}', '').split(',') if v.strip()]
               for kind in ('statuses', 'labels')]
    column = meta.get(f'suggest-status-column-{key}', '') if BOARD.fullmatch(url) else ''
    if column and not COLUMN.fullmatch(column):
        raise Failure('invalid-source')
    return url, ref, seconds, filters, column


def linked_ids(text, url):
    linear = LINEAR_TEAM.fullmatch(url)
    if linear:
        workspace, team = linear.groups()
        prefix = f'https://linear.app/{workspace.lower()}/issue/'
    else:
        host, board_id = BOARD.fullmatch(url).groups()
        prefix = f'https://{host.lower()}/boards/{board_id}/pulses/'
    links = set()
    meta = None
    in_column = False
    for line in [*text.splitlines(), '']:
        if meta is not None:
            if m := META.fullmatch(line.strip()):
                meta[m[1]] = m[2].strip()
                continue
            ident = meta.get('remote-id', '')
            ref = re.split(r'[?#]', meta.get('remote-ref', ''), maxsplit=1)[0].rstrip('/').lower()
            if linear and meta.get('remote-provider') == 'linear':
                code = ref.removeprefix(prefix).split('/', 1)[0]
                if ref.startswith(prefix) and code == ident.lower() and re.fullmatch(re.escape(team.lower()) + r'-[0-9]+', code):
                    links.add(code.upper())
            if not linear and meta.get('remote-provider') == 'monday' and ITEM.fullmatch(ident) and ref == prefix + ident:
                links.add(ident)
        if re.match(r'^##\s+', line):
            in_column = True
        meta = {} if in_column and re.match(r'^###\s+\S', line) else None
    return links


def connection_entry(path, key, url, ref, connections):
    # Same reference as Source Setup: the path cannot be redirected by editing the connection record.
    try:
        record = json.loads(private_read(connections / (ref + '.json'), 8192, mask=0o022))
        value = record['environmentFile']
        env = Path(value)
        if (not env.is_absolute() or env.resolve().is_relative_to(path.parent.resolve())
                or 'env-' + digest([str(path), key, url, value]) != ref):
            raise Failure('connection')
        return env
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError) as exc:
        raise Failure('connection') from exc


def token_for(path, key, url, ref, connections, name="MONDAY_API_TOKEN"):
    try:
        data = private_read(connection_entry(path, key, url, ref, connections), 65536)
    except (OSError, ValueError) as exc:
        raise Failure('connection') from exc
    entries = re.findall(rf'(?m)^[ \t]*(?:export[ \t]+)?{name}[ \t]*=[ \t]*([^\r\n]*)', data)
    match = re.fullmatch(r'''(["']?)([A-Za-z0-9._~+/=-]+)\1[ \t]*(?:\#.*)?''', entries[0]) if len(entries) == 1 else None
    if not match:
        raise Failure('token')
    return match[2]


def request(token, query, variables):
    return graphql('api.monday.com', '/v2', token, query, variables, {'API-Version': '2026-10'})


def graphql(host, endpoint, token, query, variables, headers):
    conn = http.client.HTTPSConnection(host, timeout=8)
    try:
        conn.request('POST', endpoint, json.dumps({'query': query, 'variables': variables}), {
            'Authorization': token, 'Content-Type': 'application/json', **headers,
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
        codes = {error.get('extensions', {}).get('code') for error in result['errors']}
        if 'RATELIMITED' in codes:
            raise Failure('rate')
        if codes & {'AUTHENTICATION_ERROR', 'FORBIDDEN', 'UNAUTHENTICATED'}:
            raise Failure('auth')
        raise Failure('api')
    return result['data']


def linear_preview(path, key, url, ref, connections):
    team_link = LINEAR_TEAM.fullmatch(url)
    if not team_link or not SOURCE.fullmatch(key) or len(key) > 48 or not REF.fullmatch(ref):
        raise Failure('invalid-source')
    path = Path(path)

    def settings():
        meta = project_meta(read_tasks(path))
        if (meta.get(f'suggest-source-{key}'), meta.get(f'suggest-connection-{key}')) != (url, ref):
            raise Failure('approval-changed')
        return [[v.strip() for v in meta.get(f'suggest-{kind}-{key}', '').split(',') if v.strip()]
                for kind in ('statuses', 'labels')]

    filters = settings()
    token = token_for(path, key, url, ref, connections, 'LINEAR_API_KEY')

    def unchanged():
        if settings() != filters:
            raise Failure('config-changed')

    return linear_items(url, token, filters, unchanged, 3)


def linear_items(url, token, filters, unchanged, pages):
    workspace, team_key = LINEAR_TEAM.fullmatch(url).groups()
    statuses, labels = filters

    def request(query, variables):
        unchanged()
        return graphql('api.linear.app', '/graphql', token, query, variables, {})

    scope = request('''query TaskBoardLinearScope($key: String!) {
      organization { urlKey }
      teams(first: 2, filter: {key: {eqIgnoreCase: $key}}) { nodes { id key } }
    }''', {'key': team_key})
    if scope['organization']['urlKey'].lower() != workspace.lower():
        raise Failure('linear-workspace')
    teams = scope['teams']['nodes']
    if len(teams) != 1 or teams[0]['key'].lower() != team_key.lower() or not UUID.fullmatch(teams[0]['id']):
        raise Failure('linear-team')
    team = teams[0]['id']
    filters = {'team': {'id': {'eq': team}}}
    if statuses:
        filters['state'] = {'name': {'in': statuses}}
    if labels:
        filters['labels'] = {'some': {'name': {'in': labels}}}
    query = '''query TaskBoardLinearPreview($filter: IssueFilter!, $after: String) {
      issues(first: 25, after: $after, filter: $filter) {
        nodes { id identifier title url team { id } state { name } labels(first: 10) { nodes { name } } }
        pageInfo { hasNextPage endCursor }
      }
    }'''
    item_url = re.compile(rf'https://linear\.app/{re.escape(workspace)}/issue/([a-z0-9_-]+)(?:/[a-z0-9_.~%-]+)?/?', re.I | re.ASCII)

    def clean(value):
        return ' '.join(TEXT_CONTROLS.sub(' ', value.replace(token, '[redacted]')).split())[:220]

    items, cursors, seen = [], set(), set()
    after = None
    for _ in range(pages):
        page = request(query, {'filter': filters, 'after': after})['issues']
        if len(page['nodes']) > 25:
            raise Failure('api')
        for issue in page['nodes']:
            ident, link, code = issue['id'], issue['url'], issue['identifier']
            parsed = item_url.fullmatch(link)
            if (issue['team']['id'] != team or not UUID.fullmatch(ident) or ident.lower() in seen
                    or not parsed or parsed[1].lower() != code.lower() or token in link or token in ident
                    or not re.fullmatch(re.escape(team_key) + r'-[0-9]+', code, re.I | re.ASCII)):
                raise Failure('api')
            seen.add(ident.lower())
            status = issue['state']['name']
            if statuses and status not in statuses:
                raise Failure('api')
            items.append({'id': code.upper(), 'url': link, 'name': clean(issue['title']),
                          'status': clean(status), 'statuses': [clean(status)],
                          'labels': [clean(label['name']) for label in issue['labels']['nodes'][:10]]})
        more = page['pageInfo']['hasNextPage']
        if not more:
            break
        after = page['pageInfo']['endCursor']
        if not isinstance(after, str) or not after or len(after) > 4096 or after in cursors:
            raise Failure('api')
        cursors.add(after)
    unchanged()
    return {'items': items, 'more': more}


def snapshot(url, token, filters, column, approval, authorized):
    def clean(text):
        return ' '.join(TEXT_CONTROLS.sub(' ', text.replace(token, '[redacted]')).split())

    def display(text, limit=220):
        return text.encode()[:limit].decode('utf-8', 'ignore').rstrip()

    host, board_id = BOARD.fullmatch(url).groups()
    if token in url:
        raise Failure('board')
    authorized()
    boards = request(token, FIRST, {'ids': [board_id]})['boards']
    if len(boards) != 1 or boards[0]['id'] != board_id or boards[0]['url'].rstrip('/') != f'https://{host.lower()}/boards/{board_id}':
        raise Failure('board')
    board = boards[0]
    if board['hierarchy_type'] != 'classic':
        raise Failure('board-type')
    columns = {c['id']: display(clean(c['title']), 120) for c in board['columns']
               if COLUMN.fullmatch(c['id']) and token not in c['id']}
    primary = column if column in columns else None
    if not column and len(board['columns']) == len(columns) == 1:
        primary = next(iter(columns))
    column_choices = [{'id': ident, 'title': columns[ident]} for ident in
                      sorted(columns, key=lambda ident: ident != primary)[:DETAIL_LIMIT]]
    page = board['items_page']
    cursors, matches, rows = set(), {}, {}
    statuses, labels = (set(values) for values in filters)
    for index in range(PAGE_LIMIT):
        items = page.get('items')
        if not isinstance(items, list) or len(items) > DETAIL_LIMIT or 'cursor' not in page:
            raise Failure('incomplete')
        for item in items:
            ident = item['id']
            if not ITEM.fullmatch(ident) or token in ident or ident in rows:
                raise Failure('incomplete')
            cols = item['column_values']
            item_statuses = {' '.join(c['label'].split()) for c in cols if c.get('label')}
            item_labels = {' '.join(e['name'].split()) for c in cols for e in c.get('tags', [])}
            item_labels.update(' '.join(e['label'].split()) for c in cols for e in c.get('values', []))
            item_name = item['name']
            item_title = clean(item_name)
            by_column = {c['id']: clean(c['label']) for c in cols if c.get('label')}
            rows[ident] = {'id': ident, 'name': display(item_title), 'status': display(by_column.get(primary, '')) or None,
                           'fingerprint': digest([approval, ident, item_title, sorted(by_column.items()),
                                                  sorted({clean(label) for label in item_labels})])}
            if (not statuses or statuses & item_statuses) and (not labels or labels & item_labels):
                # Keep the v1 delta digest. Dismiss uses the separate digest above, without updated_at.
                matches[ident] = digest([item_name.replace(token, '[redacted]'), item['updated_at'], sorted(item_statuses), sorted(item_labels)])
        cursor = page['cursor']
        if cursor is None:
            return matches, rows, column_choices, primary
        if index == PAGE_LIMIT - 1 or not isinstance(cursor, str) or not cursor or len(cursor) > 8192 or cursor in cursors:
            raise Failure('incomplete')
        cursors.add(cursor)
        authorized()
        page = request(token, NEXT, {'cursor': cursor})['next_items_page']
    raise Failure('incomplete')


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


def approved(entry, meta):
    path = Path(entry['path'])
    try:
        config = source(meta, entry['key'])
        if str(path.parent.resolve()) == entry['repo'] and config[:2] == (entry['url'], entry['ref']):
            return config
    except (OSError, ValueError, Failure):
        pass
    raise Failure('approval-changed')


def read_projection(path):
    try:
        return read_tasks(Path(path))
    except (OSError, ValueError, Failure):
        return ''


def review_current(entry, config):
    # A v1 scheduler can update success/baseline without updating the review projection.
    return (entry.get('reviewAt') is not None and entry.get('reviewAt') == entry.get('success')
            and entry.get('filters') == digest(config[3]))


def pending_ids(entry):
    decisions = entry.get('dismissals', {})
    return [ident for ident in entry['baseline'] if not decisions.get(ident)]


def linked_snapshot(entry, row, config):
    return dict(row, stale=bool(entry.get('error')) or row['syncedAt'] != entry['success']
                           or entry.get('reviewColumn') != config[4] or not review_current(entry, config))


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
            state = json.loads(private_read(self.state, STATE_LIMIT))
        except FileNotFoundError:
            return {'version': 1, 'sources': {}}
        if state.get('version') != 1 or not isinstance(state.get('sources'), dict):
            raise Failure('state')
        return state

    def save(self, state):
        entries = sorted(state['sources'].values(), key=lambda e: e.get('success') or 0)
        for entry in entries:
            if 'matchHistory' in entry:
                retained = {str(run['at']) for run in entry.get('history', []) if 'matched' in run}
                entry['matchHistory'] = {at: detail for at, detail in entry['matchHistory'].items() if at in retained}
        data = json_bytes(state)
        if len(data) <= STATE_LIMIT:
            atomic(self.state, data)
            return
        # A few large linked boards must not displace live review rows for every other source.
        linked = [entry for entry in entries if entry.get('linked')]
        linked_size = sum(len(json_bytes(entry)) - len(json_bytes({k: v for k, v in entry.items() if k != 'linked'}))
                          for entry in linked)
        for entry in linked:
            if linked_size <= LINKED_DETAIL_BUDGET:
                break
            before = len(json_bytes(entry))
            entry.pop('linked')
            linked_size -= before - len(json_bytes(entry))
        data = json_bytes(state)
        if len(data) > STATE_LIMIT:
            # Keep approvals, baseline hashes, decisions and run totals; evict oldest evidence first.
            evidence = [(int(at), entry['matchHistory'], at) for entry in entries for at in entry.get('matchHistory', {})]
            data_size = len(data)
            for _, history, at in sorted(evidence, key=lambda e: e[0]):
                before = len(json_bytes(history))
                history.pop(at)
                data_size -= before - len(json_bytes(history))
                if data_size <= STATE_LIMIT:
                    break
            # Reclaim optional rows from older sources before the latest scan's detail.
            for entry in entries:
                for field in ('linked', 'statusColumns', 'suggestions'):
                    if data_size <= STATE_LIMIT:
                        break
                    before = len(json_bytes(entry))
                    entry.pop(field, None)
                    data_size -= before - len(json_bytes(entry))
                if data_size <= STATE_LIMIT:
                    break
            data = json_bytes(state)
        if len(data) > STATE_LIMIT:
            raise Failure('state-limit')
        atomic(self.state, data)

    def worker_version(self):
        try:
            code = private_read(self.script, SCRIPT_LIMIT, mask=0o022)
        except (OSError, ValueError, Failure):
            return None
        marker = SCRIPT_VERSION.search(code)
        if marker:
            return int(marker[1])
        return 1 if hashlib.sha256(code.encode()).hexdigest() == V1_SCRIPT_SHA256 else None

    def upgrade(self, code):
        data = code.encode()
        marker = SCRIPT_VERSION.search(code)
        if not marker or int(marker[1]) != WORKER_VERSION or len(data) > SCRIPT_LIMIT:
            raise Failure('worker-upgrade')
        try:
            installed_code = private_read(self.script, SCRIPT_LIMIT, mask=0o022)
            if installed_code == code:
                return
            compile(code, str(self.script), 'exec')
        except (OSError, ValueError, SyntaxError, Failure) as exc:
            raise Failure('worker-upgrade') from exc
        if hashlib.sha256(installed_code.encode()).hexdigest() not in V2_SCRIPT_SHA256 | {V1_SCRIPT_SHA256}:
            raise Failure('worker-upgrade')
        self.load()  # Check state can be read before changing the script the scheduler runs.
        atomic(self.script, data)

    def enable(self, path, key, expected_url, expected_ref, connections):
        if not self.script.is_file() or not scheduler_active(self):
            raise Failure('not-installed')
        if LINEAR_TEAM.fullmatch(expected_url) and self.worker_version() != WORKER_VERSION:
            raise Failure('worker-upgrade')
        state, entry = self.source_entry(path, key, expected_url, expected_ref, connections)
        if entry.get('next') is not None and not entry.get('paused'):
            return
        entry.pop('paused', None)
        if entry.get('error') == 'approval-changed':
            entry.update(error=None, reviewAt=None)
        entry['next'] = int(time.time())
        self.save(state)

    def source_entry(self, path, key, expected_url, expected_ref, connections, manual=False):
        url, ref, *_ = source(project_meta(read_tasks(path)), key)
        if (url, ref) != (expected_url, expected_ref) or not connections.is_absolute():
            raise Failure('approval-changed')
        state = self.load()
        ident = digest([str(path), key])
        if len(state['sources']) >= SOURCE_LIMIT and ident not in state['sources']:
            raise Failure('source-limit')
        previous = state['sources'].get(ident, {})
        identity = {'path': str(path), 'key': key, 'url': url, 'ref': ref,
                    'repo': str(path.parent.resolve()), 'connections': str(connections)}
        if all(previous.get(k) == v for k, v in identity.items()):
            entry = previous
        else:
            if manual and previous.get('next') is not None:
                raise Failure('approval-changed')
            entry = {**identity, 'history': previous.get('history', []), 'matchHistory': previous.get('matchHistory', {})}
        state['sources'][ident] = entry
        return state, entry

    def check(self):
        if not self.script.is_file():
            raise Failure('not-installed')
        code = private_read(self.script, SCRIPT_LIMIT, mask=0o022)
        if not self.worker_version():
            raise Failure('worker-upgrade')
        try:
            compile(code, str(self.script), 'exec')
            self.load()
        except (OSError, ValueError, SyntaxError, AttributeError, Failure) as exc:
            raise Failure('worker-check') from exc
        if not scheduler_active(self):
            raise Failure('scheduler')

    def run_now(self, path, key, url, ref, connections, now):
        state, entry = self.source_entry(Path(path), key, url, ref, connections, manual=True)
        self.scan(state, entry, now, 'manual')

    def tick(self, now):
        state = self.load()
        state['heartbeat'] = now
        self.save(state)
        # Keep a tick bounded even if one board is slow. Oldest due source goes first.
        due = sorted((e for e in state['sources'].values() if e.get('next') is not None and e['next'] <= now),
                     key=lambda e: e['next'])
        if not due:
            return
        self.scan(state, due[0], now, 'automatic')

    def scan(self, state, entry, now, trigger):
        path, key = Path(entry['path']), entry['key']
        # A pause/resume can start two attempts in the same second; do not overwrite run evidence.
        while any(run['at'] == now for run in entry.get('history', [])):
            now += 1
        entry['attempt'] = now
        run = {'at': now, 'trigger': trigger}
        interval = 3600
        try:
            def read_approved():
                try:
                    text = read_tasks(path)
                except (OSError, ValueError, Failure) as exc:
                    raise Failure('approval-changed') from exc
                return text, approved(entry, project_meta(text))

            _, config = read_approved()
            url, ref, interval, filters, column = config
            connections = Path(entry['connections'])
            linear = LINEAR_TEAM.fullmatch(url)
            token = token_for(path, key, url, ref, connections, 'LINEAR_API_KEY' if linear else 'MONDAY_API_TOKEN')

            def unchanged():
                text, latest = read_approved()
                if latest != config:
                    raise Failure('config-changed')
                # Recheck the connection record without carrying secret material into state.
                connection_entry(path, key, url, ref, connections)
                return text
            binding = [str(path), key, url, ref, entry['repo'], entry['connections']]
            if linear:
                result = linear_items(url, token, filters, unchanged, PAGE_LIMIT)
                if result['more']:
                    raise Failure('incomplete')
                rows = {}
                current = {}
                for item in result['items']:
                    ident = item['id']
                    fp = digest([binding, ident, item['name'], item['status'], sorted(item['labels'])])
                    rows[ident] = dict(item, fingerprint=fp)
                    current[ident] = fp
                columns, primary = [], None
            else:
                current, rows, columns, primary = snapshot(url, token, filters, column, binding, unchanged)
            links = linked_ids(unchanged(), url)
            filter_hash = digest(filters)
            previous = entry.get('baseline') if entry.get('filters') == filter_hash else None
            counts = dict(scanned=len(rows), matched=len(current), unmatched=len(rows) - len(current),
                          new=None if previous is None else len(current.keys() - previous.keys()),
                          changed=None if previous is None else sum(i in previous and previous[i] != value for i, value in current.items()),
                          removed=None if previous is None else len(previous.keys() - current.keys()))
            decisions = entry.get('dismissals', {}).copy()
            for ident, fingerprint in list(decisions.items()):
                if ident not in rows:
                    decisions.pop(ident)
                elif fingerprint and rows[ident]['fingerprint'] != fingerprint:
                    decisions[ident] = None
            # Keep a spare page for local dismiss/undo; link and decision state must not change history.
            candidates = sorted(current, key=lambda i: (bool(decisions.get(i)), i in links, i not in decisions,
                                                         previous is not None and i in previous))
            suggestions = [dict(rows[i], syncedAt=now, reason='changed' if i in decisions and not decisions[i] else None)
                           for i in candidates[:CURRENT_DETAILS_LIMIT]]
            cached = {row['id'] for row in suggestions}
            recently_dismissed = [i for i in entry.get('recentDismissals', []) if decisions.get(i)]
            suggestions.extend(dict(rows[i], syncedAt=now, reason=None) for i in recently_dismissed
                               if i not in cached and i in current)
            linked = {i: dict(id=i, name=rows[i]['name'], status=rows[i]['status'], syncedAt=now) for i in rows if i in links}
            linked.update((i, row) for i, row in entry.get('linked', {}).items() if i in links and i not in rows)
            entry.update(baseline=current, filters=filter_hash, success=now, error=None, reviewAt=now,
                         reviewColumn=column, statusColumns=columns, statusColumn=primary, suggestions=suggestions,
                         linked=dict(list(linked.items())[:SCAN_LIMIT]), dismissals=decisions, recentDismissals=recently_dismissed,
                         **counts)
            entry.setdefault('matchHistory', {})[str(now)] = {'url': url, 'ids': list(current)[:DETAIL_LIMIT]}
            run.update(outcome='baseline' if previous is None else 'success', **counts)
        except Failure as exc:
            entry['error'] = str(exc)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
            entry['error'] = 'api'
        except Exception:
            entry['error'] = 'api'
        if entry['error']:
            run.update(outcome='incomplete' if entry['error'] == 'incomplete' else 'error', error=entry['error'])
        entry['history'] = [run, *entry.get('history', [])][:RUN_HISTORY_LIMIT]
        if entry['error'] == 'approval-changed':
            entry['next'] = None
        elif trigger == 'automatic':
            entry['next'] = now + max(interval, 900 if entry['error'] == 'rate' else 60)
        try:
            self.save(state)
        except Failure as exc:
            if str(exc) != 'state-limit':
                raise
            state = self.load()
            entry = state['sources'].get(digest([str(path), key]))
            if entry is None:
                raise
            error = {'at': now, 'trigger': trigger, 'outcome': 'error', 'error': 'state-limit'}
            if trigger == 'automatic':
                entry['next'] = now + max(interval, 60)
            entry.update(attempt=now, error='state-limit',
                         history=[error, *entry.get('history', [])][:RUN_HISTORY_LIMIT])
            self.save(state)

    def status(self, path=None, key=None):
        state = self.load()
        installed = self.script.is_file()
        active = installed and scheduler_active(self)
        result = {'installed': installed, 'active': active, 'heartbeat': state.get('heartbeat') if active else None,
                  'workerVersion': self.worker_version(), 'sources': {}}
        entries = [e for e in state['sources'].values() if e['path'] == path and (key is None or e['key'] == key)]
        if not entries:
            return result
        text = read_projection(path)
        meta = project_meta(text)
        for entry in entries:
            data = {k: entry.get(k) for k in ('attempt', 'success', 'next', 'error', 'new', 'changed', 'removed', 'scanned',
                                             'matched', 'unmatched', 'paused', 'history', 'suggestions', 'url', 'ref')}
            data.update(linked=None, statusColumns=None, statusColumn=None, suggestionsLimited=False)
            try:
                config = approved(entry, meta)
            except Failure:
                data.update(error='approval-changed', matched=None, unmatched=None, suggestions=None)
            else:
                links = linked_ids(text, entry['url'])
                linked = entry.get('linked')
                if linked is not None:
                    data['linked'] = {i: linked_snapshot(entry, row, config) for i, row in linked.items() if i in links}
                if entry.get('reviewAt') == entry.get('success'):
                    data['statusColumns'] = entry.get('statusColumns')
                    if entry.get('reviewColumn') == config[4]:
                        data['statusColumn'] = entry.get('statusColumn')
                if review_current(entry, config):
                    if entry.get('reviewColumn') != config[4]:
                        data['suggestions'] = None
                    else:
                        decisions = entry.get('dismissals', {})
                        rows = [row for row in (entry.get('suggestions') or []) if not decisions.get(row['id'])]
                        rows.sort(key=lambda row: row['id'] in links)
                        rows = rows[:DETAIL_LIMIT]
                        data.update(suggestions=rows, suggestionsLimited=len(pending_ids(entry)) > len(rows))
                elif 'reviewAt' in entry or entry.get('filters') != digest(config[3]) or config[4]:
                    data.update(matched=None, unmatched=None, suggestions=None)
            result['sources'][entry['key']] = data
        excess = len(json_bytes(result)) + 1 - STATUS_LIMIT
        if excess > 0:
            result['detailsLimited'] = True
            excess += len(',"detailsLimited":true')
            # Keep source summaries and usable details; a one-source retry can load omitted rows.
            for field in ('linked', 'suggestions', 'statusColumns'):
                for data in result['sources'].values():
                    if data[field] is not None:
                        excess -= len(json_bytes(data[field])) - len('null')
                        data[field] = None
                        if field == 'suggestions' and data['matched']:
                            data['suggestionsLimited'] = True
                    if excess <= 0:
                        return result
        return result

    def inbox(self, path):
        entries = [e for e in self.load()['sources'].values() if e['path'] == path]
        sources = {}
        if entries:
            meta = project_meta(read_projection(path))
            for entry in entries:
                data = {k: entry.get(k) for k in ('url', 'ref', 'success', 'error', 'paused', 'next')}
                data.update(matched=None, ids=None)
                try:
                    config = approved(entry, meta)
                except Failure:
                    data['error'] = 'approval-changed'
                else:
                    if review_current(entry, config):
                        data.update(matched=entry['matched'], ids=pending_ids(entry))
                    elif 'reviewAt' not in entry and entry.get('success') and entry.get('filters') == digest(config[3]) and not config[4]:
                        rows = entry.get('suggestions') or []
                        data['ids'] = [row['id'] for row in rows if row['id'] in entry.get('baseline', {})]
                sources[entry['key']] = data
        return {'workerVersion': self.worker_version(), 'sources': sources}

    def matches(self, path, key, at):
        entry = self.load()['sources'].get(digest([path, key]), {})
        run = next((r for r in entry.get('history', []) if str(r['at']) == at), {})
        detail = entry.get('matchHistory', {}).get(at, {}) if 'matched' in run else {}
        return {'matches': detail.get('ids'), 'matched': run.get('matched'), 'url': detail.get('url')}

    def linked(self, path, ref, ident):
        entries = [e for e in self.load()['sources'].values() if e['path'] == path and ident in e.get('linked', {})]
        if not ITEM.fullmatch(ident) or not entries:
            return {'item': None, 'stale': True}
        ref = re.split(r'[?#]', ref, maxsplit=1)[0].rstrip('/').lower()
        text = read_projection(path)
        meta = project_meta(text)
        items = []
        for entry in entries:
            board_match = BOARD.fullmatch(entry['url'])
            if not board_match:
                continue
            host, board = board_match.groups()
            if ref != f'https://{host.lower()}/boards/{board}/pulses/{ident}' or ident not in linked_ids(text, entry['url']):
                continue
            try:
                config = approved(entry, meta)
            except Failure:
                continue
            items.append(linked_snapshot(entry, entry['linked'][ident], config))
        item = max(items, key=lambda row: (row['syncedAt'], not row['stale']), default=None)
        return {'item': item, 'stale': item is None or item['stale']}

    def decide(self, path, key, ident, fingerprint, undo):
        if not re.fullmatch(r'[a-f0-9]{64}', fingerprint):
            raise Failure('stale-suggestion')
        state = self.load()
        entry = state['sources'].get(digest([path, key]))
        if entry is None:
            raise Failure('stale-suggestion')
        try:
            config = approved(entry, project_meta(read_projection(path)))
        except Failure as exc:
            raise Failure('stale-suggestion') from exc
        decisions = entry.setdefault('dismissals', {})
        rows = entry.get('suggestions', [])
        row = next((r for r in rows if r['id'] == ident and r.get('fingerprint') == fingerprint), None)
        recent = [i for i in entry.get('recentDismissals', []) if i != ident]
        if undo:
            if decisions.get(ident) != fingerprint:
                raise Failure('stale-suggestion')
            del decisions[ident]
            if row is not None:
                entry['suggestions'] = [row, *(r for r in rows if r is not row)]
        else:
            if not review_current(entry, config) or entry.get('reviewColumn') != config[4] or row is None:
                raise Failure('stale-suggestion')
            if decisions.get(ident) == fingerprint:
                return
            if ident not in decisions and sum(sum(bool(value) for value in e.get('dismissals', {}).values())
                                              for e in state['sources'].values()) >= DISMISSAL_LIMIT:
                raise Failure('dismissal-limit')
            decisions[ident] = fingerprint
            recent.insert(0, ident)
        entry['recentDismissals'] = recent[:DETAIL_LIMIT]
        self.save(state)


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
    if action == 'linear-preview':
        path, key, url, ref, directory = params
        connections = Path(directory) if directory else worker.home / '.config/herdr-app/taskboard/connections'
        return linear_preview(path, key, url, ref, connections)
    if action == 'status':
        return worker.status(*params)
    if action == 'inbox':
        return worker.inbox(*params)
    if action == 'matches':
        return worker.matches(*params)
    if action == 'linked':
        return worker.linked(*params)
    with worker.locked():
        if action == 'install':
            install(worker, params[0].encode())
        elif action == 'upgrade':
            worker.upgrade(*params)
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
        elif action in ('dismiss', 'undo'):
            worker.decide(*params, undo=action == 'undo')
            return {}
        elif action == 'check-worker':
            worker.check()
        elif action == 'run-now':
            path, key, url, ref, connections = params
            directory = Path(connections) if connections else worker.home / '.config/herdr-app/taskboard/connections'
            worker.run_now(path, key, url, ref, directory, now=int(time.time()))
        elif action == 'tick':
            worker.tick(int(time.time()))
            return {}
        else:
            raise Failure('action')
    return worker.status(params[0] if action in ('enable', 'disable', 'run-now') else None)


if __name__ == '__main__':
    try:
        sys.stdout.buffer.write(json_bytes(main(sys.argv[1:])) + b'\n')
    except Failure as error:
        print(json.dumps({'error': str(error)}))
    except subprocess.SubprocessError:
        print('{"error":"scheduler"}')
    except Exception:
        print('{"error":"worker"}')
