const ui = id => document.getElementById(id);
const token = location.hash.slice(1);
const LANES = {code: 'Code', writing: 'Writing', research: 'Research', private: 'Private work'};
let view;                       // the server's last answer
let claims = [];
let clerkSession = null;
let dirty = false;

function add(parent, tag, text, className) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  parent.append(el);
  return el;
}
function button(parent, text, run, className) {
  const el = add(parent, 'button', text, className);
  el.type = 'button';
  el.onclick = run;
  return el;
}
async function call(action, fields) {
  const headers = {'Content-Type': 'application/json'};
  const bearer = await clerkSession?.getToken().catch(() => null);
  if (bearer) headers.Authorization = 'Bearer ' + bearer;
  const res = await fetch('/api/evidence-request', {method: 'POST', headers, cache: 'no-store',
    keepalive: action === 'practice-save', body: JSON.stringify({token, action, ...fields})});
  const reply = await res.json();
  if (reply.locked) throw Object.assign(new Error(), {locked: reply.locked});
  if (!res.ok) throw new Error(reply.error || 'That did not work. Try again.');
  // Anchor on receipt so time spent outside the editor still counts.
  const practice = reply.practice;
  if (practice?.deadline) practice.endsAt = Date.now() + (practice.deadline - practice.now) * 1000;
  return reply;
}
function say(text) { ui('message').textContent = ''; ui('message').textContent = text || ''; if (text) ui('message').scrollIntoView({block: 'nearest'}); }
async function step(control, run) {
  say('');
  control.disabled = true;
  try { await run(); } catch (error) { say(error.message); }
  control.disabled = false;
}
const day = value => new Date(value).toLocaleDateString('en-GB', {day: 'numeric', month: 'long'});

/* ---------------------------------------------------------------- claims */
function claimCard(claim, index) {
  const card = add(ui('claims'), 'div', '', 'card claim');
  const head = add(card, 'div', '', 'claim-head');
  add(head, 'b', LANES[claim.lane]);
  button(head, 'Remove', () => { claims.splice(index, 1); changed(); drawClaims(); (ui('claims').querySelector('input') || ui('lanes').querySelector('button')).focus(); }, 'plain')
    .setAttribute('aria-label', 'Remove this claim about ' + LANES[claim.lane].toLowerCase());
  const field = (label, key, tag, hint) => {
    const wrap = add(card, 'label', label);
    const control = add(wrap, tag);
    control.value = claim[key] || '';
    if (hint) control.placeholder = hint;
    control.oninput = () => { claim[key] = control.value; changed(); };
    return control;
  };
  field('What you did', 'text', 'input', claim.lane === 'private' ? 'Cut a payment system’s failures by half' : 'Bounded the worker queue in a Rust runtime').maxLength = 200;
  if (claim.lane === 'code' && view.work.length) {
    const wrap = add(card, 'label', 'Work from your GitHub account');
    const pick = add(wrap, 'select');
    pick.add(new Option('None of these, or a link instead', ''));
    for (const item of view.work) pick.add(new Option(item.title ? item.name + ': ' + item.title : item.name, item.name));
    pick.value = view.work.some(item => item.name === claim.item) ? claim.item : '';
    pick.onchange = () => { claim.item = pick.value; changed(); drawClaims(); };
  }
  if (claim.lane !== 'private' && !(claim.lane === 'code' && claim.item)) {
    const link = field('Link', 'link', 'input', 'https://');
    link.type = 'url';
    link.inputMode = 'url';
  }
  const note = field(claim.lane === 'private' ? 'The problem, what you chose, and what you would change' : 'Anything they should know (optional)', 'note', 'textarea');
  note.rows = claim.lane === 'private' ? 5 : 2;
  note.maxLength = 1500;
  if (claim.lane === 'private') add(card, 'p', 'Leave out names, figures and anything confidential.', 'muted');
}
function drawClaims() {
  ui('claims').replaceChildren();
  ui('claims').style.cssText = 'display:grid;gap:.8rem';
  claims.forEach(claimCard);
  ui('lanes').hidden = claims.length >= 5;
  allowPreview();
}
function changed() {
  dirty = true;
  ui('previewBox').hidden = true;      // a preview of older words would not be "exactly what they will see"
}
function drawReuse() {
  ui('reuse').replaceChildren();
  if (claims.length) return;
  for (const past of view.previous) {
    button(ui('reuse'), 'Start from what you wrote for ' + past.employer + ', ' + past.role, () => {
      claims = structuredClone(past.claims);
      changed();
      ui('reuse').replaceChildren();
      drawClaims();
    });
  }
}
function drawGithub() {
  const host = ui('github');
  host.replaceChildren();
  if (view.github) add(host, 'p', view.work.length ? '' : 'Signed in with GitHub as ' + view.github + '. We found no work there that we can check.', 'muted');
  else if (view.signed_in) {
    const p = add(host, 'p', '', 'muted');
    p.append('Add GitHub on ');
    Object.assign(add(p, 'a', 'your profile'), {href: '/profile', target: '_blank'});
    p.append(' if you want us to check public work, then reload this page.');
  } else {
    add(host, 'p', 'Optional: sign in and we can check public work on your GitHub account, so it reads “Backed”.', 'muted');
    button(host, 'Sign in', event => step(event.target, async () => { await loadClerk(); window.Clerk.openSignIn({forceRedirectUrl: location.href}); }), 'plain');
  }
}

