"""PDF generation — WeasyPrint + Jinja2 + QR kod."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from loguru import logger
from weasyprint import HTML

from app.core.config import settings
from app.models.contract import Contract
from app.models.enums import ContractTemplate
from app.models.organization import Organization
from app.services import qr as qr_svc

TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
STORAGE_DIR = Path(__file__).parent.parent.parent / "storage" / "contracts"

# Jinja environment
_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)

# Template mapping
_TEMPLATE_FILES: dict[ContractTemplate, str] = {
    ContractTemplate.FOUR_PLUS_TWO: "contracts/4_plus_2.html",
    ContractTemplate.PEDAGOGICAL: "contracts/pedagogical.html",
    ContractTemplate.QUALIFYING: "contracts/qualifying.html",
    ContractTemplate.INTERNSHIP_PRODUCTION: "contracts/qualifying.html",  # keyinroq alohida
    ContractTemplate.PARTNERSHIP: "contracts/qualifying.html",  # keyinroq alohida
}


def _generate_qr_data_uri(url: str) -> str:
    """QR kod PNG'ining base64 matni (shablonda `data:image/png;base64,...`)."""
    return qr_svc.qr_base64(url)


def build_verify_url(qr_token: str) -> str:
    """Public verification URL."""
    base = settings.WEB_URL.rstrip("/")
    return f"{base}/verify/{qr_token}"


