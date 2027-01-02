const ui = id => document.getElementById(id);
const tabs = {edu:'edu_home',gov:'gov_home',vc:'vc_home',quant:'overview'};
// What the address may hold: opaque ids and filter values, never a name, email or login.
const FILTERS = {
  active: () => 'Active only',
  decision: v => ({'': 'Not decided yet', meet: 'Meet', hold: 'On hold', decline: 'Not advancing'})[v],
  stage: v => 'Stage: ' + v,
  req: v => ({met: 'Nothing to check', review: 'Something to check', read: 'Something to read', unknown: 'Something unanswered', unreadable: 'Answers could not be read'})[v],
  evidence: v => ({shared: 'Evidence shared', asked: 'Asked, no answer yet', declined: 'Chose not to share', links: 'Links given', none: 'No links given', unreadable: 'Form could not be read', not_asked: 'Links not asked'})[v],
  waiting: v => 'Waiting ' + v + ' days or more',
  source: () => 'Employed referrals'
};
// These two are on by default; removing the chip sets this value.
const RELEASED = {active: 'all', decision: 'any'};
const CHECK_WORDS = {meets: 'met', review: 'to check', read: 'to read', unknown: 'unanswered', unreadable: 'could not be read'};
const EVIDENCE_WORDS = {
  links: 'Shared in the application, not checked',
  none: 'No links given in the application.',
  not_asked: 'This role has no question for links.',
  unreadable: 'The application form could not be read. It is read again at the next sync.'
};
const DECISION_WORDS = {meet: 'Meet', hold: 'Hold', decline: 'Do not advance', note: 'Note', assign: 'Given to', undo: 'Undone', ask: 'Asked for evidence', assessment: 'Assessment'};
let seat;
let data = {rows: [], roles: []};
let state = new URLSearchParams(location.search);
let current = 0;
let generation = 0;
let opened = null;
let lastDecision = null;
let snackTimer;
const names = new Map();

function add(parent, tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined && text !== null && text !== '') el.textContent = text;
  if (className) el.className = className;
  parent.append(el);
  return el;
}
async function api(path, fields, write) {
  const token = await Clerk.session?.getToken();
  if (!token) throw new Error('Sign in to continue.');
  const options = {headers:{Authorization:'Bearer ' + token},cache:'no-store'};
  if (write) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(fields);
  } else if (fields) path += '?' + new URLSearchParams(fields);
  const res = await fetch(path,options);
  const reply = await res.json();
  if (!res.ok) throw Object.assign(new Error(reply.error || 'Request failed.'), {field: reply.field});
  return reply;
}
const read = fields => api('/api/employers', {org_key: seat.org_key, ...fields});
const write = fields => api('/api/employers', {org_key: seat.org_key, ...fields}, true);
function showError(error) {
  const status = ui('workspace').hidden ? ui('signInStatus') : ui('status');
  status.textContent = error.message;
  status.setAttribute('data-error', '');
}
function say(text) {
  ui('status').textContent = text;
  ui('status').removeAttribute('data-error');
}
function workspaceUrl(org,key) {
  const query = new URLSearchParams({org:org.org_key,workspace:key});
  return key === 'employers' ? '/employers?' + query : '/?view=intel&' + query + '#intel/' + tabs[key];
}
const providerName = id => id?.startsWith('frappe:') ? 'Frappe HR' : 'Ashby';
const shortName = id => 'Applicant ' + id.replace(/^frappe:/, '').slice(id.startsWith('frappe:') ? -5 : 0).slice(0, 5);
const nameOf = id => names.get(id) || shortName(id);
const days = n => n === null || n === undefined ? 'No date' : n === 0 ? 'Today' : n === 1 ? '1 day' : n + ' days';
function when(value) {
  const at = new Date(value), now = new Date();
  const time = at.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  return at.toDateString() === now.toDateString() ? time : at.toLocaleDateString([], {day: 'numeric', month: 'short'}) + ', ' + time;
}
function requirementText(counts) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (!total) return 'None set';
  if (counts.meets === total) return total + ' of ' + total + ' met';
  return Object.keys(CHECK_WORDS).filter(key => counts[key]).map(key => counts[key] + ' ' + CHECK_WORDS[key]).join(' · ');
}
const ASKED = {shared: 'Evidence shared', asked: 'Asked', declined: 'Chose not to share'};
const evidenceText = row => ASKED[row.asked] ? ASKED[row.asked] : row.evidence === 'links' ? row.links + (row.links === 1 ? ' link' : ' links') :
  ({none: 'No links given', not_asked: 'Not asked', unreadable: 'Could not be read'})[row.evidence];

/* ---------------------------------------------------------------- address */
function address(changes, push) {
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === '' || value === undefined) state.delete(key); else state.set(key, value);
  }
  const url = '/employers?' + state;
  history[push ? 'pushState' : 'replaceState']({drawer: push ? !!changes.app : !!(history.state?.drawer && state.get('app'))}, '', url);
}
function query() {
  const fields = {view: 'queue'};
  for (const key of ['role', 'page', ...Object.keys(FILTERS)]) if (state.get(key)) fields[key] = state.get(key);
  return fields;
}
const isOn = key => key in RELEASED ? state.get(key) !== RELEASED[key] : !!state.get(key);
function release(key) {
  address({[key]: RELEASED[key] || null, page: null});
  load().catch(showError);
}

