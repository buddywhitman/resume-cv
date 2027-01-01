# Demo links

A demo link opens the B2B workspaces for a prospect without a sign-in, on production's data, read-only
(`scraper/demo_links.py`). It is made for one audience (`university`, `government`, `private_markets`,
`public_markets`) or for all, opens on a prepared view, and expires (30 days by default, 90 at most).

**In the ops console:** Pipelines, "Demo links": name, workspace, region (or companies), days. The list shows how often
each link was opened, and "End" stops one at once. It uses `/api/admin/demo`, open to a console session only.

**From the prospect's document:** choose the workspace, then "Their syllabus or company list" (PDF with a text layer,
DOCX, TXT or CSV, up to 15 MB). University: `syllabus_parser.py` reads the programmes, you untick what to leave out, and
the demo opens on them. Private markets: names that are employers we read are added to the companies box to check. The
document is not stored. The link keeps the programmes, with their courses and skills, or the company names, and its row
stays in `demo_links` after it expires. `/api/admin/demo/document` does the reading and writes nothing.

**On the server:**

```bash
docker exec job-scraper-dashboard python demo_links.py create --label "Example University" \
    --audience university --region country:my --days 45     # --start "#intel/..." picks any other view
docker exec job-scraper-dashboard python demo_links.py list
docker exec job-scraper-dashboard python demo_links.py expire 3f2a9c01     # an id from the list, or: all
```

The link is printed once; only its hash is stored. Open it yourself before sending it: that also has its answers
computed and remembered. The employers workspace needs a connected hiring system, so no link opens it;
`/employers` has its own preview.

## How it is kept apart from customers' workspaces

| | Customers and staff | Demos |
|---|---|---|
| Address | `/`, `/api/intel/*`, `/api/edu/*` | `/demo/workspace`, `/demo/api/*` |
| Who it is | Clerk session, organisation seat (`intel_gate`) | the `demo_key` cookie, sent only to `/demo` |
| Routes | all, by role | GET, from the list in `serve_demo`; the rest is a 404, every POST a 403 |
| Database | the app's own role | `employed_demo`: may read the tables in `READABLE`, no other, and write nothing |
| Capacity | `INTEL_CONCURRENCY` slots | 1 slot, 4 connections, 3,000 requests a day per link |
| Stored answers | their own | may read the live side's, keeps its own under `demo:` |
| In the browser | the site's storage and session | storage under `demo:`, no sign-in library, public API calls without cookies |

- `demo_links.start` runs at every boot. It makes the role, grants `READABLE`, and lists every table the role can reach.
  If there is one more than there should be, demos stay off and the log says "demo links are off" with the reason.
- The workspace sends long lists of companies or skills in a POST. In a demo `authFetch` turns those reads into GETs, so the
  rule that a demo never POSTs has no exception.
- **Adding a table a workspace reads:** add it to `READABLE` only if it holds no person, account or organisation. Without
  it, the card that needs it fails in demos and works for customers.
- `test_demo_links` reads every other table as the demo role and expects a refusal. `test_demo_workspace_e2e` opens a
  link in a browser that already has an Employed session.

## Speed

A link remembers the answers its pages ask for. Once a day and after a boot, `_warm_demo_once` computes the ones older
than 20 hours, one at a time, with the demo's own slot. A page whose answers are ready opens in under half a second.
