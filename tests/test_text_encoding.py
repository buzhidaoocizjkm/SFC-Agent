"""Regression for report serialization on Windows with a GBK locale."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evals.run_regression import save_report


class EncodingTests(unittest.TestCase):
    def test_report_round_trip_with_gbk_default(self):
        report = {"method": "图谐波 √R²", "unit_passed": True}

        def gbk_default(encoding, stacklevel=2):
            return "gbk" if encoding in (None, "locale") else encoding

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "nested" / "report.json"
            with patch("io.text_encoding", side_effect=gbk_default):
                # The old implicit-encoding writer reproduces the user's error.
                with self.assertRaises(UnicodeEncodeError):
                    (Path(directory) / "old.json").write_text(
                        json.dumps(report, ensure_ascii=False)
                    )
                save_report(report, target)
            self.assertEqual(json.loads(target.read_bytes().decode("utf-8")), report)


if __name__ == "__main__":
    unittest.main()
