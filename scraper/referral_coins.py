"""Referral coins: what a referral earns, and how the coins pay for a subscription.

A coin is one whole unit of the holder's own billing currency (INR 1, USD 1, ...). A referral
credits coins automatically (dashboard.grant_referral_reward); at checkout they turn into a
percentage discount on the first payment, capped at 25% of that payment. Dodo only takes
percentage codes (basis points), so the coins a discount costs are derived from the price we
display, never from anything the browser sends.

Pure functions only: no DB, no network. dashboard.py owns the ledger, dodo_payments.py the code.
"""
import math
import re
import secrets

CAP_BP = 2500            # 25% of the payment
RESERVATION_MINUTES = 120


def plan(coins: int, price_minor: int, precision: int = 2, cap_bp: int = CAP_BP) -> dict:
    """{"bp", "coins"}: the discount (basis points) and the coins it consumes.

    Never discounts more than the cap, never spends more coins than held, and rounds the coin
    cost up so the discount can never be worth more than the coins that paid for it.
    """
    coins = max(int(coins or 0), 0)
    price_minor = int(price_minor or 0)
    if coins <= 0 or price_minor <= 0:
        return {"bp": 0, "coins": 0}
    unit = 10 ** max(int(precision), 0)
    value_minor = coins * unit
    bp = min(cap_bp, int(value_minor * 10000 // price_minor))
    if bp <= 0:
        return {"bp": 0, "coins": 0}
    cost = math.ceil(price_minor * bp / 10000 / unit)
    return {"bp": bp, "coins": min(cost, coins)}


def new_code() -> str:
    """A single-use code nobody can guess: COIN-XXXXXXXXXX."""
    return "COIN-" + secrets.token_hex(5).upper()


_CODE_RE = re.compile(r"^COIN-[0-9A-F]{10}$")


def is_code(value: str) -> bool:
    return bool(_CODE_RE.match(str(value or "")))
