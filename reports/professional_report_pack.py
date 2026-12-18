"""Compose the five professional retirement PDFs into one navigable report pack."""
from __future__ import annotations

from datetime import date
from math import isfinite
from io import BytesIO
from pathlib import Path
from threading import Event
from typing import Mapping

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle, Paragraph

from planner.version import VERSION
from planner.reporting.export_control import raise_if_cancelled


REPORT_TITLES = {
    "scenario_projection": "Scenario Projection",
    "strategy_comparison": "Strategy Comparison",
    "recommendation": "Recommendation",
    "health_check": "Health Check",
    "retirement_goals": "Retirement Goals",
}
REPORT_ORDER = tuple(REPORT_TITLES)


class ProfessionalReportPackPDFReport:
    """Create one navigable PDF from an already-generated report suite."""

    def create(
        self,
        report_paths: Mapping[str, str | Path],
        filename: str | Path = "RetirementPlanner_Report_Pack.pdf",
        *,
        overwrite: bool = False,
        cancellation_event: Event | None = None,
    ) -> Path:
        _validate_report_paths(report_paths)
        raise_if_cancelled(cancellation_event, "Report pack export cancelled before publication.")
        target = Path(filename)
        target.parent.mkdir(parents=True, exist_ok=True)

        if target.exists() and not overwrite:
            raise FileExistsError(f"report pack destination already exists: {target}")

        resolved_sources = {key: Path(report_paths[key]).resolve() for key in REPORT_ORDER}
        if target.resolve() in resolved_sources.values():
            raise ValueError("report pack output must not replace a source report")

        readers = {key: PdfReader(str(path)) for key, path in resolved_sources.items()}
        raise_if_cancelled(cancellation_event, "Report pack export cancelled before publication.")
        cover = _build_cover_pdf(readers)

        writer = PdfWriter()
        cover_reader = PdfReader(cover)
        writer.append(cover_reader)
        section_pages: dict[str, int] = {}
        for key in REPORT_ORDER:
            raise_if_cancelled(cancellation_event, "Report pack export cancelled before publication.")
            section_pages[key] = len(writer.pages)
            writer.append(readers[key])

        writer.add_metadata(
            {
                "/Title": "Retirement Planner — Professional Report Pack",
                "/Author": "Retirement Planner",
                "/Subject": "Consolidated professional retirement reports",
                "/Creator": f"Retirement Planner {VERSION}",
            }
        )
        for key in REPORT_ORDER:
            writer.add_outline_item(REPORT_TITLES[key], section_pages[key])

        expected_page_count = len(writer.pages)
        temporary = target.with_name(f".{target.name}.tmp")
        if temporary.exists():
            temporary.unlink()
        try:
            raise_if_cancelled(cancellation_event, "Report pack export cancelled before publication.")
            with temporary.open("wb") as handle:
                writer.write(handle)
            _validate_composed_report_pack(
                temporary,
                expected_page_count,
                section_pages,
                {
                    "/Title": "Retirement Planner — Professional Report Pack",
                    "/Author": "Retirement Planner",
                    "/Subject": "Consolidated professional retirement reports",
                    "/Creator": f"Retirement Planner {VERSION}",
                },
            )
            raise_if_cancelled(cancellation_event, "Report pack export cancelled before publication.")
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return target



def _validate_report_paths(report_paths: Mapping[str, str | Path]) -> None:
    if not isinstance(report_paths, Mapping):
        raise TypeError("report_paths must be a mapping")
    if tuple(report_paths) != REPORT_ORDER:
        raise ValueError(
            "report_paths must contain exactly the five professional reports "
            f"in canonical order: {REPORT_ORDER}"
        )
    for key in REPORT_ORDER:
        path = Path(report_paths[key])
        if not path.exists():
            raise FileNotFoundError(f"report source does not exist: {path}")
        if path.suffix.lower() != ".pdf":
            raise ValueError(f"report source must be a PDF: {path}")
        if not path.is_file():
            raise ValueError(f"report source must be a regular file: {path}")
        if path.stat().st_size == 0:
            raise ValueError(f"report source PDF is empty: {path}")
        try:
            reader = PdfReader(str(path), strict=True)
            pages = reader.pages
            if not pages:
                raise ValueError("PDF contains no pages")
            for page_number, page in enumerate(pages):
                _ = page.mediabox
                _validate_page_content(page, page_number)
                _validate_page_resources(page, page_number)
        except Exception as exc:
            raise ValueError(f"report source PDF is invalid or unreadable: {path} ({exc})") from exc


