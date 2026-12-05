"""Render one document spec to xlsx, docx, pptx, pdf or md.

Money cells are integer pence. They are rendered as "£1,234.56" (negative as
"-£12.40") in text formats; in xlsx they are written as numeric pounds with a £
number format, and a row whose first cell starts with "Total" gets a real SUM
formula over the rows above it, so the workbook recalculates if edited.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

KINDS = ("xlsx", "docx", "pptx", "pdf", "md")
GBP_FORMAT = '"£"#,##0.00;-"£"#,##0.00'


@dataclass
class DocTable:
    columns: list[str]
    rows: list[list]
    money_cols: list[int] = field(default_factory=list)


@dataclass
class DocSection:
    heading: str
    paragraphs: list[str] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    table: DocTable | None = None


@dataclass
class DocSpec:
    title: str
    subtitle: str = ""
    sections: list[DocSection] = field(default_factory=list)
    footer: str = ""


# ----------------------------------------------------------------------------- helpers


def spec_from_dict(d: dict) -> DocSpec:
    sections = []
    for s in d.get("sections") or []:
        t = s.get("table")
        table = None
        if t:
            table = DocTable(
                columns=[str(c) for c in t.get("columns") or []],
                rows=[list(r) for r in t.get("rows") or []],
                money_cols=[int(i) for i in t.get("money_cols") or []],
            )
        sections.append(
            DocSection(
                heading=str(s.get("heading", "")),
                paragraphs=[str(p) for p in s.get("paragraphs") or []],
                bullets=[str(b) for b in s.get("bullets") or []],
                table=table,
            )
        )
    return DocSpec(
        title=str(d.get("title") or "Untitled"),
        subtitle=str(d.get("subtitle") or ""),
        sections=sections,
        footer=str(d.get("footer") or ""),
    )


def fmt_money(pence: Any) -> str:
    """Integer pence -> '£1,234.56' / '-£12.40'. Non-integers pass through as text."""
    if isinstance(pence, bool) or not isinstance(pence, int):
        return "" if pence is None else str(pence)
    sign = "-" if pence < 0 else ""
    p = abs(pence)
    return f"{sign}£{p // 100:,}.{p % 100:02d}"


def cell_text(value: Any, col: int, table: DocTable) -> str:
    if col in table.money_cols:
        return fmt_money(value)
    return "" if value is None else str(value)


def is_total_row(row: list) -> bool:
    return bool(row) and isinstance(row[0], str) and row[0].strip().lower().startswith("total")


def slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return (s or "document")[:60]


def _norm_row(row: list, width: int) -> list:
    row = list(row)[:width]
    return row + [None] * (width - len(row))


# ----------------------------------------------------------------------------- xlsx


def _render_xlsx(spec: DocSpec) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="E8EEF4")
    r = 1
    ws.cell(r, 1, spec.title).font = Font(bold=True, size=14)
    r += 1
    if spec.subtitle:
        ws.cell(r, 1, spec.subtitle).font = Font(italic=True, color="555555")
        r += 1
    widths: dict[int, int] = {1: 28}
    for sec in spec.sections:
        r += 1
        ws.cell(r, 1, sec.heading).font = Font(bold=True, size=12)
        r += 1
        for p in sec.paragraphs:
            c = ws.cell(r, 1, p)
            c.alignment = Alignment(wrap_text=False)
            r += 1
        for b in sec.bullets:
            ws.cell(r, 1, f"• {b}")
            r += 1
        t = sec.table
        if t:
            width = len(t.columns)
            for ci, col in enumerate(t.columns, start=1):
                c = ws.cell(r, ci, col)
                c.font = bold
                c.fill = head_fill
                widths[ci] = max(widths.get(ci, 10), min(60, len(str(col)) + 4))
            r += 1
            first_data = r
            for row in t.rows:
                row = _norm_row(row, width)
                total = is_total_row(row)
                for ci, value in enumerate(row):
                    col_no = ci + 1
                    if ci in t.money_cols:
                        if total and r > first_data:
                            letter = get_column_letter(col_no)
                            c = ws.cell(r, col_no, f"=SUM({letter}{first_data}:{letter}{r - 1})")
                        elif isinstance(value, int) and not isinstance(value, bool):
                            c = ws.cell(r, col_no, value / 100)
                        else:
                            c = ws.cell(r, col_no, None if value is None else str(value))
                        c.number_format = GBP_FORMAT
                        widths[col_no] = max(widths.get(col_no, 10), 14)
                    else:
                        c = ws.cell(r, col_no, None if value is None else value)
                        widths[col_no] = max(widths.get(col_no, 10), min(60, len(str(value or "")) + 2))
                    if total:
                        c.font = bold
                r += 1
    if spec.footer:
        r += 1
        ws.cell(r, 1, spec.footer).font = Font(italic=True, color="555555")
    for ci, w in widths.items():
        ws.column_dimensions[get_column_letter(ci)].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------- docx


def _render_docx(spec: DocSpec) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.add_heading(spec.title, level=0)
    if spec.subtitle:
        p = doc.add_paragraph()
        run = p.add_run(spec.subtitle)
        run.italic = True
        run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    for sec in spec.sections:
        doc.add_heading(sec.heading, level=1)
        for para in sec.paragraphs:
            doc.add_paragraph(para)
        for b in sec.bullets:
            doc.add_paragraph(b, style="List Bullet")
        t = sec.table
        if t:
            width = len(t.columns)
            table = doc.add_table(rows=1, cols=width)
            table.style = "Table Grid"
            for ci, col in enumerate(t.columns):
                cell = table.rows[0].cells[ci]
                cell.text = str(col)
                for run in cell.paragraphs[0].runs:
                    run.bold = True
            for row in t.rows:
                row = _norm_row(row, width)
                cells = table.add_row().cells
                total = is_total_row(row)
                for ci, value in enumerate(row):
                    cells[ci].text = cell_text(value, ci, t)
                    if total:
                        for run in cells[ci].paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph()
    if spec.footer:
        footer = doc.sections[0].footer.paragraphs[0]
        footer.text = spec.footer
        for run in footer.runs:
            run.font.size = Pt(8)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------- pptx

PPTX_ROWS_PER_SLIDE = 8


def _render_pptx(spec: DocSpec) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    title_layout, title_only = prs.slide_layouts[0], prs.slide_layouts[5]

    s = prs.slides.add_slide(title_layout)
    s.shapes.title.text = spec.title
    if len(s.placeholders) > 1:
        s.placeholders[1].text = spec.subtitle or spec.footer

    def footer(slide):
        if spec.footer:
            tb = slide.shapes.add_textbox(Inches(0.5), Inches(6.9), Inches(12.3), Inches(0.4))
            tb.text_frame.text = spec.footer
            for p in tb.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10)

    def add_text(slide, lines: list[tuple[str, bool]], top, height):
        tb = slide.shapes.add_textbox(Inches(0.6), top, Inches(12.1), height)
        tf = tb.text_frame
        tf.word_wrap = True
        for i, (line, bullet) in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = ("• " if bullet else "") + line
            for r in p.runs:
                r.font.size = Pt(16)

    for sec in spec.sections:
        lines = [(p, False) for p in sec.paragraphs] + [(b, True) for b in sec.bullets]
        t = sec.table
        chunks: list[list] = []
        if t:
            rows = [_norm_row(r, len(t.columns)) for r in t.rows]
            chunks = [rows[i : i + PPTX_ROWS_PER_SLIDE] for i in range(0, len(rows), PPTX_ROWS_PER_SLIDE)] or [[]]
        if not chunks:
            slide = prs.slides.add_slide(title_only)
            slide.shapes.title.text = sec.heading
            add_text(slide, lines or [("", False)], Inches(1.5), Inches(5.2))
            footer(slide)
            continue
        for n, chunk in enumerate(chunks):
            slide = prs.slides.add_slide(title_only)
            slide.shapes.title.text = sec.heading + (" (continued)" if n else "")
            top = Inches(1.5)
            if n == 0 and lines:
                add_text(slide, lines, top, Inches(1.4))
                top = Inches(3.0)
            assert t is not None
            nrows, ncols = len(chunk) + 1, len(t.columns)
            height = Inches(0.4) * nrows
            shape = slide.shapes.add_table(nrows, ncols, Inches(0.6), top, Inches(12.1), height)
            table = shape.table
            for ci, col in enumerate(t.columns):
                table.cell(0, ci).text = str(col)
            for ri, row in enumerate(chunk, start=1):
                for ci, value in enumerate(row):
                    table.cell(ri, ci).text = cell_text(value, ci, t)
            for ri in range(nrows):
                for ci in range(ncols):
                    for p in table.cell(ri, ci).text_frame.paragraphs:
                        for r in p.runs:
                            r.font.size = Pt(13)
                            if ri > 0 and is_total_row(chunk[ri - 1]):
                                r.font.bold = True
            footer(slide)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------- pdf


def _esc(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _render_pdf(spec: DocSpec) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    buf = io.BytesIO()

    def on_page(canvas, doc):
        if spec.footer:
            canvas.saveState()
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(colors.grey)
            canvas.drawString(18 * mm, 10 * mm, spec.footer[:150])
            canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, title=spec.title, leftMargin=18 * mm, rightMargin=18 * mm)
    story: list = [Paragraph(_esc(spec.title), styles["Title"])]
    if spec.subtitle:
        story.append(Paragraph(f"<i>{_esc(spec.subtitle)}</i>", styles["Normal"]))
    cell_style = styles["BodyText"].clone("cell", fontSize=8.5, leading=10.5)
    for sec in spec.sections:
        story.append(Spacer(1, 6))
        story.append(Paragraph(_esc(sec.heading), styles["Heading2"]))
        for p in sec.paragraphs:
            story.append(Paragraph(_esc(p), styles["BodyText"]))
        if sec.bullets:
            story.append(
                ListFlowable(
                    [ListItem(Paragraph(_esc(b), styles["BodyText"])) for b in sec.bullets],
                    bulletType="bullet",
                    leftIndent=12,
                )
            )
        t = sec.table
        if t:
            width = len(t.columns)
            data = [[Paragraph(f"<b>{_esc(c)}</b>", cell_style) for c in t.columns]]
            bold_rows = []
            for i, row in enumerate(t.rows, start=1):
                row = _norm_row(row, width)
                if is_total_row(row):
                    bold_rows.append(i)
                data.append([Paragraph(_esc(cell_text(v, ci, t)), cell_style) for ci, v in enumerate(row)])
            table = Table(data, repeatRows=1, hAlign="LEFT")
            style = [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3DD")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
            for col in t.money_cols:
                style.append(("ALIGN", (col, 1), (col, -1), "RIGHT"))
            for r in bold_rows:
                style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F4F6F8")))
            table.setStyle(TableStyle(style))
            story.append(Spacer(1, 4))
            story.append(table)
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


# ----------------------------------------------------------------------------- md


def _render_md(spec: DocSpec) -> bytes:
    out = [f"# {spec.title}", ""]
    if spec.subtitle:
        out += [f"_{spec.subtitle}_", ""]
    for sec in spec.sections:
        out += [f"## {sec.heading}", ""]
        for p in sec.paragraphs:
            out += [p, ""]
        if sec.bullets:
            out += [f"- {b}" for b in sec.bullets] + [""]
        t = sec.table
        if t:
            width = len(t.columns)
            out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in t.columns) + " |")
            out.append("| " + " | ".join("---:" if i in t.money_cols else "---" for i in range(width)) + " |")
            for row in t.rows:
                row = _norm_row(row, width)
                out.append("| " + " | ".join(cell_text(v, i, t).replace("|", "\\|") for i, v in enumerate(row)) + " |")
            out.append("")
    if spec.footer:
        out += ["---", "", f"_{spec.footer}_", ""]
    return "\n".join(out).encode("utf-8")


_RENDERERS = {
    "xlsx": _render_xlsx,
    "docx": _render_docx,
    "pptx": _render_pptx,
    "pdf": _render_pdf,
    "md": _render_md,
}


def render(kind: str, spec: DocSpec) -> bytes:
    kind = (kind or "").lower().lstrip(".")
    if kind not in _RENDERERS:
        raise ValueError(f"unsupported document kind {kind!r}; use one of {', '.join(KINDS)}")
    return _RENDERERS[kind](spec)


def create_and_store(
    org_id: str,
    kind: str,
    spec: DocSpec,
    client: str = "",
    folder: str = "",
    created_by: str = "agent",
) -> dict:
    """Render, save to shared storage, and return the file row plus a share_url."""
    from proven.storage import files

    kind = (kind or "").lower().lstrip(".")
    data = render(kind, spec)
    name = f"{slugify(spec.title)}.{kind}"
    row = files.save_file(
        org_id,
        name,
        data,
        created_by=created_by,
        client=client,
        folder=folder,
        meta={"kind": kind, "title": spec.title, "subtitle": spec.subtitle},
    )
    row["share_url"] = files.share_url(row["id"])
    return row
