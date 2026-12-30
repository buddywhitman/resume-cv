---
type: note
title: "universities"
---

# Universities and the wider education segment: users, stories, flows

Sources: the product knowledge base (buyer table for universities), the design brief (3 December 2026), compliance.md in this folder, and the demo-video visual QA (docs/demos/ux-flows.md). Story ids (U1, U2, ...) are used by index.md, the build backlog and the demo scripts.

Every story obeys one rule: Employed shows **what employers ask for, where and how fast that changes**. It never shows a university's own placement, salary or earnings outcomes. Screens and reports say "market-side" next to every figure.

## The roles, from the top of an education group down to one course

### 1. Education group leadership

Chancellor, group CEO or president, trustees and the group strategy office of a multi-institute group: several universities, colleges or campuses across cities and sometimes countries, each with many programmes.

- **Judged on:** admissions across the group, rankings and accreditation grades of each institute, revenue per seat, new-campus decisions, reputation with parents.
- **Pain:** each institute reports placements its own way; the group cannot compare demand for the same field across its campuses or countries; programme launches are argued from anecdote; one bad placement season becomes a news story.
- **Sentiment:** sceptical of dashboards, wants one page they can take to a board; trusts numbers with a date and a source.
- **Priorities:** where to open, grow or close programmes; which campus city has the strongest graduate market per field; how the entry-level market is moving this year; which destination countries still take international graduates.

| Id | Story | Done when (on screen) |
| --- | --- | --- |
| U1 | As group leadership, I want demand for each field compared across every country and city where we run campuses, so that programme launches and closures rest on the market, not on one institute's lobbying. | A field by place matrix: open entry-level roles, 90-day same-store change, entry share, stated pay median where posted. Cells link to postings. |
| U2 | As group leadership, I want a single entry-level hiring sentiment line (is the fresher market improving?), so that the board hears it from us before it hears it from the press. | A same-store weekly index of first-seen entry-level roles, by country, with coverage stated and the last 12 weeks highlighted. |
| U3 | As group leadership, I want to see, per destination country and field, which employers state visa sponsorship, so that our international pathways and partnerships point at markets that still hire our graduates. | Destination by field table: roles, share stating sponsorship (stated only), employers stating it, trend. |
| U4 | As group leadership, I want a quarterly board pack that compares our institutes on market demand for what they teach, so that every institute head answers the same questions. | One printable pack: per institute, coverage of demand, top missing skills, demand growth in its cities. |
| U5 | As group leadership, I want to test a new campus city before committing capital, so that we do not build where graduates of our core programmes cannot find entry roles. | Compare candidate cities on entry-level demand per field, growth and employers hiring (cluster planner, education weights). |

### 2. Registrar, Pro-Vice-Chancellor (administration), planning office

Runs the university's administration, signs purchases with the purchase committee, owns statutory returns and audits.

- **Judged on:** clean audits, accreditation outcomes, cost per student, timely returns to regulators.
- **Pain:** accreditation evidence is assembled by hand each cycle; growth comparisons across the university's own campuses and programmes live in spreadsheets; vendors fail audit questions about data sources.
- **Sentiment:** risk-averse, procedural, values a vendor that documents everything.
- **Priorities:** comparable figures across locations within one country, programme-level demand trends, compliance evidence with dates and sources, low per-seat cost.

| Id | Story | Done when |
| --- | --- | --- |
| U6 | As registrar, I want growth and demand compared across the cities and states where we operate within one country, so that seat allocation follows demand. | City compare within a country, per field: open roles, entry share, 30 and 90-day change, employers hiring. |
| U7 | As registrar, I want every degree programme we offer ranked on demand for its skills and its growth, so that programme reviews start from the same table. | Programme table: coverage of demand, demand-weighted coverage, growth of its top skills, entry roles naming its degree. |
| U8 | As registrar, I want a compliance evidence pack per regime (NAAC, NIRF, NBA, AICTE, OfS context, HLC 3.G, ABET), so that the accreditation office stops rebuilding it each cycle. | Report and evidence: a template per regime, each slot filled with dated market-side evidence and a methods note; CSV and PDF. |
| U9 | As registrar, I want a provenance and privacy sheet for the vendor file, so that procurement and IT can approve without a meeting. | Data & API page links a one-page provenance, sub-processors, retention and no-student-data statement. |

