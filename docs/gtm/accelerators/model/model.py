"""Employed by Guaq AI: 36-month projection, three scenarios. Stdlib only.

    python model.py          print every table (markdown) used in docs/gtm/accelerators/04-*.md
    python model.py --check  assert the model's own identities and the sanity ceilings

Every input lives in SCEN / COMMON below with its source in a comment. Nothing is typed into the
docs by hand: regenerate the tables from this file. Amounts are INR unless a name says otherwise.
Month 1 = December 2026. Funding lands in month FUND_MONTH (an accelerator cheque, not a guess
about any one programme).
"""
import sys

MONTHS = 36
FUND_MONTH = 4  # cheque lands Mar 2027; before that nobody is paid (founder-confirmed zero burn)

COMMON = dict(
    # [LEDGER 2026-11-13] 31 signups in the week of Nov 9, 56 / 93 / 47 in the three before: ~180 a month now
    signups_m1=180,
    # [DODO 2026-11-13] 12 organic paying accounts: 11 Pro (199) + 1 Ultimate (799) -> list-price mix
    pro_share=11 / 12, pro_price=199, ult_price=799,
    # [TO VERIFY] Dodo fee schedule for India/UPI; 4% is a conservative blended placeholder
    provider_fee=0.04,
    # [FOUNDER] services revenue, "under 1L a month", declining as retainers lapse
    services_m1=60_000, services_decay=0.90,
    # [FOUNDER] zero burn today; domain ~15k/yr. Cluster + SaaS stack cost is NOT confirmed (see doc 04)
    infra_fixed=30_000, infra_var=0.03,
    compliance=15_000,          # CA / legal / filings; relatives help today, a real CA later
    contingency=0.10,
    gst_threshold=2_000_000,    # INR 20 lakh services turnover (CGST Act s.22); [TO VERIFY with CA]
)

SCEN = {
    "slow": dict(
        g0=0.04, g_halflife=10,          # signups growth/month, halves every 10 months
        conv=0.010, retain=0.45,         # signup -> paid; month-over-month paid retention
        realised=0.80, price_growth=0.0, # share of list price actually collected; yearly price rise
        b2b_first=15, b2b_rate=0.10, b2b_acv=1_000_000, b2b_churn=0.25, b2b_cost_from=12,
        data_licence=200_000, data_from=10,
        founder_pay=80_000,
        mkt_pct=0.05, mkt_floor=5_000, b2b_gtm=15_000,
    ),
    "base": dict(
        g0=0.08, g_halflife=12,
        conv=0.020, retain=0.55,
        realised=0.85, price_growth=0.04,
        b2b_first=9, b2b_rate=0.25, b2b_acv=1_800_000, b2b_churn=0.15, b2b_cost_from=6,
        data_licence=100_000, data_from=10,
        founder_pay=120_000,
        mkt_pct=0.10, mkt_floor=10_000, b2b_gtm=25_000,
    ),
    "fast": dict(
        g0=0.12, g_halflife=14,
        conv=0.035, retain=0.65,
        realised=0.90, price_growth=0.08,  # the seed deck's own 8% a year
        b2b_first=6, b2b_rate=0.50, b2b_acv=3_000_000, b2b_churn=0.10, b2b_cost_from=4,
        data_licence=0, data_from=10,
        founder_pay=160_000,
        mkt_pct=0.15, mkt_floor=25_000, b2b_gtm=40_000,
    ),
}


HIRES = {  # (first month, monthly cost): [TO VERIFY] Bengaluru-market junior pay; founders confirm
    "slow": [(6, 70_000)],
    "base": [(5, 70_000), (5, 40_000), (9, 80_000)],
    "fast": [(5, 70_000), (5, 40_000), (8, 80_000), (10, 70_000), (12, 50_000)],
}


