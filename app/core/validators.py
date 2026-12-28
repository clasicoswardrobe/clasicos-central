import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.errors import validation

# GST state codes (CBIC list). 97 = Other Territory, 96 = Foreign country (exports).
GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "96": "Foreign Country", "97": "Other Territory",
}

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
HSN_RE = re.compile(r"^(\d{4}|\d{6}|\d{8})$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PIN_RE = re.compile(r"^[1-9][0-9]{5}$")
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def state_code(v: str | None, field: str = "state_code", required: bool = False) -> str | None:
    if v is None or v == "":
        if required:
            raise validation("State code is required.", field)
        return None
    v = str(v).zfill(2)
    if v not in GST_STATE_CODES:
        raise validation("Not a valid GST state code.", field)
    return v


def gstin(v: str | None, field: str = "gstin") -> str | None:
    if v is None or v == "":
        return None
    v = v.strip().upper()
    if not GSTIN_RE.match(v) or v[:2] not in GST_STATE_CODES:
        raise validation("GSTIN must be 15 characters in the format NNAAAAANNNNANZA.", field)
    return v


def hsn(v: str | None, field: str = "hsn_code") -> str | None:
    if v is None or v == "":
        return None
    v = str(v).strip()
    if not HSN_RE.match(v):
        raise validation("HSN must be 4, 6 or 8 digits.", field)
    return v


def phone(v: str | None, field: str = "phone", required: bool = False) -> str | None:
    """Accept 10-digit Indian mobile with optional +91, 91, 0 and spaces; return E.164."""
    if v is None or str(v).strip() == "":
        if required:
            raise validation("Phone is required.", field)
        return None
    s = re.sub(r"[\s\-()]", "", str(v))
    if s.startswith("+91"):
        s = s[3:]
    elif s.startswith("0091"):
        s = s[4:]
    elif len(s) == 12 and s.startswith("91"):
        s = s[2:]
    elif len(s) == 11 and s.startswith("0"):
        s = s[1:]
    if not re.fullmatch(r"[6-9]\d{9}", s):
        raise validation("Phone must be a 10-digit Indian mobile number.", field)
    return "+91" + s


def email(v: str | None, field: str = "email") -> str | None:
    if v is None or v == "":
        return None
    v = v.strip()
    if not EMAIL_RE.match(v) or len(v) > 254:
        raise validation("Email is not valid.", field)
    return v.lower()


def period(v: str, field: str = "period") -> str:
    if not PERIOD_RE.match(v or ""):
        raise validation("Period must be YYYY-MM.", field)
    return v


def quantity(v: Any, field: str = "qty", whole: bool = True, allow_zero: bool = False) -> Decimal:
    """Parse a quantity string/number. Positive, at most 3 decimals; whole for pieces."""
    if isinstance(v, float):
        v = repr(v)
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, AttributeError):
        raise validation("Quantity must be a number.", field)
    if not d.is_finite():
        raise validation("Quantity must be a number.", field)
    if d < 0 or (d == 0 and not allow_zero):
        raise validation("Quantity must be positive.", field)
    if d != d.quantize(Decimal("0.001")):
        raise validation("Quantity can have at most 3 decimal places.", field)
    if whole and d != d.to_integral_value():
        raise validation("Quantity must be a whole number for this item.", field)
    if d >= Decimal("100000000000"):
        raise validation("Quantity is too large.", field)
    return d.quantize(Decimal("0.001"))


def money(v: Any, field: str, allow_zero: bool = True) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise validation("Amount must be an integer number of paise.", field)
    if v < 0 or (v == 0 and not allow_zero):
        raise validation("Amount must be positive.", field)
    return v


def gst_rate(v: Any, field: str = "gst_rate") -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise validation("GST rate must be a number.", field)
    if d < 0 or d > 100 or d != d.quantize(Decimal("0.01")):
        raise validation("GST rate must be between 0 and 100 with at most 2 decimals.", field)
    return d.quantize(Decimal("0.01"))


# ---- card / Aadhaar rejection (sections 4.15 and 9.4) ----

SENSITIVE_KEY_RE = re.compile(
    r"(card[_\-\s]?(no|num|number)|cc[_\-]?(no|num|number)|credit[_\-]?card|debit[_\-]?card|"
    r"pan[_\-]?number|cvv|aadh?aa?r|uidai)",
    re.IGNORECASE,
)
# A whole token of 12-19 digits, or 4-digit groups split by one space or hyphen
# (1234 5678 9012, 4111-1111-1111-1111), or the 4-6-5 Amex layout. Tokens joined to
# letters, digits or hyphens on either side (SKUs, UUIDs) are not matched.
_DIGIT_RUN = re.compile(
    r"(?<![\w\-])(?:\d{12,19}|\d{4}(?:[ \-]\d{4}){2,3}(?:[ \-]\d{1,3})?|\d{4}[ \-]\d{6}[ \-]\d{5})(?![\w\-])")
# Fields whose own format is a long digit run that is not a card: the GST challan's CPIN (14 digits), or its CIN
# (the CPIN and a 4-letter bank code). Only an exact match is let through; anything else is still checked.
FORMAT_EXEMPT = {"challan_number": re.compile(r"^\d{14}(?:[A-Z]{4})?$")}
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def _verhoeff_ok(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def _luhn_ok(num: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def looks_like_card_or_aadhaar(text: str) -> bool:
    for m in _DIGIT_RUN.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) == 12 and digits[0] not in "01" and _verhoeff_ok(digits):
            return True
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return True
    return False


def find_sensitive(obj: Any, path: str = "") -> str | None:
    """Return the path of the first field that is named like, or contains, a card or Aadhaar number."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            if SENSITIVE_KEY_RE.search(str(k)):
                return p
            fmt = FORMAT_EXEMPT.get(str(k))
            if fmt is not None and isinstance(v, str) and fmt.match(v.strip()):
                continue
            hit = find_sensitive(v, p)
            if hit:
                return hit
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hit = find_sensitive(v, f"{path}[{i}]")
            if hit:
                return hit
    elif isinstance(obj, str):
        if not _UUID_RE.match(obj) and looks_like_card_or_aadhaar(obj):
            return path or "body"
    return None
