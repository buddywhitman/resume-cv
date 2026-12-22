"""The owner's one page: what to apply to now, with the tailored résumé, the form answers and the outreach for each role.

    python jobhunt/queue_page.py            # writes .jobhunt-state/QUEUE.md and .jobhunt-state/queue.html
No model calls. Run by run.py scout after packets are built, so the page is always current on the state branch.
"""
import datetime as dt
import html
import json
import os
import re

import contacts
import tracker

REPO = "https://github.com/buddywhitman/resume-cv"          # change when the vault moves to its own repository
BRANCH = "jobhunt-state"
READY = ("tailored", "dry_run_ok")
DONE = ("applied", "acknowledged", "assessment", "interview", "offer", "rejected", "ghosted")


def link(jid, name, raw=False):
    return "%s/%s/%s/applications/%s/%s" % (REPO, "raw" if raw else "blob", BRANCH, jid, name)


def outreach_text(d):
    """Every outreach*.md in the packet, not only outreach.md: later rounds (new hosts, send order, replies) live in sibling files, and the page showed stale notes without them.
    One file: its text. Several: newest file first, each section headed by its file name."""
    names = sorted([f for f in os.listdir(d) if re.match(r"^outreach.*\.md$", f)] if os.path.isdir(d) else [],
                   key=lambda f: -os.path.getmtime(os.path.join(d, f)))
    parts = [(f, open(os.path.join(d, f), encoding="utf-8").read().strip()) for f in names]
    if len(parts) <= 1:
        return parts[0][1] + "\n" if parts else ""
    return "\n\n".join("===== %s =====\n%s" % (f, t) for f, t in parts) + "\n"


def rows():
    out = []
    for j in tracker.all_jobs():
        if j.get("status") not in READY + DONE + ("held",):
            continue
        d = os.path.join(tracker.APPS, j["id"])
        e = j.get("elig") or {}
        out.append({
            "id": j["id"], "company": j.get("company") or "?", "title": j.get("title") or "?", "location": j.get("location") or "",
            "tier": j.get("tier"), "score": j.get("score") or 0, "status": j["status"], "track": j.get("track") or "",
            "match": j.get("jd_match"), "url": j["url"], "posted": (j.get("posted_at") or "")[:10],
            "verdict": e.get("verdict") or "", "note": "; ".join(e.get("reasons") or [])[:220],
            "contractor": bool(e.get("contractor_route")), "hold": j.get("hold_reason") or "",
            "resume": os.path.exists(os.path.join(d, "resume.pdf")),
            "outreach": outreach_text(d),
            "research": os.path.exists(os.path.join(d, "research.md")),
            "sent": j.get("outreach_sent") or "", "referral": j.get("referral_outreach") or "", "gmail": bool(j.get("gmail_tracking")),
            "elig": {"verdict": e.get("verdict") or "", "reasons": list(e.get("reasons") or []), "contractor": bool(e.get("contractor_route"))},
            "contacts": contacts.packet(j["id"]),
            "applied_at": (j.get("applied_at") or "")[:10], "deadline": j.get("deadline") or "", "deep": bool(j.get("deep_ready")),
        })
    out.sort(key=lambda r: (r["status"] not in READY, r["deadline"] or "9999", bool(not r["outreach"]), r["tier"] != "deep", -r["score"]))
    return out


def markdown(rs, stats):
    ready = [r for r in rs if r["status"] in READY]
    L = ["# Apply queue", "", "Updated %s. %d ready · %d applied · %d held. Open the résumé, open the posting, apply. "
         "Then tell the Job Hunt session `applied <id>`." % (dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), len(ready),
                                                           len([r for r in rs if r["status"] in DONE]), len([r for r in rs if r["status"] == "held"])), ""]
    for name, part in (("Reach out first, then apply (research and messages written)", [r for r in ready if r["outreach"]]),
                       ("Deep tier (no outreach written yet)", [r for r in ready if not r["outreach"] and r["tier"] == "deep"]),
                       ("Mass tier", [r for r in ready if not r["outreach"] and r["tier"] != "deep"])):
        if not part:
            continue
        L += ["## %s (%d)" % (name, len(part)), "", "| Score | Company | Role | Where | Links | Id |", "|---|---|---|---|---|---|"]
        for r in part:
            links = "[apply](%s) · [résumé](%s) · [answers](%s)" % (r["url"], link(r["id"], "resume.pdf", True), link(r["id"], "answers.json"))
            if r["outreach"]:
                links += " · [outreach](%s) · [research](%s)" % (link(r["id"], "outreach.md"), link(r["id"], "research.md"))
            L.append("| %d | %s | %s | %s%s | %s | `%s` |" % (r["score"], r["company"], r["title"].replace("|", "/"), r["location"][:40],
                                                             " (contractor)" if r["contractor"] else "", links, r["id"]))
        L.append("")
    L += ["## Queue behind this page", "", "```", json.dumps(stats.get("by_status"), indent=1), "```"]
    return "\n".join(L)


