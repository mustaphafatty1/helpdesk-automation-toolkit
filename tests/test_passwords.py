from helpdesk.passwords import (
    DIGITS,
    HIDDEN_PASSWORD,
    LOWER,
    SYMBOLS,
    UPPER,
    display_password,
    generate_temporary_password,
    hash_password,
    verify_password,
)


def test_temporary_password_meets_the_policy():
    passwords = {generate_temporary_password() for _ in range(30)}
    assert len(passwords) > 1
    for password in passwords:
        assert len(password) == 16
        assert any(character in LOWER for character in password)
        assert any(character in UPPER for character in password)
        assert any(character in DIGITS for character in password)
        assert any(character in SYMBOLS for character in password)
        assert "0" not in password
        assert "1" not in password
        assert "O" not in password
        assert "I" not in password
        assert "l" not in password


def test_password_can_avoid_a_username_fragment():
    for _ in range(20):
        password = generate_temporary_password(exclude="q")
        assert "q" not in password.casefold()


def test_hash_round_trip_uses_a_random_salt():
    password = "correct-horse"
    first = hash_password(password)
    second = hash_password(password)
    assert first != second
    assert first.startswith("pbkdf2_sha256$100000$")
    assert verify_password(password, first)
    assert not verify_password("wrong-horse", first)
    assert not verify_password(password, "not-a-hash")
    assert not verify_password(password, first + "aa")


def test_display_password_stays_hidden_unless_demo_mode():
    assert display_password("Secret-Value-123", reveal=False) == HIDDEN_PASSWORD
    assert display_password("Secret-Value-123", reveal=True) == "Secret-Value-123"
