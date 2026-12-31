import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createHash } from 'node:crypto';
import { test } from 'node:test';

const source = fs.readFileSync(new URL('../mods/task-board/main.js', import.meta.url), 'utf8');
const slice = (start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));
const helpers = slice('const SOURCE_ID =', 'const MONDAY_PREVIEW_ERRORS') +
  slice('function clockTime(', '// Tooltips are') + slice('function parseProjectMeta(', 'const SOURCE_ID =') + slice('function sourceHeader(', 'function projectFolderName(') +
  slice('function projectFolderName(', 'function parseTasks(') + slice('function parseTasks(', '// Timestamped audit lines');
const { parseTasks, suggestionInsert, linkedTasks, remoteUrl, suggestionGroups, suggestionUrl, trackerLinkKey, sourceProvider, sourceItemKey, LINEAR_TEAM,
  projectDisplayName, projectOptionLabel, editProjectNameHeader, sourceHeader, parseProjectMeta, sourceSettings, editSourceHeader, classificationRoute } = new Function('URL', `${helpers}
return { parseTasks, suggestionInsert, linkedTasks, remoteUrl, suggestionUrl, trackerLinkKey, sourceProvider, sourceItemKey, LINEAR_TEAM, projectDisplayName,
  projectOptionLabel, editProjectNameHeader, sourceHeader, parseProjectMeta, sourceSettings, editSourceHeader, classificationRoute,
  suggestionGroups: ({${slice('  suggestionGroups(projects)', '  openSuggestionSource(project, source, cx)')}}).suggestionGroups };`)(URL);
const board = 'https://example.monday.com/boards/123';
const url = `${board}/pulses/42`;
const importText = (text, ...args) => {
  const edit = suggestionInsert(text, ...args);
  return edit ? text.slice(0, edit.at) + edit.block + text.slice(edit.at) : null;
};

