"""Baholash qaydnomasi — Excel (admin «Qaydnomalar» bo'limi, 2026-12-20).

PDF (`reports/records_sheet.html` ← `_qaydnoma_base.html`) bilan bir xil ko'rinish: universitet
nomi, «Baholash qaydnomasi», meta qatori (bo'lsa), «Jami: N ta talaba · Shakllantirilgan: …»,
13 ustunli jadval, shkala izohi va imzolar (talabalar amaliyoti bo'limi boshlig'i va amaliyot
rahbari — avvalgicha). Ma'lumot `records.admin_qaydnoma_context` dan — ballar qayta
hisoblanmaydi.

Ball katagi: ustun maksimumi barcha qatorlarda bir xil bo'lsa — son (maksimum sarlavhada),
turli amaliyot turlari aralash bo'lsa — PDF dagidek «ball/maks» matni; ball yo'q — «—».
"""

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins

from app.services.excel_reports import UNIVERSITY_NAME, put_text_cell

DASH = "—"
FONT_NAME = "Times New Roman"
TITLE = "Baholash qaydnomasi"

#: (sarlavha, eng katta kenglik) — PDF jadvali bilan bir xil tartib
COLUMNS: tuple[tuple[str, int], ...] = (
    ("№", 6),
    ("Talaba (F.I.Sh.)", 40),
    ("Mutaxassislik", 30),
    ("Guruh", 14),
    ("Kurs", 6),
    ("Amaliyot nomi", 30),
    ("Amaliyot obyekti", 34),
    ("Muddat", 25),
    ("Davomat bali", 12),
    ("Topshiriqlar bali", 13),
    ("Hisobot bali", 12),
    ("Umumiy ball", 12),
    ("Baho", 8),
)
#: Ball ustunlari: ustun raqami (1 dan) → (qaydnoma ustuni, ball kaliti, maksimum kaliti)
SCORE_COLUMNS: dict[int, tuple[str, str, str]] = {
    9: ("attendance", "attendance_score", "attendance_max"),
    10: ("tasks", "tasks_score", "tasks_max"),
    11: ("report", "report_score", "report_max"),
    12: ("total", "total", "total_max"),
}
GRADE_COLUMN = 13
#: Bir qatorda qoladigan ustunlar (PDF dagi `nowrap`): talaba F.I.Sh. va muddat
NOWRAP_COLUMNS = frozenset({2, 8})

DASH_NOTE = (
    "«—» — ball hali qo'yilmagan (masalan, hisobot baholanmagan). Umumiy ball va Baho barcha "
    "mezonlar baholangandan keyin chiqadi."
)
MISMATCH_NOTE = "* Baho yakunlangandan keyin ma'lumotlar o'zgargan — bahoni qayta yakunlash kerak"
HEADER_FILL = "EEF2FF"
HEADER_COLOR = "312E81"
TITLE_COLOR = "4F46E5"


def scale_note(fail_grade: int) -> str:
    """Shkala izohi — PDF dagi matn bilan aynan bir xil."""
    return (
        "Baholash shkalasi: 90–100 ball — 5 (a'lo); 70–89 ball — 4 (yaxshi); "
        f"60–69 ball — 3 (qoniqarli); 59 ball va undan past — {fail_grade} (qoniqarsiz)."
    )


def score_value(value: int | None, maximum: int | None, uniform_max: int | None) -> Any:
    """PDF dagi `score` makrosi: bir xil maksimumda — son, aralashda — «ball/maks»."""
    if value is None:
        return DASH
    if uniform_max or not maximum:
        return int(value)
    return f"{value}/{maximum}"


def _period(row: dict[str, Any]) -> str:
    start, end = row.get("start_date"), row.get("end_date")
    if not start or not end:
        return DASH
    return f"{start:%d.%m.%Y} – {end:%d.%m.%Y}"


def _row_values(row: dict[str, Any], index: int, col_max: dict[str, Any]) -> list[Any]:
    values: list[Any] = [
        index,
        row.get("student_name") or DASH,
        row.get("direction_name") or row.get("direction_code") or DASH,
        row.get("group_name") or DASH,
        row.get("course") or DASH,
        row.get("practice_type_name") or DASH,
        row.get("object_name") or DASH,
        _period(row),
    ]
    for _ci, (col, score_key, max_key) in SCORE_COLUMNS.items():
        values.append(score_value(row.get(score_key), row.get(max_key), col_max.get(col)))
    if row.get("total") is not None and row.get("total_mismatch"):
        values[-1] = f"{values[-1]}*"
    grade = row.get("grade5")
    values.append(grade if grade is not None else DASH)
    return values


def _header_title(ci: int, title: str, col_max: dict[str, Any]) -> str:
    spec = SCORE_COLUMNS.get(ci)
    maximum = col_max.get(spec[0]) if spec else None
    return f"{title}\n(maks. {maximum})" if maximum else title