CSS = """
/* layout: one scanning column; a sticky filter bar; each role is a row that opens to show messages */
:root{--bg:#f7f8f6;--card:#fff;--fg:#17201c;--mute:#5d6b64;--line:#dbe1dc;--accent:#0b6e5a;--warn:#9a5b00;--chip:#e6efe9;
 --display:"Space Grotesk",system-ui,sans-serif;--body:Inter,system-ui,sans-serif;--mono:ui-monospace,Menlo,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#111614;--card:#18201d;--fg:#e7eeea;--mute:#98a8a0;--line:#2a3631;--accent:#5fd0b4;--warn:#e2a94a;--chip:#22302a;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#111614;--card:#18201d;--fg:#e7eeea;--mute:#98a8a0;--line:#2a3631;--accent:#5fd0b4;--warn:#e2a94a;--chip:#22302a;color-scheme:dark}
body{background:var(--bg);color:var(--fg);font-family:var(--body);line-height:1.45}
.wrap{max-width:1040px;margin:0 auto;padding-block:20px 60px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));display:flex;flex-direction:column;gap:18px}
h1{font-family:var(--display);font-size:1.7rem;margin:0}h2{font-family:var(--display);font-size:1.05rem;margin:0}
p{margin:0;color:var(--mute)}.how{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.how div{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-size:.86rem}
.how b{display:block;color:var(--fg);font-family:var(--display)}code{font-family:var(--mono);font-size:.82em;background:var(--chip);padding:1px 5px;border-radius:4px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.bar input{flex:1;min-width:160px;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);font:inherit}
.bar button,.act a,.act button{font:inherit;font-size:.82rem;padding:6px 10px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer;text-decoration:none}
.bar button[aria-pressed=true]{background:var(--accent);color:var(--bg);border-color:var(--accent)}
.act a.go{background:var(--accent);color:var(--bg);border-color:var(--accent);font-weight:600}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.list{display:flex;flex-direction:column;gap:8px}.job{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;display:flex;flex-direction:column;gap:6px}
.job.done{opacity:.55}.top{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.sc{font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--accent);font-weight:700}
.co{font-weight:600}.ti{min-width:0;flex:1 1 220px}.meta{font-size:.8rem;color:var(--mute)}.chip{font-size:.72rem;background:var(--chip);border-radius:20px;padding:1px 8px;white-space:nowrap}
.chip.w{color:var(--warn)}.act{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
details{border-top:1px dashed var(--line);padding-top:6px}summary{cursor:pointer;font-size:.85rem;color:var(--accent)}
/* contacts */.ct{padding:6px 0;border-top:1px dashed var(--line)}.ct b{font-weight:600}.elg{margin:4px 0}
pre{white-space:pre-wrap;font-family:var(--body);font-size:.86rem;margin:8px 0 0;overflow-wrap:anywhere}
"""

