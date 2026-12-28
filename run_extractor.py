"""Top-level entry point for PyInstaller and direct execution."""

from src.cli import run_cli

if __name__ == "__main__":
    raise SystemExit(run_cli())