test('import writes flat source metadata, preserves CRLF and refuses every linked duplicate', () => {
  const original = '# Tasks\r\n\r\n## Doing\r\n\r\n### Local edit\r\n- agent: t1\r\n\r\n- [x] local subtask\r\n';
  const next = importText(original, url, { id: '42', name: 'Task\n## Done', status: 'In review\n- agent: bad', syncedAt: 1760000000 });
  const [backlog, doing] = parseTasks(next);
  assert.equal(next.replace(/## Backlog\r\n[\s\S]*?(?=## Doing)/, ""), original);
  assert.equal(doing.tasks[0].meta.agent, 't1');
  assert.equal(backlog.tasks[0].meta['remote-ref'], url);
  assert.equal(backlog.tasks[0].meta['remote-status'], 'In review - agent: bad');
  assert.equal(backlog.tasks[0].meta['remote-synced-at'], '2025-10-09T08:53:20.000Z');
  assert.equal(backlog.tasks[0].meta.ref, undefined);
  assert.equal(importText(next, url, { id: '42' }), null);
  assert.equal(importText(`## Done\n### Old\n- ref: ${url}?view=1\n`, url, { id: '42' }), null);
  assert.equal(importText(`## Next\n### Old\n\nSee ${url}/.\n`, url, { id: '42' }), null);
});

test('only explicit HTTP(S) references are clickable', () => {
  for (const bad of ['javascript:alert(1)', 'https:foo.example', 'https://u:p@a.example', 'https://a.example/a b', 'file:///tmp/note']) assert.equal(remoteUrl(bad), null);
  assert.equal(remoteUrl(url), url);
});

test('project-name is a display override with the folder name as fallback', () => {
  assert.equal(projectDisplayName({ 'project-name': '  Herdr   app  ' }, '/work/herdr-app'), 'Herdr app');
  assert.equal(projectDisplayName({}, '/work/herdr-app'), 'herdr-app');
  assert.equal(projectDisplayName({}, 'C:\\work\\herdr-app'), 'herdr-app');
});

test('project-name header edits preserve unrelated metadata and clear round-trips', () => {
  const original = '# Tasks\n<!-- audit 2026-12-31 10:00 — deleted "Old" from Next by user -->\n- custom-key: keep me\n\n';
  const added = editProjectNameHeader(original, ' Herdr   app ', '\n');
  assert.equal(added, '# Tasks\n<!-- audit 2026-12-31 10:00 — deleted "Old" from Next by user -->\n- custom-key: keep me\n- project-name: Herdr app\n\n');
  assert.equal(editProjectNameHeader(added, 'Herdr app', '\n'), added);
  assert.equal(editProjectNameHeader(added, '', '\n'), original);
  const duplicated = '# Tasks\n- project-name: Old\n- project-name: Older\n\n';
  assert.equal(editProjectNameHeader(duplicated, 'New', '\n'), '# Tasks\n- project-name: New\n\n');
  const crlf = editProjectNameHeader('# Tasks\r\n\r\n', 'Herdr app', '\r\n');
  assert.equal(crlf, '# Tasks\r\n- project-name: Herdr app\r\n\r\n');
  assert.equal(editProjectNameHeader(crlf, '', '\r\n'), '# Tasks\r\n\r\n');
  assert.equal(editProjectNameHeader('', 'Herdr app', '\n'), '- project-name: Herdr app\n');
});

test('duplicate project labels gain the shortest unique path suffix', () => {
  const a = { name: 'app', root: '/work/client-a/app' };
  const b = { name: 'app', root: '/work/client-b/app' };
  const c = { name: 'app', root: '/other/client-b/app' };
  assert.equal(projectOptionLabel(a, [a, b]), 'app · client-a/app');
  assert.equal(projectOptionLabel(b, [a, b]), 'app · client-b/app');
  assert.equal(projectOptionLabel(b, [b, c]), 'app · work/client-b/app');
  assert.equal(projectOptionLabel(c, [b, c]), 'app · other/client-b/app');
  assert.equal(projectOptionLabel(a, [a, { name: 'app', root: '/work/client-a/app', machine: 'mac' }]), 'app');
  assert.equal(projectOptionLabel({ name: 'app', root: '/app' }, [{ name: 'app', root: '/x/app' }]), 'app · /app');
});

test('project-name writes anchor only the header and first column boundary', async () => {
  const method = slice('  async setProjectName(info, name)', '  // Task priority is metadata');
  const setProjectName = new Function('readTextFile', 'hc', 'sourceHeader', 'editProjectNameHeader',
    `return ({${method}}).setProjectName;`);
  const text = '# Tasks\n\n## Doing\n\n### Existing\n- agent: keep\n';
  const calls = [];
  const setName = setProjectName(async () => text, async (args) => { calls.push(args); return { code: 0 }; }, sourceHeader, editProjectNameHeader);
  const result = await setName({ root: '/repo', machine: null }, 'Herdr app');
  assert.deepEqual(result, { ok: true, name: 'Herdr app' });
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].slice(0, 2), ['file', 'edit']);
  assert.equal(calls[0].at(-1), '/repo/.tasks.md');
  const oldText = calls[0].find((arg) => arg.startsWith('--old=')).slice(6);
  const newText = calls[0].find((arg) => arg.startsWith('--new=')).slice(6);
  assert.equal(oldText, '# Tasks\n\n## Doing\n');
  assert.equal(newText, '# Tasks\n- project-name: Herdr app\n\n## Doing\n');
  assert.ok(text.startsWith(oldText));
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
  const h = new Function('checking', 'suggestionUrl', 'trackerLinkKey', 'readTextFile', 'writeTextFile', 'sourceHeader', 'suggestionInsert', 'parseTasks', 'setShared', 'exec', 'SUGGESTION_REMOTE_EDIT',
    `return ({${slice('  addSuggestion(s, source, item, cx)', '  refreshLocalLinks(s, cx, sourceId')}}).addSuggestion;`);
  const edits = [];
  const header = (value) => value.split('## ')[0];
  const add = h(() => false, suggestionUrl, trackerLinkKey, async () => text, async () => {}, header, suggestionInsert, parseTasks, () => {}, async (_prog, args) => {
    edits.push(args); return {code: 1};
  }, 'script');
  const item = {id: '42', name: 'Remote title'};
  const state = {machine:'mac', path:'/repo/.tasks.md', header:header(text), project:{}, autoFetch:{}, approval: null};
  const remote = {id:'source', values:{source:board}};
  let spawned;
  const cx = {notify() {}, spawn: (fn) => { spawned = fn(cx); }};
  add(state, remote, item, cx);
  assert.deepEqual(edits, []);
  state.approval = { item, col: 'Doing' };
  add(state, remote, item, cx);
  await spawned;
  assert.equal(edits[0][6], text);
  assert.match(edits[0][7], /- remote-id: 42/);
  assert.match(state.error, /Could not safely update/);
  assert.equal(state.linkedSuggestions, undefined);
});


