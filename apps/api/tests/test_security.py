from rubricflow_api.security import hash_password, normalize_email, verify_password


def test_password_hashing_and_verification() -> None:
    password = "CorrectHorseBattery1!"
    password_hash = hash_password(password)

    assert password not in password_hash
    assert verify_password(password, password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_email_normalization() -> None:
    assert normalize_email("  Person@Example.COM ") == "person@example.com"