def _validate_composed_report_pack(
    path: Path,
    expected_page_count: int,
    expected_section_pages: Mapping[str, int],
    expected_metadata: Mapping[str, str],
) -> None:
    """Reject incomplete, unreadable or incorrectly navigable packs before publication."""
    try:
        reader = PdfReader(str(path), strict=True)
        pages = reader.pages
        if len(pages) != expected_page_count:
            raise ValueError(f"expected {expected_page_count} pages, found {len(pages)}")
        if not pages:
            raise ValueError("report pack contains no pages")
        for page_number, page in enumerate(pages):
            _validate_page_geometry(page, page_number)
            _validate_page_content(page, page_number)
            _validate_page_resources(page, page_number)
        metadata = reader.metadata
        if metadata is None:
            raise ValueError("report pack metadata is missing")
        for key, expected_value in expected_metadata.items():
            actual_value = metadata.get(key)
            if actual_value != expected_value:
                raise ValueError(
                    f"metadata field {key} is {actual_value!r}, expected {expected_value!r}"
                )
        outline = reader.outline
        if len(outline) != len(expected_section_pages):
            raise ValueError(
                f"expected {len(expected_section_pages)} top-level bookmarks, found {len(outline)}"
            )
        for item, (key, expected_page) in zip(outline, expected_section_pages.items()):
            if isinstance(item, list):
                raise ValueError("report section bookmarks must be top-level entries")
            if getattr(item, "title", None) != REPORT_TITLES[key]:
                raise ValueError(f"unexpected report section bookmark: {getattr(item, 'title', None)!r}")
            actual_page = reader.get_destination_page_number(item)
            if actual_page != expected_page:
                raise ValueError(
                    f"bookmark {REPORT_TITLES[key]!r} targets page {actual_page}, "
                    f"expected page {expected_page}"
                )
    except Exception as exc:
        raise ValueError(f"composed report pack is invalid or incomplete: {path} ({exc})") from exc



def _validate_page_content(page, page_number: int) -> None:
    """Require each page to contain a decodable, non-empty PDF content stream."""
    contents = page.get_contents()
    if contents is None:
        raise ValueError(f"page {page_number} has no content stream")
    data = contents.get_data()
    if not isinstance(data, bytes) or not data.strip():
        raise ValueError(f"page {page_number} has an empty content stream")
    operations = contents.operations
    if not operations:
        raise ValueError(f"page {page_number} has no content operations")