JS = """
const D=__DATA__;const $=s=>document.querySelector(s);let f='ready',q='';let mine={};
try{mine=JSON.parse(localStorage.getItem('applied')||'{}')}catch(e){}
let db=null;if(window.claude&&claude.use){claude.use('db').then(d=>{db=d;if(!db)return;
 db.collection('applied').onSnapshot(sn=>{sn.docs.forEach(x=>{const v=x.data()||{};if(v.action==='applied')mine[x.id]='repo';else if(v.action==='undo'&&mine[x.id]==='repo')delete mine[x.id]});draw()},()=>{})},()=>{})}
async function record(r,action){const at=new Date().toISOString();
 if(!db)return'local';
 try{await db.doc('applied/'+r.id).set({id:r.id,action:action,at:at,company:r.company,title:r.title});return'repo'}
 catch(e){return'error '+((e&&e.code)||'')}}
function copy(t,b){navigator.clipboard.writeText(t).then(()=>{b.textContent='Copied'},()=>{b.textContent='Select and copy'})}
function draw(){const L=$('#list');L.textContent='';let n=0;
 for(const r of D.rows){const done=r.done||mine[r.id];
  if(f==='ready'&&done)continue;if(f==='outreach'&&!r.outreach)continue;if(f==='deep'&&r.tier!=='deep')continue;if(f==='remote'&&!/remote/i.test(r.location+r.note))continue;if(f==='done'&&!done)continue;
  if(q&&!(r.company+' '+r.title+' '+r.location+' '+r.track).toLowerCase().includes(q))continue;n++;
  const el=document.createElement('div');el.className='job'+(done?' done':'');
  const chips=[r.deadline?'DEADLINE '+r.deadline:'',r.deep?'deep-prepared':'',r.tier,r.track,r.contractor?'contractor':'',r.verdict==='stretch'?'stretch':'',r.match?Math.round(r.match*100)+'% keywords':'',done?(r.gmail||mine[r.id]==='repo'?'Gmail tracking on':'Gmail tracking after sync'):'',done&&r.referral?'referral outreach: '+r.referral:'',done&&r.applied_at?'applied '+r.applied_at:''].filter(Boolean);
  el.innerHTML=`<div class="top"><span class="sc">${r.score}</span><span class="co"></span><span class="ti"></span></div>
  <div class="meta"></div><div class="act"><a class="go" target="_blank" rel="noopener">Open posting</a><a target="_blank" rel="noopener" class="cv">Résumé PDF</a><a target="_blank" rel="noopener" class="an">Form answers</a><button class="ap"></button><button class="tell">Copy "applied" note</button></div>`;
  el.querySelector('.co').textContent=r.company;el.querySelector('.ti').textContent=r.title;
  const m=el.querySelector('.meta');m.textContent=[r.location,r.posted&&('posted '+r.posted),r.note].filter(Boolean).join(' · ')+' ';
  for(const c of chips){const s=document.createElement('span');s.className='chip'+((c==='stretch'||c.startsWith('DEADLINE'))?' w':'');s.textContent=c;m.append(s,' ')}
  el.querySelector('.go').href=r.url;el.querySelector('.cv').href=r.cv;el.querySelector('.an').href=r.answers;
  const ap=el.querySelector('.ap');ap.textContent=mine[r.id]?'Undo applied':'I applied';if(mine[r.id]&&mine[r.id]!=='repo'&&mine[r.id]!==1)ap.title='Saved in this browser only ('+mine[r.id]+'). Press Copy applied note and paste it into the Job Hunt session.';ap.onclick=async()=>{const undo=!!mine[r.id];ap.disabled=true;ap.textContent='Saving...';const res=await record(r,undo?'undo':'applied');
   if(undo)delete mine[r.id];else mine[r.id]=res;try{localStorage.setItem('applied',JSON.stringify(mine))}catch(e){}draw()};
  el.querySelector('.tell').onclick=e=>copy('applied '+r.id+' ('+r.company+', '+r.title+')',e.target);
  {const e=r.elig||{},c=r.contacts||{people:[],other_emails:[]};
   const el2=document.createElement('details');el2.open=!c.people.length&&!r.outreach;
   const named=c.people.filter(p=>p.hiring_contact!==false);
   el2.innerHTML='<summary></summary><div class="meta elg"></div><div class="cts"></div>';
   el2.querySelector('summary').textContent='Eligibility: '+(e.verdict||'not checked')+' · '+named.length+' named contact'+(named.length===1?'':'s')+(c.other_emails.length||c.people.some(p=>p.emails.length)?' · email on file':'');
   el2.querySelector('.elg').textContent=(e.reasons||[]).join('; ')||'No reasons stored.';
   const box=el2.querySelector('.cts');
   if(!c.people.length){const p=document.createElement('p');p.className='meta';p.textContent=c.placeholders?'No named contact yet: the drafts still say <first name>.':'No named contact found yet.';box.append(p)}
   for(const p of c.people){const w=document.createElement('div');w.className='ct';
    w.innerHTML='<b></b> <span class="meta"></span><div class="act"></div>';
    w.querySelector('b').textContent=p.name;w.querySelector('.meta').textContent=p.role+(p.hiring_contact===false?' (not a hiring contact)':'');
    const a=w.querySelector('.act');
    for(const u of p.sources){const l=document.createElement('a');l.href=u;l.target='_blank';l.rel='noopener';l.textContent='source: '+u.replace('https://','').replace('http://','').slice(0,40);a.append(l)}
    for(const m of p.emails){const l=document.createElement('a');l.href='mailto:'+m;l.textContent=m;a.append(l)}
    if(p.note){const b=document.createElement('button');b.textContent='Copy note';b.onclick=ev=>copy(p.note,ev.target);a.append(b)}
    box.append(w)}
   if(c.other_emails.length){const p=document.createElement('p');p.className='meta';p.textContent='Other addresses in the packet: ';for(const m of c.other_emails){const l=document.createElement('a');l.href='mailto:'+m;l.textContent=m;p.append(l,' ')}box.append(p)}
   el.append(el2)}
  if(r.outreach){const d=document.createElement('details');d.innerHTML='<summary>Outreach messages and send order</summary><div class="act" style="margin-top:6px"><button>Copy all</button><a target="_blank" rel="noopener">Research notes</a></div><pre></pre>';
   d.querySelector('pre').textContent=r.outreach;d.querySelector('button').onclick=e=>copy(r.outreach,e.target);d.querySelector('a').href=r.research;el.append(d)}
  L.append(el)}
 $('#n').textContent=n+' roles shown';}
document.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{f=b.dataset.f;document.querySelectorAll('[data-f]').forEach(x=>x.setAttribute('aria-pressed',x===b));draw()});
$('#q').oninput=e=>{q=e.target.value.toLowerCase();draw()};draw();
"""


