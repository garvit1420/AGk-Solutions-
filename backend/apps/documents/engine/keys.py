"""Comparing identity values from different documents.

Two spreadsheets rarely store the same roll number the same way: one has the
number 101, the other the text "101 ", a third "CS-101". How strictly values
are compared is the user's explicit choice on each relationship:

exact       the text must be identical after trimming surrounding spaces
normalized  also ignores letter case, repeated spaces and number formatting
            (101, 101.0 and "101" are the same)
loose       also ignores punctuation, spaces and leading zeros
            ("CS-0101" and "cs 101" are the same)
"""

import re
from datetime import date, datetime
from decimal import Decimal

MATCH_MODES = ("exact", "normalized", "loose")


def _number_text(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        number = Decimal(str(value))
        if number == number.to_integral_value():
            return str(int(number))
        return format(number.normalize(), "f")
    return None


def is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def normalise_key(value, mode="normalized"):
    """The comparable form of an identity value, or None if it is blank."""
    if is_blank(value):
        return None
    if isinstance(value, (date, datetime)):
        value = value.isoformat()[:10]
    number = _number_text(value)
    if mode == "exact":
        return number if number is not None else str(value).strip()

    text = number if number is not None else str(value).strip()
    text = re.sub(r"\s+", " ", text).casefold()
    if number is None and not re.match(r"^-?0\d", text):
        # "101.0" typed as text is still the number 101; "0101" stays text,
        # since leading zeros are only ignored in loose matching.
        try:
            parsed = Decimal(text)
        except Exception:  # noqa: BLE001 - not a number, keep the text
            parsed = None
        if parsed is not None and parsed.is_finite():
            text = _number_text(parsed)
    if mode == "loose":
        text = re.sub(r"[^0-9a-zऀ-ॿ]", "", text)
        # Leading zeros of every digit run: "cs0101" -> "cs101".
        text = re.sub(r"(?<![0-9])0+(?=[0-9])", "", text)
    return text or None