test('confirmed import writes the selected column and analyzes only a new Doing task', async () => {
  const original = '# Tasks\n\n## Next\n\n### Existing\n';
  const header = (value) => value.split('## ')[0];
  const h = new Function('checking', 'suggestionUrl', 'trackerLinkKey', 'readTextFile', 'writeTextFile', 'sourceHeader', 'suggestionInsert', 'parseTasks', 'setShared',
    `return ({${slice('  addSuggestion(s, source, item, cx)', '  refreshLocalLinks(s, cx, sourceId')}}).addSuggestion;`);
  for (const col of ['Backlog', 'Next', 'Doing']) {
    let contents = original, work;
    const calls = [];
    const item = { id: '42', name: 'Untrusted tracker title' };
    const state = {path:'/repo/.tasks.md', header:header(contents), project:{root:'/repo'}, autoFetch:{}, approval:{item,col}};
    const remote = {id:'source', values:{source:board}};
    const cx = {notify() {}, spawn: (fn) => { work = fn(cx); }};
    const add = h(() => false, suggestionUrl, trackerLinkKey, async () => contents,
      async (_path, next, expected) => { assert.equal(expected, contents); contents = next; }, header, suggestionInsert, parseTasks, () => {});
    const owner = {spawnTaskAgent: async (...args) => { calls.push(args); return {ok:true}; }};
    add.call(owner, state, remote, item, cx);
    await work;
    const task = linkedTasks(parseTasks(contents)).get(url);
    assert.equal(task.col, col);
    assert.equal(Boolean(task.task.meta.started), col === 'Doing');
    assert.equal(calls.length, col === 'Doing' ? 1 : 0);
    if (calls.length) {
      assert.match(calls[0][1], /Do not implement/);
      assert.doesNotMatch(calls[0][1], /Untrusted tracker title/);
      assert.equal(calls[0][3], true);
    }
    state.approval = {item,col};
    add.call(owner, state, remote, item, cx);
    await work;
    assert.equal(calls.length, col === 'Doing' ? 1 : 0);
  }
});

test('Navigation from a TaskBoard modal closes overlays before focusing the target', () => {
  const goToShell = /  goToShell\([\s\S]*?\n  \}/.exec(source)?.[0];
  const jumpToAgent = /  jumpToAgent\([\s\S]*?\n  \}/.exec(source)?.[0];
  assert.ok(goToShell && jumpToAgent, 'navigation helpers must exist');
  const calls = [];
  const nav = new Function('props', 'closeOverlay', 'run', `return ({${goToShell},${jumpToAgent}});`)(
    () => ({overlay:'peek'}), (id) => calls.push(['close', id]), (name, args) => calls.push(['run', name, args]));
  nav.goToShell('term-1', 'pane-1', {id:'space-1', active:false}, ['board', 'detail', 'peek']);
  assert.deepEqual(calls, [
    ['close', 'peek'], ['close', 'board'], ['close', 'detail'],
    ['run', 'space.select', {id:'space-1'}], ['run', 'pane.focus', {pane:'pane-1'}],
  ]);
  calls.length = 0;
  nav.jumpToAgent('term-1');
  assert.deepEqual(calls, [['close', 'peek'], ['run', 'agent.focus', {terminal:'term-1'}]]);
  assert.equal((source.match(/this\.jumpToAgent\(a\.address\)/g) ?? []).length, 3);
});

test('a peek opened from the TaskBoard modal carries its board overlay into Open', () => {
  const declaration = /function bigPeek\([\s\S]*?\n\}/.exec(source)?.[0];
  assert.ok(declaration, 'bigPeek helper must exist');
  let spec;
  const bigPeek = new Function('props', 'shared', 'closeOverlay', 'openOverlay', 'setShared',
    `${declaration}; return bigPeek;`)(
    () => ({overlay:'board-overlay'}), () => null, () => {}, (value) => { spec = value; return 'peek-overlay'; }, () => {});
  bigPeek({}, 'term-1');
  assert.equal(spec.layout.children[0].content.props.peekBar.detail.boardOverlay, 'board-overlay');
});

