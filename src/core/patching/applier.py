"""Applies proposed patches to local repositories."""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from src.core.patching.ast_modifier import ASTModifier
from src.db.models import Patch
from src.utils.file_utils import read_file, write_file

logger = logging.getLogger(__name__)


class PatchApplier:
    """Applies a Patch to the codebase and creates a diff."""

    def __init__(self) -> None:
        self.modifier = ASTModifier()

    def apply_patch_to_file(self, patch: Patch, file_path: Path) -> dict:
        """
        Applies a patch to a local file.
        
        Args:
            patch: The Patch DB record.
            file_path: The local path to the source file.
            
        Returns:
            Dictionary with diff and status.
        """
        if not file_path.exists():
            return {"success": False, "error": "File not found"}
            
        ext = file_path.suffix.lstrip(".")
        language = "tsx" if ext in ("ts", "tsx", "js", "jsx") else "html"
        
        original_code = read_file(file_path)
        
        # Use AST modifier for safer replace
        new_code = self.modifier.replace_string_literal(
            original_code,
            language,
            patch.old_value,
            patch.new_value
        )
        
        if new_code == original_code:
            return {"success": False, "error": "Selector not found in file"}
            
        # Write back
        write_file(file_path, new_code)
        
        import difflib
        diff = "\n".join(difflib.unified_diff(
            original_code.splitlines(),
            new_code.splitlines(),
            fromfile="original",
            tofile="patched"
        ))
        
        return {
            "success": True,
            "diff": diff
        }
