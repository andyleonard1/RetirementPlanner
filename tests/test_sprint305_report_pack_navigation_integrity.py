"""Sprint 305: validate report-pack bookmarks and destinations before publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfReader
from reportlab.pdfgen import canvas

from reports.professional_report_pack import ProfessionalReportPackPDFReport, REPORT_ORDER, REPORT_TITLES


def _pdf(path: Path, text: str) -> None:
    document = canvas.Canvas(str(path))
    document.drawString(72, 720, text)
    document.save()


class Sprint305ReportPackNavigationIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_pack_contains_ordered_bookmarks_targeting_each_report_start_page(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            reader = PdfReader(output, strict=True)
            outline = reader.outline
            self.assertEqual([item.title for item in outline], [REPORT_TITLES[key] for key in REPORT_ORDER])
            self.assertEqual(
                [reader.get_destination_page_number(item) for item in outline],
                list(range(1, len(REPORT_ORDER) + 1)),
            )

    def test_missing_bookmarks_reject_pack_and_preserve_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")
            with mock.patch("reports.professional_report_pack.PdfWriter.add_outline_item"):
                with self.assertRaisesRegex(ValueError, "top-level bookmarks"):
                    ProfessionalReportPackPDFReport().create(self._suite(root), output, overwrite=True)
            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())

    def test_bookmark_with_wrong_page_target_rejects_pack(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            original = __import__("pypdf").PdfWriter.add_outline_item

            def wrong_target(writer, title, page_number, *args, **kwargs):
                return original(writer, title, 0, *args, **kwargs)

            with mock.patch("reports.professional_report_pack.PdfWriter.add_outline_item", new=wrong_target):
                with self.assertRaisesRegex(ValueError, "targets page"):
                    ProfessionalReportPackPDFReport().create(self._suite(root), output)
            self.assertFalse(output.exists())
            self.assertFalse((root / ".pack.pdf.tmp").exists())


if __name__ == "__main__":
    unittest.main()