test('detail peek passes both parent overlays so Open closes them before shell focus', () => {
  const openDetail = slice('  openDetail(', '  appendTaskNote(');
  assert.match(openDetail, /boardOverlay: props\(\)\?\.overlay \?\? null/);
  const peekOpen = slice('      .when(homePane || Boolean(space)', '      .child(btn("tb-peek-close"');
  assert.match(peekOpen, /\[detail\?\.boardOverlay, detail\?\.detailOverlay, overlay\]/);
  assert.match(source, /this\.shellButton\(t, terminal, hit\?\.pane, space, props\(\)\.overlay, d\.boardOverlay\)/);
});

test('Add source is hidden in Suggestions and Run history views', () => {
  const start = source.indexOf('  sourceSetupView(t, s)');
  const footer = source.slice(source.indexOf('          .when(!draft && !preview', start), source.indexOf('\n  }', source.indexOf('          .when(!draft && !preview', start)));
  assert.match(footer, /!history && !suggestions && !s\.matchDetails/);
});

test('Suggestions inbox shows items grouped by project with scope filtering', () => {
  const first = {name:'Project A', machine:'mac', root:'/a', meta:{'suggest-source-alpha':board}, spaceId:'sp1'};
  const second = {name:'Project B', machine:'linux', root:'/b', meta:{'suggest-source-alpha':'https://linear.app/demo/team/HD/all', 'suggest-scope-alpha':'Review approved copy.'}, spaceId:'sp2'};
  const groups = [
    {project:first, source:sourceSettings(first.meta)[0], ids:['1', '2']},
    {project:second, source:sourceSettings(second.meta)[0], ids:['HD-1']},
  ];
  const labels = [], actions = new Map(), opened = [];
  const proxy = new Proxy({}, {get: (_target, key) => (...args) => {
    if (key === 'child' && typeof args[0] === 'string') labels.push(args[0]);
    if (key === 'when' && args[0]) args[1](proxy);
    return proxy;
  }});
  const view = new Function('v_flex', 'h_flex', 'div', 'svg', 'sourceProvider', 'sourceSettings', 'sourceItemKey', 'localStorage', 'closeOverlay', 'props', 'classificationRoute',
    `return ({${slice('  inboxView(t)', '  async autoFetchRequest').replace(/\n\n  inboxItemDetail\(t, sel\)/, '\n,\n  inboxItemDetail(t, sel)')}}).inboxView;`)(
    () => proxy, () => proxy, () => proxy, () => proxy, sourceProvider, sourceSettings,
    sourceItemKey, {getItem:(k)=>k==='taskboard.filter2'?storedFilter:null,setItem:()=>{},removeItem:()=>{}}, ()=>{}, ()=>({overlay:'test'}), classificationRoute);
  let filter;
  let storedFilter = null;
  const owner = {inboxProjects:[first, second], inboxState:new Map([['linux|/b/.tasks.md', {result:{sources:{alpha:{classifications:{'HD-1':'ready'}}}}}]]),
    suggestionGroups:(list) => groups.filter((g) => (list ?? [first, second]).includes(g.project)),
    filterDD: (_t, _kind, label, _active, items, pick) => { filter = {label, items, pick}; return proxy; },
    suggestionButton: (_t, label, action) => {actions.set(label, action); return proxy;},
    openSuggestionSource(project, source) { opened.push([project, source]); this.sourceSetup = {autoFetch:{}}; },
    sourceSetupView(_t, state, review) { return proxy; }};
  const cx = {notify() {}};
  view.call(owner, {});
  assert.equal(filter.label, 'All sources');
  assert.ok(labels.includes('3 ready to review · all projects — click an item'));
  assert.ok(labels.includes('Ready'), 'inbox renders saved assessment badges');
  assert.ok(!labels.includes('Click an item to review it.'));
  assert.deepEqual(opened, []);
  // Item-first: no 'Review · N' buttons, no 'No saved suggestions' for sources with items
  assert.ok(!labels.includes('No saved suggestions'));
  // Source filter should still work
  filter.pick(filter.items[1].key, cx);
  view.call(owner, {});
  assert.equal(filter.label, 'Monday · alpha · Project A');
  assert.deepEqual(opened, [[first, groups[0].source]]);
  filter.pick(null, cx);
  view.call(owner, {});
  assert.equal(filter.label, 'All sources');
  // Board scope filtering: a machine filter hides out-of-scope projects and their counts.
  labels.length = 0;
  storedFilter = JSON.stringify({m:'mac'});
  view.call(owner, {});
  assert.ok(labels.some((l) => l.startsWith('2 ready to review · machine scope')), 'machine scope hides Project B');
  assert.ok(labels.some((l) => l.includes('Tracker item 1')), 'scoped item visible');
  assert.ok(!labels.some((l) => l.includes('HD-1')), 'out-of-scope item hidden');
  // The modal-only override shows everything without changing the board filter.
  assert.ok(actions.has('All projects'), 'override toggle offered when scope is active');
  actions.get('All projects')(cx);
  view.call(owner, {});
  assert.equal(owner.inboxAllProjects, true);
  assert.ok(labels.includes('3 ready to review · all projects (override) — click an item'), 'override restores full list');
  assert.ok(labels.some((l) => l.includes('HD-1')), 'override shows out-of-scope item');
  // Toggling back restores board scope.
  actions.get('Board scope')(cx);
  view.call(owner, {});
  assert.equal(owner.inboxAllProjects, false);
  assert.ok(labels.some((l) => l.startsWith('2 ready to review · machine scope')));
  storedFilter = null;
  assert.match(source, /props: \{ inbox: projects, untracked \}/);
  assert.match(source, /suggestionGroups\(scopeProjects\(projects\)\)/);
});

