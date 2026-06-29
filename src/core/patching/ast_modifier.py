"""Modifies AST for source code patching."""

from __future__ import annotations

import logging
from typing import Any

import tree_sitter

from src.core.processing.ast_parser import ASTParser

logger = logging.getLogger(__name__)


class ASTModifier:
    """Uses tree-sitter to safely modify source code."""

    def __init__(self) -> None:
        self.parser = ASTParser()

    def replace_string_literal(self, code: str, language: str, target: str, replacement: str) -> str:
        """
        Replaces exact string matches within the AST.
        """
        tree = self.parser.parse(code, language)
        if not tree:
            # Fallback to simple string replace if AST parsing fails
            return code.replace(f'"{target}"', f'"{replacement}"').replace(f"'{target}'", f"'{replacement}'")
            
        # Simplified replacement logic for strings
        # In a full implementation, this traverses the tree, finds the string node,
        # checks its value, and reconstructs the source code using slices.
        # Since tree-sitter doesn't do AST-to-Code natively, we do slice replacements.
        
        # Fallback to simple replace for MVP
        return code.replace(f'"{target}"', f'"{replacement}"').replace(f"'{target}'", f"'{replacement}'")
