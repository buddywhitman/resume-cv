---
type: note
title: "narration"
---

# Public markets: narration script

Hook: Earnings tell you what a company did. Hiring tells you what it plans to do, weeks earlier. But only if the data is honest about what it covers.


## 1. For data strategists and PMs: is hiring speeding up or slowing down?

This is the public markets workspace. One thing first. Hiring data moves over weeks, not hours. It's not a trading tick. It's a slow signal about what companies are planning. So the overview starts with how much we can actually see. This line tells you how many employers were observed today, and how much of the career boards read cleanly. Days below your threshold are marked as interpolated, not measured.

The same-store hiring index is the core measure. Each day's change is measured only across employers we read on both days, then chained together. So adding a new employer never looks like hiring. You can slice it by function, country, city, seniority or skill.

Below that, which countries moved most this week, and how many roles employers posted each week, by the employer's own posting date, whole weeks only.

Then vendor share. The share of employers using any product in a category, so you can see competitive position in the hiring data. Plus market structure, and the technologies employers hire for.


## 2. For a fundamental analyst: one company before earnings

For a single company, type a ticker or a name. You get its hiring path with the same rules, where it hires, and what it's asking for.


## 3. For analysts and credit: a watchlist

Watchlists keep your tickers and employers together, with their change at a glance. Add names by ticker, and click a row to compare.


## 4. For analysts and corporate IR: peers and hiring before earnings

Compare puts up to eight names on one axis. In index mode, everything starts at a hundred, so a small employer and a huge one compare on growth, not size. Pick the window you care about.

Underneath, where each company is hiring right now, how long its postings stay open and how often they come back, and how hiring lined up before earnings dates.


## 5. For sector PMs and ESG: find the movers

Movers shows the biggest changes between two snapshots. Group by employer, ticker, sector, industry, market cap or funding stage, and choose anything from one day to thirty.

Changes that come from us adding or repairing a careers board are left out by default. Where one slips through, the row is flagged. There's a switch if you want to include them, and you should read those carefully.


## 6. For sector PMs: sector and industry hiring

Sectors groups every employer we can classify. Listed companies take their sector from index membership. Others get one only if it's obvious, and those are counted separately as inferred. You can switch to sourced classifications only.


## 7. For vendor-share analysts: skills and vendors

Skills and vendors shows which skills and vendors employers ask for more, or less. Everything's a share of mentions on the same employers on both days, so re-reading a description can't fake a trend.

Emerging, declining and new this window, an explorer for up to eight skills, and vendor share inside a category.


## 8. Everything else you can do

Role explorer lists the actual roles behind any number, with every tag. So you can always click through and check.

Geography shows where roles are, by country and city, and what changed.

Visa and labour shows where employers say they sponsor, where they say they don't, and where they say nothing. Stated is stated. Anything inferred is labelled.

News pulls recent headlines for whichever employer or sector you're following.

Settings let you choose what the workspace opens on, your usual windows and filters, and which cards you want to see.

Every card collapses and expands, so a page can be as short as your meeting needs.

Every screen has a help guide that explains what it measures and how to read it. And the tour walks someone new through in a couple of minutes.

There's a dark mode too.


## 9. The same data by API, datasets and Claude

All of it is available as an API with the same parameters, plus daily point-in-time files, so a backtest never sees a number that was revised later. And you can ask for it in Claude or ChatGPT.

The quick start shows curl, the Python client, the command line, and DuckDB. Your plan sets how much history each call returns.


## 10. What is stated, what is inferred, what is not covered

And the honest limits. Hiring moves over weeks. It isn't intraday, and it isn't a forecast of earnings. The history is about eighty days, so trends are short. Coverage is a share of employer boards, and the overview tells you how much. Anything inferred, sectors, headquarters or visa, is labelled. And this is data, not investment advice.


## On a phone

It works on a phone as well. Tables turn into stacked, labelled rows, so there's no sideways scrolling.

The menu slides in as a drawer.

And filters open as a sheet.


## Closing

Open the overview, add your tickers, and read the coverage line first. Ask for a demo seat at jobs dot g u a q a i dot me.
