"""Data models for offline PDF extraction and OCR reporting."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PageResult:
    """Extraction result for a single PDF page."""

    page_number: int  # 1-indexed
    text: str
    method: str  # "digital" or "ocr"
    char_count: int
    char_density: float  # chars per 1000 pt^2 (or approximate area)
    ocr_engine: str | None = None
    ocr_confidence: float | None = None  # 0.0 to 100.0
    low_confidence: bool = False
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DocumentResult:
    """Extraction result for an entire PDF document."""

    source_path: str
    file_name: str
    total_pages: int
    digital_pages: int
    ocr_pages: int
    failed_pages: int
    low_confidence_pages: list[dict[str, Any]]
    pages: list[PageResult]
    errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.total_pages > 0 and self.failed_pages < self.total_pages

    def to_dict(self, include_page_text: bool = True) -> dict[str, Any]:
        pages_out = []
        for p in self.pages:
            d = p.to_dict()
            if not include_page_text:
                d.pop("text", None)
            pages_out.append(d)
        return {
            "source_path": self.source_path,
            "file_name": self.file_name,
            "total_pages": self.total_pages,
            "digital_pages": self.digital_pages,
            "ocr_pages": self.ocr_pages,
            "failed_pages": self.failed_pages,
            "low_confidence_pages": self.low_confidence_pages,
            "metadata": self.metadata,
            "errors": self.errors,
            "pages": pages_out,
        }
