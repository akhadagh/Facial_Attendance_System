"""Checking and tidying user input before it reaches the database.

Each function returns the cleaned value or raises ValueError with a message
that can be shown to the user as it is.
"""

from __future__ import annotations

import re

_INDEX = re.compile(r"^[A-Z0-9/-]{5,20}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")
_COURSE = re.compile(r"^[A-Z]{2,6} ?\d{3,4}[A-Z]?$")


def index_number(raw: str) -> str:
    value = re.sub(r"\s+", "", raw or "").upper()
    if not _INDEX.match(value):
        raise ValueError("Index number must be 5 to 20 letters or digits (/ and - allowed).")
    return value


def phone_number(raw: str) -> str:
    """Ghana mobile number -> international format +233XXXXXXXXX.

    Accepts 0241234567, 024 123 4567, 233241234567 and +233241234567.
    """
    digits = re.sub(r"[\s()-]", "", raw or "")
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("233"):
        local = digits[3:]
    elif digits.startswith("0"):
        local = digits[1:]
    else:
        local = digits
    if not (local.isdigit() and len(local) == 9 and local[0] in "2345"):
        raise ValueError("Phone number must be a Ghana mobile number, for example 024 123 4567.")
    return "+233" + local


def email(raw: str | None, required: bool = False) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        if required:
            raise ValueError("Email address is required.")
        return None
    if len(value) > 255 or not _EMAIL.match(value):
        raise ValueError("Email address is not valid.")
    return value


def full_name(raw: str) -> str:
    value = re.sub(r"\s+", " ", raw or "").strip()
    if not 2 <= len(value) <= 120:
        raise ValueError("Name must be between 2 and 120 characters.")
    if any(ch in value for ch in "<>{}"):
        raise ValueError("Name contains characters that are not allowed.")
    return value


def course_code(raw: str) -> str:
    value = re.sub(r"\s+", " ", raw or "").strip().upper()
    if not _COURSE.match(value):
        raise ValueError("Course code must look like CSC 401 or BCS401.")
    return value