/* ---------------------------------------------------------------- queue */
function skeleton() {
  const table = add(ui('list'), 'table', '', 'queue-table skeleton');
  table.setAttribute('aria-hidden', 'true');
  const body = add(table, 'tbody');
  for (let i = 0; i < 8; i++) { const tr = add(body, 'tr'); for (let c = 0; c < 5; c++) add(tr, 'td'); }
}
async function load({quiet, focus} = {}) {
  const mine = ++generation;
  if (!quiet) { ui('list').replaceChildren(); skeleton(); ui('actions').hidden = true; }
  let reply;
  try { reply = await read(query()); }
  catch (error) {
    if (mine !== generation) return;
    ui('list').replaceChildren();
    throw error;
  }
  if (mine !== generation) return;
  data = reply;
  if (reply.role && state.get('role') !== reply.role) address({role: reply.role});
  render(focus);
  loadNames().catch(() => {});
}
async function loadNames() {
  const missing = data.rows.map(row => row.id).filter(id => !names.has(id));
  if (!missing.length) return;
  const reply = await read({view: 'names', ids: missing.join(',')});
  for (const [id, name] of Object.entries(reply.names)) names.set(id, name);
  for (const button of ui('list').querySelectorAll('[data-open]')) button.textContent = nameOf(button.dataset.open);
  mark();
}
function renderRoles(role) {
  const list = ui('roleNav').querySelector('ul'), select = ui('role');
  list.replaceChildren();
  select.replaceChildren();
  for (const item of data.roles.filter(r => r.active)) {
    const button = add(add(list, 'li'), 'button');
    button.type = 'button';
    add(button, 'span', item.title);
    add(button, 'span', item.waiting, 'count').setAttribute('aria-label', item.waiting + ' waiting');
    if (item === role) button.setAttribute('aria-current', 'true');
    button.onclick = () => pickRole(item.id);
    add(select, 'option', item.title + ' (' + item.waiting + ')').value = item.id;
  }
  select.value = role?.id || '';
}
function pickRole(id) {
  for (const key of ['stage', 'page', 'app']) state.delete(key);
  address({role: id});
  load().catch(showError);
}
function renderChips() {
  for (const chip of ui('chips').querySelectorAll('.chip')) chip.remove();
  for (const key of Object.keys(FILTERS)) {
    if (!isOn(key)) continue;
    const label = FILTERS[key](state.get(key) || '');
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'chip';
    chip.dataset.chip = key;
    chip.textContent = label;
    chip.setAttribute('aria-label', 'Remove filter: ' + label);
    chip.onclick = () => release(key);
    ui('filters').before(chip);
  }
  const stage = ui('filters').querySelector('[data-filter=stage]');
  stage.replaceChildren(new Option('Any stage', ''), ...(data.stages || []).map(name => new Option(name, name)));
  for (const select of ui('filters').querySelectorAll('select')) select.value = state.get(select.dataset.filter) || '';
}
function empty(text, action, run) {
  const box = add(ui('list'), 'div', '', 'empty');
  add(box, 'p', text);
  if (action) { const button = add(box, 'button', action, 'primary'); button.type = 'button'; button.onclick = run; }
}
function renderEmpty(role) {
  const admin = seat.role === 'org_admin';
  if (!role) return admin ? empty('No role is set up yet.', 'Set up a role', openSetup) : empty(data.restricted ? 'No roles assigned. Ask your admin for access.' : 'Your admin is connecting the ATS.');
  if (!role.last_sync) return admin ? empty('No applications read yet.', 'Sync now', sync) : empty('No applications read yet. Your admin can start the first sync.');
  if (!data.applications) return empty('No applications for ' + role.title + ' yet. Last read ' + when(role.last_sync) + '.');
  const best = data.relax?.[0];
  const onlyDefaults = !Object.keys(FILTERS).some(key => !(key in RELEASED) && isOn(key)) && !state.get('decision');
  if (onlyDefaults && best?.filter === 'decision' && best.people) return empty('Everyone here has a decision.', 'Show all ' + best.people, () => release('decision'));
  if (best?.people) {
    const label = FILTERS[best.filter](state.get(best.filter) || '');
    return empty('No one matches these filters.', 'Remove “' + label + '” (' + best.people + (best.people === 1 ? ' person)' : ' people)'), () => release(best.filter));
  }
  empty('No one matches these filters together.', 'Clear filters', () => {
    for (const key of Object.keys(FILTERS)) state.delete(key);
    address({page: null});
    load().catch(showError);
  });
}
function banner(role) {
  const host = ui('banner');
  host.replaceChildren();
  if (role?.sync_state === 'failed') add(host, 'p', 'The last sync failed. ' + (role.last_sync ? 'You are seeing what was read ' + when(role.last_sync) + '.' : 'Nothing has been read yet.') + ' Check the ' + providerName(role.id) + ' connection.', 'note-bar');
  if (role?.sync_state === 'capped') add(host, 'p', 'Showing 500 applications of more. Older ones are not read.', 'note-bar');
}
function render(focus) {
  const role = data.roles.find(r => r.id === data.role);
  renderRoles(role);
  renderChips();
  banner(role);
  ui('queueTitle').textContent = role ? role.title : 'Applicants';
  ui('lastRead').textContent = role?.sync_state === 'running' ? 'Reading now' : role?.last_sync ? 'Last read ' + when(role.last_sync) : '';
  ui('sync').hidden = seat.role !== 'org_admin' || !role;
  ui('list').replaceChildren();
  ui('summary').textContent = role ? data.total + (data.total === 1 ? ' person' : ' people') + ' in this list' : '';
  ui('total').textContent = data.total ? data.total + (data.total === 1 ? ' person' : ' people') + ', longest waiting first' : '';
  const m = data.metrics;
  ui('metrics').textContent = !m?.decisions ? '' : m.decisions + (m.decisions === 1 ? ' decision' : ' decisions') +
    (m.median_seconds === null ? '' : ' · ' + m.median_seconds + ' s median from opening to deciding');
  ui('pager').hidden = data.pages < 2;
  ui('pageOf').textContent = data.page + ' of ' + data.pages;
  ui('prev').disabled = data.page <= 1;
  ui('next').disabled = data.page >= data.pages;
  ui('actions').hidden = !data.rows.length || !data.can_decide;
  if (!data.rows.length) return renderEmpty(role);
  const table = add(ui('list'), 'table', '', 'queue-table');
  add(table, 'caption', 'Applicants, longest waiting first', 'sr-only');
  const showDecision = data.rows.some(row => row.decision);
  const head = add(add(table, 'thead'), 'tr');
  for (const [text, cls] of [['Person'], ['Waiting', 'num'], ['Stage', 'opt'], ['Requirements'], ['Evidence'], ...(showDecision ? [['Decision', 'opt']] : []), ['With', 'opt'], ['In ' + providerName(role.id), 'opt']]) {
    add(head, 'th', text, cls).scope = 'col';
  }
  const body = add(table, 'tbody');
  data.rows.forEach((row, index) => {
    const tr = add(body, 'tr');
    tr.dataset.id = row.id;
    const person = add(tr, 'td', '', 'person');
    const button = add(person, 'button', nameOf(row.id));
    button.type = 'button';
    button.dataset.open = row.id;
    if (row.referral) add(person, 'span', 'Employed', 'tag').title = 'Came through Employed';
    add(tr, 'td', days(row.days), 'num');
    add(tr, 'td', row.stage, 'opt');
    add(tr, 'td', requirementText(row.requirements), 'reqs');
    add(tr, 'td', evidenceText(row), 'evid');
    if (showDecision) add(tr, 'td', row.decision ? DECISION_WORDS[row.decision] : 'None yet', 'opt');
    add(tr, 'td', row.with ? row.with.split('@')[0] : '', 'opt');
    const ats = add(add(tr, 'td', '', 'opt ats'), 'button', 'Open');
    ats.type = 'button';
    ats.tabIndex = -1;
    ats.setAttribute('aria-label', 'Open in ' + providerName(row.id));
    ats.onclick = event => { event.stopPropagation(); openAts(row.id); };
    button.onfocus = () => { current = index; mark(); };
    tr.onclick = () => { current = index; openDrawer(row.id); };
  });
  current = Math.min(current, data.rows.length - 1);
  mark();
  if (focus) focusRow();
}
const rowButtons = () => ui('list').querySelectorAll('[data-open]');
function mark() {
  const buttons = rowButtons();
  buttons.forEach((button, index) => {
    button.tabIndex = index === current ? 0 : -1;
    button.closest('tr').toggleAttribute('data-current', index === current);
  });
  ui('currentName').textContent = data.rows[current] ? nameOf(data.rows[current].id) : '';
}
function focusRow() {
  const button = rowButtons()[current];
  if (button) { button.focus({preventScroll: true}); button.closest('tr').scrollIntoView({block: 'nearest'}); }
}
async function move(step) {
  const next = current + step;
  if (next >= 0 && next < data.rows.length) { current = next; mark(); focusRow(); return true; }
  const page = data.page + step;
  if (page < 1 || page > data.pages) return false;
  address({page});
  current = step > 0 ? 0 : 24;
  await load({focus: true});
  return true;
}
async function openAts(id) {
  const tab = window.open('about:blank', '_blank');
  try {
    const reply = await read({view: 'ats', app: id});
    if (tab) { tab.opener = null; tab.location.replace(reply.url); } else location.assign(reply.url);
  } catch (error) { tab?.close(); showError(error); }
}

