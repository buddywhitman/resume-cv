---
type: note
title: "markets"
---

> Draft, 2026-12-02. Not sent to anyone. Public page: /hiring-intelligence/markets. Spec: [../../b2b-personas.md](../../b2b-personas.md). Pricing: [../pricing-strategy.md](../pricing-strategy.md). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). State limits first: panel history is 86 days, coverage differs by country and source, stated visa only, no prediction claims.

# Audience: markets (quant, HFT, banks, research)

## ICP
Hedge funds, systematic managers, HFT, investment banks and equity or macro research with a ticker universe and a price panel to join to.

## Buyer titles
Quant researcher, data-sourcing or alt-data lead, portfolio manager, equity research analyst, head of data procurement.

## Pains
Need clean point-in-time features without look-ahead. Coverage changes pollute raw counts. Vendors rewrite history silently. Procurement needs a due-diligence pack.

## Workspace features they use
Markets persona (existing tabs): tickers, same-store series, movers, sectors, visa breaks, datasets, Data and API; daily Parquet with sha256 catalog; /v1/intel; MCP hiring_intel.

## Demo script (persona tab, in order)
1. Ticker view for the buyer's names.
2. Same-store against raw; explain the chain.
3. Movers and sectors.
4. Datasets tab: ticker_features, knowledge_ts.
5. Data and API: client snippet.
6. Restatement log.

## Objections and honest answers
- History is short (86 days). True; treat it as a pilot that grows; the price reflects it.
- Predicts prices? No claim.
- Availability SLA? Do not quote 99.95%; measured availability is lower (see ../../compliance/ddq-closure-2026-11-16.md).
- S3 delivery? Do not sell as live until tested.
- Data rights on part of the corpus? Answer from the DDQ bank under NDA.

## Pricing anchor
Team tier: from US$18,000 up to US$30,000 a year; Enterprise quoted from US$48,000. A paid pilot of about US$3,000 credited to the annual contract is proposed for the first logos.
