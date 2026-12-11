"""Isolated dual-parser extraction and actionable, structured PDF diagnostics."""

import json
from pathlib import Path
import subprocess
import sys
import time
from services.security import DomainError

MESSAGES = {
    "PDF_PASSWORD_REQUIRED": (
        "PDF需要打开密码。",
        "请用你已知的密码在本机阅读器打开，另存为可读取的PDF后上传。",
    ),
    "PDF_TOO_MANY_PAGES": ("PDF超过150页解析上限。", "请按章节拆分，每份不超过150页。"),
    "PDF_NO_PAGES": ("PDF没有可读取页面。", "请重新下载或从阅读器另存为PDF。"),
    "PDF_TEXT_LIMIT": (
        "PDF提取文字超过本次处理上限。",
        "请拆分文档或仅导出需要的章节。",
    ),
    "PDF_NO_TEXT": (
        "未提取到可检索文字。",
        "请检查是否为扫描图像或空白PDF；需要时先OCR，也可上传TXT/Markdown。",
    ),
    "PDF_DEPENDENCY_MISSING": (
        "缺少PDF解析依赖。",
        "在工程虚拟环境执行 python -m pip install -r requirements.txt，然后重启API。",
    ),
    "PDF_FALLBACK_MISSING": (
        "主解析器读取失败，备用解析器未安装。",
        "在工程虚拟环境执行 python -m pip install pypdfium2==5.13.0，然后重启API并重试入库。",
    ),
    "PDF_TIMEOUT": (
        "PDF解析在60秒总预算内未完成。",
        "请拆分PDF，或从阅读器导出文字为TXT后上传。",
    ),
    "PDF_MEMORY_LIMIT": (
        "PDF解析超出子进程内存限制。",
        "请拆分文档或另存为较简单的PDF。",
    ),
    "PDF_PARSE_FAILED": (
        "两个PDF解析器都未能读取该文件。",
        "请从原来源重新下载、用阅读器另存为PDF，或导出TXT后上传。",
    ),
    "PDF_COMPLEX_CONTENT": (
        "PDF复杂内容流超出主解析器范围。",
        "请安装备用解析器 pypdfium2==5.13.0 后重试。",
    ),
}
TERMINAL = {
    "PDF_PASSWORD_REQUIRED",
    "PDF_TOO_MANY_PAGES",
    "PDF_NO_PAGES",
    "PDF_TEXT_LIMIT",
}
ROOT = Path(__file__).resolve().parents[1]


def validate(payload, engine):
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or payload.get("engine") != engine
    ):
        raise ValueError("PDF_CHILD_CONTRACT")
    if payload.get("status") == "error":
        if payload.get("code") not in MESSAGES or not isinstance(
            payload.get("details", {}), dict
        ):
            raise ValueError("PDF_CHILD_ERROR_CONTRACT")
        return payload
    pages = payload.get("pages")
    n = payload.get("total_pages")
    if (
        payload.get("status") != "ok"
        or type(n) is not int
        or not 1 <= n <= 150
        or not isinstance(pages, list)
        or not pages
    ):
        raise ValueError("PDF_CHILD_PAGE_CONTRACT")
    ids = []
    for row in pages:
        if (
            not isinstance(row, dict)
            or type(row.get("page")) is not int
            or not 1 <= row["page"] <= n
            or not isinstance(row.get("text"), str)
            or not 1 <= len(row["text"]) <= 100000
        ):
            raise ValueError("PDF_CHILD_TEXT_CONTRACT")
        ids.append(row["page"])
    total = sum(len(row["text"]) for row in pages)
    if (
        ids != sorted(set(ids))
        or total > 1000000
        or payload.get("characters") != total
        or payload.get("text_pages") != len(ids)
        or payload.get("non_text_pages") != [i for i in range(1, n + 1) if i not in ids]
    ):
        raise ValueError("PDF_CHILD_COVERAGE_CONTRACT")
    return payload


def run_extraction(path, folder, total_timeout=60, primary_timeout=20):
    path, folder = Path(path).resolve(), Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    attempts = []
    last_code = "PDF_PARSE_FAILED"
    for engine, cap in [("pypdf", primary_timeout), ("pdfium", total_timeout)]:
        remaining = min(cap, total_timeout - (time.monotonic() - started))
        if remaining <= 0:
            last_code = "PDF_TIMEOUT"
            break
        output = folder / (engine + "_result.json")
        output.unlink(missing_ok=True)
        t = time.monotonic()
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.pdf_extract",
                    str(path),
                    str(output),
                    "--backend",
                    engine,
                ],
                cwd=ROOT,
                capture_output=True,
                timeout=remaining,
                check=False,
            )
            if not output.exists() or output.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("PDF_CHILD_NO_RESULT")
            payload = validate(json.loads(output.read_text(encoding="utf-8")), engine)
            if payload["status"] == "ok" and proc.returncode != 0:
                raise ValueError("PDF_CHILD_EXIT_CONTRACT")
        except subprocess.TimeoutExpired:
            payload = dict(status="error", code="PDF_TIMEOUT", details={})
        except (ValueError, OSError):
            payload = dict(
                status="error",
                code="PDF_PARSE_FAILED",
                details=dict(reason="child_failed_or_invalid_result"),
            )
        attempt = dict(
            engine=engine,
            status=payload["status"],
            duration_ms=(time.monotonic() - t) * 1000,
        )
        if payload["status"] == "ok":
            attempts.append(attempt)
            report = {k: v for k, v in payload.items() if k != "pages"}
            report.update(
                attempts=attempts,
                fallback_used=engine == "pdfium",
                duration_ms=(time.monotonic() - started) * 1000,
            )
            (folder / "pdf_diagnostic.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return payload["pages"], report
        code = payload["code"]
        attempts.append(dict(attempt, code=code, **payload.get("details", {})))
        last_code = code
        if code in TERMINAL:
            break
        if engine == "pdfium" and code == "PDF_DEPENDENCY_MISSING":
            last_code = "PDF_FALLBACK_MISSING"
    message, hint = MESSAGES.get(last_code, MESSAGES["PDF_PARSE_FAILED"])
    report = dict(
        status="error",
        code=last_code,
        message=message,
        suggestion=hint,
        attempts=attempts,
        duration_ms=(time.monotonic() - started) * 1000,
    )
    (folder / "pdf_diagnostic.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    raise DomainError(last_code, message, 422, dict(suggestion=hint, diagnostic=report))