test('Linear team URLs infer scope and deduplicate issue URLs with different slugs', () => {
  const team = 'https://linear.app/demo-workspace/team/HD/all';
  const issue = {id:'HD-42', url:'https://linear.app/demo-workspace/issue/HD-42/new-title', name:'New title'};
  assert.deepEqual(LINEAR_TEAM.exec(team).slice(1), ['demo-workspace', 'HD']);
  assert.equal(suggestionUrl(team, issue), issue.url);
  assert.equal(sourceItemKey(team, 'HD-42'), trackerLinkKey(issue.url));
  assert.equal(sourceItemKey(team, 'OTHER-42'), null);
  assert.equal(suggestionUrl(team.replace('/HD/', '/OTHER/'), issue), null);
  assert.equal(suggestionUrl(team.replace('demo-workspace', 'other'), issue), null);
  assert.equal(LINEAR_TEAM.test(team + '?view=1'), false);
  const text = '# Tasks\n## Done\n### Previous\n\nSee https://linear.app/demo-workspace/issue/HD-42/old-title.\n';
  assert.equal(importText(text, issue.url, issue), null);
  const [col] = parseTasks(importText('# Tasks\n', issue.url, issue, 'Next'));
  assert.equal(col.name, 'Next');
  assert.equal(col.tasks[0].meta['remote-provider'], 'linear');
  assert.equal(col.tasks[0].meta['remote-id'], 'HD-42');
  assert.equal(col.tasks[0].meta['remote-ref'], issue.url);
});

test('Linear Preview uses the saved source on the project machine and puts unlinked issues first', async () => {
  const team = 'https://linear.app/demo-workspace/team/HD/all';
  const source = {id:'web', values:{source:team, connection:`env-${'a'.repeat(64)}`}};
  const linked = {id:'HD-42', url:'https://linear.app/demo-workspace/issue/HD-42/new-title'};
  const todo = {id:'HD-43', url:'https://linear.app/demo-workspace/issue/HD-43/todo'};
  const text = '# Tasks\n## Done\n### Previous\n- ref: https://linear.app/demo-workspace/issue/HD-42/old-title\n';
  const run = new Function('MONDAY_BOARD', 'LINEAR_TEAM', 'checking', 'readTextFile', 'sourceHeader', 'parseTasks', 'linkedTasks', 'trackerLinkKey',
    `return ({${slice('  previewSource(s, source, cx)', '  addSuggestion(s, source, item, cx)')}}).previewSource;`)(
    /monday\.com/, LINEAR_TEAM, () => false, async () => text, () => '# Tasks', parseTasks, linkedTasks, trackerLinkKey);
  let work;
  const cx = {notify() {}, spawn(fn) { work = fn(cx); }};
  const state = {path:'/repo/.tasks.md', header:'# Tasks', machine:'fixture'};
  const owner = {async autoFetchRequest(...args) {
    assert.deepEqual(args, ['fixture', 'linear-preview', [state.path, 'web', team, source.values.connection, '']]);
    return {items:[linked, todo], more:true};
  }};
  run.call(owner, state, source, cx);
  await work;
  assert.equal(state.preview.provider, 'Linear');
  assert.equal(state.preview.scanned, 2);
  assert.equal(state.preview.linked, 1);
  assert.deepEqual(state.preview.items.map((item) => [item.id, item.linked]), [['HD-43', undefined], ['HD-42', 'Previous']]);
  assert.equal(state.preview.more, true);
});