/* ---------------------------------------------------------------- decisions */
function snack(text, undoable) {
  clearTimeout(snackTimer);
  ui('snackText').textContent = text;
  ui('snackUndo').hidden = !undoable;
  // A modal dialog hides everything outside it, so the message goes where the person is.
  (ui('drawer').open ? ui('drawer') : ui('workspace')).append(ui('snack'));
  ui('snack').hidden = false;
  snackTimer = setTimeout(() => { ui('snack').hidden = true; }, 8000);
}
async function decide(id, fields) {
  const reply = await write({action: 'decide', application_id: id, ...fields});
  if (['meet', 'hold', 'decline'].includes(fields.kind)) {
    lastDecision = {id, decision: reply.id};
    snack(nameOf(id) + ': ' + DECISION_WORDS[fields.kind].toLowerCase(), true);
  }
  return reply;
}
async function decideRow(kind) {
  const row = data.rows[current];
  if (!row || !data.can_decide) return;
  try { await decide(row.id, {kind}); await load({quiet: true, focus: true}); }
  catch (error) { showError(error); }
}
async function undo() {
  if (!lastDecision) return;
  const {id, decision} = lastDecision;
  lastDecision = null;
  try {
    await write({action: 'decide', application_id: id, kind: 'undo', undoes: decision});
    snack(nameOf(id) + ': undone', false);
    await load({quiet: true});
    const back = data.rows.findIndex(row => row.id === id);
    if (back >= 0) current = back;
    mark();
    if (ui('drawer').open) fillDrawer(opened.id); else focusRow();
  } catch (error) { showError(error); }
}