def page(rs, stats):
    data = {"rows": [{**{k: r[k] for k in ("id", "company", "title", "location", "tier", "score", "track", "match", "url", "posted", "verdict",
                                             "note", "contractor", "outreach", "elig", "contacts", "deadline", "deep", "referral", "gmail", "applied_at", "status")},
                      "done": r["status"] in DONE, "cv": link(r["id"], "resume.pdf", True), "answers": link(r["id"], "answers.json"),
                      "research": link(r["id"], "research.md")} for r in rs if r["status"] in READY + DONE]}
    by = stats.get("by_status") or {}
    ready = len([r for r in rs if r["status"] in READY])
    head = """<meta name="claude:viewport-fit-sides" content="cover"><title>Apply Queue</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@500;700&display=swap">
<style>%s</style><div class="wrap">
<div><h1>Apply queue</h1><p>%d roles ready with a tailored résumé · %d eligible and waiting for a packet · %d need a funding check · updated %s</p></div>
<div class="how">
<div><b>Apply</b>Open posting, upload the résumé PDF, paste from Form answers. Press "I applied": it saves the click in this page's shared store and Claude reads it on the next run, so it is not lost; the role leaves this list on the next refresh and moves to "Following up" (Gmail reply tracking, referral outreach). If it says saved in this browser only, paste the copied note into the Job Hunt session.</div>
<div><b>Hands-off apply</b>In the Claude desktop app on your computer, open this repository and say <code>/jobhunt-apply</code>. It fills forms in your signed-in browser.</div>
<div><b>Add roles</b>Paste links or whole job descriptions into the Job Hunt session and say <code>tailor these</code>. Each gets a résumé and appears here.</div>
<div><b>Outreach</b>Roles marked "Outreach" have research, named contacts and messages. Send the first note, apply the next day.</div>
</div>
<div class="bar"><input id="q" type="search" placeholder="Filter by company, role or place" aria-label="Filter">
<button data-f="ready" aria-pressed="true">To apply</button><button data-f="outreach" aria-pressed="false">With outreach</button><button data-f="deep" aria-pressed="false">Deep tier</button><button data-f="remote" aria-pressed="false">Remote</button><button data-f="done" aria-pressed="false">Following up</button><span id="n" class="meta"></span></div>
<div class="list" id="list"></div></div>
<script>%s</script>""" % (CSS, ready, by.get("scored", 0), by.get("needs_check", 0), dt.datetime.utcnow().strftime("%d %b %Y %H:%M UTC"),
                         JS.replace("__DATA__", json.dumps(data).replace("</", "<\\/")))
    return head


def build():
    import collections
    rs, stats = rows(), {"by_status": dict(collections.Counter(j.get("status") for j in tracker.all_jobs()))}
    with open(os.path.join(tracker.STATE, "QUEUE.md"), "w", encoding="utf-8") as f:
        f.write(markdown(rs, stats))
    with open(os.path.join(tracker.STATE, "queue.html"), "w", encoding="utf-8") as f:
        f.write(page(rs, stats))
    return {"ready": len([r for r in rs if r["status"] in READY]), "with_outreach": len([r for r in rs if r["outreach"]]),
            "files": [".jobhunt-state/QUEUE.md", ".jobhunt-state/queue.html"]}


if __name__ == "__main__":
    print(json.dumps(build()))
