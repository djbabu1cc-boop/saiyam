"""Configuration and safe .env / environment variable loading."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_CONFIG_FILE = "config.local.json"


def load_dotenv(dotenv_path: str | Path = ".env") -> dict[str, str]:
    """Load simple KEY=VALUE pairs from a .env file into os.environ without overwriting."""
    loaded: dict[str, str] = {}
    path = Path(dotenv_path)
    if not path.is_file():
        return loaded

    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
                loaded[key] = val
    except OSError:
        pass
    return loaded


@dataclass
class AppConfig:
    """Application settings (never stores secrets on disk by default)."""

    output_dir: str = "extracted_output"
    output_format: str = "md"  # "md", "txt", "json"
    strip_headers_footers: bool = True
    strip_page_numbers: bool = True
    include_page_markers: bool = True
    ocr_dpi: int = 300
    ocr_engine: str = "auto"  # "auto", "tesseract", "rapidocr"
    ocr_language: str = "eng"
    min_digital_chars: int = 40
    min_char_density: float = 0.05  # chars per 1000 sq pt
    low_confidence_threshold: float = 70.0
    generate_manifest: bool = True
    github_repo: str = ""  # "owner/repo"
    github_branch: str = "main"
    github_path: str = "extracted"
    commit_message: str = "chore: publish extracted PDF text"
    tesseract_cmd: str = ""

    @classmethod
    def from_env_and_file(cls, config_path: str | Path = DEFAULT_CONFIG_FILE) -> "AppConfig":
        load_dotenv()
        data: dict[str, object] = {}
        path = Path(config_path)
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    valid_keys = set(cls.__dataclass_fields__.keys())
                    data = {k: v for k, v in raw.items() if k in valid_keys}
            except (OSError, json.JSONDecodeError):
                pass

        cfg = cls(**data)  # type: ignore[arg-type]
        if os.environ.get("GITHUB_REPO"):
            cfg.github_repo = os.environ["GITHUB_REPO"]
        if os.environ.get("GITHUB_BRANCH"):
            cfg.github_branch = os.environ["GITHUB_BRANCH"]
        if os.environ.get("GITHUB_PATH"):
            cfg.github_path = os.environ["GITHUB_PATH"]
        if os.environ.get("TESSERACT_CMD"):
            cfg.tesseract_cmd = os.environ["TESSERACT_CMD"]
        return cfg

    def save(self, config_path: str | Path = DEFAULT_CONFIG_FILE) -> None:
        path = Path(config_path)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def get_github_token(explicit_token: str | None = None) -> str:
    """Resolve GitHub token from explicit arg, environment, or .env. Never hardcoded."""
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    load_dotenv()
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    return ""
