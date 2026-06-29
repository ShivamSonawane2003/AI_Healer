"""Loader for remote Git repositories."""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Iterator

from src.core.ingestion.file_loader import FileLoader
from src.utils.file_utils import EXTENSION_MAP

logger = logging.getLogger(__name__)


class RepoLoader:
    """Clones a Git repository and extracts UI files."""

    def __init__(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="ai_healer_repo_"))

    def _clone_repo(self, repo_url: str, branch: str = "main") -> Path:
        """Clone the repository using git (requires git installed)."""
        import subprocess
        
        target_dir = self.temp_dir / "repo"
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
            
        logger.info(f"Cloning {repo_url} branch {branch} to {target_dir}")
        try:
            subprocess.run(
                ["git", "clone", "--depth", "1", "-b", branch, repo_url, str(target_dir)],
                check=True,
                capture_output=True,
                text=True
            )
        except subprocess.CalledProcessError as e:
            logger.error(f"Git clone failed: {e.stderr}")
            raise RuntimeError(f"Failed to clone repository: {e.stderr}") from e
            
        return target_dir

    def _find_ui_files(self, base_dir: Path, sub_path: str | None = None) -> Iterator[Path]:
        """Find all HTML/JSX/TSX files in the repository."""
        search_dir = base_dir / sub_path if sub_path else base_dir
        
        if not search_dir.exists():
            raise FileNotFoundError(f"Sub-path {sub_path} not found in repository")
            
        for ext in EXTENSION_MAP.keys():
            for file_path in search_dir.rglob(f"*{ext}"):
                # Ignore node_modules, .git, etc.
                if "node_modules" in file_path.parts or ".git" in file_path.parts:
                    continue
                yield file_path

    def ingest_repo(self, repo_url: str, branch: str = "main", sub_path: str | None = None) -> list[dict]:
        """
        Clone repo and extract all UI files.
        
        Args:
            repo_url: URL of the Git repository.
            branch: Branch to clone.
            sub_path: Optional subdirectory to restrict search.
            
        Returns:
            List of dictionaries containing file data.
        """
        repo_dir = self._clone_repo(repo_url, branch)
        file_loader = FileLoader(base_dir=repo_dir)
        
        results = []
        for file_path in self._find_ui_files(repo_dir, sub_path):
            try:
                data = file_loader.load_file(file_path)
                # Overwrite source to be repo-relative
                rel_path = file_path.relative_to(repo_dir)
                data["source"] = f"git://{repo_url}:{branch}/{rel_path}"
                results.append(data)
            except Exception as e:
                logger.warning(f"Failed to load {file_path}: {e}")
                
        return results

    def cleanup(self) -> None:
        """Clean up the temporary directory."""
        if self.temp_dir.exists():
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def __enter__(self) -> "RepoLoader":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.cleanup()
