import csv
import io
from datetime import date, datetime, timedelta, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sensor import SensorReading
from app.schemas.report import MonitoringReportOut, ParameterSummaryOut, ReportRowOut
from app.schemas.sensor import format_utc_iso
from app.services.plant_setting_service import JAKARTA_TZ, format_wib_datetime

MAX_REPORT_DAYS = 90
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def parse_date_range(start_date: str, end_date: str) -> tuple[date, date, datetime, datetime]:
    """Parse YYYY-MM-DD WIB dates and return inclusive UTC start & exclusive UTC end."""
    try:
        start = date.fromisoformat((start_date or "").strip())
        end = date.fromisoformat((end_date or "").strip())
    except ValueError as exc:
        raise ValueError("Format tanggal harus YYYY-MM-DD.") from exc

    if start > end:
        raise ValueError("Tanggal mulai tidak boleh lebih besar dari tanggal selesai.")

    span_days = (end - start).days + 1
    if span_days > MAX_REPORT_DAYS:
        raise ValueError(f"Rentang periode laporan maksimal {MAX_REPORT_DAYS} hari.")

    wib_start = datetime(start.year, start.month, start.day, 0, 0, 0, tzinfo=JAKARTA_TZ)
    wib_end_exclusive = datetime(end.year, end.month, end.day, 0, 0, 0, tzinfo=JAKARTA_TZ) + timedelta(
        days=1
    )
    utc_start = wib_start.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end_exclusive = wib_end_exclusive.astimezone(timezone.utc).replace(tzinfo=None)
    return start, end, utc_start, utc_end_exclusive


def _summarize(values: list[float | None]) -> ParameterSummaryOut:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return ParameterSummaryOut(min=None, max=None, avg=None, valid_count=0)
    return ParameterSummaryOut(
        min=round(min(valid), 2),
        max=round(max(valid), 2),
        avg=round(sum(valid) / len(valid), 2),
        valid_count=len(valid),
    )


def get_monitoring_report(
    db: Session,
    start_date: str,
    end_date: str,
    device_id: str | None = None,
    now: datetime | None = None,
) -> MonitoringReportOut:
    """Query physical sensor_readings for DEFAULT_DEVICE_ID within WIB date bounds."""
    start, end, utc_start, utc_end_exclusive = parse_date_range(start_date, end_date)
    target_device = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID

    rows = (
        db.query(SensorReading)
        .filter(
            SensorReading.device_id == target_device,
            SensorReading.recorded_at >= utc_start,
            SensorReading.recorded_at < utc_end_exclusive,
        )
        .order_by(SensorReading.recorded_at.asc(), SensorReading.id.asc())
        .all()
    )

    generated_dt = now or datetime.now(timezone.utc)
    report_rows: list[ReportRowOut] = []
    for idx, row in enumerate(rows, start=1):
        report_rows.append(
            ReportRowOut(
                no=idx,
                recorded_at_utc=format_utc_iso(row.recorded_at),
                recorded_at_wib=format_wib_datetime(row.recorded_at),
                suhu_udara=round(float(row.suhu_udara), 2),
                kelembapan_udara=round(float(row.kelembapan_udara), 2),
                kelembapan_tanah=(
                    round(float(row.kelembapan_tanah), 2)
                    if row.kelembapan_tanah is not None
                    else None
                ),
            )
        )

    return MonitoringReportOut(
        app_name=settings.APP_NAME,
        title="Laporan Monitoring Sensor",
        device_id=target_device,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        generated_at_wib=format_wib_datetime(generated_dt),
        total_readings=len(report_rows),
        suhu_udara=_summarize([r.suhu_udara for r in rows]),
        kelembapan_udara=_summarize([r.kelembapan_udara for r in rows]),
        kelembapan_tanah=_summarize([r.kelembapan_tanah for r in rows]),
        rows=report_rows,
    )


def sanitize_csv_cell(value: Any) -> str:
    """Format cell value safely and neutralize potential CSV formula injection."""
    if value is None:
        return "--"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:.2f}" if isinstance(value, float) else str(value)
    text = str(value)
    if text and text[0] in _CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _fmt_num(val: float | None) -> str:
    return f"{val:.2f}" if val is not None else "--"