test('Linear Run now confirms one source without enabling its schedule', () => {
  const actions = new Map(), calls = [];
  const widget = new Proxy({}, {get: (_target, key) => (...args) => {
    if (key === 'when' && args[0]) args[1](widget);
    return widget;
  }});
  const row = new Function('v_flex', 'h_flex', 'div', 'sourceProvider',
    `return ({${slice('  autoFetchSourceRow(t, s, source)', '  classificationControls(t, s, source)')}}).autoFetchSourceRow;`)(
    () => widget, () => widget, () => widget, sourceProvider);
  const owner = {
    autoFetchButton: (_theme, label, click, disabled) => { if (!disabled) actions.set(label, click); return widget; },
    autoFetchCommand: (...args) => calls.push(args),
  };
  const ref = `env-${'a'.repeat(64)}`;
  const url = 'https://linear.app/fixture/team/HD/all';
  const item = {id:'one', values:{source:url, connection:ref}};
  const state = {result:{active:true, installed:true, workerVersion:2, sources:{}}};
  const setup = {autoFetch:state, path:'/repo/.tasks.md', machine:'fixture'};
  const cx = {notify() {}};
  const render = () => { actions.clear(); row.call(owner, {}, setup, item); };
  render();
  assert.equal(actions.has('Enable auto fetch'), false);
  actions.get('Run now')(cx);
  assert.equal(calls.length, 0);
  render();
  actions.get('Confirm run')(cx);
  assert.deepEqual(calls, [['fixture', state, cx, 'run-now', [setup.path, 'one', url, ref, '']]]);
  state.confirm = {id:'one',op:'classify'};
  state.result.workerVersion = 3;
  render();
  assert.ok(!actions.has('Confirm run'), 'a model confirmation cannot arm a tracker read');
  assert.ok(actions.has('Enable auto fetch'));
  item.values['classification-context'] = 'description';
  actions.get('Run now')(cx);
  render();
  actions.get('Confirm run')(cx);
  assert.deepEqual(calls[1].slice(3), ['run-now', [setup.path, 'one', url, ref, '', 'description']]);
});

test('one existing source prompt round-trips with independent next action rules', () => {
  const team = 'https://linear.app/fixture/team/HD/all';
  const old = `# Tasks\r\n- project-name: Keep\r\n- suggest-source-web: ${team}\r\n- suggest-scope-web: Prior scope.\r\n`;
  assert.equal(sourceSettings(parseProjectMeta(old))[0].values.scope, 'Prior scope.');
  const scope = 'Owns: marketing pages\nReady: final copy with a check\nAsk when wording is missing';
  const header = editSourceHeader(old, 'web', {source:team, scope:JSON.stringify(scope), 'prompt-encoding':'json', 'ready-action':'backlog', 'clarification-action':'keep', 'classification-context':'description'}, '\r\n');
  assert.equal((header.match(/^- suggest-scope-web:/gm) ?? []).length, 1);
  assert.ok(header.startsWith('# Tasks\r\n- project-name: Keep\r\n'));
  const saved = sourceSettings(parseProjectMeta(header))[0];
  assert.equal(saved.values.scope, scope);
  assert.equal(saved.values['classification-context'], 'description');
  assert.equal(classificationRoute(saved, { classification:{decision:'ready', action:'spawn'} }).col, 'Backlog');
  assert.equal(classificationRoute(saved, { classification:{decision:'clarify'} }).question, false);
  assert.equal(classificationRoute(saved, { classification:{decision:'keep'} }).col, null);
  assert.equal(classificationRoute(saved, { classification:{decision:'run'} }), null);
  assert.equal(classificationRoute(saved, { classification:{decision:'ready'} }).next, 'Review · Add to Backlog');
  saved.values['ready-action'] = 'keep';
  assert.equal(classificationRoute(saved, { classification:{decision:'ready'} }).next, 'Leave in Suggestions');
  assert.equal(classificationRoute(saved, {}), null);
});

