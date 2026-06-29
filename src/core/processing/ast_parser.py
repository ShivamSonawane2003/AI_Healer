"""Tree-sitter AST parsing for HTML, JSX, and TSX."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import tree_sitter
from tree_sitter import Language, Parser

logger = logging.getLogger(__name__)


@dataclass
class ASTNode:
    """Simplified AST node representation."""
    type: str
    text: str
    start_point: tuple[int, int]
    end_point: tuple[int, int]
    children: list["ASTNode"]


class ASTParser:
    """Parses source code into AST using tree-sitter."""

    def __init__(self) -> None:
        self.parsers: dict[str, Parser] = {}
        self._init_parsers()

    def _init_parsers(self) -> None:
        """Initialize tree-sitter parsers."""
        try:
            import tree_sitter_html as tshtml
            import tree_sitter_javascript as tsjs
            import tree_sitter_typescript as tsts

            # Setup HTML parser
            html_lang = Language(tshtml.language())
            html_parser = Parser(html_lang)
            self.parsers["html"] = html_parser
            
            # Setup JSX parser (using JS)
            js_lang = Language(tsjs.language())
            jsx_parser = Parser(js_lang)
            self.parsers["jsx"] = jsx_parser
            
            # Setup TSX parser
            tsx_lang = Language(tsts.language_tsx())
            tsx_parser = Parser(tsx_lang)
            self.parsers["tsx"] = tsx_parser
            
            logger.info("Initialized tree-sitter parsers for HTML, JSX, TSX")
        except Exception as e:
            logger.warning(f"Failed to initialize tree-sitter parsers: {e}")
            logger.warning("AST patching features will be disabled.")

    def parse(self, code: str, language: str = "html") -> tree_sitter.Tree | None:
        """
        Parse code into a tree-sitter AST.
        
        Args:
            code: Source code string.
            language: 'html', 'jsx', or 'tsx'
            
        Returns:
            Tree object or None if parser unavailable.
        """
        parser = self.parsers.get(language)
        if not parser:
            return None
            
        return parser.parse(code.encode("utf-8"))

    def simplify_tree(self, node: tree_sitter.Node) -> ASTNode:
        """Convert tree-sitter node to a simplified dataclass tree."""
        children = [self.simplify_tree(child) for child in node.children]
        
        # safely extract text
        try:
            text = node.text.decode("utf-8") if node.text else ""
        except AttributeError:
            text = ""
            
        return ASTNode(
            type=node.type,
            text=text,
            start_point=node.start_point,
            end_point=node.end_point,
            children=children
        )

    def query(self, tree: tree_sitter.Tree, query_str: str, language: str = "html") -> list[tree_sitter.Node]:
        """
        Execute a tree-sitter query against the tree.
        
        Args:
            tree: Parsed tree.
            query_str: Tree-sitter query string (Scheme-like syntax).
            language: Language name.
            
        Returns:
            List of matching nodes.
        """
        parser = self.parsers.get(language)
        if not parser:
            return []
            
        lang_obj = parser.language
        query = lang_obj.query(query_str)
        
        matches = query.matches(tree.root_node)
        # Flatten matches and extract nodes
        nodes = []
        for match in matches:
            for node_tuple in match[1]:
                # match[1] is a list of tuples (Node, capture_name) in older tree-sitter versions, 
                # or a dictionary in newer ones. Handling newer dict format:
                if isinstance(match[1], dict):
                    for n in match[1].values():
                        nodes.append(n)
                else:
                    nodes.append(node_tuple[0])
                    
        return nodes
