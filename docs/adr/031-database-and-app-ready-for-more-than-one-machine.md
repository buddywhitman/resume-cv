# ADR 031 - The database and the app, ready for more than one machine

Status: proposed
Date: 2026-12-30

## Context

The site runs on one machine: Postgres, the web server, the scraper and beta share 4 cores and 7.6 GB. On 29 and 30 December pages
froze for up to 286 seconds, four times, and the web worker was killed for memory nine times in 30 hours. The question was whether to
rebuild the database with sharding and replication, for a later move to AWS (ELB, ECS Anywhere) or Kubernetes.

What the incidents showed:

- **The table is not big.** About 810,000 live rows. A copy with 810,000 made-up rows takes 1.3 GB, half of it indexes.
- **One table has four jobs.** `jobs` (50 columns, 19 indexes) is written by the scraper all day, read by the site, scanned by analytics
  and altered by the app when it starts. An `ALTER` waiting for a lock stopped every reader.
- **A sighting rewrites the row.** Seeing a role again sets `last_seen_at` and some 30 derived columns on a wide row.
- **Copies are rows.** The same role on LinkedIn and on the employer's board is two rows. The feed hides the twin afterwards.
- **The web process holds the state.** It builds the job index itself (1.7 to 2.3 GB resident, 2.9 GB while building), so two copies
  barely fit in the 3 GB limit. Code reaches it through a bind mount, not the image.

## Decision

Keep one Postgres. Do not shard: it buys write capacity we do not need, and costs joins, unique keys and transactions we do.
Do the steps below in order. Each one helps on today's machine, and together they are what a second machine needs.

1. **Schema changes leave the app's start.** Numbered migrations, run once per deploy by one process, each with a short lock wait.
   Half done: `db_schema.apply_jobs_schema` runs only when changed and lets readers through.
   *Done when* no `ALTER` or `CREATE` runs in a web, scraper or job process.
2. **Split `jobs`.** `posting` holds what the employer wrote and what we derived; `posting_state` holds id, last seen, open or closed,
   and why. The scraper then updates one narrow row with one index. A view named `jobs` keeps readers working while they move.
   *Done when* a scrape of an unchanged board writes nothing to `posting`.
3. **One row per role.** A `role` with a stable key (employer and normalised title and place, or the employer's own posting id), and
   `role_source` for each place it was seen. Build it beside `jobs`, compare counts for two weeks, then switch.
   *Done when* `agg_twin_mask` and the clean-up scripts for duplicates are gone.
4. **One streaming replica.** Analytics, exports, page warm-ups and the index build read from it. It is also the standby, so test the
   failover. Put a connection pooler (PgBouncer) in front of both.
   *Done when* no query over a second long runs on the primary.
5. **The web app keeps nothing.** Code inside the image. One job builds the index file and puts it in object storage; each web copy
   downloads it. Uploads, exports and demo videos go to object storage. Only then add a second web copy.
   *Done when* a web container can be deleted at any moment and nobody notices.
6. **Partition history only**, by month: `company_daily`, `apply_events`, usage logs. Old months are detached and archived.

## Where it runs

- **ECS Anywhere cannot sit behind ELB.** AWS: ["Service load balancing isn't supported"](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs-anywhere.html)
  for external instances, and it recommends them for outbound work. That fits the scraper, not the site.
- **Preferred next step:** managed Postgres with a standby, two web containers on ordinary ECS (Fargate) behind a load balancer, and the
  scraper staying on our own machine. Cloudflare stays in front.
- **Kubernetes: not now.** It solves placing many services across many machines. We have three services. Images, health checks and
  settings from steps 1 to 5 move to it unchanged if that day comes.

## Revisit sharding when

The live table passes 100 million rows, or the primary stays above 70% CPU on writes after step 2. The natural key would be the employer.

## Consequences

Steps 2 and 3 touch every reader of `jobs`, so they go behind a view and are compared before the switch. Steps 4 and 5 cost a second
machine or a managed service; the owner decides when. Steps 1 and 2 need no money and remove the cause of the freezes.