def run(scen, raise_inr, c=COMMON, **over):
    s = {**SCEN[scen], **over}
    P = 0.0; logos = 0.0; cash = 0.0; sigs = 0.0
    out = []
    for t in range(1, MONTHS + 1):
        g = s["g0"] * 0.5 ** ((t - 1) / s["g_halflife"])
        sigs = c["signups_m1"] if t == 1 else sigs * (1 + g)
        new_paid = sigs * s["conv"]
        P = P * s["retain"] + new_paid
        list_arppu = c["pro_share"] * c["pro_price"] + (1 - c["pro_share"]) * c["ult_price"]
        arppu = list_arppu * s["realised"] * (1 + s["price_growth"]) ** ((t - 1) // 12)
        b2c = P * arppu
        if t >= s["b2b_first"]:
            logos = logos * (1 - s["b2b_churn"] / 12) + (1 if t == s["b2b_first"] else s["b2b_rate"])
        b2b = logos * s["b2b_acv"] * (1 + s["price_growth"]) ** ((t - 1) // 12) / 12
        services = c["services_m1"] * c["services_decay"] ** (t - 1)
        revenue = b2c + b2b + services
        fees = b2c * c["provider_fee"]
        infra = c["infra_fixed"] + c["infra_var"] * (b2c + b2b)
        data = s["data_licence"] if t >= s["data_from"] and b2b > 0 else 0
        gross = revenue - fees - infra - data
        funded = t >= FUND_MONTH
        people = (s["founder_pay"] + sum(p for m, p in HIRES[scen] if t >= m)) if funded else 0
        mkt = (max(s["mkt_floor"], s["mkt_pct"] * b2c)) if funded else 0
        gtm = s["b2b_gtm"] if t >= s["b2b_cost_from"] and funded else 0
        opex = (people + mkt + gtm + c["compliance"]) * (1 + c["contingency"])
        ebitda = gross - opex
        cash += ebitda + (raise_inr if t == FUND_MONTH else 0)
        out.append(dict(t=t, signups=sigs, new_paid=new_paid, payers=P, arppu=arppu, b2c=b2c,
                        logos=logos, b2b=b2b, revenue=revenue, gross=gross, opex=opex,
                        mkt=mkt, ebitda=ebitda, cash=cash))
    return out


def arr(r):  # annualised recurring revenue from the product lines only (services excluded)
    return (r["b2c"] + r["b2b"]) * 12


def runway(rows):  # first month cash goes negative after funding, else None
    for r in rows:
        if r["t"] >= FUND_MONTH and r["cash"] < 0:
            return r["t"] - FUND_MONTH
    return None


def breakeven(rows):  # first month EBITDA >= 0 that stays >= 0 to the end
    for i, r in enumerate(rows):
        if r["t"] >= FUND_MONTH and all(x["ebitda"] >= 0 for x in rows[i:]):
            return r["t"]
    return None


def unit_economics(scen, c=COMMON):
    s = SCEN[scen]; rows = run(scen, 0)
    r12 = rows[11]
    net = r12["arppu"] * (1 - c["provider_fee"] - c["infra_var"])
    life = 1 / (1 - s["retain"])
    ltv = net * life
    cac = r12["mkt"] / r12["new_paid"]
    return dict(arppu=r12["arppu"], life=life, ltv=ltv, cac=cac, ratio=ltv / cac,
                payback=cac / net, max_cac=ltv / 3)


def inr(x):
    return f"{x:,.0f}"


def cr(x):
    return f"{x / 1e7:.2f}"


def md_tables():
    o = []
    for name in SCEN:
        rows = run(name, 15_000_000)
        o.append(f"\n#### {name.capitalize()} scenario (raise INR 1.5 cr in month {FUND_MONTH})\n")
        o.append("| End of | Signups/mo | Paying (B2C) | B2B logos | ARR (INR cr) | Revenue (INR cr, year) | EBITDA (INR cr, year) | Cash (INR cr) |")
        o.append("|---|---|---|---|---|---|---|---|")
        for y in (1, 2, 3):
            seg = rows[(y - 1) * 12:y * 12]; e = seg[-1]
            o.append(f"| Year {y} (month {e['t']}) | {inr(e['signups'])} | {inr(e['payers'])} | {e['logos']:.1f} | "
                     f"{cr(arr(e))} | {cr(sum(r['revenue'] for r in seg))} | {cr(sum(r['ebitda'] for r in seg))} | {cr(e['cash'])} |")
        be = breakeven(rows)
        o.append(f"\nEBITDA break-even (sustained): {'month ' + str(be) if be else 'not within 36 months'}.")
    o.append("\n#### Unit economics at month 12 (product revenue only)\n")
    o.append("| | Slow | Base | Fast |\n|---|---|---|---|")
    ue = {k: unit_economics(k) for k in SCEN}
    for lab, key, f in [("Realised ARPPU / month (INR)", "arppu", inr), ("Expected paid months", "life", lambda v: f"{v:.1f}"),
                        ("LTV (INR, net of fees)", "ltv", inr), ("Blended CAC, content + tooling only (INR)", "cac", inr), ("Max affordable paid CAC at 3:1 (INR)", "max_cac", inr),
                        ("LTV / CAC", "ratio", lambda v: f"{v:.1f}"), ("CAC payback (months)", "payback", lambda v: f"{v:.1f}")]:
        o.append(f"| {lab} | " + " | ".join(f(ue[k][key]) for k in SCEN) + " |")
    o.append("\n#### Runway by cheque size (month 4 arrival)\n")
    o.append("| Cheque | Slow | Base | Fast |\n|---|---|---|---|")
    for label, amt in [("INR 1.5 cr (~US$170k)", 15_000_000), ("INR 4.4 cr (~US$500k)", 44_000_000), ("INR 8.8 cr (~US$1M)", 88_000_000)]:
        cells = []
        for k in SCEN:
            rows = run(k, amt); rw = runway(rows)
            low = min(r["cash"] for r in rows if r["t"] >= FUND_MONTH)
            cells.append(f"out of cash in month {FUND_MONTH + rw}" if rw is not None else f"36+ months (lowest {cr(low)} cr, month 36 {cr(rows[-1]['cash'])} cr)")
        o.append(f"| {label} | " + " | ".join(cells) + " |")
    o.append("\n#### Sensitivity: base-case B2C-only ARR at month 24 (INR lakh)\n")
    o.append("| Paid conversion vs monthly retention | 0.45 | 0.55 | 0.65 |\n|---|---|---|---|")
    for cv in (0.01, 0.02, 0.035):
        cells = [f"{run('base', 15_000_000, conv=cv, retain=rt)[23]['b2c'] * 12 / 1e5:.2f}" for rt in (0.45, 0.55, 0.65)]
        o.append(f"| {cv:.1%} | " + " | ".join(cells) + " |")
    base = run("base", 15_000_000); base36 = arr(base[35])
    o.append(f"\nB2C share of base product ARR at month 36: {base[35]['b2c'] / (base[35]['b2c'] + base[35]['b2b']):.1%}.")
    o.append("\n#### One-at-a-time swing on base total ARR at month 36\n")
    o.append("| Driver | Worse | Better |\n|---|---|---|")
    for k, lab, w, bt in [("b2b_acv", "B2B price per logo -/+20%", 0.8, 1.2), ("b2b_rate", "New logos per month -/+20%", 0.8, 1.2),
                          ("b2b_first", "First paid logo +3 / -3 months", None, None), ("b2b_churn", "Logo churn x1.5 / x0.5", 1.5, 0.5),
                          ("conv", "Paid conversion -/+20%", 0.8, 1.2), ("retain", "B2C retention -/+20%", 0.8, 1.2),
                          ("g0", "Signup growth -/+20%", 0.8, 1.2)]:
        if k == "b2b_first":
            lo_v, hi_v = SCEN["base"][k] + 3, SCEN["base"][k] - 3
        else:
            lo_v, hi_v = SCEN["base"][k] * w, SCEN["base"][k] * bt
            if k == "retain":
                hi_v = min(hi_v, 0.95)
        lo = arr(run("base", 15_000_000, **{k: lo_v})[35]) / base36 - 1
        hi = arr(run("base", 15_000_000, **{k: hi_v})[35]) / base36 - 1
        o.append(f"| {lab} | {lo:+.1%} | {hi:+.1%} |")
    b = base
    haircut = sum(r["b2c"] for r in b[12:24]) * (1 - 1 / 1.18)
    o.append(f"\nGST sensitivity: if year-2 B2C receipts are GST-inclusive at 18%, base year-2 revenue falls by INR {haircut / 1e5:.2f} lakh "
             f"({haircut / sum(r['revenue'] for r in b[12:24]):.1%} of revenue). B2B invoices add GST on top and the buyer reclaims it. "
             f"Registration is compulsory above the INR 20 lakh threshold (services turnover counts).")
    return "\n".join(o)


# ---------------------------------------------------------------- market sizing (doc 02)
MKT = dict(
    # B2C. grade A = primary/official, B = secondary summary of an official source, C = our assumption
    passouts_all=11_000_000,                 # B: seed deck slide 14, AISHE-derived; [TO VERIFY] against AISHE 2023-24 out-turn table
    passouts_core=820_000 + 1_151_000 + 960_000,  # B: AISHE 2023-24 out-turn B.E./B.Tech 8.2L + B.Sc 11.51L + B.Com 9.6L (search summary)
    seeking=0.85,                            # B: Unstop Talent Report 2026, 85% of engineering students have no job in hand
    reachable=0.60,                          # C: online, English listings, off-campus intent
    per_hunt=212 * 2.2,                      # A: Dodo realised ARPPU x expected paid months (doc 03)
    deck_per_hunt=710,                       # seed deck slide 10
    usd=88,                                  # INR per US$, seed deck slide 16
    # B2B
    buyside_usd=2.8e9,                       # B: Neudata, 2025 investment-manager spend on alternative data (up ~17%)
    labour_share=(0.02, 0.03, 0.05),         # C: share of that spend that goes to jobs / workforce datasets
    buyers_global=(300, 500, 800),           # C: firms buying job-posting data; cross-check on the top-down line
    price_usd=(30_000, 100_000, 250_000),    # B: published estimates (Revelio 85-120k; Thinknum/LinkUp 30-250k)
    pms=515, pms_buy=0.10,                   # B: SEBI portfolio managers at 31 May 2026; C: share that buys third-party data
    amc=47, amc_buy=0.50,                    # C: [TO VERIFY] AMFI count of AMCs; share that buys
    acv_inr=1_800_000,                       # base-case ACV (INR 18 lakh = about US$20k)
)


def market_md():
    m = MKT; o = ["\n#### B2C funnel (India students, one job hunt per person)\n", "| Layer | People | x Spend per hunt | = Annual pool (INR cr) |", "|---|---|---|---|"]
    tam = m["passouts_all"] * m["per_hunt"] / 1e7
    sam_people = m["passouts_core"] * m["seeking"] * m["reachable"]
    sam = sam_people * m["per_hunt"] / 1e7
    deck = m["passouts_all"] * m["deck_per_hunt"] / 1e7
    b = run("base", 15_000_000)[35]
    som = b["b2c"] * 12 / 1e7
    o += [f"| TAM: every pass-out, any programme | {m['passouts_all']:,.0f} | {m['per_hunt']:.0f} | {tam:,.0f} |",
          f"| SAM: B.E./B.Tech, B.Sc, B.Com pass-outs, seeking, reachable | {sam_people:,.0f} | {m['per_hunt']:.0f} | {sam:,.0f} |",
          f"| SOM: year-3 base case ({b['payers']:.0f} payers) | {b['payers']:.0f} | ARPPU x 12 | {som:.2f} |",
          f"| For reference: the seed deck's own slide-15 SAM at INR {m['deck_per_hunt']} | {m['passouts_all']:,.0f} | {m['deck_per_hunt']} | {deck:,.0f} |"]
    o.append(f"\nYear-3 base SOM is {som / sam:.2%} of this SAM. The deck's year-3 revenue of INR 10.2 cr would be {10.2 / sam:.1%} of it and needs about "
             f"{3_200_000 / 36:,.0f} sign-ups a month; observed is about 250.")
    s = SCEN["base"]; arppu = run("base", 0)[11]["arppu"]
    for tgt in (1, 10):
        need = tgt * 1e7 / (arppu * 12) * (1 - s["retain"]) / s["conv"]
        o.append(f"\nSteady-state sign-ups a month needed for INR {tgt} cr of B2C ARR at the base conversion ({s['conv']:.1%}), retention ({s['retain']:.0%}) and ARPPU (INR {arppu:.0f}): {need:,.0f}.")
    o += ["\n#### B2B funnel (job-posting and workforce datasets)\n", "| Lens | Low | Mid | High |", "|---|---|---|---|"]
    td = [m["buyside_usd"] * x / 1e6 for x in m["labour_share"]]
    bu = [n * p / 1e6 for n, p in zip(m["buyers_global"], m["price_usd"])]
    o += [f"| Top-down: US$2.8bn buy-side spend x labour share ({', '.join(f'{x:.0%}' for x in m['labour_share'])}) , US$ m | {td[0]:.0f} | {td[1]:.0f} | {td[2]:.0f} |",
          f"| Bottom-up: buyers ({', '.join(map(str, m['buyers_global']))}) x price (US${m['price_usd'][0]//1000}k / {m['price_usd'][1]//1000}k / {m['price_usd'][2]//1000}k), US$ m | {bu[0]:.0f} | {bu[1]:.0f} | {bu[2]:.0f} |"]
    logos = m["pms"] * m["pms_buy"] + m["amc"] * m["amc_buy"]
    sam_in = logos * m["acv_inr"] / 1e7
    b36 = run("base", 15_000_000)[35]
    o.append(f"\nIndia serviceable pool (first market): {m['pms']} portfolio managers x {m['pms_buy']:.0%} + {m['amc']} AMCs x {m['amc_buy']:.0%} = {logos:.0f} buyers x INR {m['acv_inr']/1e5:.0f} lakh = INR {sam_in:.1f} cr a year "
             f"(US$ {sam_in * 1e7 / m['usd'] / 1e6:.1f} m). Base year-3 B2B ARR is INR {b36['b2b'] * 12 / 1e7:.2f} cr = {b36['b2b'] * 12 / 1e7 / sam_in:.0%} of it with {b36['logos']:.1f} logos.")
    return "\n".join(o)


def check():
    for k in SCEN:
        rows = run(k, 15_000_000)
        assert len(rows) == MONTHS
        # identity: cash is the running sum of EBITDA plus the cheque
        assert abs(rows[-1]["cash"] - (sum(r["ebitda"] for r in rows) + 15_000_000)) < 1
        # ordering: higher scenario never earns less than the lower one at month 36
    a = [arr(run(k, 0)[35]) for k in ("slow", "base", "fast")]
    assert a[0] < a[1] < a[2], a
    # ceiling: even the fast case must stay below Internshala's FY25 revenue (INR 44.1 cr, Inc42) by year 3
    fast_y3 = sum(r["revenue"] for r in run("fast", 0)[24:36]) / 1e7
    assert fast_y3 < 44.1, fast_y3
    # steady state of the payer recursion: P* = new / (1 - r)
    s = SCEN["base"]; p = 0.0
    for _ in range(500):
        p = p * s["retain"] + 100 * s["conv"]
    assert abs(p - 100 * s["conv"] / (1 - s["retain"])) < 1e-6
    print("model ok")


if __name__ == "__main__":
    check() if "--check" in sys.argv else print(md_tables() + "\n" + market_md())
