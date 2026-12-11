"""Real PDF parsing plus bounded fallback/error fault injection. No external APIs."""

import io, json, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from services.pdf_extraction import run_extraction, validate
from services.security import DomainError


def make_pdf(path, text="SFC neural communication", page_count=1, password=None):
    writer = PdfWriter()
    for _ in range(page_count):
        page = writer.add_blank_page(width=300, height=200)
        if text:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/Font"): DictionaryObject(
                        {NameObject("/F1"): writer._add_object(font)}
                    )
                }
            )
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
    if password is not None:
        writer.encrypt(password, owner_password="synthetic-owner", algorithm="RC4-128")
    with Path(path).open("wb") as f:
        writer.write(f)


class PdfExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "科研资料 空格.pdf"
        make_pdf(self.path)

    def run_pdf(self):
        return run_extraction(self.path, self.root / "parsed")

    def test_plain_pdf_has_original_page_reference_and_coverage(self):
        pages, report = self.run_pdf()
        self.assertEqual(report["engine"], "pypdf")
        self.assertFalse(report["fallback_used"])
        self.assertEqual(pages[0]["page"], 1)
        self.assertIn("SFC neural", pages[0]["text"])
        self.assertEqual(report["characters"], sum(len(r["text"]) for r in pages))

    def test_password_required_is_distinct_from_scanned_or_corrupt(self):
        make_pdf(self.path, password="synthetic-password")
        with self.assertRaises(DomainError) as caught:
            self.run_pdf()
        self.assertEqual(caught.exception.code, "PDF_PASSWORD_REQUIRED")
        self.assertEqual(len(caught.exception.details["diagnostic"]["attempts"]), 1)
        self.assertNotIn("synthetic-password", json.dumps(caught.exception.details))

    def test_empty_password_readable_pdf_is_not_rejected_just_for_encryption_flag(self):
        make_pdf(self.path, password="")
        pages, _ = self.run_pdf()
        self.assertIn("SFC", pages[0]["text"])

    def test_no_text_is_reported_after_both_backends(self):
        make_pdf(self.path, text="")
        with self.assertRaises(DomainError) as caught:
            self.run_pdf()
        self.assertEqual(caught.exception.code, "PDF_NO_TEXT")
        self.assertEqual(len(caught.exception.details["diagnostic"]["attempts"]), 2)

    def test_page_limit_is_explicit_and_does_not_silently_drop_pages(self):
        make_pdf(self.path, text="", page_count=151)
        with self.assertRaises(DomainError) as caught:
            self.run_pdf()
        self.assertEqual(caught.exception.code, "PDF_TOO_MANY_PAGES")
        self.assertEqual(
            caught.exception.details["diagnostic"]["attempts"][0]["total_pages"], 151
        )

    def test_complex_content_switches_to_actual_pdfium(self):
        real_run = subprocess.run

        def runner(cmd, **kwargs):
            if cmd[-1] == "pypdf":
                Path(cmd[4]).write_text(
                    json.dumps(
                        dict(
                            schema_version=1,
                            status="error",
                            engine="pypdf",
                            code="PDF_COMPLEX_CONTENT",
                            details=dict(exception_type="LimitReachedError", page=3),
                        )
                    ),
                    encoding="utf-8",
                )
                return subprocess.CompletedProcess(cmd, 2, b"", b"")
            return real_run(cmd, **kwargs)

        with patch("services.pdf_extraction.subprocess.run", side_effect=runner):
            pages, report = self.run_pdf()
        self.assertEqual(report["engine"], "pdfium")
        self.assertTrue(report["fallback_used"])
        self.assertIn("SFC neural", pages[0]["text"])
        self.assertEqual(report["attempts"][0]["page"], 3)

    def test_primary_timeout_uses_remaining_budget_for_actual_fallback(self):
        real_run = subprocess.run
        timeouts = []

        def runner(cmd, **kwargs):
            timeouts.append(kwargs["timeout"])
            if cmd[-1] == "pypdf":
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return real_run(cmd, **kwargs)

        with patch("services.pdf_extraction.subprocess.run", side_effect=runner):
            _, report = self.run_pdf()
        self.assertEqual(report["engine"], "pdfium")
        self.assertEqual(report["attempts"][0]["code"], "PDF_TIMEOUT")
        self.assertLessEqual(max(timeouts), 60)

    def test_missing_fallback_returns_install_command(self):
        def runner(cmd, **kwargs):
            engine = cmd[-1]
            code = (
                "PDF_COMPLEX_CONTENT" if engine == "pypdf" else "PDF_DEPENDENCY_MISSING"
            )
            Path(cmd[4]).write_text(
                json.dumps(
                    dict(
                        schema_version=1,
                        status="error",
                        engine=engine,
                        code=code,
                        details={},
                    )
                ),
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(cmd, 2, b"", b"")

        with patch("services.pdf_extraction.subprocess.run", side_effect=runner):
            with self.assertRaises(DomainError) as caught:
                self.run_pdf()
        self.assertEqual(caught.exception.code, "PDF_FALLBACK_MISSING")
        self.assertIn("pip install pypdfium2", caught.exception.details["suggestion"])

    def test_malformed_pdf_is_not_labeled_scan(self):
        self.path.write_bytes(b"%PDF-broken")
        with self.assertRaises(DomainError) as caught:
            self.run_pdf()
        self.assertEqual(caught.exception.code, "PDF_PARSE_FAILED")

    def test_invalid_child_page_coverage_is_rejected(self):
        payload = dict(
            schema_version=1,
            status="ok",
            engine="pypdf",
            total_pages=2,
            text_pages=2,
            characters=2,
            non_text_pages=[],
            pages=[dict(page=1, text="a"), dict(page=1, text="b")],
        )
        with self.assertRaises(ValueError):
            validate(payload, "pypdf")
