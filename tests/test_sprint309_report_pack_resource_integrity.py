"""Sprint 309: validate PDF page resources before report-pack publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from reports.professional_report_pack import ProfessionalReportPackPDFReport, REPORT_ORDER


def _pdf(path: Path, text: str) -> None:
    document = canvas.Canvas(str(path))
    document.drawString(72, 720, text)
    document.save()


class Sprint309ReportPackResourceIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_completed_pack_has_resolvable_resources_on_every_page(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            reader = PdfReader(output, strict=True)
            self.assertGreater(len(reader.pages), 0)
            for page_number, page in enumerate(reader.pages):
                resources = page.get("/Resources")
                self.assertIsNotNone(resources, f"page {page_number}")
                resources = resources.get_object() if hasattr(resources, "get_object") else resources
                self.assertTrue(hasattr(resources, "items"), f"page {page_number}")
                for category in ("/Font", "/XObject", "/ExtGState", "/ColorSpace", "/Pattern", "/Shading", "/Properties"):
                    entries = resources.get(category)
                    if entries is not None:
                        entries = entries.get_object() if hasattr(entries, "get_object") else entries
                        self.assertTrue(hasattr(entries, "items"), f"page {page_number} {category}")

    def test_missing_referenced_font_rejects_pack_and_preserves_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")
            original = PdfWriter.write

            def write_without_font(writer, handle):
                resources = writer.pages[0]["/Resources"]
                resources = resources.get_object() if hasattr(resources, "get_object") else resources
                fonts = resources["/Font"]
                fonts = fonts.get_object() if hasattr(fonts, "get_object") else fonts
                font_name = next(iter(fonts))
                del fonts[font_name]
                return original(writer, handle)

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.write",
                new=write_without_font,
            ):
                with self.assertRaisesRegex(ValueError, "references missing font resource"):
                    ProfessionalReportPackPDFReport().create(
                        self._suite(root), output, overwrite=True
                    )

            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())

    def test_invalid_resource_category_rejects_source_pdf(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = self._suite(root)
            source = sources[REPORT_ORDER[0]]
            reader = PdfReader(source)
            writer = PdfWriter()
            writer.append(reader)
            writer.pages[0]["/Resources"] = "not-a-dictionary"
            malformed = root / "malformed.pdf"
            with malformed.open("wb") as handle:
                writer.write(handle)
            sources[REPORT_ORDER[0]] = malformed
            with self.assertRaisesRegex(ValueError, "invalid resource dictionary"):
                ProfessionalReportPackPDFReport().create(sources, root / "pack.pdf")


if __name__ == "__main__":
    unittest.main()
