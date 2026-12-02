import pytest

from app import validation


@pytest.mark.parametrize("raw", ["0241234567", "024 123 4567", "233241234567", "+233 24 123 4567", "(024) 123-4567"])
def test_ghana_phone_numbers_normalised(raw):
    assert validation.phone_number(raw) == "+233241234567"


@pytest.mark.parametrize("raw", ["", "12345", "0141234567", "+44 7700 900123", "02412345678", "abc"])
def test_bad_phone_numbers_rejected(raw):
    with pytest.raises(ValueError):
        validation.phone_number(raw)


def test_index_number_cleaned():
    assert validation.index_number(" b2023 12345 ") == "B202312345"


@pytest.mark.parametrize("raw", ["", "abc", "B2023<script>", "x" * 25])
def test_bad_index_numbers_rejected(raw):
    with pytest.raises(ValueError):
        validation.index_number(raw)


def test_email_optional_and_lowercased():
    assert validation.email("") is None
    assert validation.email(" Ama.Mensah@KTU.edu.gh ") == "ama.mensah@ktu.edu.gh"
    with pytest.raises(ValueError):
        validation.email("", required=True)
    with pytest.raises(ValueError):
        validation.email("not-an-email")


def test_full_name_tidied_and_checked():
    assert validation.full_name("  Kofi   Boateng ") == "Kofi Boateng"
    for bad in ["K", "<b>Kofi</b>", "x" * 121]:
        with pytest.raises(ValueError):
            validation.full_name(bad)


def test_course_code():
    assert validation.course_code("csc  401") == "CSC 401"
    assert validation.course_code("BCS401") == "BCS401"
    with pytest.raises(ValueError):
        validation.course_code("Computer Vision")
