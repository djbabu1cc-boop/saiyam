"""Tests for src/ PDF Text & OCR Extractor and GitHub Publisher."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.cli import run_cli
from src.config import get_github_token, load_dotenv
from src.extractor import PDFExtractor
from src.formatter import (
    clean_page_text,
    detect_repeated_headers_footers,
    format_document,
    write_document_output,
    write_manifest,
)
from src.github_publisher import GitHubPublisher, git_blob_sha
from src.models import DocumentResult, PageResult


def test_detect_repeated_headers_footers() -> None:
    pages = [
        "Acme Annual Report 2026\nBody text page one.\nPage 1",
        "Acme Annual Report 2026\nBody text page two.\nPage 2",
        "Acme Annual Report 2026\nBody text page three.\nPage 3",
        "Acme Annual Report 2026\nBody text page four.\nPage 4",
    ]
    repeated = detect_repeated_headers_footers(pages)
    assert "acme annual report #" in repeated
    assert "page #" in repeated


def test_clean_page_text_markdown_heading_table_and_hyphenation() -> None:
    raw = (
        "ACME REPORT\n"
        "Page 1\n"
        "\n"
        "EXECUTIVE SUMMARY\n"
        "\n"
        "This is a multi-\n"
        "line paragraph that should\n"
        "wrap cleanly.\n"
        "\n"
        "Item    Qty    Price\n"
        "Widget  2      $10\n"
        "Gadget  1      $25\n"
    )
    cleaned = clean_page_text(
        raw,
        strip_headers_footers=True,
        strip_page_numbers=True,
        repeated_lines={"acme report"},
        markdown=True,
    )
    assert "ACME REPORT" not in cleaned
    assert "## EXECUTIVE SUMMARY" in cleaned
    assert "multi-line" not in cleaned and "multiline paragraph that should wrap cleanly." in cleaned
    assert "| Item | Qty | Price |" in cleaned
    assert "| --- | --- | --- |" in cleaned
    assert "| Widget | 2 | $10 |" in cleaned


def test_format_document_md_txt_json(tmp_path: Path) -> None:
    doc = DocumentResult(
        source_path="/tmp/sample.pdf",
        file_name="sample.pdf",
        total_pages=2,
        digital_pages=1,
        ocr_pages=1,
        failed_pages=0,
        low_confidence_pages=[{"file": "sample.pdf", "page": 2, "confidence": 55.0, "reason": "low"}],
        pages=[
            PageResult(page_number=1, text="Hello digital world.", method="digital", char_count=20, char_density=0.04),
            PageResult(
                page_number=2,
                text="Scanned text here.",
                method="ocr",
                char_count=18,
                char_density=0.03,
                ocr_engine="tesseract",
                ocr_confidence=55.0,
                low_confidence=True,
            ),
        ],
    )

    md = format_document(doc, "md")
    assert "<!-- Page 1 -->" in md
    assert "<!-- Page 2 | OCR (tesseract, conf: 55.0%) [LOW CONFIDENCE] -->" in md
    assert "---" in md

    txt = format_document(doc, "txt")
    assert "===== Page 1 [DIGITAL] =====" in txt
    assert "===== Page 2 [OCR 55.0%] =====" in txt

    js = json.loads(format_document(doc, "json"))
    assert js["total_pages"] == 2
    assert js["ocr_pages"] == 1
    assert js["pages"][1]["low_confidence"] is True

    out_file = write_document_output(doc, tmp_path, "md")
    assert out_file.is_file()
    mf = write_manifest([doc], [out_file], tmp_path)
    assert mf.is_file()
    mf_data = json.loads(mf.read_text(encoding="utf-8"))
    assert mf_data["total_documents"] == 1


def test_extractor_missing_file_and_mixed_pages(tmp_path: Path) -> None:
    extractor = PDFExtractor(min_digital_chars=40, ocr_engine="auto")
    missing = extractor.extract(tmp_path / "does_not_exist.pdf")
    assert missing.total_pages == 0
    assert missing.errors

    # Test mixed PDF handling with mocked PdfReader and OCR
    fake_page_digital = MagicMock()
    fake_page_digital.extract_text.return_value = "A" * 100
    fake_page_digital.mediabox.width = 612
    fake_page_digital.mediabox.height = 792

    fake_page_scanned = MagicMock()
    fake_page_scanned.extract_text.return_value = ""
    fake_page_scanned.mediabox.width = 612
    fake_page_scanned.mediabox.height = 792

    fake_reader = MagicMock()
    fake_reader.is_encrypted = False
    fake_reader.metadata = {"/Title": "Mixed Doc"}
    fake_reader.pages = [fake_page_digital, fake_page_scanned]

    dummy_pdf = tmp_path / "mixed.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")

    with (
        patch("src.extractor.PdfReader", return_value=fake_reader),
        patch("src.extractor._render_page_image", return_value=MagicMock()),
        patch.object(extractor.ocr, "is_available", return_value=True),
        patch.object(extractor.ocr, "run_ocr", return_value=("OCR text", 62.5, "tesseract")),
    ):
        res = extractor.extract(dummy_pdf)

    assert res.total_pages == 2
    assert res.digital_pages == 1
    assert res.ocr_pages == 1
    assert len(res.low_confidence_pages) == 1
    assert res.pages[1].ocr_confidence == 62.5
    assert res.pages[1].low_confidence is True


def test_github_publisher_dry_run_and_create(tmp_path: Path) -> None:
    f1 = tmp_path / "new.md"
    f1.write_text("hello new", encoding="utf-8")
    f2 = tmp_path / "same.md"
    f2.write_text("hello same", encoding="utf-8")
    same_sha = git_blob_sha(f2.read_bytes())

    pub = GitHubPublisher(repo="octocat/hello-world", token="ghp_test", branch="main", base_path="docs")

    def fake_request(method: str, path: str, payload: dict | None = None):
        if method == "GET" and "new.md" in path:
            return 404, {}
        if method == "GET" and "same.md" in path:
            return 200, {"sha": same_sha}
        if method == "PUT":
            return 201, {"content": {"path": path}}
        return 200, {}

    with patch.object(pub, "_request", side_effect=fake_request) as mock_req:
        dry = pub.publish([f1, f2], dry_run=True)
        assert dry.dry_run is True
        actions = {Path(c.local_path).name: c.action for c in dry.changes}
        assert actions == {"new.md": "create", "same.md": "unchanged"}
        assert all(call.args[0] == "GET" for call in mock_req.call_args_list)

        live = pub.publish([f1, f2], dry_run=False)
        assert live.uploaded == 1
        assert live.skipped == 1
        assert live.failed == 0


def test_env_loading_and_cli_missing_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GITHUB_TOKEN=ghp_from_dotenv\n", encoding="utf-8")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    load_dotenv(env_file)
    assert get_github_token() == "ghp_from_dotenv"

    rc = run_cli(["--input", str(tmp_path / "missing.pdf")])
    assert rc == 2
