"""Loader for local HTML/JSX/TSX files."""

from __future__ import annotations

import os
from pathlib import Path

from src.utils.file_utils import detect_file_type, get_file_stats, read_file
from src.utils.hash_utils import hash_string


class FileLoader:
    """Loads and extracts DOM content from local files."""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()

    def load_file(self, file_path: str | Path) -> dict:
        """
        Load a local file and return its content and metadata.
        
        Args:
            file_path: Path to the file.
            
        Returns:
            Dictionary with file content and metadata.
        """
        path = Path(file_path)
        if not path.is_absolute():
            path = self.base_dir / path
            
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        content = read_file(path)
        stats = get_file_stats(path)
        
        return {
            "source": f"file://{path.absolute()}",
            "file_type": stats["file_type"],
            "size_bytes": stats["size_bytes"],
            "line_count": stats["line_count"],
            "html": content,
            "dom_hash": hash_string(content),
        }