test('source editor renders one routing prompt with an opt-in template, example and action choices', () => {
  const excerpt = slice('  sourceSetupView(t, s, review = false)', '  startProjectNameEdit(info, cx)');
  const buckets = new Map();
  const widget = () => new Proxy({ text: [], handlers: {} }, { get(target, key, proxy) {
    return key in target ? target[key] : (...args) => {
      if (key === 'child' && typeof args[0] === 'string') { target.text.push(args[0]); buckets.set(args[0], target); }
      if (key === 'when' && args[0]) args[1](proxy);
      if (key === 'on_click') target.handlers.click = args[0];
      return proxy;
    };
  }});
  const input = (value) => ({ value:() => value, set_value:(next) => { value = next; }, focus() {} });
  const names = ['v_flex','h_flex','div','svg','Input','Textarea','linkedTasks','props'];
  const build = new Function(...names, `${helpers}\nreturn ({${excerpt}}).sourceSetupView;`)(
    widget, widget, widget, widget, {new:widget}, {new:widget}, linkedTasks, () => ({}));
  const t = {}, cx = {notify() {}, stop_propagation() {}};
  const s = {project:{name:'fixture',meta:{},columns:[]}, header:'# Tasks\n', autoFetch:{}, draft:{id:'web',
    inputs:Object.fromEntries(['source','scope','statuses','labels','interval','status-column'].map((key) => [key, input(key === 'source' ? 'https://linear.app/fixture/team/HD/all' : '')])),
    environmentFile:input(''), routing:{'classification-context':'metadata','ready-action':'next','clarification-action':'question'}}};
  const owner = {suggestionButton:(_theme, label, action) => widget().on_click((_e, c) => action(c)).child(label)};
  build.call(owner, t, s);
  assert.ok(buckets.has('Task routing prompt'));
  assert.ok(!buckets.has('Task selection prompt'));
  assert.ok(buckets.has('Next action rules'));
  assert.equal(s.draft.inputs.scope.value(), '');
  buckets.get('Insert template').handlers.click({}, cx);
  assert.match(s.draft.inputs.scope.value(), /This repo owns:.*\nReady when:.*\nNeeds clarification when:.*\nKeep in Suggestions when:/);
  buckets.get('See a filled example').handlers.click({}, cx);
  build.call(owner, t, s);
  assert.ok([...buckets.keys()].some((label) => label.startsWith('Example: ‘Change Contact us')));
  buckets.get('Review for Backlog').handlers.click({}, cx);
  assert.equal(s.draft.routing['ready-action'], 'backlog');
});

test('quick check controls disclose what is shared and require explicit confirmation', () => {
  const labels = [], actions = new Map(), requests = [];
  const widget = new Proxy({}, { get:(_t,key) => (...args) => {
    if (key === 'when' && args[0]) args[1](widget);
    if (key === 'child' && typeof args[0] === 'string') labels.push(args[0]);
    return widget;
  }});
  const control = new Function('v_flex','h_flex','div','appHome','AUTO_FETCH_ERRORS','createHash',
    `return ({${slice('  classificationControls(t, s, source)', '  classificationResult(t, source, item)')}}).classificationControls;`)(
    () => widget, () => widget, () => widget, () => '/home/config', {}, createHash);
  const owner = {autoFetchButton:(_t,label,act,disabled) => { if (!disabled) actions.set(label,act); return widget; }, autoFetchCommand:(...args) => requests.push(args)};
  const ref = `env-${'b'.repeat(64)}`, url = 'https://linear.app/fixture/team/HD/all', cx = {notify() {}};
  const source = {id:'web', values:{source:url, connection:ref, scope:'Use approved copy', statuses:'Todo', 'classification-context':'description'}};
  const header = '# Tasks\n- suggest-statuses-web: Todo\n';
  const headerHash = createHash('sha256').update(header).digest('hex');
  const state = {machine:'fixture', path:'/repo/.tasks.md', header, autoFetch:{result:{active:true, installed:true, workerVersion:3,
    sources:{web:{url,ref,success:1,next:2}}}}};
  const render = () => { actions.clear(); control.call(owner, {}, state, source); };
  render();
  assert.equal(actions.has('Enable automatic quick check'), false);
  actions.get('Classify saved')(cx);
  assert.deepEqual(requests, []);
  render();
  assert.ok(labels.some((label) => label.includes('short description') && label.includes('OpenAI')));
  actions.get('Confirm classify')(cx);
  assert.deepEqual(requests.map((r) => r.slice(3)), [['classify', [state.path,'web',url,ref,'','Use approved copy','description',headerHash]]]);
  state.autoFetch.confirm = null;
  state.autoFetch.result.workerVersion = 4;
  render();
  actions.get('Enable automatic quick check')(cx);
  assert.equal(requests.length, 1);
  render();
  assert.ok(labels.some((label) => label.includes('scheduled Linear reads also collect short description excerpts')));
  assert.ok(labels.some((label) => label.includes('Statuses: Todo')));
  state.header = '# Tasks\n';
  actions.get('Confirm automatic quick check')(cx);
  assert.equal(requests[1][3], 'class-enable');
  assert.equal(requests[1][4].at(-1), headerHash, 'confirmation stays bound to the settings originally shown');
  state.autoFetch.confirm = null;
  state.autoFetch.result.sources.web.error = 'incomplete';
  render();
  assert.ok(!actions.has('Classify saved'), 'an incomplete scan cannot be classified');
});

