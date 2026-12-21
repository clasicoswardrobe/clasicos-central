"""Plain A4 PDFs for invoices and credit notes (for manual sharing)."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import get_settings
from app.core.validators import GST_STATE_CODES


def rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    p = abs(int(paise))
    return f"{sign}{p // 100:,}.{p % 100:02d}"


def state_label(code: str | None) -> str:
    return f"{GST_STATE_CODES.get(code, '')} ({code})" if code else "-"


def render(title: str, number: str, meta: list[tuple[str, str]], lines: list[dict], intra: bool,
           totals: dict, gstin: str | None, watermark: str | None = None) -> bytes:
    s = get_settings()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=f"{title} {number}")
    st = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{s.business_name}</b>", st["Title"]),
        Paragraph(s.business_address or "", st["Normal"]),
        Paragraph(f"GSTIN: <b>{gstin or '-'}</b>", st["Normal"]),
        Spacer(1, 4 * mm),
        Paragraph(f"<b>{title}</b> {number}" + (f"  <font color='red'><b>{watermark}</b></font>" if watermark else ""),
                  st["Heading2"]),
    ]
    meta_tbl = Table([[k, v] for k, v in meta], hAlign="LEFT", colWidths=[45 * mm, 120 * mm])
    meta_tbl.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("TEXTCOLOR", (0, 0), (0, -1), colors.grey)]))
    story += [meta_tbl, Spacer(1, 4 * mm)]
    tax_cols = ["CGST", "SGST"] if intra else ["IGST"]
    head = ["#", "Item", "SKU", "HSN", "Qty", "Rate", "Disc.", "Taxable", "GST %", *tax_cols, "Total"]
    data = [head]
    for i, ln in enumerate(lines, 1):
        taxes = [rupees(ln["cgst_paise"]), rupees(ln["sgst_paise"])] if intra else [rupees(ln["igst_paise"])]
        data.append([str(i), Paragraph(ln["name"], st["BodyText"]), ln["sku"], ln["hsn_code"], str(ln["qty"]),
                     rupees(ln.get("unit_price_paise", 0)), rupees(ln.get("discount_paise", 0)),
                     rupees(ln["taxable_paise"]), str(ln["gst_rate"]), *taxes, rupees(ln["total_paise"])])
    tt = [rupees(totals["cgst_paise"]), rupees(totals["sgst_paise"])] if intra else [rupees(totals["igst_paise"])]
    data.append(["", "Total", "", "", "", "", rupees(totals.get("discount_paise", 0)),
                 rupees(totals["taxable_paise"]), "", *tt, rupees(totals["total_paise"])])
    tbl = Table(data, repeatRows=1, colWidths=[8 * mm, 70 * mm, 32 * mm, 18 * mm, 15 * mm, 22 * mm, 20 * mm,
                                              24 * mm, 14 * mm] + [22 * mm] * len(tax_cols) + [26 * mm])
    tbl.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [tbl, Spacer(1, 4 * mm),
              Paragraph("Prices include GST. This is a computer-generated document.", st["Italic"])]
    doc.build(story)
    return buf.getvalue()
