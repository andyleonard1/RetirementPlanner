"""Sprint 306: validate report-pack document metadata before publication."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from reports.professional_report_pack import ProfessionalReportPackPDFReport, REPORT_ORDER


EXPECTED_METADATA = {
    "/Title": "Retirement Planner — Professional Report Pack",
    "/Author": "Retirement Planner",
    "/Subject": "Consolidated professional retirement reports",
}


def _pdf(path: Path, text: str) -> None:
    document = canvas.Canvas(str(path))
    document.drawString(72, 720, text)
    document.save()


class Sprint306ReportPackMetadataIntegrityTests(unittest.TestCase):
    def _suite(self, directory: Path) -> dict[str, Path]:
        sources = {}
        for key in REPORT_ORDER:
            path = directory / f"{key}.pdf"
            _pdf(path, key)
            sources[key] = path
        return sources

    def test_completed_pack_contains_expected_document_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            ProfessionalReportPackPDFReport().create(self._suite(root), output)
            metadata = PdfReader(output, strict=True).metadata
            for key, value in EXPECTED_METADATA.items():
                self.assertEqual(metadata.get(key), value)
            self.assertTrue(metadata.get("/Creator", "").startswith("Retirement Planner "))

    def test_incorrect_metadata_rejects_pack_and_preserves_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            output.write_bytes(b"previous approved pack")
            original = PdfWriter.add_metadata

            def incorrect_metadata(writer, metadata):
                altered = dict(metadata)
                altered["/Author"] = "Unexpected Author"
                return original(writer, altered)

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.add_metadata",
                new=incorrect_metadata,
            ):
                with self.assertRaisesRegex(ValueError, "metadata field /Author"):
                    ProfessionalReportPackPDFReport().create(
                        self._suite(root), output, overwrite=True
                    )

            self.assertEqual(output.read_bytes(), b"previous approved pack")
            self.assertFalse((root / ".pack.pdf.tmp").exists())

    def test_missing_metadata_rejects_pack_and_removes_temporary_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "pack.pdf"
            original = PdfWriter.add_metadata

            def omit_metadata(writer, _metadata):
                return original(writer, {})

            with mock.patch(
                "reports.professional_report_pack.PdfWriter.add_metadata",
                new=omit_metadata,
            ):
                with self.assertRaisesRegex(ValueError, "metadata field /Title"):
                    ProfessionalReportPackPDFReport().create(self._suite(root), output)

            self.assertFalse(output.exists())
            self.assertFalse((root / ".pack.pdf.tmp").exists())


if __name__ == "__main__":
    unittest.main()
