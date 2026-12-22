"""Argon2id password hashing (app/core/passwords.py)."""

from app.core.passwords import (
    hash_password,
    needs_rehash,
    spend_verification_time,
    verify_password,
)


def test_hash_is_argon2id_with_the_rfc_9106_low_memory_profile() -> None:
    hashed = hash_password("a long passphrase")
    assert hashed.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert "a long passphrase" not in hashed


def test_correct_password_verifies_and_wrong_one_does_not() -> None:
    hashed = hash_password("a long passphrase")
    assert verify_password(hashed, "a long passphrase")
    assert not verify_password(hashed, "a long passphrasE")
    assert not verify_password(hashed, "")


def test_every_hash_has_its_own_salt() -> None:
    assert hash_password("same password") != hash_password("same password")


def test_malformed_hash_returns_false_instead_of_raising() -> None:
    assert not verify_password("not-a-hash", "anything")
    assert not verify_password("$argon2id$v=19$m=65536,t=3,p=4$broken", "anything")


def test_fresh_hash_does_not_need_rehash_but_weaker_one_does() -> None:
    assert not needs_rehash(hash_password("x" * 12))
    from argon2 import PasswordHasher

    weak = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash("x" * 12)
    assert needs_rehash(weak)
    assert verify_password(weak, "x" * 12)  # still accepted, then upgraded at login


def test_spend_verification_time_never_raises() -> None:
    spend_verification_time("whatever")