### 3. IQAC, accreditation coordinator, institutional research office

- **Judged on:** grades and maturity levels; on-time self-study reports.
- **Pain:** criteria ask for curriculum relevance and employer linkage with evidence; evidence goes stale; three regimes ask the same thing in three formats.
- **Priorities:** reproducible numbers, dates, clear labels, slot-by-slot mapping.

| Id | Story | Done when |
| --- | --- | --- |
| U10 | As IQAC coordinator, I want each evidence figure tied to the regime slot it answers, so that the self-study cites it directly. | Evidence CSV columns: regime, criterion, slot name, figure, as-of date, method link. |
| U11 | As IQAC coordinator, I want last year's evidence regenerated as of last year's date where history allows, so that year-on-year claims are comparable. | Report accepts an as-of date within the panel history (about 80 days today) and says so when out of range. |
| U12 | As institutional research, I want peer-benchmarked context (HLC 3.G asks outcomes against peers), so that program review compares like with like. | Compare: our programmes against a named peer set on market-side demand measures, never peers' outcomes. |

### 4. Dean or director of a constituent institute

Heads one school or institute inside a university: engineering, management, health sciences, design, law.

- **Judged on:** the institute's rank (NIRF category, QS subject), admissions, accreditation of its programmes.
- **Pain:** cannot see which specialisations to add; industry advisory boards are hard to staff; the institute's programmes are compared with peers only through rankings.
- **Priorities:** direction for each degree, new specialisations, employer partnerships.

| Id | Story | Done when |
| --- | --- | --- |
| U13 | As dean, I want specialisations within my degrees ranked on demand and growth, so that the next new specialisation is the one employers ask for. | Programme demand by specialisation, with growth and entry share; "add as specialisation" saves it to My programmes. |
| U14 | As dean, I want employers hiring my institute's fields in our cities, ranked, so that I can recruit an industry advisory board (ABET and NBA ask for one). | Outreach filtered to the institute's fields: employer, entry roles, cities, contact route via the employer's careers site. |
| U15 | As dean, I want my institute compared with named peer institutes' programme portfolios on demand coverage, so that I can argue for resources with the university. | Compare campus vs peer: catalogue-based, coverage per programme, stated as market-side. |

### 5. Head of department

- **Judged on:** results, placement of the department's students, NBA program accreditation.
- **Pain:** semester structure is fixed by the board of studies; electives are chosen from faculty preference; lab budgets compete.
- **Priorities:** what each semester should cover, which electives to offer, which labs and tools to invest in.

| Id | Story | Done when |
| --- | --- | --- |
| U16 | As head of department, I want the syllabus mapped semester by semester against demand, so that I can see which semester carries the skills employers ask for and where gaps sit. | Curriculum check grouped by semester or unit when the syllabus states them; per-semester coverage. |
| U17 | As head of department, I want electives ranked by demand for their skills, so that we offer the electives students can be hired for. | Elective planner: candidate electives with demand, growth, entry share; pick up to N; coverage change shown. |
| U18 | As head of department, I want tools and platforms employers name for my field (EDA tools, CAD, cloud, lab equipment), so that lab spending follows demand. | Skills and vendors for the field: tools by share of postings and trend. |

### 6. Academic director or dean of academics

Designs degree rules: credits, minors, internships, capstones, interdisciplinary options.

| Id | Story | Done when |
| --- | --- | --- |
| U19 | As academic director, I want demand for candidate minors and interdisciplinary tracks (data plus domain, AI plus law), so that degree rules add the combinations employers ask for. | Compare concepts: two or more skill sets side by side, with roles asking for both. |
| U20 | As academic director, I want internship supply by field and city with stipend where stated, so that a mandatory internship rule is feasible for every programme. | Internship share and counts by field and city; employers offering internships. |
| U21 | As academic director, I want degree-level requirements employers state (bachelor's, master's, diploma accepted), so that pathways and exit points match the market. | Education asked by function, with "no requirement stated" counted separately. |

### 7. Professor or course owner

