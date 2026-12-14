"""Where to pay a referrer.

A referral pays a flat INR 99 per friend who subscribes, whatever the friend's country, settled
by us directly in INR or USD. Nothing here moves money: this module only validates and stores
the payee details the user gives us, so a payment can be made by hand or by a settlement job.

India gets a UPI ID. Everyone else gets PayPal or bank transfer details (account holder, bank,
SWIFT/BIC or IBAN, and for some countries a routing or sort code). Account numbers are stored
but never returned in full: the API shows the last four characters only.
"""
import re

UPI_RE = re.compile(r"^[a-z0-9._\-]{2,256}@[a-z]{2,64}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
SWIFT_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
IBAN_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{8,30}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
MAX_FIELD = 200

REWARD_NOTE = ("Each friend who subscribes adds coins to your balance (99 in India, 1 elsewhere). "
               "Coins come off your next subscription payment, up to 25% off.")


def _s(value, limit: int = MAX_FIELD) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def validate(payload: dict) -> tuple[dict | None, str | None]:
    """(clean record, None) when the details are usable, else (None, a message for the user)."""
    country = _s(payload.get("country"), 2).upper()
    if not COUNTRY_RE.match(country):
        return None, "Pick the country your bank or UPI account is in."
    holder = _s(payload.get("account_holder"))

    if country == "IN":
        upi = _s(payload.get("upi_id"), 256).lower()
        if not UPI_RE.match(upi):
            return None, "Enter a valid UPI ID, like yourname@bank."
        return {"country": "IN", "method": "upi", "currency": "INR",
                "upi_id": upi, "account_holder": holder}, None

    method = _s(payload.get("method"), 20).lower()
    if method == "paypal":
        email = _s(payload.get("paypal_email")).lower()
        if not EMAIL_RE.match(email):
            return None, "Enter the email address of your PayPal account."
        return {"country": country, "method": "paypal", "currency": "USD",
                "paypal_email": email, "account_holder": holder}, None

    if method != "bank":
        return None, "Choose PayPal or bank transfer."
    if not holder:
        return None, "Enter the account holder's name exactly as the bank shows it."
    bank = _s(payload.get("bank_name"))
    if not bank:
        return None, "Enter the bank's name."
    swift = _s(payload.get("swift_bic"), 11).upper().replace(" ", "")
    iban = _s(payload.get("iban"), 34).upper().replace(" ", "")
    account = _s(payload.get("account_number"), 34).replace(" ", "")
    if not swift and not iban and not account:
        return None, "Enter an IBAN, or a SWIFT/BIC code with your account number."
    if swift and not SWIFT_RE.match(swift):
        return None, "That SWIFT/BIC code doesn't look right: 8 or 11 letters and digits."
    if iban and not IBAN_RE.match(iban):
        return None, "That IBAN doesn't look right."
    return {"country": country, "method": "bank", "currency": "USD",
            "account_holder": holder, "bank_name": bank, "swift_bic": swift,
            "iban": iban, "account_number": account,
            "routing": _s(payload.get("routing"), 40), "bank_country": country}, None


def mask(record: dict) -> dict:
    """What the API may return: the same fields, with every account number cut to four characters."""
    out = dict(record)
    for key in ("account_number", "iban", "upi_id", "paypal_email"):
        value = out.get(key) or ""
        if value:
            out[key] = ("•" * max(0, len(value) - 4)) + value[-4:]
    return out


def reward_for(country: str) -> tuple[str, int]:
    """(currency, minor units) owed for one referral: INR 99 for India, USD 1 for everyone else."""
    return ("INR", 9900) if (country or "").upper() == "IN" else ("USD", 100)


def amount_text(currency: str, amount_minor: int | None) -> str:
    """'INR 99' or 'USD 1' for a stored reward. Falls back to the flat rule when the row has none."""
    if not amount_minor:
        currency, amount_minor = ("USD", 100)
    major = amount_minor / 100
    return f"{currency} {major:.0f}" if major == int(major) else f"{currency} {major:.2f}"


# A user-chosen referral code. Lowercase only because lookups are case-insensitive and the
# stored code is the one in every shared link.
CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{3,23}$")
RESERVED_CODES = {"admin", "support", "guaq", "employed", "null", "undefined", "none"}


def validate_code(raw) -> tuple[str | None, str | None]:
    """(normalised code, None) or (None, message for the user)."""
    code = str(raw or "").strip().lower()
    if not CODE_RE.match(code):
        return None, "Use 4 to 24 letters, numbers, dashes or underscores."
    if code in RESERVED_CODES:
        return None, "That code is reserved. Pick another."
    return code, None


# Fields that identify where money goes. Sealed (Fernet, secret_box) in the database; the
# plaintext only exists in memory for the admin who pays the referrer.
SENSITIVE = ("upi_id", "paypal_email", "account_holder", "swift_bic", "iban",
             "account_number", "routing")


def seal_record(record: dict) -> dict:
    """The record with every sensitive field encrypted. Raises RuntimeError with no key."""
    import secret_box
    out = dict(record)
    for key in SENSITIVE:
        if out.get(key):
            out[key] = secret_box.seal(out[key])
    return out


def unseal_record(record: dict | None) -> dict | None:
    """Inverse of seal_record. Legacy plaintext rows pass through unchanged."""
    if not record:
        return record
    import secret_box
    out = dict(record)
    for key in SENSITIVE:
        if out.get(key):
            out[key] = secret_box.unseal(out[key])
    return out