def generate_monitoring_csv(report: MonitoringReportOut) -> bytes:
    """Serialize monitoring report to UTF-8 BOM CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow([sanitize_csv_cell("Aplikasi"), sanitize_csv_cell(report.app_name)])
    writer.writerow([sanitize_csv_cell("Judul"), sanitize_csv_cell(report.title)])
    writer.writerow([sanitize_csv_cell("ID Perangkat"), sanitize_csv_cell(report.device_id)])
    writer.writerow(
        [
            sanitize_csv_cell("Periode (WIB)"),
            sanitize_csv_cell(f"{report.start_date} s/d {report.end_date}"),
        ]
    )
    writer.writerow(
        [sanitize_csv_cell("Waktu Pembuatan"), sanitize_csv_cell(report.generated_at_wib)]
    )
    writer.writerow([sanitize_csv_cell("Jumlah Pembacaan"), report.total_readings])
    writer.writerow([])

    writer.writerow(["Ringkasan Monitoring", "Minimum", "Maksimum", "Rata-Rata", "Pembacaan Valid"])
    for label, summary in (
        ("Suhu Udara (°C)", report.suhu_udara),
        ("Kelembapan Udara (%)", report.kelembapan_udara),
        ("Kelembapan Tanah (%)", report.kelembapan_tanah),
    ):
        writer.writerow(
            [
                sanitize_csv_cell(label),
                _fmt_num(summary.min),
                _fmt_num(summary.max),
                _fmt_num(summary.avg),
                summary.valid_count,
            ]
        )
    writer.writerow([])

    writer.writerow(
        [
            "Nomor",
            "Waktu Pembacaan (WIB)",
            "Suhu Udara (°C)",
            "Kelembapan Udara (%)",
            "Kelembapan Tanah (%)",
        ]
    )
    if not report.rows:
        writer.writerow(["Tidak ada data pembacaan sensor fisik pada periode yang dipilih."])
    else:
        for row in report.rows:
            writer.writerow(
                [
                    row.no,
                    sanitize_csv_cell(row.recorded_at_wib),
                    _fmt_num(row.suhu_udara),
                    _fmt_num(row.kelembapan_udara),
                    _fmt_num(row.kelembapan_tanah),
                ]
            )

    return buf.getvalue().encode("utf-8-sig")


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding page numbering footer and subtle RiTx AgriTech header rule."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_chrome(num_pages)
            super().showPage()
        super().save()

    def _draw_page_chrome(self, page_count: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawString(16 * mm, 12 * mm, "RiTx AgriTech — Laporan Monitoring IoT")
        self.drawRightString(
            A4[0] - 16 * mm,
            12 * mm,
            f"Halaman {self._pageNumber} dari {page_count}",
        )
        self.restoreState()


def generate_monitoring_pdf(report: MonitoringReportOut) -> bytes:
    """Render a print-ready monitoring PDF with summary, history table, and page numbers."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=20 * mm,
        title=f"{report.title} - {report.device_id}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RiTxTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#F1F5F9"),
    )
    subtitle_style = ParagraphStyle(
        "RiTxSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#B7C5D6"),
    )
    section_style = ParagraphStyle(
        "RiTxSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=15,
        textColor=colors.HexColor("#111827"),
        spaceBefore=6,
        spaceAfter=4,
    )
    normal_style = ParagraphStyle(
        "RiTxNormal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
    )

    story = []

    # Branded Header Banner
    header_table = Table(
        [
            [
                Paragraph(
                    f"<b>RiTx AgriTech</b> — {report.title}",
                    title_style,
                )
            ],
            [
                Paragraph(
                    f"ID Perangkat: <b>{report.device_id}</b> &nbsp;|&nbsp; "
                    f"Periode: <b>{report.start_date} s/d {report.end_date}</b><br/>"
                    f"Dibuat pada: {report.generated_at_wib} &nbsp;|&nbsp; "
                    f"Total Pembacaan: <b>{report.total_readings}</b>",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[178 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#131F2E")),
                ("LINEABOVE", (0, 0), (-1, 0), 3, colors.HexColor("#22C55E")),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 8 * mm))

    # Summary Statistics Table
    story.append(Paragraph("Ringkasan Statistik Monitoring", section_style))
    summary_data = [
        ["Parameter", "Minimum", "Maksimum", "Rata-Rata", "Pembacaan Valid"],
        [
            "Suhu Udara (°C)",
            _fmt_num(report.suhu_udara.min),
            _fmt_num(report.suhu_udara.max),
            _fmt_num(report.suhu_udara.avg),
            str(report.suhu_udara.valid_count),
        ],
        [
            "Kelembapan Udara (%)",
            _fmt_num(report.kelembapan_udara.min),
            _fmt_num(report.kelembapan_udara.max),
            _fmt_num(report.kelembapan_udara.avg),
            str(report.kelembapan_udara.valid_count),
        ],
        [
            "Kelembapan Tanah (%)",
            _fmt_num(report.kelembapan_tanah.min),
            _fmt_num(report.kelembapan_tanah.max),
            _fmt_num(report.kelembapan_tanah.avg),
            str(report.kelembapan_tanah.valid_count),
        ],
    ]
    summary_table = Table(
        summary_data,
        colWidths=[58 * mm, 28 * mm, 28 * mm, 30 * mm, 34 * mm],
        repeatRows=1,
    )
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1C2A3C")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(summary_table)
    story.append(Spacer(1, 7 * mm))

    # History Table
    story.append(Paragraph("Histori Pembacaan Sensor Fisik", section_style))
    if not report.rows:
        story.append(
            Paragraph(
                "Tidak ada data pembacaan sensor fisik pada periode yang dipilih.",
                normal_style,
            )
        )
    else:
        history_data = [
            [
                "No",
                "Waktu Pembacaan (WIB)",
                "Suhu Udara (°C)",
                "Kelembapan Udara (%)",
                "Kelembapan Tanah (%)",
            ]
        ]
        for row in report.rows:
            history_data.append(
                [
                    str(row.no),
                    row.recorded_at_wib,
                    _fmt_num(row.suhu_udara),
                    _fmt_num(row.kelembapan_udara),
                    _fmt_num(row.kelembapan_tanah),
                ]
            )

        history_table = Table(
            history_data,
            colWidths=[16 * mm, 56 * mm, 34 * mm, 36 * mm, 36 * mm],
            repeatRows=1,
            splitByRow=1,
        )
        history_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1C2A3C")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (0, 0), (0, -1), "CENTER"),
                    ("ALIGN", (1, 0), (1, -1), "LEFT"),
                    ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(history_table)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
