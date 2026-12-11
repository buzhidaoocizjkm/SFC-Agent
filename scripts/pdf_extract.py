"""Fixed, bounded child parser. No OCR, network, passwords or dynamic code."""

import argparse
from contextlib import closing
import importlib.metadata
import json
from pathlib import Path
import sys

MAX_PAGES = 150
MAX_PAGE_CHARS = 100000
MAX_TOTAL_CHARS = 1000000


class ParseIssue(Exception):
    def __init__(self, code, **details):
        super().__init__(code)
        self.code, self.details = code, details


def check_count(count):
    if count > MAX_PAGES:
        raise ParseIssue("PDF_TOO_MANY_PAGES", total_pages=count, limit=MAX_PAGES)
    if count < 1:
        raise ParseIssue("PDF_NO_PAGES", total_pages=count)


def append_text(rows, page, text):
    text = (text or "").replace("\r\n", "\n").strip()
    if (
        len(text) > MAX_PAGE_CHARS
        or sum(len(r["text"]) for r in rows) + len(text) > MAX_TOTAL_CHARS
    ):
        raise ParseIssue("PDF_TEXT_LIMIT", page=page, page_characters=len(text))
    if text:
        rows.append(dict(page=page, text=text))


def extract(path, backend):
    rows = []
    current_page = None
    try:
        if backend == "pypdf":
            from pypdf import PdfReader

            reader = PdfReader(path, strict=False)
            if reader.is_encrypted and not reader.decrypt(""):
                raise ParseIssue("PDF_PASSWORD_REQUIRED")
            count = len(reader.pages)
            check_count(count)
            for index, page in enumerate(reader.pages):
                current_page = index + 1
                append_text(rows, current_page, page.extract_text())
        else:
            import pypdfium2 as pdfium

            with closing(pdfium.PdfDocument(path)) as reader:
                count = len(reader)
                check_count(count)
                for index in range(count):
                    current_page = index + 1
                    with closing(reader[index]) as page:
                        with closing(page.get_textpage()) as textpage:
                            if textpage.count_chars() > MAX_PAGE_CHARS:
                                raise ParseIssue("PDF_TEXT_LIMIT", page=current_page)
                            append_text(rows, current_page, textpage.get_text_bounded())
        if not rows:
            raise ParseIssue("PDF_NO_TEXT", total_pages=count)
        return dict(
            schema_version=1,
            status="ok",
            engine=backend,
            engine_version=importlib.metadata.version(
                "pypdf" if backend == "pypdf" else "pypdfium2"
            ),
            total_pages=count,
            text_pages=len(rows),
            characters=sum(len(r["text"]) for r in rows),
            non_text_pages=[
                i for i in range(1, count + 1) if i not in {r["page"] for r in rows}
            ],
            pages=rows,
        )
    except Exception as exc:
        if isinstance(exc, ParseIssue):
            code, details = exc.code, exc.details
        else:
            name = type(exc).__name__
            code = (
                "PDF_COMPLEX_CONTENT"
                if name == "LimitReachedError"
                else (
                    "PDF_DEPENDENCY_MISSING"
                    if isinstance(exc, ImportError)
                    else (
                        "PDF_MEMORY_LIMIT"
                        if isinstance(exc, MemoryError)
                        else (
                            "PDF_PASSWORD_REQUIRED"
                            if name in ["FileNotDecryptedError", "WrongPasswordError"]
                            or getattr(exc, "err_code", None) == 4
                            else "PDF_PARSE_FAILED"
                        )
                    )
                )
            )
            details = dict(exception_type=name)
        # Report only the error class/page, never PDF text or secrets embedded in exceptions.
        return dict(
            schema_version=1,
            status="error",
            engine=backend,
            code=code,
            details=dict(details, page=details.get("page", current_page)),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--backend", choices=["pypdf", "pdfium"], default="pypdf")
    args = parser.parse_args()
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    except ImportError:
        pass
    result = extract(Path(args.input), args.backend)
    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False), encoding="utf-8"
    )
    return 0 if result["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