/* ---------------------------------------------------------------- one applicant */
function openDrawer(id, {note, arrived} = {}) {
  if (!arrived) address({app: id}, !ui('drawer').open);
  if (!ui('drawer').open) ui('drawer').showModal();
  fillDrawer(id, note).catch(error => {
    ui('drawerBody').replaceChildren();
    add(ui('drawerBody'), 'p', error.message, 'note-bar').setAttribute('role', 'alert');
  });
}
function closeDrawer() {
  if (history.state?.drawer) history.back();
  else { address({app: null}); shut(); }
}
function shut() {
  if (ui('drawer').open) ui('drawer').close();
  opened = null;
  ui('workspace').append(ui('snack'));
  focusRow();
}
function factRow(list, title, stateText, words) {
  const item = add(list, 'li', '', 'fact-row');
  const top = add(item, 'div', '', 'top');
  add(top, 'span', title);
  add(top, 'span', stateText, 'state');
  if (words) add(item, 'q', words);
  return item;
}
async function fillDrawer(id, note) {
  const mine = opened = {id};                 // this opening, not just this person: closed and reopened is a new one
  ui('drawerName').textContent = nameOf(id);
  ui('drawerMeta').textContent = 'Loading…';
  ui('drawerBody').replaceChildren();
  ui('drawerFoot').replaceChildren();
  if (!note) ui('drawerName').focus();
  const app = await read({view: 'applicant', app: id});
  if (opened !== mine) return;
  opened = app;
  ui('drawerMeta').textContent = [app.role, app.stage, app.submitted_at ? 'applied ' + (app.days ? days(app.days) + ' ago' : 'today') : 'no date', app.referral && 'came through Employed'].filter(Boolean).join(' · ');
  ui('drawerAts').textContent = 'Open in ' + providerName(id);
  ui('drawerAts').onclick = () => openAts(id);
  const body = ui('drawerBody');
  body.scrollTop = 0;
  const packet = add(body, 'div', '', 'packet');
  const criteria = add(packet, 'section');
  add(criteria, 'h3', 'Requirements');
  const checks = add(criteria, 'ul');
  checks.id = 'drawerChecks';
  for (const check of app.requirements) factRow(checks, check.criterion, CHECK_WORDS[check.status]);
  if (!app.requirements.length) add(criteria, 'p', 'No requirements are set for this role.', 'muted');
  const ask = add(criteria, 'div');
  evidenceBlock(add(packet, 'section'), app);
  interviewBlock(add(packet, 'section'), app);
  add(body, 'h3', 'Links');
  if (app.evidence !== 'links') add(body, 'p', EVIDENCE_WORDS[app.evidence], 'muted');
  else {
    const list = add(body, 'ul');
    for (const url of app.links) {
      if (!/^https?:\/\//i.test(url)) continue;
      const item = add(list, 'li', '', 'fact-row');
      const link = add(item, 'a', url);
      link.href = url;
      link.rel = 'noopener noreferrer nofollow';
      link.target = '_blank';
    }
    add(body, 'p', EVIDENCE_WORDS.links, 'muted');
  }
  const past = add(body, 'div');
  past.id = 'drawerHistory';
  renderHistory(app.history);
  if (app.referral && seat.role === 'org_admin') {
    const host = add(body, 'div');
    read({view: 'start', app: id}).then(start => startBlock(host, {...app, start}))
      .catch(error => add(host, 'p', error.message, 'note-bar'));
  }
  if (app.can_export) {
    const button = add(add(body, 'p'), 'button', 'Download this applicant’s file');
    button.type = 'button';
    button.style.marginTop = '1.2rem';
    button.onclick = () => download(id).catch(showError);
  }
  if (app.can_decide && app.job === data.role) decisionBar(app, note);
  else if (app.can_decide) add(body, 'p', 'Open this person from their role to record a decision.', 'note-bar');
  if (app.requirements.length || seat) live(id, checks, ask).catch(error => {
    if (opened?.id === id) add(ask, 'p', 'The answers could not be read from ' + providerName(id) + ' just now. ' + error.message, 'note-bar');
  });
}
function interviewBlock(host, app) {
  const {questions, notes, can_submit} = app.panel;
  add(host, 'h3', 'Interview guide');
  const list = add(host, 'ol');
  for (const item of questions) add(list, 'li', item);
  if (can_submit) {
    const form = add(host, 'form');
    const label = add(form, 'label', 'Your observations');
    const note = add(label, 'textarea');
    note.required = true;
    note.maxLength = 4000;
    note.placeholder = 'What did they show? What would you follow up on?';
    add(form, 'p', 'Save once to reveal the team’s notes. Leave out personal details.', 'muted');
    const status = add(form, 'p');
    status.setAttribute('role', 'alert');
    const submit = add(form, 'button', 'Save & see debrief', 'primary');
    form.onsubmit = async event => {
      event.preventDefault();
      submit.disabled = true;
      try {
        await write({action: 'interview', application_id: app.id, note: note.value, questions});
        if (opened === app) await fillDrawer(app.id);
      } catch (error) { status.textContent = error.message; submit.disabled = false; }
    };
  }
  if (notes.length) {
    add(host, 'h3', 'Debrief');
    const grid = add(host, 'ul');
    for (const n of notes) factRow(grid, n.by, when(n.at), n.note);
  }
}
function evidenceBlock(host, app) {
  const {asked_at, shared_at, evidence, expired} = app.shared;
  const status = expired ? 'expired' : app.shared.status;
  host.replaceChildren();
  add(host, 'h3', status === 'shared' ? 'Evidence they chose to share' : 'Evidence');
  if (status === 'shared') {
    add(host, 'p', 'Shared ' + when(shared_at), 'muted');
    window.renderEvidence(add(host, 'div'), evidence);
    return;
  }
  if (status === 'expired') add(host, 'p', 'Asked ' + when(asked_at) + '. The link has run out without an answer.', 'muted');
  else if (status !== 'not_asked') { add(host, 'p', status === 'asked' ? 'Asked ' + when(asked_at) + '. You can decide without it.' : 'Chose not to share. You can decide without it.', 'muted'); return; }
  if (!app.can_ask) { add(host, 'p', 'Not asked.', 'muted'); return; }
  if (status === 'not_asked') add(host, 'p', 'You send each person a private link from ' + providerName(app.id) + '. They choose what you see, and can say no.', 'muted');
  const fail = add(host, 'p', '', 'note-bar');
  fail.setAttribute('role', 'alert');
  fail.hidden = true;
  const row = add(host, 'div', '', 'row');
  row.style.marginTop = '.5rem';
  const out = add(host, 'div');
  const go = async fields => {
    fail.hidden = true;
    try {
      const reply = await write({action: 'ask-evidence', role: app.job, ...fields});
      await read({view: 'names', ids: reply.links.map(l => l.id).slice(0, 25).join(',')}).then(r => { for (const [id, name] of Object.entries(r.names)) names.set(id, name); }).catch(() => {});
      row.remove();
      add(out, 'p', reply.links.length === 1 ? 'One link. It is shown only now and works for ' + reply.days + ' days.' : reply.links.length + ' links. They are shown only now and work for ' + reply.days + ' days.').style.margin = '.6rem 0';
      const box = add(add(out, 'label', 'Send each person their own link'), 'textarea');
      box.readOnly = true;
      box.rows = Math.min(8, reply.links.length + 1);
      box.value = reply.links.map(l => nameOf(l.id) + '\t' + l.url).join('\n');
      const copy = add(out, 'button', 'Copy');
      copy.type = 'button';
      copy.style.marginTop = '.5rem';
      copy.onclick = async () => { await navigator.clipboard.writeText(box.value).then(() => { copy.textContent = 'Copied'; }, () => box.select()); };
      load({quiet: true}).catch(() => {});
    } catch (error) { fail.textContent = error.message; fail.hidden = false; }
  };
  const all = add(row, 'button', 'Ask everyone at ' + app.stage);
  all.type = 'button';
  all.onclick = () => go({stage: app.stage});
  const one = add(row, 'button', 'Ask only this person');
  one.type = 'button';
  one.onclick = () => {
    one.remove();
    const label = add(row, 'label', 'Why only this person? Kept on record.');
    const why = add(label, 'input');
    why.maxLength = 400;
    const send = add(row, 'button', 'Make the link');
    send.type = 'button';
    send.onclick = () => go({application_id: app.id, reason: why.value});
    why.focus();
  };
}
async function live(id, checks, ask) {
  const reply = await read({view: 'answers', app: id});
  if (opened?.id !== id) return;
  if (reply.name) { names.set(id, reply.name); ui('drawerName').textContent = reply.name; mark(); }
  if (reply.answers.length) {
    checks.replaceChildren();
    for (const item of reply.answers) factRow(checks, item.criterion, CHECK_WORDS[item.status], item.answer);
    const questions = reply.answers.filter(item => item.question);
    if (questions.length) {
      add(ask, 'h3', 'Questions to ask');
      const list = add(ask, 'ul');
      for (const item of questions) add(list, 'li', item.question, 'fact-row');
    }
  }
}
function renderHistory(items) {
  const host = ui('drawerHistory');
  if (!host) return;
  host.replaceChildren();
  if (!items.length) return;
  add(host, 'h3', 'History');
  const list = add(host, 'ul');
  items.forEach(item => {
    const words = [item.reason, item.note].filter(Boolean).join('\n');
    const title = DECISION_WORDS[item.kind] + (item.kind === 'assign' ? ' ' + item.assignee_label : '') + (item.undone ? ' (undone)' : '');
    const row = factRow(list, title, when(item.at));
    if (words) add(row, 'p', words);
    add(row, 'p', item.actor_label);
  });
  const latest = items.find(item => ['meet', 'hold', 'decline'].includes(item.kind) && !item.undone);
  if (latest && data.can_decide) {
    const button = add(add(host, 'p'), 'button', 'Undo “' + DECISION_WORDS[latest.kind] + '”');
    button.type = 'button';
    button.style.marginTop = '.6rem';
    button.onclick = () => { lastDecision = {id: opened.id, decision: latest.id}; undo(); };
  }
}
function decisionBar(app, note) {
  const foot = ui('drawerFoot');
  foot.replaceChildren();
  const fail = add(foot, 'p', '', 'note-bar');
  fail.setAttribute('role', 'alert');
  fail.hidden = true;
  const form = add(foot, 'form');
  const noteLabel = add(form, 'label', 'Note');
  const text = add(noteLabel, 'textarea');
  text.id = 'noteText';
  text.rows = 2;
  text.maxLength = 4000;
  text.placeholder = 'Optional. The applicant may read it.';
  const reasonLabel = add(form, 'label', 'Reason, required');
  const reason = add(reasonLabel, 'select');
  add(reason, 'option', 'Choose a job-related reason').value = '';
  for (const item of data.reasons) add(reason, 'option', item).value = item;
  reasonLabel.hidden = true;
  const row = add(form, 'div', '', 'row');
  const act = (label, kind, cls) => {
    const button = add(row, 'button', '', cls);
    button.type = 'button';
    button.dataset.kind = kind;
    button.append(label);
    button.onclick = () => run(kind);
    return button;
  };
  const run = async kind => {
    fail.hidden = true;
    if (kind === 'decline' && reasonLabel.hidden) { reasonLabel.hidden = false; reason.focus(); return; }
    if (kind === 'decline' && !reason.value) { fail.textContent = 'Choose a reason first.'; fail.hidden = false; reason.focus(); return; }
    const buttons = row.querySelectorAll('button');
    buttons.forEach(button => { button.disabled = true; });
    try {
      const reply = await decide(app.id, {kind, note: text.value || null, reason: kind === 'decline' ? reason.value : null});
      if (kind === 'note') { text.value = ''; renderHistory(reply.history); snack('Note saved', false); }
      else { closeDrawer(); await load({quiet: true}); focusRow(); }
    } catch (error) { fail.textContent = error.message; fail.hidden = false; }
    buttons.forEach(button => { button.disabled = false; });
  };
  form.onsubmit = event => event.preventDefault();
  act('Meet', 'meet', 'primary').append(' ', Object.assign(document.createElement('kbd'), {textContent: 'M'}));
  act('Hold', 'hold').append(' ', Object.assign(document.createElement('kbd'), {textContent: 'H'}));
  act('Do not advance', 'decline');
  act('Save note', 'note');
  const giveLabel = add(row, 'label');
  add(giveLabel, 'span', 'With', 'sr-only');
  const give = add(giveLabel, 'select');
  add(give, 'option', 'Give to a colleague').value = '';
  for (const person of data.people) add(give, 'option', person.label).value = person.id;
  give.onchange = async () => {
    if (!give.value) return;
    try {
      const reply = await decide(app.id, {kind: 'assign', assignee: Number(give.value)});
      renderHistory(reply.history);
      snack('Given to ' + give.selectedOptions[0].textContent, false);
      load({quiet: true}).catch(() => {});
    } catch (error) { fail.textContent = error.message; fail.hidden = false; }
    give.value = '';
  };
  if (note) text.focus();
}
function startBlock(body, app) {
  if (!app.start.date && !app.start.can_confirm) return;
  add(body, 'h3', 'Start date');
  if (app.start.date) { add(body, 'p', 'Confirmed start ' + app.start.date + ' · ' + app.start.state); return; }
  const form = add(body, 'form');
  const date = add(add(form, 'label', 'Actual start date'), 'input');
  date.type = 'date';
  date.required = true;
  const label = add(form, 'label', '', 'check');
  const check = add(label, 'input');
  check.type = 'checkbox';
  check.required = true;
  label.append(' I confirm this person started work on this date');
  const submit = add(form, 'button', 'Confirm start');
  const fail = add(form, 'p');
  fail.setAttribute('role', 'alert');
  form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      await write({action: 'confirm-start', application_id: app.id, actual_start: date.value, attested: check.checked});
      await fillDrawer(app.id);
    } catch (error) { fail.textContent = error.message; submit.disabled = false; }
  };
}
async function download(id) {
  const file = await read({view: 'export', app: id});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], {type: 'application/json'}));
  link.download = 'applicant-' + id.replace(/[^A-Za-z0-9-]/g, '-') + '.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function step(by) {
  move(by).then(moved => { if (moved && data.rows[current]) openDrawer(data.rows[current].id); }).catch(showError);
}

