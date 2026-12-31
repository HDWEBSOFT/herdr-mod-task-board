import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('worker', Path(__file__).resolve().parents[1] / 'mods/task-board/auto-fetch.py')
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
URL = 'https://fixture.monday.com/boards/1'
TOKEN = 'fictional-token'


def item(ident='1', name='Fixture', status='Ready', *, updated_at='2026-12-30', extra=()):
    return {'id': ident, 'name': name, 'updated_at': updated_at,
            'column_values': [{'id': 'status', 'label': status}, *extra]}


def first(*items, cursor=None, columns=None, url=URL):
    return {'boards': [{'id': url.rsplit('/', 1)[-1], 'url': url, 'hierarchy_type': 'classic',
                        'columns': [{'id': 'status', 'title': 'Status'}] if columns is None else columns,
                        'items_page': {'items': list(items), 'cursor': cursor}}]}


def link(ident, url=URL):
    return f'- remote-provider: monday\n- remote-id: {ident}\n- remote-ref: {url}/pulses/{ident}\n'


class WorkerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / 'repo'
        self.repo.mkdir()
        self.tasks = self.repo / '.tasks.md'
        self.env = self.home / 'fake.env'
        self.env.write_text(f'MONDAY_API_TOKEN={TOKEN}\n')
        self.env.chmod(0o600)
        self.conn = self.home / 'connections'
        self.conn.mkdir()
        self.ref = 'env-' + w.digest([str(self.tasks), 'test', URL, str(self.env)])
        w.atomic(self.conn / (self.ref + '.json'), json.dumps({'environmentFile': str(self.env)}).encode())
        self.text = f'# Tasks\n- suggest-source-test: {URL}\n- suggest-connection-test: {self.ref}\n- suggest-statuses-test: Ready\n## Doing\n### Keep intact\n'
        self.tasks.write_text(self.text)
        self.worker = w.Worker(self.home)
        self.worker.root.mkdir(mode=0o700, parents=True)
        self.now = 100
        self.request_patch = patch.object(w, 'request')
        self.transport = self.request_patch.start()
        self.addCleanup(self.request_patch.stop)
        scheduler_patch = patch.object(w, 'scheduler_active', return_value=True)
        self.scheduler_probe = scheduler_patch.start()
        self.addCleanup(scheduler_patch.stop)

    def cli(self, action, *args):
        with patch.object(w.Path, 'home', return_value=self.home):
            return w.main([action, str(self.tasks), *args])

    def status(self):
        return self.cli('status', 'test')['sources']['test']

    def enable(self):
        self.worker.script.touch()
        with patch.object(w, 'scheduler_active', return_value=True), patch.object(w.time, 'time', return_value=self.now):
            self.worker.enable(self.tasks, 'test', URL, self.ref, self.conn)

    def entry(self):
        return next(iter(self.worker.load()['sources'].values()))

    def tick(self):
        with self.worker.locked():
            self.worker.tick(self.now)
        self.now += 3600

    def test_no_approval_no_network_or_token_read(self):
        with patch.object(w, 'token_for') as secret:
            self.tick()
        secret.assert_not_called()
        self.transport.assert_not_called()
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_enable_checks_current_approval_without_fetch(self):
        self.worker.script.touch()
        with patch.object(w, 'scheduler_active', return_value=True):
            with self.assertRaisesRegex(w.Failure, 'approval-changed'):
                self.worker.enable(self.tasks, 'test', URL + '2', self.ref, self.conn)
        self.assertFalse(self.worker.load()['sources'])
        self.enable()
        self.transport.assert_not_called()

    def test_baseline_pagination_and_changes(self):
        self.enable()
        self.transport.side_effect = [first(item(), cursor='cursor'), {'next_items_page': {'items': [item('2', status='Other')], 'cursor': None}},
                                      first(item(name='Edited'), item('3')), first(item(name='Edited'), item('3')), first()]
        self.tick()
        self.assertEqual(self.entry()['scanned'], 2)
        self.assertIsNone(self.entry()['new'])
        self.assertIn('next_items_page', self.transport.call_args.args[1])
        self.tick()
        self.assertEqual([self.entry()[k] for k in ('new', 'changed', 'removed')], [1, 1, 0])
        self.tick()
        self.assertEqual([self.entry()[k] for k in ('new', 'changed', 'removed')], [0, 0, 0])
        self.tick()
        self.assertEqual(self.entry()['removed'], 2)
        self.assertNotIn('Edited', self.worker.state.read_text())
        self.assertNotIn(TOKEN, self.worker.state.read_text())
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_incomplete_or_rate_limited_scan_preserves_baseline(self):
        self.enable()
        self.transport.side_effect = [first(item()), first(item(name='Edited'), cursor='x'), w.Failure('rate'),
                                      first(cursor='y'), {'next_items_page': {'cursor': 'y', 'items': []}},
                                      first(item(), cursor='duplicate'), {'next_items_page': {'cursor': None, 'items': [item()]}},
                                      first(cursor='missing'), {'next_items_page': {'items': []}}]
        self.tick()
        old = self.entry()
        for error in ('rate', 'incomplete', 'incomplete', 'incomplete'):
            self.tick()
            failed = self.entry()
            self.assertEqual(failed['error'], error)
            self.assertNotIn('matched', failed['history'][0])
            for key in ('baseline', 'success', 'matched', 'unmatched', 'suggestions', 'matchHistory'):
                self.assertEqual(failed[key], old[key])
            self.assertEqual(self.cli('inbox')['sources']['test']['ids'], ['1'])

    def test_inbox_counts_and_history_evidence_across_five_pages_and_multiple_sources(self):
        key = 'second'
        ref = 'env-' + w.digest([str(self.tasks), key, URL, str(self.env)])
        w.atomic(self.conn / (ref + '.json'), json.dumps({'environmentFile': str(self.env)}).encode())
        text = self.text.replace('## Doing', f'- suggest-source-{key}: {URL}\n- suggest-connection-{key}: {ref}\n'
                                 f'- suggest-labels-{key}: backend\n## Doing')
        self.tasks.write_text(text)
        self.enable()
        with patch.object(w.time, 'time', return_value=self.now):
            self.worker.enable(self.tasks, key, URL, ref, self.conn)
        rows = [item(str(i), name='Confidential fixture', status='Ready' if i <= 14 else 'Other') for i in range(1, 210)]
        pages = [{'items': rows[i:i+50], 'cursor': str(i+50) if i+50 < len(rows) else None} for i in range(0, len(rows), 50)]
        self.transport.side_effect = [first(*pages[0]['items'], cursor=pages[0]['cursor']),
                                      *({'next_items_page': page} for page in pages[1:]),
                                      first(item(extra=[{'tags': [{'name': 'frontend'}]}]))]
        self.tick()
        self.tick()
        self.transport.reset_mock(side_effect=True)
        self.scheduler_probe.reset_mock()
        with patch.object(w, 'token_for') as secret:
            inbox = self.cli('inbox')
            evidence = self.cli('matches', 'test', '100')
            matches = [str(i) for i in range(1, 15)]
            self.assertEqual(inbox['sources']['test']['ids'], matches)
            self.assertEqual(inbox['sources'][key]['ids'], [])
            self.assertEqual(evidence, {'matched': 14, 'matches': matches, 'url': URL})
            self.assertNotIn('Confidential fixture', json.dumps(inbox))
            self.assertNotIn('Confidential fixture', json.dumps(evidence))
            self.scheduler_probe.assert_not_called()
            secret.assert_not_called()
        self.transport.assert_not_called()
        baseline = self.status()['history'][0]
        self.assertEqual([baseline[k] for k in ('scanned', 'matched', 'unmatched', 'new', 'outcome')],
                         [209, 14, 195, None, 'baseline'])
        self.assertNotIn('matches', baseline)
        self.assertEqual(self.tasks.read_text(), text)

    def test_dismiss_undo_pause_and_meaningful_changes(self):
        self.enable()
        labels = [{'tags': [{'name': 'backend'}, {'name': 'bug'}]}]
        self.transport.side_effect = [first(item(name=f'Title\n{TOKEN}', extra=labels)),
                                      first(item(name=f'Title\t{TOKEN}', updated_at='2026-12-31',
                                                 extra=[{'tags': list(reversed(labels[0]['tags']))}])),
                                      first(item(name='Changed', extra=labels)),
                                      first(item(name='Changed', extra=[{'tags': [{'name': 'frontend'}]}]))]
        self.tick()
        row, = self.status()['suggestions']
        self.assertEqual(row['name'], 'Title [redacted]')
        self.assertEqual(row['syncedAt'], 100)
        self.cli('dismiss', 'test', '1', row['fingerprint'])
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], [])
        self.assertEqual(self.status()['suggestions'], [])
        self.assertEqual(self.cli('matches', 'test', '100')['matches'], ['1'])
        self.cli('undo', 'test', '1', row['fingerprint'])
        self.assertEqual(self.status()['suggestions'], [row])
        self.cli('dismiss', 'test', '1', row['fingerprint'])
        self.cli('disable', 'test')
        self.tick()
        self.enable()
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], [])
        self.tick()
        self.assertEqual(self.entry()['changed'], 1)
        self.assertEqual(self.status()['suggestions'], [])
        self.tick()
        changed, = self.status()['suggestions']
        self.assertEqual(changed['reason'], 'changed')
        self.assertNotEqual(changed['fingerprint'], row['fingerprint'])
        for action in ('undo', 'dismiss'):
            with self.assertRaisesRegex(w.Failure, 'stale-suggestion'):
                self.cli(action, 'test', '1', row['fingerprint'])
        self.cli('dismiss', 'test', '1', changed['fingerprint'])
        self.tick()
        changed_again, = self.status()['suggestions']
        self.assertEqual(changed_again['reason'], 'changed')
        self.assertNotEqual(changed_again['fingerprint'], changed['fingerprint'])
        self.assertEqual(self.transport.call_count, 4)
        self.assertNotIn(TOKEN, self.worker.state.read_text())
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_dismissal_cannot_follow_changed_source_or_connection(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        old, = self.status()['suggestions']
        self.cli('dismiss', 'test', '1', old['fingerprint'])
        # Same project/item ID but a new connection to a different board.
        url = URL + '2'
        ref = 'env-' + w.digest([str(self.tasks), 'test', url, str(self.env)])
        w.atomic(self.conn / (ref + '.json'), json.dumps({'environmentFile': str(self.env)}).encode())
        self.tasks.write_text(self.text.replace(URL, url).replace(self.ref, ref))
        self.assertIsNone(self.cli('inbox')['sources']['test']['ids'])
        with self.assertRaisesRegex(w.Failure, 'stale-suggestion'):
            self.cli('undo', 'test', '1', old['fingerprint'])
        with patch.object(w.time, 'time', return_value=self.now):
            self.worker.enable(self.tasks, 'test', url, ref, self.conn)
        self.transport.return_value = first(item(), url=url)
        self.tick()
        new, = self.status()['suggestions']
        self.assertIsNone(new['reason'])
        self.assertEqual(self.cli('matches', 'test', '100')['url'], URL)
        self.assertNotEqual(new['fingerprint'], old['fingerprint'])
        with self.assertRaisesRegex(w.Failure, 'stale-suggestion'):
            self.cli('dismiss', 'test', '1', old['fingerprint'])

    def test_filter_change_requires_new_counts_but_keeps_dismissal(self):
        self.enable()
        ready = first(item())
        self.transport.return_value = ready
        self.tick()
        row, = self.status()['suggestions']
        self.cli('dismiss', 'test', '1', row['fingerprint'])
        self.tasks.write_text(self.text.replace('test: Ready', 'test: Other'))
        self.assertIsNone(self.cli('inbox')['sources']['test']['ids'])
        self.tick()
        self.assertEqual(self.entry()['matched'], 0)
        self.tasks.write_text(self.text)
        self.tick()
        self.assertEqual(self.entry()['matched'], 1)
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], [])
        self.transport.return_value = first(item(status='Other'))
        self.tick()
        self.assertEqual(self.status()['matched'], 0)
        self.transport.return_value = ready
        self.tick()
        self.assertEqual(self.status()['suggestions'][0]['reason'], 'changed')

    def test_linked_snapshot_reads_outside_filter_and_marks_last_good_stale(self):
        self.enable()
        text = self.text + link('3') + '\n### Legacy\n- ref: ' + URL + '/pulses/4\n' + '\n### Wrong board\n' + link('5', URL + '2')
        self.tasks.write_bytes(text.replace('\n', '\r\n').encode())
        saved = self.tasks.read_bytes()
        ref = URL + '/pulses/3'
        self.transport.side_effect = [first(item('3'), item('4'), item('5')), first(item('3', 'Renamed\nitem', 'Done')),
                                      first(cursor='incomplete'), w.Failure('api'), first()]
        self.tick()
        self.tick()
        off_filter = self.cli('linked', ref, '3')
        self.assertEqual(off_filter, {'item': {'id': '3', 'name': 'Renamed item', 'status': 'Done',
                                              'syncedAt': 3700, 'stale': False}, 'stale': False})
        self.assertEqual(self.status()['linked'], {'3': off_filter['item']})
        self.assertEqual(self.status()['suggestions'], [])
        self.assertEqual(self.entry()['matched'], 0)
        self.assertIsNone(self.cli('linked', URL + '/pulses/4', '4')['item'])
        self.assertIsNone(self.cli('linked', URL + '/pulses/5', '5')['item'])
        for _ in range(2):
            self.tick()
            self.assertEqual(self.cli('linked', ref, '3'), {'item': dict(off_filter['item'], stale=True), 'stale': True})
        self.assertEqual(self.tasks.read_bytes(), saved)

    def test_selects_status_by_column_id_without_changing_filter(self):
        self.enable()
        columns = [{'id': 'status', 'title': 'Task status'}, {'id': 'review', 'title': f'Review {TOKEN}'}]
        row = item(extra=[{'id': 'review', 'label': 'Reviewed'}])
        self.transport.return_value = first(row, columns=columns)
        self.tick()
        self.assertIsNone(self.status()['suggestions'][0]['status'])
        self.assertEqual(self.status()['statusColumns'][1], {'id': 'review', 'title': 'Review [redacted]'})
        self.tasks.write_text(self.text.replace('## Doing', '- suggest-status-column-test: review\n## Doing'))
        self.assertIsNone(self.status()['suggestions'])
        self.tick()
        self.assertEqual(self.status()['suggestions'][0]['status'], 'Reviewed')
        self.assertEqual(self.status()['matched'], 1)
        self.assertEqual(self.status()['statusColumn'], 'review')
        self.tasks.write_text(self.text.replace('## Doing', '- suggest-status-column-test: removed\n## Doing'))
        self.tick()
        self.assertIsNone(self.status()['suggestions'][0]['status'])

    def test_connection_symlink_loop_records_error_and_advances_scan(self):
        self.enable()
        loop = self.home / 'loop'
        loop.symlink_to(loop)
        ref = 'env-' + w.digest([str(self.tasks), 'test', URL, str(loop)])
        w.atomic(self.conn / (ref + '.json'), json.dumps({'environmentFile': str(loop)}).encode())
        self.tasks.write_text(self.text.replace(self.ref, ref))
        with patch.object(w.time, 'time', return_value=self.now):
            self.worker.enable(self.tasks, 'test', URL, ref, self.conn)
        self.tick()
        entry = self.entry()
        self.assertEqual(entry['error'], 'connection')
        self.assertGreater(entry['next'], self.now - 3600)
        self.assertEqual(entry['attempt'], self.now - 3600)
        self.transport.assert_not_called()

    def test_unexpected_scan_error_records_failure_and_advances_schedule(self):
        self.enable()
        with patch.object(w, 'snapshot', side_effect=RuntimeError('unexpected')):
            self.tick()
        entry = self.entry()
        self.assertEqual(entry['error'], 'api')
        self.assertGreater(entry['next'], self.now - 3600)
        self.assertEqual(entry['attempt'], self.now - 3600)

    def test_state_limit_does_not_over_evict_optional_details(self):
        state = {'version': 1, 'sources': {'test': {'path': '/repo/.tasks.md', 'key': 'test', 'success': 1,
                'statusColumns': [], 'suggestions': [{'id': '1', 'name': 'Saved title'}]}}}
        size = len(w.json_bytes(state))
        with patch.object(w, 'STATE_LIMIT', size - 3):
            self.worker.save(state)
        self.assertIn('suggestions', state['sources']['test'])
        self.assertNotIn('statusColumns', state['sources']['test'])
        self.assertLessEqual(self.worker.state.stat().st_size, w.STATE_LIMIT)

    def test_inactive_dismissal_markers_do_not_count_toward_limit(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        state = self.worker.load()
        entry = next(iter(state['sources'].values()))
        entry['dismissals'] = {f'stale{i}': None for i in range(w.DISMISSAL_LIMIT)}
        self.worker.save(state)
        row, = self.status()['suggestions']
        self.cli('dismiss', 'test', row['id'], row['fingerprint'])
        self.assertEqual(self.entry()['dismissals'][row['id']], row['fingerprint'])
        self.assertEqual(sum(bool(value) for value in self.entry()['dismissals'].values()), 1)

    def test_scan_prunes_dismissals_for_items_removed_from_current_board(self):
        self.enable()
        self.transport.side_effect = [first(item('1'), item('2')), first(item('2'))]
        self.tick()
        old = next(row for row in self.status()['suggestions'] if row['id'] == '1')
        self.cli('dismiss', 'test', old['id'], old['fingerprint'])
        self.tick()
        self.assertNotIn('1', self.entry()['dismissals'])

    def test_shortlist_and_match_history_are_independently_bounded(self):
        self.enable()
        rows = [item(str(i)) for i in range(1, 76)]
        self.transport.side_effect = [first(*rows[:50], cursor='next'), {'next_items_page': {'items': rows[50:], 'cursor': None}}]
        self.tick()
        status = self.status()
        inbox = self.cli('inbox')['sources']['test']
        detail = self.cli('matches', 'test', '100')
        self.assertTrue(status['suggestionsLimited'])
        self.assertEqual([len(status['suggestions']), len(inbox['ids']), len(detail['matches']), detail['matched']], [50, 75, 50, 75])
        self.assertLessEqual(len(self.entry()['suggestions']), w.CURRENT_DETAILS_LIMIT + w.DETAIL_LIMIT)
        first_row = status['suggestions'][0]
        self.cli('dismiss', 'test', first_row['id'], first_row['fingerprint'])
        self.assertEqual(self.status()['suggestions'][-1]['id'], '51')
        self.cli('undo', 'test', first_row['id'], first_row['fingerprint'])
        self.assertEqual(self.status()['suggestions'], status['suggestions'])
        self.assertEqual(self.transport.call_count, 2)

    def test_legacy_state_counts_are_not_backfilled_and_delta_baseline_is_kept(self):
        self.enable()
        state = self.worker.load()
        entry = next(iter(state['sources'].values()))
        row = item()
        entry.update(success=90, baseline={'1': w.digest([row['name'], row['updated_at'], ['Ready'], []])},
                     filters=w.digest([['Ready'], []]), suggestions=[{'id': '1', 'name': row['name']}],
                     history=[{'at': 90, 'outcome': 'baseline', 'scanned': 209}], scanned=209)
        self.worker.save(state)
        self.assertEqual(state['version'], 1)
        self.assertEqual(self.status()['suggestions'], entry['suggestions'])
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], ['1'])
        self.assertIsNone(self.cli('inbox')['sources']['test']['matched'])
        self.assertEqual(self.cli('matches', 'test', '90'), {'matches': None, 'matched': None, 'url': None})
        self.transport.return_value = first(row)
        self.tick()
        current = self.status()
        self.assertEqual((current['new'], current['changed'], current['removed']), (0, 0, 0))
        self.assertNotIn('matched', current['history'][1])
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], ['1'])
        # An older installed worker can still read/write v1; its scan cannot validate new review details.
        state = self.worker.load()
        previous = next(iter(state['sources'].values()))
        previous.update(success=self.now, suggestions=[{'id': '1', 'name': row['name']}])
        self.worker.save(state)
        self.assertIsNone(self.cli('inbox')['sources']['test']['ids'])
        self.assertIsNone(self.status()['matched'])

    def test_deleted_source_revokes_until_reapproved(self):
        self.enable()
        self.tasks.unlink()
        self.tick()
        self.tasks.write_text(self.text)
        self.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.entry()['error'], 'approval-changed')
        self.assertIsNone(self.entry()['next'])

    def test_changed_source_cannot_fetch_a_second_page(self):
        self.enable()
        def change(*_):
            self.tasks.write_text(self.text.replace('/boards/1', '/boards/2'))
            return first(cursor='cursor')
        self.transport.side_effect = change
        self.tick()
        self.transport.assert_called_once()
        self.assertEqual(self.entry()['error'], 'approval-changed')
        self.assertNotIn('baseline', self.entry())

    def test_connection_cannot_redirect_to_another_secret(self):
        self.enable()
        w.atomic(self.conn / (self.ref + '.json'), b'{"environmentFile":"/tmp/not-approved"}')
        self.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.entry()['error'], 'connection')

    def test_source_revocation_needs_new_evidence_after_reapproval(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        dismissed, = self.status()['suggestions']
        self.cli('dismiss', 'test', '1', dismissed['fingerprint'])
        self.tasks.unlink()
        self.tick()
        self.tasks.write_text(self.text)
        self.enable()
        self.assertIsNone(self.cli('inbox')['sources']['test']['ids'])
        self.assertIsNone(self.status()['suggestions'])
        self.tick()
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], [])
        self.assertEqual(self.status()['matched'], 1)

    def test_pause_revokes_approval_without_touching_source(self):
        self.enable()
        with patch.object(w.Path, 'home', return_value=self.home):
            w.main(['disable', str(self.tasks), 'test'])
        self.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.tasks.read_text(), self.text)
        self.assertTrue(self.entry()['paused'])
        self.assertIsNone(self.entry()['next'])

    def test_history_keeps_latest_30_across_pause_and_reapproval(self):
        self.enable()
        self.transport.side_effect = [first(item())] * 31 + [w.Failure('incomplete'), w.Failure('auth')]
        for _ in range(33):
            self.tick()
        self.assertEqual(self.entry()['success'], 100 + 30 * 3600)
        runs = self.worker.status(str(self.tasks))['sources']['test']['history']
        self.assertEqual(len(runs), 30)
        self.assertEqual(len(self.entry()['matchHistory']), 28)
        self.assertIsNone(self.cli('matches', 'test', '100')['matches'])
        self.assertEqual([r['outcome'] for r in runs[:3]], ['error', 'incomplete', 'success'])
        self.assertEqual(runs[-1]['at'], 100 + 3 * 3600)
        self.assertEqual(runs[0]['trigger'], 'automatic')
        self.assertNotIn('scanned', runs[0])
        with patch.object(w.Path, 'home', return_value=self.home):
            w.main(['disable', str(self.tasks), 'test'])
        self.tick()
        self.assertEqual(self.entry()['history'], runs)
        self.enable()
        self.assertEqual(self.entry()['history'], runs)
        self.assertEqual(self.transport.call_count, 33)
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_approval_does_not_follow_a_repo_path_retarget(self):
        target = self.home / 'old-repo'
        self.repo.rename(target)
        self.repo.symlink_to(target, target_is_directory=True)
        self.enable()
        new = self.home / 'new-repo'
        new.mkdir()
        (new / '.tasks.md').write_text(self.text)
        self.repo.unlink()
        self.repo.symlink_to(new, target_is_directory=True)
        self.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.entry()['error'], 'approval-changed')

    def test_lock_blocks_overlapping_commands_but_not_reads(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        row, = self.status()['suggestions']
        with self.worker.locked():
            with self.assertRaisesRegex(w.Failure, 'busy'):
                self.cli('dismiss', 'test', '1', row['fingerprint'])
            self.assertEqual(self.cli('inbox')['sources']['test']['ids'], ['1'])
        self.cli('dismiss', 'test', '1', row['fingerprint'])
        self.assertEqual(self.cli('inbox')['sources']['test']['ids'], [])

    def test_config_and_connection_changes_abort_before_commit(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        original = self.entry()

        def change_config(*_):
            self.tasks.write_text(self.text.replace('Ready', 'Other'))
            return first(item(status='Other'))

        self.transport.side_effect = change_config
        self.tick()
        self.assertEqual(self.entry()['error'], 'config-changed')
        self.assertEqual(self.entry()['baseline'], original['baseline'])
        self.tasks.write_text(self.text)

        def change_connection(*_):
            w.atomic(self.conn / (self.ref + '.json'), b'{"environmentFile":"/tmp/not-approved"}')
            return first(item(name='Must not be published'))

        self.transport.side_effect = change_connection
        self.tick()
        self.assertEqual(self.entry()['error'], 'connection')
        self.assertEqual(self.entry()['baseline'], original['baseline'])
        self.assertEqual(self.entry()['success'], original['success'])

    def test_machine_budgets_keep_counts_decisions_and_paths(self):
        long_text = '界' * 73
        ids = [str(10**19 + i) for i in range(w.SCAN_LIMIT)]
        history = [dict(at=i, outcome='success', trigger='automatic', scanned=500, matched=500, unmatched=0,
                        new=0, changed=0, removed=0) for i in reversed(range(w.RUN_HISTORY_LIMIT))]
        decisions = {ids[0]: '1' * 64}
        snapshots = {ident: dict(id=ident, name=long_text, status=long_text, syncedAt=29) for ident in ids}
        suggestions = [dict(snapshots[i], fingerprint='1' * 64, reason=None) for i in ids[1:101]]
        paths = ''.join(f'- suggest-source-source-{i}: {URL}\n- suggest-connection-source-{i}: {self.ref}\n' for i in range(w.SOURCE_LIMIT))
        tasks = '# Tasks\n' + paths + '## Doing\n' + ''.join(f'### {ident}\n{link(ident)}' for ident in ids)
        self.tasks.write_text(tasks)
        state = {'version': 1, 'sources': {}}
        for i in range(w.SOURCE_LIMIT):
            key = f'source-{i}'
            entry = dict(path=str(self.tasks), key=key, url=URL, ref=self.ref, repo=str(self.repo.resolve()),
                         success=29, reviewAt=29, reviewColumn='', next=100, filters=w.digest([[], []]),
                         history=history, matchHistory={str(r['at']): {'url': URL, 'ids': ids[:w.DETAIL_LIMIT]} for r in history},
                         baseline=dict.fromkeys(ids, 'b' * 64), matched=500, unmatched=0, scanned=500,
                         dismissals=decisions, suggestions=suggestions)
            if i >= w.SOURCE_LIMIT - 2:
                entry['linked'] = snapshots
            state['sources'][w.digest([str(self.tasks), key])] = entry
        before = len(w.json_bytes(state))
        self.assertGreater(before, w.STATE_LIMIT)
        self.worker.save(state)
        self.assertLessEqual(self.worker.state.stat().st_size, w.STATE_LIMIT)
        result = self.worker.load()
        self.assertEqual(len(result['sources']), w.SOURCE_LIMIT)
        for entry in result['sources'].values():
            self.assertEqual(entry['dismissals'], decisions)
            self.assertEqual(entry['history'], history)
            self.assertEqual(len(entry['baseline']), w.SCAN_LIMIT)
        self.assertTrue(any(len(e['matchHistory']) < w.RUN_HISTORY_LIMIT for e in result['sources'].values()))
        inbox = self.cli('inbox')['sources']
        self.assertEqual(inbox['source-0']['ids'], ids[1:])
        self.assertLess(len(w.json_bytes(inbox)), w.STATUS_LIMIT)
        aggregate = self.cli('status')
        self.assertLess(len(w.json_bytes(aggregate)), w.STATUS_LIMIT)
        self.assertEqual(aggregate['sources']['source-0']['history'], history)
        with patch.object(w, 'STATUS_LIMIT', 384 << 10):
            compact = self.cli('status')
            self.assertTrue(compact['detailsLimited'])
            self.assertTrue(any(entry['suggestions'] is None for entry in compact['sources'].values()))
            self.assertEqual(compact['sources']['source-0']['history'], history)
            self.assertLessEqual(len(w.json_bytes(compact)) + 1, w.STATUS_LIMIT)
        single = self.cli('status', 'source-63')
        self.assertEqual(len(single['sources']), 1)
        self.assertEqual(len(single['sources']['source-63']['suggestions']), 50)
        self.assertEqual(len(single['sources']['source-63']['linked']), w.SCAN_LIMIT)
        self.assertLess(len(w.json_bytes(single)), w.STATUS_LIMIT)
        evidence = self.cli('matches', 'source-0', '0')
        self.assertEqual(evidence['matched'], 500)
        self.assertIsNone(evidence['matches'])

    def test_oversized_scan_cannot_replace_last_good_result(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        original = self.entry()
        rows = [item(str(i)) for i in range(1, 51)]
        self.transport.return_value = first(*rows)
        with patch.object(w, 'STATE_LIMIT', self.worker.state.stat().st_size + 300):
            self.tick()
        self.assertEqual(self.entry()['error'], 'state-limit')
        self.assertEqual(self.entry()['baseline'], original['baseline'])
        self.assertEqual(self.entry()['success'], original['success'])
        self.assertEqual(self.entry()['matched'], 1)
        self.assertNotIn('matched', self.entry()['history'][0])

    def test_run_now_scans_only_confirmed_source_before_due_and_preserves_schedule(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        state = self.worker.load()
        other = {**self.entry(), 'path': str(self.repo / 'other' / '.tasks.md'), 'next': self.now - 1}
        state['sources']['unrelated'] = other
        self.worker.save(state)
        self.transport.reset_mock()
        with patch.object(w.time, 'time', return_value=self.now - 300):
            result = self.cli('run-now', 'test', URL, self.ref, str(self.conn))['sources']['test']
        self.transport.assert_called_once()
        self.assertEqual(result['next'], self.now)
        self.assertEqual(result['matched'], 1)
        self.assertEqual([r['trigger'] for r in result['history']], ['manual', 'automatic'])
        latest = self.worker.load()
        self.assertEqual(latest['sources']['unrelated'], other)
        self.assertEqual(latest['heartbeat'], state['heartbeat'])
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_run_now_respects_lock_and_rejects_a_changed_source_before_credentials(self):
        self.enable()
        with self.worker.locked(), self.assertRaisesRegex(w.Failure, 'busy'):
            self.cli('run-now', 'test', URL, self.ref, str(self.conn))
        self.tasks.write_text(self.text.replace(URL, URL + '9'))
        with patch.object(w, 'token_for') as secret, self.assertRaisesRegex(w.Failure, 'approval-changed'):
            self.cli('run-now', 'test', URL, self.ref, str(self.conn))
        secret.assert_not_called()
        self.transport.assert_not_called()

    def test_failed_manual_scan_keeps_schedule_and_last_good_results(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        before = self.status()
        self.transport.side_effect = w.Failure('rate')
        with patch.object(w.time, 'time', return_value=self.now - 300):
            after = self.cli('run-now', 'test', URL, self.ref, str(self.conn))['sources']['test']
        self.assertEqual(after['next'], before['next'])
        self.assertEqual(after['suggestions'], before['suggestions'])
        self.assertEqual(after['history'][0]['trigger'], 'manual')
        self.assertEqual(after['history'][0]['error'], 'rate')

    def test_worker_check_does_not_tick_or_read_tracker(self):
        self.enable()
        w.atomic(self.worker.script, Path(w.__file__).read_bytes())
        old = self.worker.state.read_bytes()
        self.assertIsNone(self.cli_check()['heartbeat'])
        self.assertEqual(self.worker.state.read_bytes(), old)
        with patch.object(w, 'scheduler_active', return_value=False), self.assertRaisesRegex(w.Failure, 'scheduler'):
            self.cli_check()
        w.atomic(self.worker.script, b'WORKER_VERSION = 2\nif')
        with self.assertRaisesRegex(w.Failure, 'worker-check'):
            self.cli_check()
        self.transport.assert_not_called()

    def cli_check(self):
        with patch.object(w.Path, 'home', return_value=self.home):
            return w.main(['check-worker'])

    def test_upgrade_preserves_script_location_approval_and_state_without_scheduler_changes(self):
        self.enable()
        self.transport.return_value = first(item())
        self.tick()
        old = b'fixture v1 script\n'
        w.atomic(self.worker.script, old)
        state = self.worker.state.read_bytes()
        code = Path(w.__file__).read_text()
        with patch.object(w, 'V1_SCRIPT_SHA256', w.hashlib.sha256(old).hexdigest()), \
                patch.object(w.Path, 'home', return_value=self.home), patch.object(w, 'call') as scheduler_call:
            self.assertEqual(self.worker.worker_version(), 1)
            with self.worker.locked(), self.assertRaisesRegex(w.Failure, 'busy'):
                w.main(['upgrade', code])
            with self.assertRaisesRegex(w.Failure, 'worker-upgrade'):
                w.main(['upgrade', 'WORKER_VERSION = 3\nif'])
            self.assertEqual(self.worker.script.read_bytes(), old)
            self.assertEqual(w.main(['upgrade', code])['workerVersion'], 3)
            self.assertEqual(w.main(['upgrade', code])['workerVersion'], 3)
            scheduler_call.assert_not_called()
            self.assertEqual(self.worker.state.read_bytes(), state)
            self.assertEqual(self.worker.script.read_bytes(), code.encode())
            w.atomic(self.worker.script, b'foreign script')
            self.assertIsNone(self.worker.worker_version())
            with self.assertRaisesRegex(w.Failure, 'worker-upgrade'):
                w.main(['upgrade', code])
            self.assertEqual(self.worker.script.read_bytes(), b'foreign script')
        self.assertEqual(self.transport.call_count, 1)

    def test_install_remove_both_platforms_with_fake_scheduler(self):
        for platform in ('darwin', 'linux'):
            active = False
            with patch.object(w.sys, 'platform', platform), patch.dict(w.os.environ, {'XDG_CONFIG_HOME': str(self.home / 'config')}):
                files, status, activate, deactivate = w.scheduler(self.worker)
                def scheduler_call(command):
                    nonlocal active
                    if command == activate[-1]: active = True
                    if command == deactivate[0]: active = False
                    return active if command == status else True
                with patch.object(w, 'call', side_effect=scheduler_call) as calls:
                    w.install(self.worker, b'fixture worker')
                    self.assertTrue(self.worker.status()['active'])
                    self.assertFalse(self.worker.load()['sources'])
                    w.install(self.worker, b'fixture worker')
                    self.assertEqual(calls.call_args_list.count(unittest.mock.call(activate[-1])), 1)
                    self.assertTrue(all(path.is_relative_to(self.home) for path, _ in files))
                    w.remove(self.worker)
                    self.assertFalse(self.worker.script.exists())
                    self.assertTrue(all(not path.exists() for path, _ in files))
        self.transport.assert_not_called()
        self.assertEqual(self.tasks.read_text(), self.text)

    def test_scheduler_failure_rolls_back_owned_files(self):
        with patch.object(w.sys, 'platform', 'darwin'), patch.object(w, 'call', return_value=False):
            with self.assertRaisesRegex(w.Failure, 'scheduler'):
                w.install(self.worker, b'fixture worker')
            self.assertFalse(self.worker.script.exists())
            self.assertFalse(w.scheduler(self.worker)[0][0][0].exists())

    def test_scheduler_conflict_does_not_touch_foreign_files(self):
        with patch.object(w.sys, 'platform', 'darwin'), patch.object(w, 'call') as invoke:
            path = w.scheduler(self.worker)[0][0][0]
            w.atomic(path, b'foreign job')
            with self.assertRaisesRegex(w.Failure, 'scheduler-conflict'):
                w.install(self.worker, b'worker')
            self.assertEqual(path.read_bytes(), b'foreign job')
            invoke.assert_not_called()

    def test_fixed_monday_queries_only_and_http_errors(self):
        self.request_patch.stop()
        self.assertTrue(all(q.startswith('query ') and 'mutation' not in q for q in (w.FIRST, w.NEXT)))
        requests = Mock()
        requests.getresponse.return_value.status = 403
        with patch.object(w.http.client, 'HTTPSConnection', return_value=requests) as https:
            with self.assertRaisesRegex(w.Failure, 'auth'):
                w.request(TOKEN, w.FIRST, {'ids': ['1']})
        https.assert_called_once_with('api.monday.com', timeout=8)
        self.assertEqual(requests.request.call_args.args[:2], ('POST', '/v2'))


class LinearPreviewTest(unittest.TestCase):
    url = 'https://linear.app/demo-workspace/team/HD/all'
    team = 'bdb2eda9-103c-4345-b655-5359884e0b27'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        repo = root / 'repo'
        repo.mkdir()
        self.path = repo / '.tasks.md'
        self.connections = root / 'connections'
        env = root / 'linear.env'
        w.atomic(env, f'LINEAR_API_KEY={TOKEN}\n'.encode())
        self.ref = 'env-' + w.digest([str(self.path), 'linear', self.url, str(env)])
        w.atomic(self.connections / (self.ref + '.json'), json.dumps({'environmentFile': str(env)}).encode())
        self.text = (f'# Tasks\n- suggest-source-linear: {self.url}\n- suggest-connection-linear: {self.ref}\n'
                     '- suggest-statuses-linear: Todo\n- suggest-labels-linear: Bug\n## Doing\n')
        self.path.write_text(self.text)
        self.scope = {'organization': {'urlKey': 'demo-workspace'}, 'teams': {'nodes': [{'id': self.team, 'key': 'HD'}]}}
        self.issue = {'id': '14f66d00-4f1f-4dc2-baa1-6c7f308c339a', 'identifier': 'HD-42',
                      'url': 'https://linear.app/demo-workspace/issue/HD-42/fix-login', 'title': f'Fix login {TOKEN}',
                      'team': {'id': self.team}, 'state': {'name': 'Todo'}, 'labels': {'nodes': [{'name': 'Bug'}]}}
        request = patch.object(w, 'graphql')
        self.graphql = request.start()
        self.addCleanup(request.stop)

    def preview(self, url=None):
        return w.main(['linear-preview', str(self.path), 'linear', url or self.url, self.ref, str(self.connections)])

    def page(self, nodes, cursor=None):
        return {'issues': {'nodes': nodes, 'pageInfo': {'hasNextPage': cursor is not None, 'endCursor': cursor}}}

    def test_preview_verifies_scope_then_uses_exact_filters_and_bounded_pages(self):
        self.graphql.side_effect = [self.scope, self.page([self.issue], 'a'), self.page([], 'b'), self.page([], 'c')]
        result = self.preview()
        self.assertTrue(result['more'])
        self.assertEqual(result['items'][0]['id'], 'HD-42')
        self.assertEqual(result['items'][0]['name'], 'Fix login [redacted]')
        self.assertEqual(result['items'][0]['statuses'], ['Todo'])
        self.assertEqual(self.graphql.call_count, 4)
        first, *pages = [call.args for call in self.graphql.call_args_list]
        self.assertEqual(first[:3], ('api.linear.app', '/graphql', TOKEN))
        self.assertEqual(first[4], {'key': 'HD'})
        for args, cursor in zip(pages, (None, 'a', 'b')):
            self.assertEqual(args[4], {'filter': {'team': {'id': {'eq': self.team}},
                                                 'state': {'name': {'in': ['Todo']}}, 'labels': {'some': {'name': {'in': ['Bug']}}}},
                                       'after': cursor})
        self.assertEqual(self.path.read_text(), self.text)

    def test_manual_scan_persists_then_automatic_scan_updates_the_same_inbox(self):
        home = self.path.parent.parent
        worker = w.Worker(home)
        args = [str(self.path), 'linear', self.url, self.ref, str(self.connections)]
        self.graphql.side_effect = [self.scope, self.page([self.issue])] * 2
        with patch.object(w.Path, 'home', return_value=home):
            result = w.main(['run-now', *args])['sources']['linear']
            self.assertIsNone(result['next'])
            self.assertEqual(result['history'][0]['trigger'], 'manual')
            self.assertEqual(w.main(['inbox', args[0]])['sources']['linear']['ids'], ['HD-42'])
            self.assertFalse(worker.script.exists())
            w.atomic(worker.script, b'WORKER_VERSION = 2\n')
            with patch.object(w, 'scheduler_active', return_value=True), patch.object(w.time, 'time', return_value=100):
                with self.assertRaisesRegex(w.Failure, 'worker-upgrade'):
                    w.main(['enable', *args])
                w.atomic(worker.script, Path(w.__file__).read_bytes())
                w.main(['enable', *args])
                w.main(['tick'])
            result = w.main(['status', args[0], 'linear'])['sources']['linear']
            self.assertEqual(result['next'], 3700)
            self.assertEqual([r['trigger'] for r in result['history']], ['automatic', 'manual'])
            row = result['suggestions'][0]
            w.main(['dismiss', args[0], 'linear', row['id'], row['fingerprint']])
            self.assertEqual(w.main(['inbox', args[0]])['sources']['linear']['ids'], [])
            w.main(['undo', args[0], 'linear', row['id'], row['fingerprint']])
            self.assertEqual(w.main(['inbox', args[0]])['sources']['linear']['ids'], ['HD-42'])
        self.assertEqual(self.path.read_text(), self.text)
        self.assertEqual(self.graphql.call_count, 4)

    def test_incomplete_scan_keeps_last_saved_suggestions(self):
        home = self.path.parent.parent
        args = [str(self.path), 'linear', self.url, self.ref, str(self.connections)]
        self.graphql.side_effect = [self.scope, self.page([self.issue]), self.scope,
                                    *(self.page([], str(n)) for n in range(w.PAGE_LIMIT))]
        with patch.object(w.Path, 'home', return_value=home):
            first = w.main(['run-now', *args])['sources']['linear']
            second = w.main(['run-now', *args])['sources']['linear']
        self.assertEqual(second['history'][0]['outcome'], 'incomplete')
        self.assertEqual(second['suggestions'], first['suggestions'])
        self.assertIsNone(second['next'])

    def test_known_v2_can_upgrade_without_contacting_tracker(self):
        worker = w.Worker(self.path.parent.parent)
        old = b'WORKER_VERSION = 2\n'
        w.atomic(worker.script, old)
        worker.save({'version': 1, 'sources': {}})
        state = worker.state.read_bytes()
        with patch.object(w, 'V2_SCRIPT_SHA256', {w.hashlib.sha256(old).hexdigest()}), patch.object(w, 'call') as scheduler:
            worker.upgrade(Path(w.__file__).read_text())
        scheduler.assert_not_called()
        self.graphql.assert_not_called()
        self.assertEqual(worker.worker_version(), 3)
        self.assertEqual(worker.state.read_bytes(), state)

    def test_wrong_workspace_or_inaccessible_team_never_reads_issues(self):
        for scope, error in (({**self.scope, 'organization': {'urlKey': 'different'}}, 'linear-workspace'),
                             ({**self.scope, 'teams': {'nodes': []}}, 'linear-team')):
            self.graphql.reset_mock(return_value=True)
            self.graphql.return_value = scope
            with self.assertRaisesRegex(w.Failure, error):
                self.preview()
            self.graphql.assert_called_once()

    def test_rejects_untrusted_source_and_cross_team_items(self):
        for url in ('https://linear.app.evil.example/demo-workspace/team/HD/all', self.url + '?view=1'):
            with self.assertRaisesRegex(w.Failure, 'invalid-source'):
                self.preview(url)
        self.graphql.assert_not_called()
        self.graphql.side_effect = [self.scope, self.page([{**self.issue, 'team': {'id': 'other'}}])]
        with self.assertRaisesRegex(w.Failure, 'api'):
            self.preview()

    def test_refuses_changed_source_before_contacting_linear(self):
        self.path.write_text(self.text.replace(self.url, self.url.replace('HD/', 'OTHER/')))
        with self.assertRaisesRegex(w.Failure, 'approval-changed'):
            self.preview()
        self.graphql.assert_not_called()


if __name__ == '__main__':
    unittest.main()