def _validate_page_resources(page, page_number: int) -> None:
    """Validate page resource dictionaries and resolve resources used by operators."""
    resources = page.get("/Resources")
    if resources is None:
        raise ValueError(f"page {page_number} has no resource dictionary")
    if hasattr(resources, "get_object"):
        resources = resources.get_object()
    if not hasattr(resources, "items"):
        raise ValueError(f"page {page_number} has an invalid resource dictionary")

    categories = {
        "/Font": "font",
        "/XObject": "XObject",
        "/ExtGState": "graphics state",
        "/ColorSpace": "color space",
        "/Pattern": "pattern",
        "/Shading": "shading",
        "/Properties": "property",
    }
    resolved = {}
    for category, label in categories.items():
        entries = resources.get(category)
        if entries is None:
            resolved[category] = {}
            continue
        if hasattr(entries, "get_object"):
            entries = entries.get_object()
        if not hasattr(entries, "items"):
            raise ValueError(f"page {page_number} has an invalid {label} resource dictionary")
        resolved[category] = entries
        for name, value in entries.items():
            try:
                obj = value.get_object() if hasattr(value, "get_object") else value
                if category in ("/Font", "/ExtGState", "/Properties") and not hasattr(obj, "items"):
                    raise ValueError("expected a dictionary")
                if category == "/ColorSpace" and not (hasattr(obj, "items") or isinstance(obj, (list, tuple)) or str(obj).startswith("/")):
                    raise ValueError("expected a name, array or dictionary")
                if category == "/XObject" and not hasattr(obj, "get_data"):
                    raise ValueError("expected a stream")
                if category in ("/Pattern", "/Shading") and not (hasattr(obj, "items") or hasattr(obj, "get_data")):
                    raise ValueError("expected a dictionary or stream")
                if category == "/Font" and obj.get("/Type") not in (None, "/Font"):
                    raise ValueError("unexpected font type")
                if category == "/XObject" and obj.get("/Subtype") not in ("/Image", "/Form"):
                    raise ValueError("unsupported XObject subtype")
            except Exception as exc:
                raise ValueError(f"page {page_number} has an invalid {label} resource {name}: {exc}") from exc

    contents = page.get_contents()
    if contents is None:
        return
    for operands, operator in contents.operations:
        required = {
            b"Tf": ("/Font", 0, "font"),
            b"Do": ("/XObject", 0, "XObject"),
            b"gs": ("/ExtGState", 0, "graphics state"),
            b"CS": ("/ColorSpace", 0, "color space"),
            b"cs": ("/ColorSpace", 0, "color space"),
            b"sh": ("/Shading", 0, "shading"),
        }.get(operator)
        if required is None:
            continue
        category, index, label = required
        if len(operands) <= index:
            raise ValueError(f"page {page_number} has a malformed {label} operator")
        name = operands[index]
        if name not in resolved[category]:
            raise ValueError(f"page {page_number} references missing {label} resource {name}")


def _validate_page_geometry(page, page_number: int) -> None:
    """Require usable page boxes and a supported quarter-turn rotation."""
    for box_name, box in (("MediaBox", page.mediabox), ("CropBox", page.cropbox)):
        coordinates = tuple(float(value) for value in box)
        if not all(isfinite(value) for value in coordinates):
            raise ValueError(f"page {page_number} has non-finite {box_name} coordinates")
        left, bottom, right, top = coordinates
        if right <= left or top <= bottom:
            raise ValueError(f"page {page_number} has invalid {box_name} dimensions")
    rotation = page.rotation
    if rotation not in (0, 90, 180, 270):
        raise ValueError(f"page {page_number} has unsupported rotation {rotation!r}")


def _build_cover_pdf(readers: Mapping[str, PdfReader]) -> BytesIO:
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=18 * mm,
        title="Retirement Planner — Professional Report Pack",
        author="Retirement Planner",
    )
    rows = [["Section", "Pages"]]
    for key in REPORT_ORDER:
        rows.append([REPORT_TITLES[key], str(len(readers[key].pages))])

    story = [
        Paragraph("RETIREMENT PLANNER", styles["Title"]),
        Paragraph("Professional Retirement Report Pack", styles["Heading1"]),
        Spacer(1, 8),
        Paragraph(f"Generated: {date.today()}", styles["Normal"]),
        Paragraph(f"Version: {VERSION}", styles["Normal"]),
        Spacer(1, 18),
        Paragraph("Included Reports", styles["Heading2"]),
        Table(
            rows,
            colWidths=[118 * mm, 32 * mm],
            repeatRows=1,
            style=TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.darkblue),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]
            ),
        ),
        Spacer(1, 18),
        Paragraph(
            "Use the document outline/bookmarks to jump directly to each report section. "
            "Each included report is reproduced from its already-generated PDF; this pack "
            "performs no retirement-financial recalculation and does not modify the source reports.",
            styles["Normal"],
        ),
    ]
    document.build(story)
    buffer.seek(0)
    return buffer