def render_contract_pdf(contract: Contract, organization: Organization) -> bytes:
    """Shartnomani PDF sifatida generatsiya qiladi. Bytes qaytaradi."""
    template_file = _TEMPLATE_FILES.get(contract.template_ref)
    if not template_file:
        raise ValueError(f"Template topilmadi: {contract.template_ref}")

    template = _env.get_template(template_file)

    verify_url = build_verify_url(contract.qr_token)
    qr_data_uri = _generate_qr_data_uri(verify_url)

    html_content = template.render(
        contract=contract,
        org=organization,
        verify_url=verify_url,
        qr_data_uri=qr_data_uri,
    )

    # R5: alohida sahifada talabalar ro'yxati ilovasi
    students = contract.students or []
    if students:
        appendix = render_appendix_html(
            contract.number,
            contract.start_date.strftime("%d.%m.%Y") if contract.start_date else "",
            students,
        )
        html_content = _inject_appendix(html_content, appendix)

    pdf_bytes: bytes | None = HTML(string=html_content).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")

    logger.info(f"PDF generated: {contract.number} ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


def render_supervisor_report_pdf(context: dict[str, object]) -> bytes:
    """Supervizorning talabalari bo'yicha yakuniy hisobot PDF'i."""
    template = _env.get_template("reports/supervisor_summary.html")
    html_content = template.render(**context)
    pdf_bytes: bytes | None = HTML(string=html_content).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")
    logger.info(f"Supervisor report PDF generated ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


def render_records_pdf(context: dict[str, object]) -> bytes:
    """Qaydnomalar (baholash qaydnomasi) PDF'i."""
    template = _env.get_template("reports/records_sheet.html")
    html_content = template.render(**context)
    pdf_bytes: bytes | None = HTML(string=html_content).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")
    logger.info(f"Records PDF generated ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


def render_supervisor_qaydnoma_pdf(context: dict[str, object]) -> bytes:
    """Amaliyot rahbarining baholash qaydnomasi (TZ 2026-12-17) — admin shablonidan alohida.

    Tashqi resurslar taqiqlangan (QR — data: URI); shrift tizimdan (Times New Roman /
    Liberation Serif).
    """
    template = _env.get_template("reports/supervisor_qaydnoma.html")
    html_content = template.render(**context)
    pdf_bytes: bytes | None = HTML(string=html_content, url_fetcher=_safe_url_fetcher).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")
    logger.info(f"Supervisor qaydnoma PDF generated ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


def render_dashboard_stats_pdf(stats: dict[str, object], admin_name: str) -> bytes:
    """Dashboard statistika hisobotini PDF sifatida generatsiya qiladi."""
    from datetime import datetime

    template = _env.get_template("reports/dashboard_stats.html")

    pts: list[dict[str, object]] = stats.get("practice_types", [])  # type: ignore
    total_draft = sum(int(pt.get("draft", 0)) for pt in pts)
    total_active = sum(int(pt.get("active", 0)) for pt in pts)
    total_completed = sum(int(pt.get("completed", 0)) for pt in pts)
    total_assignments = sum(int(pt.get("total", 0)) for pt in pts)

    generated_at = datetime.now().strftime("%d.%m.%Y %H:%M")

    html_content = template.render(
        stats=stats,
        admin_name=admin_name,
        generated_at=generated_at,
        total_draft=total_draft,
        total_active=total_active,
        total_completed=total_completed,
        total_assignments=total_assignments,
    )
    pdf_bytes: bytes | None = HTML(string=html_content).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")
    logger.info(f"Dashboard stats PDF generated ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


def save_contract_pdf(contract: Contract, pdf_bytes: bytes) -> str:
    """PDF'ni storage'ga saqlaydi, file path qaytaradi."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{contract.number.replace('/', '_')}.pdf"
    path = STORAGE_DIR / filename
    path.write_bytes(pdf_bytes)
    return str(path.relative_to(STORAGE_DIR.parent.parent))


def save_contract_scan(contract: Contract, content: bytes, original_filename: str) -> str:
    """Imzolangan skanni saqlaydi."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(original_filename).suffix.lower() or ".pdf"
    if ext not in {".pdf", ".jpg", ".jpeg", ".png"}:
        raise ValueError(f"Ruxsat etilmagan fayl turi: {ext}")
    filename = f"{contract.number.replace('/', '_')}_scan{ext}"
    path = STORAGE_DIR / filename
    path.write_bytes(content)
    return str(path.relative_to(STORAGE_DIR.parent.parent))


def read_pdf(relative_path: str) -> bytes:
    """Saqlangan PDF'ni o'qiydi."""
    abs_path = STORAGE_DIR.parent.parent / relative_path
    if not abs_path.exists():
        raise FileNotFoundError(f"PDF not found: {relative_path}")
    return abs_path.read_bytes()


def _safe_url_fetcher(url: str, timeout: int = 10, ssl_context: object = None) -> dict:
    """WeasyPrint uchun cheklangan URL fetcher — faqat data: URI.

    Shablon HTML'iga (yoki unga almashtirilgan qiymatlarga) file:// yoki
    http://ichki-xost kabi manzillar kirsa, WeasyPrint ularni O'QIB PDF'ga
    joylab yuborardi (SSRF/mahalliy fayl o'qish). QR kod data: URI bilan
    kiritiladi — boshqa hech narsa kerak emas.
    """
    if url.startswith("data:"):
        from weasyprint import default_url_fetcher

        return default_url_fetcher(url)
    raise ValueError(f"Tashqi URL'lar taqiqlangan: {url[:80]}")


def render_student_contract_pdf(
    html_template: str,
    data: dict[str, str],
    qr_token: str,
    appendix_students: list[dict[str, object]] | None = None,
    contract_number: str = "",
    contract_date: str = "",
) -> bytes:
    """Yangi WYSIWYG tahrirlangan shablondan talaba shartnomasini PDF ga aylantirish."""
    import html as html_mod

    verify_url = build_verify_url(qr_token)
    qr_data_uri = _generate_qr_data_uri(verify_url)

    # Editor bilan BIR XIL uslublar (apps/web/src/styles/contract-editor.css bilan
    # sinxron tutilsin) — aks holda admin editor'da ko'rgani bilan chop etilgan
    # PDF boshqacha chiqadi (shrift, jadval chegaralari, sarlavhalar).
    style = """
    <style>
        @page { size: A4; margin: 25mm 20mm; }
        body {
            font-family: "Times New Roman", Georgia, serif;
            font-size: 14px; line-height: 1.15; color: #1a1a1a;
        }
        h1 { font-size: 20px; font-weight: 700; text-align: center;
             margin: 16px 0 12px; text-transform: uppercase; }
        h2 { font-size: 16px; font-weight: 700; margin: 14px 0 8px; }
        h3 { font-size: 15px; font-weight: 600; margin: 10px 0 6px; }
        h4 { font-size: 14px; font-weight: 600; margin: 8px 0 4px; }
        p { margin-top: 0; margin-bottom: 2px; }
        ul, ol { padding-left: 24px; margin-bottom: 8px; }
        li { margin-bottom: 4px; }
        table { border-collapse: collapse; width: 100%; margin: 16px 0; }
        th, td { border: 1px solid #333; padding: 6px 10px;
                 font-size: 13px; vertical-align: top; }
        th { background: #f0f0f0; font-weight: 600; }
        .qr-code { width: 100px; height: 100px; }
    </style>
    """

    # QR kod tasvir tagi
    qr_img_tag = f'<img src="data:image/png;base64,{qr_data_uri}" class="qr-code" alt="QR Code" />'

    html_content = html_template

    # {qr_code} o'zgaruvchisini almashtirish
    if "{qr_code}" in html_content:
        html_content = html_content.replace("{qr_code}", qr_img_tag)
    else:
        # Agar yo'q bo'lsa, oxiriga qo'shib qo'yamiz
        html_content += f'<div style="text-align: right; margin-top: 30px;">{qr_img_tag}</div>'

    # Boshqa barcha o'zgaruvchilarni almashtirish — qiymatlar ESCAPE qilinadi:
    # talaba kiritgan matn hujjatga HTML sifatida emas, matn sifatida kiradi
    for key, value in data.items():
        placeholder = f"{{{key}}}"
        if placeholder in html_content:
            html_content = html_content.replace(placeholder, html_mod.escape(str(value)))

    # Asosiy HTML tuzilishi
    # R5: ilova sahifasi (talaba ro'yxati)
    if appendix_students:
        html_content += render_appendix_html(
            contract_number or data.get("contract_number", ""),
            contract_date or data.get("contract_date", ""),
            appendix_students,
        )

    full_html = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>{style}</head>"
        f"<body>{html_content}</body></html>"
    )

    pdf_bytes: bytes | None = HTML(
        string=full_html, url_fetcher=_safe_url_fetcher
    ).write_pdf()
    if pdf_bytes is None:
        raise RuntimeError("WeasyPrint PDF generation returned None")

    logger.info(f"Dynamic Student Contract PDF generated ({len(pdf_bytes)} bytes)")
    return bytes(pdf_bytes)


# ─── Shartnoma ilovasi (R5) ──────────────────────────────
# Namuna: "ilova shartnoma uchun.docx" — 20__-yil "__" ____dagi __-sonli
# amaliyot shartnomasiga ILOVA, talabalar ro'yxati jadvali.

_APPENDIX_COLS = (
    "T/r",
    "Talabaning F.I.Sh.",
    "Fakulteti",
    "Kursi",
    "Ta'lim yo'nalishi",
    "Amaliyot rahbari",
    "Amaliyot muddati",
)


def _format_date_str(d: object) -> str:
    if not d:
        return ""
    if hasattr(d, "strftime"):
        return d.strftime("%d.%m.%Y")
    d_str = str(d)[:10].strip()
    if len(d_str) == 10 and d_str[4] == "-" and d_str[7] == "-":
        return f"{d_str[8:10]}.{d_str[5:7]}.{d_str[0:4]}"
    return d_str


def render_appendix_html(
    contract_number: str, contract_date: str, students: list[dict[str, object]]
) -> str:
    """Shartnoma ilovasi — alohida sahifada talabalar ro'yxati (R5).

    students: [{full_name, faculty_name, course, direction_name,
                supervisor_name, start_date, end_date}] — yo'q maydonlar "—".
    """
    import html as html_mod

    def esc(v: object) -> str:
        s = str(v).strip() if v is not None else ""
        return html_mod.escape(s) if s else "—"

    rows = []
    for i, st in enumerate(students, 1):
        start = _format_date_str(st.get("start_date"))
        end = _format_date_str(st.get("end_date"))
        muddat = f"{start} — {end}" if start and end else (start or end or "—")
        rows.append(
            f"<tr><td>{i}</td>"
            f"<td class='left'>{esc(st.get('full_name'))}</td>"
            f"<td>{esc(st.get('faculty_name'))}</td>"
            f"<td>{esc(st.get('course'))}</td>"
            f"<td class='left'>{esc(st.get('direction_name'))}</td>"
            f"<td class='left'>{esc(st.get('supervisor_name'))}</td>"
            f"<td>{muddat}</td></tr>"
        )

    return f"""
<div style="page-break-before: always;">
  <style>
    .ilova-header {{ text-align: right; font-size: 12px; line-height: 1.5; }}
    .ilova-title {{ text-align: center; font-weight: bold; margin: 18px 0 4px; }}
    .ilova-sub {{ text-align: center; font-weight: bold; margin-bottom: 14px; }}
    table.ilova {{ width: 100%; border-collapse: collapse; font-size: 11px; }}
    table.ilova th, table.ilova td {{
      border: 1px solid #333; padding: 5px 7px; text-align: center;
      vertical-align: middle;
    }}
    table.ilova td.left {{ text-align: left; }}
    table.ilova th {{ background: #f0f0f0; }}
  </style>
  <div class="ilova-header">
    {html_mod.escape(contract_date)}dagi<br/>
    {html_mod.escape(contract_number)}-sonli amaliyot shartnomasiga<br/>
    <b>ILOVA</b>
  </div>
  <div class="ilova-title">AMALIYOT O'TASHGA YUBORILAYOTGAN TALABALAR</div>
  <div class="ilova-sub">RO'YXATI</div>
  <table class="ilova">
    <thead><tr>{"".join(f"<th>{c}</th>" for c in _APPENDIX_COLS)}</tr></thead>
    <tbody>{"".join(rows)}</tbody>
  </table>
</div>
"""


def _inject_appendix(html_doc: str, appendix_html: str) -> str:
    """Ilovani hujjat oxiriga (</body> dan oldin) joylaydi."""
    if "</body>" in html_doc:
        return html_doc.replace("</body>", appendix_html + "</body>", 1)
    return html_doc + appendix_html
