"""Document rendering: every kind re-opens, money formats correctly, totals are formulas."""
from __future__ import annotations

import io

import pytest

from proven import config
from proven.core import store
from proven.docs import generate as g


@pytest.fixture()
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://test.local")
    config.reload_settings()
    import proven.storage.files  # noqa: F401  (registers its tables)

    store.init_db()
    yield tmp_path
    config.reload_settings()


SPEC_DICT = {
    "title": "Helen Carter: tax to set aside",
    "subtitle": "2026-27, prepared for Fiona's review",
    "sections": [
        {
            "heading": "Rent and costs",
            "paragraphs": ["Every line links to its statement.", "Fees & charges <checked>."],
            "bullets": ["Assumes nothing changes in December"],
            "table": {
                "columns": ["Item", "Source", "Amount"],
                "rows": [
                    ["Rent received", "Hollybush Sep, page 1", 625000],
                    ["Agent fees", "Hollybush Sep, page 1", -90000],
                    ["Refund", "bank row 9", -1240],
                    ["Total", "", 533760],
                ],
                "money_cols": [2],
            },
        },
        {"heading": "What I can't tell", "paragraphs": ["Your other income."]},
    ],
    "footer": "Figures verified by Lean, certificate cert_123",
}


def big_spec(rows: int = 20) -> g.DocSpec:
    return g.DocSpec(
        title="Many rows",
        sections=[
            g.DocSection(
                heading="Ledger",
                table=g.DocTable(["Row", "Amount"], [[f"r{i}", i * 100] for i in range(rows)], money_cols=[1]),
            )
        ],
    )


def test_fmt_money():
    assert g.fmt_money(123456) == "£1,234.56"
    assert g.fmt_money(-1240) == "-£12.40"
    assert g.fmt_money(5) == "£0.05"
    assert g.fmt_money(0) == "£0.00"
    assert g.fmt_money(-100000000) == "-£1,000,000.00"
    assert g.fmt_money("n/a") == "n/a"
    assert g.fmt_money(None) == ""


def test_spec_from_dict_roundtrip():
    spec = g.spec_from_dict(SPEC_DICT)
    assert spec.title.startswith("Helen")
    assert spec.sections[0].table is not None
    assert spec.sections[0].table.money_cols == [2]
    assert spec.sections[1].table is None
    assert g.spec_from_dict({}).title == "Untitled"


def test_xlsx_reopens_with_sum_formula_and_gbp_format():
    from openpyxl import load_workbook

    data = g.render("xlsx", g.spec_from_dict(SPEC_DICT))
    ws = load_workbook(io.BytesIO(data)).active
    total_row = next(r for r in ws.iter_rows() if r[0].value == "Total")
    cell = total_row[2]
    assert isinstance(cell.value, str) and cell.value.startswith("=SUM(C")
    first = next(r for r in ws.iter_rows() if r[0].value == "Rent received")[2]
    assert first.value == 6250.0
    assert "£" in first.number_format
    neg = next(r for r in ws.iter_rows() if r[0].value == "Refund")[2]
    assert neg.value == -12.4
    # the SUM range covers exactly the three data rows above it
    rng = cell.value[len("=SUM(") : -1]
    start, end = rng.split(":")
    assert int(end[1:]) == cell.row - 1 and int(start[1:]) == first.row


def test_docx_reopens_and_formats_money():
    import docx

    d = docx.Document(io.BytesIO(g.render("docx", g.spec_from_dict(SPEC_DICT))))
    texts = [p.text for p in d.paragraphs]
    assert "Helen Carter: tax to set aside" in texts
    cells = [c.text for row in d.tables[0].rows for c in row.cells]
    assert "£6,250.00" in cells and "-£12.40" in cells and "£5,337.60" in cells
    assert "cert_123" in d.sections[0].footer.paragraphs[0].text


def test_pptx_reopens_and_paginates_tables():
    from pptx import Presentation

    prs = Presentation(io.BytesIO(g.render("pptx", g.spec_from_dict(SPEC_DICT))))
    assert len(prs.slides) == 3  # title + 2 sections
    prs2 = Presentation(io.BytesIO(g.render("pptx", big_spec(20))))
    # title + ceil(20/8)=3 table slides
    assert len(prs2.slides) == 4
    titles = [s.shapes.title.text for s in prs2.slides]
    assert titles[2].endswith("(continued)")
    tables = [sh for s in prs2.slides for sh in s.shapes if sh.has_table]
    assert [len(t.table.rows) for t in tables] == [9, 9, 5]


def test_pdf_is_valid():
    data = g.render("pdf", g.spec_from_dict(SPEC_DICT))
    assert data.startswith(b"%PDF")
    assert b"%%EOF" in data[-1024:]
    assert g.render("pdf", big_spec(200)).startswith(b"%PDF")


def test_md_renders_table():
    md = g.render("md", g.spec_from_dict(SPEC_DICT)).decode()
    assert "# Helen Carter: tax to set aside" in md
    assert "| Rent received | Hollybush Sep, page 1 | £6,250.00 |" in md
    assert "---:" in md


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        g.render("exe", g.spec_from_dict(SPEC_DICT))


def test_ragged_rows_do_not_crash():
    spec = g.DocSpec(
        title="Ragged",
        sections=[g.DocSection("t", table=g.DocTable(["a", "b", "c"], [["x"], ["y", 1, 2, 3]], money_cols=[1]))],
    )
    for kind in g.KINDS:
        assert g.render(kind, spec)


def test_create_and_store_returns_share_url(tmp_data):
    from proven.storage import files

    row = g.create_and_store("org_abc", "xlsx", g.spec_from_dict(SPEC_DICT), client="carter", folder="advice")
    assert row["share_url"].startswith("http://test.local/s/")
    assert row["name"] == "helen-carter-tax-to-set-aside.xlsx"
    assert row["client"] == "carter" and row["folder"] == "advice"
    assert files.read_file(row["id"])[:2] == b"PK"
    assert files.list_files("org_abc", "carter")[0]["meta"]["kind"] == "xlsx"
