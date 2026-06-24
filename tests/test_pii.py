from app.security.pii import contains_pii, deidentify


def test_email_and_phone_redacted():
    r = deidentify("Contact alice@example.com or +48 600 123 456 urgently.")
    assert "[EMAIL]" in r.text and "[PHONE]" in r.text
    assert "alice@example.com" not in r.text
    assert r.count >= 2


def test_pesel_redacted():
    assert contains_pii("PESEL 90010112345 belongs to the employee")
