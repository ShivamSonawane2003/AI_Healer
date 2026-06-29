"""Extractor module to route to appropriate ingestor."""

from __future__ import annotations

import logging
from typing import Any

from src.core.ingestion.crawler import Crawler
from src.core.ingestion.file_loader import FileLoader
from src.core.ingestion.repo_loader import RepoLoader
from src.utils.hash_utils import hash_string

logger = logging.getLogger(__name__)


class Extractor:
    """Unified interface to extract DOM from various sources."""

    def __init__(self) -> None:
        self.crawler = Crawler()
        self.file_loader = FileLoader()

    async def extract_from_url(
        self,
        url: str,
        wait_for_selector: str | None = None,
        js_to_execute: str | None = None,
        capture_screenshot: bool = False
    ) -> dict[str, Any]:
        """Extract DOM from a URL."""
        data = await self.crawler.crawl(
            url, wait_for_selector, js_to_execute, capture_screenshot
        )
        
        # Add hash and metadata
        html = data["html"]
        dom_hash = hash_string(html)
        
        return {
            "source_type": "url",
            "url": data["url"],
            "dom_hash": dom_hash,
            "html": html,
            "metadata": {
                "title": data.get("title"),
                "screenshot_base64": data.get("screenshot_base64"),
            }
        }

    def extract_from_file(self, file_path: str) -> dict[str, Any]:
        """Extract DOM from a local file."""
        data = self.file_loader.load_file(file_path)
        
        return {
            "source_type": "file",
            "url": data["source"],
            "dom_hash": data["dom_hash"],
            "html": data["html"],
            "metadata": {
                "file_type": data["file_type"],
                "size_bytes": data["size_bytes"],
                "line_count": data["line_count"],
            }
        }

    def extract_from_repo(self, repo_url: str, branch: str = "main", sub_path: str | None = None) -> list[dict[str, Any]]:
        """Extract DOM from a git repository."""
        results = []
        with RepoLoader() as loader:
            repo_files = loader.ingest_repo(repo_url, branch, sub_path)
            for data in repo_files:
                results.append({
                    "source_type": "repo",
                    "url": data["source"],
                    "dom_hash": data["dom_hash"],
                    "html": data["html"],
                    "metadata": {
                        "file_type": data["file_type"],
                        "size_bytes": data["size_bytes"],
                        "repo_url": repo_url,
                        "branch": branch,
                    }
                })
        return results
