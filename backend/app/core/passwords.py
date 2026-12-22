"""Password hashing with Argon2id.

A password is never stored, logged or returned. We store only a *hash*: a
one-way, deliberately slow and memory-hungry fingerprint. To check a login we
hash the attempt the same way and compare.

Why Argon2id: it is the winner of the Password Hashing Competition and the
first choice of OWASP and RFC 9106. "id" mixes two modes, resisting both GPU
cracking and side-channel attacks. Each hash carries its own random salt and
its parameters, e.g.::

    $argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>

Parameters: argon2-cffi's defaults, the RFC 9106 "low memory" profile:
3 passes over 64 MiB with 4 lanes (stronger than OWASP's minimum of
19 MiB / 2 passes). If they ever change, ``verify_password`` reports that the
stored hash should be upgraded, and the login service re-hashes it.
"""

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # Argon2id with the RFC 9106 low-memory profile


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True if ``password`` matches. Never raises for a wrong or malformed hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older/weaker parameters than today's."""
    return _hasher.check_needs_rehash(password_hash)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("timing-equaliser-not-a-real-password")


def spend_verification_time(password: str) -> None:
    """Do the same slow work as a real check, for an email that has no account.

    Without this, "unknown email" would answer in microseconds and "wrong
    password" in ~50 ms, letting an attacker discover which emails are
    registered just by timing the login endpoint.
    """
    verify_password(_dummy_hash(), password)
