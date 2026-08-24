from __future__ import annotations

from enterprise_rag.security.pii_redaction import redact


def test_redacts_email():
    result = redact("Reach out to jane.doe@example.com for details.")
    assert "jane.doe@example.com" not in result.text
    assert "REDACTED-EMAIL" in result.text
    assert "EMAIL" in result.redacted_types


def test_redacts_ssn():
    result = redact("SSN on file: 123-45-6789.")
    assert "123-45-6789" not in result.text
    assert "REDACTED-SSN" in result.text


def test_redacts_phone_number():
    result = redact("Call 555-987-6543 for support.")
    assert "REDACTED-PHONE" in result.text


def test_no_redaction_when_no_pii_present():
    result = redact("Employees get 16 weeks of parental leave.")
    assert result.had_redactions is False
    assert result.text == "Employees get 16 weeks of parental leave."


def test_multiple_pii_types_redacted_in_one_pass():
    result = redact("Contact jane@example.com or 555-111-2222, SSN 123-45-6789.")
    assert set(result.redacted_types) == {"EMAIL", "PHONE", "SSN"}
