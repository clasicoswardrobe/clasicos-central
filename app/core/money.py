"""Money and tax arithmetic. All amounts are integer paise. Rounding is always half-up."""
from decimal import ROUND_HALF_UP, Decimal


def round_half_up(x: Decimal | int) -> int:
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def extend(unit_paise: int, qty: Decimal) -> int:
    """Price for a quantity (fabric may be fractional), rounded to the paisa."""
    return round_half_up(Decimal(unit_paise) * Decimal(qty))


def back_out_taxable(gross_paise: int, rate: Decimal) -> int:
    """Taxable value inside a GST-inclusive amount: round(P * 100 / (100 + R))."""
    return round_half_up(Decimal(gross_paise) * 100 / (Decimal(100) + Decimal(rate)))


def split_tax(tax_paise: int, intra_state: bool) -> tuple[int, int, int]:
    """Returns (cgst, sgst, igst). CGST = tax/2 rounded half-up, SGST = remainder."""
    if intra_state:
        cgst = round_half_up(Decimal(tax_paise) / 2)
        return cgst, tax_paise - cgst, 0
    return 0, 0, tax_paise


def line_tax(gross_paise: int, rate: Decimal, intra_state: bool) -> dict:
    taxable = back_out_taxable(gross_paise, rate)
    cgst, sgst, igst = split_tax(gross_paise - taxable, intra_state)
    return {"taxable_paise": taxable, "cgst_paise": cgst, "sgst_paise": sgst, "igst_paise": igst,
            "line_total_paise": gross_paise}


def spread(total: int, weights: list[int]) -> list[int]:
    """Split ``total`` across lines in proportion to ``weights``; the rounding
    difference goes to the largest line so the parts always sum to ``total``."""
    if total == 0 or not weights:
        return [0] * len(weights)
    wsum = sum(weights)
    if wsum <= 0:
        raise ValueError("cannot spread over zero weights")
    parts = [round_half_up(Decimal(total) * w / wsum) for w in weights]
    largest = max(range(len(weights)), key=lambda i: weights[i])
    parts[largest] += total - sum(parts)
    return parts


def prorate(amount: int, part: Decimal, whole: Decimal) -> int:
    return round_half_up(Decimal(amount) * Decimal(part) / Decimal(whole))
