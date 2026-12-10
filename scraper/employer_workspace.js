const ui = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const tabs = {edu:'edu_home',gov:'gov_home',vc:'vc_home',quant:'overview'};
let seat;
let applications = [];
let generation = 0;
function add(parent, tag, text) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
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
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || 'Request failed.');
  return data;
}
function showError(error) {
  const status = ui('workspace').hidden ? ui('signInStatus') : ui('status');
  status.textContent = error.message;
  status.setAttribute('data-error', '');
}
function workspaceUrl(org,key) {
  const query = new URLSearchParams({org:org.org_key,workspace:key});
  return key === 'employers' ? '/employers?' + query : '/?view=intel&' + query + '#intel/' + tabs[key];
}
function findings(article, title, items) {
  if (!Array.isArray(items) || !items.length) return;
  add(article,'h4',title);
  const list = add(article,'ul');
  for (const item of items) {
    const li = add(list,'li');
    const label = [item.criterion || item.label || item.kind, item.status || item.support].filter(Boolean).join(' · ');
    if (item.url?.startsWith('https://github.com/')) {
      const link = add(li,'a',label || 'View evidence');
      link.href = item.url;
      link.rel = 'noreferrer';
      link.target = '_blank';
    } else li.textContent = label;
    const details = [
      item.context,
      item.created_at && 'Created ' + item.created_at.slice(0,10),
      item.merged_at && 'Merged ' + item.merged_at.slice(0,10),
      item.title,
      item.author && 'GitHub author ' + item.author,
      Number.isInteger(item.sample_originals) && item.sample_originals + ' original / ' + item.sample_forks + ' forks in sample',
      Number.isInteger(item.sample_pushed_90d) && item.sample_pushed_90d + ' sampled repos pushed to in 90 days',
      item.languages && Object.entries(item.languages).map(([lang,bytes]) => lang + ' ' + bytes.toLocaleString() + ' bytes').join(', ')
    ].filter(Boolean);
    if (details.length) add(li,'span',' · ' + details.join(' · '));
    if (item.quote) add(add(li,'div'),'q',item.quote);
  }
}
function addStartForm(article,app) {
  const form = add(article,'form');
  const date = add(add(form,'label','Actual start date'),'input');
  date.type = 'date';
  date.required = true;
  const label = add(form,'label');
  label.className = 'check';
  const check = add(label,'input');
  check.type = 'checkbox';
  check.required = true;
  label.append(' I confirm this person started work on this date');
  const submit = add(form,'button','Confirm start');
  form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      await api('/api/employers',{action:'confirm-start',org_key:seat.org_key,application_id:app.application_id,actual_start:date.value,attested:check.checked},true);
      await loadRole(ui('role').value);
    } catch (error) { showError(error); submit.disabled = false; }
  };
}
function addReviewForm(article, app) {
  const form = add(article, 'form');
  const verdict = add(add(form, 'label', 'Evidence assessment '), 'select');
  for (const [value, label] of Object.entries({
    '': 'Choose an assessment', supported: 'Supported', mixed: 'Mixed',
    unsupported: 'Unsupported', insufficient: 'Insufficient evidence'
  })) add(verdict, 'option', label).value = value;
  verdict.required = true;
  verdict.value = app.review_verdict || '';
  const minutes = add(add(form, 'label', ' Review minutes (optional) '), 'input');
  minutes.type = 'number';
  minutes.min = '1';
  minutes.max = '240';
  minutes.value = app.review_minutes ?? '';
  const submit = add(form, 'button', 'Save assessment');
  const status = add(form, 'span');
  status.setAttribute('role', 'status');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    submit.disabled = true;
    const job = ui('role').value;
    try {
      await api('/api/employers', {
        action: 'save-review', org_key: seat.org_key, application_id: app.application_id,
        verdict: verdict.value, minutes: minutes.value ? Number(minutes.value) : null
      }, true);
      if (ui('role').value === job) {
        await loadRole(job);
        ui('status').textContent = 'Evidence assessment saved.';
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
}

const providerName = id => id?.startsWith("frappe:") ? "Frappe HR" : "Ashby";

function renderApplications() {
  const host = ui('applications');
  host.replaceChildren();
  const referrals = applications.filter(app => app.referral_verified);
  const visible = ui('source').value === 'all' ? applications : referrals;
  ui('summary').textContent = visible.length + ' applications in view · ' + referrals.length + ' verified Employed referrals';
  if (!visible.length) add(host,'p','No applications in this view.');
  for (const app of visible) {
    const article = add(host,'article');
    add(article,'h3',providerName(app.application_id) + ' application ' + app.application_id.replace(/^frappe:/,''));
    add(article,'p',app.ats_status || 'Status unavailable');
    if (app.referral_verified) add(article,'span','Verified Employed referral').className = 'badge';
    const proof = app.findings || {};
    findings(article,'Eligibility',proof.eligibility);
    findings(article,'Work evidence',proof.evidence);
    if (!proof.evidence?.length) add(article,'p','No linked public evidence available. Review private or alternative evidence in ' + providerName(app.application_id) + '.');
    findings(article,'Model-assisted claim review',proof.model);
    if (seat.role === 'analyst' || seat.role === 'org_admin') addReviewForm(article, app);
    if (app.actual_start) add(article,'p','Confirmed start ' + app.actual_start + ' · ' + app.commission_state);
    else if (seat.role === 'org_admin' && app.referral_verified && app.ats_status.toLowerCase() === (app.application_id.startsWith('frappe:') ? 'accepted' : 'hired')) addStartForm(article,app);
  }
}
async function loadRole(job) {
  const current = ++generation;
  const result = await api('/api/employers',{org_key:seat.org_key,ashby_job_id:job || ''});
  if (current !== generation) return;
  const select = ui('role');
  select.replaceChildren();
  for (const role of result.roles.filter(role => role.active)) add(select,'option',role.title).value = role.ashby_job_id;
  select.value = result.active_job || '';
  ui('sync').textContent = 'Sync from ' + providerName(result.active_job);
  ui('sync').hidden = seat.role !== 'org_admin' || !result.active_job;
  const metrics = result.review_metrics;
  ui('review-metrics').textContent = metrics ? [
    metrics.reviewed + ' of ' + metrics.applications + ' reviewed',
    metrics.with_evidence + ' with linked evidence',
    metrics.with_model_findings + ' with model findings',
    metrics.supported + ' of ' + metrics.reviews + ' assessments marked supported',
    metrics.median_minutes === null ? '' : 'Median review ' + metrics.median_minutes + ' min'
  ].filter(Boolean).join(' · ') : '';
  applications = result.applications;
  renderApplications();
}
async function sync() {
  const id = ui('role').value;
  const button = ui('sync');
  const provider = providerName(id);
  button.disabled = true;
  ui('status').textContent = 'Queuing ' + provider + ' sync…';
  ui('status').removeAttribute('data-error');
  try {
    await api('/api/employers',{action:'sync',org_key:seat.org_key,ashby_job_id:id},true);
    for (let tries = 0; tries < 30; tries++) {
      await new Promise(resolve => setTimeout(resolve,4000));
      const update = await api('/api/employers',{org_key:seat.org_key,ashby_job_id:id});
      const status = update.roles.find(role => role.ashby_job_id === id)?.sync_state;
      if (status === 'running') continue;
      ui('status').textContent = status === 'failed' ? 'Sync failed. Check the ' + provider + ' connection and retry.' :
        status === 'capped' ? 'Synced up to the 500-application pilot limit.' : provider + ' sync complete.';
      if (ui('role').value === id) await loadRole(id);
      return;
    }
    ui('status').textContent = 'Sync is still running. You can refresh this workspace later.';
  } catch (error) { showError(error); }
  finally { button.disabled = false; }
}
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
  for (const id of ['landing', 'publicNav', 'publicFooter']) ui(id).hidden = true;
  ui('workspace').hidden = false;
  ui('status').textContent = 'Loading your workspace…';
  ui('signOut').hidden = false;
  ui('signOut').onclick = () => Clerk.signOut({redirectUrl:'/employers'});
  const data = await api('/api/workspaces');
  const requested = params.get('org');
  seat = data.organizations.find(org => org.workspaces.includes('employers') && (!requested || org.org_key === requested));
  for (const org of data.organizations) for (const key of org.workspaces) {
    if (key !== 'employers' && !tabs[key]) continue;
    const text = org.name + ' · ' + data.workspaces[key];
    const link = add(ui('workspaces'),'a',text);
    link.href = workspaceUrl(org,key);
    if (org === seat && key === 'employers') link.setAttribute('aria-current','page');
    if (key !== 'employers') add(ui('intel'),'a',text).href = link.href;
  }
  ui('workspaces').hidden = false;
  if (!seat) {
    ui('status').textContent = 'This sign-in has no Employers seat for the selected organisation. Contact Guaq Ops.';
    return;
  }
  if (!requested) history.replaceState(null,'',workspaceUrl(seat,'employers'));
  ui('title').textContent = seat.name;
  ui('status').textContent = '';
  ui('dashboard').hidden = false;
  ui('setup').hidden = seat.role !== 'org_admin';
  ui('source').onchange = renderApplications;
  ui('role').onchange = () => loadRole(ui('role').value).catch(showError);
  ui('sync').onclick = sync;
  ui('roleForm').onsubmit = async event => {
    event.preventDefault();
    const form = new FormData(event.target);
    const requisition = String(form.get('ashby_job_id')).trim();
    const role = form.get('provider') === 'frappe' ? 'frappe:' + requisition.replace(/^frappe:/, '') : requisition;
    try {
      await api('/api/employers',{
        action:'save-role',org_key:seat.org_key,title:form.get('title'),
        ashby_job_id:role,evidence_field:form.get('evidence_field'),
        rules:JSON.parse(form.get('rules') || '[]'),
        criteria:String(form.get('criteria') || '').split('\n').map(text => text.trim()).filter(Boolean),
        model_enabled:form.has('model')
      },true);
      await loadRole(role);
      event.target.reset();
    } catch (error) { showError(error); }
  };
  await loadRole();
}
document.querySelector('.preview-stages').addEventListener('change', event => {
  for (const panel of document.querySelectorAll('[data-preview-stage]')) {
    panel.hidden = panel.dataset.previewStage !== event.target.value;
  }
});
start().catch(showError);
