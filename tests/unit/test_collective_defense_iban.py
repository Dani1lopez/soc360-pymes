"""Unit tests for collective_defense.iban (F09 T1)."""

from __future__ import annotations

import logging

import pytest

from app.modules.collective_defense.iban import (
    InvalidIBANError,
    extract_last4,
    hmac_iban,
    normalize_iban,
    validate_iban,
)

VALID_ES_IBAN = "ES9121000418450200051332"
VALID_DE_IBAN = "DE89370400440532013000"
VALID_FR_IBAN = "FR7630006000011234567890189"


@pytest.mark.unit
def test_valid_spanish_iban_passes() -> None:
    assert validate_iban(VALID_ES_IBAN) == VALID_ES_IBAN
    assert extract_last4(VALID_ES_IBAN) == "1332"


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_iban",
    [
        "",
        "ES91",  # too short
        "ES9121000418450200051333",  # bad mod-97 check digit
        "ES91210004184502000513320",  # 25 chars for ES
        "XX9121000418450200051332",  # unknown country
        "123456789012345678901234",  # digits instead of country code
        "ES91 2100 0418 4502 0005 133!",  # invalid character
    ],
)
def test_invalid_iban_raises(bad_iban: str) -> None:
    with pytest.raises(InvalidIBANError):
        validate_iban(bad_iban)


@pytest.mark.unit
def test_spaces_hyphens_and_lowercase_normalized() -> None:
    messy = "  es91 2100-0418 4502 0005 1332  "
    assert normalize_iban(messy) == VALID_ES_IBAN
    assert validate_iban(messy) == VALID_ES_IBAN


@pytest.mark.unit
def test_other_country_ibans_validated_by_length_and_mod97() -> None:
    assert validate_iban(VALID_DE_IBAN) == VALID_DE_IBAN
    assert validate_iban(VALID_FR_IBAN) == VALID_FR_IBAN
    with pytest.raises(InvalidIBANError):
        validate_iban("DE89370400440532013001")


@pytest.mark.unit
def test_same_iban_produces_same_hmac_and_different_secret_differs() -> None:
    secret_a = "test-secret-key-alpha-0001"
    secret_b = "test-secret-key-beta-0002"

    h1 = hmac_iban(VALID_ES_IBAN, secret_a)
    h2 = hmac_iban("es91 2100 0418 4502 0005 1332", secret_a)
    h3 = hmac_iban(VALID_ES_IBAN, secret_b)

    assert len(h1) == 64
    assert h1 == h2
    assert h1 != h3


@pytest.mark.unit
def test_iban_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        validate_iban(VALID_ES_IBAN)
        hmac_iban(VALID_ES_IBAN, "secret-for-log-test")
        try:
            validate_iban("ES9121000418450200051333")
        except InvalidIBANError:
            pass

    joined = " ".join(record.getMessage() for record in caplog.records)
    assert VALID_ES_IBAN not in joined
    assert "ES9121000418450200051333" not in joined
    assert "21000418450200051332" not in joined
