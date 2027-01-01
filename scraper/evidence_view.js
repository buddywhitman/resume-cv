// One applicant's evidence, drawn the same for the applicant's preview and for the employer.
// Every state has the same size, outline and colour. No red, no green, no order of merit.
(() => {
  const WORDS = {backed: 'Backed', explain: 'Needs an explanation'};
  const LANES = {code: 'Code', writing: 'Writing', research: 'Research'};
  const day = value => new Date(value).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'});
  const CSS = `
.ev { list-style: none; margin: 0; padding: 0; display: grid; gap: .7rem; }
.ev-claim { border: 1px solid var(--line); border-radius: .7rem; background: var(--surface); padding: .8rem .9rem; overflow-wrap: anywhere; }
.ev-top { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .3rem .8rem; align-items: baseline; }
.ev-top b { font-size: 1.05rem; }
.ev-state { border: 1px solid var(--ink); border-radius: 1rem; padding: .05rem .6rem; font-size: .8rem; font-weight: 700; color: var(--ink); background: transparent; }
.ev-claim p { margin: .45rem 0 0; white-space: pre-line; }
.ev-facts { list-style: none; margin: .5rem 0 0; padding: 0; display: grid; gap: .4rem; }
.ev-facts li { border-left: 2px solid var(--line); padding-left: .65rem; }
.ev-said { font-weight: 700; }
.ev-when { color: var(--muted); font-size: .85rem; }`;
  function el(parent, tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }
  function link(parent, url, text) {
    if (!/^https?:\/\//i.test(url)) return el(parent, 'span', text);
    const a = el(parent, 'a', text);
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer nofollow';
    return a;
  }
  function stateWords(claim) {
    if (claim.state === 'unchecked') return 'Could not be read on ' + day(claim.facts[0].observed_at);
    return WORDS[claim.state] || (claim.lane === 'private' ? 'Private work, described' : 'Self-attested');
  }
  window.renderEvidence = (host, evidence) => {
    if (!document.getElementById('evidenceCss')) {
      const style = el(document.head, 'style', CSS);
      style.id = 'evidenceCss';
    }
    host.replaceChildren();
    const list = el(host, 'ul', '', 'ev');
    for (const claim of evidence.claims) {
      const item = el(list, 'li', '', 'ev-claim');
      const top = el(item, 'div', '', 'ev-top');
      el(top, 'b', claim.text);
      el(top, 'span', stateWords(claim), 'ev-state');
      if (claim.lane !== 'private') el(item, 'span', LANES[claim.lane], 'ev-when');
      // The applicant's words come before anything we found.
      if (claim.note) el(item, 'p', claim.note);
      if (claim.link) {
        const p = el(item, 'p');
        link(p, claim.link, claim.link);
        if (claim.state !== 'backed') el(p, 'span', ' Shared by the applicant, not checked', 'ev-when');
      }
      if (!claim.facts.length) continue;
      const facts = el(item, 'ul', '', 'ev-facts');
      for (const fact of claim.facts) {
        const li = el(facts, 'li');
        if (fact.dispute) el(li, 'p', 'The applicant says this is wrong: “' + fact.dispute + '”', 'ev-said');
        link(li, fact.source_url, fact.fact);
        el(li, 'span', ' Read ' + day(fact.observed_at), 'ev-when');
      }
    }
    if (evidence.practice) {
      const report = evidence.practice;
      const box = el(host, 'section', '', 'ev-claim');
      el(box, 'b', 'Agent review · practice');
      el(box, 'p', report.limits);
      for (const part of report.parts) {
        const line = el(box, 'p', '', 'ev-top');
        el(line, 'span', part.name);
        el(line, 'strong', part.found + ' of ' + part.possible + ' matched · ' + part.extra + ' extra');
      }
      el(box, 'p', 'No band limits · ' + report.engineers + ' engineers in calibration. Task ' + report.task + ' · key ' + report.key, 'ev-when');
    }
    return list;
  };
})();
