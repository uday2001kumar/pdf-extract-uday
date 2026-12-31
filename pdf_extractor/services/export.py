import csv
import io
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def export_csv(columns, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", "details.csv"


def export_xlsx(columns, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Extracted Details"

    header_fill = PatternFill(start_color="EEF2FA", end_color="EEF2FA", fill_type="solid")
    header_font = Font(bold=True, color="14284B")
    thin_side = Side(style="thin", color="C9D3E6")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws.append(columns)
    for col_idx in range(1, len(columns) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for row in rows:
        ws.append(list(row))
        row_idx = ws.max_row
        for col_idx in range(1, len(columns) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    for col_idx, header in enumerate(columns, start=1):
        max_len = len(str(header))
        for row in rows:
            if col_idx - 1 < len(row):
                max_len = max(max_len, len(str(row[col_idx - 1])))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 60)

    ws.freeze_panes = "A2"

    output = io.BytesIO()
    wb.save(output)
    return (
        output.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "details.xlsx",
    )


def export_pdf(columns, rows):
    output = io.BytesIO()
    page_size = landscape(A4) if len(columns) > 4 else A4
    doc = SimpleDocTemplate(output, pagesize=page_size, leftMargin=28, rightMargin=28, topMargin=32, bottomMargin=32)

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleStyle",
        parent=styles["Heading1"],
        textColor=colors.HexColor("#14284B"),
        fontSize=15,
        spaceAfter=12,
    )
    header_style = ParagraphStyle(
        "HeaderStyle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.white,
    )
    cell_style = ParagraphStyle(
        "CellStyle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=10.5,
        textColor=colors.HexColor("#14284B"),
    )

    table_data = [[Paragraph(escape(str(c)), header_style) for c in columns]]
    for row in rows:
        padded = list(row) + [""] * max(0, len(columns) - len(row))
        table_data.append([Paragraph(escape(str(val)), cell_style) for val in padded[: len(columns)]])

    col_count = max(len(columns), 1)
    col_widths = [doc.width / col_count] * col_count
    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#14284B")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF2FA")]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9D3E6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    story = [Paragraph("Extracted PDF Details", title_style), Spacer(1, 6), table]
    doc.build(story)
    return output.getvalue(), "application/pdf", "details.pdf"


EXPORTERS = {
    "csv": export_csv,
    "xlsx": export_xlsx,
    "pdf": export_pdf,
}
