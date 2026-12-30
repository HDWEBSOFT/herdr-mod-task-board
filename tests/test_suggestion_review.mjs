import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

const source = fs.readFileSync(new URL('../mods/task-board/main.js', import.meta.url), 'utf8');
const slice = (start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));
const helpers = slice('const SOURCE_ID =', 'const MONDAY_PREVIEW_ERRORS') +
  slice('function sourceIds(', 'function editSourceHeader(') + slice('function parseTasks(', '// Timestamped audit lines');
const { parseTasks, suggestionBacklog, linkedTasks, remoteUrl, suggestionGroups } = new Function('URL', `${helpers}
return { parseTasks, suggestionBacklog, linkedTasks, remoteUrl, suggestionGroups: ({${slice('  suggestionGroups(projects)', '  inboxView(t)')}}).suggestionGroups };`)(URL);
const board = 'https://example.monday.com/boards/123';
const url = `${board}/pulses/42`;

test('import writes flat source metadata, preserves CRLF and refuses every linked duplicate', () => {
  const original = '# Tasks\r\n\r\n## Doing\r\n\r\n### Local edit\r\n- agent: t1\r\n\r\n- [x] local subtask\r\n';
  const next = suggestionBacklog(original, url, { id: '42', name: 'Task\n## Done', status: 'In review\n- agent: bad', syncedAt: 1760000000 });
  const [backlog, doing] = parseTasks(next);
  assert.equal(next.replace(/## Backlog\r\n[\s\S]*?(?=## Doing)/, ""), original);
  assert.equal(doing.tasks[0].meta.agent, 't1');
  assert.equal(backlog.tasks[0].meta['remote-ref'], url);
  assert.equal(backlog.tasks[0].meta['remote-status'], 'In review - agent: bad');
  assert.equal(backlog.tasks[0].meta['remote-synced-at'], '2025-10-09T08:53:20.000Z');
  assert.equal(backlog.tasks[0].meta.ref, undefined);
  assert.equal(suggestionBacklog(next, url, { id: '42' }), null);
  assert.equal(suggestionBacklog(`## Done\n### Old\n- ref: ${url}?view=1\n`, url, { id: '42' }), null);
  assert.equal(suggestionBacklog(`## Next\n### Old\n\nSee ${url}/.\n`, url, { id: '42' }), null);
});

test('only explicit HTTP(S) references are clickable', () => {
  for (const bad of ['javascript:alert(1)', 'https:foo.example', 'https://u:p@a.example', 'https://a.example/a b', 'file:///tmp/note']) assert.equal(remoteUrl(bad), null);
  assert.equal(remoteUrl(url), url);
});

test('inbox counts unlinked, de-duplicated pending IDs only, scoped to the supplied projects', () => {
  const project = { machine: 'mac', root: '/repo', meta: { 'suggest-source-first': board, 'suggest-connection-first':'ref1', 'suggest-source-second': board, 'suggest-connection-second':'ref2' }, columns: parseTasks(`## Doing\n### Already linked\n- remote-ref: ${url}\n`) };
  const state = {result: { sources: { first: { url: board, ref:'ref1', ids:['41','42','43'] }, second: { url: board, ref:'ref2', ids:['41','44'] } }}};
  const owner = { inboxState: new Map([['mac|/repo/.tasks.md', state]]) };
  assert.deepEqual(suggestionGroups.call(owner, [project]).map((g) => g.ids), [['41','43'],['44']]);
  assert.equal(linkedTasks(project.columns).get(url).col, 'Doing');
  assert.deepEqual(suggestionGroups.call(owner, []), []);
  state.error = 'offline';
  assert.deepEqual(suggestionGroups.call(owner, [project]), []);
});


test('opening linked detail only asks the worker for its saved snapshot', () => {
  const detailInit = slice('      const { machine, root, meta } = _props.detail;', '      this.handle = cx.focus_handle();');
  const load = new Function('remoteUrl', '_props', 'cx', detailInit);
  const calls = [];
  const owner = { autoFetchCommand: (...args) => calls.push(args) };
  const meta = { 'remote-provider': 'monday', 'remote-ref': url, 'remote-id': '42' };
  const run = (fields) => load.call(owner, remoteUrl, {detail:{machine:'mac',root:'/repo',meta:fields}}, {});
  run(meta);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][3], 'linked');
  assert.deepEqual(calls[0][4], ['/repo/.tasks.md', url, '42']);
  run({ref:url});
  run({...meta, 'remote-ref':'file:///tmp/example'});
  run({...meta, 'remote-provider':'linear'});
  assert.equal(calls.length, 1);
});

test('import does not write until the specific suggestion is confirmed and the full file still matches', async () => {
  const text = '# Tasks\n\n## Doing\n### Local\n- agent: keep\n';
  const h = new Function('checking', 'MONDAY_BOARD', 'readTextFile', 'writeTextFile', 'sourceHeader', 'suggestionBacklog', 'parseTasks', 'setShared', 'hc',
    `return ({${slice('  addSuggestion(s, source, item, cx)', '  refreshLocalLinks(s, cx, sourceId)')}}).addSuggestion;`);
  const edits = [];
  const header = (value) => value.split('## ')[0];
  const add = h(() => false, /^https:\/\/([^/]+)\/boards\/(\d+)$/, async () => text, async () => {}, header, suggestionBacklog, parseTasks, () => {}, async (args) => {
    edits.push(args); return {code: 1};
  });
  const item = {id: '42', name: 'Remote title'};
  const state = {machine:'mac', path:'/repo/.tasks.md', header:header(text), project:{}, autoFetch:{}, approval: null};
  const remote = {id:'source', values:{source:board}};
  let spawned;
  const cx = {notify() {}, spawn: (fn) => { spawned = fn(cx); }};
  add(state, remote, item, cx);
  assert.deepEqual(edits, []);
  state.approval = item;
  add(state, remote, item, cx);
  await spawned;
  assert.match(edits[0][4], /^--old=# Tasks/);
  assert.equal(edits[0][4], `--old=${text}`);
  assert.match(edits[0][5], /- remote-id: 42/);
  assert.match(state.error, /Could not safely update/);
  assert.equal(state.linkedSuggestions, undefined);
});
