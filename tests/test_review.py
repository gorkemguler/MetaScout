import json
import zipfile

import pytest
from click.testing import CliRunner

from metascout import review as review_mod
from metascout.cli import main

pytestmark = pytest.mark.skipif(not review_mod.INKSCOUT_AVAILABLE, reason="InkScout not installed")


def _tc(first9: str) -> str:
    d = [int(c) for c in first9]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return first9 + str(d10) + str((sum(d) + d10) % 10)


def _run_dir(tmp_path, text):
    doc = tmp_path / "dl" / "list.docx"
    doc.parent.mkdir()
    with zipfile.ZipFile(doc, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    run = tmp_path / "run"
    run.mkdir()
    (run / "report.json").write_text(json.dumps({"documents": [
        {"url": "https://example.com/list.docx", "filetype": "docx", "local_path": str(doc), "archive_url": None}]}))
    return run


def test_review_reads_the_scan_documents_and_writes_a_masked_queue(tmp_path):
    tc = _tc("123456780")
    run = _run_dir(tmp_path, f"T.C. Kimlik No: {tc} Jane Doe")
    result = CliRunner().invoke(main, ["review", str(run), "--no-sheets", "--no-archive"])
    assert result.exit_code == 0, result.output
    queue = (run / "review" / "review.md").read_text()
    assert "tckn+" in queue and tc not in queue
    assert "1/1 document(s) read" in result.output


def test_review_without_inkscout_says_how_to_install(tmp_path, monkeypatch):
    monkeypatch.setattr(review_mod, "INKSCOUT_AVAILABLE", False)
    run = _run_dir(tmp_path, "nothing")
    result = CliRunner().invoke(main, ["review", str(run)])
    assert result.exit_code != 0 and "metascout[review]" in result.output


def test_review_needs_a_report_json(tmp_path):
    result = CliRunner().invoke(main, ["review", str(tmp_path)])
    assert result.exit_code != 0 and "report.json" in result.output


def test_scan_review_flag_needs_the_json_report():
    result = CliRunner().invoke(main, ["scan", "example.com", "--review", "--no-json-report"])
    assert result.exit_code != 0 and "--no-json-report" in result.output