- **Judged on:** student feedback, results, research output; increasingly on employability in course reviews.
- **Pain:** course plans are written once and revised rarely; examples feel dated; little time.
- **Sentiment:** wary of being told what to teach; open to evidence that helps students.

| Id | Story | Done when |
| --- | --- | --- |
| U22 | As a professor, I want to paste my course topics and see the tools, versions and adjacent skills employers name with them, so that lab exercises use what students will meet at work. | Course view: topics in, co-mentioned skills and tools out, each with share and trend. |
| U23 | As a professor, I want real postings that ask for my course's skills, so that I can use them as case studies and project briefs. | Sample postings for the course's skills, with responsibilities quoted and links to the employer's page. |
| U24 | As a professor, I want to know which of my topics employers rarely mention, so that I can decide, knowingly, what stays for theory's sake. | Taught skills with little demand, labelled as "rare in postings", not "useless". |

### 8. Placement director, training and placement officer, careers director

The usual champion and daily user (knowledge base). Judged every season on numbers.

| Id | Story | Done when |
| --- | --- | --- |
| U25 | As placement director, I want employers hiring graduates of each programme in our regions, ranked by entry roles, so that outreach starts with the most likely recruiters. | Placement outreach: ranked employers, add to list, export. |
| U26 | As placement director, I want new entrants (employers who started hiring freshers in our cities in the last 90 days), so that we reach them before other colleges do. | Outreach "new this season" filter. |
| U27 | As placement director, I want to plan the season month by month from when employers post entry roles, so that our drive calendar matches hiring. | Weekly first-seen entry roles for our fields and cities, with last year marked when history allows. |
| U28 | As careers director abroad, I want graduate-level demand for international students by field and city, with sponsorship stated, so that advice and outcome surveys have context. | Visa and labour for our country and fields; stated only. |

### 9. Career counsellor

| Id | Story | Done when |
| --- | --- | --- |
| U29 | As a counsellor, I want the roles an ECE (or any) graduate is eligible for, with the skills each asks, so that one-to-one advice is specific. | Role explorer pre-filtered by programme field and entry level; skill gap against the programme. |

### 10. International office and visa compliance

| Id | Story | Done when |
| --- | --- | --- |
| U30 | As an international office in a sending country, I want the destination countries where our fields still hire graduates and state sponsorship, so that partnerships and counselling point the right way. | U3 at institute level. |
| U31 | As a UK, Australian or Canadian international office, I want post-study demand for the fields our international students take (for UKVI BCA risk planning and PGWP-eligible diplomas), so that recruitment targets fields with real outcomes. | Field by city demand plus stated sponsorship; diploma fields marked against shortage occupations where a mapping exists. |

### 11. Admissions and marketing

| Id | Story | Done when |
| --- | --- | --- |
| U32 | As admissions head, I want every market claim in the prospectus backed by a dated figure and its method, so that claims survive the regulator (HLC requires substantiation for placement claims). | "Cite this" on any figure: sentence, number, date, method URL. |
| U33 | As marketing, I want demand for each programme in the cities prospective students care about, so that programme pages say something true and specific. | Programme insights by city, shareable. |

### 12. Buyers and blockers: finance, procurement, IT and privacy

See "How universities buy" below. Stories U8 and U9 serve them.

### 13. The wider segment

| Segment | Who uses it | Stories that apply | Different from a university |
| --- | --- | --- | --- |
| Multi-campus private groups | Group strategy office | U1 to U5 | Many brands, one budget |
| Autonomous and affiliated colleges (India) | Principal, IQAC, TPO | U6 to U11, U25 to U27 | Affiliating university fixes most syllabus |
| Community and technical colleges, polytechnics, TVET | Workforce dean, program chair | U7, U17, U20, U25 | Short programs, WIOA training-provider lists, local employers |
| Business schools | Dean, careers, AACSB/EQUIS office | U13, U14, U25, U8 | Function-level demand, mid-career roles |
| Medical, nursing, allied health | Dean, clinical placement office | U6, U20, U28 | Licensure; hospital employers |
| Bootcamps and skilling providers | Head of placements | U22, U25, U26 | Placement guarantees and refunds |
| Online program managers and edtech | Product, partnerships | U7, U33 | Sell programmes to universities |
| Schools (careers counsellors, grades 11 and 12) | Counsellor | U29, U1 (field choice) | Advising before a degree |

