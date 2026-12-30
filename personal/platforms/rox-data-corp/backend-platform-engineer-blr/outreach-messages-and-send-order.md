---
type: note
title: "outreach messages and send order"
---

# Rox · Backend Platform Engineer (BLR) · outreach
Send order: contact 1 (a Bengaluru platform engineer, once found via people_todo) → contact 2 (alumnus) → apply the day after the first note. Founders only if nobody on the BLR team is found, and only one of them.
Nothing is sent automatically. No Gmail draft: this session has no Gmail draft tool.
Proof used: exp-guaq.42, exp-guaq.43, exp-guaq.40. Link: https://jobs.guaqai.me

## Contact 1: platform engineer in Rox's Bengaluru team (name from people_todo)
**LinkedIn note**
Hi <first name>, the Rox posting wants platform engineers who obsess over downtime. I run a production job index on 10 cron watchdogs and traced a days-long data drop to deploys restarting a scrape. Applying for Backend Platform (BLR). Could I ask 2 questions?

**Email / InMail · Subject: Deploys that never touch the scraper**
Hi <first name>,

Your posting asks for minimal to no downtime and weekly shipping. That is the loop I run on my own product, Employed (jobs.guaqai.me), a Postgres-backed index of 616K job postings.

I traced a days-long drop in fresh data to deploys restarting the container mid-scrape (8 deploys in 24 hours), then moved scraping into its own worker that deploys never touch. Ten cron watchdogs email me only when state changes.

I am applying for Backend Platform Engineer (BLR). I have not run Spark or Kafka in production and would rather say so now. I graduate in July 2027 and can join the office from May. Would you be open to 15 minutes?

Pulkit Kumar

**Follow-up, day 5**
Hi <first name>, one more data point: I took Employed from a waitlisted beta to public launch alone, 127 completed onboardings in 19 days. Glad to walk through how I handled customer requests.

## Contact 2: MIT Manipal alumnus at Rox (name from people_todo)
**LinkedIn note**
Hi <first name>, fellow MIT Manipal (EEE, 2027). I run a production job index solo: cron watchdogs, backups, a worker that deploys never restart. I'm applying to Rox's Backend Platform role in BLR. Could I ask how the team hires?

## Notes to the named contacts, 2026-12-08 (DRAFT, nothing sent; each <=280 characters)

**Ishan Mukherjee** (248 characters)
Hi Ishan, I'm applying to Rox's Backend Platform Engineer role in Bengaluru. I run a 616K-posting ingestion pipeline with dedup and a self-hosted CI/CD. Honest gap: this is not Java at scale. Who owns that team? Remote now, Bengaluru from May 2027.

**Shriram Sridharan** (248 characters)
Hi Shriram, if you lead infra at Rox: I built a 616K-posting ingestion pipeline with per-host rate gates and a deploy manifest. Applying to Backend Platform Engineer (BLR). Could you point me to the hiring lead? Remote now, Bengaluru from May 2027.
