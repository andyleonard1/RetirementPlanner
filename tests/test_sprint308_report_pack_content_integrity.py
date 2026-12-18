"""Sprint 308: validate report-pack page content streams before publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from reportlab.pdfgen import canvas

from reports.professional_report_pack import ProfessionalReportPackPDFReport, REPORT_ORDER


def _pdf(path: Path, text: str) -> None:
    document = canvas.Canvas(str(path))
    document.drawString(72, 720, text)
    document.save()


class Sprint308ReportPackContentIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_completed_pack_has_decodable_non_empty_content_on_every_page(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            reader = PdfReader(output, strict=True)
            self.assertGreater(len(reader.pages), 0)
            for page_number, page in enumerate(reader.pages):
                contents = page.get_contents()
                self.assertIsNotNone(contents, f"page {page_number}")
                self.assertTrue(contents.get_data().strip(), f"page {page_number}")
                self.assertTrue(contents.operations, f"page {page_number}")

    def test_empty_composed_page_content_rejects_pack_and_preserves_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")
            original = PdfWriter.write

            def write_empty_content(writer, handle):
                stream = DecodedStreamObject()
                stream.set_data(b"")
                writer.pages[0][NameObject("/Contents")] = stream
                return original(writer, handle)

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.write",
                new=write_empty_content,
            ):
                with self.assertRaisesRegex(ValueError, "empty content stream|no content operations"):
                    ProfessionalReportPackPDFReport().create(
                        self._suite(root), output, overwrite=True
                    )

            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())

    def test_missing_composed_page_content_rejects_pack_and_removes_temporary_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            original = PdfWriter.write

            def write_without_content(writer, handle):
                del writer.pages[0][NameObject("/Contents")]
                return original(writer, handle)

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.write",
                new=write_without_content,
            ):
                with self.assertRaisesRegex(ValueError, "no content stream"):
                    ProfessionalReportPackPDFReport().create(self._suite(root), output)

            self.assertFalse(output.exists())
            self.assertFalse((root / ".pack.pdf.tmp").exists())


if __name__ == "__main__":
    unittest.main()