/* ---------------------------------------------------------------- keyboard */
document.addEventListener('keydown', event => {
  if (!seat || ui('dashboard').hidden || ui('board').hidden || !ui('keysOn').checked) return;
  if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
  if (event.target.closest?.('input, select, textarea, [contenteditable]')) return;
  const inDrawer = ui('drawer').open;
  if (!inDrawer && event.target !== document.body && !event.target.closest?.('#list, #actions, #snack')) return;
  const key = event.key.toLowerCase();
  const kinds = {m: 'meet', h: 'hold'};
  if (key === 'j' || key === 'k') inDrawer ? step(key === 'j' ? 1 : -1) : move(key === 'j' ? 1 : -1).catch(showError);
  else if (key === 'u') undo();
  else if (key === 'n') inDrawer ? ui('noteText')?.focus() : data.rows[current] && openDrawer(data.rows[current].id, {note: true});
  else if (key === 'o') (inDrawer ? opened : data.rows[current]) && openAts((inDrawer ? opened : data.rows[current]).id);
  else if (kinds[key] && !event.repeat) inDrawer ? ui('drawerFoot').querySelector('[data-kind=' + kinds[key] + ']')?.click() : decideRow(kinds[key]);
  else return;
  event.preventDefault();
});
window.addEventListener('popstate', () => {
  const before = query();
  state = new URLSearchParams(location.search);
  if (!seat) return;
  const inSetup = !!state.get('setup') && seat.role === 'org_admin';
  if (inSetup && ui('setup').hidden) return void showSetup().catch(showError);
  if (!inSetup && !ui('setup').hidden) { ui('setup').hidden = true; ui('board').hidden = false; load({focus: true}).catch(showError); }
  const id = state.get('app');
  if (id) openDrawer(id, {arrived: true}); else if (ui('drawer').open) shut();
  if (JSON.stringify(before) !== JSON.stringify(query())) load().catch(showError);
});

