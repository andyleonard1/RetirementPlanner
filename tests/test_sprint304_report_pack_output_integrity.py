"""Sprint 304: validate the completed report pack before publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from reportlab.pdfgen import canvas

from reports.professional_report_pack import ProfessionalReportPackPDFReport, REPORT_ORDER


def _pdf(path: Path, text: str) -> None:
    document = canvas.Canvas(str(path))
    document.drawString(72, 720, text)
    document.save()


class Sprint304ReportPackOutputIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_completed_pack_is_reopened_and_has_cover_plus_all_source_pages(self):
        from pypdf import PdfReader
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            self.assertEqual(len(PdfReader(output, strict=True).pages), len(REPORT_ORDER) + 1)

    def test_corrupt_composed_output_is_rejected_and_previous_pack_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sources = self._suite(root)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")

            def write_corrupt_output(_writer, handle):
                handle.write(b"not a PDF")

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.write",
                new=write_corrupt_output,
            ):
                with self.assertRaisesRegex(ValueError, "composed report pack is invalid or incomplete"):
                    ProfessionalReportPackPDFReport().create(sources, output, overwrite=True)

            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())


if __name__ == "__main__":
    unittest.main()