/* ---------------------------------------------------------------- preview and answers */
function drawPreview() {
  const preview = {...view.preview};
  if (includePractice()) preview.practice = view.practice.report;
  window.renderEvidence(ui('preview'), preview);
  const host = ui('wrongs');
  host.replaceChildren();
  view.claims.forEach((claim, index) => {
    for (const fact of claim.facts) {
      const said = claims[index].disputes?.[fact.check];
      const open = () => {
        const card = add(host, 'div', '', 'card claim');
        const wrap = add(card, 'label', 'What is wrong with “' + fact.fact + '”?');
        const text = add(wrap, 'textarea');
        text.rows = 2;
        text.maxLength = 600;
        text.value = said || '';
        const save = button(card, 'Put my words first', () => step(save, async () => {
          claims[index].disputes = {...claims[index].disputes, [fact.check]: text.value};
          await preview();
        }));
        text.focus();
      };
      button(host, (said ? 'Change your answer to: ' : 'This is wrong: ') + fact.fact, event => { event.target.hidden = true; open(); }, 'plain').style.textAlign = 'left';
    }
    if (claim.state === 'explain') add(host, 'p', 'What was your part in “' + claim.text + '”? Add it under “Anything they should know”. They read your words first.', 'card');
  });
}
// The exercise lives on the private link. Only the report can be included in a preview.
let ticker;
let pending = Promise.resolve();
const includePractice = () => !!ui('includePractice')?.checked;
function allowPreview() {
  ui('previewButton').disabled = !claims.length && !includePractice();
}
function drawPractice() {
  clearInterval(ticker);
  const host = ui('practice');
  host.replaceChildren();
  const state = view.practice;
  if (!state) {
    add(host, 'p', 'Review a Python delivery service and a recorded agent patch. Five short parts, one attempt. Changes save here automatically. No camera, screen recording or live model.');
    add(host, 'p', 'Only you see the explained key. You can include the counts after you review them, or skip this entirely.', 'muted');
    const sample = add(host, 'details');
    add(sample, 'summary', 'Try a warm-up first');
    add(sample, 'p', 'A discount begins at 10 items. The patch checks units > 10. Which input reveals the bug?');
    const answer = add(sample, 'details');
    add(answer, 'summary', 'Show explanation');
    add(answer, 'p', 'Exactly 10. The new check misses the first qualifying order.');
    const label = add(host, 'label', '', 'pick');
    const extra = add(label, 'input');
    extra.type = 'checkbox';
    label.append('I need extra time (50 minutes)');
    const start = button(host, 'Start 25 minutes', () => step(start, async () => {
      view.practice = (await call('practice-start', {extra: extra.checked})).practice;
      drawPractice();
      ui('practiceHeading').focus();
    }), 'primary');
    extra.onchange = () => start.textContent = extra.checked ? 'Start 50 minutes' : 'Start 25 minutes';
    return;
  }
  ui('practiceBox').open = true;
  ui('own').hidden = false;
  const heading = add(host, 'h3', state.report ? 'Your private result' : 'Dispatch · Python');
  heading.id = 'practiceHeading';
  heading.tabIndex = -1;
  if (state.report) {
    window.renderEvidence(add(host, 'div'), {claims: [], practice: state.report});
    const key = add(host, 'details');
    add(key, 'summary', 'Review the answer key · only you can see this');
    for (const [i, item] of state.explanation.parts.entries()) {
      add(key, 'h4', state.report.parts[i].name);
      add(key, 'p', item.correct.join(' · '));
      add(key, 'p', item.why, 'muted');
    }
    for (const reason of state.explanation.reasons) add(key, 'p', reason);
    const label = add(host, 'label', '', 'pick');
    const tick = add(label, 'input');
    tick.id = 'includePractice';
    tick.type = 'checkbox';
    label.append('Include my practice report in the preview');
    tick.onchange = () => { changed(); allowPreview(); };
    allowPreview();
    return;
  }
  const bar = add(host, 'div', '', 'practice-bar');
  const clock = add(bar, 'b');
  clock.setAttribute('role', 'timer');
  const status = add(bar, 'span', 'Saved privately');
  status.setAttribute('role', 'status');
  const {brief, session, patch, parts} = state.exercise;
  add(host, 'p', brief);
  const trace = add(host, 'details');
  trace.open = true;
  add(trace, 'summary', 'Recorded session');
  for (const line of session) add(trace, 'p', line);
  const diff = add(host, 'details');
  diff.open = true;
  add(diff, 'summary', 'Proposed patch · dispatch.py');
  for (const [name, before, after] of patch) {
    add(diff, 'h4', name);
    add(diff, 'code', '− ' + before, 'muted');
    add(diff, 'code', '+ ' + after);
  }
  const form = add(host, 'form');
  const fields = [];
  parts.forEach(([title, hint, options, limit], i) => {
    const field = add(form, 'fieldset');
    fields.push(field);
    add(field, 'legend', (i + 1) + ' / 5  ·  ' + title);
    add(field, 'p', hint, 'muted');
    if (i === 3) {
      const table = add(field, 'table');
      for (const [name, price, ability] of [['Small', 1, 'Format'], ['Medium', 3, 'Also trace one helper'], ['Large', 8, 'Also reason across files']]) {
        const row = add(table, 'tr');
        add(row, 'th', name).scope = 'row';
        add(row, 'td', price + (price === 1 ? ' credit' : ' credits'));
        add(row, 'td', ability);
      }
    }
    options.forEach((option, n) => {
      if (i === 3) {
        const select = add(add(field, 'label', option), 'select');
        ['Choose size', 'Small', 'Medium', 'Large'].forEach((label, j) => select.add(new Option(label, j - 1)));
        select.value = state.answers[i][n];
      } else {
        const label = add(field, 'label', '', 'pick');
        const box = add(label, 'input');
        box.type = 'checkbox';
        box.value = n;
        box.checked = state.answers[i].includes(n);
        label.append(option);
        box.onchange = () => {
          if (field.querySelectorAll(':checked').length > limit) {
            box.checked = false;
            status.textContent = 'Choose up to ' + limit + '. Uncheck one first.';
            return;
          }
          save();
        };
      }
    });
  });
  const answers = () => fields.map((f, i) => Array.from(f.querySelectorAll(i === 3 ? 'select' : 'input:checked'), el => Number(el.value)));
  let count = 0;
  function save() {
    const version = ++count;
    status.textContent = 'Saving…';
    const data = answers();
    pending = pending.then(async () => {
      if (version !== count) return;
      const {practice} = await call('practice-save', {revision: state.revision, answers: data});
      state.revision = practice.revision;
      state.answers = practice.answers;
      if (version === count) status.textContent = 'Saved privately';
    }).catch(error => { status.textContent = 'Unsaved. ' + error.message; });
  }
  form.onchange = event => { if (event.target.matches('select')) save(); };
  const submit = add(form, 'button', 'Submit for my private result', 'primary');
  const failure = add(form, 'p');
  failure.setAttribute('role', 'alert');
  const end = state.endsAt;
  function tick() {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    clock.textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0') + ' left';
    if (!left) {
      clearInterval(ticker);
      for (const field of fields) field.disabled = true;
      submit.textContent = 'Time is up · submit saved answers';
    }
  }
  ticker = setInterval(tick, 1000);
  tick();
  form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = true;
    for (const field of fields) field.disabled = true;
    try {
      await pending;
      view.practice = (await call('practice-submit', {answers: answers(), revision: state.revision})).practice;
      ui('previewBox').hidden = true;
      drawPractice();
      ui('practiceHeading').focus();
    } catch (error) {
      submit.disabled = false;
      for (const field of fields) field.disabled = Date.now() >= end;
      failure.textContent = error.message;
    }
  };
}