test('confirmed import copies the verified short assessment as notes without a model call or agent', async () => {
  const url = 'https://linear.app/demo/issue/HD-42/name';
  const team = 'https://linear.app/demo/team/HD/all';
  const original = '# Tasks\r\n- project-name: Fixture \u{1F680}\r\n\r\n## Doing\r\n\r\n### Original\r\n- agent: keep\r\n\r\nExisting notes.\r\n';
  const classification = {decision:'ready',reason:'The copy is approved.',summary:'Change the home page button.\r\n## Done\r\n### Surprise',evidence:'Check the homepage.',question:''};
  const item = {id:'HD-42',url,name:'Website copy',fingerprint:'fixture',classification};
  const source = {id:'web',values:{source:team,connection:'fixture'}};
  let contents = original, work, requests = 0, writes = 0, fresh = false;
  const add = new Function('checking','suggestionUrl','trackerLinkKey','readTextFile','writeTextFile','sourceHeader','suggestionInsert','parseTasks','setShared','createHash',
    `return ({${slice('  addSuggestion(s, source, item, cx)', '  refreshLocalLinks(s, cx, sourceId')}}).addSuggestion;`)(
    () => false, suggestionUrl, trackerLinkKey, async () => contents,
    async () => assert.fail('classified Add must use the worker lock'), sourceHeader, suggestionInsert, parseTasks, () => {}, createHash);
  const cx = {notify() {}, spawn(fn) { work = fn(cx); }};
  const s = {header:sourceHeader(original),path:'/repo/.tasks.md',project:{},autoFetch:{}};
  const owner = {async autoFetchRequest(_machine, action, args) {
    assert.equal(action,'import-classified');
    assert.deepEqual(args.slice(0, 8), [s.path,source.id,team,'fixture',item.id,item.fingerprint,JSON.stringify(classification),createHash('sha256').update(contents).digest('hex')]);
    requests++;
    if (!fresh) return {error:'classification-stale'};
    assert.doesNotMatch(args[9], /Existing notes/, 'only the insertion travels back to the project machine');
    const chars = [...contents], at = Number(args[8]);
    contents = chars.slice(0, at).join('') + args[9] + chars.slice(at).join('');
    writes++;
    return {};
  }, spawnTaskAgent() { assert.fail('cannot start development'); }};
  s.approval = {item,col:'Next'};
  add.call(owner,s,source,item,cx);
  await work;
  assert.equal(writes,0);
  assert.match(s.error,/quick check or task file changed/);
  fresh = true;
  s.approval = {item,col:'Next'};
  add.call(owner,s,source,item,cx);
  await work;
  assert.equal(requests,2);
  assert.equal(writes,1);
  const [next,doing] = parseTasks(contents);
  assert.equal(next.name,'Next');
  assert.equal(doing.tasks[0].meta.agent,'keep');
  assert.deepEqual(doing.tasks[0].notes,['Existing notes.']);
  assert.deepEqual(next.tasks[0].notes,[
    'Classification (AI suggestion, verify before use): Ready',
    'Reason: The copy is approved.',
    'Summary: Change the home page button. ## Done ### Surprise',
    'Evidence: Check the homepage.',
  ]);
  assert.equal((contents.match(/Classification \(AI suggestion/g) ?? []).length,1);
  assert.ok(!contents.replace(/\r\n/g,'').includes('\n'));
});