/* ---------------------------------------------------------------- sync and setup */
async function sync() {
  const id = data.role;
  if (!id) return;
  const provider = providerName(id);
  ui('sync').disabled = true;
  say('Reading from ' + provider + '…');
  try {
    await write({action: 'sync', ashby_job_id: id});
    for (let tries = 0; tries < 90; tries++) {
      await new Promise(resolve => setTimeout(resolve, tries < 5 ? 700 : 3000));
      const role = (await read(query())).roles.find(item => item.id === id);
      if (role?.sync_state === 'running') continue;
      say(role?.sync_state === 'failed' ? '' : provider + ' sync complete.');
      if (data.role === id) await load({quiet: true});
      return;
    }
    say('Still reading. This page shows the result once it is done.');
  } catch (error) { showError(error); }
  finally { ui('sync').disabled = false; }
}
let setup = null;                       // {roles, defaults, minutes}
let form = {questions: [], policy: null};
function openSetup() { address({setup: '1', app: null}, true); showSetup().catch(showError); }
function closeSetup() {
  address({setup: null});
  ui('setup').hidden = true;
  ui('board').hidden = false;
  load({focus: true}).catch(showError);
}
async function showSetup() {
  ui('board').hidden = true;
  ui('setup').hidden = false;
  ui('setupBody').hidden = true;
  ui('setupTitle').focus();
  ui('setupState').textContent = 'Reading your roles…';
  clearWrong();
  ui('setupRole').replaceChildren(new Option('Loading…', ''));
  ui('setupRole').disabled = true;
  try { setup = await read({view: 'setup'}); }
  catch (error) { ui('setupState').textContent = ''; ui('setupRole').disabled = false; return wrong('role', 'Your roles could not be read. ' + error.message); }
  const named = {ashby: 'Ashby', frappe: 'Frappe HR'};
  ui('setupState').textContent = setup.connected.length ?
    setup.connected.map(key => named[key]).join(' and ') + ' connected, read every ' + setup.minutes + ' minutes' :
    'No ATS is connected yet. Ask Guaq Ops to connect yours, read-only.';
  const select = ui('setupRole');
  select.disabled = false;
  select.replaceChildren(new Option('Choose a role', ''));
  for (const [stateName, label] of [['new', 'Not set up'], ['open', 'Open here'], ['closed', 'Closed here']]) {
    const roles = setup.roles.filter(role => role.state === stateName);
    if (!roles.length) continue;
    const group = document.createElement('optgroup');
    group.label = label;
    for (const role of roles) group.append(new Option(role.title + (setup.connected.length > 1 ? ' (' + role.provider + ')' : ''), role.id));
    select.append(group);
  }
}
function wrong(field, message) {
  const host = [...ui('setup').querySelectorAll('.field')].find(el => el.dataset.field === field) || ui('setup').querySelector('.field');
  const note = add(host, 'p', message, 'wrong');
  note.setAttribute('role', 'alert');
  note.id = 'wrong-' + Math.random().toString(36).slice(2);
  const control = host.querySelector('.ask-body input, .ask-body select') || host.querySelector('select, input, textarea');
  if (control) { control.setAttribute('aria-describedby', note.id); control.setAttribute('aria-invalid', 'true'); control.focus(); control.scrollIntoView({block: 'center'}); }
}
function clearWrong() {
  for (const note of ui('setup').querySelectorAll('.wrong')) note.remove();
  for (const control of ui('setup').querySelectorAll('[aria-invalid]')) { control.removeAttribute('aria-invalid'); control.removeAttribute('aria-describedby'); }
}
async function pickSetupRole() {
  const id = ui('setupRole').value;
  clearWrong();
  ui('setupBody').hidden = true;
  ui('preview').hidden = true;
  if (!id) return;
  try { form = await read({view: 'form', role: id}); }
  catch (error) { return wrong('role', 'The application form could not be read. ' + error.message); }
  if (ui('setupRole').value !== id) return;
  const policy = form.policy, host = ui('questions');
  host.replaceChildren();
  // A requirement whose question has left the form stays visible, so it can be removed on purpose.
  const known = new Set(form.questions.map(q => q.id));
  for (const rule of policy?.rules || []) if (!known.has(rule.id)) form.questions.push({id: rule.id, label: rule.label + ' (no longer on the form)', type: rule.type || '', options: rule.options || (rule.allowed || []).map(v => [v, v])});
  for (const question of form.questions) askBlock(host, question, policy?.rules?.find(rule => rule.id === question.id));
  if (!form.questions.length) add(host, 'p', 'This role has no application form questions to check.', 'muted');
  const links = ui('linksField');
  links.replaceChildren(new Option('None', ''));
  for (const question of form.questions.filter(q => !q.options.length)) links.add(new Option(question.label, question.id));
  links.value = policy?.evidence_field || '';
  ui('retention').value = policy?.retention_days || setup.defaults.retention_days;
  ui('reasons').value = (policy?.reasons || setup.defaults.reasons).join('\n');
  ui('closeRole').hidden = setup.roles.find(role => role.id === id)?.state !== 'open';
  ui('setupBody').hidden = false;
}
function askBlock(host, question, rule) {
  const block = add(host, 'div', '', 'ask field');
  block.dataset.field = 'rule:' + question.id;
  block.dataset.question = question.id;
  const label = add(block, 'label', '', 'check');
  const use = add(label, 'input');
  use.type = 'checkbox';
  use.checked = !!rule;
  use.dataset.use = '';
  add(label, 'span', question.label);
  const body = add(block, 'div', '', 'ask-body');
  body.hidden = !rule;
  use.onchange = () => { body.hidden = !use.checked; clearWrong(); };
  if (question.options.length) {
    const box = add(body, 'fieldset', '', 'options');
    box.style.cssText = 'border:0;padding:0;margin:0';
    add(box, 'legend', 'Accepted answers for ' + question.label, 'sr-only');
    for (const [value, text] of question.options) {
      const option = add(box, 'label');
      const tick = add(option, 'input');
      tick.type = 'checkbox';
      tick.value = value;
      tick.dataset.accept = '';
      tick.checked = !!rule?.allowed?.includes(value.toLowerCase());
      option.append(text);
    }
  } else add(body, 'p', 'A person reads this answer.', 'muted');
  const name = add(add(body, 'label', 'Name in the applicant list'), 'input');
  name.maxLength = 120;
  name.dataset.label = '';
  name.value = rule?.label || question.label;
}
function setupFields() {
  const id = ui('setupRole').value;
  const rules = [];
  for (const block of ui('questions').querySelectorAll('.ask')) {
    if (!block.querySelector('[data-use]').checked) continue;
    const question = form.questions.find(q => q.id === block.dataset.question);
    rules.push({id: question.id, type: question.type, label: block.querySelector('[data-label]').value, options: question.options,
      ...(question.options.length ? {allowed: [...block.querySelectorAll('[data-accept]:checked')].map(tick => tick.value)} : {show: true})});
  }
  return {ashby_job_id: id, title: setup.roles.find(role => role.id === id)?.title || '', rules,
    evidence_field: ui('linksField').value, retention_days: ui('retention').value ? Number(ui('retention').value) : null,
    reasons: ui('reasons').value.split('\n').map(text => text.trim()).filter(Boolean)};
}
async function setupAction(button, run) {
  clearWrong();
  const text = button.textContent;
  button.disabled = true;
  button.textContent = 'Working…';
  try { await run(setupFields()); }
  catch (error) { wrong(error.field || 'role', error.message); }
  button.disabled = false;
  button.textContent = text;
}
const previewRole = () => setupAction(ui('previewRole'), async fields => {
  const reply = await write({action: 'preview-role', ...fields});
  const host = ui('preview');
  host.hidden = false;
  host.replaceChildren();
  if (!reply.people) { add(host, 'p', 'Nobody has applied to this role yet, so there is nothing to preview.'); return; }
  add(host, 'b', 'The last ' + reply.people + (reply.people === 1 ? ' application' : ' applications') + ', nothing saved yet');
  const kinds = Object.keys(CHECK_WORDS).filter(kind => reply.rules.some(rule => rule.counts[kind]));
  if (reply.rules.length) {
    const table = add(host, 'table');
    const head = add(add(table, 'thead'), 'tr');
    for (const text of ['Requirement', ...kinds.map(kind => CHECK_WORDS[kind])]) add(head, 'th', text).scope = 'col';
    const body = add(table, 'tbody');
    for (const rule of reply.rules) {
      const tr = add(body, 'tr');
      add(tr, 'td', rule.label);
      for (const kind of kinds) add(tr, 'td', String(rule.counts[kind] || 0));
    }
  }
  if (fields.evidence_field) add(host, 'p', reply.with_links + ' gave links.', 'muted');
  host.scrollIntoView({block: 'nearest'});
});
async function finishSetup(id, message) {
  for (const key of [...Object.keys(FILTERS), 'page']) state.delete(key);
  address({role: id, setup: null});
  ui('setup').hidden = true;
  ui('board').hidden = false;
  await load();
  say(message);
}
async function openTeam() {
  const {members, roles} = await read({view: 'team'});
  const member = ui('member'), scope = ui('scope'), jobs = ui('assignments');
  const status = ui('accessStatus'), save = ui('accessSave');
  const selected = () => members[member.selectedIndex];
  member.replaceChildren();
  for (const p of members) member.add(new Option(p.email + ' · ' + p.role, p.id));
  const details = () => {
    status.textContent = '';
    jobs.hidden = scope.value !== 'assigned';
    ui('accessHint').textContent = {
      assigned: 'Recruiters can request evidence and decide. Managers can decide. Interviewers can leave independent notes. Unassigned roles stay hidden.',
      original: selected().role === 'viewer' ? 'Read all roles.' : 'Review, decide and request evidence across all roles.',
      talent_lead: 'Review, decide and request evidence across all roles.',
      compliance: 'Read and export applicant files across all roles.',
      org_admin: 'All roles, setup, team access and start confirmations.'
    }[scope.value];
  };
  const render = () => {
    const p = selected();
    const admin = p.role === 'org_admin';
    scope.disabled = save.disabled = admin;
    scope.replaceChildren();
    const choices = admin ? {org_admin: 'Organisation admin'} : {
      original: 'Original access · ' + p.role, assigned: 'Selected roles only',
      talent_lead: 'Talent lead', compliance: 'Compliance'};
    for (const [value, text] of Object.entries(choices)) scope.add(new Option(text, value));
    if (!admin) scope.value = p.scope;
    jobs.replaceChildren();
    if (!roles.length) add(jobs, 'p', 'Set up a role before assigning duties.');
    for (const role of roles) {
      const select = add(add(jobs, 'label', role.title), 'select');
      select.dataset.job = role.id;
      for (const [value, text] of Object.entries({'': 'No access', recruiter: 'Recruiter', hiring_manager: 'Hiring manager', interviewer: 'Interviewer'})) select.add(new Option(text, value));
      select.value = p.duties[role.id] || '';
      select.onchange = details;
    }
    details();
  };
  member.onchange = render;
  scope.onchange = details;
  ui('teamForm').onsubmit = async event => {
    event.preventDefault();
    const p = selected();
    const duties = {};
    if (!jobs.hidden) for (const select of jobs.querySelectorAll('select')) {
      if (select.value) duties[select.dataset.job] = select.value;
    }
    const changes = {scope: scope.value, duties};
    const controls = [member, scope, save, ...jobs.querySelectorAll('select')];
    controls.forEach(el => el.disabled = true);
    status.textContent = 'Saving…';
    try {
      await write({action: 'set-access', member: p.id, ...changes});
      Object.assign(p, changes);
      status.textContent = 'Access saved for ' + p.email + '.';
    } catch (error) { status.textContent = error.message; }
    finally { controls.forEach(el => el.disabled = false); }
  };
  render();
  ui('team').showModal();
}
function wireSetup() {
  const admin = seat.role === 'org_admin';
  ui('teamOpen').hidden = !admin;
  ui('teamOpen').onclick = () => openTeam().catch(showError);
  ui('teamClose').onclick = () => ui('team').close();
  ui('setupOpen').hidden = !admin;
  if (!admin) return address({setup: null});
  ui('setupOpen').onclick = openSetup;
  ui('setupClose').onclick = closeSetup;
  ui('setupRole').onchange = () => pickSetupRole();
  ui('previewRole').onclick = previewRole;
  ui('closeRole').onclick = () => setupAction(ui('closeRole'), async fields => {
    if (ui('closeRole').dataset.sure !== fields.ashby_job_id) {
      ui('closeRole').dataset.sure = fields.ashby_job_id;
      wrong('retention_days', 'Closing hides this role’s applicants now and deletes them after ' + (fields.retention_days || setup.defaults.retention_days) + ' days. Press Close role again to confirm.');
      return;
    }
    await write({action: 'save-role', ...fields, active: false});
    await finishSetup(null, fields.title + ' is closed. You can open it again from Setup.');
  });
  ui('roleForm').onsubmit = event => {
    event.preventDefault();
    setupAction(ui('saveRole'), async fields => {
      await write({action: 'save-role', ...fields});
      await finishSetup(fields.ashby_job_id, '');
      sync();
    });
  };
}