async function preview() {
  await pending;
  take(await call('save', {claims}));
  dirty = false;
  ui('previewBox').hidden = false;
  drawClaims();
  drawPreview();
  ui('previewTitle').focus();
  ui('previewTitle').scrollIntoView({block: 'start'});
}

/* ---------------------------------------------------------------- the whole page */
function take(reply) {
  view = reply;
  claims = reply.claims.map(({text, lane, link, note, item, disputes}) => ({text, lane, link, note, item, disputes}));
}
function show(editing) {
  const {status, employer, role} = view;
  document.title = 'Evidence for ' + employer + ' | Employed';
  const shared = status === 'shared', open = status === 'open';
  ui('title').textContent = shared ? 'Shared with ' + employer :
    open ? employer + ' would like to see your work' : 'You are not sharing with ' + employer;
  ui('lead').textContent = shared ? 'They can see the page below since ' + day(view.shared_at) + '. You can change it or stop at any time.' :
    open ? 'It is for your application as ' + role + '. Sharing is optional.' :
    'They see “Chose not to share” and nothing else. It does not change your place in their list.';
  const terms = ui('terms');
  terms.replaceChildren();
  terms.hidden = !open;
  if (open) for (const line of [
    'They see only what you share, and only after you press Share. They cannot see that you opened this page.',
    'If you say no, they see “Chose not to share”. It does not change your place in their list.',
    'What you share is deleted ' + view.keep_days + ' days after they close the role. You can stop sharing before that.',
    'This link works until ' + day(view.expires_at) + '. You do not need an account.'
  ]) add(terms, 'li', line);
  ui('choices').hidden = editing || shared;
  ui('start').textContent = claims.length ? 'Continue' : 'Choose what to share';
  ui('decline').hidden = !open;
  ui('editor').hidden = !editing;
  ui('previewBox').hidden = true;
  ui('sharedBox').hidden = !shared || editing;
  if (shared) window.renderEvidence(ui('sharedView'), view.shared);
  ui('own').hidden = !claims.length && !shared && !view.practice;
  ui('consent').textContent = 'By sharing you agree that ' + employer + ' may read this for your application as ' + role + ', and that we keep it for them until ' + view.keep_days + ' days after they close the role, or until you stop sharing.';
  ui('share').textContent = shared ? 'Share the new version' : 'Share with ' + employer;
  if (editing) { drawPractice(); drawClaims(); drawReuse(); drawGithub(); }
}
async function loadClerk() {
  if (!window.Clerk) {
    const {clerkHost, clerkKey} = document.body.dataset;
    const script = (src, key) => new Promise((done, fail) => {
      const el = document.createElement('script');
      Object.assign(el, {src: 'https://' + clerkHost + src, async: true, crossOrigin: 'anonymous', onload: done, onerror: () => fail(new Error('Sign-in is unavailable. You can share without it.'))});
      if (key) el.dataset.clerkPublishableKey = clerkKey;
      document.head.append(el);
    });
    await script('/npm/@clerk/ui@1.47.2/dist/ui.browser.js');
    await script('/npm/@clerk/clerk-js@6.50.1/dist/clerk.browser.js', true);
  }
  await window.Clerk.load(window.__internal_ClerkUICtor ? {ui: {ClerkUI: window.__internal_ClerkUICtor}} : {});
  clerkSession = window.Clerk.session;
}
async function start() {
  if (!token) {
    ui('title').textContent = 'This page opens from a link';
    ui('lead').textContent = 'An employer sends it to you when they want to see your work. Use the full link from their message.';
    return;
  }
  // Someone already signed in to Employed is recognised; nobody is asked to sign in.
  if (document.cookie.includes('__client_uat=') && !document.cookie.includes('__client_uat=0')) await loadClerk().catch(() => {});
  try { take(await call('open')); }
  catch (error) {
    if (error.locked) {
      ui('title').textContent = 'This page is open in another browser';
      ui('lead').textContent = 'It is about an application to ' + error.locked.employer + ' as ' + error.locked.role + '. Go back to the browser you started in, or ask the employer for a new link.';
    } else { ui('title').textContent = 'This link does not open'; ui('lead').textContent = error.message; }
    return;
  }
  show(false);
  ui('title').focus();
}
for (const lane of ui('lanes').querySelectorAll('button')) lane.onclick = () => {
  claims.push({lane: lane.dataset.lane, text: '', link: '', note: '', item: ''});
  changed();
  drawClaims();
  ui('reuse').replaceChildren();
  ui('claims').lastElementChild.querySelector('input').focus();
};
ui('start').onclick = () => { show(true); ui('editorTitle').scrollIntoView({block: 'start'}); };
ui('edit').onclick = ui('start').onclick;
ui('previewButton').onclick = event => step(event.target, preview);
ui('share').onclick = event => step(event.target, async () => { take(await call('share', {claims, include_practice: includePractice()})); dirty = false; show(false); ui('title').focus(); scrollTo(0, 0); });
ui('later').onclick = event => step(event.target, async () => {
  if (dirty) take(await call('save', {claims}));
  dirty = false;
  show(false);
  say('Saved here. Nothing was sent. This link works until ' + day(view.expires_at) + '.');
});
ui('decline').onclick = event => step(event.target, async () => { take(await call('decline')); show(false); ui('title').focus(); });
ui('withdraw').onclick = event => step(event.target, async () => { take(await call('withdraw')); show(false); ui('title').focus(); });
ui('download').onclick = event => step(event.target, async () => {
  const mine = await call('download');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify({employer: mine.employer, role: mine.role, status: mine.status, claims: mine.claims, practice: mine.practice, shared: mine.shared}, null, 2)], {type: 'application/json'}));
  link.download = 'my-evidence.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
ui('erase').onclick = event => {
  if (!event.target.dataset.sure) { event.target.dataset.sure = '1'; event.target.textContent = 'Press again to delete'; return; }
  step(event.target, async () => {
    const gone = await call('delete');
    for (const id of ['editor', 'previewBox', 'sharedBox', 'choices', 'own', 'terms']) ui(id).hidden = true;
    ui('title').textContent = 'Deleted';
    ui('lead').textContent = 'Nothing you wrote for ' + gone.employer + ' is left here, and they can no longer see it. This link has stopped working.';
    ui('title').focus();
  });
};
addEventListener('beforeunload', event => { if (dirty) event.preventDefault(); });
addEventListener('hashchange', () => location.reload());
start();