## How universities buy

From the knowledge base: a champion (usually the placement director) sees a demo, runs a pilot with one batch, then takes a proposal to the registrar. Indian budgets follow April to March; proposals in January to March land in next year's budget. Abroad: careers director, then a deputy vice-chancellor, then procurement and a privacy review.

What each signer checks:

| Signer | Looks for | Answer on screen |
| --- | --- | --- |
| Placement director (champion) | More employers this season; something to show the dean | U25, U26, outreach export |
| Dean or Pro-VC | Proof the curriculum matches demand, which NAAC and NIRF reward | U7, U8, U16 |
| Registrar | Low cost per student, passes audit | U9, seats and plan page |
| IT and privacy officer | No student data leaves the university; sign-in; sub-processors | U9 |
| Finance | Pilot measured on an outcome | Pilot report: before and after outreach list size and employers contacted |

Expected pushback: "we already have a placement portal" (Employed sits on top and brings employers they do not have), "students won't use it" (staff use it), "show outcomes" (pilot measured on offers, owned by the university), privacy (no student data needed).

## Flows: the screens each role walks

| Flow | Role | Screens in order | Stories |
| --- | --- | --- | --- |
| Board pack | Group leadership | Snapshot (sentiment line) → Field by place matrix → Destinations and sponsorship → Report (board pack) | U1 to U4 |
| New campus test | Group leadership | Cluster planner (education weights) → Compare cities → Outreach preview | U5 |
| Programme review | Registrar | My programmes → Programme demand → City compare within country → Report | U6, U7 |
| Accreditation cycle | IQAC | Report → regime template → evidence CSV → methods | U8, U10, U11 |
| Specialisation and advisory board | Dean | Programme demand by specialisation → Outreach for the institute → Compare with peers | U13 to U15 |
| Semester and electives | Head of department | Curriculum check by semester → Elective planner → Skills and vendors | U16 to U18 |
| Degree rules | Academic director | Compare concepts → Internship supply → Education asked | U19 to U21 |
| Course plan | Professor | Course view → Sample postings → Rare topics | U22 to U24 |
| Season plan | Placement director | Outreach (new entrants) → Weekly entry roles → Export | U25 to U27 |
| Student advice | Counsellor | Role explorer for a programme | U29 |
| Destinations | International office | Visa and labour by field and destination | U28, U30, U31 |
| Prospectus | Admissions | Programme insights → Cite this | U32, U33 |

## What exists today and what to build

| Need | Today | Build |
| --- | --- | --- |
| Field by place matrix (U1, U6) | Programme demand heatmap (education by field, function by place) | Field by country and field by city modes with growth columns; link cells to postings |
| Entry-level sentiment line (U2, U27) | "New in 30 days" tile; quant same-store index | Same-store weekly entry-level index card on the snapshot, per country |
| Destinations and sponsorship (U3, U28, U30, U31) | Visa and labour tab (generic) | Education view: destination by field, stated only, employers stating it |
| Board pack and regime templates (U4, U8, U10) | Report and evidence: NAAC/NIRF CSV and a printable report | Templates for NBA, AICTE internship, HLC 3.G context, OfS context, ABET advisory evidence; regime and slot columns |
| As-of reports (U11) | No | as_of parameter within panel history, stated range |
| Peer benchmark (U12, U15) | Compare: campus vs peer from the catalogue | Named peer sets saved; same measures |
| Specialisations (U13) | lm_programmes supports a specialisation parameter | Specialisation ranking card |
| Advisory board recruiting (U14) | Outreach | Institute filter, "advisory board" export |
| Semester mapping (U16) | Curriculum check is flat | Group by semester or unit when the syllabus reader finds them |
| Elective planner (U17) | No | Pick electives, see coverage change |
| Tools for labs (U18) | Skills and vendors (quant/public) | Same card in the education sidebar, field-filtered |
| Course view (U22 to U24) | Skill demand, sample postings in programme insights | Course view: topics in, co-mentioned tools, postings as case studies |
| Cite this (U32) | No | Button on KPI tiles and table rows |
| Programme field default | Curriculum check uses no field filter, so generic skills top the gap list | Default the function filter to the programme's field |
