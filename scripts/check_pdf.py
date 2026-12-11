"""Local one-command PDF diagnostic, same parsers as the server; no API/LLM."""

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from services.pdf_extraction import run_extraction
from services.security import DomainError


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file")
    p.add_argument(
        "--output", help="Optional UTF-8 diagnostic JSON path, contains no PDF text"
    )
    args = p.parse_args()
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        p.error("找不到PDF文件，请填写本机文件的完整路径。")
    if path.stat().st_size > 10 * 1024 * 1024:
        p.error("PDF超过当前10MB上传限制，请拆分。")
    with tempfile.TemporaryDirectory(prefix="sfc-pdf-check-") as temp:
        try:
            _, report = run_extraction(path, temp)
            print(
                f"解析成功：{report['text_pages']}/{report['total_pages']}页有文字；共{report['characters']}字符。"
            )
            print(
                "使用解析器："
                + report["engine"]
                + ("（主解析器失败后自动切换）" if report["fallback_used"] else "")
            )
            code = 0
        except DomainError as exc:
            report = exc.details["diagnostic"]
            print("解析未完成：" + exc.message)
            print("处理办法：" + exc.details["suggestion"])
            code = 1
        for item in report["attempts"]:
            print(
                " - "
                + item["engine"]
                + "："
                + item["status"]
                + (" / " + item["code"] if item.get("code") else "")
                + (" / 第" + str(item["page"]) + "页" if item.get("page") else "")
                + (" / " + item["exception_type"] if item.get("exception_type") else "")
            )
        if args.output:
            report.update(
                filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()
            )
            target = Path(args.output)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return code


if __name__ == "__main__":
    raise SystemExit(main())