/* ---------------------------------------------------------------- start */
async function start() {
  if (!window.Clerk) throw new Error('Sign-in is unavailable.');
  const options = {signInForceRedirectUrl:location.pathname + location.search};
  if (window.__internal_ClerkUICtor) options.ui = {ClerkUI: window.__internal_ClerkUICtor};
  await Clerk.load(options);
  if (!Clerk.session) {
    for (const id of ['signIn', 'headerSignIn']) {
      const button = ui(id);
      button.hidden = false;
      button.onclick = () => Clerk.openSignIn({forceRedirectUrl:location.pathname + location.search});
    }
    return;
  }
  document.body.classList.add('signed-in');
  for (const id of ['landing', 'publicNav', 'publicFooter']) ui(id).hidden = true;
  ui('workspace').hidden = false;
  ui('signOut').hidden = false;
  ui('signOut').onclick = () => Clerk.signOut({redirectUrl:'/employers'});
  say('Loading your workspace…');
  const reply = await api('/api/workspaces');
  const requested = state.get('org');
  seat = reply.organizations.find(org => org.workspaces.includes('employers') && (!requested || org.org_key === requested));
  const menu = ui('workspaces').querySelector('.menu-list');
  for (const org of reply.organizations) for (const key of org.workspaces) {
    if (key !== 'employers' && !tabs[key]) continue;
    // Workspace changes require a live session. A link here invites speculative
    // requests for an uncacheable tenant page before the user switches.
    const link = add(menu, 'button', org.name + ' · ' + reply.workspaces[key]);
    link.type = 'button';
    link.dataset.workspace = key;
    link.onclick = () => location.assign(workspaceUrl(org, key));
    if (org === seat && key === 'employers') link.setAttribute('aria-current','page');
  }
  ui('workspaces').hidden = menu.children.length < 2;
  if (!seat) {
    say('This sign-in has no Employers seat for the selected organisation. Contact Guaq Ops.');
    return;
  }
  address({org: seat.org_key, workspace: 'employers'});
  ui('title').textContent = seat.name;
  document.title = seat.name + ' applicants | Employed';
  say('');
  ui('dashboard').hidden = false;
  wireSetup();
  let closed = false;
  try { closed = localStorage.getItem('employers.nav') === 'closed'; ui('keysOn').checked = localStorage.getItem('employers.keys') !== 'off'; } catch {}
  const nav = shutNav => {
    ui('board').classList.toggle('nav-closed', shutNav);
    ui('navToggle').textContent = shutNav ? 'Show roles' : 'Hide roles';
    ui('navToggle').setAttribute('aria-expanded', String(!shutNav));
    try { localStorage.setItem('employers.nav', shutNav ? 'closed' : 'open'); } catch {}
  };
  nav(closed);
  ui('navToggle').onclick = () => nav(!ui('board').classList.contains('nav-closed'));
  ui('keysOn').onchange = () => { try { localStorage.setItem('employers.keys', ui('keysOn').checked ? 'on' : 'off'); } catch {} };
  ui('role').onchange = () => pickRole(ui('role').value);
  for (const select of ui('filters').querySelectorAll('select')) select.onchange = () => {
    address({[select.dataset.filter]: select.value, page: null});
    current = 0;
    load().catch(showError);
  };
  ui('sync').onclick = sync;
  ui('prev').onclick = () => { address({page: data.page - 1}); current = 0; load({focus: true}).catch(showError); };
  ui('next').onclick = () => { address({page: data.page + 1}); current = 0; load({focus: true}).catch(showError); };
  for (const button of ui('actions').querySelectorAll('button')) button.onclick = () => {
    const id = data.rows[current]?.id;
    if (!id) return;
    if (button.dataset.do === 'open') openDrawer(id);
    else if (button.dataset.do === 'note') openDrawer(id, {note: true});
    else decideRow(button.dataset.do);
  };
  ui('snackUndo').onclick = undo;
  ui('drawerClose').onclick = closeDrawer;
  ui('drawer').addEventListener('cancel', event => { event.preventDefault(); closeDrawer(); });
  ui('drawer').onclick = event => { if (event.target === ui('drawer')) closeDrawer(); };
  document.addEventListener('click', event => {
    for (const menuBox of document.querySelectorAll('.menu[open]')) if (!menuBox.contains(event.target)) menuBox.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const menuBox = document.querySelector('.menu[open]');
    if (menuBox) { menuBox.open = false; menuBox.querySelector('summary').focus(); }
  });
  if (state.get('setup')) return showSetup();
  await load({focus: !state.get('app')});
  if (state.get('app')) {
    const index = data.rows.findIndex(row => row.id === state.get('app'));
    if (index >= 0) { current = index; mark(); }
    openDrawer(state.get('app'), {arrived: true});
  }
}
document.querySelector('.preview-stages').addEventListener('change', event => {
  for (const panel of document.querySelectorAll('[data-preview-stage]')) {
    panel.hidden = panel.dataset.previewStage !== event.target.value;
  }
});
start().catch(showError);
