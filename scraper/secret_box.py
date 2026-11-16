"""Encrypt secrets we must be able to read back (e.g. a user's Telegram bot token).

Fernet (AES-128-CBC + HMAC) from `cryptography`, already installed via PyJWT[crypto].
Key: SECRETS_ENC_KEY (a Fernet key: `python -c "from cryptography.fernet import Fernet;
print(Fernet.generate_key().decode())"`). Fails closed: with no key, seal() raises rather
than storing plaintext. unseal() passes legacy plaintext through, so rows written before
this existed keep working until re-saved.

Tokens we only ever compare (invite links) are hashed instead: see hash_token().
"""
import hashlib
import logging
import os

log = logging.getLogger("job_scraper.secret_box")
PREFIX = "enc1:"


def _fernet():
    from cryptography.fernet import Fernet
    key = os.getenv("SECRETS_ENC_KEY", "")
    if not key:
        raise RuntimeError("SECRETS_ENC_KEY is not set; refusing to store a secret in plaintext")
    return Fernet(key.encode())


def seal(plain: str | None) -> str | None:
    if not plain:
        return plain
    if plain.startswith(PREFIX):
        return plain
    return PREFIX + _fernet().encrypt(plain.encode()).decode()


def unseal(stored: str | None) -> str | None:
    if not stored or not stored.startswith(PREFIX):
        return stored
    try:
        return _fernet().decrypt(stored[len(PREFIX):].encode()).decode()
    except Exception as e:  # missing or rotated key: treat the secret as unavailable
        log.warning("could not decrypt a stored secret (%s)", type(e).__name__)
        return None


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()
