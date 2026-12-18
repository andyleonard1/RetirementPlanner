"""Sprint 307: validate report-pack page geometry before publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject
from reportlab.pdfgen import canvas

from reports.professional_report_pack import (
    ProfessionalReportPackPDFReport,
    REPORT_ORDER,
    _validate_composed_report_pack,
)


def _pdf(path: Path, text: str, pages: int = 1) -> None:
    document = canvas.Canvas(str(path))
    for index in range(pages):
        document.drawString(72, 720, f"{text} {index}")
        document.showPage()
    document.save()


class Sprint307ReportPackPageStructureIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_completed_pack_has_valid_media_crop_boxes_and_rotation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            reader = PdfReader(output, strict=True)
            for page in reader.pages:
                self.assertGreater(float(page.mediabox.right), float(page.mediabox.left))
                self.assertGreater(float(page.mediabox.top), float(page.mediabox.bottom))
                self.assertGreater(float(page.cropbox.right), float(page.cropbox.left))
                self.assertGreater(float(page.cropbox.top), float(page.cropbox.bottom))
                self.assertIn(page.rotation, (0, 90, 180, 270))

    def test_invalid_page_dimensions_reject_pack_and_preserve_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")
            original = PdfWriter.write

            def write_invalid_geometry(writer, handle):
                page = writer.pages[0]
                page.mediabox.right = page.mediabox.left
                return original(writer, handle)

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.write",
                new=write_invalid_geometry,
            ):
                with self.assertRaisesRegex(ValueError, "invalid MediaBox dimensions"):
                    ProfessionalReportPackPDFReport().create(
                        self._suite(root), output, overwrite=True
                    )

            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())

    def test_unsupported_page_rotation_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input.pdf"
            _pdf(source, "rotation")
            reader = PdfReader(source)
            writer = PdfWriter()
            writer.append(reader)
            writer.pages[0][NameObject("/Rotate")] = NumberObject(45)
            malformed = root / "malformed.pdf"
            with malformed.open("wb") as handle:
                writer.write(handle)

            with self.assertRaisesRegex(ValueError, "unsupported rotation"):
                _validate_composed_report_pack(
                    malformed,
                    1,
                    {},
                    {},
                )


if __name__ == "__main__":
    unittest.main()
