---
type: note
title: "bl 21 sponsor record spike"
---

# BL-21: sponsor-record match spike (2026-12-16)

**Question:** before building "Sponsor history" (a per-employer count of past H-1B filings shown next to
a US role, and the fake door `sponsor_history` in BL-20), can we match enough of our employers to the
public filings? The plan's re-plan threshold was **50% of our top 200 US employers**.

**Answer: yes. 73.5% match, 63.8% on the strict rules alone, with no wrong matches left in the reviewed
set.** The feature is worth building. The legal check on reuse of the data stays with the founder.

## Method

- Source: the US Department of Labor's LCA disclosure file for FY2026 Q4
  (`LCA_Disclosure_Data_FY2026_Q4.xlsx`, 80 MB, public). Only certified H-1B rows are counted, giving
  22,338 distinct filers after normalisation.
- Our side: the top 200 employers by live US roles, as `list_companies` returns them. Four names are not
  employers (Jobgether, NorthPoint Search Group, Discovery Management Group, Ladder) and are skipped,
  leaving 196.
- Script: `scraper/scripts/audits/sponsor_match_spike.py`. It reads the file, prints a report and writes
  nothing to the database. Rerun with:

  ```bash
  python scripts/audits/sponsor_match_spike.py --lca LCA_Disclosure_Data_FY2026_Q4.xlsx --names top200.txt --json out.json
  ```

- Names are normalised the same way on both sides: lower case, punctuation and bracketed notes removed,
  legal suffixes (Inc, LLC, Corp, ...) and a leading "The" dropped.
- Match rules, in order, each reported separately so the rate is never flattered by a loose rule:
  1. **alias**: a reviewed list of 30 or so names we display differently from how they file
     ("Citi" files as Citibank, "Esri" as Environmental Systems Research Institute, "GE Aerospace" as
     General Electric). Checked first, so Citi lands on Citibank (316 filings) rather than a small Citi
     fund entity.
  2. **exact**: the same normalised name.
  3. **prefix**: the filer's name starts with ours as whole words ("Cisco" matches "Cisco Systems").
     Five names whose prefix hits were checked by hand and belong to another company are denied:
     Equinox (Equinox IT Solutions), Flex (Flex-N-Gate), Sharp (Sharp Decisions), SGS and Relativity.

## Results

| Rule | Employers |
| --- | --- |
| exact | 69 |
| prefix | 56 |
| alias | 19 |
| **matched** | **144 of 196 (73.5%)** |
| not matched | 52 |

**Precision.** Every prefix and alias hit was read by hand. After the five denials above, none points to
the wrong company. Some point to a subsidiary of the right group (Bosch India to Bosch Automotive
Service Solutions; Samsung to Samsung Austin Semiconductor). For a "this group has sponsored" signal
that is correct. For a per-entity count it is not, so the build should sum all entities of a group
rather than show the largest one.

**Why the other 52 do not match.** Almost all of them do not file H-1B petitions at all, which is the
true answer for a sponsor-history badge:

- defence and space employers that hire citizens only: Northrop Grumman, Raytheon, Anduril, Blue Origin,
  BAE Systems, Curtiss-Wright, Moog, Rocket Lab;
- state and federal employers: the VA, the Defense Health Agency, the states of South Carolina,
  Louisiana and Colorado;
- franchises and local services: The Joint Chiropractic, Crunch Fitness, Amada Senior Care,
  TruBlue and similar;
- large non-US groups that file under no matching name in this quarter: Danaher, Bridgestone, Dover,
  Cemex, Veolia, Kion, Richemont, H&M, HUB International, RR Donnelley.

Two need care rather than an alias: **Fresenius Medical Care** files as "Fresenius USA Manufacturing,
Inc., a Fresenius Medical Care company" (3 filings), and a plain "fresenius" prefix would also pull in
Fresenius Kabi, a different company. **Merck KGaA** must never match Merck Sharp & Dohme (a different
company, 40 filings).

## What the build needs

1. **All four quarters**, not one, and ideally three fiscal years, so a seasonal filer is not shown as
   "no history".
2. **Group entities**: sum filings across the reviewed entities of one employer, and keep the alias and
   denial lists in a reviewed data file with a test, not in code.
3. **Wording**: "filed N H-1B applications in FY2026 (US Department of Labor)" is a fact. "Sponsors
   visas" is a deduction and must not be shown as one (see `inference.py` and docs/classification.md).
4. **Absence is not a no**: an employer with no match shows nothing, never "does not sponsor".
5. **Legal check (owner)**: the file is public US government data. Confirm reuse and attribution terms
   before it appears in the product or in a paid tier.