def build_qaydnoma_xlsx(context: dict[str, Any]) -> bytes:
    """`records.admin_qaydnoma_context` natijasidan Excel fayli (bytes)."""
    rows: list[dict[str, Any]] = context["rows"]
    col_max: dict[str, Any] = context.get("col_max") or {}
    n_cols = len(COLUMNS)
    last_col = get_column_letter(n_cols)

    wb = Workbook()
    ws = wb.active
    ws.title = "Qaydnoma"

    thin = Side(style="thin", color="9A9AB0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def font(size: float = 10, *, bold: bool = False, color: str | None = None) -> Font:
        return Font(name=FONT_NAME, size=size, bold=bold, color=color)

    def merged(row: int, text: str, fnt: Font, *, start: int = 1, end: int = n_cols) -> None:
        ws.merge_cells(start_row=row, start_column=start, end_row=row, end_column=end)
        c = put_text_cell(ws, row, start, text)
        c.font = fnt
        horizontal = "center" if (start, end) == (1, n_cols) else "left"
        c.alignment = Alignment(horizontal=horizontal, vertical="center", wrap_text=True)

    # Sarlavha (PDF dagidek markazda)
    r = 1
    merged(r, UNIVERSITY_NAME, font(11, bold=True))
    r += 1
    merged(r, TITLE, font(16, bold=True, color=TITLE_COLOR))
    ws.row_dimensions[r].height = 24
    header_meta = context.get("header_meta") or []
    if header_meta:
        r += 1
        merged(r, " · ".join(f"{label}: {value}" for label, value, _bold in header_meta), font(11))
    r += 1
    merged(
        r,
        f"Jami: {len(rows)} ta talaba · Shakllantirilgan: {context.get('generated_at') or ''}",
        font(11),
    )

    # Jadval sarlavhasi
    header_row = r + 2
    header_fill = PatternFill("solid", start_color=HEADER_FILL, end_color=HEADER_FILL)
    widths = []
    for ci, (title, _cap) in enumerate(COLUMNS, start=1):
        text = _header_title(ci, title, col_max)
        c = ws.cell(row=header_row, column=ci, value=text)
        c.font = font(10, bold=True, color=HEADER_COLOR)
        c.fill = header_fill
        c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        widths.append(max(len(line) for line in text.split("\n")))
    ws.row_dimensions[header_row].height = 30

    # Ma'lumot
    first_data = header_row + 1
    for i, row in enumerate(rows, start=1):
        excel_row = first_data + i - 1
        for ci, value in enumerate(_row_values(row, i, col_max), start=1):
            c = put_text_cell(ws, excel_row, ci, value)
            c.border = border
            is_grade = ci == GRADE_COLUMN
            c.font = font(12, bold=True) if is_grade else font(10)
            centered = ci == 1 or ci == 5 or ci in SCORE_COLUMNS or is_grade
            c.alignment = Alignment(
                horizontal="center" if centered else "left",
                vertical="center",
                wrap_text=ci not in NOWRAP_COLUMNS and not centered,
            )
            widths[ci - 1] = max(widths[ci - 1], len(str(value)))
    if not rows:
        merged(first_data, "Ma'lumot yo'q", font(10, color="888888"))
    last_table_row = first_data + max(len(rows), 1) - 1

    # Izohlar
    r = last_table_row + 2
    notes = [scale_note(int(context.get("fail_grade") or 0)), DASH_NOTE]
    if any(row.get("total") is not None and row.get("total_mismatch") for row in rows):
        notes.append(MISMATCH_NOTE)
    for note in notes:
        merged(r, note, font(9.5, color="333333"))
        r += 1

    # Imzolar (avvalgi imzo qo'yadiganlar): chapda bo'lim boshlig'i, o'ngda amaliyot rahbari
    r += 1
    left, right = (2, 6), (8, n_cols)
    merged(
        r, "Talabalar amaliyoti bo'limi boshlig'i:", font(11, bold=True), start=left[0], end=left[1]
    )
    merged(r, "Amaliyot rahbari:", font(11, bold=True), start=right[0], end=right[1])
    r += 2
    head = context.get("head_of_practice_name") or ""
    supervisor = context.get("supervisor_name")
    merged(r, f"________________ (imzo)   {head}", font(11), start=left[0], end=left[1])
    merged(
        r,
        f"________________ (imzo)   {supervisor or '______________________ (F.I.Sh.)'}",
        font(11),
        start=right[0],
        end=right[1],
    )
    last_row = r

    # Ustun kengligi — kontentga qarab, ustun chegarasi bilan
    for ci, (_title, cap) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = min(cap, max(6, widths[ci - 1] + 2))

    # Chop etish: A4 albom, kenglik bo'yicha bir sahifa, sarlavha qatori har sahifada
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.4, bottom=0.5, header=0.2, footer=0.2)
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.print_area = f"A1:{last_col}{last_row}"
    ws.oddFooter.center.text = "Sahifa &P / &N"
    ws.freeze_panes = f"A{first_data}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
